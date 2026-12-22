# GobbleGum Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\gum_maker.pyw` · **Window:** Blackwing GobbleGum Maker · **Category:** content
**Registry:** `tools\registry\gum_maker.json`
**Source:** Registry gum_maker.json.

## What it is for
Make and edit Blackwing's GobbleGums for BO7: name, description, rarity, colour, activation, duration, effect and value — only with effects a BO7 GSC really does.

## When to use it
- You want a new GobbleGum or want to change an existing one's effect, duration or value.
- You want to check that a gum's description promises only what its effect can actually do.

## Step by step
1. Open the GobbleGum Maker.
2. Set the name, description, rarity and colour.
3. Set the activation (auto / timed / rounds / uses) and the duration.
4. Pick the effect from the 17 effects a BO7 GSC really does, and set the value.
5. Read the checks: they flag descriptions that promise what the effect cannot do, and values out of range. Fix anything flagged.
6. Press Write to mod. It needs compile proof (0 GetZero), backs up, then writes zm_blackwing_gums.gsc (OFF by default) and the gum-ball icon bw_gum_<id>.png — or pick an existing picture through the Asset Browser.
7. Test in BO7 with the switch: py -3 tools\gum_core.py --test on [--key 4] [--give <gum id>] | --test off | --test status. The store file is cod25\kronos\blackwing_gums\settings.json; the dvar bw_gums wins.

## What good output looks like
Write to mod completes with 0 GetZero, the GSC is OFF by default, and the gum-ball icon exists. The test switch gives the gum in the next match.

## When it fails
- **A check flags the description:** The description promises something the chosen effect cannot do. Rewrite the description to match the real effect — do not change the effect to match the words.
- **A value is flagged out of range:** Set the value inside the range the check names.
- **Compile fails or GetZero is not 0:** Do not write. Fix the named gum and write again.

## What it does NOT do
- It does not invent effects. Only the 17 effects a BO7 GSC really does are offered.
- It does not turn gums on in normal play. The GSC is OFF by default until the test switch is on.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing GobbleGum Maker window
> State to capture: a gum being edited with its effect dropdown open and the checks area visible
> Save as: `screenshots/gobble-gum-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry gum_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
