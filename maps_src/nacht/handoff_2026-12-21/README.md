# Nacht der Untoten BO7 Kronos Offline handoff

**For Matthewgordy.** The goal is to launch Nacht der Untoten from its own selectable entry in the offline Zombies map list, with its own playable level, collision, player starts and rounds.

## Build and verification history

1. The Blackwing beta tools used a local BO3 Nacht export named `zm_prototype.glb`. With Python 3.12, the whole-map planner split the geometry into pieces. The commands below are from the build history with local paths replaced by variables. `$map` names the input and `$out` names the build directory.

   ```powershell
   py -3.12 bo3_whole_map_to_ff.py "$map" --folder bw_nacht --out "$out"
   py -3.12 bo3_whole_map_to_ff.py "$map" --folder bw_nacht --out "$out" --build 1
   py -3.12 bo3_whole_map_to_ff.py "$map" --folder bw_nacht --out "$out" --build 2 3 4 5 6 7 8 9 10 11 12 13
   ```

2. The piece builder used Blackwing Custom FF Maker and BO7 Linker bt7. The linker stages were `new-project`, `compile-bo7-material`, `compile-bo7-model`, `register-bo7-models` and `build`. The 13 zones contain 63 render models. See `build/plan.json`, `build/reports/` and the package metadata for zone sizes, model names and material notes.
3. The generated placement code went into `zm_bw_nacht_full.gsc`. The script waits 25 seconds after the first Zombies player-spawn callback and anchors the pieces 128 units above that player's position. The compiler invocation recovered from the local history used `$acts` for the path to `acts.exe`.

   ```powershell
   & $acts gscc zm_bw_nacht_full.gsc -o zm_bw_nacht_full -g bo7 -p bo7 --name custom_scripts/zm_bw_nacht_full.gsc
   ```

4. With Kronos 1.41 and Stock Mod Zones 4.10, the offline Ashes of the Damned test showed Nacht geometry. The saved zone-list check explicitly reports all 13 Nacht zones loaded, with zero missing zones in that check. Startup reported zero registered own maps. The supplied log excerpt preserves those lines.
5. A read-only review checked the collision/pathing reference ZIP and ran the developer's offline waypoint simulator. Given the original reference file as the input, the invocation was `python -I own_map_pathsim.py zm_blackwing_own_maps.gsc 2:nacht --teleports`. The results are in [COLLISION_AND_PATHING.md](COLLISION_AND_PATHING.md).

## Files for review

- `scripts/current/` contains the installed source and compiled script. `scripts/previous_test/` contains the earlier smoke-test pair. `scripts/generated/map_pieces.gsc` contains the generated placement code.
- `packages/` has the 13 mod manifests, FF Maker metadata and model lists. `build/` has the plan, reports and 63 model visibility centers. The CSV offsets are relative to the shared geometry origin and drive piece visibility. The script spawns the models at the shared origin.
- `logs/` has the relevant excerpt of the saved load log. Local paths and identifying source metadata were removed from the distributable records. The archive carries metadata and scripts for review.

## Work remaining

The reference GSC's Blackwing “own maps” mode selects Nacht inside `zm_sat_firefly` (Ashes). Stock Mod Zones 4.10 separately documents native `own_map` registration with a new map name, its own map zones and level script. Its `mapinfo_template` supplies registration metadata. Loader notes about an older Nacht test on `mp_sat_green_screen` describe another stock-host setup. Neither hosted test establishes that this build works as a selectable native map.

The next review needs a matching base map zone set and collision payload, a common coordinate frame for the visual packs, starts and collision, and a level script with a single owner for spawning and round progression. Keep the existing render packs and verify that their zone list is scoped to the new entry. The next authorized offline playtest should confirm menu selection, actual map identity in the log, floor/wall/stair and door behavior, player spawn, and progression from round one to round two. Report any stock host that the session still loads.
