# Blackwing own maps: the scripts

Scripts and menu files for our own Zombies maps in Black Ops 7 (Kronos): The Giant, Nacht der Untoten, Kino der Toten, Harvest Feast, Blackwing Station, Mustafar and Yuletide of the Dead. Offline and private matches only.

## Load them
1. Copy `blackwing_own_maps`, `bw_zombie_walk` and `blackwing_menu` from `mods/` into `<BO7 Kronos>\cod25\kronos\mods\`.
2. Turn all three on in the launcher's Library. They need the Stock Mod Zones loader.
3. Restart the game. The first start takes some minutes, because Kronos compiles the big map script.

**The scripts alone are not a map.** Rooms, models, floors and pictures come from the games, so they are not in this repository. Make them from your own install with `tools_src/tools/bw_one_click.pyw`. The menu hides a map until its model packs are switched on.

The tested loader (Stock Mod Zones 4.51) takes only **two** maps on a level of their own at a time, in folder name order. Switch the other `bw_own_level_*` mods off.

**Toontown is not in Select Match yet.** Its script, colours and map picture data are here, but it has no row in the menu, so it can not be started from there. Raid, Nuketown 2025, Hijacked and Shipyard have no loading picture of their own and start from the Standard and map lists only, not from Cursed.

## New on December 25
- **The Giant:** the bridge comes down when the power is on, with walk points for the bridge and the upstairs room. The floor under it and the bridge model are part of the map files, not of these scripts.
- `mod.json` and the menu files are here now, so Kronos can load the folder as a mod.

- Fixed after a review: zombie walking no longer shares its variables with the Enemy Maker, start places are made after the script is ready for them, Toontown looks for its right models, and the minimap hides behind menus and comes back.

## State
Nacht and an earlier version of The Giant were played. The bridge compiles and passed the file checks, but was not played yet. The review fixes are checked in files only.
