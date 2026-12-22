"""Tests for mp_to_zm.py and the Ghosts parts of import_sources / bw_operator_materials / bw_operator_rig. Everything is made up
here: no game file is used, no game is started. Run: py -3.12 -B tools/test_mp_to_zm.py   (about two minutes)"""
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("BW_TEST_TOOLS") or HERE)
if os.environ.get("BW_TEST_TOOLS"):
    sys.path.insert(1, os.environ["BW_TOOLS"])
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import import_sources as IS  # noqa: E402  (first: some shared modules put the installed tools in front)
import mp_to_zm as Z  # noqa: E402
import bw_operator_materials as MAT  # noqa: E402
import semodel_reader  # noqa: E402,F401
import bw_operator_rig as RIG  # noqa: E402
import map_import as MI  # noqa: E402

TMP = os.environ.get("BW_TEST_TMP") or None
QUIET = lambda *a, **k: None  # noqa: E731


W, L = 3840, 2560


def quads(name, qs):
    return name, qs


def slab(x0, y0, x1, y1, z):
    return [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]


def box(x0, y0, z0, x1, y1, z1):
    a = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    q = [slab(x0, y0, x1, y1, z1), slab(x0, y0, x1, y1, z0)[::-1]]
    for i in range(4):
        p, r = a[i], a[(i + 1) % 4]
        q.append([(*p, z0), (*r, z0), (*r, z1), (*p, z1)])
    return q


def wall_x(y, x0, x1, holes=(), h=256, t=16):
    """a wall along x with door holes [(from, to)]"""
    q, x = [], x0
    for a, b in list(holes) + [(x1, x1)]:
        if a > x:
            q += box(x, y, 0, a, y + t, h)
        x = b
    return q


def wall_y(x, y0, y1, holes=(), h=256, t=16):
    q, y = [], y0
    for a, b in list(holes) + [(y1, y1)]:
        if a > y:
            q += box(x, y, 0, x + t, a, h)
        y = b
    return q


def level():
    g = {"ground": [slab(0, 0, W, L, 0)], "outer": wall_x(0, 0, W) + wall_x(L - 16, 0, W) + wall_y(0, 0, L) + wall_y(W - 16, 0, L)}
    # three lanes along x, two cross walls: the usual MP layout
    g["lane_a"] = wall_x(848, 0, W, [(500, 660), (1800, 1960), (3100, 3260)])
    g["lane_b"] = wall_x(1712, 0, W, [(500, 660), (1800, 2100), (3100, 3260)])
    g["cross_a"] = wall_y(1280, 0, L, [(360, 520), (1200, 1360), (2000, 2160)])
    g["cross_b"] = wall_y(2560, 0, L, [(360, 520), (1100, 1500), (2000, 2160)])
    g["crates"] = box(1600, 1200, 0, 1728, 1264, 40) + box(2200, 300, 0, 2328, 428, 48) + box(700, 2100, 0, 764, 2300, 40)
    g["roof"] = [slab(1296, 864, 2560, 1712, 260)[::-1], slab(1296, 864, 2560, 1712, 272)]
    return g


def write(folder, name, unit=1.0, up="z", husky=False):
    os.makedirs(folder, exist_ok=True)
    out, n = (["# Export Path : x", "# Export Time : x", "# Vertex Count: 0", "# Normal Count: 0", "# UV Count    : 0", "# Face Count  : 0"] if husky else ["# up axis: z"]) if up == "z" else ["# export"], 0
    for k, qs in level().items():
        out.append("g " + k)
        out.append("usemtl mtl_" + k)
        for q in qs:
            for x, y, z in q:
                out.append("v %g %g %g" % (tuple(c * unit for c in ((x, y, z) if up == "z" else (x, z, -y)))))
            if husky:                                    # like the real one: corner / uv / normal, triangles, wound the other way
                k = np.cross(np.subtract(q[1], q[0]), np.subtract(q[2], q[0])).astype(float)
                k /= np.linalg.norm(k)
                for u in ((0, 1), (1, 1), (1, 0), (0, 0)):
                    out.append("vn %g %g %g" % tuple(k))
                    out.append("vt %g %g" % u)
                for t in ((1, 3, 2), (1, 4, 3)):
                    out.append("f " + " ".join("%d/%d/%d" % ((n + i,) * 3) for i in t))
            else:
                out.append("f %d %d %d %d" % (n + 1, n + 2, n + 3, n + 4))
            n += 4
    with open(os.path.join(folder, name + ".obj"), "w") as f:
        f.write("\n".join(out) + "\n")


def entities(name, alien=False, numbered=True):
    n = {"classname": "97", "origin": "430", "model": "392", "targetname": "642", "target": "640", "angles": "47", "script_noteworthy": "506"}
    e = [{"classname": "worldspawn", "origin": "0 0 0", "sky": name + "_sky"}, {"classname": "mp_global_intermission", "origin": "1900 1200 200"},
         {"classname": "script_brushmodel", "origin": "100 100 40", "model": "*1"}, {"classname": "trigger_hurt", "origin": "0 0 -500", "model": "*2"},
         {"classname": "script_struct", "targetname": "audio_wind", "script_sound": name + "_wind", "origin": "900 900 90"}]
    if alien:
        e += [{"classname": "script_struct", "targetname": "start_point_%d" % i, "origin": "%d 400 4" % (200 + 80 * i), "angles": "0 0 0"} for i in range(4)]
        e += [{"classname": "script_struct", "targetname": "alien_spawn_struct", "origin": "%d %d 4" % (x, y)} for x in (400, 1900, 3200) for y in (400, 1300, 2200)]
        e += [{"classname": "script_brushmodel", "targetname": "town_hive_1", "model": "*3", "origin": "1900 400 40"}, {"classname": "script_model", "targetname": "drill", "origin": "300 300 0"},
              {"classname": "node_pathnode", "origin": "1900 1300 4"}, {"classname": "script_struct_heli", "origin": "0 0 900"}]
    else:
        e += [{"classname": "mp_tdm_spawn_%s_start" % t, "origin": "%d %d 4" % (x, 300 + 80 * i), "angles": "0 %d 0" % a} for t, x, a in (("allies", 200, 0), ("axis", 3600, 180)) for i in range(4)]
        e += [{"classname": "mp_tdm_spawn", "origin": "%d %d 4" % (x, y)} for x in (400, 1900, 3200) for y in (400, 1300, 2200)]
        e += [{"classname": "mp_dom_spawn", "origin": "1900 500 4"}, {"classname": "trigger_use_touch", "targetname": "bombzone", "origin": "3000 400 20"},
              {"classname": "trigger_radius", "targetname": "flag_primary", "origin": "1900 1300 0"}, {"classname": "script_model", "targetname": "care_package", "origin": "10 10 0"}]
    s = ""
    for q in e:
        s += "{\n" + "".join(("%s \"%s\"\n" % (n[k], v)) if numbered and k in n else "\"%s\" \"%s\"\n" % (k, v) for k, v in q.items()) + "}\n"
    return s


def semodel(path, bones, meshes):
    """bones [(name, parent, world place)], meshes [(material, corners, normals, uv, triangles, bone)]: SEModel 1, cm"""
    b = io.BytesIO()
    w = lambda f, *a: b.write(struct.pack("<" + f, *a))  # noqa: E731
    b.write(b"SEModel")
    w("HHBBBIII", 1, 20, 7, 2, 1 | 2 | 8, len(bones), len(meshes), len(meshes))
    b.write(b"\0" * 3)
    for n, _p, _x in bones:
        b.write(n.encode() + b"\0")
    for _n, p, x in bones:
        o = bones[p][2] if p >= 0 else (0, 0, 0)
        w("Bi3f4f", 0, p, *(x[i] - o[i] for i in range(3)), 0, 0, 0, 1)
    for i, (_m, v, n, uv, f, bone) in enumerate(meshes):
        w("BBBII", 0, 1, 1, len(v), len(f))
        for q in v:
            w("3f", *q)
        for q in uv:
            w("2f", *q)
        for q in n:
            w("3f", *q)
        for _q in v:
            w("Bf", bone, 1.0)
        for q in f:
            w("3B", *q)
        w("i", i)
    for m, *_r in meshes:
        b.write(m.encode() + b"\0\1" + (m + "_col").encode() + b"\0" + (m + "_nml").encode() + b"\0" + (m + "_spc").encode() + b"\0")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(b.getvalue())


def cube(s=10.0, at=(0, 0, 0)):
    v, n, f = [], [], []
    for a in range(3):
        for d in (1, -1):
            k = len(v)
            for u, w in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]
                p[a], p[(a + 1) % 3], p[(a + 2) % 3] = d, u, w
                v.append([p[i] * s + at[i] for i in range(3)])
                n.append([d if i == a else 0 for i in range(3)])
            f += [(k, k + 1, k + 2), (k, k + 2, k + 3)] if d > 0 else [(k, k + 2, k + 1), (k, k + 3, k + 2)]
    return v, n, [(0, 0), (1, 0), (1, 1), (0, 1)] * 6, f


def seanim(path, names):
    b = b"SEAnim" + struct.pack("<HHBBBB2xfIIBBBBI", 1, 28, 0, 0, 0, 0, 30.0, 1, len(names), 0, 0, 0, 0, 0)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(b + b"".join(n.encode() + b"\0" for n in names) + b"\0" * len(names))


def pictures(folder, m, nml="png"):
    folder.mkdir(parents=True, exist_ok=True)
    y, x = np.mgrid[0:32, 0:32]
    Image.fromarray(np.dstack([x * 8, y * 8, (x + y) * 4]).astype(np.uint8)).save(folder / (m + "_col.png"))
    a = np.dstack([128 + 40 * np.sin(x), 128 + 40 * np.cos(y), np.full((32, 32), 255)]).astype(np.uint8)
    if nml == "png":
        Image.fromarray(a).save(folder / (m + "_nml.png"))
    else:
        (folder / (m + "_nml.dds")).write_bytes(MAT.dds_bytes(Image.fromarray(a), "BC5"))
    Image.fromarray(np.dstack([x * 0 + 60, x * 0 + 60, x * 0 + 60, x * 8]).astype(np.uint8), "RGBA").save(folder / (m + "_spc.png"))


HUMAN = [("j_mainroot", -1, (0, 0, 100)), ("j_spinelower", 0, (0, 0, 110)), ("j_spineupper", 1, (0, 0, 122)), ("j_spine4", 2, (0, 0, 135)), ("j_neck", 3, (0, 0, 150)), ("j_head", 4, (0, 0, 160)),
         ("j_clavicle_ri", 3, (0, -5, 145)), ("j_shoulder_ri", 6, (0, -20, 145)), ("j_elbow_ri", 7, (0, -48, 145)), ("j_wrist_ri", 8, (0, -75, 145)), ("tag_weapon_right", 9, (5, -80, 145))]


def ghosts(root, alien=True):
    """an export folder as Husky and Greyhound lay it out"""
    root = Path(root)
    name = "mp_alien_testtown" if alien else "mp_testlanes"
    d = root / "exported_maps" / "ghosts" / "mp" / name
    write(str(d), name, 2.54, "z", husky=True)
    mats = ["mtl_" + k for k in level()]
    (d / (name + ".mtl")).write_text("".join("newmtl %s\nmap_Kd _images\\\\%s_col.png\n\n" % (m, m) for m in mats[:-1]) + "newmtl %s\nmap_Kd _images\\\\$white.png\n" % mats[-1])
    (d / (name + ".map")).write_text('// entity 0\n{\n"classname" "worldspawn"\n}\n{\n"classname" "misc_model"\n"model" "crate_test"\n"origin" "900 1400 0"\n"angles" "0 90 0"\n"modelscale" "2"\n}\n'
                                     '{\n"classname" "misc_model"\n"model" "not_exported"\n"origin" "0 0 0"\n}\n')
    (root / "entities").mkdir(exist_ok=True)
    (root / "entities" / (name + "_map_ents.txt")).write_text(entities(name, alien))
    x = root / "exported_files" / "ghosts"
    for m in mats[:-1]:
        pictures(x / "ximages", m)
    q = x / "xmodels"
    semodel(q / "crate_test" / "crate_test_LOD0.semodel", [("tag_origin", -1, (0, 0, 0))], [("m_crate", *cube(25.4), 0)])
    semodel(q / "crate_test" / "crate_test_LOD1.semodel", [("tag_origin", -1, (0, 0, 0))], [("m_wrong", *cube(1), 0)])
    semodel(q / "mp_body_soldier_a" / "mp_body_soldier_a_LOD0.semodel", HUMAN, [("m_body", *cube(12, (0, 0, 120)), 2), ("m_hand", *cube(3, (5, -80, 145)), 10)])
    semodel(q / "head_soldier_a" / "head_soldier_a_LOD0.semodel", [("j_neck", -1, (0, 0, 0)), ("j_head", 0, (0, 0, 10))], [("m_face", *cube(8, (0, 0, 12)), 1)])
    semodel(q / "weapon_test_rifle" / "weapon_test_rifle_LOD0.semodel", [("j_gun", -1, (0, 0, 0)), ("tag_flash", 0, (40, 0, 0))], [("m_gun", *cube(6), 0)])
    semodel(q / "alien_minion" / "alien_minion_LOD0.semodel", [("j_mainroot", -1, (0, 0, 40)), ("j_leg", 0, (10, 0, 20))], [("m_alien", *cube(20, (0, 0, 40)), 1)])
    semodel(q / "alien_hive_a" / "alien_hive_a_LOD0.semodel", [("tag_origin", -1, (0, 0, 0))], [("m_hive", *cube(30), 0)])
    semodel(q / "mp_drill" / "mp_drill_LOD0.semodel", [("tag_origin", -1, (0, 0, 0))], [("m_drill", *cube(30), 0)])
    for i, m in enumerate(("m_crate", "m_body", "m_hand", "m_face", "m_gun", "m_alien", "m_drill")):          # m_hive has none on purpose
        pictures(q / "_images", m, "dds" if i % 2 else "png")
    for d2, m in (("crate_test", "m_crate"), ("mp_body_soldier_a", "m_body"), ("mp_body_soldier_a", "m_hand"), ("head_soldier_a", "m_face"), ("weapon_test_rifle", "m_gun"), ("alien_minion", "m_alien"),
                  ("alien_hive_a", "m_hive"), ("mp_drill", "m_drill")):
        (q / d2 / (m + "_images.txt")).write_text("semantic,image_name\ncolorMap,%s_col\nnormalMap,%s_nml\nspecularMap,%s_spc\n" % (m, m, m))
    seanim(x / "xanims" / "alien_minion_idle.seanim", ["j_mainroot", "j_leg"])
    return name


def skeleton(folder):
    """a small stand-in for the 82 bone reference of the operators, with the idle and voice files the checks ask for"""
    rig, m = Path(folder) / "rig", Path(folder) / "materials"
    rig.mkdir(parents=True)
    m.mkdir()
    s = [dict(name=n, parent=p, wp=list(map(float, x)), lp=[float(x[i] - (HUMAN[p][2][i] if p >= 0 else 0)) for i in range(3)], lr=[0.0, 0.0, 0.0, 1.0]) for n, p, x in HUMAN]
    RIG.write(rig / "skeleton.json", s)
    RIG.write(rig / "bindings.json", dict(idle="sdr_mp_stand_idle01", skeleton_sha256=RIG.sha(rig / "skeleton.json")))
    RIG.write(m / "voices.json", dict(assignments=[dict(voice="testbank", original=True, role="clone", faction="LIGHT")]))
    return rig / "skeleton.json"


class Names(unittest.TestCase):
    def test_names(self):
        self.assertEqual(Z.zm_name("mp_alien_town"), "zm_town")
        self.assertEqual(Z.zm_name("mp_combine"), "zm_combine")
        e, n = Z.rename_refs([{"classname": "worldspawn", "sky": "mp_x_sky", "other": "mp_xy"}], "mp_x", "zm_x")
        self.assertEqual((e[0]["sky"], e[0]["other"]), ("zm_x_sky", "mp_xy"))

    def test_kinds(self):
        for n, k in (("alien_minion", "cryptid"), ("alien_hive_a", "hive"), ("mp_drill", "drill"), ("mp_body_soldier_a", "operator"), ("weapon_ak12", "weapon"), ("viewmodel_honeybadger", "weapon"), ("crate_test", "prop")):
            self.assertEqual(IS.ghosts_kind(n), k, n)


class Entities(unittest.TestCase):
    def test_numbers(self):
        for alien in (False, True):
            a = IS.resolve_numbered_keys(IS.parse_entities(entities("mp_t", alien)))
            b = IS.parse_entities(entities("mp_t", alien, numbered=False))
            self.assertEqual([{k: v for k, v in e.items() if k != "_iw6"} for e in a], b)

    def test_strip(self):
        for alien, name in ((False, "mp_testlanes"), (True, "mp_alien_testtown")):
            e = IS.resolve_numbered_keys(IS.parse_entities(entities(name, alien)))
            keep, gone = Z.strip(e, Z.profile_of(name, e))
            text = json.dumps(keep)
            for bad in ("mp_tdm_spawn", "mp_dom_spawn", "bombzone", "flag_primary", "care_package", "alien_spawn_struct", "start_point_", "node_pathnode"):
                self.assertNotIn(bad, text)
            self.assertIn("audio_wind", text)
            self.assertIn("trigger_hurt", text)
            self.assertEqual(len(keep) + sum(gone.values()), len(e))
        self.assertIn("town_hive_1", text)                      # Cryptid, drill and hive shapes stay in both ways (owner)


class Walk(unittest.TestCase):
    def test_same_floor_as_map_import(self):
        """the fast sampler sees what the shared importer sees"""
        ms = []
        for k, qs in level().items():
            m = IS.Mesh(k, [], [])
            for q in qs:
                n = len(m.v)
                m.v += [tuple(map(float, p)) for p in q]
                m.f += [(n, n + 1, n + 2), (n, n + 2, n + 3)]
            ms.append(m)
        occ, up, _down = Z.samples(ms)
        fl, oc = MI.rasterize([{"tris": [[m.v[i] for i in f] for f in m.f]} for m in ms])
        ks = list(fl)
        theirs = MI.walk_levels(fl, oc, None, (min(k[0] for k in ks), min(k[1] for k in ks), max(k[0] for k in ks), max(k[1] for k in ks)))
        self.assertGreater(len(theirs), 5000)
        self.assertEqual({k: [int(v) for v in q] for k, q in Z.levels(up, occ).items()}, {k: [int(v) for v in q] for k, q in theirs.items()})


class Pictures(unittest.TestCase):
    def test_bc7(self):
        y, x = np.mgrid[0:64, 0:64]
        im = Image.fromarray(np.dstack([x * 4, y * 4, (x + y) * 2, 255 - x * 3]).astype(np.uint8), "RGBA")
        with tempfile.TemporaryDirectory(dir=TMP) as d:
            p = Path(d) / "a.dds"
            p.write_bytes(MAT.dds_bytes(im, "BC7"))
            self.assertEqual(MAT.validate_dds(p, "BC7", (64, 64))["mip_levels"], 7)
            with Image.open(p) as q:
                self.assertLess(np.abs(np.asarray(q.convert("RGBA"), int) - np.asarray(im, int)).mean(), 2)

    def test_normals(self):
        y, x = np.mgrid[0:32, 0:32]
        a = np.dstack([128 + 40 * np.sin(x), 128 + 40 * np.cos(y)]).astype(np.uint8)
        full = MAT.full_normal(Image.fromarray(np.dstack([a, np.zeros((32, 32), np.uint8)])))
        swz = MAT.full_normal(Image.fromarray(np.dstack([np.full((32, 32), 255, np.uint8), a[..., 1], np.zeros((32, 32), np.uint8), a[..., 0]]), "RGBA"))
        for q in (full, swz):
            v = np.asarray(q, float) / 127.5 - 1
            self.assertLess(np.abs(np.linalg.norm(v, axis=-1) - 1).max(), .02)
            self.assertLess(np.abs(np.asarray(q, int)[..., :2] - a).max(), 2)

    def test_flags(self):
        with tempfile.TemporaryDirectory(dir=TMP) as d:
            self.assertIsNone(MAT.iw6_material("m", {"colormap": ("x", None, "missing")}, d)[0])
            self.assertIsNone(MAT.iw6_material("m", {"colormap": ("$white", None, "placeholder")}, d)[0])
            pictures(Path(d) / "p", "m")
            row, rec = MAT.iw6_material("m", {"colormap": ("m_col", Path(d) / "p/m_col.png", "ok"), "specularmap": ("m_spc", Path(d) / "p/m_spc.png", "ok")}, Path(d) / "o", "BC7")
            self.assertEqual({k: v["format"] for k, v in rec["slots"].items()}, {"albedo": "BC7", "normal": "BC5", "roughness": "BC1", "occlusion": "BC1"})
            self.assertEqual((rec["slots"]["normal"]["source"], rec["slots"]["roughness"]["source"]), ("derived", "authored"))
            self.assertTrue(any(f.startswith("normal: estimated") for f in rec["flags"]))
            with Image.open(row["roughness"]["path"]) as q:                   # gloss 0 on the left = rough
                r = np.asarray(q.convert("L"), int)
            self.assertGreater(r[:, 1].mean(), 200)
            self.assertLess(r[:, -2].mean(), 40)


class Ghosts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=TMP)
        d = cls.d = Path(cls.tmp.name)
        cls.names = [ghosts(d / "exp", True), ghosts(d / "exp", False)]
        cls.out = d / "out"
        cls.old = RIG.RESEARCH
        RIG.RESEARCH = skeleton(d / "ref").parent.parent
        cls.rep = IS.ghosts_convert(str(d / "exp"), str(cls.out), log=QUIET)
        cls.zm = IS.ghosts_convert(str(d / "exp"), str(d / "out2"), only=[cls.names[0]], extinction="zombies", assets=False, log=QUIET)

    @classmethod
    def tearDownClass(cls):
        RIG.RESEARCH = cls.old
        cls.tmp.cleanup()

    def test_folder(self):
        self.assertEqual(set(IS.ghosts_maps(str(self.d / "exp"))), set(self.names))
        self.assertEqual(IS.ghosts_maps(str(self.d / "nothing")), {})
        self.assertTrue(all(m["ready"] for m in self.rep["maps"].values()))
        self.assertEqual(self.rep["models"], {"cryptid": 1, "drill": 1, "hive": 1, "operator": 2, "prop": 1, "weapon": 1})

    def test_maps_pass(self):
        for m in self.names:
            q = self.rep["zombies"][m]
            self.assertEqual(q["result"], "PASS", q)
            e = json.loads((Path(q["handoff"]) / "entities.json").read_text(encoding="utf-8"))
            text = json.dumps(e)
            for want in ("specialty_armorvest", "start_chest", "zombie_door", "enter_zone_1", "riser"):
                self.assertIn(want, text, m)

    def test_source(self):
        base = Path(self.rep["zombies"][self.names[0]]["source"]).with_suffix("")
        i = json.loads(Path(str(base) + ".mp_source.json").read_text(encoding="utf-8"))
        self.assertEqual((i["counts"]["props"], i["missing_models"]["not_exported"], i["spawns_on_mesh"]), (1, 1, 1.0))
        self.assertEqual(i["picture_states"]["mtl_roof"]["colormap"], "placeholder")
        self.assertIn("mtl_roof", i["no_picture"])
        v = np.concatenate([np.array(m.v) for m in Z.glb_meshes(str(base) + ".glb") if m.name.startswith("world")])
        self.assertLess(np.abs(v[:, :2].max(0) - (W, L)).max(), .1)                    # Husky's cm are inches again
        c = np.array(next(m for m in Z.glb_meshes(str(base) + ".glb") if m.name.startswith("smodel_0")).v)
        self.assertLess(np.abs(np.r_[c.min(0), c.max(0)] - (880, 1380, -20, 920, 1420, 20)).max(), .1)      # 10 inches x scale 2, LOD0

    def test_extinction_ways(self):
        a, b = (json.loads(Path(r["zombies"][self.names[0]]["report"]).with_suffix(".json").read_text(encoding="utf-8")) for r in (self.rep, self.zm))
        self.assertEqual((a["result"], b["result"]), ("PASS", "PASS"))
        self.assertGreater(a["kept_anchors"].get("cryptid_spawn", 0), 5)
        self.assertGreaterEqual(a["kept_anchors"].get("hive", 0), 1)
        self.assertEqual(b["kept_anchors"], {})
        ea, eb = (Path(r["zombies"][self.names[0]]["handoff"], "entities.json").read_text(encoding="utf-8") for r in (self.rep, self.zm))
        self.assertIn("extinction_cryptid_spawn", ea)
        self.assertNotIn("extinction_", eb)
        for r in (self.rep, self.zm):                                          # the old mode never starts by itself
            live = next(Path(r["zombies"][self.names[0]]["report"]).parent.glob("zm_*.map_ents")).read_text(encoding="utf-8")
            self.assertNotIn("alien_spawn_struct", live)

    def test_rigs(self):
        r = {q["model"]: q for q in self.rep["rigs"]["results"]}
        self.assertEqual({k: v["issues"] for k, v in r.items() if k != "alien_hive_a"}, dict.fromkeys(set(r) - {"alien_hive_a"}, []))
        o = r["mp_body_soldier_a"]
        self.assertEqual((o["issues"], o["weapon_tag"], o["idle"], o["voice"], o["meshes"]), ([], True, "sdr_mp_stand_idle01", "testbank", 3))
        self.assertEqual((r["weapon_test_rifle"]["issues"], r["weapon_test_rifle"]["weapon_tag"]), ([], True))
        a = r["alien_minion"]
        self.assertEqual((a["issues"], a["weapon_tag"], a["voice"], a["own_idle"]), ([], "not applicable", "not applicable", "alien_minion_idle"))
        self.assertTrue(r["alien_hive_a"]["issues"])                            # its colour picture is missing: must not be clean
        self.assertEqual((self.rep["rigs"]["checked"], self.rep["rigs"]["clean"]), (5, 4))
        self.assertEqual({p.name.rsplit("_", 1)[1] for p in (self.out / "assets/textures").glob("*.dds")}, {"albedo.dds", "normal.dds", "roughness.dds", "occlusion.dds"})

    def test_graywolf_layout(self):
        """the layout of the first real export (12-22): maps/<map>.glb + .map_ents + .materials.json with paths, models/<m>/<m>_LOD0.materials.json"""
        with tempfile.TemporaryDirectory(dir=TMP) as d:
            m, src = self.names[0], Path(self.rep["zombies"][self.names[0]]["source"])
            g = Path(d) / "graywolf" / "ghosts"
            (g / "maps").mkdir(parents=True)
            (g / "images").mkdir()
            Image.new("RGB", (8, 8), (90, 60, 30)).save(g / "images" / "wall_col.png")
            doc, buf = Z.read_glb(str(src))
            kids = doc["scenes"][0]["nodes"]                                        # GrayWolf hangs all under one node in metres, Y up
            doc["nodes"].append({"name": "cod_to_gltf", "children": list(kids), "matrix": [.0254, 0, 0, 0, 0, 0, -.0254, 0, 0, .0254, 0, 0, 0, 0, 0, 1]})
            doc["scenes"][0]["nodes"] = [len(doc["nodes"]) - 1]
            Z.save_glb(str(g / "maps" / (m + ".glb")), doc, buf)
            old = next(q["name"] for q in doc["materials"] if "ground" in q["name"])     # a road with light_ in its name must stay floor
            for q in doc["materials"] + doc["nodes"] + doc["meshes"]:
                q["name"] = (q.get("name") or "").replace(old, "road_light_01")
            Z.save_glb(str(g / "maps" / (m + ".glb")), doc, buf)
            cube_at = [[s * n for n in v] + [s * c + 40, 0, 0x10000, 0] for c, v in ((1900, (1, 0, 0)), (1300, (0, 1, 0)), (4000, (0, 0, 1))) for s in (1, -1)]
            (g / "maps" / (m + "_collision.json")).write_text(json.dumps({"format": "graywolf-collision", "materials": [["road_light_01", 1]],
                                                                         "brushes": [{"contents": 0x10000, "sides": cube_at}, {"contents": 1, "sides": cube_at}]}))
            rows = [{"name": q["name"], "alpha": "auto", "albedo": {"path": "../images/wall_col.png"}} for q in doc["materials"][::-1]]
            (g / "maps" / (m + ".materials.json")).write_text(json.dumps({"adapter": "ghosts", "materials": rows[1:] + [dict(rows[0], albedo={"path": "../images/not_there.png"})]}))
            text = entities(m, True) + '{NL97 "script_model"NL392 "crate_test"NL430 "900 1000 40"NL}NL'.replace("NL", chr(10))
            (g / "maps" / (m + ".map_ents")).write_text(text)
            x = g / "models" / "crate_test"
            semodel(x / "crate_test_LOD0.semodel", [("tag_origin", -1, (0, 0, 0))], [("m_crate", *cube(25.4), 0)])
            (x / "crate_test_LOD0.materials.json").write_text(json.dumps({"materials": [{"name": "m_crate", "albedo": {"path": "images/wall_col.png"}}]}))
            self.assertEqual(list(IS.ghosts_maps(d)), [m])
            before = {p: p.read_bytes() for p in g.rglob("*") if p.is_file()}
            out = Path(IS.ghosts_import(m, IS.ghosts_maps(d)[m], str(Path(d) / "o" / "maps"), log=QUIET))
            self.assertEqual(before, {p: p.read_bytes() for p in g.rglob("*") if p.is_file()})      # the export is only read
            i = json.loads(out.with_suffix("").with_suffix(".mp_source.json").read_text(encoding="utf-8"))
            self.assertEqual((i["exporter"], i["spawns_on_mesh"], i["counts"]["props"], i["no_picture"]), ("GrayWolf", 1.0, 2, [rows[0]["name"]]))
            new = np.array(Z.glb_meshes(str(out))[-1].v)
            self.assertLess(np.abs(np.r_[new.min(0), new.max(0)] - (890, 990, 30, 910, 1010, 50)).max(), .1)      # cm -> inches, at its own place
            self.assertEqual((i["player_clips"], i["solid_by_colour_name"]), (1, {"road_light_01": "road_lite_01"}))
            clip = np.array(next(q for q in Z.glb_meshes(str(out)) if "bw_clip_player" in q.name).v)
            self.assertLess(np.abs(np.r_[clip.min(0), clip.max(0)] - (1860, 1260, 3960, 1940, 1340, 4040)).max(), .1)
            j = json.loads(out.with_suffix("").with_suffix(".materials.json").read_text(encoding="utf-8"))["materials"]
            self.assertEqual({q["name"] for q in j}, {q["name"].replace("light_", "lite_") for q in doc["materials"]} | {"m_crate", "bw_clip_player"})
            self.assertEqual([(q["alpha"], q["bw_collision"]) for q in j if q["name"] == "bw_clip_player"], [("blend", True)])
            self.assertTrue(all(os.path.isfile(q["albedo"]["path"]) or os.path.isfile(out.parent / q["albedo"]["path"]) for q in j if q["name"] not in (rows[0]["name"], "bw_clip_player")))
            r = Z.scaffold_folder(str(out.parent), out.stem, str(Path(d) / "z"), log=QUIET)[2]["report"]
            self.assertEqual(r["result"], "PASS", r["rows"])

    def test_brush_faces(self):
        """planes of a brush -> a closed body, fronts outward"""
        side = [[1, 0, 0, 10], [-1, 0, 0, 10], [0, 1, 0, 20], [0, -1, 0, 20], [0, 0, 1, 30], [0, 0, -1, 0], [.7071068, 0, .7071068, 25]]
        for sides in (side, side + [side[0]]):                       # a doubled plane changes nothing
            v, f = IS.brush_faces(sides)
            t = v[f]
            self.assertLess(abs(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6 - (20 * 40 * 30 - 40 * (40 - 25 * 2 ** .5) ** 2 / 2)), .5)
            self.assertLess((v @ np.array([q[:3] for q in sides]).T - np.array([q[3] for q in sides])).max(), .02)
        self.assertIsNone(IS.brush_faces([[1, 0, 0, -10], [-1, 0, 0, -10], [0, 1, 0, 20], [0, -1, 0, 20], [0, 0, 1, 30], [0, 0, -1, 0]]))

    def test_plants_are_soft(self):
        g = IS.Wolf.__new__(IS.Wolf)
        names = ["mtl_fern_01", "mtl_bark_01", "mtl_tree_shadow_caster_01", "mtl_grass_ground"]
        g.doc = {"materials": [{"name": n} for n in names], "meshes": [{"primitives": [{"material": i} for i in range(3)]}, {"primitives": [{"material": 3}]}],
                 "nodes": [{"name": "smodel_1", "mesh": 0}, {"name": "world/mtl_grass_ground", "mesh": 1}]}
        g.rows = {n: {"name": n, "alpha": "cutout"} for n in names}
        g.soften()
        on = [[g.doc["materials"][q["material"]]["name"] for q in m["primitives"]] for m in g.doc["meshes"]]
        self.assertEqual(on, [["mtl_fern_01" + IS.SOFT, "mtl_bark_01", "mtl_tree_shadow_caster_01" + IS.SOFT], ["mtl_grass_ground"]])     # the ground itself stays solid
        self.assertEqual([g.rows[n + IS.SOFT]["alpha"] for n in (names[0], names[2])], ["cutout", "blend"])

    def test_path_net_is_the_edge(self):
        """a long floor with AI path points on its first part only: the rest does not belong to the map"""
        class P:
            log = QUIET
        p, way = P(), {n: [q for q in (n - 1, n + 1) if 0 <= q < 1000] for n in range(1000)}
        p.g = type("G", (), {"walk": way, "climb": way, "near": staticmethod(lambda at, up: int(at[0]))})
        for many, end in ((Z.NET, Z.NET + Z.NET_REACH), (Z.NET - 1, 1000)):      # too few points are no net
            p.inside = set(range(1000))
            self.assertEqual(Z.Plan.ai_net(p, [((n, 0, 0), 0, "ai") for n in range(many)]), many == Z.NET)
            self.assertEqual(p.inside, set(range(end)))

    def test_wrong_list_is_refused(self):
        with tempfile.TemporaryDirectory(dir=TMP) as d:
            n = ghosts(d, False)
            p = Path(d) / "entities" / (n + "_map_ents.txt")
            p.write_text(p.read_text().replace(' 4"', ' 9000"'))
            with self.assertRaises(IS.SourceError):
                IS.ghosts_import(n, IS.ghosts_maps(d)[n], str(Path(d) / "o"), log=QUIET)
            p.unlink()
            self.assertEqual(IS.ghosts_maps(d), {})

    def test_a_hole_in_a_barricade_is_found(self):
        """the walk test must be able to fail"""
        q = self.rep["zombies"][self.names[1]]
        src = Path(q["source"])
        real = Z.Plan.leaks
        seen = []

        def broken(p, shut=None):
            if shut is not None:
                cut = {n for n in p.block - p.door_nodes()}
                seen.append(len(cut))
                return real(p, p.block - cut) if cut else real(p, set())
            return real(p)
        Z.Plan.leaks = broken
        try:
            r = Z.scaffold_folder(str(src.parent), src.stem, str(self.d / "hole"), log=QUIET)[2]["report"]
        finally:
            Z.Plan.leaks = real
        self.assertTrue(seen)
        self.assertEqual(r["result"], "FAIL")
        self.assertIn("closed doors hold", [x["check"] for x in r["rows"] if x["ok"] is False])


if __name__ == "__main__":
    unittest.main()
