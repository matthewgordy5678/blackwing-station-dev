"""A Call of Duty map as GrayWolf writes it, in the form every later step wants (12-26). Used by the converter (maps.cod) and by the way into the BO7
build (map_port/others.py), so both read the same map.

Doors, boards, lifts: GrayWolf writes every script_brushmodel as a node brushmodel_<n>. In maps of BO1, BO2, BO3 and Ghosts its corners are measured
from the origin of its entity, and every later step (mp_to_zm.stand_brushes, bo3_own_map.place_brushes) adds that origin. In maps of World at War the
corners are measured from the zero point of the map, so the doors ended up twice as far out: on Nacht the door at 210 587 stood at 386 1173.
Plants, water, names: import_sources.walk_names. Without it the grass of Shangri-La and Shi No Numa was a wall, and painted walls of Nuketown were missing.
The edge of the map: play_area.py."""
import json
import os
import re
import struct

import numpy as np

import import_sources as IS
from . import play_area

NODE = re.compile(r"brushmodel_(\d+)")


def _origin(e):
    try:
        o = np.array([float(v) for v in str(e.get("origin", "")).split()], float)
    except ValueError:
        return None
    return o if o.shape == (3,) and np.isfinite(o).all() else None


def _parts(doc, ents):
    """[(node, its matrix, origin of its entity, middle of its shape)]"""
    import bw_gltf_transform as GT
    by = {e["model"][1:]: e for e in ents if str(e.get("model", "")).startswith("*")}
    out = []
    for nd in doc.get("nodes", []):
        m = NODE.match(nd.get("name") or "")
        o = _origin(by.get(m[1], {})) if m and "mesh" in nd else None
        if o is None:
            continue
        a = [doc["accessors"][q["attributes"]["POSITION"]] for q in doc["meshes"][nd["mesh"]]["primitives"]]
        if not all("min" in q and "max" in q for q in a):
            continue
        M = np.array(GT.local_matrix(nd), float)
        mid = (np.min([q["min"] for q in a], 0) + np.max([q["max"] for q in a], 0)) / 2
        out.append((nd, M, o, M[:3, :3] @ mid + M[:3, 3]))
    return out


def in_place(doc, ents):
    """do the moving parts stand at their place in the map already? Asked of the shapes themselves, not of the name of the game"""
    far = [np.linalg.norm(mid - o) < np.linalg.norm(mid) for _nd, _M, o, mid in _parts(doc, ents) if np.abs(o).max() > 200]      # near the zero point both look the same
    return len(far) > 0 and sum(far) > .8 * len(far)


def home(doc, ents):
    """moves them back to the zero point when they stand at their place already. -> how many were moved"""
    if not in_place(doc, ents):
        return 0
    rows = _parts(doc, ents)
    for nd, M, o, _mid in rows:
        M = M.copy()
        M[:3, 3] -= o
        nd["matrix"] = [float(v) for v in M.T.reshape(-1)]
        for k in ("translation", "rotation", "scale"):
            nd.pop(k, None)
    return len(rows)


def door_names(text):
    """The entity list of a map as text -> (the same with the door names every other map has, how many names changed). Eight of the ten doors of Shi No Numa
    (World at War) are called zombie_double_door, and their leaves <door>_door. Every later step knows zombie_door, and all parts of a door under the one name
    its use point aims at (Black Ops 3 wrote the same map that way): the others stayed shut, and behind them lay almost half of the map."""
    aim = {e.get("target") for e in IS.parse_entities(text) if e.get("targetname") == "zombie_double_door"} - {None, ""}
    new = {"zombie_double_door": "zombie_door", **{a + "_door": a for a in aim}}
    n = 0

    def put(m):
        nonlocal n
        n += m[2] in new
        return m[1] + new.get(m[2], m[2]) + '"'
    return (re.sub(r'("targetname"\s+")([^"]*)"', put, text), n) if "zombie_double_door" in text else (text, 0)


def tidy(doc, rows, ents, names=True, collision=""):
    """doc and rows ({material: its row}) are changed -> what was done. names=False: only the moving parts"""
    did = {"moving_parts_put_right": home(doc, ents)}
    if names:
        did.update(IS.walk_names(doc, rows, collision))
    return did


def ready(path, folder, ents, names=True, log=print):
    """the .glb of an export in this form: the file itself when nothing had to change, else a copy of it with its lists, in folder.
    names=False for a map that is no Zombies map yet: only its moving parts, the rest is done where it is made into one"""
    stem, name = os.path.splitext(path)[0], os.path.basename(path)
    src = os.path.dirname(os.path.abspath(path))
    with open(path, "rb") as f:
        head = f.read(20)
        if len(head) < 20 or head[:4] != b"glTF" or not os.path.isfile(stem + ".materials.json"):
            return path
        doc = json.loads(f.read(struct.unpack_from("<I", head, 12)[0]))
        with open(stem + ".materials.json", encoding="utf-8") as g:
            lists = json.load(g)
        rows = {q["name"]: q for q in lists["materials"]}
        did = tidy(doc, rows, ents, names, stem + "_collision.json")
        text = ""
        if os.path.isfile(stem + ".map_ents"):
            with open(stem + ".map_ents", encoding="utf-8", errors="surrogateescape", newline="") as g:
                text, did["door_names_put_right"] = door_names(g.read())
        ents = IS.resolve_numbered_keys(IS.parse_entities(text)) if did.get("door_names_put_right") else ents
        bodies = IS.original_solid(path, ents) if names else None      # a Multiplayer map gets them in ghosts_import
        edge = names and play_area.wanted(path, ents, bool(bodies))
        if not edge and not bodies and not any(did.values()):
            return path
        rest = f.read()

    def full(q):                                                 # the lists name their pictures from the folder they lie in
        if isinstance(q, dict):
            return {k: os.path.normpath(os.path.join(src, v)) if k in ("path", "uri") and isinstance(v, str) and not v.startswith("data:") else full(v) for k, v in q.items()}
        return [full(v) for v in q] if isinstance(q, list) else q
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, name)
    if doc.get("images"):
        doc["images"] = full(doc["images"])
    t = json.dumps(doc, separators=(",", ":")).encode()
    t += b" " * (-len(t) % 4)
    with open(out, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 20 + len(t) + len(rest)) + struct.pack("<I4s", len(t), b"JSON") + t + rest)
    new = os.path.splitext(out)[0]
    with open(new + ".materials.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(dict(lists, materials=full(list(rows.values()))), f)
    if text:
        with open(new + ".map_ents", "w", encoding="utf-8", errors="surrogateescape", newline="") as g:
            g.write(text)
    for e in ("_collision.json", "_props.json"):
        if os.path.isfile(stem + e):
            with open(stem + e, "rb") as f, open(new + e, "wb") as g:
                g.write(f.read())
    if bodies:                                                   # floor and walls are the ones of the game itself
        import mp_to_zm as Z
        doc, buf = Z.read_glb(out)
        with open(new + ".materials.json", encoding="utf-8") as g:
            lists = json.load(g)
        rows = {q["name"]: q for q in lists["materials"]}
        free = IS.take_original(doc, buf, rows, bodies, IS.solid_models(path))
        Z.save_glb(out, doc, buf)
        with open(new + ".materials.json", "w", encoding="utf-8", newline="\n") as g:
            json.dump(dict(lists, materials=list(rows.values())), g)
        log("floor and walls are the game's own solid shapes; %d models without a collision stop nobody" % free)
    if edge and not play_area.limit(out, ents, log, bool(bodies)) and not bodies and not any(did.values()):
        for e in (".glb", ".materials.json", ".map_ents", "_collision.json"):      # walls all round and nothing else to do: the export is right as it is
            if os.path.isfile(new + e):
                os.remove(new + e)
        return path
    if any(did.values()):
        log("the export was brought into the usual form: " + ", ".join("%d %s" % (n, k.replace("_", " ")) for k, n in did.items() if n))
    return out
