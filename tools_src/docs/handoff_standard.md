# Handoff standard: one folder per map for a future BO7 loader (11-30)

`tools\handoff_standard.py` writes the same, complete folder for every map, so a future supported BO7 model / map
loader (a Kronos model loader, Hina's BO7 ZoneTool, or another linker) gets everything in one place. It is offline,
file-level tooling: it reads the BO3 `.map` sources, GrayWolf exports, the map export rooms and the LEGO `.blend` rigs,
and writes only under `D:\zm_bo7_handoff\`. It never launches BO3 or BO7, never injects anything and never downloads.

Nothing in these folders is loaded by BO7 today. See `3d_models_plan.md` and `bo7_map_asset_pathways.md` for what can
load now.

## Commands

```
py -3.12 -I tools\handoff_standard.py build giant        (or harvest, mustafar, blackwing, all)
py -3.12 -I tools\handoff_standard.py validate all
py -3.12 -I tools\handoff_standard.py rigs               (refresh the shared LEGO rig cache only)
py -3.12 -I tools\handoff_standard.py list
```

Options: `--skip-geometry` (reuse the last geometry), `--skip-rigs`, `--bw-models` (also run `model_convert.py` on the
room geometry, no `.cast`), `--no-hash` (validate without re-hashing), `--out DIR`.

## Folder layout (`D:\zm_bo7_handoff\<map>\`)

| path | what |
|---|---|
| `manifest.json` | schema `blackwing_handoff_standard` 1.0, units inches, axis Z up, map + BO3 name, counts, source files with SHA-256, every file in the folder with bytes + SHA-256, the Map Maker's BO7 host placement (not applied) |
| `README.md` | the format, written per map |
| `entities.json` | every entity with a normalized `role` |
| `models.json` | every model: count, local bounds, triangles, source path, materials; textures with size, alpha, semantic, normal layout and DDS target |
| `geometry/rooms/<room>/<room>.gltf + .bin` | world geometry per room, one primitive per material |
| `geometry/rooms/<room>/<room>.obj + .mtl` | the same room as OBJ |
| `geometry/textures/` | the textures the rooms use (PNG) |
| `geometry/manifest.json` | the room list in the `blackwing_visual_bundle` v1 layout (so `model_convert.py` can run on it) |
| `rigs/<key>/` | LEGO character: `.gltf` + `.bin` + textures + `.rig.json` (bone list, counts) |
| `rigs/index.json` | every rig, bone count against BO3's 384-bone limit |
| `validation.json` | the last `validate` result |

`rigs/` holds hard links to `D:\zm_bo7_handoff\_shared\rigs\`, so all four maps carry the full rig set without using
the disk space four times. Each map folder still works on its own when it is copied.

## Frame

- BO3 source world: Radiant world coordinates for our maps and GrayWolf world coordinates for The Giant.
  **1 unit = 1 inch, Z up, right handed.**
- Angles: `[pitch, yaw, roll]` in degrees (Radiant order). A model faces +X at yaw 0.
- glTF: the mesh and skin data stay in inches / Z up. The single root node `cod_to_gltf` (scale 0.0254, Z up to Y up,
  the same matrix GrayWolf uses) makes viewers show it in metres / Y up. A loader that wants game units reads the
  mesh data and skips that node. Checked in Blender: the Harvest barn imports at 80.87 m, which is 3184 in x 0.0254.
- The Map Maker's BO7 placement (anchor + yaw + level offsets) is only recorded, in `manifest.json` `bo7_placement`.

## Where each map's data comes from

| map | entities | geometry | rooms |
|---|---|---|---|
| The Giant (`zm_factory`) | GrayWolf `zm_factory.map_ents` + the GLB's static models, dynamic entities, lights and brushmodels | GrayWolf `zm_factory.glb`, split by `handoff_standard.py` with numpy in the `visual_bundle` v1 layout (the flattened map has about 18M triangles, too many for `visual_bundle.py`'s pure-Python reader) | the `imp_giant_lf` streaming rooms, moved back to the source frame with `visual_bundle.level_offsets` |
| Harvest Feast, Mustafar, Blackwing | the Radiant `.map` in the BO3 project `map_source\zm\`, with `misc_prefab` contents expanded from the mod tools `_prefabs`; script-placed perk machines from the map export's `room.json` (`perks.json`) | `D:\zm_bo7_map_export\<map>\whole_map\<map>.obj`, split by `tools\visual_bundle.py export` (called as a program) | the BO3 zones from the map export's `rooms\<room>\room.json` |

## entities.json

Every row has `id, source, source_index, classname, targetname, target, script_noteworthy, origin, angles, model, kv`
(all key/values), `role` and `subtype`. Brush entities also carry `brush_bounds` (world box of their brushes).

Roles: `spawn_player, zombie_spawn, window, door, perk_machine, mystery_box, pap, power, wallbuy, teleporter, trap,
ee_part, light, prop, gum_machine, zone, other`. `gum_machine` (GobbleGum) and `zone` (player volumes) were added to
the requested list. Anything else is `other`, with its classname as the subtype.

Interactables (perk_machine, mystery_box, pap, power, wallbuy, teleporter, trap, gum_machine):
- One **primary** entity per machine or buy has `"interactable": true`. Fx structs, damage zones, look triggers,
  random-perk spots and prefab children of the same machine have `"interactable": false` and `part_of`.
- `visual_origin` + `angles` (+ `visual_angles` / `visual_entity` when the trigger is the primary).
- `interact_origin` + `interact_radius` + `interact_source`. This comes from the `.map` trigger brush, a
  `trigger_radius` radius, or the entity's own trigger. When the game spawns the trigger by script, a default per role
  is used (64, teleporter 72) at the footprint centre, 48 units up.
- `footprint {mins, maxs, source}` is the visual model's world box. It comes from model bounds: the map export OBJ, the
  BO3 `model_export` `.xmodel_export`, or a GrayWolf mesh, including the zbarrier board models. Otherwise it is a
  default box per role. A wider BO7 stand-in can use it to stay back from walls.

Doors and debris (`role door`):
- The trigger row has `cost`, `gameplay.flag`, `blockers` (the ids of the moving parts, `subtype blocker`),
  `clip_mins` / `clip_maxs` (world box) + `clip_angles` + `clip_source`, and the trigger brush as the interact data.
- Clip source order: the blocker brushes, then the blocker model bounds, then the trigger brush.
- On The Giant, the blocker brushmodels are clip-only and are not in the GLB. Its clips are therefore estimated from
  the verified marker doors (position, along, width): `clip_source` says "estimated".

Windows (`role window`, subtype `zbarrier`) get a default barrier box (64 wide, 96 high) as `clip_mins/maxs`.

Wall-buys carry `gameplay.weapon` + `gameplay.cost` from the map's weapons CSV (fallback `zm_levelcommon_weapons.csv`).
Perks carry `gameplay.perk` (the BO3 specialty or our perk id) + `gameplay.perk_name`.

## models.json

- `models[]`: `name, count, roles, kind, bounds` (model local), `triangles`, `triangles_placed`, `source`,
  `source_kind` (`map_export_obj`, `bo3_xmodel_export`, `graywolf_glb_mesh`, or "not exported"), `materials`.
- `textures[]`: `file, width, height, mode, alpha_used, power_of_two, semantic` (albedo / normal / gloss / ...),
  `dds_target`, `dds_alternatives`, `dds_bytes_with_mips_estimate`, `target_status`.
- Normal maps also carry `normal_layout`:
  - `layout`: `tangent_rgb`, `xy_in_RG_z_reconstructed`, `xy_in_RG_plus_packed`, or `swizzled_xy_in_AG (DXT5nm style)`;
  - `x` / `y` / `z`: the channel that holds each, or null;
  - `extras`: any packed gloss / occlusion / unknown channels;
  - per-channel mean and standard deviation, and how far B is from the Z rebuilt from RG.

  A converter can split the channels from this record without reading the materials again.

**DDS targets are an ASSUMPTION (expected, unverified).** We expect an IW-engine builder to want BC1 (albedo, no
alpha), BC3 (albedo with alpha), BC5 (RG tangent normal, Z reconstructed), BC4 (one channel) or BC7 (high quality).
BO7's exact normal map format has not been confirmed.

## Rigs

- `rigs/<key>/<key>.gltf` is a LEGO figure weighted on our BO3 player skeleton `zm_player_rig` (117 bones; each LEGO
  part is rigid on one bone, made by `tools/lego_fit.py`).
- The source is the newest `D:\zm_wt\lego{2,3,4}_work\<key>\<key>_true.blend`.
- Exported by Blender in the background (`blender -b`, `tools/handoff_rig_export.py`) with the skeleton and skin, and no
  animation.
- BO3 refuses bodies over **384 bones**. `rigs/index.json` lists every rig's bone count and `within_bo3_bone_limit`.
  BO7's limit is unknown.

## validate

`validate` checks:
- the schema and units / axis of `manifest.json`, `entities.json`, `models.json` and `geometry/manifest.json`;
- every listed file exists with the same size (and SHA-256 unless `--no-hash`);
- every room's `.obj/.mtl/.gltf/.bin` and every texture a glTF references exist;
- `.bin` sizes match;
- no NaN or infinite coordinates in entities, footprints, model bounds or glTF accessors;
- every primary interactable has interact and footprint data;
- rig bone counts against 384.

Warnings (not errors):
- an interactable whose `interact_origin` lies more than 24 units outside its footprint (players could buy through a
  wall);
- a door trigger without a clip volume;
- missing textures.

## Results (11-30)

See the group chat post `main pc helper HANDOFF STANDARD (11-30)` and each map's `validation.json`.
