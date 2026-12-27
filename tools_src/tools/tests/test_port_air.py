"""Lamps and sky of the game a map comes from (bw_port/air.py). Made-up files only, a few seconds.
Run: py -3.12 -B -m unittest tools.tests.test_port_air     (temp folders go where BW_TEST_TMP says)"""
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import types
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_map_port_others import Glb  # noqa: E402
import bo3_map_light as BUILD  # noqa: E402
import mp_to_zm as Z  # noqa: E402
from bw_port import air  # noqa: E402

RED, GREEN, BLUE, YELLOW, WHITE, BLACK = (200, 0, 0), (0, 200, 0), (0, 0, 200), (200, 200, 0), (240, 240, 240), (8, 8, 8)
ROUND = {"+X": 0, "-Y": 1, "-X": 2, "+Y": 3}                     # quarter of the round-the-world picture, clockwise seen from above, beginning at +X


def known(**k):
    """as the first export writes what it knows"""
    return {q: {"value": v} for q, v in k.items()}


def level(kind, *rows, **more):
    return dict({"schema": "blackwing.lighting/1", "kind": kind, "lights": [dict({"type": t, "name": t}, **known(**k)) for t, k in rows]}, **more)


def one(kind, t, **k):
    return air.lamps(level(kind, (t, dict({"position": [1, 2, 3]}, **k))))[0]


def seen(pic, side, up=.1):
    """the colour of a round-the-world picture (its upper half) a little over the horizon on this side, 0 to 255"""
    h, w = pic.shape[:2]
    return tuple(int(round(255 * float(v))) for v in pic[int(h * (1 - up)), int(ROUND[side] * w / 4) % w])


class Folder(unittest.TestCase):
    def setUp(self):
        top = os.environ.get("BW_TEST_TMP")
        if top:
            os.makedirs(top, exist_ok=True)
        self.d = tempfile.mkdtemp(dir=top)
        self.addCleanup(shutil.rmtree, self.d, True)

    def path(self, *p):
        q = os.path.join(self.d, *p)
        os.makedirs(os.path.dirname(q), exist_ok=True)
        return q

    def plain(self, colour, *p, size=(8, 8)):
        q = self.path(*p)
        Image.new("RGB", size, colour).save(q)
        return q


class Lamps(unittest.TestCase):
    def test_every_game_counts_light_its_own_way(self):
        """power = light on a wall x inches x inches"""
        for kind, k, want in (
                ("source", {"intensity": 255, "falloff": {"quadratic": 1}}, 1.0),                    # 255 is full light, given for 100 units away
                ("source", {"intensity": 2, "falloff": {"constant": 1}}, 2e4),                       # small numbers are not out of 255
                ("raven", {"intensity": 300}, 300 * 7500 / 255),
                ("unreal4", {"intensity": 625, "color": [1, 1, 1]}, 39.3701 ** 2 / math.pi),         # 625 of its units are one candela
                ("zero", {"intensity": 2, "radius": 300}, 2 * .5 * 100 ** 2),                        # half of it at a third of the way
                ("other", {"intensity": 1.5}, 1.5e4)):
            self.assertAlmostEqual(one(kind, "point", **k)["power"] / want, 1, 4, (kind, k))

    def test_colour_and_reach(self):
        r = one("zero", "point", color=[.5, .25, 0], intensity=1, radius=300)
        self.assertEqual(r["colour"], [1, .5, 0])
        self.assertAlmostEqual(r["power"], .5 * .5 * 100 ** 2)   # how strong the colour is belongs to the light
        self.assertEqual(r["range"], 300)
        self.assertAlmostEqual(one("other", "point", intensity=1)["range"], math.sqrt(1e4 / .004))
        self.assertEqual([one("other", "point", intensity=i)["range"] for i in (1e9, 1e-3)], [6000, 120])

    def test_a_spot_needs_a_cone_and_a_way(self):
        cone = {"outer": 40, "inner": 60}
        r = one("zero", "spot", direction=[0, 0, -2], cone_half_angle_deg=cone)
        self.assertEqual((r["type"], r["way"]), ("spot", [0, 0, -1]))
        self.assertAlmostEqual(math.degrees(r["outer"]), 40)
        self.assertLess(r["inner"], r["outer"])                  # else the build divides by nothing
        self.assertEqual(one("zero", "spot", direction=[0, 0, -2])["type"], "point")
        self.assertEqual(one("zero", "spot", cone_half_angle_deg=cone)["type"], "point")

    def test_the_sun_shines_away_from_itself(self):
        r = air.lamps(level("zero", sun=known(to_sun=[0, 0, 5], intensity=2, color=[1, 1, 1])))
        self.assertEqual([(q["type"], q["way"]) for q in r], [("directional", [0, 0, -1])])
        self.assertAlmostEqual(r[0]["power"], 3.0)
        self.assertAlmostEqual(air.lamps(level("unreal4", sun=known(to_sun=[0, 0, 5])))[0]["power"], 1.0, 2)
        self.assertEqual(air.lamps(level("x", ("directional", {"to_light": [0, 3, 0]})))[0]["way"], [0, -1, 0])

    def test_what_can_not_be_a_lamp_is_none(self):
        rows = [("point", {"intensity": 1}), ("point", {"position": [0, 0, 0], "intensity": 0}), ("point", {"position": [0, 0, 0], "intensity": -3}),
                ("point", {"position": [0, 0, float("nan")], "intensity": 1}), ("directional", {"intensity": 1}), ("point", {"position": "high", "intensity": 1})]
        self.assertEqual(air.lamps(level("zero", *rows)), [])
        self.assertEqual(air.lamps({}), [])

    def test_rooms(self):
        rows = [{"classname": "room", "ambient": "31", "origin": "1 2 3"}, {"classname": "room", "ambient": 0, "origin": [4, 5, 6]}, {"classname": "room", "origin": "1 2 3"}, {"classname": "door", "ambient": 9}, "x"]
        self.assertEqual(air.rooms(rows), [[1, 2, 3, 1.0], [4, 5, 6, 0.0]])
        self.assertEqual(air.rooms(None), [])


class IntoTheMap(Folder):
    def test_a_lamp_looks_where_it_should(self):
        for way in ([0, 0, 1], [0, 0, -1], [1, 0, 0], [-.6, .8, 0], [.1, .2, -.97]):
            m = np.array(air.turned(way), float).reshape(3, 4)[:, :3]
            np.testing.assert_allclose(m[2], np.array(way) / np.linalg.norm(way), atol=1e-9)
            np.testing.assert_allclose(m @ m.T, np.eye(3), atol=1e-9)
            self.assertAlmostEqual(np.linalg.det(m), 1)

    def test_the_build_reads_the_same_lamps(self):
        doc = Glb().doc
        rows = air.lamps(level("zero", ("point", {"position": [10, 20, 30], "intensity": 1, "radius": 90}), ("spot", {"position": [0, 0, 200], "direction": [0, 0, -1], "intensity": 1, "radius": 400,
                                                                                                                     "cone_half_angle_deg": {"outer": 45, "inner": 30}})))
        self.assertEqual(air.put(doc, rows), 2)
        self.assertEqual([(n["name"], d["type"]) for n, d in air.lights_of(doc)], [("light_0", "point"), ("light_1", "spot")])
        got = BUILD.lamps(types.SimpleNamespace(j=json.loads(json.dumps(doc))), np.full(3, -500.0), np.full(3, 500.0))
        np.testing.assert_allclose(got[:, :3], [[10, 20, 30], [0, 0, 200]])
        np.testing.assert_allclose(got[:, 9], [90, 400])
        np.testing.assert_allclose(got[1, 10:], [math.cos(math.radians(30)), math.cos(math.radians(45))], atol=1e-6)
        floor, up = np.array([[0, 0, 0], [500, 0, 0]], np.float32), np.array([[0, 0, 1], [0, 0, 1]], np.float32)
        free = types.SimpleNamespace(free=lambda o, d, far: np.ones(len(o), bool))
        light = BUILD.direct(free, floor, up, got[1:])
        self.assertGreater(light[0].max(), 0)                    # the floor under the spot is lit, the floor beside its cone is not
        self.assertEqual(light[1].max(), 0)
        self.assertEqual(air.put(doc, []), 0)


def picture_cube(path, colours):
    """a cube .dds of plain sides (BC1), in the order of Direct3D: +X -X +Y -Y +Z -Z"""
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<7I", head, 4, 124, 0x1007, 4, 4, 8, 0, 1)
    struct.pack_into("<2I4s", head, 76, 32, 4, b"DXT1")
    struct.pack_into("<2I", head, 108, 0x1008, 0xFE00)
    sides = b""
    for r, g, b in colours:
        c = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
        sides += struct.pack("<2HI", c, c, 0)
    with open(path, "wb") as f:
        f.write(bytes(head) + sides)


class Sky(Folder):
    def near(self, got, want):
        self.assertLessEqual(max(abs(a - b) for a, b in zip(got, want)), 9, (got, want))

    def test_a_cube(self):
        p = self.path("lighting", "sky.dds")
        picture_cube(p, (RED, GREEN, BLUE, YELLOW, WHITE, BLACK))
        light = dict(level("unreal4", skybox=known(texture="lighting/sky.dds")), _folder=self.d)
        pic, said = air.named(light, 256)
        self.assertEqual(pic.shape, (64, 256, 3))
        for side, colour in (("+X", RED), ("-X", GREEN), ("+Y", BLUE), ("-Y", YELLOW)):
            self.near(seen(pic, side), colour)
        self.near([255 * v for v in pic[0].mean(0)], WHITE)
        self.assertIn("sky.dds", said)
        with open(p, "ab") as f:                                 # a file of another length is not read as something it is not
            f.write(b"1234")
        self.assertIsNone(air.named(light, 256))

    def test_only_a_picture_that_goes_round_is_taken_as_one(self):
        light = dict(level("x", skybox=known(texture="lighting/a.png")), _folder=self.d)
        self.assertIsNone(air.named(light))                      # not there
        self.plain(BLUE, "lighting", "a.png", size=(64, 64))
        self.assertIsNone(air.named(light))
        self.plain(BLUE, "lighting", "a.png", size=(64, 32))
        self.near(seen(air.named(light, 128)[0], "-X"), BLUE)

    def test_six_sides(self):
        for s, c in (("rt", RED), ("lf", GREEN), ("bk", BLUE), ("ft", YELLOW)):
            self.plain(c, "s", s + ".png")
        s = os.path.join(self.d, "s")
        for half in (False, True):                               # without and with a picture for straight up
            pic, _said = air.six(s, 256)
            for side, colour in (("+X", RED), ("-X", GREEN), ("+Y", BLUE), ("-Y", YELLOW)):
                self.near(seen(pic, side), colour)
            self.near([255 * v for v in pic[0].mean(0)], WHITE if half else (100, 100, 50))      # without one the sides go on to the top: no black hole there
            self.plain(WHITE, "s", "up.png")
        os.remove(os.path.join(s, "rt.png"))
        self.assertIsNone(air.six(s, 256))

    def dome(self, techset="wc_sky", hole=False):
        """a box of sky with another colour on each side"""
        g, a = Glb(), 1000.0
        corners = {"xp": [(a, -a, -a), (a, a, -a), (a, a, a), (a, -a, a)], "xn": [(-a, a, -a), (-a, -a, -a), (-a, -a, a), (-a, a, a)], "yp": [(a, a, -a), (-a, a, -a), (-a, a, a), (a, a, a)],
                   "yn": [(-a, -a, -a), (a, -a, -a), (a, -a, a), (-a, -a, a)], "up": [(-a, -a, a), (a, -a, a), (a, a, a), (-a, a, a)]}
        rows = []
        for (n, q), c in zip(corners.items(), (RED, GREEN, BLUE, YELLOW, WHITE)):
            if hole and n not in ("xp",):
                continue
            g.quad("sky_" + n, n, q)
            self.plain(c, "textures", n + ".png")
            rows.append({"name": n, "techset": techset, "albedo": {"path": "../textures/%s.png" % n}})
        g.quad("world/floor", "stone", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
        g.save(self.path("geometry", "scene.glb"))
        with open(self.path("geometry", "scene.materials.json"), "w") as f:
            json.dump({"materials": rows}, f)

    def test_the_dome_of_a_call_of_duty_map(self):
        self.dome()
        pic, said = air.dome(self.d, 256)
        for side, colour in (("+X", RED), ("-X", GREEN), ("+Y", BLUE), ("-Y", YELLOW)):
            self.near(seen(pic, side), colour)
        self.near([255 * v for v in pic[0].mean(0)], WHITE)
        self.assertNotIn("stone", said)
        self.dome("wc_sky_cubemap")                              # its picture is not laid on by the corners: painted instead of wrong
        self.assertIsNone(air.dome(self.d, 256))
        self.dome(hole=True)                                     # one side alone is no sky
        self.assertIsNone(air.dome(self.d, 256))

    def test_painted_in_the_colours_of_the_level(self):
        pic, said = air.painted(level("zero", fog=known(color=[1, 0, 0]), sun=known(to_sun=[0, 1, 1], color=[1, 1, 1])), 512)
        self.assertGreater(pic[-1, 0, 0], .9)                    # the horizon has the colour of the fog
        self.assertLess(pic[-1, 0, 1], .1)
        y, x = np.unravel_index(pic.sum(2).argmax(), pic.shape[:2])
        self.assertLess(abs(y - 64), 4)                          # the sun stands half-way up, over +Y
        self.assertLess(abs(x - 384), 4)
        self.assertIn("fog", said)
        self.assertIn("none in the source", air.painted(None, 64)[1])

    def test_a_picture_that_can_not_be_read_is_no_end(self):
        with open(self.path("lighting", "sky.png"), "w") as f:
            f.write("no picture")
        light = dict(level("x", skybox=known(texture="lighting/sky.png")), _folder=self.d)
        os.makedirs(self.path("geometry", "x"))
        pic, said, own = air.sky(self.d, light, os.path.join(self.d, "none"), 64)
        self.assertEqual((pic.shape, own), ((16, 64, 3), False))
        self.assertIn("plain", said)

    def test_the_whole_picture(self):
        p = air.save_sky(self.path("sky", "skybox_x.png"), np.full((16, 64, 3), .5, np.float32))
        with Image.open(p) as im:
            a = np.asarray(im)
        self.assertEqual(a.shape, (32, 64, 3))
        self.assertEqual(a[3, 3, 0], 128)
        self.assertGreater(a[16, 0, 0], a[31, 0, 0])             # darker and darker below the horizon


class Whole(Folder):
    def made(self, own_lamp=False):
        g = Glb()
        g.quad("world/floor", "stone", [(0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0)])
        if own_lamp:
            air.put(g.doc, [{"type": "point", "at": [0, 0, 50], "way": None, "colour": [1, 1, 1], "power": 5.0, "range": 99, "name": "its own"}])
        home = os.path.join(self.d, "playable", "zm_bw_x")
        g.save(self.path("playable", "zm_bw_x", "geometry", "scene.glb"))
        with open(os.path.join(home, "geometry", "scene.materials.json"), "w") as f:
            json.dump({"materials": []}, f)
        with open(self.path("lighting.json"), "w") as f:
            json.dump(level("zero", ("point", {"position": [5, 5, 50], "intensity": 1, "radius": 90})), f)
        return home, self.path("geometry", "x.glb")

    def test_lamps_and_sky_of_the_export(self):
        home, source = self.made()
        rooms = [{"classname": "room", "ambient": 15.5, "origin": "0 0 0"}]
        out = air.into(home, "zm_bw_x", source, rooms, log=lambda *a: None)
        self.assertEqual((out["lamps"], out["rooms"], out["sky_is_the_games_own"]), (1, 1, False))
        doc, _buf = Z.read_glb(os.path.join(home, "geometry", "scene.glb"))
        self.assertEqual([n["matrix"][12:15] for n, _d in air.lights_of(doc)], [[5, 5, 50]])
        with open(os.path.join(home, "lighting.json")) as f:
            kept = json.load(f)
        self.assertEqual(kept["rooms"], [[0, 0, 0, .5]])
        self.assertFalse([k for k in kept if k.startswith("_")])
        self.assertTrue(os.path.isfile(os.path.join(home, *out["sky"].split("/"))))

    def test_its_own_lamps_stay(self):
        home, source = self.made(own_lamp=True)
        out = air.into(home, "zm_bw_x", source, log=lambda *a: None)
        self.assertEqual((out["lamps"], out["lamps_from"]), (1, "the map's own lamps"))
        doc, _buf = Z.read_glb(os.path.join(home, "geometry", "scene.glb"))
        self.assertEqual(air.lights_of(doc)[0][1]["extras"]["source"], "its own")


if __name__ == "__main__":
    unittest.main()
