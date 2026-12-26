# Christmas map ideas (2026-11-15)

For the main-PC engineer and the owner. Three Christmas themes for Map 4. Each one was judged three ways (fun, reuse and hours, risk). This file folds the judges' fixes into each theme, ranks the themes and gives a Dec 1 to Dec 25 plan.

**Marks and paths.**
- **[U]** = unverified: a guess, an estimate or not tested. Every hour figure is an estimate [U].
- A file name alone means the newest copy in `current_1114\` (`scripts\zm\`, `tools\`, `map3\sheets\`, `companion_mod\`).
- "root" means the older root folders (`scripts\zm\`, `sheets\`, `tools\`, `docs\`). `gen_map.py` and `gen_gsc.py` are root tools.
- `zm_blackwing_quest.gsc`, `outbreak_perk_slots.gsc`, `outbreak_wonder_weapons.gsc`, `outbreak_voices.gsc` and `outbreak_song.gsc` exist only in root `scripts\zm\`. Their line numbers may lag the owner's latest copy [U].

---

## 1. Summary and recommendation

We looked at three Christmas themes for Map 4: **A. Yuletide of the Dead** (a snowy market town and the folklore Yule Cat), **B. Wound Up** (a toy workshop and a giant wind-up automaton) and **C. Sugarplum Hollow** (a gingerbread and candy town). As first written, all three would take 70-100 h, which is too much for a Dec 25 release. Each theme below has been cut to a core plan of about 60 h, with the judges' fixes built in. **We recommend Theme A.** It keeps Harvest's room ids and every hand-placed spot. One text_swap pair, `"zm_harvest_feast"` -> `"zm_yule_market"`, switches on all of Harvest's holiday code in Map 4's copy only, with no shared-code change. It reads as Christmas at a glance. Its boss is public-domain folklore that suits a family audience. The core plan is **59.5 h [U]** from Dec 1, with a Private upload on Dec 22 and a public release on Dec 25. The main risks are the size of the word sweep (Star Wars and Thanksgiving words leaking), a budget with almost no slack, and players feeling the map is "Harvest with snow". An optional mirror of the layout (+1.5 h) answers that last risk.

---

## 2. The three themes

### 2.0 Shared base (all three themes use these)

These fixes came up for every theme, so they are written once here. Each theme refers to them as S1-S16.

| # | What | Why and where | Hours |
|---|---|---|---|
| S1 | **Map-name alias.** Map 4's own `zone_strip.json` gets the pair `"zm_harvest_feast"` -> `"<new map id>"`. | All 17 map checks in current_1114 are the literal `GetDvarString("mapname") == "zm_harvest_feast"`, and so is `tuning::hv()` (`_tuning.gsc:11877-11882`). `deploy.py:105-124` applies text_swap only to the map's copies of the .gsc, .csc and .lua files. One pair turns on the village branch everywhere: infection off (`player_infection.gsc:35`), village gums, box hook, wall pack, ending, bacta naming. The alias does what B and C's planned shared "holiday predicate" would do, but with no shared code, so all three themes use it. Not covered by the alias: the gen_map HARVEST flag (`gen_map.py:20`, widen it), the `deploy.py` dicts (`:29, :152, :188-193, :367`), the companion menu (S7) and names built by joining strings (`outbreak_gums.gsc:124`, `outbreak_buildables.gsc:365`), which get their own pairs. | in S2 |
| S2 | **Word sweep, generated.** A small script writes `map4\zone_strip.json`. It keeps Map 3's left-hand sides (about 240 Star Wars pairs, `map3 zone_strip.json:120-1080`) and runs one Thanksgiving -> theme dictionary over the right-hand sides. It also adds pairs for about 70 village texts: 50 `hv()` calls in current_1114 plus 19 in root `zm_blackwing_quest.gsc`. | text_swap is a raw substring replace and word_swap is whole-word over code (`deploy.py:78-87`). **Phrase pairs only.** Never swap lowercase code ids: `feast` is the mode id (`outbreak_directed.gsc:71`), `barn` and `kitchen` are room ids, `harvest` sits inside `zm_harvest_bench`, `turkey` sits inside `selftest_turkey`. Keep each new phrase no longer than the old one where possible, because the swap runs after gen_gsc and longer phrases add string-table bytes (limit about 64,900 bytes, `docs\claude_notes\script-variable-limit.md:34`). **Release gate:** grep the deployed copy and the menu mod for a Star Wars list and a Thanksgiving list (turkey, gravy, pilgrim, 1621, harvest, feast, "back in November"), then diff quoted ids (rooms, zones, flags, modes, models) against the source. Map 3 needed four leftover passes. | 8 |
| S3 | **Player characters: the stock crew.** Set `player_look ""`. Do not copy Map 3's villager bodies (`map3_harvest_rooms.py:513-519`), the portrait swaps (`map3 zone_strip.json:120-172`) or the `zm_harvest_wampanoag` / `pilgrim` zone lines. | A straight copy would put 1621 Wampanoag and Pilgrim characters into a Christmas map. That is off-theme and a cultural-sensitivity risk. Keeping "heroes" with no bodies leaves an empty pool and `RandomInt(0)` (`outbreak_heroes.gsc:158-160`). | 0.5 |
| S4 | **Own looks for specials.** New `map_settings` row `own_look_prefix` (for example `"zm_yule_"`). In `dress()` keep `model_for(id)` when it starts with that prefix. Guard it with `IsDefined`. | Today `dress()` drops every `look_model` on a map with its own looks (`outbreak_zombie_look.gsc:349-353`), so escorts, specials and wave bosses wear random bodies. A rule like "honour it if listed in `zombie_look_models`" would turn every Map 3 special into a turkey, because Map 3 swaps every Star Wars look_model to `zm_harvest_turkey` (`map3 zone_strip.json:41-48`). Map 3 has no prefix row, so its behaviour stays the same. Escorts also glow already (`outbreak_enemies.gsc:187-188`). Includes one Harvest regression run. | 1.5 |
| S5 | **Assets stay in Map 4.** Models go in `zone_source\<map>_models.zpkg` (`deploy.py:159-169`) and `source_data\<map>.gdt` (`deploy.py:227-230`). Gun rows go in a small per-map "extra weapon rows" file that `deploy.py` adds to Map 4's table (`:359-363`). | `food_weapons.py:243-265` and `make_autumn_props.py:15` write into the shared base GDT, zone and weapons CSV. Blackwing has no strip and is about 11 GB, against a crash somewhere between 10.2 and 13.3 GB (`docs\claude_notes\texture-pack-size-limit.md:11-16`). Map 4's strip also drops the Thanksgiving assets it does not use (food_ guns, food bodies, great turkey, unused autumn props, hv_ voices). Map 3's strip gets drops for Map 4's prefixes. Change the tools' hard-coded `food_` strings to one PREFIX (`food_weapons.py:213, 221-227, 245, 264`). | 1.5 (inside guns) |
| S6 | **Sheets from base, not from Map 3.** Write Map 4's sheets from the base through the forked tool. | Map 3's sheets still hold film audio (`map3 sounds.json:252-286`), Map 1 rooms in `song.json` and Star Wars look models. Every missing sheet inherits Map 1's Star Wars rows (`gen_gsc.py:15-18`). Rerun gen_gsc without `--sheets` before any Map 1 build. Set every `selftest_*` flag false for release (`map3 test_flags.json:34-37, 114-117`). | 0 |
| S7 | **Companion menu mod knows Map 4.** Add the id to `OUR_MAPS` (`companion_mod\...\outbreak_anymap.gsc:25`). Add an OUR MAPS row (`outbreak_menu_data.lua:3041`) and a load picture (`lobbymenubuttons.lua:135`). Give the lobby its own word table: `sync_menu_hv.py --map` writes a second LOCAL table, and the `OutbreakHarvestNow` test (`outbreak_menu_data.lua:652-659`) picks it. Publish the companion mod before Dec 25. | Without `OUR_MAPS` the mod's any-map rules run on top of the map's own: double start points, and HEADSHOTS replaces `level.actor_damage_callbacks` (`outbreak_anymap.gsc:81`), which breaks the boss health pool. Without the word table the lobby shows Map 1's Star Wars words. No new Lua globals (`deploy.py:186`). | 3 |
| S8 | **Big lobby follows Harvest.** The owner moved the 18-player goal to the next maps (root `sheets\multiplayer.json:5`). Harvest's own row `big_lobby_zm_harvest_feast` (Job 3, `proposed\harvest_big_lobby_numbers.md`) is renamed by the S1 alias for Map 4 at no cost. Use Harvest's player_slots overlay. | Needs the per-map lookup in the main PC's 11-15 copy (`proposed\patches\base_1115\...\zm_battlefront_outbreak.gsc:537-547`) [U: merged]. Land the special-round gap fix (`gap * 4 / players`, `outbreak_droid_round.gsc:192-198`, in `harvest_18p.diff`) before forking. Check that 18 spawns fit the 2048 start room [U]. Real lobbies above 6 are untested [U]. | 0.5 |
| S9 | **Perk reskins.** Keep the three Thanksgiving perk ids (effects keyed on id, `outbreak_perk_effects.gsc:166-923`). Remove `event_season`, set `out_of_order` false, set a new `hud_group`, mark the other three and the Blackwing slice `not_on_map`. | The season gate only tests `IsDefined(event_season) && autumn_event_on` (`outbreak_fizz.gsc:294`; root `outbreak_perk_slots.gsc:158-162, 627-631`; `outbreak_custom_perks.gsc:343`). `in_deck()` rejects `out_of_order` (root `outbreak_perk_slots.gsc:195`). Map 3's `hud_group` "thanksgiving event" prints in the Esc FIZZ DATA (`map3 perks.json:2129`). **Badges:** the badge name is built at run time, `SetShader("zm_outbreak_perk_" + id)` (`outbreak_custom_perks.gsc:1392`), so renaming the `#precache` lines (`:98-100`) alone would leave blank badges. Fix: an optional `badge` field on the perk row, read at `:1392` with the old name as fallback, plus a backreference rename. That uses 0 new materials. The BO6 strip cells 56-58 need the same rename [U]. Fallback: keep the Thanksgiving badge art. | 1.5 |
| S10 | **Real quest door and loop doors.** The forked tool's DOORWAYS gets optional `quest_locked` and `open_flag` columns. A quest door costs 999999 and is `quest_locked`, as in Map 1's `door_lab` (root `sheets\map_doors.json:9`; `zm_battlefront_outbreak.gsc:799-806`). Loop doors get their own flag (`"enter_" + door id`). | Fixes Harvest's dead `quest_lab_open` step (`map3 quest_steps.json:101`). Zones link per door (`zm_battlefront_outbreak.gsc:769-770`), and Map 1 already has two doors into one zone with different flags (root `sheets\map_doors.json:4, 8`). | in tool |
| S11 | **Directed caps move with the checkpoints.** Only together with the S12 row re-set (checkpoints moved to steps 5/10/15/20), Map 4's text_swap changes `"4:6,8:9,12:12,16:15,99:20"` to `"5:7,10:10,15:14,99:20"` [U: values]. | The caps (`outbreak_directed.gsc:30`) step up when the current step reaches each number (`round_cap()`, `:89-105`). On the sheet as it stands they already match its checkpoints at 4/8/12/16. Once S12 moves the checkpoints to 5/10/15, the old caps would step up at 4, 8, 12 and 16, out of line with them (one to three steps early); the new caps step up at 5, 10 and 15. So the cap pair and the S12 re-set go in the same build. Changing the caps without moving the checkpoints would misalign them. | 0.1 |
| S12 | **Quest ids stay fixed; numbering fields re-set.** Keep `q19_call_director`, `q20_defeat_director`, the `shock_defibrillator` row, exactly 20 numbered steps and the "/20" HUD (root `zm_blackwing_quest.gsc:160, 544`). Swap "STATION CLEARED" as one pair across every copied file, as Map 3 does with "VILLAGE SAVED" (`map3 zone_strip.json:414-415`). Use Map 1's row order. Change words and spots, **and re-set the numbering fields as in the S12 row re-set table below** (`step`, `phase`, `phase_name`, `checkpoint`, `label`, plus `built=false` on `q04b` and `q14`). Each step's `finish_message` hints at the next step, replacing existing text. | Reordering rows means new `needs_item` chains and new tests, so the rows keep their order. But the rows as they stand do not give the 20-step, 4-phase outline. Root `sheets\quest_steps.json` and `map3\sheets\quest_steps.json` both have 5 phases (Map 3: Hearth, Spoils, Remedy, The Barn, The Great Turkey), `checkpoint` true only on q04, q08, q12, q16 and q20, and q04b-q04e as labelled sub-steps 4.2/4.4/4.5/4.6. The HUD prints the `label` when a row has one (root `zm_blackwing_quest.gsc:157-158`), else `phase_name` + `step` + "/20" (`:160`), and "Phase N complete" on checkpoint rows (`:311-312`). With unchanged fields, the outline's steps 6-14 would show as 5/20-13/20, players would see 5 phases, and checkpoints would land at 4/8/12/16. Classic mode shows no markers (`outbreak_directed.gsc:42-53`), so in-world hints matter. | 0.5 (in EE) |
| S13 | **Event modes wait for January.** A new EVENT MODES row takes value **3** in all three Lua tables (only `[1]` FEAST and `[2]` NIGHTMARE exist: `outbreak_menu_data.lua:1368, 1436, 1813-1816`). It also needs the `mode()` whitelist (`outbreak_directed.gsc:71`) and a `#using` in the main script. | Maps 1-3 builds without the new mode silently fall back to classic (`outbreak_directed.gsc:73`). Ship it in a January patch together with rebuilt Maps 1-3. Easter egg help is off during events (`outbreak_directed.gsc:42-53`), so the menu text must say so. | 0 now |
| S14 | **Boss hitbox.** Hits land only on the hidden zombie-sized body (`outbreak_director.gsc:223-225`). Use `body_scale` 1.8, not 2.2-2.4. Add a glowing weak spot on the hidden body with `effect_on` (holder at origin + 40, `outbreak_enemies.gsc:337-350`). Tell players where to aim in the opening line. | At 2.4 only the lower 40% of the giant can be hit, and the head and chest take no damage. | in boss |
| S15 | **Boss waves trimmed.** Map 3's six waves total about 880k boss health and scale only by `boss_scale` (`outbreak_boss_waves.gsc:297`). Lower the health values about 40% in Map 4's `boss_waves.json` until a playtest [U]. Give every wave an ability keyword (`outbreak_boss_waves.gsc:316-396`) and its own name and body. Drop `saber_model`, `saber_count` and the `look_source` columns. | Waves 4-6 have ability `none` and are a long grind solo. | in boss |
| S16 | **No dud drop.** If the map has no barricade windows [U], remove the carpenter from regular drops with `zm_powerups::powerup_remove_from_regular_drops("carpenter")`, as `outbreak_powerup_sets.gsc:66-72` does. | Carpenter does almost nothing with no windows. This also fixes Harvest. | 0.25 |

**S12 row re-set (all three themes).** Map 4's quest sheet keeps Map 1's rows in Map 1's order, but these fields are set again (bold = changed from the sheet).

| Rows | Outline step | `step` | `phase` | `label` | `checkpoint` | `built` |
|---|---|---|---|---|---|---|
| q01, q02, q03 | 1-3 | 1, 2, 3 | 1 | none | false | true |
| q04 | 4 | 4 | 1 | none | **false** (was true) | true |
| q04b | none | 4.2 | (any) | (any) | false | **false** (skipped) |
| q04c, q04d, q04e | 5 (three pickups) | **5** (was 4.4/4.5/4.6) | **1** (was 2) | **removed** (was "Samples" in Map 1, "Spoils" in Map 3) | false; **true on q04e** | true |
| q05-q08 | 6-9 | **6-9** (was 5-8) | 2 | none | false (**q08 was true**) | true |
| q09 | 10 | **10** (was 9) | **2** (was 3) | none | **true** (was false) | true |
| q10-q12 | 11-13 | **11-13** (was 10-12) | 3 | none | false (**q12 was true**) | true |
| q13 | 14 | **14** (was 13) | **3** (was 4) | none | false | true |
| q14 | none | 14 (unused) | (any) | (any) | false | **false** (skipped; keep its `room`) |
| q15 | 15 | 15 | **3** (was 4) | none | **true** (was false) | true |
| q16 | 16 | 16 | 4 | none | **false** (was true) | true |
| q17, q18, q19 | 17-19 | 17-19 | **4** (was 5) | none | false | true |
| q19b | 19.5 | 19.5 | **4** (was 5) | "Boss waves" (kept) | false | true |
| q20 | 20 | 20 | **4** (was 5) | none | true | true |

- **`phase_name`** takes each theme's four names. A: Lantern Light, Something New, The Peal, The Yule Cat. B: Lights On, Frost Springs, The Mending, Last Sleigh Out. C: Light the Hollow, The Sweetening, Hearth & Taffy, The Oven Giant.
- **Skipped rows are safe.** No row's `needs_item` names q04b's `stasis_unlock` or anything from q14. The self-test's room map still reads q14's `room` (`outbreak_selftest.gsc:5953-5959`), so keep that field.
- **Saves.** A saved match resumes by step number (root `zm_blackwing_quest.gsc:126-140`), so a save taken partway through step 5 repeats that step's earlier pickups [U: harmless].
- **Test.** The playthrough self-test checks that the HUD reads 1/20 to 20/20 in order and prints "Phase 1 complete" to "Phase 4 complete" once each.
- **Hours:** 0.5 h [U] in each theme's Easter egg row (A11 #14, B11 #15, C11 #15). The S11 cap change ships with this re-set, never without it.

**Shared limits every theme respects.** At most 512 HUD materials, about 451 used, so cards, gum icons and badges are backreference renames (`docs\claude_notes\material-cache-limit-512.md:11-15`; `map3 zone_strip.json:105-118`). The 2048 game strings: no numbers in announce texts, and the boss status line is re-sent every 0.5 s (`outbreak_director.gsc:66-72`). About 60 LUI caption strings, so few cutscene shots. Client fake entities: 768, with a box spot costing 5, a wall gun 1 and a window 6; keep about 150 free (`docs\claude_notes\client-fake-entity-limit.md:26-30`). Server entities: 1024; every effect holder is a script_model (`outbreak_enemies.gsc:318-361`). No new clientfields. **Feature 3** (`outbreak_powerups_new.gsc`) is already `#using`'d by current_1114 (`zm_battlefront_outbreak.gsc:100`, `outbreak_gums.gsc:26`), but the file sits only in `proposed\scripts\zm` in the share. Confirm the main PC has merged it before Dec 1 [U].

---

### 2.1 Theme A: Yuletide of the Dead (snowy market town)

**Story.** It is Christmas Eve in Brindlemere, a market town in the fells. The Yule Cat of Icelandic folklore has come down from the mountains with a bitter frost. The market's gingerbread, snowmen, nutcrackers, bells and parcels have got up and started walking. Folklore says the Cat leaves alone anyone with something new to wear. So the squad relights the lanterns, gathers frost-wool, knits new mittens, rings the bell peal and faces the Cat in the Sleigh Barn.

**What review changed.**
- Escorts and specials wear their own bodies through the S4 prefix rule, not a list rule.
- Boss scale 1.8 with a glowing frost-heart weak spot.
- A real quest door (the Ice Cellar).
- The chapel becomes a secular Watch House.
- Gingerbread without gumdrop buttons.
- Kill samples tour three rooms.
- The Cat flees instead of dying.
- The stock crew replaces the 1621 villagers.
- The event mode and WHITEOUT move out of the Dec 25 hours.
- Core: 4 enemy bodies and 3 guns.

#### A1. Map name
- **Title:** *Yuletide of the Dead*. The HUD second line reads "Christmas Eve". The town is Brindlemere. [U: search the Workshop for both names.]
- **Map id:** `zm_yule_market`. Model prefix `zm_yule_`, gun prefix `yule_` (5 characters, the same length as `food_`, so the box hook is one text_swap).

#### A2. Areas and doors (10 areas, 9 doorway rooms)
These are Map 3's ids, boxes and zones (`map3_harvest_rooms.py:24-48`). Only display names, floors, walls, lights and dressing change. So the 64-grid and overlap asserts, the slab maths (`:88-93`) and every reused spot stay valid: EGG (`:230-253`), part spots (`:442-556`), PERK_SPOTS (`:563-566`), and the gen_map HARVEST brazier and switch spots (`gen_map.py:930-933, 1065`).

| id | Display name | Sky | Size class | Zone | Role | Doors (cost) |
|---|---|---|---|---|---|---|
| square | Market Square | open | XL 2048x2048 (start) | start_zone | spawns, gum machine, supply crate, Warming Pan table, fir-tree landmark | -> Guild Hall 750, -> Wharf 750, -> Pond 1000, -> Watch House 1000 |
| longhouse | Guild Hall | roofed 320 | L 1536x896 | longhouse_zone | power switch by the hearth, brazier | -> Bakehouse 1250, -> Lantern Walk 1250 |
| docks | Frozen Canal Wharf | open | L 2048x1152 | docks_zone | Watchman's logbook, a Warming Pan part | none |
| fields | Skating Pond & Fir Grove | open | L 1920x2048 | fields_zone | a Warming Pan part, skein 2 room | -> Toymaker's 1000, -> Sleigh Barn 1500 |
| chapel | The Watch House | roofed 320 | M 1024x1024 | chapel_zone | lantern wicks (quest) | -> Ice Cellar (quest door) |
| mill | Toymaker's Workshop | roofed 320 | M 1152x896 | mill_zone | Bellows Leather, Copper Pan, spinning wheel | none |
| barn | The Sleigh Barn | roofed 384 | L 1024x1536 | barn_zone | boss arena (floor z 0), bell ropes, Iron Nozzle | none |
| kitchen | The Bakehouse | roofed 320 | M 1152x896 | kitchen_zone | Pack-a-Punch, Snowdrift Bellows bench, knitting defend | none |
| smokehouse | Ice Cellar | roofed 256 | M 1024x1024 | smokehouse_zone | Frost Crystal, skein 1 room | none |
| palisade | Lantern Walk | open | corridor 4352x384 | palisade_zone | relay-song lanterns, skein 3 room | none |

```python
SNOW, ICE = "<stock snow ground [U]>", "<stock ice ground [U]>"   # look up in AssetFileList.csv; fallback DIRT / PLANKS
# id, x0, y0, x1, y1, ceiling, open_sky, floor, wall, zone, display name, light colour
AREAS = [
 ("square",     -1024,-1024, 1024, 1024, 256, True,  SNOW,   FENCE,   "start_zone",      "Market Square",            "0.7 0.8 1"),
 ("longhouse",   -768, 1152,  768, 2048, 320, False, PLANKS, PLASTER, "longhouse_zone",  "Guild Hall",               "1 0.65 0.35"),
 ("docks",      -1024,-2304, 1024,-1152, 256, True,  ICE,    FENCE,   "docks_zone",      "Frozen Canal Wharf",       "0.65 0.8 1"),
 ("fields",      1152,-1024, 3072, 1024, 256, True,  SNOW,   FENCE,   "fields_zone",     "Skating Pond & Fir Grove", "0.7 0.85 1"),
 ("chapel",     -2176, -512,-1152,  512, 320, False, PLANKS, PLASTER, "chapel_zone",     "The Watch House",          "1 0.85 0.6"),
 ("mill",        1152, 1152, 2304, 2048, 320, False, PLANKS, LOGS,    "mill_zone",       "Toymaker's Workshop",      "1 0.7 0.4"),
 ("barn",        3200, -768, 4224,  768, 384, False, PLANKS, TEAK,    "barn_zone",       "The Sleigh Barn",          "1 0.55 0.3"),
 ("kitchen",    -2048, 1152, -896, 2048, 320, False, PLANKS, PLASTER, "kitchen_zone",    "The Bakehouse",            "1 0.6 0.25"),
 ("smokehouse", -2176,-1664,-1152, -640, 256, False, ICE,    LOGS,    "smokehouse_zone", "Ice Cellar",               "0.6 0.75 1"),
 ("palisade",   -2048, 2176, 2304, 2560, 256, True,  SNOW,   FENCE,   "palisade_zone",   "Lantern Walk",             "1 0.8 0.55"),
]
# DOORWAYS = Map 3's 9 rows, boxes unchanged. The Watch House -> Ice Cellar row becomes the quest door (S10):
#   cost 999999, quest_locked True, open_flag "quest_cellar_open"   [U: Map 3's row id for that door]
# Door skin stays pinned to FENCE (map3_harvest_rooms.py:96); door_open_sound_aliases "" (:111).
```

- **map_settings** (pattern `map3_harvest_rooms.py:102-124`): `box_name` "Gift Sledge"; `zombie_look_models` gingerbread, snowman, giftbox; `own_look_prefix` "zm_yule_" (S4); `player_look` "" (S3). Take `smokehouse` out of `box_spot_rooms` if it is listed (`:158`) [U].
- **Look:** Harvest's night sun is already the Christmas Eve sky. Widen the HARVEST flag (`gen_map.py:20`). Add a winter-fog branch at `gen_map.py:1577` (it is hard-wired to `zm_outbreak_red_fog`), or use no fog if no stock cold fog asset exists [U].
- **Optional mirror (owner's choice, +1.5 h, stretch).** x -> -x for AREAS, DOORWAYS, EGG, parts, PERK_SPOTS and shots, and yaw -> 180 - yaw. gen_map's HARVEST spot lists need a mirrored copy. The grid and gap checks stay valid. This answers "Harvest with snow".

#### A3. Six enemy kinds (simple shapes)
Built with `make_winter_zombies.py`, a copy of `make_food_zombies.py` with Mesh, limbs, png and texel unchanged. One `WINTER_PALETTE` of exactly 16 colours (`make_food_zombies.py:30, 83-110`): ginger, ginger_dark, icing, gumdrop_red, gumdrop_green, snow, snow_shade, coal, carrot, knit_red, wood, gold, glass_red, wrap_blue, paint_skin, frost. New texel branches: baked speckle, icing sparkle, snow glitter, knit V-stitch, glass gloss, wrap stripes, gold sheen. Each figure is T-posed, Y up, facing +Z, about 72 tall and under 12k tris. Anything wider than about 13 units at y 43-66 goes in a `bone_j_spine4` or `bone_j_spinelower` group (`make_food_zombies.py:248-250`; `fit_character.py:238-246`). A tall hat shrinks the body unless it is fitted with `--top` (`fit_character.py:222-224`).

| Kind | Shapes and colours | Engine role (ids kept) | In play | Core? |
|---|---|---|---|---|
| **Gingerbread Walker** | flat cookie ellipsoid body (13,14,4.5), flat head, thick limbs, thin icing rings at wrists and ankles, **three white icing-swirl buttons** (no gumdrops), icing-dot eyes and a straight icing smile | round zombie (look list) | the bulk of the horde | yes |
| **Snowman Shambler** | 3 stacked snow ellipsoids (pinned), rolled-snow legs, wood stick arms with twig fingers, coal eyes and buttons, carrot nose, red knit scarf, knit bobble cap. **No top hat, pipe, button nose, twig hair or buck tooth.** | round zombie; also the look of `death_trooper_zombie` (kill sample 1) | **a cosmetic variant of the round zombie**: same health, speed and attacks as the walker (the look list picks a body at random, `outbreak_zombie_look.gsc:350-353`). Its one play role is the same body dressing `death_trooper_zombie`, the glowing kill-sample target at step 6. | yes |
| **Nutcracker Sentry** | red jacket tube, gold belt and buttons, small epaulettes, paint_skin face with a big jaw, icing beard, short coal shako (y 63-72) | `shock_trooper_zombie`, and in core also `officer_zombie` | front armour, charge and slam; both phase-2 escorts; kill samples 2 and 3 | yes |
| **Gift-Box Crawler** | box from `tube(seg=4)` r 12, wrap_blue stripes, gold ribbon cross and bow | `food_swarm` row and the `security_droid` special round | **Runaway Parcels:** from round 3, a 40% chance a round that 6-10 existing zombies become fast crawlers at 0.4 health. **The Midnight Rush** special round: sprinting parcels. | yes |
| **Bell Ringer** | flared gold bell body (tube r 5 to r 14, pinned), lip ring, coal clapper, wood handle head, little handbells for hands | `officer_zombie` | rally aura ("its ring calls the horde") | stretch |
| **Bauble Gunner** | glass_red ball r 13 pinned to `bone_j_spine4`, gold stripe ring, gold cap and hook loop, gold and coal limbs | `super_battle_droid` (core: wears the snowman) | ranged burst; drops a "cracked bauble" pickup (`outbreak_enemies.gsc:547-580`) | stretch |

#### A4. Boss: the Yule Cat (Jólakötturinn, public-domain folklore)
- **Body** (`zm_yule_cat`) built like `great_turkey()` (`make_food_zombies.py:247-288`), with its own 16-colour palette: fur, fur_dark, fur_grey, frost_fur, belly, eye, pupil, nose, mouth, fang, claw, whisker, inner_ear, tongue, snow, frost_heart. It stands upright. Pins: body and tail to `bone_j_spinelower`, frost ruff to `bone_j_spine4`, neck to `bone_j_neck`, head, ears and whiskers to `bone_j_head`. The front legs are the arms, so the stock swat and flail look like paws batting.
- **Silhouette:** dark grey fur, frost-white ruff, amber slit eyes, no lights. It must look clearly unlike the 2018 Reykjavík light-up cat installation. The owner signs off a sketch before modelling.
- **Movement, no new code:** the giant-body puppet (`outbreak_director.gsc:215-443`) carries a scaled copy of the model with a hidden zombie.

| `director_boss.json` field | Value |
|---|---|
| body_model | zm_yule_cat |
| body_scale | **1.8** (about 130 units; S14) |
| body_anim_rate | 0.55 (about 1 / scale) |
| body_idle_below / body_run_above | 8 / 110 |
| body_flap_s / body_flap_cooldown_s | 1.6 / 4 |
| body_attack_range / body_attack_every_s | 140 / 2 |
| arena_room | barn (floor z 0, `outbreak_director.gsc:578-601`) |
| opening_line | "THE YULE CAT: Who walks my snow with nothing new to wear? Strike the frost-heart!" |

- **Weak spot:** a permanent blue "frost-heart" glow on the hidden body through `effect_on` (`outbreak_enemies.gsc:337-350`), using an effect kind the shield and pool do not use [U]. That is 1 extra entity.
- **Phases** (Map 1's numbers; only the words change, through text_swap of the `hv()` Great Turkey lines at `outbreak_director.gsc:68, 119, 180, 474, 500, 561, 662`):

| Phase | Health | What happens (existing code) | Words |
|---|---|---|---|
| 1 | 100-67% | +4 zombies every 25 s; 3-shot burst | "The Yule Cat yowls. The market answers." / "icicle spit" |
| 2 | 66-34% | shielded while the two escorts live (`outbreak_director.gsc:476-477` = the Nutcrackers); damage pools | "Frost slush: move!" |
| 3 | below 34% | sprint, shockwave pounce, endless top-up | "The Yule Cat is cornered. Its fur bristles with frost." |

- **Hazard strips** (stock fire, `outbreak_director.gsc:543-575`): "a lantern fell in the straw". Status line "YULE CAT: NN/100".
- **Ending:** the Cat takes the gift of warmth and sinks into a snowdrift. This matches the stock fall (`outbreak_director.gsc:431-443`). Caption: "By morning only paw prints lead to the fells." The Cat steals warmth. It never eats anyone.
- **Boss waves** (S15; `boss_waves.json` renamed, ability keywords kept):

| Wave | Name | Bosses (ability) |
|---|---|---|
| 1 | The Parcel Pile | two Gift-Box bosses (blast; burn_zone) |
| 2 | The Snowbank Brutes | two Snowmen (charge; stun_zone) |
| 3 | The Ghost-Light Pair | two Gingerbread (cloak) |
| 4 | The Nutcracker Regiment | two Nutcrackers (charge) |
| 5 | The Great Bell | Nutcracker captain (stun_zone) plus a shadow (cloak) |
| 6 | The Gingerbread Elder | one big Gingerbread (blast) |

Banner: "THE SLEIGH BARN FALLS SILENT".

#### A5. Four box guns and one buildable
`winter_weapons.py` is a copy of `food_weapons.py` with one PREFIX and its own 16-colour palette (S5). The box hook is a text_swap of `GetSubStr(w.name, 0, 5) == "food_"` to `"yule_"` in Map 4's copy (`zm_battlefront_outbreak.gsc:1323-1336`). Credit Skye's T5 pack (`food_weapons.py:15-16`).

| Gun | Template | Shape | Cost | Core? |
|---|---|---|---|---|
| CANDY-CANE CARBINE (`yule_candycane`) | rifle (T5 Galil) | red and white striped barrel whose crook bends back as a carry handle; peppermint-disc magazine | 1500 | yes |
| SLEIGH-BELL PISTOL (`yule_bellpistol`) | pistol (CZ75) | three gold bells with slits, dark wood grip, holly sprig | 700 | yes |
| ICICLE LONGSHOT (`yule_icicle`) | sniper (T6 DSR-50) | long pale-blue tapering icicle barrel, sledge-runner stock | 2000 | yes; wonder row `hit_slow_s 2` [U: custom-gun wonder rows untested] |
| YULE-LOG CANNON (`yule_logcannon`) | lmg (HK21) | birch-log barrel, holly and berries, ember-red muzzle ring | 2500 | stretch |

**Buildable: SNOWDRIFT BELLOWS** (the stock Thundergun as a snow-blowing bellows; upgraded "THE GREAT DRIFT"). Neither name uses the "Winter's ___" pattern or the word "howl", so it stays clear of COD's Winter's Howl (see B12 and Section 5). It runs on `outbreak_gravy_build.gsc` with `map4\sheets\gravy_build.json`. Mustafar already uses that route.
- **Effect:** core is `hit_slow_s 2` on its wonder row, which needs no effect holders. The freeze (`freeze_hits 2, freeze_s 2`, root `outbreak_wonder_weapons.gsc:55-66`) comes only if a Dec 3 test shows the Thundergun's scripted blast reaches `food_hit` [U]. With freeze on, add a cap of about 12 active `ice_block` models (`:100-107`) so one blast cannot flood entities.

| Part | Where (Map 3 coordinates reused) |
|---|---|
| Frost Crystal | Ice Cellar (-1664, -1152), behind the quest door |
| Bellows Leather | Toymaker's Workshop (1728, 1600) |
| Iron Nozzle | Sleigh Barn (3712, 0) |
| Bench | Bakehouse west wall (-2024, 1320, yaw 90, `zm_harvest_bench`) |

Part models come from `make_winter_props.py` (a copy of `make_autumn_props.py`, writing to Map 4's GDT). The HUD still shows "Thundergun", the stock base-game name.

**Quest buildables reworded** (dict pattern `map3_harvest_rooms.py:442-556`):
- **WARMING PAN** (the Shock Defibrillator; ids kept). Parts: Copper Pan (Toymaker's 1700, 1500), Ash Handle (Pond 2600, -600), Hearth Embers (Wharf -600, -1900). Table in the Square (-300, -700), refill in the Guild Hall.
- **SLEDGE SHIELD:** Sledge Boards, Iron Runner, Leather Straps.
- Repaint two card groups with `make_inventory_tiles.ps1` (a `-Yule` branch like `-Harvest` at `:62`). Rename them with a backreference swap to `zm_yule_inv_\1_\2`, and text_swap the `zm_harvest_inv_` prefix (`outbreak_buildables.gsc:365`).

**Stock wonder rows** (`wonder_weapons.json`, same ids, `force_repulsor` kept): Tesla -> AURORA COIL, Ray Gun -> STAR-TOPPER RAY, Mark 3 -> NORTH WIND, Blundergat -> PINECONE SCATTERGUN. Credit the t6_blundergat porter, who is still missing from the credits (`proposed\thanksgiving_workshop.md:122`).

#### A6. Perks (3 reskins) and gums (3 holiday)
Perks follow S9.

| New name | Reskins (id) | Effect (unchanged code) |
|---|---|---|
| PEPPERMINT DASH | `gravy_train` (Stamin-Up based) | run 1.1x, endless sprint |
| FIRESIDE COCOA | `stuffing_stout` (Juggernog based) | the first hit every 10 s does no damage |
| HOLLYBERRY COOLER | `cranberry_cooler` | a kill slows zombies within 150 to a walk (8 s cooldown) |

Gums use the three village slots, which the S1 alias turns on (`outbreak_gums.gsc:132-135`). Icons are a backreference swap to `zm_yule_gum_\1` plus a text_swap of `"zm_harvest_gum_"` (`:124`).

| Gum | Slot | Effect | Code |
|---|---|---|---|
| SNOW DAY | `cold_sweat` | every zombie within 450 walks for 30 s | `food_coma()` as it is |
| PASS THE PUDDING | `field_medic` | every standing teammate gets 500 points and a full gun | `pass_the_plate()` as it is |
| SECRET SANTA | `dark_side_deal` | a random other standing player gets 1000 points and a full gun, and the chewer gets 250. Solo: a random stock power-up drops at your feet (`specific_powerup_drop`). | new chew branch, about 1 h [U]; fallback: Harvest's double-points gum renamed |

#### A7. Easter egg: "The Longest Night" (20 steps, 4 phases of 5)
Map 1's rows in Map 1's order, with the numbering fields re-set as in the S12 row re-set table (`step`, `phase`, `phase_name`, `checkpoint`, `label`). Without that re-set the HUD would show 5 phases and checkpoints at 4/8/12/16. Spots come from Map 3's EGG dict. `q04b` and `q14` get `built=false` (no `needs_item` chain uses them; q14 keeps its `room` for the self-test). Checkpoints at 5 (q04e), 10 (q09), 15 (q15) and 20 (q20). Phase names: Lantern Light, Something New, The Peal, The Yule Cat. No NEW kinds.

| # | Phase | Step (box title) | Kind (row) | Where / item |
|---|---|---|---|---|
| 1 | Lantern Light | LIGHT THE MARKET | power (q01) | Guild Hall switch |
| 2 | Lantern Light | FIND THE WATCHMAN'S LOGBOOK | pickup (q02) | Wharf (300, -1700) |
| 3 | Lantern Light | READ THE LOGBOOK | hold_use (q03) | Square table; gives the Cellar Key: "The Candle-Beggar hid the wicks and froze the cellar." |
| 4 | Lantern Light | UNLOCK THE ICE CELLAR | open_door (q04) | quest door `quest_cellar_open` (S10) |
| 5 | Lantern Light | RECOVER THE THREE WICKS | pickup x3 (q04c/d/e) | Watch House spots. **Checkpoint** |
| 6 | Something New | SHEAR THE FROST-WOOL | kill_sample (q05, `death_trooper_zombie` in the snowman body) | Ice Cellar; skein 1 |
| 7 | Something New | A SECOND SKEIN | kill_sample (q06, Nutcracker) | `player_room` fields (Pond) |
| 8 | Something New | A THIRD SKEIN | kill_sample (q07, officer, Nutcracker body) | `player_room` palisade (Lantern Walk); `wait_for_sample` supports it (root `zm_blackwing_quest.gsc:996-1001`) |
| 9 | Something New | SPIN THE WOOL | hold_use (q08) | Toymaker's spinning wheel (about 1900, 1800 [U]) |
| 10 | Something New | GATHER THE WARMING-PAN PARTS | defib_parts (q09) | Toymaker's, Pond, Wharf. **Checkpoint** |
| 11 | The Peal | BUILD THE WARMING PAN | defib_built (q10) | Square table |
| 12 | The Peal | LIGHT THE CHESTNUT BRAZIERS | bacta_restart (q11) | 3 braziers within 90 s (gen_map HARVEST spots) |
| 13 | The Peal | KNIT THE NEW MITTENS | defend (q12) | hold the Bakehouse 90 s; gives the mittens (q12's `cure_base`); reward points and a Max Ammo through `finish_step`'s reward fields |
| 14 | The Peal | OPEN THE SLEIGH BARN | door_flag (q13, `enter_barn`) | buy the door |
| 15 | The Peal | RING THE PEAL | multi_hold (q15) | 3 bell ropes in the barn; gives the Peal's Blessing. **Checkpoint** |
| 16 | The Yule Cat | SURVIVE THE LONGEST NIGHT | survive_round (q16) | one full round |
| 17 | The Yule Cat | WRAP THE GIFT OF WARMTH | hold_use (q17) | Bakehouse table; needs the mittens (q17's `needs_item` is only `cure_base`). The Peal's Blessing from step 15 is story text: no row checks it. |
| 18 | The Yule Cat | CARRY THE GIFT TO THE BARN | carry (q18) | to the Sleigh Barn |
| 19 | The Yule Cat | LAY THE GIFT BENEATH THE BARN FIR | hold_use (`q19_call_director`) + boss_waves (q19b, labelled 19.5) | squad vote, then 6 waves |
| 20 | The Yule Cat | FACE THE YULE CAT | boss (`q20_defeat_director`) | "BRINDLEMERE IS SAFE - MERRY CHRISTMAS". **Checkpoint** |

- `hv()`-worded kinds get phrase pairs: "vent valves" -> "bell ropes", "THE ROTTEN FEAST" -> "THE LONGEST NIGHT", "bread ovens" -> "chestnut braziers", and "STATION CLEARED" / "VILLAGE SAVED" -> "MARKET SAVED".
- **Stretch:** an `ordered` flag in `wait_for_valves` (root `zm_blackwing_quest.gsc:645-663`) so the ropes must ring low, mid, high, each with its own synthesized pitch. A wrong order resets the peal. That is NEW code, 1-1.5 h. [U: check no Treyarch Easter egg uses an ordered bell peal.]

#### A8. Three holiday power-ups

| Power-up | Effect | Built on | Core? |
|---|---|---|---|
| **MIDNIGHT BELLS** | stock Nuke | `powerups_sw.json` rename plus a synthesized church-bell `alias` | yes |
| **CHRISTMAS STOCKING** | stock free perk | rename plus a synthesized sleigh-bell alias | yes |
| **WHITEOUT** (new) | freezes the 10 nearest round zombies within 900 for 6 s; skips the boss body, escorts and wave bosses | Feature 3 `reg()` / `give()` (`proposed\scripts\zm\outbreak_powerups_new.gsc:52-158`) plus the `.csc` name list; `food_slow` and `ice_block` | stretch (needs Feature 3 merged); core stand-in: BOXING DAY SALE (fire sale rename) |

Other renames: FULL SACK (max ammo), CLEAN SWEEP (insta-kill), DOUBLE TIDINGS (double points), HOLLY HAILSTORM (death machine), CANDLELIGHT SALE (bonfire sale), GRANDMOTHER'S RECIPE (perk upgrade), EXTRA PLACE AT TABLE (perk slot), SHARPENED SKATES (Pack-a-Punch upgrade). Carpenter: S16.

#### A9. EVENT MODES: YULETIDE (menu value 3, mode id `yuletide`, January patch per S13)
A copy of `outbreak_feast.gsc`. Rules:
- **Goodwill meter:** kill +1, knife kill +3. Goal 50 + 10 per player [U].
- **Blizzard Round:** every 6th round counts double.
- **Gift-Giving** (meter full): everyone gets 1000 points and full health, and a Max Ammo drops by a random standing player.
- **Giver's Bonus** (round end): the top killer gets 500, and a random other standing player gets 1000 "from them". Solo: the top killer gets 1000.
- **Carollers** (round end): if 75% of standing players are within 700 of the group centre, everyone gets +250.
- **Warm Welcome:** a revive gives both players +500.

Hooks reused: `REGISTER_SYSTEM_EX`, `is_on()` through `outbreak_directed::mode()`, `register_zombie_death_event_callback`, `start_of_round` / `end_of_round`, `player_revived`, `zm_score::add_to_player_score`, `zm_powerups::specific_powerup_drop`, and the slot-restart guard (`outbreak_feast.gsc:49`). No numbers in banners.

#### A10. Music and sound
- **Kevin MacLeod (incompetech.com, CC BY 4.0).** Credit in the `song.json:60` format, in `docs\workshop_credits.txt` and on the Workshop page. Titles we are confident exist: "Village Consort" (market band), "Frost Waltz" (menu and ending), "Midnight Tale" (eerie piano), "Ghost Story" (ambient), "Darkling" and "Volatile Reaction" (already licensed). Carol recordings, all [U] (check incompetech's holiday list): "Jingle Bells", "We Wish You a Merry Christmas", "Deck the Halls B", "Jolly Old St Nicholas".
- **Fallback for any [U] carol:** our own synthesized arrangement of the traditional tune ("Deck the Halls" and "We Wish You a Merry Christmas" are public-domain tunes) in the `make_jingles.py` style.
- **Secular carols only.** "Silent Night" is out.
- **Relay song:** one carol on three lantern relays (Square, Guild Hall, Lantern Walk). Its alias must not match `zmb_outbreak_song(_\w+)?` (`map3 zone_strip.json:6-7`).
- **Jukebox:** leave the shared space jukebox off this map [U: whether it is placed].
- **Effects:** synthesized church-bell toll and sleigh-bell shake (power-ups, step 15), the existing original boss-wave siren, West-pack ice break (credited), and a stock fire loop in roofed rooms [U].
- **Voices:** 15 Windows-TTS lines with prefix `vox_yl_` for the Night Watchman, the Baker, Old Gran and the Bell-ringer, spread over the existing `voices.json` events. Map 4's drop rule is `zmb_outbreak_vox_(?!yl_)\w+`. Map 3's rule already drops `yl_` lines. TTS licence for game use [U].

#### A11. Reuse and effort (core plan)

| # | Part | Thanksgiving code or tool reused | Hours |
|---|---|---|---|
| 1 | Map tool fork: names, materials, lights, quest-door column, settings, perk spots, station names | `map3_harvest_rooms.py` whole (`:24-48, 102-124, 563-580, 593-627`) | 2.5 |
| 2 | .map build: HARVEST flag, fog branch, snow and ice materials [U], 2 gen_map passes, lighting rounds | `gen_map.py:20, 930-933, 1065, 1577` | 4 |
| 3 | Alias and word sweep, deploy.py entries, drops (S1, S2, S5, S6) | `map3\zone_strip.json`; `deploy.py:29, 152, 188-193, 367` | 8 |
| 4 | Companion mod and lobby words (S7) | `outbreak_anymap.gsc:25`; `outbreak_menu_data.lua:652-659, 3041`; `sync_menu_hv.py` | 3 |
| 5 | Stock crew (S3); big-lobby row (S8) | Harvest's Job 3 row | 1 |
| 6 | Four enemy bodies, fitting, look rows, swarm row | `make_food_zombies.py`; `fit_character.py`; food_swarm | 5.5 |
| 7 | `own_look_prefix` plus a Harvest regression run (S4) | `outbreak_zombie_look.gsc:349-353` | 1.5 |
| 8 | Yule Cat model, director and wave sheets, weak spot | `great_turkey()`; giant puppet; `director_boss.json` | 4 |
| 9 | Three box guns, fit passes, own weapon rows (S5) | `food_weapons.py`; T5 templates | 5.5 |
| 10 | Snowdrift Bellows, Warming Pan and shield words, two card groups | `outbreak_gravy_build.gsc`; `make_autumn_props.py`; `make_inventory_tiles.ps1:62` | 3.5 |
| 11 | Perks (S9) | perk rows; `outbreak_custom_perks.gsc:1392` | 1.5 |
| 12 | Gums: 2 as they are, Secret Santa branch, icon renames | `outbreak_gums.gsc:116-135` | 2 |
| 13 | Power-ups: renames and two bell aliases (S16) | `powerups_sw.json`; `make_jingles.py` | 1 |
| 14 | Easter egg sheet, titles, ending words, S12 row re-set (0.5), playthrough self-test | quest engine; Map 3 EGG dict; `gen_quest_titles.py` | 4.5 |
| 15 | Waves, cutscenes, opening, trials, tutorial words | Map 3 reword blocks (`map3_harvest_rooms.py:216-306`) | 1 |
| 16 | Voices, bells, relay song, credits | `make_harvest_voices.ps1`; `make_jingles.py`; `song.json` | 2.5 |
| 17 | Dressing: one procedural fir tree plus stock props | `_DRESS` auto-placer | 1 |
| 18 | Workshop item and page with its own credits | `map3_workshop.py:20-28` (rewrite the credits) | 1 |
| 19 | Tests: room photos, spawns, link clean, size, solo and 4-player Easter egg runs, Harvest regression, leftover-word gate | self-tests | 6.5 |
| | **Total (core)** | | **59.5 [U]** |

- **Stretch, in order, only if ahead:** mirror (1.5), Bell Ringer body (1.2), soft enemy-shot sounds (1; see A12), Bauble Gunner body (1.2), ordered peal (1.5), Yule-Log Cannon (1.25), WHITEOUT (2). YULETIDE goes in the January patch.
- **Cut list, decided on Dec 12.** Re-forecast the total that day. If it is above 60 h, take these cuts in order until it is 60 h or less: Secret Santa -> the renamed double-points gum (-1), Icicle Longshot (-1.5), shield off on this map so one card group fewer (-1), stock fog instead of a branch (-0.5), Gift-Box Crawler body cut so the swarm and the Midnight Rush wear the Gingerbread body (-1.25), the Thanksgiving perk badge art kept (S9's fallback, -1), voices cut from 15 lines to 6 (-0.5). The full list frees **6.75 h** [U], so even the 66.5 h high end in Section 3 comes back to 59.75 h.

#### A12. Top risks

| Risk | Mitigation |
|---|---|
| **IP: snowman reads as Frosty or Olaf; gingerbread as Gingy.** | No top hat, pipe, button nose, twig hair or buck tooth. Gingerbread with icing swirls, no gumdrop buttons, no candy cane. No reindeer, no Santa model, no elves. |
| **IP: Yule Cat sources.** The folklore is public domain. Jóhannes úr Kötlum's 1932 poem is protected in Iceland until the end of 2042 [U: term]. Björk's 1987 song setting is protected too. | Use the idea only. Never quote either. Use our own words and shapes. At most one Yule Lad name ("Candle-Beggar") as quest text. |
| **IP: Nutcracker.** | A generic folk soldier only. No ballet or film designs and no Mouse King. |
| **COD overlap.** Stock "Thundergun" and "Ray Gun" HUD names; COD holiday events. | Accept stock names as the base game. [U: check Call of Duty holiday events for a Yule-cat or nutcracker enemy, and the Workshop for the title, before Dec 1.] |
| **Family-friendliness.** | The Cat steals warmth and flees. No alcohol names (FIRESIDE COCOA replaces "stout"). The chapel became the Watch House, so there is no combat in a church. Secular carols only. Enemy shots are invisible `pistol_standard` MagicBullet rounds (`director_boss.json:96`) that sound like gunfire. Stretch fix: a chime or ice-crack alias plus `effect_burst` in `blaster_shot` (`outbreak_enemies.gsc:617-631`). |
| **Word leaks** (Star Wars or Thanksgiving). | S2 phrase-only pairs, the release grep and the quoted-id diff. |
| **Shared-code edits** (S4 `dress()`, S9 badge field, Secret Santa). | `IsDefined` guards, plus a Harvest regression run in the test block. |
| **Strings and materials.** | Replace, don't add. Measure distinct-string bytes on the deployed `_tuning.gsc`. Renames only for cards, icons and badges. |
| **Entities.** | The Cat adds 1 body and 1 weak-spot holder. The Snowdrift Bellows freeze is capped or off. WHITEOUT is capped at 10. |
| **Giant hitbox.** | Scale 1.8, the weak-spot glow and the opening-line hint (S14). |
| **Déjà vu** ("Harvest with snow"). | New dressing, a fir-tree landmark, the quest door and a new story. The optional mirror is the owner's call. |
| **Schedule.** | Fork only after Thanksgiving's final build (about Nov 26). The cut list is decided on Dec 12. |

---

### 2.2 Theme B: Wound Up (toy workshop)

**Story.** It is the last night before the sleighs fly, at the Northlight Toyworks. Frost got into the Great Mainspring, and every toy on the line was wound the wrong way. Only the night shift is left: Foreman Ida Quill on the speaking tube, Old Pell the boiler-man and Tinker Rook of the paint shop. Santa is never shown or named. The off-screen head of the works is "the Toymaster". There are no elves, no reindeer and no Krampus.

**What review changed.**
- "Polar" is dropped because it is close to *The Polar Express*.
- The Clockwork Sentry loses its accordion arms, claw hands and antenna ball (too close to famous film robots).
- The blocks get no studs.
- Two new loop doors, so the Rampart and the west side are no longer dead ends.
- The boss is at scale 1.8 with attack range 140.
- The Easter egg follows Map 1's order, and the golden keys now pay off.
- Names no longer collide.
- NIGHT SHIFT goes to value 3, and its quota now scales with the round.

#### B1. Map name
- **Title:** *Wound Up*, subtitle "Night Shift at the Northlight Toyworks". [U: name search on "Wound Up" and "Northlight Toyworks".]
- **Map id:** `zm_wound_up`. Prefixes: models `zm_toy_`, box guns `toy_`, voices `vox_pt_`.

#### B2. Areas and doors (10 areas, 12 doorway rooms)
Checked by hand: every edge sits on the 64 grid, every gap is 128, every doorway is 256x128, and every slab edge sits where the slab code expects (`map3_harvest_rooms.py:88-93`).

| id | Display name | Sky | Size class | Zone | Role | Doors |
|---|---|---|---|---|---|---|
| courtyard | Lantern Courtyard | open | XL 2048x2048 (start) | start_zone | spawns, gum machine, Rewinder table, box | -> assembly, sledyard, wrapping, letters |
| assembly | Assembly Line Hall | roofed 384 | L 2048x1152 | assembly_zone | foreman's desk, box | -> testing, paint (quest), rampart |
| wrapping | Wrapping & Ribbon Room | roofed 320 | L 1280x2048 | wrapping_zone | Tinker's Bench (Flurry Crank build), box | -> hangar, testing (loop) |
| hangar | Sleigh Hangar | roofed 448 | L 1536x2048 | hangar_zone | boss arena (floor z 0), lead sleigh, Great Mainspring | from wrapping |
| letters | Letter Sorting Room | roofed 320 | M 1152x1280 | letters_zone | Foreman's Ledger, Rewinder part, box | -> boiler |
| boiler | Boiler Cellar | roofed 256 | M 1152x1152 | boiler_zone | power valve (`power_switch_spot`), Bellows part, boiler-lamp defend | from letters and sledyard (loop) |
| sledyard | Sled Launch Yard | open | L 2048x1152 | sledyard_zone | Rewinder part, wall guns | -> boiler (loop) |
| paint | Paint & Varnish Shop | roofed 320 | M 1152x1152 | paint_zone | quest-locked room, kill sample 1 | from assembly (quest door) |
| testing | Toy Testing Floor | roofed 320 | M 1280x1152 | testing_zone | Pack-a-Punch, Golden Key 1, Globe Drum part | -> rampart (loop) |
| rampart | Icicle Rampart | open | corridor 4736x384 | rampart_zone | Golden Key 3, Brass Crank part | from assembly and testing |

```python
SNOW = "<stock snow ground [U]>"
AREAS = [  # id, x0, y0, x1, y1, ceiling, open_sky, floor, wall, zone, name, light
 ("courtyard", -1024,-1024, 1024, 1024, 256, True,  SNOW,   FENCE,   "start_zone",    "Lantern Courtyard",      "0.85 0.9 1"),
 ("assembly",  -1024, 1152, 1024, 2304, 384, False, PLANKS, PLASTER, "assembly_zone", "Assembly Line Hall",     "1 0.75 0.45"),
 ("wrapping",   1152,-1024, 2432, 1024, 320, False, PLANKS, PLASTER, "wrapping_zone", "Wrapping & Ribbon Room", "1 0.8 0.6"),
 ("hangar",     2560,-1024, 4096, 1024, 448, False, PLANKS, TEAK,    "hangar_zone",   "Sleigh Hangar",          "0.95 0.85 0.7"),
 ("letters",   -2304, -640,-1152,  640, 320, False, PLANKS, PLASTER, "letters_zone",  "Letter Sorting Room",    "1 0.85 0.6"),
 ("boiler",    -2304,-1920,-1152, -768, 256, False, DIRT,   LOGS,    "boiler_zone",   "Boiler Cellar",          "1 0.45 0.2"),
 ("sledyard",  -1024,-2304, 1024,-1152, 256, True,  SNOW,   FENCE,   "sledyard_zone", "Sled Launch Yard",       "0.8 0.85 1"),
 ("paint",     -2304, 1152,-1152, 2304, 320, False, PLANKS, PLASTER, "paint_zone",    "Paint & Varnish Shop",   "1 0.7 0.4"),
 ("testing",    1152, 1152, 2432, 2304, 320, False, PLANKS, LOGS,    "testing_zone",  "Toy Testing Floor",      "1 0.8 0.5"),
 ("rampart",   -2304, 2432, 2432, 2816, 256, True,  SNOW,   FENCE,   "rampart_zone",  "Icicle Rampart",         "0.8 0.9 1"),
]
DOORWAYS = [  # id, from, to, cost, doorway box; open_flag = "enter_" + id[5:] (S10)
 ("door_assembly",    "courtyard", "assembly",  750, (-128, 1024,  128, 1152)),
 ("door_sledyard",    "courtyard", "sledyard",  750, (-128,-1152,  128,-1024)),
 ("door_wrapping",    "courtyard", "wrapping", 1000, (1024, -128, 1152,  128)),
 ("door_letters",     "courtyard", "letters",  1000, (-1152,-128,-1024,  128)),
 ("door_boiler",      "letters",   "boiler",   1000, (-1856,-768,-1600, -640)),
 ("door_boiler_yard", "sledyard",  "boiler",   1000, (-1152,-1664,-1024,-1408)),  # new west loop
 ("door_testing",     "assembly",  "testing",  1250, (1024, 1600, 1152, 1856)),
 ("door_testing_b",   "wrapping",  "testing",  1250, (1664, 1024, 1920, 1152)),   # own flag enter_testing_b
 ("door_paint",       "assembly",  "paint",  999999, (-1152,1600,-1024, 1856)),   # quest_locked, "quest_paint_open"
 ("door_rampart",     "assembly",  "rampart",  1250, (-128, 2304,  128, 2432)),
 ("door_rampart_b",   "testing",   "rampart",  1250, (1664, 2304, 1920, 2432)),   # new: Rampart has two exits
 ("door_hangar",      "wrapping",  "hangar",   1500, (2432, -128, 2560,  128)),
]
```

- `box_spot_rooms` = courtyard, assembly, wrapping, letters, testing, boiler (30 fake entities).
- About 20 north-wall perk spots, never more spots than custom perks (`map3_harvest_rooms.py:580`; `gen_map.py:969-970`).
- No barricade windows.
- **Every spot is new** (EGG, parts, perks, shots), because the room ids differ from Harvest's.
- gen_map's HARVEST bacta spots (`gen_map.py:929-933`) sit in Harvest coordinates, so step 12 needs a `map_settings` spot list read by gen_map (0.75 h [U]).
- Check whether the Map 1 fallback puts a ceiling vent in the open-sky start room (`gen_map.py:905-916`) [U].

#### B3. Six enemy kinds
`make_toy_zombies.py` (Mesh, limbs, png and texel copied). One 16-colour palette: tin_red, tin_blue, gold_braid, tin_silver, paint_white, paint_black, face_peach, cheek_rose, peg_wood, dress_rose, trim_green, ginger, ginger_dark, icing, block_yellow, block_blue. Texels: brushed tin with rivets, wood grain, baked speckle, gloss lacquer, block bevel. Same body rules as A3.

| Kind | Shapes | Role (ids kept) | In play | Core? |
|---|---|---|---|---|
| **Tin Drummer** | tube torso r 11 with gold bands, white cross-belts, tall shako with a plume, peach head, small hip drum (y 30-42) | round zombie; look of `death_trooper_zombie` | **a cosmetic variant of the round zombie**: same health, speed and attacks (random pick from the look list, `outbreak_zombie_look.gsc:350-353`). Its one play role is the same body dressing `death_trooper_zombie`, the glowing kill-sample target at step 6. | yes |
| **Peg Doll** | capsule body, sphere head, hair cap, peg arms and legs, painted smile | round zombie | **a cosmetic variant of the round zombie**: same health, speed and attacks; it only varies the horde's look. Never cracked, never a crawler. | yes |
| **Nutcracker Guard** | tall coat tube with braid bands, tall hat, square jaw (`seg=4`), beard, lever on the back (pinned) | `shock_trooper_zombie` and, in core, `officer_zombie` | front armour, charge and slam; both phase-2 escorts | yes |
| **Block Crawler** | three stacked plain wooden cubes (`seg=4`) with bevels and single painted letters or shapes; **no studs** | `food_swarm` row; OVERWOUND special round | "A toy box spilled!" crawlers from round 3 | yes |
| **Gingerbread Lumberer** | flat cookie ellipsoids, icing edges, icing-swirl buttons, stubby limbs | round zombie | goofy, no fangs | stretch |
| **Clockwork Sentry** | box torso and head, two glass eyes, **plain tube arms with mitten hands**, wind-up key and chest panel (pinned); no antenna ball, no accordion arms, no claws | `super_battle_droid` | 3-shot burst; drops "a spare spring" | stretch (core: wears the Drummer) |

The special round row `security_droid` is reworded "SPECIAL ROUND - OVERWOUND: every toy is wound to the top". With S4 its spawns all wear the Block Crawler body, and it plays a music-box wind-down as each one falls.

#### B4. Boss: Old Mainspring, the parade automaton
- **Body** `zm_toy_mainspring` (`great_turkey()` pattern, 16 colours: mainspring_red, red_dark, brass, brass_dark, steel, steel_dark, rivet, paint_white, paint_black, face_peach, cheek_rose, plume_blue, plume_white, eye_glass, frost, boot_gold).
- **Build:** a drum-barrel torso (`bone_j_spinelower`), a chest plate and a big brass winding key (`bone_j_spine4`), a domed helmet with a plume fan (`bone_j_head`, using the turkey's tail-fan loop), long arms with drum-mallet hands, and cylinder legs with **bright gold boots**: the natural target, because the hitbox is low. No cymbals.
- **Sheet values:** `body_scale` 1.8, `body_anim_rate` 0.55, `body_attack_range` 140, `arena_room` hangar. Weak spot glow per S14. Opening line: "OLD MAINSPRING: Wound tight. Wound wrong. Wound forever." The hint line reads "Aim for the boots!"
- **Phases:** Parade Step (+4 toys every 25 s, 3-shot burst), Locked Gears (shielded while the two Nutcracker escorts live), Overwound (sprint, shockwave, endless top-up). Hazard strips are "Hot Rivet Lines" (stock fire). Infection field off.
- **Death:** the stock fall. Its key stops turning.
- **Waves** (S15): The Drum Corps, The Nutcracker Watch, The Night Sentries, The Spare-Parts Pair, The Parade Marshal, The Rocking Charger. Banner "THE HANGAR FALLS QUIET".

#### B5. Four guns (three from the box, one built) and one buildable
**How they count.** The four guns are THE NUTCRACKER, the CORK-POP SCATTERGUN, the PEPPERMINT CARBINE (stretch) and the **FLURRY CRANK, which is gun 4**: it is assembled at the Tinker's Bench and never sits in the box. The map's **one buildable is The Rewinder** (the Shock Defibrillator reskin, below). So the core has three of the four guns: two box guns and the Flurry Crank.

`toy_weapons.py` (S5). Box hook: a Map 4 text_swap of the `food_` test to `GetSubStr(w.name, 0, 4) == "toy_" && !IsSubStr(w.name, "flurry")`. That keeps the built gun out of the box whatever order setup runs in (`outbreak_gravy_build.gsc:47-50`).

| Gun (upgraded) | Template | Shapes | Where | Core? |
|---|---|---|---|---|
| THE NUTCRACKER (GILDED) | pistol (CZ75) | tall black-hat slide with a gold band, blue coat frame, red lever grip | box | yes |
| CORK-POP SCATTERGUN (CORK-POP CANNON) | shotgun (SPAS-12) | fat wooden pop-gun barrel, brass ring, cork in the muzzle, plunger rod | box | yes |
| PEPPERMINT CARBINE (POLISHED) | rifle (Galil) | striped barrel, crook stock, tin box magazine | box | stretch |
| **FLURRY CRANK (BLIZZARD CRANK)** | lmg (HK21) | tin drum, glass snow-globe hopper, side crank, flared horn barrel | **built only** | yes |

- **FLURRY CRANK effect, sheet only:** `hit_slow_s 2`, `freeze_hits 4`, `freeze_s 3`; upgraded `freeze_hits 3`. This is Mustafar's freeze path, proven on a bullet gun (root `outbreak_wonder_weapons.gsc:55-66`). It uses the West-pack ice FX (credited), with the ice_block cap from A5.
- **Build parts** (`outbreak_gravy_build.gsc`, new `gravy_build.json`): Glass Globe Drum (Toy Testing Floor), Leather Bellows (Boiler Cellar), Brass Crank Handle (Icicle Rampart). The bench is the Tinker's Bench in the Wrapping Room (reuses `zm_harvest_bench`).
- **Required quest reskins:**
  - **The Rewinder** (Shock Defibrillator; the map's one buildable): Brass Key Head (Letters), Spring Barrel (Sled Yard), Ratchet Handle (Testing).
  - **Toy-Chest Shield:** off on this map, which saves a card group.
- Stock wonder weapons stay out of the box, so their HUD names never show.

#### B6. Perks and gums (S9)

| New name | Reskins | Effect |
|---|---|---|
| TIN SOLDIER TONIC | `stuffing_stout` (Juggernog based) | first hit every 10 s does no damage |
| SLEIGH RUNNER SODA | `gravy_train` (Stamin-Up based) | 1.1x speed, endless sprint |
| SLOW-WIND SELTZER | `cranberry_cooler` | a kill slows zombies within 150 |

| Gum | Slot | Effect | Code |
|---|---|---|---|
| WIND-DOWN | `cold_sweat` | round toys within 450 walk for 30 s | `food_coma()` |
| GIFT EXCHANGE | `field_medic` | every standing player gets +500 and a full held gun | `pass_the_plate()` |
| SPARE KEY | `dark_side_deal` | for 120 s, the first time you go down you are wound back up after 2 s | new branch reusing Wishbone Tonic's `auto_revive` loop (`outbreak_perk_effects.gsc:1379-1405`), 1 h [U]; core fallback: the double-points gum renamed |

#### B7. Easter egg: "The Wrong Winding" (Map 1 order, S12)
Rows set up as in A7 and the S12 row re-set table: `q04b_security_console` (hold_use, step 4.2) and `q14_cross_deck` (all_in_room, step 14) get `built=false`, so neither runs as an extra step. The numbering fields are re-set, giving checkpoints at 5 (q04e), 10 (q09), 15 (q15) and 20 (q20). Phase names: Lights On, Frost Springs, The Mending, Last Sleigh Out.

| # | Phase | Step | Kind (row) | Where |
|---|---|---|---|---|
| 1 | Lights On | STOKE THE GREAT BOILER | power (q01) | Boiler Cellar valve |
| 2 | Lights On | FIND THE FOREMAN'S LEDGER | pickup (q02) | Letter Sorting Room |
| 3 | Lights On | READ THE LEDGER | hold_use (q03) | Assembly desk; gives the Paint Shop Key |
| 4 | Lights On | UNLOCK THE PAINT SHOP | open_door (q04) | `quest_paint_open` |
| 5 | Lights On | FIND THE THREE GOLDEN KEYS | pickup x3 (q04c/d/e) | Testing, Wrapping, Rampart. **Checkpoint** |
| 6 | Frost Springs | CATCH A FROST SPRING | kill_sample (q05, death_trooper in the Drummer body) | Paint Shop |
| 7 | Frost Springs | A SECOND SPRING | kill_sample (q06, Nutcracker) | `player_room` boiler |
| 8 | Frost Springs | A THIRD SPRING | kill_sample (q07, officer, Nutcracker body) | `player_room` sledyard |
| 9 | Frost Springs | SET THE SPRINGS ON THE TINKER'S BENCH | hold_use (q08) | Wrapping Room |
| 10 | Frost Springs | FIND THE REWINDER PARTS | defib_parts (q09) | Letters, Sled Yard, Testing. **Checkpoint** |
| 11 | The Mending | BUILD THE REWINDER | defib_built (q10) | Courtyard table |
| 12 | The Mending | RE-LIGHT THE BOILER LAMPS | bacta_restart (q11) | 3 lamps within 90 s; spots from the B2 data route |
| 13 | The Mending | KEEP THE BOILER LIT | defend (q12) | hold the Boiler Cellar 90 s; gives Lamp Oil |
| 14 | The Mending | OPEN THE SLEIGH HANGAR | door_flag (q13, `enter_hangar`) | buy the door |
| 15 | The Mending | TURN THE THREE GOLDEN KEYS | multi_hold (q15) | keyholes on the Great Mainspring in the hangar; needs the keys [U: `needs_item` on multi_hold]. **Checkpoint** |
| 16 | Last Sleigh Out | SURVIVE THE LONG NIGHT | survive_round (q16) | one full round |
| 17 | Last Sleigh Out | FILL THE HEARTH LANTERN | hold_use (q17) | Boiler Cellar; needs the Lamp Oil |
| 18 | Last Sleigh Out | CARRY THE LANTERN TO THE HANGAR | carry (q18) | Boiler to Hangar |
| 19 | Last Sleigh Out | HANG IT ON THE LEAD SLEIGH | hold_use (`q19_call_director`) + boss_waves (19.5) | vote, then 6 waves |
| 20 | Last Sleigh Out | STOP OLD MAINSPRING | boss (`q20_defeat_director`) | "THE TOYWORKS IS SAFE - THE SLEIGHS FLY TONIGHT". **Checkpoint** |

Ending captions are our own: "Old Mainspring winds down." "Down the line, every toy stands still, waiting for a careful hand." "The sleighs fly on time. Happy holidays from the night shift."

#### B8. Three holiday power-ups

| Power-up | Effect | Built on | Core? |
|---|---|---|---|
| STOCKING TREAT | free perk | stock `free_perk` rename | yes |
| BOXING DAY | box costs 10 for the stock time | stock `fire_sale` rename | yes |
| SNOW DAY (new) | every round toy freezes 6 s; ice FX on the 12 nearest only; skips the boss body, escorts, wave bosses and swarm crawlers; not dropped while the arena is sealed | Feature 3 pattern + `food_slow(6, 0.02)` + `ice_block()` | stretch; core stand-in: SLEIGH-BELL BLAST (nuke rename) |

Other renames: SUPPLY SACK, UNWOUND (insta-kill), DOUBLE WAGES, TOY DRUM ROLL (death machine), YULE LOG SALE, TUNE-UP, EXTRA STOCKING, FRESH COAT OF PAINT. Use `alias ""` and never the word "blaster".

#### B9. EVENT MODES: NIGHT SHIFT (value 3, mode id `night_shift`, January patch per S13)
- **Quota:** 60% of the round's zombie total, read at `start_of_round` [U]. A kill counts 1, a knife kill 2, and OVERWOUND rounds count double.
- **Quota met:** everyone standing gets +1000. Odd rounds also give full health. Even rounds drop a Max Ammo by a random standing player. A missed quota costs nothing.
- **HELPING HAND:** a revive gives both players +500.
- **WORKER OF THE NIGHT:** the round's top killer gets +1000.
- Progress lines never carry numbers.
- Same hooks as A9.

#### B10. Music and sound
- **Title and menu:** our own music-box synth of the public-domain carol "God Rest Ye Merry, Gentlemen". The English "Carol of the Bells" lyric arrangement is not public domain, so avoid it.
- **MacLeod (CC BY 4.0, credited):** "In the Hall of the Mountain King" (relay song), "Volatile Reaction" (boss), "Danse Macabre" (OVERWOUND round; several versions exist, which one is [U]), and "Pixel Peeker Polka - slower" and "Sneaky Snitch" for ambience. incompetech lists Pixel Peeker Polka only as "- faster" and "- slower" versions, so the CC-BY credit names "Pixel Peeker Polka - slower" in full. Festive MacLeod titles [U].
- **Voices:** 15 TTS lines, `vox_pt_` (Ida Quill, Old Pell, Tinker Rook). Drop rule `zmb_outbreak_vox_(?!pt_)\w+`.
- **Effects:** ratchet clicks when toys rise, a spring "boing" when a crawler turns, a sleigh-bell shimmer on grabs, a conveyor hum and steam hiss (stock loops [U]), a music-box wind-down at round end, and a factory whistle in place of the siren.

#### B11. Reuse and effort (core plan)

| # | Part | Reused | Hours |
|---|---|---|---|
| 1 | Rooms tool: new AREAS, 12 DOORWAYS, quest and loop flags | `map3_harvest_rooms.py:51-98` | 3 |
| 2 | Every spot new: EGG, parts, perks, shots, fixtures | `map3_harvest_rooms.py:230-253, 442-580` pattern | 2.5 |
| 3 | .map: HARVEST flag, stock fog (no fog branch, as in A's cut list; most rooms are roofed) [U: how it reads in the yards], materials, bacta spot data route, 2 passes, lighting | `gen_map.py:20, 929-933, 1067-1073, 1577` | 4 |
| 4 | Alias and word sweep (S1, S2, S5, S6) | `map3\zone_strip.json`; `deploy.py` | 8 |
| 5 | Companion mod and lobby words (S7) | as A | 3 |
| 6 | Stock crew, big-lobby row (S3, S8) | `player_look ""`; Harvest's Job 3 `big_lobby` row (renamed by the S1 alias) and player_slots overlay | 1 |
| 7 | Four bodies, fitting, swarm and special-round rows | `make_food_zombies.py`; `fit_character.py` | 5.5 |
| 8 | `own_look_prefix` (S4) | `outbreak_zombie_look.gsc:349-353` | 1.5 |
| 9 | Old Mainspring and sheets | `great_turkey()`; giant puppet | 4 |
| 10 | Two box guns + Flurry Crank, fit passes, own rows | `food_weapons.py` | 5.5 |
| 11 | Flurry build sheet, 3 part models, Rewinder words, one card group | `outbreak_gravy_build.gsc`; `make_autumn_props.py`; `make_inventory_tiles.ps1` | 3 |
| 12 | Perks (S9) | perk rows | 1.5 |
| 13 | Gums (Spare Key on its fallback) | `outbreak_gums.gsc` | 1 |
| 14 | Power-up renames (S16) | `powerups_sw.json` | 1 |
| 15 | Easter egg sheet, titles, S12 row re-set (0.5), self-test | quest engine; `gen_quest_titles.py` | 5 |
| 16 | Other words | reword blocks | 1 |
| 17 | Music-box synth, voices, credits | `make_jingles.py`; `make_harvest_voices.ps1` | 2 |
| 18 | Stock props only | `_DRESS` | 0.5 |
| 19 | Workshop item, own credits | `map3_workshop.py` | 1 |
| 20 | Tests, as A | self-tests | 6 |
| | **Total (core)** | | **60 [U]** |

Stretch: Peppermint Carbine, Gingerbread and Clockwork bodies, Spare Key code, SNOW DAY. NIGHT SHIFT goes in January.

#### B12. Top risks

| Risk | Mitigation |
|---|---|
| **IP: crowded "evil toys" trope.** *Krampus* (2015) toys, *Toy Story*, FNAF animatronics, *Klaus*, *Arthur Christmas*, *The Polar Express*, Elf on the Shelf. | No jack-in-the-box, teddy, cymbal monkey, elf or train. Goofy gingerbread. The neutral name "Northlight". [U: name search.] |
| **IP: famous robots** (Robby the Robot, the B9). | The plain Sentry described in B3. |
| **Brand: LEGO.** | No studs and no interlocking-brick proportions. |
| **Brand: Hasbro "Candy Land".** | No Candy Land elements at all. |
| **COD's own motifs:** monkey bomb, teddy bear, "Winter's Howl". | None used. |
| **Family-friendliness.** | Toys "wind down". No cracked dolls, no crawling dolls, no naughty list. Stock blood impacts still show on toys [U: per-map impact FX]. Say so on the Workshop page. |
| **More new work than A:** every spot is new, plus the bacta data route. | The budget has no slack. The cut list is decided on Dec 7. |
| **Arena with a single entrance.** | Check that the hazard strips leave a safe lane. Test with 4-6 players. |
| **Shared code** (S4, S9, the gen_map spot route). | Guards and a Harvest regression run. |

---

### 2.3 Theme C: Sugarplum Hollow (candy town)

**Story.** Sugarplum Hollow is a town of confectioners. Every midwinter they fire the Great Oven to bake the Midwinter Loaf for luck. This year the oven roared for a hundred nights, and the whole batch woke up crumbly, cranky and hungry for sugar. Old Crumbjack, a burnt giant cookie from the bottom of the oven, leads them.

**What review changed.**
- A big candy-decorated midwinter tree, light strings and wreath trim make it read as Christmas.
- A third loop through the Lantern Walk.
- "Jellydrop" becomes "Gumdrop" (close to a UK sweets brand).
- "Crackle" becomes "Popping" (close to Krackel).
- "Batch" and "lantern" are each used for one thing only.
- The bacta spots move out of the quest-locked room.
- The Easter egg follows Map 1's order.
- Boss scale 1.8 with ember-crack legs as the target.
- The owner signs off the Crumbjack silhouette before modelling.
- The stock crew replaces the 1621 villagers.
- The new power-ups and BAKE SALE leave the Dec 25 hours.

#### C1. Map name
- **Title:** *Sugarplum Hollow*. [U: search "Sugarplum Hollow" and "Crumbjack".]
- **Map id:** `zm_sugar_hollow`. Prefixes: models `zm_sugar_`, guns `candy_`, voices `vox_sh_`.

#### C2. Areas and doors (10 areas, 12 doorway rooms)
Checked by hand: 64 grid, 128 gaps, slab edges (`map3_harvest_rooms.py:88-93`). Taffy now runs to y 2048 for the Lantern Walk loop.

| id | Display name | Sky | Size class | Zone | Role | Doors |
|---|---|---|---|---|---|---|
| square | Sugarplum Square | open | XL 2048x2048 (start) | start_zone | spawns, gum machine, box, midwinter tree landmark, sugar lantern 1 | -> bakery, barges, orchard, mill |
| bakery | The Great Oven Bakery | roofed 320 | L 2048x896 | bakery_zone | Pack-a-Punch (x -600), sugar lantern 2 | -> taffy, lanterns |
| taffy | Taffy-Pull Hall | roofed 320 | M 1152x1152 | taffy_zone | Taffy Bench (build), defend | from bakery, orchard and lanterns (loops) |
| orchard | Candy-Cane Orchard | open | L 1792x1536 | orchard_zone | training field | -> taffy, racks |
| racks | The Cooling Racks | open, walls 384 | L 1280x2048 | racks_zone | boss arena (floor z 0) | from orchard |
| mill | Cocoa Mill | roofed 320 | M 1024x1280 | mill_zone | power switch, sugar lantern 3 | -> garden, boiling (quest) |
| boiling | Sugar Boiling House | roofed 256 | M 1024x1024 | boiling_zone | quest-locked Easter egg room | from mill (quest door) |
| garden | Gumdrop Garden | open | M 1024x1152 | garden_zone | swarm ground | from mill and barges (loop) |
| barges | The Sugar Barges | open | L 2048x1152 | barges_zone | wharf of barges (plain water) | -> garden |
| lanterns | Lantern Walk | open | corridor 3328x384 | lanterns_zone | long training run | from bakery; -> taffy (loop) |

```python
AREAS = [  # id, x0, y0, x1, y1, ceiling, open_sky, floor, wall, zone, display name, light
 ("square",   -1024, -1024,  1024,  1024, 256, True,  DIRT,   FENCE,   "start_zone",    "Sugarplum Square",      "1 0.8 0.9"),
 ("bakery",   -1024,  1152,  1024,  2048, 320, False, PLANKS, PLASTER, "bakery_zone",   "The Great Oven Bakery", "1 0.6 0.3"),
 ("taffy",     1152,   896,  2304,  2048, 320, False, PLANKS, PLASTER, "taffy_zone",    "Taffy-Pull Hall",       "1 0.7 0.85"),
 ("orchard",   1152,  -768,  2944,   768, 256, True,  GRASS,  FENCE,   "orchard_zone",  "Candy-Cane Orchard",    "0.85 1 0.9"),
 ("racks",     3072, -1024,  4352,  1024, 384, True,  DIRT,   FENCE,   "racks_zone",    "The Cooling Racks",     "1 0.5 0.35"),
 ("mill",     -2176,  -640, -1152,   640, 320, False, PLANKS, LOGS,    "mill_zone",     "Cocoa Mill",            "1 0.7 0.45"),
 ("boiling",  -2176,   768, -1152,  1792, 256, False, DIRT,   PLASTER, "boiling_zone",  "Sugar Boiling House",   "1 0.85 0.4"),
 ("garden",   -2176, -1920, -1152,  -768, 256, True,  GRASS,  FENCE,   "garden_zone",   "Gumdrop Garden",        "0.8 1 0.6"),
 ("barges",   -1024, -2304,  1024, -1152, 256, True,  PLANKS, FENCE,   "barges_zone",   "The Sugar Barges",      "0.95 0.75 1"),
 ("lanterns", -1024,  2176,  2304,  2560, 256, True,  DIRT,   FENCE,   "lanterns_zone", "Lantern Walk",          "1 0.9 0.6"),
]
DOORWAYS = [  # id, from, to, cost, doorway box; open_flag = "enter_" + id[5:] (S10)
 ("door_bakery",         "square",   "bakery",    750, (-128,  1024,   128,  1152)),
 ("door_barges",         "square",   "barges",    750, (-128, -1152,   128, -1024)),
 ("door_orchard",        "square",   "orchard",  1000, (1024,  -128,  1152,   128)),
 ("door_mill",           "square",   "mill",     1000, (-1152, -128, -1024,   128)),
 ("door_taffy",          "bakery",   "taffy",    1250, (1024,  1344,  1152,  1600)),
 ("door_taffy_orchard",  "orchard",  "taffy",    1250, (1536,   768,  1792,   896)),
 ("door_taffy_lanterns", "lanterns", "taffy",    1000, (1536,  2048,  1792,  2176)),  # new loop
 ("door_garden",         "mill",     "garden",   1000, (-1792, -768, -1536,  -640)),
 ("door_garden_barges",  "barges",   "garden",   1000, (-1152, -1664, -1024, -1408)),
 ("door_lanterns",       "bakery",   "lanterns", 1250, (-128,  2048,   128,  2176)),
 ("door_racks",          "orchard",  "racks",    1500, (2944,  -128,  3072,   128)),
 ("door_boiling",        "mill",     "boiling", 999999, (-1792,  640, -1536,   768)),  # quest_locked, "quest_boiling_open"
]
```

- **map_settings:** `packapunch_room` bakery, `packapunch_x` -600; `power_switch_spot` "-1159 400 0 270" (`gen_map.py:1067-1073`); `box_name` "Treat Chest"; `own_look_prefix` "zm_sugar_"; `player_look` "".
- `box_spot_rooms` = square, bakery, mill, taffy, garden, barges.
- Perk spots at least 160 units from the gum machine (x -448) and from Pack-a-Punch (x -600): square -832, 512, 832; bakery -896, -320, 320, 832.

#### C3. Six enemy kinds
`make_sugar_zombies.py`. Palette of 16: ginger, ginger_dark, icing, icing_pink, cane, cane_mint, mallow, mallow_toast, gum_green, gum_red, gum_purple, rock_candy, rock_pink, licorice, licorice_red, sugar. Texels: crumb pores, diagonal stripes (`(u*6+v*6)%1<0.5`), powdery mallow, sugar sparkle, faceted bands, licorice twist.

| Kind | Shapes | Role (ids kept) | In play | Core? |
|---|---|---|---|---|
| **Gingerbread Walker** | flat ellipsoid torso, round flat head, thick flat limbs, icing zig-zags, icing-dot buttons, a "bite" on one edge | round zombie (listed twice, the most common); **The Runaway Batch** special round | "Run, run, as fast as you can!" (from the 1875 public-domain rhyme) | yes |
| **Candy-Cane Shambler** | tube torso, a hook of 4 short tubes over the head (fitted with `--top`, `fit_character.py:222-224`), striped limbs | round zombie | **a cosmetic variant of the round zombie**: same health, speed and attacks; it only varies the horde's look. So it moves to stretch, which also drops its `--top` fit from the core (C11 row 7). | stretch |
| **Gumdrop** | sugared dome (13,15,13) **pinned to `bone_j_spinelower`**, gumdrop head, stubby limbs | round zombie, `food_swarm` crawler, look of `death_trooper_zombie` | **Gumdrop Avalanche** from round 3 | yes |
| **Rock-Candy Brute** | broad gingerbread body, 5-7 crystal ellipsoids in a `bone_j_spine4` group, licorice arms | `shock_trooper_zombie` and, in core, `officer_zombie` | front armour: flank it; both phase-2 escorts | yes |
| **Toasted Mallow Bell-Ringer** | 3 stacked squat mallow tubes (pinned), toasted top, a hand-bell hand; zombie-sized, no hat or sailor collar | `officer_zombie` | rally aura | stretch |
| **Licorice Lobber** | helix of 3 licorice tubes, rope arms, gumdrop head | `super_battle_droid` | ranged burst; drops a "sugar cube" | stretch |

#### C4. Boss: Old Crumbjack, the Oven Giant
- **Body** `zm_sugar_crumbjack` (16 colours: crust, crust_burnt, ember, char, rock_candy, rock_pink, icing, licorice, star_anise, peppermint, cinnamon, glaze, eye, pupil, sugar, mint).
- **Build:** burnt torso (`bone_j_spinelower`), a chest with three star-anise buttons and shoulder crystals (`bone_j_spine4`), a head with ember eyes, a licorice frown and a jagged rock-candy crown (`bone_j_head`). **Glowing ember cracks on the legs only** mark where shots land.
- **Not Mongo:** no gumdrop buttons, no icing face, no castle, no "Mama". The owner signs off the silhouette first. Fallback boss: a Sugar-Glass Golem (same rig).
- **Sheet values:** `body_scale` 1.8, `body_anim_rate` 0.55, attack range 140, `arena_room` racks (open sky, so it is never clipped). Opening line: "OLD CRUMBJACK: Who left my oven door open? (His legs are crumbling: aim low!)"
- **Phases:** Fresh From the Oven, Icing Guard (shielded while the two Brute escorts live), Burnt to a Crisp ("OVEN STOMP"). Strips are "molten caramel" (stock fire). Infection field 0. Status "CRUMBJACK: NN/100".
- **Waves** (S15), each with its own name: The Cinder Pair, The Brittle Guard, The Smoke Pair, The Oven Watch, The Ember Captain, The Charcoal Elder. "Incoming rocket: move!" is text-swapped.
- **Stretch:** a static scaled Crumbjack peering over the racks wall from step 1 until the vote (1 entity, no AI).

#### C5. Guns and buildable
`candy_weapons.py` (S5). Box hook text_swap: `GetSubStr(w.name, 0, 6) == "candy_" && !IsSubStr(w.name, "caramel")`, so the built gun never enters the box.

| Gun | Template | Shapes | Where | Core? |
|---|---|---|---|---|
| CANDY-CANE CARBINE | rifle (Galil), 1500 | striped cane barrel, hook stock, peppermint drum | box | yes |
| GUMDROP BLUNDERBUSS | shotgun (SPAS-12), 1500 | flaring gingerbread barrel, sugared jar magazine; `hit_stun_s 0.8` [U] | box | yes |
| PEPPERMINT PEPPERBOX | pistol (CZ75), 700 | three peppermint discs as the cylinder, cinnamon-stick grip | box | stretch |
| **CARAMEL CANNON (CARAMEL CASCADE)** | lmg (HK21) | copper kettle body, licorice stock, drip nozzle, side crank; `hit_slow_s 3`, `freeze_hits 8`, `freeze_s 3` ("candied solid", Mustafar's freeze) | **built only** | yes |

- **Parts** (`outbreak_gravy_build.gsc`, new `gravy_build.json`): Copper Kettle (Cocoa Mill), Syrup Pump (Sugar Barges), Licorice Hose (Candy-Cane Orchard). The bench is the Taffy Bench.
- **Revive tool:** WARMING BELLOWS (Shock Defibrillator reskin): Bellows Board, Brass Nozzle, Leather Strap.
- **Stock wonder rows renamed:** OVEN GUST, STARLIGHT RAY, SPARK COIL, COMET DROP, HARD-CANDY HAIL. The ammo widget still shows stock names.

#### C6. Perks and gums (S9)

| New name | Reskins | Effect |
|---|---|---|
| CANE STRIDE | `gravy_train` | run faster, endless sprint |
| GINGERBREAD GUARD | `stuffing_stout` | first hit every 10 s does no damage |
| TOFFEE TONIC | `cranberry_cooler` | a kill slows nearby zombies |

| Gum | Slot | Effect | Code |
|---|---|---|---|
| SUGAR CRASH | `cold_sweat` | round zombies within 450 walk 30 s | `food_coma()` |
| SHARE THE TIN | `field_medic` | every standing player gets +500 and a full held gun | `pass_the_plate()` |
| POPPING SUGAR | `dark_side_deal` | for 45 s each kill bursts on zombies within 120 (300 damage, 2 s cooldown) | new branch beside the Pumpkin Spice test that calls `pumpkin_burst()` (`outbreak_perk_effects.gsc:453, 1363`), 0.75 h [U]; core fallback: the double-points gum renamed |

#### C7. Easter egg: "The Midwinter Loaf" (Map 1 order, S12)
Rows set up as in A7 and the S12 row re-set table: `q04b_security_console` (hold_use, step 4.2) and `q14_cross_deck` (all_in_room, step 14) get `built=false`, so neither runs as an extra step. The numbering fields are re-set, giving checkpoints at 5 (q04e), 10 (q09), 15 (q15) and 20 (q20). Phase names: Light the Hollow, The Sweetening, Hearth & Taffy, The Oven Giant. The Elixir is q12's `cure_base` (step 13), which q17 (step 17) needs.

| # | Phase | Step | Kind (row) | Where |
|---|---|---|---|---|
| 1 | Light the Hollow | FIRE THE GREAT OVEN | power (q01) | Cocoa Mill |
| 2 | Light the Hollow | FIND THE LAMPLIGHTER'S RECIPE CARD | pickup (q02) | Sugar Barges crate |
| 3 | Light the Hollow | READ IT AT THE NOTICE BOARD | hold_use (q03) | Square; gives the Boiling House key |
| 4 | Light the Hollow | UNLOCK THE SUGAR BOILING HOUSE | open_door (q04) | `quest_boiling_open` |
| 5 | Light the Hollow | FIND THE THREE SUGAR MOULDS | pickup x3 (q04c/d/e) | Boiling House. **Checkpoint** |
| 6 | The Sweetening | POP THE GLOWING GUMDROP | kill_sample (q05, death_trooper in the Gumdrop body) | Gumdrop Garden |
| 7 | The Sweetening | CRYSTAL FROM A GLOWING BRUTE | kill_sample (q06) | `player_room` orchard |
| 8 | The Sweetening | A SECOND BRUTE CRYSTAL | kill_sample (q07, officer, Brute body) | `player_room` taffy |
| 9 | The Sweetening | POUR THE SUGAR GLASS | hold_use (q08) | Boiling House table |
| 10 | The Sweetening | FIND THE WARMING BELLOWS PARTS | defib_parts (q09) | Mill, Barges, Orchard. **Checkpoint** |
| 11 | Hearth & Taffy | BUILD THE WARMING BELLOWS | defib_built (q10) | Taffy Bench |
| 12 | Hearth & Taffy | LIGHT THE THREE SUGAR LANTERNS | bacta_restart (q11) | Square, Bakery and Mill within 90 s (data route as in B2) |
| 13 | Hearth & Taffy | HOLD THE HALL WHILE THE TAFFY SETS | defend (q12) | Taffy-Pull Hall 90 s; gives the Elixir (q12's `cure_base`) plus the reward |
| 14 | Hearth & Taffy | OPEN THE GATE TO THE COOLING RACKS | door_flag (q13, `enter_racks`) | buy the door |
| 15 | Hearth & Taffy | TURN THE THREE OVEN DAMPERS | multi_hold (q15) | Cooling Racks. **Checkpoint** |
| 16 | The Oven Giant | SURVIVE THE LONGEST NIGHT | survive_round (q16) | one full round |
| 17 | The Oven Giant | FILL THE COOLING JUG | hold_use (q17) | Boiling House; needs the Elixir (`cure_base`, from step 13) |
| 18 | The Oven Giant | CARRY THE JUG TO THE RACKS | carry (q18) | to the Cooling Racks |
| 19 | The Oven Giant | RING THE OVEN BELL | hold_use (`q19_call_director`) + boss_waves (19.5) | vote, then 6 waves |
| 20 | The Oven Giant | COOL OLD CRUMBJACK DOWN | boss (`q20_defeat_director`) | "THE HOLLOW IS SWEET AGAIN". **Checkpoint** |

#### C8. Three holiday power-ups

| Power-up | Effect | Built on | Core? |
|---|---|---|---|
| ICING ON TOP | +1 Pack-a-Punch level on the held gun | existing `pap_upgrade`, rename | yes |
| CANDY FREEZE (new) | round zombies within 1200 stop for 5 s; bosses and the giant skipped; no FX holders | Feature 3 + `food_slow` | stretch; core stand-in: FREE SAMPLE (free perk rename) |
| COOKIE JAR (new) | every standing player gets +750 and full health | Feature 3 + the body of `feast_time` (`outbreak_feast.gsc:113-131`) | stretch; core stand-in: OVEN BURST (nuke rename) |

Other renames: FULL PANTRY (max ammo), ONE CRUNCH, DOUBLE FROSTING, HALF-PRICE CHEST, SPRINKLE GATLING, BAKER'S DOZEN (bonfire sale), GOLDEN CRUST (perk upgrade), ROOM FOR DESSERT (perk slot).

#### C9. EVENT MODES: BAKE SALE (value 3, mode id `bakesale`, January patch per S13)
- **Shared meter:** +1 a kill, +3 a knife kill. Goal 50 + 15 per player [U].
- **DOUBLE-DIP ROUND:** every 4th round counts double.
- **SOLD OUT!** (meter full): 1000 points and full health for all, plus a random double points, insta-kill or Max Ammo drop.
- **HELPING HAND:** +500 to both on a revive.
- **LAST COOKIE:** the standing player with the fewest kills gets 750 (a catch-up rule).
- "BAKE SALE" is used because "Bake-Off" is a trademark.
- Same hooks as A9.

#### C10. Music and sound
- **Relay song:** our own synth of Tchaikovsky's "Dance of the Sugar Plum Fairy". The 1892 composition is public domain. Use no recordings and no ballet designs.
- **MacLeod (CC BY 4.0, credited):** "In the Hall of the Mountain King" (boss), "Merry Go" (ending), "Thatched Villagers" or "Carefree" (menu), "Scheming Weasel (faster version)" (Runaway Batch), "Sneaky Snitch" (quest stingers). Use the comedy tracks sparingly, because players know them from meme videos. Festive MacLeod titles [U].
- **Voices:** 15 TTS lines, `vox_sh_` (the Lamplighter, the Night Baker, the Barge Keeper). Drop rule `zmb_outbreak_vox_(?!sh_)\w+`.
- **Effects:** core is the existing siren plus a synthesized oven bell. The syrup loop, taffy squeak and crystal chime need new script hooks, so they are stretch.
- Write a fresh `sounds.json` (S6).

#### C11. Reuse and effort (core plan)

| # | Part | Reused | Hours |
|---|---|---|---|
| 1 | Rooms tool: 12 DOORWAYS, loops, quest door | `map3_harvest_rooms.py:51-98` | 3 |
| 2 | Every spot new | `map3_harvest_rooms.py` patterns | 2.5 |
| 3 | .map: HARVEST flag, pastel lights, bacta spot data route, 2 passes | `gen_map.py:20, 929-933, 1067-1073` | 3.5 |
| 4 | Alias and word sweep (S1, S2, S5, S6) | `map3\zone_strip.json`; `deploy.py` | 8 |
| 5 | Companion mod and lobby words (S7) | as A | 3 |
| 6 | Stock crew, big-lobby row (S3, S8) | `player_look ""`; Harvest's Job 3 `big_lobby` row (renamed by the S1 alias) and player_slots overlay | 1 |
| 7 | Three bodies with pin work (dome, crystals); the Candy-Cane Shambler and its `--top` fit move to stretch | `make_food_zombies.py`; `fit_character.py` | 5 |
| 8 | `own_look_prefix` (S4) | `outbreak_zombie_look.gsc:349-353` | 1.5 |
| 9 | Crumbjack and sheets | `great_turkey()`; giant puppet | 4 |
| 10 | Two box guns + Caramel Cannon, fit passes | `food_weapons.py` | 5.5 |
| 11 | Build sheet, 3 part models, Warming Bellows words, one card group | `outbreak_gravy_build.gsc`; `make_inventory_tiles.ps1` | 3 |
| 12 | Perks (S9) | perk rows | 1.5 |
| 13 | Gums (Popping Sugar on its fallback) | `outbreak_gums.gsc` | 1 |
| 14 | Power-up renames | `powerups_sw.json` | 1 |
| 15 | Easter egg sheet, titles, S12 row re-set (0.5), self-test | quest engine | 5 |
| 16 | Other words | reword blocks | 1 |
| 17 | Sugar Plum synth, voices, credits | `make_jingles.py`; `make_harvest_voices.ps1` | 2 |
| 18 | Midwinter tree landmark and light strings | `make_autumn_props.py` pattern | 1 |
| 19 | Workshop item, own credits | `map3_workshop.py` | 1 |
| 20 | Tests | self-tests | 6 |
| | **Total (core)** | | **59.5 [U]** |

As first costed the core was 60.5 h, which does not fit the 60 h cap at all, and the S12 re-set adds 0.5 h. Moving the cosmetic Candy-Cane Shambler to stretch (-1.5 h) brings the core to 59.5 h, which fits with 0.5 h of slack. Stretch: Candy-Cane Shambler body, Bell-Ringer and Lobber bodies, Pepperbox, CANDY FREEZE, COOKIE JAR, Popping Sugar code, new SFX hooks, the peering giant. BAKE SALE goes in January.

#### C12. Top risks

| Risk | Mitigation |
|---|---|
| **IP: Shrek's Mongo and Gingy.** | The silhouette rules in C4, owner sign-off and a fallback golem. |
| **IP: Candy Land** (Gumdrop Mountains, Peppermint Forest, Lollipop Woods, Molasses Swamp, its characters, a rainbow path). | None used. Room names were chosen to avoid them. |
| **Other franchises:** Wonka, Stay Puft, *Wreck-It Ralph*'s Sugar Rush, *Adventure Time*'s Candy Kingdom. | No chocolate river or golden tickets. The marshmallow stays zombie-sized with no sailor collar. |
| **Brands:** Jelly Drops, Krackel, Hershey's Kiss shape, M&M characters, Peeps, Pez, Twizzlers, Pillsbury Doughboy, Keebler elves, "Bake-Off". | Renamed or avoided. |
| **Family-friendliness:** Hansel and Gretel oven imagery. | No witch and no child near an oven. Zombies want sugar, crumble and get cooled. |
| **Weak Christmas feel** (it can read as Halloween candy). | The midwinter tree landmark, light strings, wreath trim and the Sugar Plum relay. Still the weakest of the three on Dec 25. |
| **The layout echoes Harvest's sizes.** | Loops, a landmark and new roles. A mirror is optional. |
| **Pin work on domes and stacks.** | `bone_` groups as in `great_turkey()`. |
| **Budget.** | The core is at 59.5 h with 0.5 h of slack, after the Candy-Cane Shambler moved to stretch. The cut list is decided on Dec 7. |

---

## 3. Ranking

Fun and risk are the judges' scores. Hours are reconciled: the low end assumes the core plan goes smoothly; the high end assumes the usual overrun on word sweeps and fit passes. The judges' hours for the themes as first written are shown for reference.

| Theme | Fun (1-10) | Reuse: hours (low-high) | Risk (1-10, 10 = safest) | Overall |
|---|---|---|---|---|
| **A. Yuletide of the Dead** | 7 | **53.5-66.5 h**, core 59.5; the A11 cut list (6.75 h) brings the high end back to 59.75 (as written: 65-88; reuse score 6) | 7 | **1st (6.7)** |
| **B. Wound Up** | 7 | **58-72 h**, core 60 (as written: 65-95; reuse score 6) | 7 | **2nd (6.7)** |
| **C. Sugarplum Hollow** | 6 | **59-75 h**, core 59.5 (as written: 75-115; reuse score 5) | 7 | **3rd (6.0)** |

"Overall" is the mean of fun, the judges' reuse score and risk. A and B tie on that mean. A wins the tie for three reasons:
- At the same hours, A's core keeps more content (Secret Santa code, three box guns, a landmark, two card groups).
- A reuses every hand-placed spot, while B must place every spot again.
- A reads as Christmas from the first screenshot.

---

## 4. Recommendation and plan

**Build Theme A, Yuletide of the Dead.**

**Why.**
1. **Most reuse for the least risk.** Same room ids and boxes as Harvest, so EGG, parts, perks, braziers, switch and arena are all reused as they are. One alias pair switches on Harvest's holiday branch with no shared-code edit (S1).
2. **Clearly Christmas.** Snow, lanterns, bells, gingerbread, nutcrackers and parcels. The judges found it the most festive at a glance.
3. **A strong, safe story.** The Yule Cat folklore ties the Easter egg together (wool, mittens, gift) and is easy for children to follow. It is public domain, and the Cat flees instead of dying.
4. **Inside the budget.** 59.5 h core, with a 6.75 h cut list (enough to cover the 66.5 h high end) and an ordered stretch list.

**Owner decisions needed before Dec 1.**
1. Theme A: yes or no.
2. Mirror the village (+1.5 h): yes or no.
3. Yule Cat sketch sign-off.
4. Lobby target for Map 4: follow Harvest's Job 3 result (18 if the Harvest test passes) [U].
5. YULETIDE event mode in a January patch: yes or no.
6. Stock wonder weapons in the box with their stock HUD names: yes or no.

**Before Dec 1 (not counted in the hours).**
- Thanksgiving's final build is out (about Nov 26).
- Feature 3 and Job 3 (`harvest_18p.diff`) are merged.
- Name searches done: "Yuletide of the Dead", "Brindlemere", COD holiday events.

**Week by week** (about 2.5 h a day; all hours [U]).

| Week | Dates | Work (A11 item numbers) | Hours | Goal by the end |
|---|---|---|---|---|
| 1 | Tue Dec 1 - Sun Dec 6 | 1 tool fork; 2 .map build; 5 stock crew and lobby row; 3 word sweep first pass (5 of 8 h); first link and walk test (1.5 of the test hours) | 14 | Map loads as `zm_yule_market`. Every room walkable. The grep shows no Star Wars words. Owner gets photos of the square and the barn. |
| 2 | Mon Dec 7 - Sun Dec 13 | 6 four bodies; 7 own-look rule and Harvest regression; 8 Yule Cat; 9 three guns | 16.5 | Bodies, escorts, the Cat and the guns in game. **Dec 12: cut-list check.** |
| 3 | Mon Dec 14 - Sun Dec 20 | 3 word sweep rest (3); 4 companion mod (3); 10 build, Warming Pan and cards; 11 perks; 12 gums; 13 power-ups; 14 Easter egg with the S12 row re-set | 18.5 | Feature-complete. First full solo Easter egg run by Dec 18. |
| 4 | Mon Dec 21 - Thu Dec 24 | 15 other words; 16 voices, bells and relay; 17 dressing; 18 Workshop page; 19 remaining tests (5) | 10.5 | **Dec 22:** Private/Hidden upload. **Dec 23:** owner test. **Dec 24:** fixes, companion mod published, page final. |
| - | Fri Dec 25 | release | 0 | The owner switches the item to Public. |
| | | **Total** | **59.5** | |

**Release checks (from the framework).**
- The item has its own PublisherID (never Map 1's) and stays Private and Hidden until the owner approves (`map3_workshop.py:22-28`).
- The description is under 8,000 characters.
- Every room is photographed.
- Every `selftest_*` flag is false.
- A clean link (the .xpak never shrinks).
- The size check against Blackwing's 11 GB.
- The leftover-word gate (S2) passes.

---

## 5. Rules check

| Rule | A. Yuletide | B. Wound Up | C. Sugarplum | Action |
|---|---|---|---|---|
| **No Star Wars** | Pass, with the S2 gate | Pass, with the S2 gate | Pass, with the S2 gate | Sheets from base (S6). Grep the deployed copy and the menu mod. Map 4's own credits block (`map3_workshop.py` keeps Map 1's Star Wars credits). Companion lobby words (S7). |
| **Our own ideas; no copies of other maps, games or COD Easter eggs** | Pass. The folklore story is ours. The buildable is SNOWDRIFT BELLOWS (upgraded THE GREAT DRIFT), not a "Winter's ___" name. [U: ordered-peal stretch] | Pass after the Sentry and Block changes | Pass after the Mongo and Candy Land checks | The quest engine's kinds are generic mechanics. The hidden 3-relay song is a COD convention that Maps 1 and 3 already use: owner's call [U]. Do not use a cymbal monkey, teddy or "Winter's Howl"-style names. |
| **Family-friendly** | Pass. The Cat flees, the chapel became the Watch House, secular carols, no alcohol names | Pass. No crawling dolls; stock blood impacts noted | Pass. No oven-and-child imagery | Soft enemy-shot sounds (stretch). Say on the Workshop page that the stock blood effects remain [U]. |
| **No real brands** | Pass. No Santa model, so no soda-advert suit | Pass. No LEGO studs; "Polar" dropped | Pass after renames (Gumdrop, Popping, BAKE SALE) | Run the name searches before Dec 1. |
| **No copyrighted characters** | Pass. Snowman rules (not Frosty or Olaf), no reindeer (Rudolph), no Grinch, no elves, gingerbread not Gingy, generic nutcracker | Pass. Santa never shown, no elves or Mouse King | Pass. Crumbjack is not Mongo | Public-domain folklore only. The Yule Cat poem and Björk's song are never quoted. |
| **Music licences** | MacLeod CC BY 4.0, credited; carols [U] or our own synth of public-domain tunes | God Rest Ye Merry (public domain, own synth); MacLeod credited; avoid the English "Carol of the Bells" | Sugar Plum (public-domain composition, own synth); MacLeod credited | Credit format `song.json:60`, `docs\workshop_credits.txt`, the Workshop page. Credit Skye's T5 pack, the West-pack ice FX and the t6_blundergat porter. TTS licence for game use [U]. Never another performer's recording. |
| **Technical limits** | Renames only for materials; strings replaced, not added; entities capped | same | same | 512 materials, string table about 64,900 bytes, 2048 game strings, 768 fake and 1024 server entities, no new clientfields, no new Lua globals. |
