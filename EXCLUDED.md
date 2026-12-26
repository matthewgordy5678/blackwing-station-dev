# What is left out of this repository, and why

This repository is public. It holds only work made by the Blackwing Station team. Anything taken from a game, or made by someone else, stays out.

## Third-party mods (another author in mod.json)
- `forge_tool` (ZMRev), `phantom_menu` (Ares), `cursed_reimagined` (MeowRaK), `custom_perks` (gauty), `rex_arena` and `blackwater_lake` (DellxCell), `random_perk_spawns` (Spence), `first_box_bo3_mark2` (vexygottaproblem).
- `bo3_hud`, `giant_hud` and `soe_hud` (author "Kronos"). Our `blackwing_hud`, `mustafar_hud` and `harvest_feast_hud` list `bo3_hud` in `requires`. Install it from the Kronos launcher.

## Third-party loader and linker (12-04)
- The Stock Mod Zones loader (`d3dcompiler_47.dll`), the BO7 Linker and the Custom FF Maker (`custom_ff_core.py`, `custom_ff_maker.pyw`) are other people's work. Our `bo3_*_to_ff.py` tools call `custom_ff_core.py`, so they do not run without it.
- `tools_src/data/bo7_human_skeleton.json` (bone places read from BO7). Make your own with `bo3_character_to_ff.py --skeleton <body.cast>`.

## Game-extracted media
- `mods/blackwing_menu/images/bw_face_*` (735 hero portraits), `bw_holo_*` (50 hologram renders), `bw_tier_*` (9 item renders) and `bw_frontend_banner.png` (a grid of portraits). These are pictures of game characters and items.
- `mods/blackwing_hud_styles/images/` (251 files) are copies of other games' HUD art: WaW, BO1, BO2, BO4, BO6, IW, WWII, Vanguard, MWR and CS:GO.
- `mods/blackwing_hud`, `mustafar_hud` and `harvest_feast_hud` images are recoloured Black Ops 3 HUD textures. Only our own `blackwing_theme_preview.png` is kept.
- `mods/mustafar_survival/images` and `mods/harvest_feast_survival/images` are map cards and loading screens. They are in-game screenshots that show game character models.
- `tools_src/data/bo3_asset_port/texture_test/` holds test textures taken from game assets.
- `tools_src/data/hud/bg_bo7_janus_towers.jpg` is a BO7 background picture.
- `tools_src/data/prop_match/*.png` are renders of BO7 map geometry.
- All audio (.wav/.ogg), all models (.obj/.xmodel/.semodel/.cast) and all big map exports (`D:\zm_bo7_map_export`, the 688 MB Blackwing .obj).

## Game internals, dumps and decompiled code
- `tools_src/data/re/` holds field maps of the game's internal model structs, read from game files.
- `tools_src/data/menu_parts/` holds hash/name tables for BO7's UI. They come from game Lua files, logs, and code in other people's mods.
- `tools_src/data/bo7_vo_slots*.json/.md` list BO7's voice alias tables, read from the game's sound banks.
- `tools_src/data/bo7_menu_names.json/.md` list BO7 menu and widget names.
- `tools_src/data/bo3_hero_vo_lines.json` is a transcript of voice lines from the Star Wars and BO3 sources.
- Decompiled GSC and Lua dumps (`E:\zm_bo7_voices\gsc_dec`) and third-party source clones (`E:\re_src`) were never copied.
- The readers in `tools_src/tools/re/*.py` are our own code and are kept. `tools_src/tools/re/THIRD_PARTY.md` lists the public sources they were checked against.

## Third-party tools, build leftovers and private data
- `acts` (Atian COD Tools) is not bundled. Get it from https://github.com/ate47/atian-cod-tools. Its notice is in `tools_exe/THIRD_PARTY/acts_NOTICE.txt`.
- Downloaded tools (`E:\tools_dl`), Python venvs, `__pycache__`, `*.bak*` files, logs (`D:\zm_bo7_logs`) and backups.
- No secrets were found: tokens, API keys, passwords, cookies and .env files were all checked. The only e-mail addresses left are inside the unmodified third-party licence texts in `tools_exe/THIRD_PARTY/`.

## What this means for you
The mods in `mods/` hold the full scripts and Lua, but some pictures are missing. Where a portrait or HUD texture is gone, expect blank or missing tiles. For the full art, install the release builds from the Kronos Workshop or from https://github.com/matthewgordy5678/blackwing-station-bo7/releases.

## New data files left out (12-04)
- `tools_src/data/lookalike/*_bo3_placements.json` and the other new files in `data/`: places read from the games' maps. The tools make them again from your own install.

## Test fixture zone (12-08)
- `tools/tests/data/zone_301_bw_coll_probe1.ff` (used by `tools/tests/test_zone_gate_301.py`) is a built BO7 zone file, so it stays out. Without it the gate tests in that module error; build any small zone with the Custom FF Maker and save it under that name to run them.

## Left out on December 23
- `tools_src/data/bo7_human_skeleton_weapon.json` (bone places read from BO7), for characters in Universal Port. Same reason as `bo7_human_skeleton.json`.
- `tools_src/data/bw_hero_skin_codes.json` (a list of BO7 operator skins). `tools/bw_hero_skin_codes.py` reads it.
- `tools_src/tools/bo3_guns_rows.json` (a table of BO7 sound names). `bo3_weapon_pack.py` works without it and then uses its own values.

## Left out on December 24
- The empty studio level, finished levels, packs and maps: made from BO7's or BO3's files. The tools make them again from your own install.
- `tools_src/data/bo7_sound_names.json` (a list of BO7 sound names). `tools/bw_gun_sound_share.py` reads it.
- The field lists of x64-zt (GPL-3, https://github.com/auroramod/x64-zt). `tools/re/bo7_layouts.py` reads them from your own download (`BW_X64ZT`). Nothing of them is copied here.

## Left out on December 25
- The packs, bodies, portraits and colour tables of the seven Black Ops III specialists, and the Gravity Spikes pack: made from Black Ops III files. `tools_src/tools/specialists` makes them again from your own install.
