# Mustafar starting room — move to a more open spot

## Today (grounded in the public repo, 2026-12-01)

The Mustafar start pack is `tools_src/data/maps/imp_mustafar_start.json`
— "Mustafar start room", cut from `imp_mustafar_m_lf` by
`tools/startroom/make_startroom.py`, 2026-11-30 05:33, host `zm_sat_mantis`
(Paradox Junction). It loads in BO7 (proven in game today). But the player
spawns hugging a wall:

| | room | pos | clear radius |
|---|---|---|---|
| **today** | r09 | (-944, -3504, 126) | **80** |
| **proposed** | r09 | (-576, -3520, 126) | **435.2** |

r09 bounds are x -1024..0, y -4096..-3072, floor_z 118. The spawn sits
80 units from the room's west edge; the nearest wall is 432 away. It is
edge-limited, not wall-limited.

The same ps1 is in **all six Mustafar files** — the mantis start pack, the
firefly / hornet / locust / ruby host variants, and the full 135-room
`imp_mustafar.json` — and **none of them carries `import.start_offset`**.
The generated gate GSC spawns the player at anchor + start_offset
(`@SPAWNX@` / `@SPAWNY@`, `map_import.py` L4888), so the in-game spawn
today is exactly the anchor.

## Why the existing helper didn't fix it

`map_import.py` already has `clear_start()` (L5126, 11-30: "the player
start sat next to a wall tile every time"). But it only guarantees **24+
clear** and picks the **nearest** such point to the anchor. At 80 clear the
anchor passes its bar, so it returns (0, 0) — it would not have moved this
spawn at all. This tool maximises openness instead of minimising distance
from the anchor.

## The proposal

Stay in r09 — the room the player already starts in — and move the spawn
to the most open point in the start area: **(-576, -3520, 126), clear
435.2, 5.4× today's 80**. The offset from the anchor is
`start_offset [368.0, -16.0]`.

- Same room, in all six files, no doors or pads in the start packs
  (0 doors, 0 pads), so nothing else has to be rewired.
- Mystery box stays 237 away, nearest perk 286, nearest zombie spawn 308.
- The new spot is limited almost equally by wall (435.2) and room edge
  (448) — it is the middle of the open floor, not against anything.

Two things move together, and one thing must **not** move:

- `player_spawns` ps1 → `[-576.0, -3520.0, 126.0]` (z = floor_z 118 + 8,
  the same +8 `map_import.py` L1410 uses). This is what Map Maker and the
  validators see.
- `import.start_offset` → `[368.0, -16.0]`. This is what the generated
  gate GSC actually spawns at. Moving ps1 alone would leave the game
  spawning at the anchor.
- `anchor_bo3` stays `[-944.0, -3504.0, 118.0]`. It is the map placement
  origin (`to_cell`: `a7 + x - a3`, `map_import.py` L5272). Moving it
  would shift the **whole map** on the host. `anchor_bo7` and `yaw` also
  stay.

## Ranked alternatives (start area, same measurement)

| rank | room | best point | clear | note |
|---|---|---|---|---|
| **1** | **r09** | (-576, -3520) | **435.2** | **proposed** — best in the start area, same room, in all six files |
| 2 | r08 | (-512, -4512) | 416.0 | r08 is NOT in the firefly / hornet / ruby packs — the start room would be missing there |
| 3 | r05 | (-1408, -3712) | 357.8 | smaller room (819,200 vs 1,048,576); in all six files |
| 4 | r04 | (-1568, -4672) | 256.0 | mantis + locust packs only |
| 5 | r10 | (-640, -2304) | 231.0 | cluttered (16.4% wall footprint); room centre clears only 32 — a trap; not in mantis / firefly / hornet packs |
| 6 | r06 | (-1312, -2848) | 224.0 | cluttered (31.2% wall footprint); not in mantis / firefly / hornet packs |

The top rank is clearly best (435.2 vs 416, same room, all files, no
rewiring), so the patch implements it. The owner can overrule it with
`apply --room r08 --pos -512,-4512` — the CLI takes any ranked spot.

Whole-map note: across all 135 rooms of `imp_mustafar.json`, r48
(-1568, -6656) clears 480 and r45 (-2528, -6656) clears 466 — more open
than r09. They are NOT start-pack rooms (level 1, far from the start
block, and level 1 was "assumed (no stairs found)" and moved at import).
Moving the start there would be a re-cut of the start pack around a
different part of the map, not a spawn move. Owner decision, not part of
this proposal.

## What the module does

`mustafar_start_move.py` (stdlib only, offline only):

- `report <project.json...>` — current in-game start (anchor +
  start_offset), the ranked open spots per room, and whether the proposed
  move validates.
- `propose <project.json>` — same as report (the proposal is the
  top-ranked spot in the start area).
- `apply <project.json> --out <copy.json> [--room r09] [--pos -576,-3520]`
  — writes a COPY with ps1 moved and `import.start_offset` set. Never
  overwrites the original; refuses a spot that fails validation.

`openness()` is min(distance to nearest wall footprint, distance to
nearest room edge), 32-unit grid scan (the project grid). Wall footprints
are the wall boxes — the same boxes the derived tile footprints are built
from, and the same predicate `map_maker_core._in_rects` /
`spawn_pad_placement` use. When `map_maker_core` is importable (on the PC,
with the repo tools on the path) the module uses the real derived tile
rects and reports `method=tiles`; otherwise it falls back to the wall
boxes and reports `method=wall-boxes`. All numbers in this proposal are
`wall-boxes` — the PC step is to re-run `report` with the real tools on
the path and confirm `method=tiles` and the same 435.2.

Validation follows the same rules as `map_maker_spawn_pad_placement`
section 6b: inside a named room, not inside a wall tile, clears every
wall by ≥ 24 (`clear_start`'s own bar). Zombie spawns, doors, pads, buys
and perks are checked for anything the move would break — the move only
relocates ps1, so anything already wrong is reported as a warning, not a
blocker.

## The `map_import.py` patch (must land with the move)

`mustafar_start_move.patch` (CRLF, `patch --binary -p1`, one hunk in
`clear_start()`, L5126): a hand-set `import.start_offset` that still
validates (in a room, 24+ clear of every tile, same bar `clear_start`
already uses) is kept instead of being recomputed. Today `build_pack`
L5168 overwrites `start_offset` with `list(clear_start(proj))` on every
build, so a rebuild would silently undo this move. With the patch, an
unset offset behaves exactly as before. `make_patch.py` regenerates the
patch from a fresh fetch of `map_import.py`.

## Pre-existing findings (not caused by this move)

- `imp_mustafar.json` zombie spawns zs35 and zs36 name room r17 but stand
  in r02. The validator surfaces them as warnings; the move does not
  touch them. Fix separately if wanted.
- Zombie spawns zs11 (r05) and zs19 (r09) sit 16 clear of a wall —
  auto-placed at import, pre-existing. The player move does not touch
  zombie spawns.

## Tests

13 tests, 0 failures (`python3 tests/test_mustafar_start_move.py`):
synthetic 2-room project (openness maths, ranking, validation refusals,
apply moving both ps1 and offset, anchor untouched, original never
mutated, file copy never overwrites, CLI) plus real-data tests on the
included fixtures (`tests/fixtures/imp_mustafar_start.json`,
`imp_mustafar_start_firefly.json` — copies of the public repo files):
current start clear 80, ranking r09 > r08 > r05 > r04, proposed spot
clear 435.2 in both fixtures, apply moving only ps1 + start_offset +
log line, and the `map_import.py` patch dry-running clean on the
`clear_start` anchor block. The patch was also verified dry-run + apply
+ `py_compile` on a pristine main copy of `map_import.py`.

## Still needs Matthew on his PC

1. Re-run `report` with the repo tools on the path; confirm
   `method=tiles` and the same 435.2.
2. Apply the move to the six files (INTEGRATION.md), rebuild the Mustafar
   packs, and do one in-game check: spawn in the new spot, zombies reach
   the player, doors work, box and perks reachable. Test mode is still
   on, so this can ride the overnight test.
3. If the owner prefers r08 or r05 instead, apply that spot with the CLI
   — same procedure, no new build needed.

## Boundary

Nothing here loads models, textures, or materials into BO7. It only moves
where the player spawns. The BO3 look still waits for a supported loader
(Kronos, Hina, or official tools). No repo files were edited, nothing
committed or pushed, no BO7 launched.
