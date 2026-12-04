"""Evidence-backed verifier for the Blackwing Native Loader acceptance suite.

The suite verifies fixture integrity offline. Runtime grading requires a fresh
challenge nonce and raw JSONL evidence captured by the target host. A Godot or
mock run cannot satisfy the BO7 host requirement.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import secrets
import sys
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent
MANIFEST = ROOT / "acceptance_manifest.json"


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_obj(path: pathlib.Path) -> dict[str, Any]:
    vertices: list[tuple[float, float, float]] = []
    faces = 0
    objects: list[str] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        bits = line.strip().split()
        if not bits:
            continue
        if bits[0] == "o" and len(bits) > 1:
            objects.append(" ".join(bits[1:]))
        elif bits[0] == "v" and len(bits) >= 4:
            v = tuple(float(x) for x in bits[1:4])
            if not all(math.isfinite(x) for x in v):
                raise ValueError(f"non-finite vertex in {path}")
            vertices.append(v)
        elif bits[0] == "f":
            if len(bits) < 4:
                raise ValueError(f"invalid face in {path}")
            # Count triangulated faces, even if an OBJ face is an n-gon.
            faces += len(bits) - 3
            for item in bits[1:]:
                vi = int(item.split("/", 1)[0])
                if vi == 0 or abs(vi) > len(vertices):
                    raise ValueError(f"out-of-range face vertex in {path}")
    if not vertices or not faces:
        raise ValueError(f"empty mesh: {path}")
    bounds = [[min(v[i] for v in vertices) for i in range(3)],
              [max(v[i] for v in vertices) for i in range(3)]]
    return {"vertices": len(vertices), "triangles": faces, "bounds": bounds, "objects": objects}


def inspect_suite(manifest_path: pathlib.Path = MANIFEST) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"MANIFEST: {exc}"], {"meshes": 0, "textures": 0, "positive_gates": 0, "negative_gates": 0}
    root = manifest_path.parent
    meshes = manifest.get("meshes")
    textures = manifest.get("textures")
    positive = manifest.get("positive_gates")
    negative = manifest.get("negative_rejection_tests")
    counts = {"meshes": len(meshes) if isinstance(meshes, dict) else 0,
              "textures": len(textures) if isinstance(textures, dict) else 0,
              "positive_gates": len(positive) if isinstance(positive, list) else 0,
              "negative_gates": len(negative) if isinstance(negative, list) else 0}
    if not isinstance(meshes, dict) or not meshes:
        errors.append("manifest has no mesh fixtures")
        meshes = {}
    if not isinstance(textures, dict) or not textures:
        errors.append("manifest has no texture fixtures")
        textures = {}
    if not isinstance(positive, list) or not positive:
        errors.append("manifest has no positive gates")
        positive = []
    if not isinstance(negative, list) or not negative:
        errors.append("manifest has no negative controls")
        negative = []

    actual_meshes: dict[str, dict[str, Any]] = {}
    asset_dir = root / "assets"
    actual_obj_files = {p.resolve() for p in asset_dir.rglob("*.obj")} if asset_dir.is_dir() else set()
    actual_texture_files = {p.resolve() for p in asset_dir.rglob("*.png")} if asset_dir.is_dir() else set()
    counts["meshes"] = len(actual_obj_files)
    counts["textures"] = len(actual_texture_files)
    listed_mesh_files: set[pathlib.Path] = set()
    listed_texture_files: set[pathlib.Path] = set()
    for name, info in meshes.items():
        fp = (root / info.get("path", "")).resolve()
        if not fp.is_file():
            errors.append(f"MISSING mesh {name}: {fp}")
            continue
        listed_mesh_files.add(fp)
        try:
            actual = parse_obj(fp)
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"INVALID mesh {name}: {exc}")
            continue
        actual_meshes[name] = actual
        if sha256(fp) != str(info.get("sha256", "")).lower():
            errors.append(f"HASH MISMATCH mesh {name}")
        for field in ("vertices", "triangles"):
            if int(info.get(field, -1)) != actual[field]:
                errors.append(f"OBJ {field} mismatch {name}: actual={actual[field]} manifest={info.get(field)}")
        if "bounds_min" in info and info["bounds_min"] != actual["bounds"][0]:
            errors.append(f"OBJ bounds_min mismatch {name}: actual={actual['bounds'][0]}")
        if "bounds_max" in info and info["bounds_max"] != actual["bounds"][1]:
            errors.append(f"OBJ bounds_max mismatch {name}: actual={actual['bounds'][1]}")

    for name, info in textures.items():
        fp = (root / info.get("path", "")).resolve()
        if not fp.is_file():
            errors.append(f"MISSING texture {name}: {fp}")
        else:
            listed_texture_files.add(fp)
            if sha256(fp) != str(info.get("sha256", "")).lower():
                errors.append(f"TEXTURE HASH MISMATCH {name}")
    if actual_obj_files != listed_mesh_files:
        errors.append("OBJ fixture files on disk do not exactly match manifest coverage")
    if actual_texture_files != listed_texture_files:
        errors.append("PNG texture files on disk do not exactly match manifest coverage")

    # Require a separately identified Mustafar-derived fixture. Never pass by
    # falling back to the generic acceptance cube/room boxes.
    source = manifest.get("mustafar_source")
    if not isinstance(source, dict):
        errors.append("MISSING Mustafar source declaration; placeholder geometry is not accepted")
    else:
        name = source.get("mesh")
        info = meshes.get(name, {}) if isinstance(meshes, dict) else {}
        actual = actual_meshes.get(name)
        if not actual or not source.get("source_map") or int(source.get("source_brushes", 0)) <= 0:
            errors.append("Mustafar source is missing or lacks editable-source provenance; placeholder boxes are not accepted")
        else:
            cube_hash = meshes.get("bw_accept_cube", {}).get("sha256")
            if str(info.get("sha256", "")).lower() == str(cube_hash).lower():
                errors.append("Mustafar fixture aliases the generic cube placeholder")
            expected_obj = source.get("object_name")
            if expected_obj not in actual["objects"]:
                errors.append("Mustafar mesh object/provenance name is missing")
            min_vertices = int(source.get("minimum_vertices", 1))
            if actual["vertices"] < min_vertices:
                errors.append(f"Mustafar source mesh too small: {actual['vertices']} vertices < {min_vertices}")
        source_map_path = (root / str(source.get("source_map_path", ""))).resolve()
        if not source_map_path.is_relative_to(root) or not source_map_path.is_file():
            errors.append(f"MISSING editable Mustafar source map: {source_map_path}")
        else:
            try:
                source_text = source_map_path.read_text(encoding="utf-8-sig")
                source_brush_count = sum(1 for line in source_text.splitlines()
                                         if line.lstrip().startswith("// brush "))
                if not source_text.lstrip().startswith("iwmap"):
                    errors.append("Mustafar source map is not an editable Radiant .map")
                if sha256(source_map_path) != str(source.get("source_map_sha256", "")).lower():
                    errors.append("Mustafar editable source map hash mismatch")
                if source_brush_count <= 0 or source_brush_count != int(source.get("source_map_brush_count", -1)):
                    errors.append(f"Mustafar source map brush count mismatch: actual={source_brush_count}")
            except (OSError, UnicodeError) as exc:
                errors.append(f"Cannot read editable Mustafar source map: {exc}")

    # Seam is computed from parsed geometry, never the user-supplied report.
    seam = manifest.get("connected_room_seam", {})
    a = actual_meshes.get("bw_accept_room_a")
    b = actual_meshes.get("bw_accept_room_b")
    if a and b:
        axis = {"X": 0, "Y": 1, "Z": 2}.get(seam.get("axis"))
        if axis is None:
            errors.append("connected-room seam axis invalid")
        else:
            gap = abs(a["bounds"][1][axis] - b["bounds"][0][axis])
            if gap > float(seam.get("max_seam_gap_inches", -1)):
                errors.append(f"SEAM GAP TOO LARGE: {gap}")
            door = actual_meshes.get("bw_accept_door_ab")
            if door and not (door["bounds"][0][axis] <= a["bounds"][1][axis] <= door["bounds"][1][axis]):
                errors.append("door fixture does not intersect the connected-room seam")
    return errors, counts


def self_check(manifest_path: pathlib.Path = MANIFEST) -> int:
    errors, counts = inspect_suite(manifest_path)
    if errors:
        print("SELF_CHECK_FAIL:", "; ".join(errors))
        return 1
    print("SELF_CHECK_PASS: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    return 0


def prepare_run(output_path: pathlib.Path, manifest_path: pathlib.Path = MANIFEST) -> int:
    errors, _ = inspect_suite(manifest_path)
    if errors:
        print("RUN_PREPARE_FAIL:", "; ".join(errors))
        return 1
    challenge = {"schema": "blackwing_runtime_challenge/1", "run_id": str(uuid.uuid4()),
                 "nonce": secrets.token_urlsafe(32), "created_at_utc": datetime.now(timezone.utc).isoformat(),
                 "manifest_sha256": sha256(manifest_path)}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(challenge, indent=2) + "\n", encoding="utf-8")
    print(f"RUN_PREPARED: run_id={challenge['run_id']} challenge={output_path}")
    return 0


def _connected_path(graph: dict[str, Any]) -> bool:
    nodes = set(graph.get("nodes", []))
    start, goal = graph.get("start"), graph.get("goal")
    if start not in nodes or goal not in nodes:
        return False
    adjacency: dict[str, set[str]] = {n: set() for n in nodes}
    for edge in graph.get("edges", []):
        if not isinstance(edge, list) or len(edge) != 2 or edge[0] not in nodes or edge[1] not in nodes:
            return False
        adjacency[edge[0]].add(edge[1]); adjacency[edge[1]].add(edge[0])
    todo = deque([start]); seen = {start}
    while todo:
        current = todo.popleft()
        if current == goal:
            return True
        for nxt in adjacency[current] - seen:
            seen.add(nxt); todo.append(nxt)
    return False


def _gate_pass(gate_id: str, obs: dict[str, Any], manifest: dict[str, Any]) -> bool:
    textures = manifest["textures"]
    if gate_id == "REQ-EXT-01":
        hashes = obs.get("texture_hashes", {})
        spaces = obs.get("color_spaces", {})
        return (hashes.get("albedo_0x47") == textures["albedo_0x47"]["sha256"] and
                hashes.get("nog_0x48") == textures["nog_0x48"]["sha256"] and
                spaces.get("albedo_0x47") == "sRGB" and spaces.get("nog_0x48") == "Linear_UNORM" and
                set(obs.get("mount_events", [])) >= {"mount", "unmount"} and obs.get("wrong_hash_count") == 0)
    if gate_id == "REQ-EXT-02":
        mesh = manifest["meshes"]["bw_accept_cube"]
        return (obs.get("registered_name") == "bw_accept_cube" and obs.get("fallback_count") == 0 and
                obs.get("vertices") == mesh["vertices"] and obs.get("triangles") == mesh["triangles"] and
                int(obs.get("visible_pixel_count", 0)) > 0)
    if gate_id == "REQ-EXT-03":
        bindings = obs.get("texture_hashes", {})
        return (obs.get("material_name") == manifest["material_name"] and
                all(bindings.get(k) == textures[k]["sha256"] for k in textures) and
                obs.get("fallback_binding_count") == 0)
    if gate_id == "REQ-EXT-04":
        return (isinstance(obs.get("yaw_degrees"), (int, float)) and math.isfinite(obs["yaw_degrees"]) and
                int(obs.get("collision_samples", 0)) > 0 and
                obs.get("expected_hits") == obs.get("observed_hits") and
                obs.get("false_hits") == 0 and obs.get("misses") == 0)
    if gate_id == "REQ-EXT-05":
        return _connected_path(obs.get("navigation_graph", {}))
    if gate_id == "REQ-ROOM-03":
        return _connected_path(obs.get("navigation_graph", {})) and obs.get("door_state") == "open"
    if gate_id == "REQ-ROOM-01":
        ra, rb = obs.get("room_a_bounds"), obs.get("room_b_bounds")
        if not (isinstance(ra, dict) and isinstance(rb, dict)):
            return False
        seam = float(manifest["connected_room_seam"]["coordinate"])
        gap = abs(float(ra["max"][0]) - float(rb["min"][0]))
        return (abs(float(ra["max"][0]) - seam) <= 0.01 and
                abs(float(rb["min"][0]) - seam) <= 0.01 and gap <= 0.01 and
                int(obs.get("z_fighting_samples", -1)) == 0)
    if gate_id == "REQ-ROOM-02":
        n = int(obs.get("expected_samples", 0))
        return n > 0 and obs.get("closed_blocked_samples") == n and obs.get("open_passed_samples") == n
    if gate_id == "REQ-EXT-06":
        return False  # derived below from actual negative-control events
    return False


def _read_raw_evidence(report_path: pathlib.Path, report: dict[str, Any], challenge: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    raw = report.get("raw_evidence")
    if not isinstance(raw, dict) or not raw.get("path") or not raw.get("sha256"):
        return [], ["missing raw evidence file/hash"]
    path = (report_path.parent / raw["path"]).resolve()
    if not path.is_file():
        return [], [f"raw evidence file missing: {path}"]
    if sha256(path) != str(raw["sha256"]).lower():
        return [], ["raw evidence hash mismatch"]
    events: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"raw evidence line {line_no} invalid: {exc}"); continue
        if event.get("run_id") != challenge.get("run_id") or event.get("nonce") != challenge.get("nonce"):
            errors.append(f"raw evidence line {line_no} has wrong run nonce/id")
        events.append(event)
    if not events:
        errors.append("raw evidence log is empty")
    return events, errors


def grade(report_path: str, challenge_path: str, manifest_path: pathlib.Path = MANIFEST) -> int:
    report_file = pathlib.Path(report_path).resolve()
    errors, counts = inspect_suite(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        report = json.loads(report_file.read_text(encoding="utf-8-sig"))
        challenge = json.loads(pathlib.Path(challenge_path).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        print("LOADER_ACCEPTANCE_FAIL:", exc); return 1
    if errors:
        print("LOADER_ACCEPTANCE_FAIL: fixture integrity: " + "; ".join(errors)); return 1
    if challenge.get("manifest_sha256") != sha256(manifest_path):
        errors.append("challenge does not match current acceptance manifest")
    if report.get("run_id") != challenge.get("run_id") or report.get("run_nonce") != challenge.get("nonce"):
        errors.append("report does not match fresh per-run challenge nonce")
    if report.get("runtime_host") != "BO7" or report.get("runtime_kind") != "native" or report.get("mock_run") is True:
        errors.append("only a genuine BO7 native host report can pass; Godot/mock evidence is not accepted")
    events, raw_errors = _read_raw_evidence(report_file, report, challenge)
    errors.extend(raw_errors)
    if not events:
        print("LOADER_ACCEPTANCE_FAIL:", "; ".join(errors)); return 1
    by_id: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        by_id.setdefault(str(event.get("test_id", "")), []).append(event)
    failures: list[str] = []
    for gate in manifest["positive_gates"]:
        gate_id = gate["id"]
        if gate_id == "REQ-EXT-06":
            continue  # validation gate derives from all four negative-control observations below
        candidates = by_id.get(gate_id, [])
        if len(candidates) != 1 or not _gate_pass(gate_id, candidates[0].get("observed", {}), manifest):
            failures.append(f"{gate_id} ({gate['name']}): missing, duplicate or failed derived evidence")
    for test in manifest["negative_rejection_tests"]:
        candidates = by_id.get(test["id"], [])
        if len(candidates) != 1:
            failures.append(f"{test['id']}: missing or duplicate raw negative-control evidence")
            continue
        obs = candidates[0].get("observed", {})
        if (obs.get("attempted_input") != test["input"] or
                obs.get("outcome") != "REJECTED" or obs.get("reason") != test["expected_reason"]):
            failures.append(f"{test['id']}: negative control outcome/reason mismatch")
    if any(f.startswith("NEG-") for f in failures):
        failures.append("REQ-EXT-06: negative-control validation gate failed")
    for field, actual in counts.items():
        if field in report and report[field] != actual:
            failures.append(f"reported {field} count disagrees with files: {report[field]} != {actual}")
    expected_ids = {g["id"] for g in manifest["positive_gates"] if g["id"] != "REQ-EXT-06"} | {n["id"] for n in manifest["negative_rejection_tests"]}
    if set(by_id) != expected_ids:
        failures.append("raw evidence test IDs do not exactly match the manifest (missing or unexpected tests)")
    failures.extend(errors)
    if failures:
        print("LOADER_ACCEPTANCE_FAIL:", "; ".join(failures)); return 1
    print("LOADER_ACCEPTANCE_PASS: " + ", ".join(f"{k}={v}" for k, v in counts.items()) +
          "; gate outcomes derived from nonce-bound raw BO7 evidence")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-check", action="store_true")
    ap.add_argument("--prepare-run", help="Create a fresh per-run challenge JSON")
    ap.add_argument("--grade", help="Path to a runtime report JSON")
    ap.add_argument("--challenge", help="Challenge JSON created with --prepare-run")
    ap.add_argument("--manifest", default=str(MANIFEST))
    args = ap.parse_args()
    manifest_path = pathlib.Path(args.manifest).resolve()
    if args.prepare_run:
        sys.exit(prepare_run(pathlib.Path(args.prepare_run).resolve(), manifest_path))
    if args.grade:
        if not args.challenge:
            ap.error("--grade requires --challenge from --prepare-run")
        sys.exit(grade(args.grade, args.challenge, manifest_path))
    sys.exit(self_check(manifest_path))
