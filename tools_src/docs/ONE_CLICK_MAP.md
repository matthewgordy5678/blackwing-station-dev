# Blackwing One-Click Map

Takes a Black Ops 3 Zombies map into Black Ops 7 (Kronos) with one button. Files only: it never reads or changes the
memory of the game, never changes a game or Kronos program, and never starts BO7 by itself.

## Use it

1. Close BO7 and the Kronos launcher.
2. Start **Blackwing One-Click Map** (`tools\bw_one_click.pyw`).
3. Pick a map. The list says how far each one is.
4. Press **Put this map into BO7**. When everything passed, it asks once before it changes your Kronos folder.
5. Press **Open Kronos**, then in BO7: Zombies > Select Match > the map.

If it stops, it says why in one sentence. Press the button again and it goes on from there.

| Button | What it does |
|---|---|
| Only make the package | everything up to the checked package, nothing goes into Kronos |
| Load this map | switches your mods so that this map is the one that loads (all real BO3 maps share one BO7 map, so one at a time) |
| Take it out | undoes the install. Your files come back; zone packs stay on the drive, switched off. Nothing is deleted |
| Stop after this step | stops cleanly between two steps |

## Two kinds of maps

- **Real BO3 maps** use the rooms out of your own BO3 (The Giant, Harvest Feast, Kino, Nacht, Mustafar, Blackwing Station ...).
- **Rebuilt from BO7 props** are Map Maker projects (Naboo, Tantive ...): look-alike pieces of BO7 at the same places. They go in as two
  mods that belong together: one holds the walls that stop you, the other what you see. The tool builds, switches and takes out both.
  In the Map Maker, **One-Click: put this map into BO7...** opens this tool with your project picked. The map then starts by itself in
  every solo match on its host map (Naboo and Tantive: Paradox Junction) until you take it out.

## What it checks before anything goes into Kronos

- every zone file is exactly the one that was built (SHA-256), has the name Kronos asks for and is loaded with one map only
- rooms and collision stand at the same place, and every room stands where its piece of the BO3 map is
- the rooms cover the whole walk plan and have the size and detail of their piece. Rooms made between 12-13 and 12-22 are broken (39 times
  too small); the tool sees that, keeps the old folder under another name and makes the map new
- every walk point is dropped on the finished collision file: does a player stand there?
- between the walk points too: a player of real size on every piece of the floor plan. Gaps a player falls through are closed by the tool,
  then measured again. For maps that are in Kronos already the tool only tells you about them
- walk test: the doors are bought one after the other, like a player does; windows, machines and wall guns out of reach are listed
- no mod that is switched on has a compiled script without its name inside: BO7 would start none of our maps
- the script compiles the way Kronos compiles it, BO7 knows every function in it, and there is no written `0` (Kronos reads that as "undefined")
- the menu file has room for the map, and the changed Lua files are good Lua
- the map fits: zone packs, model points, script memory (4 MB for all mods together) and the 64 script places
- look-alike maps: the script really places its walls, rooms where zombies would stand still, spots with too many things at once

A map that fails one of these is not installed. **A map that passes them is not proven to play well: only a match shows that.**

## After a match

Only a match shows whether a map plays. Then these two read the game's logs and say what happened:

```
py -3.12 tools\bw_match_doctor.py
py -3.12 tools\tour_report.py imp_naboo_temple_v2_rd --no-md
```

The second one is for maps rebuilt from BO7 props; the map is only good when it says PASS ("NOT RUN" = nobody tested it yet). Leave **The map
tests itself in the next match** ticked for the first match: the wall pieces of Paradox Junction (Naboo, Tantive) stopped a player in only 1 of 4
tests so far. The match then
moves you through the rooms, pushes against walls, opens a door, and the report names dead spawn rooms, doorways zombies can not pass and
walls that let you through.

## When it says it needs your approval

Making new zone files uses the BO7 linker. It only runs while your own approval file is valid. You renew it with
`tools\bw_owner_auth_renew_20261217.ps1`; the tool can not do that for you.

## Without the window

```
py -3.12 tools\bw_one_click.py list
py -3.12 tools\bw_one_click.py run zm_asylum --stage
py -3.12 tools\bw_one_click.py install <package folder>
py -3.12 tools\bw_one_click.py choose zm_theater
py -3.12 tools\bw_one_click.py undo zm_asylum
py -3.12 tools\bw_one_click.py lookalike imp_naboo_temple_v2 --stage
```

Rooms, models and pictures come from your own BO3. The packages are for this PC only; do not publish them.
