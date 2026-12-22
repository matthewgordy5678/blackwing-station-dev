# Harvest Barrel Package Validator
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\barrel_validate_studio.pyw` · **Window:** Harvest Barrel Package Validator (file pickers + message box) · **Category:** maps
**Registry:** `tools\registry\harvest_prop_validator.json`
**Source:** Registry harvest_prop_validator.json + tools\barrel_validate_studio.pyw source.

## What it is for
Check the Barrel Writer's manifest against the verified Harvest barrel handoff: stream checksums, lengths, index bounds and the original textures — read-only and offline.

## When to use it
- The Barrel Writer has produced a package and you want to prove it matches the verified barrel handoff before you trust it.
- You want the original textures verified, not just the geometry.

## Step by step
1. Run the Harvest Barrel Package Validator.
2. First picker: choose the writer output manifest.json.
3. Second picker: choose loader-handoff.json — the verified barrel source. Pick them in that order.
4. It validates stream checksums, lengths, index bounds and the original textures.
5. On success a message box reads OFFLINE VALIDATION PASSED, with the asset name, surface count, vertex count and triangle count, and the list of original textures verified.

## What good output looks like
The OFFLINE VALIDATION PASSED box appears with the asset, surfaces, vertices and triangles, and every original texture listed as verified.

## When it fails
- **"Select manifest.json and loader-handoff.json in that order.":** You picked the wrong files or the wrong order. First manifest.json from the writer output, then loader-handoff.json from the verified barrel source.
- **"Package validation failed: <reason>":** Read the reason: a checksum, length, index bound or texture did not match the verified handoff. Re-run the Barrel Writer from the verified source and validate the fresh output.
- **A picker is cancelled:** Cancelling either picker just ends the run. Nothing is changed — the validator is read-only.

## What it does NOT do
- Read-only and offline. It does not validate or load native BO7 packages.
- It does not make the barrel loadable in BO7. The success box says so plainly: "Native BO7 readiness: not verified. This package cannot be loaded into BO7."

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Message box on the desktop
> State to capture: the OFFLINE VALIDATION PASSED box showing asset, surfaces, vertices, triangles and the verified original textures
> Save as: `screenshots/harvest-barrel-validator-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry harvest_prop_validator.json + tools\barrel_validate_studio.pyw source. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
