# Christmas map (Map 4, zm_yule_market): the first build, step by step

Written 2026-11-22 (job christmas_build). Nothing here has been built or linked yet. Public date: Dec 19.

## 0000. 2026-12-22 v1.3: + MERE LANDING (owner 12-22: "Keep going"; claude_2)

- ADDED_ROOMS default "fir_grove,mere_landing". v1.2 was built 12-21 20:08 and copied into the game 20:09 (hashes match).
- Mere Landing (x -1024..1024, y -2816..-1664, door 750 at the square's south edge, x -128..128): its own plan, a sledding
  boardwalk: lamp-lit path from the gate to the Arsenal on the south edge, sled-hire hut with sleds lined up (W), snowman
  contest (NW), bonfire ring of benches with cocoa (E), toy-horse carousel (SE), firs, garland arches, drifts.
  4 perk spots (last_stand_protocol, squad_link, sensor_sweep, salvage_instinct), wall guns smg_versatile (W) and
  pistol_fullauto (E), Arsenal, workbench, defib_part_3 and shield_part_3 (both stood in the square in v1.2), 7 rise spots.
- The Fir Grove is unchanged (same perks, guns, stations, part, props): the added rooms' perk spots and map_rooms rows
  now follow ADDED_ROOMS order (both perks and place_wall_weapons.py deal in room order; without this the new room
  took the Grove's perks and guns).
- FIX for a v1.2 bug: the square is placed in the old 2048 frame, so place_wall_weapons.py and the dressing placer did
  not see the moved doorways. v1.2 has the square's pistol_burst wall gun and its timber board IN the Fir Grove gate
  (board x 1536..1544, y -72..72, leaving ~56 each side). v1.3 moves any square gun in a kept doorway's span to the
  nearest free stretch of its wall (pistol_burst E y 0 -> -656 old frame, smg_standard S x 0 -> -288) and adds the
  doorways (old frame) to the dressing placer's no-go spots.
- Check for every new room: test_only/session_helpers/v13_patches/v13_plan.py <sheets> <png> (plan + "gate lanes
  blocked by: nothing"). v1.3: nothing. gen_map: 5 rooms, 3 zones, 2 doors, 309 world brushes, 673 entities, 85 lights,
  risers start 14 / fir_grove 7 / mere_landing 7. Plan: data/research/yule_voice_preview/map_v13_mere_landing.png.
- Patches test_only/session_helpers/v13_patches (v13_patch_mere.py .. mere4.py). Backups D:/Blackwing_Backups/yule_v13_20261222/before.
- Next: guildhall / chapel are ROOFED rooms: SEE_THROUGH_ROOMS must leave them (and their doorways) out first.

## 000. 2026-12-21 v1.2: + THE FIR GROVE (owner: "keep making the map bigger and stuff but only add one room at a time")

- ONE ROOM PER UPDATE. tools/map4_yule_rooms.py ADDED_ROOMS (default list in the file; the build runs the generator with
  python -I, which ignores YULE_ADDED_ROOMS) names the village rooms added to the open square, in order. v1.2: fir_grove.
- An added room stands as the village tables have it, moved out by the square's growth (SQ_HALF - 1024 = 512) away from
  the square (ROOM_SHIFT; a room behind an added room moves with it), with its doorway (way_<room>) and door (door_<room>).
  Every row of the room (guns, perks, parts, stations, dressing) moves with it once (marker room_shifted); rows the two
  Map 1 placing tools write are already in moved space (they read the moved rooms) and are only marked.
- Its edges are see-through clip like the square's (see_through_wall_rooms lists them); a rail fence stands in the 128 gap
  between the square and the room with the door as its gate; the snow field and the fir forest follow the whole outline.
- Fir Grove (x 1664..3584, y -1024..1024, door 1000 at the square's east edge): its own tree-farm plan (rows of firs either
  side of a lit path, two seller huts by the gate, a sleigh being loaded, cocoa by a brazier, snowmen), 66 props; its 4
  village perk spots (north edge), 2 wall guns, Arsenal, workbench, one lantern part (defib_part_2), 7 rise spots.
  gen_map: 3 rooms, 2 zones, 1 door, footprint 5120 x 3072. Plan: data/research/yule_voice_preview/map_v12_fir_grove.png
  (prototype repo). Patches test_only/session_helpers/v12_patches. Backups D:/Blackwing_Backups/yule_v12_20261221/before.
- Next rooms straight off the square: guildhall (N, behind the big tree), chapel (W), mere_landing (S).

## 00. 2026-12-21 v1.1: OPEN, BIGGER, MORE CHRISTMAS, EGG, NORTH STAR, OWN PERK (claude_2)

Owner 12-21: "need buildables EE and a craftable ww", "and it own perk for this map", "can u make it more christmasss themed
no wall open area", "might have to make a map bigger but add more chrismass stuff and less thanksgiving". Built offline only
(sheets, .map, models); NOT linked or seen in game when written. Backups: D:/Blackwing_Backups/yule_v11_20261221/before.
The patches that made the tool changes: test_only/session_helpers/v11_patches/ (made and checked in a scratch copy first).

- Open + bigger: the square is 3072 across (tools/map4_yule_rooms.py SQ_HALF 1536, env YULE_SQUARE_HALF). Every table
  is still written in the old 2048 square; the generator's END PASS lays the square's spots out once (sq(): a spot near an
  edge moves out with it, any other is spread x1.5), then grows the room box and its rise spots (14). Edges are clip
  (map_settings see_through_wall_rooms); a snow field (extra_brushes) and a fir forest (192 props, yule_forest_*, no
  collision) lie past them; timber boards stand behind the 7 wall guns and the power switch. tools/gen_map.py:
  map_settings outer_margin_units (1024 here, no other map has it) widens the sun/umbra/fog/exposure volumes and the sky box.
- More Christmas, less Thanksgiving: tools/make_yule_props.py now makes 33 models: a Yule model for every autumn kind the
  square used (gift crate, toy sack, park bench, snowy woodpile, treat table, sleigh, nutcracker, chestnut brazier, candy
  cane fence), a 400-high Christmas tree (by hand at (0, 900) with two nutcrackers), candy canes, fir_lo (the forest), the
  six part models (lantern frame / glass chimney / tallow wick; music box cylinder / mainspring / toy train dynamo), the four
  stations (zm_yule_bench, zm_yule_gum_stand, zm_yule_armor, zm_yule_arsenal; map4/zone_strip.json swaps arsenal + bench to
  them) and Snow Angel Soda's cabinet. Preview: data/research/yule_voice_preview/props_v11.png (BO7 project folder).
  Still Map 3's: the rotating perk cabinets (zm_harvest_machine_*), inventory and gum cards.
- Buildables: shield, Warming Lantern, North Star (all three were in v1; parts and tables now Yule models).
- Craftable wonder weapon: THE NORTH STAR (gravy_build sheet; the stock Thundergun from zm_levelcommon) and now its freeze
  effect: scripts/zm/outbreak_north_star.gsc (from map4/scripts), #using in zm_battlefront_outbreak.gsc, zone line in
  zm_battlefront_outbreak.zone (Maps 1-3 pack it, it does nothing there).
- Easter egg: one_room_egg(), 11 steps in the square: power, find + read the Naughty List, two naughty souls (kill_sample),
  lantern parts + build, hang 3 lanterns (multi_hold, horde), survive a round, q19_call_director at the big tree, q20 boss
  (the Director fight in the square, the Yule Cat's words). On by default (no switch); the village egg rows are left out.
  Directed mode puts the North Star's build in front of q19 (outbreak_ee_ww_steps.gsc).
- Own perk: SNOW ANGEL SODA (row only in map4/sheets/perks.json, id snow_angel, 2500): a zombie's hit throws a snow burst that
  slows the zombies round you to a walk and that hit does half damage, once every 12 s (outbreak_perk_effects.gsc
  snow_angel_burst). Its cabinet stands fixed all match at (560, 1100) (outbreak_perk_slots.gsc fixed_machines, Map 4
  branch); also in the Wunderfizz. Borrows Cold Blood's icon and tune; no HUD badge cell (all 84 used).
- v1.1b (owner 12-21: "is it based on harvest map", "can u change some of it"):
  - Christmas perk cabinets: tools/make_yule_perk_machines.py <mod tools root> paints one skin per perk (white or holly green
    body, candy-stripe trim, the perk's badge in a holly wreath, snowflakes, red sign with the Yule name in gold, snow top) and
    writes zm_yule_machine_<id> (same cabinet shape as tools/make_perk_machines.py): 42 models, their gdt entries in
    source_data/zm_yule_market.gdt and the "yule machines" block of zone_source/zm_yule_market_models.zpkg (in place of the 42
    zm_harvest_machine_* lines). map4/zone_strip.json renames zm_outbreak_machine_<id> -> zm_yule_machine_<id> (black_box stays).
    Re-run safe (replaces its own entries). Preview data/research/yule_voice_preview/machines_v11.png (prototype repo).
  - The square's own market layout (tools/map4_yule_rooms.py, ONE_ROOM block; patch test_only/session_helpers/v11_patches/
    v11_patch_layout.py): no longer Map 3's square list. A ring of stalls facing in round the middle (open north to the big
    tree and at the 4 lanes), candy-cane lanes, lampposts at the lane ends, presents under the tree, corner scenes (snowman
    family NE, Santa's sleigh NW, cocoa tables + braziers SE, toy corner SW), firs in rows along the edges, garland arches at
    the lane ends. 86 props stand, 8 left out by the placer (clear of guns, stations, quest spots, rise spots).
  - Build: D:/Blackwing_Backups/yule_builds/wait_then_build_v11b.ps1 also waits for the running Blackwing-1 training job and
    holds that queue during the build (lifts it after). Backups D:/Blackwing_Backups/yule_v11_20261221/before_machines.

## 0. 2026-12-21: v1 is ONE ROOM (owner: "make the chrismass map one room", "then we can update it later")

claude_2. tools/map4_yule_rooms.py has ONE_ROOM (env YULE_ONE_ROOM, default on; YULE_ONE_ROOM=0 = the whole village as below).
The Market Square alone: 1 room / 1 zone, no doors, no lift; shield / lantern / North Star parts and tables, perk spots (6),
box, Pack-a-Punch (x -320), power switch (1017 640), refill, arena and kiosk all in the square; 7 wall guns (PPSh, RK5,
Kuda + KRM-262, Sheiva, KN-44, VMP); 10 zombie rise spots (map_rooms riser_spots); the egg's steps off (switch_dvar
outbreak_yule_egg), every Yule feature default 0. The generator prints "ONE ROOM (Market Square only): rows left out ...".

Section 2's MUST list, as done for v1:
1. test_only/session_helpers/yule_build.ps1: written (generator, gen_map, deploy --force-map, sound bank copies, build.ps1 -Light,
   map4_workshop.py, the sound bank check allowing hv_ and yl_, then tools/gen_roster_csv.py + a second link: the map + the
   menu mod overflowed the script-string table on 12-20, so the heroes / voices / outfits go into string tables as on Maps 1-3).
2. tools/map4_workshop.py: written (MAP4_ITEM "" until the first Private / Hidden publish), docs/christmas_workshop_title.txt and
   docs/christmas_workshop_description.txt; build.ps1 runs it.
3. map4/zone/previewimage.png + loadingimage.png: a drawn placeholder (tools/make_yule_cards.py); swap in a screenshot later.
4. zm_yule_gingerbread: BUILT (tools/make_food_zombies.py --yule, tools/fit_character.py, source_data/zm_yule_market.gdt, the zpkg
   line). Every round zombie wears it (map_settings zombie_look trooper + zombie_look_models); a "deal": false player_characters
   row gives it its #precache (deploy.py comments out the precache lines of every body it swaps for it).
   The stations use Map 3's zm_harvest_gum_stand / bench / armor and the cards Map 3's zm_harvest_inv_* / zm_harvest_gum_*
   (the main zone packs them) until zm_yule_* ones are made. The 8 villagers stay unbuilt and undealt.
5. Map 3's cabinets: their entries are in the main gdt (zm_battlefront_outbreak.gdt); nothing extra to copy.
Script wiring (section 3) is NOT done for v1: the yule scripts stay in map4/scripts.
Sources: tools/map4_yule_rooms.py (the generator), map4/README.md, map4/zone_strip.json, tools/deploy.py, tools/build.ps1,
test_only/session_helpers/harvest_build.ps1 (Map 3's build, the model for Map 4's).

## 1. What the generated sheets hold now (checked 11-22)

`python -I tools/map4_yule_rooms.py` exits 0 and writes 45 sheets to map4/sheets. A dry run of
`tools/gen_map.py --map zm_yule_market --sheets <copy of map4/sheets>` also exits 0: 18 player spawn points, 26 rooms,
13 zones, 12 doors, 2 rise spots in every zone, 13 dog spots (one per zone), 12 rotating perk machines, 33 perk spots lit.

| Part | State |
|---|---|
| Village | 10 areas (Map 3's boxes) + 9 doorways, 9 buyable doors |
| Toy factory | 7 rooms on 2 floors (floor at 512): Assembly Floor (ground), stairwell (32 steps of 16, landing at the top), Upper Gallery + Toymaster's Office (upper). 3 doors: Bakery -> Assembly Floor 1250, top of the stairs -> Gallery 1000, Gallery -> Office 1250. Goods lift Assembly Floor <-> Gallery |
| Zones | 13, all reachable from start_zone through the doors (checked) |
| Spawns | 18 player spawns in the Market Square; zombie rise spots 2 per zone, upper rooms at z 512 |
| Perks | every perk under a Yule name; 5 spots in the factory (2 ground, 2 Gallery, 1 Office, upper ones at z 512) |
| Box | spot rooms: market_square, guildhall, chapel, bakery, frozen_mere, toyhall, factory_floor |
| Pack-a-Punch | Toymaker's Hall north wall (x -1472) |
| Yule Cat arena | the Frozen Mere (x 3200..4224, y -768..768); centre, 4 braziers, 3 ice holes (q15) as yule_spot rows; boss waves + director rows point there |
| Easter egg | quest_steps.json: all 20 numbered steps + 4b/4c/4d/4e + 19b (25 rows), every room real, Yule words. quest_steps_red.json: 8 red steps r01..r08 (rooms and "needs" checked by the generator) |
| Stations | arsenal + workbench spots in every room incl. the 3 factory rooms (upper at z 512) |

Fixed in this job (11-22):
- Power switch: gen_map put it at Map 1's spot (1017, 2816), outside every room, so the power could never come on.
  Now map_settings power_switch_spot "761 1600 0 270" (Guild Hall east wall = q01's marker, asserted together).
- Brazier stations (q11): gen_map used Map 1's three spots (one outside the map). Map 4 now takes Map 3's
  (Market Square, Guild Hall, Toymaker's Hall), the rooms step q11 names.
- Purge round spots: Map 4 has no barricade windows, but gen_map's default wrote no dog spots. STRUCT_CUTS now has
  zm_yule_market (2 rise corners, dog spots on).
- Zone volumes: the ground volumes reached z 512 (the Gallery floor). Capped at 480 on Map 4 only.
- Goods lift: buying it switched on only "upper_deck" rooms (Map 1's), so the Gallery zone stayed off after a ride.
  outbreak_lift.gsc now also switches on each pad's zone; Map 4's lift costs 1000 (the Gallery door's) and says its own line.
- Film words: 9 texts chosen by tuning::hv (village text only on Map 3) showed Map 1's words here (shuttle, hangar,
  droid scrap, Blackwing, the Emperor's Throne Room). Swapped in map4/zone_strip.json text_swap (first entries).
- The salvage_instinct check: passes (fixed in 99b7a012 with Map 4's own status line). Nothing left to fix.

## 2. Files the first build needs that do not exist yet (MUST, in this order)

1. **test_only/session_helpers/yule_build.ps1**: copy harvest_build.ps1, change `$name = 'zm_yule_market'`, the generator
   to `tools\map4_yule_rooms.py`, every `map3` to `map4`, the workshop line to `tools\map4_workshop.py`, and in the
   sound bank check allow this map's lines (`zmb_outbreak_vox_(?!yl_)`, the prefix map4/zone_strip.json keeps).
2. **tools/map4_workshop.py**: copy tools/map3_workshop.py; `MAP4_ITEM = ""` (no item until the first Private publish),
   NAME zm_yule_market, title/description from new docs/christmas_workshop_title.txt + docs/christmas_workshop_description.txt.
   Then in tools/build.ps1 next to line 119: `if ($name -eq 'zm_yule_market') { & $py -I "$root\tools\map4_workshop.py" $Bo3 }`.
   Without it the build copies Map 1's workshop.json (item 3818876675): an upload would overwrite Blackwing Station.
3. **map4/zone/previewimage.png and loadingimage.png**: deploy.py now copies them (OWN_ZONE has map4); without them the
   package carries Blackwing Station's pictures.
4. **Models the strip sheet swaps in** (map4/zone_strip.json swap; none exist yet), each needs a GDT entry and a line in
   zone_source/zm_yule_market_models.zpkg (the file is there, with a TO ADD list at its end):
   - `zm_yule_gingerbread`: every boss, hero and trooper body on this map becomes it. Missing = default model everywhere.
   - `zm_yule_gum_stand`, `zm_yule_bench`, `zm_yule_armor` (STATION_MODELS): tools/make_station_models.py under these names.
   - card materials: `zm_yule_inv_<defibrillator|shield|signal|datacrons|samples|cure>_<n>` (tools/inventory_cards_yule.json,
     to write) and `zm_yule_gum_<cold_sweat|dark_side_deal|field_medic>`. They REPLACE Map 1's (512 material limit).
   Their GDT: source_data/zm_yule_market.gdt (deploy.py copies a map's own gdt by name).
5. **Map 3's placeholder cabinets**: the zpkg names the 42 `zm_harvest_machine_*` models. Their GDT is
   source_data/zm_harvest_feast.gdt, which deploy.py copies only on a Map 3 build: build Map 3 once on that PC first
   (or copy that gdt into the Mod Tools source_data) or the linker misses 42 models.

## 3. Script wiring (MUST before the first build)

- Move map4/scripts/*.gsc (outbreak_yule_cat, outbreak_yule_ee, outbreak_yule_relics, outbreak_yule_specials,
  outbreak_north_star) to scripts/zm/. Each one checks the map name itself.
- zone_source/zm_battlefront_outbreak.zone: one `scriptparsetree,scripts/zm/<name>.gsc` line each (Map 1 packs them too,
  they do nothing there). `#using scripts\zm\<name>;` in scripts/zm/zm_battlefront_outbreak.gsc for each.
  After the link: `python -I tools/check_zone_usings.py <usermap dir> <zone file>` must say no miss.
- outbreak_yule_relics: its rows in outbreak_cursed.gsc relics() (README); Silent Night needs an 18-player HUD test.
- Quest step 20: the shared quest script's "boss" kind must send `level notify("yule_cat_start")` and wait for
  `level.yule_cat_dead` on this map (map4/README: the christmas_3 boss patches), or the Yule Cat fight never starts.
- The red chain (quest_steps_red.json): no script reads it yet (README). Not needed to load; needed for the full egg.
- Menu rows: outbreak_yule_cat, outbreak_yule_ee_extra, outbreak_yule_specials, outbreak_north_star_cryo, outbreak_yule_side,
  outbreak_yule_villagers, outbreak_yule_swarm have no row in outbreak_switches.lua yet. They work without one (feature_on:
  ON on this map only); add rows (three-way, at the END of ROWS) so a host can turn them off.
- outbreak_director.gsc etc.: tuning::hv texts are now swapped (above). Map-name checks that list only zm_harvest_feast
  (hv, the village dressing) stay Map 1 here; search `zm_harvest_feast` in scripts/zm when a Map 1 word shows in a test.

## 4. The build itself (main PC, no game running)

```
python -I tools/map4_yule_rooms.py                     # exit 0, "areas 10 + toy factory rooms 7 ... sheets written 45"
python -I tools/gen_map.py --map zm_yule_market --sheets map4/sheets      # writes map4/zm_yule_market.map
copy map4/zm_yule_market.map -> map_source/zm/zm_yule_market.map
set TA_GAME_PATH / TA_TOOLS_PATH / TA_LOCAL_ASSET_CACHE (as harvest_build.ps1), then
python -I tools/deploy.py <bo3> --name zm_yule_market --force-map
copy Map 1's sound bank cache under this name (harvest_build.ps1's two loops)
tools/build.ps1 <bo3> -Name zm_yule_market -Sheets <root>\map4\sheets -Light
python -I tools/map4_workshop.py <bo3>
python -I tools/gen_gsc.py   (no --sheets: Map 1's generated scripts back; build.ps1 does it too)
```
deploy.py (changed 11-22) now knows the map: strip sheet map4/zone_strip.json, own pictures map4/zone, HUD name
"Yuletide of the Dead", and copies map_source/zm/zm_yule_market.map (before, a --force-map build would have taken Map 1's .map).
It includes zone_source/zm_yule_market_models.zpkg by itself.

Measured 11-22: Map 4's generated _tuning.gsc string table is 51,457 bytes (limit about 64,900), _tuning_perks 19,283.

## 5. Checks after the build (before any upload)

- Deploy output: "zone strip (map4/zone_strip.json): dropped ...", "hud map name: 6 HUD files say Yuletide of the Dead".
- Sound bank line: written in this build, film alias rows 0.
- Load test: power switch in the Guild Hall turns the power on; the stairs climb to the Gallery (rise 16 < 18); the
  Gallery door opens at the top; the lift both ways (rider lands at z 512, zombies come in the Gallery); a zombie rises
  in every zone incl. factory_upper_zone and factory_office_zone; the purge round spawns (dog spots).
- Egg: steps 1-20 by the self-test (quest_debug_start_step), then q20 starts the Yule Cat on the Frozen Mere.
- 18-player soak (multiplayer.json values are Map 3's, not measured here): memory per player, max alive 42.
- Hard rules: ANY_TEST 0; park the local usermaps copy after a test; upload Private/Hidden first.

## 6. Known open items (not blocking the first load)

- Yule props (fir, presents, sled, snowdrifts ...): 163 spots wait for models (YULE_MODELS_MADE empty); props left out by
  the placer: 39. The gingerbread food swarm stays off until its 2 models exist.
- map_settings "set_pieces": no base row (said by the generator, harmless).
- Brightness: Map 4 uses gen_map's default exposure (Map 3 got its own after the 11-13 brightness complaint); judge in the
  first photos.
- player_characters: zone_strip has no keep_player_bodies, so Star Wars heroes are not pickable here (owner 11-22: any
  character on any map; Christmas = ask the owner).
