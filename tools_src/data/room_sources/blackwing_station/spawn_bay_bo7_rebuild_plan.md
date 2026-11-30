# Spawn Bay BO7 rebuild plan

Status: source-backed prop prototype updated; not compiled or tested in-game.

## Reference geometry

Use `D:\zm_bo7_map_export\blackwing\rooms\spawn_bay\room.json` as the room metadata source and adjacent OBJ/MTL/textures as visual references. The room is Tantive IV Corridor in `start_zone`; bounds are X/Y -512..512, floor Z 0, ceiling Z 192. Export metadata reports 34 brushes and 23,207 triangles. The separate Radiant slice contains 17 brushes because its extractor selects a different set. Do not merge those counts or treat the BO3 source assets as BO7-ready.

## Current v2 blockout

The corrected converter represents 34 source brush AABBs with 89 repeated prop instances after filtering estimated clearance conflicts. Its prop models are `construction_hatch_metal_80x80` and `pillar_concrete_64x256`, both found by name in Forge's model pool. Actual dimensions, pivots, appearance, collision, and runtime are not verified. The AABB conversion loses bevels and exact faces.

The static pass removes props intersecting the two source door volumes and estimated player, perk, wall-buy, and Mystery Box keep-outs. Floor panel centers are z=8; ceiling panel centers are z=184. Zero intersections against those estimates does not guarantee in-game clearance because model bounds and gameplay envelopes are assumptions.

The generated v2 GSC has been synchronized into the Kronos `blackwing_rooms` mod, with the previous copy backed up at `C:\BO7 Kronos\backups\spawn_bay_v2_sync_20261128_2303\`. The `bw_proto_v2` dvar remains opt-in and defaults off. No compile or game test was performed after sync.

## What can be tested in BO7

Forge World Builder's `gbp_spawn()` creates script-model props, and its save/load path persists a prop layout for the current map. The v2 prototype is an experimental scripted equivalent; it is not a BO3 map importer. Props do not create brush collision. `solid()` can only enable collision that the chosen model already contains. Forge can query an existing navmesh for zombie placement, but does not create or rebuild navigation.

Therefore, the first practical milestone is a room-like overlay placed in an existing BO7 Zombies map's traversable area. Preserve the stock floor, collision, and navigation mesh. Do not expect a standalone Spawn Bay map from the current files.

## First in-game validation

1. In a private Zombies match, verify the prototype mod loads and keep `bw_proto_v2` off initially.
2. Use F8 World Builder to place one candidate prop, inspect whether it has collision, and save/reload a tiny layout.
3. Choose an open, walkable area. Enable the opt-in blockout and inspect doorway paths, player clearance, and whether the props sit on the stock floor.
4. Verify a zombie can navigate to the area using the existing map navmesh.
5. If that works, add one native perk or wall-buy interaction. Defer custom doors and baked lighting.

## Gameplay references to recreate separately

The source coordinates are BO3 Radiant units, Z up:

- Hallway connection `(0,520,48)`, 750 points; Armory `(520,0,48)`, 1,000 points.
- 18 player starts; 3 respawn records; zombie risers `(-416,-416,0)` and `(416,416,0)`.
- Second Self perk near `(-320,494,0)`; PPSH wall-buy near `(-510.5,153,56)`; Mystery Box near `(0,-484,0)`.
- 10 light records and one player volume.

These are references, not functioning BO7 entities. Player spawn overrides still require valid map ground. Doors need native interaction and a collision clip; perks and wall-buys need their BO7 scriptable assets and metadata. Lighting can only switch an existing map bank where supported; no dynamic baked-light path was found.

## Following section

Main Hallway is the next source section. Keep it separate until the Spawn Bay overlay passes player-clearance and zombie-navigation checks on an existing BO7 map.
