# Blackwing BO7 Port Work: Room Source Slices

These are source-only Radiant room slices extracted from the BO3 maps. They are staging references for a BO7 rebuild, not compiled or playable BO7 maps.

## Included

- `data/room_sources/blackwing_station/`: 197 room source files
- `data/room_sources/mustafar/`: 33 room source files
- `data/room_sources/harvest_feast/`: 19 room source files
- `data/room_sources/room_source_manifest.json`: room names, display names, brush counts, and output paths
- Room briefs for Spawn Bay and Main Hallway with source bounds, connections, and feature references

The extractor retains brush geometry and material names. It does not convert gameplay entities, BO3 models/materials, collision, lighting, navigation, or runtime behavior into BO7 assets.

## Current room-by-room status

### Spawn Bay

Source bounds are X/Y -512..512, floor Z 0, ceiling Z 192. The source export reports 34 brushes and 23,207 triangles; the separate Radiant slice has 17 brushes because its extractor uses a different filter. The exported room also records two door connections, player start/respawn points, zombie risers, a perk, a wall-buy, a Mystery Box, and lights.

The current v2 experiment turns the 34 source brush AABBs into 89 placements of two Forge-pool props. Its converter filters the source door volumes and estimated player/gameplay keep-outs; the latest static pass found no intersections with those estimated volumes. Floor panel centers are z=8 and ceiling panel centers z=184. These results depend on assumed model bounds/pivots and clearance envelopes, so they do not establish actual collision or safe traversal.

The v2 script is opt-in via `bw_proto_v2`, and the corrected generated script has been copied to `C:\BO7 Kronos\cod25\kronos\mods\blackwing_rooms\scripts\zm_blackwing_proto_v2.gsc` with a backup under `C:\BO7 Kronos\backups\spawn_bay_v2_sync_20261128_2303\`. No compile or game test was performed after the sync. The layout is still a prop blockout, not a playable room.

### Main Hallway

The source slice is `data/room_sources/blackwing_station/main_hallway_room_source.map` with 17 brushes. It connects from Spawn Bay at `(0,520,48)` for 750 points and leads to Mid Hub at `(0,2040,48)` for 1,000 points. The planned vent scare, Bacta station, and sealed lab door are source references only. Keep this section staged separately until the Spawn Bay blockout passes an in-game check.

## BO7 constraints and next milestone

Forge World Builder supports manual prop placement and per-map layout save/load. It does not import the BO3 `.map` geometry or build a new map. Spawned script models do not add brush collision, and `getclosestpointonnavmesh()` queries an existing map navmesh rather than creating one.

The smallest useful test is a Spawn Bay-like prop overlay inside an existing Zombies map's walkable/navmesh area. Preserve the stock floor and route. First verify one prop's collision and layout save/load in World Builder; then place the blockout and check player clearance and zombie navigation. After that, add one native perk or wall-buy interaction. Custom doors, baked lighting, and a standalone map require separate BO7 support.

Materials are deferred as requested. No BO7 compile or game test has been performed for these room artifacts.
