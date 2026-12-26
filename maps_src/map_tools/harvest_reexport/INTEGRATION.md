# INTEGRATION — harvest_reexport (for main-pc Claude)

Do NOT apply automatically. This is a standalone PC helper, not a patch
to any repo file. Follow the user's rule: changes arrive as a zip in the
Drive Blackwing folder; Claude merges with edit locks. Nothing in this
zip edits a repo file, so there is nothing to merge into the tools —
only files to copy in, and prerequisites to check.

## 0. What this is, and what it is not

* A standalone runner + checklist for re-exporting the real Harvest
  models on Matthew's PC. It shells out to the real repo tools; it does
  not re-implement the converter, the dedup, the winding check, or the
  deep checker (it does re-implement their *counting rules* in stdlib
  Python for the read-only source-OBJ pre-check, so the pre-check works
  even when a fix module is missing).
* It does NOT load anything into BO7, and it does NOT fix winding
  (report only). A mixed surface needs a human + the Model Viewer.
* It does NOT depend on the sibling LOD1–3 dedup or winding-fix work:
  it probes for them and reports MISSING until they land. Re-run the
  helper after they land.

## 1. Prerequisites (merge these first, with edit locks)

The helper is useful without them (it reports what is missing), but a
run only passes with them merged — the `--deep` check will otherwise
fail on the degenerate LOD0 tris that are genuinely still there:

| zip | what to merge |
|---|---|
| `lod0_dedup.zip` | `lod0_dedup.py` + `patches/model_convert.lod0_dedup.patch` |
| `winding_check.zip` | `winding_check.py` + both patches |
| `texture_pow2_mips.zip` | `texture_pow2_mips.py` + `patches/model_convert.pow2_mips.patch` |
| `model_bundle_deep_check.zip` | `model_bundle_deep_check.py` + both patches |

Merge order between them does not matter for this helper (each patch
touches different converter regions; the 3D follow-up notes say merge
#5 → scalars → normal-fidelity → pow2/mips → map_d for the converter
patches that overlap — check `texture_pow2_mips/INTEGRATION.md` if a
hunk conflicts, and re-fetch `model_convert.py` before applying the
second patch). Use `patch --binary -p1` (the converter is CRLF) and the
edit-lock flow (`py -3.12 tools\edit_lock.py acquire … --owner claude`).

Verify on the PC after merging:

```bat
py -3.12 tools\tests\test_lod0_dedup.py
py -3.12 tools\tests\test_winding_check.py
py -3.12 tools\tests\test_texture_pow2_mips.py
py -3.12 tools\tests\test_model_bundle_deep_check.py
```

## 2. Copy in (no repo file is edited)

```bat
:: Anywhere convenient on the PC, e.g. next to the dev repo checkout:
::   <some folder>\harvest_reexport\harvest_reexport.py
::   <some folder>\harvest_reexport\harvest_reexport.bat
::   <some folder>\harvest_reexport\README.md
::   <some folder>\harvest_reexport\INTEGRATION.md   (this file)
```

The helper takes the tools dir as `--tools` (or the `BW_TOOLS_DIR`
environment variable), so it does NOT need to live inside the repo.
Copying it under `tools_src\tools\` also works and is fine — it has no
imports from the repo and no name that collides with an existing tool.

Optional, if the team wants it in the Studio registry: add a registry
entry pointing at `harvest_reexport.py` with kind `script` (like the
other checkers). That is a nice-to-have, not required — the `.bat` is
the intended entry point, and a registry entry must NOT hard-code a
bundle path or a username path.

## 3. Test on the PC

```bat
:: a. Probe only (no writes, no conversion):
py -3.12 harvest_reexport.py check --bundle <Harvest visual bundle dir> --tools <dev repo>\tools_src\tools
::    Expect: converter PRESENT, lod0_dedup / winding_check /
::    texture_pow2_mips / pow2_flag / mips_flag / deep_check present,
::    lod123_dedup + winding_fix MISSING (until the sibling work lands).

:: b. Full run (see README.md for the exact steps):
py -3.12 harvest_reexport.py run --bundle <Harvest visual bundle dir> --tools <dev repo>\tools_src\tools
::    Expect: VERDICT: PASS (or PASS WITH DECISIONS if a mixed surface
::    is listed), report in the new output folder, source SHA-256 UNCHANGED.

:: c. Re-run after the sibling fixes land: step (a) should then show
::    lod123_dedup + winding_fix present, and step (b) is the re-export
::    that carries all the fixes.
```

The helper's own test suite (`tests/test_harvest_reexport.py`) runs on
synthetic bundles only and does not need the PC; it was run on Linux
before this zip was made (see README.md). Do not run it against the
real Harvest bundle — it builds its own fake bundles in a temp dir.

## 4. Known issues to fix while merging (found by running the real tools)

* **`lod0_dedup` + `winding_check` converter patches conflict.**
  Both touch the `convert_room()` return dict and the `convert()`
  per-room log line; neither order applies cleanly. Hand-merge those
  two spots: return dict gains BOTH `"lod0_dedup": _lod0_dedup` and
  `"winding_disagree": …`; the log line gains BOTH suffixes
  (`LOD0 dropped …` and `WINDING disagrees …`, format `%s%s%s`).
  The test suite's `_hand_merge_lod0_winding` shows the exact
  combined text. This contradicts the winding README's "merge order
  does not matter" — it does not, for these two hunks.
* **DDS label vocabulary mismatch (converter vs deep checker).**
  `model_convert_fix.dds_format_of()` returns verbose strings
  (`uncompressed A8R8G8B8`, `BC7_UNORM_SRGB (DX10 99)`); the deep
  checker requires the declared string to equal its own coarse parse
  (`uncompressed`, `BC7`). Until one side is aligned, a default-DDS
  re-export FAILS `--deep` on labels alone (geometry clean). Fix in
  one place, either: (a) deep checker normalises the declared string
  (`uncompressed…` → `uncompressed`, `BC7* (DX10 N)` → `BC7`) before
  comparing; or (b) `dds_format_of()` returns the coarse strings.
  Workaround for the Harvest run meanwhile: `--no-dds` (geometry
  verification only; DDS/BC7 encoding is a separate texconv step).
  The helper classifies label-only `--deep` failures explicitly in
  its report so they are never mistaken for geometry problems.

## 5. Conflicts to watch

* None with the repo: no repo file is touched, no patch is applied by
  this zip, no new globals, no BO7 touch.
* The helper shells out to `model_convert.py convert --out <new dir>`.
  If a future converter change renames `--out`, `--pow2` or `--mips`,
  the flag probe (`--help` text) will report the flag MISSING and the
  run will fail loudly with that reason instead of converting silently
  with the old behaviour — that is by design.
* The per-model "before" baseline comes from the bundle's existing
  `bw_models/index.json`. If the bundle has never been converted, there
  is no before table (first export) — the run still passes on the
  after-checks alone.
* `verify` mode (`harvest_reexport.py verify --bw-models <dir>`) only
  reads; it writes its report to the current directory (or `--report`),
  never into the bundle being verified.
