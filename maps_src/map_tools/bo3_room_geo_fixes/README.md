# bo3_room_geo_fixes — fixes for `tools/bo3_room_to_bo7_geo.py`

Offline only. **This does NOT make BO7 load BO3 models in-game.** It fixes
five defects in the offline room-geometry converter. No anti-tamper bypass,
no injection, no BO7 launch, no game assets published.

Source read (read-only, raw GitHub): `matthewgordy5678/blackwing-station-dev`,
`tools_src/tools/bo3_room_to_bo7_geo.py`, 4,480 lines, 208,251 bytes, last
commit touching it `986865d` (2026-12-01). All five fixes are grounded in
that file; exact original line numbers are in `INTEGRATION.md` and in the
`.patch` hunks.

## The five fixes

1. **MAPS covers only 3 maps, hosts provisional but unlabelled** (orig. lines
   63–69: `blackwing → zm_sat_ruby`, `mustafar → zm_sat_hornet`,
   `harvest → zm_sat_firefly`; the word "provisional" appeared only in a code
   comment, and `run_geo()` passed the bare host into the GSC with no status
   stored in the plan).
   → The 3 entries stay as defaults. Maps/hosts are configurable via a JSON
   config (`--maps-config`, see `maps.example.json` — adds e.g. kino,
   origins, giant). Every host is labelled: `zm_sat_ruby (PROVISIONAL host
   -- not probe-verified; the probe/survey decides for real)`, and the geo
   plan now stores `host_map` / `host_status` / `host_label` / `host_note`.
   A host is `verified` only when the probe/survey has verified it.
2. **`fit_footprint()` has no pure-Python fallback** (orig. lines 4252–4298:
   bare `importlib.import_module("numpy")`, ImportError without numpy).
   → `fit_footprint_stdlib()`: pure-stdlib path, same sampling, same 4 yaws,
   same scoring, same return dict. `fit_footprint()` tries numpy first and
   falls back on ImportError, printing which backend ran. Verified equal to
   the numpy path on 18 synthetic grid/footprint/tolerance cases plus a
   flat-grid and empty-footprint case, and with numpy hidden (see Tests).
3. **`compile_check()` / `builtin_audit()` fail valid GSC when Forge/Phantom
   aren't installed** (orig. lines 4091–4149: with no reference `.gsc` files
   the proven set is empty, so every builtin looks "unknown" and the compile
   returns False).
   → The audit is now a named **SKIPPED-with-reason** when no Forge/Phantom
   `.gsc` is found (reason names the missing dirs). A skipped audit never
   fails a clean compile. Banned builtins (`physicstrace`,
   `vectortoangles`, `getdvarstring`) are still reported and still fail.
   When reference files ARE present, behaviour is unchanged (unknown
   builtins still fail).
4. **`gen_probe_gsc()` / `forge_loadable()` crash with a raw traceback when
   Forge isn't installed** (orig. lines 3845–3862, 4024–4040: bare
   `open(POOL_LUA)` on
   `kronos/mods/forge_tool/lua/zm_builder_models_post.lua`).
   → `ForgePoolMissingError` (a `FileNotFoundError` subclass) names the
   missing file and the fix (install Forge, or `--no-forge`). New
   `--no-forge` probe mode skips the Forge-dependent step, reports exactly
   what was skipped, and still generates the probe GSC with 0 model rows
   (the original `gstr_rows()` already emits one empty chunk function for
   an empty list, so the GSC stays structurally valid; navmesh/clone
   sections do not need Forge props).
5. **`prepare_hina_input.py` is missing from the entire repo** (2,512-file
   tree listing, 2026-12-01: zero matches; nearest file
   `tools_src/tools/prepare_handoff.py` is a different tool).
   → `PREPARE_HINA_INPUT_SPEC.md` (+ `prepare_hina_input_spec()` in both
   files) documents where it should live
   (`tools_src/tools/prepare_hina_input.py`) and what the converter expects
   (`build(usermap_path, candidate_path, project_key=..., host=...)`,
   returns a dict with `same_stem_pair_candidates`), derived **only** from
   the call site in `bo3_to_bo7_offline_converter.pyw` lines 132–140 and
   `docs/offline_world_converter.md`. Labelled derived-from-call-sites;
   the file's real contents are **not** invented.

## Files delivered

| File | What it is |
|---|---|
| `bo3_room_geo_fixes.py` | Standalone module with all five fixes as importable, testable functions + a small CLI (`maps`, `fit-demo`, `audit`, `probe-plan`, `hina-spec`). Needs only the stdlib (numpy optional, for cross-checking the fit). |
| `patches/bo3_room_to_bo7_geo_fixes.patch` | Unified diff against the real tool. **For Claude to merge — do not apply automatically.** Dry-run + apply instructions in `INTEGRATION.md`. |
| `tests/test_bo3_room_geo_fixes.py` | Test suite, synthetic data only. Run `python3 tests/test_bo3_room_geo_fixes.py`. |
| `maps.example.json` | Example `--maps-config` (adds kino, origins, giant; all provisional). |
| `PREPARE_HINA_INPUT_SPEC.md` | Fix 5 spec (derived from call sites only). |
| `README.md` | This file. |
| `INTEGRATION.md` | Exact anchors, merge steps for main-pc Claude, and what still needs Matthew's PC. |

## Quick use (standalone module, no repo checkout needed)

```powershell
py -3.12 bo3_room_geo_fixes.py maps
py -3.12 bo3_room_geo_fixes.py maps --config maps.example.json
py -3.12 bo3_room_geo_fixes.py probe-plan --bo7map zm_sat_ruby --no-forge
py -3.12 bo3_room_geo_fixes.py hina-spec
py -3.12 bo3_room_geo_fixes.py audit some_script.gsc --proven-dir kronos\mods\forge_tool\scripts
```

Patched tool (after Claude merges the patch):

```powershell
py -3.12 tools\bo3_room_to_bo7_geo.py probe --bo7map zm_sat_ruby --no-forge
py -3.12 tools\bo3_room_to_bo7_geo.py geo --map kino --rooms all --maps-config maps.example.json
py -3.12 tools\bo3_room_to_bo7_geo.py hina-spec
```

## Tests

`python3 tests/test_bo3_room_geo_fixes.py` — synthetic data only.
Result on this machine (2026-12-01): **53 PASS, 0 FAIL** (exit code 0).
The patched file's own `selftest` (tiler + survey analyzer, run against the
patched copy with a stub `bw_paths`) also passed — see INTEGRATION.md §3.
Coverage: map defaults/config/errors, numpy-vs-stdlib fit equality
(18 cases) + numpy-hidden fallback, audit skipped/ok/fail + banned,
Forge missing/present/unknown-map, `--no-forge` plan, Hina spec labels,
the patched file imported with a stub `bw_paths` (fit, audit, Forge,
probe, maps config), patch dry-run + apply + recompile, CLI smoke tests.
