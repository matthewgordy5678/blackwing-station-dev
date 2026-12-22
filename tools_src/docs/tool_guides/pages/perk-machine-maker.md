# Blackwing Perk Machine Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\perk_machine_maker.pyw` · **Window:** Blackwing Perk Machine Maker · **Category:** content
**Registry:** `tools\registry\perk_machine_maker.json` · **Tests:** `tools\tests\test_perk_machine_maker.py`

## What it is for
Places perk machines on a map: where they stand, which perk they sell, the price, the look, the glow and the sound. The perks themselves are made in the Perk / Augment Maker.

## When to use it
- A map needs a new perk machine, or one stands in a bad spot.
- You want a machine that gives a random perk (Wunderfizz).

## Step by step
1. Open **Blackwing Perk Machine Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. Pick the **Map project** at the top.
3. Press **+ Perk machine** (our perks), **+ BO7 stock perk** or **+ Random perk (Wunderfizz)**.
4. On the map: click picks a machine, drag moves it, **R** or right-click turns it a quarter, the wheel zooms. The arrow shows the front.
5. On the right choose the **Perk**, the **Price** (0 = the shop price) and the **Label**. For a random machine fill in the **Random pool**; empty means every perk.
6. Optional: choose the BO7 model, glow colour, light and buy sound.
7. Press **1. Check** and fix every red line.
8. Press **2. Save**. It writes the design and the map project's perk list, with a backup in `data\perk_machines\backups`.
9. Press **3. Save & Build (BO7 -> staging)**. The result is in `D:\zm_bo7_staging\perk_machine_maker`. Tick **full import pack** only for a full imported map, not for the start room.
10. **BO3 export** writes to `D:\zm_bo7_staging\bo3_export\perk_machines\<project>`. The next button does WaW or BO1.

## What good output looks like
The check has no red lines, and after the build the staging folder has the new files.

## When it fails
- **Fix the red lines first:** the check found an error. Click 1. Check and read the list.
- **The perk is not in perks.json:** make the perk in the Perk / Augment Maker first, or pick another one.
- **Price outside 0-50000:** type a price in that range.
- **Unknown BO7 model:** pick a model from the list.
- **Not inside any room:** only a warning. Move the machine, or check that players can reach it.

## What it does NOT do
- It does not install into the game and never writes into `kronos\mods`.
- It does not add new machine models to BO7. Only models BO7 already has can be used.
- It does not sell BO7's own perk from a BO7 stock perk machine. You get our matching perk.
- It does not merge with the map project when you press **Reload from project**. It asks first, then throws the design away and reads the machines again.
- It does not test WaW or BO1 output: those games are not installed here, so it is UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Perk Machine Maker
> State to capture: a map with two machines, one selected, with its settings on the right
> Save as: `screenshots/perk-machine-maker-01.png`
