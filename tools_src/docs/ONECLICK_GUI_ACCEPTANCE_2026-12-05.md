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
The focused acceptance and package recovery suites passed **39/39**. The full `unittest discover` command initially stopped at a duplicate-module import (`test_chat_report`). Package-mode discovery was then attempted. It exposed multiple unrelated failures/errors and produced a Tkinter callback error (`invalid command name "…pump"`), then stopped making progress for over a minute. The test run was interrupted; it did not complete, so there is no valid full-suite pass/fail total. The focused acceptance and recovery suite remains 39/39 passed.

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


## Delivery verification
The candidate source, tests and report are in the requested Blackwing Tools Drive hierarchy. Drive metadata readback matched local byte size and MD5 for each listed item; the local SHA-256 values are below (the Drive metadata endpoint exposes MD5, not SHA-256). The three EXEs were updated in place in the existing `exe (new, 12-01)` folder. The source changes and tests were pushed to the existing GitHub repository `matthewgordy5678/blackwing-station-dev`, branch `main`, source/test commit `8a020bdb7795a41379176fe3488295959ee26fe2` and report/checksum update commit `662675b96188a088b6f7f8125419d5ae0accf551`.

| File | Drive ID | Bytes | Local SHA-256 | Drive MD5 |
|---|---|---:|---|---|
| `cod_clipboard.py` | `1cBMbjqZ0l2cxQfK6lOXESFlIdL3N-G5d` | 29,914 | `914C7D29486A099A3736AE37ED2053DC03A955EC8C2A87DC759228A854E48888` | `d8a37d95291d8ddf4b254d86646ff8ff` |
| `cod_clipboard.pyw` | `1LXg0ovQR2hlBVB5kNR8iRzYOwaneMC-j` | 24,347 | `058F7C2C94A1A1710F2A7E4DBB54741EC8EC7AE6F0EF1612FF9E8E23D78B7A8A` | `c64e41a7bba4c64986b5ced0b5c68948` |
| `bw_batch_convert.py` | `1umqijfwKVO-lGSw1f_nPm8ndtMn7kZl5` | 9,055 | `37DD80D807A30FB5B0CF087438ABF5F679F3D5D1B4AB97FD9599D555BCE29F15` | `71eace17d21a86d85fc6ea2588d057a8` |
| `test_dependency_classification_and_quickpath.py` | `1YJgJ2gSudZd-4yknh9KOcXdnNClh8hKs` | 9,550 | `6FD40E95399757230AE5A13BBF71121FCE716BE51CD0CF979A883752540C3677` | `cdafc875edd7f838bd20f32462a02822` |
| `test_package_recovery.py` | `1td9TBj1YwtJXaOgx0o-tdHVgclrn5Z2v` | 7,410 | `5E8621096E3BBFA81734C0BCE4EADCE3194ACAD7BBA7B2C03F440F317EE3366C` | `8d2161e83f95b0ffa0c35041529c81cd` |
| `Blackwing Client Builder.exe` | `1AjdEAOuD7oGF5iG9FlwYMyet77N3U6P_` | 38,356,291 | `0AD2E658DB9328F6C2775F4512868C29813646921DC4EFE113E3489C5037BECD` | `d8a92df9aac9a6c5b9970ff6e241adc0` |
| `Blackwing Cross-Game Copy Paste.exe` | `1OMH0LXhuenXuT5lnLzJjBYT2q9frS2oM` | 40,170,452 | `3F111E678CE4B820A68A26A58200875A464063012A8BD4E69D06D53281B402A4` | `261297648f1f18600cb8dffe0cd602e4` |
| `Blackwing Map Maker.exe` | `1CrdZM46iGg6oEE1_RH8R1_EUmTkZuldP` | 46,667,550 | `9766D8B6A521DC135AC86136BB08E0040E603E0F896ED494035C34D383387591` | `6f399df89a1f6313d419790cf49b22f8` |
| `ONECLICK_GUI_ACCEPTANCE_2026-12-05.md` | `1r4LkgnysEFrxE9g2kFlgmUErYUOU1us7` | 4,468 | `26D3A97FD7CCC9BDFDDF5B49207E4E78B702B828990CFEEC97E1CD75F627391A` | `7a36de8b13d33430124443342d7073fb` |

