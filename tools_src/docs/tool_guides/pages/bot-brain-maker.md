# Blackwing Bot Brain Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\bot_brain_maker.pyw` · **Window:** Blackwing Bot Brain Maker · **Category:** content
**Registry:** `tools\registry\bot_brain_maker.json`
**Source:** Registry bot_brain_maker.json.

## What it is for
Make the computer teammates smarter with BO3-style brains: difficulty profiles, per-bot heroes, perk buy order, chat lines and a CPU budget.

## When to use it
- Bots feel too robotic, too easy, or too hard and you want to tune how they play.
- You want a different profile or hero for a specific bot, or a different perk buy order.
- You want to see how the bots did in the last match.

## Step by step
1. Open the Bot Brain Maker.
2. Pick a profile: Rookie, Veteran, Elite, or Custom — with a humanness setting.
3. Set a per-computer profile and hero for each of the 71 bots, the perk buy order, chat lines, and the CPU budget.
4. Press Write to mod. It writes data\bots\brain.json and the bot-brain GSC (cod25\kronos\mods\blackwing_menu\scripts\zm_blackwing_botbrain.gsc), with a compile check.
5. Use the Test in BO7 switch to try it in a match: py -3 tools\bot_brain_core.py switch on|off|status (add --looks for the looks switch).
6. After a match, open Results from the last match to see how the bots did.

## What good output looks like
Write to mod completes with the compile check passed, the switch turns the brain on for the next match, and the last-match results show bot behaviour.

## When it fails
- **Compile check cannot run:** The compile check needs acts.exe. Without it the check cannot run — install acts.exe or accept that the GSC was written unchecked.
- **A bot's hero or profile does not take effect:** Check the switch status (switch status). The brain only runs when its switch is on, and per-bot settings only apply to the bot they were set for.

## What it does NOT do
- It does not change what a hero looks like by itself — hero looks are the Character Maker's skins/bodies matching, not the bot brain.
- It does not load BO3 models into BO7. Bot heroes use BO7 bodies and skins.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Bot Brain Maker window
> State to capture: a profile selected with humanness set, and one bot's hero and perk buy order visible
> Save as: `screenshots/bot-brain-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry bot_brain_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
