# Blackwing Change Guard
**Status:** Final (12-02).
**Tool:** `tools\change_guard.pyw` · **Window:** Blackwing Change Guard · **Category:** release
**Registry:** `tools\registry\change_guard.json` · **Tests:** `tools\tests\test_change_guard.py`

## What it is for
Finished work has been lost because an older copy of a file was put over it. This tool notices that. It keeps snapshots (small saved copies) of our tools, guides, data and mod scripts.

## Step by step
1. Open it. It checks by itself and shows one big line: **Nothing is lost**, or how many things may be lost.
2. Click a red row. Below you see what changed: red lines are gone, green lines are new.
3. If the old version was right, press **Put this file back...** and pick a version. The file as it is now is backed up first.
4. When you finish something important, press **Save snapshot**.
5. **Guard text in this file...**: type a piece of text that must always stay in the file. It turns red as soon as that text is gone.

Blackwing Studio also checks when it opens, and saves a snapshot if the last one is more than 4 hours old. It does not save one while something is red.

## What the colours mean
- **LOST (red):** a file is gone, went back to an older version, or a guarded text is missing.
- **LOOK AT (yellow):** a file lost many more lines than it gained. Often fine, but look.
- **changed / new:** normal work.

## What it does NOT do
- It does not know if a change is good, only that it happened.
- It does not save pictures, sounds, exes or files over 12 MB. Use the Backup Manager for those.
- It will not put a mod file back while BO7 is running, or a file another session is editing.
- Command line: `py -3.12 tools\change_guard.py check`. It ends with 1 if something is lost.
