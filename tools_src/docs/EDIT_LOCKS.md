# Edit locks: how AIs and tools share files (12-01)

Several AIs (Claude, Kilo, AbacusAI, Codex, Cline) and tools (Map Maker, etc.) work in this folder at the same time. If two of them save the same file, one loses its work. Edit locks prevent that. They only work if **everyone follows these steps**. Windows does not enforce them.

## The steps
1. **Before you edit a file, take its lock** with your own name as owner:
   `py -3.12 tools\edit_lock.py acquire data\maps\harvest.json --owner Kilo --note "moving barn walls"`
   - `LOCKED` means the file is yours. Go ahead.
   - `BUSY` means someone else is editing it. **Do not edit it.** Do other work and try again later, or add `--wait 120` to wait up to 2 minutes.
2. **Edit and save.**
3. **Release the lock as soon as you are done:**
   `py -3.12 tools\edit_lock.py release data\maps\harvest.json --owner Kilo`
4. Long job? A lock lasts 30 minutes (`--ttl` in seconds changes that). Run `acquire` again with the same owner to extend it.

## Rules
- Use the same owner name every time: `Claude`, `Kilo`, `AbacusAI`, `Codex`, `Cline`, or the tool name (`map_maker`).
- After its time runs out, a lock is **stale**, and anyone may take it over. So a crashed AI never blocks the file forever.
- Never delete someone else's lock that is not stale. `release --force` is for the owner (the human) only.
- `status` lists all locks. `who <file>` shows who holds one file. `clear-stale` removes the expired ones.
- Lock files are in `data\locks\`. Each is a small JSON file holding the owner, PID, computer name, the time it was taken and the time it expires.

## From Python
```python
import edit_lock
with edit_lock.lock(path, "Codex", ttl=1800, wait=30):   # raises edit_lock.LockBusy if someone else has it
    ...edit and save path...
# or: edit_lock.acquire(path, "Codex") -> True/False ; edit_lock.release(path, "Codex") ; edit_lock.who_has(path)
```

## Safety net: project history
`tools\project_history.py` keeps versioned copies of Map Maker projects (`data\maps\*.json` + `*_plan.json`) in `data\maps_history\<project>\`:
- Snapshot before a big edit: `py -3.12 tools\project_history.py snapshot harvest --author Kilo --reason "before wall cleanup"`.
- `list harvest` shows the versions. `diff harvest latest` shows what changed since a version. `restore harvest <id>` is a dry run, and adding `--apply` writes the old version back. The current file is backed up first.
- `watch` snapshots every project that changes on disk, whoever changed it. When the file holds an edit lock, the snapshot is credited to the lock's owner. Otherwise the author is `unknown`.
