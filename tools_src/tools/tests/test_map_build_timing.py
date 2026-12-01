#!/usr/bin/env python3
"""Tests for map_build_timing.py + the level_fit speed-up and timing wiring merged into the tools (merge d2, 12-01).

Run:  python tests/test_map_build_timing.py      (from the tools folder; or python -m unittest)

Ported from Muse's 12-01 zip. Muse sliced the OLD loops out of a pristine map_import.py fetched from raw GitHub;
here the OLD loops are the exact text the merge replaced (embedded below, verbatim from the pre-merge tools file,
backup D:\\zm_bo7_backups\\muse_merge_d2_<HHMM>\\map_import.py), and the "pristine" level_fit is rebuilt from
the CURRENT tools/map_import.py by putting the old loops back. So the equivalence checks always test the live file.
* Timing: timed() (context manager + decorator), write_build_report().
* Scan equivalence: OLD loops vs map_build_timing.scan_* on hundreds of random cases.
* Full level_fit equivalence: the REAL level_fit() imported twice (current file / current file with the old loops)
  with stubbed map_maker_core / bo3_room_to_bo7_geo / import_sources / map_import_marker_checks / bw_paths, on four
  synthetic projects. Mutated project, report and log lines must be identical.
* Wiring: map_import / visual_bundle / model_convert use the REAL timed decorator.
"""
import copy
import importlib.util
import json
import math
import os
import random
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)          # the tools folder
sys.path.insert(0, ROOT)

import map_build_timing as MBT  # noqa: E402

MAP_IMPORT = os.path.join(ROOT, "map_import.py")
OLD_START_BLOCK = '        for (ci, cj), cz in cands0:\n            if not (ci + ob[2] < fb[0] or ci + ob[0] > fb[2] or cj + ob[3] < fb[1] or cj + ob[1] > fb[3]):\n                if any((ci + dx, cj + dy) in forbidden for dx, dy in rel0):\n                    continue\n            hs = 0\n            for (dx, dy), w in relst.items():\n                z = zmap.get((ci + dx, cj + dy))\n                if z is not None and abs(z - cz) <= flat_tol:\n                    hs += w\n            h0 = 0\n            for (dx, dy), w in rel0.items():\n                z = zmap.get((ci + dx, cj + dy))\n                if z is not None and abs(z - cz) <= flat_tol:\n                    h0 += w\n            key = (min(int(hs / nst * 10 + 1e-9), 9), h0)     # start room in 10% steps, 90%+ counts as full\n            if best0 is None or key > best0[0]:\n                best0 = (key, ci, cj, cz)\n'
NEW_START_BLOCK = "        # level_fit speed (Muse map_build_timing 12-01, merge d2): ONE merged pass over rel0 (start-room weight\n        # carried alongside: relst is filled in the same loop as rel0 above, so its keys are a subset of rel0's and\n        # the merged sums equal the old two passes), heaviest first, plus an upper-bound prune: (bucket(hs + rem_st),\n        # h0 + rem_0) bounds the final key from above, a candidate wins only when its key is STRICTLY greater than\n        # the best, so a candidate whose bound is <= the best can never win. Ties keep the earliest candidate.\n        # Proof + equivalence tests: map_build_timing.scan_start_candidates, tools/tests/test_map_build_timing.py.\n        _lf0_merged = sorted(\n            ((dx, dy, w, relst.get((dx, dy), 0)) for (dx, dy), w in rel0.items()),\n            key=lambda t: -t[2])\n        _lf0_tot0 = sum(rel0.values())\n        _lf0_totst = sum(relst.values())\n        _lf0_max_key = (min(int(_lf0_totst / nst * 10 + 1e-9), 9), _lf0_tot0)\n        _lf0_zget = zmap.get\n        for (ci, cj), cz in cands0:\n            if not (ci + ob[2] < fb[0] or ci + ob[0] > fb[2] or cj + ob[3] < fb[1] or cj + ob[1] > fb[3]):\n                if any((ci + dx, cj + dy) in forbidden for dx, dy in rel0):\n                    continue\n            hs = 0\n            h0 = 0\n            _lf0_rem_st = _lf0_totst\n            _lf0_rem_0 = _lf0_tot0\n            _lf0_best_key = best0[0] if best0 is not None else None\n            _lf0_pruned = False\n            for dx, dy, w, wst in _lf0_merged:\n                z = _lf0_zget((ci + dx, cj + dy))\n                if z is not None and abs(z - cz) <= flat_tol:\n                    h0 += w\n                    hs += wst\n                _lf0_rem_st -= wst\n                _lf0_rem_0 -= w\n                if _lf0_best_key is not None:\n                    _lf0_bk = min(int((hs + _lf0_rem_st) / nst * 10 + 1e-9), 9)\n                    if (_lf0_bk, h0 + _lf0_rem_0) <= _lf0_best_key:\n                        _lf0_pruned = True\n                        break\n            if _lf0_pruned:\n                continue\n            key = (min(int(hs / nst * 10 + 1e-9), 9), h0)     # start room in 10% steps, 90%+ counts as full\n            if best0 is None or key > best0[0]:\n                best0 = (key, ci, cj, cz)\n                if best0[0] == _lf0_max_key:\n                    break\n"
OLD_LEVEL_BLOCK = '        best = None\n        for (ci, cj), cz in cands:\n            if (ci, cj) in occupied:\n                continue\n            hit = 0\n            clash = False\n            for (dx, dy), w in rel.items():\n                k = (ci + dx, cj + dy)\n                if k in occupied:\n                    clash = True\n                    break\n                z = zmap.get(k)\n                if z is not None and abs(z - cz) <= flat_tol:\n                    hit += w\n            if clash:\n                continue\n            if best is None or hit > best[0]:\n                best = (hit, ci, cj, cz)\n'
NEW_LEVEL_BLOCK = '        # level_fit speed (merge d2): rel as a list once, heaviest first, plus the upper-bound prune: hit + rem\n        # bounds the final hit, a candidate wins only when STRICTLY greater, so hit + rem <= best can never win (a\n        # pruned candidate loses either way, clash or not). Ties keep the earliest. map_build_timing.scan_level_candidates.\n        _lf_rel_list = sorted(rel.items(), key=lambda kv: -kv[1])\n        _lf_rel_total = sum(rel.values())\n        _lf_zget = zmap.get\n        best = None\n        for (ci, cj), cz in cands:\n            if (ci, cj) in occupied:\n                continue\n            hit = 0\n            clash = False\n            _lf_rem = _lf_rel_total\n            _lf_best_hit = best[0] if best is not None else -1\n            for (dx, dy), w in _lf_rel_list:\n                k = (ci + dx, cj + dy)\n                if k in occupied:\n                    clash = True\n                    break\n                z = _lf_zget(k)\n                if z is not None and abs(z - cz) <= flat_tol:\n                    hit += w\n                _lf_rem -= w\n                if hit + _lf_rem <= _lf_best_hit:\n                    break\n            if clash:\n                continue\n            if _lf_rem and hit + _lf_rem <= _lf_best_hit:\n                continue  # pruned above: this candidate cannot beat best\n            if best is None or hit > best[0]:\n                best = (hit, ci, cj, cz)\n                if best[0] == _lf_rel_total:\n                    break\n'


def _current_text():
    with open(MAP_IMPORT, encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


def _pristine_text():
    """the current map_import.py with the two merged loops swapped back to the old ones"""
    s = _current_text()
    assert s.count(NEW_START_BLOCK) == 1, "merged start-level loop not found in map_import.py - update this test"
    assert s.count(NEW_LEVEL_BLOCK) == 1, "merged per-level loop not found in map_import.py - update this test"
    return s.replace(NEW_START_BLOCK, OLD_START_BLOCK).replace(NEW_LEVEL_BLOCK, OLD_LEVEL_BLOCK)


def _dedent8(block):
    return "\n".join("    " + l[8:] if l.startswith("        ") else l for l in block.rstrip("\n").split("\n"))


def _old_loops():
    start_fn = ("def _old_scan_start(cands0, zmap, forbidden, fb, ob, rel0, relst, nst, flat_tol):\n"
                "    best0 = None\n" + _dedent8(OLD_START_BLOCK) + "\n    return best0\n")
    level_fn = ("def _old_scan_level(cands, zmap, occupied, rel, flat_tol):\n"
                + _dedent8(OLD_LEVEL_BLOCK) + "\n    return best\n")
    ns = {}
    exec(compile(level_fn, "<old level loop>", "exec"), ns)  # noqa: S102 - test-only exec of the old repo code
    exec(compile(start_fn, "<old start loop>", "exec"), ns)  # noqa: S102
    return ns["_old_scan_level"], ns["_old_scan_start"]


OLD_LEVEL, OLD_START = _old_loops()


def _rand_zmap(rng, w, h, missing=0.1):
    zmap = {}
    for i in range(w):
        for j in range(h):
            if rng.random() < missing:
                continue
            zmap[(i, j)] = round(400 * math.sin(i * 0.3) + 350 * math.cos(j * 0.45)
                                 + rng.uniform(-80, 80), 1)
    return zmap


def _rand_rel(rng, n, spread=12):
    rel = {}
    for _ in range(n):
        k = (rng.randint(-spread, spread), rng.randint(-spread, spread))
        rel[k] = rel.get(k, 0) + rng.randint(1, 3)
    return rel


# ---------------------------------------------------------------------------
# timing
# ---------------------------------------------------------------------------

class TestTiming(unittest.TestCase):
    def setUp(self):
        MBT.reset_timings()

    def test_context_manager_records_and_logs(self):
        seen = []
        with MBT.timed("test.stage", log=seen.append):
            pass
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].startswith("stage test.stage: "), seen[0])
        self.assertTrue(seen[0].endswith("s"), seen[0])
        stages = MBT.get_stages()
        self.assertIn("test.stage", stages)
        self.assertEqual(stages["test.stage"]["calls"], 1)
        self.assertGreaterEqual(stages["test.stage"]["seconds"], 0.0)

    def test_decorator_preserves_return_and_name(self):
        @MBT.timed("test.decorated", log=lambda *a: None)
        def add(a, b):
            """docstring kept"""
            return a + b
        self.assertEqual(add(2, 3), 5)
        self.assertEqual(add.__name__, "add")
        self.assertEqual(add.__doc__, "docstring kept")
        self.assertEqual(MBT.get_stages()["test.decorated"]["calls"], 1)

    def test_exception_propagates_but_time_recorded(self):
        @MBT.timed("test.boom", log=lambda *a: None)
        def boom():
            raise ValueError("kaboom")
        with self.assertRaises(ValueError):
            boom()
        self.assertEqual(MBT.get_stages()["test.boom"]["calls"], 1)

    def test_write_report_roundtrip_and_merge(self):
        with MBT.timed("test.a", log=lambda *a: None):
            pass
        with MBT.timed("test.b", log=lambda *a: None):
            pass
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "build_report.json")
            data = MBT.write_build_report(path, counts={"packs": 2})
            self.assertEqual(data["counts"], {"packs": 2})
            self.assertIn("test.a", data["stages"])
            self.assertIn("test.b", data["stages"])
            self.assertAlmostEqual(data["total_seconds"],
                                   data["stages"]["test.a"] + data["stages"]["test.b"], places=2)
            # second write merges: old stages kept, new counts merged in
            MBT.reset_timings()
            with MBT.timed("test.c", log=lambda *a: None):
                pass
            data2 = MBT.write_build_report(path, counts={"rooms": 7})
            self.assertIn("test.a", data2["stages"])
            self.assertIn("test.c", data2["stages"])
            self.assertEqual(data2["counts"], {"packs": 2, "rooms": 7})
            with open(path, encoding="utf-8") as f:
                on_disk = json.load(f)
            self.assertEqual(on_disk, data2)

    def test_format_stage_line(self):
        self.assertEqual(MBT.format_stage_line("x", 1.5), "stage x: 1.50s")


# ---------------------------------------------------------------------------
# scan equivalence: module fast scans vs verbatim old loops
# ---------------------------------------------------------------------------

class TestScanEquivalence(unittest.TestCase):
    def test_level_scan_random(self):
        rng = random.Random(20261201)
        checked = 0
        for trial in range(200):
            zmap = _rand_zmap(rng, 24, 18, missing=rng.choice([0.0, 0.1, 0.3]))
            rel = _rand_rel(rng, rng.randint(0, 60))
            occupied = set()
            for _ in range(rng.randint(0, 40)):
                occupied.add((rng.randint(-4, 26), rng.randint(-4, 20)))
            cands = list(zmap.items())
            flat_tol = rng.choice([50.0, 300.0, 1000.0])
            old = OLD_LEVEL(cands, zmap, occupied, rel, flat_tol)
            new = MBT.scan_level_candidates(cands, zmap, occupied, rel, flat_tol)
            self.assertEqual(new, old, "level scan mismatch trial %d" % trial)
            checked += 1
        self.assertEqual(checked, 200)

    def test_level_scan_edges(self):
        zmap = {(i, j): 0.0 for i in range(6) for j in range(6)}
        cands = list(zmap.items())
        # empty rel: every candidate hits 0, first non-occupied one wins
        self.assertEqual(MBT.scan_level_candidates(cands, zmap, set(), {}, 300.0),
                         OLD_LEVEL(cands, zmap, set(), {}, 300.0))
        # empty cands
        self.assertIsNone(MBT.scan_level_candidates([], zmap, set(), {(0, 0): 1}, 300.0))
        # everything occupied
        self.assertIsNone(MBT.scan_level_candidates(
            cands, zmap, set(zmap), {(0, 0): 1}, 300.0))
        # flat zmap: all hits tie at total -> earliest candidate wins
        rel = {(0, 0): 2, (1, 0): 1, (0, 1): 1}
        self.assertEqual(MBT.scan_level_candidates(cands, zmap, set(), rel, 300.0),
                         OLD_LEVEL(cands, zmap, set(), rel, 300.0))
        # clash everywhere except one corner
        occupied = set((i, j) for i in range(6) for j in range(6)) - {(5, 5)}
        self.assertEqual(MBT.scan_level_candidates(cands, zmap, occupied, rel, 300.0),
                         OLD_LEVEL(cands, zmap, occupied, rel, 300.0))

    def test_start_scan_random(self):
        rng = random.Random(20261202)
        checked = 0
        for trial in range(200):
            zmap = _rand_zmap(rng, 24, 18, missing=rng.choice([0.0, 0.1]))
            rel0 = _rand_rel(rng, rng.randint(1, 60))
            keys = list(rel0)
            relst = dict((k, rel0[k]) for k in rng.sample(keys, rng.randint(0, len(keys))))
            forbidden = set()
            for _ in range(rng.randint(0, 30)):
                forbidden.add((rng.randint(-4, 26), rng.randint(-4, 20)))
            cands0 = list(zmap.items())
            fb = (min(c[0] for c in forbidden), min(c[1] for c in forbidden),
                  max(c[0] for c in forbidden), max(c[1] for c in forbidden)) if forbidden else (1, 1, -1, -1)
            ob = (min(k[0] for k in rel0), min(k[1] for k in rel0),
                  max(k[0] for k in rel0), max(k[1] for k in rel0))
            nst = float(max(1, sum(relst.values())))
            flat_tol = rng.choice([50.0, 300.0, 1000.0])
            old = OLD_START(cands0, zmap, forbidden, fb, ob, rel0, relst, nst, flat_tol)
            new = MBT.scan_start_candidates(cands0, zmap, forbidden, fb, ob, rel0, relst, nst, flat_tol)
            self.assertEqual(new, old, "start scan mismatch trial %d" % trial)
            checked += 1
        self.assertEqual(checked, 200)

    def test_start_scan_edges(self):
        zmap = {(i, j): 0.0 for i in range(6) for j in range(6)}
        cands0 = list(zmap.items())
        rel0 = {(0, 0): 2, (1, 0): 1, (0, 1): 1}
        fb, ob = (1, 1, -1, -1), (0, 0, 1, 1)
        # empty start room: bucket always 0, best is max h0, earliest wins ties
        self.assertEqual(MBT.scan_start_candidates(cands0, zmap, set(), fb, ob, rel0, {}, 1.0, 300.0),
                         OLD_START(cands0, zmap, set(), fb, ob, rel0, {}, 1.0, 300.0))
        # start room == whole level
        self.assertEqual(MBT.scan_start_candidates(cands0, zmap, set(), fb, ob, rel0, rel0, 4.0, 300.0),
                         OLD_START(cands0, zmap, set(), fb, ob, rel0, rel0, 4.0, 300.0))
        # forbidden everywhere
        forb = set(zmap)
        fb2 = (0, 0, 5, 5)
        self.assertIsNone(MBT.scan_start_candidates(cands0, zmap, forb, fb2, ob, rel0, rel0, 4.0, 300.0))
        self.assertIsNone(OLD_START(cands0, zmap, forb, fb2, ob, rel0, rel0, 4.0, 300.0))

    def test_prune_fires_and_saves_work(self):
        # counting zmap: the fast scan must call .get fewer times than the
        # old scan on a case with a clear early best, same result.
        class CountingDict(dict):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.gets = 0

            def get(self, key, default=None):
                self.gets += 1
                return super().get(key, default)

        rng = random.Random(7)
        zmap_old = CountingDict(_rand_zmap(rng, 40, 30))
        zmap_new = CountingDict(dict(zmap_old))
        rel = _rand_rel(rng, 120, spread=15)
        cands = list(zmap_old.items())
        old = OLD_LEVEL(cands, zmap_old, set(), rel, 300.0)
        new = MBT.scan_level_candidates(cands, zmap_new, set(), rel, 300.0)
        self.assertEqual(new, old)
        self.assertLess(zmap_new.gets, zmap_old.gets,
                        "prune did not save any .get calls (old %d, new %d)"
                        % (zmap_old.gets, zmap_new.gets))


# ---------------------------------------------------------------------------
# full level_fit equivalence: real code, old file vs patched file
# ---------------------------------------------------------------------------

class _StubM:
    """Minimal map_maker_core stand-in: only what level_fit() touches."""
    def __init__(self, tmpdir):
        self.KRONOS = tmpdir
        self.MAPS_DIR = tmpdir
        self.backgrounds = {}   # bo7map -> bg dict
        self.dead = {}          # bo7map -> [(i, j), ...] forbidden cells

    def host_background(self, bo7map):
        return self.backgrounds[bo7map]

    @staticmethod
    def nav_cell(bg, x, y):
        return (int((x - bg["corner"][0]) // bg["step"]),
                int((y - bg["corner"][1]) // bg["step"]))

    @staticmethod
    def fit_score(proj, a7, lvl, flat_tol):
        # deterministic constant: fit_score feeds no loop decision, only
        # the before/after report, so a constant keeps the comparison exact.
        return {"total": 0.5, "dead": 0.0, "rooms_on": 1, "rooms": len(proj["rooms"])}

    @staticmethod
    def room_at(rooms, x, y):
        for r in rooms:
            b = r["bounds"]
            if b["x0"] <= x < b["x1"] and b["y0"] <= y < b["y1"]:
                return r["id"]
        return None

    @staticmethod
    def seed_deadzones(log=None):
        return None

    def host_deadzones(self, bo7map):
        return ["box"] if self.dead.get(bo7map) else []

    def dead_cells(self, bg, bo7map, dz):
        return list(self.dead.get(bo7map, []))

    @staticmethod
    def now():
        return "2026-12-01 00:00"


def _load_map_import(path, mod_name, stub_m, tmpdir):
    import types
    saved = {n: sys.modules.get(n) for n in ("map_maker_core", "bo3_room_to_bo7_geo", "import_sources",
                                              "map_import_marker_checks", "bw_paths")}
    for name in ("bo3_room_to_bo7_geo", "import_sources", "map_import_marker_checks", "bw_paths"):
        sys.modules[name] = types.ModuleType(name)
    sys.modules["map_maker_core"] = stub_m
    sys.modules["bw_paths"].staging = lambda: tmpdir
    try:
        spec = importlib.util.spec_from_file_location(mod_name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    finally:
        for n, m in saved.items():
            if m is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = m
    return mod


def _make_bg(step, w, h, plateau=None):
    """Synthetic host navmesh: w x h cells; z=0 on the plateau rect,
    rolling hills elsewhere (so only the plateau fits a level well)."""
    zmap = {}
    for i in range(w):
        for j in range(h):
            if plateau and plateau[0] <= i < plateau[2] and plateau[1] <= j < plateau[3]:
                z = 0.0
            else:
                z = round(400 * math.sin(i * 0.3) + 350 * math.cos(j * 0.45), 1)
            zmap[(i, j)] = z
    return {"step": step, "zmap": zmap, "corner": (0.0, 0.0)}


def _room(rid, level, x0, y0, x1, y1):
    return {"id": rid, "level": level,
            "bounds": {"x0": float(x0), "y0": float(y0), "x1": float(x1),
                       "y1": float(y1), "floor_z": 0.0, "ceiling_z": 256.0}}


def _make_proj(map_key, bo7map, anchor_bo7, rooms):
    return {"map": map_key, "title": map_key, "bo7map": bo7map,
            "anchor_bo3": [0.0, 0.0, 0.0], "anchor_bo7": list(anchor_bo7),
            "yaw": 0, "rooms": rooms, "walls": [], "doors": [], "pads": [],
            "zombie_spawns": [], "player_spawns": [], "props": [], "buys": [],
            "perks": [], "import": {}}


class TestLevelFitEquivalence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="bw_lf_test_")
        cls.stub = _StubM(cls.tmp)
        pristine = os.path.join(cls.tmp, "map_import_pristine.py")
        with open(pristine, "w", encoding="utf-8", newline="\n") as f:
            f.write(_pristine_text())
        cls.old = _load_map_import(pristine, "map_import_old_lf", cls.stub, cls.tmp)
        cls.new = _load_map_import(MAP_IMPORT, "map_import_new_lf", cls.stub, cls.tmp)

    def _run_both(self, proj, **kwargs):
        logs_old, logs_new = [], []
        p_old = copy.deepcopy(proj)
        p_new = copy.deepcopy(proj)
        r_old = self.old.level_fit(p_old, log=logs_old.append, **kwargs)
        r_new = self.new.level_fit(p_new, log=logs_new.append, **kwargs)
        # full mutated project, returned report and log lines must match
        self.assertEqual(json.dumps(p_new, sort_keys=True),
                         json.dumps(p_old, sort_keys=True),
                         "mutated project differs")
        self.assertEqual(repr(r_new), repr(r_old), "level_fit return differs")
        self.assertEqual(logs_new, logs_old, "level_fit log lines differ")
        return p_old, r_old

    def test_plateau_fit(self):
        # 120x80 navmesh, flat plateau bottom-right; 3 levels fit there.
        self.stub.backgrounds["synth_plateau"] = _make_bg(64.0, 120, 80, plateau=(70, 40, 110, 70))
        self.stub.dead["synth_plateau"] = []
        rooms = [_room("r0", 0, -512, -512, 512, 512),
                 _room("r0b", 0, 512, -512, 1024, 0),
                 _room("r1", 1, -1024, -512, 1024, 512),
                 _room("r2", 2, -768, -768, 768, 768)]
        proj = _make_proj("synth_plateau", "synth_plateau", [64 * 10, 64 * 10, 0.0], rooms)
        _p, rep = self._run_both(proj)
        self.assertTrue(any("moved" in row[4] for row in rep["levels"]),
                        "expected at least one level to move, got %r" % (rep["levels"],))

    def test_no_clear_spot_off_navmesh(self):
        # every navmesh cell forbidden: no clear spot anywhere, and the
        # current spot touches forbidden, so level 1 must go off-navmesh.
        self.stub.backgrounds["synth_nospot"] = _make_bg(64.0, 48, 32)
        self.stub.dead["synth_nospot"] = [(i, j) for i in range(48) for j in range(32)]
        rooms = [_room("r0", 0, -256, -256, 256, 256),
                 _room("r1", 1, -256, -256, 256, 256)]
        proj = _make_proj("synth_nospot", "synth_nospot", [64 * 5, 64 * 5, 0.0], rooms)
        _p, rep = self._run_both(proj)
        self.assertTrue(any("off navmesh" in row[4] for row in rep["levels"]),
                        "expected off-navmesh fallback, got %r" % (rep["levels"],))

    def test_start_reanchor(self):
        # dead zone over the start anchor only: the start level must move.
        self.stub.backgrounds["synth_reanchor"] = _make_bg(64.0, 120, 80, plateau=(70, 40, 110, 70))
        self.stub.dead["synth_reanchor"] = [(i, j) for i in range(8, 14) for j in range(8, 14)]
        rooms = [_room("r0", 0, -512, -512, 512, 512),
                 _room("r1", 1, -1024, -512, 1024, 512)]
        proj = _make_proj("synth_reanchor", "synth_reanchor", [64 * 10, 64 * 10, 0.0], rooms)
        p_old, _rep = self._run_both(proj)
        self.assertIsNotNone(p_old["import"]["level_fit"]["reanchor"],
                             "expected the start level to re-anchor")

    def test_region_arena(self):
        # survival arena: start level goes inside the region circle.
        self.stub.backgrounds["synth_region"] = _make_bg(64.0, 120, 80, plateau=(70, 40, 110, 70))
        self.stub.dead["synth_region"] = []
        rooms = [_room("r0", 0, -512, -512, 512, 512),
                 _room("r1", 1, -1024, -512, 1024, 512)]
        proj = _make_proj("synth_region", "synth_region", [64 * 10, 64 * 10, 0.0], rooms)
        region = (64 * 85, 64 * 55, 64 * 20)
        p_old, _rep = self._run_both(proj, region=region)
        self.assertIsNotNone(p_old["import"]["level_fit"]["reanchor"],
                             "expected the start level to move into the region")


# ---------------------------------------------------------------------------
# timing-patch wiring: patched visual_bundle / model_convert import with the
# REAL timed decorator (not the no-op fallback) and the decorated entry
# points keep their original function underneath (functools.wraps).
# ---------------------------------------------------------------------------

class TestTimingPatchWiring(unittest.TestCase):
    def test_entry_points_are_timed(self):
        import map_import
        import model_convert
        import visual_bundle
        for mod, fns in ((map_import, ["build_pack", "build_bundle", "level_fit"]),
                         (visual_bundle, ["export_obj"]), (model_convert, ["convert"])):
            self.assertIs(mod.timed, MBT.timed, "%s did not import the real timed" % mod.__name__)
            self.assertIs(mod.write_build_report, MBT.write_build_report)
            for fn_name in fns:
                fn = getattr(mod, fn_name)
                self.assertTrue(hasattr(fn, "__wrapped__"), "%s.%s is not timed" % (mod.__name__, fn_name))
                self.assertEqual(fn.__wrapped__.__name__, fn_name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
