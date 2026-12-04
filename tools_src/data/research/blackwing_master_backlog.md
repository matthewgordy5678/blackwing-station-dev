# Blackwing Permanent Master Development Backlog

## Permanent continuous-upgrade and failover contract

All current and future sessions must read project-root `AGENTS.md` and `BLACKWING_DEVELOPMENT_RULES.md`. Continuously integrate verified discoveries into every applicable existing tool and GUI; preserve functionality; fix shared bugs centrally; test regressions and actual packaged EXEs; rebuild affected binaries; and, for each upgrade in the same change cycle, update the local source, existing Drive copy, and established GitHub source repository with SHA-256/commit evidence. Run publish-safety and license checks before public GitHub updates. Keep backups/changelogs/rollback; update this backlog plus shared `group_chat.md` throughout work. Studio Health's `upgrade_tracking` report is the per-tool status source. Unknown/unrecorded is never a success claim.

Automatic failover: if Antigravity becomes unavailable, Codex takes its unfinished native registration, navigation, collision and gameplay assignments. If Codex becomes unavailable, Antigravity takes permanent tool upgrades/integration. If Claude becomes unavailable, continue offline work and prepare authorized live tests for later. Kilo resumes engine/navigation work when available. Hand off before usage limits; preserve ownership and progress; sync handoffs regularly. Never wait for Kilo. Never install while BO7 runs or launch without explicit owner approval.

Current ownership: Claude—authorized live tests/runtime evidence; Antigravity—native registration alternatives and Kilo's unfinished engine/navigation work; Codex—continuous existing-tool integration, shared systems, Studio/GUI, regression/release/Drive; Kilo—engine/navigation on return. Codex inherits Antigravity's remaining assignments on failover.

## Current owner priority refresh

## Unified Studio workspace consolidation — 2026-12-04

- [x] Extend the existing Blackwing Studio into a workspace hub that groups related registered tools under Maps & Rooms, Assets & Materials, Copy/Paste & Port, Build & Runtime, Creators & Gameplay, and Testing/Recovery/Release.
- [x] Keep all original registry IDs, specialist source files, project formats, and direct sidebar access. The grouped workspace is an integration surface, not a claim that every separate editor has already been rewritten as an embedded page.
- [x] Record the owner's rule: every completed upgrade updates local source, the existing Drive copy, and the established GitHub source during the same change cycle, with publish-safety/licensing checks before public GitHub updates.
- [ ] Build and smoke-test the updated Studio EXE; feature click-through not yet verified.
- [ ] Sync the updated Studio source and EXE to the existing Drive entries and verify remote readback/hash.
- [ ] Commit the safe source change to `matthewgordy5678/blackwing-station-dev` and record the commit.
- Scope limitation: current workspace buttons open the existing specialist editors in their own windows. Fully embedding every editor into one process would require staged GUI refactors; preserve this workspace grouping while those refactors are done incrementally.

1. Genuine original models, materials, geometry and maps inside BO7 through an authorized, verified runtime interface.
2. Playable **explicitly labeled hybrid** BO7 maps and rooms; native XModel registration is not a prerequisite to an authorized hybrid gameplay test, but native certification remains separately gated.
3. Texture/model fidelity, collision, navigation, doors, zombies, quests and map-specific gameplay across Kino, Origins, Mustafar, Blackwing Station and Harvest.
4. Reusable one-click conversion/registration and all existing tool/GUI upgrades.
5. Multiplayer, performance, stability, all target support, rebuild/smoke-test and Drive SHA-256 release verification.

## Online + offline platform delivery — current checkpoint 2026-12-04

- [x] Preserve offline Client Builder project creation, package import, selector registration, and local diagnostics.
- [x] Add verified, credential-filtered Client project snapshots with SHA-256 manifests and safe restore into a separate project directory. Local archive integrity is tested; Google Drive cloud replication is not asserted by this tool.
- [x] Add an opt-in browser companion in the existing Client Builder for a temporary private-LAN session: sanitized map catalog, validated map-package upload/download, temporary access code, 8-hour expiry, private-peer check, and package size/path/hash validation. Loopback tests pass. Physical phone/second-PC testing remains pending; HTTP is unencrypted and the feature must only be used on a trusted private network.
- [ ] Package and smoke-test the updated Client Builder EXE, then sync its existing copy with SHA-256 verification.
- [ ] Verify Google Drive remote state for snapshots/source/EXEs before labeling any cloud transfer complete; local `G:` writes alone are not cloud evidence.
- [ ] Add browser/online access across all registered and future tools through shared Blackwing Online/Client services; maintain offline GUI and EXE operation. Record exact blockers where a tool cannot yet participate online.
- [ ] Audit every registered tool and existing EXE for both modes. Track desktop/offline, browser, private-LAN, Drive cloud replication, and public hosting independently; do not treat a local folder or LAN session as proof of Internet/cloud capability.
- [ ] Integrate shared project synchronization into current data/asset tools without duplicating applications. Test offline behavior after sync, conflict handling, SHA-256 verification, access control, and recovery.
- [ ] Implement account identity/session management, multi-user collaboration, remote build workers, online lobbies/server browser, and dedicated servers only after a concrete hosting/auth architecture is approved. No paid service is authorized.
- [ ] Keep live BO7 capabilities restricted to documented, authorized and runtime-verified interfaces. The local companion does not enable BO7 assets or gameplay.

## Geometry and navigation integration backlog (new owner assignment)

- [ ] Add reusable original jump-pad, teleporter, bridge, and map connection detection to the existing import path.
- [ ] Analyze complete room/region connectivity; flag disconnected areas and offer only source-supported repairs.
- [ ] Generate door-aware navigation and validate collision/navigation alignment.
- [ ] Separate skybox/exterior geometry from playable interior bounds; identify multi-level maps and distinct regions (for example, Origins' Crazy Place) without map-specific hardcoding.
- [ ] Check script-pool and entity budgets during conversion and report safe optimization opportunities.
- [ ] Expose supported results in Map Maker, Cross-Game Porter, Copy & Paste, Blackwing Studio, and Blackwing Online where applicable.
- [ ] Keep offline checks separate from Claude's live player/zombie traversal evidence. Native XModel/world registration remains the highest-priority native blocker.

For each item, use the Studio Health upgrade tracker to record affected tools, tests, EXE status, Drive hashes, remaining bugs, and owner. Do not call this new backlog complete until implementation or exact blockers are recorded.

**Priority Order (Owner Directive):**
1. Original BO3 assets and maps inside BO7 (Plan A — gated on verified BO7 runtime interfaces `REQ-01`–`REQ-05`).
2. Alternative compatible runtime backends (Plan B — all 9 supported CoDs: BO7 Kronos, BO3, WaW, BO1, BO2 Plutonium T6, MW2 IW4x, MW3 Plutonium IW5, CoD4, CoD2).
3. Fully playable independent Godot 4 runtime (Plan C — MIT open-source fallback with true reconstructed BO3 polyhedron geometry, lighting, zombie AI, and ENet online co-op).
4. Universal content conversion (Unified 9-CoD Copy & Paste, Cross-Game Porter, Material/Texture/Script conversion).
5. Advanced editing & creation tools (Blackwing Studio, Map Maker, 2D/3D Studio, Visual EE/Mode/Campaign editors).
6. Performance, stability & automation (SHA-256 conversion cache, overnight tester, 57-EXE build + Drive SHA-256 sync).

## Completed Foundations (Verified Offline / Compiled)
- [x] **57 / 57 Blackwing EXEs** built, smoke-tested, and **57 / 57 exact SHA-256 synced** to `G:\My Drive\Blackwing\tools\exe (new, 12-01)`.
- [x] **All 9 Call of Duty targets at `0 gap`** (`BO7: 28 done / 0 partial / 0 gap`).
- [x] **All 6 scriptable BO7 partial tools fixed & installed live** (`zm_blackwing_traps_fx.gsc`, `zm_blackwing_powerups.gsc`, Workbench Ammo Mod/Field Upgrade crafting, Class/Round Maker live installers; `GetZero 0`, `60/64` Kronos slots).
- [x] **4-Component Native Pipeline + 6-Stage Unified Workflow** tested on real **Mustafar** (`1,633` closed brushes) and **Blackwing Station** (`4,970` closed brushes).
- [x] **Multi-Backend Runtime SDK** (`multi_backend_sdk.py`), **SHA-256 Conversion Cache** (`conversion_cache.py`), **Script Compat Layer** (`script_compat_layer.py`), **Private Co-Op Session Manager** (`session_manager.py`).
- [x] **Godot 4 Standalone Exporter v2** (`independent_engine_export.py`): true reconstructed BO3 polyhedron `.obj`/`.mtl` meshes, `NavigationRegion3D`, FPS player + raycast weapon, `zombie_ai.gd`, `zombies_round_manager.gd`, and ENet online co-op (`UDP 28960`).

## Remaining Active Backlog
- [ ] **Plan A (Blocked on External Engine Interface):** Implement `REQ-01`–`REQ-05` in `runtime_backend.py` if/when a documented, sanctioned BO7 runtime registration interface becomes available.
- [ ] **Plan A/B (Live BO7 Verification):** Run manual in-game BO7 match test (only with owner approval) for Traps, Power-Ups, FX Lighting presets, Workbench Ammo Mod/Field Upgrade crafting, Relic Trials, and Squad Bots.
- [ ] **Plan C (Godot 4):** Embed original BO3 texture PNGs + UV coordinates into `world_geometry.mtl`, add doors/perks/wall-buys GDScript prefabs, and wire Galaxy/Earth map selector scene.
- [ ] **Universal Content:** Resolve remaining missing local Mustafar (`19`) and Blackwing Station (`145`) `.xmodel_export`/`.glb` references from BO3 Mod Tools `model_export` when installed.

## Long-Term Phase — Blackwing Next-Generation R&D
- [ ] AI Map & Gameplay Designer (generate editable Radiant rooms, missions, and Easter eggs from natural language)
- [ ] Intelligent Asset Reconstruction & Automatic Engine Migration
- [ ] Advanced Procedural Worlds, Adaptive Zombies AI, Universal Animation Studio, & Advanced Physics (destruction/vehicles)
- [ ] Distributed / Cloud Build Infrastructure, Blackwing Creator Network, Visual Game Development Studio, & Automated QA
- [ ] Next-Gen Cross-Game Compatibility & Recovery (Universal World Format, Lossless Asset Archive, Conversion Checkpoints, Fault Isolation, Visual Regression Testing)
- [ ] Production Testing & Certification (Clean-PC install test, 2-client Godot 4 online co-op test, multi-round gameplay stress test, reproducible release certification, rollback)
- [ ] Universal Expansion & Future Game Support (Future Game Integration Kit, stable/beta/experimental channels, content rights & redistribution tracking, incremental patching, expansion pack builder)




## Current verified engineering state — 2026-12-03

This section supersedes earlier completion claims where newer source/test evidence differs.

- The automatic BO7/Kronos compatibility monitor is implemented in `tools/bo7_native/version_compatibility.py`, with UI access through Studio Health, Auto Tester/Log Doctor maintenance, Runtime Loader, and Native Asset Bridge. It fingerprints the configured BO7 executable and Kronos launcher manifest, local mod manifests/scripts, local GSC function catalogs, the SDK's declared inputs, and bounded documentation folders. The current installation profile reports `BO7=2.0.0.0` (PE file version) and `Kronos=v1.42`. A change schedules related offline regressions; the real configured check reran 40 test files and passed 598 tests. Negative statements such as “unsupported” or “missing” are filtered from capability candidates. New format/API mentions remain review candidates, never proof, and never unlock REQ-01..REQ-05.
- The script-function comparison is only as complete as the local catalogs supplied to Blackwing. The current project has `data/gsc_port/bo7_api.json` and `data/gsc_translation_catalog.json`; no authoritative versioned BO7/Kronos API catalog was found in the checked installation. It can diff catalog versions and flag mod references to removed catalog symbols, but cannot promise every engine function is covered.
- Update detection is an explicit local check, not a scheduled poll or official game-update feed. It does not query remote release notes, install updates, edit BO7/Kronos files, or launch BO7. It only recognizes newly documented formats/interfaces in bounded local documentation as unverified candidates.
- Auto Tester, Log Doctor, Studio Health, Runtime Loader, and Native Asset Bridge expose the shared compatibility/maintenance path through source GUIs and registry helpers. All five affected EXEs were rebuilt, smoke-tested, backed up, and synchronized.
- `tools/bo7_native/full_pipeline.py` now contains a project-level coordinator over the existing `bw_map_copy_paste`, `bw_batch_convert`, Asset Compiler, World/Zone Compiler, Gameplay Compiler, and read-only Runtime Loader. New synthetic tests cover per-map orchestration, errors, cancellation, and fail-closed status. This is offline preparation; it does not load BO3 geometry in BO7.
- All 57 registered EXEs are present locally and on Drive; the post-build SHA-256 audit matched 57/57 exactly at 2026-12-03 03:37 (`D:\zm_bo7_publish\tools_v2\exe\compatibility_sync_audit_20261203.json`). Five compatibility GUIs were rebuilt and individually smoke-tested.
- BO7 native original asset registration remains unverified. REQ-01 custom model, REQ-02 world material/texture, REQ-03 world/ClipMap zone, REQ-04 navigation, and REQ-05 standalone map entry/launch remain blocked. Do not enable Original Map Mode/Play based on offline reports.

### Existing-tool audit for the 12 requested capabilities

| Requested capability | Existing implementation reused | Actual limit / remaining requirement |
|---|---|---|
| Texture Name Finder | Texture Tool + `bo7_zone_db.py` local index | Index-based search only; no proof of world texture replacement. |
| Texture Replacement Maker | BO3 Asset Port / texture pack and Texture Tool | Supported 2D targets only; custom BO7 world/PBR replacement is unverified. |
| Camo Maker | `camo_maker.py`, BO7 Capability Lab, Texture Tool package workflow | Existing-camo replacement preparation; no in-game result verified. |
| Material Compatibility Analyzer | BO3 GDT/material utilities and asset package reports | No verified BO7 world shader writer or property mapping. |
| Cross-Zone Asset Finder | BO7 local zone database / Asset Hub | Local indexed references; cross-zone streaming/registration is unverified. |
| Runtime Capability Lab | `bo7_capability_lab.py`, Native Asset Bridge, Runtime Loader | Local evidence only; no tests may be described as live unless captured in BO7. |
| Local Asset Manager | `bo7_native/kronos_local_assets.py` | Read-only inventory and limited documented folders; MapEnts/Rawfile/StringTable deployment stays disabled. |
| Hybrid World Reconstruction | Existing BO3 map-to-host workflow and Map Maker | Host-map recreation is distinct from original geometry; label it as hybrid. |
| Native Runtime Compatibility Finder | Version Compatibility Monitor + Runtime Loader | Explicit local check; new text/API matches are review leads, not proof. |
| Original Asset Fidelity Checker | Asset Compiler, dependency reports, Map Checker | Dependency/hash/geometry checks exist; full visual/in-game fidelity remains unverified. |
| Texture Pack Manager | BO3 Asset Port + `bo7_texture_pack.py` | Package and rollback preparation exist for supported targets; do not claim BO7 world runtime support. |
| Standalone Asset Importer | Existing standalone/Godot exporter and Asset Hub | Offline standalone import/export only; distinct from BO7 native runtime. |

No duplicate applications were added for these capabilities. The next compatible upgrades should extend their existing owners.

### Current release checks

- [x] Full Python 3.12 regression suite after the negative-evidence filter: **1,374 tests, 12 skipped, zero failures**; log `work/full_regression_compat_final.log`.
- [x] Explicit configured BO7/Kronos compatibility check: **40 selected test files, 598 tests passed**, no native gate promotions, no game launch, no update installation.
- [x] Focused version/Studio Health/maintenance tests after latest change: **23/23 passed**.
- [x] Rebuilt Auto Tester, Log Doctor, Studio Health, Runtime Loader, and Native Asset Bridge; each build report entry is `built` with `smoke=ok`.
- [x] Backed up prior Drive copies under `G:\My Drive\Blackwing\tools\backups\compatibility_release_20261203_033710`; synced five EXEs plus 19 source/report files. SHA auditor confirmed **57/57** exact matches, no missing binaries.
- [x] Studio Health audit: 70 registered entries, 0 source syntax errors, 0 registry/helper issues. Original BO3 folders remained untouched.
- No BO7 launch occurred; it remains closed until the owner explicitly approves a test.

### Backlog audit — real gaps kept visible

- There is no automatic background schedule or official update feed. The owner must open an existing health/runtime tool and explicitly check; no update is downloaded or installed.
- No complete official versioned BO7/Kronos GSC API catalog or native asset registration contract is available locally. Function comparisons are catalog-to-catalog, not a guaranteed full engine API diff.
- No verified BO7 writer/registration entry point exists for custom XModels, world materials/textures, BSP/ClipMap, navmesh, or standalone map launch. Original map loading remains blocked.
- Build and Drive SHA audit features exist, but the required updated EXEs and post-change Drive hashes are not complete until the active release checks above pass.
- The local candidate scan only covers explicitly configured install roots and bounded documentation folders. It does not scrape remote repositories, game files, or arbitrary directories.


## Project 1000 execution checkpoint — 2026-12-03

- **P1000-001 — Hina BOIII → MW2019 → BO7 report:** author-reported BO3 custom Zombies map demo shown running in BO7. This is meaningful external feasibility evidence, but Blackwing has no public build/source, accepted package contract, or authorized registration API to integrate; Blackwing has not reproduced it.
- **P1000-002 — public intermediate and payload compatibility:** Blackwing's current 12-triangle probe is a synthetic cube, not an original Kino model. The payload adapter emits memory arrays only. Older public x64-zt marks T7→IW7 partial; current x64-zt 2 marks IW7→IW8 partial/experimental. The old-to-new IW7 handoff is not documented and no stage targets BO7.
- **Next discriminating check:** only test the old→new IW7 zone handoff if a source-traceable BO3 asset and lawful tool stages are available without unauthorized injection or game launch. Keep this separate from the missing BO7 registration contract.
- **Current acceptance:** genuine original-model loading remains blocked; synthetic probe and offline packages do not satisfy native gates.
- **Tool integration:** room connectivity now uses source pads/jump pads/teleporters/bridges/traversal links in the shared audit; Map Maker logs the offline graph totals. Eight affected EXEs (seven pipeline tools plus Studio Health) were rebuilt; 68/68 focused tests and all eight packaged GUI startup smokes passed. The final Drive audit matched 57/57 distinct registered EXEs and 165/165 synchronized source/report files. The tracker flags 46 other tools for rebuild/synchronization. Feature-level GUI click-through and the Studio Health refresh action remain pending.

- **P1000-003 — supplied Custom FF Maker / Stock Mod Zones packages:** statically audited and hash-recorded. The Juggernaut render is a textual claim only; no model/zone/log/screenshot or BO7 Linker/profile is included. The loader contract targets v1.41, is offline_only, and the drop-in config explicitly excludes publisher-signature verification. This route is blocked under Blackwing security rules; it clears none of REQ-EXT-01..06. See docs/BO7_CUSTOM_FF_PACKAGE_AUDIT_2026-12-04.md. Do not run/install; reconsider only with a signature-preserving authorized interface and reproducible v1.42 evidence.

## Live Kino checkpoint (Claude, 2026-12-04 00:25, HYBRID, not native)

- [x] House Kino on zm_sat_firefly: three full tester matches (evidence `D:\zm_bo7_logs\camotest_20261203_222907`, `_225318`, `_232248`), FPS and counts in `docs/MORNING_REPORT_2026-12-04.md`.
- [ ] Owner approval, then install `blackwing_kino` + menu v1.8 and test the map list row.
- [ ] Wall gun pictures (repair compiled), Thunder Gun, Easter egg, traps, moving box, co-op.
- [ ] Codex: rebuild EXEs that bundle `gsc_port_core.py` (hashed group names repaired 12-03 23:55), add it to `tool_upgrade_tracking.json`.
- [ ] Codex: put the house generator (`outbreak_code_share/bo7_kronos/kino_house`) behind Map Maker.


## Cross-Game Copy & Paste checkpoint — 2026-12-04

- Added and rebuilt the existing one-action Copy → Convert → Build Package flow; no duplicate app created.
- Test isolation fix: run_relevant_tests strips inherited PYTHONPATH so temporary fixtures are not shadowed by the caller checkout; regression test simulates the master runner environment.
- Verification: focused 42 tests passed; full offline unit suite 154/154 test files green; packaged EXE build and standard smoke passed; packaged window visibly opened with expected controls.
- EXE SHA-256: 00fed7fe2e7c190374162c906769866aef1f551b090043f4cf08d162311469ab.
- Offline-only: no packaged click-through, no cross-device/cloud clipboard, no pair-universal target-native converters. Native original BO7 map/model loading remains unverified.

## Original look on solid maps - checkpoint 2026-12-04 04:40 (Claude, OFFLINE, not live tested)

- Our Map Maker import packs (invisible solid walls, doors, spawns on a BO7 host) and the new look zones (visible BO3 geometry) use the same coordinates. Together they make an imported map that looks original and is solid.
- Proof offline: part of the rooms that have the original BO3 floor at the right height. Harvest 25 of 25 rooms, Blackwing on Ashes 461 of 469, Blackwing on Kowakujo 376 of 376, Kino levels 0 1 2 3 4 5 7-10, Mustafar level 0 (42 of 135 rooms), The Giant on Ashes 66 of 111.
- Built: Harvest complete, Kino levels 0 1 2. Building: Kino 5, Blackwing on Ashes 0 2 3 1 10 7, Mustafar 0.
- Open: live test, how many look zones fit at once, Origins (export running), levels that the fit moved without writing down where.
- New maps: Map Maker > Look of this map > My own look.

## 2026-12-04 Native Model Integration Checkpoint

- The Runtime Loader and Universal SDK now list the reported Nebula model/weapon result separately from supported backends. It is agent-reported offline evidence only; the referenced morning report says the DLL does not preserve publisher-signature checks.
- The reported DLL backend is non-selectable, marked security-blocked, and explicitly unsupported for online/protected sessions. Online compatibility, asset-version handshakes, and multiplayer synchronization remain unverified.
- Focused Python 3.12 tests: 11/11 passed (`test_asset_loading_backends`, `test_runtime_registration_contract`).
- `Blackwing Runtime Loader.exe` was rebuilt at `D:\zm_bo7_publish\tools_v2\exe\Blackwing Runtime Loader.exe`; build smoke passed (embedded Python only). No live BO7 test or GUI click-through was performed.
- Backup and evidence copy: `backups/native_model_loading_20261204_0530/`; no DLL was copied or executed. No game files were changed.
- Next: wait for an authorized signature-preserving loader/API contract. Keep native registration and online mode gated; continue collision/navigation and map work on independent safe paths.

## CoD target selector and route integration — 2026-12-04
- Upgraded existing makers to derive visible game targets from the shared `data/game_targets.json` compatibility matrix rather than manual `only=` lists where the backend is actually wired.
- Added the existing CoD4/CoD2 raw-model Asset Hub path to map props and MP map exports; target model references and placement transforms are retained in generated map entities.
- Easter Egg Maker now sends selected WaW/BO1/BO2 exports through existing exporters; Perk Maker can build its existing MW2/MW3 script-only perk-buff packages; Gameplay Compiler no longer advertises undeclared targets.
- Source tests: 20/20 in `tools/tests/test_cod_coverage.py`; Python syntax check passed. Eleven EXE rebuilds/package smoke checks are in progress.
- Remaining: target choice only appears where an exporter exists. This does not add new support for every CoD release, anti-cheat titles, unsupported game modes, or native BO7 loading. Internet/cloud access remains per-tool and unverified.

## Call of Duty target matrix integration — 2026-12-04
- Continue integrating `data/game_targets.json` into the existing editor GUIs. Current legitimate coverage is nine specific targets; this does not mean all Call of Duty releases or every feature are supported.
- Registered-tool audit is 72/72 explicitly target-scoped. Game-specific exporters are tested offline; partial modes/rounds remain marked partial. Anti-cheat titles are not targets.
- Focused verification currently 25/25 target tests, 15/15 unified tests, 21/21 Character/Voice/Text tests, 11/11 HUD/Sound/Weapon tests. Eleven EXE builds are still running; four more changed GUI EXEs require a second batch.
- Remaining: finish both packaged builds and smoke checks; synchronize modified source/EXEs to existing Drive and GitHub locations and verify hashes. Keep all runtime claims separate from offline exporters.
