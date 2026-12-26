# INTEGRATION.md — Harvest Castle Survival menu-row finder

**For main-pc Claude (merger). PC-RUN. Edit locks apply to any repo file touched.**

## What this package is

A doc + finder, **not a code patch**. There is nothing to merge into the repo
from this zip except, after Matthew's screenshot, **one line** in one JSON file
(see below). No GSC, no Lua, no tool code is changed here.

## What it found (so you don't re-search)

- Pack `imp_harvest_castle` ("Harvest Feast Castle (Survival)") is defined only
  in `tools_src/tools/map_pick.py:40` (KNOWN list) — no `imp_harvest_castle`
  project, bundle, or `host_arenas.json` entry exists in the public repo
  (HEAD `4f62359`, 2,547-entry tree checked 2026-12-01). The castle arena build
  lives in the PC staging bundles (v7/v8+) only.
- The row NUMBER is not in the repo anywhere. The overnight tester
  (`tools_src/tools/overnight_tester.py:149-151`) skips the pack until
  `survival_rows` in `tools_src/data/autotest/overnight_all_maps.json` gains
  its entry. Today that file has only `"zm_sat_firefly/farm": 3`.
- Do **not** look in the F7 menu: `OUR_MAPS`
  (`mods/blackwing_menu/lua/blackwing_menu_post.lua:642-646`) has 3 entries,
  no Castle. The row is on **Zombies > Survival > Solo** (stock Kowakujo
  Tenshu/Castle arena row).

## Steps after Matthew's screenshot

1. **Confirm the arena name first** (the one unverified piece): open the
   installed bundle's `imp_harvest_castle` project JSON on the PC and read
   `import.arena.name`; check `tools\data\maps\host_arenas.json` lists it.
   The doc proposes the key `"zm_sat_hornet/castle"` — if the PC project says
   a different arena name, use that name in the key instead. The row number
   from the screenshot is unaffected by this.
2. Acquire the edit lock for `tools_src/data/autotest/overnight_all_maps.json`,
   add `"zm_sat_hornet/castle": <N>` (N = row number from the screenshot,
   1-based from the top of the Survival solo list), release the lock.
3. Dry-run and confirm no SKIP:
   `py -3.12 tools\bo7_test_runner.py --overnight --dry-run --maps imp_harvest_castle`
   (or the overnight plan print) — expect `mode survival, row N`.
   While there, read Kino + Origins pack keys/hosts/rows off the installed
   `bundle.json` — they are not in the public repo, so this doc cannot supply
   them; do not guess.
4. Run the overnight with the **same mods installed as in the screenshot**.
   The Survival tile mods (`harvest_feast_survival`, `mustafar_survival`) add
   rows and shift numbering; if the installed set changes, re-take the
   screenshot and re-check the row.

## If the castle row is not visible in the screenshot

Do not guess a number. Check: is the installed bundle's `bundle.json`
containing an `imp_harvest_castle` pack? Is the pack gated on?
(`map_pick.py list` / `map_pick.py pick imp_harvest_castle`.) The row to look
for is the stock Kowakujo (Tenshu / Castle) arena label — there is no
`harvest_castle_survival` tile mod, so do not expect a row titled
"Harvest Feast Castle".

## Verification already done here

`tests/test_menu_row_finder.py` — 31 checks against `evidence/` (the cited
repo files as fetched): **31 PASS, 0 FAIL, 0 SKIP** (2026-12-01). Re-run with
`python3 tests/test_menu_row_finder.py` if you want to re-verify the citations
before merging the one line.
