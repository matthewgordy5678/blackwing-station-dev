# Trap Maker
**Status:** Final (12-01, checked against the merged tool).
**Tool:** `tools\trap_maker.pyw` (window) + `tools\trap_maker.py` (CLI + core) · **Window:** Blackwing Trap Maker · **Category:** maps
**Registry:** `tools\registry\trap_maker.json` · **Tests:** `py -3.12 -m unittest tools/tests/test_trap_maker.py`

## What it is for
Place electric, fire and spin traps on a map project, with a price, a cooldown and a duration for each one, and check that every trap stands somewhere a player can actually reach.

## When to use it
- A map needs a trap and you want it placed and checked before the trap effect is built.
- You want to move, re-price or remove a trap, or see every trap on a map in one list.

## Step by step
1. Open **Blackwing Trap Maker** (Desktop or Blackwing Tools folder).
2. Pick the map project at the top (Blackwing opens first), or use **Browse...**. Every trap already on the map is listed.
3. In **Add a trap**, pick the kind (electric / fire / spin) and type x, y, z: the **floor spot the player stands on** to buy it (BO3 frame, like perks and wall-buys). Set cost, cooldown and duration. Tick **needs power** if it should only work after the power switch.
4. Press **Add**. The validation list under the buttons updates at once. **Remove selected** deletes a trap; **Validate** checks again.
5. Press **Save copy...**. It writes `<map>_traps.json` next to the project. The project itself is never overwritten; open the copy in the Map Maker to keep it.
6. **Show GSC rows** (Target BO7) prints the machine rows the import pack will carry once the hook is merged.

## What good output looks like
Each trap shows its kind, room, position, cost, cooldown and duration, and the status line says `0 bad`. An `info` line "has no model (use point only)" is normal.

## When it fails
- **"pos is outside every room" / "inside wall"**: move the use point onto open floor in front of the trap, not on the wall-mounted prop.
- **"room ... is unreachable"**: no door, pad or open edge leads there from the start. Fix the doors first (Door & Debris Maker).
- **"requires power but the map has no power switch"**: untick needs power, or add a power switch to the map.
- **"traps ... are N units apart (< 80)"**: two use points are too close; the game serves the nearer one first.
- **"refusing to overwrite the source project"**: pick a different file name when you save.

## What it does NOT do
- A trap does **nothing in game yet**. The import-pack hook (map_import machine rows + "Trap armed" branch) is staged for main Claude in `D:\zm_bo7_staging\muse_1201\stage\trap_maker`, and even after it is merged a bought trap only arms a flag. The damage / effect thread is a separate follow-up.
- No BO3 trap rows or GSC (Target BO3 = data + validation only).
- It does not load models; a trap is a use point.

## Screenshot slot
> **[SCREENSHOT SLOT - to capture on the PC]**
> Window: Blackwing Trap Maker
> State to capture: imp_blackwing loaded, one trap of each kind added, validation list visible
> Save as: `screenshots/trap-maker-01.png`
