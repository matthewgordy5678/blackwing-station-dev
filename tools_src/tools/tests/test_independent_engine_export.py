"""Regression tests for source-faithful Godot reference geometry export."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native import independent_engine_export as exporter  # noqa: E402


def _cube_faces(x0=0.0, x1=4.0, y0=0.0, y1=4.0, z0=0.0, z1=4.0):
    # Deliberately inconsistent input winding: exporter must orient each face outward.
    return [
        {"plane": 0, "vertices": [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]]},
        {"plane": 1, "vertices": [[x0, y0, z1], [x0, y1, z1], [x1, y1, z1], [x1, y0, z1]]},
        {"plane": 2, "vertices": [[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]]},
        {"plane": 3, "vertices": [[x1, y0, z0], [x1, y0, z1], [x1, y1, z1], [x1, y1, z0]]},
        {"plane": 4, "vertices": [[x0, y0, z0], [x0, y0, z1], [x1, y0, z1], [x1, y0, z0]]},
        {"plane": 5, "vertices": [[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]]},
    ]


def _ramp_face():
    return {"plane": 6, "vertices": [[0.0, 0.0, 0.0], [4.0, 0.0, 0.0],
                                       [4.0, 4.0, 2.0], [0.0, 4.0, 2.0]]}


def _fixture(tmp: Path, *, source_name="mustafar_test.map", faces=None):
    source = tmp / source_name
    source.write_text("// editable Radiant source fixture\n", encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    pkg = tmp / "package"
    (pkg / "world").mkdir(parents=True)
    (pkg / "world" / source.name).write_bytes(source.read_bytes())
    world = {
        "schema": "blackwing.world_source/1",
        "room_name": "mustafar_test",
        "source_map": str(source),
        "source_sha256": digest,
        "brushes": [{"id": "room_brush", "classname": "worldspawn",
                     "materials": ["mustafar_wall"],
                     "bounds": [-4, -4, 0, 8, 8, 8],
                     "face_uv": [{"radiant_parameters": [256, 256, 0, 0, 0, 0]}],
                     "polyhedron": {"closed": True, "vertices": [[0, 0, 0], [4, 4, 2]],
                                    "faces": faces if faces is not None else _cube_faces() + [_ramp_face()]}}],
        "lights": [], "player_spawns": [], "zombie_spawns": [], "patches_unconverted": 0,
    }
    (pkg / "world" / "mustafar_test.world.json").write_text(json.dumps(world), encoding="utf-8")
    return pkg, world


class IndependentEngineExportTests(unittest.TestCase):
    def test_obj_emits_outward_normals_and_consistent_face_winding(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            _, world = _fixture(tmp)
            obj = tmp / "geometry.obj"
            mtl = tmp / "geometry.mtl"
            exporter._export_reconstructed_obj(world, obj, mtl, tex_search_roots=[])
            lines = obj.read_text(encoding="utf-8").splitlines()
            vertices = [tuple(map(float, line.split()[1:4])) for line in lines if line.startswith("v ")]
            normals = [tuple(map(float, line.split()[1:4])) for line in lines if line.startswith("vn ")]
            faces = [line for line in lines if line.startswith("f ")]
            self.assertTrue(faces)
            for face in faces:
                refs = [tuple(map(int, token.split("/"))) for token in face.split()[1:]]
                a, b, c = (vertices[refs[i][0] - 1] for i in range(3))
                ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
                ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
                cross = (ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2],
                         ab[0] * ac[1] - ab[1] * ac[0])
                normal = normals[refs[0][2] - 1]
                self.assertGreater(sum(cross[i] * normal[i] for i in range(3)), 0, face)
                self.assertTrue(all(len(ref) == 3 for ref in refs))

    def test_uv_projection_flips_v_and_ramp_is_source_geometry(self):
        points = [[0, 0, 0], [4, 0, 0], [4, 8, 0], [0, 8, 0]]
        godot = [exporter._godot_point(point) for point in points]
        normal = exporter._face_normal(godot)
        uvs = exporter._project_face_uvs(points, godot, normal)
        self.assertGreater(uvs[0][1], uvs[2][1])  # source V direction is flipped for OBJ

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            _, world = _fixture(tmp)
            diagnostics = exporter._geometry_diagnostics(world)
            self.assertGreaterEqual(diagnostics["sloped_faces_preserved"], 1)
            self.assertIn("Radiant-exact mapping unverified", diagnostics["uv_projection"])
            self.assertIn("generated_uv_density_median_uv_per_m2", diagnostics)

    def test_per_face_material_assignments_are_retained(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            _, world = _fixture(tmp)
            world["brushes"][0]["face_uv"] = [
                {"material": "floor_original" if index == 0 else "wall_original"}
                for index in range(7)
            ]
            obj = tmp / "materials.obj"
            mtl = tmp / "materials.mtl"
            exporter._export_reconstructed_obj(world, obj, mtl, tex_search_roots=[])
            groups = {line for line in obj.read_text(encoding="utf-8").splitlines() if line.startswith("usemtl ")}
            self.assertIn("usemtl floor_original", groups)
            self.assertIn("usemtl wall_original", groups)
            self.assertIn("newmtl floor_original", mtl.read_text(encoding="utf-8"))

    def test_missing_source_or_geometry_fails_closed(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            pkg, world = _fixture(tmp)
            (pkg / "world" / "mustafar_test.map").unlink()
            source_path = Path(world["source_map"])
            source_path.unlink()
            with self.assertRaises(FileNotFoundError):
                exporter._verify_world_source(pkg, world)

            world["source_map"] = str(tmp / "empty.map")
            (tmp / "empty.map").write_text("// empty\n", encoding="utf-8")
            world["source_sha256"] = hashlib.sha256((tmp / "empty.map").read_bytes()).hexdigest()
            world["brushes"] = []
            with self.assertRaisesRegex(ValueError, "No reconstructed Radiant brush faces"):
                exporter._verify_world_source(pkg, world)

    def test_export_report_contains_source_and_visual_fidelity_warnings(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            pkg, _ = _fixture(tmp)
            out = tmp / "godot"
            report = exporter.export_godot4_project(pkg, out, "Mustafar Test", texture_search_roots=[])
            saved = json.loads((out / "independent_export_report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["source_verification"]["synthetic_box_fallback_used"], False)
            self.assertEqual(saved["geometry_diagnostics"]["closed_render_brushes"], 1)
            self.assertIn("Radiant-exact", saved["geometry_diagnostics"]["uv_projection"])
            self.assertIn("generated_uv_density_median_uv_per_m2", saved["geometry_diagnostics"])
            self.assertFalse(saved["is_bo7_native"])
            self.assertEqual(report["mesh_triangles"], 14)
            self.assertTrue(saved["geometry_reconciliation"]["all_source_brushes_accounted"])
            self.assertTrue((out / "geometry_reconciliation.json").is_file())
            self.assertTrue((out / "source_entities.json").is_file())
            self.assertTrue((out / "material_fidelity.json").is_file())
            self.assertTrue((out / "lighting_fidelity.json").is_file())

    def test_collision_trigger_sky_and_volume_are_separate_retained_roles(self):
        import copy

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            pkg, world = _fixture(tmp)
            base = copy.deepcopy(world["brushes"][0])

            def named_brush(name, category, classname=None, entity="e1"):
                row = copy.deepcopy(base)
                row["id"] = name
                row["entity"] = entity
                row["classname"] = classname or "worldspawn"
                row["materials"] = [category]
                for face in row["face_uv"]:
                    face["material"] = category
                return row

            world["brushes"] = [
                base,
                named_brush("clip_wall", "clip"),
                named_brush("use_trigger", "trigger", "trigger_use"),
                named_brush("sky_shell", "sky"),
                named_brush("fog_volume", "volume", "info_volume"),
            ]
            world["brush_count"] = 5
            world["entities"] = [{"id": "e1", "keys": {
                "classname": "trigger_use", "targetname": "door_use", "target": "door_hall",
            }}]
            world_path = pkg / "world" / "mustafar_test.world.json"
            world_path.write_text(json.dumps(world), encoding="utf-8")

            out = tmp / "godot_roles"
            report = exporter.export_godot4_project(pkg, out, "Mustafar Role Fixture", texture_search_roots=[])
            accounting = json.loads((out / "geometry_reconciliation.json").read_text(encoding="utf-8"))
            scene = (out / "scenes" / "main.tscn").read_text(encoding="utf-8")
            source_entities = json.loads((out / "source_entities.json").read_text(encoding="utf-8"))
            visible_obj = (out / "meshes" / "world_geometry.obj").read_text(encoding="utf-8")
            clip_obj = (out / "meshes" / "world_collision.obj").read_text(encoding="utf-8")

            self.assertEqual(accounting["category_counts"], {
                "collision": 1, "skybox": 1, "trigger": 1,
                "utility_geometry": 1, "visual_geometry": 1,
            })
            self.assertTrue(accounting["all_source_brushes_accounted"])
            self.assertEqual(report["visual_brushes_exported"], 1)
            self.assertEqual(report["collision_only_brushes_exported"], 1)
            self.assertEqual(report["trigger_volumes_preserved"], 1)
            self.assertIn("usemtl mustafar_wall", visible_obj)
            self.assertNotIn("usemtl clip", visible_obj)
            self.assertIn("usemtl clip", clip_obj)
            self.assertIn('name="CollisionGeometry" type="MeshInstance3D"', scene)
            self.assertIn("visible = false", scene)
            self.assertIn("ConvexPolygonShape3D", scene)
            self.assertIn('source_classname = "trigger_use"', scene)
            self.assertIn('metadata/source_brush_id = "use_trigger"', scene)
            self.assertEqual(source_entities["entities"][0]["keys"]["target"], "door_hall")

    def test_mustafar_legacy_74_exclusions_are_individually_accounted(self):
        import copy

        with tempfile.TemporaryDirectory() as raw:
            _, world = _fixture(Path(raw))
            base = world["brushes"][0]

            def copies(prefix, count, material, classname="worldspawn"):
                rows = []
                for index in range(count):
                    row = copy.deepcopy(base)
                    row["id"] = f"{prefix}_{index}"
                    row["classname"] = classname
                    row["materials"] = [material]
                    row["face_uv"] = [{"material": material} for _ in row["face_uv"]]
                    rows.append(row)
                return rows

            brushes = (
                copies("visual", 382, "wall")
                + copies("collision", 1177, "clip")
                + copies("trigger", 30, "trigger", "trigger_use")
                + copies("sky", 6, "sky")
                + copies("utility", 38, "volume", "info_volume")
            )
            world["brushes"] = brushes
            world["brush_count"] = 1633
            accounting = exporter.reconcile_world_brushes(world)
            self.assertEqual(accounting["source_brush_count"], 1633)
            self.assertEqual(accounting["category_counts"], {
                "collision": 1177, "skybox": 6, "trigger": 30,
                "utility_geometry": 38, "visual_geometry": 382,
            })
            self.assertTrue(accounting["all_source_brushes_accounted"])
            self.assertEqual(len(accounting["legacy_74_excluded_individually"]), 74)
            self.assertEqual(len({row["source_brush_id"] for row in accounting["legacy_74_excluded_individually"]}), 74)
            self.assertEqual(accounting["legacy_rendered_count_explained"]["reported_reconstructed_brushes"], 1559)

    def test_source_model_placements_are_retained_but_not_claimed_as_imported(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            pkg, world = _fixture(tmp)
            world["model_references"] = [{"entity": "e4", "model": "original_prop",
                                          "origin": [100, 200, 300], "angles": "0 90 0", "scale": "1.5"}]
            (pkg / "world" / "mustafar_test.world.json").write_text(json.dumps(world), encoding="utf-8")
            out = tmp / "godot_model_metadata"
            report = exporter.export_godot4_project(pkg, out, "Mustafar Model Fixture", texture_search_roots=[])
            entities = json.loads((out / "source_entities.json").read_text(encoding="utf-8"))
            self.assertEqual(entities["model_placements"][0]["origin"], [100, 200, 300])
            self.assertEqual(entities["model_placements"][0]["angles"], "0 90 0")
            self.assertIn("not instantiated", entities["placement_status"])
            self.assertFalse(report["is_bo7_native"])

    def test_standalone_light_export_preserves_source_color_radius_and_raw_records(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            pkg, world = _fixture(tmp)
            world["lights"] = [{
                "entity_id": "light_1", "origin": [10, 20, 30],
                "color": "1 0.42 0.12", "intensity": None, "radius": "520",
                "source_keys": {"_color": "1 0.42 0.12", "radius": "520", "stops": "11.6"},
            }]
            world["lighting_environment"] = {
                "worldspawn": [{"keys": {"skyboxmodel": "skybox_default_sunset"}}],
                "fog_entities": [{"keys": {"fsi": "zm_outbreak_red_fog"}}],
            }
            world_path = pkg / "world" / "mustafar_test.world.json"
            world_path.write_text(json.dumps(world), encoding="utf-8")

            out = tmp / "godot_lit"
            report = exporter.export_godot4_project(pkg, out, "Mustafar Lighting Fixture", texture_search_roots=[])
            scene = (out / "scenes" / "main.tscn").read_text(encoding="utf-8")
            source = json.loads((out / "source_lighting.json").read_text(encoding="utf-8"))

            self.assertIn("light_color = Color(1.000000, 0.420000, 0.120000, 1.0)", scene)
            self.assertIn("light_energy = 1.000", scene)
            self.assertIn("omni_range = 13.208", scene)
            self.assertEqual(source["point_lights"][0]["source_keys"]["stops"], "11.6")
            self.assertEqual(source["lighting_environment"]["worldspawn"][0]["keys"]["skyboxmodel"],
                             "skybox_default_sunset")
            light_report = report["lighting_conversion"]
            self.assertEqual(light_report["source_colors_mapped"], 1)
            self.assertEqual(light_report["source_radii_scaled_to_meters"], 1)
            self.assertIn("not original BO3 atmosphere", light_report["preview_environment"])
            self.assertFalse(report["is_bo7_native"])

    def test_aabb_overlap_is_reported_as_candidate_only(self):
        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            _, world = _fixture(tmp)
            overlap = json.loads(json.dumps(world["brushes"][0]))
            overlap["id"] = "duplicate_bounds"
            world["brushes"].append(overlap)
            diagnostics = exporter._geometry_diagnostics(world)
            self.assertGreater(diagnostics["aabb_overlap_candidate_count"], 0)
            self.assertIn("not proven mesh intersections", diagnostics["interpretation"])


if __name__ == "__main__":
    unittest.main()
