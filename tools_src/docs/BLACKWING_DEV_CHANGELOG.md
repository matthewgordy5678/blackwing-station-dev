# Blackwing Development Changelog

## 2026-12-04 — Client Builder cross-device access foundation

- Added credential-filtered, portable Client project snapshots with per-file SHA-256 manifests, archive verification, machine-path/email/secret redaction, and restore into a new folder.
- Added a browser companion to the existing Client Builder: temporary access-code session, sanitized map catalog, validated map-package import/export, private-peer filter, bounded archive validation, and explicit stop/revoke controls. This is LAN-only; transport is unencrypted and phone/second-PC testing remains pending.
- Fixed the existing Client Builder EXE specification to discover the sibling Client package from the project layout and bundle the new companion module. No standalone duplicate tool was added.
- Source suite: **23/23 Client Builder tests passed**, including local snapshot and loopback HTTP package-transfer tests; Python 3.12 syntax checks passed. These tests do not prove a phone connection, remote Drive replication, or BO7 loading.
- Backups: `C:\BO7 Kronos\blackwing_client\backups\online_offline_delivery_preupdate_20261204_021406` and `C:\BO7 Kronos\blackwing_bo7_prototype\backups\online_offline_delivery_preupdate_20261204_021406`.
- EXE build and Drive source/binary synchronization remain pending release verification.

## 2026-12-03 — Permanent operating rules and tool upgrade tracker

- Added project-root `AGENTS.md` and `BLACKWING_DEVELOPMENT_RULES.md` for continuous upgrades, evidence boundaries, backups, agent ownership and automatic failover.
- Integrated a per-tool upgrade tracker into Studio Health, using the existing registry, build report, source mirror and EXE SHA audit.
- Added explicit test evidence recording and distinct rebuild/sync flags; missing historical metadata remains unrecorded.
- Added a shared geometry/navigation integration backlog for connection discovery, playable regions, skybox separation, budget and collision/nav checks.
- **Still pending at changelog time:** focused regression results, Studio Health EXE rebuild/package test, and Drive synchronization/hash verification.

## 2026-12-03 — P1000 evidence and continuous integration checkpoint

- Recorded the public Hina/ZoneTool and x64-zt chain evidence without treating the private BO7 linker as available. Corrected the 12-triangle probe provenance to synthetic.
- Integrated reusable room graph analysis into seven existing registered tools through the shared adapter and Map Maker preview; extended Studio Health to show GUI integration, packaged startup evidence, aggregate counts and distinct EXE registrations.
- Re-ran 68 focused Python 3.12 tests and syntax checks; built eight affected EXEs and opened all eight packaged GUIs.
- Synced and SHA-256 verified 165 source/report files, all eight affected EXEs, and all 57 distinct registered EXEs. The tracker exposes one duplicate EXE registration and 46 other tools pending rebuild/sync.
- Feature-level GUI click-through remains pending. Native BO7 asset registration remains unverified.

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



## 2026-12-04 — Agent result integration and offline Source QA
- Added a Source QA page to the existing Asset Hub, backed by `asset_source_qa.py` and existing material, animation-structure, and lighting-source analyzers. It writes separate local reports and refuses source overwrite.
- Added an offline script API call audit to the existing Map Maker through the shared evidence-gated scanner. It reports unresolved calls and never rewrites or certifies script behavior.
- Updated existing registries and Studio Health tracking with the current offline/online boundaries. Asset Hub, Map Maker, and Texture Tool do not gain cloud/browser connectivity from this pass; that status is explicitly marked as not implemented.
- Reviewed Kilo and Claude handoffs. Kilo's Nacht EE file currently fails two quest reward-kind checks and lacks source line citations for candidate positions. Claude's latest note reports the v80 Harvest hybrid live run and an offline-only moving model build queued for v91; no newer evidence was in the shared log.
- Focused verification: 86/86 tests passed; changed GUIs/helpers compiled; JSON registries validated. Packaged EXE rebuild/click-through and Drive sync remain pending until the live-test window is safe. No BO7 launch or mod installation.


## 2026-12-04 — Map Maker blank-world route clarity
- Reworded the existing Standalone route to describe a fresh no-host Blackwing/Godot world and state that it is not a native BO7 export. Added regression checks for the no-host project contract and the UI wording.
- Verification: 32 focused offline tests passed; changed Python syntax passed. No package build or BO7 test.
- Native BO7 blank-world export remains blocked by missing world/streaming, collision, AI-map writers and an authorized registration interface.
- Backup: `backups\codex_blank_map_ui_20261204_165844_pre`.
