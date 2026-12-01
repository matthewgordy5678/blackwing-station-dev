# Map Maker / map import: handoff (11-30 ~14:45)

The owner's main goal: **any game's map, playable in BO7**, edited in the Map Maker window. This note gives the state, the test results, the open issues and the next steps, so a fresh agent can carry on. Read `docs\own_map_port_tool.md` sections 3b-3g first, and `docs\map_import_howto.md` for the owner's view.

## 11-30 ~14:45 update (lobby route via kronos_bo6_var)

- **The channel:** `kronos_bo6_var`. Kronos registers it, so it exists in the lobby and survives the map load; mp_bo6_store saves it to `kronos\bo6\picks.json`. Format `key=value;`; our hero picks (bwhero=) and custom_perks (bo7cp=) already use it.
- **Lobby side** (native modes DoPlaylistId hook): on EVERY start it writes `bwmap=<pack key or ->` by read-modify-write, keeping the other entries, and logs `our maps: handoff bwmap=<v> (read back ok/FAIL)`.
- **Match side** (import gate, once at match start): the pack whose key matches, on its host map, sets `bw_import_live` (the gate then switches on), rewrites the entry to `bwmap=-` (consumed) and logs `switch_handoff`.
- **Menu settings:** `bwset=<maxZombies>.<zombTeam>` is written when Max Zombies / Zombie Teammates change (log `handoff bwset=...`) and read back into the menu at load and before the first in-match push, so a lobby choice no longer turns into 0.
- Bundle rebuilt + installed (compile OK, GetZero 0). Backups: `D:\zm_bo7_backups\1130_1430_handoff`.

## 11-30 ~12:05 update (selector v6: carrying the pick into the match)

- v5 test: the Lua tables (native modes + menu memory) are rebuilt when the match loads ("live pick '' (native modes table missing)"), and the front-end `geo_<key>` was gone in the match.
- **Fix (two channels):**
  - **Dvar `bw_import_live` = the pack key.** The native modes hook sets it at the start ("-" on every other start). The bundle's GSC creates it at match start when it is missing, so it exists from the first bundle match on and keeps the front end's value across later map loads, like the bw_* settings.
  - The gate turns on when `getdvar("bw_import_live") == key` (or `geo_<key>` is 1) and logs `switch_live` with the value it sees at match start.
  - The menu's in-match push reads `bw_import_live` first.
  - The hook keeps an applied map when the same row's start comes through a second time within 60 s with the pick used up.
- Bundle: 6 packs, adding `imp_harvest_castle` (Kowakujo Castle arena, built by the arena agent; centre -33 -19662 from the Tenshu probe). 2.76 MB, compile OK, GetZero 0, installed.
- F7 has "Harvest Feast (Kowakujo Castle, Survival)".
- Backups: `D:\zm_bo7_backups\1130_1200_livepick2`.

## 11-30 ~11:10 update (Survival arenas as host targets)

- `data\maps\host_arenas.json` lists the BO7 Survival arenas per host (names from a community tool's list, read only):
  - Ashes: farm, exit115, cosmodrome, ashwood;
  - Astra: mars; Paradox: nuked; Totenreich: lighthouse; Kowakujo: castle.
- Centres: only Ashes farm is set, and it is an ESTIMATE (the Harvest pack's farm anchor 13519 -5359). The rest come from probe v1.1.
- **Probe v1.1** (staging `blackwing_geo_probe`, compile OK, GetZero 0):
  - saves `spawn_<g_gametype>` (a Survival match spawns in its arena);
  - dumps zone entities as `z<N>` = classname|targetname|script_noteworthy|x y z (info_volume, trigger_multiple, script_origin; max 400);
  - manual command: `geo_probe zones`.
  - `map_maker_core.arena_info()` takes the centre from the file, else from `spawn_zm_rb_survival` (single-arena hosts), else from the zone rows.
- `build --arena NAME [--out-name KEY]`: the auto anchor and the start level are kept within the arena radius (2500); other levels go anywhere. `auto_anchor(region=)` and `level_fit(region=)` do this.
- **Built:** The Giant in the Ashes Farm arena, `imp_giant_farm`:
  - anchor 14031 -3173 (2245 from the farm centre); fit 82% -> 91%;
  - 37 rooms, 1828 tiles (largest 106), 4 props, 12 machine models;
  - compile OK, GetZero 0.
- **Harvest in the Kowakujo Castle arena: not built yet.** No castle position is known. Run probe v1.1 in Survival on Kowakujo, then `build data\maps\imp_harvest.json --arena castle --level-fit --out-name harvest_castle`.
- **Selector:**
  - the bundle (staging) now holds 5 packs, including `imp_giant_farm`: 2.46 MB, compile OK, GetZero 0;
  - F7 Our Maps has "The Giant (Ashes Farm, Survival)", which says to start Select Match > Survival > Solo > Ashes - Farm;
  - the hook also applies a pick on a row whose map it does not know (Survival arena rows may not be in SRC); the pack itself only builds on its own host.
- Status log keys: `geo_imp_giant_farm_*`, `geo_imp_harvest_castle_*`.

## 11-30 ~10:45 update (map selector v4: the pick reaches the match)

- A front-end dvar does not survive the map load (v3 test: "geo_imp_harvest_lf is off" in the match), and Lua cannot create dvars. Fix, the same route the Max Zombies / Zombie Teammates options use:
  - the import gate creates `geo_<key>` = 0 at match start (log `switch_dvar`);
  - the native modes hook keeps the map it switched on in Lua memory (`catalogue.bw_native_modes.import_live`);
  - the Blackwing menu's in-match 250 ms loop (`refreshComputersHud`) sets `geo_<key>` 1 for it and 0 for the others. It skips dvars that do not exist yet.
- The bundle `blackwing_import_maps` is rebuilt (compile OK, GetZero 0) and installed with `bundle-switch on`. Backups: `D:\zm_bo7_backups\1130_1040_selector4`.

## 11-30 ~10:15 update (map selector v3: pick in F7, start from Select Match)

- Any start fired from the F7 menu hangs on the lobby screen (tested twice), while Select Match starts work.
- F7 > PLAY > Our Maps now only CHOOSES a map. It sets field `import_pick` on the native modes table (`catalogue.bw_native_modes`) and the dvar `bw_import_pick`, then tells the player: "Now open Select Match > Standard (or Classic) > Solo > <host map>".
- The native modes `DoPlaylistId` hook:
  - applies the pick (geo_<key> 1, the others 0, then clears the pick) when the started row's map (`ROW_MAP` from the SRC table, or our row's map) is the pick's host (`IMPORT_HOST`);
  - on any other map the pick waits, and the log says so;
  - our own Select Match map tiles (old rows 1000000300.. and the BLACKWING STATION section) start their imported map on the host's Classic row;
  - every other start switches all imported maps off.
- Backups: `D:\zm_bo7_backups\1130_1010_selector3`.

## 11-30 ~09:50 update (map selector launch fix)

- **The problem:** `DoPlaylistId(58)` from the F7 menu hung on the lobby transition. Plain BO7 rows need the Select Match flow, which the native modes hook does for OUR rows (`select_pl`, then the launch row).
- **The fix:**
  - Our Maps now starts our **Classic** mode rows on the host: Ashes 1000000602, Paradox 1000000604, Kowakujo 1000000608 (base 1000000600 + map slot * 2).
  - Before the start, the menu sets `bw_import_pick = <pack key>` with a console `set`, so the dvar exists in the match.
  - The native modes `DoPlaylistId` hook (`blackwing_native_modes_post.lua`):
    - reads `bw_import_pick` and sets `geo_<key>` 1 for it and 0 for the other imported maps, then clears the pick;
    - when no pick is set, an old or new Select Match row of our maps (OLD_ROWS 1000000300..311 / 320..325 and the BLACKWING STATION section rows) starts its imported map on the host's Classic row (blackwing -> Ashes, mustafar -> Paradox, harvest_feast -> Kowakujo);
    - every other start switches all imported maps off.
  - Both Lua files parse OK. Backups: `D:\zm_bo7_backups\1130_0945_selector2`.

## 11-30 ~09:20 update (chunked level fit, map selector bundle)

- **Chunked level fit** (`build --level-fit --chunk [CELLS]`, `hostfit --chunk`; default 800, Blackwing uses 500):
  - A big level is cut into chunks of rooms. Rooms are neighbours only where a player can really step across: touching boxes with free 32-unit cells on both sides of the border, judged from the current wall tiles, or a door between them.
  - Importer zones stay together where they fit.
  - Each chunk becomes its own level, joined to a neighbour by a pad. At a door the pad only works once that door is bought: pad rows have a 7th field.
  - Cut-off groups get a pad to the nearest connected room. Cut borders without a wall or a doorway get fences.
  - The start chunk also looks for its own best patch.
  - Pad ends are moved off wall tiles at build time (`pads_off_tiles`).
- **Fit score fix:** each room is now judged against its OWN floor height in BO7. Before, levels the level fit had moved up or down counted as off.
- **Blackwing (full-map probe on Ashes only):**

  | host | whole-map fit | level fit (no chunks) | chunked (500) |
  |---|---|---|---|
  | Ashes | 19.0 | 24.6 | **77.9** (288/361 rooms) |
  | Kowakujo | 15.5 | 18.1 | 25.7 |
  | Totenreich | 24.0 | 26.1 | 33.0 |
  | Paradox | 9.6 | 16.1 | 25.1 |
  | Astra | 15.9 | 19.6 | 21.6 |

  - The other hosts still have only the 5-spot probe.
  - Built pack: `imp_blackwing_lf` on Ashes, 61 chunks, 60 cut pads (18 at doors) + 1, 2 fences, 16785 tiles in 380 rooms (largest 150). 11 rooms unreachable (the unchunked build had 30). Compile OK, GetZero 0.
  - `build --host X` drops prop stand-ins that are not loadable on X.
- `build --host <map> --anchor "x y z"` are new options.
- Self-test walls: a MISS is now judged against half the tile's widest side + 16 (not a fixed 45), and a solid push under 0.4 of the open one counts as BLOCKS.
- **Map selector:**
  - `map_import.py bundle <_lf projects...>` puts the packs in ONE script: `D:\zm_bo7_staging\mods\blackwing_import_maps`, holding Harvest, Mustafar `_m_lf`, Blackwing `_lf` and Giant `fb_lf`; 2.2 MB GSC, compile OK, GetZero 0.
  - `map_import.py bundle-switch on` installs it, takes the single packs of those keys out of mods, and writes run 0 to every store, so only the dvar `geo_<key>` switches a map on.
  - `blackwing_menu_post.lua` Our Maps now lists Blackwing (Ashes, playlist 58), Mustafar (Paradox, 1000000000), Harvest (Kowakujo, 1000000004) and The Giant (Ashes, 58). Launching one sets `geo_<key>` 1 for it and 0 for the rest.
  - The Select Match rows 1000000300 / 304 / 308 are not changed.

## 11-30 ~08:05 update (Harvest v2 on Kowakujo: no room ever loaded)

- **Cause:** the host spawned within the teleport distance of the anchor (ext + 1500, about 6700 for Harvest), so it was never moved to the start. No room was ever inside the 600 stream radius, and the loader logs nothing when it has nothing to build. Log: `D:\zm_bo7_logs\selftest_harvest_lf_kowakujo_2.json`.
- **Fix:**
  - Import gate: every player is moved to the start once per life (spawn / respawn), plus the old distance rule. Line `start: player N moved to the imported map's start x y z`.
  - Loader template:
    - line `start: stream loop running` (radius, work cap, start room, entities);
    - every 10 s while nothing is built, an `idle` line (rooms loaded, nearest room and its distance, player 0's position and distance from the anchor);
    - import packs (`@STARTROOM@` = the room holding the BO3 anchor) build the start room FIRST, whatever the radius, until it has been built once.
  - The Harvest pack gets -1 (off) and only the new log lines; scratch compile OK, GetZero 0.
- Harvest v3 (start room `square`, index 9) is installed with --selftest; it is the only import pack.

## 11-30 ~07:45 update (probe v1.0 full map, one fit rule)

- **Probe v1.0** (staging `D:\zm_bo7_staging\mods\blackwing_geo_probe`, all 7 maps in one bundle, compile OK, GetZero 0, mod.json 1.0):
  - After the usual auto tour it sweeps the WHOLE host navmesh with `getclosestpointonnavmesh` over a square around the spawn: radius `geo_probe_fr` 16384, step 128 (about 66k queries).
  - Extra seeds are tour spots farther than 3/4 of the radius from every seed.
  - No entities are spawned and the host does not move. The time cap is `geo_probe_fcap` 360 s, and `geo_probe_full 0` turns the sweep off. Manual command: `geo_probe fullmap`.
  - Keys `f<k>_nav_*` and rows `f<k>_n<j>`, with two base-64 digits per cell (z / 8, +-16000). A cell missed at the seed height is asked again at the last height found in its row.
  - Summary key `fullmap`; `probe_version` 1.0.
- `survey_spots` / `survey_grid` read the f-grids first, so the host search, `--level-fit` and the Map Maker background use the bigger grid automatically. Level fit tries at most `LF_MAX_CANDS` 15000 spots per level. Levels may land anywhere on the host (they are joined by pads).
- **One fit height rule:** `map_maker_core.fit_tol(proj)` is 40 for the Harvest pack and 300 for imports. It is used by `fit_score`, `auto_anchor` and the Checks tab, so the check now matches `--level-fit` (Blackwing: 18% in both).
- Rex Infernus is excluded in `probed_hosts`, which the import, `pick_host` and `hostfit` all use.
- Probe results backed up before the v1.0 run: `D:\zm_bo7_backups\1130_0730_fullmap\probe_json`.

## 11-30 ~06:45 update (machines, marker doors, thin walls, host ranking, SWBF rebuilds)

- **Marker doors** keep the marker's `cost` (`price_from: marker cost`) and look for the walkable spot on each side: different zones first, then different rooms. When both sides are one zone, `zone_a` / `zone_b` become `zone_<room>`. Marker `name` / `flag` / `kind` / `electric` are kept as `marker_*`.
- **Machines:**
  - Mesh groups named like `vending` / `perk` are perks; `magic_box` / `mystery_box` are boxes; `packapunch` / `weapon_upgrade` are PaP. They become **working use points** in `proj["perks"]` / `proj["buys"]`, not shape-matched props.
  - Marker props may have no mesh. They take `bo7_model` (a plain prop) and / or `kind` = perk | box | pap | wallbuy, with `what` / `cost`.
  - The import pack spawns a model per machine and handles hold-USE:
    - perk: `bw_perk_cmd` buy, the Blackwing perk shop number (`bo3_map_to_bo7.perk_names`);
    - wall-buy: `weapon_for`;
    - box: random from `BOX_WEAPONS`, 950;
    - PaP: `pack_a_punch` shared funcs, 5000.
  - The code is ported from the Harvest play layer. Machine models count against the prop budget.
- `markers-from-export <D:\zm_bo7_map_export\<map>> --markers in --out out` adds our BO3 export's perks / wall-buys / box / PaP to a markers file. Mustafar: `data\maps\imp_mustafar_m_machines_markers.json` (18 perks, 18 wall-buys, 1 box, 1 PaP); 11 perks + 12 buys land on kept levels.
- **Thin walls (docs\thin_walls_research.md Rank 1):**
  - `thicken()` records `floor_side` + `back_free`. A grown box stays a `wall`. `--wall-cells` defaults to 3.
  - The tiler, behind `geo.THIN_WALLS` (on for imports, off for the Harvest pack): tiles flush with the floor-side face, tall invisible tiles may stick out upward (`TALL_MAX` 1800), and the least corridor intrusion wins before waste. `check_box` uses the same rules.
  - `load_catalog`: the push threshold is depth-relative (moved < 49 + hf/2 and < 90). q rows count only for this file's own classes, and `no_turn` is set per class.
    - New classes: Paradox growth_tree_clip 119x142x749 and boss_black_dome_clip_toybox 210x210x135; Totenreich robot_head_antenna_clip 186x98x1618.
    - Kowakujo 56x67 is now no_turn (its q rows were stale).
    - Ashes is unchanged.
  - Loader (dvar `geo_<key>_nomove`, default 1 in imports and 0 in Harvest): angles are always written BEFORE the clone, and there is no origin write after it (BO7's tactical_cover order).
  - The Harvest pack scratch build differs only by these dvar-gated lines: compile OK, GetZero 0.
- **Host search:**
  - `zm_sat_scarab` is excluded (`EXCLUDED_HOSTS`).
  - A host whose thinnest wall class is over 90 (Totenreich 98 / 129) counts its fit at 60% (`THICK_PENALTY`).
  - `hostfit` prints the thickness.
- **Results (staging only):**

  | pack | host | tiles | unreached rooms before -> after | notes |
  |---|---|---|---|---|
  | imp_mustafar_m_lf | Paradox, anchor 78400 -32244 | 10725 -> 5413 | 15 -> 15 | cut-off cells 5997 -> 5301; blocked doorways 4 -> 2; 11 perks + 12 buys. The 15 are islands (r30-r33, r61-r68), not corridors |
  | imp_giant_fb_lf | Paradox after re-import (was Astra) | 4112 -> 1802 | 1 -> 1 | cut-off 1353 -> 442; 7 perks + 6 buys; marker door prices |
  | imp_harvest_lf | Kowakujo | 1586 -> 1714 | 0 -> 0 | 28 perks + 22 buys |
  | imp_swbf_tan1_lf | Astra Malorum 63.7% | 2500 | 48 -> 0 (the before is the old Totenreich build) | no blocked doorway; 28 doors, 6 pads, 45 props; import `--units m --up y --ground-plane off` |
  | imp_swbf_mus1_lf | Ashes 46.5% | 3999 | 76 -> 1 | 26 doors, 4 pads |
  | imp_swbf_dea1_lf | Astra Malorum 36.5% | 3661 | 129 -> 2 | 16 doors, 11 pads |

- No "doors without slab tiles" warning in any of these builds.
- **11-30 ~07:00 Harvest on Kowakujo, in game:** "selftest FAIL timeout (rooms never settled)". 455 host + 56 props + 50 machine models = 562 left 178 free under the loader's work cap (740), and the 235-tile start room never fit (wait line: fields needs 201, 175 free).
  - Fix: rooms are now budgeted against cap - 80 - 40 (zombies). Props give way to a 150-tile room (`plan_props`, `room_free`). Machine models are capped at 30, and wall-buys get none (the use point needs no entity).
  - Harvest now has 25 rooms (largest 140), 66 props and 29 machine models. It is installed with --selftest (log of the failed run: `D:\zm_bo7_logs\selftest_harvest_lf_kowakujo_1.json`).
- Status keys = `geo_` + project key, for example `geo_imp_swbf_tan1_lf_st` (NOT `geo_imp_imp_...`). The status log Lua has been fixed.
- **SWBF levels need `--units m --up y`.** The fixed (un-mirrored) OBJs are `D:\zm_bo7_map_export\swbf_<lvl>\<lvl>.obj`.

## 11-30 ~04:35 update (dead zones, Mustafar re-anchored, Harvest import)

- **Host dead zones** (`data\maps\host_deadzones.json`):
  - per host: hand boxes (`boxes`) + `points` (every pack's saved self-test `_badspots`) clustered (2000) into `auto` boxes; every box gets `pad` (300) on each side;
  - Paradox (mantis): the Cul-de-sac box 54990..56830 / -32500..-30750, the hand box and the auto box agree;
  - `map_maker_core.seed_deadzones()` re-seeds it; `host_deadzones()` / `dead_cells()` read it.
- **Who avoids them:**
  - `auto_anchor` (host search) skips any anchor that puts any room floor (any level) in one;
  - `map_import.level_fit` (`--level-fit`) treats dead cells (+1 cell) and the pack's own bad spots as forbidden for EVERY level;
  - if the start level touches one, the whole map is re-anchored: start room 90%+ on navmesh first, then the most level-0 floor;
  - a level with no clear navmesh spot moves OFF the navmesh to the nearest clear spot (reached by its pad).
  - The level fit report has `dead_before` / `dead_after` / `reanchor`.
- **Mustafar `_m_lf` rebuilt:** anchor 55104 -30068 -118 -> **78400 -32244 -112**; dead-zone floor 7.9% -> 0.0% (0 tiles in the padded box); navmesh fit 51.6% (was 63% incl. the dead zone), 70 rooms over half on. Installed with --selftest, the only import pack in mods.
- **New CLI** (map_import.py):
  - `from-project <project.json> --name X --models <export models dir>`: a generic import project from a Map Maker project of our BO3 room data (real .map brushes, sheet doors, spawns, props). No builder / base plan, so every wall is re-tiled with the host's classes; the source project and its own pack are untouched. Host = best after the per-level fit (`--host levelfit`, default). Props get stand-ins by prop_match on the export's model OBJs.
  - `hostfit <project> [--apply]`: per-host table (whole-map fit, level fit, rooms on, dead share, anchor).
  - Props are capped at `MAX_PROPS` 80 by match score (`cap_props`; spares kept as `bo7_model_spare`), in imports too: Blackwing's 597 props made the free budget negative.
  - `fit_rooms` no longer splits when under 100 are free (pointless), and split rooms keep their `level`.
- **Harvest import** `imp_harvest_lf` (from `harvest.json`):
  - host **Kowakujo (zm_sat_hornet)**, fit 68.9% (Ashes 65.5%, Astra 61.7%, Totenreich 58.8%, Paradox 43.9%);
  - 19 rooms, 154 walls -> 1586 tiles (largest room 235, 285 free), 9 doors, 0 pads (one level), 80 of 391 props, 50 zombie spawns;
  - checks: no doorway blocked, every room reachable;
  - compile OK, GetZero 0, parked in staging `blackwing_import_harvest_lf`;
  - the Harvest pack's own scratch build: compile OK, GetZero 0, build json / checklist restored.
- Blackwing import moved to another agent (markers: `data\maps\imp_blackwing_markers.json`; first try: host Totenreich, 376 rooms, 4497 walls, 181 s). The Giant moved to another agent too.
- Status log keys added: geo_imp_harvest_lf_*, geo_imp_blackwing_lf_*, geo_imp_giant_lf_*.

## Tools (all in `tools\`)

| File | What it does |
|---|---|
| `map_maker.pyw` | The window. Open Harvest, **Import map...**, canvas, Checks / BO3 assets tabs, Build pack, Test in BO7. Exe: `Blackwing Map Maker.exe`. |
| `map_maker_core.py` | No window: projects (`data\maps\<key>.json`), derived plan, tile cache, live checks, `auto_anchor` / `fit_score`, host navmesh background, BO3 asset stand-ins (`bo3_asset_port.port_asset` when present), the Harvest build / switch. |
| `map_import.py` | Mesh (.obj / .glb / .gltf) to project. Levels plus teleport pads, zones, doors (named meshes, markers, auto), walls (thickened away from the floor), spawns, props (prop_match scoring). Host search over the valid probes; `--level-fit` (each level on its own navmesh patch, avoiding self-test bad spots). The generic import pack (gate, teleport, props, pads, door buying, **self-test**). `switch on|off [--selftest]` installs the pack from staging into mods and back. |
| `swbf_level_to_obj.py` | Star Wars Battlefront 1/2 level (unmunged: .wld/.lyr + .odf + .msh) to one .obj, keeping the level's own placements. |
| `bo3_room_to_bo7_geo.py` | Shared tiler and the LOADER template (also used by `harvest_pack.py`). Import-only features sit behind template switches: ground snap `@SNAP@` and round-robin sources `@RR@`; both are 0 in Harvest. |

- Packs are built into `D:\zm_bo7_staging\mods\blackwing_import_<name>\`, never straight into mods.
- Switch files:
  - `kronos\geo_imp_<key>_cfg\settings.json`;
  - plus the shared `kronos\geo_imp_cfg\settings.json` (keys `<key>_run`, `<key>_selftest`, `<key>_src_<class>`, `<key>_badspots`).
- Status dvars: `geo_imp_<key>_dbg` (log lines) and `geo_imp_<key>_st` (self-test). They are listed in `mods\blackwing_menu\lua\blackwing_statuslog_post.lua`, so new keys must be added there.
- Logs: `kronos\geo_port_dbg\<key>.json`, `cod25\poi_reg.log`, and old ones in `D:\zm_bo7_logs\`.

## Projects and packs

| Key | Source | Host | State |
|---|---|---|---|
| `imp_mustafar_m_lf` | our BO3 Mustafar whole-map OBJ + `imp_mustafar_markers.json` | Paradox (zm_sat_mantis), re-anchored 78400 -32244 -112 outside the host dead zone; navmesh fit 51.6% (11-30 04:15) | Previous build passed: walls 3/3, door OK, pad OK, nav 90/135, props 5/5. Latest dead-zone build installed with self-test; compile OK, GetZero 0, 0 floor tiles in the dead zone. **Regression test pending**; do not call the latest build passed until tested in game. |
| `imp_naboo_temple` | Kyber BF3 building + `imp_naboo_temple_markers.json` | Paradox | PASSED (walls 1/2, the miss was an upper-row tile; ground-row fix since). Parked |
| `imp_tantive_lf` | **Tantive IV, Battlefront II 2005** (`D:\zm_bo7_map_export\swbf_tan1\tan1.obj`), `--ground-plane off` | Paradox, level fit 84% | Door OK, pad OK, nav 95/107; **walls fail at some spots** (below). Installed in mods with --selftest at the time of writing |
| `imp_harvest_lf` | `harvest.json` (BO3 room data) via `from-project` | Kowakujo (zm_sat_hornet), fit 68.9% | built, parked in staging, not tested |
| `imp_mustafar`, `_lf` (Ashes), `harvest.json` | older | - | parked |

Probes (v0.9, one store per map: `kronos\geo_port_probe_<short>\`):
- firefly, ruby, mantis, locust and hornet are valid.
- scarab has no player-blocking class, so the host search skips it.

## Open issues

1. **Paradox has a host-side wall-collision dead zone** around x 54990-56830 / y -32500 to -30750 (Cul-de-sac start area). Tantive and an earlier Mustafar anchor both failed there; walls elsewhere block.
   - A fresh clone made by the self-test at the same spot sometimes blocks.
   - Ruled out (with logs):
     - source brush: alternatives were tried and round-robin is on;
     - per-source clone cap: clone #17 failed;
     - spawn order: angles / solid() last;
     - tile height: middle about 83 over the ground;
     - push geometry: the path passes 21-23 from the tile middle.
   - Root cause remains unknown; treat it as a host-location issue, not a proven brush defect. `data\maps\host_deadzones.json` records the box and the auto-clustered bad spots.
   - The current build logs `selftest_badspots` and `selftest_near` (host entities within 400 of failing tiles). Read those.
   - The host search and `--level-fit` now avoid the recorded boxes. Mustafar was re-anchored to 78400 -32244 -112 with 0% of its floor in the dead zone; the rebuilt pack still needs its in-game regression.
2. **The wide wall sweep (force-loading many rooms) crashed BO7**, and so did earlier churn at the 820 cap. Never force-load room after room.
   - The current wall test is safe: 5 stops, waits for calm rooms, tests only loaded rooms, 3-minute cap, aborts above 760 entities.
   - The door test still force-loads ONE room; that is fine.
3. Tantive leftovers:
   - 15 auto zombie spawns inside walls (spawn placement should skip tile footprints);
   - door_new2 / door_new3 doorways blocked by wall tiles;
   - 4 rooms unreachable;
   - the map may be mirrored (Zero-engine handedness unverified).
4. Narrow walkways close: the BO7 tile classes are 70-130 thick. Totenreich's 129-thick class closes most corridors.
5. Entity budget: about 300 free per room. Packs over about 500 KB of GSC load fine (Mustafar is 740 KB).
6. The Kronos 64-GSC-script cap: each installed pack is one script. Keep one import pack in mods at a time.
7. `.fbx` is not read (convert to .glb in Blender). No new models / textures load in BO7 (the "future" path).

## Test results so far (self-test lines, newest last)

- Mustafar on Ashes:
  - v1: crash (partial-room churn at the cap); fixed by the streaming rules (work cap 740, whole rooms only, hysteresis, rate limit);
  - v4: walls 2/2, door FAIL (room never loaded) -> radius 600 + forced room;
  - v5: walls 2/2, door OK.
- Mustafar on Paradox `_m_lf`:
  - walls 5/8 (sunk tiles) -> ground snap v2;
  - then **walls 3/3, door OK, pad OK, nav 90/135**.
- Naboo on Paradox: store fix (shared switch store); walls 1/2 (upper-row miss).
- Tantive on Paradox:
  - door "undefined" -> loop-variable fix -> door OK;
  - walls 0/5, 0/2, 1/3, 1/3 at the same spots with every fix (see issue 1);
  - wide sweep: CRASH.

## Next steps

1. **Mustafar regression is the next gate.** The current installed import pack is `imp_mustafar_m_lf` with `--selftest`; restart BO7, launch Standard Zombies on Paradox Junction (`zm_sat_mantis`), then inspect `geo_imp_imp_mustafar_m_lf_st` / `poi_reg.log`. Confirm walls block outside the dead zone, and doors, pad, nav, and props still pass. The new anchor should place the start on the east side.
2. Then rebuild/retest Tantive with the dead-zone-aware fit. Read `selftest_walls`, `selftest_badspots`, and `selftest_near`; keep the safe 5-stop limit and do not re-enable the crashing wide sweep.
3. Spawn placement: skip cells under tile footprints. Doorway check in the importer: don't wall the door cells.
4. More foreign levels: `out\mus1` (BF2 Mustafar) and `out_dea\dea1` (Death Star) are unmunged the same way, so use `swbf_level_to_obj.py`.
5. Rebuild the exes after code changes:
   1. `E:\bw_tools_build\venv\Scripts\python.exe -I E:\bw_tools_build\build.py map_maker blackwing_studio`
   2. Copy both exes to `G:\My Drive\Blackwing\outbreak_code_share\bo7_kronos\tools_exe\` and `Desktop\Blackwing Tools\`.

Rules that still apply:
- Never launch BO7.
- Back up before edits (`D:\zm_bo7_backups\<MMDD_HHMM>_<what>\`).
- Switches OFF unless the coordinator asks.
- After a change to the shared template: compile-check Harvest (`harvest_pack.py build --plan ... --mod-dir <scratch>`), then restore its build json and checklist.
- GetZero 0 is required.
