# Blackwing Permanent Master Development Backlog

## Permanent continuous-upgrade and failover contract

All current and future sessions must read project-root `AGENTS.md` and `BLACKWING_DEVELOPMENT_RULES.md`. Continuously integrate verified discoveries into every applicable existing tool and GUI; preserve functionality; fix shared bugs centrally; test regressions and actual packaged EXEs; rebuild affected binaries; and, for each upgrade in the same change cycle, update the local source, existing Drive copy, and established GitHub source repository with SHA-256/commit evidence. Run publish-safety and license checks before public GitHub updates. Keep backups/changelogs/rollback; update this backlog plus shared `group_chat.md` throughout work. Studio Health's `upgrade_tracking` report is the per-tool status source. Unknown/unrecorded is never a success claim.

Automatic failover: if Antigravity becomes unavailable, Codex takes its unfinished native registration, navigation, collision and gameplay assignments. If Codex becomes unavailable, Antigravity takes permanent tool upgrades/integration. If Claude becomes unavailable, continue offline work and prepare authorized live tests for later. Kilo resumes engine/navigation work when available. Hand off before usage limits; preserve ownership and progress; sync handoffs regularly. Never wait for Kilo. Never install while BO7 runs or launch without explicit owner approval.

Current ownership: Claude—authorized live tests/runtime evidence; Antigravity—native registration alternatives and Kilo's unfinished engine/navigation work; Codex—continuous existing-tool integration, shared systems, Studio/GUI, regression/release/Drive; Kilo—engine/navigation on return. Codex inherits Antigravity's remaining assignments on failover.

## ONE-BUTTON COPY & PASTE: the seven blockers (owner directive 2026-12-04, permanent top priority)

Goal: Copy Map -> Paste Map -> Convert -> Build -> Register -> Play, no manual repair. Fix in the shared tools, never for one map only; then run it over all discovered maps.
Plans side by side, all fed by the same converter: A native BO7 maps; B our maps on BO7 host maps (works today); C script library that plays missing functions; D other allowed asset builders; E standalone Blackwing engine; F own client and SDK. BO7 stays the main goal.
Last resort plans: G own modular conversion technology (reader/writer, material, skeleton, script, collision parts); H smallest experiments first: one clear window, one moving model, one moving door, one original gun move, one quest step, then whole maps. Experiments are data/experiments.json ("Project 1000"): really different ways only.
Failover plans: I replace a failing part with our own; J other allowed BO7 interfaces; K one intermediate format that keeps everything; L independent engine; M keep the BO7 backend ready. Say for each failure: our mistake, missing data, wrong format, or the engine can not do it. Keep all working parts.
A way that failed is written down (`py -3.12 tools\agent_board.py tried <blocker>`, data/experiments.json) and not repeated without new evidence; then a really different way is tried on a small lab map first.
Roles since 2026-12-04: Claude live tests and engine limits; Codex converter, linker, readers, tools; Antigravity materials, animation, light, parallel conversion; Kilo scripts, collision, gameplay.
Solved = seen working in BO7 (or a named outside dependency is written down). No encryption, anti-cheat or protected-interface bypass. Do not disturb a live test.

- [ ] 1 MATERIALS (Codex builds, Claude looks in BO7). Current hybrid surface output is reported as solid + self-lit; the existing Texture Tool can author alpha/cutout/transparent/emissive BO3 materials, but that is not proof those properties render on the hybrid BO7 path. Next: trace alpha/opacity/emissive from source material through package generation and identify a verified supported hybrid carrier/backend for each mode. Smoke, particles, and animated textures remain unverified.
- [ ] 2 SCRIPTS (Codex builds the translator, Claude tests). Now: doors, perks, box, Pack-a-Punch, power, wall guns, dogs, pads, some traps are read out of the map automatically. Next: elevators, moving platforms, hazards, Easter egg steps as modules; every function we do not know goes in a report.
- [ ] 3 ANIMATION (Kilo investigates, Claude tests). Current evidence: gun/hand poses are prepared as baked/static output offline; live motion and original BO3 skeleton playback are not verified. Next: test one source prop animation in the standalone/reference path, then document the exact runtime animation interface required for BO7. Characters/zombies are not proven to move from BO3 animation data in BO7.
- [ ] 4 LIGHT (Claude). Now: BO3 lamps baked per map, strength measured, `--glow` still chosen by eye. Next: read the glow from a live picture, fog, lamps that flicker.
- [ ] 5 COLLISION (Claude, checked by Antigravity). Now: collision is reconstructed from solid pieces; the shared stairs/seams path has offline checks. A catwalk improvement is reported in the tool, but its universal coverage and live traversal are not yet evidenced. Next: inspect shared catwalk handling, then live-test player floor contact, railing edges, bridges and door clearance on a representative map before marking the fix verified.
- [ ] 6 READERS (Codex, Kilo/Antigravity review). `tools/oldcod_map_read.py` exists but audit found an empty GLB mesh and placeholder CAST/import artifacts; it is not yet a usable WaW/BO1/BO2 map reader. First fix: produce validated geometry from supported C2M/Husky OBJ exports and report unsupported Radiant brush data honestly. Validate against lawful WaW/BO1/BO2 source exports. BO4 remains encrypted/unsupported and BO6 is not installed.
- [ ] 7 ONLINE (Codex prepares, owner + a friend test). Now: nothing proven with two PCs. Next: a checklist for host, join, rejoin, map, guns, enemies, doors, perks, revive, rounds. Localhost is not proof.

## Permanent multi-path fallback program — owner directive 2026-12-04

Keep these parallel routes interoperable through shared formats and backend contracts: (A) genuine native BO7 conversion; (B) labeled BO7 host-map hybrid; (C) universal script/gameplay compatibility modules; (D) alternative authorized asset builders/loaders; (E) independent Blackwing standalone runtime; (F) Blackwing Client/SDK independence from Kronos. Native BO7 remains the primary objective. Standalone or hybrid functionality is a useful route and never evidence of native support.

For each blocker: record exact failure and evidence; investigate genuinely different authorized approaches; run the smallest controlled experiment; compare compatibility/performance/fidelity/stability; integrate verified winners into existing tools; preserve working fallbacks; and apply improvements universally to all 17 discovered maps and future imports. Keep the experiment database current and do not repeat failed approaches without new evidence. When BO7's available interfaces block progress, continue the corresponding standalone/runtime work and other independent assignments.

## Permanent last-resort engineering directive — owner directive 2026-12-04

If the primary and fallback routes fail, root-cause the exact technical limitation and split it into the smallest independent tests. Continue the BO7 objective, but pursue independent working routes in parallel rather than repeating a blocked approach. Upgrade existing tools first; build replacement readers/writers, package validators, material/shader or skeleton/animation converters, script translators, collision/physics compilers, and runtime adapters only when the existing implementation has a specific documented gap.

Use Project 1000 for genuinely distinct hypotheses, not repetitions or filler. Each record must state the hypothesis, required engine capability, existing/related evidence, minimal implementation, actual test/result, failure cause or runtime proof, affected reusable tools, and next action. Test one transparent pane, one animated actor, one moving door, one weapon animation, and one quest independently before combining them. Native BO7 status requires authorized in-game evidence; offline and standalone results remain separate.

Keep all six routes interoperable: (A) native BO7 map conversion, (B) labeled hybrid BO7 host-map conversion, (C) universal script/gameplay compatibility, (D) alternative authorized builders/loaders, (E) standalone Blackwing Runtime, and (F) independent Blackwing Client/SDK. If a required BO7 capability is unavailable, record the exact function/format/dependency and continue independent work. Keep existing security restrictions, backups, regression tests, ownership, launch approval, installation safety, and hash-verified delivery requirements.

## Permanent architectural failover — owner directive 2026-12-04

If a converter/loader/backend fails, identify whether the cause is Blackwing code, missing source data, format incompatibility, or an unavailable engine interface. Replace or redesign only the failed subsystem and preserve all working tools, projects, formats, and pipeline stages. Keep asset, script, material, animation, collision, conversion, and runtime components interchangeable through existing shared contracts. Do not restart the platform or create parallel duplicates without a demonstrated gap and migration/rollback plan.

Maintain five routes: (I) build a Blackwing replacement for a proven failing subsystem; (J) investigate alternate authorized BO7 interfaces; (K) evolve the Universal SDK's intermediate asset/gameplay representation while marking unsupported fields explicitly; (L) continue the standalone Zombies runtime; (M) keep the BO7 adapter modular for future supported interfaces. Preserve source provenance and fidelity data where the format can represent it; never imply unsupported gameplay was translated. Revisit blocked routes only when new evidence/technology appears. The native BO7 target remains; continue independent engineering if a specific host dependency is external.

Current evidence-based blocker corrections (2026-12-04):
- `tools/oldcod_map_read.py` is not yet a functional geometry reader: the current writer emits an empty GLB and placeholder CAST/import artifacts. Do not count this as WaW/BO1/BO2 reader completion.
- The current runtime material path is described by the owner as solid/self-lit only; the Texture Tool's BO3 alpha/transparent/emissive authoring is not evidence that the BO7 hybrid path renders those properties.
- The catwalk collision improvement is reported in the shared generator but still needs coverage checks and authorized live traversal evidence.
- Two-PC multiplayer remains untested; local host/loopback tests do not clear it.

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

## BO7 no-host and independent-world routes — 2026-12-04
- Keep the workstreams independent: Plan A investigates BO7 world/map files; Plan B is Claude's own-map selector test; Plan C is the current isolated hybrid map; Plan D is a true blank world in the existing Blackwing Godot runtime. A failure in Plan A does not stop Plans B/C/D.
- Map Maker now has a standalone project constructor, host-free checks/planning, standalone build dispatch, and GUI controls for building/opening the Godot project. It explicitly does not claim native BO7 loading.
- Focused source checks passed for syntax, room dimensions, generated wall height, validation, plan generation and absence of host routing. Full standalone build/packaged EXE testing remains pending; the affected Map Maker EXE must be rebuilt after the active target build finishes.
- Plan A's existing report says the current toolchain has no writers for `gfx_map`, streaming world data, new Havok collision tiles, `tacgraph` or `aipaths`. Next research should obey `docs/BO7_NEW_MAP_RESEARCH.md`: copy-only inspection and byte-identical round-trip before any mutation; no game launch, installation, protected-file change or security bypass.
- The shared checkpoint is in `group_chat.md`; source backup is `backups/standalone_map_builder_20261204_101145/`.

## Kino Catwalk and quest integration — 2026-12-04
- Original Catwalk meshes are present in the BO3 Kino GLB (`t7_metal_floor_catwalk_reinforced_rusty`, `t7_metal_floor_catwalk_reinforced`). The current `imp_kino_lf` project has four overlapping room regions, 235 prop placements and 25 collision/wall shapes in the Catwalk footprint.
- The import source manifest marks its original mesh/material assets `reference_only_not_loaded_by_bo7`; the current BO7 package does not prove original Catwalk rendering. Keep this distinct from the standalone/BO7 hybrid results.
- Kino's existing 16-step quest definition (`data/quests/kino_ee.json`) validates with `quest_engine.py` and has a compiled GSC table. This is offline validation, not gameplay verification; do not route it through the older incompatible `ee_core` schema.
- After the EXE and sync sequence, prepare a separate, source-preserving Kino package using the Catwalk geometry footprint and existing quest data, then hand Claude a live acceptance checklist. No install or BO7 launch from Codex.

## BO2 to BO7 import scope — 2026-12-04
- The current BO2 target is Plutonium T6 script-only. Its compatibility profile sets custom model and Mod Tools support to false; Map Maker and Asset Hub mark BO2 not applicable. Cross-Game Porter offers script/gameplay-data support, not direct raw BO2 model or whole-map import into BO7.
- Add BO2 as an import source only for authorized source files already in a supported interchange format or through a documented local parser. Keep per-asset support labels and native BO7 registration separate.

## Harvest perk position source pass - 2026-12-04
- Added `data/own_maps/zm_harvest_feast_perks.json` in the shared project from read-only BO3 map3 sheets and companion scripts.
- Validation: all 99 perk rows mapped; 28 unique candidate cabinet positions, 12 active per map setting; 71 rows have no fixed perk-specific spot. Dynamic rotating assignment is explicitly labeled; missing costs/positions are null rather than inferred.
- Source line references were validated. BO3 sources were not changed; BO7 was not started. Backup of shared handoff/backlog: `backups\harvest_perk_spots_20261204_132843\`.

## Own-map extras generation and EE workflow — 2026-12-04
- Added `tools/own_map_extras_data.py` as a reusable source-backed generator and wired it into the existing Map Maker More tab. It reads `recipe.json`, `solid.json`, and an optional quest JSON; validates an undirected waypoint graph; matches quest points only within a strict 40-unit radius and only on the connected component; writes atomically; and backs up changed reports.
- The Map Maker GUI refuses output inside the read-only source export or on top of the quest input. The EXE registry includes the helper so packaged builds can call it.
- Generated offline reports: Harvest `1516/1516` connected waypoints; `1/31` quest steps matched; 3 trial location candidates (arena size not proven). Nacht `0/175` and Kino `0/759` connected from their selected starts: nearest start points are outside the strict 40-unit threshold, so no placements are emitted. Do not raise the limit to hide this source/graph alignment problem.
- Harvest has no map-specific relic rows in the available `outbreak_any_relics.gsc`; wildcard rows are not attributed to Harvest. `relics` stays empty until original map-specific names/effects are sourced. The other unresolved quest points need corresponding reachable solid-map points or better source positions.
- Map Maker already has an EE step tab with on-map placement, checks, save, and two-way EE Maker import/export. Keep the dedicated EE Maker for detailed trigger/reward/boss authoring and script packaging; expose the workflow through Map Maker rather than merging away its standalone use.
- Cleaned context-managed reads in `tools/ee_core.py` and affected test reads. Focused tests: 7 own-map extras, 16 Map Maker/EE, 18 EE any-map, and 38 EE merge/round-trip checks passed (79 total); Python syntax passed and no ResourceWarnings remained in the rerun.
- Rebuilt `Blackwing Map Maker.exe` and `Blackwing EE Maker.exe`; both build-runner startup smokes returned `ok`. Feature click-through in the packaged Map Maker remains unverified. BO7 was not launched; no installed mods or BO3 sources were changed.
- Backup: `backups/own_map_extras_mapmaker_integration_20261204_pre_delivery/` plus the earlier pre-change snapshot `backups/own_map_extras_data_20261204_142630_pre/`. Roll back Map Maker/registry/EE sources from the pre-delivery snapshot; restore generated reports from the same snapshot if needed.
- Pending delivery: copy sources, reports, docs and rebuilt EXEs to the existing Drive mirror and refresh the shared tools archive; verify cloud SHA-256. GitHub publication is blocked because this source directory has no `.git` checkout or remote.


## Antigravity failover checkpoint — 2026-12-04
- Antigravity is temporarily marked out in `data/agent_board.json`; Codex takes its unfinished Job 9 materials, animation, lighting, clean-map, and codec work until its quota returns. Claude owns live BO7 testing; Kilo's engine/navigation assignments remain with Kilo. No game launch/install or protected files touched.
- Strict `newmap_gate` full stock checks passed 5/14: map_game_objects, glass_map, com_map, streaminginfo, col_map (all 3/3 same; raw share ≤0.32%). Saved score file is stale.
- Next three Part 2 codecs fail due to missing `_pack_words` / `_unpack_words` imports; they still encode most data as unnamed words, which will not satisfy the strict raw-data threshold. Need field-level decode, not a superficial import fix.
- Remaining 9/14: navmesh, map_ents, map_fx_objects, fx_map, gfx_map_trzone, aipaths, collisiontile, tacgraph, gfx_map. `tools/newmap_gate.py` remains Claude-owned and must not be edited.
- `bw_material_converter.py`, `bw_animation_converter.py`, `bw_lighting_converter.py`, and `bw_build_cache.py` exist. `glb_node_balancer.py` was not found in the tracked tools tree; verify whether an equivalent already exists before adding one.
- Complete source/test evidence before integrating to GUIs/EXEs; preserve both offline behavior and truthful online/runtime labels. Drive/GitHub synchronization and packaged builds are pending for the failover changes.


## Kilo/Claude status review and failover integrations — 2026-12-04
- Kilo's Nacht EE package exists but is not import-ready: the current quest validator fails `n04_song_complete` (`song`) and `n08_radios_complete` (`lore`). Its candidate teddy/radio locations lack traceable BO3 source file/line citations in the delivered records. Models, song/voice, FX, and interaction animation dependencies are still missing. Keep the package out of production/runtime registration until the schema is made compatible without weakening validation and positions are source-checked. Jobs 7/11/19/23 remain open.
- Claude's latest shared runtime evidence is the v80 Harvest hybrid test on Ashes (round 1 zombie pursuit/combat contact, 7 doors, power, and 1,516 reported connected waypoints); the note says that test was still running. The `bw_mv_zombie` BO3-bone movement build is offline-only; v91 was queued, with no newer result/screenshot/log in the handoff. Native original model registration is not certified by this.
- Completed safe integrations: Asset Hub Source QA now calls the existing material, animation-structure, and lighting-source analyzers; Map Maker exposes the shared evidence-gated script-call scan; the existing Texture Tool retains its Camo Pack workflow. Focused suite: 86/86 passed, syntax/registry checks passed. All of these are offline/local capabilities; online cloud/browser access and BO7 runtime verification remain unimplemented/unverified.
- Pending: rebuild and click-test the existing Asset Hub, Map Maker, and Texture Tool EXEs after the current live-test window is released; synchronize and hash-check their existing Drive copies. Do not change installed mods while BO7 is running.

## Blank map creation in Map Maker — 2026-12-04
- The existing app supports a blank hybrid BO7-host project and a separate standalone no-host project. The latter creates a fresh Blackwing/Godot world; it does not load in BO7.
- Clarified the existing New Map UI and added regression coverage for the no-host project contract and truthful native status.
- Offline check: 32 focused tests passed across Map Maker, map floor guard, gameplay audit, script compatibility, map codec imports and map inspector; changed Python files compile. No packaged feature test was run.
- Native blank BO7 world output remains blocked by missing gfx_map/streamed-world, Havok collision and AI-graph writers. Stock Mod Zones v4.10 documents an own_map package/selector configuration route, but Blackwing has not live-tested one of its maps through it. The saved gate score is stale; refresh only after Claude releases the active test window.
- Source delivery: the existing Drive `tools_source.zip` was updated in place and its re-downloaded SHA-256 matched the uploaded archive; the established GitHub source mirror received the tested Map Maker integration at commit `9c7b790` (only 15 selected files staged; other agents' working changes stayed unstaged).
- No game launch, install, deployment, or installed-file write. Map Maker EXE rebuild and packaged click-through remain pending because Claude's BO7 test is running.

## Own-map route and native codec status — 2026-12-04
- The own_map setting is a documented package/selector configuration path, not proof of a live custom world. Claude owns BO7 testing.
- Current map_ents/map_fx_objects/fx_map sources are lossless opaque-block scaffolds; the source unit tests pass, but they do not meet the named-field gate. No fresh gate result is available.
- Local GrayWolf layout tables identify the collisiontile outer structure but not the semantic Havok 2024.2 field schema. Do not fabricate a serializer or count this as a writer.
- Next safe work: after the live queue clears, round-trip the smallest collisiontile on an isolated copy before attempting any field change.

## Online/offline Map Maker status — 2026-12-04
- Offline project authoring/package/build is available; private-LAN project transfer is implemented and source-tested. It uses temporary access codes, private addresses only, and unencrypted transport.
- Drive-folder project export is not proof of cloud sync. The current share helper returns cloud_synced=false; browser collaboration, remote builds, accounts and public Internet multiplayer remain unimplemented.
- Native BO7 build/play remains separate and unverified.
## Independent BO7 map route — security and writer correction (2026-12-04)
- Stock Mod Zones v4.10 documents an `own_map` selector/package setting, but the installed `mod.json` explicitly says zone validation skips the publisher signature. Under permanent security rules, this configuration is **not authorized for live Blackwing testing**. The loader contract is marked offline-only and lists Kronos v1.41; v1.42 compatibility is unverified. Next step is a signature-preserving authorized interface, not a bypass.
- Retired the unverified 264-byte collisiontile emitter: it only replaces a name/hash in an opaque blob, has no sample provenance/round-trip/shape proof, and conflicts with the inspected 1,248-byte smallest Ruby tile. The old `own_map_package.py` was a scaffold (BSP returns `None`, BO3 entity text, unresolved zone references); its CLI now fails closed and creates no files.
- Havok 2024.2 collision writing remains externally blocked: required pieces are authorized SDK/reflection schema or publisher specification, BO7 collisiontile wrapper/reference/hash semantics, and a known-good 2024.2 tile for field-level comparison. Public old-Havok/other-game serializers are not compatible evidence.
- Strict gate status remains historical 5/14 only; no fresh run was made while Claude may be using the shared test window. The gate's raw-field heuristic also accepts generic `f_*` groups, so a historical pass is not semantic-schema proof. Do not edit `newmap_gate.py` or its shared score file.
- Added guard tests: 6/6 passed for collision fail-closed behavior and the no-output package preflight. No EXE/live test/package load; native certification unchanged.
- Backup: `backups/codex_independent_map_guard_20261204_pre/`. Roll back the two tool files and docs/handoff from this snapshot if needed; do not restore the old collision blob to runtime use.

## Box-only collision writer finding and follow-up (2026-12-04)
- Claude's `tools/bo7_collision_boxes.py` is a distinct, narrow offline writer: compound (`0x209`) roots made of box (`0x105`) shapes. Claude reports two local stock `zm_sat_ruby` tiles round-trip byte-identically and generated floor, wall, stair, ramp and catwalk cases pass ray checks. It refuses compressed-mesh roots, other shapes, and tiles with pre-TAG0 data. This corrects the older broad statement that no collision writer exists; the generic 264-byte emitter remains retired.
- Codex's focused combined source suite passed 12/12 for the box writer, its collisiontile-codec delegation, and the fail-closed own_map package guards. These are offline unit tests; no BO7 load, package integration, or aggregate strict-gate rerun occurred. Last aggregate gate result remains historical 5/14; Claude reports per-type stock checks for collision, but no gate promotion is recorded here.
- `tools/own_map_package.py` remains a no-output preflight. Update its blocker text to account for the box-only subset and to name the unsupported roots/wrappers; do not enable package output until the remaining assets and the signature-preserving registration route are verified.
- Stock Mod Zones `own_map` is still blocked for our live use: installed configuration exempts publisher-signature verification, conflicting with the permanent security rule. Need a signature-preserving authorized configuration/interface; do not test by bypassing signatures.
- Next independent work: read-only named-field review of `map_ents` and `gfx_map` against local references; Claude retains the shared strict gate and live package queue. Don't edit its codec files or shared score. Preserve native certification as false.
- Backup: `backups/codex_collision_followup_20261204_192322_pre/`.
- Read-only schema audits: `gfx_map`/`gfx_map_trzone` have type IDs and size/pointer observations but no named surface/vertex/material/trzone field contract. `map_ents` exposes pointer/count arrays and nested trzone/edge/model records, but several payloads remain unnamed; the local template's provenance is unconfirmed. No semantic writer can be responsibly added until traceable stock fixtures and field/reference meanings are available.

## Reusable optimization and delivery status — 2026-12-04
- Reuse `tools/map_build_cache.py` for content-addressed incremental builds; do not promote the weaker sampling-based `bw_build_cache.py` as the universal cache. Existing LOD, map-budget, script-budget, and stream-tuning helpers should be wired into the current Map Maker profiles. Original Fidelity/Balanced/Performance selection is still missing; preserve appearance by changing only options backed by existing converters and include profile settings in build fingerprints.
- Online/offline remains an explicit requirement for every tool. Current Map Maker has local/offline use plus a private-address, temporary-code LAN transfer path whose transport is unencrypted. Cloud collaboration, browser editing, remote build queues, accounts, and public Internet multiplayer are not implemented; do not label the tool fully online. Any transport hardening must use a vetted TLS implementation and keep an offline fallback.
- Delivery: the existing shared `tools_source.zip` was updated in place with the current source, focused tests, research, and ledger snapshot; Drive file ID stays `1YHJbUJ9ScEhAGUrQoPUX7HEWzWIxDP9x`. Local SHA-256 and Drive readback size/MD5 are recorded in the turn report. GitHub selected-file commit: `206e446`; unrelated working-tree changes were left unstaged. No EXE was rebuilt because no GUI/runtime feature was changed.
