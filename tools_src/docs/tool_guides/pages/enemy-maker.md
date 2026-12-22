# Blackwing Enemy Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\enemy_maker.pyw` · **Window:** Blackwing Enemy Maker · **Category:** content
**Registry:** `tools\registry\enemy_maker.json`
**Source:** Registry enemy_maker.json.

## What it is for
Make Blackwing's zombie types and special enemies from BO7's own AI: health, speed, damage, abilities, spawn weights, the round plan and special rounds — plus the BO3 Star Wars zombie looks on BO7 bodies.

## When to use it
- You want a new zombie type or a special enemy with its own health, speed and ability.
- You want a special round (Purge Protocol with the Tactical Droid, Ravager Night).
- You want the BO3 Star Wars zombies to appear, on BO7 bodies, on a map.

## Step by step
1. Open the Enemy Maker.
2. Define each zombie type: health per round, speed mix by round, damage, ability, spawn weight, max alive, points / drop, glow FX.
3. Set the round plan and any special rounds.
4. Open the ZOMBIE LOOKS tab for the Star Wars looks: pick the zombie skins per look and per map, the percentage of zombies, the start round, and helmets. **My own characters** (12-22) puts the characters from your own packs on the zombies; the window says on how many maps they load. The [Character Studio](character-studio.md) does the same with one button.
5. Press Write to mod. It writes gsc_src\zm_blackwing_enemies.gsc (OFF by default) after the acts compile and a 0 GetZero count, then runs gsc_bundle.py install — the GSC is bundled into scripts\zm_bwb_makers2.gsc.
6. Test in BO7 with the switches: enemies on/off via kronos\blackwing_enemies\settings.json or dvar bw_enemies 1; zombie looks via kronos\blackwing_sw_zombies\settings.json or dvar bw_sw_zombies 1.
7. From the command line: py -3 tools\enemy_build.py check | build [--apply] | switch on|off|status | swz on [--pct N]|off|status|map [--map M] | preview [--rounds N] [--harvest] | restore.

## What good output looks like
The build passes its checks, the GSC is bundled, and after the match the state files exist: kronos\blackwing_enemies_out\state.json and kronos\blackwing_sw_zombies_out\state.json.

## When it fails
- **A look is refused:** Only bodies the map loads are allowed, no shirtless or boss rigs, and never on Harvest Feast. Pick a body the map actually loads.
- **Packing fails or takes too long:** the old script comes back by itself; "Undo" also packs again. BO7 must be closed for both.
- **Compile fails or GetZero is not 0:** Do not write. Fix the named enemy or look and build again.
- **Enemies do not change in the match:** The GSC is OFF by default. Check the enemies switch (or dvar bw_enemies 1) and, for looks, the sw_zombies switch (or dvar bw_sw_zombies 1).

## What it does NOT do
- It does not add new BO7 AI types. Every enemy is built from BO7's own AI.
- It does not put a character on a map where its pack is not loaded; there the zombies keep BO7 bodies with zombie skins.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Enemy Maker window
> State to capture: an enemy type's stats filled in and the ZOMBIE LOOKS tab showing a look with its percentage and start round
> Save as: `screenshots/enemy-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry enemy_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
