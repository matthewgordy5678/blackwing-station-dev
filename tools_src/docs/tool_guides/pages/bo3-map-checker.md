# Blackwing BO3 Map Checker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\bo3_map_checker.pyw` · **Window:** Blackwing BO3 Map Checker · **Category:** maps
**Registry:** `tools\registry\bo3_map_checker.json` · **Tests:** `tools\tests\test_bo3_map_checker.py`

## What it is for
Checks a Black Ops 3 map or mod BEFORE you build it, and lists what would break the build in red, yellow and green, each with the file, the line and how to fix it. It only reads.

## When to use it
- Before you press Link in the BO3 Mod Tools, so you do not wait for a build that was going to fail.
- To check a BO3 package one of our makers wrote, before you copy it into a project.

## Step by step
1. Open **Blackwing BO3 Map Checker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **MAPS**.
2. The **Folder** box starts on our BO3 project. Use **Browse...** for another one, **Our BO3 project** to go back, or pick a package our tools wrote from the list below it.
3. Optional: tick **Also compile our scripts with acts (slower)**. *acts* is the script compiler.
4. Press **CHECK**. The first run reads every Mod Tools asset list and takes about a minute; later runs are faster.
5. Read the coloured banner. Then click a check on the left to see only its findings.
6. Click a finding to read **How to fix it**. **Show the file** opens its folder.
7. Fix the red ones first, then press **CHECK** again. **Save text report...** and **Save JSON...** keep a copy.

## What good output looks like
`GREEN - nothing found. Build away.` Yellow means it should build but there are warnings to read. The last report is always saved in `%LOCALAPPDATA%\BlackwingBO3Checker`.

## When it fails
- **That folder does not exist:** pick the project folder again with Browse.
- **Mod Tools: not found:** the BO3 Mod Tools are not installed where it looked, so checks against stock assets are limited. From the command line you can give `--tools-root`.
- **Red: ... does not exist:** a file is listed but is not on disk. Add the file, or remove the line the finding points at.
- **HUD materials:** the hard limit is 512 pictures, but the checker warns much earlier: our maps have stopped loading well below it.

## What it does NOT do
- It does not change the checked folder and does not repair anything.
- It does not run the linker, build the map or start the game. Green means no known problem was found, not that the map was tested.
- Command line: `py -3.12 tools\bo3_map_checker.py [<folder>] [--compile] [--json out.json] [--txt out.txt] [--list-packages]`. It ends with 0 for green, 1 for yellow, 2 for red, 3 if it could not run.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing BO3 Map Checker
> State to capture: a finished check with the banner, the check list and one finding selected
> Save as: `screenshots/bo3-map-checker-01.png`
