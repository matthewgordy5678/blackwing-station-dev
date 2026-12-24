"""Universal port: weapons, operators and maps of any game into one shape, then through the checks this project already has.

    adapters.py   thin: they only find and read the files of a game (Call of Duty / everything else) -> the same raw data
    model.py      readers for glTF, GLB, OBJ, FBX (through Blender); CAST and SEModel use bw_operator_rig.read_model
    bones.py      bone names -> BO7's, sockets that are missing, the human skeleton, the weapon attachment bone
    assets.py     pictures -> DDS, clips -> one frame rate and one set of slots, sounds, numbers, voices
    port.py       weapon() and operator(): raw data -> CAST + glTF + DDS + manifest
    maps.py       any map -> zones, spawns, doors, buys (mp_to_zm.py) + collision + DDS + map_manifest.json
    registry.py   the place of every map: host_map_registry.json, own folders, locked while they are built
    isolation.py  every map alone: own name zm_bw_<map>, own worldspawn, floor, light and lists; no host map; two maps share nothing
    schema.py     the three manifests, field by field, and the check that two of them have the same shape
    check.py      rig-results.json, budgets, DDS heads, co-op code, hand-off folder

Files only. Nothing here starts BO7, writes into its folders, or shows that BO7 loads the result:
every manifest says offline_only = true and live_verified = false.

    py -3.12 -m bw_port weapon   <file or folder> --out <folder> [--preset x.json]
    py -3.12 -m bw_port operator <file or folder> --out <folder> [--preset x.json]
    py -3.12 -m bw_port map      <file or folder> --out <folder> [--entities x.json] [--extinction preserve|zombies]
    py -3.12 -m bw_port compare  <manifest> <manifest>
    py -3.12 -m bw_port isolate  <map folder> [<map folder> ...]"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
VERSION = "1.0"


class PortError(ValueError):
    """one sentence for the user"""
