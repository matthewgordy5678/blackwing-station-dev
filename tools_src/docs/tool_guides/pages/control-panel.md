# Blackwing Control Panel
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\blackwing_control_panel.pyw` · **Window:** Blackwing Control Panel · **Category:** test
**Registry:** `tools\registry\control_panel.json`
**Source:** Registry control_panel.json + tools\blackwing_control_panel.pyw docstring.

## What it is for
Every test switch in one place, with ON / OFF, plus the release check, last test results and the game log folder.

## When to use it
- You want to turn a test switch on or off before a match (Test Mode, Self-test, Perk test, Wall test, Harvest pack, Mode test, EE test, Relic test, Weapon test).
- You want to check the release check or look at the last test results and the game logs.

## Step by step
1. Double-click the Control Panel. It opens Blackwing Studio on its Switches page.
2. Find the switch you need in the list. Every switch has ON / OFF.
3. Turn on only the switch for the test you are about to run. Turn it off again afterwards — several switches must be off for a release.
4. Use the release check on the same page before a release, and the last test results / game log folder links to see what happened last time.

## What good output looks like
The switch you toggled shows its new state, and the next match behaves accordingly. The release check lists what is still on.

## When it fails
- **A switch does not seem to stick:** Each switch is a small settings file owned by its own tool. Check that tool's switch status command (for example the EE Maker's eetest status) — the Control Panel only flips the same setting.
- **A test does not run in the match:** Check that its switch is actually ON and that no other test switch is fighting it. Only run one test at a time.

## What it does NOT do
- It does not touch a running game. Switches are files and settings, flipped while BO7 is closed.
- It does not run a test by itself — it only arms the switch. You still start the match.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Studio window on the Switches page
> State to capture: the full switch list visible with Test Mode, Self-test, Perk test, Wall test, Harvest pack, Mode test, EE test, Relic test and Weapon test shown
> Save as: `screenshots/control-panel-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry control_panel.json + tools\blackwing_control_panel.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
