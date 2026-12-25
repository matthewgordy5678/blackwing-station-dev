"""bo7_nav_write.py: writes BO7's own walk file ("navmesh") from flat pieces of floor, so BO7's zombies can find their way on an own map.

Files only: it makes the bytes of the asset. Putting them into a pack and trying them in the game are two other steps.
Every rule below was measured on six walk files of BO7 (ruby, hornet, mantis, firefly, karma, the studio) and on one map made by a player that is
known to be played with it. See README.md, "What was measured".

  py -3.12 -B bo7_nav_write.py map <finished map folder of the map tool: collision.json, nav.json, entities.json> <name> <out.asset>
  py -3.12 -B bo7_nav_write.py json <navmesh.json of the map tool> <name> <out.asset> [<navmesh.json for radius 24>] [<navmesh.json for radius 55>]
  py -3.12 -B bo7_nav_write.py check <asset> ...
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = next((p for p in (os.path.join(HERE, "..", "..", "tools"), HERE) if os.path.isfile(os.path.join(p, "newmap_codec_navmesh.py"))), None)
if TOOLS and TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import newmap_codec_navmesh as N  # noqa: E402  (our reader; its encode() makes the bytes, its parse() is the judge)

F = np.float32
HEADER = N.NAVSET[55]["graph_header"]
MARGIN = 0.0072                                                  # BO7 widens every box of its search tree by this much
SPEED = 72.0                                                     # agent[0]: units a second; the key of a side is the way in thousandths of a second
MOST = 127                                                       # corners one piece can have (7 bits)
# layer: who walks on it (agent = speed, size of a grid cell when it was built, radius, step, height) and the number in its tail
LAYERS = {0: {"agent": [72.0, 5.0, 15.0, 10.0, 72.0], "tail": 8199},
          4: {"agent": [72.0, 10.0, 55.0, 38.0, 96.0], "tail": None},
          5: {"agent": [72.0, 3.0, 24.0, 10.0, 72.0], "tail": 8198}}
RADIUS = {15: 0, 24: 5, 55: 4}


class NavError(ValueError):
    pass


def key_of(name):
    """the number BO7 keeps instead of a name; a level's own walk file carries the level's name, one in a pack any name of its own"""
    h = 0x47F5817A5EF961BA
    for c in name.lower().replace("\\", "/").encode():
        h = ((h ^ c) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h & 0x7FFFFFFFFFFFFFFF


def _middle(P, how):
    """centre of gravity (BO7's own) or the plain middle of the corners (the player's map)"""
    if how == "mean":
        return P.mean(0)
    t = np.cross(P[1:-1] - P[0], P[2:] - P[0])
    n = t.sum(0)
    s = t @ n / np.linalg.norm(n)
    return ((P[0] + P[1:-1] + P[2:]) / 3 * s[:, None]).sum(0) / s.sum()


def third(P):
    """the corner that makes the biggest triangle with corners 0 and 1: BO7 takes the plane of a piece from these three"""
    return 2 + int(np.linalg.norm(np.cross(P[1] - P[0], P[2:] - P[0]), axis=1).argmax())


def way(a, b):
    """the key of a side between two pieces: the time from middle to middle"""
    return int(np.floor(np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)) * 1000 / SPEED)) + 1


def tidy(rings):
    """rings of corners -> float32 rings that go left round seen from above; says what is wrong instead of repairing it silently"""
    out = []
    for k, r in enumerate(rings):
        P = np.asarray(r, F).reshape(-1, 3)
        if not 3 <= len(P) <= MOST or not np.isfinite(P).all():
            raise NavError("piece %d has %d corners (3 to %d are possible)" % (k, len(P), MOST))
        Q = P.astype(float)
        n = np.cross(Q[1:-1] - Q[0], Q[2:] - Q[0]).sum(0)
        if abs(n[2]) < 1e-3:
            raise NavError("piece %d stands upright or has no surface" % k)
        P = P[::-1].copy() if n[2] < 0 else P
        Q = P.astype(float)
        u, v = np.roll(Q, -1, 0) - Q, np.roll(Q, -2, 0) - np.roll(Q, -1, 0)
        c = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        if (c < -1e-2 * np.hypot(u[:, 0], u[:, 1]) * np.hypot(v[:, 0], v[:, 1]) - 1e-6).any():
            raise NavError("piece %d is not convex" % k)
        out.append(P)
    return out


def tree(lo, hi, mid, off, margin=MARGIN):
    """the search tree in BO7's order: cut in half along the longest side of the box, left half first"""
    leaf, axis, a, b, area = [], [], [], [], []
    todo = [np.arange(len(mid))]
    while todo:
        q = todo.pop()
        if len(q) == 1:
            leaf.append(1)
            area.append(int(off[q[0]]))
            continue
        x = int((hi[q].max(0) - lo[q].min(0)).argmax())
        q = q[np.argsort(mid[q, x], kind="stable")]
        h = len(q) // 2
        leaf.append(0)
        axis.append(x)
        a.append(float(F(hi[q[:h], x].max() + margin)))
        b.append(float(F(lo[q[h:], x].min() - margin)))
        todo += [q[h:], q[:h]]
    return {"is_leaf": leaf, "axis": axis, "split_a": a, "split_b": b, "leaf_area": area}


def graph(rings, layer=0, middle="gravity", margin=MARGIN):
    """flat convex pieces that share whole sides (corner by corner, the same numbers) -> one net in the shape of our reader"""
    if layer not in LAYERS:
        raise NavError("layer %r is not known (0 = radius 15, 5 = radius 24, 4 = radius 55)" % layer)
    R = tidy(rings)
    if not R:
        raise NavError("no pieces for layer %d" % layer)
    n = np.array([len(r) for r in R])
    off = HEADER + np.concatenate([[0], np.cumsum(N.AREA_SIZE + N.EDGE_SIZE * n)[:-1]])
    C = np.array([_middle(r.astype(float), middle) for r in R]).astype(F)
    rad = [float(F(np.linalg.norm(r.astype(float) - c.astype(float), axis=1).max() * (1 + 1e-6))) for r, c in zip(R, C)]
    side = {}
    for k, r in enumerate(R):
        t = [p.tobytes() for p in r]
        for s in zip(t, t[1:] + t[:1]):
            if s[0] == s[1]:
                raise NavError("piece %d has a side without length" % k)
            if s in side:
                raise NavError("pieces %d and %d lie on top of each other" % (side[s], k))
            side[s] = k
    E = {q: [] for q in ("adjacent_area", "x", "y", "z", "flags", "pair_key")}
    for k, r in enumerate(R):
        t = [p.tobytes() for p in r]
        for p, s in zip(r.tolist(), zip(t, t[1:] + t[:1])):
            o = side.get(s[::-1])
            E["adjacent_area"].append(0 if o is None else int(off[o]))
            E["pair_key"].append(0 if o is None else way(C[k], C[o]))
            E["flags"].append(0)
            for q, v in zip("xyz", p):
                E[q].append(v)
    lo, hi = np.array([r.min(0) for r in R], float), np.array([r.max(0) for r in R], float)
    box = [float(F(v)) for v in (*lo.min(0), *hi.max(0))]
    kd = tree(lo, hi, C.astype(float), off, margin)
    kd["bbox"] = [float(F(v)) for v in (*(lo.min(0) - margin), *(hi.max(0) + margin))]
    who = LAYERS[layer]
    return {"layer": layer, "has_tail_flag": int(who["tail"] is not None), "agent": list(who["agent"]), "bbox": box, "up_axis": 2, "name": "",
            "areas": {"center_x": C[:, 0].tolist(), "center_y": C[:, 1].tolist(), "center_z": C[:, 2].tolist(), "radius": rad, "flags": [0] * len(R),
                      "usage": [third(r.astype(float)) << 24 | 0x110000 | layer << 11 for r in R], "edge_count": n.tolist()},
            "edges": E, "kd": kd, "tail": None if who["tail"] is None else {"code": who["tail"], "floats": [1.0, 288.0, 72.0]}}


def asset(layers, name, segments=None, **how):
    """{layer: rings} -> the bytes of a whole walk file called `name` (an int is taken as the finished key)"""
    G = [graph(layers[k], k, **how) for k in sorted(layers)]
    if not G:
        raise NavError("nothing to write")
    model = {"codec": "newmap_codec_navmesh", "model_version": 1, "header": {"ai_group_key": name if isinstance(name, int) else key_of(name), "const_08": 28},
             "graphs": [{"slot_04": 0xFFFFFFFF, "mask_4c": sum(1 << k for k in layers), "scratch_flag": 0, "scratch_pointer_set": False,
                         "frame": {"version": 3, "endian_flag": 0, "runtime_flags": 0, "constant_flags": N.FRAME_CONSTANT_FLAGS, "payload": {"navset_version": 55, "graphs": G}}}],
             "hull_groups": [], "hull_ids": None, "boxes": None, "volumes": None, "links": None, "segments": segments}
    return N.encode(model)


def rings_of(model):
    """a read walk file -> [(layer, rings)]"""
    out = []
    for r in model["graphs"]:
        for g in ((r["frame"] or {}).get("payload") or {"graphs": ()})["graphs"]:
            e = g["edges"]
            X, at, R = np.array([e["x"], e["y"], e["z"]], F).T, 0, []
            for n in g["areas"]["edge_count"]:
                R.append(X[at:at + n])
                at += n
            out.append((g["layer"], R))
    return out


def tree_faults(g):
    """walks the tree of one net: every piece has to lie inside all the boxes on the way to it, else BO7 would not find it from above"""
    e, k = g["edges"], g["kd"]
    n = np.array(g["areas"]["edge_count"])
    at = np.concatenate([[0], np.cumsum(n)[:-1]])
    X = np.array([e["x"], e["y"], e["z"]], F).T
    lo, hi = np.minimum.reduceat(X, at), np.maximum.reduceat(X, at)
    num = {int(o): i for i, o in enumerate(HEADER + np.concatenate([[0], np.cumsum(N.AREA_SIZE + N.EDGE_SIZE * n)[:-1]]))}
    bad, i, j, stack = 0, 0, 0, [()]
    for leaf in k["is_leaf"]:
        rules = stack.pop()
        if leaf:
            p = num[k["leaf_area"][j]]
            j += 1
            bad += any(hi[p, x] > v + 2e-3 if left else lo[p, x] < v - 2e-3 for x, left, v in rules)
        else:
            x, a, b = k["axis"][i], k["split_a"][i], k["split_b"][i]
            i += 1
            stack += [rules + ((x, False, b),), rules + ((x, True, a),)]
    return bad


def report(blob):
    """what is in a walk file, and whether it follows the measured rules -> (rows, faults)"""
    m = N.parse(blob, True)                                      # strict: sizes, checksums, both sides of every neighbour, tree
    rows, bad = [], []
    for g in (g for r in m["graphs"] for g in ((r["frame"] or {}).get("payload") or {"graphs": ()})["graphs"]):
        A, E = g["areas"], g["edges"]
        n = np.array(A["edge_count"])
        X, at = np.array([E["x"], E["y"], E["z"]], float).T, np.concatenate([[0], np.cumsum(n)])
        C = np.array([A["center_x"], A["center_y"], A["center_z"]], float).T
        num = {int(o): i for i, o in enumerate(HEADER + np.concatenate([[0], np.cumsum(N.AREA_SIZE + N.EDGE_SIZE * n)[:-1]]))}
        own, oth = np.repeat(np.arange(len(n)), n), np.array([num[o] if o else -1 for o in E["adjacent_area"]])
        z = oth >= 0
        key = np.floor(np.linalg.norm(C[own[z]] - C[oth[z]], axis=1) * 1000 / SPEED) + 1
        up = list(range(len(n)))                                 # islands: pieces that hang together

        def top(q):
            while up[q] != q:
                up[q] = up[up[q]]
                q = up[q]
            return q
        for a, b in zip(own[z].tolist(), oth[z].tolist()):
            up[top(a)] = top(b)
        size = sorted(np.bincount([top(q) for q in range(len(n))]).tolist(), reverse=True)
        flat = sum(((np.cross(P[1:-1] - P[0], P[2:] - P[0]).sum(0))[2] <= 0) for P in (X[at[i]:at[i + 1]] for i in range(len(n))))
        r = {"layer": g["layer"], "pieces": len(n), "sides": len(own), "open": int(z.sum()), "islands": sum(s > 0 for s in size), "biggest": size[0],
             "keys_off": int((np.abs(np.array(E["pair_key"])[z] - key) > 1).sum()), "wrong_way_round": flat, "tree_faults": tree_faults(g),
             "layer_bits_off": sum((u & 0xFFFF) != g["layer"] << 11 for u in A["usage"])}
        rows.append(r)
        bad += ["layer %d: %s = %d" % (g["layer"], k, r[k]) for k in ("keys_off", "wrong_way_round", "tree_faults", "layer_bits_off") if r[k]]
    return rows, bad


def from_json(path):
    """navmesh.json of the map tool -> rings; pieces of closed doors belong to it (BO7 shuts them with an obstacle while the door stands)"""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if d.get("schema") != "blackwing_navmesh":
        raise NavError("%s is not a navmesh.json of the map tool" % path)
    X = np.asarray(d["corners"], F)
    return [X[p["corners"]] for p in d["pieces"]]


def from_map(home, log=print):
    """a finished map folder -> {layer: rings}, one net for each size of walker, made by the map tool (tools/bw_port/navmesh.py)"""
    from bw_port import PortError, navmesh, schema
    rd = {k: schema.read(os.path.join(home, k + ".json")) if os.path.isfile(os.path.join(home, k + ".json")) else None for k in ("collision", "nav", "entities")}
    if rd["collision"] is None:
        raise NavError("no collision.json in %s" % home)
    out = {}
    for layer in (0, 5, 4):
        _speed, _cell, radius, _step, height = LAYERS[layer]["agent"]
        try:
            n = navmesh.build(rd["collision"], rd["nav"], (rd["entities"] or {}).get("entities"), {"radius": radius, "height": height, **({"climb": 38.0} if layer == 4 else {})}, None, log)
        except PortError as e:
            if layer == 0:
                raise
            log("layer %d (radius %g) is left out: %s" % (layer, radius, e))
            continue
        X = np.asarray(n.corners, F)
        out[layer] = [X[p] for p in n.polys]
    return out


def main(a):
    if len(a) == 4 and a[0] == "map" or len(a) >= 4 and a[0] == "json":
        L = from_map(a[1]) if a[0] == "map" else dict(zip((0, 5, 4), (from_json(p) for p in (a[1], *a[4:6]))))
        b = asset(L, a[2])
        rows, bad = report(b)
        with open(a[3], "xb") as f:                              # never over a file that is there
            f.write(b)
        print("%s: %d bytes, key %016x" % (a[3], len(b), key_of(a[2])))
    elif len(a) >= 2 and a[0] == "check":
        rows, bad = [], []
        for p in a[1:]:
            with open(p, "rb") as f:
                r, q = report(f.read())
            rows += [{"file": os.path.basename(p), **x} for x in r]
            bad += [os.path.basename(p) + " " + x for x in q]
    else:
        print(__doc__)
        return 2
    print("\n".join(str(r) for r in rows) + "\n" + ("FAULTS: " + "; ".join(bad) if bad else "OK"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
