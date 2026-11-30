# bo3_map_to_bo7.py: BO3 zombies map to BO7 (Kronos), as spawned BO7 props

One CLI turns a BO3 map export into a single, self-contained Kronos GSC that rebuilds the map from BO7 models
that already load on a chosen BO7 zombies map. It adds no new models or textures and makes no calls into other
mod files.

```
python -I tools\bo3_map_to_bo7.py --map <blackwing|mustafar|harvest_feast|path to export folder>
       [--bo7map zm_sat_hornet] [--rooms auto|room1,room2,...] [--budget 350] [--out <gsc>] [--name key] [--title "Name"]
       [--no-compile]
```

| preset | BO7 base map | why | rooms |
|---|---|---|---|
| `mustafar` | `zm_sat_hornet` (Kowakujo) | same as before: volcano/rock, and the floor plan was tested there | the fixed 12-room list (landing pad to control02 and lava hall) |
| `blackwing` | `zm_sat_ruby` | sci-fi interior: machines, pipes, wires, server consoles and lab tech all load there | auto (16 rooms: spawn bay, armory, vault, power room, main hallway, mid hub, hangar with PaP, detention) |
| `harvest_feast` | `zm_sat_firefly` | farm and village: hay bales, wood barrels, wheelbarrows, baskets, benches, corn and lanterns load there | auto (14 rooms: square, longhouse, kitchen, chapel, fields, mill, barn, smokehouse) |

Each run writes these files:
- `cod25\kronos\mods\blackwing_rooms\scripts\zm_blackwing_<key>.gsc`, the loader. The file header lists the layer
  counts, the rooms and the row formats.
- `blackwing_bo7_prototype\<key>_layout.png`, a top-down plan: rooms, floor tiles, posts, doors, machines and zombie spots.
- `blackwing_bo7_prototype\data\<key>_layer2_plan.json`, with `model_map` (every BO3 model in the map mapped to its
  closest BO7 model, or null, plus the reason) and `placements` (every model instance in the chosen rooms).
- A compile check with `acts.exe gscc`. It prints OK or FAILED. Set `BO3BO7_COMPILE_DIR` to choose where the
  `.gscc` goes; the default is `%TEMP%\bo3_map_to_bo7`.

## In-game dvars (key = mustafar / blackwing / harvest_feast)

| dvar | what |
|---|---|
| `bw_<key> 1` | layer 1, the floor plan: corrugated-metal tiles at the real room sizes, plus edge posts |
| `bw_<key>_marks 1` | look-only markers for the start, perks, wall-buys, box, PaP, power and doors |
| `bw_<key>_props 1` | layer 2, look-alike props |
| `bw_<key>_play 1` | **playable** layer (see below). The marks layer turns off while play is on |
| `bw_<key>_anchor "x y z"` | the world spot that the BO3 start point lands on. The default is the host position, read once the host has been alive and in "playing" state for 5 s (so not during the intro cutscene). Set every layer to 0 to re-anchor |
| `bw_<key>_anymap 1` | allows the file to run on a map other than its BO7 base map |

Each layer is spawned only on its base map and turns off when set to 0. The budget covers floor, then marks or
play, then props, and it stays at or below `--budget` (350 by default; the match has about 900 entities in total).
Layer 2 gets whatever the budget leaves.

Kronos rules built into the generated GSC: the 36 `#using` lines (without them the file is "not linked"), a ~20 s cap on
the `level.gamemodebundle` wait, `int("0")` for every zero value, no calls into other mod files. Every dvar defaults to 0.

## The playable layer: what works and what is an approximation

| part | how |
|---|---|
| start | When the layer turns on, players teleport to the BO3 start point (`setorigin`, spaced 48 apart). They teleport again after they die and respawn. |
| doors | One solid `t10_zm_door_metal_gate_01` per doorway, with its BO3 cost. Stand within 96 units and the hint shows (`iprintlnbold`). Press USE to pay Essence (the same Essence functions as the Blackwing perks). The door is deleted and its two zones open. |
| zombies | Every 0.5 s, each zombie that has not been moved yet goes to a random BO3 zombie spawn spot in an **open** zone. Rooms behind closed doors stay off. The script uses `getclosestpointonnavmesh` and then `forceteleport`, the same calls Phantom uses. |
| power | A use point at the BO3 switch. Perks and PaP stay locked until it is used. Maps with no switch in the chosen rooms start powered. |
| perks | A use point at each BO3 perk spot. It sends `bw_perk_cmd "buy|<idx>|<time>"`, so the Blackwing perk shop sells the perk with the same name at its own price. **Approximation:** this needs blackwing_menu loaded, and that command buys for every player at once. |
| wall-buys | Pay the class price (pistol 500, SMG/shotgun 1000, AR 1200, LMG/sniper 1500) and get the class's BO7 gun (`weapon::buildweapon`, `giveweapon`, the same as Phantom's give). **Approximation:** the BO3 gun becomes a BO7 stand-in. |
| box | Pay 950 for a random gun from a BO7 list that includes the Ray Gun. No box animation and no teddy bear. |
| PaP | Pay 5000 and the gun in hand goes up one tier (the game's `pack_a_punch` `pap_weapon` shared function, the same as Phantom). Up to tier 3. You get a refund if it fails. |

The script does not move or clone BO7's own machines. Forge's copy code is large and relies on many systems, so
use points with props stand in for them. Zombies walk only on BO7 navmesh, because spawned props add no navmesh.
For the layout to play, anchor it with `bw_<key>_anchor` over a large, flat, walkable part of the base map. Each
zombie goes to the navmesh point closest to our spot.

## Pointing it at someone else's BO3 map

1. Export the map with `tools\export_map_rooms.py` from the outbreak repo (see `D:\zm_bo7_map_export\README.md`).
   You get `<folder>\rooms\<room>\room.json`. The tool reads only `room.json`: bounds, zone, connections, doors,
   perk_machines, wall_buys, mystery_box, prefabs (PaP and power switch), zombie_spawns, player_start_points and models.
2. Run `python -I tools\bo3_map_to_bo7.py --map D:\exports\their_map --name their_map --bo7map zm_sat_firefly --rooms auto`.
   `--bo7map` must be a map Forge knows (`zm_sat_firefly hornet locust mantis ruby scarab ztron4`). The tool lists
   them if you get it wrong.
3. Check the PNG and `data\their_map_layer2_plan.json`. BO3 models the tool maps to null fall back to category
   rules (`CATS` in the script). Add rules or exact `OVERRIDE` entries there and run it again. Every model used is
   checked against Forge's load list for the target map, and the run fails if one won't load.
4. Copy the GSC into a loaded mod's `scripts\` folder. By default it goes to `blackwing_rooms\scripts`.

`--rooms auto` grows outward from the start room. It picks the best neighbour first, scored on importance (start,
PaP, power, box, perks, wall-buys) plus a three-hop look-ahead, per prop cost, until floor and markers use about 65%
of the budget.

## Owner test (do not change anything else)
1. Launch Kowakujo / zm_sat_ruby / zm_sat_firefly with blackwing_rooms (and blackwing_menu, needed for perks).
2. Stand on a large flat area, then run `set bw_mustafar 1` (or `bw_blackwing` / `bw_harvest_feast`). Check the floor layout.
3. Run `set bw_<key>_props 1` and check the props.
4. Run `set bw_<key>_play 1`. You should be teleported to the start. Next, buy a door, check where the zombies
   come from, then turn on the power, buy a perk, a wall-buy, the box and PaP.
5. Finally, run `set bw_<key>_play 0` and so on to clear the layers.

`tools\mustafar_to_kronos.py` is superseded by this tool. It still works and writes the same file name.
`data\mustafar_layer2_plan.json` is now an object (`model_map` + `placements`), no longer a flat list.
