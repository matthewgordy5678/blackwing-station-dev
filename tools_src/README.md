# Blackwing Station BO7 Prototype

## Current state

This folder contains BO3 source-room references and an experimental BO7 prop blockout. It is not a standalone or fully playable BO7 map. BO7 World Builder can place props and save layouts, but it does not import BO3 brush maps or create a new map's collision and zombie navigation mesh.

The smallest viable route is a room-like overlay on an existing BO7 Zombies map, placed inside its walkable/navmesh area. Keep that map's floor, collision, and navigation. Materials are deferred. A prop blockout still needs an in-game placement and collision check before calling it playable.

## Spawn Bay artifacts

- `data/room_sources/blackwing_station/spawn_bay_room_source.map`: source-only Radiant slice; the extractor selected 17 brushes.
- `data/room_sources/blackwing_station/spawn_bay_room_brief.json`: source bounds, two connections, and gameplay placement references.
- `D:\zm_bo7_map_export\blackwing\rooms\spawn_bay\`: source export with room metadata, OBJ, MTL, and textures. It reports 34 brushes and 23,207 triangles. The difference from the Radiant count comes from different extraction filters.
- `data/spawn_bay_proto_v2.json`: 34 source brush AABBs converted into 89 approximate BO7 prop placements after doorway and estimated gameplay-clearance filtering.
- `scripts/zm_blackwing_proto_v2.gsc`: generated opt-in prop loader. The same updated script is synchronized to the Kronos mod at `C:\BO7 Kronos\cod25\kronos\mods\blackwing_rooms\scripts\zm_blackwing_proto_v2.gsc`; the previous active copy is backed up under `C:\BO7 Kronos\backups\spawn_bay_v2_sync_20261128_2303\`.

The blockout uses the Forge Tool pool model names `construction_hatch_metal_80x80` and `pillar_concrete_64x256`. Their actual dimensions, pivots, visual fit, and collision remain unverified. The converter uses AABBs, so it is a coarse visual approximation, not a brush-faithful port.

The loader is opt-in: `bw_proto_v2` defaults to off. With the prototype mod loaded, setting it to 1 spawns the blockout around the host player's origin; setting it back to 0 removes the props. The optional world anchor is only useful if BO3 coordinates happen to match the current BO7 map. The script has not been compiled or tested in-game after this sync.

## What the blockout does not provide

It does not create working doors, player starts, zombie risers, perks, wall-buys, Mystery Box, baked lights, collision brushes, or navmesh. The exported feature coordinates are references only. Forge can place script models and can query an existing navmesh, but props cannot create new navigation. Use only an existing BO7 Zombies map's walkable area for the first slice.

## Next Spawn Bay milestone

1. In a private Zombies match, confirm the prototype mod script links and leave `bw_proto_v2` off until ready.
2. Use F8 World Builder to inspect a single pool model and its collision, then save and reload a tiny layout.
3. Select a broad, walkable area on the existing map. Place the Spawn Bay blockout there and check that it does not cover the stock route or trap the player.
4. Verify a zombie can reach/chase the player on the existing navmesh. Only then add one native perk or wall-buy interaction.

The current 89-prop blockout has only static, estimated clearance checks. No compile or game test was performed during the update. Do not treat it as playable until the in-game checks above pass.

## Other room references

The project includes room-source slices for Blackwing Station, Mustafar, and Harvest Feast. Main Hallway is the next Blackwing section after Spawn Bay; it should wait until the Spawn Bay overlay is checked in-game. Main Hallway and the other maps remain source/reference geometry, not playable BO7 sections.
