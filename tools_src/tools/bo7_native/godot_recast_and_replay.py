"""Godot 4.3 Recast NavigationMesh tuner and deterministic gameplay recorder/replayer.

Provides:
- RECAST_NAV_TUNER_GD: Configures Godot 4.3's built-in Recast NavigationMesh for
  CoD Zombies geometry, dynamic NavigationObstacle3D door block/unblock, and
  NavigationAgent3D RVO avoidance for zombie crowds.
- GAMEPLAY_RECORDER_GD: Records per-frame gameplay events (frame, action, pos,
  yaw, pitch) to JSON with SHA-256 integrity (`recording_sha256`) and replays
  them deterministically (`replay_recording(path)`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

RECAST_CONFIG: Dict[str, float] = {
    "cell_size": 0.2,
    "cell_height": 0.15,
    "agent_height": 1.8,
    "agent_radius": 0.4,
    "agent_max_climb": 0.55,
    "agent_max_slope": 48.0,
}

RECAST_NAV_TUNER_GD: str = """class_name RecastNavTuner
extends RefCounted

const CELL_SIZE: float = 0.2
const CELL_HEIGHT: float = 0.15
const AGENT_HEIGHT: float = 1.8
const AGENT_RADIUS: float = 0.4
const AGENT_MAX_CLIMB: float = 0.55
const AGENT_MAX_SLOPE: float = 48.0


static func configure_nav_mesh(nav_mesh: NavigationMesh = null) -> NavigationMesh:
	var mesh: NavigationMesh = nav_mesh if nav_mesh != null else NavigationMesh.new()
	mesh.cell_size = CELL_SIZE
	mesh.cell_height = CELL_HEIGHT
	mesh.agent_height = AGENT_HEIGHT
	mesh.agent_radius = AGENT_RADIUS
	mesh.agent_max_climb = AGENT_MAX_CLIMB
	mesh.agent_max_slope = AGENT_MAX_SLOPE
	mesh.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_MESH_INSTANCES
	mesh.geometry_source_geometry_mode = NavigationMesh.SOURCE_GEOMETRY_GROUPS_WITH_CHILDREN
	return mesh


static func _collect_meshes(node: Node, source_data: NavigationMeshSourceGeometryData3D, parent_xform: Transform3D) -> void:
	for child in node.get_children():
		var child_xform: Transform3D = parent_xform
		if child is Node3D:
			child_xform = parent_xform * child.transform
		if child is MeshInstance3D and child.mesh != null:
			source_data.add_mesh(child.mesh, child_xform)
		_collect_meshes(child, source_data, child_xform)


static func bake_region_sync(region: NavigationRegion3D, root_node: Node) -> Dictionary:
	var nav_mesh: NavigationMesh = configure_nav_mesh(region.navigation_mesh)
	nav_mesh.geometry_source_geometry_mode = NavigationMesh.SOURCE_GEOMETRY_ROOT_NODE_CHILDREN
	region.navigation_mesh = nav_mesh
	var source_data := NavigationMeshSourceGeometryData3D.new()
	if root_node.is_inside_tree():
		NavigationServer3D.parse_source_geometry_data(nav_mesh, source_data, root_node)
	if not source_data.has_data():
		_collect_meshes(root_node, source_data, Transform3D.IDENTITY)
	NavigationServer3D.bake_from_source_geometry_data(nav_mesh, source_data)
	var vertices: PackedVector3Array = nav_mesh.get_vertices()
	var poly_count: int = nav_mesh.get_polygon_count()
	return {
		"baked": poly_count > 0 and vertices.size() > 0,
		"vertex_count": vertices.size(),
		"polygon_count": poly_count,
		"cell_size": nav_mesh.cell_size,
		"cell_height": nav_mesh.cell_height,
		"agent_height": nav_mesh.agent_height,
		"agent_radius": nav_mesh.agent_radius,
		"agent_max_climb": nav_mesh.agent_max_climb,
		"agent_max_slope": nav_mesh.agent_max_slope,
	}


static func set_door_open(obstacle: NavigationObstacle3D, is_open: bool) -> Dictionary:
	var blocked: bool = not is_open
	obstacle.avoidance_enabled = blocked
	obstacle.affect_navigation_mesh = blocked
	obstacle.carve_navigation_mesh = blocked
	return {
		"is_open": is_open,
		"avoidance_enabled": obstacle.avoidance_enabled,
		"affect_navigation_mesh": obstacle.affect_navigation_mesh,
		"carve_navigation_mesh": obstacle.carve_navigation_mesh,
	}


static func configure_zombie_agent(
	agent: NavigationAgent3D,
	radius: float = AGENT_RADIUS,
	max_speed: float = 5.5
) -> NavigationAgent3D:
	agent.avoidance_enabled = true
	agent.radius = radius
	agent.height = AGENT_HEIGHT
	agent.max_speed = max_speed
	agent.neighbor_distance = 4.0
	agent.max_neighbors = 12
	agent.time_horizon_agents = 0.8
	return agent
"""

GAMEPLAY_RECORDER_GD: str = """class_name GameplayRecorder
extends RefCounted

var events: Array = []


func clear() -> void:
	events.clear()


static func _round4(v: float) -> float:
	return snappedf(v, 0.0001)


static func _sha256_text(text: String) -> String:
	var ctx := HashingContext.new()
	ctx.start(HashingContext.HASH_SHA256)
	ctx.update(text.to_utf8_buffer())
	return ctx.finish().hex_encode()


func record_frame(frame: int, action: String, pos: Vector3, yaw: float, pitch: float) -> void:
	events.append({
		"frame": frame,
		"action": action,
		"pos": [_round4(pos.x), _round4(pos.y), _round4(pos.z)],
		"yaw": _round4(yaw),
		"pitch": _round4(pitch),
	})


func save_recording(path: String) -> Dictionary:
	var canonical_events: String = JSON.stringify(events)
	var digest: String = _sha256_text(canonical_events)
	var final_pos: Array = [0.0, 0.0, 0.0]
	if events.size() > 0:
		final_pos = events[events.size() - 1]["pos"]
	var payload: Dictionary = {
		"version": 1,
		"event_count": events.size(),
		"recording_sha256": digest,
		"final_pos": final_pos,
		"events": events,
	}
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return {"ok": false, "error": "Failed to open recording path for write: " + path}
	file.store_string(JSON.stringify(payload, "  "))
	file.close()
	return {
		"ok": true,
		"path": path,
		"event_count": events.size(),
		"recording_sha256": digest,
		"final_pos": final_pos,
	}


static func replay_recording(path: String) -> Dictionary:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return {"replay_match": false, "error": "Failed to open recording path: " + path}
	var raw_text: String = file.get_as_text()
	file.close()

	var parsed = JSON.parse_string(raw_text)
	if typeof(parsed) != TYPE_DICTIONARY:
		return {"replay_match": false, "error": "Invalid JSON recording payload"}

	var rec_events: Array = parsed.get("events", [])
	var expected_sha: String = String(parsed.get("recording_sha256", ""))
	var expected_count: int = int(parsed.get("event_count", -1))
	var expected_final_pos: Array = parsed.get("final_pos", [0.0, 0.0, 0.0])

	var actual_sha: String = _sha256_text(JSON.stringify(rec_events))
	var sha_match: bool = (actual_sha == expected_sha) and (expected_sha.length() == 64)

	# Fresh deterministic replay state
	var sim_pos := Vector3.ZERO
	var sim_yaw: float = 0.0
	var sim_pitch: float = 0.0
	var replayed_count: int = 0
	var action_counts: Dictionary = {}

	for ev in rec_events:
		var p: Array = ev["pos"]
		sim_pos = Vector3(float(p[0]), float(p[1]), float(p[2]))
		sim_yaw = float(ev["yaw"])
		sim_pitch = float(ev["pitch"])
		var act: String = String(ev["action"])
		action_counts[act] = int(action_counts.get(act, 0)) + 1
		replayed_count += 1

	var exp_vec := Vector3(
		float(expected_final_pos[0]),
		float(expected_final_pos[1]),
		float(expected_final_pos[2])
	)
	var pos_match: bool = sim_pos.distance_to(exp_vec) < 0.0001
	var count_match: bool = (replayed_count == expected_count) and (replayed_count == rec_events.size())
	var replay_match: bool = sha_match and pos_match and count_match

	return {
		"replay_match": replay_match,
		"sha256_match": sha_match,
		"pos_match": pos_match,
		"count_match": count_match,
		"event_count": replayed_count,
		"recording_sha256": actual_sha,
		"final_pos": [_round4(sim_pos.x), _round4(sim_pos.y), _round4(sim_pos.z)],
		"final_yaw": sim_yaw,
		"final_pitch": sim_pitch,
		"action_counts": action_counts,
	}
"""


def write_godot_scripts(project_dir: Path) -> Dict[str, Path]:
    """Write RecastNavTuner and GameplayRecorder GDScript files into project_dir."""
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    recast_path = project_dir / "recast_nav_tuner.gd"
    recorder_path = project_dir / "gameplay_recorder.gd"
    recast_path.write_text(RECAST_NAV_TUNER_GD, encoding="utf-8")
    recorder_path.write_text(GAMEPLAY_RECORDER_GD, encoding="utf-8")
    return {
        "recast_nav_tuner": recast_path,
        "gameplay_recorder": recorder_path,
    }
