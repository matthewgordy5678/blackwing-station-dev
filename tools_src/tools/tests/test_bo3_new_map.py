"""Tests for tools/bo3_new_map.py (a new BO3 Zombies map from nothing).

    py -3.12 -m unittest tools/tests/test_bo3_new_map.py -v      (from blackwing_bo7_prototype)

Writes only in a temp folder. Never runs the BO3 compilers, Radiant or a game and never writes into the Mod Tools.
The tests against the Mod Tools' own template and names are skipped when the Mod Tools are not installed.
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import bo3_new_map as N  # noqa: E402
import export_to_bo3 as X  # noqa: E402

ROOT = N.tools_root()
MM_KEY = "imp_gen_classic_medium_11"


def ents(text):
    return [(dict(e["keys"]), e["brushes"]) for e in X.parse_map(text)[1]]


def bounds(brush):
    """the box of an axis-aligned brush, from its six planes"""
    p = [q for f in brush for q in f[:3]]
    return tuple(min(q[k] for q in p) for k in range(3)) + tuple(max(q[k] for q in p) for k in range(3))


def solid_at(brushes, pt):
    return [b[0][3] for b in brushes if all(lo + 1e-6 < v < hi - 1e-6 for lo, v, hi in zip(bounds(b)[:3], pt, bounds(b)[3:]))]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_new_map_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def build(self, plan):
        return N.build_project(plan, self.tmp)


class Geometry(Base):
    def test_blank_is_a_closed_room(self):
        text, info = N.build_map(N.blank_plan("zm_t"))
        w = ents(text)[0][1]
        self.assertEqual(info["zones"], ["start_zone"])
        for x, y, z in ((0, 0, -8), (0, 0, 264), (516, 0, 100), (-516, 0, 100), (0, 516, 100), (0, -516, 100), (516, 516, 100)):
            self.assertTrue(solid_at(w, (x, y, z)), (x, y, z))
        self.assertFalse(solid_at(w, (0, 0, 100)))

    def test_every_brush_is_good_and_none_stand_in_each_other(self):
        text, _ = N.build_map(N.example_plan("zm_t"))
        w = [b for b in ents(text)[0][1] if b[0][3] != "sky"]
        for _k, bs in ents(text):
            for b in bs:
                self.assertIsNone(X.check_brush(b))
        bb = [bounds(b) for b in w]
        for i, p in enumerate(bb):
            for q in bb[i + 1:]:
                self.assertFalse(all(p[k] < q[k + 3] and q[k] < p[k + 3] for k in range(3)), (p, q))

    def test_doorway_is_open_and_the_slab_fills_it(self):
        p = N.blank_plan("zm_t")
        p["rooms"].append({"id": "b", "size": [512, 512], "next_to": {"room": "start", "side": "east"}})
        p["doors"] = [{"between": ["start", "b"], "cost": 750}]
        text, info = N.build_map(p)
        E = ents(text)
        self.assertFalse(solid_at(E[0][1], (520, 0, 60)))
        self.assertTrue(solid_at(E[0][1], (517, 100, 60)))
        self.assertTrue(solid_at(E[0][1], (517, 0, 200)))
        trig = next(k for k, _ in E if k.get("targetname") == "zombie_door")
        self.assertEqual((trig["zombie_cost"], trig["script_flag"]), ("750", "enter_door_start_b"))
        slab = next((k, b) for k, b in E if k["classname"] == "script_brushmodel")
        self.assertEqual(slab[0]["targetname"], trig["target"])
        self.assertEqual(bounds(slab[1][0]), (516, -64, 0, 524, 64, 128))
        self.assertEqual(info["links"], [("start_zone", "b_zone", "enter_door_start_b", "door_start_b")])

    def test_open_doorway_and_passage(self):
        p = N.blank_plan("zm_t")
        p["rooms"].append({"id": "b", "size": [512, 512], "next_to": {"room": "start", "side": "north", "gap": 256}})
        p["doors"] = [{"between": ["start", "b"]}]
        text, info = N.build_map(p)
        E = ents(text)
        self.assertEqual(info["links"][0][2], "always_on")
        self.assertFalse([k for k, _ in E if k.get("targetname") == "zombie_door"])
        for y in (516, 600, 764):
            self.assertFalse(solid_at(E[0][1], (0, y, 60)))
            self.assertTrue(solid_at(E[0][1], (0, y, -8)))
            self.assertTrue(solid_at(E[0][1], (0, y, 132)))
            self.assertTrue(solid_at(E[0][1], (68, y, 60)))
        vols = [bounds(b) for k, bs in E if k["classname"] == "info_volume" for b in bs]       # a player outside every zone volume is killed
        for y in range(0, 1000, 4):
            self.assertTrue(any(v[0] <= 0 <= v[3] and v[1] <= y <= v[4] for v in vols), y)

    def test_stairs_join_two_heights(self):
        for side in N.SIDES:
            p = N.blank_plan("zm_t")
            p["rooms"] += [{"id": "st", "size": [384, 384], "height": 320, "next_to": {"room": "start", "side": side}, "stairs": {"side": side, "rise": 128}},
                           {"id": "up", "size": [512, 512], "next_to": {"room": "st", "side": side}}]
            p["doors"] = [{"between": ["start", "st"]}, {"between": ["st", "up"]}]
            text, info = N.build_map(p)
            w = ents(text)[0][1]
            dx, dy = N.SIDES[side]
            last = 0
            for d in range(530, 910, 6):
                top = max([bounds(b)[5] for b in w if bounds(b)[0] < dx * d + dy * 3 < bounds(b)[3] and bounds(b)[1] < dy * d + dx * 3 < bounds(b)[4] and bounds(b)[5] <= 128])
                self.assertIn(top - last, (0, 8))
                last = top
            self.assertEqual(last, 128, side)
            self.assertEqual(sorted(info["reachable"]), ["st", "start", "up"])

    def test_window_fits_the_stock_barricade(self):
        for side in N.SIDES:
            p = N.blank_plan("zm_t")
            p["windows"] = [{"room": "start", "wall": side, "at": 128}]
            E = ents(N.build_map(p)[0])
            k = next(k for k, _ in E if "barricade" in k.get("model", ""))
            x, y, z = map(float, k["origin"].split())
            dx, dy = N.SIDES[side]
            # the prefab's clip sits 4..11 past its origin: inside the 8-unit wall, like brushes 8 and 9 of the stock template
            self.assertEqual((x if dx else y) * (dx + dy), 508)
            at = (lambda o, a, h: (dx * o + (a if dy else 0), dy * o + (a if dx else 0), h))
            self.assertFalse(solid_at(E[0][1], at(516, 128, 70)))
            self.assertTrue(solid_at(E[0][1], at(516, 128, 20)))
            self.assertTrue(solid_at(E[0][1], at(516, 128, 110)))
            risers = [r for r, _ in E if r.get("script_string") == k["script_string"] and r["classname"] == "script_struct"]
            self.assertEqual(len(risers), 2)
            for r in risers:
                rx, ry, rz = map(float, r["origin"].split())
                self.assertEqual(r["targetname"], "start_spawners")
                self.assertFalse(solid_at(E[0][1], (rx, ry, rz + 40)))
                self.assertTrue(solid_at(E[0][1], (rx, ry, rz - 8)))


class Machines(Base):
    def test_facing_matches_the_stock_template(self):
        """template: perk yaw 0 = north wall, power yaw 270 = east wall, wall gun yaw 270 = west wall, Pack-a-Punch yaw 0 = east wall, box yaw 180 = north wall"""
        for kind, wall, yaw in (("jugg", "north", 0), ("power", "east", 270), ("wallbuy", "west", 270), ("pap", "east", 0), ("box", "north", 180)):
            p = N.blank_plan("zm_t")
            p["machines"] = [{"kind": kind, "room": "start", "wall": wall, "weapon": "shotgun_pump"}]
            self.assertEqual(N.normalise(p)[3][0]["yaw"], yaw, kind)

    def test_first_box_is_the_start_box(self):
        p = N.blank_plan("zm_t")
        p["machines"] = [{"kind": "box", "room": "start"}, {"kind": "box", "room": "start"}]
        k = [k for k, _ in ents(N.build_map(p)[0])]
        self.assertEqual([e["script_noteworthy"] for e in k if e.get("targetname") == "treasure_chest_use"], ["start_chest", "bw_chest_2"])
        self.assertEqual([e["script_noteworthy"] for e in k if e["classname"] == "zbarrier_zmcore_MagicBox"], ["start_chest_zbarrier", "bw_chest_2_zbarrier"])

    def test_free_places_do_not_overlap(self):
        p = N.blank_plan("zm_t")
        p["machines"] = [{"kind": k, "room": "start"} for k in N.PERKS] + [{"kind": "pap", "room": "start"}, {"kind": "box", "room": "start"}]
        rooms = N.normalise(p)[0]
        for side, used in rooms["start"].used.items():
            used = sorted(used)
            for a, b in zip(used, used[1:]):
                self.assertLessEqual(a[1], b[0], side)


class Wrong(unittest.TestCase):
    def bad(self, words, **change):
        p = N.blank_plan("zm_t")
        p.update(change)
        with self.assertRaises(N.PlanError) as cm:
            N.build_map(p)
        self.assertIn(words, " | ".join(cm.exception.problems))

    def test_plain_messages(self):
        two = [{"id": "a", "size": [512, 512], "at": [0, 0]}, {"id": "b", "size": [512, 512], "at": [300, 0]}]
        self.bad("stand in each other", rooms=two)
        self.bad("name must look like", name="My Map")
        self.bad("no rooms", rooms=[])
        self.bad("needs size", rooms=[{"id": "a"}])
        self.bad("between needs two room ids", doors=[{"between": ["start", "nowhere"]}])
        self.bad("weapon must be one of", machines=[{"kind": "wallbuy", "room": "start", "weapon": "dg2"}])
        self.bad("kind must be one of", machines=[{"kind": "toaster", "room": "start"}])
        self.bad("only one power", machines=[{"kind": "power", "room": "start"}] * 2)
        up = [{"id": "a", "size": [512, 512]}, {"id": "b", "size": [512, 512], "at": [528, 0, 64]}]
        self.bad("put a stairs room between", rooms=up, doors=[{"between": ["a", "b"]}])

    def test_warnings(self):
        p = N.blank_plan("zm_t")
        p["rooms"].append({"id": "b", "size": [512, 512]})
        p["machines"] = [{"kind": "jugg", "room": "start"}]
        w = " | ".join(N.normalise(p)[4]["warnings"])
        self.assertIn("room b has no door", w)
        self.assertIn("no power switch", w)


class Project(Base):
    def test_files_and_check(self):
        folder, info = self.build(N.example_plan("zm_t"))
        for rel in ("map_source/zm/zm_t.map", "usermaps/zm_t/scripts/zm/zm_t.gsc", "usermaps/zm_t/scripts/zm/zm_t.csc", "usermaps/zm_t/zone_source/zm_t.zone",
                    "usermaps/zm_t/sound/zoneconfig/zm_t.szc", "usermaps/zm_t/zone/loadingimage.png", "usermaps/zm_t/zone/previewimage.png"):
            self.assertTrue(os.path.isfile(os.path.join(folder, *rel.split("/"))), rel)
        rep = N.check_project(folder)
        self.assertEqual(rep["problems"], [])
        self.assertEqual(rep["facts"]["zones"], sorted(info["zones"]))

    def test_same_plan_same_bytes(self):
        a = N.build_map(N.example_plan("zm_t"))[0]
        self.assertEqual(a, N.build_map(N.example_plan("zm_t"))[0])

    def test_check_finds_broken_wiring(self):
        folder, _ = self.build(N.example_plan("zm_t"))
        p = os.path.join(folder, "usermaps", "zm_t", "scripts", "zm", "zm_t.gsc")
        with open(p) as f:
            t = f.read()
        with open(p, "w") as f:
            f.write(t.replace('"hall_zone"', '"holl_zone"'))
        rep = N.check_project(folder, materials=False)
        self.assertFalse(rep["ok"])
        self.assertIn("holl_zone", " ".join(rep["problems"]))

    def test_walk_finds_holes_and_locked_off_rooms(self):
        p = N.example_plan("zm_t")
        good = X.parse_map(N.build_map(p)[0])[1]
        w = N.walk_check(good)
        self.assertEqual((len(w["reached"]), w["missed"], w["holes"], w["outside_zones"], w["finished"]), (5, [], [], [], True))
        hole = X.parse_map(N.build_map(N.blank_plan("zm_t"))[0])[1]
        hole[0]["brushes"] = [b for b in hole[0]["brushes"] if bounds(b)[:3] != (-520, -520, 0)]      # no south wall
        self.assertTrue(N.walk_check(hole)["holes"])
        p["doors"] = p["doors"][1:]
        self.assertEqual(N.walk_check(X.parse_map(N.build_map(p)[0])[1])["missed"], ["hall_zone", "power_zone", "stairs_zone"])

    def test_never_touches_a_folder_or_map_it_did_not_make(self):
        os.makedirs(os.path.join(self.tmp, "zm_t"))
        with open(os.path.join(self.tmp, "zm_t", "mine.txt"), "w") as f:
            f.write("x")
        with self.assertRaises(N.PlanError):
            self.build(N.blank_plan("zm_t"))
        folder, _ = N.build_project(N.blank_plan("zm_t2"), self.tmp)
        fake = os.path.join(self.tmp, "modtools")
        os.makedirs(os.path.join(fake, "usermaps", "zm_t2"))
        with self.assertRaises(N.PlanError):
            N.install(folder, fake)
        os.rmdir(os.path.join(fake, "usermaps", "zm_t2"))
        N.install(folder, fake)
        N.install(folder, fake)      # its own map may be replaced
        self.assertTrue(os.path.isfile(os.path.join(fake, "map_source", "zm", "zm_t2.map")))

    def test_cli(self):
        plan = os.path.join(self.tmp, "p.json")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(N.main(["new", "zm_c", "--out", plan]), 0)
            self.assertEqual(N.main(["new", "zm_c", "--out", plan]), 2)          # never over an existing plan
            self.assertEqual(N.main(["build-project", plan, "--out", self.tmp, "--sky", "night"]), 0)
            self.assertEqual(N.main(["check", os.path.join(self.tmp, "zm_c")]), 0)
            self.assertEqual(N.main(["build-project", "--blank", "zm_b", "--out", self.tmp]), 0)
            self.assertEqual(N.main(["build-project", "no_such_map", "--out", self.tmp]), 2)
        with open(os.path.join(self.tmp, "zm_c", "map_source", "zm", "zm_c.map")) as f:
            self.assertIn('"skyboxmodel" "skybox_default_night"', f.read())

    @unittest.skipUnless(os.path.isfile(os.path.join(X.MAPS_DIR, MM_KEY + ".json")), "no Map Maker project here")
    def test_map_maker_project(self):
        folder, info = N.build_project(MM_KEY, self.tmp, name="zm_mm")
        self.assertEqual(N.check_project(folder)["problems"], [])
        with open(os.path.join(X.MAPS_DIR, MM_KEY + ".json"), encoding="utf-8") as f:
            proj = json.load(f)
        self.assertEqual(info["stats"]["doors"], len(proj["doors"]))
        self.assertEqual(len(info["zones"]), len({r["zone"] for r in proj["rooms"]}))
        self.assertNotIn("passage_floors", info["stats"])          # its way_... rooms are the passages already
        proj["rooms"] = [r for r in proj["rooms"] if not r["id"].startswith("way_")]
        _t, info = N.build_from_map_maker(proj, MM_KEY, "zm_mm")
        self.assertEqual(info["stats"]["passage_floors"], len(proj["doors"]))
        w = N.walk_check(X.parse_map(_t)[1])
        self.assertEqual((w["missed"], w["holes"]), ([], []))


@unittest.skipUnless(ROOT, "BO3 Mod Tools not installed")
class AgainstModTools(unittest.TestCase):
    T = os.path.join(ROOT or "", "rex", "templates", "ZM Mod Level")

    def stock(self, *rel):
        with open(os.path.join(self.T, *rel), encoding="latin1") as f:
            return f.read()

    def test_scripts_use_everything_the_template_uses(self):
        info = {"start_zone": "start_zone", "links": []}
        for ext, ours in (("gsc", N.gsc_text("zm_t", info)), ("csc", N.csc_text("zm_t"))):
            want = set(re.findall(r"^#(?:using|insert) ([^;]+);", self.stock("usermaps", "template", "scripts", "zm", "template." + ext), re.M))
            self.assertEqual(want - set(re.findall(r"^#(?:using|insert) ([^;]+);", ours, re.M)), set())

    def test_zone_has_every_template_line(self):
        want = [ln.strip().replace("template", "zm_t") for ln in self.stock("usermaps", "template", "zone_source", "template.zone").splitlines() if "," in ln]
        for ln in want:
            self.assertIn(ln, N.zone_text("zm_t"))

    def test_entities_carry_the_template_keys(self):
        ours, theirs = {}, {}
        for store, text in ((ours, N.build_map(N.example_plan("zm_t"))[0]), (theirs, self.stock("map_source", "zm", "template.map"))):
            for k, _ in ents(text):
                store.setdefault((k["classname"], k.get("targetname") if k["classname"] == "script_struct" else ""), set()).update(k)
        for kind in (("worldspawn", ""), ("info_volume", ""), ("info_player_start", ""), ("volume_sun", ""), ("reflection_probe", ""),
                     ("actor_spawner_zm_factory_zombie", ""), ("script_struct", "initial_spawn_points"), ("script_struct", "player_respawn_point")):
            self.assertEqual(theirs[kind] - ours[kind], set(), kind)

    def test_theme_materials_exist(self):
        have = N.material_names(ROOT)
        self.assertEqual({m for t in N.THEMES.values() for m in t.values()} - have, set())


if __name__ == "__main__":
    unittest.main()
