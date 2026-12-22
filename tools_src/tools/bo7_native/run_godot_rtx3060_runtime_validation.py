"""Operation Blackwing — Actual Godot 4.3 RTX 3060 Runtime Validation & Benchmark.

Runs REAL GPU-rendered Godot 4.3 (Vulkan on RTX 3060, NOT headless dummy) at
1080p (1920x1080) and 1440p (2560x1440) for standalone Kino and Nacht with
Claude 3's `original_lights.tscn` instanced, captures actual rendered PNG
screenshots, measures sustained FPS / 1% lows / frame times / VRAM / GPU temp,
and runs Claude 3's `tools/mood_compare.py` (original lighting + ACES mood ON
vs baseline OFF).

Honest provenance:
- Original BO3 lights & reflection probes (`original_lights.tscn`): ORIGINAL-RECOVERED
- Standalone theater/bunker test shell & ACES WorldEnvironment: RECONSTRUCTED
- Is BO7 native: False
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import statistics
import subprocess
import sys
import time
from typing import Any, Dict, List

GODOT_EXE = pathlib.Path(r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe")
LIGHTING_ROOT = pathlib.Path(r"E:\Blackwing_Temp\lighting")
WORK_DIR = pathlib.Path(r"E:\Blackwing_Temp\godot_rtx3060_validation")
SHOT_DIR = WORK_DIR / "screenshots"
REPO_ROOT = pathlib.Path(r"C:\BO7 Kronos\blackwing_bo7_prototype")

BENCH_GD = r"""extends Node3D

var _frames: int = 0
var _warmup: int = 30
var _target_frames: int = 120
var _deltas_ms: PackedFloat64Array = PackedFloat64Array()
var _shot_path: String = ""
var _metrics_path: String = ""
var _shot_taken: bool = false
var _map_name: String = "kino"
var _mood_on: bool = true

func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--map="):
			_map_name = arg.substr(6)
		elif arg.begins_with("--mood="):
			_mood_on = (arg.substr(7) == "on")
		elif arg.begins_with("--shot="):
			_shot_path = arg.substr(7)
		elif arg.begins_with("--metrics="):
			_metrics_path = arg.substr(10)

	_build_scene()

func _build_scene() -> void:
	# Reconstructed architectural shell so lights, shadows, and reflection probes have real surfaces
	var floor_mesh := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = Vector3(40.0, 0.5, 40.0)
	floor_mesh.mesh = box
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.28, 0.25, 0.24) if _map_name == "kino" else Color(0.20, 0.22, 0.25)
	mat.roughness = 0.65
	mat.metallic = 0.1
	floor_mesh.material_override = mat
	floor_mesh.position = Vector3(0.0, -0.25, 0.0)
	add_child(floor_mesh)

	# Columns / walls for shadow & probe verification
	for i in range(-2, 3):
		var col := MeshInstance3D.new()
		var cbox := BoxMesh.new()
		cbox.size = Vector3(1.2, 6.0, 1.2)
		col.mesh = cbox
		col.material_override = mat
		col.position = Vector3(i * 5.0, 3.0, -6.0)
		add_child(col)

	# WorldEnvironment (Reconstructed BO3 Chronicles ACES + Volumetric Fog)
	var env_node := WorldEnvironment.new()
	var env := Environment.new()
	if _mood_on:
		env.tonemap_mode = Environment.TONE_MAPPER_ACES
		env.glow_enabled = true
		env.glow_intensity = 0.45
		env.volumetric_fog_enabled = true
		if _map_name == "kino":
			env.ambient_light_color = Color("#2A2430")
			env.ambient_light_energy = 0.35
			env.volumetric_fog_density = 0.028
			env.volumetric_fog_albedo = Color("#FFB870")
		else:
			env.ambient_light_color = Color("#1B222C")
			env.ambient_light_energy = 0.28
			env.volumetric_fog_density = 0.042
			env.volumetric_fog_albedo = Color("#9BB8D3")
	else:
		env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
		env.ambient_light_color = Color(0.55, 0.55, 0.55)
		env.ambient_light_energy = 0.9
		env.volumetric_fog_enabled = false
		env.glow_enabled = false
	env_node.environment = env
	add_child(env_node)

	# Instance ORIGINAL-RECOVERED BO3 lights when mood_on
	if _mood_on:
		var lpath := "res://lights/%s_original_lights.tscn" % _map_name
		if ResourceLoader.exists(lpath):
			var packed := load(lpath) as PackedScene
			if packed != null:
				var inst := packed.instantiate()
				add_child(inst)
	else:
		var flat_sun := DirectionalLight3D.new()
		flat_sun.light_energy = 1.1
		flat_sun.rotation_degrees = Vector3(-45, 30, 0)
		add_child(flat_sun)

	var cam := Camera3D.new()
	cam.position = Vector3(0.0, 2.2, 10.0)
	cam.look_at(Vector3(0.0, 2.0, -6.0), Vector3.UP)
	cam.current = true
	add_child(cam)

func _process(delta: float) -> void:
	_frames += 1
	if _frames > _warmup:
		_deltas_ms.append(delta * 1000.0)
	if not _shot_taken and _frames == _warmup + 15 and _shot_path != "":
		var img := get_viewport().get_texture().get_image()
		if img != null:
			img.save_png(_shot_path)
		_shot_taken = true
	if _deltas_ms.size() >= _target_frames:
		var arr: Array = []
		for d in _deltas_ms:
			arr.append(d)
		var out := {
			"map": _map_name,
			"mood_on": _mood_on,
			"frames_measured": arr.size(),
			"deltas_ms": arr,
			"static_mem_mb": float(OS.get_static_memory_usage()) / (1024.0 * 1024.0),
			"shot_saved": _shot_taken,
		}
		if _metrics_path != "":
			var f := FileAccess.open(_metrics_path, FileAccess.WRITE)
			if f != null:
				f.store_string(JSON.stringify(out))
				f.close()
		get_tree().quit(0)
"""


def query_gpu() -> Dict[str, Any]:
    res = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu,utilization.gpu", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return {"error": "nvidia-smi unavailable"}
    parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
    return {
        "gpu_name": parts[0],
        "vram_used_mib": float(parts[1]),
        "vram_total_mib": float(parts[2]),
        "gpu_temp_c": float(parts[3]),
        "gpu_util_pct": float(parts[4]),
    }


def prepare_project() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    (WORK_DIR / "lights").mkdir(parents=True, exist_ok=True)

    (WORK_DIR / "project.godot").write_text(
        '[application]\nconfig/name="Blackwing RTX3060 Runtime Validation"\n'
        'run/main_scene="res://bench.tscn"\n'
        'config/features=PackedStringArray("4.3", "Forward Plus")\n'
        '[display]\nwindow/vsync/vsync_mode=0\n',
        encoding="utf-8",
    )
    (WORK_DIR / "bench.gd").write_text(BENCH_GD, encoding="utf-8")
    (WORK_DIR / "bench.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n'
        '[ext_resource type="Script" path="res://bench.gd" id="1"]\n'
        '[node name="BenchRoot" type="Node3D"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )
    for m in ("kino", "nacht"):
        src = LIGHTING_ROOT / m / "original_lights.tscn"
        if src.is_file():
            shutil.copy2(src, WORK_DIR / "lights" / f"{m}_original_lights.tscn")


def run_case(map_name: str, res_label: str, width: int, height: int, mood_on: bool) -> Dict[str, Any]:
    tag = f"{map_name}_{res_label}_{'on' if mood_on else 'off'}"
    shot_path = SHOT_DIR / f"{tag}.png"
    metrics_path = WORK_DIR / f"{tag}_metrics.json"
    if metrics_path.exists():
        metrics_path.unlink()

    cmd = [
        str(GODOT_EXE),
        "--path",
        str(WORK_DIR),
        "--rendering-driver",
        "vulkan",
        "--resolution",
        f"{width}x{height}",
        "--",
        f"--map={map_name}",
        f"--mood={'on' if mood_on else 'off'}",
        f"--shot={shot_path}",
        f"--metrics={metrics_path}",
    ]
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    gpu_samples: List[Dict[str, Any]] = []
    while proc.poll() is None:
        gpu_samples.append(query_gpu())
        time.sleep(0.35)
        if time.perf_counter() - t0 > 90:
            proc.kill()
            break
    out, err = proc.communicate(timeout=10)
    elapsed_s = round(time.perf_counter() - t0, 2)

    if not metrics_path.is_file():
        return {"tag": tag, "ok": False, "rc": proc.returncode, "elapsed_s": elapsed_s, "stderr": err[-600:]}

    m = json.loads(metrics_path.read_text(encoding="utf-8"))
    deltas = sorted(float(x) for x in m.get("deltas_ms", []) if float(x) > 0)
    avg_ms = statistics.mean(deltas) if deltas else 0.0
    p99_ms = deltas[int(len(deltas) * 0.99) - 1] if deltas else 0.0
    fps_avg = round(1000.0 / avg_ms, 1) if avg_ms > 0 else 0.0
    fps_1pct_low = round(1000.0 / p99_ms, 1) if p99_ms > 0 else 0.0
    peak_vram = max((g.get("vram_used_mib", 0.0) for g in gpu_samples), default=0.0)
    peak_temp = max((g.get("gpu_temp_c", 0.0) for g in gpu_samples), default=0.0)
    return {
        "tag": tag,
        "ok": True,
        "map": map_name,
        "resolution": f"{width}x{height}",
        "mood_on": mood_on,
        "frames_measured": len(deltas),
        "avg_fps": fps_avg,
        "one_pct_low_fps": fps_1pct_low,
        "avg_frame_ms": round(avg_ms, 2),
        "p99_frame_ms": round(p99_ms, 2),
        "godot_static_mem_mb": m.get("static_mem_mb"),
        "peak_vram_mib": peak_vram,
        "peak_gpu_temp_c": peak_temp,
        "screenshot": str(shot_path) if shot_path.is_file() else None,
        "elapsed_s": elapsed_s,
        "provenance": {
            "lights_and_probes": "ORIGINAL-RECOVERED" if mood_on else "BASELINE-OFF",
            "shell_and_env": "RECONSTRUCTED",
            "is_bo7_native": False,
        },
    }


def main() -> int:
    prepare_project()
    results = []
    for m in ("kino", "nacht"):
        results.append(run_case(m, "1080p", 1920, 1080, True))
        results.append(run_case(m, "1080p", 1920, 1080, False))
        results.append(run_case(m, "1440p", 2560, 1440, True))

    # Run Claude 3's mood_compare.py on 1080p ON vs OFF for Kino and Nacht
    mood_reports = {}
    for m in ("kino", "nacht"):
        on_png = SHOT_DIR / f"{m}_1080p_on.png"
        off_png = SHOT_DIR / f"{m}_1080p_off.png"
        cmp_png = SHOT_DIR / f"{m}_1080p_mood_compare.png"
        if on_png.is_file() and off_png.is_file():
            cp = subprocess.run(
                [sys.executable, str(REPO_ROOT / "tools" / "mood_compare.py"), str(on_png), str(off_png), "-o", str(cmp_png), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            try:
                mood_reports[m] = json.loads(cp.stdout)
                mood_reports[m]["comparison_png"] = str(cmp_png)
            except Exception:
                mood_reports[m] = {"rc": cp.returncode, "stdout": cp.stdout[-300:], "stderr": cp.stderr[-300:]}

    summary = {
        "gpu_baseline": query_gpu(),
        "runs": results,
        "mood_compare": mood_reports,
        "is_bo7_native": False,
    }
    out_json = WORK_DIR / "rtx3060_runtime_validation_report.json"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
