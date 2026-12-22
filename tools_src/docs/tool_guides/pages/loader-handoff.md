# Loader-ready Handoff ZIP
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\loader_handoff.py` · **Window:** Command line only — no window · **Category:** maps
**Registry:** `tools\registry\loader_handoff.json`
**Source:** Registry loader_handoff.json + tools\loader_handoff.py docstring.

## What it is for
One command that turns a saved Map Maker project into a single private offline handoff ZIP — 3D export, model convert and bundle check included — ready for a future supported BO7 model loader.

## When to use it
- A map is ready and you want the one ZIP that carries everything a future loader would need.
- You want the model wishlist and the missing-assets list for a map, with a SHA-256 manifest proving what is inside.

## Step by step
1. Open a terminal in the workbench folder (`C:\BO7 Kronos\blackwing_bo7_prototype`).
2. Run the loader handoff on a saved Map Maker project (see the script's help for the exact command).
3. It runs, in order: 3D export (visual_bundle.py), model convert (model_convert.py), then the bundle check (model_bundle_check.py, plus check_model_lod_uv.py when numpy is available).
4. If every check passes, it writes one private offline ZIP holding: README_LOADER_HANDOFF.txt; handoff_manifest.json (SHA-256 and byte counts for every member, plus the check results and the "not loadable" status in plain text); source/map_project.json (the project, verbatim); visual_bundle/... (rooms, textures, manifest, and bw_models/ with index, textures, per-model mesh / material / collision / LOD bins / .cast); checks/model_bundle_check.txt + .json and checks/lod_uv_check.json / .txt; zonetool/route_readiness.json + README_ZONETOOL_ROUTE.txt; wishlists/model_wishlist.json (models the map still needs).
5. Keep the ZIP private. It is an offline intermediate, not a release.

## What good output looks like
The ZIP is written with its manifest, every check result inside it passes, and the wishlist names the models the map still needs.

## When it fails
- **No ZIP is written:** A failed bundle check means no ZIP is written — that is the gate working, not a bug. Read the bundle check output, fix the project, and run it again.
- **LOD/UV check was not run:** That check only runs when numpy is available. The ZIP says so in a note instead of pretending it ran — install numpy in the tools Python if you want it.
- **The zonetool route shows target contract unavailable:** That is the honest state: the Hina BOIII -> MW2019 -> BO7 route is recorded, but no target contract exists yet. The ZIP is still valid as a handoff.

## What it does NOT do
- It does not create a native BO7 package, zone, XSUB, fastfile or loadable mod, and nothing in it makes BO7 load a BO3 model in-game. Kronos v1.42 cannot load new models, materials, zones or world textures.
- It never copies .ff / .xpak archives — the zonetool carry-forward holds paths and hashes only.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: the handoff command run on a saved project, ending with the ZIP path and its SHA-256 manifest summary
> Save as: `screenshots/loader-handoff-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry loader_handoff.json + tools\loader_handoff.py docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
