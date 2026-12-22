# HUD Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\hud_maker.pyw` · **Window:** Blackwing HUD Maker · **Category:** content
**Registry:** `tools\registry\hud_maker.json`
**Source:** Registry hud_maker.json.

## What it is for
Move and restyle Blackwing's BO7 HUD pieces — the zombie counter BO3 block with theme boxes, the perk row and the TEST MODE tag — on a real match screenshot, with BO7's own HUD shown as no-go zones.

## When to use it
- A HUD piece sits in the wrong place or looks wrong in a match.
- You want to restyle the zombie counter, the perk row or the TEST MODE tag.

## Step by step
1. Open the HUD Maker.
2. Load a real match screenshot. BO7's own HUD is shown on it as no-go zones — do not place Blackwing pieces over them.
3. Drag the zombie counter BO3 block and theme boxes, the perk row, or the TEST MODE tag to where they belong.
4. Press Write to mod. It changes only the defaults and values, and only after the lupa check, the mock-LUI check and the GSC compile check — and after a backup.

## What good output looks like
Write to mod completes, the checks pass, a backup exists, and the next match shows the pieces where you put them.

## When it fails
- **A lupa, mock-LUI or GSC check fails:** Do not write. The check names the piece — fix its position or value and check again.
- **A piece will not move where you want it:** It is probably inside a no-go zone: BO7's own HUD. Move it clear of the no-go zones.

## What it does NOT do
- It does not move BO7's own HUD. BO7's HUD is shown as no-go zones for exactly that reason.
- It does not load models or change gameplay. It only changes HUD defaults and values.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing HUD Maker window
> State to capture: a real match screenshot loaded, a HUD piece being dragged, BO7's own HUD shown as no-go zones
> Save as: `screenshots/hud-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry hud_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
