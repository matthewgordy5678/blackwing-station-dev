# Blackwing Battle Pass Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\battlepass_maker.pyw` · **Window:** Blackwing Battle Pass Maker · **Category:** content
**Registry:** `tools\registry\battlepass_maker.json`
**Source:** Registry battlepass_maker.json.

## What it is for
Edit the BLACKWING PASS: tiers, hero cards, titles, Essence and free perks, with rarity, XP and seasons, and a page preview.

## When to use it
- You are building or changing a season of the Blackwing Pass.
- You want to move a reward between tiers, change a tier's rarity or XP, or preview a pass page before writing it.

## Step by step
1. Open the Battle Pass Maker.
2. Edit tiers (30+, up to 60). Drag and drop hero cards, titles, Essence and free perks between tiers.
3. Set rarity and XP for each tier, and the season the pass belongs to.
4. Check the page preview to see the pass the way a player will see it.
5. Press Write to mod. It checks, backs up, then writes the pass Lua and the GSC block.

## What good output looks like
Write to mod completes, the pass Lua and GSC block are written, and a backup exists. The preview matches what you edited.

## When it fails
- **GSC compile check skipped with a note:** acts.exe is missing. The check is skipped with a note rather than failing. Install acts.exe (or use the exe, which carries what it needs) if you want the compile check to run.
- **Write to mod refuses:** Read the named check failure first — fix the tier or reward it names, then write again. The backup is made before the write, so a failed write does not leave a half-written pass.

## What it does NOT do
- Nothing is locked behind the pass. The maker edits rewards and presentation only.
- It does not load BO3 models into BO7 — pass rewards are cards, titles, Essence and perks, not imported models.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Battle Pass Maker window
> State to capture: tier list with rewards dragged into place and the page preview visible
> Save as: `screenshots/battlepass-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry battlepass_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
