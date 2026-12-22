# BO3 Project Fixes (CLI)
**Status:** Final (12-02, written from the registry entry and the tool's own code; not clicked through in the window).
**Tool:** `tools\bo3_project_fixes.py` · **Window:** none (command line) · **Category:** maps
**Registry:** `tools\registry\bo3_project_fixes.json` · **Tests:** `tools\tests\test_bo3_project_fixes.py`

## What it is for
Repairs three common problems in a Black Ops 3 project: pictures that are too big, files that moved, and a sound list that is nearly full. It shows a plan first and makes a checked backup before it changes anything.

## When to use it
- The BO3 Map Checker found very large pictures or missing files.
- One sound list is nearly full and you want it split in two.

## Step by step
1. Open a terminal in the workbench folder. This tool has no window and no .exe; you type the command.
2. Too-big pictures, plan only: `py -3.12 tools\bo3_project_fixes.py resize-textures <project> --target bo3 --textures <picture1> <picture2>`. Pictures with `hero` in the name become 4096, all others 2048.
3. Missing files, list only: `... missing-files <project> --target bo3 --checker-report <report>`.
4. Sound list, plan only: `... split-sounds <project> --target bo3 --sound-list <list.csv>`. It makes `<list>_part_a` and `<list>_part_b`.
5. Read the reports in the `bo3_project_fixes_out` folder (made in the folder you are in; change it with `--out`).
6. Happy with the plan? Run the same command again with `--write`. For missing files also add `--apply-relink`.
7. `fix-all` does the three in that order. A step with nothing to do is skipped.
8. To undo: `... restore <backup_manifest.json>`. Backups are in `<project>\backups\` unless you gave `--backup-dir`.

## What good output looks like
The last line says `WROTE` and how many files changed; before that, a plan run says `DRY RUN` or `LIST ONLY`. Exit code 0 is fine, 1 means something is still missing or the input was bad, 2 means it refused.

## When it fails
- **no textures given:** name the pictures with `--textures`. The fixer does not read the JSON findings of the Map Checker, and it understands only some lines of its text report.
- **SPLIT_WOULD_BREAK_REFERENCE:** another file loads the sound list by its name. Change that file first, or keep one list.
- **ambiguous:** two or more files have the same name. The tool never chooses; you must.
- **BACKUP_VERIFY_FAILED:** the backup copy did not match, so nothing was changed. Check the free disk space.

## What it does NOT do
- It does not invent missing files. A file that is really gone stays listed as missing.
- It does not resize DDS pictures.
- It does not know BO3's real limits: the 4096 picture size and the size of a sound list are UNPROVEN. Give the number from your own Mod Tools with `--max-tex` or `--max-per-list`.
- It does not assume BO3: without `--target bo3` it uses the BO7 rules (2048 at most).

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: a resize-textures plan (DRY RUN) with its summary line
> Save as: `screenshots/bo3-project-fixes-01.png`
