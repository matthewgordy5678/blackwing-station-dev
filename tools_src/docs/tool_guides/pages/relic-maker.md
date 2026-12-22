# Relic Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\relic_maker.pyw` · **Window:** Blackwing Relic Maker · **Category:** content
**Registry:** `tools\registry\relic_maker.json`
**Source:** Registry relic_maker.json.

## What it is for
Make and edit relics — difficulty modifiers you equip — with a name, map, tier, unlock, effect, icon and video note, written to an OFF-by-default GSC with a BO7 Settings picker row.

Relic difficulty is color-coded throughout the maker: easy is green, medium is yellow, and hard is red. Portal-trial classes map to those three bands; the tool displays this as guidance and does not change a relic's effect or gameplay tier.

## When to use it
- You want a new relic or want to change a relic's tier, unlock or effect.
- You want to test a relic in BO7.

## Step by step
1. Open the Relic Maker.
2. Set the relic: name, map, tier, unlock (a challenge or an EE step), effect, icon, video note.
3. Press Write to mod. It writes the OFF-by-default zm_blackwing_relics.gsc and the BO7 Settings picker rows. Data lives in data\relics\relics.json.
4. Test in BO7 with the switch: py -3.12 tools\relic_maker_core.py on|off|status. The store file is cod25/kronos/blackwing_relics/settings.json; the dvar bw_relics wins.

## The BO7 relic page (12-02)
- **Portal trials...** the 66 relics of BO7's own maps: name, what it does, the trial, how many, the picture. A relic stays a ? in the game until its trial is done.
- **Tier rewards...** what every 3 relic points give, tier 4 and up. Add, change, move or remove them.
- **See the relic page** the real page, drawn without BO7. Click it like in the game.
- **Works?** (column and filter) Yes = its script is in the mod. Not yet = no script. Needs map = that map is not in BO7 yet.
- **Save and put in the game** in both windows makes a backup, installs and runs the checks. BO7 must be closed.

## What good output looks like
The relic appears in the BO7 Settings picker, the GSC is OFF by default, and the test switch turns it on for the next match.

## When it fails
- **The relic does not appear in the picker:** Check the write completed — the picker rows are written by Write to mod, not by the switch.
- **The relic does not work in the match:** The GSC is OFF by default. Check the relic test switch (or dvar bw_relics) is on, and turn it off again after testing.

## What it does NOT do
- It does not turn relics on in normal play. The GSC is OFF by default until the test switch is on.
- It does not load models. Relics are difficulty modifiers — data and GSC, not imported assets.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Relic Maker window
> State to capture: a relic being edited with its tier, unlock and effect fields visible
> Save as: `screenshots/relic-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry relic_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
