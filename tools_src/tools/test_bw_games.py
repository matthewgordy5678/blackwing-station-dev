"""Toontown: Corporate Clash and Halo in front of the shared map pipeline. Self-made samples only: nothing here says anything about the real maps"""
import json
import os
import tempfile
import unittest

import numpy as np

from bw_port import PortError, halo, maps, model as M, samples, schema as S, ttcc
from bw_port import assets as A

HOLD = "F:/Blackwing_Backups/holding"
ROOT = tempfile.mkdtemp(prefix="bw_games_", dir=HOLD if os.path.isdir(HOLD) else None)
QUIET = lambda *a: None
PANDA = os.environ.get("BW_PANDA_PYTHON")


def tower(folder):
    """a hall of two floors in Halo units (Y up, 1 unit = 10 feet), a glass floor with the kit's mark, a grate, a trigger box and a portal"""
    g = samples.Gltf()
    ground, wall = g.material("forerunner_metal", (.4, .45, .5), full=False), g.material("ballast_wall", (.5, .5, .52), full=False)
    plain = g.material("+portal", (1, 0, 0), full=False)
    glass, grate, liar = (g.material(n, (.5, .7, .8), full=False) for n in ("bridge_glass#", "floor_grate", "window_frame"))
    from PIL import Image
    y, x = np.mgrid[0:64, 0:64]
    for n, a in (("bridge_glass#_col.png", np.full((64, 64), 110)), ("floor_grate_col.png", np.where((x // 8 + y // 8) % 2, 255, 0))):
        g.pics[n] = Image.fromarray(np.dstack([np.full((64, 64), 150)] * 3 + [a]).astype(np.uint8), "RGBA")
    put = lambda lo, hi: ((lo[0], lo[2], -lo[1]), (hi[0], hi[2], -hi[1]))
    W, L, H = 24, 18, 2.4
    rows = [put((0, 0, 0), (W, .1, H)), put((0, L - .1, 0), (W, L, H)), put((0, 0, 0), (.1, L, H)), put((W - .1, 0, 0), (W, L, H)), put((12, 0, 0), (12.1, 7, H)), put((12, 8.4, 0), (12.1, L, H))]
    for name, mat, q in (("floor", ground, [put((0, 0, -.2), (W, L, 0))]), ("walls", wall, rows), ("glass_bridge", glass, [put((4, 4, 1), (9, 5.5, 1.05))]), ("vent", grate, [put((15, 4, 1), (17, 6, 1.02))]),
                         ("frame", liar, [put((20, 4, 0), (20.4, 4.4, .4))]), ("sector", plain, [put((11, 0, 0), (11.05, L, H))]), ("trigger_volume_kill", ground, [put((2, 2, -3), (20, 16, -2))]), ("ctf_flag_stand", ground, [put((2, 2, 0), (2.3, 2.3, .2))])):
        g.node(name, None, mesh=g.mesh(name, *samples.boxes(q), mat))
    return g.write(folder, "sample_tower")


class Halo(unittest.TestCase):
    def test_words(self):
        for n in ("+portal", "$fog", "trigger_volume_kill", "ctf_flag_stand", "weapon_pad_3", "spawn_point_01", "ball_spawn", "netgame_flag"):
            self.assertTrue(halo.DROP.search(n), n)
        for n in ("ballast_wall", "forerunner_metal", "hillside_rock", "center_bridge", "footballer", "metal#", "lockout_wall", "portalis_rock"):
            self.assertFalse(halo.DROP.search(n), n)

    def test_no_files(self):
        d = tempfile.mkdtemp(dir=ROOT)
        with self.assertRaisesRegex(PortError, "no exported Halo level"):
            halo.ready(d)
        with self.assertRaisesRegex(PortError, "Export the level first"):
            halo.ready(os.path.join(d, "lockout.gltf"))

    def test_a_tower_goes_through(self):
        out = os.path.join(ROOT, "tower")
        r = maps.port(tower(os.path.join(ROOT, "tower_in")), out, adapter="halo", registry=os.path.join(out, "host_map_registry.json"), log=QUIET)
        self.assertEqual(r["result"], "PASS", r["problems"])
        m = r["data"]
        lo, hi = (np.array(m["geometry"]["bounds"][k]) for k in ("mins", "maxs"))
        self.assertTrue(np.allclose((hi - lo)[:2], (24 * 120, 18 * 120), atol=2), hi - lo)
        self.assertGreater(lo[2], -60)                           # the kill box under the floor is gone
        have = {t["source"] for t in m["textures"]}
        self.assertIn("ballast_wall", have)
        self.assertNotIn("+portal", have)
        said = {(f["code"], f["where"]): f["text"] for f in m["flags"]}
        self.assertIn("glass", said["see_through", "bridge_glass#"])
        self.assertIn("cut out", said["see_through", "floor_grate"])
        self.assertIn("stays solid", said["see_through", "window_frame"])
        self.assertTrue(any(c == "units_assumed" for c, _w in said))
        self.assertTrue(any(c == "helpers_left_out" for c, _w in said))
        rows = {t["source"]: t["slots"]["albedo"]["format"] for t in m["textures"]}
        self.assertEqual((rows["bridge_glass#"], rows["ballast_wall"]), ("BC3", "BC1"))
        self.assertEqual(r["slot"]["host_map_id"], "zm_bw_sample_tower")

    def test_nothing_left(self):
        d = {"meshes": [{"name": "trigger_volume", "m": "x"}], "materials": {}}
        with self.assertRaisesRegex(PortError, "nothing is left"):
            maps._special(d, {"drop": halo.DROP}, "k")


class Toontown(unittest.TestCase):
    def places(self):
        """a playground with one tunnel to a street that lies turned and far away, and a street that leads back"""
        q = lambda a, n, x, y, h: {"area": a, "kind": "prop", "name": n, "code": "", "at": [x, y, 0.0], "heading": h}
        return [q("tt_2000", "linktunnel_tt_2226_DNARoot", 100, 0, 90), q("tt_2200", "linktunnel_tt_2000_DNARoot", -75, 115, -90), q("tt_2200", "linktunnel_mm_4101_DNARoot", -580, -30, -180),
                q("mm_4100", "linktunnel_tt_2201_DNARoot", 0, 0, 0), q("dd_1000", "linktunnel_dd_1101_DNARoot", 5, 5, 0)]

    def test_mouth_to_mouth(self):
        p = self.places()
        at, tubes, shut = ttcc.stitch(p, ["tt_2000", "tt_2200", "mm_4100", "dd_1000"])
        self.assertEqual((sorted(at), len(tubes), shut), (["mm_4100", "tt_2000", "tt_2200"], 2, []))
        go = lambda a, v: at[a][0] @ np.array(v, float) + at[a][1]
        for t, (a, v), (b, w) in zip(tubes, (("tt_2000", (100, 0, 0)), ("tt_2200", (-580, -30, 0))), (("tt_2200", (-75, 115, 0)), ("mm_4100", (0, 0, 0)))):
            self.assertEqual(t["between"], [a, b])
            self.assertTrue(np.allclose(go(a, v), t["a"]) and np.allclose(go(b, w), t["b"]))
            self.assertAlmostEqual(float(np.linalg.norm(np.array(t["b"]) - t["a"])), ttcc.GAP)
        away = lambda a, h: at[a][0] @ ttcc.turn(h) @ np.array([0, 1, 0])
        self.assertTrue(np.allclose(away("tt_2200", -90), -away("tt_2000", 90)))      # one looks in, the other out

    def test_two_models_that_look_different_ways(self):
        """the tunnel of a playground opens to the front of its model, that of a street to the back: the middle of the model tells it"""
        q = self.places()[:2]
        q[0].update(front=[100.0, 5.0, 0.0], out=[-.9, .3])      # heading 90: its own front would look to -x
        q[1].update(front=[-75.0, 115.0, 0.0], out=[-1.0, .1])
        at, tubes, _shut = ttcc.stitch(q, ["tt_2000", "tt_2200"])
        d = np.array(tubes[0]["b"]) - tubes[0]["a"]
        self.assertTrue(np.allclose(d, (ttcc.GAP, 0, 0)))        # behind the mouth, away from the playground
        self.assertTrue(np.allclose(at["tt_2200"][0] @ np.array([-1, 0, 0]), (1, 0, 0)))

    def test_nothing_stands_in_anything(self):
        """a street that turns back over the playground is pushed away until it fits; a loop that does not close stays shut"""
        p = self.places()[:2]
        box = lambda x0, y0, x1, y1: [(x, y) for x in range(x0, x1) for y in range(y0, y1)]
        long = {"tt_2000": box(-10, -10, 10, 10), "tt_2200": box(-60, 11, -7, 30)}
        at, tubes, _s = ttcc.stitch(p, ["tt_2000", "tt_2200"], long)
        self.assertGreater(float(np.linalg.norm(np.array(tubes[0]["b"]) - tubes[0]["a"])), ttcc.GAP - 1)
        c = lambda n: {tuple(q) for q in ttcc.squares(np.array([(x + .5, y + .5, 0) for x, y in long[n]]) * ttcc.CELL @ at[n][0].T + at[n][1]).tolist()}
        self.assertFalse(c("tt_2000") & c("tt_2200"))
        loop = p + [self.places()[2], self.places()[3], dict(self.places()[0], name="linktunnel_mm_4120_DNARoot", at=[0.0, 900.0, 0.0]), dict(self.places()[3], name="linktunnel_tt_2000_DNARoot", at=[50.0, 50.0, 0.0])]
        at, tubes, shut = ttcc.stitch(loop, ["tt_2000", "tt_2200", "mm_4100"])
        self.assertEqual((len(at), len(tubes), len(shut)), (3, 2, 1))

    def test_no_game(self):
        with self.assertRaisesRegex(PortError, "Start its launcher"):
            ttcc.resources(tempfile.mkdtemp(dir=ROOT))

    @unittest.skipUnless(PANDA, "BW_PANDA_PYTHON is not set")
    def test_archives(self):
        """an open archive is unpacked, one with a password stops, a name that leads out stops"""
        make = "import sys\nfrom panda3d.core import *\nm = Multifile()\nm.openWrite(Filename.fromOsSpecific(sys.argv[1]))\nif sys.argv[3] == 'lock':\n    m.setEncryptionFlag(True)\n    m.setEncryptionPassword('x')\ns = StringStream(b'group \"a\" [ ]')\nm.addSubfile(sys.argv[2], s, 0)\nm.flush()\nm.close()\n"
        import subprocess
        for how, name, ok in (("open", "phase_4/dna/toontown_central_sz.dna", True), ("lock", "phase_4/dna/toontown_central_sz.dna", False), ("open", "../../out.dna", False)):
            d = tempfile.mkdtemp(dir=ROOT)
            res, out = os.path.join(d, "resources"), os.path.join(d, "out")
            os.makedirs(res)
            subprocess.run([PANDA, "-I", "-c", make, os.path.join(res, "phase_4_dna.mf"), name, how], check=True)
            if ok:
                ttcc.extract(out, res, QUIET)
                self.assertEqual(list(ttcc.layouts(out)), ["tt_2000"])
            else:
                with self.assertRaisesRegex(PortError, "password|leads out"):
                    ttcc.extract(out, res, QUIET)
                self.assertFalse(os.path.exists(os.path.join(d, "out.dna")) or os.path.exists(os.path.join(ROOT, "out.dna")))

    def test_words_of_the_layout(self):
        from bw_port import panda_read as R
        r = R.parse('store_suit_point [ 6, STREET_POINT, -130 -155 -0.5 ]\n// a note\ngroup "a b" [\n prop "x" [ code [ "c" ] pos [ 1 2 -3 ] sign [ baseline [ text [ letters [ "[" ] ] ] ] ] ]')
        self.assertEqual([w for w, _n, _b in R.kids(r)], ["store_suit_point", "group"])
        p = R.kids(R.kids(r, "group")[0][2], "prop")[0]
        self.assertEqual((p[1], R.nums(p[2], "pos", ()), R.one(p[2], "code")), (["x"], [1.0, 2.0, -3.0], ["c"]))

    def baked(self, rows=(), clip=()):
        """the part of panda_read.py that only counts, without Panda3D. rows: [(area, material, triangles)]"""
        import collections
        from bw_port import panda_read as R
        b = R.Bake.__new__(R.Bake)
        b.count, b.clip = collections.Counter(), [np.array(c, float).reshape(-1, 3) for c in clip]
        b.material, b.tube_picture = lambda p, *a: p, lambda p: (p,)
        b.rows = {(a, m): [(np.array(t, float).reshape(-1, 3), np.tile([0, 0, 1.0], (3 * len(t), 1)), np.zeros((3 * len(t), 2)))] for a, m, t in rows}
        return R, b

    @staticmethod
    def quad(a, b, c, d):
        return [[a, b, c], [a, c, d]]

    @staticmethod
    def hits(b, a, z):
        """how many triangles, seen or not, a line meets"""
        a, z, n = np.array(a, float), np.array(z, float), 0
        for t in np.concatenate([p[0] for q in b.rows.values() for p in q] + b.clip).reshape(-1, 3, 3):
            m = np.array([z - a, t[0] - t[1], t[0] - t[2]]).T
            if abs(np.linalg.det(m)) > 1e-9:
                s, u, v = np.linalg.solve(m, t[0] - a)
                n += 0 <= s <= 1 and u >= 0 and v >= 0 and u + v <= 1
        return n

    def test_the_way_through_a_tunnel_is_free(self):
        wall = lambda x: self.quad((x, -40, -5), (x, 40, -5), (x, 40, 40), (x, -40, 40))
        R, b = self.baked([("a", "stone", wall(20) + wall(50))], [wall(35)])
        way = [((-5, y, h), (75, y, h)) for y in (-9, 0, 9) for h in (.5, 5, 10)]
        self.assertTrue(all(self.hits(b, *w) == 3 for w in way))
        b.tidy([{"a": [0, 0, 0], "b": [70, 0, 0]}], {})
        self.assertEqual([self.hits(b, *w) for w in way], [0] * 9)
        for w in (((-5, 15, 5), (75, 15, 5)), ((-5, 0, 15), (75, 0, 15))):      # beside and above it the walls still stand
            self.assertEqual(self.hits(b, *w), 3)
        for x in range(2, 70, 7):                                # the new way has a floor, a roof and two walls all along
            self.assertEqual([self.hits(b, (x + .3, .2, 5), e) for e in ((x + .3, .2, -2), (x + .3, .2, 12), (x + .3, 12, 5.1), (x + .3, -12, 5.1))], [1] * 4)

    def test_scenery_makes_room(self):
        """the meadow of one area ends where the street of another one lies, its own floor stays"""
        R, b = self.baked([("a", "grass", self.quad((-300, -300, 0), (300, -300, 0), (300, 300, 0), (-300, 300, 0)))])
        cells = lambda x0, x1: [(x, y) for x in range(x0, x1) for y in range(-3, 3)]
        b.tidy([], {"a": cells(-5, 5), "b": cells(15, 25)})
        under = lambda x: self.hits(b, (x + .3, 1.7, 5), (x + .3, 1.7, -5))
        self.assertEqual([under(x) for x in (0, 40, 180, 200, 220, 280)], [1, 1, 0, 0, 0, 1])

    def test_the_shore_is_closed(self):
        R, b = self.baked([("a", "lake_water_1_glass", self.quad((0, 0, 0), (50, 0, 0), (50, 30, 0), (0, 30, 0))), ("a", "aa_waterfall", self.quad((0, 90, 0), (50, 90, 0), (50, 99, 0), (0, 99, 0)))])
        b.shores()
        self.assertEqual(b.count["edges of water closed, unseen"], 4)
        self.assertEqual(self.hits(b, (20.3, 11.7, .5), (20.3, 11.7, -5.5)), 6)      # the surface and five below it
        c = np.concatenate(b.clip)
        self.assertTrue(np.allclose(c.min(0)[:2], -R.RIM) and np.allclose(c.max(0)[:2], (50 + R.RIM, 30 + R.RIM)))


if __name__ == "__main__":
    unittest.main()
