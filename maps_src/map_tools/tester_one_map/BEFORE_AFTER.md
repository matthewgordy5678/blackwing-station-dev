# BEFORE_AFTER.md — tester_one_map (fix #1)

All numbers below are from the synthetic fake Kronos tree in
`tests/test_tester_one_map.py` (14 non-import scripts live in the base tree:
2 custom_scripts + 5 blackwing_menu + 5 some_mod + 2 unlisted; the whole
bundle has 6 GSC parts; the 10 real pack keys are from the public repo
`data/maps`, the 11th pack is synthetic and labelled so). The real repo
modules (`gsc_bundle.load_order`, `bo7_test_runner`, `overnight_tester`,
`map_import`) ran against that tree — no counts were hand-computed.

## The refusal (before)

With 59 other scripts live (base 14 + 45 extra enabled-mod scripts):

| install | count | verdict |
|---|---|---|
| Whole 11-map bundle | 6 parts + 59 = **65 of 64** | **OVER — preflight refuses** |
| One map at a time | 1 + 59 = **60 of 64** | OK |

`tester_one_map.py check` prints exactly that, per pack (all 11 packs:
one-map 60 OK, whole-bundle 65 OVER), and exits 0 because every one-map
install fits.

## The gate, at the boundaries

| live others | install | total | status |
|---|---|---|---|
| 14 | one map | 15 | OK |
| 59 | one map | 60 | OK |
| 59 | whole bundle (6 parts) | 65 | OVER (refused) |
| 63 | one map | 64 | AT CAP (allowed, warned — the next script would drop) |
| 63 | whole bundle | 69 | OVER |

## The overnight loop (before -> after, dry run)

Before (pristine `overnight_tester.run_maps`):
`step 4: install: map_import bundle-switch on --name maps, then
bundle-switch selftest --key <K> --no-tour` — the whole bundle installs,
then one pack's run store is turned on. Preflight only warned about other
import packs; the script-cap FAIL came later (or, worse, Kronos silently
dropped scripts past 64 with no log line).

After (patched, dry run over the same fake tree):
`one-map install: parking the whole bundle + other import packs before map 1`
then, per map, `step 1: plan: project ... (key <K>)` and a preflight line
`script cap: 60 of 64 (this install +1 script(s), 59 live now)` — 11 maps,
11 project plans, 0 bundle installs, 0 SKIPped maps. The dry run changes
nothing on disk (mods dir byte-identical before/after).

## What the tests prove (12 checks, ALL TESTS PASSED)

* Fallback counter == `gsc_bundle.load_order` exactly (order + files),
  disabled mods never counted, unlisted mods counted (ON by Kronos' rule),
  a `.gsc` with a same-name `.gscc` twin counts once.
* `slot_gate`: one-map 15 OK (base tree), bundle 65 OVER, one-map 60 OK
  (same tree), AT CAP at exactly 64.
* `check_bundle`: all 11 packs built, one-map 60 OK, bundle 65 OVER.
* `park_imports`: removes `blackwing_import_maps` + stray singles, never
  touches `blackwing_menu`; `verify_only_one_installed` pass/fail cases.
* `one_map_plan`: a project plan, 1 script
  (`zm_blackwing_import_imp_harvest.gsc`); refuses an unbuilt pack with
  "build the pack first".
* Patched preflight: bundle plan FAILs with "OVER THE CAP ... test one map
  at a time"; one-map plan passes the gate at 60 of 64.
* Patched overnight dry run: walks all 11 maps as project plans; bundle
  mode kept as an escape hatch and still prints its warning.
