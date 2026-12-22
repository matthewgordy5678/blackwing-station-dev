# Kronos Merge Tool
**Status:** Final (12-22, tested with real zips on a copy of the game).
**Tool:** `tools\kronos_merge.pyw` · **Window:** Kronos Merge Tool · **Category:** content
**Registry:** `tools\registry\kronos_merge.json`

## What it is for
Somebody sends you a Kronos mod. Drop it on the window (or on the desktop icon) and it goes into your game and is switched on.

## Step by step
1. Close BO7.
2. Drop the .zip, .7z, .rar or folder on the window, or press **Pick a file**.
3. A clean mod goes in at once. If it would replace something you have, or clash with another mod, the tool tells you what and asks first.
4. Start BO7.
5. Do not like it? **History > Undo** puts everything back the way it was.

**My tools** shows whether what each of your tools makes is really in the game. **Put everything in** writes your newest scripts and switches on what fits. What does not fit stays off, and the reason is on its line.

**My mods** shows everything in your mods folder, with a switch for each.

## What it checks
- Real mod inside (a folder with `mod.json`), the right file names, and that the map can still hold it (64 scripts, 14 model packs, 8,100,000 points).
- The same file or script in two mods: you see which one would win.
- Programs and install scripts are never run and never copied. The loader (Stock Mod Zones, Base Fixes) is never replaced from a file somebody sent.

## What it does NOT do
- It cannot promise that a mod is good or works in a match. It only checks the files.
- A 3D model or a sound is not a mod. For guns use **Convert** in the Blackwing Weapon Tool.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Kronos Merge Tool
> State to capture: a mod that was just added
> Save as: `screenshots/kronos-merge-01.png`
