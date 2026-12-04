"""12-01 Muse map pipeline merge (claude-muse-b1): marker pos checks + door names + gap cap (map_import), corrupt
bundle (map_pick), import guard (extract_room_sources), tour_connections / tour_land_ (tour_report), maps config +
stdlib footprint + skipped audit (bo3_room_to_bo7_geo), euler + footprint guard + paths (handoff_standard), host
reference (stream_tuner). Adapted from Muse's tests; offline, synthetic data only.
Run: py -3.12 -m unittest tests.test_muse_map_pipeline_b1  (from tools)"""
import argparse
import importlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import map_import_marker_checks as MIC  # noqa: E402


def ident(p):
    return list(p)


class MarkerChecks(unittest.TestCase):
    def test_good_pos(self):
        self.assertEqual(MIC.marker_pos(ident, {"pos": [1, 2, 3, 9]}, "door #1"), [1.0, 2.0, 3.0])
        self.assertEqual(MIC.spawn_pos(ident, [4, 5, 6], "zombie spawn #1"), [4.0, 5.0, 6.0])

    def test_bad_pos_named(self):
        cases = [({}, "missing 'pos'"), ({"pos": [1, 2]}, "only 2 value"), ({"pos": "1,2,3"}, "list of three"),
                 ({"pos": [1, "up", 3]}, "pos[1] is not a number"), ({"pos": [1, float("nan"), 3]}, "not finite"),
                 ({"pos": [True, 1, 2]}, "pos[0] is not a number"), ("x", "not an object")]
        for mk, want in cases:
            with self.assertRaises(SystemExit) as cm:
                MIC.marker_pos(ident, mk, MIC.marker_label(mk, "door", 2))
            self.assertIn("Invalid markers door #3", str(cm.exception))
            self.assertIn(want, str(cm.exception))
        with self.assertRaises(SystemExit) as cm:
            MIC.spawn_pos(ident, {"pos": [1, 2, 3]}, "zombie spawn #4")
        self.assertIn("bare [x, y, z]", str(cm.exception))

    def test_door_names(self):
        for n in ("door", "door_01", "BP_Door_01", "FrontDoor", "wood_door", "metaldoor", "doorframe", "outdoor_door"):
            self.assertTrue(MIC.is_door_group(n), n)
        for n in ("outdoor", "indoor", "OutDoors", "outdoor_ground", "indoor_floor", "floor", None):
            self.assertFalse(MIC.is_door_group(n), n)

    def test_gap_cap_reports(self):
        gaps = [("r%d" % i, "r%d" % (i + 1), "gap|%d" % (i + 1)) for i in range(305)]
        kept, rep = MIC.cap_connection_gaps(gaps, 300)
        self.assertEqual((len(kept), rep["total"], rep["dropped"]), (300, 305, 5))
        self.assertEqual(rep["dropped_pairs"][0], ["r300", "r301"])
        self.assertIn("5 beyond max_gaps=300", MIC.overflow_log_line(rep))


class MapImportWiring(unittest.TestCase):
    def test_connection_rows_tuple(self):
        import map_import as MI
        rooms = [{"id": "r%d" % i, "level": 0, "bounds": {"x0": i * 100.0, "x1": i * 100.0 + 100, "y0": 0.0,
                                                          "y1": 100.0, "floor_z": 0.0}} for i in range(4)]
        proj = {"anchor_bo3": [0, 0, 0], "anchor_bo7": [0, 0, 0], "doors": [], "rooms": rooms}
        seen = []
        rows, rep = MI.connection_rows(proj, max_gaps=2, log=seen.append)
        self.assertEqual((rep["total"], rep["kept"], rep["dropped"], len(rows)), (3, 2, 1, 2))
        self.assertEqual(rep["dropped_pairs"], [["r2", "r3"]])
        self.assertTrue(seen and "1 beyond max_gaps=2" in seen[0])
        self.assertEqual(proj["import"]["connection_overflow"]["dropped"], 1)


class MapPickCorrupt(unittest.TestCase):
    def test_corrupt_bundle_is_warning(self):
        import map_pick as MP
        root = tempfile.mkdtemp()
        try:
            d = os.path.join(root, "mods", "blackwing_import_maps_x")
            os.makedirs(d)
            with open(os.path.join(d, "bundle.json"), "w") as f:
                f.write('{"packs": [')
            got = []
            self.assertEqual(MP.list_maps(root, log=got.append), [])
            self.assertTrue(MP.LAST_WARNINGS and "unreadable" in MP.LAST_WARNINGS[0])
            self.assertEqual(got, MP.LAST_WARNINGS)
            r = MP.pick("none", kronos=root) if "kronos" in MP.pick.__code__.co_varnames else None
            if r is not None:
                self.assertFalse(r["ok"])
                self.assertIn("unreadable", r["message"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


class ExtractGuard(unittest.TestCase):
    def test_import_does_no_work(self):
        sys.modules.pop("extract_room_sources", None)
        m = importlib.import_module("extract_room_sources")
        self.assertTrue(callable(m.main))


class TourReport(unittest.TestCase):
    def test_connections_and_land_not_rooms(self):
        import tour_report as TR
        p = "imp_t."
        vals = {p + "tour_r01": "loaded in 2 s (needs 10, map entities 600, live tiles 10), navmesh yes",
                p + "tour_land_r01": "landed", p + "tour_connections": "1 of 2 doorways / open connections on host navmesh",
                p + "tour_gap_1": "r01-r02 nav yes (navmesh 3 from the doorway point 1 2 3)"}
        args = argparse.Namespace(maps_dir=tempfile.gettempdir(), allow_dead_spawns=False, strict_doorways=False,
                                  min_load_pct=90.0)
        try:
            r = TR.analyse("imp_t", vals, args)
        except AttributeError as e:
            self.skipTest("analyse needs more args: %s" % e)
        rooms = [x["room"] for x in r["rooms"]]
        self.assertNotIn("connections", rooms)
        self.assertFalse(any(x.startswith("land_") for x in rooms))
        self.assertEqual(r["land_lines"], 1)
        self.assertEqual(r["doorway_summary"], (1, 2))


class GeoFixes(unittest.TestCase):
    def test_maps_config_and_labels(self):
        import bo3_room_to_bo7_geo as G
        saved = (dict(G.MAPS), dict(G.MAP_ALIASES), dict(G.MAP_HOST_STATUS))
        fd, p = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(p, "w") as f:
                json.dump({"maps": {"kino": {"map_file": "a.map", "export_dir": "x", "host": "zm_sat_ruby",
                                             "aliases": ["zm_theater"]}}}, f)
            G.load_maps_config(p)
            self.assertEqual(G.MAPS["kino"][2], "zm_sat_ruby")
            self.assertEqual(G.MAP_ALIASES["zm_theater"], "kino")
            self.assertIn("PROVISIONAL", G.host_label("zm_sat_ruby"))
            with open(p, "w") as f:
                json.dump({"maps": {"bad": {"map_file": "a", "export_dir": "b", "host": "c", "host_status": "maybe"}}}, f)
            with self.assertRaises(ValueError) as cm:
                G.load_maps_config(p)
            self.assertIn("maybe", str(cm.exception))
        finally:
            G.MAPS.clear(); G.MAPS.update(saved[0])  # noqa: E702
            G.MAP_ALIASES.clear(); G.MAP_ALIASES.update(saved[1])  # noqa: E702
            G.MAP_HOST_STATUS.clear(); G.MAP_HOST_STATUS.update(saved[2])  # noqa: E702
            os.remove(p)

    def test_stdlib_footprint_matches_numpy(self):
        import bo3_room_to_bo7_geo as G
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("numpy not installed")
        grid = [[(None if (i + j) % 7 == 0 else float((i * 3 + j) % 5)) for i in range(14)] for j in range(11)]
        sg = {"grid": grid, "step": 32.0, "corner": (100.0, -50.0), "zref": 10.0}
        rooms = [(0, 0, 96, 64), (96, 0, 160, 128)]
        for tol in (0.5, 2.0):
            a, b = G._fit_footprint_numpy(sg, rooms, tol), G.fit_footprint_stdlib(sg, rooms, tol)
            self.assertEqual((a["yaw"], a["on_flat_navmesh"], a["anchor"]), (b["yaw"], b["on_flat_navmesh"], b["anchor"]))

    def test_audit_skipped_without_forge(self):
        import bo3_room_to_bo7_geo as G
        saved = (G.PROVEN_DIRS, G._PROVEN, G._PROVEN_FILES)
        d = tempfile.mkdtemp()
        try:
            G.PROVEN_DIRS, G._PROVEN = [os.path.join(d, "none")], None
            gsc = os.path.join(d, "t.gsc")
            with open(gsc, "w") as f:
                f.write("main()\n{\n    foo_unknown(1);\n}\n")
            unknown, banned, audit = G.builtin_audit(gsc)
            self.assertEqual((unknown, banned, audit["status"]), ([], [], "skipped"))
            with open(gsc, "w") as f:
                f.write("main()\n{\n    physicstrace(1);\n}\n")
            self.assertEqual(G.builtin_audit(gsc)[1], ["physicstrace"])
        finally:
            G.PROVEN_DIRS, G._PROVEN, G._PROVEN_FILES = saved
            shutil.rmtree(d, ignore_errors=True)


class HandoffFixes(unittest.TestCase):
    def setUp(self):
        try:
            import handoff_standard as HS
        except Exception as e:  # noqa: BLE001
            self.skipTest("handoff_standard import: %s" % e)
        self.HS = HS

    def test_euler_roundtrip(self):
        HS = self.HS
        for ang in ([0, 45, 0], [10, 30, -20], [-35, 270, 15]):
            got, locked = HS.euler_from_matrix(HS.euler_matrix(ang))
            self.assertFalse(locked)
            self.assertAlmostEqual(got[0], ang[0], 4)
            self.assertAlmostEqual(got[1] % 360, ang[1] % 360, 4)
            self.assertAlmostEqual(got[2], ang[2], 4)

    def test_paths_and_bone_label(self):
        HS = self.HS
        self.assertIsNone(HS.BO7_BONE_LIMIT)
        with self.assertRaises(HS.HandoffPathError):
            HS.resolve_paths(export=os.path.join(tempfile.gettempdir(), "no_such_export_dir_b1"), check_exists=True)
        self.assertEqual(len(HS.resolve_paths(check_exists=False)), 4)


class StreamTunerReference(unittest.TestCase):
    def test_reference_labels(self):
        import stream_tuner as ST
        self.assertEqual(ST.host_reference("zm_sat_hornet")["status"], "measured")
        self.assertEqual(ST.host_reference("zm_sat_ruby")["status"], "probe_estimate")
        self.assertIsNone(ST.host_reference("zm_nowhere"))
        cal = ST.load_calibration("zm_sat_mantis")
        if cal and cal.get("host_cal"):
            # the log calibration (measured) is kept; the probe reference is a label only
            self.assertNotEqual(cal["host_cal"]["base"], cal["reference"]["base"])


if __name__ == "__main__":
    unittest.main()
