# Universal Port (`tools/bw_port`)

One way for guns, characters and maps of any game. Files in, files out. It starts no game, writes nothing into `cod25`, changes no DLL and builds no EXE.

```
any game's file -> adapter (cod | generic) -> one raw shape in memory -> bones, pictures, clips, sounds, numbers -> <kind>_manifest.json + folder -> the project's own checks
```

| Kind | Command (in `tools/`) | Window |
|---|---|---|
| Gun | `py -3.12 -m bw_port weapon <file or folder> --out <folder>` | `bw_universal_port.pyw` |
| Character | `py -3.12 -m bw_port operator <file or folder> --out <folder>` | the same |
| Map | `py -3.12 -m bw_port map <file or folder> --out <folder> [--extinction preserve\|zombies] [--entities places.json] [--units m\|cm\|mm\|in\|ft\|wu\|jms]` | the same |
| Same schema? | `py -3.12 -m bw_port compare a_manifest.json b_manifest.json` | |
| JSON Schema files | `py -3.12 -m bw_port schema --out <folder>` | |

`--set field=value` sets one field of the preset by hand (`archetype=smg`, `faction=DARK`, `head=../head/head_LOD0.cast`). A whole preset lies beside the model as `<model>.preset.json`; its fields are listed at the top of `bw_port/adapters.py`.

## What comes in

| Adapter | Guns and characters | Maps |
|---|---|---|
| `cod` | `.cast`, `.semodel`, `.seanim` of Greyhound, GrayWolf, acts; `.xmodel_export` (text) of the Mod Tools; the folder of one model | GrayWolf `.glb` (+ `.map_ents`, `.materials.json`, `_collision.json`), Husky `.obj` (+ `.mtl`, `.map`, entity list), BO3 `.map` |
| `generic` | `.glb`, `.gltf`, `.fbx` (through Blender), `.obj` | the same four, with an optional list of places |

## Maps of two more games: Toontown: Corporate Clash and Halo

Both have an adapter of their own that only makes or finds a model file with a list of places. After that they are maps like any other.

| Game | Command | Unit |
|---|---|---|
| Corporate Clash | `py -3.12 -m bw_port map <unpacked files or the game's folder> --adapter ttcc --areas ttc` | 1 unit = 1 foot |
| Halo (MCC) | `py -3.12 -m bw_port map halo_exports/lockout --adapter halo` | 1 world unit = 10 feet; `--units jms` for a file of the editing kits |

**Corporate Clash.** Panda3D reads the files in a Python of its own: `py -3.12 -m venv panda_venv`, `panda_venv/Scripts/python -m pip install panda3d numpy pillow`, then `BW_PANDA_PYTHON=<its python.exe>` and `BW_TTCC_EXPORTS=<empty folder, 3 GB>`.
The installed game is only read; an archive with a password stops everything. `--areas`: `ttc dd ot dg mm br oz dl gz gs` are the playgrounds, `ttc+streets` one with its streets, `ttc+tt_2200` one street, `town` the biggest piece where every area is joined (17 of 40: Central, Docks, Melodyland, The Brrrgh and the streets between them), `world` everything that finds room.

- The game's own unseen walls come along as `bw_clip_player` (solid, never drawn), so a map ends at its fence and not in the scenery behind it. Long low walls (hedges) get 8 feet more: nobody hops past a closed door.
- Water is a floor. The game's people swim, zombies do not. Unseen shapes under it keep everyone away from the bottom.
- People, robots, fishing, mini games and triggers stay behind. Of their places only the points are used, as proof where a floor is.
- **Putting areas together.** The game loads one area at a time, and laid out flat its streets run through each other. So two areas stand mouth to mouth at the tunnels that name each other, the way between them is made as long as needed (60 to 900 feet), and the scenery of one area goes where another one stands. Every such tunnel is cut free and gets one straight way through. The town has loops that do not close on a flat floor: those tunnels stay shut and are listed as `shut_tunnels`, an area without room as `no_room` in `<map>.report.json`.
- In December the game's own files hold snow where grass is: every grass picture is the same white one, and the big grounds are grey. The tool puts grass back (the game's one green grass picture, and a green of ours on the grounds) and counts it in the report. The Brrrgh keeps its snow.

**Doors and scenery, for every map that is no Zombies map yet.**

- A door is asked on the real shapes: when a lamp, a railing or a barricade beside it leaves a zombie less than 38 units, the parts are built again with the door in another place, up to eight times. Doors that stay too tight are a FAIL in the tour report.
- Land one can only climb to, without a place where the old mode put people, is scenery and is closed off.
- Where only the converter's walker sees a way past a closed door, a box closes it.
- One or two spawners on a roof no zombie gets off are taken out (named in the report); more than one in ten stays a FAIL.
- A map longer than 9000 units from its start says so in its own list (`bw_reach`). No map of that size was ever loaded in BO7.

**Halo.** It reads `.gltf`, `.glb`, `.fbx`, `.obj` that you exported yourself; it does not open `.map` files. Kill zones, spawn boxes, sky and other helpers go by name. Glass, grates and railings are checked: a name that says see-through with a solid picture is flagged. Tried on made-up samples only, never on a real Lockout.

## What comes out

Every folder has the manifest, `manifest.json` (hand-off), `entities.json`, `models.json`, `geometry/`, `textures/` (DDS: colour BC1/BC3 or BC7, normal BC5, roughness and occlusion BC1) and `validation.json`.
Guns and characters also have CAST + glTF, `anims/*.seanim` (30 per second, inches) and `rig-results.json`. The glTF has the skeleton, the weights and the pictures (PNG copies of the DDS, at most 1024, in `geometry/textures/`); the one of the whole character (`operator`) and of the gun in the hands (`viewmodel`) also has the clips. Bones of a clip that the model does not have, such as the hands, are only in the `.seanim`.
A gun's own sounds are copied into `sounds/<event>/`.
Maps also have `collision.json`, `nav.json`, `tour_report.json`, `<map>.map_ents`, and `geometry/scene.glb` with its `.materials.json` and `.map_ents`: that one goes into the map tools. The `rooms/*.gltf` of a map are still shapes with material names; the pictures lie in `textures/` under the same names.

The folder can be moved: every path in it counts from the folder itself, and no path of this PC is written into it. Of the source files only the name and the SHA-256 are noted.

`flags` in the manifest is the honest list: `info` = a stand-in was used, `review` = a person has to look, `error` = the check fails.

## What a model file may name

A `.gltf`, `.mtl` or preset that came with a download may only name files of its own: pictures and data in the folder of the model, a preset also in the folder above it, a map's material list inside its export. Everything else is left out (`picture_outside`) or stops the run, so a stranger's file can not put a picture of this PC into a result. A preset given with `--preset` or `--set` is trusted.
Not covered: an `.fbx` is opened by Blender, which follows the picture paths in the file. Look at an unknown FBX before you pass its result on.

## Clips that count from the rest pose

CAST says it per curve, SEAnim per bone or for the whole file. All of them are written as plain places and turns. GrayWolf leaves the word out of its SEAnim files; then the keys decide (`bw_asset_readers.infer_translation_modes`) and the clip gets a `review` flag.

## Where the work is really done (nothing is written twice)

| Step | Module |
|---|---|
| CAST and rig, BO7 skeleton with `tag_weapon_right`, rig check | `bw_operator_rig.py`, `bo3_character_to_ff.py` |
| bone names of other games, `.xmodel_export` | `own_character.py`, `cross_porter_core.py` |
| DDS | `bw_operator_materials.py` |
| co-op number and skin, voices | `bw_operator_coop.py`, `bw_operator_handoff.py` |
| reading maps | `import_sources.py`, `map_port/mp_source.py` |
| Zombies parts, walk test, hand-off of a map | `mp_to_zm.py` |
| thinning, small collision boxes | `model_convert.py` |
| still glTF, hand-off folder and its check | `handoff_standard.py` |

New here: the schema (`schema.py`), reading glTF with bones and clips (`model.py`), bones and clips in the finished glTF (`rigged.py`), sockets measured on the shape (`bones.py`), stand-ins per kind of gun (`archetypes.json`), convex collision (`solid.py`).

## Checks of a map's collision

Every walk point of `nav.json` must have ground (at least 98 %: somewhere under a body 32 wide, at most 40 below, because the walk net has cells of 32) and nothing at knee, chest and head height (at most 2 % blocked). Doors, boards and lifts are not in the still collision: they stand under `movers` with the model key of their entity.
Flat faces are exact plates, closed convex parts exact bodies. What is left becomes small boxes, 8 thick near a place somebody can stand, 16 elsewhere.

## Limits, said plainly

* BO7 has never loaded one of these folders. PASS means the files are right, not that the game shows them.
* No way to load a new clip or a new sound into BO7 is proven. The source's clips and sounds are kept as files; in BO7 the clip and the sound bank of the named stock gun stand in (`bo7.mode: stock substitution`).
* A model without a skeleton is put on the nearest bones. It moves, but it needs a look.
* From a BO3 `.map` outside the Mod Tools' `mp` folder only straight bodies are read, no prefabs, patches or models.
* What makes a map a Zombies map is its entity list, not its name. A map that already is a Zombies map gets nothing built in, and its walk test is NOT RUN here.
* Compressed glTF (Draco, meshopt) is refused: export without compression or as FBX.
