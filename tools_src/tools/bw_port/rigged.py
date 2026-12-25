"""A finished model as glTF that moves: the still file of handoff_standard.write_gltf_arrays gets the skeleton, the weights, the clips and the
pictures. Everything is read from the finished CAST, SEAnim and DDS files, so the glTF shows what was really written."""
import json
import os

import numpy as np
from PIL import Image

import bw_operator_materials as MAT
import bw_operator_rig as RIG
import handoff_standard as HS

from . import schema as S

SIDE = 1024                                                      # glTF programs read PNG, not DDS; for looking at it this is enough
FOLDER = os.path.join("geometry", "textures")                    # where write_gltf_arrays looks for them


class Doc:
    """a .gltf with its one .bin, to be added to"""
    def __init__(self, path):
        self.path = path
        with open(path, encoding="utf-8") as f:
            self.j = json.load(f)
        self.bin = os.path.join(os.path.dirname(path), self.j["buffers"][0]["uri"])
        with open(self.bin, "rb") as f:
            self.b = bytearray(f.read())
        self.times = {}

    def add(self, a, kind, limits=False):
        a = np.ascontiguousarray(a)
        self.b += b"\0" * (-len(self.b) % 4)
        self.j["bufferViews"].append({"buffer": 0, "byteOffset": len(self.b), "byteLength": a.nbytes})
        self.b += a.tobytes()
        r = {"bufferView": len(self.j["bufferViews"]) - 1, "componentType": {"float32": 5126, "uint16": 5123}[a.dtype.name], "count": len(a), "type": kind}
        if limits:
            r.update(min=[float(a.min())], max=[float(a.max())])
        self.j["accessors"].append(r)
        return len(self.j["accessors"]) - 1

    def time(self, frames, fps):
        if frames not in self.times:
            self.times[frames] = self.add(np.array(frames, "f4") / fps, "SCALAR", True)
        return self.times[frames]

    def save(self):
        self.j["buffers"][0]["byteLength"] = len(self.b)
        with open(self.bin, "wb") as f:
            f.write(self.b)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.j, f)


def pictures(rows, home):
    """the DDS files of the manifest's materials as PNG -> {material: {"colour", "normal", "orm": file name, "cut": has holes}}"""
    out, done = {}, {}
    folder = os.path.join(home, FOLDER)
    os.makedirs(folder, exist_ok=True)

    def load(slot, how):
        with Image.open(os.path.join(home, slot["path"])) as im:
            im = how(im)
        if max(im.size) > SIDE:
            im = im.resize([max(1, s * SIDE // max(im.size)) for s in im.size], Image.Resampling.LANCZOS)
        return im
    for t in rows:
        s = t["slots"]
        key = s["albedo"]["path"]                                # materials with the same pictures share their DDS files
        if key not in done:
            stem = os.path.splitext(os.path.basename(key))[0].removesuffix("_albedo")
            a = load(s["albedo"], lambda im: im.convert("RGBA"))
            low = a.getchannel("A").getextrema()[0]
            rough, ao = (load(s[k], lambda im: im.convert("L")) for k in ("roughness", "occlusion"))
            made = {"colour": a if low < 255 else a.convert("RGB"), "normal": load(s["normal"], MAT.full_normal), "orm": Image.merge("RGB", (ao, rough, Image.new("L", rough.size)))}
            done[key] = {"cut": low < 128}
            for k, im in made.items():
                done[key][k] = "%s_%s.png" % (stem, k)
                im.save(os.path.join(folder, done[key][k]))
        out[t["name"]] = done[key]
    return out


def write(cast, path, name, pics):
    """the finished CAST -> glTF with bones, weights and pictures. -> (bones, meshes, what write_gltf_arrays says)"""
    bones, meshes = RIG.read_model(cast)
    meshes = [m for m in meshes if len(m["f"])]
    st = HS.write_gltf_arrays([(m["m"], m["vp"].astype(float), m["vn"], m["u0"], m["f"], pics.get(m["m"], {})) for m in meshes], path, name)       # inches, as written
    d = Doc(path)
    first = len(d.j["nodes"])
    for i, b in enumerate(bones):
        d.j["nodes"].append({"name": b[0], "translation": [float(x) for x in b[3]], "rotation": [float(x) for x in b[4]]})
        d.j["nodes"][first + b[1] if b[1] >= 0 else 0].setdefault("children", []).append(first + i)
    inv = np.array([np.linalg.inv(b[5]).T for b in bones], "f4").reshape(-1, 16)        # columns first
    inv[:, [3, 7, 11, 15]] = 0, 0, 0, 1
    d.j["skins"] = [{"inverseBindMatrices": d.add(inv, "MAT4"), "joints": [first + i for i in range(len(bones))], **({"skeleton": first} if sum(b[1] < 0 for b in bones) == 1 else {})}]
    next(n for n in d.j["nodes"] if "mesh" in n)["skin"] = 0
    orm = {}
    for q, m in zip(d.j["meshes"][0]["primitives"], meshes):
        n = len(m["vp"])
        w = m["wv"].reshape(n, -1).astype(float)
        w /= w.sum(1)[:, None]
        q["attributes"].update(JOINTS_0=d.add(np.where(w > 0, m["wb"].reshape(n, -1), 0).astype("u2"), "VEC4"), WEIGHTS_0=d.add(w.astype("f4"), "VEC4"))
        p, mat = pics.get(m["m"]), d.j["materials"][q["material"]]
        if p:
            if p["orm"] not in orm:
                d.j["images"].append({"uri": "../../textures/" + p["orm"], "name": p["orm"]})
                d.j["textures"].append({"source": len(d.j["images"]) - 1, "sampler": 0})
                orm[p["orm"]] = {"index": len(d.j["textures"]) - 1}
            mat["pbrMetallicRoughness"].update(metallicRoughnessTexture=orm[p["orm"]], roughnessFactor=1.0)
            mat["occlusionTexture"] = orm[p["orm"]]
            if p["cut"]:
                mat.update(alphaMode="MASK", alphaCutoff=.5)
    d.save()
    return bones, meshes, st


def clips(home, man):
    """the written SEAnim files into the glTF they belong to. -> [(slot, bones of the clip this model does not have)]"""
    from seanim_reader import read_keys
    m = man["models"]["operator" if man["kind"] == "operator" else "viewmodel"]
    have = [(s, c["path"]) for s, c in S.all_clips(man).items() if c["path"]]
    if not have:
        return []
    d, out = Doc(os.path.join(home, m["gltf"])), []
    at = {d.j["nodes"][i]["name"]: i for i in d.j["skins"][0]["joints"]}
    for slot, p in have:
        r = read_keys(os.path.join(home, p))
        a = {"name": slot, "channels": [], "samplers": [], "extras": {"notetracks": [[int(f), n] for f, n in r["notes"]]}}
        for b, t in r["tracks"].items():
            for k, path, kind in (("loc", "translation", "VEC3"), ("rot", "rotation", "VEC4")):
                if b not in at or not t.get(k):
                    continue
                v = np.array([x for _f, x in t[k]], float)
                if k == "rot":
                    v /= np.linalg.norm(v, axis=1)[:, None]
                    v *= np.cumprod(np.r_[1, np.where((v[1:] * v[:-1]).sum(1) < 0, -1, 1)])[:, None]          # the short way round
                a["samplers"].append({"input": d.time(tuple(f for f, _x in t[k]), r["fps"]), "output": d.add(v.astype("f4"), kind), "interpolation": "LINEAR"})
                a["channels"].append({"sampler": len(a["samplers"]) - 1, "target": {"node": at[b], "path": path}})
        if a["channels"]:
            d.j.setdefault("animations", []).append(a)
        out.append((slot, sorted(set(r["tracks"]) - set(at))))
    d.save()
    return out
