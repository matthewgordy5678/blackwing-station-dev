"""port(): a map of any game -> one folder with the manifest, geometry, collision, entities, models, pictures, walk net and tour report.

The two adapters only read. Both write the four files the project's map tools already pass on (map_port/mp_source.py): <zm>.glb, .materials.json,
.map_ents, .mp_source.json. After that nothing knows the game any more: mp_to_zm.py makes a map without Zombies into one and walks through it,
solid.py makes the collision, assets.py the DDS files, check.py the last tests.

A list of places for a map of another game (<map>.entities.json beside it, or --entities):
  {"space": "source" (axes and units of the model) | "game" (inches, Z up), "entities": [
     {"type": "player_spawn" | "enemy_spawn" | "marker", "position": [x, y, z], "yaw": 0, "team": "allies", "name": ""}, {"kv": {"classname": ...}}]}"""
import json
import os
import re
import shutil

import numpy as np

import handoff_standard as HS
import import_sources as IS
import model_convert as MC

from . import PortError
from . import air, assets as A, check, cod_form, isolation as I, model as M, navmesh, port as P, registry as G, schema as S, solid

CAP, JOBS = 1024, 4                                              # a map has hundreds of pictures: 1024 is what its walls and floors get
INCH = {"m": 39.3701, "cm": 0.393701, "mm": 0.0393701, "in": 1.0, "ft": 12.0, "wu": 120.0, "jms": 1.2}      # wu: one unit of Halo, ten feet; jms: a hundredth of it, as its kits write
RULES = 4                                                        # goes up when the same map comes out better: finished maps of before are then not used again (bw_auto_port.ready_map)
CLIP = "bw_clip_player"                                          # a wall that is solid but never drawn
SIDE = (900, 60000)                                              # a map between 23 m and 1.5 km across is believed
ZOMBIES = re.compile(r"^(zombie_door|zombie_debris|zombie_vending|zombie_spawner|player_volume|initial_spawn_points|treasure_chest_use|zombie_vending_upgrade)$")


# --------------------------------------------------------------------------------------------- Call of Duty
def is_cod(path):
    if os.path.isdir(path):
        return bool(IS.ghosts_maps(path))
    stem, e = os.path.splitext(path)
    return e.lower() == ".map" or IS.is_graywolf(path) or e.lower() == ".obj" and (IS.is_husky(path) or os.path.isfile(stem + ".map_ents"))


def guess(path, folder):
    """the game of an .obj, which does not say it itself: its path does. A folder read by ghosts_maps() and an mp_alien_ map are Ghosts when the path says nothing"""
    from .adapters import _game
    g = _game(path)
    return "iw6" if g == "Call of Duty" and (folder or os.path.basename(path).lower().startswith("mp_alien_")) else g


def cod(path, key, to, raw, name=None, log=print, **k):
    """GrayWolf .glb, Husky .obj (+ .mtl, .map and an entity list), or a BO3 .map of the Mod Tools -> the source files"""
    from map_port import mp_source as SRC
    import mp_to_zm as Z
    folder = os.path.isdir(path)
    if folder:
        maps = IS.ghosts_maps(path)
        pick = [m for m in maps if name in (None, m, Z.zm_name(m))]
        if len(pick) != 1:
            raise PortError("name one of the maps in this folder: " + ", ".join(sorted(maps)))
        name, path = pick[0], maps[pick[0]]
    stem, ext = os.path.splitext(path)
    old = os.path.basename(stem).lower()
    raw.update(known=True, licence="game asset, for this PC only")
    raw["files"].append(("map", path))
    raw["files"] += [(r, stem + e) for r, e in (("entities", ".map_ents"), ("materials", ".materials.json"), ("collision", "_collision.json"), ("placements", ".map"), ("materials", ".mtl")) if os.path.isfile(stem + e) and stem + e != path]
    if ext.lower() == ".map":
        raw["game"] = "t7"
        root = next((d for d in _above(path) if os.path.isdir(os.path.join(d, "map_source"))), None)
        prj = SRC.Project(root, os.path.join(os.path.dirname(to), "_bo3_lists.json"), log) if root else None
        if prj and any(os.path.normcase(p) == os.path.normcase(os.path.abspath(path)) for p in prj.maps().values()):
            return SRC.from_source(prj, old, key, to, 4, log)
        world, ents = IS.read_radiant_world(path, log)
        n = [sum(e.get("classname") == c for e in ents) for c in ("misc_prefab", "misc_model")]
        raw["flags"].append(M.flag("map_file_only", old, "only the %d straight bodies of the .map itself were read. Left out: %d prefabs, %d models and every curved patch; for the whole map use its GrayWolf export" % (len(world), *n), "review"))
        rows = []
        for m in world:                                          # flat faces, so that a wall keeps its edges
            v = np.array(m.v, float)[np.array(m.f)].reshape(-1, 3)
            rows.append({"name": m.name, "m": "bw_plain", "vp": v, "vn": np.repeat(M.normals_of(v, np.arange(len(v)).reshape(-1, 3))[::3], 3, 0), "u0": np.zeros((len(v), 2)), "f": np.arange(len(v)).reshape(-1, 3)})
        return write_source(to, key, old, "bo3", rows, ents, [], path)
    if ext.lower() == ".glb":
        with open(stem + ".materials.json", encoding="utf-8") as f:
            raw["game"] = str(json.load(f).get("game") or "Call of Duty").lower()
        raw["game"] = "t7" if raw["game"] == "bo3" else raw["game"]
        raw["export"] = _export(path)
        whole = _has_zombies(stem + ".map_ents")                 # already Zombies: taken over as it is
        if os.path.isfile(stem + ".map_ents"):                   # names: ghosts_import looks at the names of the others itself
            path = cod_form.ready(path, os.path.join(os.path.dirname(to), "level"), _entities(stem + ".map_ents"), names=whole, log=log)
        if whole:
            return path                                          # the export itself is never changed
        if raw["game"] == "t7":
            return SRC.from_export(path, key, to, log)
    elif raw["game"] == "auto":
        raw["game"] = guess(path, folder)
    glb = IS.ghosts_import(old, path, to, None, log)
    if glb != os.path.join(to, key + ".glb"):                    # another name was asked for
        for e in (".glb", ".materials.json", ".map_ents", ".mp_source.json"):
            os.replace(glb[:-4] + e, os.path.join(to, key + e))
        glb = os.path.join(to, key + ".glb")
    return glb


def _entities(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return IS.resolve_numbered_keys(IS.parse_entities(f.read()))


def _has_zombies(path):
    """the entity list says it, not the name of the map"""
    return os.path.isfile(path) and any(ZOMBIES.match(e.get("targetname", "")) for e in _entities(path))


def _export(path):
    """the top folder of an export: pictures and models its lists name lie in there"""
    up = list(_above(path))
    return next((d for d in up[:6] if any(os.path.isdir(os.path.join(d, q)) for q in ("exported_maps", "exported_files", "entities", "models", "images"))), up[min(1, len(up) - 1)])


def _above(p):
    p = os.path.abspath(p)
    while os.path.dirname(p) != p:
        p = os.path.dirname(p)
        yield p


# --------------------------------------------------------------------------------------------- every other game
def generic(path, key, to, raw, work, entities=None, units="auto", up="auto", special=None, log=print, **k):
    """.glb / .gltf / .fbx / .obj of Unreal, Unity, Source, Blender -> the source files. special = what a game's own module (halo.py, ttcc.py) knows"""
    special = special or {}
    if os.path.isdir(path):
        fs = [os.path.join(d, f) for d, _s, x in os.walk(path) for f in x if f.lower().endswith((".glb", ".gltf", ".fbx", ".obj"))]
        if not fs:
            raise PortError("no .glb, .gltf, .fbx or .obj in this folder")
        path = max(fs, key=os.path.getsize)
    raw["files"].append(("map", path))
    said = up if up != "auto" else IS.obj_up(path) if path.lower().endswith(".obj") else None
    R = np.eye(3) if said == "z" else M.MAP
    d = M.read(path, work, log, axes=R, up=said)               # shapes and places are turned the same way
    raw["flags"] += d["flags"] + _special(d, special, key)
    size = np.ptp(np.array([f(m["vp"].astype(float)) for m in d["meshes"] for f in (lambda v: v.min(0), lambda v: v.max(0))]), axis=0)[:2].max() / 100     # as the file counts
    unit = units
    if units == "auto":                                          # the file format says metres; many programs write something else
        unit = next((u for u in ("m", "cm", "in", "mm") if SIDE[0] <= size * INCH[u] <= SIDE[1]), None)
        if unit is None:
            raise PortError("the map is %.4g long: say its unit with --units (m, cm, mm, in)" % size)
        if unit != "m":
            raw["flags"].append(M.flag("units_guessed", key, "read as %s, because as metres it would be %.0f m across" % (unit, size), "review"))
    if special.get("assumed"):
        raw["flags"].append(M.flag("units_assumed", key, "read as %s: the map is %.0f m across. Is that not its size, give --units" % (unit, size * INCH[unit] / 39.3701), "review"))
    s = INCH[unit] / 100
    raw["turned"], raw["scale"] = "as in the source" if R is not M.MAP else "Y up -> Z up", INCH[unit]
    lst = entities or next((q for q in (os.path.splitext(path)[0] + e for e in (".entities.json", ".map_ents")) if os.path.isfile(q)), None)
    ents, spots = [{"classname": "worldspawn"}], 0
    if lst:
        raw["files"].append(("entities", lst))
        more, spots = _places(lst, R * INCH[unit], raw["flags"])
        ents += more
    if not spots:
        raw["flags"].append(M.flag("no_places", key, "no list says where players and enemies stand: the biggest floor is used", "review"))
    pics = os.path.join(os.path.dirname(to), "images")
    rows = []
    for n, m in d["materials"].items():
        if n == CLIP:                                            # solid but never drawn, like the clips map_port/mp_source.py writes
            rows.append({"name": n, "alpha": "blend", "bw_collision": True})
            continue
        q = A.pbr_pictures(n, m, pics)
        rows.append({"name": n, "alpha": {"mask": "cutout", "blend": "blend"}.get(m["alpha"], "opaque"), "metalness_value": 0.0, "roughness_value": float(m["roughness"] if m["roughness"] is not None else .6),
                     "colour": [float(x) for x in m["colour"][:3]], "source_pictures": {w: {"name": v[0], "path": v[1], "state": v[2]} for w, v in q.items()}})
        if "colormap" in q:
            rows[-1]["albedo"] = {"path": q["colormap"][1]}
    for m in d["meshes"]:
        m["vp"] = m["vp"].astype(float) * s
    return write_source(to, key, raw["name"], "other", d["meshes"], ents, rows, path, special.get("machines"), special.get("stops"))


def _special(d, special, key):
    """what is no part of the building goes (places and boxes of the other game's rules), what is see-through by its name is checked"""
    flags, drop, see = [], special.get("drop"), special.get("see")
    if drop:
        gone = [m for m in d["meshes"] if drop.search(str(m["name"])) or drop.search(str(m["m"]))]
        if len(gone) == len(d["meshes"]):
            raise PortError("every shape of this file has the name of a helper: nothing is left")
        d["meshes"] = [m for m in d["meshes"] if not any(m is g for g in gone)]
        if gone:
            flags.append(M.flag("helpers_left_out", key, "%d shapes of the other game's rules: %s" % (len(gone), ", ".join(sorted({str(m["name"]) for m in gone})[:12])), "info"))
    used = {m["m"] for m in d["meshes"]}
    for n, m in d["materials"].items() if see else ():
        if n in used and m["alpha"] == "opaque" and see.search(n):
            holes = A.holes(m.get("albedo"))
            m["alpha"] = {"holes": "mask", "soft": "blend"}.get(holes, "opaque")
            flags.append(M.flag("see_through", n, {"holes": "its picture has holes: drawn as cut out", "soft": "its picture is half see-through: drawn as glass"}.get(holes, "its name says see-through, but its picture has nothing of it (%s): it stays solid, look at it" % holes), "review"))
    return flags


# 12-26: classnames of bw_any_game.py's entity lists that are a place where a player starts
OTHER_STARTS = {"player_start", "info_player_start", "info_player_deathmatch", "info_player_coop", "spirit", "safe"}


def other_game(e):
    """one entry of schema blackwing.other_game_entities/1 ({classname, origin "x y z", angles "p y r"}) -> the list's own form"""
    try:
        at = e["origin"]
        at = [float(v) for v in (at.split() if isinstance(at, str) else at)]
        ang = e.get("angles") or "0 0 0"
        ang = [float(v) for v in (ang.split() if isinstance(ang, str) else ang)]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if len(at) != 3 or not np.isfinite(at).all():
        return None
    c = str(e.get("classname") or "unknown")
    return {"type": "player_spawn" if c.lower() in OTHER_STARTS else c, "position": at,
            "yaw": ang[1] if len(ang) > 1 and np.isfinite(ang[1]) else 0, "name": str(e.get("name") or "")}


def _places(path, G, flags):
    """the list of places -> entities as Call of Duty names them (so mp_to_zm finds them), number of spawns"""
    if not path.lower().endswith(".json"):                       # an entity list of the game's own kind, already in inches
        with open(path, encoding="utf-8", errors="replace") as f:
            e = [q for q in IS.resolve_numbered_keys(IS.parse_entities(f.read())) if q.get("classname") != "worldspawn"]
        import mp_to_zm as Z
        return e, len(Z.spots_of(e))
    d = S.read(path)
    if str(d.get("schema", "")).startswith("blackwing.source_entities/"):          # bw_full_map_export.py: the game's own list as JSON
        import mp_to_zm as Z
        e = [{str(a): str(b) for a, b in q.items()} for q in d.get("entities") or [] if isinstance(q, dict)]
        e = [q for q in IS.resolve_numbered_keys(e) if q.get("classname") != "worldspawn"]
        return e, len(Z.spots_of(e))
    if str(d.get("schema", "")).startswith("blackwing.other_game_entities/"):      # bw_any_game.py: inches, Z up
        d = {"space": "game", "entities": [other_game(e) for e in d.get("entities") or []]}
    G = np.eye(3) if d.get("space", "source") == "game" else G
    out, n, other = [], 0, {}
    for e in d["entities"]:
        if e is None:
            other["unreadable"] = other.get("unreadable", 0) + 1
            continue
        if "kv" in e:
            out.append({str(a): str(b) for a, b in e["kv"].items()})
            continue
        at = G @ np.array(e["position"], float)
        kv = {"origin": "%.2f %.2f %.2f" % tuple(at), "angles": "0 %g 0" % float(e.get("yaw") or 0)}
        t = e.get("type")
        if t == "player_spawn":
            kv["classname"] = "mp_tdm_spawn_%s_start" % ("axis" if str(e.get("team")).lower() in ("axis", "enemy", "red", "b") else "allies")
        elif t == "enemy_spawn":
            kv["classname"] = "mp_tdm_spawn"
        elif t == "marker":
            kv.update(classname="info_notnull", targetname=str(e.get("name") or "marker"), script_noteworthy="bw_marker")
        else:
            other[t] = other.get(t, 0) + 1
            continue
        n += t != "marker"
        out.append(kv)
    for t, c in other.items():
        flags.append(M.flag("place_unknown", str(t), "%d places of this type are not used: the scaffold sets its own" % c, "review"))
    return out, n


def write_source(to, key, old, game, meshes, ents, rows, path, machines=None, stops=None):
    """shapes and places of any reader -> the same four files map_port/mp_source.py writes"""
    from map_port import mp_source as SRC
    os.makedirs(to, exist_ok=True)
    g, seen = SRC.Glb(), {}
    for m in meshes:
        n = re.sub(r"[^A-Za-z0-9_]+", "_", str(m["name"])) or "mesh"
        seen[n] = seen.get(n, 0) + 1
        n = "world_clip/" + CLIP if m["m"] == CLIP else "world/" + (n if seen[n] == 1 else "%s_%d" % (n, seen[n]))
        g.node(n, g.mesh(n, [(m["m"], m["vp"], m["vn"], m["u0"], m["f"])]))
    have = {r["name"] for r in rows}
    rows = rows + [{"name": n, "alpha": "opaque", "metalness_value": 0.0, "roughness_value": 0.8} for n in g.mat if n not in have]
    base = os.path.join(to, key)
    g.write(base + ".glb")
    SRC._json(base + ".materials.json", {"adapter": "bw_port", "format": "greyhound-materials", "game": game, "materials": rows})
    clear = [[float(c) for c in e["origin"].split()] + [float(e["targetname"].split("_")[2])] for e in ents if str(e.get("targetname", "")).startswith("keep_clear_")]      # keep_clear_<inches>
    land = [[float(c) for c in e["origin"].split()] + [e["targetname"][9:].replace("_", " ")] for e in ents if str(e.get("targetname", "")).startswith("landmark_")]      # landmark_<name>
    ents = [e for e in ents if not str(e.get("targetname", "")).startswith(("keep_clear_", "landmark_"))]
    SRC.write_ents(base + ".map_ents", ents)
    SRC._json(base + ".mp_source.json", {"schema": SRC.SCHEMA, "game": game, "map_from": old, "map_to": key, "source": os.path.basename(path), "missing_models": {}, "counts": {"entities": len(ents), "triangles_in_file": g.tris},
                                         **({"machines": machines} if machines else {}), **({"keep_clear": clear} if clear else {}), **({"stops": stops, "landmarks": land} if stops else {}),
                                         "fences": True,             # low fences between the areas instead of slabs that hide the map
                                         "zombies_walk": True,       # no AI points in such a file: land behind a fence that one can only climb to is scenery
                                         "evidence": "offline files only; nothing was run in a game"})
    return base + ".glb"


# --------------------------------------------------------------------------------------------- shared
def _thin(v, t, n, f, ratio):
    """simplify() stops early to save the picture on every triangle; over the budget the number of triangles wins"""
    want = max(16, int(len(f) * ratio))
    r = MC.simplify(v, t, n, f, ratio)[:4]
    if 0 < len(r[3]) <= want:                                    # a tiny shape can fall together to nothing: then it stays as it is
        return r
    lo, hi, island = np.ptp(v, axis=0).max() / 4096, np.ptp(v, axis=0).max(), MC.uv_islands(v, t, f)
    for _ in range(16):
        mid = float(np.sqrt(lo * hi))
        q = MC.cluster(v, t, n, f, mid, island)
        lo, hi, r = (mid, hi, r) if len(q[3]) > want or not len(q[3]) else (lo, mid, q)
    return r if len(r[3]) else (v, t, n, f)


def fit(glb, flags, log):
    """shapes over the budget are thinned (model_convert.simplify): first every prop over the limit of one model, then, if the whole file is
    too much, the heaviest shapes. Only ever done to a copy"""
    import mp_to_zm as Z
    doc, buf = Z.read_glb(glb)
    prop = {n["mesh"] for n in doc["nodes"] if "mesh" in n and (n.get("name") or "").startswith(("smodel_", "dynent_"))}
    count = lambda m: sum(doc["accessors"][q["indices"]]["count"] // 3 for q in m["primitives"] if "indices" in q)
    tris = [count(m) for m in doc["meshes"]]
    want = [min(t, check.LIMIT["lod0_tris"]) if i in prop else t for i, t in enumerate(tris)]
    limit = check.MAP_TRIS * check.MAP_ZONES
    for some, least in ((prop, .25), (set(range(len(want))) - prop, 0.0)):       # the props give first, walls and floors only what is still missing
        over, base = sum(want) - .98 * limit, 500
        big = sum(want[i] - base for i in some if want[i] > base)
        if sum(want) > limit and big:
            r = max(least, 1 - over / big)
            for i in some:
                if want[i] > base:
                    want[i] = int(base + (want[i] - base) * r)
    todo = [i for i, (a, b) in enumerate(zip(tris, want)) if b < a]
    if not todo:
        return 0
    import bo3_map_room_to_ff as R
    src, names = R.Map(glb), {i: m["name"] for i, m in enumerate(doc["materials"])}
    for i in todo:
        nodes = len(doc["nodes"])
        for q in doc["meshes"][i]["primitives"]:
            a = q["attributes"]
            v, n = src.acc(a["POSITION"]).astype(float), src.acc(a["NORMAL"]).astype(float)
            t = src.acc(a["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in a else np.zeros((len(v), 2))
            if not src.acc(q["indices"]).size:                    # an empty part of an export: nothing to thin
                continue
            v, t, n, f = _thin(v, t, n, src.acc(q["indices"]).astype(np.int64).reshape(-1, 3), want[i] / tris[i])
            Z.add_mesh(doc, buf, "thin", v, f, names[q["material"]], t, n)
            q.clear()
            q.update(doc["meshes"].pop()["primitives"][0])
        del doc["nodes"][nodes:]
    del src
    Z.save_glb(glb, doc, buf)
    now = sum(map(count, doc["meshes"]))
    flags.append(M.flag("thinned", os.path.basename(glb), "%d shapes (%d of them props) were thinned for the budget: %d triangles in the file, now %d" % (len(todo), len(set(todo) & prop), sum(tris), now), "review"))
    log("budget: %d -> %d triangles" % (sum(tris), now))
    return len(todo)


def pictures(glb, roots, flags):
    """<map>.materials.json -> ({material: slots}, {material: colour}, materials that are never drawn). roots = the only folders a list that
    came with the map may name pictures in; None = the list was made here"""
    base, out, col, hidden, shut = os.path.dirname(os.path.abspath(glb)), {}, {}, set(), set()
    with open(glb[:-4] + ".materials.json", encoding="utf-8") as f:
        rows = json.load(f)["materials"]
    ok = roots and [os.path.normcase(os.path.join(os.path.realpath(r), "")) for r in roots]

    def full(p):
        q = os.path.normpath(os.path.join(base, p)) if p else ""
        if q and ok and (q.startswith(("//", "\\\\")) or not os.path.normcase(os.path.realpath(q)).startswith(tuple(ok))):
            shut.add(os.path.basename(q))
            return ""
        return q

    def slot(p):
        n = os.path.splitext(os.path.basename(p))[0]
        return n, full(p), "placeholder" if IS.NOTHING_RX.search(n) else "ok" if os.path.isfile(full(p)) else "missing"
    for r in rows:
        if r.get("bw_collision"):
            hidden.add(r["name"])
        if r.get("source_pictures"):
            q = {k: (v["name"], full(v["path"]), v["state"]) for k, v in r["source_pictures"].items()}
            q = {k: v if v[1] or v[2] != "ok" else (v[0], None, "missing") for k, v in q.items()}
        else:
            q = {k: slot(r[w]["path"]) for k, w in (("colormap", "albedo"), ("normalmap", "normal")) if (r.get(w) or {}).get("path")}
            spec = next((x["path"] for x in r.get("sources") or [] if re.search(r"_spc|_spec|_s\.", os.path.basename(x.get("path") or ""), re.I)), None)
            if spec:
                q["specularmap"] = slot(spec)
        out[r["name"]] = q
        if r.get("colour"):
            col[r["name"]] = r["colour"]
    for n in sorted(shut):
        flags.append(M.flag("picture_outside", n, "the material list names a picture outside the export: not used", "review"))
    return out, col, hidden


def _pathless(d):
    """without the picture files of the source, however deep they are named (layers, tints): they do not come along"""
    if isinstance(d, dict):
        return {k: _pathless(v) for k, v in d.items() if not (isinstance(v, dict) and "path" in v)}
    return [_pathless(v) for v in d if not (isinstance(v, dict) and "path" in v)] if isinstance(d, list) else d


def shut_doors(shapes, ents, props, export, flags):
    """an export without the invisible walls has doors that stop nobody. Their body comes from the door models of the same door, as they stand"""
    from bw_operator_rig import read_model
    import mp_to_zm as Z
    known = {p["name"]: p["bounds"] for p in props}
    dirs = [export] if export else []                            # then the other exports beside this one: door models are shared
    for near in (os.path.dirname(export), os.path.dirname(os.path.dirname(export))) if export else ():
        dirs += [os.path.join(near, q) for q in sorted(os.listdir(near)) if os.path.isdir(os.path.join(near, q))]

    def size(n):
        if n not in known:
            known[n] = None
            for d in dirs:
                f = next((p for q in ("models", "bo3/models", "ghosts/models") for p in [os.path.join(d, q, n, n + "_LOD0.cast")] if os.path.isfile(p)), None)
                if f:
                    v = np.concatenate([m["vp"] for m in read_model(f)[1]]) / 2.54      # a CAST is in centimetres
                    known[n] = {"mins": v.min(0).tolist(), "maxs": v.max(0).tolist()}
                    break
        return known[n]
    by, made = {}, []
    for e in ents:
        if e.get("targetname"):
            by.setdefault(e["targetname"], []).append(e)
    for t in sorted({e.get("target", "") for e in ents if re.match(r"zombie_(door|debris|airlock_buy)$", e.get("targetname", ""))}):
        group = by.get(t, [])
        gone = [e for e in group if e.get("model", "").startswith("*") and not (e["model"] in shapes.movers and (shapes.movers[e["model"]].boxes or shapes.movers[e["model"]].hulls))]
        if not gone:
            continue
        pts = []
        for e in group:
            b = size(e.get("model", "")) if e.get("model") and not e["model"].startswith("*") else None
            if b and Z.num3(e.get("origin")):
                c = np.array([[x, y, z] for x in (b["mins"][0], b["maxs"][0]) for y in (b["mins"][1], b["maxs"][1]) for z in (b["mins"][2], b["maxs"][2])], float)
                pts.append(c @ np.array(HS.euler_matrix(Z.num3(e.get("angles")) or [0, 0, 0]), float).T + Z.num3(e["origin"]))
        for e in gone:
            at = np.array(Z.num3(e.get("origin")) or [0, 0, 0], float)
            if pts:
                q = np.concatenate(pts)
                lo, hi = q.min(0), q.max(0)
                mid = (lo + hi) / 2
                lo, hi = np.minimum(lo, mid - 8), np.maximum(hi, mid + 8)       # never thinner than 16
            else:
                lo, hi = at - (48, 48, 64), at + (48, 48, 64)
            box = solid.Shapes()
            box.boxes.append([float(x) for x in (*lo, *hi)])
            shapes.movers[e["model"]] = box
            made.append((e["model"], bool(pts)))
    for how, text in ((True, "the export has no body for these shut doors: each got the box around its door models"), (False, "the export has no body and no door model here: a box of 96 x 96 x 128 stands in, look at its size")):
        n = [m for m, k in made if k is how]
        if n:
            flags.append(M.flag("door_body_made", ", ".join(n), text, "review"))
    return len(made)


def scene(glb, home, rows, key):
    """the finished map as one file that can be moved, with the lists the map tools want beside it. All pictures are the DDS files of textures/"""
    import mp_to_zm as Z
    doc, buf = Z.read_glb(glb)
    slot = {r["source"]: r["slots"] for r in rows}
    at = {}
    doc.update(images=[], textures=[])

    def tex(p):
        if p not in at:
            at[p] = len(doc["images"])
            doc["images"].append({"uri": "../" + p, "name": os.path.basename(p)})
            doc["textures"].append({"source": at[p]})
        return {"index": at[p]}
    for i, m in enumerate(doc["materials"]):
        p = m.get("pbrMetallicRoughness") or {}
        new = {"name": m.get("name", ""), "pbrMetallicRoughness": {k: p[k] for k in ("baseColorFactor", "metallicFactor", "roughnessFactor") if k in p}}
        new.update({k: m[k] for k in ("alphaMode", "alphaCutoff", "doubleSided") if k in m})
        s = slot.get(new["name"])
        if s:
            new["pbrMetallicRoughness"]["baseColorTexture"] = tex(s["albedo"]["path"])
            new["normalTexture"] = tex(s["normal"]["path"])
        doc["materials"][i] = new
    for k in ("images", "textures"):
        if not doc[k]:
            del doc[k]
    to = os.path.join(home, "geometry", "scene")
    Z.save_glb(to + ".glb", doc, buf)
    lst, out = S.read(glb[:-4] + ".materials.json"), []
    for r in lst["materials"]:
        s = slot.get(r["name"])
        q = _pathless({k: v for k, v in r.items() if k not in ("albedo", "normal", "sources", "source_pictures")})
        if s:
            q.update(albedo={"path": "../" + s["albedo"]["path"]}, normal={"path": "../" + s["normal"]["path"], "encoding": "xy"})
        out.append(q)
    S.write(to + ".materials.json", {"adapter": "bw_port", "format": "greyhound-materials", "game": str(lst.get("game") or "other"), "materials": out})
    shutil.copyfile(os.path.join(home, key + ".map_ents"), to + ".map_ents")


def drawn(glb, hidden):
    """the finished file -> ({material: [(corners, normals, uv, triangles)]} of the building, the same of the moving parts, props)"""
    import bo3_map_room_to_ff as R
    src = R.Map(glb)
    names = [m.get("name", "") for m in src.j["materials"]]
    build, move, props, cache = {}, {}, {}, {}

    def shape(i):
        if i not in cache:
            cache[i] = [(names[q["material"]] if "material" in q else "no_material", src.acc(q["attributes"]["POSITION"]).astype(float), src.acc(q["attributes"]["NORMAL"]).astype(float) if "NORMAL" in q["attributes"] else None,
                         src.acc(q["attributes"]["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in q["attributes"] else None, src.acc(q["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in q else None) for q in src.j["meshes"][i]["primitives"]]
        return cache[i]
    for nd in src.j["nodes"]:
        n = nd.get("name") or ""
        if "mesh" not in nd:
            continue
        if n.startswith(("smodel_", "dynent_")):
            props.setdefault(nd["mesh"], []).append(R.matrix(nd))
            continue
        W, into = R.matrix(nd), move if n.startswith("brushmodel_") else build
        for m, v, nn, uv, f in shape(nd["mesh"]):
            if m in hidden or n.startswith("world_clip"):
                continue
            f = np.arange(len(v)).reshape(-1, 3) if f is None else f
            nn = M.normals_of(v, f) if nn is None else nn
            into.setdefault(m, []).append((v @ W[:3, :3].T + W[:3, 3], M.unit(nn @ np.linalg.inv(W[:3, :3])), np.zeros((len(v), 2)) if uv is None else uv, f))
    rows, taken = [], {}
    for i, at in props.items():
        q = shape(i)
        n = A.C.asset_name(src.j["meshes"][i].get("name") or "prop_%d" % i)
        taken[n] = taken.get(n, 0) + 1
        lo, hi = np.min([v.min(0) for _m, v, *_r in q], 0), np.max([v.max(0) for _m, v, *_r in q], 0)
        rows.append({"name": n if taken[n] == 1 else "%s_%d" % (n, taken[n]), "count": len(at), "bounds": {"mins": lo.round(2).tolist(), "maxs": hi.round(2).tolist()}, "triangles": int(sum(len(v) // 3 if f is None else len(f) for _m, v, _n, _u, f in q)),
                     "materials": sorted({m for m, *_r in q}), "mesh": i})
    return build, move, sorted(rows, key=lambda r: r["name"])


def _room(folder, name, prims, key):
    st = HS.write_gltf_arrays(prims, os.path.join(folder, name + ".gltf"), name)
    IS.write_obj([IS.Mesh(n, list(map(tuple, v.tolist())), f.tolist()) for n, v, _n, _u, f, _x in prims], os.path.join(folder, name + ".obj"), ["bw_port: " + key, "z-up, units in (game units)"])
    with open(os.path.join(folder, name + ".mtl"), "w", encoding="utf-8") as f:
        f.write("".join("newmtl %s\nKd 0.6 0.6 0.6\n" % p[0] for p in prims))
    return {"room": name, "mesh": {k: "rooms/map/%s.%s" % (name, e) for k, e in (("file", "obj"), ("mtl", "mtl"), ("gltf", "gltf"), ("bin", "bin"))}, "triangles": st["triangles"], "bounds": st["bounds"]}


def scaffold(to, key, made, zones, mode, agent, log=print, tries=12):
    """the Zombies parts, built again until every door is a way for a zombie (a lamp, a railing or a barricade beside it leaves too little) and
    nobody walks round a shut one (a gap beside a tree). The 32-unit squares of the scaffold show neither, the real shapes do.
    A door that fails gets another place (no_door), a gap gets a box (plugs), a way down a bank or over a railing goes into the plan (ways),
    which then closes it like any other ledge"""
    import mp_to_zm as Z
    hints = os.path.join(to, key + ".mp_source.json")
    given = {k: v for k, v in S.read(hints).items() if k not in ("no_door", "plugs", "ways")} if os.path.isfile(hints) else None
    best, now = None, {"no_door": [], "plugs": [], "ways": []}
    for k in range(tries):
        if k:
            S.write(hints, dict(given, **now))
        try:
            r = Z.scaffold_folder(to, key, made, zones, mode, log)
        except Z.PlanError:
            if best is None:
                raise
            new = [] if best[2] else now["ways"][len(best[1]["ways"]):]
            if not new:
                break
            log("the plan falls apart with these ledges closed: a box stands just past the edge of each")      # on the edge itself it would close a narrow path along it
            now = dict(now, ways=best[1]["ways"], plugs=now["plugs"] + [[(p[0] + q[0]) / 2, (p[1] + q[1]) / 2, max(p[2], q[2]), 16.0] for p, q in new])
            continue
        q = r[2]
        if given is None or mode == "preserve" and q["report"].get("extinction"):
            return r
        have, plan = {m.name for m in r[0]}, S.read(os.path.join(made, "nav.json"))
        shapes, res = solid.make(list(r[0]) + [m for m in Z.glb_meshes(q["glb"], ents=r[1]) if m.name.startswith("brushmodel_") and m.name not in have],
                                 np.array(plan.get("points") or [], float).reshape(-1, 3), [], lambda *a: None)      # with the floor: the finished map gets these shapes, and without it every prop is a block
        ask = solid.data(shapes, key, "", res), plan, S.read(os.path.join(q["handoff"], "entities.json"))["entities"], agent
        dead = navmesh.dead_doors(*ask)
        gaps, hops = ([], []) if dead else navmesh.ways_round(*ask)
        score = (q["report"]["result"] != "PASS", len(dead), 99 * bool(dead) or len(gaps) + len(hops), -len(q["report"]["doors"]))
        if best is None or score < best[0]:
            best = score, now, dead, gaps + [(p, 0) for p, _q in hops]
        if not dead and not gaps and not hops:
            break
        if dead:                                                 # the doors move, so the gaps are other ones afterwards
            log("too narrow for a zombie: %s. Built again with doors in other places" % ", ".join(n for n, _p in dead))
            now = dict(now, no_door=now["no_door"] + [p for _n, p in dead], plugs=[])
        else:
            log("past the shut doors: %d gaps wide enough to walk through, %d places to climb or drop. Built again with them closed" % (len(gaps), len(hops)))
            known = {navmesh.hop_key(*q)[:3] for q in now["ways"]}
            twice = [p for p, q in hops if navmesh.hop_key(p, q)[:3] in known]              # the plan has no place there: a box
            now = dict(now, ways=now["ways"] + [[p, q] for p, q in hops if navmesh.hop_key(p, q)[:3] not in known],
                       plugs=now["plugs"] + [[*p, navmesh.plug(w)] for p, w in gaps] + [[*p, 20.0] for p in twice])
    if now is not best[1]:                                       # the last one was not the best one
        S.write(hints, dict(given, **best[1]))
        r = Z.scaffold_folder(to, key, made, zones, mode, log)
    dead, gaps, n = best[2], best[3], len(r[2]["report"]["doors"])
    rows = [("a zombie gets through every open door", not dead, "%d doors, asked on the real shapes%s" % (n, "; %d are too tight, and no better place was found" % len(dead) if dead else "")),
            ("nobody walks round a shut door", None if dead else not gaps, "%d gaps and %d ledges beside the doors closed%s" % (len(best[1]["plugs"]), len(best[1]["ways"]), "; still open: " + ", ".join("%d %d %d" % tuple(p) for p, _w in gaps[:6]) if gaps else ""))]
    text = os.path.join(made, "tour_report.md")
    for name, ok, found in rows:
        r[2]["report"]["rows"].append({"check": name, "ok": ok, "found": found})
        if ok is False:
            r[2]["report"]["result"] = "FAIL"
        if os.path.isfile(text):
            with open(text, "a", encoding="utf-8", newline="\n") as f:
                f.write("\n%s: **%s**. %s\n" % (name[0].upper() + name[1:], navmesh.WORD[ok], found))
    return r


def walk_net(meshes, ents, log=print, every=3):
    """a map that is Zombies already: the places a player reaches from its own starts (all doors open), thinned. No BO7 navmesh"""
    import mp_to_zm as Z
    spots = Z.spots_of(ents)
    if not spots:
        return None
    try:
        g = Z.Grid([m for m in meshes if not m.name.startswith("brushmodel_")], spots, log)
    except Z.PlanError:
        return None
    seeds = [n for n in (g.near(s[0], reach=3, up=160) for s in spots) if n is not None]
    ok = g.flood(seeds)
    at, pts = {}, []
    for n in sorted(ok):
        if g.at[n][0] % every == 0 and g.at[n][1] % every == 0:
            at[n] = len(pts)
            pts.append(n)
    links = set()
    for n in at:                                                 # to the next points of the net, through at most `every` steps
        ring, seen = [n], {n}
        for _ in range(every):
            ring = [b for a in ring for b in g.walk[a] if b in ok and not (b in seen or seen.add(b))]
            links |= {(at[n], at[b]) for b in ring if b in at}
    return {"units": "inches", "points": [[round(c, 1) for c in g.xyz(n)] for n in pts], "zone": [], "door": {}, "links": [[a, b, "walk"] for a, b in sorted(links)],
            "note": "planning data from the walk grid, from the starts of the map with all doors open; not a BO7 navmesh"}


def which(path, adapter, game, extinction, name=None):
    """-> game, map and mode as host_map_registry.json calls them, before anything is built"""
    if adapter == "generic":
        return game if game != "auto" else "generic", os.path.splitext(os.path.basename(path))[0], "zombies"
    folder = os.path.isdir(path)
    if folder:                                                   # the file inside says which game it is, the same way cod() reads it
        import mp_to_zm as Z
        all_ = IS.ghosts_maps(path)
        path = all_[next((m for m in all_ if name in (m, Z.zm_name(m))), None) or next(iter(all_))]
    stem, ext = os.path.splitext(path)
    old = os.path.basename(stem).lower()
    if ext.lower() == ".map":
        game = "bo3"
    elif ext.lower() == ".glb":
        with open(stem + ".materials.json", encoding="utf-8") as f:
            game = json.load(f).get("game") or "Call of Duty"
    elif game == "auto":
        game = guess(path, folder)
    alien = G.game_of(game) == "iw6" and old.startswith("mp_alien_")
    return game, old, ("extinction_preservation" if extinction == "preserve" else "extinction_to_zombies") if alien else "zombies"


def port(path, out=None, name=None, adapter="auto", game="auto", colour=None, entities=None, extinction="preserve", zones=0, units="auto", up="auto", registry=None, auto_resolve=False, agent=None, areas=None, log=print):
    """the map gets its own place first (host_map_registry.json), then it is built into an empty folder. out = the folder of all maps"""
    path = os.path.abspath(path)
    if out and "cod25" in os.path.abspath(out).replace(os.sep, "/").lower().split("/"):
        raise PortError("the result never goes into the game's folder: pick another one")
    if not os.path.exists(path):
        raise PortError("not there: %s" % path)
    special = None
    if adapter in ("ttcc", "halo"):                              # their module makes or finds the model file, then they are a map like any other
        import importlib
        path, special = importlib.import_module("." + adapter, __package__).ready(path, areas, units=units, log=log)
        adapter, game, units = "generic", special["game"], special["units"]
    if adapter == "auto":
        adapter = "cod" if is_cod(path) else "generic"
    g, old, mode = which(path, adapter, game, extinction, name)
    if os.path.isdir(path):                                      # the file that is read, not the folder around it
        maps = IS.ghosts_maps(path) if adapter == "cod" else {}
        file = maps.get(old) or max((os.path.join(d, f) for d, _s, x in os.walk(path) for f in x if f.lower().endswith((".glb", ".gltf", ".fbx", ".obj"))), key=os.path.getsize, default=None)
        if file is None:
            raise PortError("no .glb, .gltf, .fbx or .obj in this folder")
    else:
        file = path
    reg = G.path_of(registry, out)
    slot = G.claim(reg, g, old, mode, file, out, None if name == old or os.path.isdir(path) and adapter == "cod" else name, auto_resolve)
    if "cod25" in G.folder(reg, slot).replace(os.sep, "/").lower().split("/"):
        raise PortError("the result never goes into the game's folder: pick another one")
    log("%s: %s" % (slot["host_map_id"], slot["message"]))
    with G.Slot(reg, slot, log) as at:
        I.scaffold_host(at.home, slot)
        r = _build(path, at, slot, reg, name, adapter, game, colour, entities, extinction, zones, units, up, agent, log, special)
        if r["result"] == "PASS":                                # only a clean build is stamped
            r["last_built"] = G.done(reg, slot)
            at.good = True
        return dict(r, slot={k: slot[k] for k in (*G.H.UNIQUE_FIELDS, "mode", "output_folder")}, registry=reg)


def _build(path, at, slot, reg, name, adapter, game, colour, entities, extinction, zones, units, up, agent, log, special=None):
    import bo3_solid_map as SOLID
    from map_port import mp_source as SRC
    import mp_to_zm as Z
    given = name if name and not os.path.isdir(path) else None
    said = given or name or os.path.splitext(os.path.basename(path))[0]
    key, own, ns = Z.zm_name(said), slot["host_map_id"], slot["zone_prefix"].rstrip("_")      # key: only in the work folder, the name mp_to_zm.py gives. own and ns: everything that leaves this file
    raw = {"kind": "map", "adapter": adapter, "game": game, "name": own, "display": slot["display_name"], "known": False, "files": [], "licence": "unknown: ask the maker before you share it", "flags": [], "turned": "as in the source", "scale": 1.0}
    flags, home, work = raw["flags"], at.home, at.work
    to = os.path.join(work, "source", "maps")
    os.makedirs(to, exist_ok=True)
    try:
        src = {"cod": cod, "generic": generic}[adapter](path, key, to, raw, work=work, name=name, entities=entities, units=units, up=up, special=special, log=log)
        raw["game"] = "other" if raw["game"] == "auto" else raw["game"]
        ours = os.path.dirname(src) == to
        if ours:
            fit(src, flags, log)
        info = S.read(src[:-4] + ".mp_source.json") if os.path.isfile(src[:-4] + ".mp_source.json") else {}
        first = _entities(src[:-4] + ".map_ents")
        done = sum(bool(ZOMBIES.match(e.get("targetname", ""))) for e in first)
        made = os.path.join(work, "zombies")
        if done:                                                 # it is a Zombies map: nothing is built into it
            meshes = Z.glb_meshes(src, ents=first)
            glb = Z.real_rooms(made, key, {}, meshes, None, src, log)
            SRC.write_ents(glb[:-4] + ".map_ents", first)
            if not ours:
                fit(glb, flags, log)
            hand, _v = Z.handoff(made, key, key, first, {}, meshes, None, (), log)
            tour, nav, ents = {"result": "NOT RUN", "rows": [], "zones": [], "doors": []}, walk_net(meshes, first, log), first
            flags.append(M.flag("tour_not_run", key, "the map has its own Zombies parts: the walk test of the scaffold does not fit it, use the map tool's own check", "review"))
        else:
            meshes, ents, q = scaffold(to, key, made, zones, extinction, agent, log)
            tour, hand, glb = q["report"], q["handoff"], q["glb"]
            nav = S.read(os.path.join(made, "nav.json"))
    except (IS.SourceError, Z.PlanError, SRC.Stop) as e:
        raise PortError(str(e)) from e
    for w, c in (info.get("missing_models") or {}).items():
        flags.append(M.flag("model_missing", w, "a model of the source has no file: its places stay empty", "review"))

    log("pictures and geometry ...")
    pics, colours, hidden = pictures(glb, raw.get("export") and [raw["export"], work], flags)
    build, move, props = drawn(glb, hidden)
    room = os.path.join(home, "geometry", "rooms", "map")
    os.makedirs(room, exist_ok=True)
    used = sorted({*build, *move, *(m for p in props for m in p["materials"])} - hidden)
    refs, rows = A.textures(ns, used, pics, colours, os.path.join(home, "textures"), flags, colour, log, cap=CAP, jobs=JOBS)
    new = {r["source"]: r["name"] for r in rows}
    parts = lambda group: [(new[m], *SRC.joined(group[m]), {}) for m in sorted(group)]
    prims = parts(build)
    rooms = [_room(room, "map", prims, own)]
    if move:                                                     # doors, lifts and barricades: they stand where the closed map has them
        rooms.append(_room(room, "movers", parts(move), own))
    S.write(os.path.join(home, "geometry", "manifest.json"), {"format": "blackwing_visual_bundle", "version": 1, "rooms": rooms, "scene": "scene.glb"})

    cols = os.path.splitext(path)[0] + "_collision.json"         # GrayWolf keeps the invisible walls as exact bodies
    exact = []
    if adapter == "cod" and os.path.isfile(cols) and not any(m.name.startswith(IS.ORIGINAL) for m in meshes):      # else they are in the map already, with all its other bodies
        exact = [np.array([q[:4] for q in b["sides"]], float) for b in S.read(cols).get("brushes", []) if b["contents"] & IS.PLAYER_CLIP]
        meshes = [m for m in meshes if m.name != "world_clip/bw_clip_player"]
    have = {m.name for m in meshes}                              # the doors the scaffold built stand only in the finished map
    meshes = list(meshes) + [m for m in Z.glb_meshes(glb, ents=ents) if m.name.startswith("brushmodel_") and m.name not in have]
    floor = np.array(nav["points"], float) if nav and not done else None      # the net of a finished Zombies map is no proof of its floors
    shapes, res = solid.make(meshes, floor, exact, log)
    shut_doors(shapes, ents, props, raw.get("export"), flags)
    origin = "made from the solid shapes" + (" and %d invisible walls of the source" % len(exact) if exact else "")
    S.write(os.path.join(home, "collision.json"), solid.data(shapes, own, origin, res))

    olds = {key, os.path.splitext(os.path.basename(raw["files"][0][1]))[0]}
    ents = [{k: v for k, v in e.items() if not k.startswith("_")} for e in ents]
    I.rename(ents, olds, own)
    I.one_world(ents, slot["worldspawn_id"])
    SRC.write_ents(os.path.join(home, own + ".map_ents"), ents)
    en = S.read(os.path.join(hand, "entities.json"))
    listed = en["entities"]
    I.rename_all(listed, olds, own)
    I.one_listed(listed, slot["worldspawn_id"])
    en.update(map=own, bo3_name=own)
    S.write(os.path.join(home, "entities.json"), en)
    env = I.environment(ents, own)
    if special and special.get("mood") and not env["sky"]["values"]:       # the game paints its sky in the program: what fits this place
        env["sky"] = {"origin": "chosen for this map, the source has none", "values": special["mood"]["sky"]}
        env["sun"] = {"origin": "chosen for this map, the source has none", "values": special["mood"]["sun"]}
    S.write(os.path.join(home, "environment.json"), env)
    if nav:
        S.write(os.path.join(home, "nav.json"), I.rename_all(dict(nav, map=own), olds, own))
    tour = I.rename_all(json.loads(json.dumps(tour)), olds, own)
    S.write(os.path.join(home, "tour_report.json"), dict(tour, map=own))
    text = os.path.join(made, "tour_report.md")
    if done:
        text = "# %s\n\n**NOT RUN**: the map has its own Zombies parts, so nothing was built into it.\n" % own
    else:
        with open(text, encoding="utf-8") as f:
            text = I.renamed(f.read(), olds, own)
    with open(os.path.join(home, "tour_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    scene(glb, home, rows, own)
    lit = air.into(home, own, path, air.places_of(next((p for r, p in raw["files"] if r == "entities"), "-")), log)      # lamps, room brightness and sky of the source
    env["sky"].update(picture=lit["sky"], picture_from=lit["sky_from"], picture_is_the_games_own=lit["sky_is_the_games_own"])
    env["lamps"] = {"count": lit["lamps"], "from": lit["lamps_from"], "rooms_with_a_brightness": lit["rooms"], "where": "geometry/scene.glb (KHR_lights_punctual)"}
    S.write(os.path.join(home, "environment.json"), env)
    log("walkable net ...")
    rep, mesh = navmesh.into(home, agent, log=log, keep=0 if done else Z.SPAWN_MIN)      # after the renaming: it writes the map's own name and its rows into the tour report
    listed = [e for e in listed if e["id"] not in rep.get("taken_out", ())]
    tour["rows"] = tour["rows"] + rep["rows"]
    flags += [M.flag("navmesh", own, "%s: %s" % (q["check"], q["found"]), "review") for q in rep["rows"] if q["ok"] is False]
    md = S.read(os.path.join(hand, "models.json"))
    tex = {s["path"]: {"name": os.path.basename(s["path"]), "file": s["path"], "semantic": k, "dds_target": s["format"], "sha256": s["sha256"]} for t in rows for k, s in t["slots"].items()}
    by = {}
    for m in md["models"]:                                       # named in the entity list
        by[m["name"].lower()] = m
    for p in props:
        p["materials"] = [new.get(m, m) for m in p["materials"]]
        by[p["name"].lower()] = dict(by.get(p["name"].lower(), {}), **p)
    for m in by.values():                                        # the file it was, and the name it gets in this map
        m["asset"] = A.C.material_name(ns, m["name"])
    md.update(map=own, models=sorted(by.values(), key=lambda m: m["name"]), textures=[tex[k] for k in sorted(tex)])
    S.write(os.path.join(home, "models.json"), md)
    soft = lambda m: m not in hidden and not any(k in m.lower() for k in SOLID.SKIP)
    back = {b: a for a, b in new.items()}
    roles = {}
    for e in listed:
        roles[e["role"]] = roles.get(e["role"], 0) + 1
    word = I.WORD
    man = dict(P._head(raw, raw["turned"], raw["scale"]), mode="zombies", rules=RULES, extinction=tour.get("extinction"),
               geometry={"gltf": "geometry/rooms/map/map.gltf", "obj": "geometry/rooms/map/map.obj", "scene": "geometry/scene.glb", "converter": "geometry/scene.glb", "triangles": int(sum(r["triangles"] for r in rooms)),
                         "vertices": int(sum(len(p[1]) for p in prims)), "materials": len(used), "surfaces": [{"material": p[0], "triangles": len(p[4]), "solid": bool(soft(back[p[0]]))} for p in prims], "bounds": rooms[0]["bounds"]},
               collision={"path": "collision.json", "boxes": len(shapes.boxes), "hulls": len(shapes.hulls), "movers": len(shapes.movers), "origin": origin, **res}, entities={"path": "entities.json", "count": len(listed), "roles": [{"role": r, "count": c} for r, c in sorted(roles.items())]},
               models={"path": "models.json", "count": len(props), "placed": sum(p["count"] for p in props), "triangles": sum(p["triangles"] for p in props)},
               zones=[{k: z[k] for k in ("name", "cells", "spawners")} for z in tour["zones"]], doors=[{"id": d["id"], "kind": d["kind"], "cost": int(d["cost"]), "width": float(d["width"])} for d in tour["doors"]],
               scaffold={"added": not done, "why": "%d Zombies parts were in the source" % done if done else "the source is no Zombies map: zones, doors, windows, spawners, wall-buys, box, perks and power were added"},
               nav={"path": "nav.json" if nav else None, "mesh": mesh}, environment={"path": "environment.json", **{k: env[k]["origin"] for k in ("sky", "sun", "fog")}, "lights": max(len(env["lights"]), lit["lamps"])}, standalone=I.head(slot), tour={"result": tour["result"], "path": "tour_report.json", "checks": [{"check": q["check"], "result": word[q["ok"]], "found": q["found"]} for q in tour["rows"]]},
               textures=rows, flags=flags)
    man["counts"] = {"rooms": len(rooms), "entities": len(listed), "entities_by_role": roles, "models": len(props), "textures": len(tex)}
    man["registry"] = (reg, slot)
    return P._finish(man, home, log)
