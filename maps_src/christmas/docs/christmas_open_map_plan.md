# Christmas map as an OPEN map (2026-11-15)

For the owner and the main-PC engineer. This turns Theme A, *Yuletide of the Dead* (`zm_yule_market`, `plans\christmas_map_ideas.md` section 2.1), into an open map. It replaces "rooms with big walls" with open snowy ground, low natural edges and buildings standing in the open.

**Marks.** [U] = a guess, an estimate or untested. All hours are [U]. `gen_map.py` = root `tools\gen_map.py`. `map3_harvest_rooms.py` = `current_1114\tools\map3_harvest_rooms.py`. `.gsc` files = `current_1114\scripts\zm\`.

**Short answer.** Yes, it can be done, and it keeps almost all of Theme A. It adds about **22.5 h** of tool and level work. **59.5 h becomes 82 h.** That does **not** fit 2.5 h a day from Dec 1. It fits only if about 12 h of tool work happens Nov 17-30, December runs at about 3 h a day, and the cut list is ready. If the one-day test fails, we build Theme A as written and lose only the test day.

---

## 0. Why the maps look like boxes today

| Fact | Where |
|---|---|
| Every area is a rectangle on a 64 grid. Walls are 16 thick. | `gen_map.py:28-29` |
| An `open_sky` room gets no ceiling. Its walls are still built. | `gen_map.py:218-220` |
| Walls go on every edge where a room cell meets a non-room cell. | `gen_map.py:248-303` |
| Every wall rises to the **tallest ceiling on the level** plus 16. On Harvest that is the barn's 384, so even the "fence" round the square is about 400 tall. | `gen_map.py:282-285` |
| Areas never touch. A 128 gap separates them, and a 256-wide doorway room crosses the gap. The doorway room belongs to the zone it leads into and has no risers. | `map3_harvest_rooms.py:5-7, 36-47, 68` |
| The gap cells have no floor. | `gen_map.py:211-217` (floors are drawn only for room cells) |
| The sealed sky box sits only 512 outside the play area and reaches z 1024. | `gen_map.py:331` |
| The fog asset is fixed to `zm_outbreak_red_fog`. | `gen_map.py:1577-1583` |

So the work is mainly in the walls, the gaps and what you can see beyond the edges. The zone and door system can stay as it is.

---

## 1. Layout

### 1.1 Main choice: keep Harvest's area boxes and change how they look

We keep Harvest's 10 area ids, boxes and 9 door links (`map3_harvest_rooms.py:23-47`). That keeps every spot that Theme A reuses: EGG, parts, PERK_SPOTS, braziers, the switch and the arena (`christmas_map_ideas.md:94`). What changes:
- Open areas get **low edges** (24-64 tall) that you can see over. An invisible clip goes above them.
- The 128 gaps and the land outside the map get **ground**, so they read as hedgerows, a frozen stream, snowbanks and fields, not as holes.
- Only **3 areas stay roofed** (Bakehouse, Ice Cellar, Guild Hall front). They stand in the snow as buildings, with walls only as high as their own ceiling.
- A **scenery ring** (hills, firs, rock) goes beyond the clip, faded by winter fog.

This gives **two big open areas**: the Market (centre and west) and the Fir Valley (east). From the plaza you can see across low fences into about six zones.

A fresh freeform valley layout was rejected: every spot would be new (B2 costed that at 2.5 h plus 0.75 h, `christmas_map_ideas.md:405, 520`), and the zone graph and quest flags would change. Keep it as a January idea.

### 1.2 Sketch (x to the right, y up; Harvest's coordinates)

```
 y 2560 +=========== LANTERN RIDGE (palisade_zone, open ridge path) ============+
   2176 +-------------------------[G8 lantern gate]------------------------------+
   2048 +----------+   +----------------+   +--------------+
        | BAKEHOUSE|G7 | GUILD ROW      |   | TOYMAKER'S   |
        | (roofed, |===| (longhouse_zone|   | YARD         |
        |  PaP)    |   |  open street,  |   | (mill_zone)  |
   1152 +----------+   +---[G1 arch]----+   +--[G5 hedge]--+
   1024 +--------+  +------------------------+ ~ +--------------------+
        | WATCH  |  |   MARKET PLAZA          | ~ | SKATING POND &     |  ++++++++  +--------------+
        | GREEN  |G4|   (start_zone)          |G3 | FIR GROVE          |G6 fallen  | SLEIGH YARD  |
        |(chapel,|  |   ( * fir + fountain:   | ~ | (fields_zone)      |   firs    | (barn_zone,  |
        | open)  |  |     training ring )     |br.|  ice + fir islands |  ++++++++ | boss arena)  |
   -512 +--[Q]---+  |                         | ~ |                    |  +--------------+
   -640 +--[Q]---+  |                         | ~ |                    |
        | ICE    |  +-------[G2 canal gate]---+ ~ +--------------------+
        | CELLAR |  +-------------------------+
        |(roofed)|  | FROZEN CANAL WHARF      |   ~ = frozen stream (the 128 gap), br. = footbridge
  -1664 +--------+  | (docks_zone)            |   [Q] = ice wall, the quest door
                    +-------------------------+ -2304
 x:  -2176  -1152 -1024                   1024 1152               3072 3200          4224
 Outside every edge: snow ground, then mounds, firs and rock (scenery, behind the clip).
```

### 1.3 Zones and how each seam splits them (no tall walls)

| Zone (id kept) | New name | Sky | Edge look (visible height) |
|---|---|---|---|
| start_zone (square) | Market Plaza | open | stall backs and a low market wall, 48 |
| longhouse_zone | Guild Row (a street with the Guild Hall front on its north side) | open | house fronts on N, 48 fence elsewhere |
| docks_zone | Frozen Canal Wharf | open | canal bank 24 plus bollards; the ice beyond is scenery |
| fields_zone | Skating Pond & Fir Grove | open | snowbank 40, stream bank 24 on the W |
| chapel_zone | Watch Green (small Watch House hut) | open | hedge 64 |
| mill_zone | Toymaker's Yard | open | hedge 64, workshop front |
| barn_zone | Sleigh Yard (boss arena) | open | log fence 56 and a ring of firs |
| kitchen_zone | The Bakehouse | roofed 320 | real walls (a building) |
| smokehouse_zone | Ice Cellar | roofed 256 | real walls, half under a snow mound |
| palisade_zone | Lantern Ridge | open | low lantern posts and fence, 48 |

| Gate | Door row (Harvest's link) | Cost | What it is | `opens` (`gen_map.py:779`) |
|---|---|---|---|---|
| G1 | square -> longhouse | 750 | market arch gate | slide |
| G2 | square -> docks | 750 | canal-wall gate | slide_back |
| G3 | square -> fields | 1000 | broken footbridge over the frozen stream; "repair" raises the deck | 2 pieces: deck +z, clip -z [U]; fallback: debris, sink |
| G4 | square -> chapel | 1000 | snowdrift to dig through | sink |
| G5 | fields -> mill | 1000 | hedge gate | split_side |
| G6 | fields -> barn | 1500 | fallen firs (debris) | sink |
| G7 | longhouse -> kitchen | 1250 | Bakehouse door (a real door) | split_side |
| G8 | longhouse -> palisade | 1250 | lantern gate up to the ridge | rise |
| Q | chapel -> smokehouse | 999999, quest_locked (S10) | ice wall: "break the ice" | sink |

**How this fits the existing door and zone system (no script change).**
- Each gate is still a DOORWAYS row: a doorway room in the 128 gap with a slab on its edge (`map3_harvest_rooms.py:36-47, 87-96`).
- Zones still link per door through `add_adjacent_zone(zone_a, zone_b, open_flag)` (`zm_battlefront_outbreak.gsc:764-770`). Flags such as `enter_barn` (q13) stay the same.
- **New:** a door slab is as tall as the lowest ceiling next to it (`gen_map.py:764-765`), so an open gate would be a 256-tall slab. Add a `slab_height` (about 72) and a second, invisible clip piece above it with the same targetname. The stock door code moves every piece that shares the target, each by its own vector (`gen_map.py:775-777`).
- A seam with no gate keeps the `no_slab` route if it is ever needed (`gen_map.py:757-758`).

---

## 2. Tool work

### 2.1 What the tools can do today

| Ability | Where | Use on this map |
|---|---|---|
| `open_sky` (no ceiling) | `gen_map.py:218-220` | all open areas |
| `no_risers` per room | `gen_map.py:719-720`; doorway rooms `map3_harvest_rooms.py:68` | bridge decks and gate rooms |
| Fence-material walls | `map3_harvest_rooms.py:21, 96` | low edges reuse FENCE |
| Prop rows with clip boxes | `map3_harvest_rooms.py:135-148`; `gen_map.py:1190-1196` | hedges, stalls, logs |
| `_DRESS` auto-placer (skips doorways and risers) | `map3_harvest_rooms.py:684, 755, 817-819` | in-zone cover clusters |
| Door `opens` styles, multi-piece doors | `gen_map.py:774-812` | gate looks |
| Stock skybox key | `gen_map.py:635` | needs a winter or night pick [U] |
| Riser spots: 4 corners per room, 96 in | `gen_map.py:733-735` | far too few for a 2048 open zone |
| Zone volume = the room boxes | `gen_map.py:711-714` | unchanged |

### 2.2 New pieces (all behind a map setting, default off, so Maps 1-3 build the same)

| # | Piece | What | Hours |
|---|---|---|---|
| O1 | Low edges | Per room `edge_height`: the wall becomes a visible part (24-64) plus a `clip` part up to the sky seal. Roofed rooms that touch no other room use their own ceiling for the wall top, not the level's tallest (`gen_map.py:282-285`). | 2 |
| O2 | Ground fill | Floor brushes for every non-room cell inside the scenery bounds, merged into runs like `wall_runs` (`gen_map.py:248-266`). Fills the gaps and the outside. | 1.5 |
| O3 | Seam dressing | A SEAMS dict in the room tool: hedge, fence, stream (ice floor 8 lower plus banks), snowbank, rock line per gap. Brush and stock models. | 2 |
| O4 | Slopes | A wedge (5-plane) brush writer next to `box()` (`gen_map.py:176`). Low mounds and ramps (under 20 degrees, at most 64 tall) inside play. Big hills only outside the clip. No heightfield or terrain patches (too risky [U]). | 2.5 |
| O5 | Scenery ring and sky | A `sky_margin` setting (about 3072) instead of the fixed 512 (`gen_map.py:331`). Hills, firs and rock in the margin. Sun, umbra and fog volumes stretched over it (`gen_map.py:1168-1170, 1583`). A winter skybox [U]. | 3 |
| O6 | Winter fog | A `fog_asset` setting at `gen_map.py:1577` plus a cold fog row in Map 4's GDT. Tune the distances (section 3). Theme A already counts the branch (A11 #2); this is the extra tuning. | 1 |
| O7 | Gates | `slab_height`, the invisible clip piece, themed `opens` per row, and the bridge deck that rises. | 2 |
| O8 | Riser grid | Per room `riser_every` (about 768) for big open rooms, kept under a struct cap (structs cost script memory, `gen_map.py:724-727`). | 1 |
| O9 | Building shells | Gable roofs from wedges for the Bakehouse, Ice Cellar and Guild Hall front. | 2 |
| O10 | Spots that needed a wall | Wall guns and quest props in de-roofed areas get a board, post or stall to stand on. Bell frame in the Sleigh Yard for q15. Switch on a lamp-post box in Guild Row. | 1.5 |
| O11 | Light bakes | More bake rounds for a big open map [U: bake time]. | 1.5 |
| O12 | Frame-rate and navmesh tests | See sections 3 and 6. | 2 |
| O13 | Regression | Rebuild Harvest and Mustafar with the setting off and diff the `.map` files: they must match. | 0.5 |
| | **Total** | | **22.5 [U]** |

**Navmesh on uneven ground.** The navmesh stops at steps over 18 and at gaps (`gen_map.py:228-231`: 927 path failures on Mustafar from one bad step). So the playable ground stays flat apart from gentle O4 ramps. Each ramp is checked with the self-test's path-failure count. Whether `clip` brushes block the navmesh the same way they block players is [U]; the one-day test checks it.

---

## 3. Performance with 18 players

The host's PC runs both the server and its own view. Open ground hurts the **view** most: umbra culling (`gen_map.py:1169`) hides little when nothing blocks the view [U], and more zombies are on screen at once.

| Item | Rule [U: all numbers to be tuned in the test] |
|---|---|
| Fog | Starts about 600, half at 1800, near-opaque by 3500. The longest line inside play is about 8000 (Harvest's bounds, x -2176..4224). |
| Draw distance | Fog does not cull geometry by itself [U]. Scenery-ring models must have LODs (stock t7 models) and be large and few. |
| Props | At most about 500 static models on the map, about 150 visible from any spot, at most 80 in the scenery ring. Clip only on props inside play. |
| Entities (1,024 server) | Static props are compiled in and are not entities [U]. Every gate is 2-3 script_brushmodels (about 25 in total). Effect holders are script_models (`outbreak_enemies.gsc:318-361`). Client fake entities: keep about 150 free (`christmas_map_ideas.md:69`). |
| Zombies on screen | Keep Harvest's alive cap for 18 players (printed in FRAMES as `alive cap`). Do not raise it for the bigger space. |
| Lighting | One sun plus sky light for all open ground. Lanterns are glowing models, with a few omni lights per zone and shadows off. Shadow slices stay as they are (`gen_map.py:637`); lighting quality stays 1024 (`gen_map.py:634`). |
| Strings and HUD | No change from Theme A. |

**How to measure.**
- `FRAMES` (`outbreak_selftest.gsc:6056-6068`): every 30 s of game time it prints the real seconds that passed and the seconds lost, plus zombies, players, round and alive cap. It measures **server stalls only, not frames drawn**.
- `second_watch` (`outbreak_selftest.gsc:6070-6072`): one line for each real second with 300 ms or more lost.
- Client FPS: the host turns on the engine's FPS counter (`cg_drawFPS 1` [U: dvar name]) and reads it in three fixed views (plaza centre facing east, Pond facing the Sleigh Yard, Lantern Ridge facing south). Write the numbers down next to Harvest's square in the same views.
- **Pass:** lost 0-1 s per 30 s at round 15+, no `second_watch` lines from geometry, and host FPS no more than 15% below Harvest in the same views [U].

---

## 4. Gameplay

**Choke points.** The 9 gates are natural chokes: 256 wide, as now. Inside each big open zone, 2-3 cover clusters (stall rows, fir clumps, sledge piles, hay bales) break it into lanes 384-512 wide. No clear line longer than about 1500 at eye height inside play [U].

**Spawns on open ground.**
- Risers on a grid about 768 apart (O8), at least 128 from fixtures, none on gate rooms (`no_risers`).
- No riser within 512 of the box, PaP, perk row or quest hold spots [U: whether the stock spawner prefers near spots].
- Struct total no more than Harvest's count plus 30.
- Zombies across a fence can see you but must walk through an open gate. If a zombie is stranded with no path, the stock cleanup handles it [U]; the test watches for zombies piling on fences.

**Training routes.**
- Plaza ring round the fir and frozen fountain (radius about 600): the main loop.
- Pond figure-eight round two fir islands.
- Sleigh Yard ring (the boss fight).
- Lantern Ridge as a long run with a gate at G8 only. It is a dead end, so it is a quest stop, not a training route.

**Where things go.**

| Thing | Where | Why |
|---|---|---|
| Box spots | Plaza, Guild Row, Wharf, Pond, Toymaker's Yard, Watch Green | each in front of a stall or wagon so it reads in the open |
| Pack-a-Punch | Bakehouse (roofed) | a short safe pause; G7 is its only door |
| Perks | Plaza north stall row (Harvest's PERK_SPOTS, `map3_harvest_rooms.py:563-566`) | the spots stay valid; machines stand on their own |
| Easter egg | Theme A's 20 steps on the same spots (`christmas_map_ideas.md:231-258`) | changes: q15 bell ropes on a bell frame in the Sleigh Yard; q04 Ice Cellar door is the ice wall; q01 switch on a lamp-post box |
| Boss | Sleigh Yard, open, floor z 0 (`arena_room` barn, `outbreak_director.gsc:578-601`) | a 130-unit cat with no roof above it; a fir ring and a log fence with clip keep it in |

---

## 5. What changes in the existing plan

| Theme A item | Change |
|---|---|
| A2 areas | Same ids and boxes. `open_sky` set True on longhouse, chapel, mill and barn. Names change (Guild Row, Watch Green, Toymaker's Yard, Sleigh Yard). |
| A2 doors | Same 9 rows plus `slab_height`, `opens` and a clip piece. Q is the ice wall. |
| A4 boss | Arena is the open Sleigh Yard. Hazard text "a lantern fell in the straw" -> "a lantern fell in the hay". |
| A7 quest | q15 rope spots move onto the bell frame (O10). Words: "the barn" -> "the Sleigh Yard" where it matters. |
| A11 #2 fog | The fog branch is now **required**. Remove "stock fog" from the cut list. |
| A11 #17 dressing | Grows into O3, O5 and O9. |
| A19 tests | Add the FRAMES and FPS views (O12). |

**Hours:** 59.5 + 22.5 = **82 h [U]**.

**Schedule** (pre-work on Nov 17-30, then about 3 h a day; A-numbers are A11 items).

| Week | Dates | Work | Hours | Goal |
|---|---|---|---|---|
| 0 | Nov 17-30 | One-day test (section 6). Then O1, O2, O6, O7, O8, O13, part of O4 (wedge writer, 1 h) and O5 (sky margin and volumes, 1 h), first O12 | 12 | **Nov 22: go or no-go.** Gates and low edges work on Harvest's copy. Maps 1-3 `.map` unchanged. |
| 1 | Dec 1-6 | A1 fork 2.5, A2 .map 4, A5 1, A3 sweep 5, first walk test 1.5; O3 seams 2, O5 rest 2 | 18 | The open map loads as `zm_yule_market`. Owner gets photos from the three FPS views. |
| 2 | Dec 7-13 | A6 bodies 5.5, A7 1.5, A8 Cat 4, A9 guns 5.5; O4 rest 1.5, O9 roofs 2, O10 1.5 | 21.5 | **Dec 10: cut-list check** (two days earlier than A's Dec 12). |
| 3 | Dec 14-20 | A3 rest 3, A4 3, A10 3.5, A11 1.5, A12 2, A13 1, A14 4.5; O11 bakes 1.5 | 20 | Feature-complete. First solo Easter egg run by Dec 18. |
| 4 | Dec 21-24 | A15 1, A16 2.5, A17 1, A18 1, A19 5 | 10.5 | Dec 22 Private upload, Dec 23 owner test, Dec 24 fixes. |
| - | Dec 25 | release | 0 | Public. |
| | | **Total** | **82** | 12 before Dec 1, 70 in December |

**Is it honest to say it fits?** Only just. December needs about 3.1 h a day in weeks 1-3, and Thanksgiving's final build (about Nov 26) competes with week 0. Without the 12 h of pre-work it is about 82 h in 24 days, which needs 3.4 h a day with no slack.

**Cut list** (decide on Dec 10, take cuts in order until the forecast is no more than the hours left).

| # | Cut | Saves |
|---|---|---|
| 1 | O9 gable roofs -> flat roofs with a snow lip | 1.5 |
| 2 | O5 scenery -> fog, skybox and one fir ring | 1 |
| 3 | Secret Santa -> renamed double-points gum (A) | 1 |
| 4 | Icicle Longshot (A) | 1.5 |
| 5 | O4 mounds -> flat ground (keep the wedge writer for hills outside) | 1.5 |
| 6 | Shield off, one card group fewer (A) | 1 |
| 7 | Gift-Box Crawler body (A) | 1.25 |
| 8 | Thanksgiving perk badge art kept (A) | 1 |
| 9 | G3 bridge -> plain debris | 0.5 |
| 10 | O3 seams -> brush snowbanks only | 1 |
| 11 | Voices 15 -> 6 (A) | 0.5 |
| | **All cuts** | **11.75** |

All cuts bring 82 h down to about 70 h. **Last resort:** if the Dec 6 open build fails the FPS pass, set `edge_height` off and ship Theme A as written. The setting is off by default, so this costs about 1 h.

---

## 6. Risks and the one-day test

| Risk | Mitigation |
|---|---|
| Host FPS falls in open views with 18 players | fog, LOD scenery, prop cap, alive cap unchanged; the test measures it first |
| Navmesh breaks on ramps or at clip edges (Mustafar history, `gen_map.py:228-231`) | flat play ground, gentle ramps, self-test path-failure count |
| Players mantle or jump over low edges, then the out-of-area rule kills them (`gen_map.py:286-288`) | clip from the edge top up to the sky seal; the test tries every edge type |
| Zombies pile on fences, seeing players they cannot reach | gates near each other; watch in the test; add a gate or move risers |
| Shared `gen_map.py` change breaks Maps 1-3 | settings default off; O13 `.map` diff |
| Still reads as "boxes" (Harvest's grid) | low edges, ground in the gaps, scenery ring, cover clusters; the optional mirror (+1.5 h) still applies |
| Light bakes take much longer on a big open map [U] | bake at low quality until week 3 |
| Schedule (82 h) | week 0 pre-work, Dec 10 cut check, fall back to walls |

**One-day test (about 6 h, Nov 17-22, on a copy of Harvest's room tool; no Map 4 work needed).**

| Step | What | Hours |
|---|---|---|
| 1 | O1 low edges on the square only (48 visible, clip above), O2 ground in its 4 surrounding gaps | 2 |
| 2 | One gate (G1) with `slab_height` 72 and the clip piece; one wedge ramp (16 degrees, 48 tall) in the square | 1.5 |
| 3 | Fog row and a sky margin of 3072 with 20 stock firs and rocks outside | 1 |
| 4 | Compile, link, play: walk the ramp, try to jump and mantle every edge, buy G1, run the self-test, read FRAMES and `second_watch`, read host FPS in the plaza view against stock Harvest | 1.5 |

**Pass, or Theme A stays walled:**
- No path failures on the ramp or at the gate (self-test count).
- No way over an edge.
- Zombies use G1 after it opens.
- Host FPS in the open view no more than 15% below Harvest's square [U].
- The owner likes the photos.
