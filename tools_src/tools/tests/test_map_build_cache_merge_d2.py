"""test_map_build_cache_merge_d2.py - the build caches as merged into the tools (merge d2, 12-01).

Ported from Muse's test_patched_model_convert.py (which patched a pristine fixture copy); this runs the REAL
tools/model_convert.py, and adds the "never stale" rules the merge added:
  * room cache: unchanged -> SKIPPED with no output rewritten; mesh edit / tampered output / TEXTURE edit /
    convert OPTION change / tools CODE change -> REBUILT; BW_BUILD_CACHE=0 -> no cache at all.
  * pack input tracker (map_import build_bundle cache): a recorded input whose bytes change, a probed file that
    APPEARS, a listed folder that gains a file -> the entry is stale.
Synthetic data only; offline. Run: python tests/test_map_build_cache_merge_d2.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(HERE, "fixtures", "muse_cache"))

import map_build_cache as MBC  # noqa: E402
from make_synth import make_room_obj  # noqa: E402


def make_bundle(root):
    from PIL import Image
    for rid in ("r01", "r02"):
        os.makedirs(os.path.join(root, "rooms", rid), exist_ok=True)
    os.makedirs(os.path.join(root, "textures"), exist_ok=True)
    Image.new("RGB", (64, 64), (180, 120, 60)).save(os.path.join(root, "textures", "tex_col.png"))
    Image.new("RGB", (64, 64), (128, 128, 255)).save(os.path.join(root, "textures", "tex_nrm.png"))
    make_room_obj(os.path.join(root, "rooms", "r01", "r01.obj"), cols=10, rows=5, x0=0.0, seed=1)
    make_room_obj(os.path.join(root, "rooms", "r02", "r02.obj"), cols=10, rows=5, x0=500.0, seed=2)
    rooms = []
    for rid in ("r01", "r02"):
        rooms.append({"room": rid, "name": rid, "level": 0, "transform": {"level_offset": [0, 0, 0]},
                      "mesh": {"file": "rooms/%s/%s.obj" % (rid, rid), "mtl": "rooms/%s/%s.mtl" % (rid, rid)},
                      "materials": [{"name": "mat_wall", "colour_map": "tex_col.png", "normal_map": "tex_nrm.png"}]})
    with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "blackwing_visual_bundle", "version": 1, "project": "synth_d2", "host": "x",
                   "rooms": rooms}, f, indent=1)


class TestRoomCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import model_convert
        cls.MC = model_convert
        cls.tmp = tempfile.mkdtemp(prefix="bw_d2_rooms_")
        cls.bundle = os.path.join(cls.tmp, "bundle")
        make_bundle(cls.bundle)
        cls.out = os.path.join(cls.tmp, "bw_models")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_convert(self, **kw):
        logs = []
        opts = dict(lods=[1.0, 0.5], max_tex=256, dds=False, cast=False, out=self.out)
        opts.update(kw)
        _o, idx = self.MC.convert(self.bundle, log=lambda m: logs.append(m), **opts)
        return idx, logs

    def state(self, logs, rid):
        for l in logs:
            if l.strip().startswith(rid + " ") and ("SKIPPED" in l or "REBUILT" in l):
                return "SKIPPED" if "SKIPPED" in l else "REBUILT"
        return None

    def test_sequence(self):
        self.assertIsNotNone(self.MC._MBC, "model_convert did not import map_build_cache")
        idx1, logs = self.run_convert()
        self.assertEqual(idx1["totals"]["models"], 2)
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("REBUILT", "REBUILT"))
        mt = {}
        for dp, _dn, fs in os.walk(self.out):
            for fn in fs:
                mt[os.path.join(dp, fn)] = os.path.getmtime(os.path.join(dp, fn))
        # 2 unchanged -> both skipped, nothing rewritten, same index rows
        idx2, logs = self.run_convert()
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("SKIPPED", "SKIPPED"), logs)
        self.assertEqual(idx2["totals"]["tris_per_lod"], idx1["totals"]["tris_per_lod"])
        self.assertEqual(json.dumps(idx2["models"], sort_keys=True), json.dumps(idx1["models"], sort_keys=True))
        for p, t in mt.items():
            if os.path.basename(p) not in ("index.json", ".bw_build_cache.json", "build_report.json"):
                self.assertEqual(os.path.getmtime(p), t, "rewritten on a cache hit: %s" % p)
        # 3 one mesh edited -> only that room
        with open(os.path.join(self.bundle, "rooms", "r02", "r02.obj"), "a", encoding="utf-8") as f:
            f.write("v 9999.0 9999.0 9999.0\n")
        _i, logs = self.run_convert()
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("SKIPPED", "REBUILT"), logs)
        # 4 tampered cached output -> that room
        with open(os.path.join(self.out, "r01", "mesh.json"), "w", encoding="utf-8") as f:
            f.write("tampered")
        _i, logs = self.run_convert()
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("REBUILT", "SKIPPED"), logs)
        # 5 a TEXTURE both rooms use changes -> both (Muse's key missed this: room dict + OBJ only)
        from PIL import Image
        Image.new("RGB", (64, 64), (10, 200, 30)).save(os.path.join(self.bundle, "textures", "tex_col.png"))
        _i, logs = self.run_convert()
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("REBUILT", "REBUILT"), logs)
        # 6 a convert OPTION changes -> both
        _i, logs = self.run_convert(max_tex=128)
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("REBUILT", "REBUILT"), logs)
        _i, logs = self.run_convert(max_tex=128)
        self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("SKIPPED", "SKIPPED"), logs)
        # 7 tools CODE changes (code_version) -> both
        saved = dict(MBC._CODE_VERSION)
        try:
            for k in list(MBC._CODE_VERSION):
                MBC._CODE_VERSION[k] = "0" * 64
            if not MBC._CODE_VERSION:
                MBC._CODE_VERSION[os.path.abspath(TOOLS)] = "0" * 64
            _i, logs = self.run_convert(max_tex=128)
            self.assertEqual((self.state(logs, "r01"), self.state(logs, "r02")), ("REBUILT", "REBUILT"), logs)
        finally:
            MBC._CODE_VERSION.clear()
            MBC._CODE_VERSION.update(saved)
        # 8 BW_BUILD_CACHE=0 -> no cache lines at all, still converts
        os.environ["BW_BUILD_CACHE"] = "0"
        try:
            idx8, logs = self.run_convert(max_tex=128)
        finally:
            os.environ.pop("BW_BUILD_CACHE", None)
        self.assertEqual(idx8["totals"]["models"], 2)
        self.assertFalse(any("SKIPPED" in l or "REBUILT" in l for l in logs), logs)


class TestPackInputs(unittest.TestCase):
    def test_tracker_sees_changes(self):
        # The audit hook is process-wide. Isolate this synthetic test from
        # paths recorded by earlier tests so unrelated repo folder changes
        # cannot mask the folder mutation asserted below.
        seen = MBC._SEEN
        saved = {kind: set(paths) for kind, paths in seen.items()}
        for paths in seen.values():
            paths.clear()
        MBC.install_tracker()
        tmp = tempfile.mkdtemp(prefix="bw_d2_inputs_")
        try:
            data = os.path.join(tmp, "data.json")
            folder = os.path.join(tmp, "folder")
            later = os.path.join(tmp, "built_audio.json")
            os.makedirs(folder)
            with open(data, "w", encoding="utf-8") as f:
                f.write('{"a": 1}')
            with MBC.track_stats():          # what a pack build does: read, list, probe
                with open(data, encoding="utf-8") as f:
                    f.read()
                os.listdir(folder)
                self.assertFalse(os.path.isfile(later))
            ins = MBC.snapshot_inputs()
            for want in ("file|" + os.path.normcase(data), "dir|" + os.path.normcase(folder),
                         "file|" + os.path.normcase(later)):
                self.assertIn(want, ins)
            self.assertIsNone(ins["file|" + os.path.normcase(later)], "probed-absent file must be recorded absent")
            self.assertEqual(MBC.inputs_changed(ins), "")
            with open(data, "w", encoding="utf-8") as f:
                f.write('{"a": 2}')
            self.assertIn(os.path.normcase(data), MBC.inputs_changed(ins))
            with open(data, "w", encoding="utf-8") as f:
                f.write('{"a": 1}')
            self.assertEqual(MBC.inputs_changed(ins), "")
            with open(later, "w", encoding="utf-8") as f:
                f.write("{}")
            self.assertIn("built_audio", MBC.inputs_changed(ins))
            os.remove(later)
            open(os.path.join(folder, "new.txt"), "w").close()
            self.assertIn(os.path.normcase(folder), MBC.inputs_changed(ins))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            for kind, paths in seen.items():
                paths.clear()
                paths.update(saved[kind])

    def test_entry_without_inputs_is_a_miss(self):
        tmp = tempfile.mkdtemp(prefix="bw_d2_pack_")
        try:
            gsc = os.path.join(tmp, "p.gsc")
            with open(gsc, "w") as f:
                f.write("x")
            man = MBC.CacheManifest(MBC.manifest_path_for(tmp))
            man.record_pack("k", "fp", gsc)              # Muse-format entry: no input record
            hit, why, _e = MBC.check_pack_full(man, "k", "fp")
            self.assertFalse(hit, why)
            man.record_pack("k", "fp", gsc, inputs={})
            hit, why, _e = MBC.check_pack_full(man, "k", "fp")
            self.assertTrue(hit, why)
            self.assertFalse(MBC.check_pack_full(man, "k", "other")[0])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_code_version_covers_templates(self):
        v = MBC.code_version(TOOLS)
        self.assertEqual(len(v), 64)
        self.assertIn(".gsc", MBC.CODE_EXTS)
        self.assertIn(".py", MBC.CODE_EXTS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
