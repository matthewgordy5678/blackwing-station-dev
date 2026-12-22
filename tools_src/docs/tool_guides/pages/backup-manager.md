# Blackwing Backup Manager
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\backup_manager.pyw` · **Window:** Blackwing Backup Manager · **Category:** release
**Registry:** `tools\registry\backup_manager.json`
**Source:** Registry backup_manager.json + tools\backup_manager.pyw docstring.

## What it is for
See every backup, see what changed since it was made, and undo by restoring selected files — with the current versions backed up first, so a restore can itself be undone.

## When to use it
- Something broke after a write to the mod and you want to put files back the way they were.
- You want to see what changed in a file since its backup, before you decide to restore it.
- You want to clean up old backups — only ever after you confirm twice, never automatically.

## Step by step
1. Double-click the Backup Manager (or run py -3 tools\backup_manager.pyw).
2. Left: every folder in the backups folder (Settings > Paths), with time, label, file count and size. Total size is at the top.
3. Right: the files inside the selected backup, where each one goes back to, and how it compares with the file there now. Click a file to see the text diff (Lua / GSC / JSON / Python / Markdown / text).
4. To restore: use "Restore selected files...". It asks first, and backs up the current versions before writing, so the restore can be undone — the undo backup shows up at the top of the list.
5. To try a restore safely first, use "Restore to a test folder..." — it writes under a folder you pick instead of the live mod.
6. Old hand-made backups: where a file came from is a GUESS (shown in orange). Pick the place first with "Choose where it goes..." — a guess is never restored until you picked or accepted it.
7. To clean up: "Clean up..." lists backups older than N days and deletes them only after you say Yes. Never automatic.

## What good output looks like
The restore finishes, the restored files match the backup, and a new undo backup appears at the top of the list. A dry-run restore shows what would change before anything is written. A real restore only happens after you type RESTORE.

## When it fails
- **A file's destination shows as a GUESS in orange:** That is an old hand-made backup with no manifest. Pick the destination with "Choose where it goes..." before restoring. A guess is never restored until you picked or accepted it.
- **You are not sure a restore is safe:** Use "Restore to a test folder..." first and inspect the result there.
- **A backup is missing:** Check Settings > Paths — the manager only looks in the backups folder set there. What is live now: Kronos mods / Assets\Audio items, mods.json state, and matching backups.

## What it does NOT do
- It never starts or touches the game.
- It never deletes old backups on its own. Clean-up only happens after you confirm twice.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing Backup Manager window
> State to capture: a backup selected on the left, its files on the right, one file clicked so its text diff is visible
> Save as: `screenshots/backup-manager-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry backup_manager.json + tools\backup_manager.pyw docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
