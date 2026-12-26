# Harvest Castle Survival — menu-row finder

Finds where Harvest Castle Survival's menu row is defined for Blackwing Station,
so one screenshot from Matthew can confirm which row it is and the overnight
test covers all 11 maps.

**Built:** 2026-12-01 · **PC-RUN — nothing here edits the repo, Kronos, or BO7.**
Follow the team rules in `NEW_AI_START_HERE.md`: offline only, no anti-tamper
bypass, no BO7 launch, no publishing game assets. Claude merges with edit locks;
send changes as zips to the Drive Blackwing folder.

## Verdict (one line)

**The row NUMBER is not in the public repo** — no file lists the Survival menu
rows. What the repo does pin down: pack `imp_harvest_castle`, title
"Harvest Feast Castle (Survival)", path **Survival > Solo > Kowakujo
(Tenshu / Castle)** (`tools_src/tools/map_pick.py:40`). One screenshot of
Zombies > Survival > Solo from Matthew gives the number; that number goes into
`survival_rows` in `tools_src/data/autotest/overnight_all_maps.json`, and the
overnight tester stops skipping the pack.

## Contents

- `HARVEST_CASTLE_MENU_ROW.md` — the finder doc: grounded facts with file+line,
  the exact copy-paste screenshot ask for Matthew, the 11-map list (9 grounded,
  Kino + Origins marked unverified — not in the public repo), why the row number
  can shift with installed Survival tile mods, how the runner uses the number,
  and the PC steps after the screenshot.
- `tests/test_menu_row_finder.py` — 31 checks against `evidence/`.
  Run: `python3 tests/test_menu_row_finder.py` → **31 PASS, 0 FAIL, 0 SKIP**
  (run 2026-12-01).
- `evidence/` — the exact public-repo files cited, fetched read-only from raw
  GitHub 2026-12-01 (main, HEAD `4f62359`): `map_pick.py`,
  `overnight_all_maps.json`, `overnight_tester.py`, `bo7_test_runner.py`,
  `map_import.py`, `blackwing_menu_post.lua`, `zm_harvest_feast_post.lua`,
  `zm_mustafar_survival_post.lua`, `imp_harvest_lf.json`, `imp_harvest.json`,
  `host_deadzones.json`, `bo7_menu_names.json`, `paths.txt`,
  `repo_tree_main.json` (2,547-entry tree).
- `INTEGRATION.md` — how Claude merges this (it is a doc + finder, no code
  patch: add one `survival_rows` line after Matthew's screenshot).

## Key facts (grounded)

- F7 "Our Maps" lists only 3 maps (Blackwing Station: Outbreak, Battlefront:
  Mustafar, Harvest Feast (1621)) — Harvest Castle is **not** an F7 row; it is
  picked pre-match from Zombies > Survival > Solo.
- `survival_rows` today has only `"zm_sat_firefly/farm": 3` (Vandorn Farm).
  The castle entry is missing, so `overnight_tester.py:149-151` SKIPs
  `imp_harvest_castle` today.
- The runner clicks Survival rows by number only:
  `row_y = 167 + 52.5 * (row - 1)` (`bo7_test_runner.py:160`).
- Caveat: the `survival_rows` key `"<bo7map>/<arena>"` needs the arena name
  from the pack's project (`import.arena.name`). The public repo never defines
  the castle arena (`host_arenas.json` is PC-only), so `"zm_sat_hornet/castle"`
  is **proposed, not verified** — confirm on the PC first.

## Still needs Matthew on his PC

1. Screenshot Zombies > Survival > Solo (full list, overnight mods installed)
   and reply with the castle row's number (1-based from top), exact label, and
   neighbouring rows.
2. Claude then adds `"zm_sat_hornet/castle": N` to `survival_rows` (edit lock),
   dry-runs the overnight plan to confirm no SKIP, and reads Kino/Origins rows
   off the installed bundle.
