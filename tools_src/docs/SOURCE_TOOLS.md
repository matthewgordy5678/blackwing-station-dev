# Source tools: getting a map out of a game and into Map Maker

This page lists the public tools that export maps and models from games, as checked on 2026-11-30. It also gives the steps from "export in game X" to "import in Map Maker".

The Map Maker reads what these tools write with `tools\import_sources.py`. In the window, click **From game tool...** next to **Import map...**.

## Can any public tool load new models into BO7?

**No.** As of 2026-11-30, no public tool can do this.

- **hinatyu's BO7 ZoneTool is not released.** It exists only as X posts showing a proof of concept (skybox, brush surfaces, textures, floor collision). The public fork [ProjectHiNAtyu/zonetool](https://github.com/ProjectHiNAtyu/zonetool) covers CoD4 to MW3 and has no releases.
- **[atian-cod-tools](https://github.com/ate47/atian-cod-tools) 3.4.0** (2026-11-21):
  - BO7 *dump* pools: scripts, operators, sound banks.
  - Linkers: BO3, BO4 and Cold War only. There is no BO7 linker and no model / material pools.
- **[x64-zt](https://github.com/auroramod/x64-zt)** (develop fd35d838, 2026-12-23, GPL-3) now reads and writes a newer BO7 build (changelist 29269900). Its ready program can not open the packs of our Kronos build, but 265 of its 271 record lists have the same size and pointer places as ours. Used from outside by `tools/re/bo7_layouts.py` (field names) and `tools/bw_pack_check.py`; no code of it is in our tools.

So in BO7, an imported map is still collision walls on a host map plus BO7 look-alike props (see `map_import_howto.md`).

## Survey (most useful first)

| # | Tool | Official page | Latest version (date) | Licence | Games | Exports | Output formats | Map Maker reads it? |
|---|---|---|---|---|---|---|---|---|
| 1 | **GrayWolf** | [Kenshin9977/GrayWolf](https://github.com/Kenshin9977/GrayWolf/releases) | **0.14.4 (2026-11-25)**, installed at `C:\Tools\GrayWolf` | GPL-3.0 | Every PC Call of Duty, **CoD 1 to Black Ops 7**, read **offline from the game files** (no running game) | Whole maps: world geometry, placed static models, entities, lights, sky, terrain (Cold War, BO6/7, MWIII); collision for older games (none for MW2019 / MWIII / BO6 / BO7). Also models, anims, images, sounds | Map: `.glb` + `<map>_import.py` + `<map>.map_ents`, or a Cast scene (`--map-cast`), or a Radiant `.map` (`--map-radiant`). Models: Cast (default), SEModel, glTF, OBJ, xmodel_export | **Yes**, the whole map with placements and entity markers (`graywolf_map`) |
| 2 | **FModel** | [4sval/FModel](https://github.com/4sval/FModel/releases) | **nov-2026 (2026-10-31)**, downloaded, not run | GPL-3.0 | Unreal Engine 4 / 5 games (`.pak` / `.utoc`; AES key for encrypted games), e.g. Jedi: Fallen Order / Survivor | **World export** (since aug-2026): whole levels (static meshes, instanced meshes, landscapes, lights, streaming levels). Single models, textures, umap properties JSON | World: `.usda` (USD). Models: glTF, ActorX `.psk`, UEFormat `.uemodel`, USD | **Yes**: `.usda` through Blender (`fmodel_world`). umap JSON + `.psk` is experimental (`fmodel_umap`) |
| 3 | **Saluki** (successor of Greyhound) | [echo000/saluki-releases](https://github.com/echo000/saluki-releases/releases) | 0.2.45 (2026-11-12) | no licence file (binary releases) | CoD 1 to Black Ops 7; Ricochet titles (BO6 / BO7) need Cordycep | Models, anims, images, sounds. No map export listed | Cast and the usual model formats | Its models: **yes** (Cast / SEModel / OBJ) as a single model or as the Models folder of a Radiant `.map` |
| 4 | **C2Mv3** (C2M by Sheilan, v3 by Astral) | [o-Astral-o/C2Mv3](https://github.com/o-Astral-o/C2Mv3/releases) | 3.0.5 (2025-11-30) | no licence file (C2M 1.x is GPL-3.0) | CoD4 to **BO7** (MW2019 and later through Cordycep) | Map geometry, static model placements | `.c2m` (own format), `.obj` geometry, `.map` placements (Radiant export "temporarily removed" in 3.0.4) | `.obj` (+ `.map` when present): **yes** (`cod_radiant`). `.c2m`: no. **Reads a running game or Cordycep: not run here** |
| 5 | **Cordycep** | [Scobalula/Cordycep](https://github.com/Scobalula/Cordycep/releases) | 2.4.1.0 (2024-07-23) on GitHub | GPL-3.0 | MW2019 and later (Ricochet titles) | Loads fast files through a **modified game exe** so Saluki / C2M can read them | none itself | n/a. **Not run** (modified game exe) |
| 6 | **Husky** | [Scobalula/Husky](https://github.com/Scobalula/Husky/releases) | 0.8.0.0 (2022-06-05) | GPL-3.0 | CoD BSP maps up to BO3 / IW | Map geometry + static model placements | `.obj` (Z up) + Radiant `.map` | **Yes** (`cod_radiant`). **Reads a running game; 0.8 does not support the current BO3 exe** |
| 7 | **Greyhound** | [Scobalula/Greyhound](https://github.com/Scobalula/Greyhound/releases) | 1.46.3.2 (2024-04-04) | GPL-3.0 | CoD (older titles: memory; newer: CASC + Cordycep) | Models, anims, images, sounds. No maps | Cast, SEModel, OBJ, xmodel_export, ... | Its models: **yes**. Superseded by Saluki and GrayWolf |
| 8 | **atlas** | [kypwny/atlas](https://github.com/kypwny/atlas/releases) | **v0.6.0 (2026-12-04)**, installed at `C:\Tools\atlas` (was v0.3.1 in this table until 12-12) | GPL-3.0 | CoD4, MW2, MW3, Black Ops II, **Call of Duty Online** (not BO3+) | Models, maps (Cast), zone unpack / rebuild for those games, **and now: write edited CoD Online maps back to the zone, read CoD Online zones/assets/sounds from `ff_*.ifs` (IIPS), GUI theme engine + INI settings** | Cast, glTF, OBJ, SEModel | Its Cast / glTF / OBJ: **yes** |
| 9 | **UE Viewer (UModel)** | [gildor.org](https://www.gildor.org/en/projects/umodel), [gildor2/UEViewer](https://github.com/gildor2/UEViewer) | Windows build 2023-07-07 | MIT | Unreal Engine 1 to 4 (300+ games) | Single meshes, anims, textures. **No level placements** | `.psk` / `.pskx`, glTF, md5mesh; TGA / DDS / PNG | **Yes** (`umodel`): one building at a time |
| 10 | **Frosty Toolsuite** | [CadeEvs/FrostyToolsuite](https://github.com/CadeEvs/FrostyToolsuite/releases) | 1.0.6.3 (2023-09-29); fork wavebend Alpha5v4 (2025-01-30) | CC BY-NC-ND 4.0 | Frostbite: **Battlefront II 2017**, Battlefield, ... (Kyber uses BF2 2017 data) | Meshes, textures. **No level placement export** | FBX (meshes), PNG / DDS | **Yes**, through Blender (`frosty`), one piece at a time |
| 11 | **AssetRipper** | [AssetRipper/AssetRipper](https://github.com/AssetRipper/AssetRipper/releases) | 2.0.0 (2026-08-24) | GPL-3.0 | Unity games | Whole scenes and models ("Primary content"), full Unity projects | `.glb`, Unity project | **Yes** (`unity`) |
| 12 | **AssetStudioMod** | [aelurum/AssetStudio](https://github.com/aelurum/AssetStudio/releases) | v0.20.0 (2026-11-01); Perfare's original 0.16.47 is archived | MIT | Unity games | Meshes, textures (no scene placements) | FBX, OBJ, PNG | **Yes** (FBX through Blender) |
| 13 | **Cast plug-in** | [dtzxporter/cast](https://github.com/dtzxporter/cast/releases) | v2.01 (2026-09-16), downloaded | MIT | Blender / Maya | Reads and writes `.cast` | `.cast` | We read `.cast` ourselves; the plug-in is optional |
| 14 | **UEFormat** | [h4lfheart/UEFormat](https://github.com/h4lfheart/UEFormat/releases) | v10 (2026-08-14), downloaded | GPL-3.0 | Blender | Imports FModel `.uemodel` / `.ueanim` | - | Through Blender when its add-on is on |
| 15 | **io_scene_psk_psa** | [DarklightGames/io_scene_psk_psa](https://github.com/DarklightGames/io_scene_psk_psa/releases) | 7.1.0 (2024-07-18), downloaded | GPL-3.0 | Blender | `.psk` / `.psa` | - | We read `.psk` ourselves; optional |
| 16 | SEModel plug-in | [dtzxporter/io_model_semodel](https://github.com/dtzxporter/io_model_semodel) | archived, no release | MIT | Blender | `.semodel` | - | We read `.semodel` ourselves |
| 17 | Blender-CoD | [CoDEmanX/blender-cod](https://github.com/CoDEmanX/blender-cod/releases) | v0.5.2 (2018) | (none listed) | Blender | `.xmodel_export` | - | We read `.xmodel_export` ourselves |
| 18 | OpenAssetTools | [Laupetin/OpenAssetTools](https://github.com/Laupetin/OpenAssetTools/releases) | v0.34.1 (2026-11-18) | GPL-3.0 | CoD4, WaW, MW2, MW3, BO1, BO2 | Unlink / link fast files | raw assets | GrayWolf uses it for those games |
| 19 | Ninja Ripper | [ninjaripper.com](https://www.ninjaripper.com/) | 2.20 | proprietary | any DirectX game | Frame captures | `.nr` (Blender add-on) | No. **Hooks a running game: not allowed** |

Notes:
- "Not run" means the tool needs a running game, a modified game exe or injection. That is outside what the agents may do; the owner decides.
- GrayWolf, FModel, UE Viewer, Frosty and AssetRipper only read game files on disk. Even so, the agents do not run them against a game without the owner's OK.

## How Map Maker reads each one

Click **From game tool...**, then:

1. Pick the **Source game / tool**, or leave it on *Auto-detect*. The box under it shows what to do in that tool.
2. Pick the exported **file or folder**. The dialog says what it recognised:
   - GrayWolf: `<map>.glb` + `<map>_import.py` / `.map_ents`;
   - Husky / C2M: `<map>.obj` + `<map>.map`;
   - FModel: `.usda`, or a umap `.json`;
   - SWBF: a level folder with a `.wld`;
   - Cast / SEModel / xmodel_export / PSK / FBX files.
3. For a Radiant `.map` or an FModel umap JSON, set **Models folder** to the folder of exported models.
4. Click **Read export, then Import...**. `import_sources.py` writes, under `<map_export>\_sources\<name>\`:
   - `<name>.obj`: every mesh placed, in game units (inches, Z up);
   - `<name>_markers.json`: player start, zombie spots, perks / box / PaP / wall-buys, doors, play-area crop;
   - `<name>_source.json`: what was read.
5. The normal **Import map** dialog then opens with Units *in*, Up *z* and the markers filled in. Click **Import**.

Command line (same thing):

```
py -3.12 tools\import_sources.py tools
py -3.12 tools\import_sources.py detect <file or folder>
py -3.12 tools\import_sources.py convert <file or folder> [--source graywolf_map] [--models <dir>] [--units auto|m|cm|in]
py -3.12 tools\map_import.py import <out>\<name>.obj --units in --up z --markers <out>\<name>_markers.json
```

## Step by step, per game

### Black Ops 7 / BO6 / any Call of Duty (GrayWolf, offline)

1. In GrayWolf: **Load Game**, pick the game folder, then the **Maps** tab. Tick the map and export it with the default `.glb`. Images are not needed for Map Maker.
   - Command line: `GrayWolf.exe disk-export --game bo7 --install "<BO7 folder>" --out D:\zm_bo7_map_export\gw --type map`. Narrow it to the map's zone in the GUI.
2. In Map Maker: **From game tool...**, then pick the folder holding `<map>.glb`.
   - Sky meshes and tiny clutter (under 8 units) are left out.
   - Placed models keep their model names, so `vending_*` / `magic_box` / `packapunch` models become working machines.
3. Markers come from `<map>.map_ents`:
   - the start;
   - zombie riser / spawn spots;
   - perks, box, PaP, wall-buys (`weapon_upgrade`);
   - `zombie_door` / `zombie_debris` with their `zombie_cost`.

   With 8 or more spots, the play area is cropped to them + 2048, which cuts away the backdrop. Untick the crop if a part goes missing.
4. Notes:
   - BO6 / BO7 / MWIII entity strings use numbered keys. The reader guesses origin / angles / classname from the values, so check the start and spawns in the Checks tab.
   - BO6 / BO7 maps have no collision export: walls come from the visible geometry.

### Black Ops 3 and older Call of Duty (Husky / C2M / GrayWolf Radiant)

- **GrayWolf (offline, preferred):** export the map as above. Its `.glb` already holds the placed models.
- **Husky or C2M** (read a *running* game: owner only):
  1. They write `<map>.obj` + `<map>.map` (+ `_mapEnts.txt`).
  2. Export the models the `.map` names with GrayWolf / Saluki (Cast, SEModel, OBJ or xmodel_export).
  3. In Map Maker, pick the map folder and set **Models folder**. Models that are missing are listed in the log.
- **Our own BO3 maps:** already exported, `D:\zm_bo7_map_export\<map>\whole_map\<map>.obj`. Use **Import map...** directly.

### Unreal Engine games: Jedi Fallen Order / Survivor and others (FModel)

1. In FModel, pick the game and set its AES key if it has one.
2. Open the level `.umap`, then **Views > Export Session > World**, format **USD (.usda)**.
3. In Map Maker: **From game tool...**, pick the `.usda`. Blender (found at `C:\Program Files\Blender Foundation\Blender 5.2`) converts it headless.
4. Older route (experimental):
   - right-click the `.umap`, then **Save Properties (.json)**;
   - export its static meshes as `.psk`;
   - pick the `.json` and set **Models folder** to FModel's `Output\Exports`.

   Placements are read from `StaticMeshComponent` (with `AttachParent` chains) and `InstancedStaticMeshComponent` (`PerInstanceSMData`). Unreal is left-handed, so Y is mirrored into CoD space.
5. UE Viewer `.psk` / glTF: single meshes only (one building on a plaza).

### Frostbite: Battlefront II 2017 / Kyber (Frosty Editor)

1. Frosty Editor: find the mesh asset, then right-click, **Export**, FBX. See `memory: frosty-export-how` for the clicks.
2. In Map Maker: **From game tool...**, pick the `.fbx` (Blender converts it). A Frosty FBX that comes in at 1/100 scale is fixed automatically; `--scale 1` keeps it as it is.
3. Frosty has no level-placement export, so a whole level must be put together by hand: one `.glb` from Blender, or markers `props` with `mesh` paths.

### Unity games (AssetRipper / AssetStudio)

- AssetRipper 2.0: **Export > Primary content**, then pick the scene `.glb`.
- AssetStudio(Mod): export FBX, then pick the `.fbx` (Blender).

### Star Wars Battlefront 2004 / 2005 (swbf_tools)

Unmunge the level, then pick its folder (the one holding `world\*.wld`). This runs our `tools\swbf_level_to_obj.py` and sets Units *m*, Up *y*, Ground plane *off*.

### Any other mesh

- `.obj` / `.glb` / `.gltf` are read directly.
- `.fbx`, `.usd(a/c/z)`, `.abc`, `.ply`, `.stl` and `.dae` go through Blender.
- `.uemodel`, `.cast` and `.psk` also go through Blender when that add-on is installed (`E:\tools_dl\`). We read `.cast` and `.psk` natively anyway.

## Multiplayer and Ghosts maps as Zombies maps (2026-12-22)

In **From game tool...**, tick **Turn a Multiplayer / Extinction map into a Zombies map**. `mp_combine` becomes `zm_combine`, `mp_alien_town` becomes `zm_town`.

- Taken out: flags, bomb sites, team spawns, killstreak and match logic, and the clips and triggers that belong to them. Kept: geometry, collision, lights, models.
- Added: a start zone and locked zones, buyable doors, barricades, spawners in every zone, wall weapons, Mystery Box, perks, Pack-a-Punch, power, and the walk points. All of it is in `entities.json` of the hand-over folder.
- `tour_report.md` says PASS or FAIL for every check. It is an offline walk test, not a test in BO7. After a FAIL the Map Maker asks before it goes on.

**Ghosts (IW6).** Two kinds of export folder are read: GrayWolf (`maps`, `models`, `anims`, `images`), or Husky for the map with Greyhound for the models, pictures, animations and sounds. Pick that folder in the window, or run:

```
py -3.12 tools\import_sources.py ghosts <folder>                          lists what is in it
py -3.12 tools\import_sources.py ghosts <folder> --out <new folder>       makes every map in it
        [--map mp_alien_town] [--extinction preserve|zombies] [--zones N] [--no-assets]
```

- `preserve` (the default) keeps the places of hives, drill, Cryptid spawns, barriers and checkpoints in `entities.json` as rows that do nothing (`extinction_<kind>`). `zombies` leaves them out. The Cryptid, drill and hive models stay in both.
- Husky writes no entity list. Put it as `<map>_map_ents.txt` into `<folder>\entities`. Without one the tool still works, but it has to guess the play area.
- GrayWolf writes the entity list itself. The tool takes `<map>.glb` with `<map>.materials.json`, `<map>_collision.json` and `<map>.map_ents` beside it. The map is in inches, the models are in cm; both are handled.
- The play area of an open map comes from the AI path points (200 or more) and the invisible player walls. Parts that no zombie can walk to are closed off with an invisible wall, and the log says how many.
- Moving parts (`brushmodel_<n>`) stand at the place of their entity. The living tissue round the hives stays in `preserve`, its burnt rest in `zombies`; both are drawn but not solid, because no script takes them away.
- The tour row "converter's own walk reaches everything" uses only the converter's code on the finished file. If it fails, the map is not usable, whatever the other rows say.
- Leaves and grass on models are drawn but not solid. A road or rock with `light_` or `vista` in its name counts as floor.
- `assets\rig-results.json` lists every model with its weapon bone, idle, voice and missing pictures.
- A full export with several hundred models takes about an hour. The maps are made first. `--no-assets` makes only the maps (minutes).
- Steep stairs and ledges that Cryptids and players climbed but zombies can not walk get ramps (raised steps of at most 17), only where that joins places that were used in the old mode. Doors and gates of the old mode that cut the map in pieces are taken out.
- "The whole map is used" counts how many places of the old mode (players, enemies, AI paths) are in the new play area; under 50 % is a FAIL.
- Parts of the map that had a way only for the old mode (ladder, lift, jump) get new stairs or catwalks through free air (`mp_joins.py`), but only parts where players had something to do. "places players used" counts loot, lockers, bombs, hives and traps; under 80 % is a FAIL.
- State 2026-12-23 (GrayWolf 0.17.0, zombies way, offline walk test, all PASS; places players used / all old places): Point of Contact 148 of 148 / 77 %, Awakening 406 of 418 / 89 %, Exodus 164 of 164 / 67 %, Mayday 168 of 179 / 62 %, Nightfall 290 of 315 / 70 %. Husky and Greyhound folders were only tested with self-made files. Nothing was played in BO7.

## Formats `import_sources.py` reads without other software

| Format | From | Notes |
|---|---|---|
| glTF / GLB | GrayWolf, AssetRipper, FModel, Blender | node transforms, `EXT_mesh_gpu_instancing`, embedded / external / data-URI buffers. Draco / meshopt compressed: use Blender |
| Cast | GrayWolf, Saluki, Greyhound, atlas | Model + Mesh nodes, Instance nodes (scene files that reference other `.cast` files). Units default to cm (GrayWolf's setting) |
| SEModel | Greyhound, Saluki, GrayWolf | spec from dtzxporter's plug-in. Default cm |
| xmodel_export | GrayWolf, Greyhound, Blender-CoD | versions 6 / 7, inches |
| OBJ | Husky, C2M, anything | `z-up` / Husky / C2M headers mean Z up |
| PSK / PSKX | FModel, UE Viewer | cm, Unreal axes (mirrored into CoD space) |
| Radiant `.map` | Husky, C2M, GrayWolf `--map-radiant` | `misc_model` / `script_model` placements (origin, angles, modelscale). Brushes are not read |
| `.map_ents` / `_mapEnts.txt` | GrayWolf, Husky | CoD entity string, named or numbered keys, turned into markers |
| FModel umap `.json` | FModel | experimental, see above |

## Hook proposal for `map_import.py` (owner / map_import owner to apply)

This lets **Import map...** take `.cast` / `.semodel` / `.xmodel_export` / `.psk` / `.fbx` / `.usd*` directly, not only through **From game tool...**. Three small edits; nothing else changes.

1. Imports, after `import map_maker_core as M  # noqa: E402` (line 41):

```python
import import_sources as IS  # noqa: E402   11-30 SOURCE TOOLS: Cast / SEModel / xmodel_export / PSK / FBX / USD readers
```

2. `load_mesh()`, first lines after `ext = os.path.splitext(path)[1].lower()`. This replaces the `.fbx` SystemExit:

```python
    if ext in IS.NATIVE_EXTS:          # read by import_sources.py, already in game units (inches, Z up)
        return IS.load_groups(path, log=lambda s: print("  " + s)), "z"
```

3. `import_mesh()`, right after `up = up0 if up == "auto" else up`:

```python
    if os.path.splitext(path)[1].lower() in IS.NATIVE_EXTS:
        units = "in"                   # import_sources.load_groups returns game units
```

After this, in `map_maker.pyw` `import_map`, the file filter can list `*.cast *.semodel *.xmodel_export *.psk *.pskx *.usda *.usd`, and the FBX "convert first" message can go.

## Files

- `tools\import_sources.py`: detection, readers, Blender bridge, markers, CLI.
- `tools\map_maker.pyw`: **From game tool...** button and dialog; `import_map(path, preset)` takes the prefilled values. Backup: `D:\zm_bo7_backups\1130_0736_sourcetools\map_maker.pyw`.
- Downloads: `E:\tools_dl\DOWNLOADS.md` (Cast plug-in v2.01, UEFormat v10, io_scene_psk_psa 7.1.0, FModel nov-2026; not unzipped, not run).
- The exes need a rebuild to include `import_sources.py`: `E:\bw_tools_build\venv\Scripts\python.exe -I E:\bw_tools_build\build.py map_maker blackwing_studio`.
