"""Build the standalone Godot 4.3 BO2 Earth / Star Wars Galaxy Map Selector Hub for Blackwing."""
from __future__ import annotations

from pathlib import Path

SELECTOR_GD = """extends Control

var maps: Array[Dictionary] = [
\t{"id": "mustafar", "name": "BATTLEFRONT: MUSTAFAR", "desc": "Volcanic Mining Facility — 1,633 brushes, 966 lights, 53 zombie spawns", "path": "D:/zm_bo7_staging/standalone_godot/mustafar"},
\t{"id": "blackwing_station", "name": "BLACKWING STATION", "desc": "Imperial Research Outpost — 4,970 brushes, 816 lights, 412 zombie spawns", "path": "D:/zm_bo7_staging/standalone_godot/blackwing_station"},
]
var selected_idx: int = 0
var title_lbl: Label
var desc_lbl: Label
var ip_edit: LineEdit

func _ready() -> void:
\tvar bg := ColorRect.new()
\tbg.color = Color(0.04, 0.06, 0.11, 1.0)
\tbg.set_anchors_preset(Control.PRESET_FULL_RECT)
\tadd_child(bg)

\tvar vbox := VBoxContainer.new()
\tvbox.position = Vector2(60, 48)
\tvbox.size = Vector2(960, 560)
\tadd_child(vbox)

\tvar hdr := Label.new()
\thdr.text = "BLACKWING STANDALONE — GALAXY / EARTH ZOMBIES SELECTOR"
\tvbox.add_child(hdr)

\tvar row := HBoxContainer.new()
\tvbox.add_child(row)
\tfor i in range(maps.size()):
\t\tvar btn := Button.new()
\t\tbtn.text = maps[i]["name"]
\t\tbtn.pressed.connect(func(): _select_map(i))
\t\trow.add_child(btn)

\ttitle_lbl = Label.new()
\tdesc_lbl = Label.new()
\tvbox.add_child(title_lbl)
\tvbox.add_child(desc_lbl)

\tip_edit = LineEdit.new()
\tip_edit.text = "127.0.0.1"
\tip_edit.placeholder_text = "Host IP for Online Co-Op"
\tvbox.add_child(ip_edit)

\tvar actions := HBoxContainer.new()
\tvbox.add_child(actions)
\tvar b_solo := Button.new()
\tb_solo.text = "PLAY SOLO"
\tb_solo.pressed.connect(func(): _launch(""))
\tactions.add_child(b_solo)

\tvar b_host := Button.new()
\tb_host.text = "HOST ONLINE CO-OP (UDP 28960)"
\tb_host.pressed.connect(func(): _launch("--auto-host"))
\tactions.add_child(b_host)

\tvar b_join := Button.new()
\tb_join.text = "JOIN ONLINE CO-OP"
\tb_join.pressed.connect(func(): _launch("--auto-join"))
\tactions.add_child(b_join)

\t_select_map(0)
\tprint("GALAXY_SELECTOR_READY maps=", maps.size())

func _select_map(idx: int) -> void:
\tselected_idx = idx
\ttitle_lbl.text = "SELECTED: " + String(maps[idx]["name"])
\tdesc_lbl.text = String(maps[idx]["desc"])

func _launch(mode_flag: String) -> void:
\tvar m: Dictionary = maps[selected_idx]
\tvar godot_exe := OS.get_executable_path()
\tvar args: PackedStringArray = PackedStringArray(["--path", String(m["path"])])
\tif mode_flag != "":
\t\targs.append("--")
\t\targs.append(mode_flag)
\tOS.create_process(godot_exe, args)
"""


def build_galaxy_selector(out_dir: str | Path = r"D:\zm_bo7_staging\standalone_godot\blackwing_launcher") -> Path:
    out = Path(out_dir).resolve()
    (out / "scenes").mkdir(parents=True, exist_ok=True)
    (out / "scripts").mkdir(parents=True, exist_ok=True)
    (out / "project.godot").write_text(
        '; Engine configuration file.\nconfig_version=5\n\n[application]\n'
        'config/name="Blackwing Galaxy Zombies Selector"\n'
        'run/main_scene="res://scenes/galaxy_selector.tscn"\n',
        encoding="utf-8",
    )
    (out / "scripts" / "galaxy_selector.gd").write_text(SELECTOR_GD, encoding="utf-8")
    (out / "scenes" / "galaxy_selector.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n'
        '[ext_resource type="Script" path="res://scripts/galaxy_selector.gd" id="1"]\n'
        '[node name="GalaxySelector" type="Control"]\n'
        'layout_mode = 3\n'
        'anchors_preset = 15\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )
    return out


if __name__ == "__main__":
    p = build_galaxy_selector()
    print("Built Blackwing Galaxy Selector ->", p)
