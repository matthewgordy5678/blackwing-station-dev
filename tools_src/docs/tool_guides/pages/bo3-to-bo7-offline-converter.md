# BO3 to BO7 Offline Converter
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\bo3_to_bo7_offline_converter.pyw` · **Window:** Blackwing BO3 to BO7 Offline Converter · **Category:** maps
**Registry:** `tools\registry\bo3_to_bo7_offline_converter.json`
**Source:** Registry bo3_to_bo7_offline_converter.json + tools\bo3_to_bo7_offline_converter.pyw docstring.

## What it is for
Convert a saved Map Maker project into a validated offline bundle of geometry, textures, materials, a collision estimate and a Cast handoff — ready for a future supported loader, and nothing more.

## When to use it
- You have a finished Map Maker project and want a checked offline conversion bundle from it.
- You want geometry, texture, material and collision-estimate checks run over a map before it goes into a handoff.

## Step by step
1. Open the Offline Converter.
2. Pick a saved Map Maker project.
3. Run the conversion. It builds the offline geometry, texture, material, collision-estimate and Cast handoff, and validates the result.
4. Read the check results. Keep the bundle with the project — it is the input for the loader handoff.

## What good output looks like
A validated bundle is produced with its check results, and every check passes. The bundle is offline data, not a BO7 package.

## When it fails
- **"Python 3.12 from Blackwing paths is not configured":** The converter needs Python 3.12 with numpy and Pillow available through Blackwing's paths. Set the paths in Settings (bw_paths) and try again.
- **A check in the bundle fails:** Read the named check. Fix the project (missing texture, bad geometry, bad material) and convert again — do not hand a failed bundle onward.

## What it does NOT do
- It does not create a native BO7 package, and it does not load assets into BO7. The bundle is offline data for a future supported loader.
- It does not load BO3 models into BO7. Source assets stay private.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: BO3 to BO7 Offline Converter window
> State to capture: a saved Map Maker project loaded and the conversion check results visible
> Save as: `screenshots/bo3-to-bo7-offline-converter-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry bo3_to_bo7_offline_converter.json + tools\bo3_to_bo7_offline_converter.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
