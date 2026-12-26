# Tester, one map at a time — fix #1

The overnight tester installed **all 11 maps at once**, and after the
script-memory fix its preflight **refuses** that — correctly. This makes the
tester install **one map at a time**, so the overnight test can run.

## Where the all-11 install lives (all grounded in the public dev repo, HEAD 4f62359)

| piece | file + line | what it does |
|---|---|---|
| Overnight loop | `tools_src/tools/overnight_tester.py`, `run_maps` | builds every plan with `bo7_test_runner.make_plan(bundle=..., key=...)` |
| Bundle install | `tools_src/tools/bo7_test_runner.py`, `install` | for a bundle plan calls `map_import.bundle_switch("on", bundle)` |
| Bundle switch | `tools_src/tools/map_import.py:5721` `bundle_switch` | copies the WHOLE bundle — every pack's GSC parts — into `kronos\mods` ("installed %s (1 GSC script for %d maps)") |
| 64-script cap | `tools_src/tools/gsc_bundle.py:58` `SLOT_CAP = 64` | Kronos links at most 64 custom GSC scripts per match; script 65+ is dropped **without any log line** (gsc_bundle.py:3-8) |
| The refusal | `map_build_preflight.preflight_bundle`, `script_cap` FAIL | "OVER THE CAP - park a mod before installing" when parts + other scripts > 64; `map_import.build_bundle` prints the same line (map_import.py:5651-5655). The Kino + Origins bundle already sits at 62/64 scripts (map_script_budget.py docstring). Note from the #3 GitHub push audit (same day): the script-memory fix's preflight-refuse behaviour is **not in GitHub HEAD** — HEAD's tester preflight only warns (bo7_test_runner.py:252) and no `map_script_budget` call exists in the tester path; the refuse behaviour lives on the PC, unpushed. This fix's preflight gate is what carries the refusal into the repo, so the overnight loop can pass it by installing one map. |
| The runner's gap | `tools_src/tools/bo7_test_runner.py`, `preflight` | only **warned** about other import packs in mods — the all-11 install sailed through the runner and hit the gate later |

## The one-map install already exists (nothing invented)

* `map_import.build_pack` writes **one** script `zm_blackwing_import_<key>.gsc`
  into staging `mods/blackwing_import_<name>/` (map_import.py:5167-5195).
* `map_import.switch(proj, "on", selftest=True)` copies that one dir into
  `kronos\mods` — "+1 GSC script" — and `switch off` takes it straight back
  out (map_import.py:5220-5247).
* `bo7_test_runner.make_plan(project=...)` already builds a project plan on
  exactly that path (bo7_test_runner.py:103). The overnight loop just never
  used it. This fix wires it up.

## What changed

* **`tester_one_map.py`** (new, stdlib only) — `slot_gate` (real slot count
  from `gsc_bundle.load_order` when importable, else a stdlib fallback counter
  with the same rules; OVER = refuse, AT CAP = warn), `one_map_plan` (one pack
  as a project plan; refuses loudly when the pack was never built),
  `park_imports` / `verify_only_one_installed` (park the whole bundle + other
  import singles before map 1; nothing left live after each map), `check`
  (read-only before/after table). The 64 cap is **never** raised.
* **`patches/overnight_tester.one_map.patch`** — `install="one"` by default
  (config validates it); `run_maps` parks the bundle first, then builds a
  one-map plan per map with a script gate **before** the runner (OVER = that
  map is SKIPped with the gate text in the report, never stops the run), and
  verifies nothing is left live after each map. `install="bundle"` stays as
  an explicit escape hatch. The end-of-run "bundle-switch on" only happens in
  bundle mode; one-map mode ends with nothing installed.
* **`patches/bo7_test_runner.one_map.patch`** — preflight now runs the real
  slot gate instead of only warning (OVER = fail, naming one-map testing as
  the fix). A plan key `park_first` lists dirs the overnight flow parks
  before install, so a dry run models the post-park state instead of counting
  what is live now. Plus `--install one|bundle` for `--overnight`.
* **`patches/map_test_tools.one_map.patch`** — the Test tab logs a note when a
  bundle key is entered: that installs the whole bundle; leave it empty to
  test one map at a time (already the project path).
* **`patches/overnight_all_maps.one_map.patch`** — `install: one` var + step
  field, and the description now says one map at a time.
* **`run_overnight_one_map.bat`** — tonight's driver: `check`, then a dry
  run, then the real overnight run. It never launches BO7 itself; the
  established tester does that, run by Matthew / main-pc Claude.

## Before / after (synthetic fake Kronos, 59 other scripts live — see BEFORE_AFTER.md)

| install | slot count | verdict |
|---|---|---|
| Whole 11-map bundle (before) | 6 parts + 59 = **65 of 64** | **OVER — refused** |
| One map at a time (after) | 1 + 59 = **60 of 64** | OK, per map, all 11 packs |

## Tests

```
python3 tests/test_tester_one_map.py
```
12 tests, ALL TESTS PASSED (real repo modules from a sparse checkout:
fallback counter matches `gsc_bundle.load_order` exactly; gate OK / AT CAP /
OVER; park + verify; one-map plan is a project plan with 1 script; patched
preflight refuses the bundle plan and passes the one-map plan; patched
overnight dry run walks all 11 maps as project plans). Fixtures are
synthetic; the 10 real pack keys come from the public repo `data/maps`, the
11th pack is synthetic and labelled so. Kino / Origins keys are not in the
public repo — the loop reads whatever packs the installed bundle has, so no
keys were invented.

## What this will NOT do

* It will NOT make BO7 load more than 64 scripts, or any BO3 model /
  character / weapon, in-game. It only counts what a match would link and
  installs less of it at a time.
* It never launches BO7 itself, and never edits a project, a bundle, or a
  staging pack. Parking removes live copies from `kronos\mods` only; the
  staging copies stay.
