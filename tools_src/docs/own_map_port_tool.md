# Our own BO3 to BO7 map port tool: phase 1 + 1b

Owner decision (11-29): we build our own BO3 to BO7 map port tool from scratch. We do not ask the community and we download nothing. Goal: the real geometry of Blackwing Station, Mustafar and Harvest Feast, playable in BO7 through the public Kronos loader.

This doc has three parts: what Kronos and BO7 allow (with evidence), the architecture we chose, and a phased plan. The first working proof is `tools\bo3_room_to_bo7_geo.py`, together with the generated GSC in `scripts\geo_port\` and the plans and PNGs in `data\geo_port\`.

---

## 1. Findings (evidence)

### Q1. Can Kronos load NEW models / geometry / materials into BO7?

**No, not through anything Kronos v1.42 exposes.** It can load **existing** BO7 zones at runtime, which widens the prop palette but adds no new assets.

Evidence:

- **Kronos runtime** = `cod25\XINPUT9_1_0.dll` (v1.42, 5,016,064 bytes; listed in `kronos\launcher_manifest.txt`). Reading its strings gives the complete list of asset paths it handles:
  - `%s\kronos\Assets\Images\` and `%s\kronos\Assets\Images\%s\*`: PNG images. They replace images by name or add new named images for LUI (`images: %s texture %08x`, `images: %ld loaded, load hook %p`). Camo packs are a variant of this (`%s\kronos\Assets\Camos`).
  - `\kronos\Assets\Audio`: OGG files that replace sounds by hash (`audio: %s -> %016llx`, `audio: db insert hook %p`).
  - Lua: `*_post.lua` files (`lua: %s did not load`) and `Assets\Lua\ui\LUIFPSCounter.lua`.
  - GSC: `custom_scripts\` and `mods\*\scripts\`, compiled by acts (`"{}" gscc "{}" -o "{}" -g bo7 -p bo7 --name ...`), with custom builtins `nengine_store_*`, `nengine_text`, `nengine_team` and so on.
  - Mods: `mod.json` (name, author, version, type, requires, description). **The DLL has no key for zones, fastfiles or models.**
- **No model, geometry or navmesh path exists.** The strings `xmodel`, `material` and `image` appear only in the imgui NetConstString viewer type list (around offset 0x16f990). There is no `MapEnts`, `SpawnVars`, `Rawfiles` or `StringTable` string in the DLL. The `Assets\MapEnts\SpawnVars`, `Assets\Rawfiles`, `Assets\Scripts` and `Assets\StringTable` folders exist but are **empty and unused**. The launcher (`KronosLauncher.exe`) only knows `Assets/Lua/`, `Assets/Images/` and `Assets/Audio/`.
- **Asset-pool and zone code exists in the DLL, but only for Kronos's own fixed purposes:**
  - It logs the asset pool table (`asset pool table at exe+0x%llx`).
  - It raises the weapon pool from 1300 to 2000.
  - It adds `global_stream_cfwd_mp` as an "extra pack" in zone request 4 (carry-forward).
  - It force-loads `srv_ingame_br + ingame_br` in request 9.

  The names are hardcoded and nothing reaches mods. All of these are signed Activision zones that are already installed.
- **What GSC can load:** `loadinfiltransient(<zone>)`, `isinfiltransientloaded()` and `unloadinfiltransient()` (Phantom `zm_sandbox.gsc` lines 608-629, e.g. `load mp_ww_prop_sat_3_pumpkins_execution_tr prop_sat_3_pumpkins_execution`). This loads any installed `_tr` transient zone, so models from other maps or modes can spawn. They are still only BO7's own assets.
- **We cannot build a custom fastfile.** BO7 has no public linker, and its zones are compressed, signed and encrypted. GrayWolf and acts **read** them (`E:\zm_bo7\inventory.md`, `acts fftest/ffexe`) but do not write them.
- **Kronos Lua** (`LUIFPSCounter.lua`) exposes UI only (`CLUA.PushXHashAsset`, `KRONOS.hud`) and has no world or asset API.

### Q2. Collision: can GSC make collidable geometry?

**Yes, by cloning brushes.** This is the core of our architecture.

- **`clonebrushmodeltoscriptmodel(<script_brushmodel>)`** gives a script_model the collision of one of the map's brush entities. It works with any origin and angles, and `solid()` turns it on. Mods that ship and work in game already use it:
  - Forge `modtools_zm.gsc` 8727-8862 (`zmo_copy_collide`: machine copies get their clip), 12428-12487 (`zs_clip_make`: picks the brush whose `getboundshalfsize()` best matches a door model and clones it) and 12834-12895.
  - Phantom `zm_sandbox.gsc` 397-436. Its comment reads: *"BO7 props have no collision of their own (solid() only makes zombies walk around them). The game gives props collision by copying a brush's shape"*. Mode 3 is an "invisible block (copy of brush on a helper entity)".
- **Most props do not block players.** Forge `modtools.gsc` 1946-2007 (`gbp_blocks`) traces through a placed model and says `"<model> has no built-in collision (solid is on, but nothing blocks)"`. Some xmodels do carry collision. The probe measures which ones.
- **Brush sources per map:** every `script_brushmodel` (`getentarray("script_brushmodel","classname")`). Named examples are `interactable_clip`, `perk_machine_choice_clip` and door slabs (`s.interact.doors`). `kronos\sandbox_dbg\state.json` shows **65 brushes on zm_sat_ruby**. Their sizes are only readable in game (`getboundshalfsize`, `getboundsmidpoint`), so the probe records them.
- **`setscale()`** exists on script_models (Forge `gbp_rescale` and Phantom zombie size). Whether a cloned brush's **collision** scales with it is unknown. The probe tests it (T2).
- **Not available or not usable:**
  - Spawning a `script_brushmodel` from GSC: nobody does it, and the engine has no brush model to give it.
  - `spawncollision`: hashes `3feb09f6444b6610`. It appears in no working BO7 mod. An unknown builtin makes Kronos refuse to link the whole script (`gsc: %s unknown builtin %016llx`, `not linked`), so it may only be tried in a throwaway file.
  - `physicstrace`: banned by our rules.
- **Entity budget:** about 900 per match. `sandbox_dbg` shows `"entities": "449 of max 900"` on ruby, which leaves about 370-450 for us. Every collision tile is one entity, so streaming by room is required.

### Q3. Navmesh and zombie pathing

- **Zombies walk on the map's baked navmesh only.** It is part of the map zone and cannot be extended (no asset path, see Q1). `getclosestpointonnavmesh(p)` only queries it (Forge 15211/15411, Phantom `zm_zmap`/`zm_zz_devmenu_*`).
- **Carving works on top of it.** `solid()` makes zombies walk around an entity (Phantom comment), and Forge pairs `solid()` + `disconnectpaths()` / `connectpaths()` for doors and copied machines (8855-8856, 11680-11688, 12956-12973). Our collision tiles therefore act as **dynamic obstacles** on the host navmesh, so zombies path around our walls. The probe test T4 verifies this.
- **Forcing paths:**
  - `forceteleport(pos, angles)`: Phantom `zm_zmap.gsc:245` and the existing play layer, which moves new zombies to BO3 spawn spots on open zones.
  - The game's zombie goal function, `namespace_56fb43fc0b6ee43e::function_578a4940ca2d03d0(goal, priority)`, used by Rex Arena 5316-5355 for Z-Rex chase.
- **Consequence:** pick a host area whose navmesh already covers a **large flat region**, build on its ground, and let our tiles carve it. Raised BO3 floors (platforms, upper decks, Mustafar's levels) have **no navmesh**. Players can stand on them (tiles collide), but zombies need teleports or must be kept to ground level.

### Q4. Lighting

- **No custom lightmaps or light entities.** BO7 lighting is baked and probe based, and no asset path exists. Our tiles are invisible, and our visible props (layer 2) take the host's lighting at their position.
- **What script can change:** `setsuncolorandintensity`, `setsundirection` / `resetsundirection`, `setskyrotation`, and `setgameprops(%"<bank>")` for sky and lighting looks from other maps. There is also `lighting_pbg::function_eaa082ab7b0c93a8(bank, 2)`, which switches the map's own lighting banks 1-8, and `visionsetnaked` / `visionsetnakedforplayer` (Forge `modtools.gsc` 10068, 10115, 10188-10251, 10516). Map scriptables have `light` / `lights` part states, and FX can add glows and fire (`playfx`, `playfxontag`).
- **Phase-1 lighting** = a per-room "look": a vision set and a bank choice when a player enters a ported room, plus FX lights at the BO3 light positions (`room.json lights`).

### Q5. Host map per BO3 map

BO3 footprints, from `D:\zm_bo7_map_export\*\rooms\*\room.json`:

| BO3 map | rooms | extent (units) | floors | tiles: assumed / ideal / ideal+scale |
|---|---|---|---|---|
| Harvest Feast | 19 | 6400 x 4864 | all z=0 | 2903 / 1287 / 640 |
| Blackwing Station (all) | 197 | 30976 x 14720 | all z=0 | 17500 / 9080 / 6822 |
| Blackwing core 16 (play-layer set) | 16 | 4736 x 6656 | z=0 | 1741 / 1020 / 851 |
| Mustafar | 33 | 8768 x 8960 | 9 levels, -348 to +128 | 7816 / 5021 / 4799 |

There is no navmesh data offline, so the host choice must be **measured**: `geo_probe nav` gives a navmesh height grid, and `survey` finds the largest flat rectangle and the best anchor and yaw for the BO3 footprint. Provisional picks, to be confirmed by the survey:

| BO3 map | provisional host | why | first survey spots |
|---|---|---|---|
| Harvest Feast | **zm_sat_firefly** (Ashes of the Damned) | Farm theme; open outdoor POIs (Vandorn Farm, Exit 115, Ashwood); Forge's firefly list has the village props (bo3_map_to_bo7 preset). Must keep **no Star Wars assets** (BO7 props only, so fine). | Vandorn Farm fields, Exit 115 |
| Blackwing Station | **zm_sat_ruby** (Astra Malorum) for the look; **zm_sat_firefly** if ruby has no flat 4.7k x 6.7k area | Sci-fi props load on ruby (preset); Ashes has the most open ground. Port the **core 16 rooms first**, then whole wings, each wing with its own anchor. | ruby main open areas; firefly launchpad |
| Mustafar | **zm_sat_hornet** (Kowakujo) | The floor plan was already tested there (preset); rock/volcano look. The levels must be flattened (section 3, phase 2). | Tenshu castle grounds |

`zm_sat_scarab` (Rex Infernus) is a poor host: Directed mode crashed there (`collision: 4 tiles were missing from built worlds`, CLAUDE_HANDOFF.md). `zm_sat_ztron4` is Dead Ops Arcade 4 (top-down camera), so it is not a host either.

---

## 2. Chosen architecture: "brush-clone collision over a host navmesh"

```
BO3 .map (Radiant planes)          host map (BO7, in game)                  owner's PC
        |                                 |                                     |
 bo3_room_to_bo7_geo.py geo        zm_geo_port_probe.gsc  --(nengine_store)--> kronos\geo_port_probe\<map>.json
   - convex brushes -> boxes          census: every script_brushmodel + size  |
   - classify (wall/block/            clone/scale/rotate/carve tests          v
     platform/door/floor/...)         which Forge props really block      geo --catalog <json>  (real tile sizes)
   - tile each box with brush         navmesh height grid                 survey <json> --map X (anchor + yaw)
     clones from the catalog                                                   |
   - check coverage + doorways                                                 v
   - PNG + JSON + GSC   -------------------------------------------------> zm_geo_<key>.gsc (collision layer)
                                                                           + bo3_map_to_bo7 layers (props, play)
```

1. **Geometry source = the real BO3 brushes.** We parse the Radiant `.map` (iwmap 4) planes and intersect them into convex solids. Each brush gets an oriented (yaw) box, a fill ratio (wedge detection) and a slope (ramp detection). Tool volumes are dropped. BO3 `clip` brushes are kept as collision only, which is how Mustafar's Battlefront meshes are actually walled. Script_brushmodels become **door slabs**.
2. **Purpose per box:**
   - `host_floor`: the host ground stands in for it.
   - `ceiling`, `overhead` (bottom 112 or more above the floor: door headers) and `trim` (chalk, posters, under 6 units): no collision.
   - `wall`, `block`, `platform`, `door`: collision, capped at floor + 256.
3. **Tiling:** each collision box is covered by invisible script_models. Each one clones one host `script_brushmodel`, in one of 6 axis permutations (angles from {0, 90}³), optionally `setscale`d, and is placed so its **bounds midpoint** lands on the planned centre. The GSC measures `getboundsmidpoint()` after cloning, so the brush's own pivot does not matter.
   - **strict:** tiles stay within 4-8 units of the BO3 surface.
   - **relaxed:** up to 20 units proud of a thin wall.
   - **neighbour:** a small post already inside the neighbouring walls' tiles.
   - **forced:** the smallest brush, centred; how far it sticks out is reported.

   An **independent check** then samples every box's interior against the tile boxes, built from the angles with the IW convention R = Rz(yaw)·Ry(pitch)·Rx(roll), and checks that no tile fills a doorway.
4. **Runtime (generated GSC):**
   - Census of the host's brushes into size classes.
   - Anchor (dvar, or the host's position) and layout yaw.
   - **Room streaming**: rooms within `geo_<key>_radius` of a player spawn 16 tiles per frame; rooms beyond radius+800 are deleted.
   - An entity cap check (`geo_<key>_cap`, default 820).
   - `disconnectpaths()` per tile, so zombies avoid the walls.
   - Bought doors (`geo_<key>_doors`) drop their slab tiles.
   - Debug trail in `kronos\geo_port_dbg\<key>.json`.
5. **Visuals stay with the existing tool** (`bo3_map_to_bo7.py`: floor tiles, look-alike props, play layer). Both use the same BO3 anchor point (the first player start), so the dvars line up.

Why not something else: Q1 rules out real meshes, and Q3 rules out new navmesh. Props alone (today's approach) have no collision. Brush clones are the only collision a mod can create, and a host navmesh plus carving is the only way to get zombie pathing.

---

## 3. Proof results (no game needed)

All runs: `py -3.12 -I tools\bo3_room_to_bo7_geo.py ...` (Python 3.12 has Pillow; Python 3.15 skips the PNG).

- `selftest`: **OK**.
  - The angle convention checks out: yaw 90 makes +y forward, pitch 90 looks down, and the 6 axis permutations come out of {0, 90}³.
  - Tiler: walls 1024/300/777 long (777 at yaw 33.7°), blocks, a platform and a door. **Coverage 100%, protrusion 0** beyond the allowances.
  - Survey analyzer on a synthetic grid: it finds the planted 1152 x 896 flat patch and fits a footprint into it at 100%.
- **Spawn Bay** (`geo --map blackwing --rooms spawn_bay`):
  - 63 BO3 brushes: 13 walls, 21 blocks, 1 platform, 3 door slabs, 5 host floors, 3 ceilings, 3 trims and 8 overhead pieces. That makes 38 collision boxes.
  - Assumed catalog: **211 tiles**, coverage **100%**, at most 20 units proud. 25 relaxed, 7 forced, 8 covered by neighbours.
  - Ideal catalog (one door-slab-sized brush 128x16x160 on top): **109 tiles**.
  - No doorway blocked.
  - Files: `data\geo_port\blackwing_spawn_bay_{assumed,ideal}_{geo.json,fit.png}`.
- **GSC:**
  - `scripts\geo_port\zm_geo_blackwing_spawn_bay_{assumed,ideal}.gsc`, `zm_geo_blackwing_core16_{assumed,ideal}.gsc` and `zm_geo_port_probe.gsc` all compile with `acts gscc -g bo7_19 -p pc` (output in the scratch dir only). `acts gscd -a` shows **GetZero = 0** in every file. One literal `> 0` in the probe was caught and fixed this way.
  - Every builtin the generated GSC uses already appears in a working BO7 mod (Forge / Phantom): `clonebrushmodeltoscriptmodel`, `getboundshalfsize` / `getboundsmidpoint`, `setscale`, `solid`, `disconnectpaths` / `connectpaths`, `getclosestpointonnavmesh`, `trace::ray_trace`, `cos` / `sin`, `distance2d`, `getentarray()`, `nengine_store_*`.
  - The whole-map Blackwing loader (9080 rows, chunked 150 rows per function) also compiles (625 KB, GetZero 0). It was a scratch test and was not kept.
  - None of the files use `physicstrace`, `vectortoangles` or `getdvarstring`.
- **Whole maps** (PNGs in `data\geo_port\*_all_*_fit.png`; counts in `data\geo_port\summary.json`; the large Blackwing and Mustafar plan JSONs were deleted for size and rebuild in about 15 s): every box is covered with 100% coverage, and no doorway is blocked. Tile counts are in the Q5 table.
  - The **entity budget is the constraint**. A median Blackwing room needs 63 tiles with the assumed catalog, 24 with the ideal one and 19 with ideal + scale. The biggest rooms need 355-439 (landing pad, hangar) with the assumed catalog and 225-276 with the ideal one.
  - The real catalog, and whether scaling works, decide whether 2-4 rooms around the players fit inside the roughly 370 free entities. Rooms above that need the phase-2 merging, or they get only their perimeter walls and doors.
  - Interior props are 25-45% of the tiles. They are the BO3 clip brushes around props: the `b` (block) count in the summary.
- **Probe-catalog path tested** with a synthetic probe JSON (rotated brushes are skipped and classes come out as `128x12x144`). The real JSON has the same format: `b<N> = "targetname|origin|angles|full size|midpoint"`.

**Not proven yet (needs one owner session per host map, about 10 minutes):**
- Real brush sizes.
- Clone collision blocking (T1), setscale scaling the collision (T2), rotated clones (T3), navmesh carving (T4).
- Which props block.
- The navmesh grids.

The probe prints all of it to `kronos\geo_port_probe\<map>.json`. (Phase 1b, section 3b: the probe is now an installed, automatic test mod, and two plan bugs were fixed; the Q5 / section 3 tile counts above are phase-1 figures.)

## 3b. Phase 1b (11-29): probe mod ready, two plan bugs fixed, Harvest plan + streaming loader, tile reduction

### Probe test mod (installed, OFF by default)

`C:\BO7 Kronos\cod25\kronos\mods\blackwing_geo_probe\` (generated: `probe --bo7map zm_sat_ruby,zm_sat_firefly,zm_sat_hornet --mod-dir <that folder>`):

- `mod.json`, `scripts\zm_geo_port_probe_{ruby,firefly,hornet}.gsc`, `lua\blackwing_geoprobe_post.lua`. No `scripts\compiled`.
- Each script returns at once unless the map is its own (`mapname` or `level.script`), and does nothing unless dvar `geo_probe` is set. Each variant has its own prefix (`gpb_ruby_` ...), so the three never share a level field.
- **`geo_probe auto`** (or `1`) = the automatic tour, no input:
  1. waits until the host has been alive and `"playing"` for 6 s, and until the Blackwing self-test has finished if that is switched on (`bw_selftest 1` or its file switch; it sets `level.bwst_secs` at DONE; max 10 min);
  2. god mode the Phantom way (`takedamage` off when the game's damage flag is on, health kept full) + `ignoreme`;
  3. spot 1 (spawn): census, clone tests T1-T4 **plus T1p** (the host is pushed into a clone with `setvelocity` for 1.5 s: `clone_blocks_player`), the 60 Forge props (18 traces each, and again after `hide()`: `m<N>` = model|size|hits|hidden hits|mid offset), navmesh grid;
  4. finds open spots: navmesh points on 6 rings x 12 directions (1000-6000 units), 8 chest-height traces each, nothing overhead; picks the most open one at least 2000 (else 1200) units from the spots before;
  5. **teleports** the host to spot 2 and spot 3 (`setorigin` / `setplayerangles`), runs T1 + T4 + a navmesh grid there (keys `s2_` / `s3_`);
  6. puts the host back, god mode off, writes `result` = `PASS spots=.. clone_blocks=.. player_blocked=.. scale2=.. roll90=.. carve=.. models=.. nav_cells=.. seconds=..`.
  Once per map per game session (`geo_probe_done_<map>` = 1); `geo_probe force` runs it again. Manual commands (`census`, `clone`, `models`, `nav`, `all`) still work.
- Status dvars for scripts / the self-test: `geo_probe_state` (waiting... / running / done), `geo_probe_result`, `geo_probe_done_<map>`, progress in `geo_probe_dbg`.
- Settings row: `BLACKWING_GEOPROBE.rows` = one row "MAP PORT PROBE" (`geo_probe`: OFF `0` / ON `auto`). The NATIVE PAGES agent had already added `sharedRows(secs, "BLACKWING_GEOPROBE", "bw_geoprobe", "BLACKWING STATION: GEO PROBE", ...)`, so `blackwing_native_pages_post.lua` was **not** edited by us.
- Checks: `acts gscc -g bo7_19` OK on all three, gscd **GetZero = 0**; the new builtin audit (every bare call must appear in Forge / Phantom) finds none unknown; Lua 5.1 compile + mock run OK (one global, `BLACKWING_GEOPROBE`).

**Owner steps (3 lines):**
1. BO7 Settings > BLACKWING STATION: GEO PROBE > Map Port Probe = ON.
2. Start a solo Zombies match on Astra Malorum, then Ashes of the Damned, then Kowakujo.
3. In each, after you spawn don't touch anything until "GEO PROBE DONE" shows (about 2 minutes; up to ~8 if the Blackwing self-test is also on, it goes first). It moves you around by itself. Then quit, and turn it OFF afterwards.

**No-click switch (11-29, like the self-test):** `py -3 tools\geoprobe_switch.py on | off | status`. `on` writes
`mods\blackwing_geo_probe\lua\blackwing_geoprobe_on_post.lua` (sets dvar `geo_probe` = `auto` at load and on every Kronos
re-require; only global `BLACKWING_GEOPROBE_ON`) and `kronos\geo_port_probe_cfg\settings.json` (`values.run = 1`; the
GSC reads it with `nengine_store_load` and treats an empty / `0` dvar as `auto`). `status` also shows each map's `result`.
**It is ON now (switched on 11-29).** With it on, step 1 above is not needed: start each map, wait, quit.

**First in-game run (coordinator, 11-29 10:53, Standard solo on Ashes):** the self-test ran (DONE pass=74 fail=3), the probe
did not: the trigger Lua logged `geo_probe = nil` (the Dvar API cannot create a new dvar at load; the self-test's own
trigger logged `bw_selftest = ?` the same way and only ran through its store file), no `kronos\geo_port_probe\` folder,
and the host probably died once the self-test's god mode ended, which ended the solo match. Fixes (probe mod v0.3):
- `blackwing_geoprobe_post.lua` keeps setting `geo_probe = auto` every 0.5 s from the menu on while the switch file is
  there (SetDvarString by hash, by name, then `Engine.ExecNow("set geo_probe \"auto\"")`), and mirrors the GSC's
  `geo_probe_state` / `geo_probe_marker` / `geo_probe_result` into poi_reg.log (`k1 mod: blackwing geoprobe: gsc ...`).
- The GSC uses plain-string dvar names (the pattern the self-test and QoL scripts use with their Lua) and logs one state
  line at load (`loaded on <map>, switch file 1, dvar geo_probe '...'`).
- God mode + ignoreme start the moment the probe is ARMED (dvar or store file) and last until its tour ends, including
  the wait for the self-test (now max 7 min) and the gap after it.
- Markers are saved to `kronos\geo_port_probe\<map>.json` at once: `armed` (with `armed_by`), `waiting_selftest`,
  `started`, `spot2`, `spot3`, `done` (key `marker` + `marker_<name>` = game time); dvar `geo_probe_marker` too.

Which rows to start (Select Match): mode **Standard** (`sat_zm_category_classic`), solo rows **72** = Astra Malorum
(zm_sat_ruby), **58** = Ashes of the Damned (zm_sat_firefly), **1000000004** = Kowakujo (zm_sat_hornet, a Kronos launcher
row). Not the "BLACKWING STATION" section rows: those switch the visible layers on (hundreds of extra entities in the
census and in the way of the clone tests). Survival / Cursed rows of the same maps also work, but Standard keeps the
map as BO7 built it.

Results: `C:\BO7 Kronos\cod25\kronos\geo_port_probe\zm_sat_{ruby,firefly,hornet}.json`. Then:
`survey <json> --map harvest` (merges all spots into one grid; numpy fit, ~1 s) and `geo --catalog <json> [--props] [--scale-ok]`.

### Bugs found and fixed in the plans (no game needed)

- **Anchor mismatch.** Phase 1 took the BO3 anchor from the first *selected* room (Harvest: the barn centre, 4032 units off; Spawn Bay: the start *including z = 28*, so walls sat 28 units low). The visible prop layer uses another point. Now `bo3_anchor()` reads the visible layer's own header (`offset from the BO3 start point (x,y,z)` in `blackwing_rooms\scripts\zm_blackwing_<map>.gsc`, read only): Harvest (-320,-256,0), Blackwing (1728,-256,0), Mustafar (-960,-3520,128). `--anchor-bo3` overrides. `survey` uses the same point.
- **Walls missing between rooms.** Phase 1 clipped every brush to every room and let only the "owner" tile its own piece, so a wall that runs on into a connector (`way_*`) had no tiles there. A new **whole-plan check** (every BO3 collision box of every room sampled against all tiles of all rooms) found 22% of Blackwing's and ~3% of Harvest's collision samples uncovered. Now every brush is tiled once and whole (clipped only to the joint area of the selected rooms) in the room that holds its centre at that height. Result: Harvest, Blackwing core 16 / all, Mustafar assumed = **100% coverage**; Mustafar ideal 99.9-99.97% (1-3 boxes on its levels, phase 2).

### Tile reduction (new defaults: picket 16, sink 8, capped-wall merge)

- `--sink 8` (was 16): collision starts 8 below the floor, not 16. With 64-tall tile rows this saves a whole row.
- `--picket 16`: wall / door tiles may leave slots up to 16 units between them along the wall (a player or zombie capsule is about 30 wide). The coverage checks count those slots as closed.
- Second merge after the height cap (`merge_collision`): walls whose tops differ but are equal after the cap, and walls split by a slot under 24, become one box. On these maps it saves almost nothing (BO3 walls are already single brushes); kept, `--no-merge2` turns it off.
- `--props`: Forge props that the probe proves block on all 18 traces **and still block when hidden** become tile classes `m:<model>` (the loader does `setmodel` + `hide()`; never scaled).
- `--scale-ok` (only if the probe's T2 `scale2_blocks_outside_1x` = 1) and `--cap 160` (if 160 is enough to stop mantling: an owner test) remain the big levers.

| Harvest Feast (19 rooms) | tiles | largest room |
|---|---|---|
| phase 1 settings (sink 16, solid walls), ownership fixed | 3011 | 467 |
| + sink 8 | 2518 | 385 |
| + capped-wall merge | 2517 | 385 |
| **+ picket 16 (new default, assumed catalog)** | **2381** | **365** |
| + cap 160 | 1852 | 293 |
| ideal catalog (one 128x16x160 brush) | 1056 | 181 |
| ideal + scale | 532 | 97 |
| ideal + scale + cap 160 | 519 | 98 |
| synthetic probe catalog (made-up sizes, test only) | 636 | 118 |
| synthetic probe + props + scale (test only) | 456 | 87 |

| whole map, new defaults | assumed | ideal | ideal + scale | ideal + cap 160 |
|---|---|---|---|---|
| Harvest Feast | 2381 (max room 365) | 1056 (181) | 532 (97) | 744 (133) |
| Blackwing Station | 19014 (371) | 8984 (244) | 5382 (108) | 6538 (188) |
| Mustafar | 7770 (1107) | 4896 (583) | 4149 (481) | 3515 (399) |

Blackwing's phase-1 "17500 assumed" was low because ~22% of its collision was missing (bug above); 19014 is the true figure with the new defaults (22085 with phase-1 settings). Per room, the budget of about 370 free entities fits one Harvest room with the assumed catalog, two with ideal, three or four with ideal + scale.

### Harvest Feast full plan + streaming loader (scratch only, not installed)

- Plan: `data\geo_port\harvest_all_firefly_geo.json` + `_fit.png` (assumed catalog, 2381 tiles, 367 collision boxes, whole-plan coverage 100%, no doorway blocked) and `harvest_all_firefly_ideal_scale_geo.json` (532).
- GSC: `C:\Users\Matth\AppData\Local\Temp\claude\9519414f725d5b3e\aa99cf6d-e697-4267-ba32-6720000f2c8f\scratchpad\geo_harvest\zm_geo_harvest_all_firefly.gsc` (and `_ideal_scale`). `acts gscc` OK, GetZero 0, builtin audit clean. The real one is regenerated from the probe JSON: `geo --map harvest --rooms all --catalog <zm_sat_firefly.json> --name harvest_all_firefly [--scale-ok]`.
- The loader (every generated loader now):
  - only runs on its host map (`geo_<key>_anymap 1` overrides);
  - streams by room: one room per second, **nearest first**, by distance to the room's floor rectangle in the layout frame (`geo_<key>_radius`, default 1500; out beyond radius + 800), 16 tiles a frame;
  - at the entity cap (`geo_<key>_cap`, default 820) a room is marked cut short and retried when entities free up, and the farthest live room is evicted when it is more than 600 farther than the one waiting;
  - door slabs carry `d:<BO3 door targetname>`; a door opens through `geo_<key>_doors` **or automatically from the visible layer's play mode** (below);
  - logs live tile count and map entities per room to `kronos\geo_port_dbg\<key>.json`.

### How it ties into the existing layers (blackwing_rooms NOT edited)

`blackwing_rooms\scripts\zm_blackwing_harvest_feast.gsc` (generated by `bo3_map_to_bo7.py`) has the floor plan (`bw_harvest_feast`), look-alike props (`_props`), markers (`_marks`) and the gameplay layer (`_play`: 9 buyable doors, machines, zombie spots). The geo loader only **reads two of its level fields**, never calls it:

- **Anchor:** order is `geo_<key>_anchor` dvar, then `level.bw_harvest_feast_base` once `level.bw_harvest_feast_anchored == 1`, then the host position. If one of the visible layer's dvars is on, the loader waits up to 60 s for that layer to anchor first, so props and collision share the exact point (BO3 (-320,-256,0)). The visible layer has no yaw: keep `geo_<key>_yaw 0` with it, or give `bo3_map_to_bo7.py` a yaw option first (its owner's call).
- **Doors:** the play layer's door models sit in `level.bw_harvest_feast_ents` (`bw_harvest_feast_kind == "door"`, zones in `_za` / `_zb`) and are deleted when bought. The loader snapshots them and, when one disappears, opens the BO3 door with the same zone pair. All 9 pairs match (door_longhouse = start/longhouse, door_docks, door_fields, door_chapel, door_kitchen, door_palisade, door_smokehouse, door_mill, door_barn). Play mode off (list emptied) closes them again. The play layer's gate model has `solid()` but BO7 props don't block players, so our slab tiles are the real door until it is bought.
- **Entity budget:** the visible layers use 153 (floor plan) + 143 (props) + 54 (marks) + about 53 (play) entities; the base map about 450 on ruby (the probe's `entities` key gives firefly's). With the geo loader on, use props + play without the floor-plan edge posts (our walls replace them), or the cap leaves rooms cut short. That is a `bo3_map_to_bo7.py` option for its owner (not done here).
- **Gameplay:** zombies still walk the host navmesh; `disconnectpaths()` on every tile makes them path around our walls (probe T4 confirms whether it works). Teleport spots / zombie spots stay with the play layer.

### Self-test hook

For `zm_blackwing_selftest.gsc`: set dvar `geo_probe auto`, wait for `geo_probe_state` = `done` (about 1-2 min), read `geo_probe_result` (`PASS ...` / `FAIL ...`) and the file `kronos\geo_port_probe\<mapname>.json` (keys `result`, `done`, `spots`). It moves the host, so it waits by itself while the self-test is switched on and `level.bwst_secs` is not set yet (the self-test can also set `geo_probe auto` at its end). It only runs on ruby, firefly and hornet.

### Still open

- The probe needs one owner run (3 maps x 2 min). Untested in game: teleport + `setvelocity` on the host, `hide()` keeping prop collision, ring search on each map's navmesh.
- Real brush catalog (sizes), T1-T4 / T1p answers, whether `--scale-ok` and `--props` are allowed.
- Survey with the real grids: host, anchor and yaw for Harvest on firefly (the visible layer has no yaw).
- `--cap 160` needs an in-game mantle test.
- Mustafar ideal: 1-3 boxes below 95% on its levels (phase 2 flattening).
- Visible-layer budget option (skip floor-plan posts when geo is on) and a yaw option: `bo3_map_to_bo7.py` / blackwing_rooms owner.

## 3c. Harvest Feast test pack (11-29): one mod, one regenerate command

`tools\harvest_pack.py` builds `C:\BO7 Kronos\cod25\kronos\mods\blackwing_harvest_test\` (mod.json, `scripts\zm_blackwing_harvest_test.gsc`, `lua\blackwing_harvesttest_post.lua`). It is installed and **switched OFF**.

- **Collision GSC** = the `gen_loader_gsc` streaming loader (key `harvest_test`, so its dvars are `geo_harvest_test_*`) plus a pack gate:
  - On = dvar `harvest_test 1`, or `kronos\harvest_test_cfg\settings.json` values.run = 1 (re-read every 10 s), or `geo_harvest_test 1`. `harvest_test off` forces it off.
  - God mode is not touched.
- **Visible layers.** When armed, the pack sets the blackwing_rooms layer's own dvars (`bw_harvest_feast_play`, and `_props` when the budget allows). When disarmed, it turns off only the ones it set.
  - The pack reads that layer only through `level.bw_harvest_feast_base` / `_anchored` / `_ents`. It never calls into it.
- **Milestones.**
  - Dvar `harvest_test_marker` ("name: text") and dvar `harvest_test_state` (a live summary line).
  - The file `kronos\harvest_test\zm_sat_firefly.json`, with the markers armed / anchored / rooms / capped / doors, `entities_max`, and a history in m<N>.
  - The Lua mirrors the marker to poi_reg.log (`k1 mod: blackwing harvesttest: gsc ...`).
  - Show debug (`harvest_test_debug 1`, or `on --debug`) prints every milestone and loader gate on screen.
- **Settings rows** are in `BLACKWING_HARVESTTEST.rows`: Harvest Feast Port Test (OFF `off` / ON `1`) and Harvest Test Debug.
  - They appear once `blackwing_native_pages_post.lua` has `sharedRows(secs, "BLACKWING_HARVESTTEST", "bw_harvesttest", "BLACKWING STATION: HARVEST FEAST TEST", "harvest test file")`. That line is the NATIVE PAGES owner's.
- **Sources.** The plan is re-tiled from the .map plus the exact `.d3dbsp` (FORMATS agent's `tools\re\bo3_world_reader.py`).
  - 311 of its 314 world clip brushes and all 185 solids were already in the .map. The 3 BSP-only clips are added.
  - Result: 2382 tiles, whole-plan coverage 100%.
- **Tile order** inside each room is door slabs, then walls, then platforms, then prop clip blocks. A room cut short at the entity cap loses its prop blocks first.
- **Navmesh check (offline).** It uses the BO3 `.hkt` navmesh (`tools\re\hkt_tagfile_reader.py`), with 75,287 cells of 16 units and all doors open.
  - Reachable from the start: 70,732 with the BO3 collision, 64,835 with our tiles.
  - All 6,017 lost cells sit under tiles that stick out past the BO3 wall face. 0 free cells are cut off, every room is reachable, and all 50 zombie spawns are reachable.
- **Entity budget (provisional).** Cap 820 minus the base map (about 449, Astra Malorum's figure until the probe gives Ashes') minus the play layer (53) leaves 318 for tiles.
  - The square, where you start, needs 316 door and wall tiles (365 in total), so it fits except for its prop blocks.
  - With the look-alike props on too (143), only 175 are free. So `--layers auto` picks play only. The real catalog decides this again on the regenerate.

Commands: `py -3.12 -I tools\harvest_pack.py build [--catalog <probe json>] [--props] [--scale-ok]`, `py -3 tools\harvest_pack.py on [--debug] [--layers "props play"] | off | status`. Owner checklist: `docs\harvest_pack_checklist.md` (rewritten by every build, with the numbers of that build).

---

## 3d. Geo probe in game (11-29)

Run 1 (10:53, firefly, with the self-test) is in section 3b ("First in-game run").

### Run 2 (14:10): the probe never started -> v0.4

- Cause: the probe checked the map FIRST, at autoexec time, when `level.script` is not set yet and `mapname` is empty in
  this build, so all three variants returned at once (no state dvar, no marker, no relay line). The scripts were fine
  otherwise (`link ... -> 0`). The Lua timer did run (its "could not set geo_probe" lines), but Lua cannot create a new
  dvar, and nothing had created `geo_probe`.
- v0.4 startup = the working `zm_blackwing_testmode.gsc` pattern: `waitframe()` until `level.gamemodebundle`, `wait 1.5`,
  `utility::iszm()`, then `level.script` (retried 30 s). Each variant sets `geo_probe_gsc_<ruby|firefly|hornet>`
  ("running on ..." / "idle: level.script '...'") which the Lua relays to poi_reg.log; the running one creates
  `geo_probe` = "0" so the Lua can then set it; store file read with the `if (nengine_store_load(...))` pattern.
  Single-argument `getdvar("...")` everywhere, like the working scripts. Separate mod folders start their scripts the
  same way as blackwing_menu (`custom scripts from ...\blackwing_geo_probe\scripts`, `link -> 0`), so it stays its own mod.

### Run 3 (14:24, zm_sat_firefly): v0.4 ran, but its geometry tests were INVALID -> v0.5

Result line: `PASS spots=3 clone_blocks=0 player_blocked=1 scale2=0 roll90=0 carve=0 models=0/60(hidden_ok 0) nav_cells=2292 seconds=33`
(file `kronos\geo_port_probe\zm_sat_firefly.json`, copy in `D:\zm_bo7_backups\1129_1428_geoprobe_v05\zm_sat_firefly_probe_v04.json`).

What is real and what is not:
- **Census: valid.** 114 script_brushmodels, 529 map entities at spawn. 95 have zero angles and a bounds middle of `0 0 0`.
- **`getboundsmidpoint()` is origin-RELATIVE in this build**, not a world point. Every brush reports its middle as
  `0 0 0` (or a small offset such as `0 0 39`), and `clone_mid_error = -24691 -379 -462` is exactly minus the test
  spot. Phase 1 (and Forge's `zs_clip_make`) read it as a world point, so every clone was moved to about twice its
  target, ~25000 units away. Therefore:
  - `clone_blocks=0`, `scale2=0`, `roll90=0`, `carve=0`: **not measured** (the traces and the navmesh query looked at
    empty air). Scaling, rotation and carving are still unknown, not "don't work".
  - `player_blocked=1`: **false positive.** The host moved 389 units, the full 1.5 s x 260 push; v0.4 counted
    "blocked" when he had not crossed the brush centre, and with the 1049 x 767 test slab (v0.4 took the biggest
    brush) he never could.
  - `models 0/60`: **not measured.** `getboundshalfsize()` gave `0 0 0` for every prop, so the traces went through the
    wrong place.
- **Navmesh grids: valid.** 3 spots, 934 distinct cells (2292 counted with overlaps), but all inside the spawn
  courtyard and its roads (~11 000 x 11 000 window, 12% covered). `survey --map harvest`: largest flat rectangle only
  768 x 896, best Harvest fit 23% on flat navmesh (anchor 23495 639 318, yaw 270): **this area cannot host Harvest.**
  The census names point to the open areas (farm_garage_db at 14646 -3185, sunken_to_farm, lakefront, 115_to_launchpad).

Map names: the census of this run (farm, lakefront, Exit 115 / launchpad, sunken) and the Blackwater Lake mod
("lake, cabin and cliffs of Ashes of the Damned", built on zm_sat_firefly) both say **zm_sat_firefly = Ashes of the
Damned**; zm_sat_ruby's census (sandbox_dbg: museum building, cryochamber, Mars power machine, antenna pillars, death
altar) is Astra Malorum. If a menu row labelled "Astra Malorum" loaded zm_sat_firefly, that row's label or row id is
wrong (check `blackwing_native_modes_post.lua` SRC 72 / 58 and the launcher rows); the names in this doc stay.

v0.5 (generator + probe mod regenerated, compile OK, GetZero 0):
- Placement: `gpp_align()` / the loader use the bounds middle as origin-relative (and still accept a world point:
  a value nearer the entity origin than world zero is treated as world). **This also fixes every generated loader
  and the Harvest test pack** (`blackwing_harvest_test`), which would have put all tiles ~2x off.
- Test brush: zero angles, middle 0, 32-320 wide, 64-200 tall (not the biggest slab).
- T1p: a control push first (no clone ahead), then the clone stands with its near face 64 ahead; blocked = moved less
  than 64 + half depth while the control push got >= 150.
- New class test: every usable brush class (max 48) is cloned at the spot and traced along x and y (`k<N>` rows,
  `classes=` in the result). `geo --catalog` keeps only classes that block; helper brushes (mantle / mount / conceal /
  heli_height / shadow / trigger) are never tiles; brushes whose middle is not at their origin are skipped.
- Spots: up to `geo_probe_spots` (default 5), 3000 apart, candidates on rings up to 12 000 units plus every census
  brush origin, so the tour reaches the farm / lake / launchpad.
- Props with zero bounds are traced with a default 64 x 64 x 96 box over their origin.

Harvest test pack rebuilt on this census (`harvest_pack.py build --catalog ...zm_sat_firefly.json`, no `--scale-ok`):
**1482 tiles** (was 2381 with the assumed sizes; mostly class 19x89x146, a prefab clip), 100% whole-plan coverage, no
doorway blocked. Budget: cap 820 - base 529 - play layer 53 = **238 free tiles**; the largest room (square) needs 234;
the start radius wants 930 -> one room at a time. The classes are NOT trace-tested yet (v0.4 had no class test), so
the next run decides which of them really block.

Zombies and the walls (carve unknown until v0.5 runs): Phantom's own comment says `solid()` makes zombies walk around
an entity, so the tiles may already be dynamic obstacles. If v0.5 shows carve = 0 and zombies walk into walls, the
cheapest fix, in order:
1. Keep zombie spawns and goals in the play layer's open zones only (it already moves new zombies to BO3 spawn spots).
2. Add a per-room stuck watcher to the loader: every 0.5 s, a zombie inside a live tile's box (point-in-OBB against
   the room's rows), or one that has not moved for 3 s within 48 of a tile, is `forceteleport`ed to the nearest open
   zombie spot of its zone. That's one loop over the live room's rows; no new builtins (`forceteleport` is used by
   Phantom and the play layer).
3. Put the anchor where BO3 walls follow host navmesh edges (survey can score this once the grids cover the farm),
   so the host's own walls do most of the blocking.

Next owner step: probe again on Ashes with v0.5 (switch on, NEW game session or `geo_probe force`), then
`harvest_pack.py build --catalog <json>` keeps only blocking classes, and `survey` picks a farm-side anchor.

### Run 4 (14:41, zm_sat_firefly, v0.5): placement fixed; player blocking still UNKNOWN -> v0.6

Result: `PASS spots=5 clone_blocks=0 player_blocked=0 scale2=0 roll90=0 carve=27 classes=4/48 models=6/60(hidden_ok 0)
nav_cells=3935 seconds=60` (copy: `D:\zm_bo7_backups\1129_1441_geoprobe_v06\zm_sat_firefly_probe_v05.json`).

- Placement is right now: `clone_mid_error = 0 0 0` at all 5 spots.
- **Only 4 of 48 brush classes stop a trace:**

  | class | size | use as a wall tile |
  |---|---|---|
  | `wwq_storage_clip` | 56 x 45 x 100 | the only usable one: small, so many tiles |
  | `ant_clip_1` / `ant_clip_2` | 444 x 504 x 315 / 380 x 528 x 315 | big blocks only, too thick for walls |
  | `hermes_script_brushmodel` | 659 x 615 x 432 | a vehicle hull: no |

  All other classes (task_col, perk_machine_choice_clip, the `*_db` door blockers, prefab clips) stop no trace. That
  does not prove they let players through: a player clip can be invisible to this trace. Only zero-angle, middle-0
  classes were tested; rotation (roll / pitch) and setscale are still untested, because v0.5's T2/T3 used its census
  pick (153 x 122 x 154), which stops nothing.
- **Player blocking: still UNKNOWN.** The only push test used that non-blocking 153 x 122 x 154 brush: control 384,
  into the clone 325 = he walked through it. No push test has used a class that is even trace-solid yet.
- **carve=27 is not a carve signal.** It is the same 27 units at all 5 spots, with a brush that blocks nothing and is
  61-76 units deep. A real carve moves the nearest navmesh point at least to the brush face (+ agent radius). Unknown.
- **Props:** 6 of 60 stop some traces (2-9 of 18): `barrier_chain_link_fence_96_01_b` (9), `door_wood_panels_two_01_left_mp` /
  `_right_mp` (6 each), `barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01` (5), `container_barrel_plastic_01_closed` (2),
  `ee_military_shooting_range_plate_circle_wzm_sh` (2). **All lose it when hidden** (hidden_ok 0), so none can be an
  invisible tile. As VISIBLE walls (look + collision in one entity) the fence, the wood slats and the wood doors fit
  Harvest (BO7 props, no Star Wars), but only if they block the player: untested. The loader has no "visible solid
  prop" class yet (its `m:` class hides the model).

Harvest pack rebuilt with only the trace-blocking classes (`harvest_pack.py build --catalog ...`, no `--scale-ok`):
**2879 tiles, all `wwq_storage_clip` 56 x 45 x 100**, 100% coverage, no doorway blocked. Budget: cap 820 - base 528 -
play 53 = **239 free**; start room (square) needs 429, palisade 436, the start radius wants 1775. **Harvest does NOT
fit**, not even its start room, with this class. (Run 3's 1482-tile pack used classes that stop no trace.)

v0.6 (probe mod regenerated, compile OK, GetZero 0): the class test runs FIRST and the test brush is the smallest
class that stops a trace (wwq_storage_clip on Ashes), so T1-T4 mean something. New **push tests**: the host is pushed
(after a fresh control push) into every trace-blocking class, up to 8 clip / col / `_db` brushes that stop no trace,
and every prop that stopped a trace at 2 yaws; `p<N>` = kind|name|size|trace hits|moved|blocked|carve|half depth,
`push=brushes a/b props c/d` in the result. For each pushed brush it also runs disconnectpaths and records how far the
nearest navmesh point moved, against its half depth (the real carve test).

**Do walls block players: UNKNOWN.** Next: one v0.6 run on Ashes (switch on, NEW game session or `set geo_probe
force`, ~90 s). Then:
- if a small class or a visible prop blocks the player, build the pack from it (visible solid props need a new
  loader class `v:<model>`: setmodel without hide);
- if only big classes block, Harvest needs perimeter-only walls or cap 160 to fit 239 entities;
- if nothing blocks the player, brush-clone collision is dead on BO7 and the port becomes visuals + teleport / unstick
  rules only.

### Run 5 (14:52, zm_sat_firefly, v0.6): SOME brush clones DO block the player -> pack rebuilt, v0.7

Result: `PASS spots=5 clone_blocks=1 player_blocked=untested(control_moved_0) scale2=0 roll90=0 carve=0 classes=4/48
models=6/60(hidden_ok 0) push=brushes 5/12 props 0/12 nav_cells=3935 seconds=128`
(copy: `D:\zm_bo7_backups\1129_1451_geoprobe_r5\zm_sat_firefly_probe_v06.json`).

Push tests (control push 381 = valid; face 64 ahead, a stopped player ends at ~50):

| class (zero angles) | size | stops traces | player moved | player | carve (nearest navmesh moved / half depth) |
|---|---|---|---|---|---|
| task_col | 70 x 151 x 173 | no | 51 | **BLOCKED** | 45 / 36 |
| task_col | 69 x 123 x 204 | no | 51 | **BLOCKED** | 48 / 35 |
| task_col | 69 x 86 x 197 | no | 53 | **BLOCKED** | 42 / 35 |
| perk_machine_choice_clip | 70 x 116 x 147 | no | 52 | **BLOCKED** | 47 / 36 |
| task_col | 83 x 108 x 122 | no | 100 | partly (36 units in; not used) | 41 / 42 |
| task_col | 128 x 80 x 133 | no | 269 | through | 42 / 64 |
| hermes_script_brushmodel | 659 x 615 x 432 | yes | 112 | through-ish | 62 / 336 |
| wwq_storage_clip | 56 x 45 x 100 | yes | 353 | through | 0 / 28 |
| ant_clip_1 / _2 | 444 x 504 / 380 x 528 x 315 | yes | 357 / 362 | through | 167 / 227, 197 / 196 |
| farm_garage_db, 115_to_launchpad_ts_db | big | no | 382 / 354 | through | 0 |

- **Traces and player collision are independent in BO7.** The classes that stop traces let the player through, and
  the four that stop the player are invisible to traces (player clip). Only push tests count from now on.
- **Carve works for the player-solid classes:** after disconnectpaths the nearest navmesh point moved 42-48 units from
  the brush middle, past the face (half depth 35-36). So these clones cut zombie paths. `carve=0` in the summary was
  wwq_storage_clip, which has no player collision. Zombie walk-through is not expected for walls built from them.
- `clone_blocks=1` = wwq_storage_clip stops a trace (bullets / traces), at all 5 spots; it says nothing about players.
- `scale2=0` with a trace-solid brush: setscale does NOT grow the collision. No `--scale-ok`.
- `roll90=0`: with this brush (22 deep, 50 high) a turned box would NOT reach the traced band either, so the test was
  inconclusive. Rolled / pitched tiles stay unproven; the tiler now uses yaw 0 / 90 only for player-tested catalogs.
- The T1p control push moved 0 (the later push into the clone moved 325 from the same place): a one-off, likely the
  host still settling after the 48 class-test clones; the push tests' own control (381) is valid.
- **Props: 0 of 12** (6 props x 2 yaws) stopped the player (moved 353-364). Visible solid props are dead for collision;
  they stay visuals only.

**Harvest pack rebuilt with the 4 player-blocking classes only** (moved < 75): `harvest_pack.py build --catalog
...zm_sat_firefly.json --radius 600` (catalog parser now prefers the push rows; yaw-only tiles; wall overhang 32
because these classes are ~70 thick). **1039 tiles** (70x151x173: 646, 69x86x197: 263, 70x116x147: 74, 69x123x204: 56),
100% whole-plan coverage, no doorway blocked; 258 small boxes (prop clips) use "forced" tiles that stick out. Budget:
cap 820 - base 504 - play 53 = **263 free**; largest room square 172, palisade 159, fields 139. With radius 600 the
start loads the square only (172 = fits); walking into a neighbour adds ~70-160 and the loader cuts / evicts far rooms.
**Harvest fits room by room**, not all at once (644 tiles within the old 1500 radius). Smallest playable version if
it still runs short: (1) radius 600 (done), (2) `--cap 160` (about -25%), (3) skip the forced prop-clip boxes inside
rooms (perimeter walls + doors only, roughly -30%).

Still unproven: **yaw 90.** 480 of the 1039 tiles are turned 90 degrees (walls along x); the push tests used zero
angles only. v0.7 (built, compile OK, GetZero 0) pushes every player-blocking class again at yaw 90 (`q<N>` rows,
`push=... yaw90 a/b` in the result). If yaw 90 does not turn the collision, x-walls need classes that are long along x
(none of the four are) and that half of Harvest has no collision.

**Owner line: do our walls block players in BO7? PARTLY: yes for 4 BO7 brush types (proven at 0 degrees on Ashes;
they also cut zombie paths), not for props; turned walls still unproven - one 2-minute v0.7 run decides.**
(Run 6 answered it: turned clones do NOT block; the pack now uses unturned tiles only.)

### Run 6 (15:09, zm_sat_firefly, v0.7): a TURNED clone loses its player collision -> unturned tiles only, v0.8

Result: `push=brushes 5/12 yaw90 0/5` (copy: `D:\zm_bo7_backups\1129_1502_geoprobe_r6\zm_sat_firefly_probe_v07.json`).
Real, not a test fault: push control 381; the same 5 classes stopped the player again at 0 degrees (moved 51-52, the
83x108x122 one 98) and at 90 degrees he walked 257-327 into / through every one of them (q rows: task_col 70x151x173
291, 69x123x204 268, 69x86x197 258, perk_machine_choice_clip 70x116x147 257, task_col 83x108x122 327).
**Rotating a clone does not give it rotated player collision.** Tiles must keep their brush's native orientation.

The tiler now has `NO_TURN` (set automatically when a probe JSON's q rows show 0 turned blocks): every tile keeps its
brush's native orientation, and the relaxed wall overhang is 40 (a 69 x 86 tile across a 16-thick x-wall sticks out
35 per side). Harvest pack rebuilt (`harvest_pack.py build --catalog ...zm_sat_firefly.json --radius 600`):

- **1437 tiles**, all unturned: 69x86x197 x1102 (it does the x-walls, 69 units of wall per tile), 70x151x173 x266
  (y-walls), 70x116x147 x63, 69x123x204 x6. 100% whole-plan coverage, no doorway blocked; walls stand up to 40 into
  the rooms (14% of BO3's walkable cells under a tile; every room still reachable, all 50 zombie spawns free).
- Per room: palisade 255, square 218, fields 187, docks 152, barn 109, longhouse 105, kitchen 96, smokehouse 90,
  chapel 87, mill 86, corridors 4-8.
- Budget: cap 820 - base 503 - play 53 = **264 free** -> every room fits ALONE (palisade 255 is the tightest), never
  two big ones together. Radius 600: the start loads the square only (218).
- **Walk-test ready: yes, one room at a time.** Expect, when you walk into the next room: its walls near the door can
  be cut short (entity cap) until the room behind you is evicted (when it is 600 farther than the new one) or streams
  out (1400 away); the loader retries cut-short rooms every second.

Plan B (fewer tiles): natively x-long player-solid classes. Census candidates with x > y, zero angles, middle 0 (not
push-tested yet): `pf..._auto3443928760985752487` 495 x 55 x 153 (a thin prefab wall), `sunken_brothel_db` 499 x 52 x 240,
an unnamed 142 x 49 x 245, task_col 115 x 65 x 165 / 91 x 80 x 181 / 99 x 88 x 162 / 112 x 110 x 152,
`launchpad_underground_db` 153 x 123 x 154, `rh_col_coffin` 77 x 70 x 155 (task_col 128 x 80 x 133 already failed).
**v0.8** (built, compile OK, GetZero 0) pushes every zero-angle, middle-0 census brush that stops a trace, or is a
clip / col / `_db`, or is long along x (up to 20 of them), and re-pushes only one blocker at 90 degrees. If the
495 x 55 or 499 x 52 brushes stop the player, x-walls drop from ~1100 tiles to ~200 and two rooms fit at once; the
pack picks them up automatically (`harvest_pack.py build --catalog <new json>`).

## 3e. Map Maker fixes (11-29 ~15:40): small clips, player starts, auto anchor

Found by the new Map Maker (`tools\map_maker.pyw` / `map_maker_core.py`) live checks; backup of the old tools, plan and mod:
`D:\zm_bo7_backups\1129_1531_mapmaker_fix\`.

- **Small prop clips no longer become full-height blocks.** `run_geo` takes two opt-in fields (`getattr`, other callers
  unchanged): `min_clip` (a `block` under this in BOTH x and y gets no collision) and `step_over` (collision whose top is
  at most this above the floor is walked over). `harvest_pack.py build` defaults: `--min-clip 48 --step-over 20`
  (0 = old behaviour). The start spots ps1 (-320,-256) and ps11 (320,-256) were inside tiles made from a 31x31x30 clip
  and a 17-tall kerb clip. Harvest: **1437 -> 1245 tiles**, 368 -> 154 collision boxes still 100% covered, largest room
  palisade 255 -> 215, square 218 -> 170 (start radius: 170 of 264 free).
- **harvest_pack's nav check covers player starts** (`player_starts_in_tile`, `player_starts_unreachable`, printed and in
  the checklist): 36 starts, 0 inside a tile, 0 cut off. Zombie spawns 50, 0 cut off; every room reachable.
- **Auto anchor** (`map_maker_core.py auto-anchor <project> [--write]`, or Map settings > Auto anchor): every probe
  navmesh cell is tried as the landing spot of the BO3 start, at yaw 0/90/180/270; start room on navmesh first (5%
  buckets), then most room floor on navmesh within 40 units of the anchor height. Ashes (probe cells from 5 spots only):
  | anchor | room floor on navmesh | start room |
  |---|---|---|
  | before: host spawn 24914 384 413 | 8.3% | 31% |
  | **yaw 0: 13519 -5359 554 (chosen)** | **36.0%** | **89%** |
  | yaw 90 / 180 / 270 | 32.9 / 33.4 / 30.4% | 90 / 90 / 85% |
  Only yaw 0 is used (the loader's yaw dvar turns tiles, which loses player collision; the visible layer has no yaw).
  Written to `data\geo_port\harvest_pack_firefly_anchor.json`; `harvest_pack.py build` bakes it in: when the pack arms
  it sets `bw_harvest_feast_anchor` (only if empty), so the visible layer anchors there, its play mode teleports the
  players to the start, and the collision loader follows that layer's anchor. `--anchor "x y z"` overrides,
  `--no-anchor` ignores the file. The fit is a lower bound: the probe only surveyed around its 5 spots, so more probe
  spots near the farm would likely raise it (unsurveyed floor counts as off).
- Rebuilt: compile OK, GetZero 0, builtins audit clean, Lua OK. Switch left OFF. In-game test still needed: does the
  visible layer accept the baked anchor and teleport the host there (it is 12 000 units from the spawn)?

## 3f. Map import from any game ("copy-paste a map into BO7"), 11-29

`tools\map_import.py` (Map Maker button **Import map...**): mesh file -> project -> pack, engine-agnostic.

- **Input:** `.obj`, `.glb` or `.gltf` (Greyhound for CoD, FModel for Unreal, Frosty / Kyber for Frostbite, our exporters). `.fbx` is refused with a "convert to .glb in Blender" note: it's a closed binary format with no parser here. Units and up axis are guessed (metres + Y up when the model is small) and can be overridden. Floor winding is detected from the dominant horizontal-face direction; use `--floor-facing up|down` (or the Map Maker option) if an exporter has inconsistent winding. An optional markers JSON (game units) gives the start, zombie spots, doors and placed prop meshes.
- **Source-asset manifest:** every imported project now records `import.source_asset_manifest`: the source mesh, OBJ material libraries and referenced MTL textures, glTF external/embedded images and buffers, plus optional marker metadata and prop meshes. Paths are relative to the source mesh folder where possible; each file has an existence/size status. This is a portable reference index only: source files are not copied into the BO7 mod, and source materials/textures are still not loaded in game.
- **Rooms:** the mesh is sampled onto a 32-unit height grid. Walkable = an upward-facing floor face after the winding adjustment (normal z > 0.7), or the ground plane around the structure, with 72 units of head room. The start island is flood-filled with steps of 18 or less, then cut into rooms of 1024 or less. A room still over the free entities is split again (`fit_rooms`). Islands not reachable from the start (roofs, upper floors with no stairs, closed rooms) are counted and skipped. A player-start marker snaps only when it is within 128 units horizontally and vertically; otherwise import stops and asks for a corrected marker. Empty geometry and meshes without any safe start cell also stop with a specific import message.
- **Walls:** each island cell's neighbour that geometry blocks, plus a fence where the floor just ends. These are merged into axis-aligned boxes and tiled by the Map Maker with the proven unturned player-solid brushes.
- **Ground:** the lowest floor height holding a real share of the floor area. Foundations often reach far below the ground, so the mesh's lowest point is not the ground.
- **Props:** small groups (under 3 m) and marker props get a BO7 stand-in. The match uses prop_match's own `describe()` and `score_pair()` on the host's Forge-loadable props.
- **Host:** every probed BO7 map (`kronos\geo_port_probe\*.json`; only Ashes so far). Auto anchor picks the best yaw-0 navmesh fit.
- **Pack:** `mods\blackwing_import_<name>\` is the generic geo loader plus a gate. It is OFF unless `kronos\geo_imp_<name>_cfg\settings.json` has run = 1 (Test in BO7) or dvar `geo_imp_<name>` is 1. When on:
  - the layout is anchored at the baked anchor;
  - players more than (map radius + 1500) from it are moved to the start;
  - the stand-in props spawn once.

**First result: Kyber BF3 "Naboo Jedi temple, building 12"** (`D:\zm_outbreak_downloads\kyber_bf3_jedi_temple`, a Frostbite mesh: 14 323 triangles, metres, Y up).
- The import took about 5 s and found ground at z 132.
- 6975 walkable cells, 16 rooms, 97 wall boxes (416 blocked + 390 fence cells) and 560 tiles (largest room 62).
- 6 marker props matched: box -> t10_storage_box_file_01_open 0.79, statue -> sat_zm_lion_dog_statue_02 0.79, ...
- Host Ashes: 61.7% of the floor on navmesh (start area 100%) at 13519..14287 -5359 554.
- Pack built: compile OK, GetZero 0, builtins audit clean. Switch OFF.
- The Kyber export has **no level layout** (meshes only), so the test map is one temple building block on a plaza, and the 6 prop spots were placed by hand in `data\maps\imp_naboo_temple_markers.json`. A real level needs an extractor that writes the placed level (Greyhound map export, FModel level export, Frosty with placements).

**What "copy-paste" means today:**
- In BO7 the imported map is **invisible collision walls** (BO7 brush clones where its walls are) on the host map's own ground, plus **BO7 look-alike props**.
- Zombies walk the host's navmesh (the tiles cut it).
- None of the map's own look (models, textures, lighting) loads: Kronos has no model / material / collision / navmesh loading. That is the "future" path, and real visuals wait on it.
- Multi-floor maps keep only what joins the start island by steps or ramps.
- Entity budget: about 820 cap - host ~503 = ~317 per room for tiles + props, which is why rooms stream one at a time.

**Plan (next steps):**
1. A real level export: a Greyhound CoD map .obj / .glb, or FModel / Frosty with placements, through the same button.
2. Doors from markers or from narrow gaps between rooms.
3. Upper floors: teleport pads (Mustafar flattening, phase 2).
4. More host probes (ruby, hornet) so the host choice is real.
5. Wall visuals from BO7 panel props (prop_match `surface_visuals`), entity budget allowing.

## 3g. Full-level import (11-29 evening): doors, levels + teleport pads, more host probes, Mustafar end to end

Backup of the tools before this: `D:\zm_bo7_backups\1129_2146_mapimport_full\`.

- **Levels.**
  - Walkable cells are flood-filled with steps of 18 or less.
  - Where floors stack (a ramp climbs over a lower floor), the upper part becomes its own level and the two are joined by a pad at the ramp ("ramp / stairs").
  - Levels with no stairs found are kept only if they have 256+ cells and a ceiling over 60% of them (indoor). They get an "assumed" pad to the nearest level. Roofs are skipped.
  - BO7 has one ground, so each level is brought to the start floor's height. A level whose cells overlap what is already placed is moved and shelf-packed south of the layout, 512 apart.
  - Pads sit 4+ cells inside their level, away from the wall tiles.
  - In game, a player who steps onto one end of a pad is moved to the other end, with a 4-checks-a-second thread. Stepping off and back on fires it again.
- **Doors.**
  1. Mesh groups named `*door*` that are thin upright slabs become doors (Radiant `script_brushmodel door_*`; also Unreal / Frostbite names).
  2. Markers.
  3. Auto: each level is eroded by 3 cells. The cores are zones, zones under 160 cells join their neighbour, and a zone border of 8 cells (256) or less is a doorway.
  4. Prices are BO3-style by door depth from the start zone: 750 / 1000 / 1250 / 1500 / 2000.
  5. In game: hold USE within 96 to buy, with BO7's own Essence functions (the play layer's calls). The loader drops that door's slab tiles through dvar `geo_<key>_doors`.
- **Walls.** Thin wall boxes grow to 3 cells away from the floor, so the 69-86 thick tiles sit in the wall instead of half in the corridor. Corridors under about 130 wide still close.
- **Floor winding.** OBJ vertex normals decide it when present. Otherwise the OBJ / glTF CCW convention applies. The area vote ("area") picked ceilings for both Kyber and Mustafar.
- **Ground plane.** It is added only when the mesh's floors cover under half the area (a lone building). A full level has its own floors.
- **Packs** go to `D:\zm_bo7_staging\mods\blackwing_import_<name>\`. Test in BO7 copies the pack into `kronos\mods` and writes run = 1. Test off removes it from mods again, because of the 64-script cap.
- **Live checks** join pads in the reachability flood. Tiles are cached per wall, so checking a 1700-wall import takes about 19 s the first time and under 1 s after.

**Mustafar end to end** (`D:\zm_bo7_map_export\mustafar\whole_map\mustafar.obj`, a real placed level: 302k triangles, 69 groups, Z up, inches)
- Markers: `data\maps\imp_mustafar_markers.json` (area = the BO3 rooms + 256, start = the BO3 start). The import took about 50 s.
- Result: 20 levels (start 12 747 cells; 19 assumed pads), 135 rooms, 1681 wall boxes, 7013 tiles.
- Largest room: 173 tiles, against 312 free.
- 15 doors: 8 of the 14 door meshes matched a kept level, plus 7 auto.
- 240 zombie spawns.
- Pack compile OK, GetZero 0, builtins clean (staging only).
- Problems the checks show:
  - 12 rooms can't be reached: the antenna walkways and one Level 0 zone, where fat tiles close narrow walkways.
  - 5 zombie spawns sit in tiles.
  - The tiles of wall iw309 block the doorway of the falls door mesh (door_new5).
  - Ashes navmesh fit is only 15% (start room 100%). Mustafar wants a host with a bigger flat area: the host probes below decide that.
- Naboo temple re-imported with the same code: 4 levels, 24 rooms, 3 pads, 60.7% fit, compile OK.

**Host probes:** `D:\zm_bo7_staging\mods\blackwing_geo_probe\` (probe v0.8 generator). One bundled script (`zm_geo_port_probe_all.gsc`, 1 of the 64 slots) covers firefly, ruby, hornet, locust, ztron4, mantis and scarab. Each part only runs on its own map. Compile OK, GetZero 0. Not installed.

## 4. Phased plan

| phase | what | effort |
|---|---|---|
| **1a probe** | DONE 11-29 (phase 1b): test mod `mods\blackwing_geo_probe\`, automatic tour, Settings row. Owner: 3 maps x 2 min (section 3b). | owner 10 min |
| **1b fit** | Tool side DONE (multi-spot survey, `--props`, picket / sink, whole-plan check, anchor = the visible layer's). Needs the probe JSONs: `survey <json> --map <bo3>` per map, then `geo --catalog <json> [--props] [--scale-ok]`. | 1 h after the JSONs |
| **1c first room in game** | Load the Spawn Bay collision + the existing prop and play layers, same anchor. Checks: walk into every wall, buy the doors, zombies path round the walls (T4), the entity count line in `geo_port_dbg`. | 0.5 day + owner test |
| **1d whole first map** | Harvest Feast (smallest, flat) end to end. Plan + streaming loader DONE in scratch (section 3b: nearest-first streaming, cap retry / evict, doors follow the play layer by themselves). Left: real catalog, install as its own test mod, BO3 lights as FX + a vision set. | 1 day + owner test |
| **2 optimise** | <ul><li>Greedy 2D wall merging across rooms and catalog classes, to cut tiles 30-60%.</li><li>Visible BO7 wall props that the probe shows block, as visual + collision in one entity.</li><li>Door-gated streaming (closed zones never load).</li><li>Blackwing wings with their own anchors.</li><li>**Mustafar flattening**: each BO3 level mapped onto host ground, stairs and lifts become teleport pads; zombies use forceteleport and the goal function.</li><li>`loadinfiltransient` to widen the prop palette.</li><li>Per-room lighting banks.</li></ul> | 1-2 weeks |
| **3 real geometry** | Custom xmodel / clipmap / navmesh assets. **Blocked:** Kronos v1.42 exposes no asset injection, and BO7 zones cannot be built. Re-check on every Kronos update: grep the new `XINPUT9_1_0.dll` for `Assets\\Models`, `MapEnts`, `xmodel` loaders, a `mod.json` zone key, and log lines like `images:` / `audio:` for a new type. If one appears, the brush data in our plans already holds exact geometry, and a mesh exporter is about 1 week. | watch only |

## 5. Commands

```
py -3.12 -I tools\bo3_room_to_bo7_geo.py selftest
py -3.12 -I tools\bo3_room_to_bo7_geo.py geo --map blackwing --rooms spawn_bay [--catalog assumed|ideal|<probe json>] [--props] [--scale-ok]
py -3.12 -I tools\bo3_room_to_bo7_geo.py geo --map harvest --rooms all --no-gsc          # plan + PNG only
py -3.12 -I tools\bo3_room_to_bo7_geo.py geo --map harvest --rooms all --name harvest_all_firefly --gsc-out <dir>
    [--picket 16] [--sink 8] [--cap 256] [--no-merge2] [--anchor-bo3 "x y z"]
py -3.12 -I tools\bo3_room_to_bo7_geo.py probe --bo7map zm_sat_ruby,zm_sat_firefly,zm_sat_hornet --mod-dir "C:\BO7 Kronos\cod25\kronos\mods\blackwing_geo_probe"
py -3.12 -I tools\bo3_room_to_bo7_geo.py survey "C:\BO7 Kronos\cod25\kronos\geo_port_probe\zm_sat_firefly.json" --map harvest
```
`BO3BO7_COMPILE_DIR` sets where the compile check writes its `.gscc` and disassembly. The default is `%TEMP%\bo3_room_to_bo7_geo`; nothing goes into a live `scripts\compiled\`.

In game: `set geo_probe auto` (the tour; or the Settings row), or by hand `set geo_probe all` (or `census`, `clone`, `models`, `nav`; and `geo_probe_r` / `geo_probe_s` for the grid). For a loader: `set geo_<key>_anchor "x y z"`, `set geo_<key>_yaw 90`, `set geo_<key> 1`, `set geo_<key>_doors "door_hallway door_armory"`. Check `kronos\geo_port_dbg\<key>.json`.

## 6. Questions for the helpers (posted in group_chat.md)

- **Kilo:** which Forge-pool models per host are flat wall or floor pieces with real collision (from your room_to_kronos sizing)? This seeds `probe --models`.
- **Codex:** grep the BO7 gwi index / acts tables for navmesh / clipmap / mapents asset type names. Also confirm whether `spawncollision` or any navmesh-modifier builtin resolves in bo7_19 (test only in a throwaway script, because an unknown builtin unlinks the file).
