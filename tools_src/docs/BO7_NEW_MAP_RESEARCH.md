# A truly own map in Black Ops 7: what a map needs, and what we can make

Date 2026-12-04. Offline file research by a Claude helper. This research never started the game and changed nothing under `cod25`.
**Everything here is about files. Nothing here is proven in the game.** Guesses are marked "(guess)".

## Short answer

1. Stock Mod Zones v4.10 documents an `own_map` configuration, but this path is **not currently eligible for Blackwing live testing**: the installed `mod.json` says publisher-signature validation is exempted, which conflicts with the project's no-bypass rule. The installed loader contract is offline-only and names Kronos v1.41, not v1.42. Blackwing has not live-loaded its own map through this path. A limited box-only collision writer now exists offline, but a blank BO7 world still needs verified world, streaming and AI assets such as `gfx_map`, `gfx_map_trzone`, `tacgraph` and `aipaths`.
2. The realistic road now is still a hybrid: a stock map whose world is too far away to be loaded, plus our models. **`zm_sat_ruby` is the best stock map on this PC for that**, better than `zm_sat_firefly`. Its visible world geometry is almost all in streamed files, and a corner inside its world box is 67,000 units from every one of them.
3. The best looking host would be the near-empty stock map `mp_sat_green_screen`. Its main file is **not on this PC**, only `srv_mp_sat_green_screen`.
4. Two world parts are simple enough to write ourselves: the **map entities** and a **flat walking mesh for zombies**. A flat walking mesh is the most useful next offline step, because it is also what the hybrid road lacks.

Tool: `py -3.12 tools\bo7_map_inspect.py list|tiles|entities|navmesh|needs <file>` (read-only; test: `tools\tests\test_bo7_map_inspect.py`).

## How sure is this?

The reader follows GrayWolf's BO7 loader tables (`C:\Tools\GrayWolf\app\zonekit\profiles\bo7`) through a whole unpacked zone and must land on the last byte. It did so for **all 631 zones tested**: 7 Zombies maps with their `srv_`, `ww_`, `techsets_`, `eng_` files (35) and 596 streamed `_tr` files. `zm_sat_ruby` has 43,492 assets in 185,619,365 bytes.
Asset type numbers are plain FNV-1a 32 of the type name (`ddc67364` = `xmodel`, `b10e2d1e` = `particlesystem`, `c3fd9dc2` = `xanimsetalias`, `91df41b0` = `sndasset`, `c69eb639` = `xmodelsurfs`). No unknown types are left in the map zones. Atian's own asset list for these files was shifted; do not use it.

## 1. Which parts are the world, and in which file

Sizes are unpacked bytes of `zm_sat_ruby`.

| File | Part | Bytes | What it is | Can we write it? |
|---|---|---|---|---|
| `zm_sat_ruby.ff` | `gfx_map` | 8,252,521 | lights, probes, static models, sky links | **No** |
| | `gfx_map_trzone` (8) | 1,736,499 | tile 0 = always-loaded surfaces, 7 empty stubs | **No** |
| | `stterrain`, `vhmdata`, `vtmdata` | 3,057,416 | terrain heights and textures | No |
| | `streaminginfo`, `streamtreeasset` | 367,829 | which tile is where | position table read; no writer |
| | `col_map` | 27,180 | world box, links to entities and lights | edit of single numbers plausible |
| | `collisiontile` (13) | 14,052,568 | floors and walls (Havok) | copy yes, new no |
| | `com_map` | 201,173 | list of lights | edit plausible |
| | `map_game_objects` | 228,557 | **the map entities** | **yes, format known** |
| | `map_ents`, `map_ents_trzone` | 560,707 | brush models, their Havok data (313,184 bytes at +0x168c) | copy only |
| | `map_fx_objects`, `fx_map`, `fx_map_trzone` | 140,076 | effects, windows | probably can be emptied (guess) |
| | `glass_map` | 5,420 | breakable glass; only 56 bytes in hornet and scarab | yes, empty version exists in stock |
| | `world_event_data`, `dynentitylist`, `edgelist` | small | events, loose objects | copy or empty (guess) |
| | `scriptbrushmodel` (65) | 20,916 | brush models used by scripts | copy |
| `srv_zm_sat_ruby.ff` | `navmesh` | 1,443,280 | where zombies walk | **flat one: yes, format known** |
| | `aipaths`, `tacgraph`, `aimarkup_generated` | 3,686,618 | jumps, cover, AI hints | **No**, not decoded |
| | `gscobj` (102) | 1,096,488 | level scripts | yes, through the existing script tools |
| `techsets_…`, `eng_…`, `ww_…` | | | shaders, texts and sounds, a few images | not world data |
| `zm_sat_ruby_*_tr.ff` (11 files) | `gfx_map_trzone`, `xmodelsurfs` | 104 MB of tile data | the visible geometry | No |

Differences between maps: scarab keeps its **collision** in 59 `_tr` files; every other map has it in the base file. `zm_sat_ztron4` has **no tiles**; its whole world (84 MB) is always loaded, so it is a bad host. Baked visibility (`gfxumbratome`) exists only in firefly (264 small ones) and ztron4 (41 MB), so a map can do without it.

**What the parts pull in** (same zone, ruby): `gfx_map` alone needs 10,705 other assets (112 MB, with 1,754 models and 2,463 materials). Map entities + collision map need about 2,000 (14.6 MB). The `srv_` world parts need nothing else.

**Smallest set, as far as files can show:** all 7 stock maps contain `gfx_map`, `gfx_map_trzone`, `col_map`, `com_map`, `map_ents`, `map_game_objects`, `fx_map`, `glass_map`, `world_event_data` and in `srv_` `navmesh`, `aipaths`, `tacgraph`. Present everywhere is not the same as required. The engine's real minimum can only be found by tests in the game.

## 2. The streamed tiles

**Where the positions are.** The base file's `streaminginfo` holds a table with 0x50 bytes per group (ruby: 8 rows, at `streaminginfo`+0x36e11):

| Offset | Meaning |
|---|---|
| +0x08 | name hash (0 for grid cells) |
| +0x10 / +0x1c | centre / half size (3 floats each) |
| +0x28 / +0x34 | box mins / maxs, in map units |
| +0x40 | parent group, 0xffff = none |
| +0x42, +0x44, +0x46 | tile numbers of variant 0, 1, 2 |
| +0x4c / +0x4d | how many variants / corners of the outline polygon |

A second list (0x28 per tile) carries the file names as plain text. Tile 0 is the base file. Checks: 515 of 519 tiles' own boxes (`gfx_map_trzone`+0x100) lie inside their table box; every parent box overlaps its children; every named tile is used, except one in firefly and scarab's 59 collision files.

**Names.** `<map>_<prefab>_<hash>_<variant>_tr`, or for terrain grids `<map>_<hash>_<X>_<Y>_<layer>_<variant>_tr`. Grid position = X × 512 units rounded to the cell; firefly's cells are 5,000 units wide (342 of 344 tiles fit the rule), ruby's look like 10,000 (guess, only two positions). The table is exact, so use that and not the names.

**Would the world be empty without tiles?** For world surfaces: yes in the files.
- `gfx_map_trzone`+0x20 looks like the number of surfaces (name is a guess): `geo_skullspace` variant 0, ruby's whole play area, has 18,329. Variant 1, the only one in the base file, is an **empty stub: 0 surfaces** in all six maps with tiles. There is no low-detail stand-in.
- Always loaded (tile 0): mantis 112 surfaces, ruby 182, firefly 178, locust 87, scarab 3,463, hornet 39,689.
- Still there at any distance: lights, probes, fog and sky from `gfx_map`, and terrain data. Whether the base file's static models draw without their tile is **unknown**.

**How far is far enough? Not found in the files.** There is no load distance in the table and no tile call in the level scripts, so it is probably engine code or a setting (guess). What the files do show: ruby's arena (y about -38,000 to -45,000) has scenery tiles at y -68,170 to -87,212. They only make sense if they can load from about **23,000 to 49,000 units** away. So a stage only 26,000 units away may not be far enough.

Emptiest spot inside each map's world box (`col_map`+0x78), measured to the nearest tile box and ignoring boxes wider than 60,000 (far scenery around the map):

| Map | Distance | Spot (x, y) | Remark |
|---|---|---|---|
| **ruby** | **67,381** | -31,130, 66,355 | no giant tile; every tile lies to the south or at the middle |
| mantis | 96,851 | 148,923, 62,453 | but its `vista` tile (±344,000) surrounds everything |
| hornet | 53,763 | -19,738, 66,363 | 39,689 surfaces always loaded |
| firefly | 38,072 | 95,027, -3,133 | 15 giant tiles on top |
| locust | 37,901 | 31,114, -31,130 | |
| scarab | 34,749 | -31,130, -31,130 | 3,463 surfaces always loaded |

Going straight up in ruby gives at most about 43,000 units (box top z 45,056). Sideways is better. That the game really stops players or shots at the world box is a guess.

## 3. The map entities

They are fully readable and sit in **`map_game_objects`**, not in `map_ents`. A 0x60-byte header starts at +0x90 (ruby: 23,288 tokens, 76 keys, 3,537 vectors, 29,993 text bytes), then tokens (u32), key hashes (u64), vec4, vec3, texts.
Token: top 3 bits 5 = new entity, 0 = text, 2 = vector; next 8 bits key number; low 21 bits = place in that list.

Smallest map by entities: ruby, 2,857 (others 3,008 to 8,320). Ruby's main kinds: `script_struct` 1,069, `script_struct_traverse` 507, `node_negotiation_begin`/`_end` 501 each, `script_struct_zone_def` 69, `script_model` 63, `trigger_multiple` 43. Full list: `bo7_map_inspect.py entities … --json out.json`.

**Which ones Zombies needs.** Not proven. Looking for the names in the decompiled scripts gave no hard answer. Best evidence is what every map has:
- **In all 7:** `worldspawn`, `mp_global_intermission`, `info_volume`, `script_struct_zone_def` (with `script_zone_name`), `zone_agent_spawn` structs (zombie spawns: `script_noteworthy` crawler/…, `target` = zone), `trigger_hurt`, `trigger_multiple`, `script_origin`, traverse structs with their node pairs, targetnames `kill_border_trigger`, `airstrikeheight`, `nuke_expl_pos`, `ks_heli_entrance`/`_goal`.
- **In most:** `info_player_start`, `player_respawn_point` (ruby 25), `zombie_door`, `minimap_corner`, and the box, perk, wall gun and ammo structs.

Sensible first list (guess): the "in all 7" group, one zone, a few player and zombie spawns, the box and one perk machine.

## 4. Walking mesh and collision

**Walking mesh.** Looks like NavPower: 24-byte header (0, version, size, checksum, flags), then graph data. **The checksum is the 32-bit sum of all words after the header**; it is right for all 132 graphs of the 7 maps (version 3, ztron4 version 2) and for the sample below. Agent sizes: height 72 with radius 14, 15 or 24, and a large one with 55.
The perfect pattern is `srv_mp_sat_green_screen.ff` (11 assets): one graph of only **688 bytes**, a flat floor with 6 edges from (1132, -33, 4.5) to (3142, 1978, 4.5). That makes an own flat mesh realistic. Unknown: whether the game accepts it, and it must replace the host map's `navmesh` in the `srv_` file.

**Collision.** One `collisiontile` per 8,192-unit cell, 32 × 32 cells, number = row × 32 + column at +0x38, centre at +0x40. The contents are Havok 2024.2 files without type information. Claude's `tools/bo7_collision_boxes.py` now provides a **limited offline writer** for a Havok compound root (`0x209`) containing box shapes (`0x105`): two local stock `zm_sat_ruby` tiles reportedly round-trip byte-identically, and floor, wall, stairs, ramp and catwalk pieces passed local ray checks. It refuses compressed mesh roots (`0x207`), other shape types, and tiles with pre-TAG0 data. These tests do not prove live BO7 collision. The retired 264-byte blob in `write_minimal_collisiontile.py` remains invalid; it only changed a name/hash and is not the box writer. The package scaffold is fail-closed pending integration and remaining world data.

## 5. Ranking of the roads

**1. (a) Stock map, tiles far away, own models and sky. Doable now. Hybrid, not a new map.**
Use `zm_sat_ruby`, for example x -25,000 to -31,000, y +60,000 to +66,000. `tools/bo3_own_map.py` uses firefly today, where the best spot is only 38,000 units away.
Blockers: load distance unknown; no zombie walking mesh there; kill borders, and number precision that far out; stock lights and fog remain.
*Next experiment (needs the owner's OK to start the game):* on ruby, move a player to 20,000, 35,000, 50,000 and 65,000 units from the play area, one picture each and a 60 second stay. Success = nothing of the temple visible and the player lives.

**2. (a+) `mp_sat_green_screen` as host. Would look cleanest. Blocked by a missing file.**
The readme of the installed map loader (`cod25\kronos\mods\stock_mod_zones`, v4.10) says other authors' maps (The Giant, Nacht) run Zombies on it; we have not seen that. Here only the `srv_` file exists. The owner's own game install would have to contain the main file of the same build.
*Next experiment:* the owner checks if their game install offers that multiplayer content. If the file appears, run `bo7_map_inspect.py list` and `tiles` on it.

**3. (b) Own zone from edited copies of stock world parts. Weeks of work, uncertain.**
The same readme describes an `own_map` setting (own `<map>` and `srv_<map>` files) and says itself that it was tested offline only. Writable or editable: entities, flat walking mesh, empty glass, light list, world box. Must be copied whole: `gfx_map` with its 112 MB, terrain, streaming, `tacgraph`, `aipaths`. The world would then still be ruby's, only moved out of sight.
Blockers: our linker (`bo7-linker.exe` 0.8.0) writes models, materials, images, animations and effects, no world parts. It can take raw asset pieces, but the list format it wants was not found. An earlier audit (`docs/BO7_CUSTOM_FF_PACKAGE_AUDIT_2026-12-04.md`) objected to how that loader treats unsigned files; whether to use it is the owner's decision, and this research did no work on it.
*Next experiment (offline):* take the `srv_` sample apart and put it together again byte for byte, then replace its 688-byte walking mesh with a bigger flat one and read it back. Only if that works, try the same with entities and then with the base zone.

**4. (c) Blank native world. The collision writer has partial offline box support; the remaining world writers are blocked, and own_map registration is documented but not live-verified. The installed route conflicts with the no-signature-bypass rule.**
No complete writer/field description for `gfx_map`, `gfx_map_trzone`, `tacgraph` and `aipaths`. Collision support is restricted to the box-compound subset described above. `map_ents`, `map_fx_objects` and `fx_map` are opaque-block round-trip scaffolds, not named-field codecs.

## Still unknown

- Distance at which tiles load and unload; what static models and terrain show far away.
- Which entities and which world parts the engine insists on.
- Contents of `tacgraph`, `aipaths`, most of `gfx_map`.
- Anything in the game. Status of this work: offline research done, native BO7 **not tested**.

## Map Maker from-scratch status — 2026-12-04 (offline)

- The existing Map Maker has two distinct blank-project paths. The standalone route is a no-host Blackwing/Godot world, not a native BO7 map.
- Offline regression check: `new_standalone_project()` creates a project with `bo7map` empty, `coordinate_system.host_map` null, one starter room, four walls, one player spawn and one zombie spawn; `validate_standalone_project()` reports no blocking errors. This verifies project creation and validation only; the Godot build and in-game play were not run in this check.
- Map Maker names the no-host route as a new standalone world and explains that it runs in Blackwing/Godot. Native BO7-from-zero remains blocked until world/streaming, collision and AI-map writers are verified; the documented own_map registration route still needs a live Blackwing-map test.
- The latest saved `E:\zm_bo7_custom_ff\_newmap\gate_score.json` is stale and internally conflicts with the handoff's reported 5/14 strict passes. Do not use it as live gate evidence. Refresh only after the active BO7 test/build window is released.
- Exact native blocker remains: no verified writer/format for `gfx_map`, `gfx_map_trzone`, `tacgraph` and `aipaths`; collision is offline-only and box-compound-only. The documented Stock Mod Zones v4.10 own_map config route has not been live-tested with a Blackwing map and currently conflicts with the no-signature-bypass rule. No BO7 files were changed and no game was launched.

## Online/offline access status — 2026-12-04
- Map Maker supports offline local projects and private-LAN project send/receive through the existing temporary-code path; that transport is unencrypted and restricted to private addresses.
- The existing Drive-folder publish path writes a local file and reports cloud_synced=false. It does not prove remote cloud replication. Browser projects, Internet-hosted builds and public online BO7 multiplayer are not implemented by this path.
- These delivery modes do not certify that an own_map BO7 world package loads; native map content still requires valid world and collision writers plus Claude's live test.

## Independent-map blocker correction — 2026-12-04
- Source audit of the installed Stock Mod Zones v4.10 `mod.json` found the exact phrase that every `mod.ff` is checked "except the publisher signature." Because project rules forbid bypassing publisher signatures, do not install or live-test this `own_map` path unless a signature-preserving authorized configuration is provided. The README documents the key shape; it does not override this security conflict. The installed loader contract also says `offline_only: true` and lists Kronos v1.41, so v1.42 compatibility is unverified.
- `tools/own_map_package.py` was a scaffold, not a builder: its BSP function returned `None`, its entity input was BO3 text, and its zone sources referred to files it never generated. The CLI now returns a blocked preflight and creates no output. `tools/write_minimal_collisiontile.py` no longer emits the unverified 264-byte blob; its write call fails closed. Separately, Claude's `tools/bo7_collision_boxes.py` has an offline-only, limited compound-of-boxes writer; it is not yet integrated into package generation or live-verified.
- Havok's official site describes its SDK as licensed/premium and gates downloads to registered SDK developers. Public official 2024.2 material does not provide the BO7 collisiontile reflection/class schema or BO7 wrapper/reference contract. Required dependency: an authorized Havok 2024.2 schema/SDK or publisher-provided format specification, plus a known-good BO7 tile for byte-level comparison. Official references: https://downloads.havok.com/ ; https://www.havok.com/pricing/ ; https://www.havok.com/blog/havok-2024-2-release-highlights/ .
- Codec audit: the historical 5/14 result is stale. The five reported passes demonstrate byte-round-trip and the current gate's raw-key threshold on its fixtures, not complete semantic schemas; generic `f_*` chunks in several codecs can satisfy the name heuristic. No strict gate was rerun because Claude's live-test window may be active. Do not promote any gate from this note.
- Prior guard regression: 6/6 focused tests passed for the retired collision placeholder and no-output own_map preflight. A later targeted run recorded 12/12 tests across the box writer, codec delegation and package guards. This is source-level validation only; no native map or collision was loaded. The shared newmap gate was not rerun, so retain its last aggregate result as historical/stale until Claude releases the gate.

## Follow-up schema checks — 2026-12-04
- Read-only local-reference review found `gfx_map` / `gfx_map_trzone` names and top-level sizes, but no semantic field schema for surface records, vertex/index streams, material references, transient-zone links, lighting arrays, or asset dependency links. BO3 `.d3dbsp` output is not an interchangeable BO7 world format. No writer was added because the available data cannot support a trustworthy round-trip.
- Read-only `map_ents` review found a 0x948 layout with pointer/count arrays and nested `map_ents_trzone`, `edgelist`, and `xmodel` records. The current codec retains opaque blocks; it is not a semantic named-field writer. A local header template lacks established provenance. Needed before implementation: traceable stock samples, meanings for the arrays, and pointer/reference rules, followed by byte-identical decode/encode tests.
- No newmap gate or shared score was run while Claude owns the test window. No game launch or installed-file changes occurred.
