"""Tests for the Map Maker's BO3 target (tools/export_to_bo3.py, tools/bo3_model_map.py, map_maker_core build --target bo3).

    py -3.12 -m unittest tools/tests/test_export_to_bo3.py -v      (from blackwing_bo7_prototype)

Writes only under D:\\zm_bo7_staging\\bo3_export\\_selftest (and a temp folder). Never runs the BO3 linker / Radiant and
never touches the owner's BO3 project or usermaps (read only: his model names).
Checks: the written .map parses back (iwmap 4, numbered entities, brushes with valid winding, balanced braces), a
serialise -> parse -> serialise round trip, coordinates equal the BO3 source (Mustafar start room:
data\\maps\\startroom_bo3_mustafar.json) and a generated template map, prefab vs whole-map contents, prop name mapping.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import export_to_bo3 as E  # noqa: E402
import bo3_model_map as MM  # noqa: E402
import map_maker_core as M  # noqa: E402

OUT = os.path.join(E.OUT_ROOT, "_selftest")
MUS = "imp_mustafar_start_zm_sat_mantis"
BO3_TRUTH = os.path.join(E.MAPS_DIR, "startroom_bo3_mustafar.json")


def read(path, enc="utf-8"):
    with open(path, encoding=enc) as f:
        return f.read()


def ents_of(path):
    with open(path, encoding="ascii") as f:
        return E.parse_map(f.read())[1]


def keys(e):
    return dict(e["keys"])


def origin(e):
    return tuple(float(v) for v in keys(e)["origin"].split())


def serialise(header, ents):
    """parsed entities -> iwmap text (no guids): the round-trip check"""
    L = list(header)
    for i, e in enumerate(ents):
        L += ["// entity %d" % i, "{"] + ['"%s" "%s"' % kv for kv in e["keys"]]
        for j, b in enumerate(e["brushes"]):
            L += ["// brush %d" % j, "{"]
            for p0, p1, p2, mat, _n in b:
                L.append(" ".join("( %s )" % " ".join(E.fmt(c) for c in p) for p in (p0, p1, p2))
                         + " %s 128 128 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0" % mat)
            L.append("}")
        L.append("}")
    return "\n".join(L) + "\n"


def brush_box(b):
    pts = [p for f in b for p in f[:3]]
    return tuple(min(p[k] for p in pts) for k in range(3)) + tuple(max(p[k] for p in pts) for k in range(3))


class Bo3Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shutil.rmtree(OUT, ignore_errors=True)
        cls.tmp = tempfile.mkdtemp(prefix="bw_bo3_export_")
        # a template map exactly as File > New map > From template makes it (map_generate), saved to a temp file
        import map_generate as G
        cls.tpl = G.generate("classic", "small", seed=5, host="zm_sat_firefly", log=lambda *a: None, checks=False)
        cls.tpl_path = os.path.join(cls.tmp, "bw_selftest_template.json")
        with open(cls.tpl_path, "w", encoding="utf-8") as f:
            json.dump(cls.tpl, f)
        with open(os.path.join(E.MAPS_DIR, MUS + ".json"), encoding="utf-8") as f:
            cls.mus = json.load(f)
        with open(BO3_TRUTH, encoding="utf-8") as f:
            cls.truth = json.load(f)
        q = lambda *a: None  # noqa: E731
        cls.r_tpl_map = E.run([cls.tpl_path, "--kind", "map", "--out-root", os.path.join(OUT, "map")], log=q)[0]
        cls.r_tpl_pre = E.run([cls.tpl_path, "--kind", "prefab", "--out-root", os.path.join(OUT, "prefab")], log=q)[0]
        cls.r_mus = M.build_bo3(MUS, "prefab", ["--out-root", os.path.join(OUT, "prefab")])[0]
        cls.r_mus_map = E.run([MUS, "--kind", "map", "--out-root", os.path.join(OUT, "map")], log=q)[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- the file itself ----
    def test_all_exports_validate(self):
        for r in (self.r_tpl_map, self.r_tpl_pre, self.r_mus, self.r_mus_map):
            self.assertTrue(r["ok"], (r["map"], r["problems"]))
            self.assertTrue(os.path.normcase(r["map"]).startswith(os.path.normcase(E.OUT_ROOT)))

    def test_prefab_path(self):
        for r in (self.r_tpl_pre, self.r_mus):
            self.assertTrue(r["map"].replace("\\", "/").endswith("map_source/_prefabs/blackwing/%s.map" % r["key"]), r["map"])
            zone = os.path.join(r["out_dir"], r["key"] + "_add_to_zone.zone")
            self.assertTrue(os.path.isfile(zone))
            self.assertTrue(os.path.isfile(os.path.join(r["out_dir"], "zone_links.gsc")))
            self.assertIn("Import Prefab", read(os.path.join(r["out_dir"], "README.md"), "utf-8"))

    def test_parse_structure(self):
        for r in (self.r_tpl_map, self.r_tpl_pre, self.r_mus):
            text = read(r["map"], "ascii")
            self.assertTrue(text.startswith("iwmap 4"))
            self.assertEqual(text.count("{"), text.count("}"))
            header, ents = E.parse_map(text)
            self.assertEqual(keys(ents[0])["classname"], "worldspawn")
            for e in ents:
                for b in e["brushes"]:
                    self.assertIsNone(E.check_brush(b))
            guids = re.findall(r'guid "(\{[0-9A-F-]+\})"', text)
            self.assertEqual(len(guids), len(set(guids)), "guids must be unique")

    def test_round_trip(self):
        text = read(self.r_tpl_pre["map"], "ascii")
        h, ents = E.parse_map(text)
        t2 = serialise(h, ents)
        h2, ents2 = E.parse_map(t2)
        self.assertEqual(len(ents), len(ents2))
        for a, b in zip(ents, ents2):
            self.assertEqual(a["keys"], b["keys"])
            self.assertEqual([[f[:4] for f in br] for br in a["brushes"]], [[f[:4] for f in br] for br in b["brushes"]])
        self.assertEqual(serialise(h2, ents2), t2)

    def test_deterministic(self):
        before = read(self.r_tpl_pre["map"], "ascii")
        r = E.run([self.tpl_path, "--kind", "prefab", "--out-root", os.path.join(OUT, "prefab")], log=lambda *a: None)[0]
        self.assertEqual(read(r["map"], "ascii"), before)

    def test_prefab_vs_map_contents(self):
        cls_pre = {keys(e)["classname"] for e in ents_of(self.r_tpl_pre["map"])}
        cls_map = {keys(e)["classname"] for e in ents_of(self.r_tpl_map["map"])}
        for c in ("volume_sun", "umbra_volume", "reflection_probe", "actor_spawner_zm_factory_zombie"):
            self.assertNotIn(c, cls_pre)
            self.assertIn(c, cls_map)
        for c in ("info_player_start", "info_volume", "trigger_use", "script_brushmodel", "script_struct"):
            self.assertIn(c, cls_pre)

    # ---- coordinates: Mustafar start room = the BO3 source ----
    def test_mustafar_player_spawns_match_bo3(self):
        ents = ents_of(self.r_mus["map"])
        ps = [e for e in ents if keys(e)["classname"] == "info_player_start"]
        self.assertEqual(len(ps), 1)
        t0 = self.truth["player_spawns"][0]
        o = origin(ps[0])
        self.assertEqual((o[0], o[1]), (float(t0[0]), float(t0[1])))
        self.assertEqual(keys(ps[0])["angles"], "0 %s 0" % E.fmt(t0[3]))
        init = {(origin(e)[0], origin(e)[1]) for e in ents if keys(e).get("targetname") == "initial_spawn_points"}
        truth = {(float(p[0]), float(p[1])) for p in self.truth["player_spawns"]}
        self.assertEqual(init, truth)

    def test_mustafar_zombie_spawns_match_bo3(self):
        ents = ents_of(self.r_mus["map"])
        risers = {(origin(e)[0], origin(e)[1], origin(e)[2]) for e in ents
                  if keys(e)["classname"] == "script_struct" and keys(e).get("script_noteworthy") == "riser_location"}
        bo3 = [z for z in self.mus["zombie_spawns"] if z.get("from") == "bo3"]
        self.assertGreater(len(bo3), 0)
        for z in bo3:       # every BO3 spawner struct the start room kept is in the prefab at its BO3 spot
            self.assertIn(tuple(float(c) for c in z["pos"]), risers)
        truth = {(float(z[0]), float(z[1])) for z in self.truth["zombie_spawns"]}
        self.assertTrue(truth >= {(float(z["pos"][0]), float(z["pos"][1])) for z in bo3})

    def test_mustafar_box_and_rooms(self):
        ents = ents_of(self.r_mus["map"])
        box = [e for e in ents if keys(e)["classname"] == "zbarrier_zmcore_MagicBox"]
        self.assertEqual(len(box), 1)
        self.assertEqual(origin(box[0])[:2], (-640.0, -3748.0))     # start_chest in the BO3 map
        cost = [keys(e) for e in ents if keys(e).get("targetname") == "treasure_chest_use"][0]["zombie_cost"]
        self.assertEqual(cost, "950")
        self._rooms_match(ents, self.mus)

    def _rooms_match(self, ents, proj):
        world = ents[0]["brushes"]
        floors = {tuple(round(c, 3) for c in brush_box(b)) for b in world}
        for r in proj["rooms"]:
            b = r["bounds"]
            fz = float(b["floor_z"])
            self.assertIn((b["x0"], b["y0"], fz - E.FLOOR_THICK, b["x1"], b["y1"], fz), floors, r["id"])
        vols = [e for e in ents if keys(e)["classname"] == "info_volume"]
        self.assertEqual({keys(v)["targetname"] for v in vols}, {r["zone"] for r in proj["rooms"]})
        for v in vols:
            boxes = {brush_box(b)[:2] + brush_box(b)[3:5] for b in v["brushes"]}
            want = {(r["bounds"]["x0"], r["bounds"]["y0"], r["bounds"]["x1"], r["bounds"]["y1"])
                    for r in proj["rooms"] if r["zone"] == keys(v)["targetname"]}
            self.assertEqual(boxes, want)

    # ---- coordinates: template map ----
    def test_template_layout(self):
        ents = ents_of(self.r_tpl_pre["map"])
        self._rooms_match(ents, self.tpl)
        doors = [keys(e) for e in ents if keys(e).get("targetname") == "zombie_door"]
        self.assertEqual({(d["target"], int(d["zombie_cost"])) for d in doors},
                         {(d["id"], int(d["price"])) for d in self.tpl["doors"]})
        slabs = {keys(e)["targetname"] for e in ents if keys(e)["classname"] == "script_brushmodel"}
        self.assertTrue({d["id"] for d in self.tpl["doors"]} <= slabs)
        spots = {(origin(e)[0], origin(e)[1]) for e in ents if "origin" in keys(e)}
        for lay in ("perks", "buys", "zombie_spawns"):
            for o in self.tpl[lay]:
                self.assertIn((float(o["pos"][0]), float(o["pos"][1])), spots, (lay, o["id"]))
        gsc = read(os.path.join(self.r_tpl_pre["out_dir"], "zone_links.gsc"), "ascii")
        for d in self.tpl["doors"]:
            if d.get("zone_a") and d.get("zone_b") and d["zone_a"] != d["zone_b"]:
                self.assertIn('"%s", "%s"' % (d["zone_a"], d["zone_b"]), gsc)

    # ---- props ----
    def test_props_and_zone_lines(self):
        ents = ents_of(self.r_mus["map"])
        props = [keys(e) for e in ents if keys(e)["classname"] == "script_model"]
        self.assertEqual(len(props), len(self.mus["props"]))
        for p in props:
            self.assertFalse(p["model"].startswith("model_"), p["model"])
            self.assertIsNone(re.search(r"_\d+$", p["model"]), p["model"])
        zone = read(os.path.join(self.r_mus["out_dir"], self.r_mus["key"] + "_add_to_zone.zone"), "ascii")
        for m in {p["model"] for p in props}:
            self.assertIn("xmodel,%s" % m, zone)
        mp = [keys(e) for e in ents_of(self.r_mus_map["map"]) if keys(e)["classname"] == "misc_model"]
        self.assertEqual(len(mp), len(self.mus["props"]))

    def test_model_map(self):
        self.assertEqual(MM.norm("model_zm_mus_prop_crate_248"), "zm_mus_prop_crate")
        self.assertEqual(MM.norm("p7_crate_plastic_tech_01"), "p7_crate_plastic_tech_01")
        self.assertEqual(MM.norm("p7_crate_wood_01__4"), "p7_crate_wood_01")
        self.assertEqual(MM.norm("zm_mus_prop_crate_7", {"zm_mus_prop_crate"}), "zm_mus_prop_crate")
        mm = {"manual": {"a_b": "x"}, "bo7_to_bo3": {"c_d": "y"}, "keywords": [["crate", "z"]], "_known": set()}
        self.assertEqual(MM.lookup_bo7("a_b", mm), ("x", "manual"))
        self.assertEqual(MM.lookup_bo7("c_d", mm), ("y", "learned"))
        self.assertEqual(MM.lookup_bo7("sat_big_crate_01", mm), ("z", "keyword:crate"))
        self.assertEqual(MM.lookup_bo7("sat_crates_01", mm), ("", "none"))       # whole words only
        self.assertEqual(MM.resolve({"bo3_model": "", "bo7_model": "c_d"}, mm), ("y", "learned"))
        self.assertTrue(os.path.isfile(MM.MAP_FILE), "run: py -3.12 tools\\bo3_model_map.py build")


if __name__ == "__main__":
    unittest.main()
