"""Build source-backed extras for an exported Blackwing own-map package.

This extends the existing own-map/Map Maker workflow without editing the map
builder or its live-owned engine files. Quest coordinates are matched to the
collision-cleared, connected points in ``solid.json``. Generated portal and
trial locations are candidates only; this tool never certifies runtime use.

Example (offline):
  py -3.12 -I tools/own_map_extras_data.py --map-dir E:\\zm_bo7_custom_ff\\_own\\zm_harvest_feast \\
      --quest data/quests/harvest_remedy.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "own_maps"
SNAP_UNITS = 40.0
PORTAL_MIN_SEPARATION = 450.0
LOCAL_WINDOW = 320.0
MAX_TRIAL_CANDIDATES = 3
# NACHT-003 (Claude 6, 2026-12-07): per-map START snap only (quest-step snap stays SNAP_UNITS).
# Nacht's start is 49.94 from waypoint 46 (no wall in between, solid.json check). Kino is NOT listed on purpose
# (Claude 2 review 016: changing zm_theater extras would break the Kino session diff).
START_SNAP_BY_MAP = {"zm_prototype": 50.0}


def _vec3(value: Any, label: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        raise ValueError(f"{label} must contain x, y and z")
    try:
        out = [float(value[i]) for i in range(3)]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain numeric x, y and z") from exc
    if not all(math.isfinite(v) for v in out):
        raise ValueError(f"{label} contains a non-finite coordinate")
    return out


def _load_json(path: Path, label: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {label} {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{label} must be a JSON object")
    return data


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _graph(solid: dict[str, Any]) -> tuple[list[list[float]], list[list[int]]]:
    if solid.get("format") != "blackwing_solid_map":
        raise ValueError("solid.json format must be blackwing_solid_map")
    raw_points, raw_links = solid.get("points"), solid.get("links")
    if not isinstance(raw_points, list) or not raw_points:
        raise ValueError("solid.json has no waypoint points")
    if not isinstance(raw_links, list) or len(raw_links) != len(raw_points):
        raise ValueError("solid.json links must have one adjacency row per waypoint")
    points = [_vec3(p, f"solid point {i}") for i, p in enumerate(raw_points)]
    links: list[list[int]] = []
    for i, row in enumerate(raw_links):
        if not isinstance(row, list):
            raise ValueError(f"solid links row {i} must be an array")
        neighbors: list[int] = []
        for raw in row:
            if type(raw) is not int or raw < 0 or raw >= len(points) or raw == i:
                raise ValueError(f"solid links row {i} contains an invalid waypoint index")
            if raw not in neighbors:
                neighbors.append(raw)
        links.append(neighbors)
    # The producer emits undirected links. Fail closed if a hand-edited graph
    # is asymmetric: a one-way edge is not proof of a traversable connection.
    for i, row in enumerate(links):
        for j in row:
            if i not in links[j]:
                raise ValueError(f"solid graph has a one-way link {i} -> {j}")
    return points, links


def _distance(a: list[float], b: list[float]) -> float:
    return math.dist(a[:3], b[:3])


def _nearest(points: list[list[float]], candidates: set[int], target: list[float]) -> tuple[int, float] | None:
    if not candidates:
        return None
    idx = min(candidates, key=lambda i: (_distance(points[i], target), i))
    return idx, _distance(points[idx], target)


def _reachable(links: list[list[int]], starts: list[int]) -> set[int]:
    seen = set(starts)
    stack = list(starts)
    while stack:
        idx = stack.pop()
        for nxt in links[idx]:
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen


def _start_node(recipe: dict[str, Any], points: list[list[float]], snap_units: float) -> tuple[int, float, int] | None:
    main = _vec3(recipe.get("start"), "recipe.start")
    raw_starts = recipe.get("starts")
    starts = raw_starts if isinstance(raw_starts, list) and raw_starts else [main]
    choices = []
    for n, raw in enumerate(starts):
        p = _vec3(raw, f"recipe.starts[{n}]")
        hit = _nearest(points, set(range(len(points))), p)
        if hit and hit[1] <= snap_units:
            idx, snap = hit
            choices.append((_distance(p, main), snap, idx, n))
    if not choices:
        return None
    _main_distance, snap, idx, start_index = min(choices)
    return idx, snap, start_index


def _trial_candidates(points: list[list[float]], reachable: set[int], portal: list[float] | None) -> list[dict[str, Any]]:
    if portal is None:
        return []
    # Sparse spatial buckets keep the candidate scan practical for large maps
    # such as Origins (15k+ waypoints), instead of comparing every point with
    # every other point.
    buckets: dict[tuple[int, int, int], list[int]] = {}
    for idx in reachable:
        p = points[idx]
        key = (math.floor(p[0] / LOCAL_WINDOW), math.floor(p[1] / LOCAL_WINDOW), math.floor(p[2] / 40.0))
        buckets.setdefault(key, []).append(idx)

    def local_nodes(idx: int) -> list[int]:
        p = points[idx]
        bx, by, bz = (math.floor(p[0] / LOCAL_WINDOW), math.floor(p[1] / LOCAL_WINDOW), math.floor(p[2] / 40.0))
        out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in buckets.get((bx + dx, by + dy, bz + dz), ()):
                        q = points[j]
                        if j != idx and abs(q[2] - p[2]) <= 40.0 and abs(q[0] - p[0]) <= LOCAL_WINDOW \
                                and abs(q[1] - p[1]) <= LOCAL_WINDOW:
                            out.append(j)
        return out

    ranked = []
    for idx in reachable:
        p = points[idx]
        separation = math.dist(p[:2], portal[:2])
        if separation < PORTAL_MIN_SEPARATION:
            continue
        local = local_nodes(idx)
        quadrants = {(1 if points[j][0] >= p[0] else -1, 1 if points[j][1] >= p[1] else -1) for j in local}
        # This is only a density screen. It does not prove a 600-unit trial
        # arena; that remains visible as an explicit review requirement.
        if len(local) < 4 or len(quadrants) < 3:
            continue
        ranked.append((len(local), separation, -idx, idx))
    ranked.sort(reverse=True)
    out: list[dict[str, Any]] = []
    for _density, _separation, _neg_idx, idx in ranked:
        p = points[idx]
        if any(math.dist(p[:2], q["pos_bo3"][:2]) < 900.0 for q in out):
            continue
        local_count = len(local_nodes(idx))
        out.append({
            "id": f"trial_candidate_{len(out) + 1}",
            "pos_bo3": [round(v, 2) for v in p],
            "status": "generated_candidate_needs_room_review",
            "source": "reachable waypoint in solid.json",
            "local_waypoints_within_window": local_count,
            "arena_size_verified": False,
        })
        if len(out) >= MAX_TRIAL_CANDIDATES:
            break
    return out


def derive(recipe: dict[str, Any], solid: dict[str, Any], quest: dict[str, Any] | None = None,
           quest_source: str | None = None, snap_units: float = SNAP_UNITS) -> dict[str, Any]:
    """Return extras with source coordinates, connected waypoint matches and honest gaps."""
    if not math.isfinite(snap_units) or snap_units <= 0 or snap_units > SNAP_UNITS:
        raise ValueError(f"snap_units must be greater than 0 and no more than {SNAP_UNITS:g}")
    points, links = _graph(solid)
    steps_out: list[dict[str, Any]] = []
    unresolved: list[str] = []
    start_snap = START_SNAP_BY_MAP.get(recipe.get("map"), snap_units) if snap_units == SNAP_UNITS else snap_units
    start = _start_node(recipe, points, start_snap)
    if start is None:
        reachable: set[int] = set()
        portal = None
        source_starts = recipe.get("starts") if isinstance(recipe.get("starts"), list) and recipe.get("starts") else [recipe.get("start")]
        best_start = None
        for raw in source_starts:
            if raw is None:
                continue
            raw_pos = _vec3(raw, "recipe start candidate")
            hit = _nearest(points, set(range(len(points))), raw_pos)
            if hit and (best_start is None or hit[1] < best_start[1]):
                best_start = hit
        connectivity = {"status": "blocked_no_start_waypoint_within_snap_limit", "node_count": len(points),
                        "reachable_count": 0, "start_waypoint": None,
                        "nearest_start_waypoint": best_start[0] if best_start else None,
                        "nearest_start_distance": round(best_start[1], 3) if best_start else None,
                        "start_snap_limit": start_snap}
        unresolved.append("map start cannot be linked to a collision-cleared waypoint within the configured limit; no placements are emitted")
    else:
        start_idx, start_snap, start_index = start
        reachable = _reachable(links, [start_idx])
        portal = points[start_idx]
        connectivity = {"status": "offline_connected_component", "node_count": len(points),
                        "reachable_count": len(reachable), "start_waypoint": start_idx,
                        "source_start_index": start_index, "start_snap_distance": round(start_snap, 3)}

    if quest is not None:
        frame = quest.get("frame") or {}
        anchor = [0.0, 0.0, 0.0]
        if frame.get("mode") == "anchor" and frame.get("bo3_anchor") is not None:
            anchor = _vec3(frame["bo3_anchor"], "quest.frame.bo3_anchor")
        raw_steps = quest.get("steps")
        if not isinstance(raw_steps, list):
            raise ValueError("quest.steps must be an array")
        for n, row in enumerate(raw_steps):
            if not isinstance(row, dict):
                unresolved.append(f"quest step #{n + 1}: malformed row")
                continue
            try:
                raw_pos = _vec3(row.get("pos"), f"quest step {row.get('id', n + 1)} position")
            except ValueError as exc:
                steps_out.append({"id": row.get("id", f"step_{n + 1}"), "name": row.get("name", ""),
                                  "status": "unresolved_missing_source_position", "reason": str(exc),
                                  "source_file": quest_source})
                unresolved.append(f"{row.get('id', 'step_' + str(n + 1))}: no source position")
                continue
            bo3_pos = [raw_pos[i] + anchor[i] for i in range(3)]
            hit = _nearest(points, reachable, bo3_pos)
            step = {"id": row.get("id", f"step_{n + 1}"), "name": row.get("name", ""),
                    "trigger": row.get("trigger", ""), "source_pos": [round(v, 3) for v in raw_pos],
                    "bo3_pos": [round(v, 3) for v in bo3_pos], "source_file": quest_source}
            if hit and hit[1] <= snap_units:
                idx, distance = hit
                step.update({"status": "matched_reachable_waypoint", "pos_bo3": [round(v, 2) for v in points[idx]],
                             "waypoint_index": idx, "distance": round(distance, 3)})
            else:
                step.update({"status": "no_reachable_waypoint_within_limit",
                             "nearest_distance": round(hit[1], 3) if hit else None, "limit": snap_units})
                unresolved.append(f"{step['id']}: nearest reachable point is farther than {snap_units:g} units")
            steps_out.append(step)
    else:
        unresolved.append("no quest file supplied; no Easter egg step locations were emitted")

    portal_out = None
    if portal is not None:
        try:
            yaw = float(recipe.get("start_yaw", 0.0))
            if not math.isfinite(yaw):
                raise ValueError
        except (TypeError, ValueError):
            yaw = 0.0
            unresolved.append("recipe.start_yaw is invalid; portal candidate yaw defaults to 0 and needs review")
        portal_out = {"pos_bo3": [round(v, 2) for v in portal], "yaw": yaw,
                      "status": "generated_candidate_needs_visual_review",
                      "source": "nearest recipe.starts waypoint within 40 units; yaw copied from recipe.start_yaw"}
    else:
        unresolved.append("no portal candidate: no recipe start has a connected waypoint within 40 units")

    trial_places = _trial_candidates(points, reachable, portal)
    if not trial_places:
        unresolved.append("no trial candidate met connected-point density and portal separation checks")

    return {
        "schema": "blackwing_own_map_extras/1",
        "map": recipe.get("map", ""),
        "title": recipe.get("title", recipe.get("map", "")),
        "coordinate_space": "original BO3 map units",
        "certification": "offline_candidate_data_only",
        "sources": {"recipe": "recipe.json", "solid": "solid.json", "quest": quest_source,
                    "solid_sha256": None},
        "connectivity": connectivity,
        "portal": portal_out,
        "trial_places": trial_places,
        "relics": [],
        "relics_status": "not_emitted_without_map_specific_sourced_relic_rows",
        "ee_steps": steps_out,
        "unresolved": unresolved,
        "rules": {"waypoint_snap_limit": snap_units, "candidate_nodes_are_from_solid_points": True,
                  "generated_positions_are_not_live_verified": True,
                  "trial_arena_size": "not proven by local waypoint density"},
    }


def build_from_dir(map_dir: Path, quest_path: Path | None = None, snap_units: float = SNAP_UNITS) -> dict[str, Any]:
    recipe_path, solid_path = map_dir / "recipe.json", map_dir / "solid.json"
    recipe = _load_json(recipe_path, "recipe")
    solid = _load_json(solid_path, "solid")
    quest = _load_json(quest_path, "quest") if quest_path else None
    quest_source = quest_path.name if quest_path else None
    result = derive(recipe, solid, quest, quest_source, snap_units)
    result["sources"]["solid_sha256"] = _sha256(solid_path)
    if quest_path:
        result["sources"]["quest_sha256"] = _sha256(quest_path)
    return result


def validate_output_path(map_dir: Path, quest_path: Path | None, out_path: Path) -> Path:
    """Refuse outputs inside the source export or over a selected source file."""
    source_root = Path(map_dir).resolve()
    target = Path(out_path).resolve()
    source_files = {os.path.normcase(str((source_root / name).resolve())) for name in ("recipe.json", "solid.json")}
    if quest_path is not None:
        source_files.add(os.path.normcase(str(Path(quest_path).resolve())))
    target_key = os.path.normcase(str(target))
    try:
        inside_source = os.path.commonpath([target_key, os.path.normcase(str(source_root))]) == os.path.normcase(str(source_root))
    except ValueError:  # different drives
        inside_source = False
    if target_key in source_files or inside_source:
        raise ValueError("output must be outside the read-only source map and quest files")
    return target


def write_result(result: dict[str, Any], out_path: Path) -> Path | None:
    """Atomically write JSON; if replacing, preserve the old file in a timestamped backup."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if out_path.exists() and out_path.read_text(encoding="utf-8") == payload:
        return None
    backup = None
    if out_path.exists():
        from datetime import datetime
        backup = ROOT / "backups" / "own_map_extras_data" / datetime.now().strftime("%Y%m%d_%H%M%S") / out_path.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(out_path.read_bytes())
    fd, temp_name = tempfile.mkstemp(prefix=out_path.name + ".", suffix=".tmp", dir=out_path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as dst:
            dst.write(payload)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(temp_name, out_path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return backup


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--map-dir", required=True, type=Path, help="folder containing recipe.json and solid.json")
    ap.add_argument("--quest", type=Path, help="optional source quest JSON; no quest is guessed")
    ap.add_argument("--out", type=Path, help="output JSON (default: data/own_maps/<map>_extras.json)")
    ap.add_argument("--snap-units", type=float, default=SNAP_UNITS, help="maximum quest-step snap distance (default: 40)")
    ap.add_argument("--dry-run", action="store_true", help="print the result without writing files")
    args = ap.parse_args(argv)
    if not math.isfinite(args.snap_units) or args.snap_units <= 0 or args.snap_units > 40:
        ap.error("--snap-units must be greater than 0 and no more than 40")
    try:
        result = build_from_dir(args.map_dir, args.quest, args.snap_units)
    except ValueError as exc:
        ap.error(str(exc))
    if args.dry_run:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        out_path = args.out or (DEFAULT_OUT / f"{result['map']}_extras.json")
        try:
            out_path = validate_output_path(args.map_dir, args.quest, out_path)
        except ValueError as exc:
            ap.error(str(exc))
        backup = write_result(result, out_path)
        print(f"Wrote offline candidate data: {out_path}")
        print(f"Reachable waypoints: {result['connectivity']['reachable_count']}/{result['connectivity']['node_count']}")
        print(f"Quest steps matched: {sum(s.get('status') == 'matched_reachable_waypoint' for s in result['ee_steps'])}/{len(result['ee_steps'])}")
        print(f"Trial candidates: {len(result['trial_places'])}; arena size and live play remain unverified")
        print(f"Backup: {backup or 'not needed (new file or identical content)'}")
    for line in result["unresolved"]:
        print("UNRESOLVED: " + line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
