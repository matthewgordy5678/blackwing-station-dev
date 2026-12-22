# Blackwing Character Studio
**Tool:** `tools\bw_character_studio.pyw` · **Registry:** `tools\registry\character_studio.json` · **Added:** 2026-12-22
**Status:** tested offline (settings, script, compile, link check, write and undo on a copy). Not yet confirmed in a BO7 match.

## What it is for
Operators and zombies in one window: put your own characters on the zombies, see what is ready, and open every character tool as a page.

## Step by step
1. Close BO7.
2. Open Blackwing Character Studio. The **Start** page lists what is ready. A red line (Stop) must be solved first.
3. **My characters:** gold = the zombies wear it. Click the button on a tile to change that.
4. Back on **Start**, press **Put them into the game**. It checks, compiles, makes a backup, writes the zombie script, packs the scripts and switches the looks on. This takes one to six minutes.
5. Play a map on which the characters load: Ashes of the Damned, Astra Malorum, Paradox Junction or Rex Infernus.
6. Open the Studio again: **Last match** says, from the game's own log, whether the script ran.

## If something goes wrong
- **Undo the last write** puts the script from before back into the game.
- **Zombies: characters off** keeps your choices and gives the zombies their BO7 bodies back.
- **"Something still stops it":** the red line says what. If it names a script file of another mod, take that mod out with its own remove program.
- A failed pack puts the old script back by itself.

## What it does NOT do
- It does not start BO7 and does not change anything while BO7 runs.
- It does not add characters to maps on which the character pack is not loaded.
- Star Wars characters never go on Harvest Feast.

## The tools inside
Character Maker, Voice Maker, Cross-Game Porter, Ready or Not, Enemy Maker, Round Maker, Class Maker, Class Page Maker, Bot Brain. Each is still its own program and can be started alone.
