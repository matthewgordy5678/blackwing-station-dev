"""End-to-end tests for the 4-component BO7 Native Pipeline:
1. Asset Compiler (1 original textured model)
2. World Compiler (1 real editable Radiant room: spawn_bay_radiant.map)
3. Runtime Loader (offline SHA-256/DAG validation + read-only BO7 interface probe)
4. Gameplay Compiler (collision, navigation footprint, spawns, lighting contract)
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\tools")
DATA = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\data")
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.asset_compiler import compile_model_package  # noqa: E402
from bo7_native.gameplay_integration import compile_gameplay_contract  # noqa: E402
from bo7_native.runtime_backend import validate_and_probe_runtime  # noqa: E402
from bo7_native.world_compiler import compile_world_room  # noqa: E402


class BO7NativePipelineTests(unittest.TestCase):
    def test_1_original_textured_model_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            obj = t / "mustafar_crate.obj"
            obj.write_text(
                "v 0 0 0\nv 1 0 0\nv 1 1 0\nvt 0 0\nvt 1 0\nvt 1 1\nvn 0 0 1\nusemtl mustafar_metal\nf 1/1/1 2/2/1 3/3/1\n",
                encoding="utf-8",
            )
            tex = t / "mustafar_metal_c.png"
            tex.write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNGDATA")
            out_dir = t / "pkg_model"

            ar = compile_model_package("mustafar_crate", obj, out_dir, textures=[tex])
            self.assertFalse(ar["stock_substitution"])
            self.assertFalse(ar["runtime_ready"])
            self.assertEqual(ar["model_info"]["vertices"], 3)
            self.assertEqual(ar["model_info"]["faces"], 1)
            self.assertEqual(ar["loader_contract"]["status"], "validated_offline_only")

            rr = validate_and_probe_runtime(out_dir, kronos_root=None)
            self.assertEqual(rr["offline_validation"]["status"], "validated_offline_only")
            self.assertEqual(rr["native_registration_status"], "blocked_missing_runtime_interface")
            self.assertFalse(rr["runtime_ready"])
            self.assertEqual(len(rr["missing_runtime_requirements"]), 5)

    def test_2_real_blackwing_station_room_world_gameplay_and_runtime_probe(self) -> None:
        room_map = DATA / "spawn_bay_radiant.map"
        self.assertTrue(room_map.is_file(), "Expected data/spawn_bay_radiant.map")
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "pkg_spawn_bay"
            wr = compile_world_room("blackwing_spawn_bay", room_map, out_dir)
            self.assertGreater(wr["summary"]["brushes"], 0)
            self.assertGreater(wr["summary"]["entities"], 0)
            self.assertFalse(wr["stock_substitution"])
            self.assertFalse(wr["host_map_routing_used"])
            self.assertFalse(wr["runtime_ready"])

            gr = compile_gameplay_contract(out_dir)
            self.assertTrue(gr["offline_gameplay_contract_valid"])
            self.assertFalse(gr["bo7_runtime_launchable"])
            self.assertFalse(gr["host_map_routing_used"])

            rr = validate_and_probe_runtime(out_dir, kronos_root=r"C:\BO7 Kronos\cod25\kronos")
            self.assertEqual(rr["offline_validation"]["status"], "validated_offline_only")
            self.assertEqual(rr["native_registration_status"], "blocked_missing_runtime_interface")
            self.assertFalse(rr["verified_in_game"])


if __name__ == "__main__":
    unittest.main()
