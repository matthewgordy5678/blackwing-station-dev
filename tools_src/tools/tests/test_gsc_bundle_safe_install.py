"""gsc_bundle.install (12-22): not into a running game, all or nothing. Nothing is compiled. Run: py -3.12 -B tools/tests/test_gsc_bundle_safe_install.py"""
import os
import sys
import tempfile
import unittest

import importlib.util
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_backup
import test_everything_core


def isolated_bundle(root):
    # Discovery can have already imported the production module. Never use its globals.
    spec = importlib.util.spec_from_file_location("isolated_bundle", TOOLS / "gsc_bundle.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, BW_GSCBUNDLE_KRONOS=str(root / "k"),
                    BW_GSCBUNDLE_WORKBENCH=str(root / "wb"), BW_BACKUPS=str(root / "b")):
        spec.loader.exec_module(module)
    for key in ("KRONOS", "MOD", "SCRIPTS", "COMPILED", "WORKBENCH", "STAGE", "CONFIG", "DATA", "STATE"):
        if not Path(getattr(module, key)).resolve().is_relative_to(root):
            raise RuntimeError("Unsafe bundle test path: " + key)
    if not Path(module.src_dir()).resolve().is_relative_to(root):
        raise RuntimeError("Unsafe source path")
    return module


def put(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def tree():
    out = {}
    for r, _d, fs in os.walk(G.MOD):
        for f in fs:
            with open(os.path.join(r, f), "rb") as fh:
                out[os.path.relpath(os.path.join(r, f), G.MOD)] = fh.read()
    return out


class T(unittest.TestCase):
    def setUp(self):
        global G
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="bw_bundle_test_"))).resolve()
        G = isolated_bundle(root)
        self.enterContext(patch.object(test_everything_core, "enqueue", return_value=None))
        for n in ("zm_bwb_a", "zm_bwb_b"):
            put(os.path.join(G.SCRIPTS, n + ".gsc"), "old " + n)
            put(os.path.join(G.COMPILED, n + ".gscc"), "OLD " + n)
            put(os.path.join(G.STAGE, "scripts", n + ".gsc"), "new " + n)
            put(os.path.join(G.STAGE, "scripts", "compiled", n + ".gscc"), "NEW " + n)
        put(os.path.join(G.src_dir(), "a.gsc"), "a")
        self.real = G.stage, G.game_open, G.shutil.copyfile, bw_backup.backup
        bw_backup.backup = lambda *a, **k: "none"
        G.stage = lambda verbose=True: {"ok": True, "standalone": [], "sources": {"a": {"kind": "src"}}, "bundles": {
            n: {"check": {"cached": False, "bytes": 1}, "sources": ["a"], "sha1": ""} for n in ("zm_bwb_a", "zm_bwb_b")}}

    def tearDown(self):
        G.stage, G.game_open, G.shutil.copyfile, bw_backup.backup = self.real

    def test_all_or_nothing(self):
        was = tree()
        G.game_open = lambda: True
        self.assertFalse(G.install()["ok"])
        self.assertEqual(tree(), was)                                   # the game was started while it packed
        G.game_open = lambda: False
        n, real = [], G.shutil.copyfile

        def breaks(a, b):
            n.append(b)
            if len(n) == 2:
                raise OSError("disk full")
            return real(a, b)
        G.shutil.copyfile = breaks
        self.assertFalse(G.install()["ok"])
        self.assertEqual(tree(), was)                                   # one bundle was in already: it is out again
        G.shutil.copyfile = real
        self.assertTrue(G.install()["ok"])
        self.assertEqual(tree()[os.path.join("scripts", "compiled", "zm_bwb_b.gscc")], b"NEW zm_bwb_b")

    def test_a_script_that_was_taken_out_stays_out(self):
        """12-23: four scripts BO7 refuses came back into scripts\\ with every install"""
        G.stage = self.real[0]
        G.game_open = lambda: False
        real, bad, seen = (G.check_gsc, G.ACTS), {"zm_x_bad"}, []

        def check(path, work, kronos_name=None):
            text = G.read(path)
            seen.append((G.os.path.basename(path), "BAD" in text))
            if any("BAD" in text for _ in bad):
                return {"ok": False, "detail": "BO7 would refuse this script", "gscc": None}
            put(G.os.path.join(work, "k.gscc"), "C")
            return {"ok": True, "detail": "ok", "gscc": G.os.path.join(work, "k.gscc"), "bytes": 1}
        G.check_gsc, G.ACTS = check, sys.executable
        try:
            G.write(G.CONFIG, '{"default": "zm_bwb_a", "bundles": {}}')
            put(os.path.join(G.src_dir(), "zm_x_bad.gsc"), "BAD")
            loose = os.path.join(G.SCRIPTS, "zm_x_bad.gsc")
            self.assertTrue(G.install()["ok"])
            self.assertTrue(os.path.isfile(loose))                       # refused the first time: stays its own script, as before
            self.assertTrue(G.install()["ok"])
            self.assertTrue(os.path.isfile(loose))                       # nobody took it out: it stays
            self.assertEqual(G.stale(), [])
            os.remove(loose)                                             # taken out by hand
            self.assertEqual(G.stale(), [])
            for n in range(2):                                           # the second time only "taken_out" knows it
                put(os.path.join(G.src_dir(), "a.gsc"), "a new %d" % n)
                del seen[:]
                res = G.install()
                self.assertTrue(res["ok"])
                self.assertFalse(os.path.isfile(loose))
                self.assertFalse(any(b for _f, b in seen), "it was packed again")
                st = G.load_json(G.STATE, {})
                self.assertEqual((st["standalone"], st["taken_out"]), ([], ["zm_x_bad"]))
                self.assertIn("zm_x_bad", st["sources"])
                self.assertEqual(G.stale(), [])                          # not "new since the last install" for ever
            put(os.path.join(G.src_dir(), "zm_x_bad.gsc"), "BAD, but changed")
            self.assertTrue(G.stale())
            self.assertTrue(G.install()["ok"])
            self.assertFalse(os.path.isfile(loose))                      # tried again, still refused: still out
            self.assertEqual(G.stale(), [])
            put(os.path.join(G.src_dir(), "zm_x_bad.gsc"), "good now")
            res = G.install()
            self.assertIn("zm_x_bad", res["bundles"]["zm_bwb_a"]["sources"])
            self.assertEqual(G.load_json(G.STATE, {})["taken_out"], [])
            # it is in the game now. A broken new version must not take it out of the game: nothing goes in, the name is told
            was, state = tree(), G.load_json(G.STATE, {})
            put(os.path.join(G.src_dir(), "zm_x_bad.gsc"), "BAD again")
            put(os.path.join(G.src_dir(), "a.gsc"), "a, also changed")
            res = G.install()
            self.assertFalse(res["ok"])
            self.assertIn("zm_x_bad.gsc is in the game now", res["why"])
            self.assertEqual({k: v for k, v in tree().items() if not k.startswith("gsc_src")}, {k: v for k, v in was.items() if not k.startswith("gsc_src")})
            self.assertEqual(G.load_json(G.STATE, {}), state)
            # a NEW broken script does not stop the others, as before
            put(os.path.join(G.src_dir(), "zm_x_bad.gsc"), "good now")
            put(os.path.join(G.src_dir(), "zm_x_new.gsc"), "BAD and new")
            res = G.install()
            self.assertTrue(res["ok"])
            self.assertEqual(res["standalone"], ["zm_x_new"])
        finally:
            G.check_gsc, G.ACTS = real


if __name__ == "__main__":
    unittest.main()
