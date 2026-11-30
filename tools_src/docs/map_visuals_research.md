# Imported maps: routes to visuals (research, 11-30)

Owner goal: "copy and paste the WHOLE map" from other games into BO7 (Kronos v1.42), the look as well as the collision. Today `tools\map_import.py` gives invisible wall tiles (cloned host `script_brushmodel`s) plus a few BO7 look-alike props (`visible: 5` in the Mustafar project budget).

**Method.** Read-only. I read the Kronos install, the kronos-data index and wiki, our docs (`real_geometry_roadmap.md`, `own_map_port_tool.md`, `bo3_asset_port.md`), the 4,635 GrayWolf material exports in `E:\zm_bo7_propmatch\gw` and `E:\zm_bo7`, `data\prop_match\bo7_props_all.json` (2,950 props), the mantis probe (`kronos\geo_port_probe\zm_sat_mantis.json`) and the BO7 GSC dump (`E:\zm_bo7_voices\gsc_dec`, 2,170 files). I also read public web pages. I launched nothing, installed nothing and downloaded nothing. The scratch scripts I used are listed in section 6.

---

## 0. Short answer

| rank | route | works | gives | effort | risk |
|---|---|---|---|---|---|
| 1 | **Visible stand-in panels along the wall lines**, streamed with the rooms (section 2.1) | **today** | The real layout, visible, in BO7 materials | 2-4 days | entity cap (medium) |
| 2 | **Visible blocking props as the tiles themselves** (rock cave walls and similar) (2.2) | **today** | Look and collision in ONE entity, which frees budget | 1-2 days on top of 1 | the shape fit is rough |
| 3 | Lighting look per room, plus FX glow strips and outlines (2.3) | today | mood, readability | 1 day | low |
| 4 | **Kronos image re-skin of named slots on carrier models** (3.1) | **with effort; the in-game test has not been run yet** | Two-tone "stencil" textures, or a pattern on energy planes. **Not** full-colour source textures | 1 h test, then 1 week | medium (global side effects) |
| 5 | Kronos adds model, material or zone loading (4.1) | needs Kronos | the real thing | n/a | n/a |
| 6 | hinatyu's "CoD-Engine ZoneTool" released publicly (4.2) | needs a third-party release | real fastfiles and xpaks, a 1:1 port | n/a | unknown (online/ban risk unknown) |
| 7 | Our own native mesh swap (gates G1/G2, `real_geometry_roadmap.md` §4 #3) | needs an owner decision | real visuals | 4-6 months | high |

**Bottom line:**
- Real source textures and meshes are **not reachable with Kronos v1.42**.
- The best we can ship now is a **visible layout**: BO7 panels and rock walls placed on every imported wall line, near the player only.
- If the texture test passes, energy-wall or two-tone panels can carry patterns from the source map. Section 3.1 says why it can never be full colour.

---

## 1. What Kronos v1.42 can load (answers to Q1)

| question | answer | evidence |
|---|---|---|
| Model, xmodel, material or mesh entry type? | **No.** | The kronos-data `index.json` (schema 1, 30 items) has only types `ui` and `script`. Its files are `images/*.png` (1,631), `scripts/*.gsc` (100), `lua/*.lua` (75) and `mod.json`. The wiki says "Anything else is rejected". The DLL has no model, material or zone loader (`own_map_port_tool.md` Q1, `real_geometry_roadmap.md` §1.3). `Assets\MapEnts\SpawnVars`, `Rawfiles`, `Scripts` and `StringTable` are empty folders that nothing reads. |
| Asset folders that do work | `Assets\Images` (PNG → a fabricated 64-byte GfxImage, max 4,096), `Assets\Audio` (OGG by name or `hash_<hex>`), `Assets\Camos` (overwrites **weapon** camo image slots, asset type 113), `Assets\Lua`, plus GSC in `custom_scripts` and `mods\*\scripts`. | `real_geometry_roadmap.md` §1.2 |
| Can an image override target a specific material's texture? | **Only by image NAME.** Kronos answers asset lookups of type 14 (image) whose hash equals XHash(file name). There is no `hash_<hex>` form for images (Audio has one), and there is no per-material targeting. | `bo3_asset_port.md`; I re-verified the hash here: `c_zmb_reveal_cloudy_tile` → `78d690db79305c6d` |
| Do world materials pick the override up? | **Unknown.** Materials link their images by hash across zones, so it is plausible, but nobody has tested it. The staged texture test (section 3.1) answers it. | `bo3_asset_port.md` "Unknown until the in-game test" |
| Scope | **Global.** One image name means one image for every map, mode and instance. The only switch is per mod: `mods\<id>\images` loads like `Assets\Images` when the mod is enabled (probably needs a game restart). There is no per-map scope. | wiki; the `mods.json` enabled list |

**Why the re-skin is so limited.** I scanned all 4,635 exported BO7 materials:
- **0 albedo (semantic 0x47) and 0 normal (0x48) slots have a known name.** They are all `ximage_<hash>`.
- I tried 20 suffixes × 8 prefixes on the material and model names (`_c`, `_col`, `_albedo`, `_nml`, `~`, `mtl_`…) against **5,328** unnamed albedo and normal hashes. **0 hits.**
- So the base colour of a BO7 world prop **cannot be replaced** through Kronos.

The named slots are:

| semantic | count | what it is |
|---|---|---|
| thermal maps (0x05) | 1,515 | |
| layer masks m0/m1/m2 (0x61/0x71/0x81) | 648 / 573 / 77 | |
| weapon `_dmg` / `_dm` | 482 / 239 | |
| FX masks (0x1B) | 59 | |
| one true colour map: **`highway_flag_0_c`** | 1 | cloth flag (`highway_flag0_racing`, 54x22x97, hornet) |

The full list is in the scratch file `named_slots.csv` (section 6).

---

## 2. Works today

### 2.1 Visible stand-in panels on every imported wall line (recommended first)

**Idea.** For each wall run in the import plan, add visible BO7 thin props, scaled with `setscale` (uniform scale, proven on visuals), next to the invisible collision tiles. They stream with the same room loader.

**Best universal carriers.** These are in `ingame_zm` or `global*`, so they load on every Zombies host with no `loadinfiltransient`:

| model | size (in) | tris | look | note |
|---|---|---|---|---|
| `zm_forcefield_test_plane` | 8 x 300 x 224 | 4 | blue energy barrier (blend) | **Top pick.** One panel at scale 1.18 = 354 x 264, which is the median imported wall height (264). Very cheap to draw. Reads as "hologram walls". |
| `door_metal_roller_01_closed_large_03` | 3 x 149 x 124 | 2,334 | metal roller door | solid industrial wall; scale 2 = 298 x 248 |
| `t10_zm_door_water_01` | 8 x 370 x 168 | 628 | | long; few panels |
| `t10_zm_door_metal_gate_01` | 4 x 109 x 94 | 372 | gate / fence | |
| `me_corrugated_metal4x8` | 48 x 1 x 96 | 212 | corrugated sheet | `global_shared_mp` |

**Per-theme carriers.** These need their zone loaded on the host. The probe proved the rock walls spawn on mantis.

| theme | models | note |
|---|---|---|
| Mustafar / lava | `me_rock_cave_wall_bend_01_dark`, `_corner_01/02_dark`, `_corner_01/02/03_skirt` | 45-90 x 114-185 x 98-152, ~8k tris each. These also **block** (see 2.2). |
| Sci-fi | `sat_zm_platform_door_metal_02` | 160 x 2 x 184, 12 tris, firefly. A flat metal panel. |
| Sci-fi | `sat_zm_ashwood_door_metal_01/02` | 408/256 x 8 x 166, firefly |
| Farm / wood | `barrier_wooden_slats_02_…_128x128_damaged_01`, `sat_construction_wall_farm_shed_swatch_01/02`, `barrier_chain_link_fence_96_01_b` | |

**Count estimate, Mustafar `imp_mustafar_m_lf`.**
- Input: 1,681 wall boxes (1,106 wall, 560 block, 15 door) in 135 rooms. Wall height: median 264, max 363.
- Method: the union footprint rasterised at 16 units per room; exposed perimeter **540,224 units**. Both faces of a thin wall are counted, and one thin panel shows both, so the real numbers are about 50-100% of the figures below.

| panel width | total | per room median | p90 | max |
|---|---|---|---|---|
| 96 | 5,672 | 36 | 80 | 131 |
| 128 | 4,259 | 27 | 60 | 98 |
| 192 | 2,861 | 18 | 40 | 66 |
| 256 | 2,161 | 14 | 30 | 49 |
| ~350 (force-field plane x1.18) | ~1,550 | ~10 | ~22 | ~36 |

**Budget.** These numbers are measured in `geo_port_dbg\imp_mustafar_m_lf.json`:

| item | entities |
|---|---|
| host base | 437 |
| work cap | 740 |
| hard cap | 820 |
| collision tiles live today | 160-310 |
| **headroom left today** | **0-140** |

Proposed rules:
1. **Visible ring smaller than the collision ring.** Panels only for the player's own room, plus rooms whose bounds are within 300 units. That is usually 2-4 rooms, so **about 30-90 panels** at 256-350 width.
2. **Hard visible cap 120.** Draw the nearest walls first, and stop when `map entities > 700` (below the 740 work cap).
3. **Reuse the room-level streaming rules:** whole rooms only, hysteresis, rate limit, never force-load. The two crashes came from churn at the cap (handoff issue 2).
4. **Merge collinear wall boxes into runs before choosing panels.** Many boxes are 64-96 unit cells, so per-box panels would waste 2-3x the entities.
5. **Offset each panel 2-4 units out of the tile face**, so the wall face shows and not the panel edge. Use both faces only for thick blocks.
6. If headroom is still short, drop the collision radius from 600 to 450 while visuals are on.

**Effort:** 2-4 days.
- Panel planner in `map_import.py`: runs, panel choice and scale per run, yaw from the run direction.
- A template switch `@VIS@` in `bo3_room_to_bo7_geo.py`: 0 for Harvest, like `@SNAP@` / `@RR@`.

**Risk:** medium (entity churn). Rotation uses the IW convention already in the tiler.

**First experiment in game.**
1. Forge World Builder (F8) on Paradox. Spawn `zm_forcefield_test_plane` and `door_metal_roller_01_closed_large_03`.
2. Check that they appear, `setscale` 1.2 / 2.0, and how they look from both sides. Answer: is the force field visible from behind, and is it too bright?
3. Then rebuild the Mustafar pack with `@VIS@=1` limited to ONE room, run the self-test, and read `map entities` in the log.

### 2.2 Visible blocking props as tiles (look + collision in one entity)

- The mantis probe (`models_blocking = 10 of 60`, `models_hidden_block = 0 of 60`) shows some props block the player **only while visible**:

  | props | trace hits |
  |---|---|
  | `me_rock_cave_wall_*` | 3-18 |
  | `sat_signage_wall_locale_02_guild_shield` | 7 |
  | `me_pillar_stone_ornate_corinthian_01` | 6 |
  | `military_crate_large_stackable_02` | 4 |
  | `container_barrel_plastic_01_closed` | 2 |

- The importer's `m:<model>` tile class hides such props today (`setmodel` + `hide()`, template line ~1903). Hidden, they do not block.
- For Mustafar the dark wet cave-wall set looks right. Covering "block" boxes (560 of 1,681) and wall corners with **visible** rock pieces turns each into one entity that is both seen and solid. That **saves** entities against 2.1.
- **Effort:** 1-2 days: a `visible_ok` flag per blocking prop class in the catalog, and a tile class chosen by box shape. **Risk:** the shapes are irregular, so players can slip through gaps. Keep a brush-clone tile behind long runs.
- **First experiment.** In the probe or Forge on mantis, place `me_rock_cave_wall_corner_02_dark` visible and walk into it from 4 sides. Then try `setscale 1.5`, to check whether the blocking scales with it.

### 2.3 Cheap extras (today)

- **Room looks:** `visionsetnaked`, `setsuncolorandintensity` (19 uses in the dump), `setgameprops` and the lighting banks. Already documented in `own_map_port_tool.md` Q4.
- **FX strips:** `playfx` (314 uses), `spawnfx` (32) and `triggerfx` (41) can put glows or embers along wall bases (lava for Mustafar).
  - FX names are hashed, so only FX we can name from working mods or the dump are usable.
  - `spawnfx` creates an entity, so it counts against the budget. Use it sparingly, for example only at doorways.
- **Outlines:** `hudoutlineenable` (31 uses) can outline the stand-in panels for readability.
  - It is unknown whether it outlines a brush-clone tile; a clone probably has no draw surfaces.
  - **Test:** `tile hudoutlineenable(...)` on one tile.
- **Not usable for walls:**
  - `setshader` / `newhudelem`: HUD is screen-space only. It can show Kronos PNGs, but not in the world.
  - `setwaypoint`: world-anchored 2D icons, 5 uses.
  - `drawline` / `box` / `sphere`: debug draws, almost certainly stripped in retail.

---

## 3. Works with effort

### 3.1 Re-skin carriers through Kronos images (answers to Q2)

**Limits:**
- Overrides are global and by name only, and **no albedo has a known name** (section 1).
- So we cannot put the source map's colour textures on BO7 props.

What remains:

1. **Layer-mask stencil (0x61/0x71).** The mask blends a material's two layers (paint/rust, clean/dirty). A greyscale version of a source texture in the mask makes the carrier show that pattern in the carrier's two colours: a duotone.

   | carrier | size | zone | named slots |
   |---|---|---|---|
   | `sat_zm_platform_door_metal_01` | 131 x 1 x 121 | firefly | `sat_zm_platform_door_metal_01_m` (0x61) and `…_dirty_m` (0x71) |
   | `fence_garden_metal_06` | 2 x 161 x 146 | firefly | `fence_garden_metal_set_m0_v2` |
   | `ee_door_stpete_double_wooden_01` | 4 x 80 x 118 | ruby | `ee_door_stpete_double_wooden_01_m0_v2` |
   | `barrier_wooden_slats_02_…_damaged_01` | 134 x 9 x 129 | firefly | `me_construction_plank_bridge_b_m0_v2` |
   | `sat_zm_volcano_wall_float_01` | 47 x 143 x 84 | hornet | `sat_zm_volcano_wall_float_wood_a`, `sat_zm_wood_plank_dmg_burnt_set_a` |

   **Side effect:** every instance of that material on the host changes too. So pick carriers the host does not show, or shows only rarely: firefly props on Paradox, for example.

2. **Energy-plane pattern (0x1B FX masks).** `t10_zm_vermin_trial_barrier_02_1` is 159 x 0 x 98, 2 tris, blend, in ruby. Its mask is `t10_zm_vermin_trial_barrier_02_mask`. Override it with a grid or brick pattern taken from the source map, and every imported wall becomes a patterned hologram.
   - Other masks: `t10_zm_portal_mask_*`, `widg_gradient_left_to_right_mask`, `vfx_fld_energy_mine_gradient`.
   - Most are tiny FX models, so they are only useful if they scale.
3. **The one true colour map:** `highway_flag_0_c`, on `highway_flag0_racing` (cloth, 54 x 22 x 97, hornet). It could carry a full-colour image, for example a poster or banner of the source map. The mesh is a waving flag, so it is not a wall.

**Unknowns, settled by the experiment below:**
- (a) whether world materials resolve through Kronos's lookup at all;
- (b) whether a 256-512 px override replaces a streamed or mipped image cleanly;
- (c) whether it needs the zone to load after Kronos's image hook. Kronos uploads at the DB hook, so it is probably fine.

**Effort:** a 1 h test. If it passes, about 1 week for an exporter: source texture → greyscale mask per carrier, a per-import carrier choice, and an install/uninstall in a **separate mod** `blackwing_import_skin_<key>\images\`, so the mod switch turns it off.

**Risk:** global and visible on stock maps while the mod is on, and it may affect online visuals if left installed. Keep the switch off by default, like the other packs.

**First experiment** (already staged by the asset-port agent; nothing installed yet; `Assets\Images` holds only `soe_white.png`):
```
py -3.12 -I tools\bo3_asset_port.py texture-test install --set prop
```
1. Start Ashes (firefly), then look at the garden fence (`fence_garden_metal_06`, used twice by our Harvest layer) and a street trash can for checker squares.
2. Read the `poi_reg.log` lines `images: <name> texture …`.
3. Run `texture-test uninstall`.
4. To test plan item 2: add `t10_zm_vermin_trial_barrier_02_mask.png` (a magenta grid) to the plan, then spawn the barrier with Forge on ruby.

### 3.2 Things that would need rule changes (listed for completeness)

- **`.xsub` data swap** of a donor prop in Kronos's private copy (`real_geometry_roadmap.md` §11, "Data-only variant"):
  - It reshapes a prop only inside its own bounds.
  - It edits game data, which our rules forbid. Owner decision; parked.
- **Native mesh swap** (G1/G2): 4-6 months to a first room. The memo recommends "G1 not now".

---

## 4. Needs Kronos or third parties (answers to Q3)

### 4.1 Kronos

- There is **no public roadmap** for models or zones. The kronos-data wiki lists only `mod.json`, `scripts`, `lua` and `images`, and has no roadmap section.
- Kronos already does private asset-pool work (weapon pool resize, zone-request injection, collision-tile rebuild), so model or zone loading is a natural later feature. Nothing promises it.
- **Watch:** run `py -3.12 -I tools\re\kronos_capability_watch.py` after every Kronos update (baseline v1.42; exit 2 = new capability).

### 4.2 hinatyu, "CoD-Engine ZoneTool" (read through `api.fxtwitter.com` on 11-30; x.com itself returns HTTP 402 to scripts)

- **The post** (11-29-2026, 17:52 UTC): "CoD-Engine ZoneTool Custom Map Dev-Progress 'Integrated Version' Part 01 (MW2019 / MWIII / BO7)". It got about 6.5k views and 276 likes.
- **What it shows:**
  - WaW **Der Riese converted to a BO7 zombies map**, with the original weapons, GSC and CSC scripts, animations and Easter eggs (the 3-bottle song).
  - MW2019 used as a debugging target.
  - An "FF Editor" GUI with a preview of models, textures, NavMesh, weapons, materials and meshes.
  - WaW models packed into **XPAK** files for streaming.
- **Status:** a solo-dev proof of concept, **not released**. "Part 01" implies more posts; the next one may cover maps people asked for. The stated goal is "1:1 conversion accuracy".
- GitHub search for `zonetool bo7`: 0 repositories. (Joelrau's public zonetool is IW4/IW5 only.)
- **Meaning for us:**
  - Real BO7 fastfile and xpak building exists privately, which is exactly the "whole map" route.
  - Whether its output loads under Kronos offline, and the online/ban implications, are unknown.
  - Don't contact the dev (owner rule). Run `tools\re\public_tools_watch.py` now and then (exit 2 = new).
- If it is released, the import pipeline maps over directly. We already have exact source geometry (BO3 `.d3dbsp` reader, SWBF `.obj`), textures (PNG) and navmesh (`.hkt` reader).

---

## 5. GSC-side options (answers to Q4)

Checked across 2,170 decompiled BO7 scripts:

| wanted | builtin found? | notes |
|---|---|---|
| spawn a model from a loose file | **no** | `setmodel` only takes loaded xmodels (437 literal uses). `loadinfiltransient` loads only installed `_tr` zones (10 uses). |
| change a model's material at runtime | **no** | 0 hits for `setmaterial`, `overridematerial`, `setmodelmaterial`, `materialoverride`, `setshaderconstant`. The only material-ish calls are HUD `setshader` (74) and `setbrokenoverlaymaterial` (5, screen overlay). `setcamoclone` / `setcamoelite` exist (1 each) for weapons and operators, not world props. |
| world-space geometry or FX to fake walls | partly | `playfx` / `playfxontag` / `spawnfx` / `triggerfx` work (FX names hashed); `hudoutlineenable` exists. `setwaypoint` gives icons only. Debug draws are not shipped. **Real "fake walls" therefore means props (section 2.1), not FX.** |
| `spawncollision` and other unknown builtins | risky | One unknown builtin unlinks the whole script (`log_doctor` rule). Only try them in a throwaway file. |

---

## 6. Data and scratch files

- **Named-slot table:** `named_slots.csv`. Every named image slot across the 4,635 exported materials (model, material, semantic, image).
- **Carrier list:** `carriers.txt`.
- **Hash and name-guess script:** `xh.py`. FNV-1a-64, offset `0x47F5817A5EF961BA`, lower case, bit 63 cleared.
- **Wall-panel estimate:** `wallest.py`. Run it on any `data\maps\<key>.json`.
- **Panel finder:** `panels.py <props_all.json> <regex> <max_thickness> <n>`.

All of them are in the session scratch folder `C:\Users\Matth\AppData\Local\Temp\claude\9519414f725d5b3e\aa99cf6d-e697-4267-ba32-6720000f2c8f\scratchpad\`, which may be cleared. Copy them into `tools\re\` if they are worth keeping.

## 7. Suggested order

1. **Texture test** (3.1): 1 hour, and it decides whether the re-skin route lives.
2. **Forge look check** of the force-field plane, roller door and rock walls on Paradox (2.1, 2.2).
3. **`@VIS@` panel layer** in the importer, one room first, then the visible ring with cap 120.
4. **Rock-wall tiles for Mustafar's block boxes** (2.2).
5. If 3.1 passes: a patterned trial-barrier or duotone skin mod per import.
6. Keep watching Kronos updates and hinatyu's ZoneTool.
