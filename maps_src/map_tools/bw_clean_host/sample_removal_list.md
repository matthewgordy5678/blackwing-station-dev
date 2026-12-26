# Clean-host removal list — zm_sat_firefly

## REMOVE (11) — host script-placed, deleted at match start

### doors (1)
- ashes_door_main

### mystery box (1)
- ashes_mystery_box

### perk machines (1)
- ashes_perk_jug

### props (5)
- ashes_crate_01
- ashes_bench_01
- ashes_lamp_01
- ashes_statue_01
- ashes_barrel_01

### wall-buys (1)
- ashes_wallbuy_sign

### zombie spawns (2)
- zombie_spawner_01
- riser_01

## KEEP (4) — stays, with reasons
- ashes_fountain_center — no model and no name — cannot be matched exactly in game (the live remover protects these too)
- player_start_01 — player start — the engine needs it for the first spawn
- ashes_fountain_basin_brush — baked into the map file (brush/worldspawn) — GSC cannot delete it
- ashes_mystery_thing — no classname — erasable cannot be confirmed

Baked into the map file (ground, rocks, buildings, sky) cannot be removed by any script — cover it or lift the build above it.
