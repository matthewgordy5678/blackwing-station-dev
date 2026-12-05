# One-Click GUI Acceptance — 2026-12-05

## Result
The rebuilt Blackwing Cross-Game Copy Paste GUI completed an offline conversion/package run for one selected BO3 map, `zm_bwnew_test`. The source project folder contains nine `.map` files; the generated manifest contains exactly one explicitly selected map. The GUI automatically switched content type to Map and filled the map name from the selected file.

**Classification:** packaged GUI offline preparation passed. This does not establish BO7 runtime loadability or live gameplay.

## Workflow gates

| Gate | Result | Evidence / limit |
|---|---|---|
| Copy/select map | PASS | GUI selected only `zm_bwnew_test.map`; siblings were excluded. |
| Paste/stage output | PASS | Wrote into isolated `F:\BlackwingAcceptance\gui_oneclick_20261205`. |
| Dependency detection | PARTIAL | Manifest found 15 dependencies and reported 13 unresolved references. |
| Convert | PASS | One map converted; elapsed 50.74 seconds. |
| Optimize | NOT VERIFIED | This GUI path did not demonstrate a separate optimization stage. |
| Build/package | PASS | One ZIP created; 22 entries; ZIP integrity check clean. |
| Register | STAGED ONLY | Local selector catalog was staged; `in_game_menu_visible=false`. No game registration was tested. |
| Play | NOT RUN | BO7 remained closed; launch requires owner approval and a supported runtime path. |

The generated package declares `playable=false`, `native_loading_verified=false`, and runtime status `blocked_no_verified_native_world_loader`. No substitute assets were used. Package SHA-256: `fdced1a19683ab9b9df52199fe79706b4b1bc205d41d58096a2c65d785ee018d`.

## Source safety
The source map SHA-256 before and after the GUI run was identical: `4fa8792416e419c0d06c9687d0f21530df207db4b6859511946604522dd02fbb`.

## Fix integrated
Selecting an individual `.map` used to pass its parent folder into the batch converter, unintentionally including sibling maps. The existing clipboard boundary now passes an explicit selected-map list; the batch converter validates that list against the source project. The GUI picker now defaults to Map and uses the selected map's stem as the name. Cline retains ownership of package/cache internals; this change is limited to the selection boundary and tests.

## Automated tests
The focused acceptance and package recovery suites passed **39/39**. A full `unittest discover` run initially stopped at a duplicate-module import (`test_chat_report`); package-mode discovery is being run separately. Existing warnings/errors from the full suite will be reported without suppressing them.

## EXEs
Three candidate EXEs were rebuilt to `F:\BlackwingAcceptance\build_20261205`; build smoke passed. Cross-Game Copy Paste was exercised through its actual GUI. Client Builder and Map Maker received startup smoke checks only.

- Client Builder — 38,356,291 bytes; SHA-256 `0ad2e658db9328f6c2775f4512868c29813646921dc4efe113e3489c5037becd`
- Cross-Game Copy Paste — 40,170,452 bytes; SHA-256 `3f111e678ce4b820a68a26a58200875a464063012a8bd4e69d06d53281b402a4`
- Map Maker — 46,667,550 bytes; SHA-256 `9766d8b6a521dc135ac86136bb08e0040e603e0f896ed494035c34d383387591`

The usual D: EXE targets were not replaced because Cline's older Copy/Paste instances are still running. Candidate builds are preserved on F:; do not close Cline's windows or replace its active executable during its work.

## Remaining acceptance work
1. Resolve or isolate the test discovery collision, then report full-suite status.
2. Run the actual GUI stages for a destination-supported optimize/build/registration path; do not treat staged catalog output as live registration.
3. Have Claude run the live BO7 test after owner approval and after coordinating the active test window.
4. Verify original textures, lighting, collision, zombie navigation, guns, doors, perks and Mystery Box in-game; none were proven by this offline package run.
5. Promote candidate EXEs to the normal local output only after the active Cline instances close; keep backups.

## Rollback
Pre-edit files are in `C:\BO7 Kronos\blackwing_bo7_prototype\backups\codex_oneclick_acceptance_20261205_pre\`. Restore those copies to revert the focused selection fix.
