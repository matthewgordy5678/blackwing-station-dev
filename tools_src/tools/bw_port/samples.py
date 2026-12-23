"""Three small self-made files as another game would export them (glTF: Y up, metres): a blaster, a person with Mixamo's bone names, a map with
its places as JSON. No game data. For the tests and to try the tool: py -m bw_port.samples <folder>"""
import json
import os
import sys

import numpy as np
from PIL import Image


class Gltf:
    def __init__(self):
        self.j = {"asset": {"version": "2.0", "generator": "Blackwing sample"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "images": [], "textures": [],
                  "accessors": [], "bufferViews": [], "buffers": [], "animations": [], "skins": []}
        self.b, self.pics = bytearray(), {}

    def acc(self, a, kind):
        a = np.asarray(a)
        self.b += b"\0" * (-len(self.b) % 4)
        self.j["bufferViews"].append({"buffer": 0, "byteOffset": len(self.b), "byteLength": a.nbytes})
        self.b += a.tobytes()
        r = {"bufferView": len(self.j["bufferViews"]) - 1, "componentType": {"float32": 5126, "uint32": 5125, "uint16": 5123}[a.dtype.name], "count": len(a), "type": kind}
        if kind in ("VEC3", "SCALAR") and a.dtype == np.float32:
            q = a.reshape(len(a), -1)
            r.update(min=q.min(0).tolist(), max=q.max(0).tolist())
        self.j["accessors"].append(r)
        return len(self.j["accessors"]) - 1

    def picture(self, name, fn, n=64):
        y, x = np.mgrid[0:n, 0:n] / n
        self.pics[name] = Image.fromarray(np.clip(np.dstack([np.broadcast_to(c, (n, n)) for c in fn(x, y)]) * 255, 0, 255).astype(np.uint8))
        self.j["images"].append({"uri": name})
        self.j["textures"].append({"source": len(self.j["images"]) - 1})
        return {"index": len(self.j["textures"]) - 1}

    def material(self, name, rgb, full=True):
        s = sum(map(ord, name))
        m = {"name": name, "pbrMetallicRoughness": {"baseColorTexture": self.picture(name + "_col.png", lambda x, y: [c * (.75 + .25 * np.sin(20 * x + s) * np.cos(17 * y)) for c in rgb]), "metallicFactor": 1.0, "roughnessFactor": 1.0}}
        if full:
            m["pbrMetallicRoughness"]["metallicRoughnessTexture"] = self.picture(name + "_orm.png", lambda x, y: [np.ones_like(x), .4 + .3 * x, .2 * y])
            m["normalTexture"] = self.picture(name + "_nrm.png", lambda x, y: [.5 + .1 * np.sin(40 * x), .5 + .1 * np.cos(40 * y), np.full_like(x, .98)])
        self.j["materials"].append(m)
        return len(self.j["materials"]) - 1

    def mesh(self, name, v, f, mat, joints=None, weights=None):
        """flat sides: every triangle has its own corners"""
        v, f = np.asarray(v, float), np.asarray(f)
        t = v[f]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.linalg.norm(n, axis=1)[:, None]
        p, n = t.reshape(-1, 3), np.repeat(n, 3, 0)
        ax = np.abs(n).argmax(1)
        uv = np.stack([np.where(ax == 0, p[:, 1], p[:, 0]), np.where(ax == 2, p[:, 1], p[:, 2])], 1) * 2
        a = {"POSITION": self.acc(p.astype("f4"), "VEC3"), "NORMAL": self.acc(n.astype("f4"), "VEC3"), "TEXCOORD_0": self.acc(uv.astype("f4"), "VEC2")}
        if joints is not None:
            a["JOINTS_0"] = self.acc(np.asarray(joints)[f.reshape(-1)].astype("u2"), "VEC4")
            a["WEIGHTS_0"] = self.acc(np.asarray(weights)[f.reshape(-1)].astype("f4"), "VEC4")
        self.j["meshes"].append({"name": name, "primitives": [{"attributes": a, "indices": self.acc(np.arange(len(p)).astype("u4"), "SCALAR"), "material": mat}]})
        return len(self.j["meshes"]) - 1

    def node(self, name, parent=None, **k):
        self.j["nodes"].append(dict(name=name, **k))
        i = len(self.j["nodes"]) - 1
        (self.j["scenes"][0]["nodes"] if parent is None else self.j["nodes"][parent].setdefault("children", [])).append(i)
        return i

    def clip(self, name, moves):
        """moves = [(node, "translation" | "rotation", [(second, value)])]"""
        a = {"name": name, "channels": [], "samplers": []}
        for node, path, ks in moves:
            t, v = np.array([k[0] for k in ks], "f4"), np.array([k[1] for k in ks], "f4")
            a["samplers"].append({"input": self.acc(t, "SCALAR"), "output": self.acc(v, "VEC%d" % v.shape[1]), "interpolation": "LINEAR"})
            a["channels"].append({"sampler": len(a["samplers"]) - 1, "target": {"node": node, "path": path}})
        self.j["animations"].append(a)

    def write(self, folder, name):
        os.makedirs(folder, exist_ok=True)
        for n, im in self.pics.items():
            im.save(os.path.join(folder, n))
        with open(os.path.join(folder, name + ".bin"), "wb") as f:
            f.write(self.b)
        self.j["buffers"] = [{"uri": name + ".bin", "byteLength": len(self.b)}]
        p = os.path.join(folder, name + ".gltf")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in self.j.items() if v != []}, f)
        return p


BOX = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])


def box(lo, hi):
    (a, b, c), (d, e, f) = np.minimum(lo, hi), np.maximum(lo, hi)
    return np.array([[a, b, c], [d, b, c], [d, e, c], [a, e, c], [a, b, f], [d, b, f], [d, e, f], [a, e, f]], float), BOX


def boxes(rows):
    v, f, n = [], [], 0
    for lo, hi in rows:
        a, b = box(lo, hi)
        v.append(a)
        f.append(b + n)
        n += 8
    return np.concatenate(v), np.concatenate(f)


def turn(axis, deg):
    a = np.radians(deg) / 2
    return [*(np.array(axis, float) * np.sin(a)), float(np.cos(a))]


def weapon(folder):
    """a blaster that points to -X, 0.62 m long, with a magazine and a slide of their own and a muzzle marker"""
    g = Gltf()
    steel, grip = g.material("Steel", (.45, .5, .55)), g.material("Grip", (.2, .16, .14), full=False)
    root = g.node("Blaster")
    v, f = boxes([((-.12, .02, -.022), (.2, .09, .022)), ((-.34, .045, -.01), (-.12, .065, .01)), ((.2, .0, -.018), (.28, .085, .018)), ((-.1, .09, -.006), (-.08, .11, .006)), ((.1, .09, -.01), (.12, .11, .01))])
    g.node("Body", root, mesh=g.mesh("Body", v, f, steel))
    g.node("Handle", root, mesh=g.mesh("Handle", *boxes([((.09, -.09, -.015), (.13, .02, .015))]), grip))
    mag = g.node("Magazine", root, translation=[0, .02, 0], mesh=g.mesh("Magazine", *boxes([((-.03, -.14, -.012), (.02, 0, .012))]), steel))
    slide = g.node("Slide", root, translation=[.05, .075, .022], mesh=g.mesh("Slide", *boxes([((-.02, -.005, 0), (.02, .005, .012))]), steel))
    g.node("Muzzle", root, translation=[-.34, .055, 0])
    g.node("Eject", root, translation=[.03, .08, .022])
    s = [.05, .075, .022]
    back = [.09, .075, .022]
    g.clip("Idle", [(root, "translation", [(0, [0, 0, 0]), (1, [0, .002, 0]), (2, [0, 0, 0])])])
    g.clip("Shoot", [(root, "translation", [(0, [0, 0, 0]), (.05, [.02, .004, 0]), (.2, [0, 0, 0])]), (slide, "translation", [(0, s), (.05, back), (.12, s)])])
    g.clip("Reload", [(mag, "translation", [(0, [0, .02, 0]), (.5, [0, -.25, 0]), (1.2, [0, -.25, 0]), (1.7, [0, .02, 0])]), (root, "rotation", [(0, turn((1, 0, 0), 0)), (.5, turn((1, 0, 0), 25)), (2, turn((1, 0, 0), 0))])])
    p = g.write(folder, "sample_blaster")
    with open(os.path.join(folder, "sample_blaster.preset.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "sample_blaster", "display": "Sample Blaster", "archetype": "smg", "stats": {"damage": 42, "rpm": 640, "clip": 28, "reserve": 168, "reload_s": 2.0}, "licence": "made by Blackwing for tests"}, f, indent=1)
    return p


def person(folder):
    """1.62 m, arms straight out, looks along +Z, bones named as Mixamo does; body, head and backpack are meshes of their own"""
    g = Gltf()
    cloth, skin, bag = g.material("Cloth", (.25, .35, .3)), g.material("Skin", (.8, .6, .5), full=False), g.material("Bag", (.4, .3, .2))
    arm = g.node("Armature")
    P = {"Hips": (None, (0, .9, 0)), "Spine": ("Hips", (0, 1.0, 0)), "Spine1": ("Spine", (0, 1.1, 0)), "Spine2": ("Spine1", (0, 1.2, 0)), "Neck": ("Spine2", (0, 1.36, 0)), "Head": ("Neck", (0, 1.42, .01))}
    for s, x in (("Left", 1), ("Right", -1)):
        P.update({s + "UpLeg": ("Hips", (.09 * x, .86, 0)), s + "Leg": (s + "UpLeg", (.09 * x, .48, .01)), s + "Foot": (s + "Leg", (.09 * x, .09, 0)), s + "ToeBase": (s + "Foot", (.09 * x, .02, .12)),
                  s + "Shoulder": ("Spine2", (.05 * x, 1.31, 0)), s + "Arm": (s + "Shoulder", (.16 * x, 1.31, 0)), s + "ForeArm": (s + "Arm", (.4 * x, 1.31, 0)), s + "Hand": (s + "ForeArm", (.63 * x, 1.31, 0))})
        for k, (n, z) in enumerate((("Index", .03), ("Middle", .01), ("Ring", -.01), ("Pinky", -.03))):
            for j in (1, 2, 3):
                P[s + "Hand%s%d" % (n, j)] = (s + "Hand" + ("%s%d" % (n, j - 1) if j > 1 else ""), ((.7 + .025 * j) * x, 1.31, z))
        for j in (1, 2, 3):
            P[s + "HandThumb%d" % j] = (s + "Hand" + ("Thumb%d" % (j - 1) if j > 1 else ""), ((.64 + .02 * j) * x, 1.3, .03 + .012 * j))
    ids, names = {}, list(P)
    for n, (p, at) in P.items():
        o = P[p][1] if p else (0, 0, 0)
        ids[n] = g.node("mixamorig:" + n, ids[p] if p else arm, translation=[round(a - b, 6) for a, b in zip(at, o)])
    num = {n: i for i, n in enumerate(names)}

    def part(name, rows, mat):
        v, f, J, W, n = [], [], [], [], 0
        for bone, nxt, lo, hi in rows:
            a, b = box(lo, hi)
            v.append(a)
            f.append(b + n)
            n += 8
            for q in a:
                d = [np.linalg.norm(q - np.array(P[k][1])) for k in (bone, nxt)]
                near = d[1] / (d[0] + d[1] + 1e-9)
                w = 1.0 if bone == nxt else min(1.0, .5 + near / 1.5)
                J.append([num[bone], num[nxt], 0, 0])
                W.append([w, 1 - w, 0, 0])
        g.node(name, None, mesh=g.mesh(name, np.concatenate(v), np.concatenate(f), mat, J, W), skin=0)
    rows = [("Hips", "Spine", (-.15, .84, -.09), (.15, 1.0, .09)), ("Spine1", "Spine2", (-.16, 1.0, -.09), (.16, 1.34, .1))]
    for s, x in (("Left", 1), ("Right", -1)):
        rows += [(s + "UpLeg", s + "Leg", (.02 * x, .48, -.07), (.16 * x, .86, .08)), (s + "Leg", s + "Foot", (.04 * x, .09, -.05), (.14 * x, .48, .06)), (s + "Foot", s + "ToeBase", (.04 * x, 0, -.06), (.14 * x, .09, .18)),
                 (s + "Arm", s + "ForeArm", (.16 * x, 1.26, -.05), (.4 * x, 1.36, .05)), (s + "ForeArm", s + "Hand", (.4 * x, 1.27, -.04), (.63 * x, 1.35, .04)), (s + "Hand", s + "Hand", (.63 * x, 1.285, -.045), (.71 * x, 1.335, .045))]
        for n, z in (("Index", .03), ("Middle", .01), ("Ring", -.01), ("Pinky", -.03)):
            rows.append((s + "Hand%s1" % n, s + "Hand%s2" % n, (.71 * x, 1.3, z - .008), (.8 * x, 1.32, z + .008)))
        rows.append((s + "HandThumb1", s + "HandThumb2", (.65 * x, 1.29, .045), (.7 * x, 1.31, .07)))
    part("Body", rows, cloth)
    part("Head", [("Neck", "Head", (-.05, 1.34, -.05), (.05, 1.44, .05)), ("Head", "Head", (-.08, 1.42, -.09), (.08, 1.62, .11))], skin)
    part("Backpack", [("Spine2", "Spine2", (-.12, 1.05, -.22), (.12, 1.32, -.09))], bag)
    inv = []
    for n in names:
        M = np.eye(4)
        M[:3, 3] = -np.array(P[n][1])
        inv.append(M.T.reshape(-1))
    g.j["skins"] = [{"joints": [ids[n] for n in names], "inverseBindMatrices": g.acc(np.array(inv, "f4"), "MAT4"), "skeleton": ids["Hips"]}]
    swing = lambda a: [(0, turn((1, 0, 0), a)), (.5, turn((1, 0, 0), -a)), (1, turn((1, 0, 0), a))]
    g.clip("Idle", [(ids["Spine1"], "rotation", [(0, turn((1, 0, 0), 0)), (1, turn((1, 0, 0), 3)), (2, turn((1, 0, 0), 0))])])
    g.clip("Walk", [(ids["LeftUpLeg"], "rotation", swing(25)), (ids["RightUpLeg"], "rotation", swing(-25)), (ids["Hips"], "translation", [(0, [0, .9, 0]), (.25, [0, .92, 0]), (.5, [0, .9, 0]), (1, [0, .9, 0])])])
    p = g.write(folder, "sample_scout")
    with open(os.path.join(folder, "sample_scout.preset.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "sample_scout", "display": "Sample Scout", "faction": "LIGHT", "role": "SCOUT TROOPER", "licence": "made by Blackwing for tests"}, f, indent=1)
    return p


def level(folder):
    """three lanes with doors between them, 98 x 65 m, two floors of colours; players and enemies stand where the JSON says"""
    U, W, L, H, T = .0254, 3840, 2560, 256, 16
    g = Gltf()
    mats = {k: g.material(k, c, full=k != "Crate") for k, c in (("Ground", (.4, .42, .36)), ("Wall", (.6, .58, .52)), ("Crate", (.5, .36, .2)))}
    put = lambda q: [(q[0][0] * U, q[0][2] * U, -q[0][1] * U), (q[1][0] * U, q[1][2] * U, -q[1][1] * U)]            # game inches -> glTF metres

    def wall(y0, a, b, holes, along):
        rows, at = [], a
        for h0, h1 in holes + [(b, b)]:
            if h0 > at:
                rows.append(((at, y0, 0), (h0, y0 + T, H)) if along == "x" else ((y0, at, 0), (y0 + T, h0, H)))
            at = h1
        return rows
    walls = wall(0, 0, W, [], "x") + wall(L - T, 0, W, [], "x") + wall(0, 0, L, [], "y") + wall(W - T, 0, L, [], "y")
    walls += wall(848, 0, W, [(500, 660), (1800, 1960), (3100, 3260)], "x") + wall(1712, 0, W, [(500, 660), (1800, 2100), (3100, 3260)], "x")
    walls += wall(1280, 0, L, [(360, 520), (1200, 1360), (2000, 2160)], "y") + wall(2560, 0, L, [(360, 520), (1100, 1500), (2000, 2160)], "y")
    for name, mat, rows in (("Ground", "Ground", [((0, 0, -16), (W, L, 0))]), ("Walls", "Wall", walls), ("Crates", "Crate", [((1600, 1200, 0), (1728, 1264, 40)), ((2200, 300, 0), (2328, 428, 48)), ((700, 2100, 0), (764, 2300, 40))])):
        g.node(name, None, mesh=g.mesh(name, *boxes([put(q) for q in rows]), mats[mat]))
    p = g.write(folder, "sample_lanes")
    at = lambda x, y, z=4: [round(x * U, 4), round(z * U, 4), round(-y * U, 4)]
    ents = [{"type": "player_spawn", "team": t, "position": at(x, 300 + 80 * i), "yaw": a} for t, x, a in (("allies", 200, 0), ("axis", 3600, 180)) for i in range(4)]
    ents += [{"type": "enemy_spawn", "position": at(x, y), "yaw": 0} for x in (400, 1900, 3200) for y in (400, 1300, 2200)]
    ents += [{"type": "marker", "name": "vista", "position": at(1900, 1200, 200)}]
    with open(os.path.join(folder, "sample_lanes.entities.json"), "w", encoding="utf-8") as f:
        json.dump({"space": "source", "entities": ents}, f, indent=1)
    return p


def all_(folder):
    return {"weapon": weapon(os.path.join(folder, "weapon")), "operator": person(os.path.join(folder, "operator")), "map": level(os.path.join(folder, "map"))}


if __name__ == "__main__":
    print(json.dumps(all_(sys.argv[1]), indent=1))
