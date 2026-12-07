"""test_small_tools.py - checks for tools that had none: Room Kits, Edit Locks, Studio Health, New Map Wizard (reading part).
Only temporary folders are written."""
import os as _bw_os, unittest as _bw_ut
if not _bw_os.environ.get("BW_SLOW_TESTS"):  # FULL-SUITE-HANG-015 (Claude 4): >100 s real-data test
    raise _bw_ut.SkipTest("slow real-data test, set BW_SLOW_TESTS=1 to run")
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import edit_lock as E  # noqa: E402
import map_import_wizard as W  # noqa: E402
import room_kits as R  # noqa: E402
import studio_health as H  # noqa: E402

MAP = os.path.join(R.M.PROTO, "data", "maps", "imp_blackwing.json")


class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    # ---- edit locks
    def test_lock(self):
        f, k = os.path.join(self.t, "a.py"), {"lock_dir": os.path.join(self.t, "locks")}
        self.assertTrue(E.acquire(f, "Claude", **k))
        self.assertFalse(E.acquire(f, "Codex", **k))
        self.assertTrue(E.is_locked_by_other(f, "Codex", **k) and not E.is_locked_by_other(f, "Claude", **k))
        self.assertFalse(E.release(f, "Codex", **k))                          # only the owner gives it back
        self.assertTrue(E.who_has(f.upper(), **k))                            # Windows: same file in capitals
        self.assertTrue(E.release(f, "Claude", **k) and E.acquire(f, "Codex", **k))
        self.assertEqual(len(E.status(**k)), 1)

    def test_old_lock_does_not_block_forever(self):
        f, k = os.path.join(self.t, "a.py"), {"lock_dir": os.path.join(self.t, "locks")}
        E.acquire(f, "Claude", ttl=-1, **k)
        self.assertTrue(E.acquire(f, "Codex", **k))

    # ---- room kits
    @unittest.skipUnless(os.path.isfile(MAP), "needs imp_blackwing.json")
    def test_kit(self):
        with open(MAP, encoding="utf-8") as fh:
            proj = json.load(fh)
        before = copy.deepcopy(proj)
        ids = [r["id"] for r in proj["rooms"]]
        rid = next(i for i in ids if ids.count(i) == 1)
        kit = R.save_kit(proj, [rid], "Test Kit", write=False)
        self.assertEqual(proj, before)                                        # the map itself is not changed
        b = kit["packets"][0]["room"]["bounds"]
        self.assertAlmostEqual(b["x0"] + b["x1"], 0, delta=0.1)               # around its own middle
        pk = copy.deepcopy(kit["packets"][0])
        for _ in range(4):
            R._rotate_packet(pk, 1)
        self.assertEqual(pk["room"]["bounds"], {k: (round(v, 2) if k[0] in "xy" else v) for k, v in b.items()})      # 4 quarter turns = the same
        draft, rep = R.place_kit(proj, kit, at=(90000.0, 90000.0, 0.0), yaw=90)
        self.assertEqual((proj, len(draft["rooms"])), (before, len(ids) + 1))
        self.assertEqual(rep["counts"]["walls"], kit["counts"]["walls"])
        with self.assertRaises(ValueError):
            R.place_kit(proj, kit, at=(90000.0, 90000.0, 0.0), yaw=45)
        with self.assertRaises(ValueError):                                   # on top of its old place
            R.place_kit(proj, kit, at=kit["source_origin"])

    # ---- studio health
    def test_health_finds_problems(self):
        reg = Path(self.t) / "tools" / "registry"
        reg.mkdir(parents=True)
        (Path(self.t) / "tools" / "ok.py").write_text("x = 1\n", encoding="utf-8")
        (reg / "a.json").write_text(json.dumps({"id": "a", "script": "tools/ok.py", "helpers": ["ok.py"]}), encoding="utf-8")
        self.assertEqual([e["issues"] for e in H.inspect(self.t)["entries"]], [[]])
        (reg / "b.json").write_text(json.dumps({"id": "a", "script": "tools/gone.py", "helpers": ["gone2.py"]}), encoding="utf-8")
        (Path(self.t) / "tools" / "bad.py").write_text("def (\n", encoding="utf-8")
        r = H.inspect(self.t)
        self.assertEqual(len(r["entries"][1]["issues"]), 3)
        self.assertEqual(len(r["syntax_errors"]), 1)

    def test_real_studio_is_healthy(self):
        r = H.inspect(R.M.PROTO)
        self.assertEqual(([e for e in r["entries"] if e["issues"]], r["syntax_errors"]), ([], []))

    # ---- new map wizard
    def test_wizard_reads_a_mesh(self):
        p = os.path.join(self.t, "my_room.obj")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("o room\nv 0 0 0\nv 512 0 0\nv 512 256 0\nv 0 256 128\nf 1 2 3\nf 1 3 4\n")
        self.assertFalse(W.is_export(p))
        plan = W.plan_import(p, log=lambda *_a: None)
        self.assertTrue(isinstance(plan, dict) and "my_room" in json.dumps(plan, default=str))
        self.assertEqual(os.listdir(self.t), ["my_room.obj"])                 # looking writes nothing


if __name__ == "__main__":
    unittest.main()
