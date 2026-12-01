# How to import a map into BO7 (Map Maker)

This guide is for getting a map from any game into Black Ops 7 with the Blackwing Map Maker.

## What you get in BO7 (read this first)

- **Walls you can't walk through.** They are invisible: BO7 brush clones placed where the map's walls are.
- **Doors you buy with Essence.** Hold USE at the doorway. The price goes up the deeper the door is into the map.
- **Teleport pads** between floors. BO7 has only one ground, so every extra floor sits somewhere else on that ground, and a pad takes you there.
- **Look-alike props.** BO7 props that are close in shape and size to the map's own (crates, statues, consoles...).
- **Zombies** walk on the host map's own ground. They only reach rooms that sit on the host's walking area (the "nav fit").

What you do NOT get today: the map's own look (its models, textures and lighting). BO7 / Kronos cannot load new models yet, so you are standing in the host map's scenery with your map's walls around you.

## Step 1: export the map from its game

You need the map as one mesh file: **.obj**, **.glb** or **.gltf**.

| Game engine | Tool | Notes |
|---|---|---|
| Call of Duty | Greyhound | export the map (with its models placed) as .obj or .glb |
| Unreal (Fallen Order, Survivor, ...) | FModel | level export as .glb or .gltf |
| Frostbite (Battlefront II 2017, Kyber) | Frosty | export the level meshes with their placements |
| Our BO3 maps | already done | `D:\zm_bo7_map_export\<map>\whole_map\<map>.obj` |
| Star Wars Battlefront 1 / 2 (2004-2005) | swbf_tools unmunge, then `tools\swbf_level_to_obj.py <level folder> <out.obj>` | reads the level's own placements (.wld / .lyr) and meshes (.msh); example: Tantive IV |

- **.fbx** is not read. Open it in Blender (File > Import > FBX), then export it as glTF Binary (.glb).
- Export the whole placed level, not single models. A lone building works too (you get that building on a plaza).

## Step 2: Import

1. Open **Blackwing Map Maker** (in `Blackwing Tools`, or from Blackwing Studio).
2. Click **Import map...** and pick the .obj / .glb file.
3. Give it a title. Leave **Units** and **Up axis** on *auto* unless the result looks wrong:
   - tiny map: set Units to *m*;
   - map lying on its side: switch Up between *y* and *z*.
4. Optional: a **markers file** (.json). It can set:
   - the start spot;
   - zombie spots;
   - doors;
   - extra prop meshes;
   - an `area` (x0 y0 x1 y1) that cuts away big backdrops and terrain.

   Example: `data\maps\imp_mustafar_markers.json`.
5. Optional: turn on **Use play-area crop** and enter `x0, y0, x1, y1` in converted game units. Everything outside that rectangle is discarded before room generation. If a marker file is selected, Map Maker writes a separate derived marker JSON with this `area`; your original marker file is unchanged.
6. Click **Import**. A big map takes about a minute.

The Map Maker then shows the map from above: rooms, walls, doors with prices, pads (cyan), spawns and props. It also picks the **best BO7 host map** by itself: the one whose walking area fits your map best.

## Step 3: check and fix

- The **Checks** tab lists problems (red), warnings (yellow) and OKs (green):
  - rooms you can't reach;
  - doorways that are blocked;
  - spawns inside walls;
  - how much of the map sits on the host's walking area.
- The **Full check on the exact BO3 navmesh** is only for Harvest/BO3 projects. Imported-map projects use their selected BO7 host's navmesh; use their regular Checks summary and the in-game self-test instead.
- Drag things to move them.
- Draw extra walls, add buy spots, perks or zombie spots, and change door prices in the right panel.
- The **BO3 assets** tab shows which BO7 prop stands in for each original model. Double-click a row to choose another.

## Step 4: Build pack

Click **Build pack**:
- It makes the test mod in a staging folder (`D:\zm_bo7_staging\mods\blackwing_import_<name>`).
- It checks the script (it must say compile OK, GetZero 0).

Nothing goes into the game yet.

For a better host fit, the command line has `map_import.py build <project> --level-fit`. It puts each floor on its own best patch of the host's walking area and makes a separate `_lf` pack. For large floors, add `--chunk` (or `--chunk <cells>`) to split them into safe-sized pieces. The Map Maker GUI does not expose these build options yet; the main-PC tool owner has the UI/core integration proposal.

## Step 5: Test in BO7

1. Click **Test in BO7** to switch on the test pack. Say **Yes** to the self-test question if you want the automatic check.
2. **Pick the map IN THE MATCH, not in the lobby.** (Changed 11-30.)
   1. In the Zombies lobby, go to **Select Match** and start the host map and mode that your map needs (see the table below). Play solo.
   2. Wait until you are standing in the match.
   3. Press **F7** to open the Blackwing menu, go to the **PLAY** tab and highlight **Our Maps**.
   4. Press **Left / Right** until your map's name shows.
   5. Press **Enter**. The status line says "Loading ... here". Within about 2-30 seconds the map switches on and you are moved to its start.

   Picking in the lobby does **not** work: BO7 forgets the choice when the match loads. If you pick there, the menu only tells you which match to start; you still have to pick again in the match.
   Do not start a match from inside F7 either; that hangs on the loading screen.
3. A map only builds on its own host map. If you press Enter on the wrong host, nothing happens.
4. Rooms then load around you as you walk (see "Rooms load as you walk" below). The first room appears at your start; the rest appear when you get close.
5. The self-test (about 1-2 minutes) ends with one line, also in the log as `geo_imp_<name>_st`:

   `selftest: walls B/N blocked, door OK, pad OK, nav rooms R/T`

6. Click **Test in BO7** again afterwards to switch it off. Start an unrelated map once to confirm the import remains off there.

### The 6 maps in F7 > PLAY > Our Maps

In this order (Left / Right goes through them):

| # | Name in F7 | Host map (Select Match) | Mode to start |
|---|---|---|---|
| 1 | Blackwing Station (on Ashes) | Ashes of the Damned | Standard > Solo |
| 2 | Mustafar (on Paradox Junction) | Paradox Junction | Standard > Solo |
| 3 | Harvest Feast (on Kowakujo) | Kowakujo | Standard > Solo |
| 4 | The Giant (on Ashes) | Ashes of the Damned | Standard > Solo |
| 5 | The Giant (Ashes Farm, Survival) | Ashes of the Damned, Vandorn Farm | Survival > Solo > Vandorn Farm |
| 6 | Harvest Feast (Kowakujo Castle, Survival) | Kowakujo, Tenshu (the castle) | Survival > Solo > Tenshu |

Numbers 1-4 are the "full map" versions: they spread out over the whole host map. Numbers 5 and 6 are squeezed into the one small play area that Survival uses, so they are tighter (see the room budget below).

### All host maps

| Host map (internal name) | Name in Select Match |
|---|---|
| zm_sat_firefly | Ashes of the Damned |
| zm_sat_ruby | Astra Malorum |
| zm_sat_mantis | Paradox Junction |
| zm_sat_locust | Totenreich |
| zm_sat_hornet | Kowakujo |

### Rooms load as you walk (the room budget)

BO7 can only hold a limited number of objects ("entities") in a match at once, about 900. Every invisible wall piece of an imported map is one of those objects, and so is every prop, machine and zombie. So the whole imported map can never be there at the same time. Instead:

- **The map is cut into rooms.** Only the rooms near you are built. When you walk towards a room, it is built; when you walk away, a far room is taken down to make space. This is the "streaming".
- **Nearest first.** If space is short, the room nearest to you wins, and a far room nobody is standing in gives way (after it has been up for at least 10 seconds, so rooms don't flicker).
- **How much space is left over.** The host map already uses most of the objects for its own things. The loader stops at 740 objects (820 minus 80 kept spare), which leaves:
  - **Standard matches: about 330 free** for our rooms.
  - **Survival matches: about 225 free.** Survival keeps more of its own things in the arena, so there is less room.
- **What that means for Survival maps.** In Survival every room is kept to at most half of the free space (about 110 wall pieces), so two rooms always fit side by side. Rooms there load when you are within about 300 units (600 in Standard). The Giant (Farm) is cut into 41 small rooms and Harvest Castle into 43.
- **What you see.** Walls can pop in a second or two after you enter a new area, and a wall near a doorway may be missing until the room behind you is taken down. That is normal. If a room never appears, the log says why (for example "needs 77, 30 free").

## Example: a whole level from another game (Tantive IV, Battlefront II 2005)

1. `py -3.12 tools\swbf_level_to_obj.py D:\zm_outbreak_downloads\swbf_tools\out_tan\tan1 D:\zm_bo7_map_export\swbf_tan1\tan1.obj`
   This writes 111 placed objects and 92 612 triangles.
2. Import it with **Units: m**, **Up: y** and **Ground plane: off** (command line: `--units m --up y --ground-plane off`). Battlefront levels are in metres, and a spaceship has no ground around it.
3. Result:
   - 11-30 rebuild (un-mirrored OBJ): 92 rooms, 28 doors, 6 pads, 45 props, 2500 wall pieces.
   - Host: Astra Malorum, with 63.7% of the floor on the host's walking area after `--level-fit`. Every room is reachable and no doorway is blocked.

## Working machines and markers

- Perk machines, the Mystery Box and Pack-a-Punch in the map (meshes named like `vending_*`, `magic_box`, `packapunch`) become working use points: hold USE to buy.
- A markers file can add them without a mesh: `{"pos": [x, y, z], "kind": "perk" | "box" | "pap" | "wallbuy", "what": "...", "cost": 950}`. It can also add a plain prop: `{"pos": ..., "bo7_model": "..."}`.
- Marker doors keep their own `cost`.
- For our own BO3 maps, `map_import.py markers-from-export D:\zm_bo7_map_export\<map> --markers <in> --out <out>` adds every perk, wall-buy, box and PaP.
- Entity budget: props give way so that a room of 150 wall pieces fits next to them and the machine models (at most 30; wall-buys have no model), under the loader's work cap (820 - 80) with 40 spare for zombies. Bigger rooms are split.

## Known limits (11-30 afternoon)

- **Nav fit.** Zombies only reach rooms that sit on the host's walking area. The best so far is Mustafar on Paradox Junction: 90 of 135 rooms in the game's self-test.
- **Narrow walkways.** BO7's blocking pieces are 70-130 units thick, so very narrow walkways can close up. The Checks tab lists those rooms.
- **Entity budget.** About 330 objects are free for walls in a Standard match and about 225 in Survival. Rooms load one or two at a time around you, so expect walls to appear as you walk (see "Rooms load as you walk" above).
- **Lobby pick.** Choosing Our Maps in the lobby does not carry into the match. Always pick in the match (F7 > PLAY > Our Maps > Enter).
- **Rex Infernus (zm_sat_scarab)** cannot be used: none of its brush pieces block players reliably. The host search skips it.
- **Totenreich** walls are 98-129 thick and seal narrow corridors, so the host search counts its fit at 60%.
- **Props** appear only where the host map has a matching BO7 prop catalog: Ashes, Astra Malorum, Kowakujo, Paradox Junction.
