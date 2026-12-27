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
os.environ["BW_HOST_REGISTRY"] = os.path.join(ROOT, "host_map_registry.json")      # never the list of the project, also when a call names none
QUIET = lambda *a: None
SRC = samples.all_(os.path.join(ROOT, "samples"))
MADE = {}


def made(kind, path, out="out", **k):
    key = (kind, path, out, tuple(sorted(k)))
    if key not in MADE:
        go = maps.port if kind == "map" else getattr(port, kind)
        if kind == "map":
            k.setdefault("registry", os.path.join(ROOT, out, "host_map_registry.json"))      # never the list of the project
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

    def test_a_long_part_in_front_of_the_muzzle(self):
        """a silencer or a blade that sits in front of the muzzle bone must not pull the right hand in front of the muzzle"""
        def gun(blade, size=1.0):
            box = lambda lo, hi: np.array([[(lo, hi)[i >> k & 1][k] for k in range(3)] for i in range(8)], float) * bones.CM * size
            f = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])
            rows = [box((0, -.4, 0), (20, .4, .8)), box((-6, -.4, -.5), (0, .4, .9))] if blade else [box((-9, -.4, -.5), (0, .4, .9)), box((-8, -.4, -5), (-6.4, .4, -.5))]
            I = np.eye(4)
            M = I.copy(); M[0, 3] = -.2 * bones.CM * size
            return {"bones": [bones.bone("j_gun", -1, I, []), bones.bone("tag_flash", -1, M, [])],
                    "meshes": [{"vp": v, "f": f, "faces": f, "tri": f} for v in rows]}
        for blade in (False, True):
            socks = {r["name"]: r["position"] for r in bones.weapon(gun(blade), "x", [], (), False)[1]}
            self.assertGreater(socks["tag_flash"][0], socks["tag_ik_loc_ri"][0] + 2, blade)
        flags = []
        self.assertEqual(bones.place_weapon(gun(False, .5), [], flags, "x", False, np.array([1., 0, 0]))[1], 1.0, "4.5 inches is a small gun, not a wrong unit")
        self.assertEqual(flags, [])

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

    def test_clips_of_unknown_bones_do_not_stand_still(self):
        """bones nobody can name: the figure gets BO7's skeleton, and a clip that moved the old bones must not be handed on as a frozen one"""
        with open(SRC["operator"], encoding="utf-8") as f:
            j = json.load(f)
        self.assertTrue(j.get("animations"))
        for n, i in enumerate(sorted({i for s in j["skins"] for i in s["joints"]})):
            j["nodes"][i]["name"] = "blob_%d" % n
        p = os.path.join(os.path.dirname(SRC["operator"]), "blob_figure.gltf")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(j, f)
        r = made("operator", p)
        self.assertEqual(r["result"], "PASS", r["problems"])
        self.assertTrue({"auto_skin", "clip_dropped", "clip_fallback"} <= codes(r))
        self.assertEqual({a["method"] for a in r["data"]["animations"].values()}, {"archetype fallback"})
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


class Passing(unittest.TestCase):
    """the planning net has a point every 96: a prop over the way between two of them must not close it"""
    WAY = np.array([[0., 0, 0], [96, 0, 0]])

    @staticmethod
    def prop(*rows):
        v = np.concatenate([np.array([[(lo, hi)[i >> k & 1][k] for k in range(3)] for i in range(8)], float) for lo, hi in rows])
        f = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]
        return IS.Mesh("smodel_1", v, np.array([np.array(q) + 8 * n for n in range(len(rows)) for q in f]), kind="prop")

    def shapes(self, m):
        return solid.make([m], self.WAY, (), QUIET)[0]

    def test_an_arch_stays_open(self):
        for a, b in ((36, 60), (47, 50)):                        # also one so thin that no place somebody is asked about lies in it
            s, x = self.shapes(self.prop(((a, -60, 0), (b, -40, 100)), ((a, 40, 0), (b, 60, 100)), ((a, -60, 100), (b, 60, 120)))), (a + b) / 2
            self.assertFalse(s.hits(np.array([[x, 0, 24], [x, 0, 64]])).any())
            self.assertTrue(s.hits(np.array([[x, -42, 40], [x, 42, 40], [x, 0, 102]])).all())

    def test_a_rock_on_the_way_stays_one_body(self):
        s = self.shapes(self.prop(((30, -60, -10), (66, 60, 40))))
        self.assertEqual((len(s.hulls), len(s.boxes)), (1, 0))
        self.assertTrue(s.hits(np.array([[48., 0, 24]])).all())

    def test_a_wall_of_props_stays_shut(self):
        """whatever the wall is made of, nobody gets through where the real one has no opening"""
        g = np.array([(x, y, z) for x in (48.,) for y in np.arange(-70, 71, 2.) for z in np.arange(4, 72, 4.)])
        sheet = IS.Mesh("smodel_2", np.array([(48., -80, 0), (48, 80, 0), (48, 80, 100), (48, -80, 100)]), np.array([(0, 1, 2), (0, 2, 3)]), kind="prop")
        for name, m in (("one block", self.prop(((40, -80, 0), (56, 80, 100)))), ("crates", self.prop(*[((36, y, 0), (60, y + 32, 80)) for y in range(-80, 80, 32)])),
                        ("a sheet of iron", sheet), ("a fence with gaps of 6", self.prop(*[((46, y, 0), (50, y + 10, 100)) for y in range(-80, 80, 16)]))):
            s = self.shapes(m)
            hit = np.any([s.hits(g + (x, 0, 0)) for x in range(-12, 13, 2)], 0).reshape(71, -1)
            free = (~hit.any(1)).astype(int)                     # columns one could stand in: never 30 units side by side
            self.assertLess(max(map(len, "".join(map(str, free)).split("0"))) * 2, 30, name)

    def test_places_between(self):
        A, B = solid.between(self.WAY)
        self.assertEqual(sorted(A.tolist() + B.tolist()), self.WAY.tolist())
        self.assertEqual(len(solid.between(np.array([[0., 0, 0], [0, 0, 96], [300, 0, 0]]))[0]), 0)
        r = np.random.default_rng(3).uniform(-500, 500, (300, 3)) * (1, 1, .1)
        d = r[:, None] - r[None]
        n = (np.triu(np.hypot(d[..., 0], d[..., 1]) <= 100, 1) & (np.abs(d[..., 2]) <= 72)).sum()
        self.assertEqual(len(solid.between(r)[0]), n)


class Files(unittest.TestCase):
    """what a result may take in, and that it can be moved"""
    def model(self, folder, name="gun", colour=(1, 0, 0), change=None, png="skin.png"):
        """a small gun with its picture inside the file"""
        import base64
        import io
        g = samples.Gltf()
        g.material("Material", colour, full=False)
        n = g.node("Gun", mesh=g.mesh("Gun", *samples.boxes([((-.3, 0, -.02), (.3, .08, .02)), ((.1, -.1, -.01), (.15, 0, .01))]), 0))
        g.node("Muzzle", n, translation=[-.3, .05, 0])
        im = io.BytesIO()
        g.pics.pop("Material_col.png").save(im, "PNG")
        g.j["images"][0] = {"uri": "data:image/png;base64," + base64.b64encode(im.getvalue()).decode(), "name": "skin"}
        if change:
            change(g)
        return g.write(os.path.join(ROOT, folder), name)

    def mean(self, r, part):
        from PIL import Image
        m = r["data"]["models"][part]["materials"]
        self.assertEqual(len(m), 1)
        t = next(t for t in r["data"]["textures"] if t["name"] == m[0])
        with Image.open(os.path.join(r["folder"], t["slots"]["albedo"]["path"])) as im:
            return np.asarray(im.convert("RGB"), float).mean((0, 1))

    def test_two_files_with_the_same_names_keep_their_own_pictures(self):
        a = self.model("same/a")
        self.model("same/b", colour=(0, 0, 1))
        r = made("weapon", a, "same_out", preset={"name": "twins", "archetype": "ar", "world": "../b/gun.gltf"})
        self.assertEqual((r["result"], r["problems"]), ("PASS", []))
        v, w = self.mean(r, "viewmodel"), self.mean(r, "worldmodel")
        self.assertTrue(v[0] > 150 > 60 > v[2] and w[2] > 150 > 60 > w[0], (v, w))

    def test_two_materials_with_one_name(self):
        def twice(g):
            g.material("Material", (0, 1, 0), full=False)
            g.mesh("Second", *samples.box((0, .08, -.01), (.05, .1, .01)), 1)
            g.node("Second", 0, mesh=1)
        d = model.read(self.model("twice", change=twice), os.path.join(ROOT, "_w"), QUIET)
        self.assertEqual(sorted(m["m"] for m in d["meshes"]), ["Material", "Material_1"])
        n = assets.own_names("gun", ["Mat.A", "mat_a", "x"])
        self.assertEqual(len(set(n.values())), 3)

    def test_nothing_outside_the_models_folder_is_read(self):
        secret = os.path.join(ROOT, "secret.png")
        __import__("PIL.Image").Image.new("RGB", (8, 8), (9, 200, 9)).save(secret)
        for no, uri in enumerate(("../secret.png", "%2e%2e/secret.png", secret.replace(os.sep, "/"), "//127.0.0.1/x/secret.png", secret)):
            p = self.model("out%d" % no, change=lambda g: g.j["images"].__setitem__(0, {"uri": uri}))
            d = model.read(p, os.path.join(ROOT, "_w"), QUIET)
            self.assertIsNone(d["materials"]["Material"]["albedo"], uri)
            self.assertIn("picture_outside", [f["code"] for f in d["flags"]], uri)
        p = self.model("buffer")
        j = S.read(p)
        shutil.copyfile(p[:-5] + ".bin", os.path.join(ROOT, "outside.bin"))
        j["buffers"][0]["uri"] = "../outside.bin"
        S.write(p, j)
        with self.assertRaises(PortError):
            model.read(p, os.path.join(ROOT, "_w"), QUIET)
        f = os.path.join(ROOT, "mtl")
        os.makedirs(f, exist_ok=True)
        shutil.copyfile(secret, os.path.join(f, "in side.png"))
        with open(os.path.join(f, "a.mtl"), "w") as h:
            h.write("newmtl a\nmap_Kd ../secret.png\nmap_Pr -bm 1 secret.png\nnewmtl b\nmap_Kd in side.png\nmap_Pr in side.png\nPr 0.3\n")
        with open(os.path.join(f, "a.obj"), "w") as h:
            h.write("mtllib a.mtl\nmtllib ../mtl/../secret.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nusemtl a\nf 1 2 3\n")
        flags = []
        m = model._mtl(os.path.join(f, "a.obj"), flags)
        self.assertIsNone(m["a"]["albedo"])
        self.assertEqual((os.path.basename(m["b"]["albedo"]), os.path.basename(m["b"]["rough"]), m["b"]["roughness"]), ("in side.png", "in side.png", .3))
        self.assertEqual(sorted(q["code"] for q in flags), ["mtl_missing", "picture_missing", "picture_outside"])
        q = assets.pbr_pictures("b", m["b"], os.path.join(ROOT, "_slots"))["specularmap"][1]
        with __import__("PIL.Image").Image.open(q) as im:
            self.assertEqual(im.size, (8, 8))
            self.assertEqual(im.getpixel((0, 0))[3], 255 - int(round(.299 * 9 + .587 * 200 + .114 * 9)))

    def test_a_preset_that_came_with_the_model_stays_in_its_export(self):
        p = self.model("came/with/it")
        with open(os.path.join(ROOT, "loud.wav"), "wb") as f:
            f.write(b"RIFF")
        for q in ({"sounds": {"fire": "../../../loud.wav"}}, {"sounds": {"fire": os.path.join(ROOT, "loud.wav")}}, {"sounds": {"fire": "gun.bin"}}, {"world": "../../../same/b/gun.gltf"}):
            S.write(p[:-5] + ".preset.json", q)
            with self.assertRaises(PortError, msg=str(q)):
                port.weapon(p, os.path.join(ROOT, "came_out"), log=QUIET)
        r = port.weapon(p, os.path.join(ROOT, "came_out"), log=QUIET, preset={"archetype": "ar", "sounds": {"fire": "../../../loud.wav"}})
        self.assertEqual(r["result"], "PASS", r["problems"])

    def test_a_result_can_be_moved(self):
        d = os.path.join(ROOT, "noise")
        for n in ("Fire.wav", "far/fire.wav", "reload.ogg", "hum.wav"):
            os.makedirs(os.path.dirname(os.path.join(d, n)), exist_ok=True)
            with open(os.path.join(d, n), "wb") as f:
                f.write(n.encode())
        g = made("weapon", SRC["weapon"], "moved", sounds=d)
        self.assertEqual((g["result"], g["problems"]), ("PASS", []))
        files = [q["path"] for q in g["data"]["audio"]["fire"]["files"]]
        self.assertEqual(sorted(f.lower() for f in files), ["sounds/fire/fire.wav", "sounds/fire/fire_2.wav"])
        self.assertEqual(g["data"]["audio"]["reload"]["files"][0]["path"], "sounds/reload/reload.ogg")
        to = os.path.join(ROOT, "elsewhere", "sample_blaster")
        shutil.copytree(g["folder"], to)
        self.assertEqual(check.sounds(to, g["data"]) + check.gltfs(to, g["data"]) + check.dds(to, g["data"]), [])
        os.replace(os.path.join(to, files[0]), os.path.join(to, "gone.wav"))
        self.assertEqual(len(check.sounds(to, g["data"])), 1)
        me = [w for p in (ROOT, os.path.realpath(ROOT)) for q in (p, p.replace(os.sep, "/"), p.replace(os.sep, os.sep * 2)) for w in (q.lower().encode(), q.lower().encode("utf-16-le"))]
        for r in (g, made("operator", SRC["operator"]), made("map", SRC["map"])):
            for h, _d, fs in os.walk(r["folder"]):
                for f in fs:
                    with open(os.path.join(h, f), "rb") as x:
                        b = x.read().lower()
                    self.assertFalse([w for w in me if w in b], "a path of this PC in " + os.path.join(h, f))
            self.assertFalse([q["path"] for q in r["data"]["source"]["files"] if "/" in q["path"] or os.sep in q["path"]])


class Moves(unittest.TestCase):
    REST = {"a": (np.array([10.0, 0, 0]), np.array([0, 0, np.sqrt(.5), np.sqrt(.5)])), "b": (np.array([0, 20.0, 0]), np.array([0, 0, 0, 1.0]))}

    def go(self, tracks, **k):
        flags = []
        c = assets.absolute(dict({"slot": "idle", "tracks": tracks, "modifiers": {}, "anim_type": 0, "frames": 2}, **k), self.REST, flags, "t")
        return c, {f["code"] for f in flags}

    def test_keys_that_count_from_the_rest_pose(self):
        half = (0, 0, float(np.sqrt(.5)), float(np.sqrt(.5)))
        c, f = self.go({"a": {"loc": [(0, (1, 2, 3))], "rot": [(0, half)]}, "b": {"loc": [(0, (0, 21, 0))]}}, modes={"a": {"loc": "relative", "rot": "relative"}, "b": {"loc": "absolute"}})
        self.assertEqual((c["tracks"]["a"]["loc"][0][1], c["tracks"]["b"]["loc"][0][1], f), ((11, 2, 3), (0, 21, 0), {"clip_relative"}))
        np.testing.assert_allclose(c["tracks"]["a"]["rot"][0][1], (0, 0, 1, 0), atol=1e-9)
        for k in ({"modifiers": {"a": 2}}, {"anim_type": 2}):    # a SEAnim says it for one bone, or for the file
            c, f = self.go({"a": {"loc": [(0, (1, 2, 3))]}}, **k)
            self.assertEqual((c["tracks"]["a"]["loc"][0][1], c["modifiers"], c["anim_type"]), ((11, 2, 3), {}, 0))
        c, f = self.go({"a": {"loc": [(0, (1, 2, 3))]}}, modifiers={"a": 0}, anim_type=2)
        self.assertEqual(c["tracks"]["a"]["loc"][0][1], (1, 2, 3), "the word for one bone goes before the word for the file")
        self.assertEqual(self.go({"a": {"loc": [(0, (1, 2, 3))]}}, anim_type=1)[1], {"clip_additive"})

    def test_a_file_that_says_nothing(self):
        c, f = self.go({"a": {"loc": [(0, (.5, 0, 0)), (1, (.4, .1, 0))]}, "b": {"loc": [(0, (0, 19, 1))]}})
        self.assertEqual((c["tracks"]["a"]["loc"][0][1], c["tracks"]["b"]["loc"][0][1], f), ((10.5, 0, 0), (0, 19, 1), {"clip_guessed"}))

    def test_one_axis_only_and_bones_the_model_does_not_have(self):
        c, f = self.go({"a": {"loc": [(0, (None, 5, None))]}, "hand": {"loc": [(0, (1, 1, 1))]}, "mixed": {"loc": [(0, (1, 1, 1))], "rot": [(0, (0, 0, 0, 1))]}},
                       modes={"a": {"loc": "absolute"}, "hand": {"loc": "relative"}, "mixed": {"loc": "relative", "rot": "absolute"}})
        self.assertEqual((c["tracks"]["a"]["loc"][0][1], c["modifiers"], list(c["tracks"]["mixed"])), ((10, 5, 0), {"hand": 2}, ["rot"]))
        self.assertIn("clip_left", f)

    def test_the_gltf_moves(self):
        for kind, part in (("weapon", "viewmodel"), ("operator", "operator")):
            r = made(kind, SRC[kind])
            m = r["data"]["models"][part]
            j = S.read(os.path.join(r["folder"], m["gltf"]))
            self.assertEqual((len(j["skins"][0]["joints"]), j["asset"]["version"]), (m["bones"], "2.0"))
            have = {s for s, c in r["data"]["animations"].items() if c["path"]}
            self.assertEqual({a["name"] for a in j["animations"]}, have)
            self.assertTrue(have and all("baseColorTexture" in q["pbrMetallicRoughness"] and "normalTexture" in q for q in j["materials"]))
            for i in j["images"]:
                self.assertTrue(os.path.isfile(os.path.join(r["folder"], os.path.dirname(m["gltf"]), i["uri"])), i)
            self.assertEqual(check.gltfs(r["folder"], r["data"]), [])
        j["nodes"][j["skins"][0]["joints"][5]]["translation"][0] += 1          # one bone in another place
        to = os.path.join(ROOT, "bent")
        shutil.copytree(r["folder"], to)
        S.write(os.path.join(to, m["gltf"]), j)
        self.assertTrue(check.gltfs(to, r["data"]))

    def test_the_gltf_moves_like_the_seanim(self):
        """the slide goes back in the shot as far as in the .seanim"""
        r = made("weapon", SRC["weapon"])
        d = model.read_gltf(os.path.join(r["folder"], r["data"]["models"]["viewmodel"]["gltf"]), "", model.MAP, pictures=False, unit_cm=1 / .0254)
        from seanim_reader import read_keys
        s = read_keys(os.path.join(r["folder"], r["data"]["animations"]["fire"]["path"]))
        c = next(c for c in d["clips"] if c["name"] == "fire")
        self.assertEqual(c["frames"], s["frames"])
        b = next(n for n in s["tracks"] if "slide" in n)
        way = lambda ks: max(np.linalg.norm(np.array(v) - ks[0][1]) for _f, v in ks)
        self.assertAlmostEqual(way(c["tracks"][b]["loc"]), way(s["tracks"][b]["loc"]), 3)
        self.assertGreater(way(c["tracks"][b]["loc"]), 1)         # 4 cm in the source, whose peak lies between two of the 30 frames


class Review(unittest.TestCase):
    def test_the_same_number_can_be_given_again(self):
        for _ in range(2):
            r = port.operator(SRC["operator"], os.path.join(ROOT, "pinned"), log=QUIET, id=800)
            self.assertEqual(r["data"]["coop"]["id"], 800)
        with self.assertRaises(PortError):
            port.operator(SRC["operator"], os.path.join(ROOT, "pinned"), log=QUIET, name="other_scout", id=800)

    def test_a_material_without_pictures_keeps_its_surface(self):
        p = os.path.join(ROOT, "one.png")
        samples.Gltf().picture("x", lambda x, y: [x, y, x])
        __import__("PIL.Image").Image.effect_noise((64, 64), 40).convert("RGB").save(p)
        refs, rows = assets.textures("t", {"cloth_a", "metal_a", "metal_b"}, {m: {"colormap": (m, p, "ok")} for m in ("cloth_a", "metal_a", "metal_b")}, {}, os.path.join(ROOT, "surf", "textures"), [], log=QUIET)
        self.assertEqual({r["source"]: r["surface"] for r in rows}, {"cloth_a": "fabric", "metal_a": "hard", "metal_b": "hard"})
        self.assertNotEqual(refs["t_cloth_a"]["roughness"], refs["t_metal_a"]["roughness"])
        self.assertEqual(refs["t_metal_a"]["roughness"], refs["t_metal_b"]["roughness"])

    def test_up_given_by_hand_turns_shapes_and_places(self):
        f = os.path.join(ROOT, "zup")
        os.makedirs(f, exist_ok=True)
        p = os.path.join(f, "hall.obj")
        with open(p, "w") as h:
            h.write("# z-up\no floor\n" + "".join("v %d %d %d\n" % v for v in ((0, 0, 0), (100, 0, 0), (100, 0, 60), (0, 0, 60), (0, 20, 0))) + "f 1 2 3\nf 1 3 4\nf 1 2 5\n")
        self.assertEqual(IS.obj_up(p), "z")
        S.write(p[:-4] + ".entities.json", {"entities": [{"type": "player_spawn", "position": [50, 0, 30]}]})
        import mp_to_zm as Z
        for up, size, words in (("y", (100, 60, 20), "Y up -> Z up"), ("auto", (100, 20, 60), "as in the source"), ("z", (100, 20, 60), "as in the source")):
            raw = {"files": [], "flags": [], "name": "hall"}
            to = os.path.join(f, up, "source", "maps")
            g = maps.generic(p, "zm_hall", to, raw, os.path.join(f, "w"), units="m", up=up, log=QUIET)
            v = np.concatenate([np.asarray(m.v, float) for m in Z.glb_meshes(g)])
            np.testing.assert_allclose(np.ptp(v, axis=0) / 39.3701, size, atol=.01, err_msg=up)
            at = np.array(next(e for e in maps._entities(g[:-4] + ".map_ents") if "origin" in e)["origin"].split(), float)
            self.assertTrue((at >= v.min(0) - 1).all() and (at <= v.max(0) + 1).all(), "the place lies in the map: " + up)
            self.assertEqual(raw["turned"], words)

    def test_a_map_is_no_zombies_map_because_of_its_name(self):
        q = os.path.join(ROOT, "out", "_work", "zm_bw_sample_lanes", "source", "maps", "zm_sample_lanes")
        made("map", SRC["map"])
        if not os.path.isfile(q + ".glb"):
            q = next(os.path.join(d, f[:-4]) for d, _s, fs in os.walk(os.path.join(ROOT, "out", "_work")) for f in fs if f.endswith(".glb") and os.path.basename(d) == "maps" and "source" in d)
        for name, sub in (("sp_test", "export/maps"), ("arena", "export2/maps")):
            to = os.path.join(ROOT, sub, name)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            for e in (".glb", ".map_ents"):
                shutil.copyfile(q + e, to + e)
            secret = os.path.join(ROOT, "secret2.png")
            __import__("PIL.Image").Image.new("RGB", (8, 8), (9, 200, 9)).save(secret)
            d = S.read(q + ".materials.json")
            rows = [{"name": r["name"], "alpha": "opaque", "albedo": {"path": secret if i == 0 else "../../secret2.png"}} for i, r in enumerate(d["materials"])]
            S.write(to + ".materials.json", {"game": "iw6" if name == "arena" else "bo3", "materials": rows})
            r = maps.port(to + ".glb", os.path.join(ROOT, "named"), log=QUIET)
            self.assertEqual((r["result"], r["problems"]), ("PASS", []), name)
            self.assertTrue(r["data"]["scaffold"]["added"])
            self.assertIn("picture_outside", codes(r))
            self.assertEqual({t["state"] for t in r["data"]["textures"] if not t["source"].startswith("bw_")}, {"placeholder"})

    def test_the_finished_map_can_be_read_again(self):
        import mp_to_zm as Z
        r = made("map", SRC["map"])
        g = os.path.join(r["folder"], r["data"]["geometry"]["converter"])
        for e in (".glb", ".materials.json", ".map_ents"):
            self.assertTrue(os.path.isfile(g[:-4] + e), e)
        self.assertTrue(maps._has_zombies(g[:-4] + ".map_ents"))
        doc, _b = Z.read_glb(g)
        for i in doc["images"]:
            self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(g), i["uri"])), i)
        flags = []
        pics, _c, _h = maps.pictures(g, [r["folder"]], flags)
        self.assertEqual(flags, [])
        self.assertTrue(any(p.get("colormap", (0, 0, ""))[2] == "ok" for p in pics.values()))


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
