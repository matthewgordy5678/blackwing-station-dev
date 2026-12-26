"""Staged test: a pack with an unregistered model must stop with ok=false and keep its step folders.
Uses the stub packer and stub guard in this staged tree only. Work dirs are kept under the holding folder."""
import json, os, subprocess, sys, time, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
HOLD = Path(os.environ.get("BW_TEST_HOLD") or "F:/Blackwing_Backups/holding") / "seq_pack_build_tests"

def run(drop, n=4):
    root = HOLD / ("run_%d_%d_%d" % (drop, os.getpid(), int(time.time() * 1000)))
    casts = root / "pack_01" / "casts"; casts.mkdir(parents=True)
    for i in range(n): (casts / ("m%d.cast" % i)).write_bytes(b"x")
    env = dict(os.environ, BW_STUB_DROP=str(drop), BW_ACTS_LOCK_PATH=str(root / "no.lock"))
    r = subprocess.run([sys.executable, "-B", str(HERE / "bw_sequential_pack_build.py"), "--packs-dir", str(root), "--name-prefix", "t_", "--run"],
                       env=env, capture_output=True, text=True)
    return r, root / "pack_01" / "build"

class T(unittest.TestCase):
    def test_complete_pack_passes_and_cleans(self):
        r, b = run(0)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ck = json.loads((b / "checkpoint.json").read_text())
        self.assertTrue(ck["ok"]); self.assertEqual((ck["expected_models"], ck["names_registered"]), (4, 4))
        self.assertFalse((b / "x00001").exists())
    def test_missing_model_stops_and_keeps_steps(self):
        r, b = run(1)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("registered 3 of 4 models", r.stdout + r.stderr)
        ck = json.loads((b / "checkpoint.json").read_text())
        self.assertFalse(ck["ok"]); self.assertEqual((ck["expected_models"], ck["names_registered"]), (4, 3))
        self.assertTrue((b / "x00001").exists())
    def test_empty_pack_is_never_ok(self):
        r, b = run(0, n=0)
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        ck = b / "checkpoint.json"
        self.assertFalse(ck.is_file() and json.loads(ck.read_text())["ok"])
    def test_dry_run_builds_nothing(self):
        root = HOLD / ("dry_%d_%d" % (os.getpid(), int(time.time() * 1000))); (root / "pack_01" / "casts").mkdir(parents=True)
        r = subprocess.run([sys.executable, "-B", str(HERE / "bw_sequential_pack_build.py"), "--packs-dir", str(root), "--name-prefix", "t_"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0); self.assertIn("DRY RUN", r.stdout); self.assertFalse((root / "pack_01" / "build").exists())

if __name__ == "__main__":
    unittest.main(verbosity=2)
