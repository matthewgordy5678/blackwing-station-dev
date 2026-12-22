# Blackwing Tool Guides — Index

How to use every Blackwing tool, in plain words. Written from each tool's own file in `tools\registry\` and its code. Counted on 12-02: **62 registry tools, 62 pages**, one page each.

Each page has: what the tool is for (one sentence), when to use it, step-by-step in plain words, what good output looks like, what to do when it fails (the named errors, not raw tracebacks), what it does NOT do, and a screenshot slot to capture on the PC. No screenshots are faked: there is no display in the offline build environment, so every page carries an exact capture slot instead — see [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md).

**The two big ones (12-22):** [Map Studio](pages/map-studio.md) holds every map tool, [Character Studio](pages/character-studio.md) every operator and zombie tool.

Start here if you are new: [Map Maker](pages/map-maker.md) first, then [New Map Wizard](pages/new-map-wizard.md), [Pick Imported Map](pages/pick-imported-map.md), [Auto Tester](pages/auto-tester.md).

## Maps

- [BO3 Asset Port](pages/bo3-asset-port.md) — `tools\bo3_asset_port.pyw`
- [BO3 to BO7 Offline Converter](pages/bo3-to-bo7-offline-converter.md) — `tools\bo3_to_bo7_offline_converter.pyw`
- [BO7 Model Loader Bridge (Dry Run)](pages/bo7-model-loader-bridge.md) — `tools\bo7_model_loader_bridge.pyw`
- [Blackwing EE Maker](pages/ee-maker.md) — `tools\ee_maker.pyw`
- [Export to BO3 Radiant (CLI)](pages/export-to-bo3.md) — `tools\export_to_bo3.py`
- [External Tool Bridges](pages/external-tools.md) — `tools\external_tools.py`
- [Harvest Barn Comparison](pages/harvest-barn-comparison.md) — `tools\harvest_barn_preview\build_and_open.py`
- [Harvest Barrel Preview](pages/harvest-barrel-preview.md) — `tools\prop_preview.pyw`
- [Harvest Barrel Package Validator](pages/harvest-barrel-validator.md) — `tools\barrel_validate_studio.pyw`
- [Harvest Barrel Writer (Offline)](pages/harvest-barrel-writer.md) — `tools\barrel_writer_studio.pyw`
- [Loader-ready Handoff ZIP](pages/loader-handoff.md) — `tools\loader_handoff.py`
- [New Map Wizard](pages/new-map-wizard.md) — `tools\map_import_wizard.py`
- [Map Maker](pages/map-maker.md) — `tools\map_maker.pyw`
- [Pick Imported Map](pages/pick-imported-map.md) — `tools\map_pick.pyw`
- [Map Port Readiness](pages/map-port-readiness.md) — `tools\map_port_readiness.pyw`
- [Model Viewer](pages/model-viewer.md) — `tools\model_viewer.pyw`
- [Project History (CLI)](pages/project-history.md) — `tools\project_history.py`
- [Room Kits (CLI)](pages/room-kits.md) — `tools\room_kits.py`
- [Blackwing 2D/3D Studio](pages/2d-3d-studio.md) — `tools\studio_2d3d.pyw`
- [Blackwing Asset Import Hub](pages/asset-import-hub.md) — `tools\asset_hub.pyw`
- [Blackwing BO3 Map Checker](pages/bo3-map-checker.md) — `tools\bo3_map_checker.pyw`
- [BO3 Project Fixes (CLI)](pages/bo3-project-fixes.md) — `tools\bo3_project_fixes.py`
- [Blackwing Cross-Game Porter](pages/cross-game-porter.md) — `tools\cross_porter.pyw`
- [Blackwing Map Budget](pages/map-budget.md) — `tools\map_budget.pyw`
- [Blackwing Native Asset Bridge](pages/native-asset-bridge.md) — `tools\native_asset_bridge.pyw`
- [Blackwing Texture Tool](pages/texture-tool.md) — `tools\texture_tool.pyw`

## Content

- [Blackwing Asset Browser](pages/asset-browser.md) — `tools\asset_browser.pyw`
- [Blackwing Battle Pass Maker](pages/battlepass-maker.md) — `tools\battlepass_maker.pyw`
- [Blackwing Bot Brain Maker](pages/bot-brain-maker.md) — `tools\bot_brain_maker.pyw`
- [Blackwing Character Maker](pages/character-maker.md) — `tools\character_maker.pyw`
- [Blackwing Enemy Maker](pages/enemy-maker.md) — `tools\enemy_maker.pyw`
- [GobbleGum Maker](pages/gobble-gum-maker.md) — `tools\gum_maker.pyw`
- [HUD Maker](pages/hud-maker.md) — `tools\hud_maker.pyw`
- [Blackwing Mode Maker](pages/mode-maker.md) — `tools\mode_maker.pyw`
- [Blackwing Perk / Augment Maker](pages/augments-maker.md) — `tools\perk_maker.pyw`
- [Relic Maker](pages/relic-maker.md) — `tools\relic_maker.pyw`
- [Blackwing Music & Sound Maker](pages/music-sound-maker.md) — `tools\sound_maker.pyw`
- [Blackwing Text Maker](pages/text-maker.md) — `tools\text_maker.pyw`
- [Blackwing Voice Maker](pages/voice-maker.md) — `tools\voice_maker.pyw`
- [Blackwing Weapon Tool](pages/weapon-maker.md) — `tools\weapon_maker.pyw` (was Gun Tool, Weapon Maker; also the Mystery Box Maker)
- [Kronos Merge Tool](pages/kronos-merge.md) — `tools\kronos_merge.pyw` (drop in a mod somebody sent you)
- [BO3 Model Emitter (CLI)](pages/bo3-model-emitter.md) — `tools\bo3_model_emit.py`
- [Class Maker](pages/class-maker.md) — `tools\class_maker.pyw`
- [Blackwing Economy Maker](pages/economy-maker.md) — `tools\economy_maker.pyw`
- [Menu Maker](pages/menu-maker.md) — `tools\menu_maker.pyw`
- [Blackwing Perk Machine Maker](pages/perk-machine-maker.md) — `tools\perk_machine_maker.pyw`
- [Blackwing Round Maker](pages/round-maker.md) — `tools\round_maker.pyw`
- [Blackwing Workbench Maker](pages/workbench-maker.md) — `tools\workbench_maker.pyw`

## Test

- [Auto Tester](pages/auto-tester.md) — `tools\auto_tester.pyw` (includes the old BO7 test runner)
- [Blackwing Control Panel](pages/control-panel.md) — `tools\blackwing_control_panel.pyw`
- [Log Doctor](pages/log-doctor.md) — `tools\log_doctor.pyw`
- [Map Test Tools](pages/map-test-tools.md) — `tools\map_test_tools.pyw`
- [Overnight test (all maps)](pages/overnight-tester.md) — `tools\auto_tester.pyw`
- [Blackwing Play Test Helper](pages/play-test-helper.md) — `tools\playtest_helper.pyw`
- [Blackwing Studio Health](pages/studio-health.md) — `tools\studio_health.pyw`
- [Blackwing Test Everything](pages/test-everything.md) — `tools\test_everything.pyw`

## Release

- [Blackwing Backup Manager](pages/backup-manager.md) — `tools\backup_manager.pyw`
- [Blackwing Change Guard](pages/change-guard.md) — `tools\change_guard.pyw`
- [Edit Locks (CLI)](pages/edit-lock.md) — `tools\edit_lock.py`
- [Blackwing GSC Bundler](pages/gsc-bundler.md) — `tools\gsc_bundler.pyw`
- [One-Click Release](pages/one-click-release.md) — `tools\release_maker.pyw`

## New makers (merged 12-01)

Built by Muse on 12-01 and merged on the main PC the same night; their pages are final.

- [Effects & Lighting Maker](pages/effects-lighting-maker.md) — `tools\fx_lighting_maker.pyw`
- [Power-Up Maker](pages/power-up-maker.md) — `tools\powerup_maker.pyw`
- [Trap Maker](pages/trap-maker.md) — `tools\trap_maker.pyw`
- [Door & Debris Maker](pages/door-debris-maker.md) — `tools\door_debris_maker.pyw`

## Coverage check

- Registry tools on 12-02: **62**, all with exactly one page. None undocumented.
- That is 41 older pages, the 4 makers from 12-01, and 17 pages added on 12-02.
- Total pages: **62**.

## Other files in this set

- [README.md](README.md) — what this set is, how it was built, and its limits.
- [INTEGRATION.md](INTEGRATION.md) — where the guide set lives and how the PC operator completes the screenshot slots.
- [SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md) — the one-page capture checklist: every tool, its window and state, in capture order.
- `screenshots/` — empty except for a placeholder note. The PC operator's captures go here, named as each page's slot says.
