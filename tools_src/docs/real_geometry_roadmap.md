# Real geometry in BO7: feasibility study and roadmap

Owner goal (11-29): *"even if it takes months, I want it like BO3 maps but for BO7."* That means the real geometry, textures and collision of Blackwing Station, Mustafar and Harvest Feast, playable through Kronos, offline and private only.

This doc covers the long-term real-geometry path. The collision-tiles fallback (maptool PHASE 1b: `bo3_room_to_bo7_geo.py`, `scripts\geo_port\`, `data\geo_port\`) belongs to another agent; this study only refers to it and changes none of its files. Phase 1 is in `own_map_port_tool.md`.

Method: static reading only. I opened files read-only and disassembled with `dumpbin` from Visual Studio. I read public web pages but downloaded nothing. The game was not launched, and no game, Kronos or mod file was changed. The analysis scripts are in `tools\re\` (section 8).

---

## 0. Short answer

| # | path | feasible? | fidelity | effort to first real room | risk |
|---|---|---|---|---|---|
| 1 | **(c) BO7 pieces + brush-clone collision** (PHASE 1b) | **Yes, now** | Collision close to BO3; visuals approximate (BO7 props) | 2-4 weeks per map after the probe | Low-medium (entity budget, setscale) |
| 2 | **(d) Watch for public tools, adopt them when released** | Zero cost; depends on others | Full, if it ever comes | Unknown | None to us |
| 3 | **(b) In-memory mesh swap** (Kronos-style, but for XModel/XSurface) | Technically possible, but **outside our current rules**: it needs our own native code inside the game process | Real BO3 visuals; collision still needs (c) or extra work | **4-6 months** after the owner allows it | High (build-locked offsets, streamed meshes, GPU pipeline, Kronos's driver) |
| 4 | **(a) Kronos-side extension** | **No.** Kronos v1.42 has no plugin, native or FFI mechanism | n/a | n/a | n/a |

**Recommendation:** finish (c) for all three maps (months 1-3), so the maps are playable with BO3-shaped collision. Run (d) as a monthly automated check. Treat (b) as a research track that **stays static until the owner decides the native-code question (gate G1)**. If he says yes, (b) replaces the visuals only. Collision stays on brush clones, and zombies stay on the host navmesh with carving. Real navmesh and lightmaps are the last and least likely steps.

**First proof step** (no game, allowed now): see section 6. It produces a **donor and field map** for one BO7 prop: its XModel → LOD → XModelSurfs → XSurface chain, from GrayWolf's BO7 zonekit tables, checked against the Cast export we already have in `D:\zm_bo7`. This tells us exactly which bytes a mesh swap would have to change, before anyone writes native code.

**Update 11-29 (maptool FORMATS; sections 11-13): the proof PASSED, and the BO3 side is solved.**
- **BO7 models.** Our own tools decompress BO7 zones and `.xsub` packages offline, using the game's own Oodle DLL loaded read-only. They decode three firefly props, and each one matches its Cast export value by value:
  - vertex and triangle counts;
  - bounds to 0.0001 in;
  - positions to 1/10 of a 21-bit quantisation step;
  - UVs and normals exactly;
  - every triangle.

  This holds on both the Steam build and Kronos's own copy (§11).
- **BO3 maps.** Our compiled `.d3dbsp` files are now read exactly, for all three maps:
  - draw triangles;
  - every collision brush, including the clip brushes the `.map` export lacks;
  - brush entities by name.

  Each brush's polygons equal the compiler's own corner list (§12).
- **Navmeshes.** Our BO3 `.hkt` navmeshes are read to the last byte, as walkable polygons in inches (§13).
- **Decision memo.** `docs\g1_g2_decision_memo.md` recommends **G2 no, G1 not now, continue (c)**. All three donor meshes are streamed (none resident), the layout moved between builds, and BO7 collision is Havok 2024 `hknp` shapes.

---

## 1. Q1: how Kronos injects images (evidence)

Files read: `C:\BO7 Kronos\cod25\XINPUT9_1_0.dll` (v1.42, 5,016,064 bytes, sha256 `88a52103…`) and `C:\BO7 Kronos\KronosLauncher.exe` (384,000 bytes). Tools: `tools\re\pe_survey.py`, `tools\re\xref_strings.py` and `dumpbin /disasm`.

### 1.1 What Kronos is

- It is a **proxy DLL**. It exports only `XInputGetCapabilities`, `XInputGetState` and `XInputSetState`, and it forwards to the real `xinput1_4/1_3/9_1_0.dll`, which it loads with `LoadLibraryA` (strings at VA 0x18015B0D8...).
- It hooks a **fixed game build** (`unsupported game build %u (variant %u); this XINPUT9_1_0.dll is made for %u`):
  - It calls a hook installer (DLL 0x1800DD0C0) 24 times. Each call takes an exe RVA, the expected prologue bytes and a detour, for example `exe+0x3A40410` with bytes `40 53 48 83 EC 20` (push rbx / sub rsp,20h).
  - Imports `SuspendThread`, `Get/SetThreadContext`, `VirtualProtect`, `FlushInstructionCache` and `WriteProcessMemory` are the usual inline-hook kit.
- The launcher starts a **kernel driver** (`Randgrid.sys`, service `lumen_randgrid_sat`; strings: "Windows rejected the driver signature. Turn off Memory Integrity…"). The DLL also carries anti-debug API names (`NtQueryInformationProcess`, `DbgUi*`, `CheckRemoteDebuggerPresent`). **We must never interfere with these.** Any native work of ours would have to sit beside them, which is a risk in itself.

### 1.2 The image path, step by step (disassembly)

1. **Decode.** Kronos scans `kronos\Assets\Images\` and `mods\*\images\` for PNGs and decodes them with WIC (`CoCreateInstance`; message "images: WIC unavailable"). It has 4,096 slots (`cmp eax,1000h` at 0x1800CB766).
2. **It builds a real BO7 `GfxImage` in its own memory.** Each slot is **64 bytes** (`shl rbx,6`) in the DLL's `.data` at 0x1806CBFD0. The builder at 0x1800CB2B0 writes:
   - `+0x00` = the name hash (from 0x1800CB3D0)
   - `+0x14` = `0x813` (flags)
   - `+0x18` = data size (w·h·4, rounded up to 16)
   - `+0x20` = width (u16), `+0x22` = height (u16)
   - `+0x24` = `0x00010001`, `+0x28` = `0x54070101`, `+0x2C` = 1, `+0x2F` = 0x7F
   - `+0x38` = pointer to the pixels

   GrayWolf's BO7 table for asset type 14 `image` gives a header of **0x40 bytes**, with the pixel data at **+0x38**, sized by **u32@0x18**, and a flag byte at +0x14. **This is exactly the same struct.** Kronos fabricates ordinary engine image assets.
3. **The engine uploads them.** A detour on `exe+0x3A40410` (inside the DB module, next to `DB_FindXAssetHeader` at `exe+0x3A516B0`; GrayWolf places `DB_ReadXFile` at 0x3a52bc0 and alloc/push at 0x3a658f0/0x3a70030) first calls the original. Then, once, for every slot it calls **the game's own texture-creation function `exe+0x88206C0(GfxImage*, pixels)`** (DLL 0x1800CBE59, `call rsi`) and logs `images: %s texture %08x`.
4. **It points existing assets at them.**
   - **Camos:** `DB_FindXAssetHeader(type 0x71 = 113 camo, hash, 4)`, then the camo's image slot `[asset + i*8 + 8]` is overwritten with a pointer to the Kronos GfxImage (0x1800CCB8A-0x1800CCC09, "images: %s applied").
   - **Existence checks:** `DB_FindXAssetHeader(type 0x0E = 14 image, …)`.
   - **Icon sets** (perk and powerup icons): a hash-keyed table (0x1800CB450) that the UI's lookups consult.
   - The "a core image has that name" skip compares against **Kronos's own** name table (0x18070BFD0), not the engine's.
   - Nothing shows a general override of world-material textures. Retexturing BO7 map props through `Assets\Images` is **not** shown to work.

**Cross-check of the asset type ids.** Kronos validates pool element sizes `57:0x568 64:0x18 70:0x28 87:0x6d0`. GrayWolf's BO7 table has weapon = 0x568, gscobj = 0x18, netconststrings = 0x28 and animpkg = 0x6d0. **All four match** (`kronos_capability_watch.py`, "pool cross-check"), so the BO7 type ids below are trustworthy.

### 1.3 Is there a plugin or extension mechanism? **No.**

- **`LoadLibrary*` callers (4 sites):** the real xinput DLLs; `d3d12.dll` / `d3d12on7` for its ImGui overlay (with `D3DCompile`, `D3D12SerializeRootSignature`); `\XInput9_1_0.dll`; and the CRT's `api-ms-*` stubs. **No mod DLLs, no `plugins` folder.** (`kronos\tools\plugins\` belongs to acts, the GSC compiler, and is empty.)
- **The only `CreateProcessA`** is acts (`"{}" gscc "{}" -o "{}" -g bo7 -p bo7 --name ...`).
- **Lua natives** (`kronos` table): `PushXHash`, `PushXHashDvar`, `PushXHashAsset`, `IsBetaBuild`, `GetMods`, `SetModEnabled`, `DebugPrint`. **No FFI**, no `package.loadlib`, no world API.
- **GSC custom builtins:** `nengine_store_*` (17), `nengine_text`, `nengine_team`, `nengine_mr`, `nengine_presence_round`, `nengine_aug_extra`. **None of them creates assets.**
- **Mod-facing folders:** only `Assets\Images`, `Assets\Audio` and `Assets\Camos` (plus Lua and GSC). The launcher knows only `Assets/Lua/`, `Assets/Images/` and `Assets/Audio/`.

### 1.4 Could the same approach create XModel, Material and XSurface assets?

**In principle yes. In practice it is a much bigger job, and only native code inside the game can do it.**

- **Same pattern:** build the asset struct in memory, call the engine's creation or upload function, redirect an existing asset's pointer. Kronos proves the pattern for `GfxImage` (64 bytes, one upload call).
- **Why a mesh is far harder than an image:**
  - `XModel` (0xD8) → LOD array (u8@0x12 × 0x48) → `XModelSurfs` (0x48) → `XSurface[u16@0x20]` (0xF0 each).
    - *Corrected 11-29 (§11):* the vertex and index data is one **mesh buffer per LOD**. The XModelSurfs' stream info (u64 pointer, u64 `.xsub` key, u32 size) points to it, and each XSurface holds 16 u32 offsets into that buffer at +0x40.
    - The pointer is 0 in the zone, so the buffer is **streamed from the `.xsub` packages**: `zm25-*.xsub` for the firefly props.
    - The earlier "+0x80 / +0x88 stream descriptors" and "bit 31 of u32@0xC" guess was wrong.
  - The renderer keeps meshes in a unified geometry buffer (`r_ugbXSurfaceLimit`), uses meshlets and GPU cluster culling (`r_meshletsEnabled`, `r_gpuCullClusterMinThreshold`) and DXR acceleration structures (`r_dxrUseAlphaTesting`). The upload is several GPU-side steps, not one call like images.
  - Materials (0x78) point to techsets (0x50), which are compiled shader permutations and PSOs. Reusing an existing BO7 material is realistic; making new ones is not.
  - Collision is separate: `XModel+0x68` → physics asset / `xmodeldetailcollision`, and the world uses `collisiontile` assets.
  - Kronos does touch that system. Its `collision: %d tiles were missing from built worlds, %d world entries rebuilt` code is right after calls to `exe+0xA0A8C60` and `exe+0xA58CA50` (DLL 0x1800981C6-0x180098243). They sit in a separate unwind chunk, so whether they belong to the same function is not fully verified. So a native path *could* register collision tiles later, but this is unexplored.
- **Kronos exposes none of it**, so this means writing our own native code. That is architecture (b), and it needs an owner decision (gate G1).

---

## 2. Q2: what is known about BO7 asset formats

### 2.1 Public sources (web, read only)

- **GrayWolf** (Kenshin9977, GPL-3.0, C++): "reads every game offline, from its files … to Black Ops 7".
  - Its README says BO7 **models, anims, images, sounds, rawfiles, localize, maps and scripts** export (✓). Maps cover "world geometry, static models, entities, lights, sky … terrain", but "**MW2019, MWIII, BO6 and BO7 have no collision**". Navmesh is not mentioned.
  - It reads zones with **zonekit reader tables "generated from the game's own zone loaders and checked against them"** (`zonekit/profiles/<game>`).
  - It is a reader and converter, not a writer of game formats.
- **atian-cod-tools / acts** (ate47): fastfile **dumpers** for BO3 … BO6 and **BO7**. Fastfile **linkers only for BO3, BO4 and Cold War** ("The linkers create custom fast files"). BO7 GSC compile and decompile (revisions 14-1A).
  - The local `acts fastfilelinker -L` prints exactly `Bo3, Bo4, CW`, and `-C` lists BO3/BO4/CW/COD2020 compressors.
  - acts has a "flexible" writer that needs "secure info" and an AES key for encryption. That is no route for signed BO7 zones.
- **Cordycep + Saluki** (Scobalula): they load the game's assets by **dumping the running game** (`dump cod25-cod.exe`, `RunBO7.bat`; the community wiki warns "turn off the internet … or you will be banned"). They are distributed via Discord, not open source. **Not usable under our rules** (they run and read the live game).
- **Husky → C2M** (Scobalula, then vugi99; GPL-3.0): BSP/world export from the *running* game for CoD4 … BO3/WWII/MWR. **No BO6/BO7.** It is useful only for reading our own BO3 compiled worlds.
- I found **no public document** of BO7's vertex packing, XSurface fields, navmesh or clipmap, and no BO6/BO7 custom-model injection project. The searches for IW9 XSurface layouts and BO6 model injection returned nothing relevant.

### 2.2 What GrayWolf's zonekit tables tell us (local, already installed)

`C:\Tools\GrayWolf\app\zonekit\profiles\bo7\` holds `types.json` (type id → name + loader RVA) and `tables.generated.txt` (2,498 tables: struct size and pointer fields). Summarised by `tools\re\zonekit_layouts.py`.

| id | asset | header | what the table shows |
|---|---|---|---|
| 8 | `xmodel` | 0xD8 | name @0x8; skeleton @0x60 (bones u16@+4, quats/trans arrays); collision and physics block @0x68 (physicsasset, xmodeldetailcollision, ...); charcollbounds @0x78; materials @0x88 (u16@0x10 of them); **LODs @0x90 (u8@0x12 × 0x48 → xmodelsurfs)**; material animation @0xB8 |
| 7 | `xmodelsurfs` | 0x48 | **XSurface array @0x8 (u16@0x20 × 0xF0)**; two stream descriptors @0x10 / @0x18 |
| – | XSurface | 0xF0 | **proven field map in §11**: counts u32@0x14/0x18/0x1C, 16 stream offsets @0x40, rigid runs @0x90 (u8@0xC × 16), bounds @0xC0/@0xCC; the mesh buffer itself is the XModelSurfs' streamed `.xsub` object |
| 10 | `material` | 0x78 | techset @0x20; image table @0x30 (u8@0x6D × 8); constants @0x40 (u8@0x6E × 16) |
| 13 | `techset` | 0x50 | shader permutations |
| 14 | `image` | 0x40 | pixels @0x38 (u32@0x18 bytes); **the struct Kronos fabricates** |
| 28 | `col_map` | 0x2208 | map ents, materials, a 0x4000-byte static table, brush/model arrays |
| 120 | `collisiontile` | 0x80 | name @0x20; vertex and triangle-style arrays @0x28 / @0x30 / @0x60 / @0x70 |
| 275 | `scriptbrushmodel` | 0x80 | physicsasset @0x8 + a small geometry block @0x10 (counts u32@0..@0x10) |
| 33 | `navmesh` | 0xC0 | arrays of 0x68 / 0x10 / 0x20 / 0x38 / 0x4C records; float3 vertices @0x68; a 9-float block @0x78; tile tree @0xB8 |
| 32 / 34 | `aipaths` / `tacgraph` | 0xB0 / – | AI path data next to the navmesh |
| 37 | `map_ents` | 0x948 | entity string + spawn data |
| 40 / 41 | `gfx_map` / `gfx_map_trzone` | 0x10 → 0xB370 / 0x190 | world render data, split across transient zones |

**Caveats:**
- GrayWolf's profile is for exe timestamp `0x6aadce0e`. Kronos's depot exe (`C:\BO7 Kronos\cod25\cod25-cod.exe`) is `0x6abc9e42`, and the Steam HQ exe is `0x6adb2260`, so these are **three different builds**. Struct sizes have held (the four Kronos checks match), but RVAs differ per build.
- The tables give sizes and pointer layout, not field *meanings* or vertex *packing*. Those need GrayWolf's reader source (wish list), checked against our own Cast exports.

### 2.3 Versioning: what changes per update

- Kronos is locked to one build, and every BO7 update means a new Kronos.
- Any native work of ours would be locked the same way: its exe offsets (like `exe+0x88206C0`) need re-finding after each update. Kronos finds them with prologue-byte checks.
- Zone *formats* change rarely, but RVAs and loader tables shift. GrayWolf regenerates its tables from the exe's loaders.

---

## 3. Q3: data we already have locally

| where | what | use for real geometry |
|---|---|---|
| `D:\zm_bo7_map_export\{blackwing,mustafar,harvest}` (5.9 GB) | Per-room OBJ/MTL of the BO3 brushes and placed models in world coordinates, PNG textures, `room.json` (doors, spawns, lights, models + transforms), `whole_map`, `models/` | **The source geometry for every path.** (c) already uses the brushes. (b) would split these OBJs into ≤64k-vertex chunks per material. |
| BO3 Mod Tools `map_source\zm\zm_battlefront_{outbreak,mustafar}.map`, `zm_harvest_feast` | Radiant sources | brush planes → exact convex solids (PHASE 1b) |
| Mod Tools `share\raw\maps\zm\*.d3dbsp` (outbreak 6.6 MB, mustafar 1.4 MB, harvest 0.5 MB) | **compiled** BO3 worlds: triangulated, merged, with collision | cleaner triangle soup than raw brushes; a real collision source |
| Mod Tools `share\raw\maps\zm\*_navmesh.hkt` (outbreak 365 KB, mustafar 77 KB, harvest 49 KB) | **our BO3 navmeshes** (Havok tagfile `hk_2014.2.0-r1`) | walkable polygons per room → teleport zones today; navmesh source for any future BO7 navmesh |
| Mod Tools `usermaps\*\zone\*.ff` + `.xpak` | compiled BO3 map zones (outbreak 274 MB ff + 2.4 GB xpak) | GrayWolf `--game bo3` exports maps **with collision** from these (README: BO3 maps ✓) |
| Mod Tools `model_export`, `texture_assets`, `source_data\*.gdt` | our custom models and textures | already used by the exporter |
| `E:\zm_bo7` (GrayWolf 0.14.4 exports, 9.7 GB) | 1,152 BO7 models as Cast + materials.json + PNG (`model_stats.csv`: bones, textures), `zm_common` (588 models), `mapzones\zm_sat_firefly` (pruned) | **ground truth for decoding XSurface bytes** (compare raw zone bytes against the decoded Cast); the visual piece catalog for (c) |
| `E:\zm_bo7\cache\index\bo7_*.gwi` (122 MB, magic `GWZI`, 0x2671 = 9,841 zones) | GrayWolf's install index: which zone holds which asset | finding donor props and which `_tr` zone to `loadinfiltransient` |
| `C:\Tools\GrayWolf\app\zonekit\profiles\bo7` | BO7 loader tables (section 2.2) | struct layouts without the game |
| `C:\BO7 Kronos\cod25\kronos\tools` (acts dev-3.3.0 + `package_index\hashes-*-bo7.cdb`) | GSC compiler, BO7 hash names, a fastfile reader | names for hashed assets; zone reading |

---

## 4. Q4: candidate architectures, ranked

### #1 (c) BO7 pieces + brush-clone collision (PHASE 1b)

- **Feasibility:** high, today. All its builtins already work in shipped BO7 mods (`own_map_port_tool.md` §3).
- **Fidelity:**
  - Collision follows the BO3 brushes to within 4-20 units.
  - Zombies path round the walls through `disconnectpaths()` carving.
  - Visuals are BO7 look-alike props and floor tiles. Upper floors have no navmesh.
- **Risk:** the entity budget (about 370 free of 900; median room 19-63 tiles); whether `setscale` scales a cloned brush's collision; and host-map flat area.
- **Effort:** probe session (owner, about 30 min per host) → Harvest Feast 1-2 days → Blackwing core 1-2 weeks → Mustafar flattening 1-2 weeks.
- **First PoC step:** the `zm_geo_port_probe.gsc` owner session (owned by the other agent).
- **Upgrade path for real visuals within rules:**
  - Use GrayWolf's index to find large flat BO7 panels (walls, floors, ceilings) and scale them to BO3 brush faces (`setscale` on visuals is proven).
  - A visible prop that the probe shows to block can do visuals and collision in one entity.

### #2 (d) Wait for, and adopt, public tools

**Watch list (signals that would unlock real geometry):**
1. A Kronos update adds a mod asset folder or mod.json key for models, zones or MapEnts, or a plugin loader. Check with `kronos_capability_watch.py` (exit 2 = new); baseline v1.42 saved.
2. acts gains a BO7 linker (`acts fastfilelinker -L` lists more than Bo3/Bo4/CW). This only helps if Kronos also loads unsigned zones.
3. GrayWolf's README flips BO7 collision to ✓, or adds a navmesh export. That would give exact host collision data offline for better host choice.
4. Someone publishes BO7 XSurface vertex packing.

- **Feasibility:** zero cost.
- **Probability:** my estimate is low-moderate within 6-12 months. Kronos's authors already do asset-pool work (weapon pool resize, zone-request injection, collision-tile rebuild), so model or zone loading is a natural next feature for them, but nothing promises it.
- **Effort:** 10 minutes a month.
- **First step:** run the watch script after every Kronos update (`py -3.12 -I tools\re\kronos_capability_watch.py`).

### #3 (b) In-memory mesh swap of existing BO7 models

The idea: pick a large BO7 prop that is loaded on the host (a "donor"). Replace its LOD0 XSurface vertex and index data and its bounds with one of our room chunks, and keep its BO7 material, or point the material's image slots at our textures the way Kronos does for camos. Spawning that model with `spawn("script_model")` + `setmodel` then draws our room.

**Hard blockers under the current rules:**
1. It needs native code running inside the game. Kronos has no hook for it (Q1). Our rules forbid modifying game or Kronos binaries. Even a separate DLL needs a load point and amounts to code injection. **The owner must decide this explicitly (gate G1)**; it stays offline and private.
2. The exe is Arxan-protected, and GrayWolf used a *decrypted dump*. Finding the engine's mesh-upload and streaming functions statically needs a decrypted image of the current build. Getting one means reading the running game's memory (gate G2), which is again outside this task's rules.
3. Kronos's kernel driver and integrity code must not be disturbed. A second hooker in the same process risks crashes and false alarms.

**Technical work if G1 and G2 are yes:**
- Donor selection: a prop with LOD0 only, one material, resident (not streamed) data; found via the `.gwi` index and the host zone.
- Decode the XSurface vertex format from GrayWolf's reader + our Cast files.
- Write it back. Same topology first (move vertices), then a new topology.
- Re-upload through the engine's own path: the streamed-mesh residency, UGB, meshlets and cluster culling data, and BLAS (DXR off first).
- Per-build offset finding, like Kronos's prologue-byte checks.

**Fidelity:** real BO3 room visuals, lit by the host's light grid and probes. Collision stays (c).

**Effort:** about 1 month to donor proof once G1+G2 allow it; **4-6 months** to Spawn Bay visible; **9-12 months** to three maps. Days to weeks of upkeep per BO7/Kronos update.

**Risk:** high. The GPU and streaming pipeline may need engine routines that are hard to find, and every update breaks the offsets.

**First PoC step (static, allowed now):** the field map in section 6.

### #4 (a) Kronos-side extension

**Not possible with v1.42.** There is no plugin or native mechanism (Q1.3). If a future Kronos adds one, it becomes the best way to do (b), with Kronos handling loading and build locking, and it moves into #2's watch list.

### Hybrid (where it ends up)

1. **Collision:** brush clones (c) → native `collisiontile` registration (Kronos already calls the rebuild routine) as a late stretch goal.
2. **Visuals:** BO7 pieces (c) → donor mesh swap (b), if G1.
3. **Navmesh:** host + carving + teleports (section 5).

---

## 5. Q5: navmesh and lighting for real geometry

### Navmesh

- **N1, now:** host navmesh + `solid()` / `disconnectpaths()` carving + `forceteleport` + the zombie goal function, as in PHASE 1b.
  - Use our **BO3 `.hkt` navmeshes** offline to mark walkable areas per room: teleport pads for raised floors, and zombie spawn sanity checks.
  - This needs a Havok 2014 tagfile reader (wish list: HavokLib) or our own small parser.
- **N2, native only:** replace or extend the BO7 `navmesh` asset (id 33; header 0xC0: polygon records, float3 vertices @0x68, a tile tree @0xB8), keeping `aipaths` (32) and `tacgraph` (34) consistent.
  - Source: our BO3 Havok navmesh, converted, or regenerated from our geometry with Recast (wish list).
  - **Very high risk**: undocumented format and AI-side caches. Months, with no guarantee.
  - Only after (b) works.
- **N3, always available:** keep zombies at ground level on flat hosts, and use `forceteleport` / goal functions on stairs and lifts (Mustafar flattening).

### Lighting

- **L1, now:** per-room vision set, `setgameprops` / lighting banks, sun colour and direction, and FX lights at the BO3 light positions (`room.json lights`).
- **L2, with (b):** a swapped mesh drawn as a script model gets the host's light grid and probes at its position (dynamic-model lighting; `r_lgv*`). That gives no lightmaps.
  - Trick: bake BO3 lighting or AO into our textures offline. The BO3 lightmaps are in our compiled zones and GrayWolf can export them; or bake with Blender from the room OBJs.
  - The PNGs then go through Kronos-style GfxImages.
- **L3:** real BO7 lightmaps and probes for new geometry need the `gfx_map` pipeline (baked offline by IW's tools). **Not reachable.**

---

## 6. The first proof step (static, no game, allowed now)

**"Donor + field map v1"** (tools: `zonekit_layouts.py`; next script to write: `xsurface_fieldmap.py`).

1. Pick 3 candidate donors from the zones the hosts already load: firefly, ruby and hornet. Choose large, LOD0-only, single-material props from `E:\zm_bo7\mapzones\zm_sat_firefly\bo7\models` and `model_stats.csv`. Add bounds by parsing the Cast files we already have (no new export).
2. For each donor, print the XModel → LOD → XModelSurfs → XSurface chain with every pointer and count field (`zonekit_layouts.py --types xmodel,xmodelsurfs --depth 3`). Mark which fields are counts (verts, tris, surfaces), which are stream descriptors, and which are bounds.
3. Match the counts to the decoded Cast mesh (vertex and face counts per surface). That proves which fields are which, with no game and no new tools.
4. Write up: resident or streamed (bit 31 of the descriptor's u32@0xC), index width, and the vertex-count ceiling per surface. Our room-chunking (≤ N verts per chunk) depends on these.

**Pass criterion:** for all 3 donors the table-derived counts equal the Cast counts. That settles the layout question for (b), so that gate G1 is decided on facts rather than guesses.

**Result 11-29: PASS, 3 of 3** (details in §11; data in `data\re\donor_fieldmap_firefly.json` and `..._kronos.json`). It went further than the criterion.
- The streamed mesh buffers were fetched from `.xsub` and decoded with our own codecs. Positions, UVs, normals and all 8,188 triangles equal the Cast exports.
- All three donors are single-material and LOD0-only in the export. All three are **streamed, not resident**.
- Index width: a u16 index run, so at most 65,536 vertices per surface. Faces are in meshlets of at most 256 triangles with 8-bit local corners.

---

## 7. Roadmap, month by month (from December 2026)

Gates:
- **G1:** the owner allows our own native code in the Kronos process, offline and private only, never online.
- **G2:** the owner allows reading the running game's memory to get a decrypted exe image (needed to find engine functions statically).

| month | (c) collision + BO7 pieces (other agent / main pc) | real-geometry research (this track) | gate / deliverable |
|---|---|---|---|
| **M1, Dec 2026** | Probe sessions on ruby, firefly and hornet; Harvest Feast collision playable; core-16 Blackwing. **New input:** exact compiled collision boxes and clip brushes from `bo3_world_reader.py`, and walkable polygons from `hkt_tagfile_reader.py` (§12-13) | ~~§6 donor + field map v1~~ **done 11-29, PASS**; ~~Cast bounds~~ done (`cast_stats.py`); ~~`.hkt` navmesh reader~~ done (`hkt_tagfile_reader.py`); `.gwi` index reader (Codex, still open); monthly `kronos_capability_watch.py` | **G1 + G2 decision:** memo ready (`g1_g2_decision_memo.md`, recommends G2 no / G1 not now) |
| **M2, Jan 2027** | Blackwing wings with anchors; door-gated streaming; flat-panel visual pieces from the GrayWolf index | If G1/G2 are *no*: stop (b); improve (c) visuals (scaled BO7 panels, baked-look textures on UI only). If *yes*: decrypted-exe study; find the mesh upload / streaming / UGB functions (the way Kronos found `exe+0x88206C0` for images) | design doc for the native PoC |
| **M3, Feb** | Mustafar flattening + teleports; all three maps playable on (c) | (b) PoC 1: move the vertices of one resident donor (same topology) in memory | PoC 1 pass/fail |
| **M4, Mar** | polish, lighting looks (L1) | (b) PoC 2: new topology (a cube, then one Spawn Bay wall chunk), DXR off | PoC 2 pass/fail; **go / no-go for (b)** |
| **M5-M6, Apr-May** | n/a | Spawn Bay visuals as swapped meshes on top of (c) collision; textures via our own GfxImages on cloned material image slots; L2 baked lighting in textures | first "real BO3 room in BO7" |
| **M7-M9, Jun-Aug** | n/a | Harvest Feast whole map → Blackwing core → Mustafar; per-update offset finder | three maps with real visuals |
| **M10+** | n/a | stretch: `collisiontile` registration (real collision), then N2 navmesh research | optional |

**Realistic timelines:**
- **Playable with BO3-shaped collision:** Harvest Feast in December, all three by about February. This is (c) and needs nothing new.
- **Real BO3 visuals:** earliest about 4-6 months after G1+G2 are granted, with a real chance PoC 2 fails on the GPU and streaming side. Three maps in about 9-12 months.
- **Real BO7 navmesh and lightmaps for our geometry:** not expected. Plan around N1/N3 and L1/L2.
- **Any of this sooner** only if (d) happens: Kronos adding model or zone loading.

---

## 8. Scripts written (analysis only, `tools\re\`)

| script | what it does |
|---|---|
| `pe_survey.py <pe> [--grep RE] [--json]` | Pure-Python PE reader: sections + entropy, imports (incl. delay), exports, TLS, topic-grouped string hits |
| `xref_strings.py <pe> <dumpbin.asm> --pat RE [--dump]` | Finds the functions that use given strings (RIP-relative refs → `.pdata` function) and prints their calls and string refs. That is how §1.2 was traced. The listing comes from `MSYS_NO_PATHCONV=1 dumpbin /nologo /disasm:nobytes /section:.text <dll>` |
| `zonekit_layouts.py [--types ..] [--depth N] [--list] [--json]` | Reads GrayWolf's BO7 zonekit tables → asset header sizes and pointer and array trees (§2.2) |
| `kronos_capability_watch.py [--baseline-write]` | After a Kronos update: new asset folders, log prefixes, mod.json keys, geometry or plugin words, plus a pool-id cross-check against zonekit; exit 2 = something new. Baseline: `tools\re\baselines\kronos_capabilities_baseline.json` (v1.42) |

All of them only open files for reading. The disassembly listing (about 366k lines) was written to the session scratch folder, not the project.

Added 11-29 (maptool FORMATS). All are our own code; the sources they were checked against are listed in `tools\re\THIRD_PARTY.md`. Run each one with `py -3.15 -I` (Python 3.15 for `compression.zstd`) and give every path as an argument.

| script | what it does |
|---|---|
| `bo7_ff_reader.py probe/decompress <ff> <out> --oodle <oo2core dll> [--patch <fp>]` | BO7 fastfile (IW header 0x19) → raw zone. It handles the signed header, Oodle Kraken blocks and the `.fp` VCDIFF patch. The output size is checked against the header (firefly: 0x115c6c94 after the patch) |
| `bo7_xsub_reader.py find/extract <cod25 dir> <key> ...` | `.xsub` (KAPI v23) hash tables, then one object, with its frames and Oodle blocks decoded |
| `cast_stats.py <models dir> [--single] [--json]` | Per-model mesh counts, bounds and material from our Cast exports, ranked by size |
| `xsurface_fieldmap.py <zone.dec> <casts...> [--xsub <cod25> --oodle <dll>]` | §6 proof: finds the XSurface records, checks the field map, fetches and decodes the mesh buffer, and compares it with the Cast data |
| `bo3_world_reader.py info/export/compare <map.d3dbsp> [...]` | BO3 compiled world → `draw.obj`, `collision.obj`, `world.json`. `compare` checks it against `D:\zm_bo7_map_export` (§12) |
| `hkt_tagfile_reader.py classes/dump/navmesh <navmesh.hkt> [--bsp] [--obj] [--json]` | Havok 2014 binary tagfile reader; walkable navmesh polygons in BO3 inches, checked against the `.d3dbsp` (§13) |

Outputs kept in the project are in `data\re\`: `donor_fieldmap_firefly*.json`, `bo3_world\zm_harvest_feast\` and `bo3_navmesh\<map>.obj/.json`. The decompressed zones (about 290 MB each) stay in the session scratch folder.

---

## 9. Download wish-list (done 11-29: the owner approved, and all 8 are cloned read-only in `E:\re_src\`; see `tools\re\THIRD_PARTY.md`)

What each one turned out to be:
- GrayWolf: the BO7 readers. Its fastfile decoder (wolff) is a separate repository and is *not* included.
- acts: an MIT-licensable container and VCDIFF layout. Its BO7 *asset* handler runs the game's own loaders from a decrypted exe, so it is not usable for us.
- C2M / Husky: the BO3 in-memory world only, with no collision.
- HavokLib: no tagfile support.
- recast / luajit: not used yet.

| # | repo / files | licence | why we want it |
|---|---|---|---|
| 1 | **github.com/Kenshin9977/GrayWolf**: the BO7/IW readers in `src/` (the xmodel / xsurface vertex decode, material and image readers, map (`gfx_map`) reader, the zonekit transcriber, the `Games/IW/Container25` .ff/.fp/.xsub reader). README, BUILDING.md | GPL-3.0 | The **only** public decoder of BO7 meshes, materials and world. We need the vertex packing and stream-descriptor logic to *write* the inverse for (b) and to measure prop bounds for (c). Private use; anything we derive stays private (GPL obligations apply only if we distribute). |
| 2 | **github.com/ate47/atian-cod-tools**: `src/acts/tools/bo7/` (bo7.cpp, bo7_ida.cpp), `src/acts/tools/fastfile/` (fastfile_handlers, fastfile_flexible, fastfile_xpak, the bo3/bo4/cw linkers), LICENSE.md | see LICENSE.md (check) | The fastfile container and xpak/xsub reading for BO7, and the only open *linker* code as a reference if Kronos ever loads custom zones. We already run its binary (`acts`) for GSC. |
| 3 | **github.com/vugi99/C2M** (Husky fork) and **github.com/Scobalula/Husky** | GPL-3.0 | BO3 GfxWorld / clipMap layouts, to turn our own compiled BO3 worlds into clean triangles + collision (better than raw brushes). No BO7 support, reference only. |
| 4 | **github.com/PredatorCZ/HavokLib** (or another hk2014 tagfile reader) | GPL-3.0 | Read our BO3 `*_navmesh.hkt` (hk_2014.2.0-r1) → walkable polygons for teleport zones (N1) and any future navmesh (N2). |
| 5 | **github.com/recastnavigation/recastnavigation** | zlib | Offline navmesh generation from our room OBJs, to plan zombie areas on raised floors; the source for N2 if it ever happens. |
| 6 | **github.com/dtzxporter/cast** (Cast format + Blender plugin) | MIT | A stable Cast parser to read the `E:\zm_bo7` model exports (bounds, vertex and face counts) for §6. |
| 7 | **github.com/Nico-Posada/cod-luajit-decompiler** | see repo | Optional: read BO7 LUI bytecode (`E:\zm_bo7\ui`, 3,769 .luac) for HUD and menu work. Not needed for geometry. |

Not wanted: Cordycep and Saluki (not open source; they read the running game; the community wiki warns of bans if online). C2M for BO7 (does not exist).

---

## 10. Questions for the helpers (also posted in group_chat.md)

- **Codex:**
  - (1) Reverse the `GWZI` index format of `E:\zm_bo7\cache\index\bo7_d51cb97a20e3f49a.gwi` read-only (header: 0x2671 = 9,841 zones; offsets at 0x18/0x28/0x30...). Goal: a CSV of zone → xmodel hashes for zm_sat_firefly / ruby / hornet and their `_tr` zones, named via `acts\package_index\hashes-xassets-xmodels.cdb`.
  - (2) With `acts gscd` on BO7 stock scripts, list any builtin that names `collisiontile`, `navmesh`, `brushmodel` or `spawncollision` (read only; no test-linking in live mods).
- **Kilo:** both asks were **done here on 11-29** (`cast_stats.py`, `hkt_tagfile_reader.py`), so they are withdrawn.
- **Codex (1)** is still useful but no longer blocks anything. `xsurface_fieldmap.py` now finds donors by their counts in the decompressed zone, without the index.

---

## 11. BO7 model layout, proven (maptool FORMATS, 11-29)

**Method.** The analysis was static, and the game was not launched.
- `bo7_ff_reader.py` decompressed `zm_sat_firefly.ff` and applied its `.fp`, once from the Steam install and once from Kronos's own `C:\BO7 Kronos\cod25` copy. The Oodle Kraken blocks went through the game's `oo2core_8_win64.dll`, loaded read-only.
- `xsurface_fieldmap.py` found the donors' XSurface records by their counts and checked every other field.
- `bo7_xsub_reader.py` fetched each donor's streamed mesh buffer, and the field-map script decoded it with our own codecs.

**Donors** (single mesh, from `cast_stats.py --single` over the firefly export):

| donor | V / F | size (in) | meshlets | mesh buffer (`.xsub` key, bytes, package) |
|---|---|---|---|---|
| `sat_zm_gate_frame_metal_02_relic` | 238 / 296 | 17.5 x 272 x 194.5 | 5 | 65c16a01417b6269, 5,216, zm25-00000 |
| `sat_zm_mechanic_garage_pap` | 6,892 / 7,844 | 17.3 x 27.2 x 22.2 | 123 | 279a7f0fd60fe90f, 149,616, zm25-00000 |
| `sat_zm_drone_arcxd_box` | 96 / 48 | 54 x 44 x 26 | 1 | 724fbd4e1d94673b, 1,840, zm25-00012 |

**Result: PASS on both builds.**
- Counts, short copies, table counts and bounds all agree; the bounds agree to 0.0001 in.
- The decoded positions differ from the Cast data by at most 1/10 of a 21-bit step.
- UVs match exactly, with no V flip, and normals match exactly (dot = 1.0).
- All 8,188 triangles match. GrayWolf's Cast writer stores each triangle reversed, as (c, b, a).
- The Cast exports are in centimetres (GrayWolf `unit: Centimeter`), so they divide by 2.54.

### The chain (offsets in the current build; Kronos's build is identical)

- **XModel (0xD8):**
  - name hash @0, name @8, surface count u16 @0x10, LOD count u8 @0x12;
  - skeleton @0x60, collision / physics @0x68, charcollbounds @0x78;
  - material handles @0x88, LODs @0x90.
  - GrayWolf and acts' `bo7_unlinker_xmodel.cpp` agree on all of these.
- **XModelLodInfo (0x48):**
  - XModelSurfs @0 as **`hash | bit 63`**, a reference by name;
  - surfaces @8, which is 0 in the zone (the game copies the XModelSurfs' surface pointer here at load);
  - LOD distances float[3] @0x10 (26 / 52 / 104 on the gate), surface count u16 @0x1C.
  - Seen at zone offset 0xc887bb3 for the gate.
- **XModelSurfs (0x48):**
  - name hash @0, surfaces @8 (inline: `0x7000000000000000` "follows"), stream info @0x10, surface count u16 @0x20.
  - In the zone stream the surface array (0xF0 each) comes right after it, followed by the **stream info (0x18)**: u64 buffer pointer (0 = not resident), u64 **`.xsub` key**, u32 buffer size, u32 0.
- **XSurface (0xF0):**

  | offset | field |
  |---|---|
  | @0 | u16 status (0, or 0x20 on the box) |
  | @2 / @4 / @6 | u16 copies of V / F / meshlet count |
  | @0xC | u8 vertex lists (rigid runs) |
  | @0x14 / @0x18 / @0x1C | u32 V / F / meshlet count |
  | @0x24 | u16 x 8 weight counts |
  | @0x34 | u32 weights size |
  | @0x3C | float scale (-1 = take max(half) of the bounds) |
  | @0x40 | **u32 x 16 offsets into the mesh buffer**: [0] positions, [1] uvs, [2] tangent frames, [3] u16 index run, [4] meshlet tables, [5] meshlet corners, [6] colours (0xFFFFFFFF = none), [8] 2nd uv, [14] skin weights |
  | @0x80 / @0x90 | hashes in the zone (runtime pointers) |
  | @0xC0 | **bounds mid** float3 |
  | @0xCC | **bounds half** float3 |

  - *The slot numbers are GrayWolf's, and the decode confirms them. The order in the buffer differs: the u16 index run (slot 3) sits at offset 0, followed by positions, uvs, tangents, meshlet tables and corners. For the gate that is 0 / 0x290 / 0xA00 / 0xDB8 / 0x1170 / 0x1210, ending at 0x1460.*
- **Mesh buffer (one per LOD, the streamed `.xsub` object):**
  - **positions:** 8 bytes, three 21-bit unsigned fields: `p = (q * 2 / 0x1FFFFF - 1) * scale + mid`;
  - **uvs:** 4 bytes, two half floats (U, V);
  - **tangent frame:** 4 bytes, a smallest-three quaternion (10 / 10 / 9 bits plus a 2-bit dropped index). The normal is R · (0, 0, 1);
  - **index run:** u16. Faces are in **meshlet tables of 32 bytes**:
    - face count = byte 19 + 1 (at most 256);
    - first index u24 @20; corner width = bit length of byte 23; corner data offset u32 @24;
    - byte 28 = delta width, or 0x10 for "every corner full width";
    - each triangle is a first corner plus two sign-magnitude deltas, local indices wrap at 8 bits, and each local index looks up the u16 run;
    - **bytes 0-18 are not decoded.** They are probably the meshlet's culling bounds and cone, and a writer would have to produce them.
  - Each buffer's size equals the stream-info size and the `.xsub` entry size exactly.

### What this means for writing our own meshes (option b, or a future Kronos model loader)

- **Chunking:** at most 65,536 vertices per surface (u16 run), meshlets of at most 256 triangles, and one 21-bit box per surface. A 6,400-unit room quantises to about 0.003 units, so precision is no issue.
- **Residency:** all three donors are **streamed, not resident**. A swap must go through the game's `.xsub` streaming path or rebuild the GPU-side buffers itself.
- **Fragility, measured:** in the *unpatched* base `zm_sat_firefly.ff`, the XSurface fields from 0x80 to 0xD8 sit **8 bytes earlier** (bounds @0xB8 / @0xC4). The struct changed between the original build and the current one, while 0x00-0x7F stayed the same. Any native or binary work is build-locked.
- **Collision:** GrayWolf's `HavokTagfile.h` shows that BO7 collision tiles and col_map shape lists are **Havok 2024.2 TAG0 `hknp` shapes**. Writing those needs a Havok shape writer, which does not exist publicly. Collision for (b) stays on (c).
- **Data-only variant:** replacing a donor's `.xsub` object in Kronos's private copy. The signed zone fixes V, F, the meshlet count and the bounds, so this could only reshape a prop inside its own box. It also means editing game data, which needs an owner decision. Parked.

## 12. BO3 compiled world (`.d3dbsp`), read exactly (11-29)

C2M and Husky read the *running* BO3's GfxWorld:
- positions float3;
- 20-byte vertex data (colour, float UV, packed normal, pad);
- u16 indices;
- 96-byte surfaces.

They export **no BO3 collision** (their `CollisionMap` is a name only). The `.d3dbsp` file was therefore worked out from our own files. It is the CoD4-family `IBSP` layout at version 0x5F with 25 (id, size) lumps.

| lump | record | meaning (checked) |
|---|---|---|
| 0x00 | 72 B | material: name[64], u32 surface flags, u32 content flags (solid 0x1; `clip` 0x20430200; tool volumes 0x2000000x) |
| 0x04 | 16 B | planes (only the non-axial ones; Harvest has 11) |
| 0x05 | 8 B | brush sides: the first 6 per brush are axial distances (min x, max x, min y, max y, min z, max z); the rest index a plane; plus u32 material |
| 0x06 / 0x07 | u8 | side adjacency for collision edge walking (not needed) |
| 0x08 | 4 B | brushes: u16 sides, u16 material (the side counts add up to lump 5) |
| 0x09 | 28 B | surfaces: material u16 @0, first vertex u32 @16, vertex count u16 @20, index count u16 @22, first index u32 @24 (index counts add up to lump 0x0B) |
| 0x0A | 68 B | vertices: xyz, normal, colour, uv, lightmap uv, tangent, binormal |
| 0x0B | u16 | indices, relative to the surface's first vertex |
| 0x11 / 0x12 | u8 / 12 B | per-brush corner count / all brush corners (float3) |
| 0x20 | 44 B | models: bounds, u16 first / count surfaces, u32 first / count brushes; model N = the entity with `"model" "*N"` |
| 0x22 | text | entity string |
| others | – | cells, nodes, leafs, lighting, probes: not needed |

**Checks:**
- Our clipped brush polygons reproduce the compiler's own corner list (lump 0x12) for **every brush on all three maps**: 4,300 / 12,828 / 38,516 corners, worst error 0.1.
- Against `D:\zm_bo7_map_export`, built from the `.map`:

  | map | BSP draw triangles on an exported brush face | exported faces on a solid collision polygon | bounds |
  |---|---|---|---|
  | Harvest | 100% (1,440) | 100% (2,508) | identical |
  | Mustafar | 100% (2,007) | 99.5% | identical |
  | Blackwing | 99.97% (31,724 of 31,734; the rest are chalk-buy decals) | 100% | identical |

- The BSP has **less** draw area than the export (Harvest -4.5%) because the compiler removes hidden faces.
- The BSP carries **clip brushes the export does not have**: 314 on Harvest, 1,180 on Mustafar and 980 on Blackwing.
- Brush entities are named. Harvest has 11 door `script_brushmodel`s and 10 zone `info_volume`s.

**Use for (c) now:** `export` writes `collision.obj`, with one object per brush tagged `solid` / `clip` / `sky` and its owner. That list gives the exact boxes PHASE 1b needs, including the invisible clip around props that the `.map` reader has to guess. The Harvest export is kept in `data\re\bo3_world\zm_harvest_feast\`.

## 13. BO3 navmesh (`*_navmesh.hkt`), read exactly (11-29)

**The format.** A `.hkt` is **several Havok binary tagfiles back to back**: magic `1E0DB0CA CEFA11D0`, tagfile version 5, SDK `hk_2014.2.0-r1`. Each one ends on its own end tag. In order they hold:
1. the generation settings and a plane volume;
2. `hkaiUserEdgePairArray`;
3. `hkaiDirectedGraphExplicitCost` (the cluster graph);
4. the `hkaiStaticTreeNavMeshQueryMediator`, `hkaiNavMesh` and AABB tree;
5. a `hkStringObject` (the metadata JSON).

**The encoding**, as implemented in `hkt_tagfile_reader.py` and validated by reading every file exactly to its last byte:
- zig-zag varints and remembered strings;
- class definitions with typed members, interleaved with the objects;
- objects as class index + member bitmap + values;
- arrays are a count, then:
  - int runs (including struct-array columns) start with a width code;
  - vector arrays start with "floats per element";
  - struct arrays are stored column by column.

**Units.** The navmesh is in **metres**. characterHeight is 1.8288 = 72 in; the max step is 0.4572 = 18 in. The reader converts to inches (x 39.37).

**`hkaiNavMesh`:**
- faces {startEdgeIndex, numEdges, ...}, edges {a, b, oppositeEdge, oppositeFace, ...}, vertices (vec4);
- faceData with 2 values per face;
- a walkable polygon = the `a` vertex of each of the face's edges.

| map | faces | vertices | polygon sizes | walkable area | faces standing on a BSP brush top | centroid inside a solid/clip brush |
|---|---|---|---|---|---|---|
| Harvest | 472 | 832 | 3-13 | 133,852 sq ft | 457 (97%) | 3 |
| Mustafar | 654 | 1,679 | 3-25 | 165,830 sq ft; z 30-126 only, so the lower levels are not covered | 647 | 5 |
| Blackwing | 3,700 | 7,041 | 3-15 | 514,893 sq ft | 3,620 | 61 |

The faces counted as inside a brush are concave-polygon centroids or thin clip.

**Outputs:** `data\re\bo3_navmesh\<map>.obj/.json`.

**Use now (N1):** spawn sanity checks, teleport pads, and "is this BO3 spot walkable" lookups in the (c) port.

**Use later (N2):** if a BO7 navmesh writer is ever possible, this is the source. BO7's `navmesh` asset (id 33) is a different, undocumented format, so N2 is still not reachable.

**HavokLib** was no help: it does not read tagfiles. **recastnavigation** is not needed for N1, because we already have the real navmesh. It only matters if we ever generate new navmeshes, and building it would need the owner's OK first.
