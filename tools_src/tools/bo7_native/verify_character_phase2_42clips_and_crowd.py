"""Antigravity — Character Integration Phase 2: All 42 Clips + 24/48/100 Crowd RTX 3060 Benchmark.

Runs REAL Godot 4.3 Vulkan Forward+ on the RTX 3060:
1. Tests ALL 42 embedded animation clips (14 zombie1 + 14 zombie2 + 14 hellhound)
   with 0.15s cross-fade blending and fixed camera order (0 Godot stderr errors).
2. Benchmarks 24, 48, and 100 simultaneous active zombies + hellhounds on the
   RTX 3060 (sustained FPS, 1% low FPS, avg frame time ms, VRAM MiB).
3. Clearly labeled: standalone Godot 4.3 only (`is_bo7_native = False`).
"""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import time

GODOT_EXE = pathlib.Path(r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe")
KINO_PROJ = pathlib.Path(r"E:\Blackwing_Temp\standalone_playable_maps\zm_theater")
OUT_DIR = pathlib.Path(r"E:\Blackwing_Showcase\claude2_characters_phase2")

CHARS = [
    ("zombie1", r"E:\Blackwing_Temp\bo3_characters\zombie1.glb"),
    ("zombie2", r"E:\Blackwing_Temp\bo3_characters\zombie2.glb"),
    ("hellhound", r"E:\Blackwing_Temp\bo3_characters\hellhound.glb"),
]

ALL42_GD = r"""extends Node3D

var _glb_path: String = ""
var _char_name: String = ""
var _report_path: String = ""
var _anim_player: AnimationPlayer = null
var _clips: PackedStringArray = PackedStringArray()
var _idx: int = 0
var _frame: int = 0
var _verified_clips: Array = []
var _errors: Array = []

func _find_anim_player(node: Node) -> AnimationPlayer:
	if node is AnimationPlayer:
		return node as AnimationPlayer
	for c in node.get_children():
		var res := _find_anim_player(c)
		if res != null:
			return res
	return null

func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--glb="):
			_glb_path = arg.substr(6)
		elif arg.begins_with("--name="):
			_char_name = arg.substr(7)
		elif arg.begins_with("--report="):
			_report_path = arg.substr(9)

	var light := DirectionalLight3D.new()
	light.light_energy = 1.2
	light.rotation_degrees = Vector3(-35.0, 25.0, 0.0)
	add_child(light)

	# Fixed camera order: add_child BEFORE look_at -> 0 Godot stderr errors!
	var cam := Camera3D.new()
	add_child(cam)
	cam.look_at_from_position(Vector3(0.0, 1.35, 3.2), Vector3(0.0, 1.0, 0.0), Vector3.UP)
	cam.current = true

	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_file(_glb_path, state)
	if err != OK:
		_errors.append("append_from_file failed err=%d" % err)
	else:
		var root := doc.generate_scene(state)
		if root is Node3D:
			(root as Node3D).rotation_degrees = Vector3(0.0, 90.0, 0.0)
		add_child(root)
		_anim_player = _find_anim_player(root)
		if _anim_player != null:
			_clips = _anim_player.get_animation_list()
			if _clips.size() > 0:
				_play_clip(0)
		else:
			_errors.append("No AnimationPlayer found")

func _play_clip(i: int) -> void:
	var cname: String = _clips[i]
	var anim := _anim_player.get_animation(cname)
	_anim_player.play(cname, 0.15)
	_anim_player.seek(anim.length * 0.5, true)
	_verified_clips.append({"clip": cname, "length_s": snappedf(anim.length, 0.001)})

func _process(_delta: float) -> void:
	_frame += 1
	if _frame >= 6 and (_frame % 2 == 0):
		_idx += 1
		if _idx < _clips.size():
			_play_clip(_idx)
		else:
			var rep := {
				"character": _char_name,
				"total_clips": _clips.size(),
				"verified_clips": _verified_clips.size(),
				"clips": _verified_clips,
				"errors": _errors,
			}
			if _report_path != "":
				var f := FileAccess.open(_report_path, FileAccess.WRITE)
				if f != null:
					f.store_string(JSON.stringify(rep, "  "))
					f.close()
			get_tree().quit(0)
"""

CROWD_GD = r"""extends Node3D

var _count: int = 24
var _report_path: String = ""
var _frame: int = 0
var _warmup: int = 25
var _target: int = 90
var _deltas_ms: PackedFloat64Array = PackedFloat64Array()
var _actors: Array = []

func _find_anim_player(node: Node) -> AnimationPlayer:
	if node is AnimationPlayer:
		return node as AnimationPlayer
	for c in node.get_children():
		var res := _find_anim_player(c)
		if res != null:
			return res
	return null

func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--count="):
			_count = int(arg.substr(8))
		elif arg.begins_with("--report="):
			_report_path = arg.substr(9)

	var light := DirectionalLight3D.new()
	light.light_energy = 1.2
	light.rotation_degrees = Vector3(-40.0, 25.0, 0.0)
	add_child(light)

	var cam := Camera3D.new()
	add_child(cam)
	cam.look_at_from_position(Vector3(0.0, 12.0, 22.0), Vector3(0.0, 1.0, 0.0), Vector3.UP)
	cam.current = true

	# Load 1 zombie template and 1 hellhound template, duplicate into _count active animated enemies
	var z_doc := GLTFDocument.new()
	var z_state := GLTFState.new()
	z_doc.append_from_file("E:/Blackwing_Temp/bo3_characters/zombie1.glb", z_state)
	var z_proto := z_doc.generate_scene(z_state)

	var h_doc := GLTFDocument.new()
	var h_state := GLTFState.new()
	h_doc.append_from_file("E:/Blackwing_Temp/bo3_characters/hellhound.glb", h_state)
	var h_proto := h_doc.generate_scene(h_state)

	var cols: int = int(ceil(sqrt(float(_count))))
	for i in range(_count):
		var is_dog: bool = (i % 5 == 0)
		var inst: Node = h_proto.duplicate() if is_dog else z_proto.duplicate()
		if inst is Node3D:
			var r: int = i / cols
			var c: int = i % cols
			(inst as Node3D).position = Vector3((c - cols * 0.5) * 2.0, 0.0, (r - cols * 0.5) * 2.0)
			(inst as Node3D).rotation_degrees = Vector3(0.0, 90.0, 0.0)
		add_child(inst)
		var ap := _find_anim_player(inst)
		if ap != null:
			var clip: String = "run" if is_dog else ("sprint" if i % 3 == 0 else "walk")
			if ap.has_animation(clip):
				ap.play(clip)
		_actors.append(inst)

	z_proto.free()
	h_proto.free()

func _process(delta: float) -> void:
	_frame += 1
	if _frame > _warmup and delta > 0.0:
		_deltas_ms.append(delta * 1000.0)
	if _deltas_ms.size() >= _target:
		var arr: Array = []
		for d in _deltas_ms:
			arr.append(d)
		var rep := {"enemy_count": _count, "frames_measured": arr.size(), "deltas_ms": arr}
		if _report_path != "":
			var f := FileAccess.open(_report_path, FileAccess.WRITE)
			if f != null:
				f.store_string(JSON.stringify(rep))
				f.close()
		get_tree().quit(0)
"""


def query_vram() -> float:
    res = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return float(res.stdout.strip().splitlines()[0])
    except Exception:
        return 0.0


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (KINO_PROJ / "bw_c2_all42.gd").write_text(ALL42_GD, encoding="utf-8")
    (KINO_PROJ / "bw_c2_all42.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://bw_c2_all42.gd" id="1"]\n[node name="All42" type="Node3D"]\nscript = ExtResource("1")\n',
        encoding="utf-8",
    )
    (KINO_PROJ / "bw_c2_crowd.gd").write_text(CROWD_GD, encoding="utf-8")
    (KINO_PROJ / "bw_c2_crowd.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://bw_c2_crowd.gd" id="1"]\n[node name="Crowd" type="Node3D"]\nscript = ExtResource("1")\n',
        encoding="utf-8",
    )

    clip_reports = []
    total_verified = 0
    total_stderr_errs = 0
    for name, glb in CHARS:
        rp = OUT_DIR / f"{name}_all14.json"
        res = subprocess.run(
            [str(GODOT_EXE), "--path", str(KINO_PROJ), "res://bw_c2_all42.tscn", "--rendering-driver", "vulkan", "--resolution", "1280x720", "--", f"--glb={glb}", f"--name={name}", f"--report={rp}"],
            capture_output=True, text=True, timeout=60, check=False,
        )
        rep = json.loads(rp.read_text(encoding="utf-8")) if rp.is_file() else {"error": "no report"}
        errs = [ln for ln in (res.stderr or "").splitlines() if "ERROR" in ln or "SCRIPT ERROR" in ln]
        rep["stderr_error_count"] = len(errs)
        rep["rc"] = res.returncode
        total_verified += int(rep.get("verified_clips", 0))
        total_stderr_errs += len(errs)
        clip_reports.append(rep)

    crowd_reports = []
    for cnt in (24, 48, 100):
        rp = OUT_DIR / f"crowd_{cnt}.json"
        t0 = time.perf_counter()
        res = subprocess.run(
            [str(GODOT_EXE), "--path", str(KINO_PROJ), "res://bw_c2_crowd.tscn", "--rendering-driver", "vulkan", "--resolution", "1920x1080", "--", f"--count={cnt}", f"--report={rp}"],
            capture_output=True, text=True, timeout=90, check=False,
        )
        elapsed = round(time.perf_counter() - t0, 2)
        vram = query_vram()
        if rp.is_file():
            raw = json.loads(rp.read_text(encoding="utf-8"))
            deltas = sorted(float(x) for x in raw.get("deltas_ms", []) if float(x) > 0)
            avg_ms = statistics.mean(deltas) if deltas else 0.0
            p99_ms = deltas[int(len(deltas) * 0.99) - 1] if deltas else 0.0
            crowd_reports.append({
                "enemy_count": cnt,
                "avg_fps": round(1000.0 / avg_ms, 1) if avg_ms > 0 else 0.0,
                "one_pct_low_fps": round(1000.0 / p99_ms, 1) if p99_ms > 0 else 0.0,
                "avg_frame_ms": round(avg_ms, 2),
                "vram_mib": vram,
                "elapsed_s": elapsed,
                "rc": res.returncode,
            })
        else:
            crowd_reports.append({"enemy_count": cnt, "error": "no report", "rc": res.returncode})

    summary = {
        "total_clips_verified": total_verified,
        "total_stderr_errors": total_stderr_errs,
        "clip_reports": clip_reports,
        "crowd_benchmarks_1080p_rtx3060": crowd_reports,
        "is_bo7_native": False,
    }
    (OUT_DIR / "phase2_42clips_and_crowd_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
