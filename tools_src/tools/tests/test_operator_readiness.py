"""Offline operator regressions. Only synthetic geometry is written to temporary files."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bo3_character_to_ff as char
import bw_char_preflight as pre
import custom_ff_core as core


class ColorTests(unittest.TestCase):
    def test_read_packed_and_float_layers_through_split(self):
        words = [0xFF0000FF, 0x8000FF00, 0x00FF0000]
        layer = [[0.125, 0.5, 0.25, 1.0]] * 3
        node = core._node(core.CAST["mesh"], 5, [
            core._prop("f", "i", [0, 1, 2]),
            core._prop("c0", "i", words),
            core._prop("c1", "v4", layer)])
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "synthetic.cast"
            dest.write_bytes(b"cast" + bytes(12) + core._node(core.CAST["root"], 1, [], [node]))
            _, meshes = char.read(str(dest))
        extras = core.cast_extras(meshes[0], [2, 0, 1])
        np.testing.assert_allclose(extras["c0"], [[0,0,1,0], [1,0,0,1], [0,1,0,128/255]])
        np.testing.assert_array_equal(extras["c1"], layer)
        self.assertEqual(core._cast_extra_props(extras, 3)[2], 2)

    def test_every_byte_in_every_channel(self):
        v = np.arange(256, dtype=np.uint32)
        packed = v | ((255-v)<<8) | (v<<16) | ((255-v)<<24)
        props = {"c0": packed}
        char.unpack_mesh_colors(props)
        back = np.rint(props["c0"]*255).astype(np.uint8).view("<u4").ravel()
        np.testing.assert_array_equal(back, packed)

    def test_invalid_layers_still_refused(self):
        for v in (np.zeros(200, dtype=np.float32), np.full((200,4), np.nan)):
            props = {"c0": v}
            char.unpack_mesh_colors(props)
            with self.assertRaises(core.BadInput):
                core._cast_extra_props(props, 200)


class ScopeTests(unittest.TestCase):
    def test_no_filter_is_explicitly_reported(self):
        self.assertEqual(pre.map_scope({"zone_load":"per_map"})[0], "NOTE")

    def test_filter(self):
        self.assertEqual(pre.map_scope({"zone_load":"per_map","zone_maps":["zm_demo"]})[:2],
                         ("PASS", ["zm_demo"]))

    def test_bad_scopes(self):
        for value in (None, "zm_demo", [], [""], [2], ["a"]*5):
            self.assertEqual(pre.map_scope({"zone_load":"per_map","zone_maps":value})[0], "FAILED")
        self.assertEqual(pre.map_scope({})[0], "FAILED")

    def test_process_name(self):
        with patch.object(pre.subprocess, "run") as run:
            run.return_value.stdout = '"cod25-cod.exe","123"'
            self.assertIn("cod25-cod.exe", pre.running())


class PreflightTests(unittest.TestCase):
    """a stand-in mods folder: every pack gets its report, whatever is wrong with one of them"""
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.mods = Path(t.name) / "mods"
        (self.mods / "blackwing_menu" / "lua").mkdir(parents=True)
        self.on = {"stock_mod_zones": True}
        self.menu('    [1] = "bw_ch_one", -- ONE')

    def menu(self, text):
        (self.mods / "blackwing_menu" / "lua" / pre.LUA).write_text(text + "\n", encoding="utf-8")

    def pack(self, name, model, mod='{"zone_load": "per_map", "zone_maps": ["zm_demo"]}', scripts=0):
        d = self.mods / name
        (d / "scripts").mkdir(parents=True)
        (d / "bw_models.json").write_text(json.dumps({"zone": "kmod_" + name, "models": [{"name": model}]}), encoding="utf-8")
        if mod is not None:
            (d / "mod.json").write_text(mod, encoding="utf-8")
        for i in range(scripts):
            (d / "scripts" / ("s%02d.gscc" % i)).write_bytes(b"x")
        self.on[name] = True

    def run_it(self):
        (self.mods.parent / "mods.json").write_text(json.dumps({"enabled": self.on}), encoding="utf-8")
        out = io.StringIO()
        with patch.object(pre.bw_paths, "kronos_mods", return_value=str(self.mods)), patch.object(pre, "running", return_value=[]), \
                patch.object(pre, "own_map_hosts", return_value={}), contextlib.redirect_stdout(out):
            code = pre.main(["--json"])
        return code, {z: {c[1].split(" ")[0] + " " + c[1].split(" ")[1]: c for c in d["checks"]} for z, d in json.loads(out.getvalue())["zones"].items()}

    def test_menu_offers_a_character(self):
        self.pack("a", "bw_ch_one"); self.pack("b", "bw_ch_two")
        _, z = self.run_it()
        self.assertEqual((z["a"]["every model"][0], z["b"]["every model"][0]), ("PASS", "FAILED"))

    def test_list_file_of_the_pack(self):
        self.menu("O.ownModel = function(i) end"); self.pack("a", "bw_ch_one"); self.pack("b", "bw_ch_two")
        (self.mods / "a" / "lua").mkdir()
        (self.mods / "a" / "lua" / "a_list_post.lua").write_text('  [745] = "bw_ch_one",\n', encoding="utf-8")
        _, z = self.run_it()
        self.assertEqual((z["a"]["every model"][0], z["b"]["every model"][0]), ("PASS", "FAILED"))

    def test_broken_mod_json_hides_nothing(self):
        for i, bad in enumerate((None, "{", "[]")):
            self.pack("p%d" % i, "bw_ch_one", bad)
        self.pack("z", "bw_ch_one")
        code, z = self.run_it()
        self.assertEqual(code, 1)
        self.assertEqual([z[p]["map scope"][0] for p in ("p0", "p1", "p2", "z")], ["FAILED"] * 3 + ["PASS"])

    def test_every_script_counts(self):
        self.pack("a", "bw_ch_one", scripts=63); self.pack("b", "bw_ch_one", scripts=2)
        _, z = self.run_it()
        self.assertEqual((z["a"]["its scripts"][0], z["b"]["its scripts"][0]), ("PASS", "FAILED"))
        self.assertIn("64, 65 of 65", z["b"]["its scripts"][2])


if __name__ == "__main__":
    unittest.main()
