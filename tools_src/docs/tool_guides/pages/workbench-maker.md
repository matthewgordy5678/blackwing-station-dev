# Blackwing Workbench Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\workbench_maker.pyw` · **Window:** Blackwing Workbench Maker · **Category:** content
**Registry:** `tools\registry\workbench_maker.json` · **Tests:** `tools\tests\test_box_maker.py`

## What it is for
Places crafting tables on a map and decides what players can craft there: armor, plates, ammo, guns or points. In the game, tap Use for the next recipe and hold Use to craft it.

## When to use it
- A map needs a place to spend salvage (the scrap zombies drop).
- You want to change a recipe or its price.

## Step by step
1. Open **Blackwing Workbench Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. In **Workbenches** pick the **Map**. Stand on the spot in BO7 and read your position (the game setting `cg_drawViewpos 1` shows it). Type x, y, z and yaw (the direction it faces), choose a glow and press **Add**.
3. In **Recipes** click a row to change it. `kind` is the type of reward, `give` says which gun or how many, `salvage` / `rare` / `points` are the price, `max_round` is how often per round.
4. Press **Update** after a change, or **Add** for a new recipe. **Up** and **Down** set the order. **Default recipes** starts the list again.
5. Choose the **Target** and press **1. Check**.
6. For BO7: close BO7, keep **Install into the game (BO7 must be closed)** ticked, and press **2. Save & Build**. It builds and checks the script, makes a backup, saves `data\workbench.json` and installs.
7. For BO3 the script goes to `D:\zm_bo7_staging\bo3_export\workbench`. WaW and BO1 use the saved file, so save first.

## What good output looks like
`OK check: 0 errors`, then `OK  saved data\workbench.json + installed`.

## When it fails
- **no workbench placed: nothing runs in game:** add at least one table in the top list.
- **unknown gun:** `give` must be one of our gun keys, or `bo7:` followed by a BO7 gun name.
- **give must be a number:** for plates and points, type how many.
- **BO7 is running:** close BO7 and build again. With Install unticked your changes are not saved.

## What it does NOT do
- It does not craft ammo mods, field upgrades or equipment in BO7 yet. You can list them, but they are NOT WIRED (nothing happens in the game).
- It does not set how much salvage zombies drop. That is the Economy Maker.
- It does not use salvage in BO3. The price becomes points there (salvage x 10 + points), and the BO3 script has not been tested in BO3.
- It does not test WaW or BO1 output: those games are not installed here, so it is UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Workbench Maker
> State to capture: one table placed and the recipe list visible with a row selected
> Save as: `screenshots/workbench-maker-01.png`
