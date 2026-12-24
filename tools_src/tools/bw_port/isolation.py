"""Every map is a map of its own: its own name, its own worldspawn, floor, light and lists, nothing of another map and nothing of a BO7 map.

scaffold_host() the empty level of this map, written before anything else: host_map/. Nothing of a BO7 map is copied, so nothing of one can be left in it
rename()        the old names of the map inside every value of its places
environment()   environment.json: sky, sun, fog and lamps of this map, or a plain statement that the source has none (never those of another map)
check()         one finished folder, also against host_map_registry.json. The rows go into the tour report
compare()       two or more finished folders against each other

    py -m bw_port isolate <folder> [<folder> ...]

Files only: this shows that a package brings everything itself and names no other map. It does not show that BO7 starts it."""
import collections
import json
import math
import os
import re

import numpy as np

from . import PortError, registry as G, schema as S

OWN_RX = re.compile(r"^zm_bw_[a-z0-9]+(?:_[a-z0-9]+)*$")
STOCK = re.compile(r"(?<![a-z0-9])(?:(?:srv|ww|eng|ens|techsets)_)?((?:zm|mp|cp|ob)_(?:sat|frontend_sat)_[a-z0-9_]+)", re.I)      # every map of BO7 is called like this
# maps of older games by name: a package may not name any of them but itself
OLD = ("zm_factory zm_theater zm_prototype zm_asylum zm_sumpf zm_cosmodrome zm_temple zm_moon zm_tomb zm_zod zm_castle zm_island zm_stalingrad zm_genesis zm_transit zm_nuked zm_highrise zm_prison zm_buried "
       "zm_usermap zm_levelcommon mp_alien_town mp_alien_last mp_alien_armory mp_alien_beacon mp_alien_dlc3").split()
PARENT = re.compile(r"^(?:include|includes|parent|parent_map|parent_zone|zone_parent|zone_parent_swap|base_map|basemap|host|host_map|ref_map|inherits|extends|zone_maps|collision_tiles_off)$", re.I)
FAR = 4096                                                       # a sky model or a camera may stand so far outside the building
PLACES = {"spawn_player", "zombie_spawn", "window", "door", "perk_machine", "mystery_box", "pap", "power", "wallbuy", "zone"}
_ALONE = r"(?<!zm_bw_)(?<!ws_bw_)(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])"        # a whole word part, and not the tail of a name that is already the new one
_START = r"(?<![A-Za-z0-9_])(?:srv_|ww_|eng_|ens_|techsets_)?(%s)(?![A-Za-z0-9])"      # at the start of a name: a map or something of it. p7_zm_zod_lamp is a prop with an old name
WORD = {True: "PASS", False: "FAIL", None: "note"}


def rename(ents, olds, new):
    """the old names of this map in every value but the name of a model file, as whole word parts -> how many values changed"""
    n = 0
    for e in ents:
        for k, v in list(e.items()):
            if isinstance(v, str) and not asset(k, v):
                w = renamed(v, olds, new)
                e[k], n = w, n + (w != v)
    return n


def asset(k, v):
    """a name of a model, a clip or a kind of thing: it says what something is, not to which map it belongs, and is found by it"""
    return bool(re.search(r"^classname$|model|anim", k, re.I) or re.match(r"(?:p\d|t\d|c|v|fx|veh|wpn)_", v))


def renamed(text, olds, new):
    olds = sorted({o.lower() for o in olds} - {new}, key=len, reverse=True)
    return re.sub(_ALONE % "|".join(map(re.escape, olds)), new, text, flags=re.I) if olds else text


def rename_all(d, olds, new):
    """the same for any JSON: keys and values, but no name of a model file"""
    if isinstance(d, list):
        d[:] = [rename_all(v, olds, new) for v in d]
        return d
    if isinstance(d, dict):
        q = {renamed(k, olds, new): v if isinstance(v, str) and asset(k, v) else rename_all(v, olds, new) for k, v in d.items()}
        d.clear()
        d.update(q)
        return d
    return renamed(d, olds, new) if isinstance(d, str) else d


def one_listed(rows, ident):
    """the same single worldspawn in the rows of entities.json"""
    ws = [r for r in rows if r.get("classname") == "worldspawn"]
    if len(ws) == 1:
        ws[0]["kv"]["worldspawn_id"] = ident
    else:
        import handoff_standard as HS
        q = ws[0] if ws else dict(HS.base_entity({"kv": {"classname": "worldspawn"}, "index": 0}, "bw_port"), id="world", role="other", subtype="worldspawn")
        q["origin"] = q.get("origin") or [0.0, 0.0, 0.0]
        q["kv"] = dict(q["kv"], worldspawn_id=ident)
        rows[:] = [q] + [r for r in rows if r.get("classname") != "worldspawn"]


def head(slot):
    """the part of the manifest that says how this map wants to be started; stamp() fills in the result"""
    key = slot["host_map_id"]
    return {**{k: slot[k] for k in (*G.H.UNIQUE_FIELDS, "mode")}, "level_below": None, "host_slot": "host_map/host_manifest.json", "entry": "%s starts as a level of its own: its geometry, collision, places and light are the only ones. If Kronos needs a level to begin with, that has to be an empty one under this same name" % key,
            "unload": "all pieces belong to the zone %s and leave with it; nothing is put into the zone of another map" % key, "result": "NOT RUN", "live_verified": False, "checks": []}


def stamp(home, man, registry=None):
    """check one finished folder and write the rows into the manifest and the tour report -> rows"""
    rows = check(home, man, registry=registry)
    said = [{"check": q["check"], "result": WORD[q["ok"]], "found": q["found"]} for q in rows]
    man["standalone"].update(result=result(rows), checks=said)
    S.write(os.path.join(home, S.FILE["map"]), man)
    p = os.path.join(home, "tour_report.json")
    S.write(p, dict(S.read(p), standalone={"result": result(rows), "rows": rows}))
    p = p[:-4] + "md"
    with open(p, encoding="utf-8") as h:
        text = h.read().split("\n## A map of its own")[0]
    with open(p, "w", encoding="utf-8", newline="\n") as h:
        h.write(text + markdown(rows))
    return rows


def one_world(ents, ident):
    """exactly one worldspawn, the first of the list -> how many were there"""
    ws = [e for e in ents if e.get("classname") == "worldspawn"]
    ents[:] = [dict(ws[0] if ws else {"classname": "worldspawn"}, worldspawn_id=ident)] + [e for e in ents if e.get("classname") != "worldspawn"]
    return len(ws)


GONE = ("geometry", "props", "collision", "lights", "light_overrides", "spawns", "zones", "doors", "wallbuys", "perks", "scripts")


def scaffold_host(home, slot):
    """host_map/: the level the map is put on. Made new and empty, so nothing of a BO7 map or of the last map can be in it"""
    key, d = slot["host_map_id"], os.path.join(home, "host_map")
    os.makedirs(d, exist_ok=True)
    ws = {"classname": "worldspawn", "worldspawn_id": slot["worldspawn_id"]}
    with open(os.path.join(d, key + ".map_ents"), "w", encoding="utf-8", newline="\n") as h:
        h.write("{\n" + "".join('"%s" "%s"\n' % q for q in ws.items()) + "}\n")
    S.write(os.path.join(d, "zone.json"), {"schema": "blackwing_host_zone", "version": "1.0", "zone": key, "prefix": slot["zone_prefix"], "assets": [], "note": "what the empty level itself holds; the map brings its own files"})
    S.write(os.path.join(d, "host_manifest.json"), {"schema": "blackwing_empty_host", "version": "1.0", "map": key, "worldspawn_id": slot["worldspawn_id"], "zone_prefix": slot["zone_prefix"], "level_below": None, "stripped": True, "holds": {k: 0 for k in GONE},
            "entities": [ws], "why": "Kronos needs a level to begin with. This one is empty and carries the map's own name. It is a plan in files, not a level BO7 has loaded", "live_verified": False})


def environment(ents, key):
    ws = next((e for e in ents if e.get("classname") == "worldspawn"), {})
    pick = lambda *w: {k: v for k, v in sorted(ws.items()) if isinstance(v, str) and any(q in k.lower() for q in w)}
    lights = [e for e in ents if str(e.get("classname", "")).startswith("light")]
    sky, sun, fog = pick("sky"), pick("sun", "ambient", "ev", "lut", "bloom", "vcolor"), pick("fog")
    return {"map": key, "inherits": None, "sky": {"origin": "source" if sky else "none in the source: a plain sky of its own is needed", "values": sky}, "sun": {"origin": "source" if sun else "none in the source", "values": sun},
            "fog": {"origin": "source" if fog else "none in the source", "values": fog},
            "lights": [{"origin": _v(e.get("origin")), "angles": _v(e.get("angles")), "class": e["classname"], "colour": e.get("_color", ""), "radius": e.get("radius", ""), "intensity": e.get("intensity", "")} for e in lights],
            "note": "names of the source game: its sky, look-up and fog files are not in this folder"}


def _v(s):
    try:
        q = [float(x) for x in str(s).split()][:3]
        return q if len(q) == 3 and all(map(math.isfinite, q)) else None
    except ValueError:
        return None


# --------------------------------------------------------------------------------------------- one folder
def _strings(d, at=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _strings(v, "%s.%s" % (at, k) if at else str(k))
    elif isinstance(d, list):
        for v in d:
            yield from _strings(v, at + "[]")
    elif isinstance(d, str):
        yield at, d


def _keys(d):
    if isinstance(d, dict):
        for k, v in d.items():
            yield k, v
            yield from _keys(v)
    elif isinstance(d, list):
        for v in d:
            yield from _keys(v)


def _texts(home):
    for d, _s, fs in os.walk(home):
        for f in fs:
            if f.lower().endswith((".json", ".gltf", ".map_ents", ".mtl", ".md")):
                p = os.path.join(d, f)
                with open(p, encoding="utf-8", errors="replace") as h:
                    yield os.path.relpath(p, home).replace(os.sep, "/"), h.read()


def names(man):
    """what the map calls its own: (its zone, {pictures, materials, models})"""
    return man["name"], {q["path"].rsplit("/", 1)[-1] for t in man["textures"] for q in t["slots"].values()}, {t["name"] for t in man["textures"]}


def triangles(home, man):
    """every corner triple of the building as whole tenths of an inch, whatever order"""
    out = set()
    folder = os.path.join(home, "geometry", "rooms", "map")
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".gltf"):
            continue
        j = S.read(os.path.join(folder, f))
        with open(os.path.join(folder, j["buffers"][0]["uri"]), "rb") as h:
            buf = h.read()

        def acc(i, n):
            a = j["accessors"][i]
            b = j["bufferViews"][a["bufferView"]]
            t = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
            return np.frombuffer(buf, t, a["count"] * n, b.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, n)
        for m in j["meshes"]:
            for q in m["primitives"]:
                v = np.round(acc(q["attributes"]["POSITION"], 3).astype(float) * 10).astype(np.int64)
                t = v[acc(q["indices"], 1).astype(np.int64).reshape(-1, 3)]
                t = np.take_along_axis(t, np.lexsort((t[:, :, 2], t[:, :, 1], t[:, :, 0]), axis=1)[:, :, None], 1)
                out.update(map(bytes, np.ascontiguousarray(t.reshape(-1, 9))))
    return out


def check(home, man, others=(), registry=None):
    """-> rows like those of the tour report: check, ok (None = a note), found. others = names of more maps this one may not mention.
    registry = the list, or (the list, the claim of the build that runs)"""
    key, rows, me = man["name"], [], man["standalone"]
    row = lambda name, ok, text: rows.append({"check": "standalone: " + name, "ok": ok, "found": text})
    rd = lambda f: S.read(os.path.join(home, f)) if os.path.isfile(os.path.join(home, f)) else None
    folder = os.path.basename(os.path.abspath(home))
    en, md, col, env, hand, void = (rd(f) for f in ("entities.json", "models.json", "collision.json", "environment.json", "manifest.json", "host_map/host_manifest.json"))
    mesh = (man.get("nav") or {}).get("mesh") or {}
    net = rd("navmesh.json") if mesh.get("path") else None
    said = {"folder": folder, **{n: (d or {}).get("map") for n, d in (("entities.json", en), ("models.json", md), ("collision.json", col), ("environment.json", env), ("manifest.json", hand), ("host_map/host_manifest.json", void), ("navmesh.json", net)) if d is not None}}
    wrong = ["%s says %s" % q for q in said.items() if q[1] != key]
    row("own name", bool(OWN_RX.match(key)) and not STOCK.search(key) and not wrong, "%s in %d places%s" % (key, len(said), "; but " + ", ".join(wrong) if wrong else "")
        if OWN_RX.match(key) else "%s is no name of its own: it has to be zm_bw_<map>" % key)

    if registry:
        bad = G.check(*((registry, home, man) if isinstance(registry, str) else (registry[0], home, man, registry[1])))
        row("its place in the list", not bad, "%s, %s and %s are its own in %s" % (key, me["zone_prefix"], me["worldspawn_id"], G.FILE) if not bad else "; ".join(bad[:4]))
    need = {"entities.json": en, "models.json": md, "collision.json": col, "environment.json": env, "host_map/host_manifest.json": void, "host_map/zone.json": rd("host_map/zone.json"), "nav.json": rd("nav.json"), **{f: os.path.isfile(os.path.join(home, f)) or None for f in (key + ".map_ents", "host_map/%s.map_ents" % key)}}
    gone = [f for f, d in need.items() if d is None] + [man["geometry"][k] for k in ("gltf", "obj", "scene") if not os.path.isfile(os.path.join(home, man["geometry"][k]))]
    gone += [mesh[k] for k in ("path", "obj", "detour") if mesh.get(k) and not os.path.isfile(os.path.join(home, mesh[k]))]
    dds = [q["path"] for t in man["textures"] for q in t["slots"].values()]
    gone += [p for p in dds if not os.path.isfile(os.path.join(home, p))]
    row("everything is in the folder", not gone, "geometry, collision, places, models, light, walk net and %d pictures" % len(dds) if not gone else "missing: " + ", ".join(gone[:6]))

    out = []
    for f, d in (("entities.json", en), ("models.json", md), (S.FILE["map"], man), ("geometry/manifest.json", rd("geometry/manifest.json")), ("geometry/scene.materials.json", rd("geometry/scene.materials.json"))):
        base = os.path.dirname(os.path.join(home, f))
        for at, v in _strings(d):
            if at.rsplit(".", 1)[-1] in ("path", "file", "uri", "mtl", "gltf", "bin", "obj", "scene", "converter") and not at.startswith("source."):
                p = os.path.normpath(os.path.join(base if f.startswith("geometry") else home, v))
                if re.match(r"^[A-Za-z]:|^[\\/]", v) or os.path.commonpath([os.path.abspath(p), os.path.abspath(home)]) != os.path.abspath(home):
                    out.append("%s: %s" % (f, v))
    row("no file of another folder", not out, "every path stays inside the folder" if not out else "%d paths lead out, the first: %s" % (len(out), out[0]))

    w = [sum(e.get("classname", (e.get("kv") or {}).get("classname")) == "worldspawn" for e in (en or {}).get("entities", ()))]
    ids = {(e.get("kv") or {}).get("worldspawn_id") for e in (en or {}).get("entities", ()) if e.get("classname") == "worldspawn"}
    p = os.path.join(home, key + ".map_ents")
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as h:
            t = h.read()
        w.append(len(re.findall(r'"classname"\s+"worldspawn"', t)))
        ids |= set(re.findall(r'"worldspawn_id"\s+"([^"]*)"', t))
    row("one worldspawn", w == [1, 1] and ids == {me["worldspawn_id"]}, "%s in entities.json, %s in %s.map_ents, called %s" % (w[0], w[1] if len(w) > 1 else "none", key, ", ".join(sorted(map(str, ids))) or "nothing"))

    mine = {o.lower() for f in man["source"]["files"] for o in [os.path.splitext(os.path.basename(f["path"]))[0]]}
    more = sorted({o.lower() for o in (*OLD, *others)} - mine - {key}, key=len, reverse=True)
    ours = {key, me["zone_prefix"].rstrip("_"), me["worldspawn_id"]}
    rx = re.compile(_START % "|".join(map(re.escape, sorted({*more, *ours}, key=len, reverse=True))), re.I)      # the longest first: the map's own name is found and left out
    host, other, own_old = collections.Counter(), collections.Counter(), 0
    self_rx = re.compile(_ALONE % "|".join(map(re.escape, sorted(mine, key=len, reverse=True))), re.I)
    for f, t in _texts(home):
        for m in STOCK.finditer(t):
            host[f, m.group(1).lower()] += 1
        for m in rx.finditer(t):
            other[f, m.group(1).lower()] += m.group(1).lower() not in ours
        if f == key + ".map_ents":                               # places only: a model file keeps the name it has
            own_old += sum(bool(self_rx.search(v)) for k, v in re.findall(r'"([^"]*)"\s+"([^"]*)"', t) if not asset(k, v)) if mine != {key} else 0
    row("no BO7 map underneath", not host, "no BO7 map is named in any list" if not host else ", ".join("%s: %s (%d)" % (*k, n) for k, n in host.most_common(5)))
    other = +other
    row("no other map", not other, "no other map is named in any list" if not other else ", ".join("%s: %s (%d)" % (*k, n) for k, n in other.most_common(5)))
    row("old name gone", not own_old, "the source's name is only in the origin note" if not own_old else "%d places still carry the source's name" % own_old)

    par = [(f, k, v) for f, d in (("entities.json", en), ("models.json", md), (S.FILE["map"], man), ("collision.json", col), ("environment.json", env)) if d for k, v in _keys(d) if PARENT.match(str(k)) and v not in (None, "", [], {}, False)]
    par += [("entities.json", "misc_prefab", (e.get("kv") or {}).get("model", "")) for e in (en or {}).get("entities", ()) if (e.get("kv") or {}).get("classname") == "misc_prefab"]
    row("no include or parent", not par, "nothing is taken from a parent" if not par else "%d, the first: %s" % (len(par), par[0]))

    many = [(w, n) for w, q in (("zone", [z["name"] for z in man["zones"]]), ("door", [d["id"] for d in man["doors"]]), ("material", [t["name"] for t in man["textures"]]), ("picture", [p.lower() for p in {q["path"] for m in man["textures"] for q in m["slots"].values()}]),
                                ("model", [m.get("asset") or m["name"] for m in (md or {}).get("models", ())]), ("place", [e.get("id") for e in (en or {}).get("entities", ())])) for n, c in collections.Counter(q).items() if c > 1]
    pre = me["zone_prefix"]
    alien = [n for n in (*names(man)[2], *(m.get("asset") or m["name"] for m in (md or {}).get("models", ())), *(q["path"].rsplit("/", 1)[-1] for t in man["textures"] for q in t["slots"].values())) if not n.startswith(pre)]
    row("own prefix", not alien, "every material, picture and model starts with " + pre if not alien else "%d without %s, the first: %s" % (len(alien), pre, alien[0]))
    row("every name once", not many, "zones, doors, materials, pictures, models and places have names of their own" if not many else "%d names twice, the first: %s %s" % (len(many), *many[0]))
    if void is not None:
        full = [k for k in GONE if void["holds"].get(k) != 0] + ["entities"] * ([e.get("classname") for e in void["entities"]] != ["worldspawn"]) + ["a level below"] * (void["level_below"] is not None)
        full += ["zone.json"] * bool((need["host_map/zone.json"] or {}).get("assets")) + ["another worldspawn"] * ([e.get("worldspawn_id") for e in void["entities"]] != [me["worldspawn_id"]])
        p = os.path.join(home, "host_map", key + ".map_ents")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as h:
                full += ["places in " + os.path.basename(p)] * (h.read().count("{") != 1)
        else:
            full.append("%s is missing" % os.path.basename(p))
        row("plan of an empty level", not full, "host_map, a plan in files: no geometry, props, collision, lights or spawns, one bare worldspawn" if not full else "not right: " + ", ".join(full))

    lo, hi = (np.array(man["geometry"]["bounds"][k], float) for k in ("mins", "maxs"))
    here = [(e.get("role"), np.array(e["origin"], float), e.get("id")) for e in (en or {}).get("entities", ()) if e.get("origin") and len(e["origin"]) == 3 and (e.get("kv") or {}).get("classname") != "worldspawn"]
    off = [q for q in here if q[0] in PLACES and ((q[1] < lo - 64) | (q[1] > hi + 64)).any()]
    far = [q for q in here if ((q[1] < lo - FAR) | (q[1] > hi + FAR)).any()]
    row("places stand in this map", not off, "all %d places of the game are inside its own %d x %d x %d" % (sum(q[0] in PLACES for q in here), *(hi - lo)) if not off else "%d outside, the first: %s %s at %d %d %d" % (len(off), off[0][2], off[0][0], *off[0][1]))
    if far:
        row("things far away", None, "%d things without a use stand more than %d away, the first: %s at %d %d %d" % (len(far), FAR, far[0][2], *far[0][1]))
    b = _body(col)
    if b is not None:
        bad = (b[0] < lo - FAR).any() or (b[1] > hi + FAR).any()
        row("floor and walls belong to it", not bad, "collision %s to %s" % tuple(" ".join("%d" % x for x in q) for q in b))
    nv = need["nav.json"]
    if nv:
        q = np.array(nv["points"], float).reshape(-1, 3)
        bad = int(((q < lo - 64) | (q > hi + 64)).any(1).sum())
        row("walk net belongs to it", bool(len(q)) and not bad, "%d points%s" % (len(q), ", %d of them outside" % bad if bad else ""))
    row("start in BO7", None, "needs an empty level under the name %s; the way in is written, no map has reached a match on it yet. Leaving a map: BO7 drops its packs with the map's own class" % key)
    return rows


LEFT = {"entities": "places", "floors": "floors", "drawn_parts": "drawn parts", "light_parts": "light parts", "walk_files": "walk files", "start_places": "start places"}


def level(man, folder):
    """the real level file of this map (empty_host.py: empty_host_manifest.json). What is still in it is OPEN, it never counts as passed"""
    d = S.read(os.path.join(folder, "empty_host_manifest.json"))
    rows, left, bound = [], d.get("left") or {}, d.get("bound_to") or {}
    row = lambda name, ok, text: rows.append({"check": "level file: " + name, "result": {True: "PASS", False: "FAIL", None: "OPEN"}[ok], "found": text})
    row("name", d.get("map") == man["name"], "%s, the map is %s" % (d.get("map"), man["name"]))
    row("replaces or includes no BO7 map", not d.get("replaces_stock_map") and not d.get("inherits"), "replaces %s, takes from %s" % (d.get("replaces_stock_map"), d.get("inherits")))
    changed = [k for k, h in (d.get("files") or {}).items() if not os.path.isfile(os.path.join(folder, "map", k)) or G.sha(os.path.join(folder, "map", k)) != h]
    row("files", bool(d.get("files")) and not changed, "%d files, as they were built" % len(d.get("files") or ()) if not changed else "not as built: " + ", ".join(changed))
    n = {t: sum(left[k].values()) if isinstance(left[k], dict) else len(left[k]) for k, t in LEFT.items() if left.get(k)}
    row("stripped", None if n or d.get("open") or not left else True, "still in it: " + (", ".join("%d %s" % (c, t) for t, c in n.items()) or "nothing") + "".join("; " + t for t in d.get("open") or ()))
    if bound.get("map") != man["name"]:
        row("map put on it", None, "not put on it yet")
    else:
        row("map put on it", False if bound.get("touches_left_overs") or bound.get("result") != "PASS" else None if bound.get("squares_the_studio_lacks") else True,
            "%s left-over things near the map; floor squares nobody has tried: %s" % (len(bound.get("touches_left_overs") or ()), ", ".join(map(str, bound.get("squares_the_studio_lacks") or ())) or "none"))
    return rows


def _body(col):
    """the box around the still collision"""
    pts = []
    for b in (col or {}).get("boxes", ()):
        v = [b[k] for k in ("mins", "maxs") if k in b] if isinstance(b, dict) else [b[:3], b[3:6]] if len(b) >= 6 else []
        pts += v
    for h in (col or {}).get("hulls", ()):
        pts += (h.get("points") or h.get("vertices") or [h[k] for k in ("mins", "maxs") if k in h]) if isinstance(h, dict) else []
    if not pts:
        return None
    q = np.array(pts, float).reshape(-1, 3)
    return q.min(0), q.max(0)


def result(rows):
    return "FAIL" if any(q["ok"] is False for q in rows) else "PASS"


def markdown(rows):
    return "\n## A map of its own: %s\n\n| Check | Result | Found |\n|---|---|---|\n" % result(rows) + "".join("| %s | %s | %s |\n" % (q["check"], WORD[q["ok"]], q["found"]) for q in rows)


# --------------------------------------------------------------------------------------------- several folders
def compare(homes, registry=None, levels=()):
    """levels = folders of real level files, each one goes to the map of its name
    -> rows for every pair and for each folder; with the list, every folder has to be the one of its line"""
    mans = [(h, S.read(os.path.join(h, S.FILE["map"]))) for h in homes]
    for k in G.H.UNIQUE_FIELDS:                                  # before anything else: with one id two maps can not even be told apart
        twice = [n for n, c in collections.Counter(m["standalone"][k].lower() for _h, m in mans).items() if c > 1]
        if twice:
            raise PortError("CONFLICT: two of these maps have the same %s: %s" % (k, ", ".join(twice)))
    old = lambda m: {m["standalone"]["worldspawn_id"], m["standalone"]["zone_prefix"].rstrip("_")} | {os.path.splitext(f["path"])[0].lower() for f in m["source"]["files"] if f["role"] == "map"}
    rows = {m["name"]: check(h, m, [x for _h, o in mans if o is not m for x in (o["name"], *old(o))], registry) for h, m in mans}
    tri = {m["name"]: triangles(h, m) for h, m in mans}
    mods = {m["name"]: {q["asset"] for q in S.read(os.path.join(h, "models.json"))["models"] if q.get("asset")} for h, m in mans}
    pairs = []
    for i, (_h, a) in enumerate(mans):
        for _g, b in mans[i + 1:]:
            row = lambda name, ok, text: pairs.append({"maps": [a["name"], b["name"]], "check": "pair: " + name, "ok": ok, "found": text})
            na, nb = names(a), names(b)
            for what, x, y in (("host map id, zone prefix or worldspawn", {a["standalone"][k] for k in G.H.UNIQUE_FIELDS}, {b["standalone"][k] for k in G.H.UNIQUE_FIELDS}), ("picture files", na[1], nb[1]), ("materials", na[2], nb[2]), ("models", mods[a["name"]], mods[b["name"]])):
                same = sorted(x & y)
                row("no shared " + what, not same, "%d and %d, none shared" % (len(x), len(y)) if not same else "%d shared, the first: %s" % (len(same), same[0]))
            same = tri[a["name"]] & tri[b["name"]]
            twins = {f["sha256"] for f in a["source"]["files"] if f["role"] == "map"} & {f["sha256"] for f in b["source"]["files"] if f["role"] == "map"}
            if twins:                                            # two versions of one map: the building has to be the same, only never in one file
                row("same building in both", None, "both were made from one export: %d triangles are the same, each folder has its own copy" % len(same))
            else:
                row("no shared geometry", not same, "%d and %d different triangles, none the same" % (len(tri[a["name"]]), len(tri[b["name"]])) if not same else "%d triangles stand at the same place in both" % len(same))
            x = {q["sha256"]: q["path"] for t in a["textures"] for q in t["slots"].values()}
            y = {q["sha256"] for t in b["textures"] for q in t["slots"].values()}
            n = sum(k in y for k in x)
            row("own copies", None, "%d pictures look the same in both; each map has its own file with its own name" % n)
    file = {S.read(os.path.join(p, "empty_host_manifest.json"))["map"]: p for p in levels}
    lost = sorted(set(file) - set(rows))
    if lost:
        raise PortError("a level file for a map that is not here: " + ", ".join(lost))
    real = {m["name"]: level(m, file[m["name"]]) if m["name"] in file else [{"check": "level file: there", "result": "OPEN", "found": "no level file was given"}] for _h, m in mans}
    ok = all(result(r) == "PASS" for r in rows.values()) and result(pairs) == "PASS" and all(q["result"] != "FAIL" for r in real.values() for q in r)
    return {"result": "PASS" if ok else "FAIL", "maps": {k: {"result": result(r), "checks": [dict(q, ok=None, result=WORD[q["ok"]]) for q in r]} for k, r in rows.items()},
            "pairs": [dict(q, ok=None, result=WORD[q["ok"]]) for q in pairs], "level_files": real, "own_level_in_bo7": "OPEN" if any(q["result"] != "PASS" for r in real.values() for q in r) else "built, never loaded", "offline_only": True, "live_verified": False}
