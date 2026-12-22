# Blackwing Map Budget
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\map_budget.pyw` · **Window:** Blackwing Map Budget · **Category:** maps
**Registry:** `tools\registry\map_budget.json` · **Tests:** `tools\tests\test_map_budget.py`

## What it is for
Shows how full each map is and how much you can still add. BO7 has fixed limits for scripts, objects and sounds; a map that goes over them loads badly or not at all.

## When to use it
- Before you add another mod, map pack or many props.
- A script does not load and you think there is no space left.

## Step by step
1. Open **Blackwing Map Budget** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **MAPS**.
2. Wait while it measures. Every map then has a card with bars and a green, yellow or red mark.
3. Read the bars: **Scripts** (4 MB in total), **Script slots** (64), **Entities** (objects in the world at the busiest spot; we stay under 740), **Look-alike** pieces and **Sounds** (one limit for the whole game).
4. Read the bold line at the bottom of the card. It says in plain words what you can still add.
5. To try something, click a card. In **What if** tick a mod or map pack to add it, or untick an installed mod to leave it out.
6. Press **Check (would it still fit?)**.
7. **Refresh** measures again. **As installed** counts every installed map pack instead of one at a time. **Measure unknown script sizes** is slower but more exact.

## What good output looks like
Green cards, and `STILL FITS` for your What if.

## When it fails
- **DOES NOT FIT: N script(s) would not load:** leave out a mod you do not need on this map, or use a smaller pack.
- **Entities bar is red:** remove props or look-alike pieces near the busiest spot.
- **Failed: ...:** it could not read a mod or map folder. The message says which.

## What it does NOT do
- It does not install, remove or switch off anything. It only reads, and What if is only a calculation.
- It does not measure a running game. It uses sizes, saved measurements and the newest saved live count when there is one.
- Command line: `py -3.12 tools\map_budget.py --all [--json] | --map <id> [--add DIR] [--park MOD] [--add-pack KEY]`.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Map Budget
> State to capture: several map cards, one selected, with a What if result
> Save as: `screenshots/map-budget-01.png`
