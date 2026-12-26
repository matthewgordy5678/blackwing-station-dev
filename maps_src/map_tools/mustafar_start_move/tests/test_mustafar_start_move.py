"""Tests for mustafar_start_move.py.

Real-data tests use tests/fixtures/imp_mustafar_start.json and
imp_mustafar_start_firefly.json (copies of the public repo files at main,
2026-12-01). If the fixtures are absent those tests SKIP with a note.
Synthetic tests build small projects inline and always run.
"""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from mustafar_start_move import (  # noqa: E402
    PROPOSAL, apply_move, apply_to_file, current_start, openness,
    rank_spots, room_at, validate_move)

FIX = os.path.join(HERE, "fixtures")


def load_fixture(name):
    with open(os.path.join(FIX, name), "r", encoding="utf-8") as f:
        return json.load(f)


def synth_project():
    """Two rooms: rA 1024x1024 with one wall box in the NE corner,
    rB 512x512 empty. One player spawn, two zombie spawns, one pad."""
    return {
        "format": "blackwing_map_maker", "version": 1, "map": "synth",
        "anchor_bo3": [100.0, 100.0, 0.0], "anchor_bo7": [0.0, 0.0, 0.0],
        "yaw": 0, "import": {},
        "rooms": [
            {"id": "rA", "name": "A",
             "bounds": {"x0": 0.0, "y0": 0.0, "x1": 1024.0, "y1": 1024.0,
                        "floor_z": 0.0, "ceiling_z": 256.0}},
            {"id": "rB", "name": "B",
             "bounds": {"x0": 1024.0, "y0": 0.0, "x1": 1536.0, "y1": 512.0,
                        "floor_z": 0.0, "ceiling_z": 256.0}},
        ],
        "walls": [
            {"id": "w1", "room": "rA", "purpose": "wall",
             "center": [900.0, 900.0, 100.0], "half": [64.0, 64.0, 100.0],
             "band": [0.0, 200.0]},
            {"id": "d1", "room": "rA", "purpose": "door",
             "center": [512.0, 512.0, 100.0], "half": [32.0, 32.0, 100.0],
             "band": [0.0, 200.0]},
        ],
        "doors": [], "pads": [
            {"id": "pad1", "a": [100.0, 100.0, 0.0], "b": [1100.0, 100.0, 0.0]}],
        "buys": [], "perks": [],
        "zombie_spawns": [
            {"id": "zs1", "pos": [200.0, 200.0, 8.0], "room": "rA", "kind": "auto"},
            {"id": "zs2", "pos": [1200.0, 200.0, 8.0], "room": "rB", "kind": "auto"}],
        "player_spawns": [
            {"id": "ps1", "pos": [100.0, 100.0, 8.0], "yaw": 0.0, "room": "rA"}],
        "props": [], "log": [],
    }


class TestSynthetic(unittest.TestCase):
    def test_room_at(self):
        p = synth_project()
        self.assertEqual(room_at(p["rooms"], 100, 100), "rA")
        self.assertEqual(room_at(p["rooms"], 1200, 200), "rB")
        self.assertIsNone(room_at(p["rooms"], 2000, 2000))

    def test_openness_corner_wall(self):
        p = synth_project()
        # centre of rA: 512 from every edge, 292 from the w1 box
        # (900-64=836; 836-512=324 in x, same in y -> hypot ~458? no:
        # nearest box corner (836,836) is hypot(324,324)=458 away)
        c, e, w, m = openness(p, "rA", 512, 512)
        self.assertEqual(m, "wall-boxes")  # core not importable here
        self.assertEqual(e, 512)
        self.assertAlmostEqual(w, 458.0, delta=1.0)
        self.assertAlmostEqual(c, 458.0, delta=1.0)
        # inside the wall box: clear 0
        c2, _e, w2, _m = openness(p, "rA", 900, 900)
        self.assertEqual(w2, 0.0)
        self.assertEqual(c2, 0.0)
        # door slabs are excluded: standing on d1 is not "in a wall"
        c3, _e, w3, _m = openness(p, "rA", 512, 512)
        self.assertGreater(w3, 0.0)

    def test_rank_spots(self):
        p = synth_project()
        ranked = rank_spots(p)
        self.assertEqual([r["room"] for r in ranked], ["rA", "rB"])
        self.assertGreater(ranked[0]["clear"], ranked[1]["clear"])
        # rB is 512x512 empty: best clear is 256 (half the short side)
        self.assertAlmostEqual(ranked[1]["clear"], 256.0, delta=1.0)

    def test_validate_ok_and_refusals(self):
        p = synth_project()
        self.assertEqual(validate_move(p, "rA", 512, 512), [])
        bad = validate_move(p, "rA", 900, 900)
        self.assertTrue(any(l == "bad" for l, _ in bad))
        bad2 = validate_move(p, "rA", 2000, 2000)
        self.assertTrue(any("outside room" in t for _, t in bad2))
        bad3 = validate_move(p, "rZ", 100, 100)
        self.assertTrue(any("does not exist" in t for _, t in bad3))
        # 10 units from the room edge: below the 24 bar
        bad4 = validate_move(p, "rA", 10, 512)
        self.assertTrue(any(l == "bad" for l, _ in bad4))

    def test_apply_move_moves_both_ps1_and_offset(self):
        p = synth_project()
        new = apply_move(p, "rA", 512, 512)
        self.assertEqual(new["player_spawns"][0]["pos"], [512.0, 512.0, 8.0])
        self.assertEqual(new["player_spawns"][0]["room"], "rA")
        self.assertEqual(new["import"]["start_offset"], [412.0, 412.0])
        # anchor, rooms, walls, zombie spawns untouched
        self.assertEqual(new["anchor_bo3"], p["anchor_bo3"])
        self.assertEqual(new["rooms"], p["rooms"])
        self.assertEqual(new["walls"], p["walls"])
        self.assertEqual(new["zombie_spawns"], p["zombie_spawns"])
        self.assertTrue(any("start moved" in line for line in new["log"]))
        # the original is never mutated
        self.assertEqual(p["player_spawns"][0]["pos"], [100.0, 100.0, 8.0])
        self.assertNotIn("start_offset", p["import"])
        # the moved project reports its new start
        rid, pos, clear, _m = current_start(new)
        self.assertEqual(rid, "rA")
        self.assertEqual(pos[:2], [512.0, 512.0])
        self.assertGreater(clear, 400.0)

    def test_apply_move_refuses_bad_spot(self):
        p = synth_project()
        with self.assertRaises(ValueError):
            apply_move(p, "rA", 900, 900)  # inside the wall box
        with self.assertRaises(ValueError):
            apply_move(p, "rA", 2000, 2000)  # outside every room

    def test_apply_to_file_never_overwrites(self):
        p = synth_project()
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "proj.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump(p, f)
            with self.assertRaises(ValueError):
                apply_to_file(src, src, "rA", 512, 512)
            out = os.path.join(td, "proj-moved.json")
            new = apply_to_file(src, out, "rA", 512, 512)
            self.assertEqual(new["import"]["start_offset"], [412.0, 412.0])
            with open(src, "r", encoding="utf-8") as f:
                self.assertNotIn("start_offset", json.load(f)["import"])

    def test_cli_report_and_apply(self):
        p = synth_project()
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "proj.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump(p, f)
            r = subprocess.run([sys.executable,
                                os.path.join(ROOT, "mustafar_start_move.py"),
                                "report", src],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("in-game start now rA (100, 100)", r.stdout)
            out = os.path.join(td, "proj-moved.json")
            r = subprocess.run([sys.executable,
                                os.path.join(ROOT, "mustafar_start_move.py"),
                                "apply", src, "--out", out,
                                "--room", "rA", "--pos", "512,512"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("start now rA (512, 512)", r.stdout)


class TestRealData(unittest.TestCase):
    def test_current_start_is_cramped(self):
        if not os.path.exists(os.path.join(FIX, "imp_mustafar_start.json")):
            self.skipTest("no repo fixture")
        p = load_fixture("imp_mustafar_start.json")
        rid, pos, clear, method = current_start(p)
        self.assertEqual(rid, "r09")
        self.assertEqual(pos, [-944.0, -3504.0, 126.0])
        self.assertEqual(clear, 80.0)
        self.assertIsNone((p.get("import", {}) or {}).get("start_offset"))

    def test_ranking_on_real_start_pack(self):
        if not os.path.exists(os.path.join(FIX, "imp_mustafar_start.json")):
            self.skipTest("no repo fixture")
        p = load_fixture("imp_mustafar_start.json")
        ranked = rank_spots(p)
        self.assertEqual([r["room"] for r in ranked],
                         ["r09", "r08", "r05", "r04"])
        top = ranked[0]
        self.assertEqual(top["pos"], [-576.0, -3520.0])
        self.assertAlmostEqual(top["clear"], 435.2, delta=0.1)
        self.assertAlmostEqual(ranked[1]["clear"], 416.0, delta=0.1)  # r08
        self.assertAlmostEqual(ranked[2]["clear"], 357.8, delta=0.1)  # r05

    def test_proposal_valid_in_both_fixtures(self):
        for name in ("imp_mustafar_start.json",
                     "imp_mustafar_start_firefly.json"):
            path = os.path.join(FIX, name)
            if not os.path.exists(path):
                self.skipTest("no repo fixture %s" % name)
            p = load_fixture(name)
            rows = validate_move(p, PROPOSAL["new"]["room"],
                                 PROPOSAL["new"]["pos"][0],
                                 PROPOSAL["new"]["pos"][1])
            self.assertEqual(rows, [], "%s: %s" % (name, rows))
            c, e, w, _m = openness(p, "r09", -576, -3520)
            self.assertAlmostEqual(c, 435.2, delta=0.1)
            self.assertEqual(e, 448.0)
            self.assertAlmostEqual(w, 435.2, delta=0.1)

    def test_apply_proposal_to_real_pack(self):
        if not os.path.exists(os.path.join(FIX, "imp_mustafar_start.json")):
            self.skipTest("no repo fixture")
        p = load_fixture("imp_mustafar_start.json")
        before = copy.deepcopy(p)
        new = apply_move(p, PROPOSAL["new"]["room"],
                         PROPOSAL["new"]["pos"][0],
                         PROPOSAL["new"]["pos"][1])
        self.assertEqual(new["player_spawns"][0]["pos"],
                         [-576.0, -3520.0, 126.0])
        self.assertEqual(new["import"]["start_offset"], [368.0, -16.0])
        self.assertEqual(new["anchor_bo3"], before["anchor_bo3"])
        self.assertEqual(new["anchor_bo7"], before["anchor_bo7"])
        self.assertEqual(new["rooms"], before["rooms"])
        self.assertEqual(new["walls"], before["walls"])
        self.assertEqual(new["doors"], before["doors"])
        self.assertEqual(new["zombie_spawns"], before["zombie_spawns"])
        self.assertEqual(new["buys"], before["buys"])
        self.assertEqual(new["perks"], before["perks"])
        rid, pos, clear, _m = current_start(new)
        self.assertEqual(rid, "r09")
        self.assertEqual(pos[:2], [-576.0, -3520.0])
        self.assertAlmostEqual(clear, 435.2, delta=0.1)
        # original untouched
        self.assertEqual(p["player_spawns"][0]["pos"],
                         [-944.0, -3504.0, 126.0])

    def test_patch_applies_to_clear_start_anchor(self):
        # Builds a minimal file holding the exact clear_start() anchor
        # block (from make_patch.OLD) and dry-runs the real patch on it.
        # Full-file dry-run against a fresh repo fetch is in INTEGRATION.md.
        patch = os.path.join(ROOT, "mustafar_start_move.patch")
        if not os.path.exists(patch):
            self.skipTest("patch not present")
        sys.path.insert(0, ROOT)
        from make_patch import OLD
        with open(patch, "rb") as f:
            patch_bytes = f.read()
        with tempfile.TemporaryDirectory() as td:
            tree = os.path.join(td, "tools_src", "tools")
            os.makedirs(tree)
            # Hunk header says @@ -5143,6: line 5143 is the blank context
            # line, OLD starts at 5144. The real file is CRLF, so the
            # minimal file must be CRLF too or the hunk rejects it.
            filler = ("line\r\n" * 5142) + "\r\n"
            body = OLD.replace("\n", "\r\n") + "    rid = None\r\n"
            with open(os.path.join(tree, "map_import.py"), "w",
                      encoding="utf-8", newline="") as f:
                f.write(filler + body)
            r = subprocess.run(["patch", "--binary", "-p1", "--dry-run"],
                               input=patch_bytes, cwd=td,
                               capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr.decode())
            r2 = subprocess.run(["patch", "--binary", "-p1"],
                                input=patch_bytes, cwd=td,
                                capture_output=True)
            self.assertEqual(r2.returncode, 0, r2.stderr.decode())
            with open(os.path.join(tree, "map_import.py"),
                      encoding="utf-8") as f:
                patched = f.read()
            self.assertIn("mustafar_start_move", patched)
            self.assertIn('return (round(float(so[0]), 1), '
                          'round(float(so[1]), 1))', patched)
            # The inserted block is a function-body fragment: compile it
            # wrapped in a dummy function (the filler file is not a module).
            start = patched.index("    # 12-01 mustafar_start_move")
            end = patched.index("    if ok(a3[0], a3[1])")
            compile("def _f():\n" + patched[start:end],
                    "mustafar_start_move.patch", "exec")


if __name__ == "__main__":
    unittest.main(verbosity=2)
