# Blackwing 2D/3D Studio
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\studio_2d3d.pyw` · **Window:** Blackwing 2D 3D Studio · **Category:** maps
**Registry:** `tools\registry\studio_2d3d.json` · **Tests:** `tools\tests\test_studio_2d3d.py`

## What it is for
Draw a map from above and see it in 3D, make menu pictures and icons, and make 3D models lighter. One window with three parts: **Map Designer**, **Assets 2D** and **Assets 3D**.

## When to use it
- You want to draw a new map instead of typing numbers.
- You need a picture or icon in exactly the size the game wants.
- A model has too many triangles for a game.

## Step by step
1. Open **Blackwing 2D 3D Studio** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **MAPS**.
2. Pick the **Target** game at the top. It counts for all three parts.
3. **Map Designer**: press **New**. Take the **Room** tool and drag a box. Draw a second room against the first one.
4. Take the **Door** tool and click the edge the two rooms share.
5. Click in a player spawn, some zombie risers (where zombies climb out), the Mystery Box, a perk machine and a wall-buy.
6. Look at the 3D view: left drag turns, right drag moves, wheel zooms, **F** shows everything. Ctrl+Z undoes.
7. Press **Save**. The file is `data\maps\<key>.json`, the same one the Map Maker uses.
8. Press **Export for Target** (BO3 goes to `D:\zm_bo7_staging\bo3_export`), or **Open in Map Maker** to go on there. Both save the project first.
9. **Assets 2D**: pick the kind, press **Import image...** or **New blank**, then **Resize to target**. Save it with **Save PNG as...** or **Write to asset library**. **BO7: stage for the mod** puts it in the staging folder.
10. **Assets 3D**: search a model from the library, set the ratio and press **Simplify + re-export**. The lighter copy gets `_lo` in its name.

## What good output looks like
The map shows in 2D and 3D, and the log names the folder it wrote to.

## When it fails
- **Select a door first (Select tool).:** choose the Select tool, click a door, then press Apply to selected door.
- **set the BO7 mod folder name:** fill in the mod folder before you stage a BO7 picture.
- **BO7 is running: close it first:** writing a picture into the mod needs BO7 closed. It makes a backup first.
- **The model list is empty:** add a model with the Asset Import Hub first.

## What it does NOT do
- It does not build a BO7 map. For BO7 you get a look-alike plan (a list of BO7's own pieces that look similar); build it in the Map Maker.
- It does not make working traps. The Trap tool is a placeholder that exports skip; use the Trap Maker.
- It does not add new 3D models to BO7.
- It does not test WaW or BO1 output: those games are not installed here, so it is UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing 2D 3D Studio
> State to capture: Map Designer with two rooms and a door, 3D view visible
> Save as: `screenshots/2d-3d-studio-01.png`
