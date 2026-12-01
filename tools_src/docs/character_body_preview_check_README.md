# character_body_preview_check — upgrade 1 of 3 (Character Maker)

A 3D body preview **readiness checker** + `hero_body_models.json`
**registry generator** for Blackwing Character Maker. Companion to
upgrade #3 (`character_look_confidence.py`, already in the repo), which
added a 3D body preview per hero — but every hero reports "no body
source" until a BO3 character body has been converted, and a converted
folder can still be unusable for the preview. This tool answers, per
hero, whether the preview will actually work, and builds the registry
that points heroes at their converted bodies.

It does **not** make BO7 load any BO3 character in-game. Kronos v1.42
cannot load new models, materials, zones or world textures; that waits
for a supported loader (Kronos / Hina / official). This only checks and
prepares the **offline** preview. It never publishes game assets, never
touches BO7, never injects anything.

## Files

| file | what it is |
|---|---|
| `character_body_preview_check.py` | the tool (stdlib only, ~1100 lines) |
| `model_bundle_check.py` | bundled copy of the repo's `tools_src/tools/model_bundle_check.py`, byte-identical to repo `main` as fetched 2026-12-01 (sha256 `4b2eb9e5c0561b78d5b70dc5b948e7557f7a431dcf4eaf0a270ce82cbe14d21d`). The checker reuses it when it can be imported; see "Reuse" below. |
| `preview_contract.md` | exactly what a converted BO3 body bundle must contain for the preview to work (file list, formats, naming) |
| `hero_body_models.example.json` | registry format example (same shape the generator writes) |
| `tests/make_test_bundles.py` | synthetic bw_model bundle builder for the tests (adapted from the Model Viewer's `tests/make_test_bundle.py`) |
| `tests/test_character_body_preview_check.py` | the test suite |
| `INTEGRATION.md` | merge instructions for main-pc Claude |

No repo tool is edited by this upgrade and no patch is needed — it is a
standalone module. See `INTEGRATION.md`.

## Usage

```bat
:: Check every hero (exit 0 = no BROKEN hero, 1 = at least one BROKEN, 2 = input error)
py -3.12 character_body_preview_check.py check data\characters\characters.json ^
    --bw-models <bw_models dir> ^
    [--hero-bodies data\hero_bodies.json] ^
    [--bo3-chars <BO3 sheets\player_characters.json>] ^
    [--registry hero_body_models.json] [--out report.md] [--json] [--verbose]

:: One hero only
py -3.12 character_body_preview_check.py check data\characters\characters.json ^
    --bw-models <bw_models dir> --idx 10

:: Generate the registry from a bw_models dir (exit 0 = written, 2 = input error)
py -3.12 character_body_preview_check.py gen-registry ^
    --bw-models <bw_models dir> --characters data\characters\characters.json ^
    [--registry existing.json] [--out hero_body_models.json] [--force] [--include-broken]
```

`--bo3-chars` is the BO3 sheet `player_characters.json` (the only source
of `bo3_body` — `character_maker_core.bo3_info` reads it the same way).
It is BO3 data on the owner's PC, not in the public repo; without it
every hero's `bo3_body` is empty and matching falls back to `bo3_id` +
hero name, exactly like the resolver does with `characters.json` alone.

## Verdicts (per hero)

| verdict | meaning |
|---|---|
| READY | the preview can render this body |
| NO BODY SOURCE | no converted BO3 body found — the normal state until a body is converted; nothing is faked |
| BROKEN | a source was found but it cannot preview; the exact missing file / mismatch is named |

A bw_model folder is READY when `mesh.json` parses (format `bw_model`
v1, non-empty name, ≥1 LOD), `material.json` parses (format
`bw_material` v1, ≥1 material), every texture file it references exists
on disk, and LOD0's `lod0.bin` decodes through its view table to exactly
the triangle count `mesh.json` declares (48 bytes/vertex: position
f32x3 + normal f32x3 + tangent f32x4 + uv0 f32x2, plus the index block),
with all indices in range and finite positions/UVs. `collision.json`
parses **if present** — it is optional for the preview. LODs 1–3 missing
or undecodable are warnings, named (`missing LODs: 1, 2`); the preview
still works at LOD0. A referenced-but-missing texture is BROKEN; a
material with no colour slot at all only warns. An `.obj` source
(registry only) is READY when it parses with ≥1 face — single LOD, no
materials, which the report says plainly. Full rules:
`preview_contract.md`.

## Resolution (exactly the resolver's)

The real `character_look_confidence.resolve_body_source` is used
whenever it can be imported — pass `--look-confidence <path>` or drop
this file next to it (e.g. `tools_src/tools/`). Otherwise the module
uses its own faithful re-implementation of the same order (registry
`by_idx` → `by_bo3_id` → `by_bo3_body`, then a scan for a folder whose
`mesh.json` name/room matches the BO3 body name or `bo3_id`, or whose
folder name contains the `bo3_id`). The report says which resolver ran.
The tests prove the local one returns the same (status, path, model,
kind) as the real one for **every hero of the real roster** on three
layouts (738 heroes × 3).

One resolver quirk is preserved, not fixed: a registry entry that
exists but is not a model folder returns `not_a_model_folder`
immediately and **shadows** any good scan match. A registry entry
pointing at nothing is skipped silently and the scan match wins.

## Registry generator

Scans the bw_models dir, matches each folder to heroes with the same
rules as the resolver, validates each match, and writes
`hero_body_models.json` (`by_idx`, `by_bo3_id`, `by_bo3_body`) for the
matches found. It never guesses:

* one folder matching two heroes → reported as ambiguous, nothing written
* two folders matching one hero → reported as ambiguous, nothing written
* a matched folder that fails validation → reported as broken, not written
  (unless `--include-broken`)
* `--registry existing.json` merges over an existing registry: existing
  entries are kept; a conflict (same key, different folder) is reported
  and kept unless `--force`

`by_bo3_body` is empty for the real roster, because `characters.json`
ships `bo3_body` as null for every hero — that section only fills in
once `--bo3-chars` supplies the BO3 sheet.

## Reuse (not reinvention)

* `model_bundle_check.py` (bundled copy): its serialized-UV audit runs
  for every LOD when `index.json` has no row for the folder, and its
  `check_model()` runs as the extra deep check when `index.json` lists
  the folder. Its "bad" lines become problems, except the
  collision-missing line — downgraded to a warning, because collision
  is optional for the preview (see `preview_contract.md`) — and its
  trailing "N problem(s)" summary line, which is dropped to avoid
  double-counting. When it cannot be imported, the inline checks still
  run and the report says so.
* `character_look_confidence.py`: imported when available (see above);
  otherwise the local re-implementation, proven identical by the parity
  tests.

## Tests

`python3 tests/test_character_body_preview_check.py`

Real-data tests need the repo files:
`BW_TEST_ROSTER_DIR=<dir with characters.json + hero_bodies.json>`
`BW_TEST_LOOK_CONFIDENCE=<path to character_look_confidence.py>`.
Without them, the real-data tests SKIP and the synthetic tests still run.

Results, 2026-12-01 (real roster fetched read-only from the public dev
repo `main`: `tools_src/data/characters/characters.json`,
739 rows incl. idx 0 RANDOM; `tools_src/data/hero_bodies.json`,
738 entries):

* **100 PASS, 0 FAIL, 0 SKIP** with real data + the real resolver.
* **74 PASS, 0 FAIL, 3 SKIP** without real data (synthetic only; the 3
  skips are the real-roster and resolver-parity tests).

What the real-data runs proved:

* Full roster vs an empty bw_models dir: **0 READY, 738 NO BODY
  SOURCE, 0 BROKEN** — the expected state today.
* Full roster vs synthetic bundles (one valid body for Anakin idx 10
  and one LOD0-only body for hero idx 1, one missing-texture, one
  lying tri count): **2 READY (idx 1, 10), 734 NO BODY SOURCE,
  2 BROKEN (idx 2, 3)** — and no other hero accidentally matched the
  decoy folders.
* Resolver parity: local vs real resolver identical for all 738 heroes
  on three layouts (synthetic bundles, empty dir, bundles + registry).
* Generator on the real roster: matched idx 1 → `dempsey` and idx 10 →
  `model_anakin`; broken matches (idx 2, 3) reported and not written;
  no ambiguous matches; `by_bo3_body` empty (no `bo3_body` in the
  roster).
* Synthetic bundles cover: valid, LOD0-only (READY, LODs 1–3 named),
  no `collision.json` (READY), missing texture (BROKEN, exact path),
  lying tri count 999 (BROKEN, decoded vs declared), folder with no
  `mesh.json` (BROKEN, `not_a_model_folder`), no `index.json` at all
  (READY via inline checks), `.obj` source (READY, single LOD), and
  registry shadowing / stale-entry behaviour.

All test bundles are synthetic, built to the real `model_convert.py`
format — no real BO3 body exists in this folder or in the repo.
