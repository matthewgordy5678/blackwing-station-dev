# Blackwing own maps: the scripts

Scripts and menu files for our own Zombies maps in Black Ops 7 (Kronos): The Giant, Nacht der Untoten, Kino der Toten, Harvest Feast, Blackwing Station, Mustafar, Yuletide of the Dead and Toontown. Offline and private matches only.

## Load them
1. Copy `blackwing_own_maps`, `bw_zombie_walk` and `blackwing_menu` from `mods/` into `<BO7 Kronos>\cod25\kronos\mods\`.
2. Turn all three on in the launcher's Library. They need the Stock Mod Zones loader.
3. Restart the game. The first start takes some minutes, because Kronos compiles the big map script.

**The scripts alone are not a map.** Rooms, models, floors and pictures come from the games, so they are not in this repository. Make them from your own install with `tools_src/tools/bw_one_click.pyw`. The menu hides a map until its model packs are switched on.

The tested loader (Stock Mod Zones 4.51) takes only **two** maps on a level of their own at a time, in folder name order. Switch the other `bw_own_level_*` mods off.

## New on December 25
- **The Giant:** the bridge comes down when the power is on, with walk points for the bridge and the upstairs room. The floor under it and the bridge model are part of the map files, not of these scripts.
- `mod.json` and the menu files are here now, so Kronos can load the folder as a mod.

## State
Nacht and an earlier version of The Giant were played. The bridge compiles and passed the file checks, but was not played yet.
