# Export to BO3 Radiant (CLI)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\export_to_bo3.py` · **Window:** Command line only — no window · **Category:** maps
**Registry:** `tools\registry\export_to_bo3.json`
**Source:** Registry export_to_bo3.json.

## What it is for
Turn a Map Maker project into a Black Ops III Radiant .map — rooms, walls, doors with prices, zones, spawns, buys and props — plus a README and a zone_links.gsc.

## When to use it
- You want to open a Blackwing map in BO3 Radiant to keep working on it there.
- You want the BO3-side copy of a map: the .map, its README and its zone links.

## Step by step
1. Open a terminal in the workbench folder (`C:\BO7 Kronos\blackwing_bo7_prototype`).
2. Run: py -3.12 tools\export_to_bo3.py <map key> — for example the key of your saved Map Maker project. Add --ceilings if you want ceilings, or --imported-as clip to import as clip.
3. Find the output under D:\zm_bo7_staging\bo3_export\<key>: the .map file, a README, and zone_links.gsc.
4. Open the .map in BO3 Radiant. The Map Maker also has the same export on its More tab.

## What good output looks like
The staging folder holds the .map, the README and zone_links.gsc, and Radiant opens the .map with rooms, walls, doors and prices, zones, spawns, buys and props in place.

## When it fails
- **Unknown map key:** Check data\maps for the exact key — the key is the project file name without .json. A mistyped key exports nothing.
- **Radiant shows something missing:** The export only carries what the project holds. Add the missing rooms, doors or spawns in the Map Maker and export again.

## What it does NOT do
- It is offline: it never runs the BO3 linker or Radiant itself.
- It does not load anything into BO7. It writes BO3-side files only.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: the export command for one map key and the listing of D:\zm_bo7_staging\bo3_export\<key> showing the .map, README and zone_links.gsc
> Save as: `screenshots/export-to-bo3-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry export_to_bo3.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
