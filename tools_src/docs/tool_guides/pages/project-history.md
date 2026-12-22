# Project History (CLI)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\project_history.py` · **Window:** Command line only — no window · **Category:** maps
**Registry:** `tools\registry\project_history.json`
**Source:** Registry project_history.json + tools\project_history.py docstring.

## What it is for
Versioned backups of Map Maker projects in data\maps_history (gzip + index): snapshot, list, diff, restore with a dry run first, prune, and watch.

## When to use it
- You want to see what changed in a map project, or put back an earlier version.
- You want an automatic safety net: the Map Maker snapshots on every save, and this tool reads those snapshots.

## Step by step
1. Open a terminal in the workbench folder (`C:\BO7 Kronos\blackwing_bo7_prototype`).
2. Snapshot now: py -3.12 tools\project_history.py snapshot harvest [--reason "..."] [--author Kilo]. It does nothing when nothing changed since the newest snapshot (same SHA-256) — that is normal, not an error.
3. List versions: py -3.12 tools\project_history.py list harvest — newest first.
4. See what changed: py -3.12 tools\project_history.py diff harvest <version_id|latest>.
5. Restore: py -3.12 tools\project_history.py restore harvest <version_id> — a dry run unless you add --apply. A real restore snapshots the current file first, with the reason "before restore of <id>".
6. Prune old versions: py -3.12 tools\project_history.py prune [harvest] [--keep-last 50] [--keep-daily 30] [--dry-run]. It keeps the newest 50 plus the newest version of each of the last 30 days.
7. Watch a folder: py -3.12 tools\project_history.py watch [--interval 5] [--author unknown] — it polls *.json and snapshots every project that changed on disk, whoever changed it.
8. List all projects with history: py -3.12 tools\project_history.py projects.
9. Snapshots live in data\maps_history\<key>\ as <UTC stamp>_<author>.json.gz with an index.json — OUTSIDE data\maps, so no tool mistakes them for projects. The Map Maker also has a History window.

## What good output looks like
list shows versions newest first with stamp, author, size and room/wall/door counts. A restore dry run shows exactly what would change. A real restore leaves a "before restore" snapshot behind it.

## When it fails
- **snapshot does nothing:** Nothing changed since the newest snapshot (same SHA-256). That is the tool telling you there is nothing new to save.
- **restore changed nothing:** You forgot --apply. Without it, restore is a dry run by design.
- **diff names a version you cannot find:** Use the version id from list (or latest, or a unique id prefix). The id is the stamp + author from the snapshot file name.

## What it does NOT do
- It does not edit the live project on a dry run. Only --apply writes anything back.
- It does not keep snapshots inside data\maps — history copies live outside it, so no tool mistakes them for projects.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: py -3.12 tools\project_history.py list harvest output showing versions newest first with stamps, authors and counts
> Save as: `screenshots/project-history-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry project_history.json + tools\project_history.py docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
