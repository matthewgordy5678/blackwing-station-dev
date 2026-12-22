# Edit Locks (CLI)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\edit_lock.py` · **Window:** Command line only — no window · **Category:** release
**Registry:** `tools\registry\edit_lock.json`
**Source:** Registry edit_lock.json + tools\edit_lock.py docstring.

## What it is for
Cooperative edit locks so several AIs and tools never edit the same file at the same time.

## When to use it
- Before you (or an AI helper) edit a shared tool or project file.
- You want to know who is editing a file right now, or clear a lock whose owner is long gone.
- The Map Maker has a project open — it locks that project as 'map_maker'.

## Step by step
1. Open a terminal in the workbench folder (`C:\BO7 Kronos\blackwing_bo7_prototype`).
2. Check first: py -3.12 tools\edit_lock.py status — lists every live lock.
3. Before editing: py -3.12 tools\edit_lock.py acquire <file> --owner <your name> — for example --owner Kilo. A lock lasts 30 minutes by default (ttl 1800 seconds); add --ttl to change it, --wait to keep retrying, --note to say why.
4. When you are done: py -3.12 tools\edit_lock.py release <file> --owner <your name>.
5. To see who holds a file: py -3.12 tools\edit_lock.py who <file>.
6. To clear locks whose time has run out: py -3.12 tools\edit_lock.py clear-stale.

## What good output looks like
acquire returns success (exit code 0) and status shows your name on the file. release removes it. Lock files live in data\locks\ as one small JSON per locked file.

## When it fails
- **Exit code 1 — busy / not yours:** Someone else holds the file. Do not edit it yet. Wait for them, or ask them to release it. Acquiring again with --wait will keep retrying instead of failing at once.
- **Exit code 2 — usage error:** Check the command spelling: status | acquire <file> --owner X | release <file> --owner X | who <file> | clear-stale.
- **A lock is stale:** A lock is stale once its 30-minute ttl has run out; anyone may then take it over. clear-stale removes stale locks.

## What it does NOT do
- Locks are cooperative — nothing is enforced by Windows. A lock only works if every editor asks first.
- It does not stop anyone editing. It only records who asked first, so two editors do not overwrite each other.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Terminal window
> State to capture: py -3.12 tools\edit_lock.py status output showing the live locks, after an acquire of one file
> Save as: `screenshots/edit-lock-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry edit_lock.json + tools\edit_lock.py docstring. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
