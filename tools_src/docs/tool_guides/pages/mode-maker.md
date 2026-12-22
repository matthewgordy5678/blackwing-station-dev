# Blackwing Mode Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\mode_maker.pyw` · **Window:** Blackwing Mode Maker · **Category:** content
**Registry:** `tools\registry\mode_maker.json`
**Source:** Registry mode_maker.json.

## What it is for
Add and edit the game modes on BO7's Zombies Select Match page — name, text, picture and rules — plus rule sets built from blocks (economy, shop, boss waves, pick-1-of-3, meta) with a round-by-round preview.

## When to use it
- You want a new game mode on the Select Match page.
- You want a new way to play from rule-set blocks, with a preview of how each round plays out.
- You want to test a mode in the next match.

## Step by step
1. Open the Mode Maker.
2. Edit a mode: name, text, picture, and rules — rounds, weapons, points, win / lose, enemies, timers.
3. Use the New mode wizard for a fresh mode: Gun Gauntlet, Purge, Hero Assault, custom, or a copy of an existing mode.
4. Open the RULE SETS tab to build a way to play from blocks, saved as data (data\modes\rulesets.json): ECONOMY (points / ammo / counter), SHOP (F7 MODE SHOP rows), BOSS WAVES (Enemy Maker bosses, wave rules, out of ammo = down), PICK 1 OF 3, META (kept between matches). Example: Bullet Bank.
5. Run the checks and the round-by-round preview. The checks flag rules no GSC can do yet.
6. Press Write to mod: backup, lupa + acts checks, Drive zip. Or Write STAGED mod, which stages to D:\zm_bo7_staging\mode_maker.
7. Test in BO7: the next match plays with that mode. The switch is modetest (store file kronos\blackwing_modetest\settings.json), run as modetest_switch.py on --last | off | status.
8. From the command line: py -3.12 tools\mode_blocks.py check | preview <id> [--rounds N] | example | stage [--out <dir>].

## What good output looks like
The mode appears on the Select Match page with its name, text and picture, the round-by-round preview matches the rules, and the staged mod is written with its checks passed.

## When it fails
- **A check flags a rule no GSC can do yet:** Change the rule. The maker will not write a rule the game cannot run.
- **The mode does not appear on Select Match:** Check the write completed and the modetest switch is on for the test match. The mode only plays when its switch is on.
- **The switch is still on at release time:** modetest must be off for a release. Turn it off and run the release check.

## What it does NOT do
- It does not invent rules GSC cannot run. The checks exist to stop exactly that.
- It does not load models. Modes are rules, text and pictures on the Select Match page.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Mode Maker window
> State to capture: a mode with its rules filled in and the RULE SETS tab showing a round-by-round preview
> Save as: `screenshots/mode-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry mode_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
