"""Toontown: Corporate Clash (Panda3D) -> one glTF with its list of places, which maps.py ports like the map of any other game.

  extract()   the open phase_*.mf archives of the installed game -> ttcc_exports/ (only read; one with a password stops everything)
  areas()     which layouts belong together: "ttc", "ttc+streets", ..., "world"
  stitch()    where each street and playground stands: two areas meet where their tunnels name each other, with a way as long as needed
  source()    -> (map.gltf, map.entities.json, report)

Panda3D itself runs in a Python of its own (BW_PANDA_PYTHON), so the tools do not need it."""
import json
import math
import os
import re
import subprocess

import numpy as np

from . import PortError

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = {"world": "ttcc_full_map", "town": "ttcc_full_map"}                                # areas -> name of the file; the others are ttcc_<areas>
#        short: (first part of the layout names, letters of its storages, letters in its tunnels, number of the playground, name)
HOODS = {"ttc": ("toontown_central", "TT", "tt", 2000, "Toontown Central"), "dd": ("donalds_dock", "DD", "dd", 1000, "Donald's Dock"), "ot": ("olde_toontown", "OT", "ot", 7000, "Olde Toontown"),
         "dg": ("daisys_garden", "DG", "dg", 5000, "Daffodil Gardens"), "mm": ("minnies_melody_land", "MM", "mm", 4000, "Mezzo Melodyland"), "br": ("the_burrrgh", "BR", "br", 3000, "The Brrrgh"),
         "oz": ("outdoor_zone", "OZ", "oz", 6000, "Acorn Acres"), "dl": ("donalds_dreamland", "DL", "dl", 9000, "Drowsy Dreamland"), "gz": ("golf_zone", "GZ", "gz", 17000, "Chip 'n Dale's MiniGolf"),
         "gs": ("goofy_speedway", "GS", "gs", 8000, "Goofy Speedway")}
TOWN = ("ttc", "dd", "mm", "br"), ("br_3300", "mm_4400", "dd_1400")    # the biggest piece of the world that lies flat with every area joined; streets that lead out of it stay out.
#        All 40 areas do not fit beside each other: in the game each one is loaded alone, so its streets may cross on paper
# the perk machines of these maps, in the order of the way through them (name, model, how many doors deep at least): our own shapes, staged/toontown_perks_1224
MACHINES = [["bw_tt_toonup", "bw_tt_perk_toonup", 0], ["bw_tt_fizz", "bw_tt_fizz", 1], ["bw_tt_trap", "bw_tt_perk_trap", 1], ["bw_tt_lure", "bw_tt_perk_lure", 1], ["bw_tt_squirt", "bw_tt_perk_squirt", 1],
            ["bw_tt_throw", "bw_tt_perk_throw", 2], ["bw_tt_sound", "bw_tt_perk_sound", 2], ["bw_tt_zap", "bw_tt_perk_zap", 2], ["bw_tt_drop", "bw_tt_perk_drop", 3]]
# sky (over the head, at the edge) and sun (colour, strength, height, direction). Chosen by us: the game paints its skies in the program
DAY = (("1a4dbf", "9ec7f2"), ("fff2d9", 1.0, 48, 35))
MOOD = {"dl": (("0b0a2e", "3a2a6e"), ("8fa4ff", .35, 60, 20)), "br": (("5f8fc4", "e4eef7"), ("eef4ff", .8, 28, 60)), "dd": (("5b86a8", "c6d8de"), ("ffeedd", .75, 35, 110)),
        "mm": (("2f5fd0", "f3c6dc"), ("ffe9d0", 1.0, 40, 300)), "ot": (("3b4f9a", "f2b07a"), ("ffc68c", .85, 16, 250)), "gs": (("2357c9", "bfe0ff"), ("fff6e0", 1.1, 60, 35))}
CLEAR = (("trolley", 30), ("fishing_spot", 9), ("hq", 24), ("gazebo", 10))      # feet round the things of the game that people walk up to
STOP = "bw_tt_stop"                                                 # the trolley takes you round for money: one stop in every area, called after the house beside it
LAND = (("library", "Library"), ("bank", "Bank"), ("clothes_shop", "Clothing_Shop"), ("toonhall", "Toon_Hall"), ("school_house", "School_House"), ("gazebo", "Gazebo"), ("gag_shop", "Gag_Shop"),
        ("_hq", "Toon_HQ"), ("pet_shop", "Pet_Shop"), ("fishing_shop", "Fishing_Shop"), ("kart_shop", "Kart_Shop"), ("trolley_station", "Trolley_Station"), ("tunnel", "Gate"), ("minigameArea", "Gate"))
STREET = {21: "Silly_Street", 22: "Loopy_Lane", 23: "Punchline_Place", 11: "Barnacle_Boulevard", 12: "Seaweed_Street", 13: "Lighthouse_Lane", 51: "Elm_Street", 52: "Maple_Street", 53: "Oak_Street",
          41: "Alto_Avenue", 42: "Baritone_Boulevard", 43: "Tenor_Terrace", 31: "Walrus_Way", 32: "Sleet_Street", 33: "Polar_Place", 91: "Lullaby_Lane", 92: "Pajama_Place"}      # where a tunnel leads; the rest is a "Gate"
CELL, ROOM, GAP, LONGEST = 10, 2.5, 60, 900                        # feet: one square; squares that houses need beside a floor; the shortest way (two tunnels back to back) and the longest
TUNNEL = re.compile(r"^linktunnel_([a-z]+)_(\d+)_")
PLACES = [os.path.join(os.environ.get(k) or "", "Corporate Clash", "resources") for k in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)")]


def resources(given=None):
    for p in ([given] if given else PLACES):
        if p and any(re.match(r"(?i)phase_[\w.]+\.mf$", f) for _d, _s, fs in os.walk(p) for f in fs):
            return p
    raise PortError("Corporate Clash is not here: %s has no phase_*.mf. Start its launcher once and let it load everything" % (given or "the usual folder"))


def _panda(*args, log=print):
    exe = os.environ.get("BW_PANDA_PYTHON")
    if not exe or not os.path.isfile(exe):
        raise PortError("Panda3D is needed to read this game: make a folder for it (py -3.12 -m venv panda_venv; panda_venv/Scripts/python -m pip install panda3d numpy pillow) and set BW_PANDA_PYTHON to its python.exe")
    r = subprocess.run([exe, "-I", "-B", os.path.join(HERE, "panda_read.py"), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    for t in r.stdout.splitlines():
        log("   " + t)
    if r.returncode:
        raise PortError((r.stderr.strip().splitlines() or ["the Panda3D reader stopped"])[-1])


def extract(out, res=None, log=print):
    _panda("extract", resources(res), out, log=log)
    return out


def layouts(root):
    """{"tt_2000": (hood, path, zone)} of every playground and street that is there"""
    r = {}
    for d in sorted(os.listdir(root)):
        q = os.path.join(root, d, "dna")
        for f in sorted(os.listdir(q)) if os.path.isdir(q) else ():
            for h, (stem, _s, let, base, _n) in HOODS.items():
                m = re.match(r"%s_(sz|\d+)\.dna$" % stem, f)
                if m:
                    zone = base if m.group(1) == "sz" else int(m.group(1))
                    r["%s_%d" % (let, zone)] = (h, "%s/dna/%s" % (d, f), zone)
    return r


def storages(root, hood, street):
    let, out = HOODS[hood][1], ["phase_4/dna/storage.dna", "phase_5/dna/storage_town.dna"]
    for n in ("storage_%s.dna", "storage_%s_sz.dna") + (("storage_%s_town.dna",) if street else ()):
        out += ["%s/dna/%s" % (d, n % let) for d in sorted(os.listdir(root)) if os.path.isfile(os.path.join(root, d, "dna", n % let))]
    return out


def areas(root, what):
    """ttc | ttc+streets | ttc+tt_2100+... | town | world -> names of layouts()"""
    have = layouts(root)
    if what == "world":
        return list(have)
    if what == "town":
        out = [k for k, v in have.items() if v[0] in TOWN[0] and k not in TOWN[1]]
        return sorted(out, key=lambda k: k != "tt_2000")
    out = []
    for p in what.lower().split("+"):
        if p in HOODS:
            hood = p
            out.append("%s_%d" % (HOODS[p][2], HOODS[p][3]))
        elif p == "streets" and out:
            out += [k for k, v in have.items() if v[0] == hood and k not in out]
        else:
            out.append(p)
    bad = [k for k in out if k not in have]
    if bad or not out:
        raise PortError("no layout for %s; there are: %s" % (", ".join(bad) or what, ", ".join([*HOODS, *have, "town", "world"])))
    return out


def tunnels(places, area):
    """{area it leads to: (middle of its mouth, the way it looks: into the area)}; a street is known by its hundred: 2226 is a part of 2200.
    The models look different ways, so the way comes from where the mouth stands on its own model, not from the heading of the prop"""
    r = {}
    for p in places:
        m = TUNNEL.match(p["name"])
        if m and p["area"] == area:
            z = int(m.group(2))
            r["%s_%d" % (m.group(1), z if m.group(1) == "gz" else z // 100 * 100)] = (np.array(p.get("front") or p["at"], float), look(p))
    return r


def look(p):
    """degrees, one of the four sides of the model"""
    if not p.get("out"):
        return p["heading"] + 90
    d = math.degrees(math.atan2(p["out"][1], p["out"][0])) - p["heading"]
    return p["heading"] + round(d / 90) * 90


def turn(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])


def squares(p):
    return np.unique(np.floor(np.asarray(p, float)[:, :2] / CELL).astype(int), axis=0)


def stitch(places, names, floors=None, tries=24):
    """_stitch() takes the shortest way first, and that can shut the door for another area: other orders are tried until every area has room.
    The tries are always the same ones, so a map comes out the same every time"""
    best = None
    for k in range(tries):
        r = _stitch(places, names, floors, np.random.default_rng(k) if k else None)
        key = len(r[0]), -sum(float(np.linalg.norm(np.array(t["b"]) - t["a"])) for t in r[1])
        if best is None or key > best[0]:
            best = key, r
        if len(r[0]) == len(names):
            break
    return best[1]


def _stitch(places, names, floors, luck):
    """-> ({area: (turn, shift)}, the ways through the tunnels, pairs that stay shut). The game loads one area at a time, so its map is no
    map: laid out flat, its streets run through each other. Here two areas stand mouth to mouth behind each other, and the way between them
    is made as long as needed (GAP to LONGEST feet) until nothing stands in anything else. The first area stays where it is, the shortest way
    is taken first. A tunnel whose two ends do not meet that way stays shut, and an area that finds no room is told"""
    T = {n: tunnels(places, n) for n in names}
    around = np.array([(x, y) for x in range(-3, 4) for y in range(-3, 4) if x * x + y * y <= ROOM * ROOM])
    fat = lambda q: {tuple(c) for c in (q[:, None] + around[None]).reshape(-1, 2).tolist()}
    pts = {n: np.array([(x + .5, y + .5, 0) for x, y in (floors or {}).get(n, ())], float).reshape(-1, 3) * CELL for n in names}
    at, tubes, used, full = {names[0]: (np.eye(3), np.zeros(3))}, [], set(), {}
    extra = {frozenset((a, b)): luck.random() * 400 if luck else 0 for a in names for b in sorted(T[a])}

    def put(n):
        if len(pts[n]):
            full.update(dict.fromkeys(fat(squares(pts[n] @ at[n][0].T + at[n][1])), n))

    def way(a, b):
        """where b stands behind the tunnel of a -> (length, turn, shift, mouth, direction)"""
        (p, h), (q, k) = T[a][b], T[b][a]                        # b lies behind the mouth of a, and looks the other way
        R0, s0 = at[a]
        R, mouth, go = R0 @ turn(h + 180 - k), R0 @ p + s0, -(R0 @ turn(h) @ np.array([1.0, 0, 0]))
        side = np.array([-go[1], go[0], 0])
        for gap in range(GAP, LONGEST, 20):
            s = mouth + go * gap - R @ q
            if not len(pts[b]):
                return gap, R, s, mouth, go
            if any(tuple(c) in full for c in squares(pts[b] @ R.T + s).tolist()):
                continue
            mid = np.arange(GAP + 2 * CELL, gap - GAP - 2 * CELL, CELL / 2)            # near its ends the tunnel stands in its own two areas
            t = np.concatenate([mouth + go * m + side * w for m in mid[:, None] for w in (-10, 0, 10)]).reshape(-1, 3) if len(mid) else np.zeros((0, 3))
            if len(t) and any(tuple(c) in full for c in squares(t).tolist()):
                return None                                      # the way itself is shut, longer does not help
            return gap, R, s, mouth, go
        return None
    put(names[0])
    while True:
        best = None
        for a in at:
            for b in T[a]:
                if b in T and a in T[b] and b not in at:
                    w = way(a, b)
                    cost = w and w[0] + extra[frozenset((a, b))]
                    if w and (best is None or cost < best[3]):
                        best = w, a, b, cost
        if best is None:
            break
        (gap, R, s, mouth, go), a, b, _cost = best
        at[b] = R, s
        used.add(frozenset((a, b)))
        end = mouth + go * gap
        tubes.append({"between": [a, b], "a": mouth.tolist(), "b": end.tolist()})
        put(b)
        for c in fat(squares(np.array([mouth + go * m for m in range(GAP // 2, gap - GAP // 2 + 1, CELL // 2)]).reshape(-1, 3))):
            full.setdefault(c, "way")
    shut = sorted({tuple(sorted((a, b))) for a in at for b in T[a] if b in at and a != b and a in T[b] and frozenset((a, b)) not in used})
    return at, tubes, shut


def entities(rep, path):
    """the places of the game that prove a floor: where its people stand, in front of its doors and tunnels, where its robots walk. Only the
    points are used: people, robots, fishing and mini games stay behind, the scaffold sets zones, windows and enemies of its own. Without
    them the biggest floor would win, and that is the meadow behind the scenery"""
    ents = []
    for p in rep["places"]:
        at = np.array(p["at"], float)
        if p["code"] == "DCS" and "npc" in p["name"]:
            ents.append({"type": "player_spawn" if p["area"] == rep["areas"][0] else "enemy_spawn", "team": "allies", "position": _yup(at + (0, 0, 1)), "yaw": p["heading"] + 90})
        elif p["kind"] == "store_suit_point" and p["name"] == "STREET_POINT":
            ents.append({"type": "enemy_spawn", "position": _yup(at + (0, 0, 1)), "yaw": 0})
        elif p.get("front") and (TUNNEL.match(p["name"]) or p["kind"] == "landmark_building"):
            ents.append({"type": "enemy_spawn", "position": _yup(np.array(p["front"], float) + np.array([*p["out"], 0]) * 8 + (0, 0, 1)), "yaw": math.degrees(math.atan2(p["out"][1], p["out"][0]))})
        if TUNNEL.match(p["name"]):
            ents.append({"type": "marker", "name": p["name"].replace("_DNARoot", ""), "position": _yup(p.get("front") or at), "yaw": p["heading"]})
        far = 24 if TUNNEL.match(p["name"]) else 11 if p.get("front") else next((r for w, r in CLEAR if w in p["code"]), 0)
        if far:                                                  # no machine in front of a door, a tunnel, the trolley, a pier
            q = np.array(p["front"], float) + np.array([*p["out"], 0]) * (0 if far == 24 else 6) if p.get("front") else at
            ents.append({"type": "marker", "name": "keep_clear_%d" % (far * 12), "position": _yup(q), "yaw": 0})
        name, way = next((n for w, n in LAND if w in p["code"]), None), TUNNEL.match(p["name"])
        name = STREET.get(int(way[2]) // 100, name) if way else name
        if name:
            ents.append({"type": "marker", "name": "landmark_" + name, "position": _yup(p.get("front") or at), "yaw": 0})
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"space": "source", "entities": ents}, f, indent=1)
    return ents


def _yup(v):
    return [round(v[0], 4), round(v[2], 4), round(-v[1], 4)]


def mood(what):
    (top, edge), (c, k, high, turn) = MOOD.get(what, DAY)
    return {"sky": {"top": top, "edge": edge}, "sun": {"colour": c, "strength": k, "height": high, "yaw": turn}}


def ready(path, what=None, units="auto", log=print, **k):
    """path = the unpacked ttcc_exports, or the game's own folder: then BW_TTCC_EXPORTS says where it is unpacked to. One unit is a foot"""
    what = (what or "ttc").lower()
    if not any(os.path.isdir(os.path.join(path, d, "dna")) for d in (os.listdir(path) if os.path.isdir(path) else ())):
        out = os.environ.get("BW_TTCC_EXPORTS")
        if not out:
            raise PortError("say with BW_TTCC_EXPORTS where the game's files are unpacked to (1.6 GB)")
        path = extract(out, path, log)
    f, rep = source(path, what, NAME.get(what) or "ttcc_" + re.sub(r"[^a-z0-9]+", "_", what), log=log)
    return f, {"game": "ttcc", "units": "ft" if units == "auto" else units, "report": rep, "machines": MACHINES, "stops": STOP, "mood": mood(what)}


def source(root, what, name, log=print):
    names, have = areas(root, what), layouts(root)
    path = os.path.join(root, name + ".gltf")

    def panda(d, end):
        lay = os.path.join(root, name + ".layout.json")
        with open(lay, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        _panda("build", root, path, lay, log=log)
        with open(path[:-5] + end, encoding="utf-8") as f:
            return json.load(f)
    row = lambda n, M=None: {"name": n, "layout": have[n][1], "storages": storages(root, have[n][0], have[n][2] != HOODS[have[n][0]][3]), "matrix": M}
    if len(names) == 1:
        rep = panda({"areas": [row(names[0])]}, ".report.json")
    else:
        first = panda({"areas": [row(n) for n in names], "only_places": True}, ".places.json")
        at, tubes, shut = stitch(first["places"], names, first["floors"])
        rows, cover = [], {}
        for n in at:
            R, s = at[n]
            M = np.eye(4)
            M[:3, :3], M[3, :3] = R.T, s                         # Panda3D counts in rows
            rows.append(row(n, M.reshape(-1).tolist()))
            p = np.array([(x + .5, y + .5, 0) for x, y in first["floors"][n]], float).reshape(-1, 3) * CELL
            q = squares(p @ R.T + s)
            cover[n] = sorted({(x + i, y + k) for x, y in q.tolist() for i in (-2, -1, 0, 1, 2) for k in (-2, -1, 0, 1, 2)})
        rep = panda({"areas": rows, "tubes": tubes, "cover": cover}, ".report.json")
        rep.update(no_room=[n for n in names if n not in at], shut_tunnels=shut, tunnels=[[*t["between"], round(float(np.linalg.norm(np.array(t["b"]) - t["a"])))] for t in tubes])
        for n in rep["no_room"]:
            log("   %s finds no room: it stays out" % n)
    entities(rep, path[:-5] + ".entities.json")
    return path, rep
