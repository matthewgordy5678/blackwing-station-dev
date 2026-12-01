# Bot Brain validation — hardened checks + registry JSON fixes

Offline, stdlib-only upgrade for the Blackwing Bot Brain (`tools/bot_brain_core.py`,
`tools/bot_brain_maker.pyw`). It makes bad `data/bots/brain.json` data fail
**loudly and by name** instead of crashing with a raw traceback or passing
silently — and it fixes three registry JSONs that are not valid JSON at all.

## What was wrong (all verified live against the public dev repo, `main`)

1. `load()` on a corrupt `brain.json` raised a raw `json.JSONDecodeError`
   traceback; `normalize()` on `{"profiles": "nope"}` raised a raw
   `AttributeError`, and it assumed `d["assign"]` / `d["chat"]` are dicts.
2. `problems()` returned **zero** problems on plainly wrong data: era key
   `"NOT_AN_ERA"`, a role list of length 1, a profile mix of `-3`
   (`store_values` silently clamps it with `max(0, ...)`), a duplicate perk
   in one profile's perk order, `personality_order` containing
   `"not_a_personality"`, a wall gun with `from=0` and `cost=-5`. And when
   `characters.json` was unreadable, `heroes()` returned `[]` and
   `problems()` silently skipped **all** hero-assignment checks.
3. `write_vo_table()` opened the brain GSC unguarded — a missing GSC raised
   a raw `FileNotFoundError` inside `write_to_mod()` before any check ran.
   `set_move_file()` raised a raw `FileNotFoundError` when the experimental
   move source was absent.
4. The Maker's `save()` wrote `brain.json` with **no validation** — invalid
   data could be saved and only failed later at "Write to mod".
5. Registry JSONs `bot_brain_maker.json`, `map_pick.json`,
   `map_test_tools.json` are **invalid JSON** (single-backslash Windows
   paths, e.g. `"tools\bot_brain_maker.pyw"` — invalid `\b` escape).

## What this delivers

| File | What it is |
|---|---|
| `bot_brain_validate.py` | Standalone stdlib-only module. `BotBrainError`, `load_checked()`, `validate_structure()`, `extra_problems()`, `check_file()`, `load_heroes()`, `write_vo_table_checked()`, `set_move_file_checked()`, plus a `check` / `registry` CLI. Does **not** import `bot_brain_core` — it runs anywhere. |
| `patches/bot_brain_core.patch` | Same checks + named errors merged into `core.problems()`, `load()`, `normalize()`, `write_vo_table()`, `set_move_file()`, and the CLI. **For Claude to merge — do not apply automatically.** |
| `patches/bot_brain_maker.patch` | Maker `save()` runs `problems()` first and refuses to write on error-level problems (named in the log); warns are shown but still save. Valid-data Save behaviour is unchanged. |
| `patches/registry_*.patch` + `registry/*.json` | Fixed registry JSONs (double backslashes). Drop-in replacements; verified byte-identical to the pristine files apart from the backslashes, and the parsed values are unchanged. |
| `tests/test_bot_brain_validate.py` | 41 stdlib `unittest` tests (synthetic files only). |
| `tests/pristine/*.json` | Pristine (broken) registry copies, shipped so the byte-compare test is self-contained. |

## The era-key decision (verified, not guessed)

Era keys must be the **number `"0"`..`"8"`** — a name key is now an error.
Evidence: the Maker's `bulk_era` dialog writes numeric keys `str(0..8)`;
`store_values()` passes the key through verbatim as `as_era_<key>`; and the
GSC reads `bwbb_i("as_era_" + <hero era NUMBER from hero_era>, fallback)`
(`mods/blackwing_menu/gsc_src/zm_blackwing_botbrain.gsc`,
`bwbb_pick_profile()`). A key such as `"CALL OF DUTY"` would be written as
`as_era_CALL OF DUTY`, which the GSC never looks up — silently ignored,
falling back to the `"all"` profile. The error message lists the mapping
(`0=CALL OF DUTY … 8=LEGO`) so the fix is obvious.

## Use

```console
py -3 bot_brain_validate.py check data\bots\brain.json [--heroes data\characters\characters.json]
py -3 bot_brain_validate.py registry tools\registry\bot_brain_maker.json tools\registry\map_pick.json tools\registry\map_test_tools.json
py -3 -m unittest discover -s tests -v
```

`check` exits 1 on any error-level problem and prints each as
`ERROR <message>` / `warn <message>` — never a traceback. The hero
"characters.json unreadable" warning appears only when heroes are actually
assigned (nothing assigned → nothing was skipped → no noise).

Valid-but-incomplete data is **not** an error: missing keys are still filled
in by `core.normalize()` exactly as before. `problems(defaults())` still
returns 0 problems after the core patch.

## What this does NOT do

- Nothing here makes BO7 load new bot models, new bodies, or new skins.
  Bots use existing BO7 bodies/skins; this only validates the data that
  drives them. No BO7 launch, no anti-tamper bypass, no injection, no game
  assets published — offline only.
- No files in the dev repo were edited. Everything is a standalone module +
  patches for main-pc Claude to merge (see `INTEGRATION.md`).

## Tests

- Module tests: **41 tests, ALL TESTS PASSED** (`py -3 -m unittest discover -s tests`).
- Patched-core verification (run during the build against the patched
  `bot_brain_core.py` with a stub `bw_backup`, real gap-case data):
  **32 checks, ALL PASSED** — `problems(defaults())` is 0 problems, all 7
  gap errors are flagged, corrupt JSON / missing GSC / missing move source
  all raise the named `BotBrainError`, CLI `check` on a corrupt file exits 1
  with a named `ERROR` and no traceback.
- Patch verification: every patch dry-runs clean, applies clean, the
  applied result is byte-identical to the generated patched file, and the
  patched files pass `py_compile`.
