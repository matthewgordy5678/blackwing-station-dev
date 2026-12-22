# Blackwing Character Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\character_maker.pyw` · **Window:** Blackwing Character Maker · **Category:** content
**Registry:** `tools\registry\character_maker.json`
**Source:** Registry character_maker.json.

## What it is for
Edit Blackwing's heroes — names, eras, portraits, signature perks and outfits — matched to the closest BO7 bodies and skins, with a roster, problem list and voice coverage.

## When to use it
- You are adding or editing a hero.
- You want to see which heroes have problems (missing portrait, unmatched body/skin, voice gaps) and fix them from one list.
- You want the roster as a CSV/Markdown export or a contact sheet.

## Step by step
1. Open the Character Maker.
2. Edit a hero: name, era, portrait, signature perks, outfit.
3. Check the match: every hero is matched to BO7 bodies and skins by match_heroes_to_bo7_bodies.py and match_heroes_to_bo7_skins.py.
4. Open Roster + problems. Click a problem to fix it. Use batch fixes for problems shared by many heroes.
5. Check voice coverage per BO7 event, with the sound-budget verdict next to it.
6. Press Write to mod. It backs up and runs its checks first.
7. For the roster from the command line: py -3.12 -I tools\character_roster.py validate | export | sheet | voice <op> | budget <op>.

## What good output looks like
The roster validates, the problems list is empty (or every problem has a fix applied), and voice coverage shows a sound-budget verdict per event. Exports (CSV/MD/contact sheet) match the roster.

## When it fails
- **A hero has no matching BO7 body or skin:** That is listed in Roster + problems with a click-to-fix. Pick the closest BO7 body/skin it offers — there is no BO3 model to load instead.
- **Voice coverage shows a bad sound-budget verdict:** The voice lines for that hero do not fit the sound budget. Cut lines or pick shorter ones; the budget verdict is the limit.
- **Write to mod refuses:** Read the named check failure, fix that hero's field, and write again.

## What it does NOT do
- It does not load BO3 hero models into BO7. Heroes spawn looking like the closest BO7 body/skin — that is Routes A/B. The real BO3 look still needs a supported loader.
- It does not add sound memory. Voice coverage is bounded by the sound budget.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Character Maker window
> State to capture: roster open with one hero selected, portrait, matched BO7 body/skin and voice coverage visible
> Save as: `screenshots/character-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry character_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
