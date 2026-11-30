# Rules for every tool-building agent (11-29)

Project: "Blackwing Station" mod for Black Ops 7 under the offline Kronos loader. The owner wants double-click window tools (no commands) that anyone can run.

## Where things are
- Workbench: `C:\BO7 Kronos\blackwing_bo7_prototype\`
  - `tools\`: existing tools. Copy the style of `perk_maker.pyw` (Augments Maker), `character_maker.pyw`, `weapon_maker.pyw`, `voice_maker.pyw` and `bw_paths.py` (shared paths): tkinter, data JSON, validate, "Write to mod", "Test in BO7" switch.
  - `data\`: tool data (characters, perks, research, weapons_map, geo_port, prop_match...).
  - `docs\`: research notes (own_map_port_tool.md, real_geometry_roadmap.md, bo3_bo7_parity.md).
- Mod: `C:\BO7 Kronos\cod25\kronos\mods\blackwing_menu\` (`lua\`, `scripts\`, `images\`). Kronos assets: `C:\BO7 Kronos\cod25\kronos\Assets\`.
- Live game log: `C:\BO7 Kronos\cod25\poi_reg.log` (overwritten each launch). Old logs: `D:\zm_bo7_logs\`.
- Python with Pillow + lupa: `E:\bw_tools_build\venv\Scripts\python.exe -I`.
- BO3 project (on hold, read only): `C:\Users\Matth\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak\`.

## Proven BO7 facts
- Kronos loads images, audio, Lua and GSC. **No new models, materials or collision.**
- GSC compiles at match load. Compile check: `acts gscc -g bo7_19`, then gscd 0 GetZero (see tools\release_check.py / docs).
- Lua must not create new globals; each file owns one table at most.
- Lua can't create new dvars at load: use the Kronos store pattern (`zm_blackwing_aug_store.gsc`, nengine_store).
- Images live in `mods\blackwing_menu\images` and are referenced by bare name.
- mapname is empty; use `level.script` after `level.gamemodebundle`.
- **Lesson (11-29, GSC 64 LIMIT): Kronos loads at most 64 custom GSC scripts per match**, a fixed table in XINPUT9_1_0.dll. Script 65 and later are dropped with no log line. Order: `kronos\custom_scripts`, then enabled mods A-Z (mods.json `false` = skipped), then each mod's `scripts\` A-Z. Bytes are not the limit (4 MB region, ~1.3 MB used). So **never add a .gsc to `mods\blackwing_menu\scripts\`**. Our GSC sources live in `mods\blackwing_menu\gsc_src\` (`bw_paths.menu_gsc_src()`). `tools\gsc_bundle.py install` (Studio: GSC Bundler, also run by One-Click Release) packs them into 5 `scripts\zm_bwb_*.gsc` bundles. Each source keeps its own `#namespace`, so no renames are needed. Run it after any GSC change, before a test launch. `gsc_bundle.py status`, `release_check.py` (red above 60) and the Log Doctor ("GSC slot cap") show the count.

## Hard rules
- **Never launch or close BO7.** The main session tests in game.
- Never modify game or Kronos binaries. Never touch anti-cheat or online services. No downloads.
- Back up any existing file before changing it, to `D:\zm_bo7_backups\<MMDD_HHMM>_<tool>\`.
- New gameplay GSC/Lua must be **OFF by default** behind a switch until tested.
- **Do NOT edit** `tools\blackwing_control_panel.pyw`, `E:\bw_tools_build\build.py` or `package.py`; many agents run at once. Instead write `tools\registry\<tool_id>.json`:
  `{"id","name","script":"tools\\x.pyw","description","category":"maps|content|test|release","exe_name"}`.
  The main session wires it into the Control Panel, exes and Blackwing Studio.
- Share, don't duplicate. When you need "pick an asset" (model, FX, sound, image, AI type), use the **Asset Browser** API `tools\asset_index.py` if it exists by then (`search(kind, text)`, `get(name)`); otherwise read the data directly behind a small function that can be swapped later.
- Post a short note in `G:\My Drive\Blackwing\outbreak_code_share\group_chat.md` headed `### main pc helper <TOOL NAME>`.
- Prove at least one real edit end to end (write → syntax/compile check), then revert test edits unless they are improvements.

**Report:** what works, what was proven, what needs an in-game test (and the exact switch), and what the owner clicks.

## Backups
Use `tools\bw_backup.py` (standard library only) instead of copying files by hand, so every backup has the same layout and shows up in the **Backup Manager** window (`tools\backup_manager.pyw`) with diffs and undo:
```python
import sys; sys.path.insert(0, r"C:\BO7 Kronos\blackwing_bo7_prototype\tools")
import bw_backup
bid = bw_backup.backup([path1, path2], "mytool", tool="my_tool")  # BEFORE changing the files; returns e.g. "1129_1530_mytool"
bw_backup.list()                          # newest first: id, time, label, tool, count, size, kind ("bw" | "legacy")
bw_backup.restore(bid)                    # or files=[path1]; current versions are backed up first (undo_<id>)
```
- Layout: `D:\zm_bo7_backups\<MMDD_HHMM>_<label>\manifest.json` + files at their full path under their root (`mod\lua\x.lua`, `workbench\tools\y.py`, `assets\...`, `other\E\...`). Manifest per file: original, root, rel, size, sha1, mtime, existed.
- Back up paths that do not exist yet too: they are recorded as `existed: false` (a restore leaves such files alone, it never deletes).
- Old hand-made folders: `bw_backup.legacy_files(id)` / `_bw_backup_index.json` hold GUESSED original places. Never restore a guess without the user picking it.
- Never call `bw_backup.cleanup(days, confirm=True)` from a tool; clean-up is the user's choice in the window.
