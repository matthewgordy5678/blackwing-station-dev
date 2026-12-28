# Blackwing Linker

Our own program that turns models (.cast) and pictures into a BO7 pack (.ff). File: `tools/bw_linker.py`. No other linker is started, copied or needed.

**Status: tested on files, never played in BO7.**

## Use
- **Command line:** `py -3.12 tools\bw_linker.py link --name kmod_x --materials materials.json --model name=file.cast --out folder`, `... check file.ff`

## Material settings
The settings BO7 uses for a solid surface are not in the code. They came from the game, so they are not in this repository. Take them once from a pack you have that holds a plain solid model (it makes `bw_linker_values.bin`): `py -3.12 tools\bw_linker.py learn some.ff`.

## What it makes
Pictures (BC3 with smaller sizes), plain and glowing solid materials, models with one bone or a skeleton (255 bones, 8 per point).

## What it does not make
Animations, effects, collision, worlds, see-through materials. It stops and says so. Animations still go through the old linker.

## Checks
- Every pack is read again by a second reader and compared with the source (triangles, places, directions, picture places, bone strengths) before it gets its name.
- Against packs of the old linker (Thunder Gun, alien scout): all materials, model headers, bone names and the name list are equal. Bone turns are equal except for the sign, which means the same turn. Places differ by rounding only.
- Neighbouring triangles are grouped more tightly than by the old linker: the boxes of the groups are 0.28 to 0.96 of the old size on every bigger surface, a little bigger (1.15) on one small one. The game can skip more of what is not seen; the gain in fps is not measured.
- 46 Toontown models in one pack: 2.6 s.
- Tests: `py -3.12 -m unittest tools.tests.test_bw_linker`

## Limits
The place of the publisher signature holds filler, so a pack needs a loader that skips that check, the same as before. The biggest pack that ever ran had 236 MB; above that it warns.
