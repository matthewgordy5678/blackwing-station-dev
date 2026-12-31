"""bw_mount_catalog.py - fills "asset_bindings" of mount_manifest.json with what Blackwing really has converted, per game.
Only Blackwing's own lists are read (Armory, operator menu, map registry); game folders are not opened. Nothing is guessed: a gun, operator or
map whose game is not known, or is not one of the Game Mounts, is left out and counted. HUDs: none converted, so none listed.
"state" says how far each one is; "in_game" = its files are in the game folder, not that it was played.
py -3.12 tools/bw_mount_catalog.py [--write]   (without --write it only shows the numbers)"""
import json, re, sys
from collections import Counter
from pathlib import Path
import bw_game_mounts as M

BASE, BY = Path(__file__).resolve().parents[1], "bw_mount_catalog"
GUN_PREFIX = {"t4": "waw", "t5": "bo1", "t6": "bo2", "t7": "bo3", "t8": "bo4", "iw6": "ghosts"}
MAP_GAME = {**{game: game for game in M.GAMES}, "iw6": "ghosts"}
OPERATOR_SOURCE = (("Call of Duty: Ghosts", "ghosts"), ("Black Ops III", "bo3"))
GUN_STATE = {"in": "in_game", "out": "built_not_listed", "packoff": "pack_off", "ready": "built", "converted": "converted"}


def row(kind, game, asset, name, slot, state):
    return {"kind": kind, "source_game": game, "asset_id": asset, "name": name, "target_slot": slot, "state": state, "by": BY}


def guns(rows):
    out, left = [], 0
    for g in rows:
        game = "bo3" if "Original Black Ops 3 model" in g.get("about", "") else GUN_PREFIX.get(g["key"].split("_")[0]) if "Converted by you" in g.get("about", "") else None
        if game and g["state"] in GUN_STATE: out.append(row("weapon", game, g["key"], g["name"], "weapon:" + g["key"], GUN_STATE[g["state"]]))
        else: left += 1
    return out, left


def operators(lua):
    out, left = [], 0
    for line in lua.splitlines():
        m = re.search(r'\{ idx=(\d+), name="([^"]+)"', line)
        if not m: continue
        s = re.search(r'source="([^"]*)', line); game = next((g for t, g in OPERATOR_SOURCE if s and s[1].startswith(t)), None)
        if game: out.append(row("operator", game, "%s %s" % m.groups(), m[2], "operator:" + m[1], "in_game"))
        else: left += 1
    return out, left


def maps(entries, base):
    """base=None is the launcher's fast, registry-only view. It never probes export drives."""
    out, left = [], 0
    for e in entries:
        game = MAP_GAME.get(str(e.get("source_game"))) if isinstance(e, dict) else None
        key = e.get("host_map_id") if game else None
        if not isinstance(key, str) or not key.strip():
            left += 1
            continue
        folder = e.get("output_folder")
        exported = base is not None and isinstance(folder, str) and folder and (Path(base) / folder).is_dir()
        out.append(row("map", game, key, e.get("display_name") or key, "map:" + key,
                       "exported" if exported else "registered_only"))
    return out, left


def collect():
    import bw_armory_core as A
    arm = A.Armory(); g = guns(arm.refresh())
    if arm.problem: raise OSError("Armory: %s" % arm.problem)
    menu = Path("C:/BO7 Kronos/cod25/kronos/mods/blackwing_menu/lua/blackwing_heroes_data_post.lua").read_text(encoding="utf-8-sig")
    reg = json.loads((BASE / "data/host_map_registry.json").read_text(encoding="utf-8-sig"))["entries"]
    parts = g, operators(menu), maps(reg, BASE)
    return [r for rows, _ in parts for r in rows], sum(n for _, n in parts)


def merge(old, new):
    """own old rows go, rows made by hand stay and win their slot"""
    hand = [b for b in old if isinstance(b, dict) and b.get("by") != BY]
    taken = {str(b.get("target_slot", "")).strip().casefold() for b in hand}
    return hand + [b for b in new if b["target_slot"].strip().casefold() not in taken]


def write(base, new):
    path = Path(base) / "mount_manifest.json"
    config = M.read_json(Path(base) / "launcher_config.json", {})
    M.check_output(base, path, config)
    m = M.read_json(path) if path.exists() else M.build_manifest(config)
    if m is None or not isinstance(m.get("asset_bindings", []), list) or not all(isinstance(b, dict) for b in m.get("asset_bindings", [])):
        raise ValueError("mount_manifest.json can not be read; it stays as it is")
    m["asset_bindings"] = merge(m.get("asset_bindings", []), new); m["bindings_at"] = M.now()
    bad = M.check_bindings(m["asset_bindings"])
    if bad: raise ValueError("; ".join(bad[:5]))
    return M._write_json(path, m)


if __name__ == "__main__":
    rows, left = collect()
    for (game, kind), n in sorted(Counter((r["source_game"], r["kind"]) for r in rows).items()): print("%-7s %-9s %d" % (game, kind, n))
    print("states:", dict(Counter(r["kind"] + " " + r["state"] for r in rows)), "| left out:", left)
    if "--write" in sys.argv: print("wrote", write(BASE, rows))
