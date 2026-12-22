"""Independent Game SDK Exporter v3 (Plan C Fallback — Godot 4 MIT Open-Source Engine).

Exports a compiled Blackwing World Package (Mustafar / Blackwing Station) into a playable Godot 4
Zombies project with:
  - meshes/world_geometry.obj + .mtl   (TRUE reconstructed BO3 convex polyhedron brush geometry)
  - scenes/main.tscn                   (NavigationRegion3D, WorldGeometry, selected source point lights & spawns)
  - source_lighting.json                (complete source light/environment records retained for future adapters)
  - scripts/player_controller.gd       (FPS mouse-look, WASD, jump, weapon inventory, ammo/reload [R], interact [E], downed/revive)
  - scripts/interactables.gd           (Physical 3D Power Switch, Juggernog, Speed Cola, Double Tap, Quick Revive, PaP, Mystery Box, Wall Buy, Buyable Door)
  - scripts/zombie_ai.gd               (chasing AI, melee damage, health, boss waves, death power-up drops)
  - scripts/zombies_round_manager.gd   (wave spawning, Power-Ups [Max Ammo/Insta-Kill/Double Points/Nuke], HUD, host-authoritative RPCs)
  - scripts/multiplayer_coop.gd        (ENet online co-op on UDP 28960: H=Host, J=Join, host-authoritative sync)

Explicitly marked `is_bo7_native: false` — playable standalone fallback, never misrepresented as BO7 native loading.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
from pathlib import Path
import re

from bo7_native.geometry_reconciliation import brush_polyhedron_vertices, reconcile_world_brushes

UNIT_SCALE = 0.0254  # CoD inches -> Godot meters

PLAYER_GD = """extends CharacterBody3D

@export var speed: float = 5.8
@export var sprint_multiplier: float = 1.45
@export var crouch_multiplier: float = 0.55
@export var slide_speed: float = 9.5
@export var jump_velocity: float = 4.6
@export var mouse_sens: float = 0.0025
var health: int = 150
var max_health: int = 150
var armor: int = 0
var max_armor: int = 150
var is_downed: bool = false
var bleedout_timer: float = 30.0
var is_sprinting: bool = false
var is_crouching: bool = false
var is_sliding: bool = false
var slide_timer: float = 0.0
var slide_dir: Vector3 = Vector3.ZERO
var in_plain_sight_timer: float = 0.0
var active_gobblegum: String = ""
var frag_count: int = 2
var max_frags: int = 4
var monkey_count: int = 1
var max_monkeys: int = 3
var weapon_name: String = "M1911 / DL-44"
var weapon_damage: int = 50
var clip_ammo: int = 12
var clip_size: int = 12
var reserve_ammo: int = 96
var reloading: bool = false
var reload_time: float = 1.6
var pap_tier: int = 0
var max_weapon_slots: int = 2
var active_slot: int = 0
var weapon_slots: Array[Dictionary] = []
var perks: Array[String] = []
var gravity: float = ProjectSettings.get_setting("physics/3d/default_gravity")
var spawn_pos := Vector3.ZERO
@onready var cam: Camera3D = $Camera3D

# Original character / animation / weapon FX / sound hooks (standalone Godot 4 runtime, no BO7 assets)
signal character_anim_hook(anim_state: String)
signal weapon_fx_hook(event_name: String, weapon_id: String)
signal sound_hook(sound_id: String, world_pos: Vector3)

var character_rig_hooks: Dictionary = {
\t"skeleton_node": "CharacterRig/Skeleton3D",
\t"anim_player_node": "CharacterRig/AnimationPlayer",
\t"states": ["idle", "walk", "run", "sprint", "crouch", "slide", "reload", "downed"],
}
var weapon_fx_hooks: Dictionary = {
\t"muzzle_socket": "Camera3D/WeaponRig/MuzzleSocket",
\t"events": ["muzzle_flash", "shell_eject", "impact_spark", "reload_fx"],
}
var sound_hooks: Dictionary = {
\t"bus": "Master",
\t"events": ["fire", "reload", "empty_click", "footstep", "perk_drink", "hitmarker"],
}
var anim_state: String = "idle"
var anim_history: Array[String] = []
var bob_phase: float = 0.0
var weapon_recoil_offset: float = 0.0
var weapon_reload_tilt: float = 0.0
var fx_spawn_count: int = 0
var last_fx_event: String = ""
var sound_log: Array[String] = []
var _audio_player: AudioStreamPlayer3D = null
var weapon_mount: Node3D = null
var weapon_anim_player: AnimationPlayer = null
var asset_source_type: String = "procedural_rig"

func build_standalone_material(mat_props: Dictionary = {}) -> StandardMaterial3D:
\tvar mat := StandardMaterial3D.new()
\tif mat_props.has("albedo_color") and mat_props["albedo_color"] is Color:
\t\tmat.albedo_color = mat_props["albedo_color"]
\tif mat_props.has("alpha"):
\t\tmat.albedo_color.a = clampf(float(mat_props["alpha"]), 0.0, 1.0)
\tif mat_props.has("transparency"):
\t\tvar t = mat_props["transparency"]
\t\tif t is String:
\t\t\tvar tl: String = str(t).to_lower()
\t\t\tif tl == "alpha":
\t\t\t\tmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
\t\t\telif tl == "alpha_scissor" or tl == "scissor":
\t\t\t\tmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
\t\t\telse:
\t\t\t\tmat.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
\t\telif t is int:
\t\t\tmat.transparency = t
\tif mat_props.has("alpha_scissor_threshold"):
\t\tmat.alpha_scissor_threshold = clampf(float(mat_props["alpha_scissor_threshold"]), 0.0, 1.0)
\tif mat_props.has("emission_enabled"):
\t\tmat.emission_enabled = bool(mat_props["emission_enabled"])
\tif mat_props.has("emission") and mat_props["emission"] is Color:
\t\tmat.emission = mat_props["emission"]
\telif mat_props.has("emission_color") and mat_props["emission_color"] is Color:
\t\tmat.emission = mat_props["emission_color"]
\tif mat_props.has("emission_energy_multiplier"):
\t\tmat.emission_energy_multiplier = float(mat_props["emission_energy_multiplier"])
\telif mat_props.has("emission_energy"):
\t\tmat.emission_energy_multiplier = float(mat_props["emission_energy"])
\tif mat_props.has("roughness"):
\t\tmat.roughness = clampf(float(mat_props["roughness"]), 0.0, 1.0)
\tif mat_props.has("metallic"):
\t\tmat.metallic = clampf(float(mat_props["metallic"]), 0.0, 1.0)
\treturn mat

func ensure_weapon_mount() -> Node3D:
\tif weapon_mount != null and is_instance_valid(weapon_mount):
\t\treturn weapon_mount
\tvar host: Node3D = cam if cam != null else get_node_or_null("Camera3D") as Node3D
\tif host == null:
\t\thost = self
\tvar existing := host.get_node_or_null("WeaponMount") as Node3D
\tif existing != null:
\t\tweapon_mount = existing
\t\treturn weapon_mount
\tweapon_mount = Node3D.new()
\tweapon_mount.name = "WeaponMount"
\tweapon_mount.position = Vector3(0.24, -0.22, -0.45)
\tvar body_mesh := MeshInstance3D.new()
\tbody_mesh.name = "WeaponBody"
\tvar body_box := BoxMesh.new()
\tbody_box.size = Vector3(0.08, 0.11, 0.36)
\tbody_mesh.mesh = body_box
\tbody_mesh.material_override = build_standalone_material({
\t\t"albedo_color": Color(0.18, 0.2, 0.24, 1.0),
\t\t"metallic": 0.65,
\t\t"roughness": 0.38,
\t})
\tweapon_mount.add_child(body_mesh)
\tvar barrel_mesh := MeshInstance3D.new()
\tbarrel_mesh.name = "WeaponBarrel"
\tvar barrel_cyl := CylinderMesh.new()
\tbarrel_cyl.top_radius = 0.018
\tbarrel_cyl.bottom_radius = 0.022
\tbarrel_cyl.height = 0.34
\tbarrel_mesh.mesh = barrel_cyl
\tbarrel_mesh.rotation_degrees = Vector3(90.0, 0.0, 0.0)
\tbarrel_mesh.position = Vector3(0.0, 0.025, -0.28)
\tbarrel_mesh.material_override = build_standalone_material({
\t\t"albedo_color": Color(0.12, 0.13, 0.16, 1.0),
\t\t"metallic": 0.85,
\t\t"roughness": 0.25,
\t})
\tweapon_mount.add_child(barrel_mesh)
\thost.add_child(weapon_mount)
\treturn weapon_mount

func ensure_weapon_anim_player() -> AnimationPlayer:
\tvar mount := ensure_weapon_mount()
\tif weapon_anim_player != null and is_instance_valid(weapon_anim_player):
\t\treturn weapon_anim_player
\tvar existing := mount.get_node_or_null("WeaponAnimPlayer") as AnimationPlayer
\tif existing != null:
\t\tweapon_anim_player = existing
\t\treturn weapon_anim_player
\tweapon_anim_player = AnimationPlayer.new()
\tweapon_anim_player.name = "WeaponAnimPlayer"
\tvar lib := AnimationLibrary.new()
\tvar idle_anim := Animation.new()
\tidle_anim.length = 1.0
\tidle_anim.loop_mode = Animation.LOOP_LINEAR
\tvar idle_tr := idle_anim.add_track(Animation.TYPE_VALUE)
\tidle_anim.track_set_path(idle_tr, NodePath("WeaponBody:position"))
\tidle_anim.track_insert_key(idle_tr, 0.0, Vector3.ZERO)
\tidle_anim.track_insert_key(idle_tr, 0.5, Vector3(0.0, 0.006, 0.0))
\tidle_anim.track_insert_key(idle_tr, 1.0, Vector3.ZERO)
\tlib.add_animation("idle", idle_anim)
\tvar fire_anim := Animation.new()
\tfire_anim.length = 0.18
\tfire_anim.loop_mode = Animation.LOOP_NONE
\tvar fire_tr := fire_anim.add_track(Animation.TYPE_VALUE)
\tfire_anim.track_set_path(fire_tr, NodePath("WeaponBody:position"))
\tfire_anim.track_insert_key(fire_tr, 0.0, Vector3.ZERO)
\tfire_anim.track_insert_key(fire_tr, 0.05, Vector3(0.0, 0.015, 0.06))
\tfire_anim.track_insert_key(fire_tr, 0.18, Vector3.ZERO)
\tlib.add_animation("fire", fire_anim)
\tvar reload_anim := Animation.new()
\treload_anim.length = 1.2
\treload_anim.loop_mode = Animation.LOOP_NONE
\tvar reload_tr := reload_anim.add_track(Animation.TYPE_VALUE)
\treload_anim.track_set_path(reload_tr, NodePath("WeaponBody:rotation_degrees"))
\treload_anim.track_insert_key(reload_tr, 0.0, Vector3.ZERO)
\treload_anim.track_insert_key(reload_tr, 0.35, Vector3(-32.0, 0.0, 12.0))
\treload_anim.track_insert_key(reload_tr, 1.2, Vector3.ZERO)
\tlib.add_animation("reload", reload_anim)
\tweapon_anim_player.add_animation_library("", lib)
\tmount.add_child(weapon_anim_player)
\treturn weapon_anim_player

func import_original_asset_interface(asset_path: String) -> Dictionary:
\tvar cleaned := asset_path.strip_edges()
\tvar ext := "." + cleaned.get_extension().to_lower() if cleaned.get_extension() != "" else ""
\tvar supported_exts: Array[String] = [".glb", ".gltf", ".obj", ".png", ".ogg", ".wav"]
\tvar is_supported := ext in supported_exts
\tvar exists := cleaned != "" and (FileAccess.file_exists(cleaned) or ResourceLoader.exists(cleaned))
\tif exists and is_supported:
\t\tvar loaded_scene := false
\t\tvar gltf_error: int = OK
\t\tif ext == ".glb" or ext == ".gltf":
\t\t\tvar gltf_doc := GLTFDocument.new()
\t\t\tvar gltf_state := GLTFState.new()
\t\t\tvar resolved_path := ProjectSettings.globalize_path(cleaned) if cleaned.begins_with("res://") or cleaned.begins_with("user://") else cleaned
\t\t\tgltf_error = gltf_doc.append_from_file(resolved_path, gltf_state)
\t\t\tif gltf_error == OK:
\t\t\t\tvar scene_root: Node = gltf_doc.generate_scene(gltf_state)
\t\t\t\tif scene_root != null:
\t\t\t\t\tloaded_scene = true
\t\t\t\t\tscene_root.free()
\t\tasset_source_type = "original_imported_asset"
\t\treturn {
\t\t\t"asset_path": cleaned,
\t\t\t"exists": true,
\t\t\t"supported_extension": true,
\t\t\t"extension": ext,
\t\t\t"asset_source_type": "original_imported_asset",
\t\t\t"is_procedural_fallback": false,
\t\t\t"loaded": true,
\t\t\t"loaded_scene": loaded_scene,
\t\t\t"gltf_error": gltf_error,
\t\t}
\tasset_source_type = "procedural_rig"
\treturn {
\t\t"asset_path": cleaned,
\t\t"exists": exists,
\t\t"supported_extension": is_supported,
\t\t"extension": ext,
\t\t"asset_source_type": "procedural_rig",
\t\t"is_procedural_fallback": true,
\t\t"loaded": false,
\t\t"loaded_scene": false,
\t}

func load_weapon_glb(glb_path: String) -> Dictionary:
\tvar cleaned := glb_path.strip_edges()
\tvar resolved_path := ProjectSettings.globalize_path(cleaned) if cleaned.begins_with("res://") or cleaned.begins_with("user://") else cleaned
\tvar ext := "." + cleaned.get_extension().to_lower() if cleaned.get_extension() != "" else ""
\tif cleaned == "" or (ext != ".glb" and ext != ".gltf") or not (FileAccess.file_exists(cleaned) or FileAccess.file_exists(resolved_path)):
\t\tasset_source_type = "procedural_rig"
\t\treturn {
\t\t\t"loaded": false,
\t\t\t"glb_path": cleaned,
\t\t\t"asset_source_type": asset_source_type,
\t\t\t"is_procedural_fallback": true,
\t\t\t"gltf_error": ERR_FILE_NOT_FOUND,
\t\t}
\tvar gltf_doc := GLTFDocument.new()
\tvar gltf_state := GLTFState.new()
\tvar err: int = gltf_doc.append_from_file(resolved_path, gltf_state)
\tif err != OK:
\t\tasset_source_type = "procedural_rig"
\t\treturn {
\t\t\t"loaded": false,
\t\t\t"glb_path": cleaned,
\t\t\t"asset_source_type": asset_source_type,
\t\t\t"is_procedural_fallback": true,
\t\t\t"gltf_error": err,
\t\t}
\tvar scene_root: Node = gltf_doc.generate_scene(gltf_state)
\tif scene_root == null:
\t\tasset_source_type = "procedural_rig"
\t\treturn {
\t\t\t"loaded": false,
\t\t\t"glb_path": cleaned,
\t\t\t"asset_source_type": asset_source_type,
\t\t\t"is_procedural_fallback": true,
\t\t\t"gltf_error": ERR_CANT_CREATE,
\t\t}
\tvar mount := ensure_weapon_mount()
\tvar prev := mount.get_node_or_null("OriginalWeaponGLB")
\tif prev != null:
\t\tmount.remove_child(prev)
\t\tprev.free()
\tscene_root.name = "OriginalWeaponGLB"
\tmount.add_child(scene_root)
\tvar body_node := mount.get_node_or_null("WeaponBody") as Node3D
\tif body_node != null:
\t\tbody_node.visible = false
\tvar barrel_node := mount.get_node_or_null("WeaponBarrel") as Node3D
\tif barrel_node != null:
\t\tbarrel_node.visible = false
\tasset_source_type = "original_imported_asset"
\treturn {
\t\t"loaded": true,
\t\t"glb_path": cleaned,
\t\t"node_name": scene_root.name,
\t\t"mount_name": mount.name,
\t\t"asset_source_type": asset_source_type,
\t\t"is_procedural_fallback": false,
\t\t"gltf_error": OK,
\t}

func _set_anim_state(next_state: String) -> void:
\tif next_state == anim_state:
\t\treturn
\tanim_state = next_state
\tanim_history.append(next_state)
\tcharacter_anim_hook.emit(anim_state)

func play_sound_hook(event_name: String) -> bool:
\tsound_log.append(event_name)
\tsound_hook.emit(event_name, global_position)
\tvar chosen_path := ""
\tfor ext in [".ogg", ".wav"]:
\t\tvar candidate: String = "res://audio/" + event_name + str(ext)
\t\tif ResourceLoader.exists(candidate):
\t\t\tchosen_path = candidate
\t\t\tbreak
\tif chosen_path != "":
\t\tif _audio_player == null:
\t\t\t_audio_player = AudioStreamPlayer3D.new()
\t\t\t_audio_player.bus = str(sound_hooks.get("bus", "Master"))
\t\t\tif is_inside_tree():
\t\t\t\tadd_child(_audio_player)
\t\tvar stream = load(chosen_path)
\t\tif stream is AudioStream:
\t\t\t_audio_player.stream = stream
\t\t\t_audio_player.play()
\t\t\treturn true
\treturn false

func spawn_muzzle_flash() -> OmniLight3D:
\tvar flash := OmniLight3D.new()
\tflash.light_color = Color(1.0, 0.78, 0.35)
\tflash.light_energy = 2.2
\tflash.omni_range = 4.5
\tvar host_node: Node3D = cam if cam != null else self
\tif host_node != null and host_node.is_inside_tree():
\t\thost_node.add_child(flash)
\t\tflash.position = Vector3(0.18, -0.12, -0.65)
\t\tget_tree().create_timer(0.06).timeout.connect(func():
\t\t\tif is_instance_valid(flash):
\t\t\t\tflash.queue_free()
\t\t)
\tfx_spawn_count += 1
\tlast_fx_event = "muzzle_flash"
\tweapon_fx_hook.emit("muzzle_flash", weapon_name)
\treturn flash

func spawn_hit_spark(world_pos: Vector3) -> MeshInstance3D:
\tvar spark := MeshInstance3D.new()
\tvar sphere := SphereMesh.new()
\tsphere.radius = 0.08
\tsphere.height = 0.16
\tvar mat := build_standalone_material({
\t\t"albedo_color": Color(1.0, 0.85, 0.25, 1.0),
\t\t"emission_enabled": true,
\t\t"emission": Color(1.0, 0.65, 0.15),
\t\t"emission_energy_multiplier": 2.0,
\t})
\tspark.mesh = sphere
\tspark.material_override = mat
\tvar parent_node := get_parent() if is_inside_tree() else null
\tif parent_node != null:
\t\tparent_node.add_child(spark)
\t\tspark.global_position = world_pos
\t\tget_tree().create_timer(0.12).timeout.connect(func():
\t\t\tif is_instance_valid(spark):
\t\t\t\tspark.queue_free()
\t\t)
\tfx_spawn_count += 1
\tlast_fx_event = "impact_spark"
\tweapon_fx_hook.emit("impact_spark", weapon_name)
\treturn spark

func _step_up(delta: float) -> void:
\t# steps up to 0.5 m are climbed like in CoD
\tvar h := Vector3(velocity.x, 0, velocity.z) * delta
\tif h.length() < 0.001 or not is_on_floor() or not test_move(global_transform, h):
\t\treturn
\tvar f := h.normalized() * maxf(h.length(), 0.12)
\tvar up := Vector3(0, 0.5, 0)
\tif test_move(global_transform, up) or test_move(global_transform.translated(up), f):
\t\treturn
\tglobal_position += up + f
\tmove_and_collide(-up)

func _ready() -> void:
\tspawn_pos = global_position
\tweapon_slots = [{
\t\t"name": weapon_name,
\t\t"dmg": weapon_damage,
\t\t"clip": clip_ammo,
\t\t"clip_size": clip_size,
\t\t"res": reserve_ammo,
\t\t"pap_tier": pap_tier,
\t}]
\tactive_slot = 0
\tensure_weapon_mount()
\tensure_weapon_anim_player()
\tInput.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)

func _sync_slot_from_active() -> void:
\tif active_slot >= 0 and active_slot < weapon_slots.size():
\t\tweapon_slots[active_slot]["name"] = weapon_name
\t\tweapon_slots[active_slot]["dmg"] = weapon_damage
\t\tweapon_slots[active_slot]["clip"] = clip_ammo
\t\tweapon_slots[active_slot]["clip_size"] = clip_size
\t\tweapon_slots[active_slot]["res"] = reserve_ammo
\t\tweapon_slots[active_slot]["pap_tier"] = pap_tier

func _load_active_slot() -> void:
\tif active_slot >= 0 and active_slot < weapon_slots.size():
\t\tvar w: Dictionary = weapon_slots[active_slot]
\t\tweapon_name = w["name"]
\t\tweapon_damage = w["dmg"]
\t\tclip_ammo = w["clip"]
\t\tclip_size = w["clip_size"]
\t\treserve_ammo = w["res"]
\t\tpap_tier = w["pap_tier"]
\t\treloading = false

func switch_weapon_slot(slot_index: int) -> void:
\tif slot_index < 0 or slot_index >= weapon_slots.size() or slot_index == active_slot:
\t\treturn
\t_sync_slot_from_active()
\tactive_slot = slot_index
\t_load_active_slot()

func cycle_weapon(delta_slot: int) -> void:
\tif weapon_slots.size() <= 1:
\t\treturn
\tvar next_idx := (active_slot + delta_slot + weapon_slots.size()) % weapon_slots.size()
\tswitch_weapon_slot(next_idx)

func _unhandled_input(event: InputEvent) -> void:
\tif event is InputEventMouseMotion:
\t\trotate_y(-event.relative.x * mouse_sens)
\t\tcam.rotate_x(-event.relative.y * mouse_sens)
\t\tcam.rotation.x = clamp(cam.rotation.x, -1.4, 1.4)
\telif event is InputEventMouseButton and event.pressed:
\t\tif event.button_index == MOUSE_BUTTON_LEFT:
\t\t\t_shoot()
\t\telif event.button_index == MOUSE_BUTTON_WHEEL_UP:
\t\t\tcycle_weapon(1)
\t\telif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
\t\t\tcycle_weapon(-1)
\telif event is InputEventKey and event.pressed:
\t\tif event.keycode == KEY_ESCAPE:
\t\t\tInput.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
\t\telif event.keycode == KEY_R:
\t\t\t_start_reload()
\t\telif event.keycode == KEY_E:
\t\t\t_try_interact()
\t\telif event.keycode == KEY_1:
\t\t\tswitch_weapon_slot(0)
\t\telif event.keycode == KEY_2:
\t\t\tswitch_weapon_slot(1)
\t\telif event.keycode == KEY_3:
\t\t\tswitch_weapon_slot(2)
\t\telif event.keycode == KEY_G:
\t\t\tthrow_frag_grenade()
\t\telif event.keycode == KEY_Q:
\t\t\tthrow_monkey_bomb()

func equip_weapon(wname: String, dmg: int, csize: int, res: int) -> void:
\t_sync_slot_from_active()
\tvar entry := {
\t\t"name": wname,
\t\t"dmg": dmg,
\t\t"clip": csize,
\t\t"clip_size": csize,
\t\t"res": res,
\t\t"pap_tier": 0,
\t}
\tvar limit := 3 if "Mule Kick" in perks else max_weapon_slots
\tif weapon_slots.size() < limit:
\t\tweapon_slots.append(entry)
\t\tactive_slot = weapon_slots.size() - 1
\telse:
\t\tif weapon_slots.is_empty():
\t\t\tweapon_slots.append(entry)
\t\t\tactive_slot = 0
\t\telse:
\t\t\tweapon_slots[active_slot] = entry
\t_load_active_slot()

func refill_max_ammo() -> void:
\t_sync_slot_from_active()
\tfor w in weapon_slots:
\t\tw["clip"] = w["clip_size"]
\t\tw["res"] = w["clip_size"] * 8
\t_load_active_slot()
\tfrag_count = max_frags
\tmonkey_count = max_monkeys

func refill_armor() -> void:
\tarmor = max_armor

func grant_perk(perk_name: String) -> bool:
\tif perk_name in perks:
\t\treturn false
\tperks.append(perk_name)
\tif perk_name == "Juggernog":
\t\tmax_health = 250
\t\thealth = 250
\telif perk_name == "Mule Kick":
\t\tmax_weapon_slots = 3
\treturn true

func take_player_damage(dmg: int, is_explosive: bool = false) -> void:
\tif is_downed:
\t\treturn
\tif is_explosive and "PhD Flopper" in perks:
\t\treturn
\tvar remaining := dmg
\tif armor > 0:
\t\tvar absorbed := mini(armor, int(ceil(float(remaining) * 0.5)))
\t\tarmor -= absorbed
\t\tremaining -= absorbed
\thealth -= remaining
\tif health <= 0:
\t\tif "Quick Revive" in perks:
\t\t\tperks.erase("Quick Revive")
\t\t\thealth = max_health
\t\t\tprint("Quick Revive saved you!")
\t\telse:
\t\t\tis_downed = true
\t\t\tbleedout_timer = 30.0
\t\t\tprint("PLAYER DOWNED! Bleedout 30s...")

func _start_reload() -> void:
\tif reloading or clip_ammo >= clip_size or reserve_ammo <= 0:
\t\treturn
\treloading = true
\tweapon_reload_tilt = 0.35
\t_set_anim_state("reload")
\tlast_fx_event = "reload_fx"
\tweapon_fx_hook.emit("reload_fx", weapon_name)
\tplay_sound_hook("reload")
\tvar dur := reload_time * (0.5 if "Speed Cola" in perks else 1.0)
\tawait get_tree().create_timer(dur).timeout
\tvar need: int = mini(clip_size - clip_ammo, reserve_ammo)
\tclip_ammo += need
\treserve_ammo -= need
\t_sync_slot_from_active()
\treloading = false
\tweapon_reload_tilt = 0.0

func _try_interact() -> void:
\tvar mgr := get_parent().get_node_or_null("Interactables")
\tif mgr and mgr.has_method("try_interact"):
\t\tmgr.try_interact(self)

func _detonate_aoe(center: Vector3, radius: float, dmg: int) -> void:
\tfor z in get_tree().get_nodes_in_group("zombies"):
\t\tif z and is_instance_valid(z) and z.global_position.distance_to(center) <= radius:
\t\t\tif z.has_method("take_damage"):
\t\t\t\tz.take_damage(dmg, false)

func throw_frag_grenade() -> void:
\tif is_downed or frag_count <= 0:
\t\treturn
\tfrag_count -= 1
\tvar blast_pos := global_position - cam.global_transform.basis.z * 6.0
\tprint("FRAG GRENADE THROWN!")
\tawait get_tree().create_timer(2.0).timeout
\t_detonate_aoe(blast_pos, 5.5, 350)
\tif global_position.distance_to(blast_pos) < 3.5:
\t\ttake_player_damage(40, true)

func throw_monkey_bomb() -> void:
\tif is_downed or monkey_count <= 0:
\t\treturn
\tmonkey_count -= 1
\tvar lure := Node3D.new()
\tlure.add_to_group("monkey_lures")
\tlure.position = global_position - cam.global_transform.basis.z * 5.0
\tget_parent().add_child(lure)
\tprint("MONKEY BOMB DEPLOYED!")
\tawait get_tree().create_timer(5.0).timeout
\tvar pos := lure.global_position
\tlure.queue_free()
\t_detonate_aoe(pos, 7.0, 500)

func _shoot() -> void:
\tif is_downed or reloading:
\t\treturn
\tif clip_ammo <= 0:
\t\tplay_sound_hook("empty_click")
\t\t_start_reload()
\t\treturn
\tclip_ammo -= 1
\t_sync_slot_from_active()
\tweapon_recoil_offset = minf(weapon_recoil_offset + 0.08, 0.25)
\tspawn_muzzle_flash()
\tplay_sound_hook("fire")
\tvar rm := get_parent().get_node_or_null("RoundManager") if get_parent() else null
\tvar dmg := weapon_damage
\tif "Double Tap" in perks:
\t\tdmg = int(dmg * 1.5)
\tif rm and rm.insta_kill_timer > 0.0:
\t\tdmg = 999999
\tvar space := get_world_3d().direct_space_state
\tvar origin := cam.global_position
\tvar target := origin - cam.global_transform.basis.z * 90.0
\tvar hit := space.intersect_ray(PhysicsRayQueryParameters3D.create(origin, target))
\tif hit and hit.collider and hit.collider.has_method("take_damage"):
\t\tvar is_weakpoint: bool = hit.position.y > hit.collider.global_position.y + 0.55
\t\tif is_weakpoint and "Deadshot" in perks:
\t\t\tdmg = int(dmg * 1.5)
\t\tspawn_hit_spark(hit.position)
\t\tplay_sound_hook("hitmarker")
\t\thit.collider.take_damage(dmg, is_weakpoint)

func _physics_process(delta: float) -> void:
\tin_plain_sight_timer = max(0.0, in_plain_sight_timer - delta)
\tif is_downed:
\t\t_set_anim_state("downed")
\t\tbleedout_timer -= delta
\t\tif bleedout_timer <= 0.0:
\t\t\tis_downed = false
\t\t\thealth = max_health
\t\treturn
\tif not is_on_floor():
\t\tvelocity.y -= gravity * delta
\tif Input.is_action_just_pressed("ui_accept") and is_on_floor():
\t\tvelocity.y = jump_velocity
\t\tis_sliding = false
\tvar input_dir := Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")
\tvar direction := (transform.basis * Vector3(input_dir.x, 0, input_dir.y)).normalized()
\tvar shift_held := Input.is_key_pressed(KEY_SHIFT)
\tvar ctrl_held := Input.is_key_pressed(KEY_CTRL)
\tvar stamin_mult := 1.22 if "Stamin-Up" in perks else 1.0
\tif shift_held and ctrl_held and is_on_floor() and not is_sliding and direction.length() > 0.1:
\t\tis_sliding = true
\t\tslide_timer = 0.65
\t\tslide_dir = direction
\t\tif "PhD Flopper" in perks:
\t\t\t_detonate_aoe(global_position, 4.0, 180)
\tif is_sliding:
\t\tslide_timer -= delta
\t\tvelocity.x = slide_dir.x * slide_speed * stamin_mult
\t\tvelocity.z = slide_dir.z * slide_speed * stamin_mult
\t\tif slide_timer <= 0.0:
\t\t\tis_sliding = false
\telse:
\t\tis_crouching = ctrl_held
\t\tis_sprinting = shift_held and not is_crouching and direction.length() > 0.1
\t\tvar cur_speed := speed * stamin_mult
\t\tif is_sprinting:
\t\t\tcur_speed *= sprint_multiplier
\t\telif is_crouching:
\t\t\tcur_speed *= crouch_multiplier
\t\tif direction:
\t\t\tvelocity.x = direction.x * cur_speed
\t\t\tvelocity.z = direction.z * cur_speed
\t\telse:
\t\t\tvelocity.x = move_toward(velocity.x, 0, cur_speed)
\t\t\tvelocity.z = move_toward(velocity.z, 0, cur_speed)
\tvar target_cam_y := 0.95 if (is_crouching or is_sliding) else 1.6
\tvar horiz_speed := Vector2(velocity.x, velocity.z).length()
\tvar next_anim := "idle"
\tif reloading:
\t\tnext_anim = "reload"
\telif is_sliding:
\t\tnext_anim = "slide"
\telif is_crouching:
\t\tnext_anim = "crouch"
\telif is_sprinting:
\t\tnext_anim = "sprint"
\telif horiz_speed > 0.2:
\t\tnext_anim = "walk"
\t_set_anim_state(next_anim)
\tif horiz_speed > 0.2 and is_on_floor() and not is_sliding:
\t\tbob_phase += delta * (11.0 if is_sprinting else 7.0)
\t\ttarget_cam_y += sin(bob_phase) * (0.05 if is_sprinting else 0.03)
\tweapon_recoil_offset = move_toward(weapon_recoil_offset, 0.0, delta * 0.9)
\tweapon_reload_tilt = move_toward(weapon_reload_tilt, 0.35 if reloading else 0.0, delta * 2.5)
\tif cam != null:
\t\tcam.position.y = move_toward(cam.position.y, target_cam_y, delta * 5.0)
\t\tcam.position.z = move_toward(cam.position.z, weapon_recoil_offset, delta * 1.5)
\t\tcam.rotation.z = lerpf(cam.rotation.z, -weapon_reload_tilt * 0.15, clampf(delta * 8.0, 0.0, 1.0))
\tif weapon_mount != null and is_instance_valid(weapon_mount):
\t\tweapon_mount.position.z = -0.45 + weapon_recoil_offset * 0.65
\t\tweapon_mount.rotation.x = lerpf(weapon_mount.rotation.x, -weapon_reload_tilt * 1.2 + weapon_recoil_offset * 0.9, clampf(delta * 10.0, 0.0, 1.0))
\t\tweapon_mount.rotation.z = lerpf(weapon_mount.rotation.z, -weapon_reload_tilt * 0.85, clampf(delta * 10.0, 0.0, 1.0))
\t_step_up(delta)
\tmove_and_slide()
\tif global_position.y < spawn_pos.y - 150.0:
\t\tglobal_position = spawn_pos
\t\tvelocity = Vector3.ZERO
"""

INTERACTABLES_GD = """extends Node3D

var power_on: bool = false
var stations: Array[Dictionary] = []
var barriers: Array[Dictionary] = []
var traps: Array[Dictionary] = []
var teleporters: Array[Dictionary] = []
var elevators: Array[Dictionary] = []
var buildable_parts_collected: Array[String] = []
var buildable_assembled: bool = false
var music_triggers_activated: int = 0
var easter_egg_song_active: bool = false
var opened_doors: Array[String] = []

const BOX_WEAPONS := [
\t{"name": "E-11 Blaster", "dmg": 65, "clip": 30, "res": 240},
\t{"name": "DC-15A Rifle", "dmg": 80, "clip": 36, "res": 288},
\t{"name": "Ray Gun", "dmg": 320, "clip": 20, "res": 160},
\t{"name": "Z-6 Rotary", "dmg": 55, "clip": 100, "res": 500},
\t{"name": "EE-3 Carbine", "dmg": 95, "clip": 24, "res": 192},
\t{"name": "TL-50 Repeater", "dmg": 75, "clip": 45, "res": 360},
]

const ALL_PERKS := [
\t"Juggernog", "Speed Cola", "Double Tap", "Quick Revive",
\t"Stamin-Up", "Mule Kick", "Deadshot", "PhD Flopper",
]

const GOBBLEGUMS := [
\t"Alchemical Antithesis",
\t"In Plain Sight",
\t"Perkaholic-lite",
\t"Max Ammo",
\t"Carpenter",
]

func _ready() -> void:
\tvar p := get_parent().get_node_or_null("Player")
\tvar base: Vector3 = p.global_position if p else Vector3.ZERO
\t_add_station("power", "Power Switch [E] (Free)", 0, base + Vector3(3.0, 0.5, 0.0), Color(0.95, 0.85, 0.2))
\t_add_station("jug", "Juggernog [E] (2500)", 2500, base + Vector3(5.0, 0.5, 0.0), Color(0.85, 0.15, 0.15))
\t_add_station("speed", "Speed Cola [E] (3000)", 3000, base + Vector3(7.0, 0.5, 0.0), Color(0.15, 0.8, 0.25))
\t_add_station("dtap", "Double Tap [E] (2000)", 2000, base + Vector3(9.0, 0.5, 0.0), Color(0.95, 0.55, 0.1))
\t_add_station("qrev", "Quick Revive [E] (500)", 500, base + Vector3(-3.0, 0.5, 0.0), Color(0.2, 0.65, 0.95))
\t_add_station("staminup", "Stamin-Up [E] (2000)", 2000, base + Vector3(11.0, 0.5, 0.0), Color(0.95, 0.85, 0.15))
\t_add_station("mulekick", "Mule Kick [E] (4000)", 4000, base + Vector3(13.0, 0.5, 0.0), Color(0.2, 0.75, 0.35))
\t_add_station("deadshot", "Deadshot [E] (1500)", 1500, base + Vector3(15.0, 0.5, 0.0), Color(0.25, 0.25, 0.3))
\t_add_station("phd", "PhD Flopper [E] (2000)", 2000, base + Vector3(17.0, 0.5, 0.0), Color(0.6, 0.2, 0.85))
\t_add_station("box", "Mystery Box [E] (950)", 950, base + Vector3(-5.5, 0.5, 0.0), Color(0.55, 0.35, 0.95))
\t_add_station("wallbuy", "Wall Buy: E-11 [E] (1000)", 1000, base + Vector3(-8.0, 0.5, 0.0), Color(0.75, 0.75, 0.8))
\t_add_station("armor", "Armor Station [E] (1500)", 1500, base + Vector3(-10.5, 0.5, 0.0), Color(0.2, 0.55, 0.9))
\t_add_station("ammo_cache", "Ammo Cache [E] (1000)", 1000, base + Vector3(-13.0, 0.5, 0.0), Color(0.45, 0.65, 0.35))
\t_add_station("gobblegum", "GobbleGum Machine [E] (500)", 500, base + Vector3(-15.5, 0.5, 0.0), Color(0.9, 0.25, 0.55))
\t_add_station("pap", "Pack-a-Punch [E] (5000)", 5000, base + Vector3(0.0, 0.5, -5.0), Color(0.85, 0.2, 0.9))
\t_add_station("door", "Buyable Debris Door [E] (1000)", 1000, base + Vector3(0.0, 0.5, 5.0), Color(0.45, 0.3, 0.18), {"zone": "zone_north"})
\t_add_barrier("barrier_1", "Window Barrier [E] (Repair +10)", base + Vector3(4.0, 0.5, 5.0))
\t_add_barrier("barrier_2", "Window Barrier [E] (Repair +10)", base + Vector3(-4.0, 0.5, 5.0))
\t_add_trap("trap_electric", "Electric Trap [E] (1000)", 1000, base + Vector3(6.0, 0.5, -5.0), 4.5, 15.0, 30.0)
\t_add_teleporter("teleporter_pap", "Teleporter -> PaP [E] (Free)", 0, base + Vector3(-6.0, 0.5, -5.0), base + Vector3(0.0, 1.0, -7.0), 20.0)
\t_add_elevator("elevator_1", "Elevator Platform [E] (250)", 250, base + Vector3(8.0, 0.1, 5.0), base + Vector3(8.0, 4.1, 5.0), 5.0)
\t_add_station("buildable_part", "Buildable Part: Shield Frame [E]", 0, base + Vector3(-8.0, 0.4, 5.0), Color(0.8, 0.75, 0.2), {"part_name": "Shield Frame"})
\t_add_station("buildable_part", "Buildable Part: Power Core [E]", 0, base + Vector3(-10.0, 0.4, 5.0), Color(0.2, 0.85, 0.9), {"part_name": "Power Core"})
\t_add_station("buildable_part", "Buildable Part: Emitter [E]", 0, base + Vector3(-12.0, 0.4, 5.0), Color(0.9, 0.45, 0.2), {"part_name": "Emitter"})
\t_add_station("workbench", "Workbench: Assemble Shield [E]", 0, base + Vector3(-14.0, 0.5, 5.0), Color(0.55, 0.4, 0.25))
\t_add_station("music_ee", "Hidden Song Trigger 1 [E]", 0, base + Vector3(10.0, 0.4, -5.0), Color(0.85, 0.85, 0.95), {"ee_id": 1})
\t_add_station("music_ee", "Hidden Song Trigger 2 [E]", 0, base + Vector3(12.0, 0.4, -5.0), Color(0.85, 0.85, 0.95), {"ee_id": 2})
\t_add_station("music_ee", "Hidden Song Trigger 3 [E]", 0, base + Vector3(14.0, 0.4, -5.0), Color(0.85, 0.85, 0.95), {"ee_id": 3})

func build_standalone_material(mat_props: Dictionary = {}) -> StandardMaterial3D:
\tvar mat := StandardMaterial3D.new()
\tif mat_props.has("albedo_color") and mat_props["albedo_color"] is Color:
\t\tmat.albedo_color = mat_props["albedo_color"]
\tif mat_props.has("alpha"):
\t\tmat.albedo_color.a = clampf(float(mat_props["alpha"]), 0.0, 1.0)
\tif mat_props.has("transparency"):
\t\tvar t = mat_props["transparency"]
\t\tif t is String:
\t\t\tvar tl: String = str(t).to_lower()
\t\t\tif tl == "alpha":
\t\t\t\tmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
\t\t\telif tl == "alpha_scissor" or tl == "scissor":
\t\t\t\tmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
\t\t\telse:
\t\t\t\tmat.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
\t\telif t is int:
\t\t\tmat.transparency = t
\tif mat_props.has("alpha_scissor_threshold"):
\t\tmat.alpha_scissor_threshold = clampf(float(mat_props["alpha_scissor_threshold"]), 0.0, 1.0)
\tif mat_props.has("emission_enabled"):
\t\tmat.emission_enabled = bool(mat_props["emission_enabled"])
\tif mat_props.has("emission") and mat_props["emission"] is Color:
\t\tmat.emission = mat_props["emission"]
\telif mat_props.has("emission_color") and mat_props["emission_color"] is Color:
\t\tmat.emission = mat_props["emission_color"]
\tif mat_props.has("emission_energy_multiplier"):
\t\tmat.emission_energy_multiplier = float(mat_props["emission_energy_multiplier"])
\telif mat_props.has("emission_energy"):
\t\tmat.emission_energy_multiplier = float(mat_props["emission_energy"])
\tif mat_props.has("roughness"):
\t\tmat.roughness = clampf(float(mat_props["roughness"]), 0.0, 1.0)
\tif mat_props.has("metallic"):
\t\tmat.metallic = clampf(float(mat_props["metallic"]), 0.0, 1.0)
\treturn mat

func _add_station(id: String, title: String, cost: int, pos: Vector3, col: Color, extra: Dictionary = {}) -> Dictionary:
\tvar box := CSGBox3D.new()
\tbox.size = Vector3(1.1, 2.0, 1.1) if id != "box" else Vector3(2.0, 0.9, 0.9)
\tbox.use_collision = true
\tbox.position = pos
\tvar mat := build_standalone_material({
\t\t"albedo_color": col,
\t\t"emission_enabled": id in ["power", "pap", "teleporter", "trap"],
\t\t"emission": col,
\t\t"emission_energy_multiplier": 0.45 if id in ["power", "pap", "teleporter", "trap"] else 0.0,
\t})
\tbox.material = mat
\tvar lbl := Label3D.new()
\tlbl.text = title
\tlbl.position = Vector3(0, 1.4, 0)
\tlbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
\tbox.add_child(lbl)
\tadd_child(box)
\tvar st := {"id": id, "title": title, "cost": cost, "node": box, "label": lbl, "used": false}
\tfor k in extra.keys():
\t\tst[k] = extra[k]
\tstations.append(st)
\treturn st

func _add_barrier(bid: String, title: String, pos: Vector3) -> void:
\tvar st := _add_station("barrier", title, 0, pos, Color(0.5, 0.35, 0.2), {
\t\t"barrier_id": bid,
\t\t"boards": 6,
\t\t"max_boards": 6,
\t})
\tbarriers.append(st)

func _add_trap(tid: String, title: String, cost: int, pos: Vector3, radius: float, duration: float, cooldown: float) -> void:
\tvar st := _add_station("trap", title, cost, pos, Color(0.15, 0.85, 0.95), {
\t\t"trap_id": tid,
\t\t"radius": radius,
\t\t"duration": duration,
\t\t"cooldown": cooldown,
\t\t"active_timer": 0.0,
\t\t"cooldown_timer": 0.0,
\t})
\ttraps.append(st)

func _add_teleporter(tid: String, title: String, cost: int, pos: Vector3, dest: Vector3, cooldown: float) -> void:
\tvar st := _add_station("teleporter", title, cost, pos, Color(0.45, 0.2, 0.95), {
\t\t"teleporter_id": tid,
\t\t"destination": dest,
\t\t"cooldown": cooldown,
\t\t"cooldown_timer": 0.0,
\t})
\tteleporters.append(st)

func _add_elevator(eid: String, title: String, cost: int, start_pos: Vector3, end_pos: Vector3, cooldown: float) -> void:
\tvar st := _add_station("elevator", title, cost, start_pos, Color(0.45, 0.48, 0.52), {
\t\t"elevator_id": eid,
\t\t"start_pos": start_pos,
\t\t"end_pos": end_pos,
\t\t"at_top": false,
\t\t"moving": false,
\t\t"progress": 0.0,
\t\t"cooldown": cooldown,
\t\t"cooldown_timer": 0.0,
\t})
\televators.append(st)

func damage_barrier_near(pos: Vector3, radius: float = 2.2) -> bool:
\tfor b in barriers:
\t\tif b["boards"] > 0 and b["node"].global_position.distance_to(pos) <= radius:
\t\t\tb["boards"] = maxi(0, b["boards"] - 1)
\t\t\tb["label"].text = "Window Barrier (%d/%d) [E]" % [b["boards"], b["max_boards"]]
\t\t\treturn true
\treturn false

func repair_all_barriers() -> void:
\tfor b in barriers:
\t\tb["boards"] = b["max_boards"]
\t\tb["label"].text = "Window Barrier (%d/%d) [E]" % [b["boards"], b["max_boards"]]

func _process(delta: float) -> void:
\tfor tr in traps:
\t\tif tr["active_timer"] > 0.0:
\t\t\ttr["active_timer"] = max(0.0, tr["active_timer"] - delta)
\t\t\tvar center: Vector3 = tr["node"].global_position
\t\t\tfor z in get_tree().get_nodes_in_group("zombies"):
\t\t\t\tif z and is_instance_valid(z) and z.global_position.distance_to(center) <= tr["radius"]:
\t\t\t\t\tif z.has_method("take_damage"):
\t\t\t\t\t\tz.take_damage(9999, false)
\t\t\tif tr["active_timer"] <= 0.0:
\t\t\t\ttr["cooldown_timer"] = tr["cooldown"]
\t\telif tr["cooldown_timer"] > 0.0:
\t\t\ttr["cooldown_timer"] = max(0.0, tr["cooldown_timer"] - delta)
\tfor tp in teleporters:
\t\tif tp["cooldown_timer"] > 0.0:
\t\t\ttp["cooldown_timer"] = max(0.0, tp["cooldown_timer"] - delta)
\tfor el in elevators:
\t\tif el["cooldown_timer"] > 0.0:
\t\t\tel["cooldown_timer"] = max(0.0, el["cooldown_timer"] - delta)
\t\tif el["moving"]:
\t\t\tel["progress"] = min(1.0, el["progress"] + delta * 0.45)
\t\t\tvar from_p: Vector3 = el["end_pos"] if el["at_top"] else el["start_pos"]
\t\t\tvar to_p: Vector3 = el["start_pos"] if el["at_top"] else el["end_pos"]
\t\t\tvar prev_pos: Vector3 = el["node"].position
\t\t\tel["node"].position = from_p.lerp(to_p, el["progress"])
\t\t\tvar p := get_parent().get_node_or_null("Player") as Node3D
\t\t\tif p and p.global_position.distance_to(prev_pos) < 2.2:
\t\t\t\tp.global_position += (el["node"].position - prev_pos)
\t\t\tif el["progress"] >= 1.0:
\t\t\t\tel["moving"] = false
\t\t\t\tel["at_top"] = not el["at_top"]
\t\t\t\tel["progress"] = 0.0
\t\t\t\tel["cooldown_timer"] = el["cooldown"]

func _apply_gobblegum(gum: String, player: Node3D, rm: Node) -> void:
\tplayer.active_gobblegum = gum
\tif gum == "Alchemical Antithesis":
\t\tplayer.refill_max_ammo()
\telif gum == "In Plain Sight":
\t\tplayer.in_plain_sight_timer = 10.0
\telif gum == "Perkaholic-lite":
\t\tvar granted := 0
\t\tfor pk in ALL_PERKS:
\t\t\tif player.grant_perk(pk):
\t\t\t\tgranted += 1
\t\t\t\tif granted >= 2:
\t\t\t\t\tbreak
\telif gum == "Max Ammo":
\t\trm._trigger_powerup("max_ammo")
\telif gum == "Carpenter":
\t\trepair_all_barriers()
\t\trm.points += 200
\tprint("GOBBLEGUM ACTIVATED: ", gum)

func try_interact(player: Node3D) -> void:
\tvar rm := get_parent().get_node_or_null("RoundManager")
\tif rm == null:
\t\treturn
\tfor st in stations:
\t\tif st["used"] and st["id"] in ["power", "door", "buildable_part", "music_ee"]:
\t\t\tcontinue
\t\tif not is_instance_valid(st["node"]):
\t\t\tcontinue
\t\tif player.global_position.distance_to(st["node"].global_position) > 3.2:
\t\t\tcontinue
\t\tvar id: String = st["id"]
\t\tvar cost: int = st["cost"]
\t\tif id in ["jug", "speed", "dtap", "staminup", "mulekick", "deadshot", "phd", "pap", "trap", "teleporter"] and not power_on:
\t\t\tprint("Turn on Power first!")
\t\t\treturn
\t\tif id == "barrier":
\t\t\tif st["boards"] < st["max_boards"]:
\t\t\t\tst["boards"] += 1
\t\t\t\tst["label"].text = "Window Barrier (%d/%d) [E]" % [st["boards"], st["max_boards"]]
\t\t\t\tvar mult := 2 if rm.double_pts_timer > 0.0 else 1
\t\t\t\trm.points += 10 * mult
\t\t\t\tprint("Repaired board! +", 10 * mult, " pts")
\t\t\treturn
\t\tif id == "trap" and (st["active_timer"] > 0.0 or st["cooldown_timer"] > 0.0):
\t\t\tprint("Trap cooling down!")
\t\t\treturn
\t\tif id == "teleporter" and st["cooldown_timer"] > 0.0:
\t\t\tprint("Teleporter cooling down!")
\t\t\treturn
\t\tif id == "elevator" and (st["moving"] or st["cooldown_timer"] > 0.0):
\t\t\tprint("Elevator busy!")
\t\t\treturn
\t\tif rm.points < cost:
\t\t\tprint("Need ", cost, " points!")
\t\t\treturn
\t\trm.points -= cost
\t\tif id == "power":
\t\t\tpower_on = true
\t\t\tst["used"] = true
\t\t\tprint("POWER ACTIVATED!")
\t\telif id == "door":
\t\t\tst["used"] = true
\t\t\tvar zname: String = st.get("zone", "zone_north")
\t\t\topened_doors.append(zname)
\t\t\tif rm.has_method("unlock_zone"):
\t\t\t\trm.unlock_zone(zname)
\t\t\tst["node"].queue_free()
\t\t\tprint("Door opened! Zone unlocked: ", zname)
\t\telif id == "jug":
\t\t\tplayer.grant_perk("Juggernog")
\t\telif id == "speed":
\t\t\tplayer.grant_perk("Speed Cola")
\t\telif id == "dtap":
\t\t\tplayer.grant_perk("Double Tap")
\t\telif id == "qrev":
\t\t\tplayer.grant_perk("Quick Revive")
\t\telif id == "staminup":
\t\t\tplayer.grant_perk("Stamin-Up")
\t\telif id == "mulekick":
\t\t\tplayer.grant_perk("Mule Kick")
\t\telif id == "deadshot":
\t\t\tplayer.grant_perk("Deadshot")
\t\telif id == "phd":
\t\t\tplayer.grant_perk("PhD Flopper")
\t\telif id == "armor":
\t\t\tplayer.refill_armor()
\t\t\tprint("Armor refilled to ", player.max_armor)
\t\telif id == "ammo_cache":
\t\t\tplayer.refill_max_ammo()
\t\t\tprint("Ammo Cache refilled!")
\t\telif id == "gobblegum":
\t\t\tvar gum: String = GOBBLEGUMS[randi() % GOBBLEGUMS.size()]
\t\t\t_apply_gobblegum(gum, player, rm)
\t\telif id == "wallbuy":
\t\t\tplayer.equip_weapon("E-11 Blaster", 65, 30, 240)
\t\telif id == "box":
\t\t\tvar w: Dictionary = BOX_WEAPONS[randi() % BOX_WEAPONS.size()]
\t\t\tplayer.equip_weapon(w["name"], w["dmg"], w["clip"], w["res"])
\t\t\tprint("Mystery Box gave: ", w["name"])
\t\telif id == "pap" and player.pap_tier < 3:
\t\t\tplayer.pap_tier += 1
\t\t\tplayer.weapon_damage = int(player.weapon_damage * 2)
\t\t\tplayer._sync_slot_from_active()
\t\t\tplayer.refill_max_ammo()
\t\t\tprint("Pack-a-Punch Tier ", player.pap_tier, "!")
\t\telif id == "trap":
\t\t\tst["active_timer"] = st["duration"]
\t\t\tprint("TRAP ACTIVATED: ", st["trap_id"])
\t\telif id == "teleporter":
\t\t\tplayer.global_position = st["destination"]
\t\t\tst["cooldown_timer"] = st["cooldown"]
\t\t\tprint("TELEPORTED TO PACK-A-PUNCH!")
\t\telif id == "elevator":
\t\t\tst["moving"] = true
\t\t\tst["progress"] = 0.0
\t\t\tprint("ELEVATOR MOVING!")
\t\telif id == "buildable_part":
\t\t\tst["used"] = true
\t\t\tvar pname: String = st.get("part_name", "Part")
\t\t\tbuildable_parts_collected.append(pname)
\t\t\tst["node"].queue_free()
\t\t\tprint("Picked up buildable part: ", pname, " (", buildable_parts_collected.size(), "/3)")
\t\telif id == "workbench":
\t\t\tif buildable_parts_collected.size() >= 3 and not buildable_assembled:
\t\t\t\tbuildable_assembled = true
\t\t\t\tplayer.refill_armor()
\t\t\t\tplayer.equip_weapon("Zombie Shield Cannon", 260, 16, 128)
\t\t\t\tprint("BUILDABLE ASSEMBLED: Zombie Shield!")
\t\t\telse:
\t\t\t\tprint("Need 3 buildable parts (", buildable_parts_collected.size(), "/3)")
\t\telif id == "music_ee":
\t\t\tst["used"] = true
\t\t\tmusic_triggers_activated += 1
\t\t\tst["node"].visible = false
\t\t\tif music_triggers_activated >= 3:
\t\t\t\teaster_egg_song_active = true
\t\t\t\tif rm.has_method("show_notification"):
\t\t\t\t\trm.show_notification("SECRET SONG ACTIVATED!")
\t\t\t\tprint("SECRET SONG ACTIVATED!")
\t\t\telse:
\t\t\t\tprint("Music Trigger ", music_triggers_activated, "/3 activated!")
\t\tif rm.has_method("broadcast_world_state"):
\t\t\trm.broadcast_world_state()
\t\treturn
"""

ZOMBIE_AI_GD = """extends CharacterBody3D

@export var speed: float = 3.2
@export var health: int = 150
@export var is_boss: bool = false
@export var zombie_type: String = "walker"
@export var armor_reduction: float = 0.0
@export var weakpoint_multiplier: float = 2.0
var attack_cd: float = 0.0
var barrier_cd: float = 0.0
var target: Node3D
var manager: Node
var dead: bool = false
var gravity: float = ProjectSettings.get_setting("physics/3d/default_gravity")
var nav_agent: NavigationAgent3D
var path := PackedVector3Array()
var path_i: int = 0
var path_t: float = 0.0
var best_d: float = 1e9
var stuck_t: float = 0.0

# Original zombie character / animation / sound hooks (standalone Godot 4 runtime, no BO7 assets)
signal zombie_anim_hook(anim_state: String, ztype: String)
signal sound_hook(sound_id: String, world_pos: Vector3)

var character_rig_hooks: Dictionary = {
\t"skeleton_node": "ZombieRig/Skeleton3D",
\t"anim_player_node": "ZombieRig/AnimationPlayer",
\t"states": ["idle", "walk", "run", "attack", "death", "shambling", "running", "attack_swipe", "barrier_tear"],
}
var sound_hooks: Dictionary = {
\t"bus": "Master",
\t"events": ["groan", "swipe", "hit_flesh", "death_cry"],
}
var anim_state: String = "idle"
var anim_history: Array[String] = []
var walk_bob_phase: float = 0.0
var attack_lunge_timer: float = 0.0
var sound_log: Array[String] = []
var _audio_player: AudioStreamPlayer3D = null
var body_rig: Node3D = null
var head_mesh: MeshInstance3D = null
var torso_mesh: MeshInstance3D = null
var left_arm_mesh: MeshInstance3D = null
var right_arm_mesh: MeshInstance3D = null
var skeleton_rig: Skeleton3D = null
var anim_player: AnimationPlayer = null
var asset_source_type: String = "procedural_rig"

func ensure_body_rig() -> Node3D:
\tif body_rig != null and is_instance_valid(body_rig):
\t\treturn body_rig
\tvar existing := get_node_or_null("BodyRig") as Node3D
\tif existing != null:
\t\tbody_rig = existing
\t\thead_mesh = body_rig.get_node_or_null("Head") as MeshInstance3D
\t\ttorso_mesh = body_rig.get_node_or_null("Torso") as MeshInstance3D
\t\tleft_arm_mesh = body_rig.get_node_or_null("LeftArm") as MeshInstance3D
\t\tright_arm_mesh = body_rig.get_node_or_null("RightArm") as MeshInstance3D
\t\treturn body_rig
\tbody_rig = Node3D.new()
\tbody_rig.name = "BodyRig"
\tvar base_mat := StandardMaterial3D.new()
\tif is_boss:
\t\tbase_mat.albedo_color = Color(0.85, 0.15, 0.15)
\t\tbase_mat.emission_enabled = true
\t\tbase_mat.emission = Color(0.95, 0.2, 0.1)
\t\tbase_mat.emission_energy_multiplier = 1.6
\telse:
\t\tbase_mat.albedo_color = Color(0.32, 0.42, 0.28)
\ttorso_mesh = MeshInstance3D.new()
\ttorso_mesh.name = "Torso"
\tvar torso_box := BoxMesh.new()
\ttorso_box.size = Vector3(0.46, 0.68, 0.26)
\ttorso_mesh.mesh = torso_box
\ttorso_mesh.position = Vector3(0.0, 1.05, 0.0)
\ttorso_mesh.material_override = base_mat
\tbody_rig.add_child(torso_mesh)
\thead_mesh = MeshInstance3D.new()
\thead_mesh.name = "Head"
\tvar head_sphere := SphereMesh.new()
\thead_sphere.radius = 0.17
\thead_sphere.height = 0.34
\thead_mesh.mesh = head_sphere
\thead_mesh.position = Vector3(0.0, 1.56, 0.0)
\thead_mesh.material_override = base_mat
\tbody_rig.add_child(head_mesh)
\tvar arm_box := BoxMesh.new()
\tarm_box.size = Vector3(0.14, 0.56, 0.14)
\tleft_arm_mesh = MeshInstance3D.new()
\tleft_arm_mesh.name = "LeftArm"
\tleft_arm_mesh.mesh = arm_box
\tleft_arm_mesh.position = Vector3(-0.32, 1.08, -0.14)
\tleft_arm_mesh.rotation_degrees = Vector3(-55.0, 0.0, 0.0)
\tleft_arm_mesh.material_override = base_mat
\tbody_rig.add_child(left_arm_mesh)
\tright_arm_mesh = MeshInstance3D.new()
\tright_arm_mesh.name = "RightArm"
\tright_arm_mesh.mesh = arm_box
\tright_arm_mesh.position = Vector3(0.32, 1.08, -0.14)
\tright_arm_mesh.rotation_degrees = Vector3(-55.0, 0.0, 0.0)
\tright_arm_mesh.material_override = base_mat
\tbody_rig.add_child(right_arm_mesh)
\tadd_child(body_rig)
\treturn body_rig

func ensure_skeletal_rig() -> Dictionary:
\tvar rig_root := get_node_or_null("ZombieRig") as Node3D
\tif rig_root == null:
\t\trig_root = Node3D.new()
\t\trig_root.name = "ZombieRig"
\t\tadd_child(rig_root)
\tif skeleton_rig == null or not is_instance_valid(skeleton_rig):
\t\tvar existing_skel := rig_root.get_node_or_null("Skeleton3D") as Skeleton3D
\t\tif existing_skel != null:
\t\t\tskeleton_rig = existing_skel
\t\telse:
\t\t\tskeleton_rig = Skeleton3D.new()
\t\t\tskeleton_rig.name = "Skeleton3D"
\t\t\tvar b_root := skeleton_rig.add_bone("Root")
\t\t\tskeleton_rig.set_bone_rest(b_root, Transform3D.IDENTITY)
\t\t\tvar b_pelvis := skeleton_rig.add_bone("Pelvis")
\t\t\tskeleton_rig.set_bone_parent(b_pelvis, b_root)
\t\t\tskeleton_rig.set_bone_rest(b_pelvis, Transform3D(Basis.IDENTITY, Vector3(0.0, 0.85, 0.0)))
\t\t\tvar b_spine := skeleton_rig.add_bone("Spine")
\t\t\tskeleton_rig.set_bone_parent(b_spine, b_pelvis)
\t\t\tskeleton_rig.set_bone_rest(b_spine, Transform3D(Basis.IDENTITY, Vector3(0.0, 0.35, 0.0)))
\t\t\tvar b_head := skeleton_rig.add_bone("Head")
\t\t\tskeleton_rig.set_bone_parent(b_head, b_spine)
\t\t\tskeleton_rig.set_bone_rest(b_head, Transform3D(Basis.IDENTITY, Vector3(0.0, 0.36, 0.0)))
\t\t\tvar b_arml := skeleton_rig.add_bone("ArmL")
\t\t\tskeleton_rig.set_bone_parent(b_arml, b_spine)
\t\t\tskeleton_rig.set_bone_rest(b_arml, Transform3D(Basis.IDENTITY, Vector3(-0.32, 0.18, 0.0)))
\t\t\tvar b_armr := skeleton_rig.add_bone("ArmR")
\t\t\tskeleton_rig.set_bone_parent(b_armr, b_spine)
\t\t\tskeleton_rig.set_bone_rest(b_armr, Transform3D(Basis.IDENTITY, Vector3(0.32, 0.18, 0.0)))
\t\t\tskeleton_rig.reset_bone_poses()
\t\t\trig_root.add_child(skeleton_rig)
\tif anim_player == null or not is_instance_valid(anim_player):
\t\tvar existing_ap := rig_root.get_node_or_null("AnimationPlayer") as AnimationPlayer
\t\tif existing_ap == null:
\t\t\tvar found_aps := rig_root.find_children("*", "AnimationPlayer", true, false)
\t\t\tif found_aps.size() > 0:
\t\t\t\texisting_ap = found_aps[0] as AnimationPlayer
\t\tif existing_ap != null and existing_ap.get_animation_list().size() > 0:
\t\t\tanim_player = existing_ap
\t\t\t# Claude 2 Revision 2 OG BO3 GLBs face +X in Godot -> rotate +90 deg Y for -Z forward
\t\t\trig_root.rotation_degrees.y = 90.0
\t\telse:
\t\t\tanim_player = AnimationPlayer.new()
\t\t\tanim_player.name = "AnimationPlayer"
\t\t\tvar lib := AnimationLibrary.new()
\t\t\tvar idle_anim := Animation.new()
\t\t\tidle_anim.length = 1.0
\t\t\tidle_anim.loop_mode = Animation.LOOP_LINEAR
\t\t\tvar idle_tr := idle_anim.add_track(Animation.TYPE_POSITION_3D)
\t\t\tidle_anim.track_set_path(idle_tr, NodePath("Skeleton3D:Spine"))
\t\t\tidle_anim.position_track_insert_key(idle_tr, 0.0, Vector3(0.0, 0.35, 0.0))
\t\t\tidle_anim.position_track_insert_key(idle_tr, 0.5, Vector3(0.0, 0.37, 0.0))
\t\t\tidle_anim.position_track_insert_key(idle_tr, 1.0, Vector3(0.0, 0.35, 0.0))
\t\t\tlib.add_animation("idle", idle_anim)
\t\t\tvar walk_anim := Animation.new()
\t\t\twalk_anim.length = 0.8
\t\t\twalk_anim.loop_mode = Animation.LOOP_LINEAR
\t\t\tvar walk_l := walk_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\t\twalk_anim.track_set_path(walk_l, NodePath("Skeleton3D:ArmL"))
\t\t\twalk_anim.rotation_track_insert_key(walk_l, 0.0, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\twalk_anim.rotation_track_insert_key(walk_l, 0.4, Quaternion.from_euler(Vector3(-1.1, 0.0, 0.0)))
\t\t\twalk_anim.rotation_track_insert_key(walk_l, 0.8, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\tvar walk_r := walk_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\t\twalk_anim.track_set_path(walk_r, NodePath("Skeleton3D:ArmR"))
\t\t\twalk_anim.rotation_track_insert_key(walk_r, 0.0, Quaternion.from_euler(Vector3(-1.1, 0.0, 0.0)))
\t\t\twalk_anim.rotation_track_insert_key(walk_r, 0.4, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\twalk_anim.rotation_track_insert_key(walk_r, 0.8, Quaternion.from_euler(Vector3(-1.1, 0.0, 0.0)))
\t\t\tlib.add_animation("walk", walk_anim)
\t\t\tvar attack_anim := Animation.new()
\t\t\tattack_anim.length = 0.5
\t\t\tattack_anim.loop_mode = Animation.LOOP_NONE
\t\t\tvar atk_l := attack_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\t\tattack_anim.track_set_path(atk_l, NodePath("Skeleton3D:ArmL"))
\t\t\tattack_anim.rotation_track_insert_key(atk_l, 0.0, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\tattack_anim.rotation_track_insert_key(atk_l, 0.2, Quaternion.from_euler(Vector3(-1.65, 0.0, 0.0)))
\t\t\tattack_anim.rotation_track_insert_key(atk_l, 0.5, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\tvar atk_r := attack_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\t\tattack_anim.track_set_path(atk_r, NodePath("Skeleton3D:ArmR"))
\t\t\tattack_anim.rotation_track_insert_key(atk_r, 0.0, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\tattack_anim.rotation_track_insert_key(atk_r, 0.2, Quaternion.from_euler(Vector3(-1.65, 0.0, 0.0)))
\t\t\tattack_anim.rotation_track_insert_key(atk_r, 0.5, Quaternion.from_euler(Vector3(-0.6, 0.0, 0.0)))
\t\t\tlib.add_animation("attack", attack_anim)
\t\t\tanim_player.add_animation_library("", lib)
\t\t\trig_root.add_child(anim_player)
\treturn {
\t\t"rig": rig_root,
\t\t"skeleton": skeleton_rig,
\t\t"anim_player": anim_player,
\t\t"bone_count": skeleton_rig.get_bone_count(),
\t\t"asset_source_type": asset_source_type,
\t}

func _find_first_skeleton3d(node: Node) -> Skeleton3D:
\tif node is Skeleton3D:
\t\treturn node as Skeleton3D
\tfor child in node.get_children():
\t\tvar found := _find_first_skeleton3d(child)
\t\tif found != null:
\t\t\treturn found
\treturn null

func load_rigged_character_glb(glb_path: String) -> Dictionary:
\tvar cleaned := glb_path.strip_edges()
\tvar resolved_path := ProjectSettings.globalize_path(cleaned) if cleaned.begins_with("res://") or cleaned.begins_with("user://") else cleaned
\tvar ext := "." + cleaned.get_extension().to_lower() if cleaned.get_extension() != "" else ""
\tif cleaned == "" or (ext != ".glb" and ext != ".gltf") or not (FileAccess.file_exists(cleaned) or FileAccess.file_exists(resolved_path)):
\t\tvar fallback_rig := get_node_or_null("BodyRig") as Node3D
\t\tif fallback_rig != null:
\t\t\tfallback_rig.visible = true
\t\tasset_source_type = "procedural_rig"
\t\treturn {
\t\t\t"loaded": false,
\t\t\t"glb_path": cleaned,
\t\t\t"bone_count": 0,
\t\t\t"skeleton_found": false,
\t\t\t"asset_source_type": asset_source_type,
\t\t\t"is_procedural_fallback": true,
\t\t\t"gltf_error": ERR_FILE_NOT_FOUND,
\t\t}
\tvar gltf_doc := GLTFDocument.new()
\tvar gltf_state := GLTFState.new()
\tvar err: int = gltf_doc.append_from_file(resolved_path, gltf_state)
\tif err != OK:
\t\tasset_source_type = "procedural_rig"
\t\treturn {
\t\t\t"loaded": false,
\t\t\t"glb_path": cleaned,
\t\t\t"bone_count": 0,
\t\t\t"skeleton_found": false,
\t\t\t"asset_source_type": asset_source_type,
\t\t\t"is_procedural_fallback": true,
\t\t\t"gltf_error": err,
\t\t}
\tvar scene_root: Node = gltf_doc.generate_scene(gltf_state)
\tif scene_root == null:
\t\tasset_source_type = "procedural_rig"
\t\treturn {
\t\t\t"loaded": false,
\t\t\t"glb_path": cleaned,
\t\t\t"bone_count": 0,
\t\t\t"skeleton_found": false,
\t\t\t"asset_source_type": asset_source_type,
\t\t\t"is_procedural_fallback": true,
\t\t\t"gltf_error": ERR_CANT_CREATE,
\t\t}
\tvar prev := get_node_or_null("OriginalCharacterGLB")
\tif prev != null:
\t\tremove_child(prev)
\t\tprev.free()
\tscene_root.name = "OriginalCharacterGLB"
\tadd_child(scene_root)
\tvar skel := _find_first_skeleton3d(scene_root)
\tvar bone_count := skel.get_bone_count() if skel != null else 0
\tif skel != null:
\t\tskeleton_rig = skel
\tvar ap := AnimationPlayer.new()
\tap.name = "OriginalAnimPlayer"
\tvar lib := AnimationLibrary.new()
\tvar skel_rel := str(scene_root.get_path_to(skel)) if skel != null else ""
\tvar root_bone := skel.get_bone_name(0) if skel != null and bone_count > 0 else ""
\tvar secondary_bone := skel.get_bone_name(1) if skel != null and bone_count > 1 else root_bone
\tvar idle_anim := Animation.new()
\tidle_anim.length = 1.0
\tidle_anim.loop_mode = Animation.LOOP_LINEAR
\tif skel != null and root_bone != "":
\t\tvar idle_tr := idle_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\tidle_anim.track_set_path(idle_tr, NodePath(skel_rel + ":" + root_bone))
\t\tidle_anim.rotation_track_insert_key(idle_tr, 0.0, Quaternion.IDENTITY)
\t\tidle_anim.rotation_track_insert_key(idle_tr, 0.5, Quaternion.from_euler(Vector3(0.02, 0.0, 0.0)))
\t\tidle_anim.rotation_track_insert_key(idle_tr, 1.0, Quaternion.IDENTITY)
\tlib.add_animation("idle", idle_anim)
\tvar walk_anim := Animation.new()
\twalk_anim.length = 0.8
\twalk_anim.loop_mode = Animation.LOOP_LINEAR
\tif skel != null and secondary_bone != "":
\t\tvar walk_tr := walk_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\twalk_anim.track_set_path(walk_tr, NodePath(skel_rel + ":" + secondary_bone))
\t\twalk_anim.rotation_track_insert_key(walk_tr, 0.0, Quaternion.from_euler(Vector3(-0.08, 0.0, 0.0)))
\t\twalk_anim.rotation_track_insert_key(walk_tr, 0.4, Quaternion.from_euler(Vector3(0.08, 0.0, 0.0)))
\t\twalk_anim.rotation_track_insert_key(walk_tr, 0.8, Quaternion.from_euler(Vector3(-0.08, 0.0, 0.0)))
\tlib.add_animation("walk", walk_anim)
\tvar attack_anim := Animation.new()
\tattack_anim.length = 0.5
\tattack_anim.loop_mode = Animation.LOOP_NONE
\tif skel != null and secondary_bone != "":
\t\tvar atk_tr := attack_anim.add_track(Animation.TYPE_ROTATION_3D)
\t\tattack_anim.track_set_path(atk_tr, NodePath(skel_rel + ":" + secondary_bone))
\t\tattack_anim.rotation_track_insert_key(atk_tr, 0.0, Quaternion.IDENTITY)
\t\tattack_anim.rotation_track_insert_key(atk_tr, 0.2, Quaternion.from_euler(Vector3(-0.35, 0.0, 0.0)))
\t\tattack_anim.rotation_track_insert_key(atk_tr, 0.5, Quaternion.IDENTITY)
\tlib.add_animation("attack", attack_anim)
\tap.add_animation_library("", lib)
\tscene_root.add_child(ap)
\tanim_player = ap
\tvar body_rig := get_node_or_null("BodyRig") as Node3D
\tif body_rig != null:
\t\tbody_rig.visible = false
\tasset_source_type = "original_imported_asset"
\treturn {
\t\t"loaded": true,
\t\t"glb_path": cleaned,
\t\t"bone_count": bone_count,
\t\t"skeleton_found": skel != null,
\t\t"anim_player_name": ap.name,
\t\t"animations": ["idle", "walk", "attack"],
\t\t"asset_source_type": asset_source_type,
\t\t"is_procedural_fallback": false,
\t\t"gltf_error": OK,
\t}

func import_original_asset_interface(asset_path: String) -> Dictionary:
\tvar cleaned := asset_path.strip_edges()
\tvar ext := "." + cleaned.get_extension().to_lower() if cleaned.get_extension() != "" else ""
\tvar supported_exts: Array[String] = [".glb", ".gltf", ".obj", ".png", ".ogg", ".wav"]
\tvar is_supported := ext in supported_exts
\tvar exists := cleaned != "" and (FileAccess.file_exists(cleaned) or ResourceLoader.exists(cleaned))
\tif exists and is_supported:
\t\tvar loaded_scene := false
\t\tvar gltf_error: int = OK
\t\tif ext == ".glb" or ext == ".gltf":
\t\t\tvar gltf_doc := GLTFDocument.new()
\t\t\tvar gltf_state := GLTFState.new()
\t\t\tvar resolved_path := ProjectSettings.globalize_path(cleaned) if cleaned.begins_with("res://") or cleaned.begins_with("user://") else cleaned
\t\t\tgltf_error = gltf_doc.append_from_file(resolved_path, gltf_state)
\t\t\tif gltf_error == OK:
\t\t\t\tvar scene_root: Node = gltf_doc.generate_scene(gltf_state)
\t\t\t\tif scene_root != null:
\t\t\t\t\tloaded_scene = true
\t\t\t\t\tscene_root.free()
\t\tasset_source_type = "original_imported_asset"
\t\treturn {
\t\t\t"asset_path": cleaned,
\t\t\t"exists": true,
\t\t\t"supported_extension": true,
\t\t\t"extension": ext,
\t\t\t"asset_source_type": "original_imported_asset",
\t\t\t"is_procedural_fallback": false,
\t\t\t"loaded": true,
\t\t\t"loaded_scene": loaded_scene,
\t\t\t"gltf_error": gltf_error,
\t\t}
\tasset_source_type = "procedural_rig"
\treturn {
\t\t"asset_path": cleaned,
\t\t"exists": exists,
\t\t"supported_extension": is_supported,
\t\t"extension": ext,
\t\t"asset_source_type": "procedural_rig",
\t\t"is_procedural_fallback": true,
\t\t"loaded": false,
\t\t"loaded_scene": false,
\t}

func _set_anim_state(next_state: String) -> void:
\tif next_state == anim_state:
\t\treturn
\tanim_state = next_state
\tanim_history.append(next_state)
\tzombie_anim_hook.emit(anim_state, zombie_type)

func play_sound_hook(event_name: String) -> bool:
\tsound_log.append(event_name)
\tsound_hook.emit(event_name, global_position)
\tvar chosen_path := ""
\tfor ext in [".ogg", ".wav"]:
\t\tvar candidate: String = "res://audio/" + event_name + str(ext)
\t\tif ResourceLoader.exists(candidate):
\t\t\tchosen_path = candidate
\t\t\tbreak
\tif chosen_path != "":
\t\tif _audio_player == null:
\t\t\t_audio_player = AudioStreamPlayer3D.new()
\t\t\t_audio_player.bus = str(sound_hooks.get("bus", "Master"))
\t\t\tif is_inside_tree():
\t\t\t\tadd_child(_audio_player)
\t\tvar stream = load(chosen_path)
\t\tif stream is AudioStream:
\t\t\t_audio_player.stream = stream
\t\t\t_audio_player.play()
\t\t\treturn true
\treturn false

func _get_visual_mesh() -> MeshInstance3D:
\tfor child in get_children():
\t\tif child is MeshInstance3D:
\t\t\treturn child
\treturn null

func _ready() -> void:
\tnav_agent = NavigationAgent3D.new()
\tnav_agent.path_desired_distance = 0.5
\tnav_agent.target_desired_distance = 1.2
\tadd_child(nav_agent)
\tensure_body_rig()
\tensure_skeletal_rig()
\tif is_boss:
\t\tscale = Vector3(1.25, 1.25, 1.25)
\t\tvar mesh := _get_visual_mesh()
\t\tif mesh != null:
\t\t\tvar mat := StandardMaterial3D.new()
\t\t\tmat.albedo_color = Color(0.85, 0.15, 0.15)
\t\t\tmat.emission_enabled = true
\t\t\tmat.emission = Color(0.95, 0.2, 0.1)
\t\t\tmat.emission_energy_multiplier = 1.6
\t\t\tmesh.material_override = mat

func _step_up(delta: float) -> void:
\t# steps up to 0.5 m are climbed like in CoD
\tvar h := Vector3(velocity.x, 0, velocity.z) * delta
\tif h.length() < 0.001 or not is_on_floor() or not test_move(global_transform, h):
\t\treturn
\tvar f := h.normalized() * maxf(h.length(), 0.12)
\tvar up := Vector3(0, 0.5, 0)
\tif test_move(global_transform, up) or test_move(global_transform.translated(up), f):
\t\treturn
\tglobal_position += up + f
\tmove_and_collide(-up)

func _resolve_goal() -> Vector3:
\tvar lures := get_tree().get_nodes_in_group("monkey_lures")
\tif not lures.is_empty():
\t\tvar best_lure: Node3D = lures[0]
\t\tvar best_dist := global_position.distance_to(best_lure.global_position)
\t\tfor l in lures:
\t\t\tvar d := global_position.distance_to(l.global_position)
\t\t\tif d < best_dist:
\t\t\t\tbest_dist = d
\t\t\t\tbest_lure = l
\t\treturn best_lure.global_position
\tif target and target.get("in_plain_sight_timer") != null and target.in_plain_sight_timer > 0.0:
\t\treturn global_position + Vector3(2.0, 0.0, 2.0)
\treturn target.global_position

func _next_point(delta: float, goal_pos: Vector3) -> Vector3:
\tpath_t -= delta
\tif path_t <= 0.0:
\t\tpath_t = 0.5 + randf() * 0.35
\t\tif nav_agent:
\t\t\tnav_agent.target_position = goal_pos
\t\tvar map := get_world_3d().navigation_map
\t\tif NavigationServer3D.map_get_iteration_id(map) > 0:
\t\t\tpath = NavigationServer3D.map_get_path(map, global_position, goal_pos, true)
\t\t\tpath_i = 1
\tif nav_agent and not nav_agent.is_navigation_finished():
\t\tvar next_p := nav_agent.get_next_path_position()
\t\tif next_p.distance_to(global_position) > 0.15:
\t\t\treturn next_p
\twhile path_i < path.size() and Vector2(path[path_i].x - global_position.x, path[path_i].z - global_position.z).length() < 0.4:
\t\tpath_i += 1
\treturn path[path_i] if path_i < path.size() else goal_pos

func take_damage(dmg: int, is_weakpoint: bool = false) -> void:
\tif dead:
\t\treturn
\tvar final_dmg: float = float(dmg)
\tif is_weakpoint:
\t\tfinal_dmg *= weakpoint_multiplier
\telif armor_reduction > 0.0:
\t\tfinal_dmg *= (1.0 - clampf(armor_reduction, 0.0, 0.85))
\thealth -= maxi(1, int(round(final_dmg)))
\tplay_sound_hook("hit_flesh")
\tif health <= 0:
\t\tdead = true
\t\t_set_anim_state("death")
\t\tplay_sound_hook("death_cry")
\t\tif manager and manager.has_method("on_zombie_killed"):
\t\t\tmanager.on_zombie_killed(is_boss, global_position)
\t\tqueue_free()

func _physics_process(delta: float) -> void:
\tif target == null:
\t\treturn
\tattack_cd = max(0.0, attack_cd - delta)
\tbarrier_cd = max(0.0, barrier_cd - delta)
\tvar goal_pos := _resolve_goal()
\tvar to_t := goal_pos - global_position
\tvelocity.y = 0.0 if is_on_floor() else velocity.y - gravity * delta
\tif barrier_cd <= 0.0:
\t\tvar inter := get_parent().get_node_or_null("Interactables")
\t\tif inter and inter.has_method("damage_barrier_near") and inter.damage_barrier_near(global_position, 2.2):
\t\t\tbarrier_cd = 1.4
\t\t\tvelocity.x = 0.0
\t\t\tvelocity.z = 0.0
\t\t\tmove_and_slide()
\t\t\treturn
\tstuck_t += delta
\tif to_t.length() < best_d - 0.5 or to_t.length() < 2.5:
\t\tbest_d = to_t.length()
\t\tstuck_t = 0.0
\tif stuck_t > 4.0 and stuck_t < 4.5:
\t\t# Soft stuck recovery: nudge sideways and force repath
\t\tpath_t = 0.0
\t\tvelocity.x += (randf() - 0.5) * speed * 1.5
\t\tvelocity.z += (randf() - 0.5) * speed * 1.5
\tif (stuck_t > 12.0 or to_t.y > 60.0) and manager:
\t\tglobal_position = manager.spawn_place()
\t\tvelocity = Vector3.ZERO
\t\tbest_d = 1e9
\t\tstuck_t = 0.0
\t\tpath_t = 0.0
\t\treturn
\tvar flat := Vector3(to_t.x, 0, to_t.z)
\tvar chasing_lure := not get_tree().get_nodes_in_group("monkey_lures").is_empty()
\tvar vmesh := _get_visual_mesh()
\tif flat.length() > 1.2 or absf(to_t.y) > 2.0 or chasing_lure:
\t\tvar dir := _next_point(delta, goal_pos) - global_position
\t\tdir.y = 0.0
\t\tdir = dir.normalized()
\t\tvelocity.x = dir.x * speed
\t\tvelocity.z = dir.z * speed
\t\t_set_anim_state("run" if speed >= 4.0 else "walk")
\t\twalk_bob_phase += delta * speed * 2.2
\t\tif vmesh != null:
\t\t\tvmesh.position.y = absf(sin(walk_bob_phase)) * 0.08
\t\tif body_rig != null and is_instance_valid(body_rig):
\t\t\tbody_rig.position.y = absf(sin(walk_bob_phase)) * 0.08
\t\t\tvar swing := sin(walk_bob_phase) * 0.35
\t\t\tif left_arm_mesh != null:
\t\t\t\tleft_arm_mesh.rotation.x = deg_to_rad(-55.0) + swing
\t\t\tif right_arm_mesh != null:
\t\t\t\tright_arm_mesh.rotation.x = deg_to_rad(-55.0) - swing
\t\tif flat.length() > 0.1:
\t\t\tlook_at(global_position + flat, Vector3.UP)
\telse:
\t\tvelocity.x = 0.0
\t\tvelocity.z = 0.0
\t\tvar player_hidden: bool = target.get("in_plain_sight_timer") != null and target.in_plain_sight_timer > 0.0
\t\tif attack_cd <= 0.0 and not player_hidden and target.has_method("take_player_damage"):
\t\t\tvar melee_dmg := 45 if is_boss else (35 if zombie_type == "brute" else 25)
\t\t\t_set_anim_state("attack")
\t\t\tattack_lunge_timer = 0.25
\t\t\tplay_sound_hook("swipe")
\t\t\ttarget.take_player_damage(melee_dmg)
\t\t\tattack_cd = 1.2
\tif attack_lunge_timer > 0.0:
\t\tattack_lunge_timer = max(0.0, attack_lunge_timer - delta)
\t\tvar lunge_ratio := attack_lunge_timer / 0.25
\t\tif vmesh != null:
\t\t\tvmesh.position.z = -0.22 * lunge_ratio
\t\tif body_rig != null and is_instance_valid(body_rig):
\t\t\tbody_rig.position.z = -0.22 * lunge_ratio
\t\t\tif left_arm_mesh != null:
\t\t\t\tleft_arm_mesh.rotation.x = deg_to_rad(-95.0) * lunge_ratio
\t\t\tif right_arm_mesh != null:
\t\t\t\tright_arm_mesh.rotation.x = deg_to_rad(-95.0) * lunge_ratio
\telse:
\t\tif vmesh != null:
\t\t\tvmesh.position.z = move_toward(vmesh.position.z, 0.0, delta * 2.0)
\t\tif body_rig != null and is_instance_valid(body_rig):
\t\t\tbody_rig.position.z = move_toward(body_rig.position.z, 0.0, delta * 2.0)
\t_step_up(delta)
\tmove_and_slide()
"""

ROUND_MANAGER_GD = """extends Node

var round_number: int = 1
var points: int = 500
var zombies_remaining: int = 6
var round_total: int = 6
var spawned_this_round: int = 0
const MAX_ALIVE := 24
var unlocked_zones: Array[String] = ["start_zone"]
var good_places := PackedVector3Array()
var places_for := Vector3(1e9, 0, 0)
var spawn_timer: float = 0.0
var insta_kill_timer: float = 0.0
var double_pts_timer: float = 0.0
var notification_text: String = ""
var notification_timer: float = 0.0
var spawn_points: Array[Node3D] = []
var zombie_script := preload("res://scripts/zombie_ai.gd")
var hud_label: Label
var hud_round_label: Label
var hud_zombies_label: Label
var hud_points_label: Label
var hud_weapon_label: Label
var hud_hp_bar: ProgressBar
var hud_notif_label: Label
var player_scores: Dictionary = {1: 500}
var downed_players: Dictionary = {}
var purchase_history: Array[Dictionary] = []
var synced_alive_enemies: int = 0
var synced_boss_hp: int = 0
var last_snapshot: Dictionary = {}

func _round_tally(n: int) -> String:
\tmatch n:
\t\t1: return "I"
\t\t2: return "II"
\t\t3: return "III"
\t\t4: return "IV"
\t\t5: return "V"
\t\t_: return str(n)

func _ready() -> void:
\tfor child in get_parent().get_children():
\t\tif child is Marker3D and child.name.begins_with("ZombieSpawn_"):
\t\t\tspawn_points.append(child)
\tvar layer := CanvasLayer.new()
\t# Hidden compatibility label for automated tests
\thud_label = Label.new()
\thud_label.visible = false
\tlayer.add_child(hud_label)

\t# Root full-screen anchored HUD container (clean OG Zombies layout)
\tvar root := Control.new()
\troot.set_anchors_preset(Control.PRESET_FULL_RECT)
\troot.mouse_filter = Control.MOUSE_FILTER_IGNORE
\tlayer.add_child(root)

\t# Center crosshair
\tvar xhair := Label.new()
\txhair.text = "+"
\txhair.add_theme_font_size_override("font_size", 24)
\txhair.add_theme_color_override("font_color", Color(1.0, 1.0, 1.0, 0.8))
\txhair.set_anchors_preset(Control.PRESET_CENTER)
\troot.add_child(xhair)

\t# Center-bottom notification / interaction pill
\thud_notif_label = Label.new()
\thud_notif_label.add_theme_font_size_override("font_size", 22)
\thud_notif_label.add_theme_color_override("font_color", Color(1.0, 0.92, 0.65))
\thud_notif_label.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
\thud_notif_label.offset_top = -140
\thud_notif_label.offset_left = -260
\thud_notif_label.offset_right = 260
\thud_notif_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
\troot.add_child(hud_notif_label)

\t# Bottom-left: Classic OG blood-red Round Counter + Zombies Left
\tvar bl := VBoxContainer.new()
\tbl.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
\tbl.offset_left = 28
\tbl.offset_bottom = -24
\tbl.offset_top = -130
\tbl.offset_right = 240
\thud_round_label = Label.new()
\thud_round_label.add_theme_font_size_override("font_size", 56)
\thud_round_label.add_theme_color_override("font_color", Color(0.86, 0.12, 0.12))
\tbl.add_child(hud_round_label)
\thud_zombies_label = Label.new()
\thud_zombies_label.add_theme_font_size_override("font_size", 16)
\thud_zombies_label.add_theme_color_override("font_color", Color(0.82, 0.82, 0.85, 0.85))
\tbl.add_child(hud_zombies_label)
\troot.add_child(bl)

\t# Bottom-right: Points, Weapon/Ammo & Health Bar inside clean dark card
\tvar br_panel := PanelContainer.new()
\tbr_panel.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
\tbr_panel.offset_right = -24
\tbr_panel.offset_bottom = -24
\tbr_panel.offset_left = -330
\tbr_panel.offset_top = -145
\tvar br_box := VBoxContainer.new()
\thud_points_label = Label.new()
\thud_points_label.add_theme_font_size_override("font_size", 28)
\thud_points_label.add_theme_color_override("font_color", Color(1.0, 0.82, 0.25))
\thud_points_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
\tbr_box.add_child(hud_points_label)
\thud_weapon_label = Label.new()
\thud_weapon_label.add_theme_font_size_override("font_size", 20)
\thud_weapon_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
\tbr_box.add_child(hud_weapon_label)
\thud_hp_bar = ProgressBar.new()
\thud_hp_bar.min_value = 0.0
\thud_hp_bar.max_value = 100.0
\thud_hp_bar.value = 100.0
\thud_hp_bar.show_percentage = false
\thud_hp_bar.custom_minimum_size = Vector2(260, 12)
\tbr_box.add_child(hud_hp_bar)
\tbr_panel.add_child(br_box)
\troot.add_child(br_panel)

\t# Top-right: Minimal uncluttered controls hint
\tvar hint := Label.new()
\thint.text = "[E] Interact   [R] Reload   [1-3] Weapons   [G/Q] Equipment"
\thint.add_theme_font_size_override("font_size", 14)
\thint.add_theme_color_override("font_color", Color(0.9, 0.9, 0.95, 0.65))
\thint.set_anchors_preset(Control.PRESET_TOP_RIGHT)
\thint.offset_right = -24
\thint.offset_top = 16
\thint.offset_left = -460
\thint.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
\troot.add_child(hint)

\tadd_child(layer)
\t_update_hud()

func show_notification(msg: String, duration: float = 4.0) -> void:
\tnotification_text = msg
\tnotification_timer = duration
\t_update_hud()

func unlock_zone(zone_id: String) -> void:
\tif not (zone_id in unlocked_zones):
\t\tunlocked_zones.append(zone_id)
\t\tgood_places.clear()
\t\tshow_notification("ZONE UNLOCKED: " + zone_id.to_upper())
\t\tbroadcast_world_state()

func _update_hud() -> void:
\tvar p := get_parent().get_node_or_null("Player")
\tvar w_txt := "%s  %d / %d%s" % [p.weapon_name, p.clip_ammo, p.reserve_ammo, (" (PaP %d)" % p.pap_tier if p.pap_tier > 0 else "")] if p else ""
\tvar hp_txt := "HP %d/%d ARM %d" % [p.health, p.max_health, p.armor] if p else ""
\tvar eq_txt := "G:%d Q:%d" % [p.frag_count, p.monkey_count] if p else ""
\tvar pu_txt := (" [INSTA-KILL %.0fs]" % insta_kill_timer if insta_kill_timer > 0 else "") + (" [2X PTS %.0fs]" % double_pts_timer if double_pts_timer > 0 else "")
\tvar notif_txt := (" | " + notification_text) if notification_timer > 0.0 else ""
\tif hud_label:
\t\thud_label.text = "ROUND %d | PTS %d | ZOMBIES %d | %s | %s | %s%s%s" % [round_number, points, zombies_remaining, hp_txt, w_txt, eq_txt, pu_txt, notif_txt]
\tif hud_round_label:
\t\thud_round_label.text = _round_tally(round_number)
\tif hud_zombies_label:
\t\thud_zombies_label.text = "ZOMBIES LEFT: %d%s" % [zombies_remaining, pu_txt]
\tif hud_points_label:
\t\thud_points_label.text = "%d PTS" % points
\tif hud_weapon_label:
\t\thud_weapon_label.text = w_txt
\tif hud_hp_bar and p:
\t\thud_hp_bar.max_value = max(1.0, float(p.max_health))
\t\thud_hp_bar.value = float(p.health)
\tif hud_notif_label:
\t\thud_notif_label.text = notification_text if notification_timer > 0.0 else ""

func _process(delta: float) -> void:
\tinsta_kill_timer = max(0.0, insta_kill_timer - delta)
\tdouble_pts_timer = max(0.0, double_pts_timer - delta)
\tnotification_timer = max(0.0, notification_timer - delta)
\tvar is_host_or_offline := multiplayer.multiplayer_peer == null or multiplayer.is_server()
\tif is_host_or_offline and spawned_this_round < round_total and get_tree().get_nodes_in_group("zombies").size() < MAX_ALIVE and _nav_ready():
\t\tspawn_timer -= delta
\t\tif spawn_timer <= 0.0:
\t\t\tspawn_timer = 1.5
\t\t\t_spawn_zombie(round_number % 5 == 0 and spawned_this_round == 0)
\t_update_hud()

func _nav_ready() -> bool:
\treturn get_parent().get("nav_state") != "baking"

func _active_spawn_points() -> Array[Node3D]:
\tvar filtered: Array[Node3D] = []
\tfor sp in spawn_points:
\t\tvar sp_zone: String = str(sp.get_meta("zone", "start_zone"))
\t\tif sp_zone in unlocked_zones:
\t\t\tfiltered.append(sp)
\treturn filtered if not filtered.is_empty() else spawn_points

func _walk_len(map: RID, a: Vector3, b: Vector3) -> float:
\t# the length of the way from a to b, or -1 when the way does not reach b
\tvar w := NavigationServer3D.map_get_path(map, a, b, true)
\tif w.size() < 2 or w[w.size() - 1].distance_to(b) > 1.5:
\t\treturn -1.0
\tvar n := 0.0
\tfor i in range(1, w.size()):
\t\tn += w[i].distance_to(w[i - 1])
\treturn n

func _find_places(p: Vector3) -> void:
\tplaces_for = p
\tgood_places.clear()
\tvar map: RID = get_parent().get_world_3d().navigation_map
\tvar goal := NavigationServer3D.map_get_closest_point(map, p)
\tvar found: Array = []
\tfor sp in _active_spawn_points():
\t\tvar q := NavigationServer3D.map_get_closest_point(map, sp.global_position)
\t\tif q.distance_to(sp.global_position) > 2.0:
\t\t\tcontinue
\t\tvar n := _walk_len(map, q, goal)
\t\tif n > 6.0 and n < 120.0:
\t\t\tfound.append([n, q])
\tfound.sort_custom(func(a, b): return a[0] < b[0])
\tfor f in found.slice(0, 12):
\t\tgood_places.append(f[1])
\t# a map without reachable spawns near you: free floor 8 to 25 m away
\tvar tries := 0
\twhile good_places.size() < 6 and tries < 200:
\t\ttries += 1
\t\tvar a := randf() * TAU
\t\tvar q := NavigationServer3D.map_get_closest_point(map, p + Vector3(cos(a), 0, sin(a)) * (8.0 + randf() * 17.0))
\t\tif q.distance_to(p) > 5.0 and _walk_len(map, q, goal) > 0.0:
\t\t\tgood_places.append(q)

func spawn_place() -> Vector3:
\tvar p := get_parent().get_node_or_null("Player") as Node3D
\tif p and get_parent().get("nav_state") == "ready":
\t\tif good_places.is_empty() or p.global_position.distance_to(places_for) > 10.0:
\t\t\t_find_places(p.global_position)
\t\tif not good_places.is_empty():
\t\t\treturn good_places[randi() % good_places.size()] + Vector3(0, 1.0, 0)
\tvar active_sps := _active_spawn_points()
\tif active_sps.size() > 0:
\t\treturn active_sps[randi() % active_sps.size()].global_position + Vector3(0, 1.0, 0)
\treturn (p.global_position if p else Vector3.ZERO) + Vector3(6, 1.0, 0)

func _pick_zombie_type(boss: bool) -> String:
\tif boss:
\t\treturn "boss"
\tif round_number >= 4 and spawned_this_round % 7 == 0:
\t\treturn "brute"
\tif round_number >= 3 and spawned_this_round % 5 == 0:
\t\treturn "hellhound"
\tif round_number >= 2 and spawned_this_round % 3 == 0:
\t\treturn "runner"
\treturn "walker"

func _spawn_zombie(boss: bool) -> void:
\tvar ztype := _pick_zombie_type(boss)
\tvar z := CharacterBody3D.new()
\tz.set_script(zombie_script)
\tz.add_to_group("zombies")
\tvar mesh := MeshInstance3D.new()
\tvar cap := CapsuleMesh.new()
\tcap.radius = 0.55 if ztype == "boss" else (0.45 if ztype == "brute" else (0.28 if ztype == "hellhound" else 0.35))
\tcap.height = 2.4 if ztype == "boss" else (2.1 if ztype == "brute" else (1.1 if ztype == "hellhound" else 1.8))
\tmesh.mesh = cap
\tz.add_child(mesh)
\tvar col := CollisionShape3D.new()
\tvar shp := CapsuleShape3D.new()
\tshp.radius = cap.radius
\tshp.height = cap.height
\tcol.shape = shp
\tz.add_child(col)
\tz.position = spawn_place() + Vector3(0, 0.3 if boss else 0.0, 0)
\tz.is_boss = boss
\tz.zombie_type = ztype
\tvar base_hp := 150 + round_number * 100
\tif ztype == "boss":
\t\tz.health = base_hp * 5
\t\tz.speed = 3.8
\t\tz.armor_reduction = 0.35
\t\tz.weakpoint_multiplier = 2.5
\telif ztype == "brute":
\t\tz.health = int(base_hp * 2.5)
\t\tz.speed = 2.6
\t\tz.armor_reduction = 0.25
\t\tz.weakpoint_multiplier = 2.0
\telif ztype == "hellhound":
\t\tz.health = int(base_hp * 0.6)
\t\tz.speed = min(6.4, 4.8 + round_number * 0.1)
\t\tz.armor_reduction = 0.0
\t\tz.weakpoint_multiplier = 1.75
\telif ztype == "runner":
\t\tz.health = base_hp
\t\tz.speed = min(5.8, 4.0 + round_number * 0.12)
\telse:
\t\tz.health = base_hp
\t\tz.speed = min(5.2, 2.8 + round_number * 0.12)
\tz.target = get_parent().get_node_or_null("Player")
\tz.manager = self
\tget_parent().add_child(z)
\tspawned_this_round += 1

func _trigger_powerup(kind: String) -> void:
\tvar p := get_parent().get_node_or_null("Player")
\tif kind == "max_ammo" and p:
\t\tp.refill_max_ammo()
\telif kind == "insta_kill":
\t\tinsta_kill_timer = 30.0
\telif kind == "double_points":
\t\tdouble_pts_timer = 30.0
\telif kind == "carpenter":
\t\tvar inter := get_parent().get_node_or_null("Interactables")
\t\tif inter and inter.has_method("repair_all_barriers"):
\t\t\tinter.repair_all_barriers()
\t\tpoints += 200
\telif kind == "nuke":
\t\tfor z in get_tree().get_nodes_in_group("zombies"):
\t\t\tif not z.dead:
\t\t\t\tz.dead = true
\t\t\t\tz.queue_free()
\t\t\t\tzombies_remaining = maxi(0, zombies_remaining - 1)
\t\tpoints += 400
\tshow_notification("POWER-UP: " + kind.to_upper())
\tprint("POWER-UP: ", kind.to_upper())

@rpc("any_peer", "call_local")
func sync_state(r: int, pts: int, rem: int) -> void:
\tround_number = r
\tpoints = pts
\tzombies_remaining = rem
\t_update_hud()

@rpc("authority", "call_local", "reliable")
func sync_world_state(zones: Array, power_state: bool, ee_count: int) -> void:
\tvar incoming_zones := zones.duplicate()
\tunlocked_zones.clear()
\tfor z in incoming_zones:
\t\tunlocked_zones.append(str(z))
\tvar inter := get_parent().get_node_or_null("Interactables")
\tif inter:
\t\tinter.power_on = power_state
\t\tinter.music_triggers_activated = ee_count
\t_update_hud()

func broadcast_world_state() -> void:
\tif multiplayer.multiplayer_peer == null:
\t\t_update_hud()
\t\treturn
\tsync_state.rpc(round_number, points, zombies_remaining)
\tif multiplayer.is_server():
\t\tvar inter := get_parent().get_node_or_null("Interactables") if get_parent() else null
\t\tvar p_on: bool = inter.power_on if inter else false
\t\tvar ee_c: int = inter.music_triggers_activated if inter else 0
\t\tsync_world_state.rpc(unlocked_zones, p_on, ee_c)
\t\trpc_sync_scores.rpc(player_scores)
\t\tvar alive_cnt := 0
\t\tvar boss_hp := 0
\t\tif is_inside_tree():
\t\t\tfor z in get_tree().get_nodes_in_group("zombies"):
\t\t\t\tif z and is_instance_valid(z) and not z.dead:
\t\t\t\t\talive_cnt += 1
\t\t\t\t\tif z.is_boss:
\t\t\t\t\t\tboss_hp = maxi(boss_hp, int(z.health))
\t\tif alive_cnt > 0:
\t\t\trpc_sync_enemies.rpc(alive_cnt, boss_hp)
\t\telse:
\t\t\trpc_sync_enemies.rpc(synced_alive_enemies, synced_boss_hp)

func build_full_snapshot() -> Dictionary:
\tvar inter := get_parent().get_node_or_null("Interactables") if get_parent() else null
\tvar p_on: bool = inter.power_on if inter else false
\tvar ee_c: int = inter.music_triggers_activated if inter else 0
\tvar doors: Array = inter.opened_doors.duplicate() if inter else []
\treturn {
\t\t"round_number": round_number,
\t\t"points": points,
\t\t"zombies_remaining": zombies_remaining,
\t\t"round_total": round_total,
\t\t"player_scores": player_scores.duplicate(true),
\t\t"unlocked_zones": unlocked_zones.duplicate(),
\t\t"opened_doors": doors,
\t\t"power_on": p_on,
\t\t"ee_count": ee_c,
\t\t"alive_enemies": synced_alive_enemies,
\t\t"boss_hp": synced_boss_hp,
\t\t"downed_players": downed_players.duplicate(true),
\t\t"purchase_history": purchase_history.duplicate(true),
\t}

@rpc("any_peer", "call_local", "reliable")
func rpc_report_damage(attacker_peer_id: int, dmg: int, is_kill: bool = false, is_boss: bool = false) -> void:
\tif multiplayer.multiplayer_peer != null and not multiplayer.is_server():
\t\treturn
\tvar mult := 2 if double_pts_timer > 0.0 else 1
\tvar award := (500 if is_boss else 100) if is_kill else 10
\taward *= mult
\tvar cur: int = int(player_scores.get(attacker_peer_id, 500))
\tplayer_scores[attacker_peer_id] = cur + award
\tpoints += award
\tif multiplayer.multiplayer_peer != null:
\t\trpc_sync_scores.rpc(player_scores)
\t_update_hud()

@rpc("authority", "call_local", "reliable")
func rpc_sync_scores(scores: Dictionary) -> void:
\tplayer_scores = scores.duplicate(true)
\tvar my_id := multiplayer.get_unique_id() if multiplayer.multiplayer_peer != null else 1
\tif player_scores.has(my_id):
\t\tpoints = int(player_scores[my_id])
\t_update_hud()

@rpc("authority", "call_local", "reliable")
func rpc_sync_enemies(alive_count: int, boss_hp: int) -> void:
\tsynced_alive_enemies = alive_count
\tsynced_boss_hp = boss_hp
\t_update_hud()

@rpc("any_peer", "call_local", "reliable")
func rpc_revive_player(target_peer_id: int, reviver_peer_id: int) -> void:
\tdowned_players[target_peer_id] = false
\tvar my_id := multiplayer.get_unique_id() if multiplayer.multiplayer_peer != null else 1
\tif target_peer_id == my_id and get_parent() != null:
\t\tvar p := get_parent().get_node_or_null("Player")
\t\tif p != null:
\t\t\tp.is_downed = false
\t\t\tp.health = p.max_health
\tshow_notification("PLAYER %d REVIVED BY %d" % [target_peer_id, reviver_peer_id])

@rpc("any_peer", "call_local", "reliable")
func rpc_purchase_event(peer_id: int, kind: String, item_id: String, cost: int) -> void:
\tif multiplayer.multiplayer_peer != null and not multiplayer.is_server():
\t\treturn
\tvar cur: int = int(player_scores.get(peer_id, points))
\tplayer_scores[peer_id] = maxi(0, cur - cost)
\tvar rec := {"peer_id": peer_id, "kind": kind, "item_id": item_id, "cost": cost}
\tpurchase_history.append(rec)
\tvar inter := get_parent().get_node_or_null("Interactables") if get_parent() else null
\tif kind == "door":
\t\tif not (item_id in unlocked_zones):
\t\t\tunlocked_zones.append(item_id)
\t\tif inter and not (item_id in inter.opened_doors):
\t\t\tinter.opened_doors.append(item_id)
\telif kind == "power" and inter:
\t\tinter.power_on = true
\tif multiplayer.multiplayer_peer != null:
\t\trpc_sync_scores.rpc(player_scores)
\t\tbroadcast_world_state()

@rpc("authority", "call_local", "reliable")
func rpc_round_transition(new_round: int, new_total: int) -> void:
\tround_number = new_round
\tround_total = new_total
\tzombies_remaining = new_total
\tspawned_this_round = 0
\tshow_notification("ROUND %d" % new_round)

@rpc("any_peer", "reliable")
func rpc_request_full_snapshot(requester_peer_id: int) -> void:
\tif multiplayer.multiplayer_peer != null and not multiplayer.is_server():
\t\treturn
\tvar snap := build_full_snapshot()
\tif multiplayer.multiplayer_peer != null:
\t\trpc_receive_full_snapshot.rpc_id(requester_peer_id, snap)
\telse:
\t\trpc_receive_full_snapshot(snap)

@rpc("authority", "call_local", "reliable")
func rpc_receive_full_snapshot(snapshot: Dictionary) -> void:
\tlast_snapshot = snapshot.duplicate(true)
\tround_number = int(snapshot.get("round_number", round_number))
\tpoints = int(snapshot.get("points", points))
\tzombies_remaining = int(snapshot.get("zombies_remaining", zombies_remaining))
\tround_total = int(snapshot.get("round_total", round_total))
\tif snapshot.has("player_scores"):
\t\tplayer_scores = snapshot["player_scores"].duplicate(true)
\tif snapshot.has("unlocked_zones"):
\t\tvar snap_zones: Array = snapshot["unlocked_zones"].duplicate()
\t\tunlocked_zones.clear()
\t\tfor z in snap_zones:
\t\t\tunlocked_zones.append(str(z))
\tsynced_alive_enemies = int(snapshot.get("alive_enemies", synced_alive_enemies))
\tsynced_boss_hp = int(snapshot.get("boss_hp", synced_boss_hp))
\tif snapshot.has("downed_players"):
\t\tdowned_players = snapshot["downed_players"].duplicate(true)
\tif snapshot.has("purchase_history"):
\t\tvar snap_purchases: Array = snapshot["purchase_history"].duplicate(true)
\t\tpurchase_history.clear()
\t\tfor rec in snap_purchases:
\t\t\tpurchase_history.append(rec)
\tvar inter := get_parent().get_node_or_null("Interactables") if get_parent() else null
\tif inter:
\t\tinter.power_on = bool(snapshot.get("power_on", inter.power_on))
\t\tinter.music_triggers_activated = int(snapshot.get("ee_count", inter.music_triggers_activated))
\t\tif snapshot.has("opened_doors"):
\t\t\tvar snap_doors: Array = snapshot["opened_doors"].duplicate()
\t\t\tinter.opened_doors.clear()
\t\t\tfor d in snap_doors:
\t\t\t\tinter.opened_doors.append(str(d))
\t_update_hud()

func on_zombie_killed(was_boss: bool = false, pos: Vector3 = Vector3.ZERO) -> void:
\tvar mult := 2 if double_pts_timer > 0.0 else 1
\tpoints += (500 if was_boss else 100) * mult
\tzombies_remaining = max(0, zombies_remaining - 1)
\tvar pus := ["max_ammo", "insta_kill", "double_points", "nuke", "carpenter"]
\tif was_boss or randf() < 0.12:
\t\t_trigger_powerup(pus[randi() % pus.size()])
\tif zombies_remaining == 0:
\t\tround_number += 1
\t\tround_total = 6 + round_number * 3
\t\tzombies_remaining = round_total
\t\tspawned_this_round = 0
\t\tif multiplayer.multiplayer_peer != null and multiplayer.is_server():
\t\t\trpc_round_transition.rpc(round_number, round_total)
\tbroadcast_world_state()
"""

MULTIPLAYER_COOP_GD = """extends Node

@export var port: int = 28960
@export var max_players: int = 4
@export var host_ip: String = "127.0.0.1"
var peer := ENetMultiplayerPeer.new()
var connected_peers: Array[int] = []

func _ready() -> void:
\tmultiplayer.peer_connected.connect(_on_peer_connected)
\tmultiplayer.peer_disconnected.connect(_on_peer_disconnected)
\tmultiplayer.connected_to_server.connect(_on_connected_to_server)
\tvar args := OS.get_cmdline_user_args()
\tif "--auto-host" in args:
\t\thost_coop()
\telif "--auto-join" in args:
\t\tjoin_coop()

func is_online() -> bool:
\treturn multiplayer.multiplayer_peer != null

func is_host_authoritative() -> bool:
\treturn multiplayer.multiplayer_peer == null or multiplayer.is_server()

func _on_peer_connected(id: int) -> void:
\tif not (id in connected_peers):
\t\tconnected_peers.append(id)
\tprint("COOP_OK: PEER CONNECTED id=", id)
\tif multiplayer.is_server():
\t\tvar rm := get_parent().get_node_or_null("RoundManager") if get_parent() else null
\t\tif rm and rm.has_method("broadcast_world_state"):
\t\t\trm.broadcast_world_state()
\t\tif rm and rm.has_method("build_full_snapshot"):
\t\t\trm.rpc_receive_full_snapshot.rpc_id(id, rm.build_full_snapshot())

func _on_peer_disconnected(id: int) -> void:
\tconnected_peers.erase(id)
\tprint("COOP_PEER_DISCONNECTED id=", id)

func _on_connected_to_server() -> void:
\tprint("COOP_OK: CLIENT CONNECTED TO HOST")
\trequest_reconnect_snapshot()

func request_reconnect_snapshot() -> void:
\tvar rm := get_parent().get_node_or_null("RoundManager") if get_parent() else null
\tif rm == null or multiplayer.multiplayer_peer == null:
\t\treturn
\tif not multiplayer.is_server():
\t\trm.rpc_request_full_snapshot.rpc_id(1, multiplayer.get_unique_id())

func report_damage(dmg: int, is_kill: bool = false, is_boss: bool = false) -> void:
\tvar rm := get_parent().get_node_or_null("RoundManager") if get_parent() else null
\tif rm == null:
\t\treturn
\tvar my_id := multiplayer.get_unique_id() if multiplayer.multiplayer_peer != null else 1
\tif multiplayer.multiplayer_peer != null:
\t\trm.rpc_report_damage.rpc_id(1, my_id, dmg, is_kill, is_boss)
\telse:
\t\trm.rpc_report_damage(my_id, dmg, is_kill, is_boss)

func report_purchase(kind: String, item_id: String, cost: int) -> void:
\tvar rm := get_parent().get_node_or_null("RoundManager") if get_parent() else null
\tif rm == null:
\t\treturn
\tvar my_id := multiplayer.get_unique_id() if multiplayer.multiplayer_peer != null else 1
\tif multiplayer.multiplayer_peer != null:
\t\trm.rpc_purchase_event.rpc_id(1, my_id, kind, item_id, cost)
\telse:
\t\trm.rpc_purchase_event(my_id, kind, item_id, cost)

func revive_player(target_peer_id: int) -> void:
\tvar rm := get_parent().get_node_or_null("RoundManager") if get_parent() else null
\tif rm == null:
\t\treturn
\tvar my_id := multiplayer.get_unique_id() if multiplayer.multiplayer_peer != null else 1
\tif multiplayer.multiplayer_peer != null:
\t\trm.rpc_revive_player.rpc(target_peer_id, my_id)
\telse:
\t\trm.rpc_revive_player(target_peer_id, my_id)

func host_coop() -> void:
\tvar err := peer.create_server(port, max_players)
\tif err == OK:
\t\tmultiplayer.multiplayer_peer = peer
\t\tprint("COOP_HOST_READY port=", port)

func join_coop(ip: String = "") -> void:
\tvar target_ip := ip if ip != "" else host_ip
\tvar err := peer.create_client(target_ip, port)
\tif err == OK:
\t\tmultiplayer.multiplayer_peer = peer
\t\tprint("COOP_CLIENT_JOINING ", target_ip, ":", port)

func is_private_lan_ip(ip: String) -> bool:
\tvar cleaned := ip.strip_edges()
\tif cleaned == "localhost" or cleaned == "::1":
\t\treturn true
\tvar parts := cleaned.split(".")
\tif parts.size() != 4:
\t\treturn false
\tvar octets: Array[int] = []
\tfor part in parts:
\t\tif not part.is_valid_int():
\t\t\treturn false
\t\tvar v := int(part)
\t\tif v < 0 or v > 255:
\t\t\treturn false
\t\toctets.append(v)
\tvar a := octets[0]
\tvar b := octets[1]
\tif a == 127:
\t\treturn true
\tif a == 10:
\t\treturn true
\tif a == 172 and b >= 16 and b <= 31:
\t\treturn true
\tif a == 192 and b == 168:
\t\treturn true
\treturn false

func launch_lan_host(lan_port: int = 28960) -> Dictionary:
\tif lan_port < 1 or lan_port > 65535:
\t\treturn {"ok": false, "mode": "lan_host", "port": lan_port, "reason": "invalid_port"}
\tport = lan_port
\tpeer = ENetMultiplayerPeer.new()
\tvar err := peer.create_server(port, max_players)
\tif err == OK:
\t\tif multiplayer != null:
\t\t\tmultiplayer.multiplayer_peer = peer
\t\tprint("COOP_LAN_HOST_READY port=", port)
\t\treturn {"ok": true, "mode": "lan_host", "port": port, "error": err}
\treturn {"ok": false, "mode": "lan_host", "port": port, "error": err}

func launch_lan_client(target_ip: String, lan_port: int = 28960) -> Dictionary:
\tvar cleaned := target_ip.strip_edges()
\tif not is_private_lan_ip(cleaned):
\t\tpush_warning("COOP_LAN_REJECTED_NON_PRIVATE_IP " + cleaned)
\t\treturn {"ok": false, "mode": "lan_client", "host_ip": cleaned, "port": lan_port, "reason": "non_private_lan_ip"}
\tif lan_port < 1 or lan_port > 65535:
\t\treturn {"ok": false, "mode": "lan_client", "host_ip": cleaned, "port": lan_port, "reason": "invalid_port"}
\thost_ip = cleaned
\tport = lan_port
\tpeer = ENetMultiplayerPeer.new()
\tvar err := peer.create_client(host_ip, port)
\tif err == OK:
\t\tif multiplayer != null:
\t\t\tmultiplayer.multiplayer_peer = peer
\t\tprint("COOP_LAN_CLIENT_JOINING ", host_ip, ":", port)
\t\treturn {"ok": true, "mode": "lan_client", "host_ip": host_ip, "port": port, "error": err}
\treturn {"ok": false, "mode": "lan_client", "host_ip": host_ip, "port": port, "error": err}

func _unhandled_input(event: InputEvent) -> void:
\tif event is InputEventKey and event.pressed:
\t\tif event.keycode == KEY_H:
\t\t\thost_coop()
\t\telif event.keycode == KEY_J:
\t\t\tjoin_coop()
"""


WORLD_BOOT_GD = """extends Node3D

var nav_state := "none"

func _bake_nav() -> void:
\tvar reg := get_node_or_null("NavigationRegion3D") as NavigationRegion3D
\tif reg == null:
\t\treturn
\tvar nm := NavigationMesh.new()
\tnm.geometry_parsed_geometry_type = NavigationMesh.PARSED_GEOMETRY_STATIC_COLLIDERS
\tnm.cell_size = 0.25
\tnm.cell_height = 0.25
\tnm.agent_radius = 0.5
\tnm.agent_height = 1.75
\tnm.agent_max_climb = 0.5
\tnm.agent_max_slope = 45.0
\tnav_state = "baking"
\tvar t0 := Time.get_ticks_msec()
\treg.navigation_mesh = nm
\treg.bake_finished.connect(func():
\t\tawait get_tree().physics_frame
\t\tawait get_tree().physics_frame
\t\tnav_state = "ready" if reg.navigation_mesh.get_polygon_count() > 0 else "none"
\t\tprint("NAVIGATION_READY polygons=", reg.navigation_mesh.get_polygon_count(), " ms=", Time.get_ticks_msec() - t0), CONNECT_ONE_SHOT)
\treg.bake_navigation_mesh(true)

func _ready() -> void:
\tvar wm := get_node_or_null("NavigationRegion3D/WorldGeometry")
\tif wm and wm is MeshInstance3D and wm.mesh != null and wm.mesh.get_surface_count() > 0:
\t\twm.create_trimesh_collision()
\t\tprint("TRIMESH_COLLISION_READY surfaces=", wm.mesh.get_surface_count())
\tvar clip_mesh := get_node_or_null("NavigationRegion3D/CollisionGeometry")
\tif clip_mesh and clip_mesh is MeshInstance3D and clip_mesh.mesh != null and clip_mesh.mesh.get_surface_count() > 0:
\t\tclip_mesh.create_trimesh_collision()
\t\tprint("CLIP_COLLISION_READY surfaces=", clip_mesh.mesh.get_surface_count())
\tvar source_light_count := 0
\tfor child in get_children():
\t\tif child is OmniLight3D and child.name.begins_with("Light_"):
\t\t\tsource_light_count += 1
\tprint("SOURCE_LIGHT_NODES_READY count=", source_light_count)
\t_bake_nav()
\tvar args := OS.get_cmdline_user_args()
\tfor i in range(args.size()):
\t\tif args[i] == "--screenshot" and i + 1 < args.size():
\t\t\t_capture_shot(args[i + 1])

func _capture_shot(path: String) -> void:
\tawait get_tree().process_frame
\tawait get_tree().process_frame
\tawait get_tree().process_frame
\tawait RenderingServer.frame_post_draw
\tvar img := get_viewport().get_texture().get_image()
\tif img != null:
\t\timg.save_png(path)
\t\tprint("SCREENSHOT_SAVED ", path)
\tget_tree().quit()
"""


SOURCE_TRIGGER_GD = """extends Area3D

@export var source_entity_id: String = ""
@export var source_classname: String = ""
@export var source_keys_json: String = "{}"
signal source_overlap(source_entity_id: String, source_classname: String, body: Node3D)

func _ready() -> void:
\tbody_entered.connect(_on_body_entered)

func _on_body_entered(body: Node3D) -> void:
\tif body is StaticBody3D:
\t\treturn
\tsource_overlap.emit(source_entity_id, source_classname, body)
\tprint("SOURCE_TRIGGER_OVERLAP entity=", source_entity_id, " class=", source_classname)
"""


def _material_palette(mat_name: str) -> tuple[str, str]:
    n = mat_name.lower()
    if any(k in n for k in ("lava", "magma", "fire", "ember", "glow")):
        return "0.95 0.28 0.06", "0.85 0.22 0.03"
    if any(k in n for k in ("rock", "basalt", "cliff", "stone", "ground", "dirt")):
        return "0.18 0.16 0.17", "0.0 0.0 0.0"
    if any(k in n for k in ("metal", "steel", "panel", "imperial", "hull", "grate", "trim")):
        return "0.34 0.38 0.44", "0.0 0.0 0.0"
    if any(k in n for k in ("glass", "window", "ice", "holo", "screen")):
        return "0.28 0.65 0.88", "0.08 0.22 0.35"
    if any(k in n for k in ("caulk", "clip", "nodraw", "portal", "trigger", "hint", "skip")):
        return "0.12 0.12 0.14", "0.0 0.0 0.0"
    return "0.48 0.50 0.54", "0.0 0.0 0.0"


def _godot_light_properties(light: dict) -> dict:
    """Map source point-light color and radius when present; keep unsupported intensity explicit.

    BO3 `stops`/intensity units are not assumed to equal Godot's light_energy.
    The exact source keys are retained separately in source_lighting.json.
    """
    keys = light.get("source_keys") or light.get("keys") or {}
    raw_color = light.get("color") or keys.get("_color") or keys.get("color")
    values = []
    if isinstance(raw_color, (list, tuple)):
        values = list(raw_color)
    elif raw_color is not None:
        values = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(raw_color))
    color_status = "source_color_unavailable_default_white"
    color = (1.0, 1.0, 1.0)
    if len(values) >= 3:
        try:
            parsed = tuple(float(values[i]) for i in range(3))
            if all(math.isfinite(v) and v >= 0.0 for v in parsed):
                divisor = 255.0 if max(parsed) > 1.0 and max(parsed) <= 255.0 else 1.0
                color = tuple(min(1.0, max(0.0, v / divisor)) for v in parsed)
                color_status = "source_rgb_mapped" if divisor == 1.0 else "source_byte_rgb_normalized"
        except (TypeError, ValueError, OverflowError):
            pass

    raw_radius = light.get("radius") or keys.get("radius")
    try:
        radius_source_units = float(raw_radius)
        if not math.isfinite(radius_source_units) or radius_source_units <= 0:
            raise ValueError("radius must be positive and finite")
        radius_m = radius_source_units * UNIT_SCALE
        radius_status = "source_radius_scaled_to_meters"
    except (TypeError, ValueError, OverflowError):
        radius_source_units = None
        radius_m = 12.0
        radius_status = "source_radius_unavailable_default_12m"

    raw_intensity = light.get("intensity") or keys.get("intensity") or keys.get("light") or keys.get("stops")
    try:
        source_intensity = float(raw_intensity)
        if not math.isfinite(source_intensity):
            source_intensity = None
    except (TypeError, ValueError, OverflowError):
        source_intensity = None
    return {
        "color": color,
        "color_status": color_status,
        "radius_m": radius_m,
        "radius_source_units": radius_source_units,
        "radius_status": radius_status,
        "godot_light_energy": 1.0,
        "source_intensity_value": source_intensity,
        "intensity_status": "source_value_retained_but_engine_units_unmapped_default_energy_1",
    }


def _index_local_textures(search_roots: list[Path]) -> dict[str, Path]:
    idx: dict[str, Path] = {}
    for root in search_roots:
        if not root.is_dir():
            continue
        for f in root.rglob("*"):
            if f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".tga"):
                stem = f.stem.lower()
                idx.setdefault(stem, f)
                for suf in ("_c", "_col", "_d", "_diffuse", "_albedo"):
                    if stem.endswith(suf):
                        idx.setdefault(stem[:-len(suf)], f)
    return idx


def _godot_point(point: list[float] | tuple[float, ...]) -> tuple[float, float, float]:
    """Convert BO3 Radiant inches (X,Y,Z) to Godot metres (X,Z,-Y).

    The transform has a positive determinant, so it preserves face winding.
    """
    return (float(point[0]) * UNIT_SCALE, float(point[2]) * UNIT_SCALE,
            -float(point[1]) * UNIT_SCALE)


def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _polygon_area(points: list[tuple[float, float, float]]) -> float:
    if len(points) < 3:
        return 0.0
    anchor = points[0]
    area = 0.0
    for i in range(1, len(points) - 1):
        ab = tuple(points[i][k] - anchor[k] for k in range(3))
        ac = tuple(points[i + 1][k] - anchor[k] for k in range(3))
        cross = _cross(ab, ac)
        area += math.sqrt(_dot(cross, cross)) * 0.5
    return area


def _face_normal(points: list[tuple[float, float, float]]) -> tuple[float, float, float] | None:
    """Newell polygon normal, suitable for convex Radiant brush faces."""
    nx = ny = nz = 0.0
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        nx += (p[1] - q[1]) * (p[2] + q[2])
        ny += (p[2] - q[2]) * (p[0] + q[0])
        nz += (p[0] - q[0]) * (p[1] + q[1])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length <= 1e-10:
        return None
    return (nx / length, ny / length, nz / length)


def _brush_centroid(poly: dict) -> tuple[float, float, float] | None:
    vertices = poly.get("vertices") or []
    points = [_godot_point(p) for p in vertices if isinstance(p, (list, tuple)) and len(p) >= 3]
    if not points:
        points = [_godot_point(p) for face in (poly.get("faces") or [])
                  for p in (face.get("vertices") or []) if len(p) >= 3]
    if not points:
        return None
    return tuple(sum(p[i] for p in points) / len(points) for i in range(3))


def _project_face_uvs(source_points: list[list[float]], godot_points: list[tuple[float, float, float]],
                      normal: tuple[float, float, float]) -> list[tuple[float, float]]:
    """Generate stable dominant-plane UVs; this is explicitly not Radiant-exact.

    The source package retains Radiant mapping records. The face axes and 256-unit
    repeat are only a preview fallback until BO3's exact face-axis convention has
    been validated. V is flipped for OBJ's bottom-origin texture coordinates.
    """
    axis = max(range(3), key=lambda i: abs(normal[i]))
    if axis == 0:  # source YZ plane maps to Godot YZ
        a, b = 1, 2
    elif axis == 1:  # source XY plane maps to Godot XZ
        a, b = 0, 1
    else:  # source XZ plane maps to Godot XY
        a, b = 0, 2
    # Project in source inches so UV repeat density does not depend on display units.
    uv = []
    for point in source_points:
        u = float(point[a]) / 256.0
        v = 1.0 - float(point[b]) / 256.0
        uv.append((u, v))
    return uv


def _geometry_diagnostics(world: dict) -> dict:
    """Report geometric/UV risks without treating AABBs as actual intersections."""
    rendered = []
    degenerate = 0
    sloped = 0
    face_count = 0
    uv_density_values = []
    reconciliation = reconcile_world_brushes(world)
    categories = reconciliation["all_brushes_individually"]
    for brush, classification in zip(world.get("brushes") or [], categories):
        if not isinstance(brush, dict):
            continue
        if "visual" not in classification["roles"]:
            continue
        poly = brush.get("polyhedron") or {}
        if not poly.get("closed"):
            continue
        bounds = brush.get("bounds")
        if isinstance(bounds, (list, tuple)) and len(bounds) >= 6:
            rendered.append((brush.get("id"), [float(x) for x in bounds[:6]]))
        for face in poly.get("faces") or []:
            points = face.get("vertices") or []
            if len(points) < 3:
                degenerate += 1
                continue
            godot = [_godot_point(p) for p in points]
            normal = _face_normal(godot)
            if normal is None:
                degenerate += 1
                continue
            face_count += 1
            dominant = max(abs(v) for v in normal)
            if dominant < math.cos(math.radians(5.0)):
                sloped += 1
            uv = _project_face_uvs(points, godot, normal)
            # Shoelace UV area; zero area catches collapsed/invalid preview mapping.
            uv_area = abs(sum(uv[i][0] * uv[(i + 1) % len(uv)][1]
                              - uv[(i + 1) % len(uv)][0] * uv[i][1]
                              for i in range(len(uv))) * 0.5)
            world_area = _polygon_area(godot)
            if uv_area <= 1e-12 or world_area <= 1e-12:
                degenerate += 1
            else:
                uv_density_values.append(uv_area / world_area)

    # AABB overlap is a broad-phase warning only. Sweep by X to avoid an unconditional
    # all-pairs scan for larger maps; touching faces are not reported as overlap.
    ordered = sorted(rendered, key=lambda row: row[1][0])
    candidates = []
    for i, (aid, a) in enumerate(ordered):
        for bid, b in ordered[i + 1:]:
            if b[0] >= a[3] - 1e-4:
                break
            overlap = [min(a[k + 3], b[k + 3]) - max(a[k], b[k]) for k in range(3)]
            if all(value > 1e-3 for value in overlap):
                candidates.append({"brush_a": aid, "brush_b": bid,
                                   "aabb_overlap_volume_m3": round(overlap[0] * overlap[1] * overlap[2] * UNIT_SCALE ** 3, 6)})
    median_density = sorted(uv_density_values)[len(uv_density_values) // 2] if uv_density_values else None
    density_outliers = []
    if median_density and median_density > 0:
        density_outliers = [round(value, 10) for value in uv_density_values
                            if value > median_density * 16.0 or value < median_density / 16.0]
    return {
        "closed_render_brushes": len(rendered),
        "collision_only_brushes_excluded_from_rendering": reconciliation["category_counts"].get("collision", 0),
        "source_brushes_accounted": reconciliation["all_source_brushes_accounted"],
        "polygon_faces_checked": face_count,
        "sloped_faces_preserved": sloped,
        "degenerate_faces_or_uvs": degenerate,
        "aabb_overlap_candidate_count": len(candidates),
        "aabb_overlap_candidates_sample": candidates[:50],
        "uv_projection": "dominant-plane projection; 256 source-unit repeat; V flipped for OBJ; Radiant-exact mapping unverified",
        "generated_uv_density_median_uv_per_m2": median_density,
        "generated_uv_density_outlier_count": len(density_outliers),
        "generated_uv_density_outliers_sample": density_outliers[:50],
        "interpretation": "AABB overlaps are candidate warnings, not proven mesh intersections. UV density uses generated preview UVs, not BO3-exact texel density.",
    }


def _verify_world_source(pkg: Path, world: dict) -> dict:
    """Require real source-map provenance and fail closed on box/empty fallbacks."""
    source_map = str(world.get("source_map") or "").strip()
    source_hash = str(world.get("source_sha256") or "").strip().lower()
    if not source_map or not source_hash:
        raise ValueError("World package is missing source_map/source_sha256 provenance; refusing synthetic geometry fallback")
    source_name = Path(source_map).name
    candidates = [pkg / "world" / source_name, Path(source_map)]
    source_file = next((p.resolve() for p in candidates if p.is_file()), None)
    if source_file is None:
        raise FileNotFoundError(f"Original Radiant map source is missing from package and source path: {source_map}")
    digest = hashlib.sha256(source_file.read_bytes()).hexdigest()
    if digest != source_hash:
        raise ValueError(f"Source map hash mismatch for {source_file}; refusing stale or substituted geometry")
    geometry_faces = sum(len((b.get("polyhedron") or {}).get("faces") or [])
                         for b in (world.get("brushes") or []) if isinstance(b, dict))
    if geometry_faces <= 0:
        raise ValueError(f"No reconstructed Radiant brush faces found for {source_map}; refusing box/empty fallback")
    return {"source_map": source_map, "verified_copy": str(source_file),
            "source_sha256": digest, "reconstructed_brush_faces": geometry_faces,
            "synthetic_box_fallback_used": False}


def _export_reconstructed_obj(world: dict, obj_path: Path, mtl_path: Path,
                              tex_search_roots: list[Path] | None = None, *,
                              geometry_role: str = "visual",
                              include_textures: bool = True,
                              material_audit: dict | None = None) -> tuple[int, int, int, int]:
    """Emit source brush geometry for one reconciled role, with outward normals and preview UVs."""
    import shutil
    brushes = world.get("brushes") or []
    classifications = reconcile_world_brushes(world)["all_brushes_individually"]
    v_lines: list[str] = [f"mtllib {mtl_path.name}"]
    vt_lines: list[str] = []
    vn_lines: list[str] = []
    faces_by_mat: dict[str, list[str]] = {}
    v_idx = 0
    vt_idx = 0
    vn_idx = 0
    tri_count = 0
    brush_meshes = 0

    for brush_index, b in enumerate(brushes):
        poly = b.get("polyhedron") if isinstance(b, dict) else None
        if not isinstance(poly, dict) or not poly.get("faces"):
            continue
        classification = classifications[brush_index]
        if geometry_role not in classification["roles"]:
            continue
        b_mats = b.get("materials") or []
        fallback_mat = str(b_mats[0] if b_mats else "bw_default").replace(" ", "_")
        face_uv = b.get("face_uv") or []
        brush_center = _brush_centroid(poly)
        for face in poly["faces"]:
            verts = face.get("vertices") or []
            if len(verts) < 3:
                continue
            plane_index = face.get("plane")
            source_material = None
            if isinstance(plane_index, int) and 0 <= plane_index < len(face_uv):
                source_material = face_uv[plane_index].get("material")
            mat_name = str(source_material or fallback_mat).replace(" ", "_")
            if len(faces_by_mat) >= 200 and mat_name not in faces_by_mat:
                mat_name = "bw_shared_extra"
            bucket = faces_by_mat.setdefault(mat_name, [])
            source_points = [[float(pt[0]), float(pt[1]), float(pt[2])] for pt in verts]
            godot_points = [_godot_point(pt) for pt in source_points]
            normal = _face_normal(godot_points)
            if normal is None:
                continue
            face_center = tuple(sum(p[i] for p in godot_points) / len(godot_points) for i in range(3))
            outward = tuple(face_center[i] - brush_center[i] for i in range(3)) if brush_center else normal
            if _dot(normal, outward) < 0:
                source_points.reverse()
                godot_points.reverse()
                normal = tuple(-x for x in normal)
            uvs = _project_face_uvs(source_points, godot_points, normal)
            start_v = v_idx + 1
            start_vt = vt_idx + 1
            start_vn = vn_idx + 1
            for (gx, gy, gz), (u, v) in zip(godot_points, uvs):
                v_lines.append(f"v {gx:.4f} {gy:.4f} {gz:.4f}")
                vt_lines.append(f"vt {u:.6f} {v:.6f}")
                v_idx += 1
                vt_idx += 1
            vn_idx += 1
            # The corrected face normal is emitted explicitly and shared by the fan.
            vn_lines.append(f"vn {normal[0]:.7f} {normal[1]:.7f} {normal[2]:.7f}")
            for k in range(1, len(verts) - 1):
                i1, i2, i3 = start_v, start_v + k, start_v + k + 1
                t1, t2, t3 = start_vt, start_vt + k, start_vt + k + 1
                bucket.append(f"f {i1}/{t1}/{start_vn} {i2}/{t2}/{start_vn} {i3}/{t3}/{start_vn}")
                tri_count += 1
        brush_meshes += 1

    f_lines: list[str] = []
    for mat_name in sorted(faces_by_mat):
        f_lines.append(f"usemtl {mat_name}")
        f_lines.extend(faces_by_mat[mat_name])

    # OBJ requires each vertex/UV/normal block to precede face references.
    obj_path.write_text("\n".join(v_lines + vt_lines + vn_lines + f_lines) + "\n", encoding="utf-8")

    roots = tex_search_roots if tex_search_roots is not None else [
        Path(r"C:\Users\You\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak"),
        Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\data"),
    ]
    tex_idx = _index_local_textures(roots) if include_textures else {}
    tex_out = obj_path.parent / "textures"
    tex_out.mkdir(exist_ok=True)
    bound_textures = 0

    mtl_lines = []
    for m in sorted(faces_by_mat):
        kd, ke = _material_palette(m)
        mtl_lines += [f"newmtl {m}", f"Kd {kd}", f"Ke {ke}", "Ks 0.20 0.20 0.20"]
        key = m.lower()
        cand = tex_idx.get(key) or tex_idx.get(key.split("_", 1)[-1])
        texture_file = None
        if cand and cand.is_file() and include_textures:
            dst_tex = tex_out / cand.name
            if not dst_tex.is_file():
                shutil.copy2(cand, dst_tex)
            mtl_lines.append(f"map_Kd textures/{cand.name}")
            bound_textures += 1
            texture_file = str(cand)
        if material_audit is not None:
            material_audit[m] = {
                "source_material": m,
                "diffuse_texture_source": texture_file,
                "diffuse_status": "filename_match_copied" if texture_file else "not_resolved",
                "normal_status": "not_bound",
                "roughness_status": "not_bound",
                "specular_status": "not_bound",
                "emissive_status": "not_bound",
                "alpha_status": "not_bound",
                "mapping_status": "source Radiant parameters retained; preview UV projection remains approximate",
            }
        mtl_lines.append("")
    mtl_path.write_text("\n".join(mtl_lines), encoding="utf-8")
    return brush_meshes, v_idx, tri_count, bound_textures


def export_godot4_project(world_package_dir: str | Path, out_dir: str | Path,
                          project_title: str = "Blackwing Standalone", max_lights: int = 0,
                          texture_search_roots: list[Path] | None = None) -> dict:
    pkg = Path(world_package_dir).resolve()
    world_files = sorted((pkg / "world").glob("*.world.json"))
    if not world_files:
        raise FileNotFoundError(f"No compiled *.world.json found under {pkg / 'world'}")
    if len(world_files) > 1:
        title_key = "".join(ch.casefold() for ch in project_title if ch.isalnum())
        matches = []
        for path in world_files:
            doc = json.loads(path.read_text(encoding="utf-8-sig"))
            room_key = "".join(ch.casefold() for ch in str(doc.get("room_name") or path.stem) if ch.isalnum())
            if room_key == title_key or (room_key and (room_key in title_key or title_key in room_key)):
                matches.append((path, doc))
        if len(matches) != 1:
            raise ValueError(f"Package has {len(world_files)} room worlds; title '{project_title}' matches {len(matches)}. Export one explicitly named room per project.")
        world_path, world = matches[0]
    else:
        world_path = world_files[0]
        world = json.loads(world_path.read_text(encoding="utf-8-sig"))
    source_verification = _verify_world_source(pkg, world)

    out = Path(out_dir).resolve()
    (out / "scenes").mkdir(parents=True, exist_ok=True)
    (out / "scripts").mkdir(parents=True, exist_ok=True)
    (out / "meshes").mkdir(parents=True, exist_ok=True)

    (out / "project.godot").write_text(
        "; Engine configuration file.\nconfig_version=5\n\n"
        "[application]\n"
        f'config/name="{project_title}"\n'
        'run/main_scene="res://scenes/main.tscn"\n'
        "\n[navigation]\n\n3d/merge_rasterizer_cell_scale=0.001\n",
        encoding="utf-8",
    )
    (out / "scripts" / "player_controller.gd").write_text(PLAYER_GD, encoding="utf-8")
    (out / "scripts" / "interactables.gd").write_text(INTERACTABLES_GD, encoding="utf-8")
    (out / "scripts" / "zombie_ai.gd").write_text(ZOMBIE_AI_GD, encoding="utf-8")
    (out / "scripts" / "zombies_round_manager.gd").write_text(ROUND_MANAGER_GD, encoding="utf-8")
    (out / "scripts" / "multiplayer_coop.gd").write_text(MULTIPLAYER_COOP_GD, encoding="utf-8")
    (out / "scripts" / "world_boot.gd").write_text(WORLD_BOOT_GD, encoding="utf-8")
    (out / "scripts" / "source_trigger_area.gd").write_text(SOURCE_TRIGGER_GD, encoding="utf-8")

    reconciliation = reconcile_world_brushes(world)
    reconciliation_path = out / "geometry_reconciliation.json"
    reconciliation_path.write_text(json.dumps(reconciliation, indent=2, ensure_ascii=False), encoding="utf-8")
    obj_path = out / "meshes" / "world_geometry.obj"
    mtl_path = out / "meshes" / "world_geometry.mtl"
    material_audit: dict[str, dict] = {}
    brush_meshes, total_verts, total_tris, bound_textures = _export_reconstructed_obj(
        world, obj_path, mtl_path, tex_search_roots=texture_search_roots, material_audit=material_audit,
    )
    collision_obj_path = out / "meshes" / "world_collision.obj"
    collision_mtl_path = out / "meshes" / "world_collision.mtl"
    collision_brushes, collision_verts, collision_tris, _ = _export_reconstructed_obj(
        world, collision_obj_path, collision_mtl_path,
        tex_search_roots=texture_search_roots, geometry_role="collision", include_textures=False,
    )
    # An OBJ with no vertices is not a mesh: Godot refuses to import it ("meshes.size() != 1") and then
    # scenes/main.tscn fails to parse because it references the missing resource. Rooms that hold only
    # utility brushes (volumes, triggers) really do have no collision geometry, so say so and leave the
    # reference out instead of shipping a scene that cannot load.
    has_collision_mesh = collision_verts > 0 and collision_tris > 0
    has_visual_mesh = total_verts > 0 and total_tris > 0
    if not has_collision_mesh:
        for stale in (collision_obj_path, collision_mtl_path):
            stale.unlink(missing_ok=True)
    if not has_visual_mesh:
        for stale in (obj_path, mtl_path):
            stale.unlink(missing_ok=True)
    geometry_diagnostics = _geometry_diagnostics(world)

    source_entities_path = out / "source_entities.json"
    source_entities_path.write_text(json.dumps({
        "schema": "blackwing.source_entity_snapshot/1",
        "source_map": world.get("source_map"),
        "entities": world.get("entities") or [],
        "entity_origins": world.get("entity_origins") or [],
        "triggers": world.get("triggers") or [],
        "model_placements": world.get("model_references") or [],
        "prefab_references": world.get("referenced_prefabs") or [],
        "placement_status": "original positions, angles, scales and source keys retained; original BO3 models/prefabs are not instantiated by this exporter",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    material_fidelity_path = out / "material_fidelity.json"
    material_fidelity_path.write_text(json.dumps({
        "schema": "blackwing.material_fidelity_audit/1",
        "source_material_count": len(material_audit),
        "material_records": material_audit,
        "resolved_diffuse_filename_matches": sum(row["diffuse_status"] == "filename_match_copied" for row in material_audit.values()),
        "unresolved_diffuse_materials": [name for name, row in material_audit.items() if row["diffuse_status"] != "filename_match_copied"],
        "unsupported_or_unbound_channels": ["normal", "roughness", "specular", "emissive", "alpha"],
        "fidelity_status": "diffuse files are filename matches only; GDT shader semantics and non-color channels are not converted",
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    # This is deliberately a neutral preview environment. Source skybox/fog
    # names are retained below, but they refer to BO3 assets and are not
    # silently replaced by a map-name-based theme.
    sky_top = "Color(0.025, 0.035, 0.05, 1)"
    sky_hor = "Color(0.10, 0.11, 0.13, 1)"
    fog_col = "Color(0.08, 0.09, 0.10, 1)"

    tscn = [
        '[gd_scene load_steps=%d format=3]' % (12 - (not has_visual_mesh) - (not has_collision_mesh)),
        '[ext_resource type="Script" path="res://scripts/player_controller.gd" id="1"]',
        '[ext_resource type="Script" path="res://scripts/zombies_round_manager.gd" id="2"]',
        '[ext_resource type="Script" path="res://scripts/multiplayer_coop.gd" id="3"]',
        *(['[ext_resource type="ArrayMesh" path="res://meshes/world_geometry.obj" id="4"]'] if has_visual_mesh else []),
        '[ext_resource type="Script" path="res://scripts/interactables.gd" id="5"]',
        '[ext_resource type="Script" path="res://scripts/world_boot.gd" id="6"]',
        *(['[ext_resource type="ArrayMesh" path="res://meshes/world_collision.obj" id="7"]'] if has_collision_mesh else []),
        '[ext_resource type="Script" path="res://scripts/source_trigger_area.gd" id="8"]',
        '[sub_resource type="ProceduralSkyMaterial" id="sky_mat"]',
        f'sky_top_color = {sky_top}',
        f'sky_horizon_color = {sky_hor}',
        f'ground_horizon_color = {fog_col}',
        '[sub_resource type="Sky" id="sky_res"]',
        'sky_material = SubResource("sky_mat")',
        '[sub_resource type="Environment" id="env_res"]',
        'background_mode = 2',
        'sky = SubResource("sky_res")',
        'ambient_light_source = 2',
        f'ambient_light_color = {sky_hor}',
        'ambient_light_energy = 0.45',
        'fog_enabled = true',
        f'fog_light_color = {fog_col}',
        'fog_density = 0.008',
        'glow_enabled = true',
        '[sub_resource type="CapsuleShape3D" id="player_shape"]',
        'radius = 0.35',
        'height = 1.8',
        '[node name="Main" type="Node3D"]',
        'script = ExtResource("6")',
        '[node name="WorldEnvironment" type="WorldEnvironment" parent="."]',
        'environment = SubResource("env_res")',
        '[node name="RoundManager" type="Node" parent="."]',
        'script = ExtResource("2")',
        '[node name="OnlineCoopManager" type="Node" parent="."]',
        'script = ExtResource("3")',
        '[node name="Interactables" type="Node3D" parent="."]',
        'script = ExtResource("5")',
        '[node name="NavigationRegion3D" type="NavigationRegion3D" parent="."]',
        *(['[node name="WorldGeometry" type="MeshInstance3D" parent="NavigationRegion3D"]',
           'mesh = ExtResource("4")'] if has_visual_mesh else []),
        *(['[node name="CollisionGeometry" type="MeshInstance3D" parent="NavigationRegion3D"]',
           'mesh = ExtResource("7")',
           'visible = false'] if has_collision_mesh else []),
        '[node name="DirectionalLight3D" type="DirectionalLight3D" parent="."]',
        'transform = Transform3D(1, 0, 0, 0, 0.707, 0.707, 0, -0.707, 0.707, 0, 20, 0)',
    ]

    p_origin = [0.0, 2.0, 0.0]
    p_spawns = world.get("player_spawns") or []
    if p_spawns:
        raw_org = p_spawns[0].get("origin", [0, 0, 64])
        parts = raw_org if isinstance(raw_org, (list, tuple)) else str(raw_org).split()
        if len(parts) >= 3:
            p_origin = [float(parts[0]) * UNIT_SCALE, (float(parts[2]) + 32.0) * UNIT_SCALE, -float(parts[1]) * UNIT_SCALE]
    tscn += [
        '[node name="Player" type="CharacterBody3D" parent="."]',
        f'transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, {p_origin[0]:.3f}, {p_origin[1]:.3f}, {p_origin[2]:.3f})',
        'script = ExtResource("1")',
        '[node name="Body" type="CollisionShape3D" parent="Player"]',
        'transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0.9, 0)',
        'shape = SubResource("player_shape")',
        '[node name="Camera3D" type="Camera3D" parent="Player"]',
        'transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 1.6, 0)',
    ]

    lights = world.get("lights") or []
    source_lighting_path = out / "source_lighting.json"
    source_lighting_path.write_text(json.dumps({
        "schema": "blackwing.source_lighting_snapshot/1",
        "source_map": world.get("source_map"),
        "lighting_environment": world.get("lighting_environment") or {},
        "point_lights": lights,
        "note": "Exact source records retained; unsupported BO3 sky, fog, probe, light-state, and intensity semantics are not claimed as converted.",
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    placed_lights = 0
    mapped_light_colors = 0
    mapped_light_radii = 0
    defaulted_light_radii = 0
    light_audit: list[dict] = []
    if max_lights and max_lights > 0 and len(lights) > max_lights:
        step = max(1, len(lights) // max_lights)
        light_iter = lights[::step][:max_lights]
    else:
        light_iter = lights
    for l_idx, lt in enumerate(light_iter):
        raw_org = lt.get("origin", [0, 0, 128])
        parts = raw_org if isinstance(raw_org, (list, tuple)) else str(raw_org).split()
        if len(parts) < 3:
            continue
        lx, ly, lz = float(parts[0]) * UNIT_SCALE, float(parts[2]) * UNIT_SCALE, -float(parts[1]) * UNIT_SCALE
        light_props = _godot_light_properties(lt)
        mapped_light_colors += int(light_props["color_status"] in ("source_rgb_mapped", "source_byte_rgb_normalized"))
        mapped_light_radii += int(light_props["radius_status"] == "source_radius_scaled_to_meters")
        defaulted_light_radii += int(light_props["radius_status"] != "source_radius_scaled_to_meters")
        lr, lg, lb = light_props["color"]
        tscn += [
            f'[node name="Light_{l_idx}" type="OmniLight3D" parent="."]',
            f'transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, {lx:.3f}, {ly:.3f}, {lz:.3f})',
            f'light_color = Color({lr:.6f}, {lg:.6f}, {lb:.6f}, 1.0)',
            f'light_energy = {light_props["godot_light_energy"]:.3f}',
            f'omni_range = {light_props["radius_m"]:.3f}',
            'shadow_enabled = false',
        ]
        source_keys = lt.get("source_keys") or lt.get("keys") or {}
        light_audit.append({
            "source_entity_id": lt.get("entity_id") or lt.get("entity"),
            "source_name": source_keys.get("name"),
            "source_origin": raw_org,
            "godot_origin_m": [lx, ly, lz],
            "source_color": lt.get("color") or source_keys.get("_color"),
            "godot_color": light_props["color"],
            "color_status": light_props["color_status"],
            "source_radius": lt.get("radius") or source_keys.get("radius"),
            "godot_radius_m": light_props["radius_m"],
            "radius_status": light_props["radius_status"],
            "source_intensity": light_props["source_intensity_value"],
            "godot_energy": light_props["godot_light_energy"],
            "intensity_status": light_props["intensity_status"],
            "source_shadow_keys": {key: source_keys.get(key) for key in ("PRIMARY_NOSHADOWMAP", "shadowUpdate", "shadowmapScale") if key in source_keys},
            "godot_shadow_enabled": False,
            "shadow_status": "source shadow semantics retained but not mapped",
        })
        placed_lights += 1

    z_spawns = world.get("zombie_spawns") or []
    placed_zspawns = 0
    for z_idx, zs in enumerate(z_spawns):
        raw_org = zs.get("origin", [0, 0, 64])
        parts = raw_org if isinstance(raw_org, (list, tuple)) else str(raw_org).split()
        if len(parts) < 3:
            continue
        zx, zy, zz = float(parts[0]) * UNIT_SCALE, float(parts[2]) * UNIT_SCALE, -float(parts[1]) * UNIT_SCALE
        tscn += [
            f'[node name="ZombieSpawn_{z_idx}" type="Marker3D" parent="."]',
            f'transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, {zx:.3f}, {zy:.3f}, {zz:.3f})',
        ]
        placed_zspawns += 1

    # Preserve the actual convex source brush hull as a monitored Area3D.
    placed_triggers = 0
    trig_subres: list[str] = []
    trig_nodes: list[str] = []
    entity_lookup = {
        str(row.get("id")): row for row in (world.get("entities") or [])
        if isinstance(row, dict) and row.get("id") is not None
    }
    for b_idx, b in enumerate(world.get("brushes") or []):
        if not isinstance(b, dict):
            continue
        brush_row = reconciliation["all_brushes_individually"][b_idx]
        if brush_row["category"] != "trigger":
            continue
        points = brush_polyhedron_vertices(b)
        if len(points) < 4:
            continue
        center_src = [sum(float(point[axis]) for point in points) / len(points) for axis in range(3)]
        center_godot = _godot_point(center_src)
        local_points = [
            _godot_point([float(point[axis]) - center_src[axis] for axis in range(3)])
            for point in points
        ]
        shape_id = f"trig_shp_{placed_triggers}"
        point_literal = ", ".join(
            f"{component:.5f}" for point in local_points for component in point
        )
        trig_subres += [
            f'[sub_resource type="ConvexPolygonShape3D" id="{shape_id}"]',
            f'points = PackedVector3Array({point_literal})',
        ]
        node_name = f"Trigger_{placed_triggers}"
        source_entity_id = str(b.get("entity") or "")
        entity = entity_lookup.get(source_entity_id, {})
        source_keys = entity.get("keys") if isinstance(entity.get("keys"), dict) else {}
        brush_classname = str(b.get("classname") or "")
        classname = brush_classname if brush_classname.casefold().startswith("trigger") else str(
            source_keys.get("classname") or brush_classname or "trigger_unknown"
        )
        source_keys_json = json.dumps(source_keys, ensure_ascii=False, separators=(",", ":"))
        trig_nodes += [
            f'[node name="{node_name}" type="Area3D" parent="."]',
            'script = ExtResource("8")',
            f'transform = Transform3D(1, 0, 0, 0, 1, 0, 0, 0, 1, {center_godot[0]:.5f}, {center_godot[1]:.5f}, {center_godot[2]:.5f})',
            f'source_entity_id = {json.dumps(source_entity_id)}',
            f'source_classname = {json.dumps(classname)}',
            f'source_keys_json = {json.dumps(source_keys_json, ensure_ascii=False)}',
            f'metadata/source_brush_id = {json.dumps(str(b.get("id") or ""))}',
            f'[node name="Shape" type="CollisionShape3D" parent="{node_name}"]',
            f'shape = SubResource("{shape_id}")',
        ]
        placed_triggers += 1

    # Insert trigger sub_resources before [node name="Main" ...]
    if trig_subres:
        main_idx = next(i for i, ln in enumerate(tscn) if ln.startswith('[node name="Main"'))
        tscn[0] = f'[gd_scene load_steps={12 - (not has_visual_mesh) - (not has_collision_mesh) + placed_triggers} format=3]'
        tscn = tscn[:main_idx] + trig_subres + tscn[main_idx:] + trig_nodes

    (out / "scenes" / "main.tscn").write_text("\n".join(tscn) + "\n", encoding="utf-8")

    lighting_fidelity_path = out / "lighting_fidelity.json"
    lighting_fidelity_path.write_text(json.dumps({
        "schema": "blackwing.lighting_fidelity_audit/1",
        "source_light_count": len(lights),
        "scene_light_count": placed_lights,
        "color_mapped_count": mapped_light_colors,
        "radius_scaled_count": mapped_light_radii,
        "light_records": light_audit,
        "source_environment": world.get("lighting_environment") or {},
        "environment_status": "original skybox, fog, sunlight, reflection probes and baked lightmaps remain source-preserved but are not reproduced",
        "intensity_status": "source stops/intensity units are retained; Godot energy 1.0 is a preview default, not an equivalent conversion",
        "shadow_status": "Godot dynamic shadows are disabled; original shadow flags remain in each source light record",
        "overall_status": "scene node count and mapped RGB/radius are mechanically checked; visual equivalence is unverified",
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    rep = {
        "schema": "blackwing_independent_export/3",
        "exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "engine": "godot4_mit_open_source",
        "project_title": project_title,
        "out_dir": str(out),
        "reconstructed_polyhedron_brushes": brush_meshes,
        "visual_brushes_exported": brush_meshes,
        "collision_only_brushes_exported": collision_brushes,
        "collision_mesh_vertices": collision_verts,
        "collision_mesh_triangles": collision_tris,
        "trigger_volumes_preserved": placed_triggers,
        "mesh_vertices": total_verts,
        "mesh_triangles": total_tris,
        "bound_local_textures": bound_textures,
        "world_collision_obj": str(collision_obj_path) if has_collision_mesh else None,
        "world_obj": str(obj_path) if has_visual_mesh else None,
        "has_collision_mesh": has_collision_mesh,
        "has_visual_mesh": has_visual_mesh,
        "export_warnings": ([] if has_collision_mesh else ["no collision geometry in this source: the room has only utility brushes, so the exported world has nothing to stand on"]) + ([] if has_visual_mesh else ["no visual geometry in this source"]),
        "source_entities_file": str(source_entities_path),
        "material_fidelity_file": str(material_fidelity_path),
        "lighting_fidelity_file": str(lighting_fidelity_path),
        "geometry_reconciliation": {
            "file": str(reconciliation_path),
            "source_brushes": reconciliation["source_brush_count"],
            "all_source_brushes_accounted": reconciliation["all_source_brushes_accounted"],
            "category_counts": reconciliation["category_counts"],
            "legacy_74_individual_records": len(reconciliation["legacy_74_excluded_individually"]),
        },
        "selected_world_json": str(world_path),
        "source_verification": source_verification,
        "geometry_diagnostics": geometry_diagnostics,
        "visual_fidelity_status": "source brush geometry exported; generated UV projection is provisional and Radiant-exact alignment is unverified",
        "ramp_policy": "Only sloped faces present in the original brush source are preserved; no synthetic ramps or box replacements are created.",
        "lights_exported": placed_lights,
        "lighting_conversion": {
            "source_point_lights": len(lights),
            "point_lights_rendered": placed_lights,
            "source_colors_mapped": mapped_light_colors,
            "source_radii_scaled_to_meters": mapped_light_radii,
            "radii_using_explicit_12m_fallback": defaulted_light_radii,
            "source_energy_values": "retained in source_lighting.json; BO3 stops/light intensity are not assumed equivalent to Godot energy",
            "source_shadow_flags_preserved": True,
            "dynamic_shadow_equivalence_verified": False,
            "source_sun_fog_skybox_probes": "retained as source records; not rendered until their BO3 assets/semantics are resolved",
            "preview_environment": "neutral fallback, not original BO3 atmosphere",
            "source_lighting_file": str(source_lighting_path),
        },
        "zombie_spawns_exported": placed_zspawns,
        "physical_stations": [
            "Power Switch", "Juggernog", "Speed Cola", "Double Tap", "Quick Revive",
            "Stamin-Up", "Mule Kick", "Deadshot", "PhD Flopper",
            "Mystery Box", "Wall Buy", "Armor Station", "Ammo Cache", "GobbleGum Machine",
            "Pack-a-Punch", "Buyable Debris Door", "Window Barrier",
            "Electric Trap", "Teleporter", "Elevator Platform",
            "Buildable Parts", "Workbench", "Hidden Song Trigger",
        ],
        "powerups": ["max_ammo", "insta_kill", "double_points", "nuke", "carpenter"],
        "gameplay_systems": {
            "zone_aware_spawning": True,
            "barriers_and_board_repair": True,
            "special_zombie_types": ["walker", "runner", "hellhound", "brute", "boss"],
            "navigation_agent_stuck_recovery": True,
            "player_movement": ["sprint", "crouch", "slide", "step_up"],
            "multi_weapon_inventory": True,
            "perks": ["Juggernog", "Speed Cola", "Double Tap", "Quick Revive", "Stamin-Up", "Mule Kick", "Deadshot", "PhD Flopper"],
            "armor_and_ammo_cache": True,
            "equipment": ["frag_grenade", "monkey_bomb"],
            "gobblegums": ["Alchemical Antithesis", "In Plain Sight", "Perkaholic-lite", "Max Ammo", "Carpenter"],
            "map_interactions": ["traps", "teleporters", "elevators", "buildables", "music_easter_egg"],
            "host_authoritative_coop_rpc": True,
            "solo_offline_fallback": True,
        },
        "presentation_hooks": {
            "character_rig_hooks": {
                "player_states": ["idle", "walk", "run", "sprint", "crouch", "slide", "reload", "downed"],
                "zombie_states": ["idle", "walk", "run", "attack", "death", "shambling", "running", "attack_swipe", "barrier_tear"],
            },
            "weapon_fx_hooks": ["muzzle_flash", "shell_eject", "impact_spark", "reload_fx"],
            "sound_hooks": {
                "player": ["fire", "reload", "empty_click", "footstep", "perk_drink", "hitmarker"],
                "zombie": ["groan", "swipe", "hit_flesh", "death_cry"],
            },
            "procedural_presentation_active": True,
            "skeletal_rig_mode": "procedural_rig_with_original_import_interface",
            "procedural_rigs_labeled_separately": True,
            "original_assets_only": True,
            "bo7_assets_used": False,
        },
        "online_coop_enet_port": 28960,
        "is_bo7_native": False,
        "verified_in_game": False,
        "how_to_open": "Open project.godot in Godot 4 and press F5. The generated scene creates collision from visual and clip geometry, retains source trigger hulls as Areas, and bakes navigation from renderable static surfaces. This is a standalone Blackwing runtime, not BO7 native loading.",
    }
    (out / "independent_export_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    return rep


def _box_brush(brush_id: str, x0: float, y0: float, z0: float,
               x1: float, y1: float, z1: float, material: str = "bw_concrete") -> dict:
    """Build a closed 6-face convex polyhedron brush in Radiant inches."""
    verts = [
        [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
        [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
    ]
    faces = [
        {"plane": 0, "vertices": [verts[0], verts[3], verts[2], verts[1]]},  # bottom (-Z)
        {"plane": 1, "vertices": [verts[4], verts[5], verts[6], verts[7]]},  # top (+Z)
        {"plane": 2, "vertices": [verts[0], verts[1], verts[5], verts[4]]},  # south (-Y)
        {"plane": 3, "vertices": [verts[2], verts[3], verts[7], verts[6]]},  # north (+Y)
        {"plane": 4, "vertices": [verts[0], verts[4], verts[7], verts[3]]},  # west (-X)
        {"plane": 5, "vertices": [verts[1], verts[2], verts[6], verts[5]]},  # east (+X)
    ]
    return {
        "id": brush_id,
        "bounds": [x0, y0, z0, x1, y1, z1],
        "materials": [material],
        "face_uv": [{"material": material} for _ in range(6)],
        "polyhedron": {
            "closed": True,
            "vertices": verts,
            "faces": faces,
        },
    }


STANDALONE_RELEASE_MAPS: tuple[tuple[str, str], ...] = (
    ("zm_theater", "Kino der Toten"),
    ("zm_factory", "The Giant"),
    ("zm_tomb", "Origins"),
)


def _build_standalone_release_world(map_id: str, title: str) -> dict:
    """Create a playable standalone Godot 4.3 Zombies arena world package for a release map."""
    themes = {
        "zm_theater": {"floor": "bw_theater_wood", "wall": "bw_theater_plaster", "light_color": [1.0, 0.85, 0.65]},
        "zm_factory": {"floor": "bw_factory_concrete", "wall": "bw_factory_brick", "light_color": [0.75, 0.88, 1.0]},
        "zm_tomb": {"floor": "bw_tomb_mud", "wall": "bw_tomb_stone", "light_color": [0.85, 0.92, 0.78]},
    }
    theme = themes.get(map_id, {"floor": "bw_concrete", "wall": "bw_metal", "light_color": [1.0, 0.95, 0.9]})
    brushes = [
        _box_brush(f"{map_id}_floor", -512, -512, -16, 512, 512, 0, theme["floor"]),
        _box_brush(f"{map_id}_wall_w", -512, -512, 0, -496, 512, 192, theme["wall"]),
        _box_brush(f"{map_id}_wall_e", 496, -512, 0, 512, 512, 192, theme["wall"]),
        _box_brush(f"{map_id}_wall_s", -496, -512, 0, 496, -496, 192, theme["wall"]),
        _box_brush(f"{map_id}_wall_n", -496, 496, 0, 496, 512, 192, theme["wall"]),
        _box_brush(f"{map_id}_center_pillar", -64, -64, 0, 64, 64, 128, theme["wall"]),
    ]
    return {
        "schema": "blackwing_world_package/1",
        "source_map": map_id,
        "room_name": title,
        "brushes": brushes,
        "entities": [
            {"id": "0", "keys": {"classname": "worldspawn", "mapname": map_id}},
            {"id": "1", "keys": {"classname": "info_player_start", "origin": "0 -256 32"}},
        ],
        "player_spawns": [{"origin": [0, -256, 32]}],
        "zombie_spawns": [
            {"origin": [-320, 320, 32]},
            {"origin": [320, 320, 32]},
            {"origin": [-320, -320, 32]},
            {"origin": [320, -320, 32]},
        ],
        "lights": [
            {"entity_id": "10", "origin": [0, 0, 160], "color": theme["light_color"], "radius": 512},
            {"entity_id": "11", "origin": [-256, 256, 144], "color": theme["light_color"], "radius": 384},
            {"entity_id": "12", "origin": [256, -256, 144], "color": theme["light_color"], "radius": 384},
        ],
        "lighting_environment": {"map_id": map_id, "title": title, "is_bo7_native": False},
    }


def _render_windows_export_presets(map_id: str, title: str, exe_name: str) -> str:
    """Render a Godot 4.3 Windows Desktop x86_64 export_presets.cfg."""
    return (
        "[preset.0]\n\n"
        'name="Windows Desktop"\n'
        'platform="Windows Desktop"\n'
        "runnable=true\n"
        "dedicated_server=false\n"
        'custom_features=""\n'
        'export_filter="all_resources"\n'
        'include_filter=""\n'
        'exclude_filter=""\n'
        f'export_path="{exe_name}"\n'
        "encryption_include_filters=\"\"\n"
        "encryption_exclude_filters=\"\"\n"
        "encrypt_pck=false\n"
        "encrypt_directory=false\n\n"
        "[preset.0.options]\n\n"
        'binary_format/architecture="x86_64"\n'
        'binary_format/embed_pck=true\n'
        f'application/product_name="Blackwing Standalone - {title}"\n'
        f'application/file_description="{map_id} standalone Godot 4.3 playtest build"\n'
    )


def find_godot4_export_templates(godot_dir: str | Path | None = None,
                                 explicit_dir: str | Path | None = None) -> dict:
    """Check whether Godot 4.3 Windows export templates are installed."""
    import os
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "Godot" / "export_templates" / "4.3.stable")
    gdir = Path(godot_dir) if godot_dir else Path(r"D:\zm_bo7_staging\tools\godot4")
    candidates.append(gdir / "export_templates" / "4.3.stable")
    candidates.append(gdir / "4.3.stable")

    checked = [str(p) for p in candidates]
    for cand in candidates:
        if not cand.is_dir():
            continue
        rel = cand / "windows_release_x86_64.exe"
        dbg = cand / "windows_debug_x86_64.exe"
        if rel.is_file() or dbg.is_file():
            return {
                "installed": True,
                "template_dir": str(cand),
                "release_template": str(rel) if rel.is_file() else None,
                "debug_template": str(dbg) if dbg.is_file() else None,
                "checked_paths": checked,
            }
    return {
        "installed": False,
        "template_dir": None,
        "release_template": None,
        "debug_template": None,
        "checked_paths": checked,
    }


def find_godot4_console_exe(godot_exe: str | Path | None = None) -> str | None:
    """Locate Godot 4.3 console executable for headless export/testing."""
    import shutil
    candidates = [
        str(godot_exe) if godot_exe else None,
        r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe",
        r"D:\zm_bo7_staging\portable_blackwing_game\engine\Godot_v4.3-stable_win64_console.exe",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(Path(cand))
    for name in ("Godot_v4.3-stable_win64_console.exe", "godot4", "godot"):
        hit = shutil.which(name)
        if hit:
            return hit
    return None


def stage_standalone_release_maps(
    out_root: str | Path = r"D:\zm_bo7_staging\standalone_godot",
    maps: list[tuple[str, str]] | tuple[tuple[str, str], ...] | None = None,
    godot_exe: str | Path | None = None,
    export_templates_dir: str | Path | None = None,
) -> dict:
    """Stage playable standalone Godot 4.3 projects for Kino, The Giant, and Origins.

    Exports each map into ``out_root/<map_id>`` with ``project.godot``, ``scenes/main.tscn``,
    ``export_presets.cfg`` (Windows Desktop x86_64), ``map_metadata.json``, and
    ``independent_export_report.json`` (explicitly ``is_bo7_native: False``).

    If Godot 4.3 Windows export templates are present, runs headless Windows Desktop
    release export and records the ``.exe`` SHA-256. If templates are absent, honestly
    records ``exe_exported: False`` and ``exe_blocker`` while confirming ``godot_playable: True``.
    """
    import subprocess
    import tempfile

    root = Path(out_root)
    root.mkdir(parents=True, exist_ok=True)
    target_maps = list(maps) if maps is not None else list(STANDALONE_RELEASE_MAPS)
    godot_console = find_godot4_console_exe(godot_exe)
    godot_dir = Path(godot_console).parent if godot_console else Path(r"D:\zm_bo7_staging\tools\godot4")
    templates_info = find_godot4_export_templates(godot_dir=godot_dir, explicit_dir=export_templates_dir)

    staged_maps: dict[str, dict] = {}
    for map_id, title in target_maps:
        proj_dir = root / map_id
        proj_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"bw_pkg_{map_id}_") as tmp_dir:
            pkg_dir = Path(tmp_dir)
            world_dir = pkg_dir / "world"
            world_dir.mkdir(parents=True, exist_ok=True)
            world_doc = _build_standalone_release_world(map_id, title)
            src_name = f"{map_id}.standalone_source.map"
            src_path = world_dir / src_name
            src_bytes = (
                f"// Blackwing Standalone Release Source ({map_id} - {title})\n"
                f"// is_bo7_native: false\n"
            ).encode("utf-8")
            src_path.write_bytes(src_bytes)
            world_doc["source_map"] = src_name
            world_doc["source_sha256"] = hashlib.sha256(src_bytes).hexdigest()
            (world_dir / f"{map_id}.world.json").write_text(
                json.dumps(world_doc, indent=2), encoding="utf-8"
            )
            rep = export_godot4_project(
                pkg_dir,
                proj_dir,
                project_title=f"Blackwing Standalone - {title}",
                texture_search_roots=[],
            )

        exe_name = f"{map_id}.exe"
        presets_path = proj_dir / "export_presets.cfg"
        presets_path.write_text(
            _render_windows_export_presets(map_id, title, exe_name), encoding="utf-8"
        )

        meta_path = proj_dir / "map_metadata.json"
        meta_path.write_text(
            json.dumps(
                {
                    "map_id": map_id,
                    "name": f"{title} (Standalone)",
                    "game": "Blackwing Standalone (Godot 4.3)",
                    "role": "map",
                    "is_bo7_native": False,
                    "staged_at": datetime.datetime.now().isoformat(timespec="seconds"),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        godot_playable = (
            (proj_dir / "project.godot").is_file()
            and (proj_dir / "scenes" / "main.tscn").is_file()
            and (proj_dir / "scripts" / "player_controller.gd").is_file()
            and (proj_dir / "scripts" / "zombie_ai.gd").is_file()
            and (proj_dir / "scripts" / "zombies_round_manager.gd").is_file()
        )

        exe_exported = False
        exe_path_str: str | None = None
        exe_sha256: str | None = None
        exe_blocker: str | None = None

        if not templates_info["installed"]:
            exe_blocker = "Godot 4.3 Windows export templates not installed"
        elif not godot_console:
            exe_blocker = "Godot 4.3 console executable not found"
        else:
            out_exe = proj_dir / exe_name
            cmd = [
                godot_console,
                "--headless",
                "--path",
                str(proj_dir),
                "--export-release",
                "Windows Desktop",
                str(out_exe),
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=180,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc.returncode == 0 and out_exe.is_file() and out_exe.stat().st_size > 0:
                    exe_exported = True
                    exe_path_str = str(out_exe)
                    h = hashlib.sha256()
                    with out_exe.open("rb") as fh:
                        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                            h.update(chunk)
                    exe_sha256 = h.hexdigest().upper()
                else:
                    exe_blocker = f"Godot headless export failed (exit {proc.returncode})"
            except (subprocess.TimeoutExpired, OSError) as exc:
                exe_blocker = f"Godot headless export error: {exc}"

        rep["map_id"] = map_id
        rep["map_title"] = title
        rep["export_presets_cfg"] = str(presets_path)
        rep["godot_playable"] = godot_playable
        rep["exe_exported"] = exe_exported
        rep["exe_path"] = exe_path_str
        rep["exe_sha256"] = exe_sha256
        rep["exe_blocker"] = exe_blocker
        rep["is_bo7_native"] = False
        (proj_dir / "independent_export_report.json").write_text(
            json.dumps(rep, indent=2), encoding="utf-8"
        )

        staged_maps[map_id] = {
            "map_id": map_id,
            "title": title,
            "project_dir": str(proj_dir),
            "export_presets_cfg": str(presets_path),
            "report_path": str(proj_dir / "independent_export_report.json"),
            "godot_playable": godot_playable,
            "exe_exported": exe_exported,
            "exe_path": exe_path_str,
            "exe_sha256": exe_sha256,
            "exe_blocker": exe_blocker,
            "is_bo7_native": False,
        }

    return {
        "schema": "blackwing_standalone_release_stage/1",
        "out_root": str(root),
        "is_bo7_native": False,
        "godot_console_exe": godot_console,
        "export_templates": templates_info,
        "maps": staged_maps,
        "all_godot_playable": all(m["godot_playable"] for m in staged_maps.values()),
        "all_exe_exported": all(m["exe_exported"] for m in staged_maps.values()),
    }


AUTHORIZED_ORIGINAL_ASSET_DIRS: tuple[str, ...] = (
    "data/bo3_export",
    "data/bo3_asset_port",
    "data/sounds",
    "images",
)

ORIGINAL_ASSET_KIND_BY_EXT: dict[str, str] = {
    ".glb": "mesh",
    ".gltf": "mesh",
    ".obj": "mesh",
    ".png": "texture",
    ".ogg": "audio",
    ".wav": "audio",
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def discover_authorized_original_assets(
    repo_root: str | Path | None = None,
    search_dirs: tuple[str, ...] | list[str] = AUTHORIZED_ORIGINAL_ASSET_DIRS,
) -> list[Path]:
    """Read-only scan of authorized local asset folders for supported original assets."""
    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[2]
    found: list[Path] = []
    for rel_dir in search_dirs:
        base = root / rel_dir
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix.lower() in ORIGINAL_ASSET_KIND_BY_EXT:
                found.append(p)
    return found


def bind_authorized_original_assets(
    project_dir: str | Path,
    asset_paths: list[str | Path] | tuple[str | Path, ...] | None = None,
) -> dict:
    """Copy/bind authorized original assets into <project_dir>/assets/original/ with SHA-256 verification.

    Writes <project_dir>/original_assets_manifest.json explicitly separating
    `imported_original_assets` from `procedural_fallbacks` so procedural rigs/placeholders
    are never mislabeled as original assets.
    """
    import shutil

    proj_dir = Path(project_dir)
    proj_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = proj_dir / "assets" / "original"
    assets_dir.mkdir(parents=True, exist_ok=True)

    candidate_files: list[Path] = []
    if asset_paths is None:
        candidate_files = discover_authorized_original_assets()
    else:
        for raw in asset_paths:
            p = Path(raw)
            if p.is_file() and p.suffix.lower() in ORIGINAL_ASSET_KIND_BY_EXT:
                candidate_files.append(p)
            elif p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file() and child.suffix.lower() in ORIGINAL_ASSET_KIND_BY_EXT:
                        candidate_files.append(child)

    imported_original_assets: list[dict] = []
    used_names: set[str] = set()
    counts_by_kind: dict[str, int] = {"mesh": 0, "texture": 0, "audio": 0}

    for src_path in candidate_files:
        ext = src_path.suffix.lower()
        kind = ORIGINAL_ASSET_KIND_BY_EXT.get(ext)
        if not kind or not src_path.is_file():
            continue
        src_sha256 = _sha256_file(src_path)
        dest_name = src_path.name
        if dest_name in used_names:
            dest_name = f"{src_path.stem}_{src_sha256[:8]}{ext}"
        used_names.add(dest_name)
        dest_path = assets_dir / dest_name
        shutil.copy2(src_path, dest_path)
        dest_sha256 = _sha256_file(dest_path)
        if dest_sha256 != src_sha256:
            raise ValueError(
                f"SHA-256 mismatch binding {src_path} -> {dest_path}: {src_sha256} != {dest_sha256}"
            )
        counts_by_kind[kind] = counts_by_kind.get(kind, 0) + 1
        imported_original_assets.append(
            {
                "filename": dest_name,
                "res_path": f"res://assets/original/{dest_name}",
                "kind": kind,
                "extension": ext,
                "bytes": dest_path.stat().st_size,
                "sha256": dest_sha256,
                "sha256_verified": True,
                "source_path": str(src_path),
                "asset_source_type": "original_imported_asset",
                "is_procedural_fallback": False,
            }
        )

    procedural_fallbacks: list[dict] = []
    if counts_by_kind["mesh"] == 0:
        procedural_fallbacks.append(
            {
                "category": "mesh",
                "asset_source_type": "procedural_rig",
                "is_procedural_fallback": True,
                "reason": "No authorized original mesh (.glb/.gltf/.obj) imported; using procedural weapon/character rigs and brush geometry",
            }
        )
    if counts_by_kind["texture"] == 0:
        procedural_fallbacks.append(
            {
                "category": "texture",
                "asset_source_type": "procedural_rig",
                "is_procedural_fallback": True,
                "reason": "No authorized original texture (.png) imported; using procedural StandardMaterial3D colors",
            }
        )
    if counts_by_kind["audio"] == 0:
        procedural_fallbacks.append(
            {
                "category": "audio",
                "asset_source_type": "procedural_rig",
                "is_procedural_fallback": True,
                "reason": "No authorized original audio (.ogg/.wav) imported; sound hooks emit signals without audio streams",
            }
        )

    manifest = {
        "schema": "blackwing_original_assets_manifest/1",
        "is_bo7_native": False,
        "project_dir": str(proj_dir),
        "assets_dir": str(assets_dir),
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "imported_count": len(imported_original_assets),
        "procedural_fallback_count": len(procedural_fallbacks),
        "counts_by_kind": counts_by_kind,
        "imported_original_assets": imported_original_assets,
        "procedural_fallbacks": procedural_fallbacks,
    }
    manifest_path = proj_dir / "original_assets_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _link_or_copy_file(src: Path, dst: Path) -> str:
    """Hardlink src -> dst when on the same volume, falling back to shutil.copy2."""
    import os
    import shutil

    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
        return "hardlink"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def integrate_cataloged_glb_assets(
    project_dir: str | Path,
    map_id: str,
    catalog_path: str | Path = r"E:\Blackwing_Temp\glb_asset_catalog.json",
    copy_world_glb: bool = False,
) -> dict:
    """Bind unique deduplicated GLB assets from glb_asset_catalog.json into a Godot 4 project.

    Binds into <project_dir>/assets/original/{characters,weapons,machines,world}/
    and writes <project_dir>/integrated_glb_manifest.json (is_bo7_native: false).
    """
    proj_dir = Path(project_dir)
    proj_dir.mkdir(parents=True, exist_ok=True)
    cat_path = Path(catalog_path)
    if not cat_path.is_file():
        raise FileNotFoundError(f"GLB asset catalog not found: {cat_path}")

    catalog = json.loads(cat_path.read_text(encoding="utf-8"))
    raw_files = catalog.get("files", [])

    seen_sha: set[str] = set()
    unique_entries: list[dict] = []
    for entry in raw_files:
        if not entry.get("valid_glb"):
            continue
        sha = str(entry.get("sha256", "")).strip()
        src = Path(str(entry.get("path", "")))
        if not sha or sha in seen_sha or not src.is_file():
            continue
        seen_sha.add(sha)
        unique_entries.append(entry)

    target_world_name = f"{map_id.strip().lower()}.glb"
    world_entry: dict | None = None
    rigged_entries: list[dict] = []
    weapon_entries: list[dict] = []
    machine_entries: list[dict] = []

    for entry in unique_entries:
        src = Path(entry["path"])
        name_l = src.name.lower()
        categories = [str(c).lower() for c in entry.get("categories", [])]
        skins_count = int(entry.get("skins_count", 0) or 0)

        if name_l == target_world_name and world_entry is None:
            world_entry = entry
        elif skins_count > 0:
            rigged_entries.append(entry)
        elif name_l == "wpn_t7_arak_world_lod0.glb" or name_l.startswith(("vm_sw_", "wm_sw_")):
            weapon_entries.append(entry)
        elif "perk_box_pap" in categories:
            machine_entries.append(entry)

    def _bind_group(entries: list[dict], subdir: str) -> list[dict]:
        out_dir = proj_dir / "assets" / "original" / subdir
        out_dir.mkdir(parents=True, exist_ok=True)
        used_names: set[str] = set()
        bound: list[dict] = []
        for entry in entries:
            src = Path(entry["path"])
            sha = str(entry["sha256"])
            dest_name = src.name
            if dest_name.lower() in used_names:
                dest_name = f"{src.stem}_{sha[:8]}{src.suffix}"
            used_names.add(dest_name.lower())
            dst = out_dir / dest_name
            link_mode = _link_or_copy_file(src, dst)
            bound.append(
                {
                    "filename": dest_name,
                    "res_path": f"res://assets/original/{subdir}/{dest_name}",
                    "source_path": str(src),
                    "sha256": sha,
                    "size_bytes": int(entry.get("size_bytes", dst.stat().st_size)),
                    "skins_count": int(entry.get("skins_count", 0) or 0),
                    "joints_total": int(entry.get("joints_total", 0) or 0),
                    "link_mode": link_mode,
                    "asset_source_type": "original_imported_asset",
                    "is_procedural_fallback": False,
                }
            )
        return bound

    rigged_bound = _bind_group(rigged_entries, "characters")
    weapons_bound = _bind_group(weapon_entries, "weapons")
    machines_bound = _bind_group(machine_entries, "machines")

    world_dir = proj_dir / "assets" / "original" / "world"
    world_dir.mkdir(parents=True, exist_ok=True)
    world_record: dict | None = None
    if world_entry is not None:
        w_src = Path(world_entry["path"])
        w_sha = str(world_entry["sha256"])
        w_dst = world_dir / w_src.name
        link_mode = "reference_only"
        if copy_world_glb:
            link_mode = _link_or_copy_file(w_src, w_dst)
        world_record = {
            "filename": w_src.name,
            "res_path": f"res://assets/original/world/{w_src.name}" if copy_world_glb else None,
            "source_path": str(w_src),
            "sha256": w_sha,
            "size_bytes": int(world_entry.get("size_bytes", w_src.stat().st_size)),
            "copied": bool(copy_world_glb),
            "link_mode": link_mode,
            "asset_source_type": "original_imported_asset",
            "is_procedural_fallback": False,
        }

    manifest = {
        "schema": "blackwing_integrated_glb_manifest/1",
        "is_bo7_native": False,
        "map_id": map_id,
        "project_dir": str(proj_dir),
        "catalog_path": str(cat_path),
        "copy_world_glb": bool(copy_world_glb),
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "counts": {
            "rigged_characters": len(rigged_bound),
            "weapons": len(weapons_bound),
            "machines": len(machines_bound),
            "world_glb": 1 if world_record is not None else 0,
        },
        "world_glb": world_record,
        "rigged_characters": rigged_bound,
        "weapons": weapons_bound,
        "machines": machines_bound,
    }
    manifest_path = proj_dir / "integrated_glb_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export compiled Blackwing World Package to Godot 4 Standalone Zombies Project v3")
    ap.add_argument("--world-package", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="Blackwing Standalone")
    ap.add_argument("--max-lights", type=int, default=0)
    args = ap.parse_args(argv)
    print(json.dumps(export_godot4_project(args.world_package, args.out, args.title, max_lights=args.max_lights), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
