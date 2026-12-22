"""Reusable Godot 4.3 78-joint animation retargeting & blending module (WP2).

Provides ``ANIMATION_RETARGET_GD``, a self-contained Godot 4.3 GDScript that:
- Auto-maps any real 78-joint ``Skeleton3D`` (by Treyarch/BO7 bone names or
  generic/fallback hierarchy).
- Builds a reusable skeletal ``AnimationLibrary`` with 6 states:
  ``idle``, ``walk``, ``run``, ``attack``, ``damage``, ``death``.
- Builds a first-person weapon ``AnimationLibrary`` with 4 states:
  ``fire``, ``recoil``, ``reload``, ``weapon_switch``.
- Implements ``play_blended(anim_player, state_name, blend_sec=0.18)`` for
  smooth cross-fade state transitions.
- Implements ``get_animation_provenance(anim_name)`` to distinguish
  ``"newly_created_procedural_retarget"`` from ``"original_imported_animation"``.
"""

from __future__ import annotations

from pathlib import Path

SKELETAL_STATES: tuple[str, ...] = (
    "idle",
    "walk",
    "run",
    "attack",
    "damage",
    "death",
)

WEAPON_STATES: tuple[str, ...] = (
    "fire",
    "recoil",
    "reload",
    "weapon_switch",
)

PROVENANCE_PROCEDURAL: str = "newly_created_procedural_retarget"
PROVENANCE_IMPORTED: str = "original_imported_animation"

ANIMATION_RETARGET_GD: str = r'''extends Node
class_name BlackwingAnimationRetarget

const PROVENANCE_PROCEDURAL := "newly_created_procedural_retarget"
const PROVENANCE_IMPORTED := "original_imported_animation"

const SKELETAL_STATES := ["idle", "walk", "run", "attack", "damage", "death"]
const WEAPON_STATES := ["fire", "recoil", "reload", "weapon_switch"]

var _provenance_registry: Dictionary = {}


func register_imported_animations(anim_player: AnimationPlayer) -> void:
	if anim_player == null:
		return
	var lib_names: Array[StringName] = anim_player.get_animation_library_list()
	for lib_name in lib_names:
		var lib: AnimationLibrary = anim_player.get_animation_library(lib_name)
		if lib == null:
			continue
		var prefix := "" if String(lib_name).is_empty() else (String(lib_name) + "/")
		for anim_key in lib.get_animation_list():
			var full_name := prefix + String(anim_key)
			if not _provenance_registry.has(full_name):
				_provenance_registry[full_name] = PROVENANCE_IMPORTED
			if prefix.is_empty() and not _provenance_registry.has(String(anim_key)):
				_provenance_registry[String(anim_key)] = PROVENANCE_IMPORTED


func _register_procedural(anim_name: String, library_name: String = "") -> void:
	_provenance_registry[anim_name] = PROVENANCE_PROCEDURAL
	if not library_name.is_empty():
		_provenance_registry[library_name + "/" + anim_name] = PROVENANCE_PROCEDURAL


func get_animation_provenance(anim_name: String) -> Dictionary:
	var source := PROVENANCE_IMPORTED
	if _provenance_registry.has(anim_name):
		source = String(_provenance_registry[anim_name])
	elif anim_name.find("/") != -1:
		var short_name := anim_name.get_slice("/", 1)
		if _provenance_registry.has(short_name):
			source = String(_provenance_registry[short_name])
	return {
		"animation_name": anim_name,
		"animation_source": source,
		"is_procedural_retarget": source == PROVENANCE_PROCEDURAL,
		"is_original_imported": source == PROVENANCE_IMPORTED,
	}


func _find_bone_by_candidates(skeleton: Skeleton3D, candidates: Array) -> int:
	var bone_count := skeleton.get_bone_count()
	for cand in candidates:
		var idx := skeleton.find_bone(String(cand))
		if idx != -1:
			return idx
	var lower_map: Dictionary = {}
	for i in range(bone_count):
		lower_map[skeleton.get_bone_name(i).to_lower()] = i
	for cand in candidates:
		var key := String(cand).to_lower()
		if lower_map.has(key):
			return int(lower_map[key])
	for cand in candidates:
		var key := String(cand).to_lower()
		for bname in lower_map.keys():
			if String(bname).find(key) != -1:
				return int(lower_map[bname])
	return -1


func _fallback_bone_by_depth(skeleton: Skeleton3D, target_depth: int, used: Dictionary) -> int:
	var bone_count := skeleton.get_bone_count()
	if bone_count <= 0:
		return -1
	var best_idx := -1
	var best_diff := 999999
	for i in range(bone_count):
		if used.has(i):
			continue
		var depth := 0
		var p := skeleton.get_bone_parent(i)
		while p != -1 and depth < 64:
			depth += 1
			p = skeleton.get_bone_parent(p)
		var diff := absi(depth - target_depth)
		if diff < best_diff:
			best_diff = diff
			best_idx = i
	return best_idx


func map_skeleton_bones(skeleton: Skeleton3D) -> Dictionary:
	var role_candidates := {
		"root": ["J_MainRoot", "Hips", "pelvis", "root", "TAG_ORIGIN"],
		"spine_lower": ["J_SpineLower", "Spine", "spine_01"],
		"spine_upper": ["J_SpineUpper", "Spine1", "spine_02"],
		"spine_chest": ["J_Spine4", "Spine2", "chest", "spine_03"],
		"neck": ["J_Neck", "J_Neck2", "Neck", "neck_01"],
		"head": ["J_Head", "Head", "head"],
		"shoulder_l": ["J_Shoulder_LE", "LeftArm", "upperarm_l", "J_Clavicle_LE"],
		"elbow_l": ["J_Elbow_LE", "LeftForeArm", "lowerarm_l"],
		"wrist_l": ["J_Wrist_LE", "LeftHand", "hand_l"],
		"shoulder_r": ["J_Shoulder_RI", "RightArm", "upperarm_r", "J_Clavicle_RI"],
		"elbow_r": ["J_Elbow_RI", "RightForeArm", "lowerarm_r"],
		"wrist_r": ["J_Wrist_RI", "RightHand", "hand_r"],
		"hip_l": ["J_Hip_LE", "LeftUpLeg", "thigh_l"],
		"knee_l": ["J_Knee_LE", "LeftLeg", "calf_l"],
		"ankle_l": ["J_Ankle_LE", "LeftFoot", "foot_l"],
		"hip_r": ["J_Hip_RI", "RightUpLeg", "thigh_r"],
		"knee_r": ["J_Knee_RI", "RightLeg", "calf_r"],
		"ankle_r": ["J_Ankle_RI", "RightFoot", "foot_r"],
	}
	var fallback_depths := {
		"root": 0,
		"spine_lower": 1,
		"spine_upper": 2,
		"spine_chest": 3,
		"neck": 4,
		"head": 5,
		"shoulder_l": 4,
		"elbow_l": 5,
		"wrist_l": 6,
		"shoulder_r": 4,
		"elbow_r": 5,
		"wrist_r": 6,
		"hip_l": 1,
		"knee_l": 2,
		"ankle_l": 3,
		"hip_r": 1,
		"knee_r": 2,
		"ankle_r": 3,
	}
	var mapped: Dictionary = {}
	var used: Dictionary = {}
	for role in role_candidates.keys():
		var idx := _find_bone_by_candidates(skeleton, role_candidates[role])
		if idx != -1:
			mapped[role] = idx
			used[idx] = true
	for role in role_candidates.keys():
		if not mapped.has(role):
			var fb := _fallback_bone_by_depth(skeleton, int(fallback_depths.get(role, 1)), used)
			if fb != -1:
				mapped[role] = fb
				used[fb] = true
	return mapped


func _add_bone_rot_keys(
	anim: Animation,
	skeleton: Skeleton3D,
	skeleton_path_str: String,
	bone_idx: int,
	keyframes: Array
) -> void:
	if bone_idx < 0 or bone_idx >= skeleton.get_bone_count():
		return
	var bone_name := skeleton.get_bone_name(bone_idx)
	var track_idx := anim.add_track(Animation.TYPE_ROTATION_3D)
	anim.track_set_path(track_idx, NodePath(skeleton_path_str + ":" + bone_name))
	var rest_quat := skeleton.get_bone_rest(bone_idx).basis.get_rotation_quaternion()
	for kf in keyframes:
		var t := float(kf[0])
		var euler_deg: Vector3 = kf[1]
		var delta_q := Quaternion.from_euler(Vector3(
			deg_to_rad(euler_deg.x),
			deg_to_rad(euler_deg.y),
			deg_to_rad(euler_deg.z)
		))
		anim.rotation_track_insert_key(track_idx, t, (rest_quat * delta_q).normalized())


func _add_bone_pos_keys(
	anim: Animation,
	skeleton: Skeleton3D,
	skeleton_path_str: String,
	bone_idx: int,
	keyframes: Array
) -> void:
	if bone_idx < 0 or bone_idx >= skeleton.get_bone_count():
		return
	var bone_name := skeleton.get_bone_name(bone_idx)
	var track_idx := anim.add_track(Animation.TYPE_POSITION_3D)
	anim.track_set_path(track_idx, NodePath(skeleton_path_str + ":" + bone_name))
	var rest_pos := skeleton.get_bone_rest(bone_idx).origin
	for kf in keyframes:
		var t := float(kf[0])
		var delta_p: Vector3 = kf[1]
		anim.position_track_insert_key(track_idx, t, rest_pos + delta_p)


func build_skeletal_animation_library(
	skeleton: Skeleton3D,
	skeleton_path: NodePath = NodePath(".")
) -> AnimationLibrary:
	var lib := AnimationLibrary.new()
	if skeleton == null or skeleton.get_bone_count() <= 0:
		return lib

	var bones := map_skeleton_bones(skeleton)
	var skel_str := String(skeleton_path)

	# 1. idle (2.0s loop)
	var idle := Animation.new()
	idle.length = 2.0
	idle.loop_mode = Animation.LOOP_LINEAR
	_add_bone_rot_keys(idle, skeleton, skel_str, int(bones.get("spine_upper", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[1.0, Vector3(3.5, 0.0, 0.0)],
		[2.0, Vector3(0.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(idle, skeleton, skel_str, int(bones.get("head", -1)), [
		[0.0, Vector3(0.0, -2.5, 0.0)],
		[1.0, Vector3(1.5, 2.5, 0.0)],
		[2.0, Vector3(0.0, -2.5, 0.0)],
	])
	_add_bone_rot_keys(idle, skeleton, skel_str, int(bones.get("shoulder_l", -1)), [
		[0.0, Vector3(4.0, 0.0, -6.0)],
		[1.0, Vector3(6.5, 0.0, -8.0)],
		[2.0, Vector3(4.0, 0.0, -6.0)],
	])
	_add_bone_rot_keys(idle, skeleton, skel_str, int(bones.get("shoulder_r", -1)), [
		[0.0, Vector3(4.0, 0.0, 6.0)],
		[1.0, Vector3(6.5, 0.0, 8.0)],
		[2.0, Vector3(4.0, 0.0, 6.0)],
	])
	lib.add_animation("idle", idle)
	_register_procedural("idle")

	# 2. walk (1.0s loop)
	var walk := Animation.new()
	walk.length = 1.0
	walk.loop_mode = Animation.LOOP_LINEAR
	_add_bone_pos_keys(walk, skeleton, skel_str, int(bones.get("root", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.25, Vector3(0.0, 0.04, 0.0)],
		[0.5, Vector3(0.0, 0.0, 0.0)],
		[0.75, Vector3(0.0, 0.04, 0.0)],
		[1.0, Vector3(0.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(walk, skeleton, skel_str, int(bones.get("hip_l", -1)), [
		[0.0, Vector3(22.0, 0.0, 0.0)],
		[0.5, Vector3(-20.0, 0.0, 0.0)],
		[1.0, Vector3(22.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(walk, skeleton, skel_str, int(bones.get("hip_r", -1)), [
		[0.0, Vector3(-20.0, 0.0, 0.0)],
		[0.5, Vector3(22.0, 0.0, 0.0)],
		[1.0, Vector3(-20.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(walk, skeleton, skel_str, int(bones.get("knee_l", -1)), [
		[0.0, Vector3(8.0, 0.0, 0.0)],
		[0.25, Vector3(32.0, 0.0, 0.0)],
		[0.5, Vector3(6.0, 0.0, 0.0)],
		[1.0, Vector3(8.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(walk, skeleton, skel_str, int(bones.get("knee_r", -1)), [
		[0.0, Vector3(6.0, 0.0, 0.0)],
		[0.5, Vector3(8.0, 0.0, 0.0)],
		[0.75, Vector3(32.0, 0.0, 0.0)],
		[1.0, Vector3(6.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(walk, skeleton, skel_str, int(bones.get("shoulder_l", -1)), [
		[0.0, Vector3(-16.0, 0.0, 0.0)],
		[0.5, Vector3(16.0, 0.0, 0.0)],
		[1.0, Vector3(-16.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(walk, skeleton, skel_str, int(bones.get("shoulder_r", -1)), [
		[0.0, Vector3(16.0, 0.0, 0.0)],
		[0.5, Vector3(-16.0, 0.0, 0.0)],
		[1.0, Vector3(16.0, 0.0, 0.0)],
	])
	lib.add_animation("walk", walk)
	_register_procedural("walk")

	# 3. run (0.65s loop)
	var run := Animation.new()
	run.length = 0.65
	run.loop_mode = Animation.LOOP_LINEAR
	_add_bone_pos_keys(run, skeleton, skel_str, int(bones.get("root", -1)), [
		[0.0, Vector3(0.0, -0.02, 0.0)],
		[0.16, Vector3(0.0, 0.08, 0.0)],
		[0.325, Vector3(0.0, -0.02, 0.0)],
		[0.49, Vector3(0.0, 0.08, 0.0)],
		[0.65, Vector3(0.0, -0.02, 0.0)],
	])
	_add_bone_rot_keys(run, skeleton, skel_str, int(bones.get("spine_lower", -1)), [
		[0.0, Vector3(14.0, -4.0, 0.0)],
		[0.325, Vector3(14.0, 4.0, 0.0)],
		[0.65, Vector3(14.0, -4.0, 0.0)],
	])
	_add_bone_rot_keys(run, skeleton, skel_str, int(bones.get("hip_l", -1)), [
		[0.0, Vector3(42.0, 0.0, 0.0)],
		[0.325, Vector3(-36.0, 0.0, 0.0)],
		[0.65, Vector3(42.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(run, skeleton, skel_str, int(bones.get("hip_r", -1)), [
		[0.0, Vector3(-36.0, 0.0, 0.0)],
		[0.325, Vector3(42.0, 0.0, 0.0)],
		[0.65, Vector3(-36.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(run, skeleton, skel_str, int(bones.get("elbow_l", -1)), [
		[0.0, Vector3(-45.0, 0.0, 0.0)],
		[0.325, Vector3(-25.0, 0.0, 0.0)],
		[0.65, Vector3(-45.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(run, skeleton, skel_str, int(bones.get("elbow_r", -1)), [
		[0.0, Vector3(-25.0, 0.0, 0.0)],
		[0.325, Vector3(-45.0, 0.0, 0.0)],
		[0.65, Vector3(-25.0, 0.0, 0.0)],
	])
	lib.add_animation("run", run)
	_register_procedural("run")

	# 4. attack (0.7s one-shot)
	var attack := Animation.new()
	attack.length = 0.7
	attack.loop_mode = Animation.LOOP_NONE
	_add_bone_rot_keys(attack, skeleton, skel_str, int(bones.get("spine_upper", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.2, Vector3(-10.0, -24.0, 0.0)],
		[0.4, Vector3(18.0, 28.0, 0.0)],
		[0.7, Vector3(0.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(attack, skeleton, skel_str, int(bones.get("shoulder_r", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.2, Vector3(-75.0, -20.0, 25.0)],
		[0.4, Vector3(65.0, 25.0, -15.0)],
		[0.7, Vector3(0.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(attack, skeleton, skel_str, int(bones.get("elbow_r", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.2, Vector3(-55.0, 0.0, 0.0)],
		[0.4, Vector3(-10.0, 0.0, 0.0)],
		[0.7, Vector3(0.0, 0.0, 0.0)],
	])
	lib.add_animation("attack", attack)
	_register_procedural("attack")

	# 5. damage (0.45s one-shot)
	var damage := Animation.new()
	damage.length = 0.45
	damage.loop_mode = Animation.LOOP_NONE
	_add_bone_rot_keys(damage, skeleton, skel_str, int(bones.get("spine_upper", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.12, Vector3(-22.0, 10.0, -6.0)],
		[0.45, Vector3(0.0, 0.0, 0.0)],
	])
	_add_bone_rot_keys(damage, skeleton, skel_str, int(bones.get("head", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.12, Vector3(-26.0, -12.0, 0.0)],
		[0.45, Vector3(0.0, 0.0, 0.0)],
	])
	lib.add_animation("damage", damage)
	_register_procedural("damage")

	# 6. death (1.1s one-shot)
	var death := Animation.new()
	death.length = 1.1
	death.loop_mode = Animation.LOOP_NONE
	_add_bone_pos_keys(death, skeleton, skel_str, int(bones.get("root", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.45, Vector3(0.0, -0.35, -0.15)],
		[1.1, Vector3(0.0, -0.88, -0.45)],
	])
	_add_bone_rot_keys(death, skeleton, skel_str, int(bones.get("root", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.5, Vector3(-42.0, 8.0, 12.0)],
		[1.1, Vector3(-88.0, 14.0, 18.0)],
	])
	_add_bone_rot_keys(death, skeleton, skel_str, int(bones.get("spine_upper", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[1.1, Vector3(22.0, 0.0, -10.0)],
	])
	_add_bone_rot_keys(death, skeleton, skel_str, int(bones.get("head", -1)), [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[1.1, Vector3(28.0, -15.0, 12.0)],
	])
	lib.add_animation("death", death)
	_register_procedural("death")

	return lib


func _add_value_keys(anim: Animation, track_path: String, keyframes: Array) -> void:
	var track_idx := anim.add_track(Animation.TYPE_VALUE)
	anim.track_set_path(track_idx, NodePath(track_path))
	for kf in keyframes:
		anim.track_insert_key(track_idx, float(kf[0]), kf[1])


func build_weapon_animation_library(
	weapon_node_path: NodePath = NodePath(".")
) -> AnimationLibrary:
	var lib := AnimationLibrary.new()
	var wp := String(weapon_node_path)

	# 1. fire (0.18s)
	var fire := Animation.new()
	fire.length = 0.18
	fire.loop_mode = Animation.LOOP_NONE
	_add_value_keys(fire, wp + ":position", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.04, Vector3(0.0, 0.015, 0.085)],
		[0.18, Vector3(0.0, 0.0, 0.0)],
	])
	_add_value_keys(fire, wp + ":rotation", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.04, Vector3(deg_to_rad(8.5), 0.0, deg_to_rad(-1.5))],
		[0.18, Vector3(0.0, 0.0, 0.0)],
	])
	lib.add_animation("fire", fire)
	_register_procedural("fire")

	# 2. recoil (0.28s)
	var recoil := Animation.new()
	recoil.length = 0.28
	recoil.loop_mode = Animation.LOOP_NONE
	_add_value_keys(recoil, wp + ":position", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.07, Vector3(0.0, 0.025, 0.12)],
		[0.18, Vector3(0.0, -0.008, 0.03)],
		[0.28, Vector3(0.0, 0.0, 0.0)],
	])
	_add_value_keys(recoil, wp + ":rotation", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.07, Vector3(deg_to_rad(13.0), deg_to_rad(1.5), deg_to_rad(-2.5))],
		[0.28, Vector3(0.0, 0.0, 0.0)],
	])
	lib.add_animation("recoil", recoil)
	_register_procedural("recoil")

	# 3. reload (1.4s)
	var reload := Animation.new()
	reload.length = 1.4
	reload.loop_mode = Animation.LOOP_NONE
	_add_value_keys(reload, wp + ":position", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.25, Vector3(-0.04, -0.14, 0.04)],
		[0.75, Vector3(-0.05, -0.18, 0.06)],
		[1.05, Vector3(-0.02, -0.08, 0.02)],
		[1.4, Vector3(0.0, 0.0, 0.0)],
	])
	_add_value_keys(reload, wp + ":rotation", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.25, Vector3(deg_to_rad(-22.0), deg_to_rad(12.0), deg_to_rad(32.0))],
		[0.75, Vector3(deg_to_rad(-28.0), deg_to_rad(14.0), deg_to_rad(38.0))],
		[1.05, Vector3(deg_to_rad(6.0), 0.0, deg_to_rad(8.0))],
		[1.4, Vector3(0.0, 0.0, 0.0)],
	])
	lib.add_animation("reload", reload)
	_register_procedural("reload")

	# 4. weapon_switch (0.55s)
	var weapon_switch := Animation.new()
	weapon_switch.length = 0.55
	weapon_switch.loop_mode = Animation.LOOP_NONE
	_add_value_keys(weapon_switch, wp + ":position", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.24, Vector3(0.02, -0.32, 0.08)],
		[0.32, Vector3(0.02, -0.32, 0.08)],
		[0.55, Vector3(0.0, 0.0, 0.0)],
	])
	_add_value_keys(weapon_switch, wp + ":rotation", [
		[0.0, Vector3(0.0, 0.0, 0.0)],
		[0.24, Vector3(deg_to_rad(-42.0), 0.0, deg_to_rad(14.0))],
		[0.55, Vector3(0.0, 0.0, 0.0)],
	])
	lib.add_animation("weapon_switch", weapon_switch)
	_register_procedural("weapon_switch")

	return lib


func _resolve_relative_path(anim_player: AnimationPlayer, target: Node) -> NodePath:
	if anim_player != null and target != null:
		var root := anim_player.get_node_or_null(anim_player.root_node)
		if root != null:
			return root.get_path_to(target)
	return NodePath(".")


func attach_skeletal_library(
	anim_player: AnimationPlayer,
	skeleton: Skeleton3D,
	library_name: String = ""
) -> AnimationLibrary:
	register_imported_animations(anim_player)
	var rel_path := _resolve_relative_path(anim_player, skeleton)
	var lib := build_skeletal_animation_library(skeleton, rel_path)
	if anim_player.has_animation_library(library_name):
		anim_player.remove_animation_library(library_name)
	anim_player.add_animation_library(library_name, lib)
	for s in SKELETAL_STATES:
		_register_procedural(String(s), library_name)
	return lib


func attach_weapon_library(
	anim_player: AnimationPlayer,
	weapon_node: Node3D,
	library_name: String = "weapon"
) -> AnimationLibrary:
	register_imported_animations(anim_player)
	var rel_path := _resolve_relative_path(anim_player, weapon_node)
	var lib := build_weapon_animation_library(rel_path)
	if anim_player.has_animation_library(library_name):
		anim_player.remove_animation_library(library_name)
	anim_player.add_animation_library(library_name, lib)
	for s in WEAPON_STATES:
		_register_procedural(String(s), library_name)
	return lib


func play_blended(
	anim_player: AnimationPlayer,
	state_name: String,
	blend_sec: float = 0.18,
	custom_speed: float = 1.0
) -> Dictionary:
	if anim_player == null:
		return {
			"ok": false,
			"error": "anim_player_null",
			"requested": state_name,
			"resolved": "",
			"blend_sec": blend_sec,
		}
	var resolved := ""
	if anim_player.has_animation(state_name):
		resolved = state_name
	elif anim_player.has_animation("weapon/" + state_name):
		resolved = "weapon/" + state_name
	else:
		return {
			"ok": false,
			"error": "animation_not_found",
			"requested": state_name,
			"resolved": "",
			"blend_sec": blend_sec,
		}
	var clamped_blend := maxf(0.0, blend_sec)
	anim_player.play(resolved, clamped_blend, custom_speed)
	return {
		"ok": true,
		"requested": state_name,
		"resolved": resolved,
		"blend_sec": clamped_blend,
		"provenance": get_animation_provenance(resolved),
	}
'''


def write_animation_retarget_script(dest_path: Path | str) -> Path:
    """Write ``ANIMATION_RETARGET_GD`` to ``dest_path`` and return the Path."""
    out = Path(dest_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ANIMATION_RETARGET_GD, encoding="utf-8")
    return out
