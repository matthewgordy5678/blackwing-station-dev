# Blackwing EE Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\ee_maker.pyw` · **Window:** Blackwing EE Maker · **Category:** maps
**Registry:** `tools\registry\ee_maker.json`
**Source:** Registry ee_maker.json.

## What it is for
Build Easter eggs and boss fights for BO7 maps without writing code: a step list with an editor per step, placed on a top-down map view over the BO7 navmesh, plus a Boss tab.

## When to use it
- You want an Easter egg on a map: a chain of steps a player follows in a match.
- You want a boss fight: a BO7 AI type with health per player, phases, abilities, adds, an arena and a lockdown.
- You want to port the BO3 Harvest quest or the Blackwing Director.

## Step by step
1. Open the EE Maker.
2. Build the step list. Each step has an editor for its type: shoot, interact, kill N in an area, collect, survive, reach round, auto, or boss.
3. Place each step on the top-down map view, which sits on the BO7 navmesh.
4. Open the Boss tab for a boss step: pick the BO7 AI type, health per player, phases with abilities and adds, and the arena + lockdown.
5. Run the checks: every step must be reachable, and on the navmesh.
6. Press Write to mod. It runs the acts compile, counts GetZero (must be 0), runs the built-in audit, and backs up first. It writes cod25\kronos\mods\blackwing_menu\scripts\zm_blackwing_ee_data.gsc and kronos\blackwing_ee\<map>.json.
7. To test: use Test in BO7. It switches the EE test on, and the next match runs the map's Easter egg from step 1 with debug markers. The runner (zm_blackwing_ee_runner.gsc) stays OFF unless the switch or the dvar bw_ee 1 is set.
8. From the command line: py -3 tools\ee_core.py check | compile | write | port-harvest | port-director.

## What good output looks like
All checks pass, the compile reports 0 GetZero, and the data GSC + map JSON are written with a backup. In the test match, debug markers show each step in order.

## When it fails
- **A step is flagged unreachable:** Move it on the map view until it sits on the navmesh and can be reached from the start. The check names the step.
- **Compile fails or GetZero is not 0:** Do not write. Read the named error, fix that step, and compile again.
- **The EE does not run in the match:** The runner is OFF by default. Check the eetest switch (or dvar bw_ee 1) is on — and remember the switch must be off again for a release.

## What it does NOT do
- It does not run an Easter egg in a normal match by itself. The runner stays OFF unless the test switch is on.
- It does not load BO3 models into BO7. Bosses use BO7 AI types; the ported Harvest quest and Director are step data, not imported models.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing EE Maker window
> State to capture: step list with several steps, the top-down map view showing placed steps on the navmesh, and the Boss tab visible in a second shot
> Save as: `screenshots/ee-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry ee_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
