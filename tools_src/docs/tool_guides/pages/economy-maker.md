# Blackwing Economy Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\economy_maker.pyw` · **Window:** Blackwing Economy Maker · **Category:** content
**Registry:** `tools\registry\economy_maker.json` · **Tests:** `tools\tests\test_box_maker.py`

## What it is for
Sets how players earn POINTS and SALVAGE (crafting scrap dropped by zombies): starting points, bonuses per kill and round, drop chances and carry limits. The Weapon Tool and the Workbench Maker use the same numbers.

## When to use it
- Players get rich too fast, or can never afford anything.
- One map should pay more or less than the others.

## Step by step
1. Open **Blackwing Economy Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. Leave **Values for** on All maps, or pick one map to change numbers for that map only.
3. Type new values on the left and press Enter. The small **x** puts a value back. Lines marked `[BO3 / preview only]` do nothing in BO7.
4. Look at the **Economy preview** on the right: what a player has by round 5, 10 and 20, next to the door, perk, box and upgrade prices. Change **players** for co-op.
5. Choose the **Target** and press **1. Check**.
6. For BO7: close BO7, keep **Install into the game (BO7 must be closed)** ticked, and press **2. Save & Build**. It builds and checks the script, makes a backup, saves `data\economy.json` and installs.
7. For BO3 the script goes to `D:\zm_bo7_staging\bo3_export\economy`. WaW and BO1 use the saved file, so save first.

## What good output looks like
`OK check: 0 errors`, then `OK  saved data\economy.json + installed`.

## When it fails
- **salvage per drop least > most:** make the lowest drop smaller than the highest one.
- **BO7 is running: nothing can be installed now:** close BO7 and press Save & Build again. If you answer Yes, it only builds and checks.
- **Changes are not saved:** with Install unticked, only a test build is made and `economy.json` is NOT saved. Tick Install to keep your numbers.
- **is locked by:** another tool is editing the same file. Wait and try again.

## What it does NOT do
- It does not change the Essence BO7 itself gives for hits, kills and doors. Our points come on top.
- It does not use BO7's own Salvage counter. Ours is a separate one.
- It does not add salvage crates or change the length of double points in BO7 (no working game call is known).
- It does not test WaW or BO1 output: those games are not installed here, so it is UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Economy Maker
> State to capture: All maps values on the left, the preview filled in on the right
> Save as: `screenshots/economy-maker-01.png`
