# Blackwing Text Maker
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\text_maker.pyw` · **Window:** Blackwing Text Maker · **Category:** content
**Registry:** `tools\registry\text_maker.json`
**Source:** Registry text_maker.json.

## What it is for
Every player-facing name, description, menu / HUD label and hint — perks, heroes, guns, modes, pass, gums, relics, augments — in one searchable table with a stable id and every place it is used, so you change a text once and it changes everywhere.

## When to use it
- A name or description is wrong, misspelled, or spelled two ways in different places.
- You want to rename something and be sure every place that uses it is updated.
- You want a CSV export for translation.

## Step by step
1. Open the Text Maker.
2. Search the table for the text. Each row has a stable id and lists every place the text is used.
3. Change a text once. How it is written back depends on who owns it: maker-owned texts are edited in that maker's JSON and the maker regenerates its Lua/GSC (Perk / Augment Maker, Character Maker and Weapon Tool build paths; the tool's log still uses the old names "Perk Maker" and "Weapon Maker"); hand-written Lua/GSC text is edited in place.
4. Generated text with an unclear source is never edited — only reported. Do not force it.
5. Press Write. It backs up first, then runs the lupa + acts checks (0 GetZero), and auto-restores on failure. Undo last write is available.
6. Use the spell check (word list from Blackwing's own text plus Python's own files) and the consistency checks (one name spelled two ways; descriptions that claim what the effect kind cannot do).
7. CSV export/import is for translation work.
8. From the command line: py -3.12 tools\text_maker_core.py scan | checks | find <text> | rename <old> <new> [--dry] [--no-mentions] | undo | export <csv> | import <csv>.

## What good output looks like
A rename lands everywhere the text is used, the checks pass, and the table shows the new text with its stable id unchanged. A failed write auto-restores the old text.

## When it fails
- **A write failed and the text is back to the old version:** That is the auto-restore working. Read the named check that failed, fix the text, and write again.
- **A text is reported but cannot be edited:** It is generated text with an unclear source. The maker only reports it — find the owning maker and fix it there.
- **Write to mod needs Python 3.12 + lupa:** Any Python 3 opens the window, but Write to mod needs Python 3.12 with lupa (found automatically from the venv or py -3.12) and acts.exe for the GSC compile check.

## What it does NOT do
- It never edits generated text with an unclear source. It only reports it.
- It does not invent translations. CSV export/import is a handoff for a human translator.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Text Maker window
> State to capture: the searchable table with a text searched, its stable id and its "used by" list visible
> Save as: `screenshots/text-maker-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry text_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
