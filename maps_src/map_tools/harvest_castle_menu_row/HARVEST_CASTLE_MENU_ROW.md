# Harvest Castle Survival — menu-row finder + screenshot ask

**Date:** 2026-12-01 · **Repo checked:** `matthewgordy5678/blackwing-station-dev`,
main branch, HEAD `4f62359` ("Tools update 12-01 (4)", fetched 2026-12-01 ~15:35 EST,
read-only via raw GitHub; commits `c2f86e7` + `700d62e` both included).
**Status: PC-RUN — nothing here touches the repo, Kronos, or BO7.**

## Verdict first

**The row NUMBER for Harvest Castle Survival is NOT in the public repo. No file
in the repo lists the Survival menu rows, so it cannot be looked up offline —
one screenshot from Matthew is the only way to get it.**

What the repo *does* pin down, exactly:

| Fact | Grounded in |
|---|---|
| Pack key `imp_harvest_castle`, title **"Harvest Feast Castle (Survival)"** | `tools_src/tools/map_pick.py:40` |
| Select Match path: **Survival > Solo > Kowakujo (Tenshu / Castle)** | `tools_src/tools/map_pick.py:40` |
| Host map is **Kowakujo = `zm_sat_hornet`** | `tools_src/tools/map_import.py:1490-1491` (`HOST_TITLES`), `tools_src/data/maps/imp_harvest_lf.json` (`bo7map: zm_sat_hornet`) |
| It is a **Survival / arena pack** — played pre-match from the Survival list, **not** from the F7 menu | `tools_src/tools/map_pick.py:40` (path starts "Survival >"); F7 `OUR_MAPS` has only 3 entries, no Castle — `mods/blackwing_menu/lua/blackwing_menu_post.lua:642-646` |
| The overnight tester **SKIPs any arena pack with no row** in `survival_rows` | `tools_src/tools/overnight_tester.py:149-151` |
| `survival_rows` today has **only** `"zm_sat_firefly/farm": 3` (Vandorn Farm) — **no castle entry** | `tools_src/data/autotest/overnight_all_maps.json:17-20` |
| The runner clicks Survival rows **by number**: `row_y = 167 + 52.5 * (row - 1)` | `tools_src/tools/bo7_test_runner.py:160` (list top 270, `:63`) |

So the overnight test currently **cannot cover Harvest Castle Survival** — it would
be skipped with `"Survival arena zm_sat_hornet/castle has no row in survival_rows"`.
One number from Matthew's screenshot fixes that.

> **Caveat on the key name:** the `survival_rows` key is `"<bo7map>/<arena>"`
> (`overnight_tester.py:149`), and the arena name comes from the pack project's
> `import.arena.name`. The public repo never defines the castle arena:
> `tools_src/data/maps/host_arenas.json` is **not in the repo** (404 on fetch;
> `map_import.py:6107` `--arena` help only names `"farm, castle, ..."`), and no
> `imp_harvest_castle` project/bundle file exists in the public tree. The key
> `"zm_sat_hornet/castle"` below is therefore **proposed, not verified** — Claude
> must confirm `import.arena.name` from the installed bundle's project on the PC
> before adding it (see §5). If the PC project says a different arena name, use
> that name in the key instead; the row number from the screenshot is unaffected.

---

## 1. The exact ask for Matthew (copy-paste)

> **One screenshot, please — Zombies > Survival > Solo list**
>
> 1. In BO7, go to **Zombies > Survival > Solo** (the map-select list — **not**
>    the F7 Blackwing menu; Harvest Castle is not an F7 row).
> 2. Screenshot the **whole Survival solo map list** so every row label is
>    readable, top to bottom. If the list scrolls, take one shot per page.
> 3. Find the row for **Kowakujo's castle arena** — the label should say
>    something like **"Kowakujo (Tenshu / Castle)"** (that is the stock Survival
>    arena name; the pack's own title is "Harvest Feast Castle (Survival)").
> 4. Reply with:
>    - **the row number, counting from the top, 1 = first row** (e.g. "row 5"),
>    - **the exact label as shown on screen**,
>    - **the rows directly above and below it** (their labels),
>    - whether you also see custom rows titled **"Harvest Feast"** and/or
>      **"Battlefront: Mustafar"** in the list, and where they sit.
>
> That one number is all the overnight runner needs — it clicks the Survival row
> by position. Please take the screenshot with the **same mods installed as the
> overnight run will use**, because the Survival tile mods add rows and shift
> the numbering (see §3).

**Why not the F7 menu:** the F7 "Our Maps (L/R Pick, Enter Launch)" row only
cycles three maps — Blackwing Station: Outbreak, Battlefront: Mustafar,
Harvest Feast (1621) (`blackwing_menu_post.lua:642-646`, label at `:652`). The
two Survival packs (Giant Farm, Harvest Castle) are picked **before** the match
from Zombies > Survival, or via the Map Picker tool (`map_pick.py`).

**Why the neighbours matter:** the runner counts rows from the top of the list
the same way the solo list is counted (solo: 1 Astra, 2 Ashes, 3 Paradox,
4 Totenreich, 5 Kowakujo — `bo7_test_runner.py:30`). The known Survival
reference point is **Vandorn Farm = row 3**
(`overnight_all_maps.json:18`, "Row 3 = Vandorn Farm (restart_survival.ps1
-Row 3, 11-30 farm runs)"). Neighbour labels let Claude sanity-check the count
against that anchor.

---

## 2. What the screenshot is checked against — the 11-map list

Nine maps are grounded in the repo (`map_pick.py:31-40`, `KNOWN` list).
Kino + Origins are **not in the public repo at all** (no `kino`/`origin` path in
the 2,547-entry tree) — they live in the PC-only v13 test bundle — so their
rows are marked unverified below.

| # | Pack key | Title (as the tools call it) | Select Match path | Row for the overnight test |
|---|---|---|---|---|
| 1 | `imp_blackwing_ashes_v2` | Blackwing Station | Standard > Solo > Ashes of the Damned | Solo row 2 (Ashes) |
| 2 | `imp_mustafar_m_lf_v2` | Mustafar | Standard > Solo > Paradox Junction | Solo row 3 (Paradox) |
| 3 | `imp_harvest_lf_v2` | Harvest Feast | Standard > Solo > Kowakujo | Solo row 5 (Kowakujo) |
| 4 | `imp_naboo_temple_v2` | Naboo Jedi Temple | Standard > Solo > Paradox Junction | Solo row 3 (Paradox) |
| 5 | `imp_tantive_lf_v2` | Tantive IV | Standard > Solo > Paradox Junction | Solo row 3 (Paradox) |
| 6 | `imp_giant_fb_lf` | The Giant (Ashes) | Standard > Solo > Ashes of the Damned | Solo row 2 (Ashes) |
| 7 | `imp_giant_kowa_v2` | The Giant (Kowakujo) | Standard > Solo > Kowakujo | Solo row 5 (Kowakujo) |
| 8 | `imp_giant_farm` | The Giant (Ashes Farm, Survival) | Survival > Solo > Ashes - Farm | **Survival row 3** (Vandorn Farm — verified, `overnight_all_maps.json:19`) |
| 9 | `imp_harvest_castle` | **Harvest Feast Castle (Survival)** | **Survival > Solo > Kowakujo (Tenshu / Castle)** | **Survival row ??? — THIS SCREENSHOT** |
| 10 | Kino (pack key unknown) | Kino — **UNVERIFIED in public repo** | Unknown — **UNVERIFIED** | Unknown |
| 11 | Origins (pack key unknown) | Origins — **UNVERIFIED in public repo** | Unknown — **UNVERIFIED** | Unknown |

Solo rows come from `overnight_tester.py:48`
(`SOLO_ROWS`: ruby 1, firefly 2, mantis 3, locust 4, hornet 5) and
`bo7_test_runner.py:30,64-65`. Map titles/paths are `map_pick.py:32-40`.
Kino + Origins: proven in BO7 on 2026-12-01 per the team status notes, but their
pack keys, hosts and rows must be read off the installed bundle on the PC —
do not guess them from this doc.

---

## 3. Why the row number can shift — read before counting

The Survival list Matthew screenshots is **not** the stock list alone. Two
Blackwing tile mods inject extra rows into Zombies > Survival:

- `mods/harvest_feast_survival` — adds rows `1000000308..1000000311` titled
  **"Harvest Feast"**, cloned from the Vandorn Farm playlists
  (`mods/harvest_feast_survival/lua/zm_harvest_feast_post.lua:20-27,33-38`;
  host `zm_sat_firefly`, `zone_farm`).
- `mods/mustafar_survival` — adds rows `1000000304..1000000307` titled
  **"Battlefront: Mustafar"**
  (`mods/mustafar_survival/lua/zm_mustafar_survival_post.lua:20-27,32`).

So the castle row's number depends on **which of these mods are installed when
the screenshot is taken** — and the overnight run must use the same installed
set, or the runner will click the wrong row. That is why the ask says to
screenshot with the overnight mods installed, and to report the custom rows'
positions too.

---

## 4. How the row number is used (so the count is trusted)

- `overnight_tester.py:137-160` (`map_entries`): for each pack of the installed
  bundle, if its project has `import.arena`, mode = `"survival"` and
  `row = survival_rows["<bo7map>/<arena>"]`; if the key is absent the pack gets
  `skip = "Survival arena … has no row in survival_rows"` and the overnight run
  never plays it.
- `bo7_test_runner.py:158-163`: the click script gets
  `row_y = 167 + 52.5 * (row - 1)` for Survival (list top `LIST_Y = 270`,
  `:63`). The row number is the *only* input — there is no label matching.
- Solo rows are fixed by host map (`SOLO_ROWS`, `overnight_tester.py:48`); only
  the two Survival packs need a human-confirmed row.

---

## 5. PC steps after the screenshot (Claude / Matthew)

1. **Confirm the arena name** (the one thing the repo cannot verify):
   in the installed bundle (`kronos\mods\blackwing_import_maps_v*` or the
   staging build), open the `imp_harvest_castle` pack's project JSON and read
   `import.arena.name`. Also confirm `tools\data\maps\host_arenas.json` on the
   PC lists the `castle` arena and its `bo7map`. If the name is not `castle`,
   use the real name in step 2.
2. **Add the row** to `tools_src/data/autotest/overnight_all_maps.json`
   `survival_rows` (edit lock first, per team rules):
   `"zm_sat_hornet/castle": <row number from the screenshot>`.
   Keep the existing `"zm_sat_firefly/farm": 3` line untouched.
3. **Dry-run check** (no BO7): `py -3.12 tools\bo7_test_runner.py --overnight
   --dry-run --maps imp_harvest_castle` (or the overnight tester's
   `--parse-log` / plan print) and confirm `imp_harvest_castle` now shows
   `mode survival, row N` with **no SKIP**. Also confirm Kino + Origins packs
   appear in the bundle with rows (their keys/hosts are PC-only — read them
   from the installed `bundle.json`, do not invent them).
4. **Run the overnight** with the same mods installed as in the screenshot.
   If a Survival tile mod is added/removed afterwards, re-take the screenshot
   and re-check the row — the number is only valid for that installed set.

### If the castle row is NOT visible in the screenshot at all

Do not guess a number. Check on the PC, in this order:
- Is the `blackwing_import_maps_v*` bundle installed in `kronos\mods`, and does
  its `bundle.json` actually contain an `imp_harvest_castle` pack? (The pack
  exists in the v7/v8 staging bundles per the 2026-12-01 group-chat notes; it is
  **not** in the public repo — if the installed bundle is older, the pack may
  simply not be there.)
- Is the pack's gate on? (`map_pick.py list` — the pick stays until changed;
  `map_pick.py pick imp_harvest_castle` turns it on for every match on its host.)
- Which Survival tile mods are installed? The castle row is the **stock**
  Kowakujo (Tenshu / Castle) arena row — no `harvest_castle_survival` tile mod
  exists in the repo, so do not expect a row titled "Harvest Feast Castle";
  look for the Kowakujo castle arena label instead.
- Search the PC repo copy: `grep -r "harvest_castle" tools_src\ mods\` and
  `grep -r "castle" tools_src\data\maps\host_arenas.json` (the arena file is
  PC-only).

---

## 6. Tests

`tests/test_menu_row_finder.py` — 31 checks against the fetched repo evidence
in `evidence/` (read-only, no network, no BO7). Run:
`python3 tests/test_menu_row_finder.py`

**Result (2026-12-01, run here): 31 PASS, 0 FAIL, 0 SKIP.** It verifies:
the 9-entry KNOWN list and the exact castle title/path; `survival_rows` has
farm only; the tester skips arena packs without a row; the Survival click math;
F7 `OUR_MAPS` = 3 entries, no Castle; host Kowakujo = `zm_sat_hornet`; the
castle arena file / pack / Kino / Origins are absent from the public tree;
and the two Survival tile mods' titles/rows.

## 7. What still needs Matthew (on his PC)

1. **Take the screenshot** — Zombies > Survival > Solo, full list, same mods
   installed as the overnight run — and reply with the row number, exact label,
   and neighbours (§1).
2. **Nothing else from Matthew** — Claude adds the row to `survival_rows`
   (edit lock first), dry-runs the overnight plan, and confirms
   `imp_harvest_castle` is no longer skipped, plus reads Kino/Origins rows off
   the installed bundle.

## Evidence

`evidence/` holds the exact repo files this doc cites, fetched read-only from
raw GitHub 2026-12-01 (main, HEAD `4f62359`): `map_pick.py`,
`overnight_all_maps.json`, `overnight_tester.py`, `bo7_test_runner.py`,
`map_import.py`, `blackwing_menu_post.lua`, `zm_harvest_feast_post.lua`,
`zm_mustafar_survival_post.lua`, `imp_harvest_lf.json`, `imp_harvest.json`,
`host_deadzones.json`, `bo7_menu_names.json` (14 bytes — effectively empty),
`paths.txt` + `repo_tree_main.json` (2,547-entry tree). No repo files were
edited; nothing was committed or pushed.
