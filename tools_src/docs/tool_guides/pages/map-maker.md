# Map Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\map_maker.pyw` · **Window:** Blackwing Map Maker · **Category:** maps
**Registry:** `tools\registry\map_maker.json`
**Source:** Registry map_maker.json + tools\map_maker.pyw docstring.

## What it is for
Blackwing's BO3 maps playable in BO7, edited in a window: top-down rooms, walls, doors with prices, buy spots, perks, spawns and props over the host navmesh, with live checks, a build pack and a Test in BO7 switch.

## When to use it
- You are building or editing any imported map — layout, doors, spawns, buyables, perks, props, mood or zombies.
- You want to check a map, fix its problems, build its pack and test it in BO7, all from one window.

## Step by step
1. Double-click the Map Maker (or run py -3 tools\map_maker.pyw). Open Harvest loads Harvest Feast.
2. Easy path — File > New map...: From template (classic / linear / hub / multi_level / kit_mix; small / medium / large; seed; preview picture; host auto or picked; PaP and spawn rooms kept on the host navmesh), Blank (draw rooms with N, doors with D, stairs with T, quick place with P / Z / B, START flag), or Import (the wizard).
3. Follow the step bar: 1 Layout — 2 Doors & Spawns — 3 Buyables — 4 Check — 5 Build — 6 Test. Each step shows done or needs-attention; click a step to go to the right tool.
4. On the canvas (top-down map over the host navmesh, e.g. zm_sat_firefly = Ashes of the Damned): wheel zooms, right / middle drag pans. Tools: Select / move (drag; Shift = no snap), Draw wall (drag a line — auto-tiled with the proven BO7 brushes), Add (buy spot, perk, spawn, prop, door), Delete (or the Delete key). Keys: S select, W wall, A add, X delete tool, F fit, Esc cancel, arrows nudge (Shift = 1 unit), Ctrl+Z / Ctrl+Y undo / redo, Ctrl+S save, Ctrl+O open, Ctrl+C / Ctrl+V copy / paste a room, F5 checks, F1 key list.
5. Live checks run as you draw: entities per room against the free budget, blocked doorways, every room reachable, spawns free, host navmesh under the rooms and edited walls. One budget light shows per room.
6. Check ALL in the Validate tab gives one Fix per row: auto anchor, doors, spawns, Place allowed perks under the 30-machine limit, Tighten / Split rooms. Click a problem to jump to it. Unreachable rooms are listed with their likely reason.
7. Room panel: edit name, floor and height, and list the stairs pads. Map settings: host picker ranked by host_wizard.recommend.
8. More tab: New map (import wizard), Auto doors + prices (dry run, then a _doors copy), Co-op check + Fix co-op spawns (_coop copy), History (auto snapshot on every save, diff, restore), edit lock on the open project, Mood + zombies panel, Room kits, Budget heat map, Minimap preview, Export to BO3 Radiant, Model Viewer, and **Generate quest / portal data** for a source export.
9. Buyables tab: list, add / move / snap to wall / remove on the map; checks feed into Validate; Auto place proposals go to a _buyables copy. EE tab: steps placed on the map, checks, saved in data\ee_steps, export/import with EE Maker. Map Maker is the place for map-relative step placement; the separate EE Maker remains for detailed trigger/reward/boss authoring and script packaging.
10. Tools tab: Watch BO7 live / Replay last log (wall pass/fail colours, bad-spot + jump dots, crash banner), Auto-fix walls (dry run, then a _wallfix copy); Host wizard + Place levels (copies only); 3D view; Compare with... (summary + picture); Make all maps ready (batch, copies only, never installs).
11. Build pack: saves, then the builder makes the test pack (compile + GetZero check). Test in BO7: one button — it builds if stale, dry-runs with the host's Select Match row, then asks before the real run. Help > Make your first map is the guided tour.

## What good output looks like
The step bar shows all six steps done, Validate is green, the pack builds with a 0 GetZero compile, and Test in BO7 dry-runs cleanly before the real run is offered.

## Own-map quest / portal report (offline)
Use **More > Generate quest / portal data...**, choose a folder containing `recipe.json` and `solid.json`, optionally choose the map's quest JSON, then save the report outside the source folders. Quest positions are matched only to connected `solid.json` waypoints within 40 map units. Missing positions and distant or disconnected steps are reported, not guessed. Portal and trial placements are candidates for review, and relics are omitted unless map-specific source rows exist. This report is offline candidate data; it does not verify runtime placement or native BO7 loading.

## When it fails
- **A Validate row is red:** Click the row to jump to the problem, then use its Fix. Fixes never apply silently to the live project — most write a copy (_doors, _coop, _buyables, _wallfix, _levels, _kit) so you can check first.
- **A room is unreachable:** Validate names the room and its likely reason. Use Fix links... — it proposes door / room-edge / pad-end links, never auto-applied; apply with undo or to a copy.
- **A room is over budget:** Split it (map_import.fit_rooms on a copy, with before/after counts) or Tighten it.
- **Perk machines over the 30-machine limit:** Use the Fix that places allowed perks under the limit — do not add a 31st machine.
- **Test in BO7 says the build is stale:** Let it build first. The button builds if stale, then dry-runs, then asks before the real run.

## What it does NOT do
- It does not load BO3 models into BO7. BO3 assets appear as BO7 stand-ins (see BO3 Asset Port); the real models still need a supported loader.
- It never installs into kronos\mods while BO7 runs, and it never launches BO7 itself — the main session starts the game; this tool only arms the test switch.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Map Maker window
> State to capture: Harvest loaded: canvas with rooms over the host navmesh, the step bar showing 1 Layout to 6 Test, and the Validate tab open
> Save as: `screenshots/map-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry map_maker.json + tools\map_maker.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
