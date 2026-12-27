"""The edge of old Zombies maps (bw_port/play_area.py) and the names of their doors (cod_form.door_names). Made-up files only.
Run: py -3.12 -B -m unittest tools.tests.test_play_area     (temp folders go where BW_TEST_TMP says)"""
import json
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_map_port_others import Folders, Glb  # noqa: E402
import bo3_own_map as OWN  # noqa: E402
import bo3_solid_map as SOLID  # noqa: E402
import bo3_whole_map_to_ff as W  # noqa: E402
from bw_port import cod_form, play_area as PA  # noqa: E402
from map_port import env, others  # noqa: E402

START = {"classname": "info_player_start", "targetname": "initial_spawn_points", "origin": "0 0 8"}


def text(ents):
    return "".join("{\n%s}\n" % "".join('"%s" "%s"\n' % kv for kv in e.items()) for e in ents)


def walk_points(x0, x1, y0, y1, z=8, step=100):
    return [{"classname": "node_pathnode", "origin": "%d %d %d" % (x, y, z)} for x in range(x0, x1 + 1, step) for y in range(y0, y1 + 1, step)]


def field(g=None, half=2000, z=0):
    """open ground without any wall"""
    g = g or Glb()
    g.quad("world/ground_%d" % z, "grass", [(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)])
    return g


def wall(g, a, b, z=0, high=160, mat="brick"):
    g.quad("world/wall_%d" % len(g.doc["nodes"]), mat, [(*a, z), (*b, z), (*b, z + high), (*a, z + high)])


class Edge(Folders):
    def make(self, g, ents, name="nazi_zombie_x", rows=None):
        p = os.path.join(self.d, "maps", name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        g.save(p + ".glb")
        env.write(p + ".map_ents", text(ents))
        env.jwrite(p + ".materials.json", {"game": "waw", "materials": [{"name": m["name"], "alpha": "opaque", "techset": "wc_l_sm_r0c0"} for m in g.doc["materials"]]})
        return p + ".glb", ents

    def reach(self, p, ents):
        """the farthest places of the walk: x from, to, y from, to"""
        f, _r = PA.look(p, ents)
        c = np.array(f.cells, float) * (32, 32, 8) + f.lo
        return f, [round(float(v)) for v in (c[:, 0].min(), c[:, 0].max() + 32, c[:, 1].min(), c[:, 1].max() + 32)]

    def test_open_ground_ends_a_little_behind_the_last_path_point(self):
        """BO1 Shangri-La, 12-26: one walked out into the jungle"""
        p, ents = self.make(field(), [{"classname": "worldspawn"}, START] + walk_points(-400, 400, -300, 300))
        _f, before = self.reach(p, ents)
        self.assertGreater(before[1] - before[0], 1300)          # as far as the box of the build goes
        did = PA.limit(p, ents, self.log.append)
        self.assertGreater(did["pieces_of_wall"], 8)
        self.assertLess(did["of_the_map"], did["floor_places"])
        f, after = self.reach(p, ents)
        for got, want in zip(after, (-400 - 256, 400 + 256, -300 - 256, 300 + 256)):
            self.assertLessEqual(abs(got - want), 48, (after, want))
        self.assertEqual(len(f.cells), did["of_the_map"])        # the walker of the build finds just these places
        self.assertEqual(PA.limit(p, ents), {})                  # a second time there is nothing to do
        self.assertIn("of invisible wall", self.log[-1])

    def test_the_wall_is_solid_and_never_drawn(self):
        import bo3_map_room_to_ff as R
        p, ents = self.make(field(), [{"classname": "worldspawn"}, START] + walk_points(-300, 300, -300, 300))
        PA.limit(p, ents, self.log.append)
        mp = R.Map(p)
        drawn = R.collect(mp, np.array([-3000.0] * 3), np.array([3000.0] * 3), (), lambda *a: None)
        self.assertEqual(sorted(drawn), ["grass"])
        self.assertEqual([m for m in env.jread(p[:-4] + ".materials.json")["materials"] if m["name"] == PA.STUFF], [{"name": PA.STUFF, "alpha": "blend", "bw_collision": True}])
        self.assertIn(PA.NAME, [n["name"] for n in mp.j["nodes"]])
        self.assertIn(len(mp.j["nodes"]) - 1, mp.j["scenes"][0]["nodes"])

    def test_rooms_with_real_walls_stay_as_they_are(self):
        """WaW Nacht, Verruckt, Der Riese: also a corner without a path point is no way out"""
        g = field()
        for a, b in (((-500, -400), (500, -400)), ((500, -400), (500, 400)), ((500, 400), (-500, 400)), ((-500, 400), (-500, -400))):
            wall(g, a, b)
        far = [e for e in walk_points(-400, 250, -300, 300, step=80) if not (int(e["origin"].split()[0]) > 100 and int(e["origin"].split()[1]) > 0)]
        p, ents = self.make(g, [{"classname": "worldspawn"}, START] + far)
        f, _r = PA.look(p, ents)
        d, _b = f.far({f.at(q) for q in PA.points(ents)} - {None})
        self.assertTrue(0 < (d > PA.REACH).sum() <= PA.NOOK)     # there is such a corner
        with open(p, "rb") as h:
            b = h.read()
        self.assertEqual(PA.limit(p, ents), {})
        with open(p, "rb") as h:
            self.assertEqual(h.read(), b)

    def test_what_players_use_stays_within_reach(self):
        """a gun far away from every path point: the way to it belongs to the map"""
        gun = {"classname": "trigger_use", "targetname": "weapon_upgrade", "zombie_weapon_upgrade": "zombie_mp40", "origin": "1300 0 40"}
        p, ents = self.make(field(), [{"classname": "worldspawn"}, START, gun] + walk_points(-300, 300, -300, 300))
        PA.limit(p, ents, self.log.append)
        f, after = self.reach(p, ents)
        self.assertIsNotNone(f.at((1300, 0, 40), 4, 130))
        self.assertLess(after[1], 1300 + 256 + 64)
        self.assertLess(after[3], 300 + 256 + 64)                # it goes there, not everywhere

    def test_the_floor_above_stays_open(self):
        g = field(half=1500)
        g.quad("world/upper", "wood", [(200, -300, 100), (1000, -300, 100), (1000, 300, 100), (200, 300, 100)])
        g.quad("world/ramp", "wood", [(-300, -40, 0), (200, -40, 100), (200, 40, 100), (-300, 40, 0)])
        up = walk_points(250, 950, -200, 200, 108)
        p, ents = self.make(g, [{"classname": "worldspawn"}, START] + walk_points(-500, 0, -200, 200) + up)
        f, _a = self.reach(p, ents)
        before = {c[:2] for c in f.cells if c[2] * 8 + f.lo[2] > 80}
        self.assertGreater(len(before), 200)
        PA.limit(p, ents, self.log.append)
        f, _a = self.reach(p, ents)
        self.assertEqual({c[:2] for c in f.cells if c[2] * 8 + f.lo[2] > 80}, before)

    def test_maps_that_say_nothing_are_left_alone(self):
        few = [{"classname": "worldspawn"}, START] + walk_points(-100, 100, -100, 100)
        p, ents = self.make(field(), few)
        self.assertEqual(PA.limit(p, ents), {})                  # nine points
        p, ents = self.make(field(), [e for e in few if e is not START] + walk_points(-400, 400, -300, 300))
        self.assertEqual(PA.limit(p, ents), {})                  # no start
        p, ents = self.make(field(), few + walk_points(-400, 400, -300, 300))
        env.jwrite(p[:-4] + "_collision.json", {"format": "graywolf-collision", "brushes": []})
        self.assertFalse(PA.wanted(p, ents))                     # Ghosts says itself where its walls are

    def test_an_open_door_and_boards(self):
        """the way goes through a bought door, and not through a window with boards"""
        g = field()
        for a, b in (((-500, -400), (-60, -400)), ((60, -400), (500, -400)), ((500, -400), (500, 400)), ((500, 400), (60, 400)), ((-60, 400), (-500, 400)), ((-500, 400), (-500, -400))):
            wall(g, a, b)
        g.quad("brushmodel_1", "wood", [(-60, 0, -80), (60, 0, -80), (60, 0, 80), (-60, 0, 80)])      # around their own middle
        g.quad("brushmodel_2/boards", "boards", [(-60, 0, -80), (60, 0, -80), (60, 0, 80), (-60, 0, 80)])
        ents = [{"classname": "worldspawn"}, START, {"classname": "trigger_use", "targetname": "zombie_door", "target": "d1", "zombie_cost": "750", "origin": "0 -400 60", "model": "*9"},
                {"classname": "script_brushmodel", "targetname": "d1", "model": "*1", "origin": "0 -400 80"}, {"classname": "script_brushmodel", "targetname": "w1", "model": "*2", "origin": "0 400 80"}]
        p, ents = self.make(g, ents + walk_points(-400, 400, -300, 300) + walk_points(-100, 100, -800, -500))
        _f, a = self.reach(p, ents)
        self.assertGreater(a[3], 700)                            # out of the door and round the house
        PA.limit(p, ents, self.log.append)
        _f, a = self.reach(p, ents)
        self.assertLess(a[2], -600)
        self.assertLess(a[3], 440)

    def test_on_the_way_into_the_converter_and_the_build(self):
        ents = [{"classname": "worldspawn"}, START] + walk_points(-400, 400, -300, 300)
        p, _e = self.make(field(), ents)
        with open(p, "rb") as h:
            b = h.read()
        q = cod_form.ready(p, os.path.join(self.d, "level"), ents, log=self.log.append)
        self.assertNotEqual(q, p)
        self.assertIn(PA.NAME, [n["name"] for n in others._glb(q)[0]["nodes"]])
        with open(p, "rb") as h:
            self.assertEqual(h.read(), b)                        # the export itself is never changed
        self.assertEqual(cod_form.ready(p, os.path.join(self.d, "mp"), ents, names=False), p)      # not a Zombies map yet: mp_to_zm.py makes its edge
        g = field()
        for a, c in (((-500, -400), (500, -400)), ((500, -400), (500, 400)), ((500, 400), (-500, 400)), ((-500, 400), (-500, -400))):
            wall(g, a, c)
        p, _e = self.make(g, ents, "nazi_zombie_y")
        self.assertEqual(cod_form.ready(p, os.path.join(self.d, "y"), ents), p)
        self.assertEqual(os.listdir(os.path.join(self.d, "y")), [])                                # no copy is left when it was not needed

    def test_the_build_gets_it_for_maps_converted_before(self):
        self.made(own="zm_bw_x", game="waw", glb=field(), ents=text([{"classname": "worldspawn"}, START] + walk_points(-400, 400, -300, 300)))
        glb = others.bring(self.E, "zm_x", self.log.append)
        form = others.marks(self.E)["zm_x"]["shapes"]
        self.assertGreater(form["edge"]["pieces_of_wall"], 8)
        self.assertIn(PA.STUFF, [m["name"] for m in env.jread(glb[:-4] + ".materials.json")["materials"]])
        self.made(own="zm_bw_y", glb=field(), ents=text([{"classname": "worldspawn"}, START] + walk_points(-400, 400, -300, 300)))      # Dark Forces
        others.bring(self.E, "zm_y", self.log.append)
        self.assertNotIn("edge", others.marks(self.E)["zm_y"]["shapes"])


class Doors(Folders):
    HUT = [{"classname": "worldspawn"}, START,
           {"classname": "trigger_use", "targetname": "zombie_double_door", "target": "nw_hut_blocker", "zombie_cost": "750", "origin": "300 0 40", "model": "*1"},
           {"classname": "script_brushmodel", "targetname": "nw_hut_blocker", "script_noteworthy": "clip", "model": "*2", "origin": "300 0 40"},
           {"classname": "script_brushmodel", "targetname": "nw_hut_blocker", "script_noteworthy": "left", "model": "*3", "origin": "300 60 40"},
           {"classname": "script_brushmodel", "targetname": "nw_hut_blocker_door", "script_noteworthy": "left", "model": "*4", "origin": "300 30 40"},
           {"classname": "script_brushmodel", "targetname": "old_cellar_door", "model": "*5", "origin": "900 30 40"},
           {"classname": "trigger_use", "targetname": "zombie_door", "target": "attic", "zombie_cost": "1000", "origin": "0 300 40", "model": "*6"},
           {"classname": "script_brushmodel", "targetname": "attic", "model": "*7", "origin": "0 300 40"}]

    def test_double_doors_of_shi_no_numa(self):
        """12-26: eight of its ten doors stayed shut, 56 % of the map could be reached"""
        old = text(self.HUT)
        new, n = cod_form.door_names(old)
        self.assertEqual(n, 2)
        self.assertEqual(new.replace('"targetname" "zombie_door"\n"target" "nw_hut_blocker"', '"targetname" "zombie_double_door"\n"target" "nw_hut_blocker"')
                         .replace('"targetname" "nw_hut_blocker"\n"script_noteworthy" "left"\n"model" "*4"', '"targetname" "nw_hut_blocker_door"\n"script_noteworthy" "left"\n"model" "*4"'), old)      # and nothing else
        self.assertEqual(cod_form.door_names(new), (new, 0))
        p = os.path.join(self.d, "x.map_ents")
        for t, want in ((old, {"attic": ["*7"]}), (new, {"nw_hut_blocker": ["*2", "*3", "*4"], "attic": ["*7"]})):
            env.write(p, t)
            self.assertEqual({d["id"]: d["brushes"] for d in OWN.read("zm_x", W.entities(p))["doors"]}, want)

    def test_every_other_map_stays_as_it_is(self):
        t = text([e for e in self.HUT if e.get("targetname") != "zombie_double_door"])
        self.assertEqual(cod_form.door_names(t), (t, 0))

    def test_the_build_reads_them_in_maps_converted_before(self):
        self.made(own="zm_bw_x", game="waw", ents=text(self.HUT))
        glb = others.bring(self.E, "zm_x", self.log.append)
        self.assertEqual(others.marks(self.E)["zm_x"]["shapes"]["door_names_put_right"], 2)
        self.assertEqual(len(OWN.read("zm_x", W.entities(glb[:-4] + ".map_ents"))["doors"]), 2)


class Hours(Folders):
    def test_better_rules_do_not_throw_finished_zone_files_away(self):
        from map_port import convert
        self.made()
        w = os.path.join(self.E.work, "zm_base")
        others.begin(self.E, "zm_base", w, self.log.append)
        rec = convert.own(w, "zm_base", "recipe.json")

        def older():
            m = os.path.join(others.home(self.E, "zm_base"), others.MARK)
            for p in (m, os.path.join(w, others.MARK)):
                env.jwrite(p, dict(env.jread(m), rules=others.RULES - 1))
        env.jwrite(rec, {"title": "x", "zones": ["bw_own_base_00", "bw_own_base_01"]})
        env.write(os.path.join(w, "out", "bw_own_base_00", "mod.ff"), "two hours of work")
        older()
        others.begin(self.E, "zm_base", w, self.log.append)
        self.assertTrue(os.path.isfile(rec))
        self.assertEqual(others.marks(self.E)["zm_base"]["rules"], others.RULES - 1)
        os.remove(os.path.join(w, "out", "bw_own_base_00", "mod.ff"))      # nothing that took long: it is made the better way
        older()
        others.begin(self.E, "zm_base", w, self.log.append)
        self.assertFalse(os.path.isfile(rec))
        self.assertEqual(others.marks(self.E)["zm_base"]["rules"], others.RULES)


if __name__ == "__main__":
    unittest.main()
