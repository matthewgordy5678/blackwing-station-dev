# Blackwing Round Maker
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\round_maker.pyw` · **Window:** Blackwing Round Maker · **Category:** content
**Registry:** `tools\registry\round_maker.json` · **Tests:** `tools\tests\test_round_maker.py`

## What it is for
Decides how hard the rounds are: how many zombies, how much health, how fast they run, how quickly they appear, and when dog and boss rounds come. Graphs show the result before you build.

## When to use it
- The game is too easy or too hard.
- You want rounds that feel like Black Ops 3, or your own special rounds.

## Step by step
1. Open **Blackwing Round Maker** in the Blackwing Tools folder, or click it in the Blackwing Studio sidebar under **CONTENT**.
2. Leave **Map** on all maps, or pick one map and untick **use All maps settings** to give it its own numbers.
3. Press a **Difficulty** button: Easy, BO3 Classic, Hard or Insane. This is the easiest start.
4. Change numbers on the left if you want: zombies per round, health, speed, spawn delay.
5. Look at the graph. You can switch between zombies, health, speed and spawn delay. With custom zombie numbers you can drag the points.
6. **Special rounds**: press **Dog round** or **Boss round**, or **Add** for your own. The enemies come from the Enemy Maker.
7. Press **Check**, then **Save**.
8. Tick **ON in BO7** if your rounds should be used. Without it BO7 keeps its own rounds until the dvar (game setting) `bw_rounds` is set to 1.
9. Press **Save & Build**. It takes a few minutes and writes to `D:\zm_bo7_staging\round_maker`. **Export BO3** and **Export BO2** write files for those games.

## What good output looks like
The check has no errors, and the build says the script compiled and fits in the script space.

## When it fails
- **Max alive must be 0 or 4-64:** 0 means leave it as it is. Above 56 gives a warning, because the map may run out of room for objects.
- **Spawn delay or a scale is out of range:** spawn delay is 25 to 400 %, the scales are 10 to 1000 %.
- **Entity budget warning:** too many things in the world at once. Lower the zombies alive at the same time.
- **Nothing changes in the game:** check that ON in BO7 is ticked and that the new build is really installed.

## What it does NOT do
- It does not install into BO7. The build is only staged (ready in the staging folder).
- It does not own the starting points. The Economy Maker does; the number here is only a first default.
- It does not make new enemies. Use the Enemy Maker.
- It does not test the BO2 export. BO2 is not installed here, so it is UNVERIFIED.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Round Maker
> State to capture: BO3 Classic loaded, the zombies graph and one special round in the list
> Save as: `screenshots/round-maker-01.png`
