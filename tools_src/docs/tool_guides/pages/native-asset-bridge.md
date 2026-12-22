# Blackwing Native Asset Bridge
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\native_asset_bridge.pyw` · **Window:** Blackwing Native Asset Bridge · **Category:** maps
**Registry:** `tools\registry\native_asset_bridge.json`

## What it is for
Answers one question: what can Kronos (the BO7 mod loader) really load? It looks through your Kronos folder and writes a report. It can also write down one model and its pictures for a possible future loader. It only reads the game folder.

## When to use it
- Someone claims BO7 can load custom models and you want to see what is known.
- Kronos was updated and you want a new report.

## Step by step
1. Open Blackwing Studio and click **Blackwing Native Asset Bridge** in the sidebar under **MAPS**. There is no separate .exe or shortcut for it in the Blackwing Tools folder yet; from the workbench folder you can also run `py -3.12 tools\native_asset_bridge.pyw`.
2. Check the **Kronos folder** box. It must be the `kronos` folder that has `mods` inside. Use **Browse...** if it is wrong.
3. Press **Scan supported interfaces**. The report appears, then it asks where to save it. You may cancel the save.
4. Optional: **Prepare model + texture sample** asks for one model, its pictures and an output folder, and writes `native_asset_sample.json`: names, sizes and checksums (a fingerprint of each file).
5. **Open BO3→BO7 Converter** and **Open Model Loader Preflight** start those two tools.

## What good output looks like
The green line shows the Kronos version and how many features have no documented way in. Scripts and PNG pictures are supported. Models, world materials, map geometry, collision, zombie paths and animations are not; that list is built into the tool, not tested by it.

## When it fails
- **Select the Kronos folder containing mods and Assets:** you picked the wrong folder. Choose `cod25\kronos`.
- **Choose at least one original texture:** the sample needs a PNG, TGA, DDS or IWI picture as well.
- **The sample file already exists:** choose an empty output folder. It does not overwrite an older sample.

## What it does NOT do
- It does not load models into BO7, and the sample is marked `prepared_offline_not_loadable`.
- It does not copy, convert or install files, change DLLs or start the game.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Native Asset Bridge
> State to capture: the report after a scan, with the green status line
> Save as: `screenshots/native-asset-bridge-01.png`
