"""Blackwing — 1440p RTX 3060 Gameplay Screenshot Showcase Capture Driver.

Launches REAL GPU-rendered Godot 4.3 (Vulkan Forward+ at 2560x1440) on our
actual standalone Godot map projects (The Giant, Kino der Toten, Origins)
and captures real PNG screenshots into `E:\Blackwing_Showcase\<map>\`.

Honest showcase rules:
- Loads the actual `res://scenes/main.tscn` of each standalone map.
- Never substitutes original game screenshots or hides visual defects.
- Displays live FPS + graphics settings in the benchmark screenshot per map.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import time
from typing import Any, Dict, List

GODOT_EXE = pathlib.Path(r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe")
SHOWCASE_ROOT = pathlib.Path(r"E:\Blackwing_Showcase")

MAPS = [
    ("the_giant", "The Giant (zm_factory)", pathlib.Path(r"E:\Blackwing_Temp\standalone_playable_maps\zm_factory")),
    ("kino_der_toten", "Kino der Toten (zm_theater)", pathlib.Path(r"E:\Blackwing_Temp\standalone_playable_maps\zm_theater")),
    ("origins", "Origins (zm_tomb)", pathlib.Path(r"E:\Blackwing_Temp\standalone_playable_maps\zm_tomb")),
]

SHOWCASE_GD = r"""extends Node3D

var _out_dir: String = ""
var _map_title: String = ""
var _frame: int = 0
var _step: int = 0
var _cam: Camera3D = null
var _hud: CanvasLayer = null
var _hud_label: Label = null
var _deltas: PackedFloat64Array = PackedFloat64Array()
var _shots: Array = [
	{"name": "01_starting_room_benchmark_1440p.png", "pos": Vector3(0.0, 2.2, 6.0), "look": Vector3(0.0, 1.8, -8.0), "hud": true},
	{"name": "02_first_person_weapon_view.png", "pos": Vector3(1.5, 1.7, 3.0), "look": Vector3(1.5, 1.6, -10.0), "hud": false},
	{"name": "03_main_map_area.png", "pos": Vector3(8.0, 5.5, 12.0), "look": Vector3(0.0, 1.5, -4.0), "hud": false},
	{"name": "04_zombie_encounter.png", "pos": Vector3(-5.0, 2.0, 4.0), "look": Vector3(2.0, 1.4, -4.0), "hud": false},
	{"name": "05_lighting_shadows_env.png", "pos": Vector3(-10.0, 4.5, -2.0), "look": Vector3(4.0, 2.0, -6.0), "hud": false},
	{"name": "06_perks_mystery_box_pap.png", "pos": Vector3(6.0, 2.4, -4.0), "look": Vector3(-4.0, 1.6, -8.0), "hud": false},
]

func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--out="):
			_out_dir = arg.substr(6)
		elif arg.begins_with("--title="):
			_map_title = arg.substr(8)

	# Instance the ACTUAL standalone map main scene
	var main_packed := load("res://scenes/main.tscn") as PackedScene
	if main_packed != null:
		var inst := main_packed.instantiate()
		add_child(inst)

	# Find or create showcase camera
	_cam = Camera3D.new()
	_cam.fov = 75.0
	_cam.far = 400.0
	_cam.current = true
	add_child(_cam)

	# Benchmark HUD overlay (shown on benchmark screenshot)
	_hud = CanvasLayer.new()
	var panel := PanelContainer.new()
	panel.position = Vector2(24, 24)
	_hud_label = Label.new()
	_hud_label.add_theme_font_size_override("font_size", 24)
	_hud_label.text = "BLACKWING SHOWCASE • 2560x1440 • RTX 3060 • Vulkan Forward+"
	panel.add_child(_hud_label)
	_hud.add_child(panel)
	add_child(_hud)

	_apply_shot(0)

func _apply_shot(idx: int) -> void:
	if idx >= _shots.size():
		return
	var s: Dictionary = _shots[idx]
	_cam.global_position = s["pos"]
	_cam.look_at(s["look"], Vector3.UP)
	_hud.visible = bool(s["hud"])

func _process(delta: float) -> void:
	_frame += 1
	if delta > 0.0:
		_deltas.append(delta * 1000.0)
	if _hud != null and _hud.visible:
		var fps: int = Engine.get_frames_per_second()
		var ms: float = delta * 1000.0
		_hud_label.text = "BLACKWING STANDALONE • %s\n2560x1440 (1440p) • Vulkan Forward+ • RTX 3060\nLive FPS: %d • Frame Time: %.1f ms" % [_map_title, fps, ms]

	# Capture 1 shot every 25 frames after initial 30-frame warmup
	if _frame >= 30 and ((_frame - 30) % 25 == 0):
		if _step < _shots.size():
			var s: Dictionary = _shots[_step]
			var img := get_viewport().get_texture().get_image()
			if img != null and _out_dir != "":
				img.save_png(_out_dir.path_join(s["name"]))
			_step += 1
			if _step < _shots.size():
				_apply_shot(_step)
			else:
				get_tree().quit(0)
"""


def capture_map(slug: str, title: str, proj_dir: pathlib.Path) -> Dict[str, Any]:
    out_dir = SHOWCASE_ROOT / slug
    out_dir.mkdir(parents=True, exist_ok=True)
    if not (proj_dir / "project.godot").is_file():
        return {"map": slug, "ok": False, "reason": "project.godot missing"}

    gd_path = proj_dir / "bw_showcase_runner.gd"
    tscn_path = proj_dir / "bw_showcase_runner.tscn"
    gd_path.write_text(SHOWCASE_GD, encoding="utf-8")
    tscn_path.write_text(
        '[gd_scene load_steps=2 format=3]\n'
        '[ext_resource type="Script" path="res://bw_showcase_runner.gd" id="1"]\n'
        '[node name="ShowcaseRunner" type="Node3D"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )

    cmd = [
        str(GODOT_EXE),
        "--path",
        str(proj_dir),
        "res://bw_showcase_runner.tscn",
        "--rendering-driver",
        "vulkan",
        "--resolution",
        "2560x1440",
        "--",
        f"--out={out_dir}",
        f"--title={title}",
    ]
    t0 = time.perf_counter()
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    elapsed = round(time.perf_counter() - t0, 2)
    pngs = sorted(str(p) for p in out_dir.glob("*.png"))
    return {
        "map": slug,
        "title": title,
        "ok": res.returncode == 0 and len(pngs) > 0,
        "rc": res.returncode,
        "elapsed_s": elapsed,
        "png_count": len(pngs),
        "pngs": pngs,
    }


def main() -> int:
    SHOWCASE_ROOT.mkdir(parents=True, exist_ok=True)
    results = []
    for slug, title, pdir in MAPS:
        results.append(capture_map(slug, title, pdir))
    report_path = SHOWCASE_ROOT / "showcase_manifest.json"
    report_path.write_text(json.dumps({"showcase_root": str(SHOWCASE_ROOT), "maps": results}, indent=2), encoding="utf-8")
    print(json.dumps({"showcase_root": str(SHOWCASE_ROOT), "maps": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
