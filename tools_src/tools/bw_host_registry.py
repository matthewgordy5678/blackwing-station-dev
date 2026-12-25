"""host_map_registry.json: every map has a place of its own in the game. The owner's rules of 2026-12-24.

    py bw_host_registry.py [host_map_registry.json]             is the list right?

validate_registry()    what is wrong in the list, [] = nothing
check_before_build()   (allowed, message, ids): the same source game + map + mode is a rebuild of its own place, anything else may take no id that is taken
stamp_last_built()     after a clean build: the time in UTC, and the line itself if the map is new. A line of another map is never overwritten"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

UNIQUE_FIELDS = ("host_map_id", "zone_prefix", "worldspawn_id")
KEY = ("source_game", "source_map", "mode")
MODES = ("zombies", "extinction_preservation", "extinction_to_zombies", "bounty_hunter", "ewok_hunt")      # one map may stand in the list once for each of them
SHAPE = {"host_map_id": r"zm_bw_[a-z0-9]+(?:_[a-z0-9]+)*", "zone_prefix": r"zone_bw_[a-z0-9]+(?:_[a-z0-9]+)*_", "worldspawn_id": r"ws_bw_[a-z0-9]+(?:_[a-z0-9]+)*"}      # no map of BO7 is called like this


def read(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list) or not all(isinstance(e, dict) for e in data["entries"]):
        raise ValueError("%s is no list of maps" % path)
    return data


def write(path: str | Path, data: dict) -> None:
    """whole or not at all"""
    new = str(path) + ".new"
    with open(new, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(new, path)


def key_of(entry: dict) -> tuple:
    return tuple(entry.get(k, "") for k in KEY)


def row_errors(entries: list) -> list[str]:
    errors, keys = [], set()
    seen = {f: {} for f in (*UNIQUE_FIELDS, "output_folder")}
    for i, e in enumerate(entries):
        key = key_of(e)
        if key in keys:
            errors.append("[Row %d] Duplicate build key (source_game, source_map, mode): %s" % (i, key))
        keys.add(key)
        if e.get("mode") not in MODES:
            errors.append("[Row %d] mode='%s' is not known (there are: %s)" % (i, e.get("mode"), ", ".join(MODES)))
        for f in seen:
            v = e.get(f)
            if not v or not isinstance(v, str):
                errors.append("[Row %d] Missing required field '%s' for %s" % (i, f, key))
                continue
            if f in SHAPE and not re.fullmatch(SHAPE[f], v):
                errors.append("[Row %d] %s='%s' is no name of its own (%s)" % (i, f, v, SHAPE[f]))
            w = v.replace("\\", "/").rstrip("/").lower()         # Windows sees no difference between A and a
            if w in seen[f]:
                errors.append("[Row %d] Duplicate %s='%s': already claimed by %s (conflict with %s)" % (i, f, v, seen[f][w], key))
            else:
                seen[f][w] = key
    return errors


def mode_ids(entry: dict, mode: str) -> dict:
    """the ids of the same map in another mode: naboo -> zm_bw_naboo_bounty. The line it comes from keeps its own"""
    if mode not in MODES:
        raise ValueError("mode %r is not known" % mode)
    if mode == entry["mode"]:
        return {f: entry[f] for f in UNIQUE_FIELDS}
    tail = {"bounty_hunter": "bounty", "ewok_hunt": "ewok"}.get(mode, mode)
    return {"host_map_id": "%s_%s" % (entry["host_map_id"], tail), "zone_prefix": "%s%s_" % (entry["zone_prefix"], tail), "worldspawn_id": "%s_%s" % (entry["worldspawn_id"], tail)}


def validate_registry(path: str | Path) -> list[str]:
    try:
        return row_errors(read(path)["entries"])
    except (OSError, ValueError) as e:
        return ["the list can not be read: %s" % e]


def _make_unique_id(base: str, used: set, field: str) -> str:
    """_2, _3, ... until nobody has it; a zone prefix keeps its last _"""
    if base.lower() not in used:
        return base
    tail = "_" if field == "zone_prefix" else ""
    stem, n = base.rstrip("_") if tail else base, 2
    while ("%s_%d%s" % (stem, n, tail)).lower() in used:
        n += 1
    return "%s_%d%s" % (stem, n, tail)


def check_before_build(path: str | Path, source_game: str, source_map: str, mode: str, host_map_id: str, zone_prefix: str, worldspawn_id: str,
                       auto_resolve: bool = False) -> tuple[bool, str, dict]:
    ids = {"host_map_id": host_map_id, "zone_prefix": zone_prefix, "worldspawn_id": worldspawn_id}
    if mode not in MODES:
        return False, "mode %r is not known (there are: %s)" % (mode, ", ".join(MODES)), ids
    errors = validate_registry(path) if os.path.isfile(path) else []
    if errors:
        return False, "Registry validation failed:\n" + "\n".join(errors), ids
    entries = read(path)["entries"] if os.path.isfile(path) else []
    key = (source_game, source_map, mode)
    for e in entries:
        if key_of(e) == key:
            for f in UNIQUE_FIELDS:
                if e[f] != ids[f]:
                    return False, "Rebuild mismatch for %s: expected %s='%s', got '%s'" % (key, f, e[f], ids[f]), ids
            return True, "Safe rebuild matched existing slot: %s" % host_map_id, ids
    used = {f: {e[f].lower() for e in entries} for f in UNIQUE_FIELDS}
    conflicts = [f for f in UNIQUE_FIELDS if ids[f].lower() in used[f]]
    if conflicts and not auto_resolve:
        who = next(e for e in entries for f in conflicts if e[f].lower() == ids[f].lower())
        return False, "ID conflict on %s for %s: %s belongs to %s (pass --auto-resolve to get a number behind the name)" % (", ".join(conflicts), key, ids[conflicts[0]], key_of(who)), ids
    for f in conflicts:
        ids[f] = _make_unique_id(ids[f], used[f], f)
    bad = [f for f in UNIQUE_FIELDS if not re.fullmatch(SHAPE[f], ids[f])]
    if bad:
        return False, "not a name of its own: " + ", ".join("%s='%s'" % (f, ids[f]) for f in bad), ids
    return True, "Auto-resolved conflicts on %s -> %s" % (conflicts, ids) if conflicts else "New standalone slot approved: %s" % ids["host_map_id"], ids


def stamp_last_built(path: str | Path, source_game: str, source_map: str, mode: str, resolved_ids: dict, display_name: str | None = None, host_stripped: bool = True, **more) -> str:
    """-> the time. more = further fields of the line (output_folder, source_file, ...)"""
    ok, message, ids = check_before_build(path, source_game, source_map, mode, **{f: resolved_ids[f] for f in UNIQUE_FIELDS})
    if not ok:
        raise ValueError(message)
    data = read(path) if os.path.isfile(path) else {"schema_version": "1.0", "pipeline": "blackwing-station-bo7", "auto_resolve_conflicts": False, "entries": []}
    e = next((e for e in data["entries"] if key_of(e) == (source_game, source_map, mode)), None)
    if e is None:
        e = {"source_game": source_game, "source_map": source_map, "display_name": display_name or source_map, **ids, "mode": mode, "output_folder": "exports/maps/" + ids["host_map_id"]}
        data["entries"].append(e)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    e.update(more, host_stripped=host_stripped, last_built=now)
    errors = row_errors(data["entries"])
    if errors:
        raise ValueError("\n".join(errors))
    write(path, data)
    return now


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else "host_map_registry.json"
    errs = validate_registry(p)
    print("\n".join(errs) or "%s: %d maps, every one has its own place" % (p, len(read(p)["entries"])))
    sys.exit(bool(errs))
