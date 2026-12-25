"""Halo: The Master Chief Collection. The level is exported by Halo's own editing kits or a model exporter (.gltf / .glb / .obj with its
pictures beside it); this only says what is special about Halo, the generic reader of maps.py does the rest. No game file is opened here.

  size      one Halo unit is ten feet. Exporters write other sizes too (the kits count 100 to a unit, some write metres): give --units then.
            The size is always told, so that somebody who knows the map can see whether it is right
  names     the kits mark helpers in the material name: +portal, +weatherpoly, $ fog, . portal are never drawn; # and % are see-through"""
import os
import re

from . import PortError

MODELS = (".glb", ".gltf", ".obj", ".fbx")
#        places and boxes of the multiplayer game, and helper shapes of the kits. Whole words only: "ballast" is no ball
DROP = re.compile(r"(?i)^\+|^[$.]|[$.]$|(^|[^a-z])(trigger(_?volumes?)?|objectives?|portals?|exactportal|weather_?poly|seam_?sealer|soft_?ceilings?|kill_?(volumes?|triggers?)|(flag|bomb|ball|hill|territory|oddball|koth|ctf|slayer|respawn|spawn|initial_?spawn)_?(stand|zones?|areas?|points?|locations?|volumes?|goals?|plates?)?|(weapon|vehicle|equipment|powerup|grenade)_?(pads?|spawns?|spawners?|racks?|points?)|forge_\w+|netgame_\w+)([^a-z]|$)")
SEE = re.compile(r"(?i)[#%]|glass|window|grate|grating|railing|fence|mesh_?floor|foliage|leaf|leaves|plant|vine|energy|shield|holo|light_?bridge|grav_?lift")
LIFT = re.compile(r"(?i)grav(ity)?_?lift|man_?cannon")


def ready(path, what=None, units="auto", log=print, **k):
    """-> (model file, what generic() has to know)"""
    if os.path.isdir(path):
        fs = [os.path.join(d, f) for d, _s, x in os.walk(path) for f in x if f.lower().endswith(MODELS)]
        if what:
            fs = [f for f in fs if what.lower() in f.lower()] or fs
        if not fs:
            raise PortError("no exported Halo level in %s: put its .gltf, .glb or .obj there, with its pictures" % path)
        path = max(fs, key=os.path.getsize)
    if not os.path.isfile(path):
        raise PortError("not there: %s. Export the level first, for example to halo_exports/lockout/" % path)
    return path, {"game": "halo_mcc", "units": "wu" if units == "auto" else units, "assumed": units == "auto", "drop": DROP, "see": SEE, "marks": LIFT}
