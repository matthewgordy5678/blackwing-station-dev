"""Playtest Center: discover and check unpacked own_map map builds (folders that hold a mod.json).

Rebuilt maps (for example E:\\zm_bo7_custom_ff\\_kino_package\\zm_theater) are not PLAYTEST_*.zip packages:
they have no files.json and no install.ps1, so the one-button install policy cannot admit them. This module
makes them visible in the launcher with exact, evidence-based reasons instead of leaving them invisible.

Checks (all read-only, nothing here touches BO7 or the game folder):
  * every path the manifest names exists (missing paths are listed; a wrong collision-tile name is repairable)
  * each world asset is not empty and, where Blackwing has a strict reader, is accepted by that reader
    (placeholders such as a 32-byte aipaths or the invented 'TACG' tacgraph are rejected by the readers)
  * collision tiles decode with the proven box codec (bo7_collision_boxes) and the body count is compared
    with other builds of the same map, so a rebuild that silently drops >90% of collision is flagged
  * route: a native own_map world needs zone admission. The registration audit
    (own_map_registration_check.authorized_path_audit) finds no signature-verifying authorized path, so the
    route is refused. That refusal is security policy, never "repairable", and there is no override.

repair_manifest() fixes only problems marked repairable (today: the collision-tile path), after a timestamped
backup of mod.json. It never edits map binaries and never weakens a check.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MOD_FOLDER_ROOTS = ("E:/zm_bo7_custom_ff",)
COLLAPSE_RATIO = 0.10          # a build with <10% of the best sibling's collision bodies is flagged
SKIP_DIRS = {"_build_cache", "_keep_1204", "__pycache__"}

ROUTE_REFUSAL = {
    "code": "independent_route_not_authorized",
    "detail": ("a native own_map world needs its zones admitted by the game; the registration audit found no "
               "signature-verifying authorized path (own_map relies on the publisher-signature exemption), "
               "so Blackwing will not load it"),
    "repairable": False,
}


def mod_folder_roots() -> list[Path]:
    env = os.environ.get("BW_MOD_FOLDER_ROOTS")
    raw = env.split(os.pathsep) if env else list(DEFAULT_MOD_FOLDER_ROOTS)
    out, seen = [], set()
    for item in raw:
        item = (item or "").strip()
        if not item:
            continue
        key = os.path.normcase(os.path.abspath(item))
        if key not in seen:
            seen.add(key)
            out.append(Path(item))
    return out


def find_mod_folders(root) -> list[Path]:
    """Folders directly under root, or one level deeper, that contain a map mod.json."""
    root = Path(root)
    found = []
    if not root.is_dir():
        return found
    try:
        children = sorted(p for p in root.iterdir() if p.is_dir() and p.name not in SKIP_DIRS)
    except OSError:
        return found
    for child in children:
        if (child / "mod.json").is_file():
            found.append(child)
            continue
        try:
            for grand in sorted(p for p in child.iterdir() if p.is_dir()):
                if (grand / "mod.json").is_file():
                    found.append(grand)
        except OSError:
            continue
    out = []
    for f in found:
        try:
            j = json.loads((f / "mod.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            out.append(f)          # unreadable manifests are still reported
            continue
        if isinstance(j, dict) and (j.get("type") == "map" or isinstance(j.get("map"), dict)):
            out.append(f)
    return out


def _strict_readers():
    readers = {}
    try:
        import newmap_codec_aipaths as A
        readers["aipaths"] = lambda b: A.read_aipaths(b, strict=True)
    except Exception:
        pass
    try:
        import newmap_codec_tacgraph as T
        readers["tacgraph"] = lambda b: T.parse(b, strict=True)
    except Exception:
        pass
    try:
        import newmap_codec_gfx_map_trzone as G
        readers["gfx_map_trzone"] = G.decode
    except Exception:
        pass
    return readers


def _collision(folder: Path) -> dict:
    tiles = sorted((folder / "map").glob("collisiontile_*.bin"))
    out = {"tiles": [], "total_bodies": 0, "errors": []}
    try:
        import bo7_collision_boxes as B
    except Exception as exc:  # noqa: BLE001
        out["errors"].append("box codec unavailable: %s" % exc)
        return out
    for t in tiles:
        try:
            n = len(B.decode(t.read_bytes()).get("bodies") or [])
            out["tiles"].append({"file": t.name, "bodies": n, "bytes": t.stat().st_size})
            out["total_bodies"] += n
        except Exception as exc:  # noqa: BLE001 - mesh tiles etc. are reported, not guessed
            out["tiles"].append({"file": t.name, "bodies": None, "bytes": t.stat().st_size})
            out["errors"].append("%s: %s" % (t.name, str(exc)[:120]))
    return out


def inspect_mod_folder(folder) -> dict:
    folder = Path(folder)
    entry = {"kind": "mod_folder", "path": str(folder), "build": folder.parent.name if folder.parent else "",
             "name": folder.name, "title": "", "version": "", "mtime": 0.0, "problems": [], "assets": [],
             "collision": {}, "scripts": [], "route": "independent_own_map", "status": "BLOCKED",
             "repairable": [], "playable": False}
    try:
        entry["mtime"] = (folder / "mod.json").stat().st_mtime
    except OSError:
        pass
    problems = entry["problems"]
    try:
        manifest = json.loads((folder / "mod.json").read_text(encoding="utf-8-sig"))
        if not isinstance(manifest, dict):
            raise ValueError("not an object")
    except (OSError, ValueError) as exc:
        problems.append({"code": "mod_json_unreadable", "detail": str(exc)[:160], "repairable": False})
        return entry
    entry["name"] = str(manifest.get("name") or folder.name)
    entry["title"] = str(manifest.get("display_name") or entry["name"])
    entry["version"] = str(manifest.get("version") or "")

    tiles_on_disk = sorted(p.name for p in (folder / "map").glob("collisiontile_*.bin"))
    readers = _strict_readers()
    for key, rel in sorted((manifest.get("map") or {}).items()):
        rels = rel if isinstance(rel, list) else [rel]
        for r in rels:
            p = folder / str(r).replace("\\", "/")
            row = {"asset": key, "path": str(r), "bytes": None, "state": "missing"}
            if not p.is_file():
                fixable = key == "collisiontile" and bool(tiles_on_disk)
                problems.append({"code": "manifest_path_missing", "asset": key,
                                 "detail": "mod.json map.%s names %s, which does not exist%s" % (
                                     key, r, " (tiles on disk: %s)" % ", ".join(tiles_on_disk[:4]) if fixable else ""),
                                 "repairable": fixable})
                entry["assets"].append(row)
                continue
            data = p.read_bytes()
            row["bytes"] = len(data)
            if not data:
                row["state"] = "empty"
                problems.append({"code": "empty_world_asset", "asset": key,
                                 "detail": "%s is 0 bytes" % r, "repairable": False})
            elif key in readers:
                try:
                    readers[key](data)
                    row["state"] = "accepted by strict reader"
                except Exception as exc:  # noqa: BLE001
                    row["state"] = "rejected by strict reader"
                    problems.append({"code": "placeholder_world_asset", "asset": key,
                                     "detail": "%s (%d bytes): %s" % (r, len(data), str(exc)[:160]),
                                     "repairable": False})
            else:
                row["state"] = "present (no strict reader yet)"
            entry["assets"].append(row)

    for s in ((manifest.get("assets") or {}).get("scripts") or []):
        ok = (folder / str(s)).is_file()
        entry["scripts"].append({"path": str(s), "present": ok})
        if not ok:
            problems.append({"code": "manifest_path_missing", "asset": "script",
                             "detail": "script %s does not exist" % s, "repairable": False})

    entry["collision"] = _collision(folder)
    if not entry["collision"]["tiles"]:
        problems.append({"code": "no_collision_tiles", "detail": "map/collisiontile_*.bin not found",
                         "repairable": False})
    problems.append(dict(ROUTE_REFUSAL))
    entry["repairable"] = [p for p in problems if p.get("repairable")]
    return entry


def compare_siblings(entries: list, key=None) -> list:
    """Flag builds whose collision collapsed compared with the best build of the same map.

    key(entry) groups builds (default: manifest name). Idempotent: earlier collapse flags are replaced."""
    key = key or (lambda e: e.get("name"))
    best = {}
    for e in entries:
        e["problems"] = [p for p in e.get("problems") or [] if p.get("code") != "collision_collapsed"]
        tot = (e.get("collision") or {}).get("total_bodies") or 0
        k = key(e)
        if tot >= best.get(k, (0, None))[0]:
            best[k] = (tot, e)
    for e in entries:
        tot = (e.get("collision") or {}).get("total_bodies") or 0
        top, other = best.get(key(e), (0, None))
        if top and tot < top * COLLAPSE_RATIO:
            e["problems"].insert(0, {
                "code": "collision_collapsed",
                "detail": "%d collision bodies vs %d in %s/%s (%.1f%%): do not use this build" % (
                    tot, top, other.get("build"), other.get("name"), 100.0 * tot / top),
                "repairable": False})
    return entries


def discover_mod_folders(roots=None, key=None) -> list:
    entries = []
    for r in (roots if roots is not None else mod_folder_roots()):
        for f in find_mod_folders(r):
            try:
                entries.append(inspect_mod_folder(f))
            except Exception as exc:  # noqa: BLE001 - discovery must never crash the window
                entries.append({"kind": "mod_folder", "path": str(f), "name": f.name, "title": f.name,
                                "build": f.parent.name, "status": "BLOCKED", "playable": False, "version": "",
                                "problems": [{"code": "inspect_error", "detail": str(exc)[:200],
                                              "repairable": False}],
                                "repairable": [], "assets": [], "collision": {}, "scripts": []})
    return compare_siblings(entries, key)


def summary(entry: dict, limit: int = 4) -> str:
    """One readable line, most important reasons first. The security refusal is always included."""
    order = {"collision_collapsed": 0, "manifest_path_missing": 1, "placeholder_world_asset": 2,
             "empty_world_asset": 3, "no_collision_tiles": 4, "mod_json_unreadable": 0, "inspect_error": 0}
    probs = [p for p in entry.get("problems") or [] if p.get("code") != ROUTE_REFUSAL["code"]]
    probs.sort(key=lambda p: order.get(p.get("code"), 9))
    seen, parts = set(), []
    for p in probs:
        code = p.get("code")
        if code in ("empty_world_asset", "placeholder_world_asset"):
            if code in seen:
                continue
            same = [str(q.get("asset") or "unnamed") for q in probs if q.get("code") == code]
            parts.append("%s world asset%s: %s" % ("empty" if code == "empty_world_asset" else "placeholder",
                                                    "s" if len(same) > 1 else "", ", ".join(same)))
        else:
            parts.append(p.get("detail") or code)
        seen.add(code)
        if len(parts) >= limit:
            break
    parts.append(ROUTE_REFUSAL["detail"])
    return "; ".join(parts) + "."


def repair_manifest(folder, dry_run=False) -> dict:
    """Fix only repairable manifest problems. Backs up mod.json first. Returns what changed."""
    folder = Path(folder)
    entry = inspect_mod_folder(folder)
    todo = [p for p in entry["problems"] if p.get("repairable")]
    if not todo:
        return {"ok": True, "changed": [], "message": "Nothing automatically repairable in %s." % folder}
    mj = folder / "mod.json"
    manifest = json.loads(mj.read_text(encoding="utf-8-sig"))
    tiles = sorted(p.name for p in (folder / "map").glob("collisiontile_*.bin"))
    changed = []
    for p in todo:
        if p.get("code") == "manifest_path_missing" and p.get("asset") == "collisiontile" and tiles:
            old = manifest["map"].get("collisiontile")
            # the builder's documented intent is "collisiontile is multiple files, reference first tile";
            # point at the first tile that really exists and list them all explicitly
            manifest["map"]["collisiontile"] = "map/" + tiles[0]
            manifest["map"]["collisiontiles"] = ["map/" + t for t in tiles]
            changed.append({"field": "map.collisiontile", "old": old, "new": manifest["map"]["collisiontile"],
                            "added": "map.collisiontiles (%d tiles)" % len(tiles)})
    if dry_run or not changed:
        return {"ok": True, "changed": changed, "dry_run": dry_run, "message": "%d change(s) planned." % len(changed)}
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = mj.with_name("mod.json.bak_" + stamp)
    shutil.copy2(mj, backup)
    tmp = mj.with_name("mod.json.tmp_" + stamp)
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(tmp, mj)
    after = inspect_mod_folder(folder)
    still = [p for p in after["problems"] if p.get("code") == "manifest_path_missing" and p.get("asset") == "collisiontile"]
    return {"ok": not still, "changed": changed, "backup": str(backup),
            "message": ("Repaired %s; backup %s. The security route refusal is unchanged." % (mj, backup.name))
            if not still else "Repair did not resolve the manifest path; restore from %s." % backup}
