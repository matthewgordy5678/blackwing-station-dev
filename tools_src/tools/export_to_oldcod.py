r"""export_to_oldcod.py - Map Maker project -> World at War (T4) / Black Ops 1 (T5) Radiant map (Target: WaW / BO1).

The layout is built exactly as the BO3 target builds it (tools\export_to_bo3.export: floors, walls, zones, riser /
dog spawn structs, player spawns, doors + slabs, wall-buys, perks, box, PaP, power, props, pads) and then converted to
the T4 / T5 Radiant text by tools\port_bo3_map_oldcod.Conv (one converter for the map port and this target):
spawn structs -> zombie actor spawners, stock perks -> the game's zombie_vending trigger + machine, custom perks ->
"bw_perk_machine" structs (the Blackwing perk script's buy spots), wall-buys -> "weapon_upgrade" triggers with the
game's gun, the box -> the game's treasure chest prefab + "bw_box_spot", T7-only keys / volumes dropped.

    py -3.12 tools\export_to_oldcod.py <project key or .json> --game waw|bo1|both [--kind map|prefab]

Output: D:\zm_bo7_staging\<game>_export\maps\<key>\  (map_source\<name>.map, zone_links.gsc, README.md, report json)
UNVERIFIED: WaW / BO1 and their Mod Tools are not installed on this PC. Offline only; never runs a linker or Radiant.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402
import port_bo3_map_oldcod as PORT  # noqa: E402

README = """# {name} - Map Maker export for {game_title}

Source project `{src}` ({title}). Written by `tools/export_to_oldcod.py` ({stamp}).

STATUS: {verified}

## Files
- `map_source/{name}.map` - Radiant {kind} (iwmap 4, T4/T5 face format). Coordinates = the Map Maker's (BO3 units:
  the same unit scale in T4/T5).
- `zone_links.gsc` - add_adjacent_zone lines (doors + touching rooms) for maps\\{name}.gsc
- `export_report.json` - counts, what was remapped / dropped

## Counts
{counts}

## Finish in {short} Radiant
1. Copy `map_source\\{name}.map` to `<{short} root>\\map_source\\` ({kind_step}).
2. Walls / floors use placeholder materials (owner materials keep their names, T7 stock ones became caulk): retexture
   with {short} materials.
3. Zombies: one {spawner} actor spawner per Map Maker zombie spawn (risers: {riser}). Place path nodes over every
   floor (T4/T5 zombies walk on path nodes, not a navmesh), then compile paths.
4. Perks: stock perks of {short} became zombie_vending triggers + the machine model; every other perk spot is a
   "bw_perk_machine" struct - install ..\\..\\perks (Perk Maker, Target {short}) to sell the Blackwing perks there.
5. Box / rounds: ..\\..\\box_rounds (Mystery Box list + round settings) if wanted.
6. Lights, sky, sun: add them (only the T4/T5 sun keys are set on worldspawn).
7. Compile BSP + lights + paths, build the fast file ({zone}).

## Notes
{notes}
"""


def build_args(path, kind):
    import export_to_bo3
    return export_to_bo3.build_parser().parse_args([path, "--kind", kind])


def export(project, game, kind="map", out=None, log=print):
    import export_to_bo3
    game = OT.norm_game(game)
    proj, src = export_to_bo3.load_project(project)
    key = re.sub(r"[^A-Za-z0-9_]", "_", os.path.splitext(os.path.basename(src))[0])
    name = ("zm_bw_" + key) if kind == "map" else key
    args = build_args(src, "map")      # always the whole map: the T4/T5 prefab is the same text without spawners
    # props placed from the Asset Hub browser for this game carry "<game>_model" (waw_model / bo1_model): written as
    # this game's misc_model directly, not through the BO3 name pass
    gkey = game + "_model"
    own_props = [p for p in proj.get("props", []) if p.get(gkey)]
    proj = dict(proj, props=[p for p in proj.get("props", []) if not p.get(gkey)])
    W, notes, side, _gsc, _bounds, _pd = export_to_bo3.export(proj, key, args)
    t7 = W.text()
    mm = OT.model_map(game)
    conv = PORT.Conv(game, mm=mm, owner_models=PORT.owner_model_index())
    conv.run(PORT.parse(t7))
    for p in own_props:
        keys = [("classname", "misc_model"), ("model", p[gkey]), ("origin", PORT.fvec(p.get("pos", (0, 0, 0)))),
                ("angles", "0 %s 0" % PORT.fmt(p.get("yaw", 0) or 0))]
        if abs(float(p.get("scale", 1.0) or 1.0) - 1.0) > 1e-3:
            keys.append(("modelscale", PORT.fmt(p["scale"])))
        conv.ent(keys)
        conv.count("props_" + gkey)
    if kind == "prefab":
        conv.out = [o for o in conv.out if not dict(o[0]).get("classname", "").startswith("actor_")]
    new = conv.text()
    out = out or OT.out_dir(game, os.path.join("maps", key))
    map_path = OT.write_text(os.path.join(out, "map_source", name + ".map"), new)
    probs, ents = PORT.validate_old(new)
    links = [(l["a"], l["b"], l["flag"], l["why"]) for l in side.get("zone_links", [])]
    OT.write_text(os.path.join(out, "zone_links.gsc"), PORT.zone_links_old(game, links, side.get("start_zone", "start_zone"), mm))
    rep = dict(conv.rep)
    rep.update({"source": src, "map": map_path, "validation": probs or "ok", "kind": kind, "bo3_stage_counts": W.stats})
    OT.write_json(os.path.join(out, "export_report.json"), rep)
    E = mm["entities"]
    OT.write_text(os.path.join(out, "README.md"), README.format(
        name=name, game_title=OT.GAME_TITLE[game], src=src, title=proj.get("title") or key, stamp=OT.stamp(),
        verified=OT.verified_label(game), kind="map" if kind == "map" else "prefab",
        counts="\n".join("- %s: %d" % kv for kv in sorted(rep["counts"].items())), short=OT.TARGET_NAMES[game],
        kind_step="open it" if kind == "map" else "a prefab: Radiant > place prefab, origin 0 0 0",
        spawner=E["zombie_spawner_class"], riser=E["riser_key"], zone=mm["zone_file"],
        notes="\n".join("- " + n for n in notes + rep["notes"] + ["Validation: " + ("ok" if not probs else "; ".join(probs))])),
        crlf=False)
    log("[export_to_oldcod] %s %s (%s): %s - %s" % (game, key, kind, map_path, "valid" if not probs else probs))
    return {"ok": not probs, "game": game, "key": key, "kind": kind, "map": map_path, "out_dir": out, "problems": probs,
            "counts": rep["counts"], "verified": OT.verified_label(game)}


def run(argv=None, log=print):
    ap = argparse.ArgumentParser(description="Map Maker project -> WaW / BO1 Radiant map")
    ap.add_argument("project", nargs="+")
    ap.add_argument("--game", required=True, help="waw / bo1 / both")
    ap.add_argument("--kind", choices=("map", "prefab"), default="map")
    a = ap.parse_args(argv)
    games = OT.GAMES if a.game == "both" else (OT.norm_game(a.game),)
    return [export(p, g, a.kind, log=log) for p in a.project for g in games]


def main(argv=None):
    res = run(argv)
    print("RESULT " + json.dumps(res))
    return 0 if all(r["ok"] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())
