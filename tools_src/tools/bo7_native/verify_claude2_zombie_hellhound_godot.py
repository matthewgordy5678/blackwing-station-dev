"""Antigravity — Real Godot 4.3 Vulkan Playback & Screenshot Verifier for Claude 2's
Original BO3 Zombie & Hellhound GLBs (`zombie1.glb`, `zombie2.glb`, `hellhound.glb`).

Loads each GLB at runtime inside standalone `zm_theater` (Kino der Toten) via
`GLTFDocument`, applies +90 deg Y rotation (-Z forward), plays the GLB's own
embedded `AnimationPlayer` clips (`walk`, `attack`, `death`), and captures real
PNG screenshots into `E:\\Blackwing_Showcase\\claude2_characters\\`.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import time

GODOT_EXE = pathlib.Path(r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe")
KINO_PROJ = pathlib.Path(r"E:\Blackwing_Temp\standalone_playable_maps\zm_theater")
OUT_DIR = pathlib.Path(r"E:\Blackwing_Showcase\claude2_characters")
DRIVE_OUT = pathlib.Path(r"G:\My Drive\Blackwing\Blackwing_Showcase_1440p\claude2_characters")

CHARS = [
    ("zombie1", r"E:\Blackwing_Temp\bo3_characters\zombie1.glb"),
    ("zombie2", r"E:\Blackwing_Temp\bo3_characters\zombie2.glb"),
    ("hellhound", r"E:\Blackwing_Temp\bo3_characters\hellhound.glb"),
]

VERIFY_GD = r"""extends Node3D

var _glb_path: String = ""
var _char_name: String = ""
var _out_dir: String = ""
var _report_path: String = ""
var _anim_player: AnimationPlayer = null
var _clips: Array = ["walk", "attack", "death"]
var _idx: int = 0
var _frame: int = 0
var _found_clips: PackedStringArray = PackedStringArray()
var _played: Array = []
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
		elif arg.begins_with("--out="):
			_out_dir = arg.substr(6)
		elif arg.begins_with("--report="):
			_report_path = arg.substr(9)

	# Instance actual standalone Kino map behind the character
	var main_packed := load("res://scenes/main.tscn") as PackedScene
	if main_packed != null:
		add_child(main_packed.instantiate())

	# Dedicated fill light so character silhouette & gore/head details are clearly visible
	var light := DirectionalLight3D.new()
	light.light_energy = 1.4
	light.rotation_degrees = Vector3(-35.0, 25.0, 0.0)
	add_child(light)

	# Load Claude 2's original BO3 GLB via GLTFDocument
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_file(_glb_path, state)
	if err != OK:
		_errors.append("GLTFDocument.append_from_file failed err=%d path=%s" % [err, _glb_path])
	else:
		var root := doc.generate_scene(state)
		if root == null:
			_errors.append("GLTFDocument.generate_scene returned null")
		else:
			if root is Node3D:
				(root as Node3D).position = Vector3(0.0, 0.0, 0.0)
				# Claude 2 integration note #3: facing is +X in Godot -> rotate +90 deg Y for -Z forward
				(root as Node3D).rotation_degrees = Vector3(0.0, 90.0, 0.0)
			add_child(root)
			_anim_player = _find_anim_player(root)
			if _anim_player != null:
				_found_clips = _anim_player.get_animation_list()
				_start_clip(0)
			else:
				_errors.append("No AnimationPlayer found in GLB")

	var cam := Camera3D.new()
	add_child(cam)
	cam.look_at_from_position(Vector3(0.0, 1.35, 3.2), Vector3(0.0, 1.0, 0.0), Vector3.UP)
	cam.current = true

func _start_clip(i: int) -> void:
	if _anim_player == null or i >= _clips.size():
		return
	var cname: String = _clips[i]
	if _anim_player.has_animation(cname):
		_anim_player.play(cname)
		var anim := _anim_player.get_animation(cname)
		# Advance to ~45% of clip so walk/attack/death pose is mid-action
		_anim_player.seek(anim.length * 0.45, true)
		_played.append(cname)
	else:
		_errors.append("Missing clip: %s" % cname)

func _process(_delta: float) -> void:
	_frame += 1
	if _frame >= 15 and ((_frame - 15) % 12 == 0):
		if _idx < _clips.size():
			var cname: String = _clips[_idx]
			var img := get_viewport().get_texture().get_image()
			if img != null and _out_dir != "":
				img.save_png(_out_dir.path_join("%s_%s.png" % [_char_name, cname]))
			_idx += 1
			if _idx < _clips.size():
				_start_clip(_idx)
			else:
				var rep := {
					"character": _char_name,
					"glb": _glb_path,
					"found_clips": Array(_found_clips),
					"played_clips": _played,
					"errors": _errors,
				}
				if _report_path != "":
					var f := FileAccess.open(_report_path, FileAccess.WRITE)
					if f != null:
						f.store_string(JSON.stringify(rep, "  "))
						f.close()
				get_tree().quit(0)
"""


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DRIVE_OUT.mkdir(parents=True, exist_ok=True)
    (KINO_PROJ / "bw_c2_char_verify.gd").write_text(VERIFY_GD, encoding="utf-8")
    (KINO_PROJ / "bw_c2_char_verify.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n'
        '[ext_resource type="Script" path="res://bw_c2_char_verify.gd" id="1"]\n'
        '[node name="C2CharVerify" type="Node3D"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )

    results = []
    for name, glb in CHARS:
        rep_path = OUT_DIR / f"{name}_verify.json"
        cmd = [
            str(GODOT_EXE),
            "--path",
            str(KINO_PROJ),
            "res://bw_c2_char_verify.tscn",
            "--rendering-driver",
            "vulkan",
            "--resolution",
            "1920x1080",
            "--",
            f"--glb={glb}",
            f"--name={name}",
            f"--out={OUT_DIR}",
            f"--report={rep_path}",
        ]
        t0 = time.perf_counter()
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        elapsed = round(time.perf_counter() - t0, 2)
        rep = json.loads(rep_path.read_text(encoding="utf-8")) if rep_path.is_file() else {"error": "no report"}
        rep["rc"] = res.returncode
        rep["elapsed_s"] = elapsed
        rep["stderr_errors"] = [ln for ln in (res.stderr or "").splitlines() if "ERROR" in ln or "SCRIPT ERROR" in ln][:10]
        results.append(rep)

    for p in OUT_DIR.glob("*.png"):
        shutil.copy2(p, DRIVE_OUT / p.name)

    summary = {"out_dir": str(OUT_DIR), "drive_dir": str(DRIVE_OUT), "results": results}
    (OUT_DIR / "claude2_character_verify_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
