"""PRELIVE-NACHT-102 v2 tests (Claude 10, 2026-12-07; Claude 1 decision: general own-map names, post-099, --expect harvest, --with).
  - bw_probe_session.is_test_name: TEST_PREFIXES or ^bw_own_[a-z0-9]+_coll; arm / force_tests_off / restore use it
  - kino_prelive_check.py --expect nacht / harvest (rules in prelive_expect_ownmap.py), row "e arm name"
  - --with <staged packages>: row "c planned set" (cell / slot / tile / switched-off clashes across the planned own-map set)
Temp copies only. The real-package tests only READ the staged / E: packages (skipped when absent) and use temp mods.
Run from tools/: py -3.12 -m unittest tests.test_prelive_nacht_102
"""
import contextlib
import hashlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_probe_session as P  # noqa: E402
import kino_prelive_check as K  # noqa: E402
import prelive_expect_ownmap as OM  # noqa: E402

CLEAN = lambda ff: {"assets": 1, "refs": 0, "defs": 2, "undefined": {}, "walk_error": None}
PROJECT = TOOLS.parent
REAL_NACHT = Path(os.environ.get("BW_NACHT_100", PROJECT / "staged" / "nacht_geo_100" / "bw_own_nacht_coll100"))
REAL_HARVEST = Path(os.environ.get("BW_HARVEST_COLL", "E:/zm_bo7_custom_ff/bw_own_harvest_coll"))
REAL_KINO = Path(os.environ.get("BW_KINO_COLL2D", "E:/zm_bo7_custom_ff/bw_own_theater_coll2d"))


class Names(unittest.TestCase):
    def test_is_test_name(self):
        yes = ["bw_coll_probe3b", "bw_native_test", "bw_own_theater_coll2d", "bw_own_nacht_coll100", "bw_own_harvest_coll",
               "bw_own_harvest_coll_slabs", "bw_own_mustafar2_coll"]
        no = ["bw_own_theater_00", "bw_own_prototype_things", "bw_own_harvest_feast_coll", "bw_own__coll", "bw_own_Nacht_coll",
              "blackwing_own_maps", "bw_walk_der", "", None, "xbw_own_nacht_coll"]
        for n in yes:
            self.assertTrue(P.is_test_name(n), n)
        for n in no:
            self.assertFalse(P.is_test_name(n), n)


class SessionBase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="bw102s_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.game = self.root / "cod25"
        self.mods_dir = self.game / "kronos" / "mods"
        self.mods_dir.mkdir(parents=True)
        env = {"BW_GAME_ROOT": str(self.game), "BW_BACKUP_DIR": str(self.root / "bk"),
               "BW_PROBE_STATE": str(self.root / "state" / "probe_session.json"), "BW_SESSION_LOGS": str(self.root / "sessions")}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.m = importlib.reload(P)
        self.addCleanup(importlib.reload, P)  # leave the module pointing at the default paths for the other classes
        r = mock.patch.object(self.m, "bo7_running", return_value=False)
        r.start()
        self.addCleanup(r.stop)

    def folder(self, name):
        d = self.mods_dir / name
        d.mkdir()
        (d / "mod.ff").write_bytes(b"ff")
        (d / "mod.json").write_text("{}", encoding="utf-8")
        return d

    def mods(self, enabled=None):
        mj = self.game / "kronos" / "mods.json"
        if enabled is not None:
            mj.write_text(json.dumps({"version": 1, "enabled": enabled}), encoding="utf-8")
        return json.loads(mj.read_text(encoding="utf-8"))

    def run_main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = self.m.main(list(argv))
        return rc, out.getvalue()


class Session(SessionBase):
    def test_force_tests_off_takes_own_map_floors(self):
        for n in ("bw_own_nacht_coll100", "bw_own_harvest_coll", "bw_own_theater_00", "bw_coll_probe3b"):
            self.folder(n)
        d = {"enabled": {"bw_own_harvest_coll_slabs": True}}
        names = self.m.force_tests_off(d, str(self.mods_dir))
        self.assertEqual(names, ["bw_coll_probe3b", "bw_own_harvest_coll", "bw_own_harvest_coll_slabs", "bw_own_nacht_coll100"])
        self.assertNotIn("bw_own_theater_00", d["enabled"])

    def test_arm_accepts_nacht_and_restore_switches_it_off(self):
        self.folder("bw_own_nacht_coll100")
        self.folder("bw_own_theater_00")
        self.mods({"bw_own_theater_00": True, "bw_own_nacht_coll100": False})
        rc, out = self.run_main("arm", "bw_own_nacht_coll100")
        self.assertEqual(rc, 0, out)
        e = self.mods()["enabled"]
        self.assertTrue(e["bw_own_nacht_coll100"])
        self.assertFalse(e["bw_own_theater_00"])  # no --keep-theater: Kino's zones OFF
        rc, out = self.run_main("restore")
        self.assertEqual(rc, 0, out)
        e = self.mods()["enabled"]
        self.assertFalse(e["bw_own_nacht_coll100"])
        self.assertTrue(e["bw_own_theater_00"])

    def test_arm_still_refuses_other_names(self):
        self.folder("bw_own_prototype_00")
        self.mods({"bw_own_prototype_00": True})
        rc, out = self.run_main("arm", "bw_own_prototype_00")
        self.assertEqual(rc, 2)
        self.assertIn("bw_own_<map>_coll", out)

    def test_theater_coll_unchanged(self):
        self.folder("bw_own_theater_coll2d")
        self.folder("bw_own_theater_00")
        self.mods({"bw_own_theater_00": True, "bw_own_theater_coll2d": False})
        rc, out = self.run_main("arm", "bw_own_theater_coll2d", "--keep-theater")
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.mods()["enabled"]["bw_own_theater_00"])
        self.run_main("restore")
        self.assertFalse(self.mods()["enabled"]["bw_own_theater_coll2d"])


class GateBase(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="bw102g_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.mods_dir = self.t / "kronos" / "mods"
        self.mods_dir.mkdir(parents=True)
        self.mods_json = self.t / "kronos" / "mods.json"
        for n in ("bw_own_theater_00", "bw_own_theater_01", "bw_coll_probe_tp"):
            (self.mods_dir / n).mkdir()
        self.write_mods({"bw_own_theater_00": True, "bw_own_theater_01": True, "bw_coll_probe_tp": False})

    def write_mods(self, enabled):
        self.mods_json.write_text(json.dumps({"enabled": enabled}), encoding="utf-8")

    def pkg(self, name, cell=497, slot=7, tile=None, host="66ceda55fdcfe33d", where="cand", zone_maps=("zm_sat_firefly",)):
        p = self.t / where / name
        p.mkdir(parents=True)
        ff = b"FF" + name.encode()
        (p / "mod.ff").write_bytes(ff)
        (p / "mod.json").write_text(json.dumps({"name": name, "zone_load": "per_map", "zone_maps": list(zone_maps),
                                                "collision_tiles_off": [host]}), encoding="utf-8")
        (p / "build_report.json").write_text(json.dumps({"sha256": hashlib.sha256(ff).hexdigest(), "collision_tiles_off": [host],
                                                         "tiles": [{"cell": cell, "slot": slot, "name": tile or ("t_" + name),
                                                                    "replaces_host_tile": host}]}), encoding="utf-8")
        return p

    def gate(self, pkg, expect, **kw):
        kw.setdefault("scanner", CLEAN)
        rows = K.gate(str(pkg), expect, mods_dir=str(self.mods_dir), mods_json=str(self.mods_json), **kw)
        return [r[0] for r in rows], {r[0]: (r[1], r[2]) for r in rows}

    @staticmethod
    def failed(rows):
        return {k for k, (s, _d) in rows.items() if s == "FAIL"}


class OwnMapExpects(GateBase):
    def test_nacht_and_harvest_pass(self):
        for expect, name in (("nacht", "bw_own_nacht_coll100"), ("harvest", "bw_own_harvest_coll")):
            with self.subTest(expect):
                order, rows = self.gate(self.pkg(name), expect)
                self.assertEqual(self.failed(rows), set(), rows)
                self.assertEqual(order[-2:], ["e plan (%s)" % expect, "e arm name"])

    def test_any_name_plan_but_arm_row_fails(self):
        order, rows = self.gate(self.pkg("harvest_floor_x"), "harvest")
        self.assertEqual(rows["e plan (harvest)"][0], "PASS")
        self.assertEqual(self.failed(rows), {"e arm name"})

    def test_keep_theater_fails(self):
        _o, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest", keep_theater=True)
        self.assertEqual(self.failed(rows), {"e plan (harvest)"})

    def test_model_zones_reported(self):
        self.write_mods({"bw_own_theater_00": True, "bw_own_harvest_00": True, "bw_own_harvest_coll_slabs": False, "bw_coll_probe_tp": False})
        _o, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest")
        self.assertIn("bw_own_harvest_*: 1 ON of 1", rows["e plan (harvest)"][1])  # the _coll test package is not a model zone

    def test_old_expects_unchanged(self):
        order, rows = self.gate(self.pkg("bw_own_theater_coll2b", cell=501, slot=11), "kino", keep_theater=True)
        self.assertEqual(order[-1], "e plan (kino)")
        self.assertNotIn("c planned set", order)
        self.assertEqual(self.failed(rows), set())
        order, _rows = self.gate(self.pkg("bw_coll_probe3b", cell=501, slot=11), "ashes")
        self.assertEqual(order[-1], "e plan (ashes)")

    def test_b_now_needs_keys_for_own_map_floor_folders(self):
        """an installed bw_own_<map>_coll folder without a key is ON in Kronos: check b now flags it (new behaviour)"""
        (self.mods_dir / "bw_own_harvest_coll").mkdir()
        _o, rows = self.gate(self.pkg("bw_own_nacht_coll100"), "nacht")
        self.assertIn("b explicit keys", self.failed(rows))
        self.assertIn("bw_own_harvest_coll", rows["b explicit keys"][1])


class PlannedSet(GateBase):
    def test_harvest_nacht_clash(self):
        nacht = self.pkg("bw_own_nacht_coll100", where="staged")
        order, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest", staged=[str(nacht)])
        self.assertEqual(order.index("c planned set"), order.index("c tile claims") + 1)
        self.assertEqual(self.failed(rows), {"c planned set"})
        d = rows["c planned set"][1]
        for want in ("cell 497 claimed by bw_own_harvest_coll, bw_own_nacht_coll100", "slot 7 claimed by",
                     "off 66ceda55fdcfe33d claimed by"):
            self.assertIn(want, d)

    def test_kino_harvest_moved_nacht_no_clash(self):
        kino = self.pkg("bw_own_theater_coll2d", cell=501, slot=11, host="1711024bfaa90e11", where="staged")
        nacht = self.pkg("bw_own_nacht_coll106", cell=465, slot=3, host="aaaa000000000001", where="staged")
        _o, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest", staged=[str(kino), str(nacht)])
        self.assertEqual(self.failed(rows), set(), rows)
        self.assertIn("staged: bw_own_theater_coll2d, bw_own_nacht_coll106", rows["c planned set"][1])
        self.assertIn("bw_own_nacht_coll106 465", rows["c planned set"][1])

    def test_staged_vs_enabled(self):
        inst = self.pkg("bw_coll_probe3b", cell=501, slot=11, host="1711024bfaa90e11", where="kronos/mods")
        self.write_mods({"bw_own_theater_00": True, "bw_coll_probe_tp": False, "bw_coll_probe3b": False, "bw_own_harvest_coll": False})
        other = self.pkg("bw_own_theater_coll2d", cell=501, slot=11, host="1711024bfaa90e11", where="staged")
        # the planned run enables only the candidate + helper; an installed-but-OFF package is not in the set
        _o, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest", staged=[str(other)])
        self.assertEqual(rows["c planned set"][0], "PASS", rows)
        _o, rows = self.gate(self.pkg("bw_own_nacht_coll100"), "nacht", staged=[str(other)], helper="bw_coll_probe3b")
        self.assertIn("cell 501 claimed by bw_coll_probe3b, bw_own_theater_coll2d", rows["c planned set"][1])
        self.assertTrue(inst.is_dir())

    def test_staged_replaces_installed_same_name(self):
        self.pkg("bw_coll_probe_tp", cell=501, slot=11, where="kronos/mods_tmp")
        shutil.rmtree(self.mods_dir / "bw_coll_probe_tp")
        shutil.move(str(self.t / "kronos/mods_tmp/bw_coll_probe_tp"), str(self.mods_dir / "bw_coll_probe_tp"))
        newer = self.pkg("bw_coll_probe_tp", cell=470, slot=4, host="bbbb000000000002", where="staged")
        _o, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest", helper="bw_coll_probe_tp", staged=[str(newer)])
        self.assertEqual(rows["c planned set"][0], "PASS", rows)
        self.assertIn("bw_coll_probe_tp 470", rows["c planned set"][1])

    def test_other_host_skipped_and_bad_paths(self):
        far = self.pkg("bw_own_x_coll", zone_maps=("zm_other",), where="staged")
        _o, rows = self.gate(self.pkg("bw_own_harvest_coll"), "harvest", staged=[str(far)])
        self.assertEqual(rows["c planned set"][0], "PASS")
        self.assertIn("other host, not checked: bw_own_x_coll", rows["c planned set"][1])
        _o, rows = self.gate(self.pkg("bw_own_nacht_coll100"), "nacht", staged=[str(self.t / "nope")])
        self.assertIn("no mod.json", rows["c planned set"][1])

    def test_candidate_listed_in_with_is_ignored_but_same_name_other_build_fails(self):
        cand = self.pkg("bw_own_harvest_coll")
        _o, rows = self.gate(cand, "harvest", staged=[str(cand)])
        self.assertEqual(rows["c planned set"][0], "PASS")
        dup = self.pkg("bw_own_harvest_coll", where="staged")
        _o, rows = self.gate(cand, "harvest", staged=[str(dup)])
        self.assertIn("two builds of one package", rows["c planned set"][1])

    def test_with_works_for_kino_too(self):
        nacht = self.pkg("bw_own_nacht_coll100", where="staged")
        order, rows = self.gate(self.pkg("bw_own_theater_coll2d", cell=501, slot=11, host="1711024bfaa90e11"), "kino",
                                keep_theater=True, staged=[str(nacht)])
        self.assertIn("c planned set", order)
        self.assertEqual(rows["c planned set"][0], "PASS")

    def test_cli(self):
        nacht = self.pkg("bw_own_nacht_coll100", where="staged")
        base = [str(self.pkg("bw_own_harvest_coll")), "--expect", "harvest", "--mods-dir", str(self.mods_dir),
                "--mods-json", str(self.mods_json), "--no-scan"]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = K.main(base)
        self.assertEqual(rc, 0, out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = K.main(base + ["--with", str(nacht), "--json"])
        self.assertEqual(rc, 1)
        self.assertEqual([r["check"] for r in json.loads(out.getvalue())["rows"] if r["result"] == "FAIL"], ["c planned set"])


@unittest.skipUnless(all((p / "mod.ff").is_file() for p in (REAL_NACHT, REAL_HARVEST, REAL_KINO)), "real packages not present")
class RealPackages(GateBase):
    """Claude 12's Nacht 100, Claude 2's Harvest, coll2d (read only), temp mods, the real undefined-reference scan"""

    def test_real_harvest_alone_passes(self):
        _o, rows = self.gate(REAL_HARVEST, "harvest", scanner=K.run_scan)
        self.assertEqual(self.failed(rows), set(), rows)

    def test_real_nacht_alone_passes(self):
        _o, rows = self.gate(REAL_NACHT, "nacht", scanner=K.run_scan)
        self.assertEqual(self.failed(rows), set(), rows)

    def test_real_planned_set_finds_the_497_clash(self):
        _o, rows = self.gate(REAL_HARVEST, "harvest", staged=[str(REAL_KINO), str(REAL_NACHT)])
        self.assertEqual(self.failed(rows), {"c planned set"})
        self.assertIn("cell 497 claimed by bw_own_harvest_coll, bw_own_nacht_coll100", rows["c planned set"][1])
        self.assertNotIn("501", rows["c planned set"][1].split("|")[0])

    def test_real_kino_plus_harvest_no_clash(self):
        _o, rows = self.gate(REAL_HARVEST, "harvest", staged=[str(REAL_KINO)])
        self.assertEqual(rows["c planned set"][0], "PASS", rows)


# ZONE-NAME-GATE-301 (Claude 4): these tests arm fake mod.ff bytes; the zone gate itself is tested in
# tests/test_zone_gate_301.py, so here the check always passes.
_ZG_PATCH = None


def setUpModule():
    global _ZG_PATCH
    import bw_zone_gate
    _ZG_PATCH = mock.patch.object(bw_zone_gate, "check", lambda mod_ff, folder: {
        "ok": True, "zone": "kmod_" + str(folder), "internal": None, "failed": []})
    _ZG_PATCH.start()


def tearDownModule():
    _ZG_PATCH.stop()


if __name__ == "__main__":
    unittest.main()
