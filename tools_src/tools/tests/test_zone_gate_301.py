"""ZONE-NAME-GATE-301 (Claude 4, 2026-12-07): mod.ff install paths refuse a zone that is not kmod_<target folder>.
Offline: temp folders only; never reads or writes the game. Run from tools: py -3.12 -m unittest tests.test_zone_gate_301"""
import glob as _glob
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_zone_gate as ZG  # noqa: E402
import custom_ff_core as C  # noqa: E402

FIX = TOOLS / "tests" / "data" / "zone_301_bw_coll_probe1.ff"     # a real 40 KB zone, valid as kmod_bw_coll_probe1
GOOD = "bw_coll_probe1"


class Tmp(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="zg301_"))
        self.addCleanup(shutil.rmtree, self.t, True)

    def mod(self, name, ff=FIX):
        d = self.t / "src" / name
        d.mkdir(parents=True)
        shutil.copyfile(ff, d / "mod.ff")
        (d / "mod.json").write_text("{}", encoding="utf-8")
        return d


class Gate(Tmp):
    def test_fixture_passes_for_its_folder(self):
        r = ZG.check(str(FIX), GOOD)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["internal"], "kmod_" + GOOD)

    def test_wrong_folder_refused(self):
        r = ZG.check(str(FIX), "bw_own_theater_coll2d")
        self.assertFalse(r["ok"])
        self.assertIn("stream_name_matches", r["failed"])
        with self.assertRaises(ZG.ZoneGateRefused):
            ZG.require(str(FIX), "bw_own_theater_coll2d")

    def test_folder_path_uses_its_basename(self):
        self.assertTrue(ZG.check(str(FIX), str(self.t / "x" / GOOD) + os.sep)["ok"])

    def test_missing_and_garbage_refused(self):
        bad = self.t / "junk.ff"
        bad.write_bytes(b"\0" * 4096)
        for p in (str(self.t / "none.ff"), str(bad)):
            r = ZG.check(p, GOOD)
            self.assertFalse(r["ok"], p)
            self.assertTrue(r["failed"][0].startswith("unreadable"), r)

    def test_renamed_zone_passes_for_the_new_folder(self):
        z = C.Zone(FIX.read_bytes())
        z.rename("kmod_bw_other")
        p = self.t / "renamed.ff"
        p.write_bytes(bytes(z.d))
        self.assertTrue(ZG.check(str(p), "bw_other")["ok"])
        self.assertFalse(ZG.check(str(p), GOOD)["ok"])

    def test_require_dir(self):
        self.assertIsNone(ZG.require_dir(str(self.t)))                     # no mod.ff: not a zone folder
        self.assertTrue(ZG.require_dir(str(self.mod(GOOD)))["ok"])
        with self.assertRaises(ZG.ZoneGateRefused):
            ZG.require_dir(str(self.mod("bw_wrong")))

    def test_cli_exit_codes(self):
        with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(ZG.main([str(FIX), GOOD]), 0)
            self.assertEqual(ZG.main([str(FIX), "bw_wrong"]), 3)
            self.assertEqual(ZG.main([]), 2)


class ClassPagePut(Tmp):
    def test_put_refuses_before_any_copy(self):
        import class_page_core as K
        mods, bk = self.t / "mods", self.t / "bk"
        mods.mkdir()
        with mock.patch.object(K, "bo7_running", lambda: False):
            with self.assertRaises(ZG.ZoneGateRefused):
                K.put(str(self.mod("bw_wrong")), str(mods), str(bk))
            self.assertEqual(os.listdir(mods), [])
            to, _ = K.put(str(self.mod(GOOD)), str(mods), str(bk))
        self.assertTrue(os.path.isfile(os.path.join(to, "mod.ff")))


class GateBeforeCopy(unittest.TestCase):
    """the gate must run before the first write in each install path"""
    def order(self, rel, gate, write):
        s = (TOOLS / rel).read_text(encoding="utf-8")
        self.assertIn(gate, s, rel)
        self.assertIn(write, s, rel)
        self.assertLess(s.index(gate), s.index(write), "%s: gate after the copy" % rel)

    def test_own_map_play(self):
        self.order("own_map_play.py", "ZG.require_dir(os.path.join(zones, f), f)", "for n in old:\n        shutil.rmtree")
        s = (TOOLS / "own_map_play.py").read_text(encoding="utf-8")
        self.assertLess(s.index("ZG.require_dir(os.path.join(zones, f), f)"), s.index("    if dry:\n        return {'copy'"),
                        "a dry run must also report a misnamed zone")

    def test_own_map_pack(self):
        self.order("own_map_pack.py", "ZG.require(os.path.join(ff, n, 'mod.ff'), n)", "shutil.copyfile(os.path.join(ff, n, x)")
        self.order("own_map_pack.py", "ZG.require_dir(os.path.join(zones, f), f)", "            shutil.rmtree(os.path.join(mods, n))\n    for i, f")

    def test_probe_session(self):
        self.order("bw_probe_session.py", "ZG.require(src_ff, a.name)", "shutil.copytree(a.src, dst)")
        self.order("bw_probe_session.py", "ZG.require_dir(dst, a.name)", "bk = backup(\"arm_\" + a.name)")


class Audit(Tmp):
    def run_audit(self, live):
        import bw_zone_audit as A
        kr = self.t / "kronos"
        (kr / "mods").mkdir(parents=True)
        (kr / "Logs").mkdir()
        (kr / "Logs" / "stock_mod_zones.log").write_text("", encoding="utf-8")
        en = {}
        for folder, on in live:
            (kr / "mods" / folder).mkdir()
            shutil.copyfile(FIX, kr / "mods" / folder / "mod.ff")
            en[folder] = on
        (kr / "mods.json").write_text(json.dumps({"enabled": en}), encoding="utf-8")
        real = _glob.glob
        inside = lambda pat, **kw: real(pat, **kw) if str(self.t) in pat else []   # never scan the real staged / E: trees
        with mock.patch.object(A, "KR", str(kr)), mock.patch.object(A.glob, "glob", inside), redirect_stdout(io.StringIO()):
            rc = A.main(["--out", str(self.t / "out")])
        return rc, json.loads((self.t / "out" / "zone_audit.json").read_text(encoding="utf-8"))

    def test_pass_when_enabled_zones_match(self):
        rc, out = self.run_audit([(GOOD, True), ("bw_wrong_off", False)])
        self.assertEqual(rc, 0)
        self.assertEqual({r["folder"]: r["pass"] for r in out["rows"]}, {GOOD: True, "bw_wrong_off": False})

    def test_fail_when_an_enabled_zone_is_misnamed(self):
        rc, _ = self.run_audit([(GOOD, True), ("bw_wrong_on", True)])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
