# BO7 Map Maker: what can load today

This guide separates the playable BO7 map path from source-map data that the tool can preserve for a future supported loader. A successful import or 3D export does not mean BO7 can load the source game's models.

## Playable now: build on a BO7 host map

The Map Maker can turn an imported layout into a scripted overlay on an existing BO7 Zombies map. It can use:

- BO7 prop models as visible stand-ins for imported scenery.
- BO7 brush-model clones as collision tiles, plus generated room and door logic.
- Buy, perk, Mystery Box, player-spawn and zombie-spawn placements supported by the current pack builder.
- The host map's ground and zombie navmesh. Imported geometry does not create new zombie paths.
- GSC/Lua/PNG files through the current Kronos mod paths where the relevant feature uses them.

This is the route to use for a playable section today: import one room/area, review the Checks tab, choose a supported BO7 host, build the pack, then test that section in game. The visual result is a BO7-prop approximation and the game still runs on the host map.

## Preserve now: source visuals for a future loader

The **3D export** action writes room meshes in the project's BO7 coordinate frame and converted model reference data (including LOD/collision/texture outputs) to the offline map-export workspace. Keep these files as source handoff data; they are not installed or loaded by the current tool.

Current Kronos has no supported custom map-mesh, material, world-zone, or custom-navmesh loader. Therefore, this export cannot make imported game geometry appear in a BO7 match. A public supported loader or official asset-building route is needed for that step. Hina has a public older-CoD ZoneTool fork and has separately posted BO7 ZoneTool proof-of-concepts; those are different projects/states. The newer posts describe converting T7/BOIII Zombies maps toward BO7 SAT ZM and rebuilding gameplay behavior, but I could not verify a downloadable BO7 build or release as of 2026-11-30.

## Public tool compatibility check

Checked 2026-12-01 against public project pages and the author's recent public progress posts:

- [ProjectHiNAtyu/zonetool](https://github.com/ProjectHiNAtyu/zonetool) is the older public fork targeting CoD4 through MW3; its [Releases page](https://github.com/ProjectHiNAtyu/zonetool/releases) is empty. It is not the separately demonstrated BO7 ZoneTool.
- Hina's Nov 10 [BO7 ZoneTool Part 4 update](https://x.com/hinatyu/status/2120093109866619189) describes the T7/BOIII → MW2019 → BO7 route, streamed XPAK output, BOIII asset/animation/effect conversion, GSC and Zombies behavior work, and improvements to lighting/reflection probes, map entities, dynamic models, ladders and breakable glass. These are developer-reported features in progress, not a release contract.
- Hina's Nov 17 public [Part 5 update](https://www.nitter.cf/hinatyu) reports custom actors, WaW-to-BO7 GSC conversion, and a sound-conversion route that also carries BOIII sound data through MW2019. It does not publish a BO7 build or exact CLI/input requirements.
- A [BO7 conversion demo](https://www.teapawt.org/hinatyu/status/2115975634875002903) showed a converted CoD4 map; Hina says custom BOIII maps are the main priority. This demonstrates progress, not a downloadable tool or a guarantee that arbitrary maps convert unchanged. The [GitHub profile](https://github.com/ProjectHiNAtyu) still has no public BO7 ZoneTool release.
- [Joelrau/x64-zt](https://github.com/Joelrau/x64-zt) lists T7 (Black Ops 3) as **dumping only**. Its documented targets do not include BO7 map linking.
- [ProjectHiNAtyu/atian-cod-tools](https://github.com/ProjectHiNAtyu/atian-cod-tools) documents selected BO7 pools such as scripts, operators/operator skins and soundbanks. Its listed BO7 pools do not include map geometry/model/material assets; its Releases page is empty.

## Hina route handoff in Map Maker

The Checks tab now has **Build BO3 → MW2019 → BO7 route handoff...**. This opens the offline converter, which can package the checked room/model/texture intermediates together with:

- `zonetool/route_readiness.json` — the publicly reported conversion route, what the current bundle contains, and the unanswered tool/format/loading requirements.
- `zonetool/bo3_fastfile_candidate.json` — optional SHA-256/size/path inventory of a selected BO3 usermap's `.ff` and `.xpak` files. The source archives are not copied into the ZIP.

The `bw_model`/Cast outputs remain Blackwing intermediates; they are **not** claimed as MW2019 inputs. Matching `.ff`/`.xpak` stems are candidates, not verified pairs. A usable Hina release and its exact instructions are still required before the route can convert or load anything in BO7.

The public tools can inform asset inventories and source-dependency reports, but none currently provides a released BO7 geometry linker that the Map Maker can invoke. The Map Maker now has an offline mesh-stream writer experiment for one static GLB: it encodes and decodes the known BO7-style position, UV, tangent-frame and meshlet-corner fields, while clearly leaving meshlet culling bytes, native asset records, XSUB packaging and runtime loading unresolved. This gives us a concrete format-research path; it is not a BO7 asset writer yet. If Hina publishes an authorized BO7 build, the portable handoff bundle is ready to carry the map project, source inputs, placed-asset dependency index and optional matched source files into that workflow. The Map Maker's dependency CSV is its own report over the existing BO3-to-BO7 stand-in matcher; it does not call or bundle any ZoneTool project.

## Match an extracted source folder to map dependencies

In **BO3 assets**, choose **Scan source asset folder...** and point it at an already-extracted asset folder. The Map Maker indexes filenames with these extensions: `.xmodel_export`, `.cast`, `.obj`, `.glb`, `.gltf`, `.mtl`, `.png`, `.tga`, and `.dds`. It matches filenames to the map's source model IDs and adds separate model, material and texture candidate paths to **Export asset dependency CSV...**. A PNG or MTL match alone is not counted as a model match.

For exact-name placed model matches, **Convert matched BO3 props to GLB previews...** uses the existing offline BO3 readers to create inspectable model previews with PNG base-colour textures where found. Outputs go under `D:\zm_bo7_map_export\<map>\real_art\` and are included by the portable handoff action. This is an offline art-conversion step; it does not make the game load those models.

This report covers **placed BO3 prop models listed in the Map Maker's BO3 assets tab**, not every asset dependency from the original map's zones. It is a filename inventory only: it does not decode ZoneTool dumps, convert arbitrary formats, validate material dependencies, or install/load anything in BO7. A source file match means the file is present for a later conversion step, not that BO7 can display it. Supported open meshes still go through **3D export** and the existing import/conversion path; `.xmodel_export` matches are recorded for reference and are not automatically converted by this scan.

## Import inputs

- OBJ, GLB and glTF are accepted by the importer.
- Convert FBX to GLB in a trusted 3D editor before importing.
- Optional marker JSON can identify a start area, doors, buy locations, perks and spawn points. Review inferred markers before building.
- Source textures/materials can be retained in the 3D export, but they do not replace host-map materials in game.

## Recommended workflow

1. Import a single map section and set its title, units and up axis correctly.
2. Inspect the layout and run the Map Maker checks. Fix unreachable rooms, blocked doors, unsafe spawns and placements outside the host navmesh.
3. Add BO7 stand-in props for the most visible structures; keep entity and model budgets in mind.
4. Build the pack and test only that section on its host map.
5. Use 3D export to keep the original source visuals and converted reference outputs ready for a future loader.

## Current boundary

| Content | Map Maker / Kronos status |
| --- | --- |
| Scripted rooms and interactions on an existing BO7 map | Buildable now, requires in-game validation |
| BO7 prop stand-ins and host-map collision tiles | Buildable now, appearance/fit depends on available BO7 models |
| Original BO3/other-game OBJ or GLB visuals | Exportable for offline reference; not loaded in match |
| Original materials, textures as world materials, and lighting | Preservable as source/reference data; not applied to imported geometry in match |
| New map zones and custom zombie navmesh | Not provided by the current Kronos path |

## Offline native-stream experiment

The Checks tab's **Write BO7 mesh-stream prototype...** action writes the known BO7-style streamed-geometry fields for one static GLB and extracts embedded base-colour PNGs with hashes. It checks the generated positions, UVs, tangent-frame normals and meshlet corner indices using the project's independent stock-format decoder. Generated normals are diagnostic when the source has none; they are not artist-authored normals.

The report deliberately does not call the result a BO7 model or package. The first Harvest barrel run preserved 512 triangles across two surfaces and round-tripped all triangle indices; position error was below 0.000008 inches, UV error below 0.0002, and minimum decoded-normal dot was above 0.99999. Nineteen meshlet-header bytes per meshlet remain placeholders, and the model/material/image records, versioned XSUB package and supported loader are still absent. This is progress on the writer research, not proof of in-game loading.

### Stock meshlet header correlation probe

`tools/re/meshlet_header_probe.py` reads saved stock XSurface field-map metadata plus extracted mesh streams and writes an offline JSON correlation report. It pairs each meshlet's 19 opaque header bytes with the decoded faces, referenced vertices, geometric bounds, and face-normal cone. It also emits little-endian integer interpretations as raw candidates only; these are not field names or a native-format claim.

Example (PowerShell):

```powershell
py -3 tools/re/meshlet_header_probe.py data/re/donor_fieldmap_firefly.json `
  --mesh sat_zm_gate_frame_metal_02_relic=D:/scratch/gate_mesh_stream.bin `
  --mesh sat_zm_mechanic_garage_pap=D:/scratch/garage_mesh_stream.bin `
  --mesh sat_zm_drone_arcxd_box=D:/scratch/drone_mesh_stream.bin `
  --out D:/scratch/meshlet_header_probe.json
```

The 2026-12-01 local run covered 3 stock props (5, 123, and 1 meshlets). The probe verifies that each meshlet table's face count agrees with the XSurface total and computes bounds from the decoded vertex stream. It does **not** establish what any of the 19 bytes mean, generate valid headers for a new mesh, write model/material/image records, create an XSUB/zone package, or test a loader. Keep it as format research until header semantics are corroborated against additional known-good samples or documentation.

The Map Maker's **BO7 paths** button summarizes this distinction in the app. Use **Build pack** for the playable host-map approximation and **3D export** to preserve source visuals separately.
