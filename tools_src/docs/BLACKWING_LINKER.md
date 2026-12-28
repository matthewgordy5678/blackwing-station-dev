# Blackwing Linker

Our own program that turns models (.cast) and pictures into a BO7 pack (.ff). File: `tools/bw_linker.py`. No other linker is started, copied or needed.

**Status: tested on files, never played in BO7.** Station 2: STAGED, NOT COMPLETE.

## Use
- **Custom FF Maker:** the box "Use the Blackwing Linker" is ticked. Untick it for an outside `bo7-linker.exe`.
- **Every other maker** (guns, characters, maps) keeps the old linker until a pack of ours passed one live test. To use ours now: setting `bo7_linker` = `blackwing`, or `BW_BO7_LINKER=blackwing`. A PC without `bo7-linker.exe` uses ours by itself.
- **Command line:** `py -3.12 tools\bw_linker.py link --name kmod_x --materials materials.json --model name=file.cast --out folder`, `... check file.ff`

## Material settings
The settings BO7 uses for a solid surface are not in the code. They lie in `tools/bw_linker_values.bin` on this PC (never on GitHub). On another PC take them once from a pack with a plain solid model: `py -3.12 tools\bw_linker.py learn some.ff`.

## Needed on another PC
The check reads every pack with GrayWolf's lists of BO7 record types. Set `BO7_ZONE_TABLES` to that folder (here: `C:\Tools\GrayWolf\app\zonekit\profiles\bo7`). Without them nothing is made.

## What it makes (1.1)
- Pictures (BC3 with smaller sizes), plain and glowing solid materials, models with one bone or a skeleton (255 bones, 8 per point).
- **Moves** (animations): `--move name=model=file.cast --scale 0.3937`, or `moves` inside a model in `linker_build`. Turning and shifting of bones. A move of more than 256 frames keeps its length in seconds and gets 256 stored frames; fast shakes in it get softer. Scripts play them with `scriptmodelplayanim( "name" )`. Event markers of the source are not carried over, the report names them.
- **Real metal and shine** (`--exact`, box in Custom FF Maker, `BW_LINKER_LOOK=exact`): metal, gloss and full size BC7 pictures by `bw_as_is.py`.
- **See-through materials**: `alpha` in a material = `cut`, `glass` or `soft`. This switches the exact look on by itself.

NOT PROVEN IN BO7: moves that lie inside the pack, exact look, cut-outs, glass and soft pictures. All of this is checked on files only. A pack with changed material flags closed BO7 on 12-28, so the exact look stays a choice until a live test.

## One-button test
Custom FF Maker, "Test one model...", or `py -3.12 tools\bw_test_pack.py make model.cast --moves idle.cast run.cast`: makes the pack and a small mod that shows the model in front of you on Ashes or Astra. It goes into the game only after a yes; "Take the test out" undoes it.

## What it does not make
Effects, collision, worlds, moves that change size. Colours painted on the points of a model are left out; the log and the report say so. It stops and says so.

## Checks
- Every pack is read again by a second reader and compared with the source (triangles, places, directions, picture places, bone strengths) before it gets its name.
- Against packs of the old linker (Thunder Gun, alien scout): all materials, model headers, bone names and the name list are equal. Bone turns are equal except for the sign, which means the same turn. Places differ by rounding only.
- Neighbouring triangles are grouped more tightly than by the old linker: the boxes of the groups are 0.28 to 0.96 of the old size on every bigger surface, a little bigger (1.15) on one small one. The game can skip more of what is not seen; the gain in fps is not measured.
- Moves: a one-frame and a relative move are the same as from the old linker byte for byte, apart from the name. All 16 alien moves are right at every frame. The old linker refuses more than 256 frames, markers and layers that are added on top; ours takes the first two (markers are only named).
- 46 Toontown models in one pack: 2.6 s.
- Tests: `py -3.12 -m unittest tools.tests.test_bw_linker`

## Live test (needs the owner's yes)
`staged/own_linker_1228/make_test.py` makes `D:/zm_bo7_staging/custom_ff/bw_linker_test`: the Thunder Gun and a 130-bone alien in front of the player, 25 s into a Zombies match. PASS = both are seen, whole, with the right pictures, and no crash. After that: `STATUS` in `bw_linker.py` changes and ours becomes the default everywhere.

## Limits
The place of the publisher signature holds filler, so a pack needs a loader that skips that check, the same as before. The biggest pack that ever ran had 236 MB; above that it warns.
