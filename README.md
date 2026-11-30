# Blackwing Station: developer repository

This is the source of the **Blackwing Station** mods for Black Ops 7 Zombies, which run through the Kronos launcher. It also holds the Python tools used to build them: Map Maker, Studio, and the makers for perks, heroes, weapons, Easter eggs and more.

Players who only want to play should use the release builds: https://github.com/matthewgordy5678/blackwing-station-bo7 (or the Kronos Workshop).

Game-extracted art and game internals are left out. See [EXCLUDED.md](EXCLUDED.md).

## Folder map

| Folder | What it holds |
|---|---|
| `mods/` | Our Kronos mods: `blackwing_menu`, `blackwing_hud`, `blackwing_hud_styles`, `blackwing_rooms`, `blackwing_startroom`, `blackwing_startroom_mode`, `blackwing_station`, `harvest_feast_hud`, `harvest_feast_survival`, `mustafar_hud`, `mustafar_survival` |
| `staging_packs/` | Map import packs made by the Map Maker (`blackwing_import_*`, `blackwing_geo_probe`, ...), staged before install |
| `tools_src/` | The workbench (`blackwing_bo7_prototype`): `tools/` (Python tools, `.pyw` = windowed), `docs/`, `data/` (map projects, prop catalogs, maker JSONs), `scripts/`, `lua/`, `sheets/`, `staged/`, `TEST_CHECKLIST.md` |
| `tools_exe/` | The same tools as Windows `.exe` builds (PyInstaller, no Python needed), their `README.txt` and `THIRD_PARTY/` licences |

## Install the mods

1. Install the Kronos launcher for Black Ops 7, plus the `bo3_hud` kit from its Workshop. Our HUD mods require it.
2. Copy the folders you want from `mods/` into `<BO7 Kronos>\cod25\kronos\mods\`.
3. In the launcher's **Library**, turn on `blackwing_menu`, `blackwing_hud_styles` and `blackwing_rooms`, plus any map mods. Fully restart the game.
4. In a Zombies match, press **F7** for the Blackwing menu and **F9** for the Blackwing Pass.

Kronos loads at most 64 custom scripts per match. Before testing, bundle the GSC with `tools_src/tools/gsc_bundler.pyw`.

## Run the tools

**From the .exe files:** keep every `.exe` in `tools_exe/` in one folder and start **`Blackwing Studio.exe`**. Its sidebar opens every tool. **`Blackwing Map Maker.exe`** edits our maps on a BO7 host map. On the first start, a tool asks for your BO7 Kronos folder and the workbench folder (`tools_src`). Read `tools_exe/README.txt` for the settings, the antivirus note and the optional parts. The GSC compile check needs `acts.exe` from https://github.com/ate47/atian-cod-tools, placed next to the .exe files.

**From source (Python 3.12):**

```
py -3.12 -m pip install pillow lupa
cd tools_src\tools
py -3.12 blackwing_studio.pyw
py -3.12 map_maker.pyw
```

## Docs

- [Map import how-to](tools_src/docs/map_import_howto.md)
- [Map import handoff](tools_src/docs/map_import_handoff.md)
- [Tool agent rules](tools_src/docs/TOOL_AGENT_RULES.md)
- [Test checklist](tools_src/TEST_CHECKLIST.md)
- [Workbench README](tools_src/README.md)

## Credits

The Kronos team (launcher, Workshop, script loader). The Forge Tools / World Builder authors. Atian COD Tools by ate47 (MIT). The Kyber team (Battlefront III Alpha mod). The BO3 community packs credited in the Blackwing Station BO3 Workshop mods. See `tools_exe/THIRD_PARTY/` and `tools_src/tools/re/THIRD_PARTY.md`.
