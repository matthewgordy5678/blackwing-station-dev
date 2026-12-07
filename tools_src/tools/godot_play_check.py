r"""godot_play_check.py - Copy, Paste and Play for the standalone (Godot) version, tested by the computer. No window, no network.

    py -3.12 tools\godot_play_check.py <file.map> [--name mustafar] [--out folder] [--seconds 60]
    py -3.12 tools\godot_play_check.py --project <godot folder>        only play an exported project

Steps: copy the map, paste it into a NEW folder, let Godot import it, start it without a window, and measure:
  the player stands on a floor for --seconds and never falls; triggers and volumes are not solid, player clips are;
  zombies appear, stand on a floor and come closer; killing them all starts round 2.
The clipboard of the owner is not touched (a temporary one is used). Standalone only: this says nothing about BO7.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
GODOT = r"D:\zm_bo7_staging\tools\godot4\Godot_v4.3-stable_win64_console.exe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# runs inside Godot (--script): loads the main scene and looks, physics at 60 steps per second
DRIVER = r'''extends SceneTree
var t := 0.0
var main: Node
var pl: Node3D
var rm: Node
var start := Vector3.ZERO
var floor_t := 0.0
var min_y := 1e9
var max_drop := 0.0
var seen := {}
var kills := 0
var r2_at := -1.0
var near_best := 1e9
var max_alive := 0
var z_floor := 0
var z_fell := 0
var secs := 60.0
var phase := 0
var done := false

func _initialize() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--secs="):
			secs = float(a.substr(7))

func _load() -> void:
	main = load("res://scenes/main.tscn").instantiate()
	root.add_child(main)
	pl = main.get_node("Player")
	rm = main.get_node("RoundManager")
	start = pl.global_position

func _physics_process(d: float) -> bool:
	if done:
		return true
	if main == null:
		_load()
		return false
	if main.get("nav_state") == "baking":   # the time of the test starts when the map is ready
		OS.delay_msec(5)
		return false
	t += d
	pl.health = pl.max_health          # the check is about the world, not about surviving
	if t > 3.0 and phase == 0:
		phase = 1
		start = pl.global_position
	if phase == 1:
		if pl.is_on_floor():
			floor_t += d
		max_drop = max(max_drop, start.y - pl.global_position.y)
	var zs := get_nodes_in_group("zombies")
	max_alive = max(max_alive, zs.size())
	for z in zs:
		if z.is_queued_for_deletion():
			continue
		var id: int = z.get_instance_id()
		var dist: float = z.global_position.distance_to(pl.global_position)
		if not seen.has(id):
			seen[id] = {"d0": dist, "best": dist, "born": t, "y0": z.global_position.y, "floor": false, "fell": false}
		var s: Dictionary = seen[id]
		s["best"] = min(s["best"], dist)
		if z.is_on_floor():
			s["floor"] = true
		if z.global_position.y < s["y0"] - 30.0:
			s["fell"] = true
		# a kill after 20 s of life, or when it reached the player: then the round must end by itself
		if t > 5.0 and (dist < 1.8 or t - s["born"] > 20.0):
			z.take_damage(99999999)
			kills += 1
	if r2_at < 0.0 and rm.round_number >= 2:
		r2_at = t
	if t >= secs + 3.0 and (r2_at > 0.0 or t > secs + 90.0):
		_finish()
	return done

func _finish() -> void:
	done = true
	var closer := 0
	var reached := 0
	for id in seen:
		var s: Dictionary = seen[id]
		if s["best"] < s["d0"] - 3.0:
			closer += 1
		if s["best"] < 1.8:
			reached += 1
		if s["floor"]:
			z_floor += 1
		if s["fell"]:
			z_fell += 1
	var space: PhysicsDirectSpaceState3D = pl.get_world_3d().direct_space_state
	var probes := []
	var f := FileAccess.open("res://bw_probes.json", FileAccess.READ)
	if f:
		for p in JSON.parse_string(f.get_as_text()):
			# is this brush solid? shoot a ray through its middle, along the thinnest side, from 2 cm outside to 2 cm outside
			var a := Vector3(p["a"][0], p["a"][1], p["a"][2])
			var b := Vector3(p["b"][0], p["b"][1], p["b"][2])
			var q := PhysicsRayQueryParameters3D.create(a, b)
			q.hit_back_faces = true
			var hit := space.intersect_ray(q)
			probes.append({"m": p["m"], "solid": not hit.is_empty()})
	print("BW_CHECK ", JSON.stringify({"seconds": t, "floor_s": floor_t, "max_drop_m": max_drop, "y": pl.global_position.y,
		"zombies": seen.size(), "max_alive": max_alive, "zombies_on_floor": z_floor, "zombies_fell": z_fell, "closer": closer, "reached": reached,
		"kills": kills, "round": rm.round_number, "round2_at_s": r2_at, "spawn_points": rm.spawn_points.size(), "probes": probes}))
	quit()
'''


def probes(project):
    """up to 12 rays per kind of brush: through player clips (must be solid) and through triggers / volumes (must not be)"""
    import glob
    w = glob.glob(os.path.join(project, "_compiled_world", "world", "*.world.json"))
    if not w:
        return []
    with open(w[0], encoding="utf-8-sig") as fh:
        brushes = json.load(fh)["brushes"]
    S, out, n = 0.0254, [], {}
    solids = [b for b in brushes if not kind_not_solid(b)]
    for b in brushes:
        kind = "clip" if b["materials"][0] == "clip" and b.get("classname") == "worldspawn" else "open" if kind_not_solid(b) else None
        if not kind or n.get(kind, 0) >= 12:
            continue
        lo, hi = (b["bounds"][:3], b["bounds"][3:]) if len(b["bounds"]) == 6 else b["bounds"]
        c = [(lo[i] + hi[i]) / 2 for i in range(3)]
        if kind == "open":                      # only where no real brush is at the same place
            ax = min(range(3), key=lambda i: hi[i] - lo[i])
            a, e = list(c), list(c)
            a[ax], e[ax] = lo[ax] - 1, hi[ax] + 1
            if any(_hit(s, a, e) for s in solids):
                continue
        else:
            ax = min(range(3), key=lambda i: hi[i] - lo[i])
            a, e = list(c), list(c)
            a[ax], e[ax] = lo[ax] - 1, hi[ax] + 1
        n[kind] = n.get(kind, 0) + 1
        out.append({"m": kind, "a": [a[0] * S, a[2] * S, -a[1] * S], "b": [e[0] * S, e[2] * S, -e[1] * S]})
    return out


def kind_not_solid(b):
    return bool(re.search(r"(?i)trigger|volume|^sky$|hint|portal|skip|umbra", b["materials"][0])) or str(b.get("classname") or "").startswith(
        ("trigger", "info_volume", "volume"))


def _hit(b, a, e):
    """does the box of this brush touch the line a-e (which runs along one axis)?"""
    q = b["bounds"]
    lo, hi = (q[:3], q[3:]) if len(q) == 6 else q
    return all(lo[i] - 0.5 <= max(a[i], e[i]) and min(a[i], e[i]) <= hi[i] + 0.5 for i in range(3))


def godot(args, timeout):
    r = subprocess.run([GODOT, "--headless"] + args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=NOWIN)
    return r.returncode, r.stdout + r.stderr


def evaluate(d, pr, seconds, bad=()):
    """Turn the measured numbers into pass/fail gates. Pure function, so it can be tested without Godot.

    Each gate needs POSITIVE evidence. A zombie that fell out of the world, or a world with no spawn
    points, can no longer satisfy 'spawn', 'on floor' or 'round ends' by accident."""
    s = {}
    n = d.get("zombies", 0)
    s["run"] = not bad
    s["player_stands"] = d["floor_s"] > 0.95 * (seconds - 1) and d["max_drop_m"] < 1.0
    s["clips_solid"] = all(p["solid"] for p in pr if p["m"] == "clip")
    s["triggers_open"] = not any(p["solid"] for p in pr if p["m"] == "open")
    s["has_spawn_points"] = d.get("spawn_points", 0) >= 1
    s["zombies_spawn"] = s["has_spawn_points"] and n >= 6
    s["zombies_on_floor"] = n > 0 and d.get("zombies_on_floor", 0) >= 0.9 * n and not d.get("zombies_fell", 0)
    s["zombies_come"] = n > 0 and d.get("closer", 0) >= 0.6 * n
    # the round must end because zombies died standing in the world, not because every one fell out of it
    s["round_ends"] = d.get("round2_at_s", -1) > 0 and not d.get("zombies_fell", 0)
    return s


def play(project, seconds=60, log=print):
    with open(os.path.join(project, "bw_check.gd"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(DRIVER)
    with open(os.path.join(project, "bw_probes.json"), "w", encoding="utf-8") as fh:
        json.dump(probes(project), fh)
    res = {"project": project, "steps": {}, "errors": []}
    try:
        rc, txt = godot(["--path", project, "--import"], 900)
        bad = [x.strip() for x in txt.splitlines() if re.search(r"SCRIPT ERROR|Parse Error|ERROR:", x)]
        res["steps"]["import"] = rc == 0 and not bad
        res["errors"] += bad[:10]
        log("import: rc %d, %d errors" % (rc, len(bad)))
        rc, txt = godot(["--path", project, "--fixed-fps", "60", "--script", "res://bw_check.gd", "--quit-after", str(int((seconds + 120) * 60)), "--",
                         "--secs=%g" % seconds], 1800)
        # Godot's empty drawing part (--headless) says this one itself; it is not from the project
        txt = re.sub(r'ERROR: Parameter "m" is null\.\s+at: mesh_get_surface_count \(servers/rendering/dummy.*', "", txt)
        bad = [x.strip() for x in txt.splitlines() if re.search(r"SCRIPT ERROR|Parse Error|ERROR:", x)]
        res["errors"] += sorted(set(bad))[:10]
        res["log"] = [x.strip() for x in txt.splitlines() if re.match(r"NAVIGATION_READY|TRIMESH", x)]
        m = re.search(r"BW_CHECK (\{.*\})", txt)
        if not m:
            res["steps"]["run"] = False
            res["errors"].append("the game ended without a result: " + txt[-500:])
            return res
        d = res["data"] = json.loads(m.group(1))
        pr = d.pop("probes")
        for k in ("clip", "open"):
            q = [p["solid"] for p in pr if p["m"] == k]
            d["%s_solid" % k] = "%d of %d" % (sum(q), len(q))
        res["steps"].update(evaluate(d, pr, seconds, bad))
    finally:
        for f in ("bw_check.gd", "bw_probes.json"):
            if os.path.isfile(os.path.join(project, f)):
                os.remove(os.path.join(project, f))
    res["ok"] = all(res["steps"].values())
    return res


def copy_paste(map_path, name, out):
    import cod_clipboard as CC
    keep = CC._load_clipboard, CC._save_clipboard
    mem = {"version": 1, "active_id": None, "items": []}
    CC._load_clipboard, CC._save_clipboard = (lambda: mem), (lambda cb: mem.update(cb))
    try:
        it = CC.copy_asset("map", "bo3", name, path=map_path)
        return CC.paste_asset("godot4", clip_id=it["id"], out_dir=out, log=lambda *_a: None)
    finally:
        CC._load_clipboard, CC._save_clipboard = keep


def main(argv=None):
    ap = argparse.ArgumentParser(description="computer-played check of the standalone version")
    ap.add_argument("map", nargs="?")
    ap.add_argument("--project")
    ap.add_argument("--name", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--exporter", default="", help="test this copy of independent_engine_export.py instead of the installed one")
    a = ap.parse_args(argv)
    if not a.project and not a.map:
        ap.error("give a .map file or --project")
    if not os.path.isfile(GODOT):
        print("Godot is not at %s" % GODOT)
        return 2
    if a.exporter:
        import importlib.util
        sp = importlib.util.spec_from_file_location("bw_exporter_draft", a.exporter)
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        import bo7_native.independent_engine_export as IE
        IE.export_godot4_project = m.export_godot4_project
    proj, steps = a.project, {}
    if not proj:
        name = a.name or os.path.splitext(os.path.basename(a.map))[0]
        proj = a.out or tempfile.mkdtemp(prefix="bw_godot_%s_" % name, dir=r"D:\zm_bo7_staging" if os.path.isdir(r"D:\zm_bo7_staging") else None)
        r = copy_paste(a.map, name, proj)
        steps["copy_paste"] = bool(r.get("ok"))
        if not r.get("ok"):
            print("PASTE FAILED: %s" % r.get("error"))
            return 1
        d = r["details"]
        print("pasted: %s brushes, %s triangles, %s textures, %s lights, %s spawns -> %s" % (
            d.get("reconstructed_polyhedron_brushes"), d.get("mesh_triangles"), d.get("bound_local_textures"), d.get("lights_exported"),
            d.get("zombie_spawns_exported"), proj))
    res = play(proj, a.seconds)
    res["steps"] = dict(steps, **res["steps"])
    print(json.dumps(res, indent=1))
    print("PLAYABLE CHECK: %s" % ("ALL OK" if res.get("ok") else "FAILED: " + ", ".join(k for k, v in res["steps"].items() if not v)))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
