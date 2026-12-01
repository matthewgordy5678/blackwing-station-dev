# Map Maker friction audit (12-01)

**Scope:** `tools\map_maker.pyw` (5,663 lines), `tools\map_maker_core.py` (2,572 lines) and the modules they call
(map_import, map_import_wizard, map_buyables, map_doors_auto, spawn_placer, map_reach, map_ready, map_coop_check,
host_wizard, room_kits, map_zombie_settings). This was a read-only audit: no tool file was changed. Python 3.12,
offline, BO7 not running.

**The question:** what makes it hard for someone who is not a programmer to make a new zombies map from zero?

## Verdict in one paragraph

The Map Maker is a strong **port editor** for maps that already exist, either BO3 room exports or imported meshes.
It is **not yet a map maker from zero**:

- No button creates an empty project.
- Rooms cannot be drawn, resized, renamed or deleted. The Selected panel says "Rooms are not moved here; their size
  comes from the BO3 map."
- Floors (levels) and teleport pads cannot be edited.

The most dangerous problems are the silent ones:

- A project with the default anchor `0 0 0` sits mostly off the host navmesh. The Checks box still opens with four
  green OK lines; the two red lines are below the fold of a 10-line text box. The Validate tab says
  **"0 problem(s)"**.
- The Add tool picks perks by id. For 8 of the 215 perks, the BO7 pack would then sell the **wrong perk**.
- Placed player spawns do not choose where the match starts. The start is the hidden `anchor_bo3` point.

Most of the "automatic" helpers already exist: auto anchor, auto doors with prices, spawn placer, auto place
buyables, co-op fix, split rooms, Make it ready. But they sit in four different tabs, and each one writes a *copy*
of the project (`_doors`, `_buyables`, `_spawns`, `_coop`, `_rd`, `_levels`...). Using them breaks the "one map, one
file" idea. 175 files are now in `data\maps`, and the Open dialog shows every one of them.

---

## 1. Every step from nothing to a built pack, as it works today

How the clicks are counted below: one click per button, menu choice or map click, with the program already open.
"Hidden knowledge" is what the user must know that the screen does not tell them.

| # | Step | How it is done today | Clicks | Hidden knowledge needed | What can go wrong silently |
|---|------|----------------------|--------|-------------------------|-----------------------------|
| 1 | **Create project** | No blank project. The top bar has *Open Harvest* (Harvest only), *Import map...* (needs a mesh file), *From game tool...* (needs a tool export) and *Open...*. *More > New map (import wizard)...* is the 7th tab, scrolled. The empty start screen says "Click Open Harvest to load Harvest Feast." | 3 to 8 + a file | That a mesh or a BO3 export is needed. Units and up axis (auto works mostly). That a markers JSON exists. | The import wizard gives the map key an `imp_` prefix. A second import of the same name makes `_v2`. Host is chosen by "auto". |
| 2 | **Choose host map + anchor** | Host is fixed when the project is made. To change it: *Tools > Host wizard...* > *Use this host (write a copy)* > open the copy. Anchor: *Map settings* > "BO7 anchor x y z (where the BO3 start lands)" text box, or the *Auto anchor* button in that dialog. | 4 to 6 | BO7 coordinates. That the anchor matters at all. Host code names (`zm_sat_firefly`). That yaw other than 0 removes player collision. | A hand-made project keeps anchor `0 0 0`. My scratch map then had only 8% of its floor on the navmesh. Auto anchor found 100% at `-4913 -7269 1234`. Nothing runs auto anchor by itself, and Validate does not report the problem. |
| 3 | **Draw rooms** | **Not possible.** Rooms come only from an import, from *Paste room* (clipboard of another project) or from *More > Room kits > Place kit* (3 starter kits). A room cannot be moved, resized, renamed, deleted, or have its floor changed. | n/a | That rooms are rectangles with `bounds` + `floor_z` + `level` + `zone`, and that each room streams alone. | Two rooms that touch with no wall between them count as joined. This **bypasses doors** without any warning while you draw. |
| 4 | **Walls** | Tool *Draw wall* (W): drag a line. It becomes axis-aligned 16-unit boxes; diagonal lines become stair-steps. Edit centre, half lengths and bottom/top z in the Selected tab. | 2 per wall | Half lengths, not sizes. That walls never turn in BO7. Snap value. | A wall belongs to the *nearest room*. Wall height comes from that room's floor, which is wrong on stairs or upper floors. |
| 5 | **Doors** | *Add* tool > choose "door (runs along x)" or "door (runs along y)" > click. Then Selected tab > Ctrl-click exactly 2 room ids in a list > set Price > *Apply*. | 6 to 8 | Which axis the door runs along. Room ids. That a door must open exactly 2 rooms. That the width is fixed at 256 (only through code). | `add_door` sets `opens` = only the nearest room. Validate warns, but the door is still built. Price is always 1000. Automatic prices by door depth exist (`map_doors_auto`) but write a `_doors` copy. |
| 6 | **Zones** | Rooms carry `zone`, but it is not editable. Doors copy the zones from the rooms they open. | 0 | That zones exist at all. | Two rooms with the same zone produce a "both sides are zone X" warning. |
| 7 | **Levels / stairs** | Rooms have `level`, which is read-only. Teleport pads are drawn but cannot be added or edited. There is no stair tool. *Tools > Place levels...* writes a `_levels` copy. | n/a | Everything. | Rooms on different floors with the same x/y overlap on the 2D canvas, and clicks hit the wrong room. |
| 8 | **Player spawns** | *Add* > "player spawn" > click. | 3 | That 4 are needed for co-op (the co-op check says so only on request). | **The start of the match is `anchor_bo3`, not the player spawns.** The reachability BFS starts there (`map_import._room_doors`) and so does `clear_start`. I found no use of `player_spawns` in the pack generator. A spawn placed in another room changes nothing. The anchor shows on the map only as a small white circle. |
| 9 | **Zombie spawns** | *Add* > "zombie spawn", or *Checks > Auto zombie spawns*, or *Checks > Spawns: selected rooms...* | 3 each | That a spawn only counts when it is on the host navmesh. | The build keeps only spawns on the navmesh. Off-navmesh spawns are dropped (the `zspawn` line in the build log). They show red only on the *Nav survey* layer, which is off by default. My scratch map: 3 spawns placed, 1 used. |
| 10 | **Buyables** | Two separate paths. (a) The *Add* tool combobox: wall-buy, box, Wunderfizz, armor, perk. It has **no PaP and no crafting table**. (b) *Buyables* tab > kind > *Add on map (click)*, which has every kind and snaps to walls. | 3 to 4 | Weapon names (Picker helps). Perk ids versus display names. That armor, Wunderfizz and crafting do **nothing** at runtime (the hint text says so in small print). | **Bug:** the Add tool sets a perk's `name` to its id. For 8 of 215 perks (for example `electric_cherry_cell`, `warden_key`, `tommy_gun`, `monk_spirit`, `stone_cold`, `droid_companion`) `shop_index` then says the GSC will not find the name, and a wrong perk is sold. **Bug:** clicking *Apply* in the Selected tab on a PaP or crafting table fails with "kind must be one of: wall-buy, mystery box, wunderfizz, armor wall", because `M.BUY_KINDS` lacks them. |
| 11 | **Pads** | Cannot be made in the program. | n/a | n/a | n/a |
| 12 | **Save** | *Save* / Ctrl+S, with an auto history snapshot. | 1 | n/a | n/a |
| 13 | **Validate** | The *Validate* tab (updates on every edit) plus the *Checks* text box. Buyables, co-op and EE rows appear only after their own buttons (*Check buyables*, *Co-op check*, *Check steps*). | 1 to 4 | Which of the five check places to look at. | Navmesh and anchor problems never reach Validate. In the Checks box, the bad lines can sit below the OK lines and below the fold. |
| 14 | **Build** | *Build pack* (green, top right). | 1 + confirms | n/a | Projects with `builder: null` (5 of them, for example `imp_harvest_lf_v2`) say "This project has no pack builder." The build silently **adds a PaP** if none exists, **drops small boxes** near the start, **moves the start**, and **splits rooms** that are over budget. None of this shows on the canvas. |
| 15 | **Test** | Three buttons: *Test in BO7: OFF/ON* (a switch, with a dialog about F7 and Select Match), *Test in BO7 (one button)* (dry run, asks for a Select Match **row number**), and *Test in BO7: REAL run...* | 3 to 5 | The Select Match row number. That "one button" means a dry run. | n/a |

The happy path today (import a mesh, then Make it ready, then Build, then Test) takes about 25 to 35 clicks plus
several "write a copy? / open the copy?" dialogs. The program has 42 yes/no dialogs.

---

## 2. What I exercised

### Headless: a 3-room map from zero

The scratch script is in the session scratchpad (`mm\scratch_map.py`). All writes went to scratch: `M.MAPS_DIR`
was patched to the scratch folder and the build wrote to its own mod folder.

1. **New project.** There is no API for it. I had to copy the field list of an existing `imp_*.json`: `format`,
   `builder: import_pack`, `base_plan: None`, `anchor_bo3`, `anchor_bo7`, `budget{cap, base, visible, radius}`,
   `pads`, `import`. I had to look up internals for this.
2. **Rooms.** There is no `add_room`. I wrote `bounds{x0,y0,x1,y1,floor_z,ceiling_z}`, `zone` and `level` by hand.
   I had to look up internals for this.
3. **Walls.** `wall_boxes_from_line` + `add_wall` worked well.
4. **Doors.** `add_door` returned `opens: ['start']`, `zone_b: ''`. I needed `set_door_opens` (an internal) to make
   them valid.
5. **Validating before any spawns.** The log printed `BUILD PaP: ... had no Pack-a-Punch; added one` during a
   **validate** call. The auto-PaP message is printed by Checks too, which is confusing.
6. **Buyables.** `map_buyables.add_item` worked. I used the perk "juggernaut", which is not a perk id here; checks
   then warned "fallback headhunter (shop #0)". The id list has to be looked up.
7. **Checks.** The Checks box showed 4 OK lines. The red lines were "0 rooms mostly on navmesh" and "Navmesh fit:
   8%". `validate()` returned **no** navmesh problem. `auto_anchor` found 100% at `-4913 -7269 1234`.
8. **Spawn placer, dry run.** It skipped 2 of 3 rooms ("no host navmesh in the room"), because the anchor was
   never applied.
9. **Co-op check.** "NOT READY: 1 player spawn for 4 players; ps1 off the host navmesh".
10. **`map_import.build_pack(no_compile)`.** It reported OK. The 228 KB GSC kept only 1 of 3 zombie spawns. The
    start was moved 102 units, and I was never told about it in the editor.

### GUI screenshots

I ran the program in a subprocess, read-only: prefs, maps dir and edit lock were patched and history was off. I
took screenshots with PIL ImageGrab of the empty start screen, of every tab on the scratch map and on
`imp_harvest_lf_v2`, of Map settings and of Help. They are in the session scratchpad (`mm\shots\*.png`), which is
temporary. What they show:

- **Top bar:** 2 rows and 20 buttons. Beginner actions (Save, Build) sit next to expert ones (Port preflight, BO7
  paths, 3D export, Nav survey mod, Re-tile all). On the owner's PC an extra *Map Tools* combobox appears as well.
- **Tabs:** 9 tabs, with labels cut off at 1500 px ("Selectec", "Check:", "Validat(", "EE" shown as "Eł", "Mor").
- **Left panel:** one Layers checkbox (*Collision tiles*) draws as an **empty white bar**. The colour legend is
  cut off at the bottom of the window.
- **Checks tab:** a small results box, then 6 boxes of buttons, then 8 full-width export buttons (Hina manifest,
  mesh-stream prototype, loader ZIP...). About 25 buttons in all, most of them not for map making.
- **Validate on a real import:** every one of 15 rooms shows red "over budget" ("166/50"). Three different budget
  rules appear in the rows: per-room third, Settings tile budget, live cap.
- **Map settings:** raw numbers (anchor x y z, yaw, entity cap, host entities, visible entities, stream radius).
  There is **no host picker**.
- **Tooltips:** 6 buttons have none (`tips_missing`): Loader-ready handoff ZIP, Check 3D, Open 3D in Viewer, Check
  look score, Load live results, Look + live walls.
- **Counts:** 118 `ttk.Button` calls and 42 yes/no dialogs in `map_maker.pyw`.

---

## 3. Top 15 friction points, ranked by impact on ease and cost to fix

Effort: **S** is about 1 hour or less, **M** is about half a day, **L** is longer.

"Existing" names the module that already does most of the work but is hard to find or only writes a copy.

### 1. A map cannot be started from zero (impact: blocker, effort M)

There is no blank project and rooms are read-only. **Fix:**

- Add a *New blank map* button on the empty start screen and in the top bar. It asks for a title and a host (from a
  dropdown of friendly names: Ashes, Kowakujo, Paradox, Astra, Totenreich), makes an empty project with
  `builder: import_pack`, and runs auto anchor once rooms exist.
- Add a **Room tool** (R): drag a rectangle to make a room. The id, zone and name come from a counter ("room1"), and
  the level comes from the current Floor dropdown.
- In the Selected tab for a room: Name, Floor, Delete, plus drag handles on the corners to resize.
- Add `M.new_blank_project(title, host)` and `M.add_room(proj, x0, y0, x1, y1, level)` to the core.

**Existing:** `room_kits.place_kit` (3 starter kits) can seed a first room; `host_wizard.recommend` can pick the
host; `M.auto_anchor` can place it.

### 2. Anchor and navmesh problems are silent (impact: very high, effort S)

**Fix:**

- Run `auto_anchor` + `apply_auto_anchor` by itself when a project has anchor `0 0 0`, or when the navmesh fit is
  under 50%. Show the result in the status bar, with Undo.
- Add navmesh-fit and "room off navmesh" rows to `M.validate()` as **bad** rows, with a "Fix: Auto anchor" action.
- Sort the Checks box bad, then warn, then ok, and make it taller.

**Existing:** `M.auto_anchor` / `apply_auto_anchor`, currently only behind *Map settings > Auto anchor*.

### 3. Two buyable paths, plus two bugs (impact: high, wrong perk in game; effort S)

**Fix:**

- Remove the buyable kinds from the Add tool. The Add tool calls `map_buyables.add_item` for every kind, so PaP and
  crafting table work too.
- In `add_at`, stop setting `name=n`; let `make_record` fill in the display name. This fixes 8 of 215 perks being
  bought wrong.
- In `apply_props`, accept `MB.KIND_OF` kinds. This fixes the PaP / crafting table "kind must be one of" error.
- Grey out or label kinds that do nothing at runtime ("armor wall: shown only, not in game yet").

**Existing:** `map_buyables` (KINDS, add_item, snap_to_wall, validate).

### 4. Doors need the axis, room ids and a Ctrl-click list (impact: high, effort S to M)

**Fix:**

- Add a **Door tool** (D): drag across the gap in a wall. The program finds the two rooms on either side (with
  `map_import._touch` / `map_reach.door_rooms`), the axis and the width from the drag, and sets the price by depth
  (`map_doors_auto.depth_price`).
- Show the price as a label on the canvas; double-click it to edit.
- Never make a one-room door.

**Existing:** `map_doors_auto.propose` (fills `opens`, adds missing doors, prices by depth), currently only as a
`_doors` copy under *More*.

### 5. Every helper writes a copy (impact: high, effort M)

Auto doors, Auto place buyables, Auto spawns, Fix co-op spawns, Host wizard, Place levels, Split rooms, Fix links and
Make it ready all write `_doors`, `_buyables`, `_spawns`, `_coop`, `_levels`, `_split`, `_links`, `_rd` copies.
There are 175 files in `data\maps`, and *Open...* lists plans, look scores, markers and `host_*.json` too.

**Fix:**

- Default to **"Apply to this map"**: change the project in memory as one Undo step, and say so in the status bar.
  Keep "Save as copy" as the second button.
- Make *Open...* show only files whose `format` is `blackwing_map_maker`, with a recent-maps list.

**Existing:** every helper already returns the changed project dict; only the GUI wiring writes the copy.

### 6. "Start" means two different things (impact: high, effort S)

The match starts at `anchor_bo3`, not at the player spawns. **Fix:**

- Draw the start as a clear **START flag** that can be dragged.
- Keep `player_spawns[0]` and `anchor_bo3` in step: dragging either one moves both.
- Have *Fix co-op spawns* place the other 3 spawns around the flag.

**Existing:** `map_coop_check.fix_spawns`, `map_import.clear_start`.

### 7. Budget numbers nobody can act on (impact: medium-high, effort S)

"166/50" shows on every room, and three different rules disagree. **Fix:**

- Show one per-room traffic light: green "fits", amber "tight", red "too big". The red one comes with a **Split
  this room** button in the room's Selected panel, plus "Split all" in Validate.
- Move cap, host entities, visible entities and stream radius into Advanced settings.
- Use the same number (`map_import.unit_cap`) in Checks, Validate and the room labels.

**Existing:** `map_reach.split_over_budget`, `map_import.fit_rooms`.

### 8. Checks are in five places (impact: medium-high, effort S to M)

The places are: the Checks text, the Validate tab, Check buyables, Co-op check, and Check steps / Make it ready.
**Fix:** Validate runs everything (core, buyables, co-op, navmesh, EE) on every recheck, debounced. Each row gets a
**Fix** button that calls the matching existing helper (auto anchor, set door rooms, split room, place spawns, add
PaP).

**Existing:** all of the checkers and fixers.

### 9. The build changes the map silently (impact: medium-high, effort S)

The build adds a PaP, drops clutter near the start, moves the start and splits rooms. **Fix:**

- Before the build, show a "The build will also..." list.
- Do the same changes in the editor as proposals: draw a ghost PaP and offer "Place PaP here?".
- Stop printing "BUILD PaP" during validate/checks.

**Existing:** `map_import.build_pap`, `clear_start`, `fit_rooms`.

### 10. Build pack is a dead end for some projects (impact: medium, effort S)

Projects with `builder: null` (5 of them, including `imp_harvest_lf_v2`) get "This project has no pack builder."
**Fix:**

- When a project has `import` data or `base_plan: null`, treat it as `import_pack`, or offer "Make this buildable".
- Disable *Full check on the exact BO3 navmesh* for these projects, as is already done for import projects.

### 11. No host picker (impact: medium, effort S)

**Fix:** add a Host dropdown (friendly names) to *Map settings*. Changing it re-runs auto anchor in place, with
Undo, and shows the `host_wizard.recommend` score next to each choice.

**Existing:** `host_wizard.recommend`, `M.HOSTS_W2`.

### 12. Test flow: three buttons and a row-number prompt (impact: medium, effort S)

**Fix:** one **Test** button. It builds if the pack is older than the project, runs the dry run, then asks "Start
BO7 now?" for the real run. It uses the default Select Match row without asking; "Change row" goes in Advanced.
The ON/OFF switch becomes a status label.

**Existing:** `bo7_test_runner` (make_plan, run).

### 13. Too many buttons, no order of steps (impact: medium, effort M)

There are 118 buttons, 9 tabs with labels cut off, and export tools next to Save. **Fix:**

- A **step bar** under the title: 1 Host, 2 Rooms, 3 Walls + doors, 4 Spawns, 5 Buyables, 6 Check, 7 Build + Test.
  Each step shows a tick or a count of what is missing and opens the right tool.
- Move port and export tools into an **Advanced / Export** menu: Port preflight, BO7 paths, 3D export, Hina,
  mesh-stream, loader ZIP, handoff bundles, Nav survey mod, Re-tile all, look scores.
- Fix the blank Collision tiles checkbox and the cut-off legend. Use short tab names.

### 14. Floors, stairs and pads cannot be edited (impact: medium for multi-floor maps, effort M)

**Fix:**

- A **Floor** dropdown (0/1/2) that filters the canvas and sets the level of new objects.
- A **Pad tool**: click A, click B, optional door.
- A **Stairs** helper that makes a pad pair or ramp record between two floors.

**Existing:** `host_wizard.place_levels`, the pads drawing code, `map_import` pad handling.

### 15. Editing with raw numbers (impact: medium-low, effort M)

The Selected tab edits centre, half lengths and bottom/top z; doors "run along x"; yaw is typed in degrees.
**Fix:**

- Drag handles on wall ends and room corners.
- R rotates the selected buy or perk by 90 degrees.
- Show sizes as "512 x 256 (16 x 8 grid)".
- Hide z unless the Floor tool says otherwise.

---

## 4. Suggested order for the next hour

These are all S effort, and they remove the silent failures first:

1. **#3 buyable bugs** (perk `name`, PaP / crafting Apply): about 10 lines in `map_maker.pyw`.
2. **#2 auto anchor on create or open when the fit is low**, navmesh rows in `M.validate`, Checks sorted bad-first.
3. **#10** treat `builder: null` imports as `import_pack`.
4. **#9** stop the "BUILD PaP" message during checks; show "the build will add a PaP at X" in Validate as info.
5. Start on **#1**: `M.new_blank_project` + `M.add_room` in the core and a *New blank map* button. The Room tool
   (drag a rectangle) is the next block of work.

## 5. Already built but hard to find

| Need | Module / function | Where it is now |
|------|-------------------|-----------------|
| Best host + anchor | `host_wizard.recommend`, `M.auto_anchor` | Tools tab; button inside the Map settings dialog |
| Doors with rooms + prices | `map_doors_auto.propose` | More tab, writes a `_doors` copy |
| Zombie spawns on navmesh | `spawn_placer.place`, `map_reach.spawns_for_rooms` | Checks tab (two buttons) |
| PaP / box / perks / wall-buys | `map_buyables.auto_place` | Buyables tab > Auto place..., writes a `_buyables` copy |
| 4 co-op spawns | `map_coop_check.fix_spawns` | More tab, writes a `_coop` copy |
| Unreachable rooms | `map_reach.propose_link_fixes` | Checks or Validate > Fix links... |
| Over-budget rooms | `map_reach.split_over_budget` | Checks > Split over-budget rooms |
| Whole pipeline | `map_ready.run` | Checks > MAKE IT READY, writes a `_rd` copy |
| Starter rooms | `room_kits.place_kit` / `seed_kits` | More tab, last box (scroll) |
| New map from a mesh | `map_import_wizard.run_wizard` | More tab > New map (import wizard)...; not in the top bar |
