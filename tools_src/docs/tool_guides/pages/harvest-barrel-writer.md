# Harvest Barrel Writer (Offline)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\barrel_writer_studio.pyw` · **Window:** Harvest Barrel Writer (window with Preview / Validate buttons) · **Category:** maps
**Registry:** `tools\registry\harvest_prop_writer.json`
**Source:** Registry harvest_prop_writer.json + tools\barrel_writer_studio.pyw source.

## What it is for
Convert the Harvest barrel handoff ZIP into a new offline prop-stream folder, ready to open in the Harvest Barrel Preview.

## When to use it
- You have the verified Harvest barrel handoff ZIP and want a fresh offline prop-stream folder from it.
- You want a clean barrel package to preview and validate, without touching any game files.

## Step by step
1. Run the Harvest Barrel Writer.
2. Pick the Harvest barrel handoff ZIP (the source).
3. Pick where the new prop-stream folder goes.
4. It converts the handoff into the prop-stream folder and shows any geometry preflight warnings.
5. The result window has two buttons: Preview opens the folder in the Harvest Barrel Preview, and Validate Package checks it against the verified handoff.
6. Open the result folder's manifest.json with the Harvest Barrel Preview to look at it.

## What good output looks like
A new prop-stream folder is written with its manifest.json, the result window reports the triangle count across the surfaces, and Preview and Validate both pass on it.

## When it fails
- **Geometry preflight warnings appear:** Read the warnings the writer shows. They are about the barrel geometry in the handoff — note them, and validate the output before using it.
- **Validate Package fails on the result:** The written package does not match the verified handoff. Delete the output folder and run the writer again from the verified handoff ZIP.
- **The source ZIP is not the barrel handoff:** Only the verified Harvest barrel handoff ZIP is accepted. Do not feed it any other ZIP.

## What it does NOT do
- It does not write a native BO7 package, and it does not change game files.
- It does not load the barrel into BO7. The result window says so: "This is not a native BO7 package."

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Harvest Barrel Writer result window
> State to capture: the result window showing the triangle count with the Preview and Validate Package buttons visible
> Save as: `screenshots/harvest-barrel-writer-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry harvest_prop_writer.json + tools\barrel_writer_studio.pyw source. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
