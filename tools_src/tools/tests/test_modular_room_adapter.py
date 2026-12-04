"""Focused offline tests for the modular-room planning adapter.

These checks intentionally do not install or launch BO7. Runtime, host-plaza,
collision, navigation, model, and material behavior remain unverified in-game.
"""
from __future__ import annotations

import sys
import json
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype")
TOOLS = PROJECT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native import modular_room_adapter as adapter  # noqa: E402
from bo7_native import world_compiler  # noqa: E402


def _face(vertices):
    return {"vertices": vertices}


def _flat_brush(z=0.0, classname="worldspawn"):
    # Thin, closed-looking axis-aligned slab fixture; the adapter only consumes
    # the compiler's bounds and reconstructed face vertices for this analysis.
    x0, x1, y0, y1, z0, z1 = -64.0, 64.0, -64.0, 64.0, z, z + 8.0
    faces = [
        _face([[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0]]),
        _face([[x0,y0,z1],[x0,y1,z1],[x1,y1,z1],[x1,y0,z1]]),
    ]
    return {"id": f"slab_{z}", "classname": classname, "bounds": [x0,y0,z0,x1,y1,z1],
            "materials": ["brick"], "polyhedron": {"closed": True, "faces": faces}}


class ModularRoomAdapterTests(unittest.TestCase):
    def test_shared_map_anchor_resolver_prefers_saved_projects_and_labels_fallbacks(self):
        anchors = {
            "imp_blackwing.json": [10, 20, 30],
            "imp_mustafar.json": [-944, -3504, 118],
            "imp_harvest_start.json": [-320, -256, 0],
        }
        with tempfile.TemporaryDirectory() as temp:
            maps = Path(temp) / "data" / "maps"
            maps.mkdir(parents=True)
            for name, anchor in anchors.items():
                (maps / name).write_text(json.dumps({"anchor_bo3": anchor}), encoding="utf-8")
            cases = (("blackwing_station", [10.0, 20.0, 30.0]),
                     ("mustafar", [-944.0, -3504.0, 118.0]),
                     ("harvest_feast", [-320.0, -256.0, 0.0]))
            for map_id, expected in cases:
                point, basis = adapter.resolve_map_source_anchor(map_id, project_root=temp)
                self.assertEqual(point, expected)
                self.assertTrue(basis.startswith("map_project:"))
            point, basis = adapter.resolve_map_source_anchor(
                "mustafar", project_root=temp, explicit=[1, 2, 3], fallback=[4, 5, 6])
            self.assertEqual((point, basis), ([1.0, 2.0, 3.0], "explicit_transform_config"))
        point, basis = adapter.resolve_map_source_anchor(
            "custom_project", project_root="C:\\missing_blackwing_project", fallback=[4, 5, 6],
            fallback_basis="source_start_fallback")
        self.assertEqual((point, basis), ([4.0, 5.0, 6.0], "source_start_fallback"))
        with self.assertRaisesRegex(ValueError, "exactly three"):
            adapter.resolve_map_source_anchor("mustafar", explicit=[1, 2])

    def test_host_selection_is_deterministic_and_unverified(self):
        station = adapter.select_flat_host("blackwing_station")
        mustafar = adapter.select_flat_host("mustafar")
        self.assertEqual(station["map"], "zm_sat_ruby")
        self.assertEqual(mustafar["map"], "zm_sat_hornet")
        self.assertFalse(station["free_plaza_verified"])
        self.assertFalse(mustafar["runtime_verified"])
        self.assertEqual(adapter.select_flat_host(available_hosts=["zm_sat_ruby"])["map"], "zm_sat_ruby")
        with self.assertRaises(ValueError):
            adapter.select_flat_host(available_hosts=[])

    def test_transform_aligns_anchor_with_yaw(self):
        t = adapter.room_transform([-10, -5, 0, 10, 5, 8], [100, 200, 30], 90,
                                   source_anchor=[10, 0, 2])
        self.assertAlmostEqual(t["translation"][0], 100)
        self.assertAlmostEqual(t["translation"][1], 190)
        self.assertAlmostEqual(t["translation"][2], 28)
        self.assertFalse(t["transform_verified_in_game"])

    def test_shared_transform_applies_origin_offset_units_rotation_and_inverse(self):
        tx = adapter.MapCoordinateTransform(
            (10, 20, 30), (100, 200, 300), (5, -3, 2), 90, 2.0, "in", "game_unit")
        point = tx.transform_point((11, 22, 34))
        for got, want in zip(point, (101, 199, 310)):
            self.assertAlmostEqual(got, want)
        for got, want in zip(tx.inverse_point(point), (11, 22, 34)):
            self.assertAlmostEqual(got, want)
        self.assertEqual(tx.to_dict()["schema"], "blackwing.map-coordinate-transform/1")
        with self.assertRaises(ValueError):
            adapter.MapCoordinateTransform((0, 0, 0), (0, 0, 0), unit_scale=0)

    def test_map_maker_preview_transforms_all_gameplay_layers_without_mutating_source(self):
        project = {
            "rooms": [{"id": "r1", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 64,
                                                    "floor_z": 0, "ceiling_z": 96}}],
            "walls": [{"id": "w1", "center": [32, 16, 32], "half": [8, 64, 32], "yaw": 0}],
            "doors": [{"id": "d1", "trigger": {"center": [128, 32, 48], "half": [8, 24, 40]}}],
            "player_spawns": [{"pos": [16, 16, 8], "yaw": 90}],
            "zombie_spawns": [{"pos": [24, 16, 8]}],
            "perks": [{"pos": [40, 16, 0]}],
            "buys": [{"pos": [48, 16, 0]}],
            "lights": [{"origin": [56, 16, 32], "direction": [1, 0, 0]}],
            "collision_geometry": [{"bounds": [0, 0, 0, 8, 8, 8]}],
            "navigation": {"waypoints": [{"pos": [72, 16, 8]}]},
            "pads": [{"a": [64, 16, 0], "b": [80, 16, 0]}],
        }
        tx = adapter.MapCoordinateTransform((0, 0, 0), (1000, 2000, 300), yaw_degrees=90)
        transformed = adapter.transform_map_maker_project(project, tx)
        self.assertEqual(transformed["walls"][0]["center"], [984.0, 2032.0, 332.0])
        self.assertEqual(transformed["walls"][0]["half"], [8.0, 64.0, 32.0])
        self.assertEqual(transformed["walls"][0]["yaw"], 90.0)
        self.assertEqual(transformed["player_spawns"][0]["pos"], [984.0, 2016.0, 308.0])
        self.assertEqual(transformed["doors"][0]["trigger"]["center"], [968.0, 2128.0, 348.0])
        self.assertEqual(transformed["pads"][0]["a"], [984.0, 2064.0, 300.0])
        self.assertEqual(transformed["lights"][0]["origin"], [984.0, 2056.0, 332.0])
        self.assertEqual(transformed["collision_geometry"][0]["bounds"], [992.0, 2000.0, 300.0, 1000.0, 2008.0, 308.0])
        self.assertEqual(transformed["navigation"]["waypoints"][0]["pos"], [984.0, 2072.0, 308.0])
        self.assertEqual(project["walls"][0]["center"], [32, 16, 32])
        self.assertTrue(transformed["coordinate_preview"]["preview_only"])
        self.assertEqual(transformed["coordinate_preview"]["alignment_audit"]["status"], "offline_estimates_only")
        self.assertFalse(transformed["coordinate_preview"]["alignment_audit"]["runtime_verified"])

    def test_world_transform_synchronizes_geometry_collision_nav_and_gameplay(self):
        world = {"bounds": {"min": [0, 0, 0], "max": [128, 128, 96]},
                 "brushes": [_flat_brush()],
                 "collision_brushes": [{"id": "collision1", "bounds": [-8, -64, 0, 8, 64, 128],
                                        "vertices": [[0, 0, 0], [16, 0, 0], [0, 16, 8]]}],
                 "model_references": [{"model": "crate", "origin": [4, 5, 6], "angles": "0 10 0", "scale": "1.25"},
                                      {"model": "statue", "origin": [8, 9, 10], "angles": [0, 0, 0],
                                       "scale": [1, 2, 3]},
                                      {"model": "radiant_modelscale", "origin": [12, 13, 14],
                                       "modelscale": "0.5", "modelscale_vec": "1 1.5 2"}],
                 "player_spawns": [{"pos": [10, 20, 8]}],
                 "lights": [{"origin": [20, 30, 40], "direction": [1, 0, 0], "radius": 12.5,
                             "intensity": 4.0, "color": [0.8, 0.4, 0.2]}],
                 "lighting_environment": {"lights": [{"origin": [20, 30, 40], "radius": 12.5,
                                                      "intensity": 4.0, "color": [0.8, 0.4, 0.2]}]},
                 "navigation_waypoints": [{"id": "nav1", "pos": [12, 16, 4]}],
                 "entities": [{"keys": {"origin": "4 5 6", "angles": "0 10 0", "model": "crate"}}],
                 "rooms": [{"id": "r1", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 128,
                                                          "floor_z": 0, "ceiling_z": 96},
                            "size": [128, 128, 96], "width": 128, "height": 96}],
                 "triggers": [{"bounds": [0, 0, 0, 8, 8, 8]}]}
        tx = adapter.MapCoordinateTransform((0, 0, 0), (100, 200, 300), yaw_degrees=90, unit_scale=2)
        converted = adapter.transform_world_components(world, tx)
        self.assertEqual(converted["model_references"][0]["origin"], [90.0, 208.0, 312.0])
        self.assertEqual(converted["player_spawns"][0]["pos"], [60.0, 220.0, 316.0])
        self.assertEqual(converted["lights"][0]["origin"], [40.0, 240.0, 380.0])
        for got, want in zip(converted["lights"][0]["direction"], (0.0, 1.0, 0.0)):
            self.assertAlmostEqual(got, want)
        self.assertEqual(converted["lights"][0]["radius"], 25.0)
        self.assertEqual(converted["lights"][0]["intensity"], 4.0)
        self.assertEqual(converted["lights"][0]["color"], [0.8, 0.4, 0.2])
        self.assertEqual(converted["entities"][0]["keys"]["origin"], "90 208 312")
        self.assertEqual(converted["entities"][0]["keys"]["angles"], "0 100 0")
        self.assertEqual(converted["rooms"][0]["bounds"]["floor_z"], 300.0)
        self.assertEqual(converted["model_references"][0]["scale"], "1.25")
        self.assertEqual(converted["model_references"][1]["scale"], [1, 2, 3])
        self.assertEqual(converted["model_references"][2]["modelscale"], "0.5")
        self.assertEqual(converted["model_references"][2]["modelscale_vec"], "1 1.5 2")
        self.assertEqual(converted["brushes"][0]["polyhedron"]["faces"][0]["vertices"][0], [228.0, 72.0, 300.0])
        self.assertEqual(converted["collision_brushes"][0]["vertices"][1], [100.0, 232.0, 300.0])
        self.assertEqual(converted["navigation_waypoints"][0]["pos"], [68.0, 224.0, 308.0])
        light_environment = converted["lighting_environment"]["lights"][0]
        self.assertEqual(light_environment["origin"], [40.0, 240.0, 380.0])
        self.assertEqual(light_environment["radius"], 25.0)
        self.assertEqual(light_environment["intensity"], 4.0)
        self.assertEqual(converted["rooms"][0]["size"], [256.0, 256.0, 192.0])
        self.assertEqual(converted["rooms"][0]["width"], 256.0)
        self.assertEqual(converted["rooms"][0]["height"], 192.0)
        self.assertNotEqual(converted["bounds"]["min"], world["bounds"]["min"])
        self.assertEqual(world["model_references"][0]["origin"], [4, 5, 6])
        self.assertEqual(converted["coordinate_transform"]["transformed_component_counts"]["brushes"], 1)

    def test_alignment_audit_reports_gaps_and_overlaps_as_unverified_estimates(self):
        wall_a = {"id": "wall_a", "classname": "worldspawn", "bounds": [120, 0, 0, 136, 256, 128],
                  "materials": ["brick"]}
        wall_b = {"id": "wall_b", "classname": "worldspawn", "bounds": [0, 120, 0, 256, 136, 128],
                  "materials": ["brick"]}
        world = {
            "bounds": {"min": [0, 0, 0], "max": [256, 256, 128]},
            "brushes": [wall_a, wall_b, _flat_brush()],
            "player_spawns": [{"id": "p1", "pos": [128, 128, 64], "room_id": "r1"}],
            "zombie_spawns": [{"id": "z1", "pos": [128, 128, 48]}],
            "perks": [{"id": "perk1", "pos": [32, 32, 64]}],
            "navigation_waypoints": [{"id": "n1", "pos": [128, 128, 32]}, {"id": "n2", "pos": [400, 10, 10]}],
            "rooms": [{"id": "r1"}, {"id": "r2"}],
            "room_connections": [],
        }
        collision = {"placements": [{"id": "c1", "brush_id": "wall_a", "origin": [128, 128, 64],
                                     "halfsize": [8, 128, 64]}]}
        doorway = {"id": "door1", "bounds": [120, 96, 0, 136, 160, 96]}
        audit = adapter.audit_map_alignment(world, collision_plan=collision, doorways=[doorway])
        self.assertEqual(audit["status"], "offline_estimates_only")
        self.assertEqual(audit["visual_walls_without_collision_candidate"]["wall_ids_without_candidate"], ["wall_b"])
        self.assertEqual(audit["doorways"]["checks"][0]["status"], "potentially_blocked_by_collision_candidate")
        self.assertTrue(audit["player_spawn_safety"]["possible_wall_overlaps"])
        self.assertTrue(audit["zombie_relocation"]["possible_wall_overlaps"])
        self.assertTrue(audit["navigation_coordinates"]["out_of_bounds"])
        self.assertEqual(audit["room_reachability"]["unreachable_room_ids"], ["r2"])
        self.assertFalse(audit["runtime_verified"])

    def test_alignment_audit_keeps_missing_inputs_unknown(self):
        audit = adapter.audit_map_alignment({"rooms": [{"id": "a"}, {"id": "b"}]})
        self.assertEqual(audit["visual_walls_without_collision_candidate"]["status"],
                         "unknown_no_collision_source_or_candidate_ids")
        self.assertEqual(audit["doorways"]["status"], "unknown_no_doorway_records")
        self.assertEqual(audit["floor_heights"]["status"], "unknown_no_floor_faces")
        self.assertEqual(audit["player_spawn_safety"]["status"], "unknown_no_player_spawns")
        self.assertEqual(audit["navigation_coordinates"]["status"], "unknown_no_waypoints")
        self.assertEqual(audit["room_reachability"]["status"], "unknown_missing_room_connection_ids")

    def test_alignment_audit_reads_map_maker_half_extent_wall_records(self):
        audit = adapter.audit_map_alignment({
            "walls": [{"id": "wall_1", "purpose": "wall", "center": [0, 0, 48],
                       "half": [8, 64, 48], "yaw": 0}],
            "doors": [{"id": "door_1", "trigger": {"center": [0, 0, 48], "half": [8, 24, 40]}}],
        })
        self.assertEqual(audit["visual_walls_without_collision_candidate"]["wall_count"], 1)
        self.assertEqual(audit["doorways"]["checks"][0]["status"], "unknown_no_collision_source")

    def test_alignment_audit_uses_door_room_links_for_reachability(self):
        world = {
            "rooms": [
                {"id": "a", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 128, "floor_z": 0}},
                {"id": "b", "bounds": {"x0": 128, "y0": 0, "x1": 256, "y1": 128, "floor_z": 0}},
                {"id": "c", "bounds": {"x0": 512, "y0": 0, "x1": 640, "y1": 128, "floor_z": 0}},
            ],
            "player_spawns": [{"id": "spawn", "room": "a", "pos": [64, 64, 8]}],
            "doors": [{"id": "door_bc", "opens": ["b", "c"],
                       "trigger": {"center": [384, 64, 48], "half": [16, 24, 48]}}],
            "perks": [{"id": "perk_c", "room": "c", "pos": [576, 64, 8]}],
        }
        audit = adapter.audit_map_alignment(world)
        self.assertEqual(audit["room_reachability"]["unreachable_room_ids"], [])
        self.assertEqual(audit["room_reachability"]["explicit_door_edges"],
                         [{"from": "b", "to": "c", "source": "door_bc"}])
        self.assertEqual(audit["room_reachability"]["status"], "offline_room_and_door_graph_estimate")
        self.assertEqual(audit["perks_and_buys"]["unreachable_candidates"], [])

    def test_alignment_audit_uses_source_pad_endpoints_for_room_connectivity(self):
        world = {
            "rooms": [
                {"id": "start", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 128, "floor_z": 0}},
                {"id": "upper", "bounds": {"x0": 512, "y0": 0, "x1": 640, "y1": 128, "floor_z": 0}},
                {"id": "isolated", "bounds": {"x0": 1024, "y0": 0, "x1": 1152, "y1": 128, "floor_z": 0}},
            ],
            "player_spawns": [{"id": "start_spawn", "room": "start", "pos": [64, 64, 8]}],
            "zombie_spawns": [{"id": "upper_spawn", "room": "upper", "pos": [576, 64, 8]}],
            "pads": [{"id": "jump_pad_1", "a": [64, 64, 0], "b": [576, 64, 0]}],
        }
        audit = adapter.audit_map_alignment(world)
        self.assertEqual(audit["room_reachability"]["transport_edges"][0]["from"], "start")
        self.assertEqual(audit["room_reachability"]["transport_edges"][0]["to"], "upper")
        self.assertEqual(audit["room_reachability"]["unreachable_room_ids"], ["isolated"])
        self.assertEqual(audit["playable_region_coverage"]["reachable_zombie_spawn_room_ids"], ["upper"])
        self.assertEqual(audit["room_reachability"]["status"], "offline_transport_graph_candidate")
        self.assertFalse(audit["runtime_verified"])

    def test_alignment_audit_accepts_explicit_bridge_room_references(self):
        audit = adapter.audit_map_alignment({
            "rooms": [{"id": "west"}, {"id": "east"}],
            "player_spawns": [{"room": "west", "pos": [0, 0, 0]}],
            "bridges": [{"id": "bridge_1", "from_room": "west", "to_room": "east"}],
        })
        self.assertEqual(audit["room_reachability"]["reachable_room_ids"], ["east", "west"])
        self.assertEqual(audit["room_reachability"]["transport_edges"][0]["kind"], "transport_link")
        self.assertEqual(audit["playable_region_coverage"]["status"], "offline_room_graph_estimate")

    def test_alignment_audit_maps_teleporter_entry_exit_coordinates(self):
        audit = adapter.audit_map_alignment({
            "rooms": [
                {"id": "atrium", "bounds": [0, 0, 0, 128, 128, 128]},
                {"id": "vault", "bounds": [512, 0, 0, 640, 128, 128]},
            ],
            "player_spawns": [{"room": "atrium", "pos": [64, 64, 8]}],
            "teleporters": [{"id": "portal", "entry": {"pos": [64, 64, 8]},
                             "exit": {"pos": [576, 64, 8]}}],
        })
        self.assertEqual(audit["room_reachability"]["transport_edges"][0]["from"], "atrium")
        self.assertEqual(audit["room_reachability"]["transport_edges"][0]["to"], "vault")
        self.assertEqual(audit["room_reachability"]["unreachable_room_ids"], [])

    def test_unresolved_pad_does_not_invent_room_connection(self):
        audit = adapter.audit_map_alignment({
            "rooms": [{"id": "west"}, {"id": "east"}],
            "pads": [{"id": "bad_pad", "a": [0, 0, 0], "b": [9000, 9000, 0]}],
        })
        self.assertEqual(audit["room_reachability"]["transport_edges"], [])
        self.assertEqual(audit["room_reachability"]["unresolved_transport_links"][0]["to_status"],
                         "endpoint_outside_known_room_bounds")
        self.assertEqual(audit["room_reachability"]["status"], "unknown_unresolved_transport_room_references")
        self.assertEqual(audit["playable_region_coverage"]["status"], "unknown_missing_room_connectivity")

    def test_explicit_one_way_transport_does_not_create_reverse_traversal(self):
        audit = adapter.audit_map_alignment({
            "rooms": [
                {"id": "lower", "bounds": {"x0": 0, "y0": 0, "x1": 128, "y1": 128, "floor_z": 0}},
                {"id": "upper", "bounds": {"x0": 512, "y0": 0, "x1": 640, "y1": 128, "floor_z": 0}},
            ],
            "player_spawns": [{"room": "upper", "pos": [576, 64, 8]}],
            "jump_pads": [{"id": "launch_up", "from_room": "lower", "to_room": "upper", "one_way": True}],
        })
        self.assertEqual(audit["room_reachability"]["unreachable_room_ids"], ["lower"])
        self.assertEqual(audit["room_reachability"]["transport_edges"][0]["directionality"],
                         "one_way_source_flag")

    def test_alignment_audit_uses_player_spawn_room_not_first_sorted_room(self):
        audit = adapter.audit_map_alignment({
            "rooms": [{"id": "a"}, {"id": "b"}, {"id": "c"}],
            "player_spawns": [{"id": "start", "room": "c", "pos": [0, 0, 0]}],
            "room_connections": [{"from_room": "a", "to_room": "b"}],
        })
        self.assertEqual(audit["room_reachability"]["unreachable_room_ids"], ["a", "b"])

    def test_connected_room_seam_checks_gap_and_opening_overlap(self):
        room_a = {"bounds": [-128,-128,0,128,128,128]}
        room_b = {"bounds": [128,-128,0,384,128,128]}
        ok = adapter.align_connected_rooms(room_a, room_b, {
            "axis": "X", "opening_ranges": {"Y": [-48,48], "Z": [0,96]}})
        self.assertTrue(ok["geometry_alignment_pass"])
        self.assertFalse(ok["runtime_navigation_pass"])
        room_b["bounds"][0] = 130
        self.assertFalse(adapter.align_connected_rooms(room_a, room_b, {"axis": "X"})["geometry_alignment_pass"])

    def test_flat_room_vs_slopes_stairs_and_multistory(self):
        flat = {"brushes": [_flat_brush()], "model_references": [], "triggers": []}
        self.assertTrue(adapter.analyze_room_compatibility(flat).compatible)

        slope = _flat_brush()
        slope["polyhedron"]["faces"].append(_face([[0,0,0],[32,0,32],[32,16,32]]))
        result = adapter.analyze_room_compatibility({"brushes": [slope]})
        self.assertFalse(result.compatible)
        self.assertGreater(result.facts["slope_face_count"], 0)

        stairs = {"brushes": [_flat_brush(0), _flat_brush(8), _flat_brush(16)]}
        self.assertTrue(adapter.analyze_room_compatibility(stairs).facts["stairs_or_steps"])

        stacked = {"brushes": [_flat_brush(0), _flat_brush(64)]}
        multi = adapter.analyze_room_compatibility(stacked)
        self.assertTrue(multi.facts["multilevel"])
        self.assertFalse(multi.compatible)

    def test_collision_and_negative_space_nav_are_experimental(self):
        world = {"brushes": [_flat_brush()], "model_references": [], "triggers": []}
        collision = adapter.stock_collision_approximation(world)
        nav = adapter.negative_space_nav_obstacles(world, [{"bounds": [0,0,0,8,64,96]}])
        self.assertGreater(collision["count"], 0)
        self.assertEqual(collision["placements"][0]["status"], "experimental_unverified_in_game")
        self.assertEqual(nav["obstacles"][-1]["active_when"], "door_closed")
        self.assertFalse(nav["runtime_verified"])
        self.assertFalse(nav["adds_walkable_space"])

    def test_collision_optimizer_merges_touching_slabs_and_preserves_source_coverage(self):
        world = {"brushes": [
            {"id": "catwalk_west", "classname": "worldspawn", "purpose": "catwalk",
             "bounds": [0, 0, 0, 8, 64, 128], "materials": ["metal"]},
            {"id": "catwalk_east", "classname": "worldspawn", "purpose": "catwalk",
             "bounds": [8, 0, 0, 16, 64, 128], "materials": ["metal"]},
        ]}
        plan = adapter.stock_collision_approximation(world, dynamic_entity_budget=1)
        self.assertEqual(plan["raw_candidate_count"], 2)
        self.assertEqual(plan["count"], 1)
        self.assertEqual(plan["merged_candidate_count"], 1)
        self.assertEqual(plan["placements"][0]["source_brush_ids"], ["catwalk_west", "catwalk_east"])
        self.assertEqual(plan["unrepresented_collision_count"], 0)
        self.assertTrue(plan["within_conservative_budget"])
        self.assertEqual(plan["budget_overage"], 0)
        audit = adapter.audit_map_alignment(world, collision_plan=plan)
        self.assertEqual(audit["visual_walls_without_collision_candidate"]["wall_ids_without_candidate"], [])
        self.assertFalse(audit["runtime_verified"])

    def test_collision_optimizer_does_not_bridge_real_gaps_or_mismatched_cross_sections(self):
        rows = [
            {"brush_id": "a", "origin": [4, 32, 64], "halfsize": [4, 32, 64], "angles": [0, 0, 0]},
            {"brush_id": "gap", "origin": [12.1, 32, 64], "halfsize": [4, 32, 64], "angles": [0, 0, 0]},
            {"brush_id": "different_height", "origin": [20, 32, 64], "halfsize": [4, 32, 32], "angles": [0, 0, 0]},
        ]
        merged = adapter.merge_adjacent_collision_candidates(rows)
        self.assertEqual(merged["input_count"], 3)
        self.assertEqual(merged["output_count"], 3)
        self.assertEqual(merged["merged_count"], 0)

    def test_collision_optimizer_rejects_invalid_tolerances(self):
        for tolerance in (-1, float("inf"), float("nan")):
            with self.subTest(tolerance=tolerance):
                with self.assertRaises(ValueError):
                    adapter.merge_adjacent_collision_candidates([], tolerance=tolerance)

    def test_original_model_placements_are_preserved_as_unloaded_source_records(self):
        world = {"bounds": {"min": [0, 0, 0], "max": [128, 96, 64]},
                 "brushes": [_flat_brush()],
                 "model_references": [{"entity": "e44", "model": "original_crate",
                                       "origin": [16, 24, 8], "angles": "0 90 0", "scale": "1.25"}]}
        plan = adapter.build_modular_room_plan(world, "mustafar")
        self.assertEqual(plan["original_model_placement_count"], 1)
        row = plan["original_model_placements"][0]
        self.assertEqual(row["source_origin"], [16, 24, 8])
        self.assertEqual(row["origin"], [-48.0, -24.0, -24.0])
        self.assertEqual(row["angles"], "0 90 0")
        self.assertEqual(row["scale"], "1.25")
        self.assertTrue(row["placement_preserved_offline"])
        self.assertFalse(row["model_loaded"])
        self.assertFalse(plan["original_models_rendered"])

    def test_modular_plan_reports_transformed_model_scale_and_source_scale(self):
        world = {"bounds": {"min": [0, 0, 0], "max": [64, 64, 64]},
                 "brushes": [_flat_brush()],
                 "lights": [{"id": "light1", "origin": [4, 8, 16], "radius": 32,
                             "intensity": 2, "color": [1, 0.4, 0.1]}],
                 "model_references": [{"entity": "e1", "model": "mustafar_prop",
                                       "origin": [16, 0, 8], "angles": "0 45 0", "scale": "1.25"}]}
        transform = {
            "schema": adapter.COORDINATE_TRANSFORM_SCHEMA,
            "source_origin": [0, 0, 0], "host_anchor": [100, 200, 300],
            "position_offset": [5, 0, 0], "yaw_degrees": 90, "unit_scale": 2,
            "source_unit": "in", "target_unit": "game_unit",
        }
        plan = adapter.build_modular_room_plan(world, "mustafar", coordinate_transform=transform)
        placement = plan["original_model_placements"][0]
        self.assertEqual(placement["source_origin"], [16, 0, 8])
        self.assertEqual(placement["origin"], [105.0, 232.0, 316.0])
        self.assertEqual(placement["source_angles"], "0 45 0")
        self.assertEqual(placement["angles"], "0 135 0")
        self.assertEqual(placement["source_scale"], "1.25")
        self.assertEqual(placement["scale"], "1.25")
        self.assertFalse(placement["model_loaded"])
        self.assertEqual(plan["transformed_gameplay_components"]["lights"][0]["origin"], [89.0, 208.0, 332.0])
        self.assertEqual(plan["transformed_gameplay_components"]["lights"][0]["radius"], 64.0)
        self.assertTrue(plan["coordinate_component_manifest"]["geometry_and_collision_audited_in_same_target_frame"])
        self.assertFalse(plan["coordinate_component_manifest"]["runtime_verified"])

    def test_world_compiler_output_is_consumed_without_claiming_playability(self):
        map_path = PROJECT / "data" / "spawn_bay_radiant.map"
        if not map_path.is_file():
            self.skipTest("repository Radiant sample map is unavailable")
        compiled = world_compiler.parse_radiant_map(map_path, source_roots=[])
        plan = adapter.build_modular_room_plan(compiled, "blackwing_station")
        self.assertEqual(plan["schema"], "blackwing_modular_host_room_plan/1")
        self.assertEqual(plan["host"]["map"], "zm_sat_ruby")
        self.assertEqual(plan["source_bounds"], compiled["bounds"]["min"] + compiled["bounds"]["max"])
        self.assertFalse(plan["playable"])
        self.assertFalse(plan["native_bo7_loading_verified"])
        self.assertFalse(plan["stock_substitution"])
        self.assertIn("collision", plan["coordinate_transform_applied_to"])
        self.assertFalse(plan["coordinate_frame_configuration"]["host_anchor_configured"])
        self.assertEqual(plan["coordinate_frame_configuration"]["host_anchor_source"], "unconfigured_virtual_origin")
        self.assertFalse(plan["alignment_checks"]["source_data_complete_for_all_alignment_checks"])
        self.assertEqual(plan["alignment_audit"]["status"], "offline_estimates_only")
        self.assertFalse(plan["alignment_audit"]["runtime_verified"])

    def test_acceptance_suite_v2_hashes_and_seam(self):
        suite = (TOOLS / "bo7_native" / "acceptance_suite_v2" /
                 "native_loader_acceptance_suite")
        if not suite.is_dir():
            self.skipTest("acceptance suite v2 assets unavailable")
        result = adapter.verify_acceptance_suite_v2(suite)
        self.assertEqual(result["mesh_count"], 5)
        self.assertEqual(result["texture_count"], 3)
        self.assertTrue(result["seam_pass"])
        self.assertTrue(result["offline_integrity_pass"])
        self.assertFalse(result["runtime_verified"])
        self.assertFalse(result["bo7_success"])


if __name__ == "__main__":
    unittest.main()
