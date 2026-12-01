# Imported maps as real 3D models: the plan (11-30)

Owner goal: "get the real whole map, make our tool work with 3D models as well."

**Today, Kronos v1.42 cannot load new models, materials or zones** (`map_visuals_research.md` §1). So we have two tracks:

| track | tool | works | what it gives |
|---|---|---|---|
| Look-alike | `tools\lookalike.py` | today | The map's look built from BO7 props the host already loads: walls, pillars and props at scale 1, streamed per room |
| 3D-ready | `tools\visual_bundle.py` and `tools\model_convert.py` | offline data, waiting for a loader | The real meshes, materials and textures per room, in BO7 world coordinates, converted to BO7-shaped model data |

Everything in this document is offline. Nothing here injects into a running game, patches game or Kronos binaries or memory, or builds or edits BO7 fastfiles.

---

## 1. What a BO7 model and material look like

Our sources, all read only:
- the GrayWolf exports in `E:\zm_bo7_propmatch\gw`: 604 BO7 models with 1,158 surfaces, plus their `*.materials.json`;
- `data\prop_match\bo7_props_all.json`;
- the public Cast spec in `E:\re_src\dtzxporter_cast` (MIT);
- general knowledge of the IW-engine xmodel / material / image layout.

The engine layout points ("IW-family") are not verified in BO7's own binaries. Treat them as the working assumption a loader author would check first.

### 1.1 Model (xmodel)

| item | what we know | source |
|---|---|---|
| units / axes | 1 unit = 1 inch, Z up, right handed. GrayWolf writes Cast in cm (x 2.54). | `prop_match.py` `CM = 2.54`; our probes |
| surfaces | One material per surface ("XSurface"). The largest we saw has **32,883 vertices / 32,767 triangles**, so our safe limit is **32,000 / 32,000** per surface. | GrayWolf stats (this session) |
| vertex data | Position, normal, one UV set (`u0`), one colour layer (`c0`), bone weights (`wb`/`wv`; world props are rigid, one bone). In the engine, normals and tangents are packed (IW-family: unit-vector packing, half-float UVs); a builder does that packing, not us. | Cast properties seen on 1,158 surfaces: `vp vn u0 ul c0 cl wb wv mi f m` |
| LODs | GrayWolf exports LOD0 only. Stock IW-family models carry 1-4 LODs with switch distances; collision LOD and bounds are stored on the model. | IW-family layout |
| collision | Props use a physics preset or collmaps. Brush-model collision comes from the map's clip and collision tree, so a loader must provide its own collision. That is why we export boxes. | `real_geometry_roadmap.md` |
| streaming | Big meshes stream from `.xpak` (hinatyu's demo packs WaW models into XPAK). | `map_visuals_research.md` §4.2 |

### 1.2 Material and images

| semantic | meaning | count in our 604-model sample |
|---|---|---|
| `0x47` | albedo / colour, sRGB | 1,013 |
| `0x48` | packed normal + occlusion + gloss ("NOG"): normal X in **A**, normal Y in **G**, occlusion in **B**, gloss in **R** (`roughness: channel r, invert`) | 825 |
| `0x4A` | extra (often emissive or detail) | 303 |
| `0x05` | thermal | 194 |
| `0x61` / `0x71` / `0x81` | layer masks m0 / m1 / m2 | 115 / 99 / … |

- **Images** are BCn-compressed and power of two, with mips. Expected formats (IW-family): **BC7** for colour (BC1 when it is opaque and cheap), **BC7 or BC5** for NOG/normal.
- Images are referenced **by hash**. Kronos only overrides images by name; see `map_visuals_research.md` §1.
- **Material** = a technique set (lit, alpha-tested, blended), a sort key, constants and image slots.
  - We cannot create a new technique set.
  - A loader would **clone a stock material** and swap its image slots. The cheapest clone base is `m8/mtl_corrugated_metal`, an opaque world material with 0x47 + 0x48.

---

## 2. What tool is needed (none exists for us yet)

1. **A Kronos model loader** (best). It would:
   - read a folder like our `bw_model`;
   - allocate an XModel + XSurfaces + Material + GfxImages in Kronos's asset pools (Kronos already resizes the weapon pool and injects zone requests);
   - upload the buffers;
   - register the model by name, so GSC `spawn("script_model") setmodel("bw_imp_harvest_lf_barn")` works.

   It is needed from the Kronos devs. Watch it with `tools\re\kronos_capability_watch.py`.
2. **Hina's BO7 ZoneTool** (progress posts / proof-of-concept; no public BO7 build verified as of 2026-11-30).
   - Recent posts describe converting BOIII/T7 Zombies maps toward BO7 SAT ZM, plus plans for a dedicated launcher/release.
   - If an authorized public build appears, our `bw_model` folders, `.cast` files, and real-art GLB previews are candidate inputs to evaluate; compatibility is not confirmed.
   - Online/ban implications are unknown, and the owner rule is not to contact the dev.
   - Watch it with `tools\re\public_tools_watch.py`.
3. Not on the table under our rules: our own fastfile builder, memory patching, or `.xsub` swaps (`g1_g2_decision_memo.md`).

---

## 3. What we export now and how it feeds the loader

### 3.1 `visual_bundle.py` (the real visuals in BO7 world coordinates)

```
py -3.12 -I tools\visual_bundle.py export data\maps\imp_harvest_lf.json
  -> D:\zm_bo7_map_export\harvest\visual_bundle\imp_harvest_lf\
     manifest.json   rooms\<room>\<room>.obj/.mtl   textures\*.png
```

For an original GLB or glTF scene, select it directly in **Import map**, then use **3D export**. Blender reads
the static scene geometry, UVs, normals and materials so the room bundle can retain base colour and normal
maps, including embedded images. Map Maker uses the saved project's units, axis and host placement. Blender
must be installed or configured through the `BLENDER` environment variable.

**From game tool** also records the original scene and its transform when it normalizes a GLB or glTF to a
layout OBJ. Keep the generated `_source.json` beside the layout OBJ. With the default layout settings (inches,
Z up), **3D export** follows that record automatically. Re-import older tool exports to create the new reference.

For OBJ sources, texture paths are relative to their MTL file. The room bundle assigns distinct filenames to
textures from different folders, even when the source filenames match.

- **Frames:** `bo7 = anchor_bo7 + Rz(yaw) * (source + level_offset - anchor_bo3)`.
  - `level_offset` is the importer's per-level shift (`import.levels[i].offset`) plus the level-fit move (`import.level_fit.levels` "moved dx dy dz").
  - The import pack may still ground-snap a room at run time. Every room's manifest entry says so.
- **Room split:** each source triangle goes to the project room whose source-frame box holds its middle, choosing the highest floor at or below it.
  - Triangles in no room go to `_outside`.
  - Triangles outside the importer's play area (`import.area`) are dropped and counted.
- **Manifest per room:** room, level, zone, transform (level offset, anchors, yaw, `bo7_translate`), mesh files, triangle/vertex counts, `bounds_bo7`, materials (colour map, normal map, notes), `lods: []`.
- **Built on Codex's `import.source_asset_manifest`:** its summary is copied into `manifest.json`.
- **Checked:** for all 15 Harvest and 88 Mustafar rooms with more than 200 triangles, the room centre lies inside its mesh bounds in BO7 coordinates.

| project | rooms | triangles | textures | dropped | size |
|---|---|---|---|---|---|
| `imp_harvest_lf` (Kowakujo) | 24 | 198,808 | 18 | 0 | 43.9 MB |
| `imp_mustafar_m_lf` (Paradox) | 135 (+ `_outside` 14,324 tris) | 294,228 | 107 | 8,524 | 273.1 MB |

### 3.2 `model_convert.py` (BO7-shaped model data)

```
py -3.12 -I tools\model_convert.py convert-project data\maps\imp_harvest_lf.json
  -> <bundle>\bw_models\index.json, textures\, <room>\{mesh.json, lod0-3.bin, material.json, collision.json, *.cast}
```

One model = one streaming room, named `bw_<project>_<room>`.

- **Pivot:** the room's bottom centre. `placement.origin` is where to spawn it, with angles 0.
- **LOD chain:**
  - ratios 100 / 50 / 25 / 10 %, made by vertex clustering;
  - the cell is binary-searched for the target, and clusters are split by normal octant so hard edges survive;
  - suggested switch distances: radius x 0 / 8 / 16 / 32 (the loader may override them).
- **Surfaces:** one per material, split at 32,000 vertices / 32,000 triangles. Indices are u16 (u32 only if ever needed).
- **Per vertex:** position f32x3, normal f32x3, tangent f32x4 (xyz + handedness), uv0 f32x2.
  - `mesh.json` lists buffer views like glTF (offset, bytes, type, components).
  - The loader packs them into the engine's vertex format.
- **UV check per surface:** non-finite values, zero-area triangles, range, and UVs outside ±16.
  - Brush UVs are world-projected and tile, so values beyond ±16 are a warning to watch for half-float precision, not an error.
- **Collision:** surface-sampled 32-unit voxels, greedily merged into axis-aligned boxes (`x0 y0 z0 x1 y1 z1`, model space).
- **Textures, one set per source material, shared:**
  - `*_col.png` + `.dds`: sRGB, power of two, at most 2048; BC1 when opaque, BC3 with alpha.
  - `*_nog.png` + `.dds`: the 0x48 layout (R gloss, G normal Y, B occlusion, A normal X). The DDS is uncompressed, so a builder can compress it to BC7 or BC5 without double loss.
  - Our sources only have colour (`_c`) and sometimes normal (`_n`) maps. Gloss defaults to 0.25 (source `Ks 0.1` = matte) and occlusion to 1.0.
- **`.cast` per LOD** (Cast spec, MIT):
  - Blender/Maya plugins and community CoD tools read it.
  - Verified with both our `prop_match.read_cast` and the reference `cast.py`.
  - Units are cm, like GrayWolf's.

Harvest, run 11-30:
- 24 models; triangles per LOD **198,808 / 94,991 / 48,373 / 20,235**.
- 74 texture files; **94.9 MB**; 21 s.
- UV warnings (outside ±16) on 29 surfaces, all tiling brush faces.

### 3.3 How a loader would use it

1. Read `bw_models\index.json`. For each model, read `mesh.json`:
   - make one XModel with `lods[n]`;
   - make one XSurface per `surfaces[i]` from the `lod<n>.bin` views;
   - pack the normals and tangents and convert UVs to half floats if the engine wants that.
2. Per surface, read `material.json`:
   - clone a stock opaque world material (`m8/mtl_corrugated_metal`) or an alpha-test one when `alpha` is "blend";
   - bind `textures.colour` to slot 0x47 and `textures.nog` to slot 0x48 (both DDS ready; compress to BC7 first);
   - name the images `bw_<project>_<texture>`.
3. Collision: `collision.json` boxes become brush or collmap boxes, or keep using our import pack's collision tiles (they already match).
4. Placement: GSC `spawn("script_model", origin) setmodel(name)`.
   - Origin = `placement.origin` (BO7 world, before the import pack's ground snap).
   - Stream per room with the same rules as the import and look-alike packs: live cap, entity stop, hysteresis.
5. For ZoneTool instead of a runtime loader: the same data, or the `.cast` LODs + PNG textures, go into its FF Editor as models.

### 3.4 Portable handoff package

In the Map Maker **Checks** tab, choose **Export portable handoff bundle...** to create one ZIP with the saved project,
the recorded source mesh and markers (when present), and the existing `visual_bundle` tree, including `bw_models` if
3D conversion has already run. The archive includes a README and `bundle_manifest.json` with each payload's byte size
and SHA-256 hash. Run 3D export first to include the source meshes, materials and textures.

For a recorded OBJ, GLB or glTF source, the handoff also carries the source's local material libraries,
images and buffers.
Open the file marked `source_mesh` in `bundle_manifest.json`. The ZIP keeps the layout the scene uses to find
its files. By default it looks within the scene's folder. If your scene uses a sibling folder for textures,
scan the common parent with **Scan source asset folder...** before exporting. Missing or out-of-folder
references appear in the manifest and export log.

Projects with a layout OBJ and a separate recorded scene carry the scene and its linked files in `visual_source/`.
The bundle manifest records the packaged scene path, units, up axis, scale and mirror setting.

If **Scan source asset folder...** was run for the open project, its filename-only dependency CSV is also included.
It records model/texture/material candidate paths from that folder; it does not copy the scanned folder itself.
The export action can separately ask to copy only those matched source files into `source_assets/`; declining keeps the
archive smaller. It never copies the full scanned folder.

After extracting the ZIP, open the project from its `project/` folder. **Build pack** uses the project geometry
for the host-map overlay. **3D export** resolves the layout and textured scene through the extracted manifest, so
the source paths from the original PC can be unavailable. Keep the manifest and extracted folders together.
The result is an offline handoff for a supported BO7 linker.

### 3.4b Standard per-map handoff folder (`tools\handoff_standard.py`)

The ZIP above packages one Map Maker project. `tools\handoff_standard.py` writes the **same complete layout for every
map** in `D:\zm_bo7_handoff\<map>\`. It covers The Giant, Harvest Feast, Mustafar and Blackwing. Each folder holds:
- room geometry as glTF + OBJ;
- `entities.json` with normalized roles, interact points, footprints and door clip boxes;
- `models.json` with texture formats and DDS targets;
- LEGO rigs as skinned glTF, with bone counts;
- `manifest.json` with SHA-256 for every file, and a `validate` command.

Everything stays in the BO3 source frame: inches, Z up. See `docs/handoff_standard.md`.

### 3.5 Real BO3 prop-art previews

In **BO3 assets**, choose **Scan source asset folder...** and then **Convert matched BO3 props to GLB previews...**. The
converter uses exact filename stems for the placed prop models in the current map and reads `.cast`, `.xmodel_export`,
and `.obj` sources. An existing `.glb` with the exact stem is copied as-is. It writes per-model GLBs and
`real_art_manifest.json` under `D:\zm_bo7_map_export\<map>\real_art\`; the handoff ZIP automatically includes that
folder when present. Missing models and texture gaps are recorded per asset.

This is a visual conversion and handoff step, not a BO7 asset build. The current readers preserve geometry, UVs, and PNG
base-colour maps where available. They do not preserve complete material graphs, normal maps in every source, rigs or
animations, and do not link the GLBs into BO7. Use the previews to inspect source art and prepare assets for a supported
linker when one is available; current in-match visuals still use BO7 stand-ins.

---

## 4. Look-alike mode (works today): `tools\lookalike.py`

- **Planner:**
  - Walls: `visible_walls.py`'s planner, with one model set per room colour category (wood / fence / stone / metal / rock). The category is measured from the source wall materials in the visual bundle.
  - Pillars: free-standing blocks of at most 96 x 96.
  - Props: every placed source model from the export's `room.json`, matched at **scale 1** by prop_match's shape / size / colour / kind / category / theme scores. Props the import pack already spawns are skipped.
- **Per-map palettes:**
  - Mustafar: metal / industrial / rock;
  - Harvest: wood / village, palisade = punji barrier;
  - Giant: factory / brick;
  - Blackwing: sci-fi metal.
- **Runtime:** the visible-walls loader renamed `bwl_` / `bw_look_`. Live cap 120, entity stop 760, pressure release above 800, hysteresis 300 / 800 after 10 s, one action per 1.5 s, and it yields to the collision layer. Walls and pillars (tier 0) of near rooms stream before any props (tier 1, within 150 units only). While on it deletes the import pack's stand-in props (it shows its own), sets dvar `geo_imp_<key>_props 0` and the collision radius `geo_imp_<key>_radius 450`; off restores them.
- **Map Maker hook (not wired: `map_maker_core.py` belongs to another agent).** An option "Look-alike (BO7 parts)" in Map settings would call:
  - `lookalike.py build <project>` after the import pack builds;
  - `lookalike.py switch <project> on|off` from the test button;
  - and show `data\maps\<map>_lookalike_preview.png` as its picture.
