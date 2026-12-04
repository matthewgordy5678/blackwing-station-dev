# Blackwing Station for BO7 (Kronos) - v2 release notes (DRAFT)

Repo: github.com/matthewgordy5678/blackwing-station-bo7. Requires Kronos.
Mods: blackwing_menu, blackwing_hud_styles, blackwing_rooms (test).
TESTED = seen working in game. UNTESTED = built and log-checked but not yet seen on screen. Update the marks after running TEST_CHECKLIST.md, before posting.

## Menus (built into BO7's own pages)
- BLACKWING PASS as a 5th tab on the top COD bar, 30 tiers, Essence rewards; F9 opens a full-screen page too. TESTED (tab seen; the white-picture fix is UNTESTED)
- Main-menu takeover with F6: PLAY, HEROES, MODES, PERKS, RELICS, BOTS. UNTESTED
- Select Match: 4 new Zombies modes (Blackwing Outbreak, Gun Gauntlet, Sith Overdrive, Force Sandbox) plus a BLACKWING STATION map section. UNTESTED (log shows 102 rows published, not seen on screen)
- Operators page: Blackwing heroes added as era tabs inside BO7's own page; the picked hero's body is used in match. UNTESTED
- F7 mod menu v3.0: PLAY, HEROES, MODES, PERKS, WEAPONS, SANDBOX, BOTS, RELICS. TESTED

## Gameplay
- 215 custom perks plus BO7 perks with levels 1-6, Wunderfizz grid, live perk bar. TESTED (perk HUD confirmed good)
- Computer teammates: friendly AI via Forge Tools, up to 71, follow/revive/regroup/dismiss. TESTED (71 spawned without failure)
- Squad scorecards with hero names and portraits. UNTESTED in this build
- F5 match rules (zombie speed, headshots only, difficulty, hardcore, vampire, start round, drops). TESTED earlier, recheck for v2
- Relics, curses, challenges, career. UNTESTED in v2
- Star Wars weapon box and 19-gun Gauntlet (111 BO3 guns mapped to BO7 guns). UNTESTED, not yet in the zip

## HUD
- 11 HUD themes in the game's own HUD option: World at War, Black Ops 1, 2, 4, 6, Black Ops 7 (Blackwing), Infinite Warfare, WWII, Vanguard, MW Remastered, CS:GO. UNTESTED in latest build

## Maps (look-alike rebuilds from BO7 props on existing maps)
- Mustafar on Kowakujo, Blackwing Station on zm_sat_ruby, Harvest Feast on zm_sat_firefly: rooms, buyable doors, perk/wall-buy/box/PaP points. UNTESTED
- Spawn Bay prop blockout (`bw_proto_v2 1`). UNTESTED, experimental
- Limits: BO7 props only, no new collision or navmesh, no new 3D models (Kronos cannot load them). Characters, guns and maps are BO7 look-alikes; the full versions are in the BO3 Workshop mods.

## Voices
- Voice replacement through Kronos Assets\Audio (one test line installed, 52 slots staged). UNTESTED

## Known issues
- Pictures in our pages may draw white for about 2 s while images load.
- Bots as real player slots cannot work in BO7 Zombies; computers are friendly AI instead.

## Credits
Blackwing Station team, the Kronos and Forge Tool authors, and the BO3 community packs credited in the BO3 mods.

## Blackwing Studio — Unified Workspaces (2026-12-04)
- Added grouped workspaces in the existing Studio for map creation, assets/materials, cross-game transfer, build/runtime, content creation, and testing/recovery/release.
- The Workspaces screen and sidebar keep all live-registry tools accessible. Existing editors and project files remain backward compatible; workflow routes open the relevant existing editor.
- Scope note: specialist editors still run in their existing windows. This consolidates discovery and access now; full in-window editor embedding remains incremental work.
- The new permanent release rule is recorded in `BLACKWING_DEVELOPMENT_RULES.md` and `AGENTS.md`: update source, Drive, and GitHub in the same upgrade cycle, after safety/licensing checks, with remote verification.
- GUI test not run and Studio EXE not yet rebuilt. No BO7 launch or mod installation.

## Cross-Game target coverage — 2026-12-04
- Existing target dropdowns now use the shared per-tool compatibility registry instead of stale handwritten game lists.
- Restored existing CoD4 character, CoD4/CoD2 voice, and BO2 HUD choices; wired Easter Egg Maker's existing WaW/BO1/BO2 exporters and Perk Maker's existing MW2/MW3 script-only adapter.
- Asset Hub can place indexed CoD4/CoD2 model references into Map Maker projects and the existing MP map exporter preserves those target-specific model names, positions, yaw and scale.
- Gameplay Compiler now offers only the targets declared for that tool. Unsupported games/modes remain unavailable; no new native BO7 capability is claimed.
- Focused target regression: 20/20 passed. EXE build and package smoke in progress; no BO7 launch.

### Shared Call of Duty targets — registry-driven upgrades
- Existing editors now use the common target catalog only for routes that exist. Target labels are per-tool; the platform does not claim compatibility with every Call of Duty title.
- Added CoD4/CoD2 model placement in Asset Hub exports, expanded existing EE/Perk routes, and exposed existing mode, bot, texture and round exporters in their current GUIs. Partial adapters are labeled as partial; game targets with anti-cheat restrictions remain blocked.
- Verification so far: 25 target coverage tests, 15 unified target tests, 32 BO3 GUI-tool tests, and syntax checks pass. Fifteen affected EXEs are in two build batches; smoke, Drive/GitHub synchronization and hashes are pending.
