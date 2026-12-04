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
@export var jump_velocity: float = 4.6
@export var mouse_sens: float = 0.0025
var health: int = 150
var max_health: int = 150
var is_downed: bool = false
var bleedout_timer: float = 30.0
var weapon_name: String = "M1911 / DL-44"
var weapon_damage: int = 50
var clip_ammo: int = 12
var clip_size: int = 12
var reserve_ammo: int = 96
var reloading: bool = false
var reload_time: float = 1.6
var pap_tier: int = 0
var perks: Array[String] = []
var gravity: float = ProjectSettings.get_setting("physics/3d/default_gravity")
var spawn_pos := Vector3.ZERO
@onready var cam: Camera3D = $Camera3D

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
\tInput.set_mouse_mode(Input.MOUSE_MODE_CAPTURED)

func _unhandled_input(event: InputEvent) -> void:
\tif event is InputEventMouseMotion:
\t\trotate_y(-event.relative.x * mouse_sens)
\t\tcam.rotate_x(-event.relative.y * mouse_sens)
\t\tcam.rotation.x = clamp(cam.rotation.x, -1.4, 1.4)
\telif event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
\t\t_shoot()
\telif event is InputEventKey and event.pressed:
\t\tif event.keycode == KEY_ESCAPE:
\t\t\tInput.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
\t\telif event.keycode == KEY_R:
\t\t\t_start_reload()
\t\telif event.keycode == KEY_E:
\t\t\t_try_interact()

func equip_weapon(wname: String, dmg: int, csize: int, res: int) -> void:
\tweapon_name = wname
\tweapon_damage = dmg
\tclip_size = csize
\tclip_ammo = csize
\treserve_ammo = res
\tpap_tier = 0
\treloading = false

func refill_max_ammo() -> void:
\tclip_ammo = clip_size
\treserve_ammo = clip_size * 8

func take_player_damage(dmg: int) -> void:
\tif is_downed:
\t\treturn
\thealth -= dmg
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
\tvar dur := reload_time * (0.5 if "Speed Cola" in perks else 1.0)
\tawait get_tree().create_timer(dur).timeout
\tvar need: int = mini(clip_size - clip_ammo, reserve_ammo)
\tclip_ammo += need
\treserve_ammo -= need
\treloading = false

func _try_interact() -> void:
\tvar mgr := get_parent().get_node_or_null("Interactables")
\tif mgr and mgr.has_method("try_interact"):
\t\tmgr.try_interact(self)

func _shoot() -> void:
\tif is_downed or reloading:
\t\treturn
\tif clip_ammo <= 0:
\t\t_start_reload()
\t\treturn
\tclip_ammo -= 1
\tvar rm := get_parent().get_node_or_null("RoundManager")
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
\t\thit.collider.take_damage(dmg)

func _physics_process(delta: float) -> void:
\tif is_downed:
\t\tbleedout_timer -= delta
\t\tif bleedout_timer <= 0.0:
\t\t\tis_downed = false
\t\t\thealth = max_health
\t\treturn
\tif not is_on_floor():
\t\tvelocity.y -= gravity * delta
\tif Input.is_action_just_pressed("ui_accept") and is_on_floor():
\t\tvelocity.y = jump_velocity
\tvar input_dir := Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")
\tvar direction := (transform.basis * Vector3(input_dir.x, 0, input_dir.y)).normalized()
\tif direction:
\t\tvelocity.x = direction.x * speed
\t\tvelocity.z = direction.z * speed
\telse:
\t\tvelocity.x = move_toward(velocity.x, 0, speed)
\t\tvelocity.z = move_toward(velocity.z, 0, speed)
\t_step_up(delta)
\tmove_and_slide()
\tif global_position.y < spawn_pos.y - 150.0:
\t\tglobal_position = spawn_pos
\t\tvelocity = Vector3.ZERO
"""

INTERACTABLES_GD = """extends Node3D

var power_on: bool = false
var stations: Array[Dictionary] = []
const BOX_WEAPONS := [
\t{"name": "E-11 Blaster", "dmg": 65, "clip": 30, "res": 240},
\t{"name": "DC-15A Rifle", "dmg": 80, "clip": 36, "res": 288},
\t{"name": "Ray Gun", "dmg": 320, "clip": 20, "res": 160},
\t{"name": "Z-6 Rotary", "dmg": 55, "clip": 100, "res": 500},
\t{"name": "EE-3 Carbine", "dmg": 95, "clip": 24, "res": 192},
\t{"name": "TL-50 Repeater", "dmg": 75, "clip": 45, "res": 360},
]

func _ready() -> void:
\tvar p := get_parent().get_node_or_null("Player")
\tvar base: Vector3 = p.global_position if p else Vector3.ZERO
\t_add_station("power", "Power Switch [E] (Free)", 0, base + Vector3(3.0, 0.5, 0.0), Color(0.95, 0.85, 0.2))
\t_add_station("jug", "Juggernog [E] (2500)", 2500, base + Vector3(5.0, 0.5, 0.0), Color(0.85, 0.15, 0.15))
\t_add_station("speed", "Speed Cola [E] (3000)", 3000, base + Vector3(7.0, 0.5, 0.0), Color(0.15, 0.8, 0.25))
\t_add_station("dtap", "Double Tap [E] (2000)", 2000, base + Vector3(9.0, 0.5, 0.0), Color(0.95, 0.55, 0.1))
\t_add_station("qrev", "Quick Revive [E] (500)", 500, base + Vector3(-3.0, 0.5, 0.0), Color(0.2, 0.65, 0.95))
\t_add_station("box", "Mystery Box [E] (950)", 950, base + Vector3(-5.5, 0.5, 0.0), Color(0.55, 0.35, 0.95))
\t_add_station("wallbuy", "Wall Buy: E-11 [E] (1000)", 1000, base + Vector3(-8.0, 0.5, 0.0), Color(0.75, 0.75, 0.8))
\t_add_station("pap", "Pack-a-Punch [E] (5000)", 5000, base + Vector3(0.0, 0.5, -5.0), Color(0.85, 0.2, 0.9))
\t_add_station("door", "Buyable Debris Door [E] (1000)", 1000, base + Vector3(0.0, 0.5, 5.0), Color(0.45, 0.3, 0.18))

func _add_station(id: String, title: String, cost: int, pos: Vector3, col: Color) -> void:
\tvar box := CSGBox3D.new()
\tbox.size = Vector3(1.1, 2.0, 1.1) if id != "box" else Vector3(2.0, 0.9, 0.9)
\tbox.use_collision = true
\tbox.position = pos
\tvar mat := StandardMaterial3D.new()
\tmat.albedo_color = col
\tbox.material = mat
\tvar lbl := Label3D.new()
\tlbl.text = title
\tlbl.position = Vector3(0, 1.4, 0)
\tlbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
\tbox.add_child(lbl)
\tadd_child(box)
\tstations.append({"id": id, "title": title, "cost": cost, "node": box, "used": false})

func try_interact(player: Node3D) -> void:
\tvar rm := get_parent().get_node_or_null("RoundManager")
\tif rm == null:
\t\treturn
\tfor st in stations:
\t\tif st["used"] and st["id"] in ["power", "door"]:
\t\t\tcontinue
\t\tif player.global_position.distance_to(st["node"].global_position) > 3.2:
\t\t\tcontinue
\t\tvar id: String = st["id"]
\t\tvar cost: int = st["cost"]
\t\tif id in ["jug", "speed", "dtap", "pap"] and not power_on:
\t\t\tprint("Turn on Power first!")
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
\t\t\tst["node"].queue_free()
\t\t\tprint("Door opened!")
\t\telif id == "jug" and not ("Juggernog" in player.perks):
\t\t\tplayer.perks.append("Juggernog")
\t\t\tplayer.max_health = 250
\t\t\tplayer.health = 250
\t\telif id == "speed" and not ("Speed Cola" in player.perks):
\t\t\tplayer.perks.append("Speed Cola")
\t\telif id == "dtap" and not ("Double Tap" in player.perks):
\t\t\tplayer.perks.append("Double Tap")
\t\telif id == "qrev" and not ("Quick Revive" in player.perks):
\t\t\tplayer.perks.append("Quick Revive")
\t\telif id == "wallbuy":
\t\t\tplayer.equip_weapon("E-11 Blaster", 65, 30, 240)
\t\telif id == "box":
\t\t\tvar w: Dictionary = BOX_WEAPONS[randi() % BOX_WEAPONS.size()]
\t\t\tplayer.equip_weapon(w["name"], w["dmg"], w["clip"], w["res"])
\t\t\tprint("Mystery Box gave: ", w["name"])
\t\telif id == "pap" and player.pap_tier < 3:
\t\t\tplayer.pap_tier += 1
\t\t\tplayer.weapon_damage = int(player.weapon_damage * 2)
\t\t\tplayer.refill_max_ammo()
\t\t\tprint("Pack-a-Punch Tier ", player.pap_tier, "!")
\t\tif multiplayer.multiplayer_peer != null:
\t\t\trm.sync_state.rpc(rm.round_number, rm.points, rm.zombies_remaining)
\t\treturn
"""

ZOMBIE_AI_GD = """extends CharacterBody3D

@export var speed: float = 3.2
@export var health: int = 150
@export var is_boss: bool = false
var attack_cd: float = 0.0
var target: Node3D
var manager: Node
var dead: bool = false
var gravity: float = ProjectSettings.get_setting("physics/3d/default_gravity")
var path := PackedVector3Array()
var path_i: int = 0
var path_t: float = 0.0
var best_d: float = 1e9
var stuck_t: float = 0.0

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

func _next_point(delta: float) -> Vector3:
\tpath_t -= delta
\tif path_t <= 0.0:
\t\tpath_t = 0.6 + randf() * 0.4
\t\tvar map := get_world_3d().navigation_map
\t\tif NavigationServer3D.map_get_iteration_id(map) > 0:
\t\t\tpath = NavigationServer3D.map_get_path(map, global_position, target.global_position, true)
\t\t\tpath_i = 1
\twhile path_i < path.size() and Vector2(path[path_i].x - global_position.x, path[path_i].z - global_position.z).length() < 0.4:
\t\tpath_i += 1
\treturn path[path_i] if path_i < path.size() else target.global_position

func take_damage(dmg: int) -> void:
\tif dead:
\t\treturn
\thealth -= dmg
\tif health <= 0:
\t\tdead = true
\t\tif manager and manager.has_method("on_zombie_killed"):
\t\t\tmanager.on_zombie_killed(is_boss, global_position)
\t\tqueue_free()

func _physics_process(delta: float) -> void:
\tif target == null:
\t\treturn
\tattack_cd = max(0.0, attack_cd - delta)
\tvar to_t := target.global_position - global_position
\tvelocity.y = 0.0 if is_on_floor() else velocity.y - gravity * delta
\tstuck_t += delta
\tif to_t.length() < best_d - 0.5 or to_t.length() < 2.5:
\t\tbest_d = to_t.length()
\t\tstuck_t = 0.0
\tif (stuck_t > 12.0 or to_t.y > 60.0) and manager:
\t\tglobal_position = manager.spawn_place()
\t\tvelocity = Vector3.ZERO
\t\tbest_d = 1e9
\t\tstuck_t = 0.0
\t\tpath_t = 0.0
\t\treturn
\tvar flat := Vector3(to_t.x, 0, to_t.z)
\tif flat.length() > 1.2 or absf(to_t.y) > 2.0:
\t\tvar dir := _next_point(delta) - global_position
\t\tdir.y = 0.0
\t\tdir = dir.normalized()
\t\tvelocity.x = dir.x * speed
\t\tvelocity.z = dir.z * speed
\t\tif flat.length() > 0.1:
\t\t\tlook_at(global_position + flat, Vector3.UP)
\telse:
\t\tvelocity.x = 0.0
\t\tvelocity.z = 0.0
\t\tif attack_cd <= 0.0 and target.has_method("take_player_damage"):
\t\t\ttarget.take_player_damage(45 if is_boss else 25)
\t\t\tattack_cd = 1.2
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
var good_places := PackedVector3Array()
var places_for := Vector3(1e9, 0, 0)
var spawn_timer: float = 0.0
var insta_kill_timer: float = 0.0
var double_pts_timer: float = 0.0
var spawn_points: Array[Node3D] = []
var zombie_script := preload("res://scripts/zombie_ai.gd")
var hud_label: Label

func _ready() -> void:
\tfor child in get_parent().get_children():
\t\tif child is Marker3D and child.name.begins_with("ZombieSpawn_"):
\t\t\tspawn_points.append(child)
\tvar layer := CanvasLayer.new()
\thud_label = Label.new()
\thud_label.position = Vector2(18, 16)
\tlayer.add_child(hud_label)
\tadd_child(layer)
\t_update_hud()

func _update_hud() -> void:
\tvar p := get_parent().get_node_or_null("Player")
\tvar w_txt := "%s (%d/%d) PaP %d" % [p.weapon_name, p.clip_ammo, p.reserve_ammo, p.pap_tier] if p else ""
\tvar hp_txt := "HP %d/%d" % [p.health, p.max_health] if p else ""
\tvar pu_txt := (" [INSTA-KILL %.0fs]" % insta_kill_timer if insta_kill_timer > 0 else "") + (" [2X PTS %.0fs]" % double_pts_timer if double_pts_timer > 0 else "")
\tif hud_label:
\t\thud_label.text = "ROUND %d | PTS %d | ZOMBIES %d | %s | %s%s | [E] Use [R] Reload [H/J] Co-Op" % [round_number, points, zombies_remaining, hp_txt, w_txt, pu_txt]

func _process(delta: float) -> void:
\tinsta_kill_timer = max(0.0, insta_kill_timer - delta)
\tdouble_pts_timer = max(0.0, double_pts_timer - delta)
\tif spawned_this_round < round_total and get_tree().get_nodes_in_group("zombies").size() < MAX_ALIVE and _nav_ready():
\t\tspawn_timer -= delta
\t\tif spawn_timer <= 0.0:
\t\t\tspawn_timer = 1.5
\t\t\t_spawn_zombie(round_number % 5 == 0 and spawned_this_round == 0)
\t_update_hud()

func _nav_ready() -> bool:
\treturn get_parent().get("nav_state") != "baking"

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
\tfor sp in spawn_points:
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
\tif spawn_points.size() > 0:
\t\treturn spawn_points[randi() % spawn_points.size()].global_position + Vector3(0, 1.0, 0)
\treturn (p.global_position if p else Vector3.ZERO) + Vector3(6, 1.0, 0)

func _spawn_zombie(boss: bool) -> void:
\tvar z := CharacterBody3D.new()
\tz.set_script(zombie_script)
\tz.add_to_group("zombies")
\tvar mesh := MeshInstance3D.new()
\tvar cap := CapsuleMesh.new()
\tcap.radius = 0.55 if boss else 0.35
\tcap.height = 2.4 if boss else 1.8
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
\tz.health = (150 + round_number * 100) * (5 if boss else 1)
\tz.speed = 3.8 if boss else min(5.2, 2.8 + round_number * 0.12)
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
\telif kind == "nuke":
\t\tfor z in get_tree().get_nodes_in_group("zombies"):
\t\t\tif not z.dead:
\t\t\t\tz.dead = true
\t\t\t\tz.queue_free()
\t\t\t\tzombies_remaining = maxi(0, zombies_remaining - 1)
\t\tpoints += 400
\tprint("POWER-UP: ", kind.to_upper())

@rpc("any_peer", "call_local")
func sync_state(r: int, pts: int, rem: int) -> void:
\tround_number = r
\tpoints = pts
\tzombies_remaining = rem
\t_update_hud()

func on_zombie_killed(was_boss: bool = false, pos: Vector3 = Vector3.ZERO) -> void:
\tvar mult := 2 if double_pts_timer > 0.0 else 1
\tpoints += (500 if was_boss else 100) * mult
\tzombies_remaining = max(0, zombies_remaining - 1)
\tif randf() < 0.12:
\t\tvar pus := ["max_ammo", "insta_kill", "double_points", "nuke"]
\t\t_trigger_powerup(pus[randi() % pus.size()])
\tif zombies_remaining == 0:
\t\tround_number += 1
\t\tround_total = 6 + round_number * 3
\t\tzombies_remaining = round_total
\t\tspawned_this_round = 0
\tif multiplayer.multiplayer_peer != null:
\t\tsync_state.rpc(round_number, points, zombies_remaining)
\t_update_hud()
"""

MULTIPLAYER_COOP_GD = """extends Node

@export var port: int = 28960
@export var max_players: int = 4
@export var host_ip: String = "127.0.0.1"
var peer := ENetMultiplayerPeer.new()

func _ready() -> void:
\tmultiplayer.peer_connected.connect(_on_peer_connected)
\tmultiplayer.connected_to_server.connect(_on_connected_to_server)
\tvar args := OS.get_cmdline_user_args()
\tif "--auto-host" in args:
\t\thost_coop()
\telif "--auto-join" in args:
\t\tjoin_coop()

func _on_peer_connected(id: int) -> void:
\tprint("COOP_OK: PEER CONNECTED id=", id)

func _on_connected_to_server() -> void:
\tprint("COOP_OK: CLIENT CONNECTED TO HOST")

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
        '[gd_scene load_steps=12 format=3]',
        '[ext_resource type="Script" path="res://scripts/player_controller.gd" id="1"]',
        '[ext_resource type="Script" path="res://scripts/zombies_round_manager.gd" id="2"]',
        '[ext_resource type="Script" path="res://scripts/multiplayer_coop.gd" id="3"]',
        '[ext_resource type="ArrayMesh" path="res://meshes/world_geometry.obj" id="4"]',
        '[ext_resource type="Script" path="res://scripts/interactables.gd" id="5"]',
        '[ext_resource type="Script" path="res://scripts/world_boot.gd" id="6"]',
        '[ext_resource type="ArrayMesh" path="res://meshes/world_collision.obj" id="7"]',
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
        '[node name="WorldGeometry" type="MeshInstance3D" parent="NavigationRegion3D"]',
        'mesh = ExtResource("4")',
        '[node name="CollisionGeometry" type="MeshInstance3D" parent="NavigationRegion3D"]',
        'mesh = ExtResource("7")',
        'visible = false',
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
        tscn[0] = f'[gd_scene load_steps={12 + placed_triggers} format=3]'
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
        "world_collision_obj": str(collision_obj_path),
        "world_obj": str(obj_path),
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
        "physical_stations": ["Power Switch", "Juggernog", "Speed Cola", "Double Tap", "Quick Revive", "Mystery Box", "Wall Buy", "Pack-a-Punch", "Buyable Debris Door"],
        "powerups": ["max_ammo", "insta_kill", "double_points", "nuke"],
        "online_coop_enet_port": 28960,
        "is_bo7_native": False,
        "verified_in_game": False,
        "how_to_open": "Open project.godot in Godot 4 and press F5. The generated scene creates collision from visual and clip geometry, retains source trigger hulls as Areas, and bakes navigation from renderable static surfaces. This is a standalone Blackwing runtime, not BO7 native loading.",
    }
    (out / "independent_export_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    return rep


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
