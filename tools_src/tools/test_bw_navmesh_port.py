"""bw_port/navmesh.py on small rooms whose answer is known. Needs numpy only"""
import json, math, os, sys, tempfile, types, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from bw_port import PortError, navmesh as N, schema as S, solid

quiet = lambda *a: None                                          # noqa: E731


def box(x0, y0, z0, x1, y1, z1):
    return [float(q) for q in (x0, y0, z0, x1, y1, z1)]


def coll(boxes, hulls=(), movers=()):
    return {"boxes": boxes, "hulls": [np.asarray(h, float).tolist() for h in hulls], "movers": [{"model": m, "boxes": b, "hulls": []} for m, b in movers]}


def ramp(x0, x1, y0, y1, h):
    """a wedge that rises from 0 to h between x0 and x1"""
    n = np.array([-h, 0, x1 - x0], float)
    n /= np.linalg.norm(n)
    return [[*n, float(n @ (x0, 0, 0))], [0, 0, -1, 16], [1, 0, 0, x1], [-1, 0, 0, -x0], [0, 1, 0, y1], [0, -1, 0, -y0]]


FLOOR = box(0, 0, -16, 1024, 512, 0)
WALL = [box(504, 0, 0, 520, 200, 128), box(504, 312, 0, 520, 512, 128)]       # a wall with a hole of 112


def net(c, **k):
    n = N.build(c, k.pop("nav", None), k.pop("ents", None), k.pop("agent", None), k.pop("cell", 8), quiet)
    return n


class Shapes(unittest.TestCase):
    def test_bounds_like_solid(self):
        r = np.random.default_rng(3)
        H = [ramp(0, 256, 0, 128, 96)]
        for _k in range(40):
            q = r.normal(size=(int(r.integers(6, 14)), 3))
            q /= np.linalg.norm(q, axis=1)[:, None]
            H.append(np.c_[np.r_[q, solid.DIRS[::3]], np.r_[r.uniform(20, 60, len(q)), np.full(len(solid.DIRS[::3]), 90.0)]])
        H = [np.asarray(h, float) for h in H]
        for h, b in zip(H, N.bounds_of(H)):
            w = solid.corners(h)
            if w is not None:
                self.assertTrue((b[:3] <= w[:3] + .1).all() and (b[3:] >= w[3:] - .1).all(), (b, w))

    def test_a_body_without_inside(self):
        self.assertTrue(np.isnan(N.bounds_of([np.array([[1, 0, 0, 0], [-1, 0, 0, -8], [0, 1, 0, 4], [0, -1, 0, 4], [0, 0, 1, 4], [0, 0, -1, 4.0]])])).all())

    def test_merge(self):
        c, f, t, ok = N.merge([(np.array([5, 5, 5, 9]), np.array([0, 8, 100, 0.]), np.array([8, 20, 110, 4.]), np.array([True, True, False, True]))])
        self.assertEqual((c.tolist(), f.tolist(), t.tolist(), ok.tolist()), ([5, 5, 9], [20, 110, 4], [100, N.BIG, N.BIG], [True, False, True]))


class Nets(unittest.TestCase):
    def whole(self, n):
        self.assertEqual((n.made["lost"], n.made["double"], n.made["slits"]), (0, 0, 0))
        for p in n.polys:
            self.assertTrue(3 <= len(p) <= 6)
            q = [n.corners[c] for c in p]
            self.assertTrue(all(N._area2(q[i - 2], q[i - 1], q[i]) > 0 for i in range(len(q))))

    def test_one_floor(self):
        n = net(coll([FLOOR]))
        self.whole(n)
        area = sum(sum(N._area2(n.corners[p[0]], n.corners[a], n.corners[b]) for a, b in zip(p[1:], p[2:])) for p in n.polys) / 2
        self.assertAlmostEqual(area, (1024 - 32) * (512 - 32), delta=.03 * area)
        self.assertEqual((n.corners[:, 2].min(), n.corners[:, 2].max(), len(set(n.nodes))), (0, 0, 1))
        lo, hi = n.corners.min(0), n.corners.max(0)
        self.assertTrue(lo[0] >= 8 and lo[1] >= 8 and hi[0] <= 1016 and hi[1] <= 504)       # his middle stays inside of every edge

    def test_a_pillar_and_a_low_roof(self):
        n = net(coll([FLOOR, box(300, 200, 0, 400, 300, 200), box(700, 0, 60, 900, 512, 80)]))
        self.whole(n)
        self.assertEqual(N.snap(n, (350, 250, 0), 20, 40), -1)
        self.assertEqual(N.snap(n, (800, 250, 0), 40, 40), -1)            # 60 is too low to stand under
        self.assertEqual(len(set(n.nodes)), 4)                            # left, right, on the pillar and on the roof

    def test_ramp_and_stairs(self):
        up = box(512, 0, 80, 1024, 512, 96)
        for how in ([], [box(256 + 16 * k, 0, 0, 256 + 16 * k + 16, 512, 16 * (k + 1) * 6 / 16) for k in range(16)]):
            c = coll([box(0, 0, -16, 512, 512, 0), up, *how], [] if how else [ramp(256, 512, 0, 512, 96)])
            n = net(c)
            self.whole(n)
            a, b = N.snap(n, (60, 256, 0)), N.snap(n, (900, 256, 96))
            self.assertTrue(a >= 0 and b >= 0 and n.nodes[a] == n.nodes[b])

    def test_a_steep_ramp_is_no_way(self):
        n = net(coll([box(0, 0, -16, 512, 512, 0), box(512, 0, 300, 1024, 512, 316)], [ramp(384, 512, 0, 512, 316)]))
        a, b = N.snap(n, (60, 256, 0)), N.snap(n, (900, 256, 316))
        self.assertTrue(a >= 0 and b >= 0 and n.nodes[a] != n.nodes[b])

    def test_a_kerb_is_no_wall_but_a_ledge_is(self):
        """a bevel too steep to stand on: up to one step high one goes over it, also close to it; higher than a step it stays a wall"""
        for h, one in ((12, True), (40, False)):
            n = net(coll([box(0, 0, -16, 512, 512, 0), box(520, 0, h - 16, 1024, 512, h)], [ramp(504, 520, 0, 512, h * 1.6)] if h > 12 else [ramp(512, 520, 0, 512, h)]), cell=4)
            self.whole(n)
            a, b = N.snap(n, (60, 256, 0)), N.snap(n, (900, 256, h))
            self.assertEqual(a >= 0 and b >= 0 and n.nodes[a] == n.nodes[b], one, h)
            self.assertEqual(N.snap(n, (508, 256, 0), 4, 14) >= 0, one, h)            # his middle right before it

    def test_a_low_rail_stays_a_wall(self):
        """thin and steep on both sides, higher than a step: no kerb"""
        n = net(coll([FLOOR, box(508, 0, 0, 516, 512, 30)]), cell=4)
        self.whole(n)
        a, b = N.snap(n, (60, 256, 0)), N.snap(n, (900, 256, 0))
        self.assertNotEqual(n.nodes[a], n.nodes[b])

    def test_two_floors_over_each_other(self):
        n = net(coll([FLOOR, box(0, 0, 150, 1024, 512, 160)]))
        self.whole(n)
        self.assertEqual(len(set(n.nodes)), 2)
        self.assertEqual(sorted(set(n.corners[:, 2].tolist())), [0, 160])

    def test_a_ring_has_no_hole_in_a_region(self):
        r = np.random.default_rng(5)
        B = [FLOOR] + [box(x, y, 0, x + s, y + s, 100) for x, y, s in zip(r.integers(40, 960, 40), r.integers(40, 440, 40), r.integers(8, 60, 40))]
        n = net(coll(B), cell=4)
        self.whole(n)
        for b in B[1:]:
            self.assertEqual(N.snap(n, ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, 0), 6, 20), -1)

    def test_measures_are_asked(self):
        for bad in ({"radius": 0}, {"slope": 90}, {"height": -5}):
            self.assertRaises(PortError, net, coll([FLOOR]), agent=bad)
        self.assertRaises(PortError, net, coll([FLOOR]), cell=5)
        self.assertRaises(PortError, net, coll([]))
        self.assertRaises(PortError, net, coll([box(0, 0, 0, 10, 10, 10)]))
        self.assertEqual(len(set(net(coll([FLOOR, *WALL]), agent={"radius": 60}).nodes)), 2)      # too wide for the hole


def door_map():
    c = coll([FLOOR, *WALL], movers=[("*1", [box(504, 200, 0, 520, 312, 128)])])
    E = [{"id": "p", "role": "spawn_player", "origin": [100, 256, 8]},
         {"id": "d", "role": "door", "subtype": "door", "target": "door_1", "blockers": ["b"], "clip_mins": [504, 200, 0], "clip_maxs": [520, 312, 128]},
         {"id": "b", "role": "door", "subtype": "blocker", "model": "*1", "origin": [512, 256, 64], "clip_mins": [504, 200, 0], "clip_maxs": [520, 312, 128]},
         {"id": "s1", "role": "zombie_spawn", "origin": [900, 100, 4], "gameplay": {"zone": "zone_1_zone"}}, {"id": "s2", "role": "zombie_spawn", "origin": [100, 60, 4], "gameplay": {"zone": "start_zone_zone"}}]
    P = [[x + 49., y + 49., 0.] for x in range(0, 960, 96) for y in range(0, 480, 96)]
    return c, E, {"points": P, "zone": ["start_zone" if p[0] < 512 else "zone_1" for p in P], "links": []}


class Doors(unittest.TestCase):
    def test_one_net_for_both_states(self):
        c, E, nav = door_map()
        n, r = N.make(c, nav, E, None, "t", None, 8, quiet)
        self.assertEqual((n.made["lost"], n.made["double"], n.made["slits"]), (0, 0, 0))
        a, b = (int(n.nodes[N.snap(n, p)]) for p in ((100, 256, 0), (900, 256, 0)))
        self.assertIn(b, N.reach(n, [a]))
        self.assertNotIn(b, N.reach(n, [a], {0}))
        self.assertTrue(all(q["ok"] is not False for q in r["rows"]), r["rows"])
        self.assertEqual((r["result"], r["coverage_pct"], r["early_zones"], r["spawners"]["ok"], r["islands"]["count"]), ("PASS", 100.0, [], 2, 0))
        self.assertAlmostEqual(r["doors"][0]["width"], 112, delta=8)
        marks = [m for t in N.read_detour(N.detour(n)) for m in t["marks"]]
        self.assertTrue(marks.count(N.DOOR) and marks.count(N.WALK))

    def test_a_narrow_hole(self):
        c, E, nav = door_map()
        c["boxes"] += [box(504, 200, 0, 520, 244, 128), box(504, 268, 0, 520, 312, 128)]         # 24 is left, a zombie is 30 wide
        _n, r = N.make(c, nav, E, None, "t", None, 4, quiet)
        self.assertEqual((r["result"], r["doors"][0]["state"]), ("FAIL", "closed for zombies"))
        self.assertEqual(r["repair"]["narrow_doors"][0][3], "door_1")
        self.assertEqual([q["state"] for q in r["spawners"]["rows"]], ["dead"])       # the one behind it; the other one reaches all a player reaches
        self.assertEqual([z["zone"] for z in r["zones"] if z["reached_pct"] < 50], ["zone_1"])

    def test_a_spawner_in_a_closed_room(self):
        c, E, nav = door_map()
        c["boxes"] += [box(800, 0, 0, 816, 216, 128), box(800, 200, 0, 1024, 216, 128)]
        _n, r = N.make(c, nav, E, None, "t", None, 8, quiet)
        self.assertEqual([(q["id"], q["state"]) for q in r["spawners"]["rows"]], [("s1", "dead")])
        self.assertEqual((r["islands"]["count"], r["islands"]["rows"][0]["why"], r["islands"]["rows"][0]["zone"]), (1, "no way in", "zone_1"))
        self.assertTrue(r["repair"]["floor_nobody_reaches"])


class Links(unittest.TestCase):
    def kinds(self, c, **k):
        n = net(c, **k)
        N.links(n, k.get("ents"), quiet)
        return n, {q["kind"]: q for q in n.links}

    def test_a_ledge(self):
        for h, kind, both in ((48, "jump up", True), (120, "drop", False)):
            n, q = self.kinds(coll([FLOOR, box(600, 0, 0, 1024, 512, h)]))
            self.assertEqual((set(q), q[kind]["both"], abs(q[kind]["rise"])), ({kind}, both, h))
            a, b = (int(n.nodes[N.snap(n, p)]) for p in ((100, 256, 0), (900, 256, h)))
            self.assertEqual((a in N.reach(n, [b]), b in N.reach(n, [a])), (True, both))

    def test_too_deep(self):
        self.assertEqual(self.kinds(coll([FLOOR, box(600, 0, 0, 1024, 512, 400)]))[1], {})

    def test_over_a_sill_and_through_a_window(self):
        wall = [box(504, 0, 0, 520, 512, 40), box(504, 0, 40, 520, 200, 200), box(504, 312, 40, 520, 512, 200), box(504, 0, 120, 520, 512, 200)]
        n, q = self.kinds(coll([FLOOR, *wall]))
        self.assertEqual((set(q), q["over"]["both"]), ({"over"}, True))
        self.assertTrue(200 <= q["over"]["from"][1] <= 312)
        w = {"role": "window", "origin": [512, 256, 0], "clip_mins": [480, 200, 0], "clip_maxs": [544, 312, 128]}
        self.assertEqual(set(self.kinds(coll([FLOOR, *wall]), ents=[w])[1]), {"window"})
        self.assertEqual(self.kinds(coll([FLOOR, *wall, box(504, 0, 70, 520, 512, 200)]))[1], {})     # 30 of air is too little

    def test_a_gap(self):
        _n, q = self.kinds(coll([box(0, 0, -16, 500, 512, 0), box(560, 0, -16, 1024, 512, 0)]))
        self.assertEqual(set(q), {"gap"})

    def test_cryptids_climb(self):
        c = coll([FLOOR, box(600, 0, 0, 1024, 512, 400)])
        E = [{"id": "h", "role": "other", "classname": "script_struct", "targetname": "alien_spawn_struct", "origin": [100, 100, 0], "gameplay": {"mode": "extinction", "kind": "cryptid_spawn"}}]
        n, q = self.kinds(c, ents=E)
        self.assertEqual(set(q), {"drop", "wall climb"})
        a, b = (int(n.nodes[N.snap(n, p)]) for p in ((100, 256, 0), (900, 256, 400)))
        self.assertIn(b, N.reach(n, [a], who=("zombie", "cryptid")))
        self.assertNotIn(b, N.reach(n, [a]))

    def test_the_climbs_of_the_source(self):
        c = coll([FLOOR, box(600, 0, 0, 1024, 512, 700)])
        E = [{"id": "a", "role": "other", "classname": "node_negotiation_begin", "target": "e", "origin": [560, 256, 4], "kv": {"animscript": "alien_jump"}},
             {"id": "b", "role": "other", "classname": "node_negotiation_end", "targetname": "e", "origin": [640, 256, 704]},
             {"id": "c", "role": "other", "classname": "node_negotiation_begin", "target": "e", "origin": [560, 9000, 4], "kv": {}}]
        n, q = self.kinds(c, ents=E)
        self.assertEqual((set(q), q["source climb"]["rise"], n.told["used"], len(n.told["off"])), ({"source climb"}, 700, 1, 1))


class Files(unittest.TestCase):
    def test_detour(self):
        c, E, nav = door_map()
        c["boxes"].append(box(800, 0, 0, 1024, 200, 48))
        n = net(c, nav=nav, ents=E)
        N.links(n, E, quiet)
        T = N.read_detour(N.detour(n))
        self.assertEqual(len({t["tile"] for t in T}), len(T))
        self.assertGreater(len(T), 1)
        outside = 0
        for t in T:
            lo, hi = np.array(t["low"]), np.array(t["high"])
            for k, (p, s, m) in enumerate(zip(t["pieces"], t["sides"], t["marks"])):
                q = t["corners"][list(p)]
                if m in (N.JUMP, N.CLIMB):
                    continue
                self.assertTrue((q >= lo - 11).all() and (q <= hi + 11).all())
                self.assertGreater(sum(N._area2(q[0][::2], a[::2], b[::2]) for a, b in zip(q[1:], q[2:])), 0)     # clockwise from above, as x, z
                for e, o in enumerate(s):
                    if o & 0x8000:
                        outside += 1
                    elif o:                                      # the neighbour names me too, over the same two corners
                        back = t["sides"][o - 1]
                        a, b = p[e], p[(e + 1) % len(p)]
                        r = t["pieces"][o - 1]
                        i = r.index(b)
                        self.assertEqual((r[(i + 1) % len(r)], back[i]), (a, k + 1))
        self.assertGreater(outside, 0)
        self.assertEqual(sum(len(t["jumps"]) for t in T), len(n.links))
        b = N.detour(n)
        self.assertRaises((PortError, Exception), N.read_detour, b[:-4])

    def test_files_and_dry_run(self):
        c, E, nav = door_map()
        d = tempfile.mkdtemp(prefix="bw_nav_")
        N.make(c, nav, E, None, "t", None, 8, quiet)
        self.assertEqual(os.listdir(d), [])
        n, r = N.make(c, nav, E, d, "t", None, 8, quiet)
        self.assertEqual(sorted(os.listdir(d)), ["navmesh.bin", "navmesh.json", "navmesh.obj"])
        j = json.load(open(os.path.join(d, "navmesh.json"), encoding="utf-8"))
        self.assertEqual((len(j["pieces"]), j["report"]["result"], j["doors"]), (len(n.polys), "PASS", ["door_1"]))
        o = open(os.path.join(d, "navmesh.obj"), encoding="utf-8").read()
        self.assertEqual((o.count("\nf "), "o door_door_1" in o, "o zone_1" in o), (len(n.polys), True, True))


class Rods(unittest.TestCase):
    """a rod whose small end faces are missing must not run on through the whole map (12-24: 129 bodies wider than a million units on one map)"""
    def rod(self, caps):
        p, q = np.array((100, 50, 30.)), np.array((300, 150, 60.))
        d = (q - p) / np.linalg.norm(q - p)
        a = np.cross(d, (0, 0, 1.))
        a /= np.linalg.norm(a)
        ring = [2 * (a * np.cos(t) + np.cross(d, a) * np.sin(t)) for t in np.arange(6) * np.pi / 3]
        v, f = np.array([p + x for x in ring] + [q + x for x in ring]), []
        for i in range(6):
            j = (i + 1) % 6
            f += [[i, j, 6 + j], [i, 6 + j, 6 + i]]
        f += [[0, i + 1, i] for i in range(1, 5)] * (1 in caps) + [[6, 6 + i, 7 + i] for i in range(1, 5)] * (2 in caps)
        f = np.array(f)
        t = v[f]
        turn = (np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) * (t.mean(1) - (p + q) / 2)).sum(1) < 0
        f[turn] = f[turn][:, ::-1]
        return types.SimpleNamespace(name="x", kind="world", v=v, f=f)

    def test_every_rod_has_an_end(self):
        for caps in ((1, 2), (1,), (2,), ()):
            m = self.rod(caps)
            s, _r = solid.make([m], log=quiet)
            back = json.loads(json.dumps(solid.data(s, "x", "x", {})))              # as the file says it, without the axis boxes
            self.assertEqual(len(back["hulls"]), 1)
            P = np.array(back["hulls"][0])
            B = solid.bounds_of([P])[0]
            self.assertTrue(np.abs(B - [*m.v.min(0), *m.v.max(0)]).max() < .1, (caps, B))
            for k in (-3, 3):                                    # far beyond both ends, on the line of the rod
                self.assertFalse((P[:, :3] @ ((200, 100, 45) + k * np.array((200, 100, 30.))) <= P[:, 3]).all(), (caps, k))
            self.assertTrue((P[:, :3] @ (200, 100, 45.) <= P[:, 3]).all(), caps)


class Folder(unittest.TestCase):
    def folder(self, **files):
        d = tempfile.mkdtemp(prefix="nav_", dir=os.environ.get("BW_TEST_DIR"))
        for k, q in files.items():
            with open(os.path.join(d, k + ".json"), "w") as f:
                json.dump(q, f)
        return d

    def read(self, *p):
        with open(os.path.join(*p), encoding="utf-8") as f:
            return f.read()

    def test_answers_go_into_the_tour_report(self):
        c, E, nav = door_map()
        d = self.folder(collision=c, entities={"entities": E}, nav=nav, tour_report={"result": "PASS", "rows": [{"check": "starts", "ok": True, "found": "1"}]})
        with open(os.path.join(d, "tour_report.md"), "w") as f:
            f.write("# t\n")
        before = sorted(os.listdir(d))
        rep, man = N.into(d, cell=8, dry=True, log=quiet)
        self.assertEqual((rep["result"], man["path"], sorted(os.listdir(d))), ("PASS", None, before))
        for _ in range(2):                                       # twice gives the same, not two of everything
            rep, man = N.into(d, cell=8, log=quiet)
        t = json.loads(self.read(d, "tour_report.json"))
        self.assertEqual([q["check"] for q in t["rows"]], ["starts"] + [q["check"] for q in rep["rows"]])
        self.assertEqual((t["result"], t["navmesh"]["result"], man["coverage_pct"]), ("PASS", "PASS", 100.0))
        self.assertEqual(self.read(d, "tour_report.md").count("## Walkable net"), 1)
        self.assertEqual(S.problems(man, S.SPEC["map"]["nav"]["mesh"]), [])

    def test_a_map_without_a_floor_is_a_finding(self):
        d = self.folder(collision={"boxes": [], "hulls": [], "movers": []}, entities={"entities": []})
        rep, man = N.into(d, log=quiet)
        self.assertEqual((rep["result"], man["path"]), ("NOT RUN", None))
        self.assertEqual(S.problems(man, S.SPEC["map"]["nav"]["mesh"]), [])


if __name__ == "__main__":
    unittest.main()
