from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.world_compiler import (compile_world_project, compile_world_room,
                                       iter_project_world_documents, parse_radiant_map,
                                       read_world_package)  # noqa: E402
import loader_contract  # noqa: E402


def _face(points: tuple[tuple[int, int, int], ...], material: str) -> str:
    p1, p2, p3 = points
    return (f"( {p1[0]} {p1[1]} {p1[2]} ) ( {p2[0]} {p2[1]} {p2[2]} ) "
            f"( {p3[0]} {p3[1]} {p3[2]} ) {material} 64 64 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0")


def _cube(material: str = "mustafar_wall") -> str:
    faces = [
        ((0, 0, 0), (64, 0, 0), (64, 64, 0)),
        ((0, 0, 64), (64, 64, 64), (64, 0, 64)),
        ((0, 0, 0), (0, 64, 0), (0, 64, 64)),
        ((64, 0, 0), (64, 0, 64), (64, 64, 64)),
        ((0, 64, 0), (64, 64, 0), (64, 64, 64)),
        ((0, 0, 0), (0, 0, 64), (64, 0, 64)),
    ]
    return "// brush 0\n{\n" + "\n".join(_face(f, material) for f in faces) + "\n}\n"


def _entity(keys: dict[str, str], brush: str = "") -> str:
    kv = "\n".join(f'"{key}" "{value}"' for key, value in keys.items())
    return f"// entity 0\n{{\n{kv}\n{brush}}}\n"


def _write_room(root: Path) -> Path:
    source = root / "room.map"
    source.parent.mkdir(parents=True, exist_ok=True)
    text = "iwmap 4\n\"000_Global\" flags expanded active\n"
    text += _entity({"classname": "worldspawn", "skyboxmodel": "skybox_mustafar", "ssi": "mustafar_night"}, _cube())
    text += _entity({"classname": "light", "origin": "32 32 96", "_color": "1 0.3 0.05", "radius": "640", "intensity": "2.5"})
    text += _entity({"classname": "info_player_start", "origin": "16 24 8", "angles": "0 90 0"})
    text += _entity({"classname": "trigger_multiple", "targetname": "door_use", "origin": "64 32 0", "script_flag": "door_open"}, _cube("clip"))
    text += _entity({"classname": "misc_model", "model": "props/custom_crate", "origin": "24 40 8",
                     "angles": "0 45 0", "modelscale_vec": "1 1.5 2"})
    text += _entity({"classname": "misc_model", "model": "maps/_prefabs/door.map", "origin": "128 0 0",
                     "angles": "0 90 0", "modelscale": "0.75"})
    source.write_text(text, encoding="utf-8")
    return source


class WorldCompilerTests(unittest.TestCase):
    def test_parse_retains_mesh_uv_entity_light_and_prefab_placement(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            source = _write_room(root)
            (root / "model_export" / "props").mkdir(parents=True)
            (root / "model_export" / "props" / "custom_crate.xmodel_export").write_text("source model", encoding="utf-8")
            (root / "maps" / "_prefabs").mkdir(parents=True)
            (root / "maps" / "_prefabs" / "door.map").write_text(
                "iwmap 4\n" + _entity({"classname": "worldspawn"}, _cube("prefab_metal")), encoding="utf-8")

            world = parse_radiant_map(source, source_roots=[root])
            self.assertEqual(world["brush_count"], 2)
            self.assertGreaterEqual(world["geometry_validation"]["closed_convex_brushes"], 2)
            self.assertTrue(world["geometry_reconciliation"]["all_source_brushes_accounted"])
            self.assertEqual(world["geometry_reconciliation"]["category_counts"]["visual_geometry"], 1)
            self.assertEqual(world["geometry_reconciliation"]["category_counts"]["trigger"], 1)
            face = world["brushes"][0]["face_uv"][0]
            self.assertEqual(face["material"], "mustafar_wall")
            self.assertEqual(face["radiant_parameters"], [64.0, 64.0, 0.0, 0.0, 0.0, 0.0])
            self.assertTrue(face["mapping_preserved_verbatim"])
            self.assertEqual(world["lights"][0]["origin"], [32.0, 32.0, 96.0])
            self.assertEqual(world["lights"][0]["source_keys"]["_color"], "1 0.3 0.05")
            self.assertEqual(world["player_spawns"][0]["origin"], [16.0, 24.0, 8.0])
            self.assertEqual(world["model_references"][0]["angles"], "0 45 0")
            prefab = next(row for row in world["dependencies"]["resolved_references"] if row["kind"] == "prefab_map")
            self.assertEqual(prefab["placement"], {"origin": [128.0, 0.0, 0.0], "angles": "0 90 0", "scale": "0.75"})
            self.assertTrue(world["preservation"]["source_project_modified"] is False)
            self.assertFalse(world["runtime_ready"])

    def test_legacy_package_without_lighting_sidecar_still_exposes_source_lights(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / "legacy.bwmap.zip"
            entities = [{"id": "e0", "keys": {"classname": "worldspawn", "skyboxmodel": "legacy_sky"}},
                        {"id": "e1", "keys": {"classname": "light", "origin": "1 2 3",
                                                   "_color": "1 0.2 0.1", "radius": "300"}}]
            manifest = {"map": {"id": "legacy", "name": "Legacy", "source_sha256": "abc"},
                        "entities": entities, "lights": [{"entity": "e1", "origin": [1, 2, 3],
                                                           "color": "1 0.2 0.1", "radius": "300", "keys": entities[1]["keys"]}],
                        "collision": {}, "model_references": [], "material_references": [],
                        "material_textures": {}, "resolved_references": [], "unresolved_references": [],
                        "native_bo7_loading_verified": False}
            geometry = {"brushes": [], "patches_unconverted": 0}
            entity_sidecar = {"entities": entities, "lights": manifest["lights"], "collision": []}
            dependencies = {"dependencies": [], "unresolved_references": []}
            with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("map_intermediate.json", json.dumps(manifest))
                archive.writestr("geometry/brush_geometry.json", json.dumps(geometry))
                archive.writestr("entities_lighting_collision.json", json.dumps(entity_sidecar))
                archive.writestr("dependencies.json", json.dumps(dependencies))

            document = read_world_package(package)
            self.assertEqual(document["lighting_environment"]["compatibility_source"],
                             "legacy_package_entity_sidecar")
            self.assertEqual(document["lighting_environment"]["counts"]["point_lights"], 1)
            self.assertEqual(document["lighting_environment"]["worldspawn"][0]["keys"]["skyboxmodel"],
                             "legacy_sky")

    def test_room_build_writes_reusable_package_and_loader_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "project"
            source = _write_room(root)
            out = Path(temp) / "build"
            report = compile_world_room("mustafar test room", source, out)

            self.assertEqual(report["schema"], "bo7_world_compiler_report/2")
            self.assertEqual(report["summary"]["brushes"], 2)
            self.assertGreater(report["summary"]["closed_brushes"], 0)
            self.assertFalse(report["stock_substitution"])
            self.assertFalse(report["host_map_routing_used"])
            self.assertFalse(report["runtime_ready"])
            self.assertTrue(Path(report["package"]).is_file())
            self.assertTrue(Path(report["world_document"]).is_file())
            self.assertTrue(Path(report["geometry_reconciliation_file"]).is_file())
            self.assertTrue(report["summary"]["geometry_reconciliation"]["accounted"])
            self.assertEqual(source.read_bytes(), (root / "room.map").read_bytes())

            with zipfile.ZipFile(report["package"]) as package:
                self.assertIsNone(package.testzip())
                manifest = json.loads(package.read("map_intermediate.json"))
                self.assertTrue(manifest["offline_only"])
                self.assertEqual(manifest["map"]["source_sha256"], report["source_sha256"])
                geometry = json.loads(package.read("geometry/brush_geometry.json"))
                self.assertEqual(len(geometry["brushes"]), 2)
                self.assertTrue(all(b["polyhedron"]["closed"] for b in geometry["brushes"]))
                reconciled = json.loads(package.read("geometry/geometry_reconciliation.json"))
                self.assertEqual(reconciled["source_brush_count"], 2)
                self.assertTrue(reconciled["all_source_brushes_accounted"])
                manifest_reconciliation = manifest["geometry_reconciliation"]
                self.assertTrue(manifest_reconciliation["all_source_brushes_accounted"])

            loader = loader_contract.validate_asset_package(out)
            self.assertEqual(loader["status"], "validated_offline_only")
            self.assertFalse(loader["runtime_ready"])

    def test_project_build_reuses_shared_incremental_batch_converter(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "mustafar_project"
            _write_room(root)
            out = Path(temp) / "batch"
            seen = []
            first = compile_world_project(root, out, progress=lambda i, n, label: seen.append((i, n, label)))
            self.assertEqual(first["world_compiler"]["map_package_count"], 1)
            self.assertEqual(first["world_compiler"]["failed_count"], 0)
            self.assertFalse(first["world_compiler"]["native_bo7_loading_verified"])
            self.assertTrue(any(row[0] == 1 for row in seen))
            self.assertTrue((out / "room.bwmap.zip").is_file())
            document = next(iter_project_world_documents(first))
            self.assertEqual(document["schema"], "blackwing.project_world_document/1")
            self.assertEqual(document["map"]["id"], "room")
            self.assertEqual(len(document["geometry"]["brushes"]), 2)
            self.assertGreater(document["lighting_environment"]["counts"]["point_lights"], 0)
            self.assertGreater(len(document["collision_brushes"]), 0)
            self.assertFalse(document["runtime_ready"])

            from_disk = next(iter_project_world_documents(out))
            self.assertEqual(from_disk["source_sha256"], document["source_sha256"])

            second = compile_world_project(root, out)
            self.assertEqual(second["maps"][0]["status"], "unchanged")


if __name__ == "__main__":
    unittest.main()
