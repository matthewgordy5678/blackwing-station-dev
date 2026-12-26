# INTEGRATION.md — for main-pc Claude (merge only, do not apply automatically)

**Do NOT apply the patch automatically and do NOT edit
`lookalike.py`, `prop_match.py`, `map_import.py`, `map_maker.pyw` or
`map_maker_core.py`.** This patch touches only
`tools_src/tools/bo3_room_to_bo7_geo.py`. Per the 2026-12-01 team rule, take
an edit lock first (`py -3.12 tools\edit_lock.py acquire
tools\bo3_room_to_bo7_geo.py --owner Claude`), back up before changing, and
release after.

## What was read (grounding)

- `tools_src/tools/bo3_room_to_bo7_geo.py`, 4,480 lines, 208,251 bytes,
  read-only via raw GitHub, commit `986865d` (2026-12-01) the last commit
  touching it.
- `tools_src/tools/bo3_to_bo7_offline_converter.pyw` lines 1–260 (the
  `prepare_hina_input` call site, lines 132–140) and
  `tools_src/docs/offline_world_converter.md` (fix 5 only).
- Full-repo file tree (2,512 files, 2026-12-01): zero matches for
  `prepare_hina`; nearest file `tools_src/tools/prepare_handoff.py` is a
  different tool.

## Patch contents — exact anchors in the original file

Patch: `patches/bo3_room_to_bo7_geo_fixes.patch` (391 lines, unified diff,
`a/tools_src/tools/bo3_room_to_bo7_geo.py` →
`b/tools_src/tools/bo3_room_to_bo7_geo.py`).

| Fix | Original anchor | Change |
|---|---|---|
| Docstring note | lines 34–37 (end of module docstring) | Adds a FIXES paragraph pointing at this patch. |
| 1. Configurable maps | lines 63–69 (`MAPS`, `MAP_ALIASES`) | Adds `DEFAULT_MAPS`, `DEFAULT_MAP_ALIASES`, `MAP_HOST_STATUS` (all `"provisional"`), `PROVISIONAL_HOST_NOTE`, `host_label()`, `load_maps_config(path)` (mutates `MAPS`/`MAP_ALIASES`/`MAP_HOST_STATUS` in place; accepts dict entries or the original 3-item list form; validates `host_status` ∈ {provisional, verified} and alias targets). |
| 1b. Host in plan | `run_geo()`, lines ~1013–1015 (`plan = {...}`) | Plan gains `host_map`, `host_status`, `host_label`, `host_note`; console prints `host <label>`. The `gen_loader_gsc(name, plan, MAPS[key][2])` call is unchanged (the GSC header still names the host map; the label lives in the plan + console). |
| 4. Named Forge error | `forge_loadable()`, lines 3845–3862 | Adds `ForgePoolMissingError(FileNotFoundError)`; missing `POOL_LUA` (line 61: `kronos/mods/forge_tool/lua/zm_builder_models_post.lua`) raises it with the path + `--no-forge` hint instead of a raw traceback. Malformed pool (no `pool=[==[` block) raises `ValueError`. Unknown-map `sys.exit` behaviour is unchanged (out of scope). |
| 4b. `--no-forge` | `gen_probe_gsc()`, lines 4024–4040; `run_probe()`, lines 4040–4090 | `gen_probe_gsc(bo7map, nmodels, no_forge=False)`; with `no_forge`, model rows are 0 and the generated GSC gets a `--no-forge` note header. `run_probe()` passes the flag through (bundle + single paths) and prints the skip line naming `POOL_LUA`. |
| 3. Audit SKIPPED | `builtin_audit()`, lines 4091–4116; `compile_check()`, lines 4117–4149 | `builtin_audit()` now returns `(unknown, banned, audit)`; `audit["status"]` is `"skipped"` with a reason naming the missing dirs when zero Forge/Phantom `.gsc` files are found (tracked in new global `_PROVEN_FILES`); banned builtins are still reported when skipped. `compile_check()` prints `builtins audit SKIPPED (...)` in that case and returns `zero == 0 and not banned and (skipped or not unknown)` (was `zero == 0 and not unknown and not banned`). |
| 2. stdlib fit | `fit_footprint()`, lines 4252–4298 | Original numpy body moved unchanged to `_fit_footprint_numpy()`; new `fit_footprint_stdlib()` (pure stdlib, same result); new `fit_footprint()` tries numpy, falls back on `ImportError` with a printed note. |
| 5. Hina spec | new section before `# --- CLI`, `main()` lines 4436–4480 | Adds `PREPARE_HINA_INPUT_SPEC` dict + `prepare_hina_input_spec()` and a `hina-spec` CLI subcommand. No file is created or claimed. |
| CLI | `main()`, lines 4436–4480 | `--maps-config` on `geo` / `probe` / `survey` (applied in `main()` before dispatch); `--no-forge` on `probe`; `hina-spec` subcommand. |

## Merge steps (Claude, on the main PC)

1. Edit lock + backup:
   `py -3.12 tools\edit_lock.py acquire tools\bo3_room_to_bo7_geo.py --owner Claude`
   (back up the file first; map/tool history rules apply).
2. Dry-run only (do not apply yet):
   ```
   cd <repo root>
   patch -p1 --dry-run -i <unzipped>\patches\bo3_room_to_bo7_geo_fixes.patch
   ```
   Expect: no output / `checking file tools_src/tools/bo3_room_to_bo7_geo.py`
   with no FAILED hunks. If any hunk fails, the file has moved on since
   commit `986865d` — stop and reconcile by hand using the anchors above;
   do not force the patch.
3. Apply, then syntax-check (no BO7 launch):
   ```
   patch -p1 -i <unzipped>\patches\bo3_room_to_bo7_geo_fixes.patch
   py -3.12 -m py_compile tools\bo3_room_to_bo7_geo.py
   py -3.12 tools\bo3_room_to_bo7_geo.py selftest
   ```
   `selftest` exercises the tiler + survey analyzer; it calls
   `fit_footprint()` (numpy path on the main PC, since numpy is installed
   there — to exercise the fallback, run a Python with numpy hidden, e.g.
   a venv without numpy, and check the `fit: numpy unavailable -- stdlib
   fallback` line appears with the same survey numbers).
4. Behaviour checks (offline, no BO7):
   ```
   py -3.12 tools\bo3_room_to_bo7_geo.py hina-spec
   py -3.12 tools\bo3_room_to_bo7_geo.py probe --bo7map zm_sat_ruby --no-forge --no-compile
   ```
   The probe run must print the Forge-step SKIPPED line (if Forge is not
   installed) and still write the probe GSC with 0 model rows. If Forge IS
   installed on the main PC, `--no-forge` still skips it (verify the note
   header in the generated GSC); run without `--no-forge` as the control.
5. Standalone module tests (no repo needed):
   `python3 tests\test_bo3_room_geo_fixes.py` — expect `ALL PASS`
   (the suite prints `N PASS, 0 FAIL`). The patched-file checks in the
   suite need the scratch copies; on the main PC set
   `BO3_GEO_SCRATCH=<folder holding bo3_room_to_bo7_geo.py and the patched
   copy>` or they print SKIP (not a failure). The patch-apply checks need
   the same folder.
6. Run `tools\publish_safety.py` before anything from this folder goes to
   GitHub/Drive. Nothing in this delivery contains game assets, secrets, or
   email (synthetic test data only; the synthetic Forge pool Lua in the
   tests contains invented model names, not real ones).
7. Release the edit lock. Post BEFORE/AFTER to the group chat per the
   starter-file rules.

## Behaviour changes to know about (intentional)

- `builtin_audit()` returns 3 values now, not 2. Any other caller of it
  (none found in the repo besides `compile_check()`) must unpack 3.
- `gen_probe_gsc()` takes a new optional `no_forge=False` parameter;
  existing calls are unaffected.
- `fit_footprint()` returns the same dict as before; only the backend
  selection changed.
- `MAPS` is still a module global with the same 3 defaults; a config file
  only adds/overrides entries. `resolve_map()` / `map_source()` /
  `load_room()` / `all_rooms()` are unchanged and see config entries
  because `load_maps_config()` mutates the globals in place.
- `forge_loadable()` still `sys.exit`s on an unknown BO7 map (unchanged);
  only the missing-file case changed (named error instead of traceback).

## What still needs Matthew / his PC

- **In-game verification**: none of this was tested in BO7 (offline only).
  The probe GSC generated with `--no-forge` (0 model rows) still needs a
  Kronos run to confirm the navmesh/clone sections work standalone, and a
  with-Forge run as the control. Main-pc Claude runs in-game tests, one at
  a time; Matthew runs them.
- **Which host is real**: all three hosts remain PROVISIONAL until the
  probe/survey verifies them. Only mark a host `"verified"` in a maps
  config after a real probe/survey run says so.
- **numpy on the main PC**: the stdlib fallback matters for Pythons
  without numpy (the file's own docstring notes Python 3.15 has no numpy);
  confirm which Python runs the tool there and whether the fallback path
  is ever hit.
- **Forge/Phantom on the main PC**: if Forge IS installed there, run
  `compile_check` on a generated GSC and confirm the audit status is `ok`
  (not `skipped`) — the skipped path only triggers when the mods are absent.
- **prepare_hina_input.py**: only Matthew / main-pc Claude can answer
  whether the file exists on the main PC. If it does, copy it into
  `tools_src/tools/`; if not, it must be written new from
  `PREPARE_HINA_INPUT_SPEC.md` (do not claim it matches a lost original).
- **Canonical check**: after merging, re-run the tool's own `selftest` and
  the standalone suite on the main PC and post the numbers to the group chat.
