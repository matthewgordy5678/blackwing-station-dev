# INTEGRATION — f7_menu_install.py (for main-pc Claude)

## What this is

A new standalone tool, not a patch to any repo file. No repo file is modified
by this delivery — nothing in `mods/blackwing_menu`, `map_import.py`,
`map_pick.py` or any other repo file changes. The tool only reads files on the
PC and writes a *generated* menu file plus (on `install`) the live menu Lua.

## Merge steps (edit lock: none needed — new file only, but take one on
`tools/` housekeeping if that is the local convention)

1. Copy `f7_menu_install.py` into `tools_src/tools/` (next to `map_pick.py`).
   It is stdlib-only; it imports `bw_paths` only if present, and falls back
   to `BW_KRONOS` / `BW_STAGING` env vars or the `C:\BO7 Kronos\cod25\kronos`
   and `D:\zm_bo7_staging` defaults.
2. No registry entry is added (owner decision left open — the other
   one-off helpers such as `map_pick.py` are also CLI-first; add a Studio
   entry only if Matthew wants one).
3. Run the tests on the PC from the folder:
   `py -3.12 tests\test_f7_menu_install.py` — expect 15 tests, OK.
   (Tests are synthetic + the real repo-main menu fixture; they do not need
   BO7 or the staged files.)

## Install on the PC (BO7 closed)

```
cd <tools dir>
py -3.12 f7_menu_install.py check
py -3.12 f7_menu_install.py generate
py -3.12 f7_menu_install.py install
```

- `check` must name the dead picks on the real live menu first (exit 1 while
  F7 still shows uninstalled maps). If it exits 0 already, the menu is
  already correct — still run `generate` + `install` once to stamp the
  marker, so the next `check` can tell staged from installed.
- `generate` writes
  `D:\zm_bo7_staging\lua_v2\blackwing_menu_post.installed-only.lua` and
  prints the map list. Confirm it lists exactly the installed bundle's
  packs before installing.
- `install` backs the live Lua up to a timestamped folder under the backups
  root (default next to staging: `D:\zm_bo7_backups\<MMDD_HHmm>_f7_menu\`),
  copies the generated file over
  `kronos\mods\blackwing_menu\lua\blackwing_menu_post.lua`, and re-parses the
  live file. It refuses while BO7 runs (unless `--force`) and refuses a file
  with no installed-only marker.

## After the tester installs a new map (one at a time, #1)

Re-run `generate` + `install` — the menu is a snapshot of the installed
bundle at generate time and does not follow a new install by itself.

## Rollback

The backup folder from `install` holds the previous live
`blackwing_menu_post.lua`. Copy it back over the live file (BO7 closed).
`install_maps_v2.ps1`'s `uninstall_maps_v2.ps1` also restores the lua_v2
staged Lua, which is the pre-existing fallback.

## Known limits (do not "fix" by guessing)

- Playlist ids for packs other than the three custom maps are not in the
  public repo, so the tool filters the staged table instead of building one.
  If the staged file ever gains a pack row the tool cannot match by title,
  id, or alias, `generate` reports it as MISSING and leaves it out — do not
  hand-add an id.
- If `generate` ever refuses with the sentinel-guard anchor error, the
  staged file's Our Maps `act()` has changed shape since repo main; read the
  new `act()` and update `insert_sentinel_guard` — do not install a
  sentinel menu without the guard.
