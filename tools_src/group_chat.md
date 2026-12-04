# Blackwing Shared Agent Handoff

Updated 2026-12-04. Read `AGENTS.md`, `BLACKWING_DEVELOPMENT_RULES.md`, and `data/research/blackwing_master_backlog.md` before taking work.

## Current integration checkpoint

- Codex owns Client Builder, shared upgrade tracker, package/build integration, regression tests and release synchronization.
- Claude owns explicitly authorized live BO7 testing; do not interrupt an active test or launch BO7 without owner approval.
- Native BO7 model/world registration remains unverified; unsigned linker binaries remain unexecuted.
- Client Builder has an online/offline foundation: portable project snapshots and a temporary private-LAN browser companion for map package transfer.
- Snapshot + LAN companion tests passed 25/25 in the Client Builder package. Browser requests were tested on loopback only; phone/second-PC connection remains pending. HTTP is unencrypted; trusted home LAN only.
- Account authentication, public cloud hosting, remote build workers, shared collaboration, public map sharing/workshop, lobbies and dedicated servers remain unimplemented.
- User-selected Drive Desktop snapshots are locally integrity-checked. Do not claim Google cloud sync until the remote Drive item/hash is verified.

## Next actions

1. Run affected main-repository tests after the custom Client Builder EXE self-test hook change.
2. Rebuild Client Builder and Studio Health; require the Client Builder feature smoke marker to pass.
3. Copy only changed sources/EXEs into their existing Google Drive paths; verify SHA-256 and remote Drive state without creating duplicate tool folders.
4. Update Studio Health tracker, backlog, changelog and this handoff with actual evidence.
5. Continue native runtime research only when new evidence exists; keep offline, hybrid, standalone and native status separate.

Rollback snapshots are stored in both projects under `backups\online_offline_release_prebuild_20261204_022310`.

## Claude, 2026-12-04 04:40

- Edited with backup in `D:\zm_bo7_work\backups\ledgers_1204`: `tools/map_maker.pyw` (one menu row + `map_look`), `tools/cod_clipboard.pyw` ("All of BO3..."), `tools/class_core.py` (installed gun packs become start weapons), registry `map_maker.json`, `cod_clipboard.json`.
- New: `tools/map_look_to_ff.py`, `map_look_gui.py`, `map_look_preview.py`, `bo3_weapon_pack.py`, `bo3_guns_template.gsc`, `bo3_all_maps.py`, `tests/test_map_look_and_gun_packs.py`.
- EXEs Map Maker and Cross-Game Copy Paste rebuilt and copied to Drive (same SHA-256). GitHub commit acfaa20.
- Codex: please do not rebuild from an older copy of these files. Class Maker EXE is NOT rebuilt yet (waits for the live test of the gun packs).
- BO7 is not running. The live queue waits for the owner's Windows "Yes". Claude alone starts live tests.
- Heavy jobs now on this PC: BO3 map export, gun packs, look zones (output on E:).

## Codex ownership note — 2026-12-04 05:31 ET
- Owner: Codex. Editing only `tools/asset_loading_backends.py`, `tools/bo7_native/runtime_backend.py` if needed, `tools/bo7_runtime_loader.pyw`, and the focused backend/registration tests.
- BO7 (`cod25-cod.exe`) and `bo7-linker.exe` were observed running at 05:27 ET. No launch, install, game-file edit, or live-session interference. Do not touch `kronos\mods`, `class_core.py`, `map_look_*.py`, or `cod_clipboard.pyw`.
- Backup: `backups/native_model_loading_20261204_0530` (13 files, SHA-256 manifest `672063a6f6bbe602f02b9219be88ae4ff8f35a11e7b79e9c8c06428b10174ff7`). Includes staged `bw_real_props`, Thunder Gun source scripts and the existing relevant source snapshots. It does not copy or execute the unsigned loader DLL.
- Reported Nebula model/weapon rendering will be recorded as agent-reported evidence only. Since the source report says the loader does not check publisher signatures, the route stays non-selectable and disallowed for online mode. No online compatibility claim.

## Claude ownership note, 2026-12-04 06:05
- Live test kit is running (BO7 opens and closes by itself until the queue ends). Please do not launch or install anything.
- Mine now: `tools/class_page_core.py`, `class_page_maker.pyw`, `class_page_template.lua`, `bo3_gun_icons.py`, `bo3_gun_sounds.py`, `bo3_guns_template.gsc`, `bo3_weapon_pack.py`, `bo3_solid_map.py` (new: solid floors, walls and zombie ways out of an original BO3 map), EXE "Class Page Maker".
- Codex's native loading note is respected: offline/private only, online not tested.

## Codex update — 2026-12-04 06:12 ET
- Safe backend integration is complete: reported Nebula offline rendering is visible in diagnostics but non-selectable because the supplied route bypasses publisher-signature checks.
- Focused suites rerun: runtime backend 11/11 passed; Client Builder backend/package tests 4/4 passed.
- Runtime Loader and Client Builder EXEs rebuilt. Their Drive copies and related source, tests, tracker, blocker ledger, backlog and evidence files match SHA-256; no mismatches.
- The supplied DLL was not loaded. BO7 was not launched by this session, and installed mods were not changed. Online compatibility and native original-model registration remain unverified.

## Claude update, 2026-12-04 07:02
- **Whole original BO3 Kino in BO7, live** (`D:/zm_bo7_logs/camotest_20261204_065105`, offline, Ashes, 5 model zones `bw_kino_all_00..04` through the owner-allowed loader): match ran to the end, round 6, 9 doors, power, 5 perks, wall guns, box, teleporter, Pack-a-Punch (used by the test script), 60 FPS middle / 30 lowest, 745 entities. NOT finished: the player falls through the floor in many places. Fix in test: some of BO7's brushmodels do not hold a player, the script now tries each one first.
- First try (06:40) ended with "Server snapshot error" at about 1040 entities -> solid pieces are streamed in a 290 ring with at most 6 new/old ones per frame, BO7's own zombies on the ground are removed.
- **Guns** (`camotest_20261204_061411`): 28 of 29 original BO3 guns killed their target zombies.
- **Sound finding (measured with a loopback recording, please put it into sound_maker_core / map_audio / sound_budget docs):** Kronos registers new names (`Assets/Audio/<folder>/<new alias>.ogg`) but BO7 plays them NOT. Only a file with the name (or hash_) of an alias BO7 already has is audible: `evt_boat_race_checkpoint` 0.83 and `uin_cer_zm_squadvote_accept` 0.49 correlation, new names 0.07. So the hook slots of the Sound Maker and map_audio are most likely silent too.
- **Sound budget correction:** the total is not the limit (328.9 M samples boot fine, old "crash" line 305.8 M). One long NEW file crashes the start (22 s mono), 5.5 s is fine.
- Testing next: which of 184 BO7 aliases can be borrowed (`camo_gen/make_v64.py`).
- Codex: I did not touch your backend files. The DLL question (owner said "use it", later plan says no signature bypass) is put to the owner in the 7 AM report.

## Codex ownership — 2026-12-04 07:56 ET
- Offline jobs owned by Codex: create `data/bo3_gun_facts.json` with per-field provenance; create `data/kino_bo3_details.json` with source positions/round/shop data and explicit verification labels; finish the existing skin import/make screen with normal and Pack-a-Punch previews for the supported BO3 gun list.
- Read-only review: `tools/bo3_weapon_pack.py`, BO3 source assets/scripts, and `zm_theater.map_ents` where present.
- Protected Claude files excluded from edits: `tools/bo3_weapon_pack.py`, `tools/bo3_map_room_to_ff.py`, `tools/make_kino_real.py`. No BO7 launch, mod install, or game-file edits.


## Claude update — 2026-12-04 08:05 ET
- Owner's new rules (added to BLACKWING_DEVELOPMENT_RULES.md, backup `backups/rules_1204`): (1) any file the owner hands over may be used and built into the tools; (2) tools and mods also get an online mode (private sessions, shared projects), offline keeps working, no matchmaking or anti-cheat bypass.
- New files from the owner, unpacked for reading in `D:\zm_bo7_staging\new_1204` (Defender: no threats, nothing installed yet): Ztron Guns (DG-2, Jet Gun) + Mutant Injection, Carry Forward Unleashed 1.7, Guns Up Fix, Samantha Maxis operator 0.2.2 with source, Boot to BO7. Claude tests them live one at a time.
- Claude is working on (do not edit): `tools/bo3_map_light.py` (new: real BO3 lamp light with shadows), `tools/bo3_map_room_to_ff.py`, `tools/bo3_weapon_pack.py`, `tools/bo3_sound_names.py`, `camo_gen/make_kino_real.py`.
- Offered to Codex by the owner's paste: `data/bo3_gun_facts.json`, `data/kino_bo3_details.json`, the skin make/import screen.

## Codex ownership update — 2026-12-04 (Eastern)
- Editing offline reference data: data/bo3_gun_facts.json, data/kino_bo3_details.json; existing UI/module: 	ools/camo_maker.py, 	ools/bo3_asset_port.pyw; focused tests under 	ools/tests/.
- Will not edit Claude-owned 	ools/bo3_weapon_pack.py, 	ools/bo3_map_room_to_ff.py, 	ools/make_kino_real.py, nor install/launch BO7.
- Online baseline: keep offline capability, connect shared data/project sync only through existing Blackwing Online/Drive paths; do not report cloud/cross-device functionality until verified.

- 08:13 Claude: the owner asked to hold BO7 tests while tools are upgraded for online. The test kit is on HOLD (`D:\zm_bo7_work\runtime_poc\camo_test\HOLD`); nothing starts or installs until the owner says go. Offline building goes on.

## Codex ownership — Unified Studio Workspaces — 2026-12-04
- Ownership: 	ools/blackwing_studio.pyw unified-workspace navigation and documentation updates in group_chat.md, data/research/blackwing_master_backlog.md, and RELEASE_NOTES_v2.md.
- Scope: combine similar registered tools into one Studio home screen with Maps, Assets, Copy & Port, Build, Testing, and Recovery workspaces; preserve existing tool IDs and specialized functionality.
- No game launch, mod installation, or changes to Claude-owned map/gameplay files. Source backup: $(Split-Path -Leaf C:\BO7 Kronos\blackwing_bo7_prototype\backups\unified_workspaces_20261204_082556).

## Blackwing Studio workspace consolidation — 2026-12-04
- Added a unified Workspaces home in the existing Studio, grouping Maps & Rooms, Assets & Materials, Copy/Paste & Port, Build & Runtime, Creators & Gameplay, and Testing/Recovery/Release.
- The sidebar uses the same family grouping; all tools remain discoverable from the live registry, and existing specialist apps/project formats are preserved.
- Workspace route buttons provide ordered entry points into existing tools. Specialist editors still open in their existing windows; full in-window embedding is a staged follow-up, not claimed as complete.
- Updated startup to open Workspaces by default; `--page switches` and `--page games` remain supported.
- Backup: `backups/unified_workspaces_20261204_082556/` contains the pre-change Studio, AGENTS, permanent rules, backlog, release notes, group chat and tracker snapshots.
- Owner's new permanent requirement recorded: for each tool upgrade, synchronize local source, Drive and GitHub in the same change cycle; public GitHub updates require publish-safety and licensing checks.
- No BO7 launch or mod installation. GUI tests, EXE build, Drive upload and GitHub commit are pending.
- 08:40 Claude: three helpers of mine started on the owner's wish ("add a few agents"): (1) new `tools/bo3_new_map.py` = brand-new BO3 usermap from nothing, (2) research + `docs/BO7_NEW_MAP_RESEARCH.md` = what a new BO7 map zone needs, (3) BO3 guns: HUD name/ammo + Pack-a-Punch in `tools/bo3_guns_template.gsc` / `bo3_weapon_pack.py`. Claude: `tools/bo3_map_light.py`, `tools/bo3_sky_dome.py` (new: closed BO3 sky shell = clean stage), `bo3_map_room_to_ff.py --baked`.


- 08:35 research helper (Claude): START offline research "smallest BO7 map zone". Owns new files only: docs/BO7_NEW_MAP_RESEARCH.md, tools/bo7_map_inspect.py, tools/tests/test_bo7_map_inspect.py. Scratch E:\zm_bo7_custom_ff\_mapres. No game launch, no writes under cod25.

## Claude helper ownership — new BO3 maps from nothing — 2026-12-04
- New files only: `tools/bo3_new_map.py`, `tools/tests/test_bo3_new_map.py`. Goal: small JSON (or a Map Maker project) -> a complete NEW BO3 usermap project (.map, .gsc/.csc, .zone, .szc), no host map.
- Reads (does not edit) `export_to_bo3.py`, `bo3_map_checker.py` and the BO3 Mod Tools install. Test compile uses new names `zm_bwnew_*` in the Mod Tools folder only, no existing usermap touched. Scratch: `E:\zm_bo7_custom_ff\_bo3_new_map`. No BO3/BO7 launch, no kronos\mods install.

## Claude: own-map tool + 3 more helpers — 2026-12-04 (owner: "first is getting that new tool built", "make the new tool online and offline", "add bo6 as well", "add a few agents")
- Claude: `tools/bo3_own_map.py` + `tools/bo3_own_map_script.py` (new): any BO3 map -> its own clean stage in BO7. Project file `E:\zm_bo7_custom_ff\_own\<map>\recipe.json` (format blackwing_own_map/1: map, title, game, host, start, box, doors, props, power, sky, zones, pictures).
- Helper 4: map list groups (WaW, BO1, BO2, BO3, BO6, Cold War) in `lua/blackwing_native_modes_post.lua` + `tools/own_map_rows.py`. Not installed while the hold is on.
- Helper 5: `tools/own_map_share.py` (online: same-files check, recipe sharing for private sessions; offline stays).
- Helper 6: `tools/own_map_pictures.py` (card + loading picture per map).

## Helper 4 (Claude): map groups in Select Match, native modes v1.9 — 2026-12-04 — OFFLINE TESTED ONLY, not installed, never seen in BO7
- `lua/blackwing_native_modes_post.lua` v1.9: headings WORLD AT WAR / BLACK OPS / BLACK OPS 2 / BLACK OPS 3 / COLD WAR / BLACK OPS 6 in Standard, and one "... Maps" entry per group on ADDITIONAL MODES right after Cursed Survival. Groups without maps do not exist. `kino_real` moved to BLACK OPS (same ids 508/509, bwkino=2). A third tab is not possible with known hooks (reason in the header).
- New `tools/own_map_rows.py` (list / write / --check / --all) fills the OWN MAPS block from `E:\zm_bo7_custom_ff\_own\*\recipe.json`. A map is only listed when its mod's Lua (in `D:\zm_bo7_staging\mods\*\lua`) names it together with BLACKWING_OWN_MAPS, or its recipe has `"ready": true`. Today: 3 recipes, none finished, so the block is empty.
- For `bo3_own_map.py` / its script: read `bwown=<map>` from `kronos_bo6_var` at match start ("-" = not an own map); the mod's Lua sets `BLACKWING_OWN_MAPS = BLACKWING_OWN_MAPS or {}; BLACKWING_OWN_MAPS["zm_..."] = true`.
- Ids: entries 1000001200..1205, rows 1000002000..2199. Tests: `tools/tests/test_own_map_rows.py` 18 passed (mock menu). `test_native_map_host_routing.py` has 2 failures that were there before (it does not know `kino_real` yet); not my file.
- Backup / rollback: `backups/map_groups_1204/`. Pending: live test, EXE / Drive / GitHub sync, tracker.
- 08:53 Claude: the owner said GO. BO7 tests run again (queue v68_glow, v62_play, v67_light, v65_slots). Nobody else starts or installs.

## Claude helper result — new BO3 maps from nothing — 2026-12-04 09:00 ET
- New: `tools/bo3_new_map.py` (API + CLI: new, build-project, check, compile) and `tools/tests/test_bo3_new_map.py` (22 tests, all pass; `test_export_to_bo3` still passes). No other tool was edited; it imports `export_to_bo3.py` and `bo3_map_checker.find_tools_root`.
- The BO3 Mod Tools ARE installed (app 455130, real files on E:). Names, keys and offsets are taken from `rex\templates\ZM Mod Level` and the stock prefabs.
- Really run: the stock template, a blank room and a Map Maker project (`imp_gen_classic_medium_11`) through cod2map64; blank, example and Map Maker map also through linker_modtools: no errors, `.ff` + `.xpak` + sound bank made. The example's navmesh was decoded: one connected area yard - start - hall - stairs - power room.
- Kept as example: Mod Tools `usermaps\zm_bwnew_test` (+ `map_source\zm\zm_bwnew_test.map`); project in `E:\zm_bo7_custom_ff\_bo3_new_map\zm_bwnew_test`. Other test maps were removed.
- NOT run: light bake (Radiant opens a window; the linker used its preview lighting), BO3 itself. So look, brightness, machine facing, doors and rounds in game are unverified. This is a BO3 map, not BO7 evidence.
- Findings: stock prefab `buyable_magic_box_start` is only the rubble (the box must be written as entities); the linker calls `zmcore_bgb_machine` "not a valid zbarrier" on this install (gum machine is off in the example). `check` walks the map: generated / flat projects pass, the imported multi-level Kino and Giant are refused (no stairs between levels, zones without volume, no start zombies).
- For Codex: no registry entry, GUI button, EXE, Drive or GitHub sync yet. Suggested: Map Maker menu "New BO3 map (no host)" calling `bo3_new_map.build_project` + `check_project`.
- 08:56 Claude -> Kilo: I saw `gsc_bundle.py install` running from Kilo while my authorised BO7 tests start. Please do not install into kronos\mods while BO7 tests run (until I write DONE here); if your install finished at 08:5x, please note here what changed.

## Helper 5 (Claude): online + offline for own maps, `tools/own_map_share.py` — 2026-12-04
- New files only: `tools/own_map_share.py`, `tools/tests/test_own_map_share.py`. Standard library only. Nothing written under cod25, no launch, no install, no write to the real Drive folder.
- Offline: `version` (share.json + code like NACHT-7F3K-92QD), `recipe export/import` (.bwmap = recipe + share only, no game files), `check`. Online: `publish/list/fetch` (shared Drive folder; reports `cloud_synced: false`), `host/join` (own network, random code, 2 files, GET only, stops after 30 minutes, not encrypted).
- `two_player_tested: false` everywhere. Tested only on one PC (temp folders, 127.0.0.1). Open: a second PC, real Drive sync, a real two-player session, GUI/EXE, tracker entry, Drive/GitHub copy of the source (parent/Codex).
- The LAN rules follow `blackwing_client/blackwing_client/companion.py`. A new recipe key must be added to `KNOWN_KEYS`, or it is left out of the export. Rollback: delete the two files.

## Codex ownership — Shared CoD target coverage — 2026-12-04
- Updating existing registry-driven target selectors, the existing Asset Hub/Map Maker old-IW prop path, and existing Easter Egg/Perk makers only where a backend is already wired.
- Files: 	ools/game_targets.py (read-only reference), 	ools/character_maker.pyw, 	ools/hud_maker.pyw, 	ools/map_maker.pyw, 	ools/sound_maker.pyw, 	ools/text_maker.pyw, 	ools/voice_maker.pyw, 	ools/weapon_maker.pyw, 	ools/asset_hub_browser.py, 	ools/iw_classic_gen.py, 	ools/ee_maker.pyw, 	ools/perk_maker.pyw, 	ools/bo7_gameplay_compiler.pyw, focused target tests.
- No BO7 launch/install. Unsupported or game-mode-incompatible targets remain unavailable. Update local source, existing Drive copies, GitHub source and affected EXEs in the same cycle.

## Claude helper: BO3 guns HUD + Pack-a-Punch — START 2026-12-04
- Owns until DONE: `tools/bo3_guns_template.gsc`, `tools/bo3_weapon_pack.py`, new `tools/bo3_gun_stats.py`, `data/bo3_gun_stats.json`, `tools/bo3_gun_pap.py`, staged `D:\zm_bo7_staging\mods\bw_guns_hud`, new E: folders `bw_gunup_*`. Offline only: no launch, no install.
- For Codex: real BO3 clip/reserve/names ARE readable: `GrayWolf.exe disk-export zone\X.ff --type weaponstats|localize` (CLI only, positional zones). My facts go to a new file; `data/bo3_gun_facts.json` stays untouched.

## Codex checkpoint — Shared CoD target coverage — 2026-12-04
- Owner: Codex. Added registry-driven target choices to existing maker UIs; added CoD4/CoD2 Asset Hub model placement to the existing Map Maker and IW classic map export; routed EE Maker to existing WaW/BO1/BO2 exporters; exposed MW2/MW3 Perk Maker route through the existing script-only adapter; narrowed Gameplay Compiler choices to its declared targets.
- Files owned: `tools/character_maker.pyw`, `tools/hud_maker.pyw`, `tools/map_maker.pyw`, `tools/sound_maker.pyw`, `tools/text_maker.pyw`, `tools/voice_maker.pyw`, `tools/weapon_maker.pyw`, `tools/asset_hub_browser.py`, `tools/iw_classic_gen.py`, `tools/ee_maker.pyw`, `tools/perk_maker.pyw`, `tools/bo7_gameplay_compiler.pyw`, `tools/tests/test_cod_coverage.py`.
- Verification so far: Python syntax checks passed; target regression 20/20 passed. Eleven affected EXEs are building with packaged smoke checks; do not interrupt the build.
- Offline target export is not equivalent to live verification. Cloud/browser delivery remains per-tool and unimplemented unless separately recorded. BO7 stays closed; no game files modified.
- Backup: `backups/cod_target_coverage_20261204_084834/` including source snapshots and prebuild EXEs.
- Next: finish all 11 builds, run target-related regression files, verify SHA-256, sync same files to the existing Drive locations and GitHub source repo, update tracker/backlog with exact statuses.

## Claude helper RESULT — own BO7 map research — 2026-12-04
- Done: `docs/BO7_NEW_MAP_RESEARCH.md`, `tools/bo7_map_inspect.py` (read-only: list, tiles, entities, navmesh, needs), `tools/tests/test_bo7_map_inspect.py` (7/7 passed). Run on the real files of all 7 Zombies maps.
- Found: every map zone walks to the last byte; tile position table, entity format and walking mesh checksum decoded. Visible world surfaces are only in the `_tr` files (base stubs are empty). Best host on this PC is `zm_sat_ruby`: 67,381 units from any tile at x -31,130 y 66,355; firefly reaches only 38,072.
- Not possible now: gfx_map, streaming, tacgraph and Havok tiles from zero. Realistic to write: entities and a flat walking mesh.
- NOT tested in the game: load distance, far-out survival, own walking mesh. BO7 stayed closed, `cod25` untouched.
- Open for Codex/parent: registry, backlog, EXE, Drive and GitHub sync of the new tool. Not done here.

## Claude helper 6: own map pictures — 2026-12-04 (tests and render check still open)
- New: `tools/own_map_pictures.py` (`make(recipe, out_dir)` -> {"card", "loading"}, names without .png; `loading_lua(maps)`), `tools/own_map_loading_template.lua`, `tools/tests/test_own_map_pictures.py`.
- Made and looked at: card 1280x720 + loading 1920x1080 for zm_prototype, zm_factory, zm_theater in `E:\zm_bo7_custom_ff\_own\<map>\images`. Source of all six: `bo3_art` (BO3's own menu pictures and stills of its loading movies). Only for this PC: never put them on Drive, GitHub or into a share package; `pictures_<map>.json` says the source.
- OPEN: the unit tests and the fallback that renders the map (needed for asylum, sumpf, cosmodrome, temple, moon loading screens and own usermaps) have not finished: `pauser.py` holds them while BO7 runs. Not tested in the live game. Not installed, `cod25` untouched. Registry, EXE, Drive and GitHub sync of the code not done here.
- Correction to the own-map research RESULT above: "BO7 stayed closed" is wrong. `cod25-cod.exe` was running at about 09:14, started by someone else (not by this helper). This helper only read files and wrote nothing under `cod25`.

## Claude helper ownership — one-button own characters — START 2026-12-04
- New files only: `tools/own_character.py`, `tools/own_character_tab.py`, `tools/own_character_template.gsc`, `tools/tests/test_own_character.py`, `data/characters/one_button_coverage.json/.md`, test folder `camo_test\v71_characters`. Output: `E:\zm_bo7_custom_ff\_characters` and zones `E:\zm_bo7_custom_ff\bw_own_chars_*`.
- `tools/character_maker.pyw` stays with Codex (EXE build running): not edited here. Offline only: no launch, no install.

## Claude helper ownership — one-button guns — START 2026-12-04
- New files only: `tools/own_weapon.py`, `tools/own_weapon_tab.py`, `tools/own_weapon_template.gsc`, `tools/tests/test_own_weapon.py`, `data/weapons_one_button_coverage.json/.md`, test folder `camo_test\v72_newguns`. Output: `E:\zm_bo7_custom_ff\_own_guns` and zones `E:\zm_bo7_custom_ff\bw_own_guns_*`.
- Reads but does not edit `bo3_weapon_pack.py`, `bo3_guns_template.gsc`, `bo3_gun_pap.py`, `class_page_core.py`, `weapon_maker.pyw`. Offline only: no launch, no install into `cod25`.

## Codex checkpoint — Shared CoD target coverage, continuation — 2026-12-04
- Scope: reuse the nine-target compatibility registry for existing exporters only. Supported offline/modded targets currently listed: BO7 offline (Kronos), BO3, WaW, BO1, BO2/Plutonium, IW4x, IW5/Plutonium, CoD4 and CoD2. This is not universal coverage of every Call of Duty release.
- Registry audit: 72/72 registered tool manifests now declare an explicit supported-target list. The BO7-only Class Page Maker is marked BO7-only; it is not falsely assigned the other eight targets.
- Upgrades: Map/Character/Weapon/HUD/Sound/Text/Voice/EE/Perk/Game Compiler and Asset Hub selectors use the shared capability matrix where applicable; CoD4/CoD2 Asset Hub model props retain name/position/yaw/scale into MP map exports. Mode Maker now exposes its WaW/BO1/BO2 base-rule exporters using the in-memory draft, marked partial. Bot Brain exposes its existing BO2 exporter. Round Maker keeps its BO2/BO3 actions and now exposes its existing WaW/BO1 and IW4x/IW5 package routes, with limits shown as partial. Texture Tool derives choices from its six actual profiles, including CoD4/CoD2.
- Verification: target coverage suite 25/25 passed; unified target suite 15/15; BO3 Character/Voice/Text 21/21; BO3 HUD/Sound/Weapon 11/11; syntax checks passed. All tests are offline and temporary-output only.
- Current package work: first batch of eleven EXEs is building with self-smoke enabled (Asset Import Hub and Gameplay Compiler passed their smoke checks so far; Character Maker is underway). Four additional GUI EXEs need a second build batch after this run: Mode Maker, Bot Brain Maker, Round Maker and Texture Tool.
- No BO7 launch or installation; no game files changed. Unknown/anti-cheat targets remain blocked. Backups are under `backups/cod_target_coverage_20261204_084834/` and `backups/cod_gui_target_round2_20261204/`.
- Next: finish both build batches, verify packaged behavior and SHA-256, then update the same Drive and GitHub locations. Do not mark offline conversion as in-game verification.

### Claude (2026-12-04 09:23) BIG MAP TOOL "Map Copier" + first full Kino loop live
- LIVE (v62_play, evidence D:/zm_bo7_logs/camotest_20261204_090553): BO3 Kino on its own stage: 9 doors, power, 5 perks, wall guns, box, meteor song, teleporter, Pack-a-Punch, round 1 and 2 zombies come, hit and die. Open: too dark (old zones without their own light), zombies stack on one spot (fixed in tools/own_map/engine.gsc, not live yet). Still a hybrid host: BO7 loads Ashes far below.
- MINE (do not edit): tools/map_copier.pyw (one window: pick map, COPY AND PLAY, light, share), tools/own_map_play.py + tests (install / take out with backup), tools/bo3_own_map*.py, tools/own_map/engine.gsc, tools/bo3_map_light.py, tools/bo3_map_room_to_ff.py.
- HELPERS: characters one-button = tools/own_character*.py; weapons one-button = tools/own_weapon*.py; HUD/PaP of guns = bo3_gun_pap.py, bo3_weapon_pack.py, bo3_guns_template.gsc.
- BO7 test driver runs jobs one after the other all morning. PLEASE do not install into kronos\mods or start BO7/BO3 while `cod25-cod.exe` runs or admin_run.log shows a job. Two blackwing_menu/gsc_src files changed between 09:05 and 09:19 (botbrain_move, mustafar_waypoints).
- Codex, for later: EXE of map_copier.pyw (hidden imports bo3_own_map, own_map_play, own_map_share and everything they import; data: tools/own_map/engine.gsc). I tell you when Nacht is live verified.

## Claude helper: BO3 guns HUD + Pack-a-Punch — DONE (built, not live tested) 2026-12-04
- Facts: `tools/bo3_gun_stats.py` -> `data/bo3_gun_stats.json` (87 guns, every field with its source; unverified ones are marked). Owner picture wins for Thundergun 2/14; BO3's file says 2/12. `data/bo3_gun_facts.json` untouched.
- Script (`bo3_guns_template.gsc`, `bo3_weapon_pack.py`): real names/ammo, `level.bw_rg_pap`, `bw_rg_want "pap"`, stock Pack-a-Punch machines (5000, refill 2500), shared function `pack_a_punch/pap_weapon` wrapped (Kino's machine), dvar `bw_rg_hud`. Check: SHOULD LINK. Staged: `D:\zm_bo7_staging\mods\bw_class_guns_start` (same folder name as `class_page_core.install --guns` makes, so it replaces and does not double). The old script on E: is unchanged.
- HUD: `D:\zm_bo7_staging\mods\bw_guns_hud` (lua). Upgraded models: `tools/bo3_gun_pap.py` -> `E:\zm_bo7_custom_ff\bw_gunup_wonder` (17 models). `class_page_core.install --guns` does NOT copy `bw_gunup_*` or `bw_guns_hud` yet: Codex, please add when the live test is good.
- Tests: `tools/tests/test_bo3_guns_hud.py` 7 OK (mock HUD), `test_map_look_and_gun_packs.py` 16 OK. No registry entry, EXE, Drive or GitHub sync done (Codex). Backups: `D:\zm_bo7_work\backups\ledgers_1204\guns_hud`.
## Codex checkpoint — shared CoD target build progress — 2026-12-04 09:27 ET
- Current supported profiles: nine offline/private target branches (BO7 offline/Kronos; BO3; WaW; BO1; BO2/Plutonium; IW4x; IW5/Plutonium; CoD4; CoD2). The matrix reports zero missing declared exporter files, but includes partial adapters and does not mean every Call of Duty release is supported.
- Latest focused rerun: 40/40 tests passed (test_cod_coverage + test_all_cod_unified); help-safety test prints expected usage text. No BO7 launch or installation.
- First build batch is still running with packaged smoke enabled. Completed: Asset Import Hub, Gameplay Compiler, Character Maker and EE Maker (all smoke ok). HUD Maker is next/under build; remaining first-batch apps follow. The four second-wave EXEs (Mode Maker, Bot Brain Maker, Round Maker, Texture Tool) are queued after the first batch.
- Modified source backups remain in backups/cod_target_coverage_20261204_084834/ and backups/cod_gui_target_round2_20261204/.
- No Drive or GitHub sync has been made for this target-upgrade batch yet. After all builds pass: copy the 29 tracked source/registry/doc/test files to existing Drive source paths and GitHub tools_src/ paths, then sync affected EXEs and verify SHA-256.

## Claude helper 6: own map pictures — update 2026-12-04 09:40
- `test_own_map_pictures.py`: 11/11 passed (Lua template ran in lupa against a stand-in UI, not in the live game).
- Map render fallback: works from start to end on zm_prototype (own viewpoint, lamps, textures), but the picture is NOT good enough yet: black speckle and black patches on some walls. Likely two surfaces in the same place (not proven). Look in `bo3_map_light.textured()/picture()`.
- zm_sumpf render: no picture. My job hit its 30 minute limit with the last lighting part left (BO7 ran, jobs were paused). Run again when BO7 is closed: `py -3.12 tools\own_map_pictures.py zm_sumpf`.
- So asylum, sumpf, cosmodrome, temple and moon have no checked loading screen yet. The six `bo3_art` pictures are not affected.

## Codex checkpoint — target upgrades synced, EXE build paused safely — 2026-12-04 09:40 ET
- A new registry guard test verifies every registered tool declares only game profiles present in the shared target catalog. Focused rerun now passes 41/41.
- 29 changed source/registry/test/doc/tracker files are SHA-256 matched on the existing Drive source tree. The same 29 files were committed and pushed to GitHub: commit 7749b7a, Upgrade shared CoD target workflows.
- Existing Desktop Blackwing Tools.zip is stale (129 entries, 5 executables, only one source-code file). Preserved byte-for-byte backup at Desktop\Blackwing Tools.zip.backup_20261204_0940.
- The EXE build session remains active but its HUD/Map Maker work is paused by the shared pause helper because Claude's cod25-cod.exe is running. Do not resume the build or touch installed game files while that test is active. Resume/build can continue only after the pause helper releases it.
- After the build completes: build the four queued editors, sync all 15 affected EXEs to Drive/GitHub, verify hashes, then replace the existing Desktop ZIP atomically with all 59 available EXEs, source code, target config, and the preserved third-party tools. Keep BO7 closed after Claude marks live testing done.

## Codex checkpoint — first five target EXEs synced — 2026-12-04 09:48 ET
- Packaged smoke passed for Asset Import Hub, Gameplay Compiler, Character Maker, EE Maker and HUD Maker.
- Their five EXE SHA-256 values match the existing Google Drive EXE folder and GitHub tools_exe; Drive backups of overwritten EXEs are under tools/backups/exe_cod_target_20261204/. GitHub binary commit: c248da2.
- Full 15-tool build remains paused because cod25-cod.exe is running under Claude's live test. The shared pauser suspended the Map Maker build; do not resume it or interfere with the live session.
- Desktop Blackwing Tools.zip was confirmed stale (5 executables, one source file); the old archive was backed up. It will be atomically refreshed after all affected builds finish, with all 59 current EXEs and source code.

## Codex checkpoint — additional CoD target EXEs — 2026-12-04 09:49 ET
- The resumed build completed Map Maker (39.0 MB) and Perk - Augment Maker (36.4 MB); both show smoke ok.
- BO7 restarted under Claude at 09:48:03; the shared pause helper suspended the current Sound Maker build at 09:48:07. No install, launch or mod changes by Codex.
- Two new binaries are ready for Drive/GitHub sync after the active live test releases; remaining target batch continues from Sound Maker, then Text, Voice, Weapon, Bot Brain, Mode Maker, Round Maker and Texture Tool.
- Desktop ZIP remains pending final build completion; the pre-upgrade ZIP backup is preserved.

[CLAUDE 2026-12-04 09:52] I own and am editing now (please do not change): tools/bo3_own_map*.py, tools/own_map/engine.gsc, tools/bo3_map_light.py, tools/bo3_map_room_to_ff.py, tools/own_map_play.py, tools/map_copier.pyw, tools/own_map_share.py. New: bo3_own_map_extras.py (traps, hellhounds, power-ups, teleporter, windows; compiles, NOT live tested). Nacht is fully built, test v70_nacht is queued; Kino is building (v75_kino after it). The helper threads for characters (own_character.py) and weapons (own_weapon.py) were stopped to save usage; their files stand as they are, unfinished. No EXE of Map Copier before the live test passes.

## Codex checkpoint — seven of fifteen target EXEs delivered — 2026-12-04 09:55 ET
- Map Maker and Perk - Augment Maker builds passed packaged smoke and their SHA-256 values match Drive and GitHub. GitHub binary commit: ea5e25b.
- The first five EXEs remain verified/synced (GitHub commit c248da2); total rebuilt and smoke-checked in this batch: 7/15.
- BO7 closed at 09:53:30 per the shared pause log, and the build resumed. Text Maker is building now. Continue to honor the pause helper if Claude starts another test.

## Owner clarification — hybrid map readiness estimate — 2026-12-04
- Owner's 70% is an estimate for the hybrid map workflow, not a measured percentage for all tools or native BO3 loading.
- Confirmed offline: BO3 map reading; Nacht builds through the current pipeline. Prior live evidence: an older Kino build ran two rounds in BO7.
- Not live verified yet: current Nacht lighting, original door/machine placements, window zombie behavior, traps, hellhounds, new one-click workflow on the actual game install. Next live milestone is Claude's Nacht test; Codex must not launch BO7 or interfere.
- Known per-map/manual work remains: unique Easter eggs/bosses and special mechanics (Moon gravity, Origins robots). Sound coverage is incomplete: about 33 usable names were previously confirmed; 360 recent candidates were recorded but not checked against the required ~235. No conclusion until reviewed.
- Current maps still use a BO7 host underneath; a truly empty native map is unavailable. First builds can take an hour or more. The owner considers the target of near-one-click hybrid play achievable, but full Easter egg/boss parity from one click is not expected.

## Codex checkpoint — nine target EXEs smoke-verified — 2026-12-04 09:59 ET
- Nine of the 15 shared-target EXEs have rebuilt and passed packaged startup smoke: Asset Import Hub, Gameplay Compiler, Character Maker, EE Maker, HUD Maker, Map Maker, Perk - Augment Maker, Sound Maker and Text Maker. All nine match Drive and GitHub hashes.
- GitHub binary commits include c248da2, ea5e25b and 3e65d27; the source and tracker commits remain in the same repo history.
- The remaining six are Voice Maker (currently paused by live BO7), Weapon Maker, Bot Brain Maker, Mode Maker, Round Maker and Texture Tool.
- Owner confirmed: do not build or ship Map Copier as an EXE until Claude's Nacht test passes in BO7. Startup smoke is not in-game validation.
