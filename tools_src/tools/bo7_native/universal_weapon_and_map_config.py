"""Blackwing Universal Zombies Gameplay Engine 2.0 — Weapon & Map-Config Framework.

Provides:
- Data-driven ``WEAPON_DEFINITIONS`` (M1911, MP40, Thundergun, Wunderwaffe DG-2,
  Staff of Ice, Ray Gun, A280 Blaster) with damage, clip, reserve, reload_time,
  recoil, pap_name, pap_damage_mult, and matched ``.glb`` filenames.
- ``DEFAULT_MAP_CONFIG`` and ``build_map_config()`` for universal map setup.
- ``ENGINE2_GAMEPLAY_GD`` (Godot 4.3 GDScript) implementing:
    * Data-driven weapon switching, firing, recoil, reload, ammo, and
      Pack-a-Punch tier upgrades.
    * Interactive Perk Machine purchase, Mystery Box weighted roll, and
      Pack-a-Punch upgrade.
    * Boss AI state machine (``patrol -> charge -> special_attack -> staggered -> defeated``)
      with weakpoint damage multiplier.
    * Ordered multi-step Easter egg tracker enforcing step order and granting
      the final reward.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

COD_INCHES_TO_METERS: float = 0.0254

ENTITY_BINDING_CATEGORIES: tuple[str, ...] = (
    "zombie_spawners",
    "player_spawns",
    "doors",
    "power_switches",
    "perk_machines",
    "mystery_boxes",
    "pack_a_punch",
    "teleporters",
    "traps",
    "easter_egg_triggers",
)

_PERK_KEYWORDS: tuple[str, ...] = (
    "juggernog",
    "quick revive",
    "speed cola",
    "double tap",
    "mule kick",
    "stamin-up",
    "staminup",
    "deadshot",
    "phd",
    "widow",
    "electric cherry",
    "vulture",
    "tombstone",
    "vending_",
    "perk_",
)

WEAPON_DEFINITIONS: dict[str, dict[str, Any]] = {
    "m1911": {
        "id": "m1911",
        "name": "M1911",
        "damage": 35.0,
        "clip": 8,
        "reserve": 80,
        "reload_time": 1.6,
        "recoil": 0.12,
        "pap_name": "Mustang & Sally",
        "pap_damage_mult": 3.0,
        "glb_filename": "vm_sw_dl44.glb",
        "world_glb_filename": "wm_sw_dl44.glb",
        "box_weight": 15,
    },
    "mp40": {
        "id": "mp40",
        "name": "MP40",
        "damage": 55.0,
        "clip": 32,
        "reserve": 192,
        "reload_time": 2.1,
        "recoil": 0.08,
        "pap_name": "The Afterburner",
        "pap_damage_mult": 2.2,
        "glb_filename": "vm_sw_e11.glb",
        "world_glb_filename": "wm_sw_e11.glb",
        "box_weight": 25,
    },
    "thundergun": {
        "id": "thundergun",
        "name": "Thundergun",
        "damage": 1200.0,
        "clip": 2,
        "reserve": 12,
        "reload_time": 3.2,
        "recoil": 0.45,
        "pap_name": "Zeus Cannon",
        "pap_damage_mult": 2.5,
        "glb_filename": "vm_sw_z6.glb",
        "world_glb_filename": "wm_sw_z6.glb",
        "box_weight": 5,
    },
    "wunderwaffe_dg2": {
        "id": "wunderwaffe_dg2",
        "name": "Wunderwaffe DG-2",
        "damage": 950.0,
        "clip": 3,
        "reserve": 15,
        "reload_time": 3.5,
        "recoil": 0.28,
        "pap_name": "Wunderwaffe DG-3 JZ",
        "pap_damage_mult": 2.4,
        "glb_filename": "vm_sw_dc15x.glb",
        "world_glb_filename": "wm_sw_dc15x.glb",
        "box_weight": 6,
    },
    "staff_of_ice": {
        "id": "staff_of_ice",
        "name": "Staff of Ice",
        "damage": 850.0,
        "clip": 6,
        "reserve": 36,
        "reload_time": 2.8,
        "recoil": 0.18,
        "pap_name": "Ull's Arrow",
        "pap_damage_mult": 2.6,
        "glb_filename": "vm_sw_cycler.glb",
        "world_glb_filename": "wm_sw_cycler.glb",
        "box_weight": 6,
    },
    "ray_gun": {
        "id": "ray_gun",
        "name": "Ray Gun",
        "damage": 420.0,
        "clip": 20,
        "reserve": 160,
        "reload_time": 2.4,
        "recoil": 0.16,
        "pap_name": "Porter's X2 Ray Gun",
        "pap_damage_mult": 2.3,
        "glb_filename": "vm_sw_rg4d.glb",
        "world_glb_filename": "wm_sw_rg4d.glb",
        "box_weight": 8,
    },
    "a280_blaster": {
        "id": "a280_blaster",
        "name": "A280 Blaster",
        "damage": 75.0,
        "clip": 30,
        "reserve": 240,
        "reload_time": 1.9,
        "recoil": 0.10,
        "pap_name": "A280-CFE Hyperion",
        "pap_damage_mult": 2.4,
        "glb_filename": "vm_sw_a280.glb",
        "world_glb_filename": "wm_sw_a280.glb",
        "box_weight": 20,
    },
}

DEFAULT_PERK_DEFINITIONS: dict[str, dict[str, Any]] = {
    "juggernog": {"name": "Juggernog", "cost": 2500, "max_health": 250.0},
    "speed_cola": {"name": "Speed Cola", "cost": 3000, "reload_mult": 0.5},
    "double_tap": {"name": "Double Tap", "cost": 2000, "damage_mult": 1.5},
    "quick_revive": {"name": "Quick Revive", "cost": 1500, "revive_bonus": 1},
}

DEFAULT_MAP_CONFIG: dict[str, Any] = {
    "engine_version": "2.0",
    "starting_points": 10000,
    "starting_weapon": "a280_blaster",
    "secondary_weapon": "m1911",
    "mystery_box_cost": 950,
    "pack_a_punch_cost": 5000,
    "boss_config": {
        "name": "Great Turkey Guardian",
        "glb_filename": "zm_harvest_great_turkey.glb",
        "max_health": 2000.0,
        "weakpoint_mult": 2.5,
    },
    "easter_egg_steps": [
        "activate_power",
        "charge_ritual_altar",
        "defeat_boss_guardian",
    ],
}


def get_weapon_definitions() -> dict[str, dict[str, Any]]:
    """Return a deep copy of ``WEAPON_DEFINITIONS``."""
    return copy.deepcopy(WEAPON_DEFINITIONS)


def cod_inches_to_godot_meters(origin: list[float] | tuple[float, ...]) -> list[float]:
    """Convert a CoD Z-up inch coordinate ``[x, y, z]`` to Godot Y-up meters.

    CoD uses Z-up inches ``(x, y, z)``. Godot uses Y-up right-handed meters
    ``(x * 0.0254, z * 0.0254, -y * 0.0254)``.
    """
    if len(origin) < 3:
        return [0.0, 0.0, 0.0]
    cx, cy, cz = float(origin[0]), float(origin[1]), float(origin[2])
    return [
        round(cx * COD_INCHES_TO_METERS, 6),
        round(cz * COD_INCHES_TO_METERS, 6),
        round(-cy * COD_INCHES_TO_METERS, 6),
    ]


def _classify_map_entity(ent: dict[str, Any]) -> str | None:
    """Classify a raw converted map entity into a gameplay binding category."""
    classname = str(ent.get("classname") or "").strip().lower()
    targetname = str(ent.get("targetname") or "").strip().lower()
    purpose = str(ent.get("purpose") or "").strip().lower()

    if classname == "misc_zm_spawner" or "spawner" in classname:
        return "zombie_spawners"
    if classname == "info_player_start" or classname.startswith("info_player_"):
        return "player_spawns"
    if classname == "func_door" or purpose == "door":
        return "doors"
    if classname == "trigger_teleport" or targetname.startswith("pad_pad") or "teleport" in targetname:
        return "teleporters"

    # Explicit gameplay targetname / classname matching
    combined = f"{classname} {targetname}"
    if any(k in combined for k in ("pack_a_punch", "vending_packapunch", "upgrade_machine")) or targetname == "pap":
        return "pack_a_punch"
    if any(k in combined for k in ("mystery_box", "magic_box", "treasure_chest", "box_spawn")):
        return "mystery_boxes"
    if any(k in combined for k in ("power_switch", "use_elec_switch", "elec_switch", "power_trigger", "generator_")):
        return "power_switches"
    if any(k in combined for k in ("electric_trap", "fire_trap", "turret_trap", "flinger_trap", "zm_trap")) or targetname.startswith("trap_"):
        return "traps"
    if any(k in combined for k in ("easter_egg", "ee_trigger", "ritual_altar", "staff_pedestal", "meteor_ee", "song_ee")) or targetname.startswith("ee_"):
        return "easter_egg_triggers"
    if any(k in targetname for k in _PERK_KEYWORDS):
        return "perk_machines"
    return None


def bind_real_map_entities_to_config(
    map_name: str,
    entities_json_path: str,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read a real converted map entity JSON and bind its world-space gameplay entities.

    Extracts ``zombie_spawners``, ``player_spawns``, ``doors``, ``power_switches``,
    ``perk_machines``, ``mystery_boxes``, ``pack_a_punch``, ``teleporters``,
    ``traps``, and ``easter_egg_triggers`` with both original CoD inch coordinates
    (``cod_origin``) and Godot 4.3 Y-up meter coordinates (``godot_origin``).
    """
    src_path = Path(entities_json_path)
    raw_bytes = src_path.read_bytes()
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    raw_entities = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(raw_entities, list):
        raise ValueError(f"Expected list of entities in {entities_json_path}")

    bound: dict[str, list[dict[str, Any]]] = {cat: [] for cat in ENTITY_BINDING_CATEGORIES}
    for ent in raw_entities:
        if not isinstance(ent, dict):
            continue
        category = _classify_map_entity(ent)
        if category is None:
            continue
        raw_origin = ent.get("origin") or [0.0, 0.0, 0.0]
        cod_origin = [float(raw_origin[0]), float(raw_origin[1]), float(raw_origin[2])]
        raw_angles = ent.get("angles") or [0.0, 0.0, 0.0]
        angles = [float(raw_angles[0]), float(raw_angles[1]), float(raw_angles[2])]
        bound[category].append(
            {
                "classname": str(ent.get("classname") or ""),
                "targetname": str(ent.get("targetname") or ""),
                "model": str(ent.get("model") or ""),
                "cod_origin": cod_origin,
                "godot_origin": cod_inches_to_godot_meters(cod_origin),
                "angles": angles,
            }
        )

    entity_counts = {cat: len(bound[cat]) for cat in ENTITY_BINDING_CATEGORIES}
    entity_binding_source = {
        "path": str(src_path),
        "sha256": sha256_hex,
        "total_raw_entities": len(raw_entities),
    }

    cfg = build_map_config(map_name, overrides=overrides)
    cfg["map_entities"] = bound
    cfg["entity_counts"] = entity_counts
    cfg["entity_binding_source"] = entity_binding_source
    return cfg


def build_map_config(
    map_name: str,
    overrides: dict[str, Any] | None = None,
    entities_json_path: str | None = None,
) -> dict[str, Any]:
    """Build a complete Engine 2.0 map configuration dictionary."""
    if entities_json_path is not None:
        return bind_real_map_entities_to_config(
            map_name=map_name,
            entities_json_path=entities_json_path,
            overrides=overrides,
        )
    cfg = copy.deepcopy(DEFAULT_MAP_CONFIG)
    cfg["map_name"] = map_name
    cfg["weapons"] = get_weapon_definitions()
    cfg["perks"] = copy.deepcopy(DEFAULT_PERK_DEFINITIONS)
    cfg["entity_binding_source"] = None
    cfg["entity_counts"] = {}
    if overrides:
        cfg.update(overrides)
    return cfg


def export_map_config_json(
    map_name: str,
    overrides: dict[str, Any] | None = None,
    entities_json_path: str | None = None,
) -> str:
    """Serialize a map config to formatted JSON."""
    return json.dumps(
        build_map_config(map_name, overrides=overrides, entities_json_path=entities_json_path),
        indent=2,
    )


ENGINE2_GAMEPLAY_GD: str = r'''extends Node3D
class_name Engine2GameplayController

## Blackwing Universal Zombies Gameplay Engine 2.0 Controller (Godot 4.3)
## Handles data-driven weapons, Perk Machine, Mystery Box, Pack-a-Punch,
## Boss AI state machine (patrol -> charge -> special_attack -> staggered -> defeated),
## and ordered multi-step Easter egg progression.

const BOSS_VALID_TRANSITIONS: Dictionary = {
	"patrol": ["charge", "defeated"],
	"charge": ["special_attack", "staggered", "defeated"],
	"special_attack": ["staggered", "patrol", "defeated"],
	"staggered": ["patrol", "charge", "defeated"],
	"defeated": [],
}

const WEAPON_RARITY_TIERS: Array[String] = ["common", "uncommon", "rare", "epic", "legendary"]
const WEAPON_RARITY_MULTIPLIERS: Dictionary = {
	"common": 1.0,
	"uncommon": 1.25,
	"rare": 1.5,
	"epic": 2.0,
	"legendary": 2.5,
}

var weapon_definitions: Dictionary = {
	"m1911": {
		"id": "m1911", "name": "M1911", "damage": 35.0, "clip": 8, "reserve": 80,
		"reload_time": 1.6, "recoil": 0.12, "pap_name": "Mustang & Sally",
		"pap_damage_mult": 3.0, "glb_filename": "vm_sw_dl44.glb", "box_weight": 15,
	},
	"mp40": {
		"id": "mp40", "name": "MP40", "damage": 55.0, "clip": 32, "reserve": 192,
		"reload_time": 2.1, "recoil": 0.08, "pap_name": "The Afterburner",
		"pap_damage_mult": 2.2, "glb_filename": "vm_sw_e11.glb", "box_weight": 25,
	},
	"thundergun": {
		"id": "thundergun", "name": "Thundergun", "damage": 1200.0, "clip": 2, "reserve": 12,
		"reload_time": 3.2, "recoil": 0.45, "pap_name": "Zeus Cannon",
		"pap_damage_mult": 2.5, "glb_filename": "vm_sw_z6.glb", "box_weight": 5,
	},
	"wunderwaffe_dg2": {
		"id": "wunderwaffe_dg2", "name": "Wunderwaffe DG-2", "damage": 950.0, "clip": 3, "reserve": 15,
		"reload_time": 3.5, "recoil": 0.28, "pap_name": "Wunderwaffe DG-3 JZ",
		"pap_damage_mult": 2.4, "glb_filename": "vm_sw_dc15x.glb", "box_weight": 6,
	},
	"staff_of_ice": {
		"id": "staff_of_ice", "name": "Staff of Ice", "damage": 850.0, "clip": 6, "reserve": 36,
		"reload_time": 2.8, "recoil": 0.18, "pap_name": "Ull's Arrow",
		"pap_damage_mult": 2.6, "glb_filename": "vm_sw_cycler.glb", "box_weight": 6,
	},
	"ray_gun": {
		"id": "ray_gun", "name": "Ray Gun", "damage": 420.0, "clip": 20, "reserve": 160,
		"reload_time": 2.4, "recoil": 0.16, "pap_name": "Porter's X2 Ray Gun",
		"pap_damage_mult": 2.3, "glb_filename": "vm_sw_rg4d.glb", "box_weight": 8,
	},
	"a280_blaster": {
		"id": "a280_blaster", "name": "A280 Blaster", "damage": 75.0, "clip": 30, "reserve": 240,
		"reload_time": 1.9, "recoil": 0.10, "pap_name": "A280-CFE Hyperion",
		"pap_damage_mult": 2.4, "glb_filename": "vm_sw_a280.glb", "box_weight": 20,
	},
}

var perk_definitions: Dictionary = {
	"juggernog": {"name": "Juggernog", "cost": 2500, "max_health": 250.0},
	"speed_cola": {"name": "Speed Cola", "cost": 3000, "reload_mult": 0.5},
	"double_tap": {"name": "Double Tap", "cost": 2000, "damage_mult": 1.5},
	"quick_revive": {"name": "Quick Revive", "cost": 1500, "revive_bonus": 1},
}

# Player & weapon inventory state
var round_num: int = 1
var points: int = 12000
var max_health: float = 100.0
var health: float = 100.0
var reload_speed_mult: float = 1.0
var damage_mult: float = 1.0
var perks_owned: Array[String] = []

var inventory: Array[Dictionary] = []
var active_slot: int = 0
var weapon_rarity: String = "common"
var box_deck: Array[String] = []
var box_deck_reshuffle_count: int = 0
var recoil_pitch: float = 0.0
var is_reloading: bool = false
var weapon_mount: Node3D = null
var mounted_weapon_node: Node3D = null

# Boss AI state machine
var boss_node: Node3D = null
var boss_skeleton: Skeleton3D = null
var boss_anim_player: AnimationPlayer = null
var boss_state: String = "patrol"
var boss_max_health: float = 2000.0
var boss_health: float = 2000.0
var boss_weakpoint_mult: float = 2.5
var boss_state_history: Array[String] = ["patrol"]

# Ordered multi-step Easter egg tracker
var ee_steps: Array[String] = [
	"activate_power",
	"charge_ritual_altar",
	"defeat_boss_guardian",
]
var ee_current_index: int = 0
var ee_completed: bool = false
var ee_reward_granted: bool = false
var ee_reward_name: String = ""

# Bound real-world map entities
var map_entities_root: Node3D = null
var active_map_name: String = ""
var bound_zombie_spawners: Array[Dictionary] = []
var bound_player_spawns: Array[Dictionary] = []
var bound_doors: Array[Dictionary] = []
var bound_perk_machines: Array[Dictionary] = []
var bound_teleporters: Array[Dictionary] = []
var unlocked_zones: Array[String] = ["spawn_zone"]
var spawned_zombies: Array[Node3D] = []
var player_position: Vector3 = Vector3.ZERO
var last_entity_audit: Dictionary = {}


func _ready() -> void:
	if weapon_mount == null:
		weapon_mount = Node3D.new()
		weapon_mount.name = "WeaponMount"
		add_child(weapon_mount)
	if inventory.is_empty():
		give_weapon("a280_blaster", true)
		give_weapon("m1911", false)


func load_config_json(json_path: String) -> bool:
	if not FileAccess.file_exists(json_path):
		return false
	var raw := FileAccess.get_file_as_string(json_path)
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		return false
	var cfg: Dictionary = parsed
	if cfg.has("weapons") and typeof(cfg["weapons"]) == TYPE_DICTIONARY:
		weapon_definitions = cfg["weapons"]
	if cfg.has("perks") and typeof(cfg["perks"]) == TYPE_DICTIONARY:
		perk_definitions = cfg["perks"]
	if cfg.has("starting_points"):
		points = int(cfg["starting_points"])
	if cfg.has("easter_egg_steps") and typeof(cfg["easter_egg_steps"]) == TYPE_ARRAY:
		ee_steps.clear()
		for s in cfg["easter_egg_steps"]:
			ee_steps.append(str(s))
	return true


func give_weapon(weapon_id: String, equip_now: bool = true) -> Dictionary:
	if not weapon_definitions.has(weapon_id):
		return {"ok": false, "error": "unknown_weapon"}
	var def: Dictionary = weapon_definitions[weapon_id]
	var inst: Dictionary = {
		"id": weapon_id,
		"display_name": str(def.get("name", weapon_id)),
		"clip": int(def.get("clip", 10)),
		"max_clip": int(def.get("clip", 10)),
		"reserve": int(def.get("reserve", 60)),
		"damage": float(def.get("damage", 30.0)),
		"reload_time": float(def.get("reload_time", 2.0)),
		"recoil": float(def.get("recoil", 0.1)),
		"pap_tier": 0,
		"pap_name": str(def.get("pap_name", weapon_id + " Upgraded")),
		"pap_damage_mult": float(def.get("pap_damage_mult", 2.0)),
		"rarity": "common",
		"rarity_mult": 1.0,
		"glb_filename": str(def.get("glb_filename", "")),
	}
	if inventory.size() < 2:
		inventory.append(inst)
		if equip_now:
			active_slot = inventory.size() - 1
			weapon_rarity = str(inst["rarity"])
	else:
		inventory[active_slot] = inst
		weapon_rarity = str(inst["rarity"])
	return {"ok": true, "slot": active_slot, "weapon": inst}


func get_active_weapon() -> Dictionary:
	if inventory.is_empty():
		return {}
	return inventory[clampi(active_slot, 0, inventory.size() - 1)]


func switch_weapon(slot_index: int) -> Dictionary:
	if slot_index < 0 or slot_index >= inventory.size():
		return {"ok": false, "error": "invalid_slot"}
	active_slot = slot_index
	weapon_rarity = str(inventory[active_slot].get("rarity", "common"))
	is_reloading = false
	recoil_pitch = 0.0
	if weapon_mount != null:
		weapon_mount.rotation.x = 0.0
	return {"ok": true, "active_slot": active_slot, "weapon_id": inventory[active_slot]["id"]}


func mount_weapon_glb(abs_glb_path: String) -> Dictionary:
	if not FileAccess.file_exists(abs_glb_path):
		return {"ok": false, "error": "missing_glb", "path": abs_glb_path}
	if weapon_mount == null:
		weapon_mount = Node3D.new()
		weapon_mount.name = "WeaponMount"
		add_child(weapon_mount)
	if mounted_weapon_node != null and is_instance_valid(mounted_weapon_node):
		mounted_weapon_node.queue_free()
		mounted_weapon_node = null
	var gltf := GLTFDocument.new()
	var state := GLTFState.new()
	var err := gltf.append_from_file(abs_glb_path, state)
	if err != OK:
		return {"ok": false, "error": "gltf_append_failed", "code": err}
	var scene_root := gltf.generate_scene(state)
	if scene_root == null:
		return {"ok": false, "error": "gltf_generate_failed"}
	mounted_weapon_node = scene_root as Node3D
	if mounted_weapon_node == null:
		mounted_weapon_node = Node3D.new()
		mounted_weapon_node.add_child(scene_root)
	mounted_weapon_node.name = "MountedWeaponGLB"
	weapon_mount.add_child(mounted_weapon_node)
	return {"ok": true, "node_name": mounted_weapon_node.name, "child_count": mounted_weapon_node.get_child_count()}


func fire_weapon() -> Dictionary:
	var w := get_active_weapon()
	if w.is_empty():
		return {"fired": false, "reason": "no_weapon"}
	if is_reloading:
		return {"fired": false, "reason": "reloading"}
	if int(w["clip"]) <= 0:
		return {"fired": false, "reason": "empty_clip"}
	w["clip"] = int(w["clip"]) - 1
	var recoil_step: float = float(w["recoil"])
	recoil_pitch = clampf(recoil_pitch + recoil_step, 0.0, 0.85)
	if weapon_mount != null:
		weapon_mount.rotation.x = recoil_pitch
	var rarity_key: String = str(w.get("rarity", weapon_rarity))
	var rarity_mult: float = float(WEAPON_RARITY_MULTIPLIERS.get(rarity_key, 1.0))
	var effective_damage: float = float(w["damage"]) * damage_mult * rarity_mult
	return {
		"fired": true,
		"weapon_id": w["id"],
		"damage": effective_damage,
		"rarity": rarity_key,
		"rarity_mult": rarity_mult,
		"clip": w["clip"],
		"reserve": w["reserve"],
		"recoil_pitch": recoil_pitch,
	}


func reload_weapon() -> Dictionary:
	var w := get_active_weapon()
	if w.is_empty():
		return {"reloaded": false, "reason": "no_weapon"}
	var needed: int = int(w["max_clip"]) - int(w["clip"])
	if needed <= 0:
		return {"reloaded": false, "reason": "clip_full"}
	if int(w["reserve"]) <= 0:
		return {"reloaded": false, "reason": "no_reserve"}
	is_reloading = true
	var loaded: int = mini(needed, int(w["reserve"]))
	w["clip"] = int(w["clip"]) + loaded
	w["reserve"] = int(w["reserve"]) - loaded
	var effective_time: float = float(w["reload_time"]) * reload_speed_mult
	is_reloading = false
	recoil_pitch = 0.0
	if weapon_mount != null:
		weapon_mount.rotation.x = 0.0
	return {
		"reloaded": true,
		"weapon_id": w["id"],
		"clip": w["clip"],
		"reserve": w["reserve"],
		"reload_time": effective_time,
	}


func purchase_perk(perk_id: String) -> Dictionary:
	if not perk_definitions.has(perk_id):
		return {"ok": false, "reason": "unknown_perk"}
	if perks_owned.has(perk_id):
		return {"ok": false, "reason": "already_owned"}
	var pdef: Dictionary = perk_definitions[perk_id]
	var cost: int = int(pdef.get("cost", 2500))
	if points < cost:
		return {"ok": false, "reason": "insufficient_points", "points": points, "cost": cost}
	points -= cost
	perks_owned.append(perk_id)
	if pdef.has("max_health"):
		max_health = float(pdef["max_health"])
		health = max_health
	if pdef.has("reload_mult"):
		reload_speed_mult = minf(reload_speed_mult, float(pdef["reload_mult"]))
	if pdef.has("damage_mult"):
		damage_mult *= float(pdef["damage_mult"])
	return {"ok": true, "perk_id": perk_id, "points_remaining": points, "perks_owned": perks_owned.duplicate()}


func roll_mystery_box(cost: int = 950, rng_seed: int = 42) -> Dictionary:
	if points < cost:
		return {"ok": false, "reason": "insufficient_points", "points": points}
	points -= cost
	var keys := weapon_definitions.keys()
	keys.sort()
	var total_weight: int = 0
	for k in keys:
		total_weight += int(weapon_definitions[k].get("box_weight", 10))
	var rng := RandomNumberGenerator.new()
	if rng_seed >= 0:
		rng.seed = rng_seed
	else:
		rng.randomize()
	var pick := rng.randi_range(1, maxi(total_weight, 1))
	var acc: int = 0
	var chosen_id: String = str(keys[0])
	for k in keys:
		acc += int(weapon_definitions[k].get("box_weight", 10))
		if pick <= acc:
			chosen_id = str(k)
			break
	give_weapon(chosen_id, true)
	return {"ok": true, "weapon_id": chosen_id, "points_remaining": points}


func _refill_box_deck(rng_seed: int = -1) -> void:
	var keys: Array = weapon_definitions.keys()
	keys.sort()
	var deck: Array[String] = []
	for k in keys:
		deck.append(str(k))
	var rng := RandomNumberGenerator.new()
	if rng_seed >= 0:
		rng.seed = rng_seed + box_deck_reshuffle_count
	else:
		rng.randomize()
	for i in range(deck.size() - 1, 0, -1):
		var j := rng.randi_range(0, i)
		var tmp: String = deck[i]
		deck[i] = deck[j]
		deck[j] = tmp
	box_deck = deck
	box_deck_reshuffle_count += 1


func roll_mystery_box_no_repeat(cost: int = 950, rng_seed: int = -1) -> Dictionary:
	if points < cost:
		return {"ok": false, "reason": "insufficient_points", "points": points}
	if weapon_definitions.is_empty():
		return {"ok": false, "reason": "no_weapons"}
	points -= cost
	var reshuffled: bool = false
	if box_deck.is_empty():
		_refill_box_deck(rng_seed)
		reshuffled = true
	var chosen_id: String = str(box_deck.pop_back())
	give_weapon(chosen_id, true)
	return {
		"ok": true,
		"weapon_id": chosen_id,
		"points_remaining": points,
		"deck_remaining": box_deck.size(),
		"reshuffled": reshuffled,
		"reshuffle_count": box_deck_reshuffle_count,
	}


func get_weapon_rarity_multiplier(rarity_name: String = "") -> float:
	var key: String = rarity_name if rarity_name != "" else weapon_rarity
	return float(WEAPON_RARITY_MULTIPLIERS.get(key, 1.0))


func upgrade_weapon_rarity(target_rarity: String = "") -> Dictionary:
	var w := get_active_weapon()
	if w.is_empty():
		return {"ok": false, "reason": "no_weapon"}
	var current_rarity: String = str(w.get("rarity", weapon_rarity))
	var cur_idx: int = WEAPON_RARITY_TIERS.find(current_rarity)
	if cur_idx < 0:
		cur_idx = 0
		current_rarity = "common"
	var next_rarity: String = ""
	if target_rarity != "":
		var target_idx: int = WEAPON_RARITY_TIERS.find(target_rarity)
		if target_idx < 0:
			return {"ok": false, "reason": "invalid_rarity", "target_rarity": target_rarity}
		if target_idx <= cur_idx:
			return {
				"ok": false,
				"reason": "not_an_upgrade",
				"current_rarity": current_rarity,
				"target_rarity": target_rarity,
			}
		next_rarity = target_rarity
	else:
		if cur_idx >= WEAPON_RARITY_TIERS.size() - 1:
			return {"ok": false, "reason": "max_rarity", "weapon_rarity": current_rarity}
		next_rarity = WEAPON_RARITY_TIERS[cur_idx + 1]
	var mult: float = float(WEAPON_RARITY_MULTIPLIERS[next_rarity])
	w["rarity"] = next_rarity
	w["rarity_mult"] = mult
	weapon_rarity = next_rarity
	return {
		"ok": true,
		"weapon_id": w["id"],
		"previous_rarity": current_rarity,
		"weapon_rarity": next_rarity,
		"rarity_mult": mult,
		"effective_damage": float(w["damage"]) * damage_mult * mult,
	}


func use_pack_a_punch(cost: int = 5000) -> Dictionary:
	var w := get_active_weapon()
	if w.is_empty():
		return {"ok": false, "reason": "no_weapon"}
	if int(w["pap_tier"]) >= 3:
		return {"ok": false, "reason": "max_tier"}
	if points < cost:
		return {"ok": false, "reason": "insufficient_points", "points": points}
	points -= cost
	w["pap_tier"] = int(w["pap_tier"]) + 1
	w["display_name"] = str(w["pap_name"])
	w["damage"] = float(w["damage"]) * float(w["pap_damage_mult"])
	w["max_clip"] = int(round(float(w["max_clip"]) * 1.5))
	w["clip"] = int(w["max_clip"])
	w["reserve"] = int(w["max_clip"]) * 6
	return {
		"ok": true,
		"weapon_id": w["id"],
		"display_name": w["display_name"],
		"pap_tier": w["pap_tier"],
		"damage": w["damage"],
		"points_remaining": points,
	}


func _find_first_skeleton(node: Node) -> Skeleton3D:
	if node is Skeleton3D:
		return node as Skeleton3D
	for child in node.get_children():
		var found := _find_first_skeleton(child)
		if found != null:
			return found
	return null


func _ensure_boss_animations(target_root: Node3D, skel: Skeleton3D) -> AnimationPlayer:
	var ap := AnimationPlayer.new()
	ap.name = "BossAnimPlayer"
	target_root.add_child(ap)
	var lib := AnimationLibrary.new()
	var bone_path := NodePath(str(target_root.get_path_to(skel)))
	var bone_name := skel.get_bone_name(0) if skel.get_bone_count() > 0 else "Root"
	var clip_names: Array[String] = ["idle", "walk", "run", "attack", "damage", "death"]
	for i in range(clip_names.size()):
		var clip_name: String = clip_names[i]
		var anim := Animation.new()
		anim.length = 0.6
		anim.loop_mode = Animation.LOOP_LINEAR if clip_name in ["idle", "walk", "run"] else Animation.LOOP_NONE
		var track_idx := anim.add_track(Animation.TYPE_ROTATION_3D)
		anim.track_set_path(track_idx, NodePath(str(bone_path) + ":" + bone_name))
		var angle := 0.05 * float(i + 1)
		anim.rotation_track_insert_key(track_idx, 0.0, Quaternion.IDENTITY)
		anim.rotation_track_insert_key(track_idx, 0.3, Quaternion(Vector3.UP, angle))
		anim.rotation_track_insert_key(track_idx, 0.6, Quaternion.IDENTITY)
		lib.add_animation(clip_name, anim)
	ap.add_animation_library("", lib)
	return ap


func load_boss_glb(abs_glb_path: String) -> Dictionary:
	if not FileAccess.file_exists(abs_glb_path):
		return {"ok": false, "error": "missing_glb", "path": abs_glb_path}
	var gltf := GLTFDocument.new()
	var state := GLTFState.new()
	var err := gltf.append_from_file(abs_glb_path, state)
	if err != OK:
		return {"ok": false, "error": "gltf_append_failed", "code": err}
	var scene_root := gltf.generate_scene(state)
	if scene_root == null:
		return {"ok": false, "error": "gltf_generate_failed"}
	boss_node = scene_root as Node3D
	if boss_node == null:
		boss_node = Node3D.new()
		boss_node.add_child(scene_root)
	boss_node.name = "BossGLB"
	add_child(boss_node)
	boss_skeleton = _find_first_skeleton(boss_node)
	if boss_skeleton == null:
		return {"ok": false, "error": "no_skeleton_in_glb"}
	boss_anim_player = _ensure_boss_animations(boss_node, boss_skeleton)
	return {
		"ok": true,
		"bone_count": boss_skeleton.get_bone_count(),
		"animations": boss_anim_player.get_animation_list(),
	}


func play_boss_animation(clip_name: String) -> bool:
	if boss_anim_player == null or not boss_anim_player.has_animation(clip_name):
		return false
	boss_anim_player.play(clip_name)
	boss_anim_player.advance(0.15)
	return boss_anim_player.current_animation == clip_name


func boss_transition(next_state: String) -> bool:
	if not BOSS_VALID_TRANSITIONS.has(boss_state):
		return false
	var allowed: Array = BOSS_VALID_TRANSITIONS[boss_state]
	if not allowed.has(next_state):
		return false
	boss_state = next_state
	boss_state_history.append(next_state)
	if boss_anim_player != null:
		match next_state:
			"patrol":
				play_boss_animation("walk")
			"charge":
				play_boss_animation("run")
			"special_attack":
				play_boss_animation("attack")
			"staggered":
				play_boss_animation("damage")
			"defeated":
				play_boss_animation("death")
	return true


func damage_boss(base_damage: float, is_weakpoint: bool = false) -> Dictionary:
	if boss_state == "defeated":
		return {"ok": false, "reason": "already_defeated", "boss_health": 0.0}
	var mult := boss_weakpoint_mult if is_weakpoint else 1.0
	var applied := base_damage * mult
	boss_health = maxf(0.0, boss_health - applied)
	if boss_health <= 0.0:
		boss_transition("defeated")
	elif is_weakpoint and boss_state in ["charge", "special_attack"]:
		boss_transition("staggered")
	return {
		"ok": true,
		"applied_damage": applied,
		"is_weakpoint": is_weakpoint,
		"boss_health": boss_health,
		"boss_state": boss_state,
	}


func complete_ee_step(step_id: String) -> Dictionary:
	if ee_completed:
		return {"ok": false, "reason": "already_completed", "index": ee_current_index}
	if ee_current_index >= ee_steps.size():
		return {"ok": false, "reason": "no_steps_remaining"}
	var expected: String = ee_steps[ee_current_index]
	if step_id != expected:
		return {
			"ok": false,
			"reason": "out_of_order",
			"expected": expected,
			"received": step_id,
		}
	ee_current_index += 1
	if ee_current_index >= ee_steps.size():
		ee_completed = true
		ee_reward_granted = true
		ee_reward_name = "Perkaholic + 10000 Points"
		points += 10000
	return {
		"ok": true,
		"step_id": step_id,
		"index": ee_current_index,
		"ee_completed": ee_completed,
		"ee_reward_granted": ee_reward_granted,
		"ee_reward_name": ee_reward_name,
	}


func _canonical_weapon_dict(w: Dictionary) -> Dictionary:
	return {
		"id": str(w.get("id", "")),
		"display_name": str(w.get("display_name", "")),
		"clip": int(w.get("clip", 0)),
		"max_clip": int(w.get("max_clip", 0)),
		"reserve": int(w.get("reserve", 0)),
		"damage": float(w.get("damage", 0.0)),
		"reload_time": float(w.get("reload_time", 2.0)),
		"recoil": float(w.get("recoil", 0.1)),
		"pap_tier": int(w.get("pap_tier", 0)),
		"pap_name": str(w.get("pap_name", "")),
		"pap_damage_mult": float(w.get("pap_damage_mult", 2.0)),
		"rarity": str(w.get("rarity", "common")),
		"rarity_mult": float(w.get("rarity_mult", WEAPON_RARITY_MULTIPLIERS.get(str(w.get("rarity", "common")), 1.0))),
		"glb_filename": str(w.get("glb_filename", "")),
	}


func _canonical_session_state(raw_state: Dictionary) -> Dictionary:
	var perks_arr: Array[String] = []
	var raw_perks: Variant = raw_state.get("perks", [])
	if typeof(raw_perks) == TYPE_ARRAY:
		for p in raw_perks:
			perks_arr.append(str(p))
	var slots_arr: Array[Dictionary] = []
	var raw_slots: Variant = raw_state.get("weapon_slots", [])
	if typeof(raw_slots) == TYPE_ARRAY:
		for slot_item in raw_slots:
			if typeof(slot_item) == TYPE_DICTIONARY:
				slots_arr.append(_canonical_weapon_dict(slot_item))
	return {
		"round_num": int(raw_state.get("round_num", 1)),
		"points": int(raw_state.get("points", 12000)),
		"max_health": float(raw_state.get("max_health", 100.0)),
		"health": float(raw_state.get("health", 100.0)),
		"reload_speed_mult": float(raw_state.get("reload_speed_mult", 1.0)),
		"damage_mult": float(raw_state.get("damage_mult", 1.0)),
		"perks": perks_arr,
		"weapon_slots": slots_arr,
		"active_slot": int(raw_state.get("active_slot", 0)),
		"pap_tier": int(raw_state.get("pap_tier", 0)),
		"weapon_rarity": str(raw_state.get("weapon_rarity", "common")),
		"ee_step_index": int(raw_state.get("ee_step_index", 0)),
		"ee_completed": bool(raw_state.get("ee_completed", false)),
		"ee_reward_granted": bool(raw_state.get("ee_reward_granted", false)),
		"ee_reward_name": str(raw_state.get("ee_reward_name", "")),
		"boss_state": str(raw_state.get("boss_state", "patrol")),
		"boss_hp": float(raw_state.get("boss_hp", 2000.0)),
		"boss_max_health": float(raw_state.get("boss_max_health", 2000.0)),
	}


func save_session_state(save_path: String) -> Dictionary:
	var active_w := get_active_weapon()
	var current_pap_tier: int = int(active_w.get("pap_tier", 0)) if not active_w.is_empty() else 0
	var current_rarity: String = str(active_w.get("rarity", weapon_rarity)) if not active_w.is_empty() else weapon_rarity
	var payload := _canonical_session_state({
		"round_num": round_num,
		"points": points,
		"max_health": max_health,
		"health": health,
		"reload_speed_mult": reload_speed_mult,
		"damage_mult": damage_mult,
		"perks": perks_owned.duplicate(),
		"weapon_slots": inventory.duplicate(true),
		"active_slot": active_slot,
		"pap_tier": current_pap_tier,
		"weapon_rarity": current_rarity,
		"ee_step_index": ee_current_index,
		"ee_completed": ee_completed,
		"ee_reward_granted": ee_reward_granted,
		"ee_reward_name": ee_reward_name,
		"boss_state": boss_state,
		"boss_hp": boss_health,
		"boss_max_health": boss_max_health,
	})
	var canonical_json := JSON.stringify(payload, "", true)
	var checksum := canonical_json.sha256_text()
	var envelope: Dictionary = {
		"version": 1,
		"state": payload,
		"state_sha256": checksum,
	}
	var f := FileAccess.open(save_path, FileAccess.WRITE)
	if f == null:
		return {"ok": false, "reason": "open_failed", "path": save_path}
	f.store_string(JSON.stringify(envelope, "\t", true))
	f.close()
	return {
		"ok": true,
		"path": save_path,
		"state_sha256": checksum,
		"round_num": round_num,
		"pap_tier": current_pap_tier,
		"weapon_rarity": current_rarity,
	}


func load_session_state(save_path: String) -> Dictionary:
	if not FileAccess.file_exists(save_path):
		return {"ok": false, "reason": "missing_file", "path": save_path}
	var raw := FileAccess.get_file_as_string(save_path)
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		return {"ok": false, "reason": "invalid_json", "path": save_path}
	var env: Dictionary = parsed
	if not env.has("state") or typeof(env["state"]) != TYPE_DICTIONARY or not env.has("state_sha256"):
		return {"ok": false, "reason": "invalid_schema", "path": save_path}
	var expected_sha := str(env["state_sha256"])
	var canonical_state := _canonical_session_state(env["state"])
	var actual_sha := JSON.stringify(canonical_state, "", true).sha256_text()
	if actual_sha != expected_sha:
		return {
			"ok": false,
			"reason": "checksum_mismatch",
			"expected": expected_sha,
			"actual": actual_sha,
		}
	round_num = int(canonical_state["round_num"])
	points = int(canonical_state["points"])
	max_health = float(canonical_state["max_health"])
	health = float(canonical_state["health"])
	reload_speed_mult = float(canonical_state["reload_speed_mult"])
	damage_mult = float(canonical_state["damage_mult"])
	perks_owned.clear()
	for p in canonical_state["perks"]:
		perks_owned.append(str(p))
	inventory.clear()
	for w in canonical_state["weapon_slots"]:
		inventory.append(_canonical_weapon_dict(w))
	active_slot = clampi(int(canonical_state["active_slot"]), 0, maxi(inventory.size() - 1, 0))
	weapon_rarity = str(canonical_state["weapon_rarity"])
	if not inventory.is_empty():
		inventory[active_slot]["pap_tier"] = int(canonical_state["pap_tier"])
		inventory[active_slot]["rarity"] = weapon_rarity
		inventory[active_slot]["rarity_mult"] = float(WEAPON_RARITY_MULTIPLIERS.get(weapon_rarity, 1.0))
	ee_current_index = int(canonical_state["ee_step_index"])
	ee_completed = bool(canonical_state["ee_completed"])
	ee_reward_granted = bool(canonical_state["ee_reward_granted"])
	ee_reward_name = str(canonical_state["ee_reward_name"])
	boss_state = str(canonical_state["boss_state"])
	boss_health = float(canonical_state["boss_hp"])
	boss_max_health = float(canonical_state["boss_max_health"])
	return {
		"ok": true,
		"path": save_path,
		"state_sha256": actual_sha,
		"round_num": round_num,
		"points": points,
		"pap_tier": int(canonical_state["pap_tier"]),
		"weapon_rarity": weapon_rarity,
		"ee_step_index": ee_current_index,
		"ee_completed": ee_completed,
		"perks": perks_owned.duplicate(),
		"boss_state": boss_state,
		"boss_hp": boss_health,
	}


func _normalize_perk_id(raw_name: String) -> String:
	var lower := raw_name.strip_edges().to_lower()
	var norm := lower.replace(" ", "_").replace("-", "_")
	if perk_definitions.has(norm):
		return norm
	if lower.find("jugg") != -1:
		return "juggernog"
	if lower.find("quick") != -1 or lower.find("revive") != -1:
		return "quick_revive"
	if lower.find("speed") != -1 or lower.find("sleight") != -1:
		return "speed_cola"
	if lower.find("double") != -1:
		return "double_tap"
	return norm if norm != "" else "juggernog"


func activate_bound_map_entities(config_dict: Dictionary) -> Dictionary:
	if map_entities_root != null and is_instance_valid(map_entities_root):
		map_entities_root.queue_free()
		map_entities_root = null

	bound_zombie_spawners.clear()
	bound_player_spawns.clear()
	bound_doors.clear()
	bound_perk_machines.clear()
	bound_teleporters.clear()
	spawned_zombies.clear()
	unlocked_zones = ["spawn_zone"]
	active_map_name = str(config_dict.get("map_name", ""))

	map_entities_root = Node3D.new()
	map_entities_root.name = "BoundMapEntities"
	add_child(map_entities_root)

	var map_entities: Dictionary = {}
	if config_dict.has("map_entities") and typeof(config_dict["map_entities"]) == TYPE_DICTIONARY:
		map_entities = config_dict["map_entities"]

	var category_specs: Array[Array] = [
		["zombie_spawners", "ZombieSpawners"],
		["player_spawns", "PlayerSpawns"],
		["doors", "Doors"],
		["perk_machines", "PerkMachines"],
		["teleporters", "Teleporters"],
	]

	var all_records: Array[Dictionary] = []
	var nan_or_inf_count: int = 0
	var total_instantiated: int = 0

	for spec in category_specs:
		var cat: String = str(spec[0])
		var container_name: String = str(spec[1])
		var container := Node3D.new()
		container.name = container_name
		map_entities_root.add_child(container)

		var raw_list: Variant = map_entities.get(cat, [])
		if typeof(raw_list) != TYPE_ARRAY:
			continue
		for i in range(raw_list.size()):
			var ent_var: Variant = raw_list[i]
			if typeof(ent_var) != TYPE_DICTIONARY:
				continue
			var ent: Dictionary = ent_var
			var raw_origin: Variant = ent.get("godot_origin", [0.0, 0.0, 0.0])
			var gx: float = 0.0
			var gy: float = 0.0
			var gz: float = 0.0
			if typeof(raw_origin) == TYPE_ARRAY and raw_origin.size() >= 3:
				gx = float(raw_origin[0])
				gy = float(raw_origin[1])
				gz = float(raw_origin[2])
			var invalid_coord: bool = is_nan(gx) or is_inf(gx) or is_nan(gy) or is_inf(gy) or is_nan(gz) or is_inf(gz)
			if invalid_coord:
				nan_or_inf_count += 1
				gx = 0.0
				gy = 0.0
				gz = 0.0

			var pos := Vector3(gx, gy, gz)
			var node := Node3D.new()
			node.name = "%s_%d" % [cat, i]
			node.position = pos
			node.set_meta("category", cat)
			node.set_meta("index", i)
			node.set_meta("targetname", str(ent.get("targetname", "")))
			node.set_meta("classname", str(ent.get("classname", "")))
			container.add_child(node)
			total_instantiated += 1

			var rec: Dictionary = {
				"category": cat,
				"index": i,
				"node": node,
				"targetname": str(ent.get("targetname", "")),
				"classname": str(ent.get("classname", "")),
				"godot_origin": pos,
				"cod_origin": ent.get("cod_origin", [0.0, 0.0, 0.0]),
			}
			if cat == "zombie_spawners":
				bound_zombie_spawners.append(rec)
			elif cat == "player_spawns":
				bound_player_spawns.append(rec)
			elif cat == "doors":
				rec["opened"] = false
				rec["cost"] = 1000
				var tname := str(rec["targetname"])
				rec["unlocks_zone"] = "zone_" + (tname if tname != "" else ("door_" + str(i)))
				bound_doors.append(rec)
			elif cat == "perk_machines":
				rec["perk_id"] = _normalize_perk_id(str(rec["targetname"]))
				rec["purchased"] = false
				bound_perk_machines.append(rec)
			elif cat == "teleporters":
				rec["activated_count"] = 0
				bound_teleporters.append(rec)
			all_records.append(rec)

	if not bound_player_spawns.is_empty():
		player_position = bound_player_spawns[0]["godot_origin"]

	# Entity placement audit: overlaps < 0.25m and player spawn clearance
	var overlap_count: int = 0
	var overlap_samples: Array[Dictionary] = []
	var n_rec := all_records.size()
	for i in range(n_rec):
		var pi: Vector3 = all_records[i]["godot_origin"]
		for j in range(i + 1, n_rec):
			var pj: Vector3 = all_records[j]["godot_origin"]
			var d := pi.distance_to(pj)
			if d < 0.25:
				overlap_count += 1
				if overlap_samples.size() < 20:
					overlap_samples.append({
						"a": "%s[%d]" % [all_records[i]["category"], all_records[i]["index"]],
						"b": "%s[%d]" % [all_records[j]["category"], all_records[j]["index"]],
						"distance_m": snappedf(d, 0.0001),
					})

	var player_spawn_clearance: Array[Dictionary] = []
	var all_spawns_clear: bool = true
	for ps in bound_player_spawns:
		var ps_pos: Vector3 = ps["godot_origin"]
		var min_dist: float = 999999.0
		for rec in all_records:
			if rec["category"] == "player_spawns" and int(rec["index"]) == int(ps["index"]):
				continue
			var d := ps_pos.distance_to(rec["godot_origin"])
			if d < min_dist:
				min_dist = d
		var is_clear := min_dist >= 0.25
		if not is_clear:
			all_spawns_clear = false
		player_spawn_clearance.append({
			"spawn_index": ps["index"],
			"min_distance_m": snappedf(min_dist, 0.0001),
			"clear": is_clear,
		})

	last_entity_audit = {
		"nan_or_inf_count": nan_or_inf_count,
		"overlap_count": overlap_count,
		"overlap_threshold_m": 0.25,
		"overlap_samples": overlap_samples,
		"player_spawn_clearance": player_spawn_clearance,
		"all_player_spawns_clear": all_spawns_clear,
	}

	return {
		"ok": nan_or_inf_count == 0,
		"map_name": active_map_name,
		"instantiated_total": total_instantiated,
		"counts": {
			"zombie_spawners": bound_zombie_spawners.size(),
			"player_spawns": bound_player_spawns.size(),
			"doors": bound_doors.size(),
			"perk_machines": bound_perk_machines.size(),
			"teleporters": bound_teleporters.size(),
		},
		"player_position": [player_position.x, player_position.y, player_position.z],
		"audit": last_entity_audit,
	}


func interact_door_at_index(idx: int) -> Dictionary:
	if idx < 0 or idx >= bound_doors.size():
		return {"ok": false, "reason": "invalid_door_index", "index": idx}
	var door: Dictionary = bound_doors[idx]
	if bool(door.get("opened", false)):
		return {"ok": false, "reason": "already_opened", "index": idx}
	var cost: int = int(door.get("cost", 1000))
	if points < cost:
		return {"ok": false, "reason": "insufficient_points", "points": points, "cost": cost}
	points -= cost
	door["opened"] = true
	var dnode: Node3D = door["node"]
	if dnode != null and is_instance_valid(dnode):
		dnode.visible = false
		dnode.set_meta("opened", true)
	var zone_name: String = str(door.get("unlocks_zone", "zone_door_" + str(idx)))
	if not unlocked_zones.has(zone_name):
		unlocked_zones.append(zone_name)
	var pos: Vector3 = door["godot_origin"]
	return {
		"ok": true,
		"index": idx,
		"targetname": door["targetname"],
		"cost": cost,
		"points_remaining": points,
		"unlocked_zone": zone_name,
		"unlocked_zones": unlocked_zones.duplicate(),
		"origin": [pos.x, pos.y, pos.z],
	}


func interact_perk_at_index(idx: int) -> Dictionary:
	if idx < 0 or idx >= bound_perk_machines.size():
		return {"ok": false, "reason": "invalid_perk_index", "index": idx}
	var perk_rec: Dictionary = bound_perk_machines[idx]
	var perk_id: String = str(perk_rec.get("perk_id", "juggernog"))
	if not perk_definitions.has(perk_id):
		perk_definitions[perk_id] = {"name": str(perk_rec.get("targetname", perk_id)), "cost": 2500}
	var res: Dictionary = purchase_perk(perk_id)
	if res.get("ok", false):
		perk_rec["purchased"] = true
		var pnode: Node3D = perk_rec["node"]
		if pnode != null and is_instance_valid(pnode):
			pnode.set_meta("purchased", true)
	var pos: Vector3 = perk_rec["godot_origin"]
	res["index"] = idx
	res["targetname"] = perk_rec["targetname"]
	res["origin"] = [pos.x, pos.y, pos.z]
	return res


func activate_teleporter_at_index(idx: int) -> Dictionary:
	if idx < 0 or idx >= bound_teleporters.size():
		return {"ok": false, "reason": "invalid_teleporter_index", "index": idx}
	var src_rec: Dictionary = bound_teleporters[idx]
	var dest_idx: int = (idx + 1) % bound_teleporters.size() if bound_teleporters.size() > 1 else idx
	var dst_rec: Dictionary = bound_teleporters[dest_idx]
	var dst_pos: Vector3 = dst_rec["godot_origin"]
	player_position = dst_pos
	src_rec["activated_count"] = int(src_rec.get("activated_count", 0)) + 1
	return {
		"ok": true,
		"source_index": idx,
		"source_targetname": src_rec["targetname"],
		"dest_index": dest_idx,
		"dest_targetname": dst_rec["targetname"],
		"player_position": [dst_pos.x, dst_pos.y, dst_pos.z],
	}


func spawn_zombie_at_spawner(idx: int) -> Dictionary:
	if idx < 0 or idx >= bound_zombie_spawners.size():
		return {"ok": false, "reason": "invalid_spawner_index", "index": idx}
	var spawner_rec: Dictionary = bound_zombie_spawners[idx]
	var spawn_pos: Vector3 = spawner_rec["godot_origin"]
	var z_node := Node3D.new()
	z_node.name = "Zombie_%d_Spawner_%d" % [spawned_zombies.size(), idx]
	z_node.position = spawn_pos
	z_node.set_meta("spawner_index", idx)
	z_node.set_meta("health", 150.0)
	if map_entities_root != null and is_instance_valid(map_entities_root):
		map_entities_root.add_child(z_node)
	else:
		add_child(z_node)
	spawned_zombies.append(z_node)
	return {
		"ok": true,
		"spawner_index": idx,
		"spawner_targetname": spawner_rec["targetname"],
		"zombie_name": z_node.name,
		"zombie_count": spawned_zombies.size(),
		"position": [spawn_pos.x, spawn_pos.y, spawn_pos.z],
	}
'''
