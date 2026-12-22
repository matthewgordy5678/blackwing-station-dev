# New Map Wizard
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\map_import_wizard.py` · **Window:** New Map Wizard (Tk window, or command line) · **Category:** maps
**Registry:** `tools\registry\map_import_wizard.json`
**Source:** Registry map_import_wizard.json + tools\map_import_wizard.py docstring.

## What it is for
Guided "New map" import, offline: a mesh or a BO3 export folder becomes a Map Maker project, with units and host detected, spawns and checks run, and a list of what to fix next.

## When to use it
- You have a mesh (.obj / .glb / .gltf) or a BO3 map export folder and want it as a Map Maker project.
- You are starting a brand-new map and want the host, spawns and first checks handled for you.

## Step by step
1. Open the wizard (double-click, or py -3.12 tools\map_import_wizard.py). From the command line: py -3.12 tools\map_import_wizard.py [<path> --name K --host H --plan-only]. It is also in the Map Maker on the More tab.
2. Step 1 — source: pick a mesh (.obj / .glb / .gltf; .fbx must be converted to .glb first) or a BO3 map export folder (D:\zm_bo7_map_export\<map> with rooms\*\room.json).
3. Step 2 — detect: it works out the units and up axis, the title, and reads a markers JSON beside the mesh if there is one. For a BO3 export it uses the Map Maker project of its BO3 room data when there is one, otherwise the whole-map OBJ plus markers made from the rooms.
4. Step 3 — host: pick auto (the importer's own whole-map navmesh fit), levelfit (best host after the per-level fit), recommend (host_wizard.recommend #1, solo), or a BO7 map name. The host wizard's ranked table is available on demand.
5. Step 4 — import: it writes data\maps\<key>.json. An existing project is NEVER overwritten — you get _v2, _v3 and so on.
6. Step 5 — post: dedupe room ids, auto zombie spawns (spawn_placer, written as a _spawns COPY), reachability, look score, wall piece check.
7. Step 6 — summary: read what to fix next, then open the project in the Map Maker.

## What good output looks like
A new project appears in data\maps with the key you gave (or _v2 if that key existed), the post steps ran, and the summary lists the fixes in order.

## When it fails
- **You expected the wizard to overwrite a project:** It never does — that is the safety rule. Look for the _v2 (or _v3) file it wrote instead.
- **The host it picked looks wrong:** Re-run with --host and name the BO7 host map you want, or use the ranked host table in step 3.
- **A post step fails:** The summary names it. Fix that step in the Map Maker (or re-run with --no-<post step> to skip it) and continue from the summary list.

## What it does NOT do
- Offline: it never launches BO7.
- It does not load BO3 models into BO7. It makes a Map Maker project; the map still needs the Map Maker's build and test steps.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: New Map Wizard window
> State to capture: step 3 host picker showing the ranked host table with the recommended host at the top
> Save as: `screenshots/new-map-wizard-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry map_import_wizard.json + tools\map_import_wizard.py docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
