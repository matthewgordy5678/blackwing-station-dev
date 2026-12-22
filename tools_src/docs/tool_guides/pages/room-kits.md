# Room Kits (CLI)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\room_kits.py` · **Window:** Command line only — no window (window version on the Map Maker More tab) · **Category:** maps
**Registry:** `tools\registry\room_kits.json`
**Source:** Registry room_kits.json + tools\room_kits.py docstring.

## What it is for
Save rooms of a project as a reusable kit — rooms plus everything in them — then place that kit into a COPY of another project.

## When to use it
- You built a good room (a barn, a corridor, a station room) and want to reuse it in another map.
- You want one of the three starter kits: Harvest barn, Mustafar corridor, Blackwing room.

## Step by step
1. Open a terminal in the workbench folder (`C:\BO7 Kronos\blackwing_bo7_prototype`).
2. List the kits: py -3.12 tools\room_kits.py list [--tag T].
3. Save a kit: py -3.12 tools\room_kits.py save <project.json> <room_id[,room_id..]> <name> [--tags a,b]. A kit holds the rooms plus everything in them — walls without door slabs, props, wall-buys / box / Wunderfizz / armor wall, perks, player + zombie spawns — stored relative to the kit origin (centre of the rooms' floor rectangle, lowest floor z). It is saved to data\room_kits\<name>.json with a top-down preview data\room_kits\<name>.png.
4. Place a kit: py -3.12 tools\room_kits.py place <project.json> <kit> <x> <y> <z> [--yaw 90] [--out draft.json]. It writes a COPY of the project with the kit pasted in; yaw is in 90-degree steps.
5. Seed the starter kits: py -3.12 tools\room_kits.py seed — Harvest barn, Mustafar corridor, Blackwing room.
6. The Map Maker More tab has the window version of the same library.

## What good output looks like
list shows the kit with its name, tags, rooms, counts, size and preview. place writes the draft file with the kit's rooms in it, unique ids, and a per-room budget check against the map's room cap.

## When it fails
- **place refuses or the draft is missing rooms:** It is usually overlap or the room budget. Move the kit to a different x / y / z, or split it into fewer rooms and place again.
- **Doors are missing after placing a kit:** That is by design: doors are not stored in a kit, because a door needs rooms on both sides. Add the doors in the Map Maker.
- **A kit will not save:** Check the room ids exist in the project and Pillow is installed (the preview PNG needs it).

## What it does NOT do
- It does not store doors. Add them in the Map Maker after placing.
- It does not edit the original project. Placing a kit works on a copy — the draft.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: py -3.12 tools\room_kits.py list output showing the kits with rooms, counts and sizes, plus the Map Maker More tab Room kits window if using the window version
> Save as: `screenshots/room-kits-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry room_kits.json + tools\room_kits.py docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
