"""Found on the Toontown maps (12-24): ways round a closed door only the converter's walker saw, scenery behind a fence that counted as map,
and doors with a lamp beside them. Small made-up rooms, no game file. Run: py -3.12 -B tools/test_zombie_ways.py"""
import gc
import inspect
import math
import os
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo3_own_map as O  # noqa: E402  (first: shared modules put the installed tools in front)
import import_sources as IS  # noqa: E402
import mp_to_zm as Z  # noqa: E402
from bw_port import maps, navmesh as N, places  # noqa: E402

QUIET = lambda *a, **k: None  # noqa: E731


def cells(x0, y0, x1, y1, z=0):
    return Z.box_mesh(IS, "world/f", [([x0 * 32 + 2, y0 * 32 + 2, z - 16], [x1 * 32 + 31, y1 * 32 + 31, z])])


def spots(xs, ys, z=0):
    return [((x * 32 + 17, y * 32 + 17, z), 0, "spawn") for x in xs for y in ys]


class Scenery(unittest.TestCase):
    """two yards, between them a bank of 50 one can climb over but a zombie cannot walk over"""
    def plan(self, walked, more=(), doors=False):
        g = Z.Grid([cells(0, 0, 40, 30), cells(41, 0, 43, 30, 50), cells(44, 0, 84, 30)], spots(range(3, 36, 8), (5, 20)) + list(more), QUIET)
        real = Z.Plan.lay_out
        try:
            if not doors:
                Z.Plan.lay_out = lambda self, want: None         # only: what belongs to the map
            p = Z.Plan(g, spots(range(3, 36, 8), (5, 20)) + list(more), QUIET, 0, (), walked)
        finally:
            Z.Plan.lay_out = real
        return {g.at[n][0] // 44 for n in p.play}, p

    def test_only_with_the_hint(self):
        self.assertEqual(self.plan(False)[0], {0, 1})
        side, p = self.plan(True, doors=True)
        self.assertEqual(side, {0})
        self.assertFalse(p.leaks())                              # and nobody climbs out

    def test_where_people_stood_stays(self):
        self.assertEqual(self.plan(True, spots((60, 70), (10,)))[0], {0, 1})

    def test_a_bed_is_not_the_map(self):
        """three of eight places on a small deck: the floor below stays the map"""
        q = spots((3, 11), (5, 20)) + spots((20,), (10,)) + spots((60, 61, 62), (10,), 50)
        g = Z.Grid([cells(0, 0, 54, 30), cells(55, 5, 66, 15, 50), cells(67, 0, 84, 30)], q, QUIET)
        real, Z.Plan.lay_out = Z.Plan.lay_out, lambda self, want: None
        try:
            p = Z.Plan(g, q, QUIET, 0, (), True)
        finally:
            Z.Plan.lay_out = real
        self.assertEqual({g.at[n][2] for n in p.level}, {0})

    def test_a_door_that_did_not_work(self):
        p = self.plan(True, doors=True)[1]
        d = p.doors[0]
        q = Z.Plan(p.g, spots(range(3, 36, 8), (5, 20)), QUIET, 0, (), True, [d["pos"]])
        self.assertTrue(q.doors)
        self.assertFalse([e for e in q.doors if abs(e["pos"][0] - d["pos"][0]) + abs(e["pos"][1] - d["pos"][1]) < 64])


class Strays(unittest.TestCase):
    def test_a_gap_only_the_other_walker_knows(self):
        ms = [cells(0, 0, 20, 10)]
        with tempfile.TemporaryDirectory() as d:
            s = Z.Second(Z.real_rooms(d, "zm_gap", {}, ms, None, None, QUIET), [-64, -64, -64], [800, 500, 300])
            gc.collect()
        g = Z.Grid(ms, [], QUIET)
        p = s.p = Z.Plan.__new__(Z.Plan)
        line = {n for n in range(len(g.at)) if g.at[n][0] == 10}
        gap = g.node[(10, 5), 0]
        p.g, p.windows, p.top = g, [], {n: 128.0 for n in line}
        p.zone = {n: int(g.at[n][0] > 10) for n in range(len(g.at))}
        p.block = set(line)
        self.assertEqual(s.strays(), [])                         # the barricade is whole
        p.block -= {gap}                                         # this walker sees floor where the grid has no place: nothing was put there
        del p.zone[gap]
        got = s.strays()
        self.assertEqual(len(got), 1)
        (x0, y0, z0), (x1, y1, z1) = got[0]
        x, y, _z = g.xyz(gap)
        self.assertTrue(x0 < x < x1 and y0 < y < y1 and x1 - x0 == Z.C - 2 and z0 < 0 and z1 >= Z.WALL_H)


class Doors(unittest.TestCase):
    """a wall with a hole of 160; a lamp in it leaves 20 on each side"""
    def ask(self, *more, third=False):
        wall = [[504, -512, 0, 520, 176, 128], [504, 336, 0, 520, 1024, 128]]
        c = {"boxes": [[0, -512, -16, 1024, 1024, 0], *wall, *more], "hulls": [], "movers": [{"model": "*1", "boxes": [[504, 176, 0, 520, 336, 128]], "hulls": []}]}
        P = [(x, y, 0) for x in range(48, 1000, 96) for y in range(-460, 1000, 96)]
        ents = [{"id": "a", "role": "door", "target": "bw_door_1", "blockers": ["b"], "clip_mins": [504, 176, 0], "clip_maxs": [520, 336, 128]}, {"id": "b", "role": "door", "subtype": "blocker", "model": "*1"}]
        return N.dead_doors(c, {"points": P, "zone": ["start_zone" if x < 512 else "zone_2" if third and (y > 560 or x > 760) else "zone_1" for x, y, _z in P], "links": []}, ents)

    def test_a_free_door(self):
        self.assertEqual(self.ask(), [])

    def test_a_lamp_in_the_way(self):
        self.assertEqual(self.ask([496, 196, 0, 528, 316, 128]), [("bw_door_1", [512.0, 256.0, 64.0])])

    def test_a_railing_behind_it(self):
        self.assertEqual([n for n, _p in self.ask([548, -512, 0, 556, 1024, 40])], ["bw_door_1"])

    def test_zones_that_meet_beside_a_door(self):
        """the points of the plan say which zone a floor belongs to: the floor behind the door may lie in two of them"""
        self.assertEqual(self.ask(third=True), [])

    def test_built_again_until_it_works(self):
        """the loop passes on the places that failed, stops when all is well, and leaves the best try behind"""
        import json
        seen, real, r = [], (Z.scaffold_folder, N.dead_doors, N.ways_round, maps.solid.make, maps.solid.data, Z.glb_meshes), None
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "zm_x.mp_source.json")
            for n, q in ((f, {"schema": "s", "no_door": [[9, 9, 9]]}), (os.path.join(d, "nav.json"), {}), (os.path.join(d, "entities.json"), {"entities": []})):
                with open(n, "w") as h:
                    json.dump(q, h)

            def build(to, key, made, zones, mode, log):
                with open(f) as h:
                    q = json.load(h)
                    seen.append((q.get("no_door"), q.get("plugs"), q.get("ways")))
                return [], [], {"report": {"result": "PASS", "doors": [1, 2], "rows": []}, "glb": "", "handoff": d}
            left = [[("a", [1, 2, 3])], [("b", [4, 5, 6])], [], [], []]
            hop = ([40, 0, 90], [120, 0, 0])
            past = {3: ([([7, 8, 9], 34.0)], [hop]), 4: ([], [hop]), 5: ([], [])}
            try:
                Z.scaffold_folder, N.dead_doors, N.ways_round, maps.solid.make, maps.solid.data, Z.glb_meshes = build, lambda *a: left[len(seen) - 1], lambda *a: past[len(seen)], lambda *a: (None, {}), lambda *a: {}, lambda *a, **k: []
                r = maps.scaffold(d, "zm_x", d, 0, "preserve", None, QUIET)
            finally:
                Z.scaffold_folder, N.dead_doors, N.ways_round, maps.solid.make, maps.solid.data, Z.glb_meshes = real
        no = [[1, 2, 3], [4, 5, 6]]
        self.assertEqual(seen[1:3], [(no[:1], [], []), (no, [], [])])
        self.assertEqual(seen[3], (no, [[7, 8, 9, N.plug(34.0)]], [list(hop)]))
        self.assertEqual(seen[4], (no, [[7, 8, 9, N.plug(34.0)], [40, 0, 90, 20.0]], [list(hop)]), "the plan had no place for it: a box")
        self.assertEqual(len(seen), 5)
        self.assertEqual([q["ok"] for q in r[2]["report"]["rows"][-2:]], [True, True])
        self.assertEqual(r[2]["report"]["result"], "PASS")


class WaysRound(unittest.TestCase):
    """two zones with a wall between them and nothing else: each hole in it is a way past the doors"""
    def ask(self, *boxes, low=0):
        c = {"boxes": [[0, -512, -16, 512, 512, 0], [512, -512, low - 16, 1024, 512, low], *boxes], "hulls": [], "movers": []}
        P = [(x, y, 0 if x < 512 else low) for x in range(48, 1000, 96) for y in range(-460, 500, 96)]
        return N.ways_round(c, {"points": P, "zone": ["start_zone" if x < 512 else "zone_1" for x, _y, _z in P], "links": []}, [])

    def test_a_closed_wall(self):
        self.assertEqual(self.ask([504, -512, 0, 520, 512, 128]), ([], []))

    def test_a_gap_is_found_where_it_is(self):
        gaps, hops = self.ask([504, -512, 0, 520, 100, 128], [504, 140, 0, 520, 512, 128])
        self.assertEqual((len(gaps), hops), (1, []))
        (x, y, z), w = gaps[0]
        self.assertTrue(480 < x < 544 and 108 < y < 132 and abs(z) < 2, gaps)
        self.assertTrue(30 <= w <= 48, w)
        k = N.plug(w)
        self.assertEqual(self.ask([504, -512, 0, 520, 100, 128], [504, 140, 0, 520, 512, 128], [x - k, y - k, -16, x + k, y + k, 128]), ([], []), "the box shuts it")

    def test_too_narrow_for_anybody(self):
        self.assertEqual(self.ask([504, -512, 0, 520, 100, 128], [504, 124, 0, 520, 512, 128]), ([], []))

    def test_over_a_railing_and_down_a_bank(self):
        gaps, hops = self.ask([504, -512, 0, 520, 512, 48])
        self.assertTrue(not gaps and len(hops) > 8)
        gaps, hops = self.ask(low=-120)
        self.assertTrue(not gaps and len(hops) > 8 and all(a[2] > b[2] for a, b in hops), "down, not up again")
        self.assertEqual(self.ask(low=-400), ([], []), "nobody survives that")


class Spawners(unittest.TestCase):
    def test_one_on_a_roof_goes(self):
        import json
        from map_port import mp_source as SRC
        floor, roof = [0, -512, -16, 2048, 1024, 0], [900, 300, 0, 1100, 500, 300]
        P = [(x, y, 0) for x in range(48, 2000, 96) for y in range(-460, 1000, 96) if not (850 < x < 1150 and 250 < y < 550)]

        def folder(d, high):
            at = [(100 + 90 * k, 0, 0) for k in range(20)] + [(1000, 400, 300)] * high
            ents = [{"id": "p", "classname": "script_struct", "role": "spawn_player", "origin": [100, 100, 0]}]
            ents += [{"id": "e%d" % i, "classname": "script_struct", "targetname": "start_zone_spawners", "role": "zombie_spawn", "origin": list(q), "gameplay": {"zone": "start_zone"}} for i, q in enumerate(at)]
            for n, q in (("collision", {"boxes": [floor, roof], "hulls": [], "movers": []}), ("nav", {"points": P, "zone": ["start_zone"] * len(P), "links": []}), ("entities", {"entities": ents})):
                with open(os.path.join(d, n + ".json"), "w") as f:
                    json.dump(q, f)
            SRC.write_ents(os.path.join(d, "zm_x.map_ents"), [{"classname": e["classname"], "targetname": e.get("targetname", "start"), "origin": "%d %d %d" % tuple(e["origin"])} for e in ents])
        for high, keep, stay in ((1, 6, 20), (1, 0, 21), (5, 6, 25), (1, 21, 21)):       # one goes; nobody asked; too many for a slip; the zone would have too few
            with tempfile.TemporaryDirectory() as d:
                folder(d, high)
                rep = N.into(d, keep=keep, cell=8, log=QUIET)[0]
                with open(os.path.join(d, "entities.json")) as f:
                    n = sum(e["role"] == "zombie_spawn" for e in json.load(f)["entities"])
                with open(os.path.join(d, "zm_x.map_ents")) as f:
                    m = len([e for e in IS.parse_entities(f.read()) if e["targetname"] != "start"])
            row = next(q for q in rep["rows"] if q["check"] == "navmesh spawners")
            self.assertEqual((n, m, row["ok"]), (stay, stay, stay == 20), (high, keep, row))


class Reach(unittest.TestCase):
    def test_the_list_of_the_map_decides(self):
        import json
        import types
        spot = lambda x, **k: dict({"classname": "info_player_start", "targetname": "player_respawn_point", "origin": "%d 0 0" % x}, **k)
        real, got = {k: getattr(O, k) for k in ("glb_of", "read", "folder", "sky_picture", "save", "say")}, []
        W, ents = O.W.entities, []
        try:
            O.glb_of, O.folder, O.sky_picture, O.say = lambda m: "x.glb", lambda o, f: os.path.join("no", "such", f), lambda *a: None, QUIET
            O.read = lambda key, e: {"start": [1, 0, 0], "sky": None, "title": "t", "doors": [], "props": [], "power": None}
            O.save, O.W.entities = lambda o, r: got.append(r["box"]), lambda f: ents
            for key in (None, "20000", "oops", "5", "999999"):
                ents[:] = [dict({"classname": "worldspawn"}, **({"bw_reach": key} if key else {})), spot(1), spot(8000), spot(15000), spot(70000)]
                O.step_read(types.SimpleNamespace(map="x", again=None, step=None, rooms=None, stage=None, **{k: None for k in O.BUILD if k not in ("map", "again", "step", "rooms", "stage")}))
        finally:
            O.W.entities = W
            for k, v in real.items():
                setattr(O, k, v)
        self.assertEqual([b[3] for b in got], [8700, 15700, 8700, 8700, 15700])



class Machines(unittest.TestCase):
    def test_a_map_with_its_own_machines(self):
        """the list of the map takes the place of BO3's perks; a wandering machine keeps the walk net off, and the map tool leaves both to their own script"""
        import json
        import test_mp_to_zm as T
        T.Ghosts.setUpClass()
        try:
            base = os.path.splitext(T.Ghosts.rep["zombies"][T.Ghosts.names[1]]["source"])[0]
            with open(base + ".mp_source.json", encoding="utf-8") as f:
                h = json.load(f)
            h["machines"] = [["bw_tt_toonup", "bw_tt_perk_toonup", 0], ["bw_tt_fizz", "bw_tt_fizz", 1], ["bw_tt_drop", "bw_tt_perk_drop", 3]]
            h.update(stops="bw_tt_stop", landmarks=[[0, 0, 0, "Library"], [9000, 0, 0, "Far Away"]], keep_clear=[])
            with open(base + ".mp_source.json", "w", encoding="utf-8") as f:
                json.dump(h, f)
            q = Z.scaffold_folder(os.path.dirname(base), os.path.basename(base), str(T.Ghosts.d / "own"), log=QUIET)[2]
            self.assertEqual(q["report"]["result"], "PASS")
            with open(os.path.join(q["handoff"], "entities.json"), encoding="utf-8") as f:
                e = [r for r in json.load(f)["entities"] if r["role"] == "perk_machine"]
            stops, e = [r for r in e if r["script_noteworthy"] == "bw_tt_stop"], [r for r in e if r["script_noteworthy"] != "bw_tt_stop"]
            self.assertEqual({(r["targetname"], r["script_noteworthy"], r["model"]) for r in e},
                             {("zm_perk_machine", "bw_tt_toonup", "bw_tt_perk_toonup"), ("perk_random_machine_location", "bw_tt_fizz", "bw_tt_fizz"), ("zm_perk_machine", "bw_tt_drop", "bw_tt_perk_drop")})
            self.assertTrue(all(r.get("footprint") for r in e))
            self.assertGreater(len(stops), 1)                    # one trolley stop in every area, each with a name of its own
            names = [r["kv"]["bw_name"] for r in stops]
            self.assertEqual(len(set(names)), len(names))
            self.assertIn("Library", names)
            self.assertNotIn("Far Away", names)
        finally:
            T.Ghosts.tearDownClass()

    def test_which_way_they_look(self):
        """BO3's machines look to their right, its box to its left, our own models along +X"""
        items = [{"kind": k, "what": "x", "model": m, "yaw": 30.0, "pos": [0, 0, 0], "zone": 0} for k, m in (("perk", "p7_zm_vending_jugg"), ("perk", "bw_tt_perk_zap"), ("pap", ""), ("box", ""))]
        src = inspect.getsource(Z.scaffold)
        i, j = src.index("    for k, i in enumerate(r[\"items\"]):"), src.rindex("    return out")
        out = []
        exec(textwrap.dedent(src[i:j]), {"r": {"items": items}, "out": out, "v": lambda q: " ".join("%g" % c for c in q)})
        self.assertEqual([e["angles"] for e in out], ["0 120 0", "0 30 0", "0 120 0", "0 300 0"])


class Reach(unittest.TestCase):
    def test_only_the_map_itself_can_ask_for_more(self):
        w = {"classname": "worldspawn"}
        self.assertEqual([O.reach(e) for e in ([], [w], [{**w, "bw_reach": "junk"}], [{**w, "bw_reach": "12200"}], [{**w, "bw_reach": "1e9"}], [{"classname": "x", "bw_reach": "20000"}])],
                         [9000, 9000, 9000, 12200, 60000, 9000])


class Places(unittest.TestCase):
    def test_at_the_edge_and_out_of_the_way(self):
        """a park without walls: machines stand at the edge, look inside, and keep off the tunnel"""
        m = [cells(0, 0, 30, 30)]
        g = Z.Grid(m, spots((5, 20), (5, 20)), QUIET)
        nodes = [n for n in range(len(g.at)) if g.at[n][2] == 0]
        w = places.Walls(m)
        self.assertEqual(places.spots(g, nodes, w, [], 24, 112), [])
        r = places.rims(g, nodes, w, [(500, 17, 0, 150)], 24, 112)
        self.assertGreater(len(r), 20)
        for _n, yaw, (x, y, _z) in r:
            edge = min(x, y, 31 * 32 - x, 31 * 32 - y)
            self.assertLess(edge, 60)
            self.assertGreater(math.dist((x, y), (500, 17)), 150)
            a = math.radians(yaw)
            self.assertGreater((496 - x) * math.cos(a) + (496 - y) * math.sin(a), 0)
        # a gun hangs on what stands at the edge, and nowhere else
        fence = [Z.box_mesh(IS, "world/fence_cutout", [([-20, 200, 0], [-16, 700, 90])])]
        self.assertEqual(places.hang(r, w), [])
        h = places.hang(r, places.Walls(m + fence))
        self.assertGreater(len(h), 3)
        self.assertTrue(all(-16 < q[2][0] < -10 and 200 < q[2][1] < 700 for q in h), h)
        # a post in the lane: nobody could stand there to buy
        post = [Z.box_mesh(IS, "world/post", [([480, 100, 0], [512, 120, 120])])]
        r2 = places.rims(g, nodes, places.Walls(m + post), [], 24, 112)
        self.assertFalse([q for q in r2 if abs(q[2][0] - 496) < 20 and q[2][1] < 60])


if __name__ == "__main__":
    unittest.main()
