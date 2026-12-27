"""The edge of a Zombies map of World at War, Black Ops 1 or Black Ops 2 (12-26).

In the games invisible walls hold the players in the streets and rooms. GrayWolf writes them out for Ghosts only. Without them one walked out of
Shangri-La into the jungle and out of Nuketown into the desert: 22,800 floor places instead of about 5,000.

The entity list of these games says where their zombies walk: every node_pathnode is there. In the maps with real walls all round (Nacht, Verruckt,
Der Riese) 98.5 to 99.7 % of the floor lies within 256 units of such a point, in Shangri-La and Nuketown only 33 and 37 %. So what is farther away, and is no
corner of a room, is outside, and an invisible wall is put there. A gun, box, perk or door that could be reached stays within reach.

limit(path, ents) changes the .glb and its material list. Measured with the same boxes and the same walker as the BO7 build (bo3_own_map.py)."""
import collections
import heapq
import json
import os
import re

import numpy as np

import import_sources as IS

REACH = 8.0                                   # floor boxes of 32 units, measured along the floor
NOOK = 48                                     # a piece of floor up to this many boxes is a corner without a path point, not the way out
FEW = 40                                      # fewer path points say nothing about a map
NAME, STUFF = "world_clip/bw_clip_play", "bw_clip_player"      # solid, never drawn: the material the converter uses for every such wall
HIGH, IN = 200, 3                             # height of the wall over the floor; a wall stands this far inside its box, so the box beside it stays free


def points(ents):
    """where the zombies of the game walk"""
    out = []
    for e in ents:
        if e.get("classname") == "node_pathnode":
            p = IS.nums(e.get("origin", ""))
            if p and len(p) == 3:
                out.append(p)
    return np.array(out, float).reshape(-1, 3)


class Floor:
    """the floor boxes one can reach from the start, and how far they are from something"""
    def __init__(self, seen, lo):
        import bo3_solid_map as S
        self.S, self.lo, self.cells = S, lo, sorted(seen)
        self.no = {c: i for i, c in enumerate(self.cells)}
        self.col = collections.defaultdict(list)
        for i, j, k in self.cells:
            self.col[i, j].append(k)
        self.next = [self._beside(c) for c in self.cells]

    def _beside(self, c, step=3):
        """[(number, how far)]: the four sides, and the corners between two open sides"""
        i, j, k = c
        side = {}
        for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            h = min((h for h in self.col.get((i + a, j + b), ()) if abs(h - k) <= step), key=lambda h: abs(h - k), default=None)
            if h is not None:
                side[a, b] = h
        out = [(self.no[i + a, j + b, h], 1.0) for (a, b), h in side.items()]
        for a in (1, -1):
            for b in (1, -1):
                if (a, 0) in side and (0, b) in side:
                    h = min((h for h in self.col.get((i + a, j + b), ()) if abs(h - side[a, 0]) <= step and abs(h - side[0, b]) <= step), key=lambda h: abs(h - k), default=None)
                    if h is not None:
                        out.append((self.no[i + a, j + b, h], 2 ** .5))
        return out

    def at(self, p, reach=1, up=64):
        """the number of the floor box under or beside a place"""
        i, j, z = int((p[0] - self.lo[0]) // self.S.CELL), int((p[1] - self.lo[1]) // self.S.CELL), (p[2] - self.lo[2]) / self.S.VZ
        best = min((((a * a + b * b) * 4 + abs(k - z), (i + a, j + b, k)) for a in range(-reach, reach + 1) for b in range(-reach, reach + 1) for k in self.col.get((i + a, j + b), ())
                    if abs(k - z) * self.S.VZ <= up), default=None)
        return best and self.no[best[1]]

    def far(self, seeds, cost=None):
        """-> (how far every box is from the nearest seed, the box one comes from)"""
        d, back = np.full(len(self.cells), np.inf), [-1] * len(self.cells)
        q = [(0.0, s) for s in set(seeds)]
        for _w, s in q:
            d[s] = 0
        heapq.heapify(q)
        while q:
            w, a = heapq.heappop(q)
            if w > d[a]:
                continue
            for b, how in self.next[a]:
                v = w + how * (cost[b] if cost is not None else 1)
                if v < d[b] - 1e-9:
                    d[b], back[b] = v, a
                    heapq.heappush(q, (v, b))
        return d, back

    def pieces(self, on):
        """the parts of the boxes `on` that hang together"""
        lab, out = {}, []
        for s in np.flatnonzero(on).tolist():
            if s in lab:
                continue
            lab[s], q = len(out), [s]
            for a in q:
                for b, how in self.next[a]:
                    if how == 1 and on[b] and b not in lab:
                        lab[b] = lab[s]
                        q.append(b)
            out.append(q)
        return out


def inside(f, nodes, spots, start):
    """f: Floor, spots: places players use -> which boxes belong to the map (bool), one piece with the start"""
    seeds = {f.at(p) for p in nodes} - {None}
    use = {f.at(p, 4, 130) for p in spots} - {None}
    if len(seeds) < FEW:
        return np.ones(len(f.cells), bool)
    seeds |= use
    for _ in range(4):
        d, _b = f.far(seeds)
        near = d <= REACH
        for q in f.pieces(~near):
            if len(q) <= NOOK:
                near[q] = True
        keep = np.zeros(len(near), bool)
        keep[next(q for q in f.pieces(near) if start in set(q))] = True
        lost = [u for u in use if not keep[u]]
        if not lost:
            break
        _d, back = f.far([start], np.where(near, 1.0, 10.0))     # the way there is part of the map too, best where zombies walk
        for a in lost:
            while a >= 0 and a != start:
                if not near[a]:
                    seeds.add(a)
                a = back[a]
    return keep


def walls(f, keep):
    """invisible walls on the boxes just outside, joined to long ones -> [(low corner, high corner)]"""
    S, up = f.S, collections.defaultdict(list)
    for (i, j, k), on in zip(f.cells, keep.tolist()):
        if on:
            up[i, j].append(k)
    edge = {f.cells[b] for a in np.flatnonzero(keep).tolist() for b, how in f.next[a] if how == 1 and not keep[b]}

    def top(c):                                                  # not into the floor above
        return min([c[2] + HIGH / S.VZ] + [k - 1 for k in up.get(c[:2], ()) if k > c[2]])
    out, done = [], set()
    for ax in (0, 1):                                            # first the ones that go on along y, then what is left along x
        by = {}
        for c in sorted(edge - done):
            by.setdefault(c[ax], []).append(c)
        for row in by.values():
            row.sort(key=lambda c: (c[1 - ax], c[2]))
            runs = []
            for c in row:
                r = next((r for r in runs if r[-1][1 - ax] == c[1 - ax] - 1 and abs(r[-1][2] - c[2]) <= 3), None)
                r.append(c) if r else runs.append([c])
            for r in runs:
                if ax == 0 and len(r) == 1:
                    continue
                done |= set(r)
                a, b = np.min(r, 0), np.max(r, 0)
                hi = min(map(top, r))
                out.append(([f.lo[0] + a[0] * S.CELL + IN, f.lo[1] + a[1] * S.CELL + IN, f.lo[2] + (a[2] - 1) * S.VZ],
                            [f.lo[0] + (b[0] + 1) * S.CELL - IN, f.lo[1] + (b[1] + 1) * S.CELL - IN, f.lo[2] + max(hi, b[2] + 1) * S.VZ]))
    return out


def look(path, ents):
    """the walk of the BO7 build in this file -> (Floor, recipe) or None when there is no start"""
    import bo3_map_room_to_ff as R
    import bo3_own_map as OWN
    import bo3_solid_map as S
    import bo3_whole_map_to_ff as W
    import mp_to_zm as Z
    quiet = lambda *a: None
    S.R = S.R or R
    try:
        r = OWN.read(os.path.splitext(os.path.basename(path))[0], ents)
        pts = W.used_points(ents)
        pts = pts[np.linalg.norm((pts - np.array(r["start"]))[:, :2], axis=1) < OWN.reach(ents)]
        r["box"] = [round(float(v)) for v in (*(pts.min(0) - (700, 700, 350)), *(pts.max(0) + (700, 700, 700)))]      # as in its first step
        mp = R.Map(path)
        Z.stand_brushes(mp.j, ents, (), R.matrix)                # boards stand in their windows
        sold = {b[1:] for d in r["doors"] for b in d["brushes"]}
        for nd in mp.j["nodes"]:                                 # every door is open
            m = re.match(r"brushmodel_(\d+)", nd.get("name") or "")
            if m and m[1] in sold:
                nd.pop("mesh", None)
        lo = r["box"][:3]
        fl, fu = S.grids(mp, lo, r["box"][3:], skip=S.SKIP + OWN.UNSEEN[:1], log=quiet)
        OWN.fence(fl, fu, lo, r)
        s = OWN.Solid(fl, fu, lo, r, log=quiet)
    except SystemExit:
        return None
    return Floor(s.main, lo), r


def wanted(path, ents, own=False):
    """does this map tell where its zombies walk, and not where its invisible walls are? (Ghosts brings them). own: the walls of the game are in the map,
    but not those zombies come through: there the edge is looked for all the same"""
    return len(points(ents)) >= FEW and (own or IS.player_clips(path) is None)


def limit(path, ents, log=print, own=False):
    """puts the wall into the file -> {places before, places inside, pieces of wall}, or {} when the map says nothing or needs none"""
    import mp_to_zm as Z
    if not wanted(path, ents, own):
        return {}
    nodes = points(ents)
    doc, buf = Z.read_glb(path)
    if any(n.get("name") == NAME for n in doc["nodes"]):
        return {}
    got = look(path, ents)
    if got is None:
        return {}
    f, r = got
    start = f.at(r["start"], 4, 130)
    if start is None:
        return {}
    spots = [*r["starts"], *(p for d in r["doors"] for p in d["at"]), *(p["pos"] for p in r["props"] if p["kind"] != "window"), *([r["power"]["pos"]] if r["power"] else [])]
    keep = inside(f, nodes, spots, start)
    boxes = walls(f, keep)
    if not boxes:
        return {}
    m = Z.box_mesh(IS, NAME, boxes)
    n = Z.add_mesh(doc, buf, NAME, m.v, [t for i, t in enumerate(m.f) if i % 12 > 3], STUFF)      # only the four sides: nobody walks along the top
    root = doc["scenes"][doc.get("scene", 0)]["nodes"]
    (doc["nodes"][root[0]]["children"] if len(root) == 1 and "children" in doc["nodes"][root[0]] else root).append(n)
    lists = os.path.splitext(path)[0] + ".materials.json"
    with open(lists, encoding="utf-8") as h:
        mats = json.load(h)
    if all(q["name"] != STUFF for q in mats["materials"]):
        mats["materials"].append({"name": STUFF, "alpha": "blend", "bw_collision": True})
    Z.save_glb(path, doc, buf)
    with open(lists, "w", encoding="utf-8", newline="\n") as h:
        json.dump(mats, h)
    did = {"floor_places": len(keep), "of_the_map": int(keep.sum()), "pieces_of_wall": len(boxes)}
    log("   the edge of the map: %d of %d floor places belong to it (the game's own %d path points say where), %d pieces of invisible wall" % (did["of_the_map"], did["floor_places"], len(nodes), len(boxes)))
    return did
