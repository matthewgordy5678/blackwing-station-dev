# Harvest Barn Comparison
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\harvest_barn_preview\build_and_open.py` · **Window:** No window — opens a browser page · **Category:** maps
**Registry:** `tools\registry\harvest_barn_comparison.json`
**Source:** Registry harvest_barn_comparison.json + tools\harvest_barn_preview\build_and_open.py source.

## What it is for
Open the original textured Harvest Barn side by side with sampled BO7 host navigation, to compare the BO3 original against what the BO7 host can actually walk.

## When to use it
- You want to see the Harvest Barn's original textures next to the BO7 host navmesh it has to fit on.
- You are checking whether the Barn's rooms line up with the host navigation before you build.

## Step by step
1. Run the tool with the workbench, the project and the manifest together — or run it with no arguments to open the picker.
2. Use the unrotated Harvest Map Maker project and its visual bundle (the manifest).
3. It checks every barn material for its base-colour reference, builds the scene, and opens the comparison page in the browser.

## What good output looks like
The browser page opens with the original textured Barn on one side and the sampled BO7 host navigation on the other.

## When it fails
- **"Barn preview blocked: <material> (<reference> or 'no base-colour reference')":** A barn material is missing its colour-map file. Find the missing texture in the visual bundle (under the manifest's textures folder) and export again.
- **"Provide workbench, project, and manifest together.":** Give all three arguments at once, or run with none to use the picker.
- **"Invalid preview template":** The preview template (template.html next to the script) is damaged. Do not edit it by hand — ask for a fresh copy from the repo.

## What it does NOT do
- Offline only. It creates no BO7 assets and no new navigation.
- It does not load the Barn into BO7. It is a comparison view, not a port.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Browser window
> State to capture: the Barn comparison page open, original textured Barn on one side and sampled BO7 host navigation on the other
> Save as: `screenshots/harvest-barn-comparison-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry harvest_barn_comparison.json + tools\harvest_barn_preview\build_and_open.py source. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
