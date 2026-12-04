"""Tests for the Asset Import Hub (asset_hub_core / _oldcod / _bo7 / _browser + publish_safety hub rules).
Run: py -3.12 tools\\tests\\test_asset_hub.py"""
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave

import numpy as np

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import asset_hub_core as HUB  # noqa: E402
import asset_hub_oldcod as OC  # noqa: E402
import asset_hub_bo7 as B7  # noqa: E402
import asset_hub_browser as AHB  # noqa: E402
import publish_safety as PS  # noqa: E402


def png_bytes(size=(100, 60), colour=(200, 120, 40)):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, colour).save(b, "PNG")
    return b.getvalue()


def make_glb(path, joints=0):
    """a 2 x 1 x 0.5 m box (Y up) with UVs, normals, an embedded 100x60 PNG colour map"""
    P, N, U, I = [], [], [], []
    hx, hy, hz = 1.0, 0.25, 0.5
    faces = [((1, 0, 0), [(hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz)]),
             ((-1, 0, 0), [(-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz), (-hx, -hy, -hz)]),
             ((0, 1, 0), [(-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz)]),
             ((0, -1, 0), [(-hx, -hy, hz), (-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz)]),
             ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
             ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)])]
    for n, q in faces:
        b = len(P)
        P += q
        N += [n] * 4
        U += [(0, 0), (1, 0), (1, 1), (0, 1)]
        I += [b, b + 1, b + 2, b, b + 2, b + 3]
    pos = np.array(P, np.float32).tobytes()
    nrm = np.array(N, np.float32).tobytes()
    uv = np.array(U, np.float32).tobytes()
    idx = np.array(I, np.uint16).tobytes()
    img = png_bytes()
    blobs = [pos, nrm, uv, idx, img]
    views, off, binc = [], 0, b""
    for bl in blobs:
        while len(binc) % 4:
            binc += b"\0"
        views.append({"buffer": 0, "byteOffset": len(binc), "byteLength": len(bl)})
        binc += bl
    while len(binc) % 4:
        binc += b"\0"
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
          "nodes": [{"mesh": 0, "name": "crate"}], "buffers": [{"byteLength": len(binc)}], "bufferViews": views,
          "accessors": [
              {"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
               "min": [-hx, -hy, -hz], "max": [hx, hy, hz]},
              {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC3"},
              {"bufferView": 2, "componentType": 5126, "count": len(P), "type": "VEC2"},
              {"bufferView": 3, "componentType": 5123, "count": len(I), "type": "SCALAR"}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3,
                                      "material": 0}]}],
          "materials": [{"name": "Crate Wood", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
          "textures": [{"source": 0}], "images": [{"bufferView": 4, "mimeType": "image/png", "name": "crate_d"}]}
    if joints:
        js["skins"] = [{"joints": list(range(joints))}]
    j = json.dumps(js).encode()
    while len(j) % 4:
        j += b" "
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(j) + 8 + len(binc)))
        fh.write(struct.pack("<I4s", len(j), b"JSON") + j)
        fh.write(struct.pack("<I4s", len(binc), b"BIN\0") + binc)


class AssetHubTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_hub_test_")
        self.lib = os.path.join(self.tmp, "asset_library")
        self.hashes = os.path.join(self.tmp, "hub_hashes.json")
        self.inp = os.path.join(self.tmp, "in")
        os.makedirs(self.inp)
        self._old = (PS.HUB_HASHES, PS._HUB)
        PS.HUB_HASHES, PS._HUB = self.hashes, None

    def tearDown(self):
        PS.HUB_HASHES, PS._HUB = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _import(self, path, meta, **opt):
        cands = [c for c in HUB.scan([path]) if c["file"] == os.path.abspath(path)]
        self.assertTrue(cands, path)
        o = {"targets": ["bo3", "waw", "bo1", "bo7"], "lods": [1.0, 0.5]}
        o.update(opt)
        return HUB.import_asset(cands[0], meta, o, lib_root=self.lib, log=lambda *_a: None, hash_file=self.hashes)

    def test_glb_cc_by_full_pipeline(self):
        glb = os.path.join(self.inp, "crate.glb")
        make_glb(glb)
        r = self._import(glb, {"source": "sketchfab", "licence": "CC-BY", "author": "Jane Modeller",
                               "url": "https://sketchfab.com/3d-models/crate", "title": "Old Crate"})
        m, d = r["manifest"], r["dir"]
        self.assertEqual(m["licence"]["id"], "CC-BY")
        self.assertFalse(m["local_only"])
        # 2 m x 0.5 m x 1 m (Y up) -> inches, Z up: X 78.7, Y 39.4 (from glTF z), Z 19.7 (from glTF y)
        sx, sy, sz = m["cleanup"]["size_inches"]
        self.assertAlmostEqual(sx, 78.74, delta=0.1)
        self.assertAlmostEqual(sy, 39.37, delta=0.1)
        self.assertAlmostEqual(sz, 19.69, delta=0.1)
        self.assertEqual(m["cleanup"]["lod0_tris"], 12)
        self.assertTrue(os.path.isfile(os.path.join(d, "bw_models", "index.json")))
        self.assertEqual(m["checks"]["verdict"], "PASS", m["checks"])
        for t, ext in (("bo3", ".png"), ("waw", ".tga"), ("bo1", ".tga")):
            tg = m["targets"][t]
            self.assertEqual(tg["status"], "written")
            self.assertEqual(len(tg["lods"]), 2)
            tex = os.path.join(d, "targets", t, tg["textures"][0])
            self.assertTrue(tex.endswith(ext))
            from PIL import Image
            self.assertEqual(Image.open(tex).size, (128, 64))         # 100x60 -> nearest power of two
            import import_sources as IS
            meshes = IS.read_xmodel_export(os.path.join(d, "targets", t, tg["lods"][0]["file"]), log=lambda *_a: None)
            meshes = meshes[0] if isinstance(meshes, tuple) else meshes
            self.assertEqual(sum(len(x.f) for x in meshes), 12)
        self.assertEqual(m["targets"]["bo7"]["status"], "placeholder")
        self.assertIn("Kronos", m["targets"]["bo7"]["note"])
        cred = open(os.path.join(self.lib, "CREDITS.txt"), encoding="utf-8").read()
        self.assertIn("Jane Modeller", cred)
        self.assertIn("Creative Commons", cred)
        # publish_safety: the colour texture of a CC-BY asset is OK only with the credit line
        pub = os.path.join(self.tmp, "release")
        os.makedirs(pub)
        shutil.copy(os.path.join(d, "targets", "bo3", m["targets"]["bo3"]["textures"][0]), os.path.join(pub, "a.png"))
        PS._HUB = None
        rep = PS.scan([pub])
        self.assertEqual(rep["code"], 2, PS.format_report(rep))
        self.assertTrue(any("WITHOUT attribution" in f["why"] for f in rep["findings"]))
        shutil.copy(os.path.join(d, "CREDITS.txt"), os.path.join(pub, "CREDITS.txt"))
        rep = PS.scan([pub])
        row = [f for f in rep["files"] if f["path"].endswith("a.png")][0]
        self.assertEqual(row["sev"], "OK", row)

    def test_local_only_is_blocked_by_hash_and_manifest(self):
        tex = os.path.join(self.inp, "trooper_armor_cs.png")
        with open(tex, "wb") as fh:
            fh.write(png_bytes((96, 96), (220, 220, 220)))
        r = self._import(tex, {"source": "frosty", "licence": "game-asset-local-only"})
        self.assertTrue(r["manifest"]["local_only"])
        h = json.load(open(self.hashes, encoding="utf-8"))
        self.assertTrue(h["local_only"])
        pub = os.path.join(self.tmp, "release2")
        os.makedirs(pub)
        out = os.path.join(r["dir"], r["manifest"]["targets"]["bo7"]["file"])
        shutil.copy(out, os.path.join(pub, "bw_innocent_name.png"))      # renamed: still caught by its hash
        shutil.copy(tex, os.path.join(pub, "bw_source.png"))             # the input file too
        PS._HUB = None
        rep = PS.scan([pub])
        self.assertEqual(rep["code"], 2)
        self.assertEqual(sum(1 for f in rep["files"] if f["sev"] == "BLOCK"), 2, PS.format_report(rep))
        # the whole library entry (manifest-driven) blocks too, even with an empty hash list
        with open(self.hashes, "w") as fh:
            json.dump({}, fh)
        PS._HUB = None
        rep = PS.scan([r["dir"]])
        self.assertEqual(rep["code"], 2)
        self.assertTrue(any("LOCAL USE ONLY" in f["why"] for f in rep["findings"]))

    def test_cc_by_needs_author(self):
        glb = os.path.join(self.inp, "x.glb")
        make_glb(glb)
        with self.assertRaises(HUB.HubError):
            self._import(glb, {"source": "sketchfab", "licence": "CC-BY", "author": "", "url": "u"})

    def test_obj_quads_and_units(self):
        d = os.path.join(self.inp, "objs")
        os.makedirs(d)
        with open(os.path.join(d, "wall_c.png"), "wb") as fh:
            fh.write(png_bytes((64, 64)))
        open(os.path.join(d, "wall.mtl"), "w").write("newmtl wallmat\nmap_Kd wall_c.png\n")
        open(os.path.join(d, "wall.obj"), "w").write(
            "mtllib wall.mtl\nv 0 0 0\nv 300 0 0\nv 300 0 200\nv 0 0 200\nvt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\n"
            "usemtl wallmat\nf 1/1 2/2 3/3 4/4\n")
        src = HUB.load_source(os.path.join(d, "wall.obj"), os.path.join(self.tmp, "w"), [os.path.join(d, "wall_c.png")])
        self.assertEqual(src.tris(), 2)                       # the quad is fan-triangulated, not cut to 1 tri
        self.assertEqual(HUB.guess_units(src), "in")          # diag 360: prop-sized in inches
        n = HUB.normalise(src, "in", "z")
        self.assertAlmostEqual(n.diag(), (300 ** 2 + 200 ** 2) ** 0.5, delta=0.01)
        self.assertTrue(src.materials["wallmat"]["colour"].endswith("wall_c.png"))

    def test_budget_and_rig_report(self):
        glb = os.path.join(self.inp, "rigged.glb")
        make_glb(glb, joints=200)
        r = self._import(glb, {"source": "own", "licence": "own"}, targets=["bo3", "waw"])
        t = r["manifest"]["targets"]
        self.assertEqual(t["bo3"]["budget"], "ok")
        self.assertTrue(any("bones" in x for x in t["waw"]["budget"]))
        self.assertIn("RIGID", t["waw"]["rig"])

    def test_fit_budget(self):
        glb = os.path.join(self.inp, "a.glb")
        make_glb(glb)
        src = HUB.normalise(HUB.load_source(glb, os.path.join(self.tmp, "w2")))
        _s, info = HUB.fit_budget(src, 4, log=lambda *_a: None)
        self.assertIsNotNone(info)
        self.assertLessEqual(src.tris(), 12)

    def test_audio(self):
        wav = os.path.join(self.inp, "hit.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\0\0" * 2205)
        r = self._import(wav, {"source": "own", "licence": "own"})
        for t in ("bo3", "waw", "bo1"):
            self.assertTrue(r["manifest"]["targets"][t]["status"].startswith(("written", "copied")))

    def test_oldcod_index_and_browser_insert(self):
        root = os.path.join(self.tmp, "waw_game")
        os.makedirs(os.path.join(root, "raw", "xmodel"))
        open(os.path.join(root, "raw", "xmodel", "static_berlin_crate"), "wb").close()
        idx = os.path.join(self.tmp, "oc.json")
        d = OC.build_index(["waw"], idx, roots={"waw": root})
        self.assertEqual(d["games"]["waw"]["count"], 1)
        rows = OC.search("crate", "waw", "model", index=d)
        self.assertEqual(rows[0]["name"], "static_berlin_crate")
        self.assertEqual(OC.usable_in(rows[0], "bo1"), "local-only (cross-game)")
        proj = os.path.join(self.tmp, "proj.json")
        json.dump({"map": "x", "props": [{"id": "prop1"}]}, open(proj, "w"))
        item = {"name": "static_berlin_crate", "source": "oldcod_raw", "licence": "mod-tools-raw", "kind": "raw"}
        p = AHB.insert_prop(proj, item, "waw", (10, 20, 0))
        self.assertEqual(p["id"], "prop2")
        self.assertEqual(json.load(open(proj))["props"][1]["waw_model"], "static_berlin_crate")
        rows, msg = AHB.items_for_target("bo7")
        self.assertEqual(rows, [])
        self.assertIn("not loadable in BO7", msg)
        with self.assertRaises(ValueError):
            AHB.make_prop(item, "bo7", [])

    def test_bo7_browser(self):
        self.assertIn("warm brown", B7.colour_words([110, 70, 40]))
        self.assertIn("orange", B7.colour_words([230, 120, 20]))
        self.assertIn("grey", B7.colour_words([128, 128, 130]))
        self.assertIn("hazard stripes", B7.tags_for("sign_hazard_stripe_panel_01"))
        self.assertIn("wall", B7.tags_for("sign_hazard_stripe_panel_01"))
        idx = {"models": [
            {"name": "wall_corrugated_rust_01", "size": [4, 128, 120], "max_dim": 128, "rgb": [110, 70, 40],
             "colour": B7.colour_words([110, 70, 40]), "tags": ["wall", "metal"], "hosts": {"zm_sat_mantis": "zone"},
             "spawnable_on": ["zm_sat_mantis"], "known_spawnable": False},
            {"name": "rock_big", "size": [600, 600, 300], "max_dim": 600, "rgb": [90, 90, 90],
             "colour": ["grey"], "tags": ["rock"], "hosts": {}, "spawnable_on": [], "known_spawnable": False}]}
        r = B7.search("wall", "warm brown", 50, 400, "zm_sat_mantis", True, index=idx)
        self.assertEqual([x["name"] for x in r], ["wall_corrugated_rust_01"])
        self.assertEqual(B7.search("", "", None, None, "", True, index=idx)[0]["name"], "wall_corrugated_rust_01")
        prof = os.path.join(self.tmp, "t_profile.json")
        json.dump({"walls": {"models": ["a"]}}, open(prof, "w"))
        B7.use_in_lookalike(prof, "wall_corrugated_rust_01", "wall", index=idx)
        B7.use_in_lookalike(prof, "wall_corrugated_rust_01", "palette", index=idx)
        p = json.load(open(prof))
        self.assertEqual(p["walls"]["models"], ["a", "wall_corrugated_rust_01"])
        self.assertEqual(p["hub_palette"][0]["model"], "wall_corrugated_rust_01")


if __name__ == "__main__":
    unittest.main(verbosity=2)
