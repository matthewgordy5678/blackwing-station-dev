# Getting started with the Blackwing tools

The Blackwing tools are Windows programs for making and editing the Blackwing zombies mod for Black Ops 7 (BO7) running under Kronos. They cover maps, perks, guns, heroes, Easter eggs, the HUD, sounds, voices, tests and releases. This guide shows you how to set them up on your own PC.

## What you need

| Need | Why |
|---|---|
| **Windows 10 or 11** | The tools are Windows programs. |
| **Call of Duty: Black Ops 7** (Steam) and **Kronos** | Kronos loads the mod. You need its folder, the one that holds `cod25\kronos\mods`. |
| **The tools** | The `Blackwing *.exe` files: download the release, or run the `.pyw` scripts in `tools\` with Python 3.12. |
| **The workbench** (this repository, `blackwing_bo7_prototype`) | The tools read their data from `data\`, `lua\` and `tools\` in here. |

Some extras are optional. Each one only turns on the feature that uses it. A tool without one tells you "X not found: set it in Settings > Paths" instead of crashing.

| Optional | Used for |
|---|---|
| `acts.exe` (Atian COD Tools) | The GSC compile check before a save. It ships in `acts\` next to the exes, and the tools also look in `cod25\kronos\tools`. Without it, saving still works but the compile check is skipped. |
| ffmpeg on your PATH | Voice Maker: building voice packs. |
| GrayWolf | Prop Match / BO3 Asset Port: model exports. |
| Black Ops III, its Mod Tools, our BO3 project | Tools that read BO3 maps, sounds and sheets (Map Maker's BO3 import, Voice Maker, BO3 Asset Port). |
| A Google Drive folder | One-Click Release copies the release zip there. Leave it blank to turn that step off. |
| Python 3.12 with Pillow and lupa | Only needed when you run the `.pyw`/`.py` scripts instead of the exes. The exes carry their own Python. |

## First-run setup

1. Put all the `Blackwing *.exe` files in one folder, and keep the `acts\` folder next to them.
2. Start **Blackwing Studio.exe**. It is one window that lists every tool.
3. The first time a tool starts, it opens a **"where are your folders?"** window:
   - **BO7 Kronos folder**: the folder that holds `cod25\kronos\mods`, for example `C:\BO7 Kronos`. Click **Find it** to search your drives, or **Browse...** to pick it yourself.
   - **Workbench**: the `blackwing_bo7_prototype` folder, the one with `data\`, `lua\` and `tools\` inside.
   - **Work folder**: where backups, logs, staging and exports go. The default is `Documents\BlackwingTools`, and its subfolders are created when they are first needed.
   - **Google Drive folder** and **group chat file**: optional. Leave them blank to turn those features off.
4. Click **Save**. All the tools share these answers through one config file:
   - `blackwing_tools_config.json` next to the exes, if you put one there (a portable install), or
   - `%APPDATA%\BlackwingTools\config.json` (the normal place).

To change a path later, open **Blackwing Studio > Settings > Paths**. That window lists every folder and program the tools use, each with a Browse button. Leave a row blank to use the default shown on its right. You can also start any tool with `--settings` to see the first-run window again. Tools that are already open read the new paths when they restart.

If you run the scripts from source (`py -3.12 tools\blackwing_studio.pyw`), no window pops up in the command-line tools. Run `py -3.12 tools\bw_paths.py --setup` once, or let Blackwing Studio ask you. `py -3.12 tools\bw_paths.py` prints every path the tools will use.

### Config keys

You can also edit the config file by hand. These are the keys it accepts. Blank means default or off, and an environment variable `BW_<KEY>` overrides any key.

`kronos_root`, `workbench`, `work_dir`, `staging`, `backups`, `logs`, `map_export`, `publish`, `drive_zip_script`, `drive_dir`, `group_chat`, `bo3_project`, `bo3_root`, `bo3_tools_root`, `voices_root`, `voices_work`, `voices`, `portraits`, `bo7_dump`, `graywolf_out`, `bo3_pack`, `bo7_install`, `acts`, `graywolf`, `python312`, `port_doctor`.

Example (single backslashes are accepted too):

```json
{
  "kronos_root": "D:\\Games\\BO7 Kronos",
  "workbench": "D:\\Games\\BO7 Kronos\\blackwing_bo7_prototype",
  "work_dir": "D:\\BlackwingWork",
  "drive_dir": ""
}
```

## Installing the mod

1. Close BO7.
2. Unzip the release (`blackwing_menu_mod.zip`).
3. Copy its `kronos` folder into `<your BO7 Kronos folder>\cod25`, merging with the folders already there. The mod folders end up in `cod25\kronos\mods\` (`blackwing_menu`, `blackwing_rooms`, `blackwing_hud_styles`, ...).
4. Turn the mods on in the Kronos launcher, then fully restart BO7.
5. In game, **F7** opens the Blackwing menu and **F9** opens the Blackwing Pass.

The makers (Perk, Weapon, Character, and the others) write into `cod25\kronos\mods\...` directly. They always back up first, to `<backups>\<MMDD_HHMM>_<tool>\`, and check the files before writing. **Backup Manager** can undo any save. **Log Doctor** explains BO7's `poi_reg.log` after a test run.

## Using Map Maker

**Blackwing Map Maker** places a map from another game on a BO7 host map. You get walls you can't walk through, doors you buy, teleport pads between floors, look-alike props, buy spots, perks and spawns.

1. Export the map from its game as `.obj`, `.glb` or `.gltf` (Greyhound for Call of Duty, FModel for Unreal, Frosty for Frostbite, and so on).
2. Open Map Maker (from Blackwing Studio, or `Blackwing Map Maker.exe`) and import the file.
3. Edit the rooms, doors, prices, buy spots and spawns over the host map's navmesh, then build. Staged mods go to `<staging>\mods` before they are copied into Kronos.

### Playing one of our maps in BO7

You choose our maps **during the match**, not in the lobby:

1. In the Zombies lobby, start the right host map and mode from **Select Match** (solo).
2. Once you are in the match, press **F7**, open the **PLAY** tab and highlight **Our Maps**.
3. Press **Left / Right** to pick the map, then **Enter**. It loads where you are within about half a minute and moves you to its start.

A pick made in the lobby is forgotten when the match loads, so it does nothing.

| Name in F7 > Our Maps | Start this match first |
|---|---|
| Blackwing Station (on Ashes) | Standard > Solo > Ashes of the Damned |
| Mustafar (on Paradox Junction) | Standard > Solo > Paradox Junction |
| Harvest Feast (on Kowakujo) | Standard > Solo > Kowakujo |
| The Giant (on Ashes) | Standard > Solo > Ashes of the Damned |
| The Giant (Ashes Farm, Survival) | Survival > Solo > Vandorn Farm (Ashes) |
| Harvest Feast (Kowakujo Castle, Survival) | Survival > Solo > Tenshu (Kowakujo) |

Only the walls and layout of our maps come across, on top of the BO7 map's own scenery. The walls are built a few rooms at a time around you, because BO7 only has space for about 330 extra objects in a Standard match and about 225 in Survival. Expect walls to appear as you walk.

The full step-by-step guide, including what works in BO7 today and what does not, is in [map_import_howto.md](map_import_howto.md).

## Troubleshooting

- **"X not found: set it in Settings > Paths"**: open Blackwing Studio > Settings > Paths, set that row, then restart the tool.
- **A tool opens the folders window every time**: the BO7 Kronos folder you saved has no `cod25\kronos` inside. Pick the folder one level up from `cod25`.
- **"checks limited: acts.exe not found"**: put `acts.exe` next to the exes (or in `acts\`), or set it in Settings > Paths.
- **The release step says "Drive copy off"**: no Google Drive folder is set. That is fine if you don't share releases on Drive.
