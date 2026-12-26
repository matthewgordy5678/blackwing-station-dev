# F7 "Our Maps" — install the installed-map-only menu

## The problem (today's finding)

F7 still shows all 11 maps, and picking one that isn't installed does nothing.
The menu version that lists only the installed map is **staged but not installed**.

## Where the two versions live (grounded, not guessed)

| Version | Location | OUR_MAPS |
|---|---|---|
| Repo main (`blackwing-station-dev`, `blackwing_menu_post.lua` L641–644) | public repo | 3 entries: Blackwing Station `1000000300`, Mustafar `1000000304`, Harvest Feast `1000000308` |
| Staged, on the PC only | `D:\zm_bo7_staging\lua_v2\blackwing_menu_post.lua` | 9 entries per `tools/map_pick.py` L29 ("same 9 maps + order as the F7 menu's OUR_MAPS"); 11 per today's live finding |
| Live, on the PC | `kronos\mods\blackwing_menu\lua\blackwing_menu_post.lua` | today: the full 11, several dead |

Two facts prove the staged menu is newer than repo main and cannot be fetched
from the repo:

1. `tools/map_pick.py` L29 says the F7 menu's OUR_MAPS has the same 9 maps +
   order as its `KNOWN` list. Repo main has 3.
2. `tools/map_import.py`'s pack gate (L~1990) describes an F7 pick that sets
   `geo_<key>` 1 for its pick, 0 for the rest, and `bw_import_live` = its key.
   That code does **not exist** in repo-main `blackwing_menu_post.lua` at all
   (no `geo_` / `bw_import_live` anywhere in the file).

The staged file is therefore PC-only. This tool runs **on the PC**, where both
files exist. It never invents playlist ids: ids for packs other than the three
custom maps are not in the public repo, so the tool **filters the staged
table** down to the installed bundle's packs instead of building a table from
the bundle. A bundle pack with no entry in the staged menu is reported, never
invented.

## What "installed" means here

Packs present in the installed bundle — `kronos\mods\blackwing_import_maps*\
bundle.json` (installed wins over staging, same rule as `map_pick.find_bundle`).
In the one-map-at-a-time tester flow the installed bundle has one pack, so the
menu lists exactly one map. `--picked-only` narrows it further to the pack
whose stores say run 1 (`kronos\geo_imp_cfg\settings.json` /
`kronos\geo_<key>_cfg\settings.json`, the same stores `map_pick` and the pack
gate read).

## The tool: `f7_menu_install.py` (stdlib only)

```
python f7_menu_install.py list       installed bundle packs, current pick, live + staged entries
python f7_menu_install.py check      live vs staged vs installed bundle (exit 0/1/2)
python f7_menu_install.py generate   write <staging>\lua_v2\blackwing_menu_post.installed-only.lua
python f7_menu_install.py install    back up live Lua, copy generated file over it, verify
```

`--kronos` / `--staging` / `--live` / `--staged` override the paths
(defaults come from `bw_paths`, else `BW_KRONOS` / `BW_STAGING`, else
`C:\BO7 Kronos\cod25\kronos` and `D:\zm_bo7_staging`).

### `check` — the installed-vs-staged check

- Live entries with no pack in the installed bundle are **DEAD PICK**s
  (picking one does nothing) — exit 1.
- Installed packs with no F7 entry are **MISSING** — exit 1.
- The live file's marker is reported. Missing marker alone is a note, not a
  failure: content is judged by dead/missing picks.
- Exit 0 = F7 lists exactly the installed maps. Exit 2 = cannot tell
  (no bundle, or an unparsable menu).

### `generate` — what changes in the file

Only the `OUR_MAPS` table is replaced, with the staged file's own entries
(KNOWN order first), plus three small additions:

1. A marker comment before the table:
   `-- BW F7 OUR_MAPS installed-only v1 (generated <date> from bundle <name>: N map(s): ...)`
2. A load-time log line (only if the staged file defines `local function log`
   before OUR_MAPS — it does in repo main, L49):
   `log("F7 Our Maps installed-only v1: " .. #OUR_MAPS .. " map(s)")`
   — so `poi_reg.log` says which version is installed at menu load.
3. A selection clamp after `M.mapIdx = M.mapIdx or 1`:
   `if (M.mapIdx or 1) > #OUR_MAPS then M.mapIdx = 1 end`
   — the old selection may point past the new shorter list.

The staged file's pick logic (including the `geo_<key>` / `bw_import_live`
handoff) is preserved byte-for-byte. The staged file itself is never edited in
place; the output is a new file. The generator re-parses its own output and
refuses to write it if it is not exactly the intended list.

Entries are matched to packs by **title** first (the staged file's ids are
not in the repo), with two exact fallbacks: the three known playlist ids
(`1000000300/304/308`) and the three repo-main titles
("Blackwing Station: Outbreak", "Battlefront: Mustafar", "Harvest Feast
(1621)"). No prefix matching is done anywhere — it would mis-match
"The Giant (Ashes)" against "The Giant (Ashes Farm, Survival)" (tested).

### Edge cases

- **No map installed:** one sentinel entry `{ 0, "No imported map installed" }`
  plus a guard at the top of the Our Maps `act()` that shows a status line
  instead of calling `DoPlaylistId(0)`. If the `act()` anchor cannot be found,
  generate refuses (exit 2) and writes nothing — a menu that launches
  playlist 0 must never be installed blind.
- **One map installed:** exactly that one entry; cycling over one entry is a
  no-op.
- **Bundle staging only (not in `kronos\mods`):** generate still works but
  warns — install the bundle first, then re-generate.

### `install`

Refuses while BO7 (`cod25-cod.exe`) runs unless `--force`, backs up the live
Lua to a timestamped folder (like `install_maps_v2.ps1`), copies the generated
file over the live menu, then re-parses the live file and prints the count and
the marker. Refuses to install a file with no installed-only marker.

## Before / after (synthetic, verified by the test suite)

Staged menu 11 entries + installed bundle with 1 pack (Blackwing Station)
→ generated menu lists exactly 1 map: Blackwing Station. `check` on the old
live menu: exit 1, 8 dead picks named. After `generate` + `install`, `check`:
exit 0, `CHECK OK: F7 lists exactly the 1 installed map(s)`.

## Tests

`python3 tests/test_f7_menu_install.py` — **15 tests, 0 failures.**
Fixtures: the real repo-main `blackwing_menu_post.lua` (copied as a test
fixture) plus a synthetic 11-entry staged menu and synthetic kronos trees
(bundle.json + pack stores). Covered: repo-main parse, 11→1, 3→2, picked-only,
picked-only with nothing picked (refuses), no-match sentinel + guard, guard
anchor missing (refuses), missing pack reported not invented, title aliases
with other ids, Giant variants not cross-matching, and the full
check → generate → install → check round trip (including backup contents and
refusing an unmarked file).

## Still needs the PC

1. Run it there: `check` first (it will name the dead picks on the real live
   menu), then `generate`, then `install` with BO7 closed.
2. Restart BO7, press F7, confirm only the installed map shows, and pick it —
   it must load the map (the staged file's own pick logic does the launching;
   this tool only changes which entries exist).
3. Repeat after the tester installs the next map one at a time (#1): each new
   install needs a fresh `generate` + `install`, because the menu is a
   snapshot of the installed bundle at generate time. (A future step could
   call `generate` from the tester/installer so the menu follows the install
   automatically — not built here.)

## What this does NOT do

- It does not load models, textures or materials into BO7, and it is not an
  injector, loader, patcher or anti-tamper bypass. It only edits a menu list.
- It does not decide which map the tester installs next, and it does not
  change the pick/launch behaviour — that stays exactly as the staged file
  already implements it.
