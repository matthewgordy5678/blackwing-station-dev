# Decision memo: real BO3 geometry in BO7 (gates G1 and G2)

For the owner, 11-29. One page. The details are in `real_geometry_roadmap.md` sections 11-13.

## The question

Option **(b)** means swapping our BO3 rooms into an existing BO7 model while the game runs, so the real BO3 walls and floors show up in BO7. It needs two permissions from you:
- **G1:** our own native code (a DLL) running inside the Kronos game process.
- **G2:** reading the running game's memory to get an unprotected copy of `cod25-cod.exe`, so we can find the engine functions that load meshes.

The hard limits stay in force either way: offline only, never touch anti-cheat or online services, and no changes to game or Kronos binaries without your explicit decision.

## What we now know for certain (tested today, no game launched)

1. **We can read BO7 models down to the byte, offline.** Our own tools opened the zm_sat_firefly zone and decoded three large props: a 691 cm gate, a 6,892-vertex garage piece and a box. For each one, every vertex, normal, UV and triangle matches what GrayWolf exported. This holds in both the Steam build and Kronos's own build. So **the data format is no longer a blocker**: we know exactly how to write a mesh in BO7's packing.
2. **Every one of the three props is streamed** from the `.xsub` packages. None is stored inside the map zone. A swap therefore has to hook the game's streaming and GPU upload (meshlets, culling data, ray tracing), not just edit a block of memory.
3. **Layouts move between game updates.** The same model record shifted by 8 bytes between the original BO7 files and the current patch. Native code written against one build breaks on the next one.
4. **Collision would still not be solved.** BO7 world collision is Havok 2024 physics shapes, and nothing public can write those. Collision stays on our brush clones (option c) whatever we decide.
5. **The BO3 side is fully solved.** We now read our compiled BO3 maps exactly, for all three: draw triangles, every collision brush (including 314 / 1,180 / 980 invisible clip brushes the old export missed) and the zombie navmesh (walkable polygons). This feeds option (c) straight away.

## What (b) would still cost if you said yes

- **G2 is unavoidable.** The game exe is encrypted (Arxan). Without an unprotected copy we cannot find the mesh-loading functions.
- **Getting that copy means reading a protected, anti-tamper process while it runs.** That is the area our "never touch anti-cheat" limit is there to protect. There is also a Kronos kernel driver in the same process.
- **G1 then means our DLL hooking beside Kronos's 24 hooks.** Expect crashes and integrity alarms, and it has to be redone after every BO7 or Kronos update.
- **Effort:** about 4-6 months to one real room, with a real chance of failure on the streaming or GPU side, plus days of repair after each update. It gives visuals only. Collision and navmesh stay as they are in (c).

A cheaper variant exists. We could replace a prop's streamed mesh inside Kronos's private copy of the game files, with no code at all. But the signed zone fixes the vertex count, face count and bounding box, so we could only reshape an existing prop inside its own box, not build rooms. It also means editing game data files. **Not worth it now.**

## Recommendation

- **G2: No.** It cannot be done without working against the game's anti-tamper protection, and that is outside our hard limits.
- **G1: Not now.** Without G2 there is nothing for native code to do.
- **Keep building (c)** with the new exact data:
  - the real collision boxes from the compiled maps, instead of the `.map` estimate;
  - the navmesh polygons for spawn checks and teleport pads.
- **Keep the monthly Kronos watch.** If Kronos ever adds model or zone loading, our now-proven BO7 mesh encoder turns (b) into a few weeks of work instead of months, with no G1 or G2 needed.

**Your call:** confirm "G1 not now, G2 no, continue (c)". Or tell us otherwise and we will write the detailed plan first, before anything runs.
