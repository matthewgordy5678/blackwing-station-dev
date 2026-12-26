# INTEGRATION.md — tester_one_map (fix #1, for main-pc Claude)

Edit locks: take one on `overnight_tester.py` and `bo7_test_runner.py`
(one at a time — the patches touch different files, but apply + verify one
before the next). `map_test_tools.pyw` and `overnight_all_maps.json` need no
lock for the code itself (small, self-contained hunks), but use the same
one-at-a-time rule. Do NOT edit `map_import.py` here — this fix needs no
change to it.

## 1. Copy the new module (no patch, no lock needed)

Copy `tester_one_map.py` into `tools_src\tools\` (next to
`overnight_tester.py`). It is stdlib-only and imports `bo7_test_runner`
lazily, so it cannot break any other tool's import.

## 2. Apply the patches (repo root, `patch -p1`)

```bat
cd <repo root>
patch -p1 < patches\overnight_tester.one_map.patch
patch -p1 < patches\bo7_test_runner.one_map.patch
patch -p1 < patches\map_test_tools.one_map.patch
patch -p1 < patches\overnight_all_maps.one_map.patch
```

All four were verified to dry-run clean, apply clean, and produce files
byte-identical to `patched/` against HEAD 4f62359. If a hunk fails because
main moved, regenerate with `py -3.12 make_patches.py --repo-root <root>`
after hand-merging the `patched/` copy — do not hand-edit the `.patch` files.

## 3. Verify (on the PC, BO7 closed)

```bat
py -3.12 tools\tester_one_map.py check --bundle maps
py -3.12 tools\bo7_test_runner.py --overnight --bundle maps --plan maps --dry-run
py -3.12 tests\test_tester_one_map.py
```

* `check` must list every pack with a one-map total under 64. If the
  whole-bundle total is OVER and a one-map total is also OVER, park a mod
  first — the check names the count; do not raise the cap.
* The dry run must say "one-map install: parking the whole bundle" and every
  map must show a `project` plan with a "script cap: N of 64" line under the
  cap. No map may say "bundle-switch on --name maps".
* Tests: 12 checks, all pass (they need the repo tools on path; see the test
  file header).

## 4. Tonight

```bat
run_overnight_one_map.bat
```

It runs `check`, then the dry run, then the real overnight run
(`--overnight --bundle maps --plan maps`, `--minutes 8 --hours 9` defaults;
`--maps k1,k2` limits it). The morning report lands in
`data\autotest\reports\overnight_<date>.md/.json` as before, plus one
group-chat line. Per-map resume/state behaviour is unchanged (a stopped run
resumes with the next unfinished map).

If a map is SKIPped with "script gate ... OVER THE CAP", that map's single
pack plus the other enabled mods really do exceed 64 — park a mod and re-run
that map with `--maps <key>`; do not flip `install=bundle` to get around it
(the gate refuses that too, by design).

## 5. Notes for the merger

* Default is `install="one"` everywhere (overnight_tester DEFAULTS, the
  `--install` CLI default, the `overnight_all_maps.json` var). `install=bundle`
  is an explicit escape hatch only.
* `plan["park_first"]` is set by the overnight flow only. A standalone
  `bo7_test_runner.py --project X` run has no `park_first`, so its preflight
  counts whatever import packs are actually live — the strict behaviour.
* The F7 "Our Maps" menu is a separate fix (#2): after each one-map install
  only that map is installed, so F7 must list only the installed map — run
  that fix's check/generate/install step after this merge, before the
  overnight run, or F7 will still show all 11 with dead picks.
* Nothing here changes `map_import.py`, the bundle format, the click scripts,
  or the report format. `rep["cfg"]` now records `install`, so the morning
  report shows which mode ran.
