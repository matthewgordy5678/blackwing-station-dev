"""glbcast.py (Claude 7, 2026-12-07): vertical ray casts into a Greyhound(x) BO3 map export (.glb). Read-only.

usage:
  py -3.12 glbcast.py <map.glb> <x> <y>                one cast, prints every surface hit (z, mesh, material)
  py -3.12 glbcast.py <map.glb> --points <in.json>     in.json = [[x, y], ...] -> prints JSON [[x, y, [[z, mesh, material], ...]], ...]
module: S = load(glb); cast(S, x, y) -> sorted list of (z, mesh, material), every triangle crossing the vertical line at (x, y)

Frame: BO3 game units and axes (x, y, z up). The glb root node "cod_to_gltf" (scale 0.0254 + Z-up -> Y-up) is skipped,
every other node transform (matrix or TRS) is applied, so instanced props are placed. Coordinates in and out are BO3 world.
Limits: render geometry only (what the glb holds: world brushes, props, decals, skybox), NOT the BO3 collision/clip; decals
and the skybox show up as hits (filter by material); a vertical line exactly on a triangle edge can hit both neighbours;
no clip brushes / player clip are in the export. numpy only (no trimesh).
"""
import json, struct, sys
import numpy as np

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _mat(nd):
    if "matrix" in nd:
        return np.array(nd["matrix"], float).reshape(4, 4).T
    T = np.eye(4); t = nd.get("translation", [0, 0, 0]); r = nd.get("rotation", [0, 0, 0, 1]); s = nd.get("scale", [1, 1, 1])
    x, y, z, w = r
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    T[:3, :3] = R * np.array(s); T[:3, 3] = t
    return T


def load(path):
    raw = open(path, "rb").read()
    jl = struct.unpack("<I", raw[12:16])[0]; J = json.loads(raw[20:20 + jl]); b0 = 20 + jl + 8

    def acc(i):
        a = J["accessors"][i]; bv = J["bufferViews"][a["bufferView"]]
        off = b0 + bv.get("byteOffset", 0) + a.get("byteOffset", 0); n = NC[a["type"]]; dt = np.dtype(CT[a["componentType"]])
        st = bv.get("byteStride", 0) or dt.itemsize * n
        if st == dt.itemsize * n:
            return np.frombuffer(raw, dt, a["count"] * n, off).reshape(-1, n)
        return np.stack([np.frombuffer(raw, dt, n, off + k * st) for k in range(a["count"])])

    tris, tags, names = [], [], []
    cache = {}

    def walk(ni, M):
        nd = J["nodes"][ni]
        W = M if nd.get("name") == "cod_to_gltf" else M @ _mat(nd)
        if "mesh" in nd:
            for pi, pr in enumerate(J["meshes"][nd["mesh"]]["primitives"]):
                if "indices" not in pr:
                    continue
                key = (nd["mesh"], pi)
                if key not in cache:
                    cache[key] = (acc(pr["attributes"]["POSITION"]).astype(float), acc(pr["indices"]).reshape(-1, 3).astype(np.int64))
                v, t = cache[key]
                g = (np.c_[v, np.ones(len(v))] @ W.T)[:, :3]
                tris.append(g[t])
                mt = J["materials"][pr["material"]]["name"] if "material" in pr else "?"
                names.append((J["meshes"][nd["mesh"]].get("name", "?"), mt))
                tags.append(np.full(len(t), len(names) - 1, np.int32))
        for ch in nd.get("children", []):
            walk(ch, W)

    for r in J["scenes"][J.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    T = np.concatenate(tris); G = np.concatenate(tags)
    lo = T.min(1); hi = T.max(1)
    return {"T": T, "G": G, "N": names, "lo": lo, "hi": hi}


def cast(S, X, Y):
    m = (S["lo"][:, 0] <= X) & (S["hi"][:, 0] >= X) & (S["lo"][:, 1] <= Y) & (S["hi"][:, 1] >= Y)
    idx = np.nonzero(m)[0]
    if len(idx) == 0:
        return []
    p0, p1, p2 = S["T"][idx, 0], S["T"][idx, 1], S["T"][idx, 2]
    d = (p1[:, 1] - p2[:, 1]) * (p0[:, 0] - p2[:, 0]) + (p2[:, 0] - p1[:, 0]) * (p0[:, 1] - p2[:, 1])
    ok = np.abs(d) > 1e-12
    d = np.where(ok, d, 1.0)
    l1 = ((p1[:, 1] - p2[:, 1]) * (X - p2[:, 0]) + (p2[:, 0] - p1[:, 0]) * (Y - p2[:, 1])) / d
    l2 = ((p2[:, 1] - p0[:, 1]) * (X - p2[:, 0]) + (p0[:, 0] - p2[:, 0]) * (Y - p2[:, 1])) / d
    l3 = 1 - l1 - l2
    hit = ok & (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
    z = l1 * p0[:, 2] + l2 * p1[:, 2] + l3 * p2[:, 2]
    out = {(round(float(zz), 2),) + S["N"][S["G"][i]] for zz, i in zip(z[hit], idx[hit])}
    return sorted(out)


if __name__ == "__main__":
    S = load(sys.argv[1])
    if sys.argv[2] == "--points":
        pts = json.load(open(sys.argv[3]))
        print(json.dumps([[x, y, [list(h) for h in cast(S, x, y)]] for x, y in pts]))
    else:
        for h in cast(S, float(sys.argv[2]), float(sys.argv[3])):
            print(h)


SKIP_FLOOR = ("decal", "skybox", "infinite_blackness", "global_diffuse_black")


def floor(S, x, y, zmax, off=0.5):
    """Floor under (x, y) at or below zmax (BO3 frame), cast at the point and 4 points `off` away (seams).
    -> dict: world = highest world/* (brush) surface (the floor; min/max over the 5 casts), any = highest surface of any
    kind incl. props (p7_* / brushmodel_*), prop = True when `any` is above `world` (a prop or brushmodel top won)."""
    W, A = [], []
    for dx, dy in ((0, 0), (off, 0), (-off, 0), (0, off), (0, -off)):
        hs = [h for h in cast(S, x + dx, y + dy) if h[0] <= zmax and not any(s in (h[1] + h[2]).lower() for s in SKIP_FLOOR)]
        w = [h for h in hs if h[1].startswith("world/")]
        if w: W.append(max(w))
        if hs: A.append(max(hs))
    if not W and not A:
        return None
    r = {"world": None, "world_min": None, "world_max": None, "world_mat": None, "any": None, "any_mesh": None, "prop": False}
    if W:
        r.update(world=max(W)[0], world_min=min(h[0] for h in W), world_max=max(h[0] for h in W), world_mat=max(W)[2])
    if A:
        a = max(A); r.update(any=a[0], any_mesh=a[1])
        r["prop"] = r["world"] is None or a[0] > r["world"] + 0.25
    return r
