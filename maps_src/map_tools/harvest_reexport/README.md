# Harvest re-export helper — Blackwing Station

Re-exports Matthew's real Harvest models (`bw_models`) with the new
fixes, and verifies each bundle. Built 2026-12-01.

**What this is NOT:** it does not re-export anything here — the real
Harvest models live only on Matthew's PC, and no Harvest data is in this
zip. It is the runner + checklist that makes the re-export easy and
verifiable on the PC. **Nothing here loads models / textures / materials
into BO7.** Kronos v1.42 cannot load new models; that still waits for a
supported loader (Kronos / Hina / official). This only re-converts the
offline model data that waits for that loader. No injector, loader,
patcher, BO7 launch, or anti-tamper anything.

## The fixes this run applies

| fix | source zip | how it is used |
|---|---|---|
| `--pow2 nearest` + `--mips` | `texture_pow2_mips.zip` | converter flags, probed via `--help`; skipped with a loud report note if the converter does not support them yet |
| LOD0 degenerate / duplicate tri drop | `lod0_dedup.zip` | at convert time (patched converter) + `lod0_dedup.py check` pre-check on the source OBJs |
| winding / normal agreement report | `winding_check.zip` | `winding_check.py obj` (source) and `bundle` (converted); report only, no auto-flip |
| `--deep` bundle verification | `model_bundle_deep_check.zip` | `model_bundle_deep_check.py check --json`, or `model_bundle_check.py check --deep` |
| LOD1–3 dedup | sibling work, **not landed yet** | probed by filename; reported MISSING until it lands — **re-run after it lands** |
| winding FIX (flip inverted surfaces) | sibling work, **not landed yet** | probed by filename; reported MISSING until it lands — **re-run after it lands** |

The helper never assumes a fix is present. It probes the tools dir for
every module and flag and writes the result into the report. A missing
sibling fix is a note, not a failure — but the re-exported bundles will
not have LOD1+ dedup or winding fixes until those land and this helper
is re-run.

## Exact PC steps, in order

Prerequisite (once, by main-pc Claude): the patches from
`lod0_dedup.zip`, `winding_check.zip`, `texture_pow2_mips.zip` and
`model_bundle_deep_check.zip` are merged into the dev repo tools
(see `INTEGRATION.md`). The helper still runs without them, but then it
reports the missing fixes loudly and the run FAILS on the `--deep`
check (degenerate LOD0 tris are genuinely still there) — which is the
honest result, not a helper bug.

```bat
:: 0. Unzip this folder anywhere on the PC (e.g. next to the dev repo).
::    Fill in the four settings at the top of harvest_reexport.bat,
::    or pass everything as arguments (arguments win).

:: 1. Probe: which fix modules are present, and is the bundle readable?
py -3.12 harvest_reexport.py check --bundle <Harvest visual bundle dir> --tools <dev repo>\tools_src\tools

:: 2. Full run: pre-check, convert to a NEW folder, verify, report.
::    The visual bundle dir is the folder with manifest.json + rooms\ + textures\
::    (what visual_bundle.py wrote for the Harvest project).
py -3.12 harvest_reexport.py run --bundle <Harvest visual bundle dir> --tools <dev repo>\tools_src\tools

::    Or double-click harvest_reexport.bat after filling in its settings.
::    To re-export only some rooms:  --rooms harvest_hall,harvest_barn
::    To re-verify an existing output without converting again:  --skip-convert --out <existing output dir>

:: 3. Read the report in the NEW output folder:
::      harvest_reexport_report.md   (human-readable)
::      harvest_reexport_report.json (machine-readable)
::      before_index.json            (copy of the ORIGINAL index.json, for the record)

:: 4. Open the re-exported models in the Model Viewer and confirm the
::    fixed LODs still look right (see "Still needs Matthew" below).
```

No argument ever needs a hard-coded path: `--bundle`, `--out` and
`--tools` are arguments, and the `.bat` settings are empty until filled
in on the PC. `--out` defaults to a timestamped
`bw_models_reexport_YYYYMMDD_HHMMSS` folder inside the bundle folder.

## What "good" looks like

The run prints `VERDICT: PASS` (or `PASS WITH DECISIONS` — see below)
and the report's checklist reads:

- Convert exit 0.
- `--deep` exit 0 per bundle (new output; the BEFORE baseline is
  recorded separately and is expected to fail on the old bundles).
- **LOD0 zero-area warning 0** — the converter's `lod0_dedup`
  degenerate count is 0 in the new `mesh.json` files, and the deep
  checker finds no degenerate LOD0 tris.
- **LOD1+ dropped counts reported** — per-model LOD tri counts are in
  the table for every LOD. Note the counts *move* a little after an
  LOD0 clean even though the simplifier is unchanged: it picks cell
  size by bisection against a target, so a changed input lands on a
  different discrete cell. Each LOD must still stay at or under its
  target and the chain must strictly decrease.
- **No inverted surfaces remaining.** A surface that is ≥90% flipped
  fails the run by name — fix the source OBJ (one flip cures a whole
  inverted surface) and re-run.
- **Mixed surfaces are listed for a human decision**, not auto-fixed:
  the run still passes (`PASS WITH DECISIONS`), and the report names
  each mixed surface. Open it in the Model Viewer, confirm which
  triangles look inside-out, hand-fix the source OBJ. Do not flip
  anything until the viewer confirms it.
- **Per-model before/after tri counts in the summary** — the report
  table shows LOD tris before (original `bw_models/index.json`) and
  after (new output), plus LOD0 in → out with dropped counts split
  into degenerate / duplicate / reversed-duplicate, and winding
  verdicts before → after.
- **Source SHA-256 UNCHANGED** — every file under the bundle is hashed
  before and after the run. If anything changed, the run FAILS and
  names the files.

## Safety

- The converter always writes to a **new** output folder (`--out`).
  The original bundle and its original `bw_models/` are left untouched
  until the new bundles verify; the helper never deletes anything.
- `--out` equal to the bundle itself or to the original `bw_models/`,
  or an already non-empty `--out`, is refused (exit 2) unless
  `--allow-existing-out` is passed.
- The helper is stdlib-only Python. The tools it shells out to
  (`model_convert.py` etc.) need numpy + Pillow, like the repo tools.

## Files

| file | what it is |
|---|---|
| `harvest_reexport.py` | the runner (stdlib only): `check` / `run` / `verify` |
| `harvest_reexport.bat` | Windows wrapper: fill in 4 settings, double-click |
| `README.md` | this file |
| `INTEGRATION.md` | how main-pc Claude wires it in (standalone is fine) |
| `tests/make_fake_harvest.py` | builds synthetic Harvest-like visual bundles (no game art) |
| `tests/test_harvest_reexport.py` | test suite (see below) |

## Tests (run here, on synthetic data only)

```sh
python3 tests/test_harvest_reexport.py
```

**69 checks, 0 failures — ALL TESTS PASSED.** The suite builds three
fake Harvest rooms (a hall with 4 known defect tris, a barn with 1
flipped tri, a clean silo control), assembles the real repo converter
+ the real fix modules from the zips, runs the helper end to end, and
checks the summary report it produces. It runs the helper twice and
compares source SHA-256 hashes to prove idempotence / no source
mutation. No real Harvest model was used: the real models are PC-only.

Two real findings came out of running the actual tools end to end
(they are findings about the tools, not about this helper):

1. **The `lod0_dedup` and `winding_check` converter patches conflict.**
   Both touch the same two spots in `model_convert.py`: the
   `convert_room()` return dict and the `convert()` per-room log line.
   Neither application order works cleanly (lod0-first breaks winding
   hunks #6/#7; winding-first breaks lod0 hunks #4/#5). Claude must
   hand-merge those two spots when merging: both keys in the return
   dict (`lod0_dedup` + `winding_disagree`) and both suffixes on one
   log line. The test suite does exactly that hand-merge (asserted,
   in `tests/test_harvest_reexport.py::_hand_merge_lod0_winding`) so
   the patched converter under test is the correctly merged one.
2. **DDS label vocabulary mismatch: converter vs deep checker.**
   `model_convert_fix.dds_format_of()` declares e.g.
   `uncompressed A8R8G8B8` (and `BC7_UNORM_SRGB (DX10 99)` for real
   BC7), while `model_bundle_deep_check.dds_info()` reads the same
   header as `uncompressed` / `BC7` and requires an exact string
   match — so `--deep` reports every DDS as "(label lies)" even when
   the file is exactly what was declared. A default-DDS re-export
   therefore FAILS `--deep` on labels alone (proven in the suite:
   run A2, 12/12 bad problems are label mismatches, geometry clean).
   The helper classifies this case explicitly in the report instead
   of burying it, and still exits 1 (it does not paper over a
   `--deep` failure). Workaround until the vocabulary is aligned
   (one-line fix either side — see `INTEGRATION.md`): run with
   `--no-dds` to verify geometry alone. The clean-path test (run A)
   uses `--no-dds` for exactly this reason.

## Still needs Matthew on his PC

1. **The real Harvest re-export itself** — run steps 1–3 above against
   the real Harvest visual bundle. Only his PC has the models.
2. **Model Viewer check** that the fixed LODs still look right: open
   the re-exported Barrel and a few rooms, confirm the LOD0 zero-area
   warning is gone, no new warnings appeared, and nothing that used to
   be solid now looks inside-out or missing (especially any surface
   the report lists as mixed, and any room that lost collision boxes).
3. **Re-run after the sibling fixes land** (LOD1–3 dedup, winding
   fix) — the helper will report them as present, and the second
   re-export is the one that carries all the fixes.
4. Owner call if the report lists mixed surfaces: hand-fix or leave
   them — the helper never flips winding on its own.
