# Pick Imported Map
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\map_pick.pyw` · **Window:** Blackwing Map Pick · **Category:** maps
**Registry:** `tools\registry\map_pick.json`
**Source:** Registry map_pick.json + tools\map_pick.pyw docstring.

## What it is for
Pick one of Blackwing's imported maps before launching BO7 — no F7 needed — and see which BO7 map and mode to start.

## When to use it
- You want to play one of the imported maps and do not want to use the F7 menu.
- You want to know exactly which BO7 host map and mode an imported map starts on.

## Step by step
1. Open Pick Imported Map (double-click map_pick.pyw).
2. Pick one of the imported maps in the list.
3. Read which BO7 map and mode to start — the window shows both.
4. Pick None to turn the pick off.
5. Launch BO7 yourself and start the map and mode it showed.

## What good output looks like
The chosen map is shown with its BO7 host map and mode. None clears the pick.

## When it fails
- **No maps are listed:** No imported map is installed or picked. Build the map in the Map Maker and install its pack first, then open the picker again.
- **The wrong map starts:** Check the pick is still the one you set — None means off, and the pick is what BO7 uses, not the last map you built.

## What it does NOT do
- It does not launch BO7 itself. You still start the game and the match.
- It does not install a map. It only records which imported map BO7 should start.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Map Pick window
> State to capture: the map list with one imported map selected and its BO7 host map and mode shown
> Save as: `screenshots/pick-imported-map-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry map_pick.json + tools\map_pick.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
