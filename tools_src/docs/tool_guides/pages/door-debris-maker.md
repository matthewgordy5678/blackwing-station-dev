# Door & Debris Maker
**Status:** Final (12-01, checked against the merged tool).
**Tool:** `tools\door_debris_maker.pyw` (window) + `tools\door_debris_maker.py` (CLI + core) · **Window:** Blackwing Door & Debris Maker · **Category:** maps
**Registry:** `tools\registry\door_debris_maker.json` · **Tests:** `py -3.12 -m unittest tools/tests/test_door_debris_maker.py`

## What it is for
See every door and debris pile of a map in one list - price, kind, the two rooms / zones it opens, how deep it is from the start - check them, and fix one row at a time.

## When to use it
- Before a map test, to check that every door opens two real rooms and has a slab and a price.
- To change one price, fix which rooms a door opens, remove a door, or set BO3-style depth prices.

## Step by step
1. Open **Blackwing Door & Debris Maker**. Harvest opens first; pick another map project at the top, or use **Browse...**.
2. Use **Show** (all / door / debris) and **Sort** (id / price / depth) to read the list.
3. The report under the list shows every error and warning; the status line totals them. **Validate** checks again.
4. Select a row, then **Set price...**, **Set opens...** (two room ids) or **Remove**. **BO3 depth reprice...** shows the planned prices first.
5. Every edit is written to `<map>_ddm.json` next to the project. Open that copy in the Map Maker to keep it.

CLI: `py -3.12 tools\door_debris_maker.py list|validate|set-price|set-opens|add|remove|reprice data\maps\<key>.json ...` (`reprice` only shows the plan unless you add `--write`)

## What good output looks like
Harvest: 9 doors, 9500 Essence, `0 errors, 0 warnings`. The Giant (`imp_giant_fb.json`) honestly shows 2 `OPENS_TOO_FEW` errors and 6 warnings - map data to fix, not a tool fault.

## When it fails
- **OPENS_TOO_FEW / OPENS_DUP_ROOM**: the door names one room (or the same room twice). Use Set opens, or the Map Maker's Auto doors.
- **ZONE_MISMATCH**: Set opens refreshes zone_a / zone_b from the rooms.
- **DEBRIS_PRICE_OFF_TIER** (warning): the debris price is not one of the usual price steps. Use Set price if it was a mistake.
- **NO_SLAB**: nothing blocks the doorway before it is bought.
- **UNREACHABLE**: neither room is reachable through doors or open edges; rooms reached only by pad also show here (pads are not modelled).
- **"MARKER file ... not an editable map project"**: you opened a `*_markers.json`; open the project instead.

## What it does NOT do
- Debris is a door with a debris label and debris prices; the game buys it exactly like a door. No new debris mechanic.
- It never overwrites the project and never touches the game or the mod.
- Target BO7 / BO3 only says which path reads the copy (map_import pack / export_to_bo3); the list is the same.

## Screenshot slot
> **[SCREENSHOT SLOT - to capture on the PC]**
> Window: Blackwing Door & Debris Maker
> State to capture: harvest.json loaded, sorted by price, report visible
> Save as: `screenshots/door-debris-maker-01.png`
