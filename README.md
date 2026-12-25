# Blackwing Station: developer repository

This is the source of the **Blackwing Station** mods for Black Ops 7 Zombies, which run through the Kronos launcher. It also holds the Python tools used to build them: Map Maker, Studio, and the makers for perks, heroes, weapons, Easter eggs and more.

Players who only want to play should use the release builds: https://github.com/matthewgordy5678/blackwing-station-bo7 (or the Kronos Workshop).

Game-extracted art and game internals are left out. See [EXCLUDED.md](EXCLUDED.md).

## What works today (11-30)
Tested in game on BO7 + Kronos v1.42: the in-match **Our Maps** pick (F7 > PLAY > Our Maps; the lobby pick does not carry into the match yet), **The Giant** from real BO3 files via GrayWolf on Survival, **Survival room streaming**, the **perk grant queue** (all perks with 24 players, no crash), **Starting Room mode**, our modes on the **ADDITIONAL MODES** tab, and **24 computer teammates**. The full list is in the group status notes.

## Map tool: what it does
The Map Maker brings a map's layout and gameplay (walls, doors, perks, Mystery Box, Pack-a-Punch, spawns) from BO3, Battlefront and other games into BO7 Zombies, on top of a BO7 host map. Players pick the map in the match with **F7**.

## New on December 24: maps on their own level

| Tool | What is new |
|---|---|
| **Own level** (`tools/bw_own_level.py`, `tools/own_level/`) | Gives a map a level under its own name, made on your PC from BO7's empty studio, so no BO7 Zombies map is under it. `tools/bw_own_level_check.py` checks the result. One-Click Map uses it. Needs Stock Mod Zones 4.11 or newer |
| **Walk net** (`tools/zombie_walk/`) | Writes the walk file BO7's own zombies use, from the floors of the map |
| **Multiplayer to Zombies** (`tools/mp_to_zm.py`) | Strict floor check, more doors, longer maps |
| **Universal Port** | Adapters for Halo (exported levels) and Toontown: Corporate Clash (your own install), melee weapons |
| **Weapon Tool** | Guns without a sound borrow the one of the nearest gun, lightsaber parts (`tools/bw_sabers.py`), script half of own gun records (`tools/bw_real_gun.py`) |
| **Pack check** (`tools/bw_pack_check.py`) | Looks inside a finished pack and says in words what does not fit |

**What was seen in the game:** one map (Nacht der Untoten) loads on its own level and was played for two rounds. Its picture was too bright and flashed white, so the light values in `tools/own_level/` are not final yet. The six other levels, the walk net, the new adapters, melee weapons and own gun records passed file checks only and were not played.

## New on December 22: one look, three new tools

All windows share one look now (`tools/bw_ui.py`; start a tool with `--classic` for the old one).

| Tool | What it does |
|---|---|
| **One-Click Map** (`tools/bw_one_click.pyw`) | Takes a BO3 Zombies map from your own BO3 into BO7 (Kronos): convert, check, package, and it asks before it installs. Undo is included. New maps also need `custom_ff_core.py`, which belongs to its author and is not here |
| **Blackwing Weapon Tool** (`tools/weapon_maker.pyw`) | The old Gun Tool with an armory page: see, install and take out the guns |
| **Kronos Merge Tool** (`tools/kronos_merge.pyw`) | Adds a mod that somebody sent you: checks it, keeps your old files, never runs programs from it. With undo |

These were tested offline on one PC, not in a match.

## New on December 23: Universal Port, better maps and guns

| Tool | What it does |
|---|---|
| **Universal Port** (`tools/bw_universal_port.pyw`, or `py -3.12 -m bw_port` in `tools`) | A gun, a character or a map of any game becomes one checked folder with the same description file. Reads Call of Duty exports (`.cast`, `.semodel`, `.xmodel_export`, GrayWolf `.glb`, Husky `.obj`, BO3 `.map`) and files of other games (`.glb`, `.gltf`, `.fbx`, `.obj`). See `docs/UNIVERSAL_PORT.md` |
| **One-Click Map** | Wide doors can be bought along their whole width, shut doors have no gaps, gum machines and wall power switches of more maps work |
| **Multiplayer / Ghosts to Zombies** | Parts of a map that only had a ladder, a lift or a jump get stairs or catwalks |
| **Weapon Tool** | Aiming, damage and sounds of BO3 guns, clearer pages |

Universal Port works on files only. It does not write into BO7, and BO7 has no known way to load new animations or sounds, so it names stock ones instead. All of this was tested offline. Nothing of Universal Port was loaded in BO7 yet, and its non-Call of Duty samples were made by us. It needs `custom_ff_core.py`, which belongs to its author and is not here.

## New on December 4: original BO3 models in BO7
The **Cross-Game Copy Paste** tool (`tools/cod_clipboard.pyw`) takes original content out of **your own Black Ops 3 install** and builds BO7 model zones from it. Type a BO3 name and paste.

| What | Tool behind it | State |
|---|---|---|
| Weapons and single models | `bo3_gun_to_ff.py` | **Live tested:** the Thunder Gun was held, fired and reloaded |
| Rooms | `bo3_map_room_to_ff.py` | **Live tested:** the Kino lobby stood in a match and zombies walked in it. Look only |
| Whole maps of any size, cut into pieces | `bo3_whole_map_to_ff.py` | Builds. Many pieces at the same time are not tested in the game |
| Characters and zombies on BO7's skeleton | `bo3_character_to_ff.py` | Builds and looks right in a preview. Not tested in the game |
| Find and export by name | `bo3_fetch.py` | Works (uses GrayWolf) |

What you need, and what is **not** in this repository: GrayWolf, the BO7 Linker, the Stock Mod Zones loader and the `custom_ff_core.py` helper that came with them. They belong to their authors. The loader takes zones that have no publisher signature, so use it only offline or in private matches. No game files are in here either: the tools read them from your own install.

## Not possible yet
Pasted maps have **no solid walls, no floor and no walking zombies of their own** (no collision and no navmesh). They need a BO7 map under them. A pasted gun has no hands and no reload animation of its own. Real player bots crash BO7 Zombies; only zombie-kind computers work.

Our own maps are further: since December 24 their floor holds and their zombies walk (`mods/bw_zombie_walk`), played on The Giant. There the map script finds the way; the BO7 walk net from `tools/zombie_walk/` is new and not played yet.

## Folder map

| Folder | What it holds |
|---|---|
| `mods/` | Our Kronos mods: `blackwing_menu`, `blackwing_hud`, `blackwing_hud_styles`, `blackwing_rooms`, `blackwing_startroom`, `blackwing_startroom_mode`, `blackwing_station`, `harvest_feast_hud`, `harvest_feast_survival`, `mustafar_hud`, `mustafar_survival` |
| `staging_packs/` | Map import packs made by the Map Maker (`blackwing_import_*`, `blackwing_geo_probe`, ...), staged before install |
| `tools_src/` | The workbench (`blackwing_bo7_prototype`): `tools/` (Python tools, `.pyw` = windowed), `docs/`, `data/` (map projects, prop catalogs, maker JSONs), `scripts/`, `lua/`, `sheets/`, `staged/`, `TEST_CHECKLIST.md` |
| `tools_exe/` | Only the `THIRD_PARTY/` licences. The old `.exe` builds from November and December 4 were taken out on December 22, run the tools from source |

## Install the mods

1. Install the Kronos launcher for Black Ops 7, plus the `bo3_hud` kit from its Workshop. Our HUD mods require it.
2. Copy the folders you want from `mods/` into `<BO7 Kronos>\cod25\kronos\mods\`.
3. In the launcher's **Library**, turn on `blackwing_menu`, `blackwing_hud_styles` and `blackwing_rooms`, plus any map mods. Fully restart the game.
4. In a Zombies match, press **F7** for the Blackwing menu and **F9** for the Blackwing Pass.

Kronos loads at most 64 custom scripts per match. Before testing, bundle the GSC with `tools_src/tools/gsc_bundler.pyw`.

## Run the tools

**From source (Python 3.12):**

```
py -3.12 -m pip install pillow lupa numpy
cd tools_src\tools
py -3.12 blackwing_studio.pyw
py -3.12 map_maker.pyw
py -3.12 bw_one_click.pyw
py -3.12 kronos_merge.pyw
```

The GSC compile check needs `acts.exe` from https://github.com/ate47/atian-cod-tools.

## Docs

- [Map import how-to](tools_src/docs/map_import_howto.md)
- [Map import handoff](tools_src/docs/map_import_handoff.md)
- [Tool agent rules](tools_src/docs/TOOL_AGENT_RULES.md)
- [Test checklist](tools_src/TEST_CHECKLIST.md)
- [Workbench README](tools_src/README.md)

## Credits

The Kronos team (launcher, Workshop, script loader). GrayWolf (offline game file reader, used for the BO3 imports). The BO7 modding community (the tip about BO7's eternal perk limit behind the perk grant queue). The Forge Tools / World Builder authors. Atian COD Tools by ate47 (MIT). The Kyber team (Battlefront III Alpha mod). The BO3 community packs credited in the Blackwing Station BO3 Workshop mods. See `tools_exe/THIRD_PARTY/` and `tools_src/tools/re/THIRD_PARTY.md`.
