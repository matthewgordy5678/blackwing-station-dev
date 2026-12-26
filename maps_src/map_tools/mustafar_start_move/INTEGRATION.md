# INTEGRATION.md — Mustafar starting room move

For main-pc Claude. Edit locks on every file touched; one step at a time.

## 0. What lands

| piece | file in this zip | goes where |
|---|---|---|
| the tool | `mustafar_start_move.py` | `tools_src/tools/mustafar_start_move.py` (new file, stdlib only, no registry entry needed — it is a CLI + library; add one only if the owner asks) |
| the patch | `mustafar_start_move.patch` | applied to `tools_src/tools/map_import.py` (`clear_start()`, one hunk) |
| the patch generator | `make_patch.py` | `tools_src/tools/make_mustafar_start_move_patch.py` (optional, for regenerating the patch after `map_import.py` moves) |
| the tests | `tests/test_mustafar_start_move.py` + `tests/fixtures/*.json` | `tools_src/tools/tests/` (or run from here) |
| the proposal | `mustafar_start_move_proposal.json` | reference; the numbers the apply step must produce |

No repo file is edited by this zip itself. Nothing here touches
`map_maker.pyw` / `map_maker_core.py` / `lookalike.py` / `prop_match.py`.

## 1. Apply the `map_import.py` patch FIRST

The move is undone by the next rebuild without it (`build_pack` L5168
overwrites `start_offset` with `clear_start()` every time).

```
py -3.12 tools\edit_lock.py acquire tools_src/tools/map_import.py --owner claude
cd <repo root>
patch --binary -p1 --dry-run < <path-to>\mustafar_start_move.patch
patch --binary -p1 < <path-to>\mustafar_start_move.patch
py -m py_compile tools_src\tools\map_import.py
py -3.12 tools\edit_lock.py release tools_src/tools/map_import.py --owner claude
```

Verified here: dry-run + apply + `py_compile` clean on a pristine main
copy. If the hunk fails (file moved), regenerate it instead of hand-editing:
`py -3.12 make_patch.py tools_src\tools\map_import.py` — it anchors on the
`def ok()` block inside `clear_start()` and fails loudly if the anchor
is gone.

Behaviour check after patching (no Mustafar data needed): a project with
`import.start_offset` set to a validating offset keeps it through
`build_pack`; a project without one behaves exactly as before
(`clear_start` returns (0, 0) when the anchor is already 24+ clear).

## 2. Confirm the numbers on the PC (real tile check)

```
cd tools_src\tools
py -3.12 mustafar_start_move.py report ..\data\maps\imp_mustafar_start.json ..\data\maps\imp_mustafar_start_zm_sat_firefly.json ..\data\maps\imp_mustafar_start_zm_sat_hornet.json ..\data\maps\imp_mustafar_start_zm_sat_locust.json ..\data\maps\imp_mustafar_start_zm_sat_ruby.json ..\data\maps\imp_mustafar.json
```

Expect: every file reports `in-game start now r09 (-944, -3504) clear 80`,
top-ranked spot `r09 (-576, -3520) clear 435.2`, `proposed move
validation: OK`, and — with the repo tools on the path — `method=tiles`
instead of the `wall-boxes` this proposal was measured with. If the tile
method disagrees with 435.2 by more than a few units, stop and report the
tile numbers; do not apply the move on wall-box numbers alone.

## 3. Apply the move to the six files (copies first)

One file at a time, edit lock per file. The CLI writes a COPY and never
overwrites the original:

```
py -3.12 tools\edit_lock.py acquire tools_src/data/maps/imp_mustafar_start.json --owner claude
py -3.12 mustafar_start_move.py apply ..\data\maps\imp_mustafar_start.json --out ..\data\maps\imp_mustafar_start_moved.json
py -3.12 mustafar_start_move.py report ..\data\maps\imp_mustafar_start_moved.json
```

Expect the report on the moved copy to say `in-game start now r09
(-576, -3520) clear 435.2`. Then diff the copy against the original and
confirm the ONLY differences are: `player_spawns[0].pos`,
`import.start_offset` = `[368.0, -16.0]`, and one added `log` line.
`anchor_bo3`, `anchor_bo7`, `yaw`, `rooms`, `walls`, `doors`,
`zombie_spawns`, `buys`, `perks` must be byte-identical. Only then replace
the original with the copy and release the lock. Repeat for:

- `imp_mustafar_start_zm_sat_firefly.json`
- `imp_mustafar_start_zm_sat_hornet.json`
- `imp_mustafar_start_zm_sat_locust.json`
- `imp_mustafar_start_zm_sat_ruby.json`
- `imp_mustafar.json` (full map — expect two `warn` rows about zs35/zs36
  naming r17 but standing in r02; pre-existing, not a blocker)

If the owner picks a different ranked spot instead (e.g. r08), use
`apply ... --room r08 --pos -512,-4512` and check the report the same way.
Do NOT apply r48/r45 from the whole-map ranking — those are not
start-pack rooms; moving there is a re-cut, not this proposal.

## 4. Run the tests

```
py -3.12 tests\test_mustafar_start_move.py
```

Expect 13 tests, OK, 0 skipped when the fixtures are present. (Here:
13 tests, OK.)

## 5. Rebuild + in-game check (Matthew, one at a time)

Rebuild the Mustafar packs (`map_import.py build` on the moved projects —
the patched `clear_start` now keeps the offset through the rebuild).
Then in game, test mode still on: spawn in the new spot, confirm open
floor around the player, zombies reach the player, doors work, mystery
box and perks reachable. This can ride the overnight test with the other
tool upgrades.

## Overlaps / ordering

- None with the other open batches (LOD dedup, 2D, Easter Egg): this
  touches `map_import.py:clear_start` only, and six project-data files.
  The `map_build_cache` / `map_build_preflight` patches touch different
  functions in `map_import.py`; merge one, re-fetch, re-run the patch
  generator before the other, as usual.
- If `map_import.py` moves before this lands, regenerate the patch with
  `make_patch.py` (step 1) instead of hand-editing the hunk.
