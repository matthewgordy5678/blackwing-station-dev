"""bw_port: one schema for weapons, operators and maps of any game. Only self-made samples, no game data.
py -3.12 -B -m unittest test_bw_port   (about two minutes; the files stay in a folder of their own, nothing is deleted)"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

import numpy as np

import import_sources as IS
from bw_port import PortError, adapters, assets, bones, check, maps, model, port, samples, schema as S, solid

HOLD = "F:/Blackwing_Backups/holding"
ROOT = tempfile.mkdtemp(prefix="bw_port_test_", dir=HOLD if os.path.isdir(HOLD) else None)
QUIET = lambda *a: None
SRC = samples.all_(os.path.join(ROOT, "samples"))
MADE = {}


def made(kind, path, out="out", **k):
    key = (kind, path, out, tuple(sorted(k)))
    if key not in MADE:
        go = maps.port if kind == "map" else getattr(port, kind)
        MADE[key] = go(path, os.path.join(ROOT, out), log=QUIET, **k)
    return MADE[key]


def codes(r):
    return {f["code"] for f in r["data"]["flags"]}


def cast_of(kind, parts):
    """what a Call of Duty exporter would leave: the finished CAST of a sample under Call of Duty names"""
    r = made(kind, SRC[kind])
    d = os.path.join(ROOT, "cod", kind)
    os.makedirs(d, exist_ok=True)
    for part, name in parts:
        os.makedirs(os.path.join(d, name), exist_ok=True)
        shutil.copyfile(os.path.join(r["folder"], r["data"]["models"][part]["cast"]), os.path.join(d, name, name + "_LOD0.cast"))
    return os.path.join(d, parts[0][1])


class Schema(unittest.TestCase):
    def test_missing_extra_and_wrong_fields_are_found(self):
        d = json.loads(json.dumps(made("weapon", SRC["weapon"])["data"]))
        self.assertEqual(S.problems(d), [])
        del d["stats"]["rpm"]
        d["sockets"][0]["extra"] = 1
        d["sockets"][1]["position"] = [0, float("nan"), 0]
        self.assertEqual(len(S.problems(d)), 3)

    def test_a_manifest_can_not_claim_a_live_test(self):
        d = dict(made("weapon", SRC["weapon"])["data"], live_verified=True)
        self.assertTrue(any("claims" in p for p in S.problems(d)))

    def test_json_schema(self):
        for k in S.SPEC:
            j = S.json_schema(k)
            self.assertEqual(set(j["required"]), set(S.SPEC[k]))


class Weapon(unittest.TestCase):
    def test_gltf(self):
        r = made("weapon", SRC["weapon"])
        d = r["data"]
        self.assertEqual((r["result"], r["problems"]), ("PASS", []))
        at = {s["name"]: s["position"] for s in d["sockets"] if s["model"] == "viewmodel"}
        self.assertEqual(set(at), set(S.SOCKETS))
        self.assertGreater(at["tag_flash"][0], at["tag_ik_loc_le"][0])
        self.assertGreater(at["tag_ik_loc_le"][0], at["tag_ik_loc_ri"][0])
        self.assertTrue(-5.6 < at["tag_ik_loc_ri"][0] < -3 and at["tag_ik_loc_ri"][2] < .8, "the right hand is on the grip, not on the butt")
        self.assertEqual({t["slots"]["normal"]["format"] for t in d["textures"]}, {"BC5"})
        self.assertEqual(d["animations"]["fire"]["method"], "source")
        self.assertEqual({a["fps"] for a in d["animations"].values()}, {30})
        self.assertTrue(d["audio"]["fire"]["bank"] and d["animations"]["sprint"]["bo7"]["donor"])

    def test_cast_gives_the_same_schema(self):
        a = made("weapon", cast_of("weapon", [("viewmodel", "viewmodel_testgun"), ("worldmodel", "weapon_testgun")]), "cod_out")
        self.assertEqual(a["result"], "PASS", a["problems"])
        self.assertEqual(a["data"]["source"]["adapter"], "cod")
        self.assertEqual({f["role"] for f in a["data"]["source"]["files"]}, {"viewmodel", "worldmodel"})
        self.assertEqual(S.compare(a["data"], made("weapon", SRC["weapon"])["data"]), [])
        self.assertIn("placeholder", codes(a))

    def test_clips_are_in_the_unit_of_the_model(self):
        r = made("operator", SRC["operator"])
        self.assertEqual(check.clips(r["folder"], r["data"]), [])
        d = json.loads(json.dumps(r["data"]))
        from xanim_bin_reader import write_seanim
        from seanim_reader import read_keys
        p = d["animations"]["walk"]["path"]
        a = read_keys(os.path.join(r["folder"], p))
        big = {b: {k: [(f, tuple(x * 2.54 for x in v)) for f, v in ks] if k == "loc" else ks for k, ks in t.items()} for b, t in a["tracks"].items()}
        q = os.path.join(ROOT, "big.seanim")
        write_seanim({"first_frame": 0, "frames": [None] * a["frames"], "fps": a["fps"], "parts": list(big), "tracks": big, "notes": []}, q)
        d["animations"]["walk"]["path"] = q
        self.assertTrue(any("another unit" in x for x in check.clips(r["folder"], d)))

    def test_socket_words(self):
        rx = {k: __import__("re").compile(v) for k, v in bones.WORDS.items()}
        for n, k, hit in (("handle", "tag_ik_loc_le", False), ("left_hand", "tag_ik_loc_le", True), ("grip_r", "tag_ik_loc_ri", True), ("trigger", "tag_ik_loc_ri", False), ("muzzle", "tag_flash", True)):
            self.assertEqual(bool(rx[k].search(n)), hit, n)

    def test_the_games_folder_is_refused(self):
        with self.assertRaises(PortError):
            port.weapon(SRC["weapon"], os.path.join(ROOT, "cod25", "x"), log=QUIET)
        with self.assertRaises(PortError):
            maps.port(SRC["map"], os.path.join(ROOT, "cod25", "x"), log=QUIET)


class TextModel(unittest.TestCase):
    def test_the_text_file_of_the_mod_tools_is_the_same_character(self):
        import cross_porter_core as XPC
        import bw_operator_rig as RIG
        r = made("operator", SRC["operator"])
        cast = os.path.join(r["folder"], r["data"]["models"]["body"]["cast"])
        bones, meshes = RIG.read_model(cast)                     # the finished CAST is in inches, as the text format
        m = XPC.Model("text")
        m.bones = [XPC.Bone(b[0], b[1], b[2], tuple(map(tuple, b[5][:3, :3].T))) for b in bones]
        m.materials, m.objects = [(q["m"], "") for q in meshes], ["o"]
        for k, q in enumerate(meshes):
            at, w = len(m.verts), int(q["mi"][0])
            m.verts += [(tuple(p), [(int(b), float(x)) for b, x in zip(q["wb"][i * w:i * w + w], q["wv"][i * w:i * w + w]) if x > 0]) for i, p in enumerate(q["vp"].tolist())]
            m.faces += [(0, k, [(at + i, tuple(q["vn"][i].tolist()), (1, 1, 1, 1), tuple(q["u0"][i].tolist())) for i in f]) for f in q["f"].tolist()]
        p = os.path.join(ROOT, "text", "body_text.xmodel_export")
        XPC.write_xmodel_export(p, m)
        b2, m2 = RIG.read_model(p)
        self.assertEqual([b[:2] for b in b2], [b[:2] for b in bones])
        for a, b in zip(bones, b2):
            np.testing.assert_allclose(b[5][:3, 3] / 2.54, a[5][:3, 3], atol=1e-3)
            np.testing.assert_allclose(b[5][:3, :3], a[5][:3, :3], atol=1e-4)
        self.assertEqual(sum(len(q["f"]) for q in m2), sum(len(q["f"]) for q in meshes))
        np.testing.assert_allclose(np.concatenate([q["vp"] for q in m2]).max(0) / 2.54, np.concatenate([q["vp"] for q in meshes]).max(0), atol=1e-3)
        t = made("operator", p, "text_out")
        self.assertEqual((t["result"], t["problems"]), ("PASS", []))
        self.assertEqual(t["data"]["source"]["adapter"], "cod")
        self.assertEqual(S.compare(t["data"], r["data"]), [])


class Operator(unittest.TestCase):
    def test_gltf(self):
        r = made("operator", SRC["operator"])
        d = r["data"]
        self.assertEqual((r["result"], r["problems"]), ("PASS", []))
        self.assertEqual(d["models"]["operator"]["bones"], 82)
        self.assertEqual(d["sockets"][0]["name"], "tag_weapon_right")
        self.assertTrue(all(d["models"][k]["present"] for k in ("body", "head", "gear")))
        rows = S.read(os.path.join(r["folder"], "rig-results.json"))
        self.assertEqual((rows["checked"], rows["clean"], rows["live_verified"]), (4, 4, False))
        self.assertLess(rows["results"][0]["hand_to_weapon_bone"], 2)

    def test_cast_gives_the_same_schema(self):
        d = cast_of("operator", [("body", "mp_body_tester"), ("head", "head_tester")])
        a = made("operator", d, "cod_out")
        self.assertEqual(a["result"], "PASS", a["problems"])
        self.assertTrue(a["data"]["models"]["head"]["present"])
        self.assertEqual(S.compare(a["data"], made("operator", SRC["operator"])["data"]), [])

    def test_numbers_are_free_and_stay(self):
        a = made("operator", SRC["operator"])["data"]["coop"]["id"]
        b = made("operator", SRC["operator"], name="second_scout")["data"]["coop"]["id"]
        self.assertNotEqual(a, b)
        again = port.operator(SRC["operator"], os.path.join(ROOT, "out"), log=QUIET)["data"]["coop"]
        self.assertEqual(again["id"], a)
        with self.assertRaises(PortError):
            port.operator(SRC["operator"], os.path.join(ROOT, "out"), name="third_scout", id=b, log=QUIET)

    def test_a_shape_without_bones(self):
        d = model.read(SRC["operator"], os.path.join(ROOT, "_w"), QUIET, axes=np.eye(3), pictures=False)
        p = os.path.join(ROOT, "plain_figure.obj")
        IS.write_obj([IS.Mesh(m["name"], [tuple(x) for x in (m["vp"] / 100).tolist()], m["f"].tolist()) for m in d["meshes"]], p, ["test"])
        r = made("operator", p)
        self.assertEqual(r["result"], "PASS", r["problems"])
        self.assertTrue({"auto_skin", "no_uv", "placeholder"} <= codes(r))
        self.assertLess(S.read(os.path.join(r["folder"], "rig-results.json"))["results"][0]["hand_to_weapon_bone"], 3)


class Map(unittest.TestCase):
    def test_gltf(self):
        r = made("map", SRC["map"])
        d = r["data"]
        self.assertEqual((r["result"], r["problems"]), ("PASS", []))
        roles = {e["role"]: e["count"] for e in d["entities"]["roles"]}
        for k in ("door", "mystery_box", "pap", "perk_machine", "power", "spawn_player", "wallbuy", "zombie_spawn", "zone"):
            self.assertGreater(roles.get(k, 0), 0, k)
        self.assertEqual(d["tour"]["result"], "PASS")
        self.assertGreater(d["collision"]["covered"], .98)
        self.assertEqual(d["collision"]["movers"], 10)
        self.assertEqual(check.open_doors(r["folder"]), [])
        home = os.path.join(ROOT, "no_doors")
        os.makedirs(home, exist_ok=True)
        c = S.read(os.path.join(r["folder"], "collision.json"))
        S.write(os.path.join(home, "collision.json"), dict(c, movers=c["movers"][1:]))
        shutil.copyfile(os.path.join(r["folder"], "entities.json"), os.path.join(home, "entities.json"))
        self.assertEqual(check.open_doors(home), [c["movers"][0]["model"]])
        self.assertEqual(np.round(d["geometry"]["bounds"]["maxs"]).tolist(), [3840, 2560, 256])
        self.assertTrue(any(e["targetname"] == "vista" for e in S.read(os.path.join(r["folder"], "entities.json"))["entities"]), "a marker is not lost")

    def test_an_export_of_call_of_duty_gives_the_same_schema(self):
        d = model.read(SRC["map"], os.path.join(ROOT, "_w"), QUIET, axes=model.MAP, pictures=False)
        f = os.path.join(ROOT, "husky", "exported_maps")
        os.makedirs(f, exist_ok=True)
        p = os.path.join(f, "mp_testmap.obj")
        IS.write_obj([IS.Mesh(m["name"], [tuple(x) for x in m["vp"].tolist()], m["f"].tolist()) for m in d["meshes"]], p, ["Export Path : x", "Export Time : x", "Vertex Count: 0", "Normal Count: 0", "UV Count    : 0", "Face Count  : 0"])
        e = [q for q in S.read(SRC["map"][:-5] + ".entities.json")["entities"]]
        flags = []
        rows, n = maps._places(SRC["map"][:-5] + ".entities.json", model.MAP * 39.3701, flags)
        self.assertEqual((n, len(rows), flags), (17, len(e), []))
        from map_port import mp_source
        mp_source.write_ents(p[:-4] + ".map_ents", [{"classname": "worldspawn"}] + rows)
        r = made("map", p, "cod_out")
        self.assertEqual(r["result"], "PASS", r["problems"])
        self.assertEqual(r["data"]["source"]["adapter"], "cod")
        self.assertEqual(S.compare(r["data"], made("map", SRC["map"])["data"]), [])

    def test_units(self):
        with self.assertRaises(PortError):
            maps.port(SRC["weapon"], os.path.join(ROOT, "small"), log=QUIET, units="auto")

    def test_thinning_only_touches_what_is_too_big(self):
        from map_port import mp_source
        n = 220
        x, y = np.meshgrid(np.arange(n), np.arange(n))
        v = np.c_[x.ravel() * 4.0, y.ravel() * 4.0, 6 * np.sin(x.ravel() / 9) * np.cos(y.ravel() / 7)]
        i = (np.arange(n - 1)[:, None] * n + np.arange(n - 1)).ravel()
        f = np.r_[np.c_[i, i + 1, i + n], np.c_[i + 1, i + n + 1, i + n]]
        g, up = mp_source.Glb(), np.tile((0, 0, 1.0), (len(v), 1))
        big = g.mesh("rock", [("m", v, up, v[:, :2] / 900, f)])
        g.node("smodel_0", big, np.eye(4))
        g.node("world/ground", g.mesh("world/ground", [("m", v, up, v[:, :2] / 900, f)]))
        p = os.path.join(ROOT, "thin.glb")
        g.write(p)
        mp_source._json(p[:-4] + ".materials.json", {"materials": [{"name": "m"}]})
        flags = []
        self.assertEqual(maps.fit(p, flags, QUIET), 1)
        _b, _m, props = maps.drawn(p, set())
        self.assertLessEqual(props[0]["triangles"], check.LIMIT["lod0_tris"])
        self.assertEqual(sum(len(q[3]) for q in _b["m"]), len(f))
        self.assertEqual(maps.fit(p, [], QUIET), 0)


class Solid(unittest.TestCase):
    BOX = np.array([(0, 0, 0), (64, 0, 0), (64, 32, 0), (0, 32, 0), (0, 0, 48), (64, 0, 48), (64, 32, 48), (0, 32, 48)], float)
    SIDES = [(0, 3, 2), (0, 2, 1), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]

    def shapes(self, v, f):
        return solid.make([IS.Mesh("m", v, f)], None, (), QUIET)[0]

    def test_a_box_is_one_box(self):
        s = self.shapes(self.BOX, self.SIDES)
        self.assertEqual((s.boxes, len(s.hulls)), ([[0, 0, 0, 64, 32, 48]], 0))
        s = self.shapes(self.BOX, self.SIDES[2:])                # its bottom is missing, as on most crates
        self.assertEqual(s.boxes, [[0, 0, 0, 64, 32, 48]])

    def test_a_room_seen_from_inside_is_not_filled(self):
        v = self.BOX * 4
        s = self.shapes(v, [t[::-1] for t in self.SIDES])
        self.assertFalse(s.hits(np.array([[128.0, 64, 96]]))[0])
        self.assertTrue(s.hits(np.array([[128.0, 64, -2], [-2, 64, 96]])).all())

    def test_a_slope_stays_a_slope(self):
        v = np.array([(0, 0, 0), (100, 0, 50), (100, 100, 50), (0, 100, 0)], float)
        s = self.shapes(v, [(0, 1, 2), (0, 2, 3)])
        self.assertEqual((len(s.boxes), len(s.hulls)), (0, 1))
        self.assertEqual(s.hits(np.array([[50, 50, 24.0], [50, 50, 27.0], [50, 50, 10.0]])).tolist(), [True, False, False])

    def test_a_door_is_no_part_of_the_still_collision(self):
        s = solid.make([IS.Mesh("world/floor", self.BOX - (0, 0, 48), self.SIDES), IS.Mesh("brushmodel_7/door", self.BOX, self.SIDES)], np.array([[32.0, 16, 0]]), (), QUIET)
        self.assertEqual(s[1], {"covered": 1.0, "blocked": 0.0})
        d = solid.data(s[0], "t", "test", s[1])
        self.assertEqual((len(d["boxes"]), [(m["model"], m["boxes"]) for m in d["movers"]]), (1, [("*7", [[0, 0, 0, 64, 32, 48]])]))

    def test_a_missing_floor_and_a_wall_in_the_way_are_seen(self):
        floor = IS.Mesh("world/floor", self.BOX * 4 - (0, 0, 192), self.SIDES)
        at = np.array([[60.0, 60, 0], [600, 60, 0], [60, 60, 120]])     # on it, beside it, 120 above it
        self.assertEqual(solid.make([floor], at, (), QUIET)[1], {"covered": .3333, "blocked": 0.0})
        wall = IS.Mesh("world/wall", self.BOX * (1, 1, 4) + (40, 40, 0), self.SIDES)
        self.assertEqual(solid.make([floor, wall], at[:1], (), QUIET)[1], {"covered": 1.0, "blocked": 1.0})

    def test_a_large_floor_with_a_hole_keeps_its_hole(self):
        a, h = [(0, 0), (400, 0), (400, 400), (0, 400)], [(150, 150), (250, 150), (250, 250), (150, 250)]
        v = np.array([(*p, 0) for p in a + h], float)
        f = [t for i in range(4) for t in ((i, (i + 1) % 4, 4 + (i + 1) % 4), (i, 4 + (i + 1) % 4, 4 + i))]
        s = self.shapes(v, f)
        self.assertEqual((len(s.boxes), len(s.hulls)), (0, 8))
        self.assertEqual(s.hits(np.array([[50, 50, -1.0], [200, 200, -1], [50, 50, 1]])).tolist(), [True, False, False])

    def test_small_covers_the_same_area(self):
        t = np.array([[(0, 0, 0), (900, 0, 0), (0, 700, 0)]], float)
        q = solid.small(t)
        a = lambda t: np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2
        self.assertAlmostEqual(a(q), a(t), 3)
        self.assertLessEqual(np.linalg.norm(q - np.roll(q, 1, 1), axis=2).max(), 6 * solid.VOXEL)


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ld = importlib.machinery.SourceFileLoader("bw_universal_port", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bw_universal_port.pyw"))
        cls.W = importlib.util.module_from_spec(importlib.util.spec_from_loader("bw_universal_port", ld))
        ld.exec_module(cls.W)

    def test_the_line_it_runs(self):
        c = self.W.command("weapon", "a.glb", "out", " My Gun ", "SMG", "Metres", "p.json")
        self.assertEqual(c[-9:], ["bw_port", "weapon", "a.glb", "--out", "out", "--name", "My Gun", "--set", "archetype=smg"])
        c = self.W.command("map", "a.glb", "out", "", "Zombies only", "Metres", "p.json")
        self.assertEqual(c[-6:], ["--extinction", "zombies", "--units", "m", "--entities", "p.json"])
        self.assertEqual(self.W.command("operator", "a.glb", "out", "", self.W.AUTO)[-4:], ["operator", "a.glb", "--out", "out"])

    def test_every_choice_is_known(self):
        kinds = S.read(os.path.join(os.path.dirname(port.__file__), "archetypes.json"))["weapon"]
        self.assertLessEqual(set(self.W.GUNS.values()), set(kinds))
        self.assertLessEqual(set(self.W.UNITS.values()), set(maps.INCH))

    def test_it_says_what_happened(self):
        self.assertIsNone(self.W.result(["error: no such file"]))
        self.assertEqual(self.W.words(None)[0][1], "bad")
        r = made("weapon", SRC["weapon"])
        lines = ["work", *json.dumps({"result": r["result"], "manifest": os.path.join(r["folder"], "weapon_manifest.json"), "problems": []}, indent=1).splitlines()]
        w = self.W.words(self.W.result(lines))
        self.assertEqual(w[0][1], "good")
        self.assertIn("Nothing of it was seen in BO7 yet", w[-1][0])


class Selection(unittest.TestCase):
    def test_a_pack_for_every_map(self):
        """the home screen pack has no zone_maps: its characters count on every map"""
        import pathlib
        import bw_operator_coop as OC
        mods = pathlib.Path(ROOT, "k", "mods")
        for n, i, mod in (("bw_own_chars_01", 1, {}), ("bw_ch_two", 2, {"zone_maps": ["zm_one"]})):
            (mods / n).mkdir(parents=True, exist_ok=True)
            (mods / n / "mod.ff").write_bytes(b"x")
            (mods / n / "mod.json").write_text(json.dumps(mod), "utf-8")
            (mods / n / "characters.json").write_text(json.dumps({"characters": [{"idx": i, "model": "bw_ch_%d" % i}]}), "utf-8")
        (mods.parent / "mods.json").write_text(json.dumps({"enabled": {"bw_own_chars_01": True, "bw_ch_two": True}}), "utf-8")
        e = OC.manifest(mods / "blackwing_menu", ''.join(' [%d] = "bw_ch_%d"%s' % (i, i, os.linesep) for i in (1, 2)))
        self.assertEqual([(e[i]["maps"], e[i]["code"]) for i in (1, 2)], [([], 101), (["zm_one"], 102)])


if __name__ == "__main__":
    unittest.main()
