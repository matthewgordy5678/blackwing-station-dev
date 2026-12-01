"""Create an isolated, better-instrumented Barn collision draft for BO7 testing.

This is an offline staging utility. It copies a generated Barn GSC pack to a new
folder, moves its default anchor so the Barn player start lands at the observed
host start, and tags each wall tile with its source wall id for the self-test
report. It never installs or launches a mod and never overwrites an output.

Example:
  py -3 tools/upgrade_barn_wall_draft.py \
    --project ~/.abacusai-bot/session-home/bo7-loader-handoff/barn-kowakujo-draft/bw_barn_kowakujo_100clear_draft.json \
    --plan C:/BO7_Kronos/blackwing_bo7_prototype/data/maps/bw_barn_kowakujo_100clear_draft_plan.json \
    --gsc D:/zm_bo7_staging/mods/blackwing_import_bw_barn_kowakujo_100clear_draft/scripts/zm_blackwing_import_bw_barn_kowakujo_100clear_draft.gsc \
    --out D:/zm_bo7_staging/mods/blackwing_import_bw_barn_kowakujo_diag_v2b
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

OLD_KEY = "bw_barn_kowakujo_100clear_draft"
NEW_KEY = "bw_barn_kowakujo_diag_v2b"
OBSERVED_HOST_START = (-8034.0, -20981.0, 16.0)


def _fkey(value: str, digits: int = 4) -> float:
    return round(float(value), digits)


def _tile_key(cls: str, pos, ang, scale, flag):
    return (cls, *(_fkey(v, 1) for v in pos), *(_fkey(v) for v in ang), _fkey(scale), flag)


def _project_tiles(project, plan):
    anchor = project.get("anchor_bo3")
    if not isinstance(anchor, list) or len(anchor) != 3:
        raise ValueError("Project has no 3D anchor_bo3")
    result = {}
    for room in plan.get("rooms", []):
        for tile in room.get("tiles", []):
            pos = tile.get("pos")
            ang = tile.get("ang")
            if not isinstance(pos, list) or len(pos) != 3 or not isinstance(ang, list) or len(ang) != 3:
                raise ValueError("A plan tile has malformed position/angles")
            key = _tile_key(tile["cls"], [pos[i] - anchor[i] for i in range(3)], ang,
                            tile.get("scale", 1.0), tile["flag"])
            if key in result:
                raise ValueError("Tile key collision; refusing ambiguous source wall attribution")
            result[key] = tile.get("box", "-")
    return result


def _anchor_for_player_spawn(project):
    anchor = project["anchor_bo3"]
    starts = [p.get("pos") for p in project.get("player_spawns", [])]
    starts = [p for p in starts if isinstance(p, list) and len(p) == 3]
    if len(starts) != 1:
        raise ValueError(f"Expected one Barn player start, found {len(starts)}")
    relative = [starts[0][i] - anchor[i] for i in range(3)]
    return [round(OBSERVED_HOST_START[i] - relative[i]) for i in range(3)]


def _upgrade_rows(gsc: str, tile_map):
    row_re = re.compile(r'(?m)^(\s*r\[r\.size\] = ")([^"]*)(";\s*)$')
    changed = 0
    used = set()

    def replace(match):
        nonlocal changed
        raw = match.group(2)
        parts = raw.split("|")
        if len(parts) != 9:
            return match.group(0)
        try:
            key = _tile_key(parts[0], parts[1:4], parts[4:7], parts[7], parts[8])
        except (ValueError, TypeError):
            return match.group(0)
        if key not in tile_map:
            return match.group(0)
        box = tile_map[key]
        used.add(key)
        changed += 1
        return match.group(1) + raw + "|" + str(box) + match.group(3)

    updated = row_re.sub(replace, gsc)
    if changed != len(tile_map):
        raise ValueError(f"Tagged {changed} of {len(tile_map)} plan tiles; refusing partial attribution")
    return updated, changed


def build(project_path: Path, plan_path: Path, gsc_path: Path, out_dir: Path):
    project = json.loads(project_path.read_text(encoding="utf-8"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if project.get("map") != OLD_KEY:
        raise ValueError(f"Expected project map {OLD_KEY!r}")
    if out_dir.exists():
        raise FileExistsError(f"Refusing to overwrite {out_dir}")
    tile_map = _project_tiles(project, plan)
    if not tile_map or any(not box.startswith("e0_b") for box in tile_map.values()):
        raise ValueError("Expected non-empty Barn wall tile map with e0_b* source ids")
    gsc = gsc_path.read_text(encoding="utf-8")
    if OLD_KEY not in gsc or f'level.gp_{OLD_KEY}_a = "-8034 -20981 16";' not in gsc:
        raise ValueError("Source GSC identity/default anchor differs from the reviewed draft")

    new_anchor = _anchor_for_player_spawn(project)
    gsc, tiles_tagged = _upgrade_rows(gsc, tile_map)
    old_spawn = f'    level.gp_{OLD_KEY}_m.gp_flag = level.gp_{OLD_KEY}_f[8];'
    new_spawn = (old_spawn + f'\n    if (level.gp_{OLD_KEY}_f.size > 9)\n    {{\n'
                 f'        level.gp_{OLD_KEY}_m.gp_box = level.gp_{OLD_KEY}_f[9];\n    }}')
    if gsc.count(old_spawn) != 1:
        raise ValueError("Could not locate the generated tile metadata assignment")
    gsc = gsc.replace(old_spawn, new_spawn)

    stx = f'    level.gp_{OLD_KEY}_stx = level.gp_{OLD_KEY}_stx + " [" + level.gp_{OLD_KEY}_te.gp_cls'
    stx_pos = gsc.find(stx)
    if stx_pos < 0:
        raise ValueError("Could not locate the self-test tile summary")
    stx_line_end = gsc.find("\n", stx_pos)
    diagnostic = (f'    if (isdefined(level.gp_{OLD_KEY}_te.gp_box))\n    {{\n'
                  f'        level.gp_{OLD_KEY}_stx = level.gp_{OLD_KEY}_stx + " <source wall " + level.gp_{OLD_KEY}_te.gp_box + ">";\n'
                  "    }\n")
    gsc = gsc[:stx_line_end + 1] + diagnostic + gsc[stx_line_end + 1:]

    old_anchor = f'level.gp_{OLD_KEY}_a = "-8034 -20981 16";'
    new_anchor_line = f'level.gp_{OLD_KEY}_a = "{new_anchor[0]} {new_anchor[1]} {new_anchor[2]}";'
    if gsc.count(old_anchor) != 1:
        raise ValueError("Could not locate the reviewed default anchor")
    gsc = gsc.replace(old_anchor, new_anchor_line)
    gsc = gsc.replace(OLD_KEY, NEW_KEY)

    out_dir.mkdir(parents=True)
    out_scripts = out_dir / "scripts"
    out_scripts.mkdir(parents=True)
    out_gsc = out_scripts / f"zm_blackwing_import_{NEW_KEY}.gsc"
    out_gsc.write_text(gsc, encoding="utf-8", newline="\n")

    mod = json.loads((gsc_path.parent.parent / "mod.json").read_text(encoding="utf-8"))
    mod["name"] = "Blackwing Imported Map: Barn Kowakujo · wall diagnostic v2"
    mod["version"] = "0.2"
    mod["description"] = ("Isolated diagnostic copy. OFF unless the new test is explicitly enabled. "
                          "Re-anchored to put the Barn player start at the observed host start; per-wall self-test "
                          "records include source wall IDs. Not installed.")
    (out_dir / "mod.json").write_text(json.dumps(mod, indent=4) + "\n", encoding="utf-8")

    notes = f"""# Barn wall diagnostic V2 (staged only)

Generated from the reviewed Barn Kowakujo draft. The original draft and its
staged pack were left unchanged.

- New unique pack key: `{NEW_KEY}`.
- `anchor_bo3`: {project['anchor_bo3']}.
- Observed host start: {OBSERVED_HOST_START}.
- Default anchor: {new_anchor}. This places the source player-start point at
  the observed host start and moves the Barn into the nearby surveyed area.
- Per-wall diagnostic: all {tiles_tagged} emitted tile rows now carry the
  source wall ID (`e0_b37`, etc.). The self-test's existing tile detail line
  includes that ID for each tested result.
- The collision tile sizes and positions were not changed. Do not treat this
  as a wall fix: the next run should identify which source sections fail.
- OFFLINE staging only. Nothing was copied to Kronos, launched, or tested in
  game. Preserve the current in-game maps v10 and keep the test opt-in.
- To enable only this pack later: `geo_{NEW_KEY} 1`; run the self-test with
  `geo_{NEW_KEY}_selftest 1` (or its matching `geo_imp_cfg` settings keys).

For Claude: build/load only after the owner frees the screen. Compare each
`selftest_walls` entry's source wall ID, class, center, ground clearance, and
push/control distances. Confirm the recorded anchor and all 81 tiles loaded
before interpreting pass/fail.
"""
    (out_dir / "WALL_DIAGNOSTIC_V2.md").write_text(notes, encoding="utf-8")
    return {"output": str(out_dir), "script": str(out_gsc), "tiles_tagged": tiles_tagged,
            "anchor": new_anchor, "source_wall_ids": sorted(set(tile_map.values()))}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", type=Path, required=True, help="private Barn source project JSON")
    ap.add_argument("--plan", type=Path, required=True, help="saved derived plan with tile-to-wall ids")
    ap.add_argument("--gsc", type=Path, required=True, help="currently staged generated Barn GSC")
    ap.add_argument("--out", type=Path, required=True, help="new staging folder; must not exist")
    args = ap.parse_args()
    try:
        result = build(args.project.resolve(strict=True), args.plan.resolve(strict=True),
                       args.gsc.resolve(strict=True), args.out.resolve())
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        ap.exit(2, f"Cannot create Barn diagnostic draft: {exc}\n")
    print(json.dumps(result, indent=2))
    print("Diagnostic staging only; it does not fix or prove wall collision.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
