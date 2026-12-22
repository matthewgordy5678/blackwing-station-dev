"""Reusable Godot 4.3 performance profiler, optimizer GDScript, and benchmark runner (WP4)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_GODOT_EXE = r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe"

PERF_OPTIMIZER_GD = '''extends Node
class_name BlackwingPerfOptimizer

## Real-time telemetry collector and scene optimizer for Blackwing Standalone (Godot 4.3).

@export var warmup_frames: int = 15
@export var cull_distance_m: float = 35.0

var _frame_count: int = 0
var _fps_samples: Array[float] = []
var _frame_time_ms_samples: Array[float] = []
var _draw_call_samples: Array[float] = []
var _memory_static_samples: Array[float] = []
var _video_mem_samples: Array[float] = []
var _node_count_samples: Array[float] = []
var _summary_emitted: bool = false

var ai_ticks_executed: int = 0
var ai_ticks_possible: int = 0
var zombie_count: int = 0
var prop_count: int = 0
var collision_bodies_active: int = 0
var collision_integrity_ok: bool = true
var mode_label: String = "baseline"


func _process(_delta: float) -> void:
	_frame_count += 1
	if _frame_count <= warmup_frames:
		return

	var fps: float = Performance.get_monitor(Performance.TIME_FPS)
	var process_sec: float = Performance.get_monitor(Performance.TIME_PROCESS)
	var draw_calls: float = Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME)
	var mem_static: float = Performance.get_monitor(Performance.MEMORY_STATIC)
	var video_mem: float = Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED)
	var node_count: float = Performance.get_monitor(Performance.OBJECT_NODE_COUNT)

	if fps > 0.0:
		_fps_samples.append(fps)
	_frame_time_ms_samples.append(process_sec * 1000.0)
	_draw_call_samples.append(draw_calls)
	_memory_static_samples.append(mem_static)
	_video_mem_samples.append(video_mem)
	_node_count_samples.append(node_count)


static func apply_distance_culling(root: Node, range_end: float = 35.0) -> int:
	var updated: int = 0
	if root is GeometryInstance3D:
		var geo := root as GeometryInstance3D
		geo.visibility_range_end = range_end
		geo.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
		updated += 1
	for child in root.get_children():
		updated += apply_distance_culling(child, range_end)
	return updated


static func batch_props_to_multimesh(
	parent: Node,
	mesh: Mesh,
	transforms: Array[Transform3D],
	material: Material = null,
	range_end: float = 35.0
) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = mesh
	mm.instance_count = transforms.size()
	for i in range(transforms.size()):
		mm.set_instance_transform(i, transforms[i])

	var mmi := MultiMeshInstance3D.new()
	mmi.name = "BatchedPropsMultiMesh"
	mmi.multimesh = mm
	if material != null:
		mmi.material_override = material
	mmi.visibility_range_end = range_end
	mmi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	parent.add_child(mmi)
	return mmi


static func should_tick_ai(distance_m: float, frame_index: int) -> bool:
	if distance_m <= 12.0:
		return true
	elif distance_m <= 28.0:
		return (frame_index % 3) == 0
	else:
		return (frame_index % 8) == 0


func compute_summary() -> Dictionary:
	var avg_fps: float = _mean(_fps_samples)
	var one_percent_low_fps: float = _percentile_low(_fps_samples, 0.01)
	var avg_frame_time_ms: float = _mean(_frame_time_ms_samples)
	var avg_draw_calls: float = _mean(_draw_call_samples)
	var avg_mem_bytes: float = _mean(_memory_static_samples)
	var avg_video_mem_bytes: float = _mean(_video_mem_samples)
	var avg_node_count: float = _mean(_node_count_samples)

	return {
		"mode": mode_label,
		"zombie_count": zombie_count,
		"prop_count": prop_count,
		"frames_sampled": _frame_time_ms_samples.size(),
		"avg_fps": snappedf(avg_fps, 0.01),
		"one_percent_low_fps": snappedf(one_percent_low_fps, 0.01),
		"avg_frame_time_ms": snappedf(avg_frame_time_ms, 0.001),
		"avg_draw_calls": snappedf(avg_draw_calls, 0.01),
		"node_count": int(round(avg_node_count)),
		"static_memory_bytes": int(round(avg_mem_bytes)),
		"static_memory_mb": snappedf(avg_mem_bytes / (1024.0 * 1024.0), 0.01),
		"video_memory_bytes": int(round(avg_video_mem_bytes)),
		"video_memory_mb": snappedf(avg_video_mem_bytes / (1024.0 * 1024.0), 0.01),
		"ai_ticks_executed": ai_ticks_executed,
		"ai_ticks_possible": ai_ticks_possible,
		"collision_bodies_active": collision_bodies_active,
		"collision_integrity_ok": collision_integrity_ok,
	}


func emit_summary() -> void:
	if _summary_emitted:
		return
	_summary_emitted = true
	var summary: Dictionary = compute_summary()
	print("WP4_TELEMETRY_JSON:" + JSON.stringify(summary))


func _exit_tree() -> void:
	emit_summary()


static func _mean(values: Array[float]) -> float:
	if values.is_empty():
		return 0.0
	var total: float = 0.0
	for v in values:
		total += v
	return total / float(values.size())


static func _percentile_low(values: Array[float], fraction: float) -> float:
	if values.is_empty():
		return 0.0
	var sorted_vals: Array[float] = values.duplicate()
	sorted_vals.sort()
	var count: int = max(1, int(ceil(float(sorted_vals.size()) * fraction)))
	var total: float = 0.0
	for i in range(count):
		total += sorted_vals[i]
	return total / float(count)
'''


BENCHMARK_SCENE_GD_TEMPLATE = '''extends Node3D

const PerfOptimizer = preload("res://perf_optimizer.gd")
const OPTIMIZED: bool = {optimized_bool}
const ZOMBIE_COUNT: int = {zombie_count}
const PROP_COUNT: int = {prop_count}

var _perf: Node
var _camera: Camera3D
var _zombies: Array[CharacterBody3D] = []
var _zombie_colliders: Array[CollisionShape3D] = []
var _frame_idx: int = 0
var _ai_accum: float = 0.0


func _ready() -> void:
	_perf = PerfOptimizer.new()
	_perf.name = "PerfOptimizer"
	_perf.mode_label = "optimized" if OPTIMIZED else "baseline"
	_perf.zombie_count = ZOMBIE_COUNT
	_perf.prop_count = PROP_COUNT
	add_child(_perf)

	var env := WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color(0.08, 0.09, 0.12)
	add_child(env)

	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-45.0, 30.0, 0.0)
	add_child(light)

	_camera = Camera3D.new()
	_camera.position = Vector3(0.0, 3.0, 0.0)
	add_child(_camera)
	_camera.look_at(Vector3(0.0, 1.0, -25.0), Vector3.UP)
	_camera.current = true

	var prop_mesh := BoxMesh.new()
	prop_mesh.size = Vector3(1.2, 1.6, 1.2)
	var prop_mat := StandardMaterial3D.new()
	prop_mat.albedo_color = Color(0.45, 0.48, 0.52)

	var prop_transforms: Array[Transform3D] = []
	for i in range(PROP_COUNT):
		var col: int = i % 10
		var row: int = i / 10
		var x: float = (float(col) - 4.5) * 3.5
		var z: float = -6.0 - float(row) * 7.5
		var xform := Transform3D(Basis(), Vector3(x, 0.8, z))
		prop_transforms.append(xform)

	var props_root := Node3D.new()
	props_root.name = "PropsRoot"
	add_child(props_root)

	if OPTIMIZED:
		PerfOptimizer.batch_props_to_multimesh(
			props_root, prop_mesh, prop_transforms, prop_mat, 35.0
		)
	else:
		for i in range(PROP_COUNT):
			var mi := MeshInstance3D.new()
			mi.name = "Prop_%d" % i
			mi.mesh = prop_mesh
			var mat := prop_mat.duplicate() as StandardMaterial3D
			mat.albedo_color = Color(0.42 + float(i % 5) * 0.02, 0.46, 0.50)
			mi.material_override = mat
			mi.transform = prop_transforms[i]
			props_root.add_child(mi)

	var zombie_mesh := CapsuleMesh.new()
	zombie_mesh.radius = 0.35
	zombie_mesh.height = 1.8
	var zombie_mat := StandardMaterial3D.new()
	zombie_mat.albedo_color = Color(0.32, 0.55, 0.28)

	var zombies_root := Node3D.new()
	zombies_root.name = "ZombiesRoot"
	add_child(zombies_root)

	var zombie_shape := CapsuleShape3D.new()
	zombie_shape.radius = 0.35
	zombie_shape.height = 1.8

	for i in range(ZOMBIE_COUNT):
		var z_node := CharacterBody3D.new()
		z_node.name = "Zombie_%d" % i
		var col: int = i % 8
		var row: int = i / 8
		var x: float = (float(col) - 3.5) * 3.0
		var z: float = -7.0 - float(row) * 8.5
		z_node.position = Vector3(x, 0.9, z)

		var z_col := CollisionShape3D.new()
		z_col.name = "Collider"
		z_col.shape = zombie_shape
		z_node.add_child(z_col)

		var z_mi := MeshInstance3D.new()
		z_mi.name = "Body"
		z_mi.mesh = zombie_mesh
		z_mi.material_override = zombie_mat
		z_node.add_child(z_mi)

		zombies_root.add_child(z_node)
		_zombies.append(z_node)
		_zombie_colliders.append(z_col)

	if OPTIMIZED:
		PerfOptimizer.apply_distance_culling(zombies_root, 35.0)

	_verify_collision_integrity()


func _verify_collision_integrity() -> void:
	var active_colliders: int = 0
	for i in range(_zombies.size()):
		var z_node: CharacterBody3D = _zombies[i]
		var z_col: CollisionShape3D = _zombie_colliders[i]
		if z_node.is_inside_tree() and z_col.is_inside_tree() and not z_col.disabled and z_col.shape != null:
			active_colliders += 1
	_perf.collision_bodies_active = active_colliders
	_perf.collision_integrity_ok = (active_colliders == ZOMBIE_COUNT)


func _process(delta: float) -> void:
	_frame_idx += 1
	var cam_pos: Vector3 = _camera.global_position
	for z_node in _zombies:
		_perf.ai_ticks_possible += 1
		var dist: float = z_node.global_position.distance_to(cam_pos)
		if OPTIMIZED and not PerfOptimizer.should_tick_ai(dist, _frame_idx):
			continue
		_perf.ai_ticks_executed += 1
		# Simulated AI steering / pathing update
		var to_player: Vector3 = (cam_pos - z_node.global_position).normalized()
		var sway: float = sin(float(_frame_idx) * 0.05 + z_node.position.x) * 0.01
		z_node.position.x += sway
		_ai_accum += to_player.length() * delta
	if (_frame_idx % 15) == 0:
		_verify_collision_integrity()
'''


BENCHMARK_TSCN = '''[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://benchmark_scene.gd" id="1"]

[node name="BenchmarkRoot" type="Node3D"]
script = ExtResource("1")
'''


PROJECT_GODOT = '''config_version=5

[application]
config/name="Blackwing WP4 Perf Benchmark"
run/main_scene="res://benchmark_scene.tscn"
config/features=PackedStringArray("4.3")
'''


def build_benchmark_project(
    project_dir: Path,
    optimized: bool,
    zombie_count: int = 40,
    prop_count: int = 60,
) -> Path:
    """Create a self-contained Godot 4.3 benchmark project (baseline or optimized)."""
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "project.godot").write_text(PROJECT_GODOT, encoding="utf-8")
    (project_dir / "perf_optimizer.gd").write_text(PERF_OPTIMIZER_GD, encoding="utf-8")
    scene_gd = BENCHMARK_SCENE_GD_TEMPLATE.format(
        optimized_bool="true" if optimized else "false",
        zombie_count=int(zombie_count),
        prop_count=int(prop_count),
    )
    (project_dir / "benchmark_scene.gd").write_text(scene_gd, encoding="utf-8")
    (project_dir / "benchmark_scene.tscn").write_text(BENCHMARK_TSCN, encoding="utf-8")
    return project_dir


def parse_telemetry_from_output(output: str) -> dict[str, Any]:
    """Extract the WP4_TELEMETRY_JSON payload from Godot console output."""
    prefix = "WP4_TELEMETRY_JSON:"
    for line in output.splitlines():
        idx = line.find(prefix)
        if idx != -1:
            payload = line[idx + len(prefix) :].strip()
            return json.loads(payload)
    raise ValueError("No WP4_TELEMETRY_JSON line found in Godot output.")


def run_godot_benchmark(
    project_dir: Path,
    godot_exe: str = DEFAULT_GODOT_EXE,
    quit_after: int = 120,
    timeout_sec: int = 90,
) -> dict[str, Any]:
    """Run Godot 4.3 in non-headless graphical mode with --quit-after and return telemetry."""
    cmd = [
        str(godot_exe),
        "--path",
        str(project_dir),
        "--quit-after",
        str(quit_after),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
    )
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    error_lines = [
        line.strip()
        for line in combined.splitlines()
        if "SCRIPT ERROR:" in line or "PARSE ERROR:" in line or "ERROR:" in line
    ]
    telemetry = parse_telemetry_from_output(combined)
    telemetry["returncode"] = proc.returncode
    telemetry["error_count"] = len(error_lines)
    telemetry["errors"] = error_lines
    return telemetry


def run_before_after_benchmark(
    base_dir: Path,
    godot_exe: str = DEFAULT_GODOT_EXE,
    quit_after: int = 120,
    zombie_count: int = 40,
    prop_count: int = 60,
) -> dict[str, dict[str, Any]]:
    """Build and execute both baseline and optimized Godot 4.3 benchmarks."""
    base_dir = Path(base_dir)
    baseline_dir = build_benchmark_project(
        base_dir / "baseline",
        optimized=False,
        zombie_count=zombie_count,
        prop_count=prop_count,
    )
    optimized_dir = build_benchmark_project(
        base_dir / "optimized",
        optimized=True,
        zombie_count=zombie_count,
        prop_count=prop_count,
    )
    baseline = run_godot_benchmark(baseline_dir, godot_exe=godot_exe, quit_after=quit_after)
    optimized = run_godot_benchmark(optimized_dir, godot_exe=godot_exe, quit_after=quit_after)
    return {"baseline": baseline, "optimized": optimized}


def run_scaling_benchmark(
    base_dir: Path,
    zombie_counts: tuple[int, ...] = (24, 48, 96),
    prop_count: int = 60,
    godot_exe: str = DEFAULT_GODOT_EXE,
    quit_after: int = 90,
) -> dict[int, dict[str, dict[str, Any]]]:
    """Run baseline vs optimized Godot 4.3 benchmarks across zombie scaling tiers."""
    base_dir = Path(base_dir)
    results: dict[int, dict[str, dict[str, Any]]] = {}
    for count in zombie_counts:
        tier_dir = base_dir / f"zombies_{count}"
        results[count] = run_before_after_benchmark(
            tier_dir,
            godot_exe=godot_exe,
            quit_after=quit_after,
            zombie_count=count,
            prop_count=prop_count,
        )
    return results
