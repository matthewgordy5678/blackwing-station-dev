# Harvest Barrel Preview
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\prop_preview.pyw` · **Window:** No window — opens a browser page · **Category:** maps
**Registry:** `tools\registry\harvest_prop_preview.json`
**Source:** Registry harvest_prop_preview.json + tools\prop_preview.pyw source.

## What it is for
Open an experimental Harvest barrel stream manifest, verify its files, and inspect the original iron and wood textures in a standalone browser.

## When to use it
- The Barrel Writer has produced a prop-stream folder and you want to look at it before anything else.
- You want to check the original iron and wood textures of the Harvest barrel.

## Step by step
1. Run the Harvest Barrel Preview (double-click prop_preview.pyw, or open it from the Barrel Writer's result window with Preview).
2. Pick the experimental prop-stream folder — the folder holding manifest.json.
3. It verifies every file against the manifest's SHA-256 hashes, then opens the preview in a standalone browser page.

## What good output looks like
The browser preview opens and shows the barrel with its original iron and wood textures. Every file's checksum matched.

## When it fails
- **"Select a Blackwing experimental prop-stream folder, not a BO7 package.":** The folder you picked is not an experimental prop stream (its manifest must read format blackwing_experimental_prop_streams, version 1, runtime not_loadable_by_bo7). Pick the writer's output folder, not a BO7 package.
- **"Checksum mismatch: <name>":** A file in the folder does not match its manifest hash — it was changed or truncated after writing. Re-run the Barrel Writer to make a fresh folder.
- **"Unsupported stream filename: <name>":** A file name inside the package is not allowed. Use only the writer's output, unedited.
- **"Open this preview in a WebGL 2 browser: <path>":** The preview needs a WebGL 2 browser. Open the saved HTML file it names in a browser that supports WebGL 2.

## What it does NOT do
- It does not launch BO7 or load anything into the game.
- It does not make the barrel loadable in BO7. The stream is experimental and offline only.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Browser window
> State to capture: the barrel preview page open showing the barrel with its iron and wood textures
> Save as: `screenshots/harvest-barrel-preview-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry harvest_prop_preview.json + tools\prop_preview.pyw source. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
