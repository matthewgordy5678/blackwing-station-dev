# Blackwing Cross-Game Porter
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\cross_porter.pyw` · **Window:** Blackwing Cross-Game Porter · **Category:** maps
**Registry:** `tools\registry\cross_porter.json` · **Tests:** `tools\tests\test_cross_porter.py`

## What it is for
Move a CHARACTER or a WEAPON from one Call of Duty to another, using files you already have on disk. It renames the bones, resizes the pictures, converts the gun's numbers and writes a report of what still needs hand work.

## When to use it
- You have a model for one game and want it in another game's Mod Tools.
- You want to know first whether a pair of games works at all.

## Step by step
1. Open **Blackwing Cross-Game Porter** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **MAPS**.
2. Choose **Character** or **Weapon**, then **From** and **To**. The blue line says FULL, PARTIAL or MAPPED and why. *Mapped* means: the new game cannot load the model, so the nearest one it already has is used.
3. Press **Support table** to see every pair in the log.
4. Type a **Name**.
5. Character: pick the **Body model** (needed), and the head and viewhands if you have them. Weapon: pick the view model (first person), world model (third person) and the stats file.
6. Leave **Licence** on `auto` unless you know better. **Hint words** help to find the nearest model.
7. Press **Port**. The report appears in the log, and **Open folder** shows the files in `D:\zm_bo7_staging\ports\<name>_<from>_to_<to>\`.
8. Read `README.txt` there: it lists what was converted, what was swapped for something similar, and what you still do by hand.

## What good output looks like
The log ends with the README text, and the folder holds `README.txt` and `port_report.json` next to the converted files.

## When it fails
- **pick the body model:** a character needs at least a body file or folder.
- **no model file ... in:** the folder has no model the tool can read. Pick the file itself.
- **is not a target: online anti-cheat game:** BO4, Cold War, Vanguard, MW2019 and later, and BO6 can only be used as the FROM game.
- **stats file not understood:** give a JSON file, a weapon file or a BO3 GDT (the Mod Tools' asset list).

## What it does NOT do
- It does not take files out of a game and does not download anything.
- It does not load new models into BO7, BO2, MW2 or MW3. You get the nearest existing body or gun.
- It does not convert gun animations and sounds: they are pointed at a similar stock gun.
- It does not write into a game, into `kronos\mods` or into the BO3 project.
- It does not keep an older result: porting the same name between the same games again replaces that folder.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Cross-Game Porter
> State to capture: a character pair chosen, the blue support line visible, report in the log
> Save as: `screenshots/cross-game-porter-01.png`
