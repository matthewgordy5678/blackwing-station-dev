r"""map_import_wizard.py - "New map" as a guided flow for the Blackwing Map Maker (OFFLINE: never launches BO7).

Steps
  1 source   a mesh (.obj / .glb / .gltf; .fbx -> convert to .glb first) or a BO3 map export folder
             (D:\zm_bo7_map_export\<map> with rooms\*\room.json)
  2 detect   units / up axis (what map_import's --units auto --up auto will pick), title, a markers JSON beside the
             mesh; for an export: the Map Maker project of its BO3 room data (map_import from-project) when there is
             one, else the whole-map OBJ + markers made from the rooms (map_import markers-from-export)
  3 host     'auto' (the importer's own whole-map navmesh fit), 'levelfit' (best host after the per-level fit),
             'recommend' (host_wizard.recommend #1, solo) or a BO7 map name; host_wizard's ranked table on demand
  4 import   -> data\maps\<key>.json; an existing project is NEVER overwritten (_v2, _v3 ...)
  5 post     dedupe room ids, auto zombie spawns (spawn_placer, a _spawns COPY), reachability, look score,
             wall piece check
  6 summary  what to fix next

API (other tools call these; nothing here edits map_import / map_maker_core):
  plan_import(mesh_or_export_path, name=None, log=print) -> plan dict (edit its fields, then)
  do_import(plan, log=print)                             -> project path (plan["result"] = the summary dict)
  run_wizard(parent=None)                                -> the Tk wizard window (Toplevel of parent, or a new Tk)

CLI:  py -3.12 tools\map_import_wizard.py                     (window)
      py -3.12 tools\map_import_wizard.py <path> [--name K] [--host H] [--no-<post step>] [--plan-only]
"""
import argparse
import copy
import glob
import json
import math
import os
import queue
import re
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import map_maker_core as M  # noqa: E402
import map_import as MI  # noqa: E402

MESH_EXTS = (".obj", ".glb", ".gltf")
POST_STEPS = [  # key, label, default
    ("dedupe", "Dedupe room ids (dedupe_room_ids)", True),
    ("spawns", "Auto zombie spawns (spawn_placer, written as a _spawns copy)", True),
    ("reach", "Reachability summary (map_reach)", True),
    ("look", "Look score (lookalike.score; slow on big maps)", False),
    ("walls", "Wall piece check (wall_piece_check.check)", True),
]
HOST_CHOICES = ["auto", "levelfit", "recommend"]


class WizardError(Exception):
    pass


# ===================================================================================================== helpers
def _err(e):
    return str(e) if str(e) else e.__class__.__name__


def _call(fn, *a, **k):
    """map_import reports user errors with SystemExit: turn them into WizardError (a GUI must not exit)"""
    try:
        return fn(*a, **k)
    except SystemExit as e:
        raise WizardError(_err(e))


def unique_key(key):
    """key, else key_v2, key_v3 ... - the first with no data\\maps\\<key>.json (and no _spawns copy)"""
    def taken(k):
        return any(os.path.exists(os.path.join(M.MAPS_DIR, k + sfx)) for sfx in (".json", "_spawns.json"))
    if not taken(key):
        return key
    n = 2
    while taken("%s_v%d" % (key, n)):
        n += 1
    return "%s_v%d" % (key, n)


def _obj_header(path, n=12):
    with open(path, encoding="utf-8", errors="replace") as f:
        return [f.readline() for _ in range(n)]


def _obj_bbox(path):
    lo, hi, nv = [math.inf] * 3, [-math.inf] * 3, 0
    with open(path, "rb") as f:
        for ln in f:
            if ln[:2] != b"v ":
                continue
            p = ln.split()
            try:
                v = (float(p[1]), float(p[2]), float(p[3]))
            except (IndexError, ValueError):
                continue
            if not all(math.isfinite(x) for x in v):
                continue
            nv += 1
            for i in range(3):
                if v[i] < lo[i]:
                    lo[i] = v[i]
                if v[i] > hi[i]:
                    hi[i] = v[i]
    return lo, hi, nv


def detect_mesh(path, log=print):
    """-> {"up", "units", "diag", "size", "vertices"} = what map_import import --units auto --up auto will use"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".obj":
        head = "".join(_obj_header(path)).lower()
        up = "z" if re.search(r"z[ -]?up|up[_ ]axis[: ]+z|husky", head) else "y"
        lo, hi, nv = _obj_bbox(path)
    else:
        groups, up = _call(MI.load_mesh, path)
        pts = [p for g in groups for t in g["tris"] for p in t if all(math.isfinite(v) for v in p)]
        nv = len(pts)
        lo = [min(p[i] for p in pts) for i in range(3)] if pts else [0, 0, 0]
        hi = [max(p[i] for p in pts) for i in range(3)] if pts else [0, 0, 0]
    if not nv:
        raise WizardError("no vertices in %s" % path)
    size = [hi[i] - lo[i] for i in range(3)]
    diag = math.sqrt(sum(s * s for s in size))
    units = "m" if diag < 600 else "in"      # map_import.to_game's auto rule
    s = MI.INCH[units]
    game = [size[0] * s, size[2] * s, size[1] * s] if up == "y" else [v * s for v in size]
    return {"up": up, "units": units, "diag": round(diag, 2), "size_game": [round(v) for v in game], "vertices": nv}


def _pretty(stem):
    return re.sub(r"[_\-]+", " ", stem).strip().title() or "Imported map"


def _mesh_title(path):
    if path.lower().endswith(".obj"):
        for ln in _obj_header(path, 3):
            m = re.match(r"#\s*(.+?)\s+-\s+whole map", ln.strip())
            if m:
                return m.group(1)
    elif path.lower().endswith(".gltf"):
        try:
            with open(path, encoding="utf-8") as f:
                g = json.load(f)
            sc = (g.get("scenes") or [{}])[g.get("scene", 0) or 0]
            if sc.get("name") and sc["name"].lower() not in ("scene", "root"):
                return sc["name"]
        except (OSError, ValueError, IndexError, TypeError):
            pass
    return _pretty(os.path.splitext(os.path.basename(path))[0])


def find_markers(mesh):
    """a markers JSON beside the mesh: <stem>_markers.json, <stem>.markers.json, markers.json, any *marker*.json"""
    d, stem = os.path.dirname(mesh), os.path.splitext(os.path.basename(mesh))[0]
    for c in (stem + "_markers.json", stem + ".markers.json", "markers.json"):
        p = os.path.join(d, c)
        if os.path.isfile(p):
            return p
    hits = sorted(glob.glob(os.path.join(d, "*marker*.json")))
    return hits[0] if hits else None


def is_export(path):
    return os.path.isdir(path) and bool(glob.glob(os.path.join(path, "rooms", "*", "room.json")))


def _export_rooms(export_dir):
    out = []
    for rj in sorted(glob.glob(os.path.join(export_dir, "rooms", "*", "room.json"))):
        if os.path.basename(os.path.dirname(rj)) == "_outside":
            continue
        try:
            with open(rj, encoding="utf-8") as f:
                out.append(json.load(f))
        except (OSError, ValueError):
            pass
    return out


def _export_source_project(export_dir):
    """data\\maps\\<map>.json made from this export's BO3 room data (the from-project path), else None"""
    b = os.path.basename(os.path.normpath(export_dir)).lower()
    keys = [b]
    try:
        import bo3_room_to_bo7_geo as geo
        keys += [k for k, v in geo.MAPS.items() if v[1].lower() == b]
        keys += [v for k, v in geo.MAP_ALIASES.items() if k == b]
    except Exception:  # noqa: BLE001
        pass
    for k in dict.fromkeys(keys):
        p = os.path.join(M.MAPS_DIR, k + ".json")
        if os.path.isfile(p):
            try:
                src = M.load_project(p)
            except (OSError, ValueError):
                continue
            if src.get("rooms") and not src.get("import"):
                return p
    return None


def _point(o):
    if isinstance(o, dict):
        o = o.get("origin") or o.get("pos")
    try:
        return [float(o[0]), float(o[1]), float(o[2])]
    except (TypeError, IndexError, ValueError):
        return None


def export_markers(export_dir, out, log=print):
    """markers for the whole-map OBJ of an export: play area = union of the room bounds + 256, start = the first BO3
    player start point (else the middle of the biggest room), + perks / wall-buys / box / PaP (markers-from-export)"""
    rooms = _export_rooms(export_dir)
    bs = [r["bounds"] for r in rooms if r.get("bounds")]
    base = {"_about": "map_import_wizard: markers made from %s" % export_dir, "units": "game"}
    if bs:
        base["area"] = [min(b["x0"] for b in bs) - 256, min(b["y0"] for b in bs) - 256,
                        max(b["x1"] for b in bs) + 256, max(b["y1"] for b in bs) + 256]
    start = None
    for r in rooms:
        for p in r.get("player_start_points") or []:
            start = start or _point(p)
    if start is None and bs:
        b = max(bs, key=lambda b: (b["x1"] - b["x0"]) * (b["y1"] - b["y0"]))
        start = [(b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0, float(b.get("floor_z", 0) or 0)]
    if start:
        base["player_start"] = start
    tmp = out + ".base.json"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(base, f, indent=1)
    try:
        MI.markers_from_export(export_dir, tmp, out, log=log)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return out


# ===================================================================================================== plan
def plan_import(mesh_or_export_path, name=None, log=print):
    """look at the source, detect everything map_import needs -> plan dict (edit it, then do_import(plan)).
    plan["errors"] non-empty = cannot import as is (e.g. FBX)."""
    src = os.path.abspath(os.path.normpath(str(mesh_or_export_path).strip().strip('"')))
    plan = {"source": src, "kind": None, "method": None, "mesh": None, "export_dir": None, "source_project": None,
            "models_dir": None, "name": None, "key": None, "title": None, "units": "auto", "up": "auto",
            "detected": {}, "markers": None, "markers_from_export": False, "host": "auto", "match_props": True,
            "post": {k: d for k, _l, d in POST_STEPS}, "spawns_per_room": 2, "notes": [], "warnings": [],
            "errors": []}
    W, N = plan["warnings"].append, plan["notes"].append
    if not os.path.exists(src):
        plan["errors"].append("not found: %s" % src)
        return plan
    stem = os.path.splitext(os.path.basename(os.path.normpath(src)))[0]
    if os.path.isdir(src):
        if not is_export(src):
            meshes = [p for e in MESH_EXTS for p in glob.glob(os.path.join(src, "*" + e))]
            if len(meshes) == 1:
                N("folder holds one mesh: using %s" % meshes[0])
                return plan_import(meshes[0], name, log)
            plan["errors"].append("folder is not a BO3 map export (no rooms\\*\\room.json) and does not hold exactly "
                                  "one .obj / .glb / .gltf")
            return plan
        plan["kind"] = "export"
        plan["export_dir"] = src
        rooms = _export_rooms(src)
        title = None
        try:
            with open(os.path.join(src, "map_summary.json"), encoding="utf-8") as f:
                summ = json.load(f)
            title = summ.get("map")
            plan["detected"].update({"units": summ.get("units"), "up": summ.get("up_axis")})
        except (OSError, ValueError):
            pass
        plan["detected"]["rooms"] = len(rooms)
        md = os.path.join(src, "models")
        plan["models_dir"] = md if os.path.isdir(md) else None
        whole = sorted(glob.glob(os.path.join(src, "whole_map", "*.obj")))
        plan["mesh"] = whole[0] if whole else None
        plan["source_project"] = _export_source_project(src)
        if plan["source_project"]:
            plan["method"] = "from-project"
            N("Map Maker project of this export's BO3 room data found: %s -> map_import from-project (real room "
              "walls, sheet doors, spawns, props)" % plan["source_project"])
        elif plan["mesh"]:
            plan["method"] = "import"
            plan["units"], plan["up"] = "in", "z"         # export README: 1 unit = 1 inch, Z up
            plan["markers_from_export"] = True
            N("no Map Maker project for this export: whole-map OBJ %s + markers from the rooms (area, start, "
              "perks / wall-buys / box / PaP)" % plan["mesh"])
        else:
            plan["errors"].append("export has no Map Maker project (data\\maps\\<map>.json) and no whole_map\\*.obj")
        if plan["mesh"] and plan["method"] == "import":
            try:
                plan["detected"].update(detect_mesh(plan["mesh"], log))
            except (OSError, WizardError) as e:
                W("could not scan the whole-map OBJ: %s" % _err(e))
        plan["title"] = title or _pretty(stem)
    else:
        ext = os.path.splitext(src)[1].lower()
        plan["kind"] = "mesh"
        plan["method"] = "import"
        plan["mesh"] = src
        if ext == ".fbx":
            plan["errors"].append("FBX is a closed binary format: convert it to .glb first (Blender: File > Import > "
                                  "FBX, then File > Export > glTF 2.0 (.glb); or FBX2glTF), then pick the .glb")
            return plan
        if ext not in MESH_EXTS:
            plan["errors"].append("unknown mesh type %s: use .obj, .glb or .gltf" % ext)
            return plan
        try:
            plan["detected"].update(detect_mesh(src, log))
        except (OSError, ValueError, WizardError) as e:
            plan["errors"].append("could not read the mesh: %s" % _err(e))
            return plan
        mk = find_markers(src)
        if mk:
            plan["markers"] = mk
            N("markers JSON beside the mesh: %s" % mk)
        else:
            N("no markers JSON beside the mesh: the importer puts a start near the middle and 2 zombie spots per room")
        plan["title"] = _mesh_title(src)
        d = plan["detected"]
        if d.get("units") == "m" and max(d.get("size_game") or [0]) < 400:
            W("the mesh is small (%s game units): a single prop rather than a level? Set units by hand if wrong"
              % d.get("size_game"))
    raw = name or stem
    plan["name"] = raw
    plan["key"] = unique_key(MI.key_of(raw))
    if plan["key"] != MI.key_of(raw):
        N("data\\maps\\%s.json exists: this import will be %s (never overwritten)" % (MI.key_of(raw), plan["key"]))
    plan["out"] = os.path.join(M.MAPS_DIR, plan["key"] + ".json")
    log("plan: %s %s -> %s (%s)" % (plan["kind"], src, plan["key"], plan["method"]))
    return plan


def rank_hosts(plan_or_project, modes=("solo",), log=print):
    """host_wizard.recommend on the plan's source project (from-project) or a project path / dict -> ranked rows.
    A mesh plan has no project before the import: None."""
    import host_wizard as HW
    p = plan_or_project
    if isinstance(p, dict) and "source" in p and "format" not in p:
        p = p.get("source_project")
        if not p:
            return None
    return HW.recommend(p, modes=modes, log=log)


def host_table_text(rows, top=12):
    if not rows:
        return "(no ranking)"
    out = ["%-4s %-15s %-20s %-8s %6s %8s %6s %6s  notes" % ("rank", "host", "title", "mode", "score", "nav", "start",
                                                              "dead")]
    for r in rows[:top]:
        bd = r.get("breakdown") or {}
        out.append("%-4s %-15s %-20s %-8s %6.3f %8s %5.0f%% %5.1f%%  %s" % (
            r.get("rank", "?"), r["host"], (r.get("title") or "")[:20], r["mode"], r["score"],
            "%s/%s" % (bd.get("rooms_on_nav", "-"), bd.get("rooms", "-")), 100 * (bd.get("start_room") or 0),
            100 * (bd.get("dead") or 0), "; ".join(r.get("notes") or [])[:90] + ("" if r.get("usable") else " [unusable]")))
    return "\n".join(out)


# ===================================================================================================== import
def _apply_host(proj, host, log):
    if host in (None, "", "auto"):
        return None
    if host == "levelfit":
        t = MI.host_fit_table(proj, log=log)
        if t:
            MI.set_host(proj, t[0][1], t[0][2], log)
            log("best host after the per-level fit: %s" % t[0][1])
            return t
        return None
    if host == "recommend":
        rows = rank_hosts(proj, log=log)
        best = next((r for r in rows or [] if r.get("usable")), None)
        if best:
            log("recommended host #1: %s (%s) score %.3f" % (best["host"], best.get("title"), best["score"]))
            _call(MI.pick_host, proj, best["host"], log)
        return rows
    _call(MI.pick_host, proj, host, log)
    return None


def do_import(plan, log=print):
    """run the import (+ the chosen post steps) -> the new project path. Never overwrites a project.
    plan["result"] = {"path", "key", "host", "rooms", "post": {...}, "fix_next": [...], ...}"""
    if plan.get("errors"):
        raise WizardError("; ".join(plan["errors"]))
    t0 = time.time()
    key = unique_key(plan.get("key") or MI.key_of(plan.get("name") or "map"))
    if key != plan.get("key"):
        log("key %s is taken now: using %s" % (plan.get("key"), key))
    plan["key"] = key
    out = os.path.join(M.MAPS_DIR, key + ".json")
    host = (plan.get("host") or "auto").strip()
    hosts_rows = None
    if plan["method"] == "from-project":
        log("from-project %s -> %s" % (plan["source_project"], key))
        proj = _call(MI.from_project, plan["source_project"], key[4:] if key.startswith("imp_") else key,
                     plan.get("title"), log)
        hosts_rows = _apply_host(proj, host, log)
        if plan.get("match_props", True) and plan.get("models_dir"):
            log("matching props to BO7 stand-ins from %s" % plan["models_dir"])
            _call(MI.match_project_props, proj, plan["models_dir"], log)
    else:
        mesh = plan.get("mesh")
        if not mesh or not os.path.isfile(mesh):
            raise WizardError("mesh not found: %s" % mesh)
        markers = plan.get("markers") or None
        if plan.get("markers_from_export") and not markers and plan.get("export_dir"):
            markers = export_markers(plan["export_dir"], os.path.join(M.MAPS_DIR, key + "_markers.json"), log)
            plan["markers"] = markers
            log("markers written: %s" % markers)
        first = host if host not in ("levelfit", "recommend") else "auto"
        log("import %s -> %s (units %s, up %s, host %s)" % (mesh, key, plan.get("units"), plan.get("up"), first))
        proj = _call(MI.import_mesh, mesh, key, plan.get("title"), plan.get("units") or "auto",
                     plan.get("up") or "auto", markers, first, log=log)
        if host in ("levelfit", "recommend"):
            hosts_rows = _apply_host(proj, host, log)
    proj["map"] = key
    if plan.get("title"):
        proj["title"] = plan["title"]
    post = plan.get("post") or {}
    res = {"key": key, "path": out, "method": plan["method"], "source": plan["source"], "post": {}, "fix_next": [],
           "copies": []}
    if post.get("dedupe"):
        import dedupe_room_ids as DD
        dups = DD.duplicates(proj)
        notes = DD.fix_project(proj) if dups else []
        res["post"]["dedupe"] = {"duplicates": dups, "notes": notes}
        log("dedupe: %d duplicate room id(s)%s" % (len(dups), " fixed" if dups else ""))
    _call(MI.fit_rooms, proj, log)
    proj.setdefault("log", []).append("%s map_import_wizard: %s from %s" % (M.now(), plan["method"], plan["source"]))
    if os.path.exists(out):          # paranoia: never overwrite (another tool may have saved meanwhile)
        out = os.path.join(M.MAPS_DIR, unique_key(key) + ".json")
        proj["map"] = os.path.splitext(os.path.basename(out))[0]
        res["key"], res["path"] = proj["map"], out
    path = M.save_project(proj, out)
    log("saved %s" % path)
    res.update({"host": proj.get("bo7map"), "host_title": proj.get("bo7_title"), "rooms": len(proj.get("rooms", [])),
                "levels": len({r.get("level", 0) for r in proj.get("rooms", [])}),
                "walls": len(proj.get("walls", [])), "doors": len(proj.get("doors", [])),
                "props": len(proj.get("props", [])), "zombie_spawns": len(proj.get("zombie_spawns", [])),
                "player_spawns": len(proj.get("player_spawns", [])), "perks": len(proj.get("perks", [])),
                "buys": len(proj.get("buys", [])), "hosts": hosts_rows})
    _post_steps(plan, proj, path, res, log)
    res["fix_next"] = fix_next(plan, res)
    res["seconds"] = round(time.time() - t0, 1)
    plan["result"] = res
    log("done in %.1f s: %s" % (res["seconds"], path))
    return path


def _post_steps(plan, proj, path, res, log):
    post = plan.get("post") or {}

    def step(name, fn):
        try:
            res["post"][name] = fn()
        except SystemExit as e:
            res["post"][name] = {"error": _err(e)}
        except Exception as e:  # noqa: BLE001
            res["post"][name] = {"error": "%s: %s" % (e.__class__.__name__, e)}
            log(traceback.format_exc().rstrip())
        if isinstance(res["post"][name], dict) and res["post"][name].get("error"):
            log("%s FAILED: %s" % (name, res["post"][name]["error"]))

    if post.get("spawns"):
        def sp():
            import spawn_placer as SP
            r = SP.place(path, per_room=int(plan.get("spawns_per_room") or 2), dry_run=False, log=log)
            if r.get("written"):
                res["copies"].append(r["written"])
            return {"added": len(r.get("added", [])), "skipped": [s if isinstance(s, str) else s.get("room", s)
                                                                  for s in r.get("skipped", [])],
                    "off_nav": len(r.get("existing_off_navmesh", [])), "written": r.get("written")}
        step("spawns", sp)
    if post.get("reach"):
        def rc():
            import map_reach as MR
            rm = MR.reach_map(proj)
            why = MR.unreachable_reasons(proj, rm)
            fixes = MR.propose_link_fixes(proj, rm)
            out = {"counts": rm["counts"], "start": rm["start"],
                   "unreachable": {k: v[0] for k, v in why.items()}, "fixes": [f["text"] for f in fixes]}
            try:
                b = MR.budget_stats(proj)
                out["budget"] = {"cap": b["cap"], "over": b["over"][:10], "biggest": b["biggest"]}
            except Exception as e:  # noqa: BLE001
                out["budget"] = {"error": _err(e)}
            log("reach: %s" % ", ".join("%s %d" % kv for kv in rm["counts"].items()))
            return out
        step("reach", rc)
    if post.get("look"):
        def lk():
            import lookalike as LA
            s = LA.score(copy.deepcopy(proj), log=lambda *a: None, write=False)
            rooms = s.get("rooms") or []
            log("look score %s" % s.get("score"))
            return {"score": s.get("score"), "lowest": [(r.get("room"), r.get("score"), r.get("reason"))
                                                         for r in rooms[:5]]}
        step("look", lk)
    if post.get("walls"):
        def wc():
            import wall_piece_check as WPC
            r = WPC.check(proj, log=log)
            return {"ok": r.get("ok"), "warnings": r.get("warnings", []), "classes": r.get("classes", {})}
        step("walls", wc)


def fix_next(plan, res):
    """the summary's to-do list, most important first"""
    out = []
    p = res.get("post", {})
    for w in plan.get("warnings") or []:
        out.append(w)
    if not plan.get("markers") and plan.get("method") == "import":
        out.append("No markers JSON: the start is near the middle. Add a markers file (player_start, zombie_spawns, "
                   "doors, props) beside the mesh and re-run the wizard if the start is wrong.")
    rc = p.get("reach") or {}
    if rc.get("unreachable"):
        out.append("%d room(s) unreachable from the start: %s" % (
            len(rc["unreachable"]), "; ".join("%s: %s" % kv for kv in list(rc["unreachable"].items())[:5])))
        if rc.get("fixes"):
            out.append("map_reach can fix links: py -3.12 tools\\map_reach.py %s --fix-copy <copy.json> (%d proposal(s))"
                       % (res["path"], len(rc["fixes"])))
    if (rc.get("budget") or {}).get("over"):
        out.append("rooms over the entity budget: %s -> map_reach --split-copy" % ", ".join(
            "%s %d" % tuple(x) for x in rc["budget"]["over"][:5]))
    sp = p.get("spawns") or {}
    if sp.get("written"):
        out.append("Auto spawns are in the COPY %s (%d added); open that copy if you want them." % (
            sp["written"], sp.get("added", 0)))
    if sp.get("skipped"):
        out.append("%d room(s) got no new zombie spawn (no host navmesh there, or every spot too near a wall; the "
                   "log has each reason): %s" % (
            len(sp["skipped"]), ", ".join(str(s) for s in sp["skipped"][:8])))
    wc = p.get("walls") or {}
    for w in (wc.get("warnings") or [])[:4]:
        out.append("walls: " + w)
    lk = p.get("look") or {}
    if lk.get("lowest"):
        out.append("lowest look score rooms: %s" % ", ".join("%s %s" % (r, s) for r, s, _w in lk["lowest"][:3]))
    for k, v in p.items():
        if isinstance(v, dict) and v.get("error"):
            out.append("post step %s failed: %s" % (k, v["error"]))
    if res.get("zombie_spawns", 0) == 0 and not sp.get("added"):
        out.append("no zombie spawns in the project: tick 'Auto zombie spawns' or place them in the Map Maker")
    out.append("Next: open %s in the Map Maker, then build: py -3.12 tools\\map_import.py build %s --level-fit "
               "--no-compile (Test in BO7 later)" % (res["key"], res["path"]))
    return out


def summary_text(plan, res=None):
    res = res or plan.get("result") or {}
    L = ["Imported %s -> %s" % (plan.get("source"), res.get("path")),
         "method %s, host %s (%s), %s room(s) on %s level(s), %s walls, %s doors, %s props, %s zombie / %s player "
         "spawns, %s perks, %s buys  (%.1f s)" % (
             res.get("method"), res.get("host"), res.get("host_title"), res.get("rooms"), res.get("levels"),
             res.get("walls"), res.get("doors"), res.get("props"), res.get("zombie_spawns"), res.get("player_spawns"),
             res.get("perks"), res.get("buys"), res.get("seconds") or 0), ""]
    p = res.get("post") or {}
    if "dedupe" in p:
        d = p["dedupe"]
        L.append("dedupe: %s" % (d.get("error") or ("%d duplicate id(s) fixed" % len(d.get("duplicates") or {}))))
    if "spawns" in p:
        d = p["spawns"]
        L.append("spawns: %s" % (d.get("error") or "%d added -> %s" % (d.get("added", 0), d.get("written") or "nothing written")))
    if "reach" in p:
        d = p["reach"]
        L.append("reach: %s" % (d.get("error") or ", ".join("%s %d" % kv for kv in d["counts"].items())))
    if "look" in p:
        d = p["look"]
        L.append("look score: %s" % (d.get("error") or d.get("score")))
    if "walls" in p:
        d = p["walls"]
        L.append("wall piece check: %s" % (d.get("error") or ("OK" if d.get("ok") else "%d warning(s)" % len(d.get("warnings") or []))))
    if res.get("hosts"):
        L += ["", "host ranking:", host_table_text(res["hosts"], 6) if isinstance(res["hosts"][0], dict) else
              "\n".join("%-15s level fit %.1f%%" % (r[1], 100 * r[0]) for r in res["hosts"][:6])]
    L += ["", "What to fix next:"] + ["  %d. %s" % (i + 1, t) for i, t in enumerate(res.get("fix_next") or [])]
    return "\n".join(L)


# ===================================================================================================== GUI
def run_wizard(parent=None):
    """the New Map wizard window -> Toplevel (or Tk when parent is None; the caller runs mainloop)"""
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("New map - import wizard")
    win.geometry("900x620")
    win.minsize(760, 520)
    st = {"plan": None, "page": 0, "busy": False, "rows": None}
    q = queue.Queue()

    head = ttk.Label(win, font=("Segoe UI", 12, "bold"))
    head.pack(anchor="w", padx=12, pady=(10, 2))
    sub = ttk.Label(win, foreground="#555", wraplength=860, justify="left")
    sub.pack(anchor="w", padx=12)
    body = ttk.Frame(win)
    body.pack(fill="both", expand=True, padx=12, pady=8)
    nav = ttk.Frame(win)
    nav.pack(fill="x", padx=12, pady=(0, 10))
    status = ttk.Label(nav, foreground="#555")
    status.pack(side="left")
    b_next = ttk.Button(nav, text="Next >")
    b_next.pack(side="right")
    b_back = ttk.Button(nav, text="< Back")
    b_back.pack(side="right", padx=6)

    def logbox(master, h=12):
        fr = ttk.Frame(master)
        t = tk.Text(fr, height=h, wrap="none", font=("Consolas", 9))
        ys = ttk.Scrollbar(fr, orient="vertical", command=t.yview)
        xs = ttk.Scrollbar(fr, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        t.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        fr.rowconfigure(0, weight=1)
        fr.columnconfigure(0, weight=1)
        return fr, t

    def put(t, s):
        t.configure(state="normal")
        t.insert("end", s + "\n")
        t.see("end")

    def run_bg(fn, done, out):
        if st["busy"]:
            return
        st["busy"] = True
        status.configure(text="working ...")
        refresh_nav()

        def work():
            try:
                r = fn(lambda *a: q.put(("log", out, " ".join(str(x) for x in a))))
                q.put(("done", done, r, None))
            except Exception as e:  # noqa: BLE001
                q.put(("log", out, traceback.format_exc().rstrip()))
                q.put(("done", done, None, e))
        threading.Thread(target=work, daemon=True).start()

    def pump():
        try:
            while True:
                m = q.get_nowait()
                if m[0] == "log":
                    if m[1] is not None and m[1].winfo_exists():
                        put(m[1], m[2])
                else:
                    st["busy"] = False
                    status.configure(text="error: %s" % _err(m[3]) if m[3] else "")
                    m[1](m[2], m[3])
                    refresh_nav()
        except queue.Empty:
            pass
        if win.winfo_exists():
            win.after(100, pump)

    # ---------------------------------------------------------------- page 1: source
    p1 = ttk.Frame(body)
    v_src = tk.StringVar()
    r = ttk.Frame(p1)
    r.pack(fill="x")
    ttk.Entry(r, textvariable=v_src).pack(side="left", fill="x", expand=True)

    def pick_mesh():
        f = filedialog.askopenfilename(parent=win, title="Map mesh", filetypes=[
            ("Map meshes", "*.obj *.glb *.gltf *.fbx"), ("All files", "*.*")])
        if f:
            v_src.set(os.path.normpath(f))
            analyse()

    def pick_dir():
        d = filedialog.askdirectory(parent=win, title="BO3 map export folder (rooms\\*\\room.json)",
                                    initialdir=r"D:\zm_bo7_map_export" if os.path.isdir(r"D:\zm_bo7_map_export") else None)
        if d:
            v_src.set(os.path.normpath(d))
            analyse()
    ttk.Button(r, text="Mesh file...", command=pick_mesh).pack(side="left", padx=4)
    ttk.Button(r, text="BO3 export folder...", command=pick_dir).pack(side="left")
    ttk.Button(r, text="Analyse", command=lambda: analyse()).pack(side="left", padx=4)
    f1, t1 = logbox(p1, 16)
    f1.pack(fill="both", expand=True, pady=8)

    def analyse():
        s = v_src.get().strip()
        if not s:
            return
        t1.delete("1.0", "end")

        def done(plan, e):
            if e:
                return
            st["plan"] = plan
            st["rows"] = None
            put(t1, "")
            put(t1, "kind:    %s   method: %s" % (plan["kind"], plan["method"]))
            put(t1, "title:   %s" % plan["title"])
            put(t1, "key:     %s  ->  %s" % (plan["key"], plan.get("out")))
            if plan.get("detected"):
                put(t1, "detected: %s" % json.dumps(plan["detected"]))
            for n in plan["notes"]:
                put(t1, "note:    " + n)
            for w in plan["warnings"]:
                put(t1, "WARNING: " + w)
            for x in plan["errors"]:
                put(t1, "ERROR:   " + x)
            load_details()
        run_bg(lambda lg: plan_import(s, log=lg), done, t1)

    # ---------------------------------------------------------------- page 2: details
    p2 = ttk.Frame(body)
    v_name, v_title, v_units, v_up, v_mk, v_method = (tk.StringVar() for _ in range(6))
    v_props = tk.BooleanVar(value=True)
    grid = ttk.Frame(p2)
    grid.pack(fill="x")
    rows2 = [("Project key (data\\maps\\<key>.json)", ttk.Entry(grid, textvariable=v_name, width=50)),
             ("Title", ttk.Entry(grid, textvariable=v_title, width=50)),
             ("Units", ttk.Combobox(grid, textvariable=v_units, values=["auto", "m", "cm", "in"], width=10,
                                    state="readonly")),
             ("Up axis", ttk.Combobox(grid, textvariable=v_up, values=["auto", "y", "z"], width=10, state="readonly"))]
    for i, (lab, w) in enumerate(rows2):
        ttk.Label(grid, text=lab).grid(row=i, column=0, sticky="w", pady=3)
        w.grid(row=i, column=1, sticky="w", pady=3)
    mkr = ttk.Frame(grid)
    ttk.Label(grid, text="Markers JSON (optional)").grid(row=4, column=0, sticky="w", pady=3)
    mkr.grid(row=4, column=1, sticky="we")
    ttk.Entry(mkr, textvariable=v_mk, width=60).pack(side="left")
    def pick_markers():
        f = filedialog.askopenfilename(parent=win, title="Markers JSON", filetypes=[("JSON", "*.json")])
        if f:
            v_mk.set(os.path.normpath(f))
    ttk.Button(mkr, text="...", width=3, command=pick_markers).pack(side="left", padx=4)
    ttk.Label(grid, text="Method").grid(row=5, column=0, sticky="w", pady=3)
    meth = ttk.Frame(grid)
    meth.grid(row=5, column=1, sticky="w")
    rb_fp = ttk.Radiobutton(meth, text="from-project (BO3 room data)", variable=v_method, value="from-project")
    rb_im = ttk.Radiobutton(meth, text="import mesh", variable=v_method, value="import")
    rb_fp.pack(side="left")
    rb_im.pack(side="left", padx=8)
    ttk.Checkbutton(grid, text="match props to BO7 stand-ins (from-project, export models)",
                    variable=v_props).grid(row=6, column=1, sticky="w", pady=3)
    info2 = ttk.Label(p2, foreground="#555", wraplength=840, justify="left")
    info2.pack(anchor="w", pady=10)

    def load_details():
        p = st["plan"]
        if not p:
            return
        v_name.set(p["key"] or "")
        v_title.set(p["title"] or "")
        v_units.set(p["units"])
        v_up.set(p["up"])
        v_mk.set(p.get("markers") or "")
        v_method.set(p["method"] or "import")
        v_props.set(p.get("match_props", True))
        rb_fp.configure(state="normal" if p.get("source_project") else "disabled")
        rb_im.configure(state="normal" if p.get("mesh") else "disabled")
        d = p.get("detected") or {}
        info2.configure(text="Detected: units %s, up %s, size %s game units, %s vertices. 'auto' uses exactly these. "
                             "%s" % (d.get("units"), d.get("up"), d.get("size_game"), d.get("vertices"),
                                     "Markers: made from the export rooms at import." if p.get("markers_from_export")
                                     else ""))

    def save_details():
        p = st["plan"]
        k = re.sub(r"[^a-z0-9_]", "_", v_name.get().strip().lower()) or p["key"]
        if not k.startswith("imp_"):
            k = MI.key_of(k)
        p["key"] = unique_key(k)
        if p["key"] != k:
            messagebox.showinfo("Key taken", "%s exists: the import will be %s" % (k, p["key"]), parent=win)
        v_name.set(p["key"])
        p["title"] = v_title.get().strip() or p["title"]
        p["units"], p["up"] = v_units.get(), v_up.get()
        p["markers"] = v_mk.get().strip() or None
        if v_method.get() == "import" and p["kind"] == "export" and not p["markers"]:
            p["markers_from_export"] = True
            if p["units"] == "auto":
                p["units"], p["up"] = "in", "z"
        p["method"] = v_method.get() or p["method"]
        p["match_props"] = bool(v_props.get())
        p["out"] = os.path.join(M.MAPS_DIR, p["key"] + ".json")

    # ---------------------------------------------------------------- page 3: host
    p3 = ttk.Frame(body)
    v_host = tk.StringVar(value="auto")
    hr = ttk.Frame(p3)
    hr.pack(fill="x")
    ttk.Label(hr, text="Host").pack(side="left")
    try:
        import host_wizard as HW
        hosts = [h for h, _t in HW.HOSTS]
    except Exception:  # noqa: BLE001
        hosts = []
    ttk.Combobox(hr, textvariable=v_host, values=HOST_CHOICES + hosts, width=22).pack(side="left", padx=6)
    ttk.Button(hr, text="Rank hosts (host_wizard)", command=lambda: rank()).pack(side="left")
    ttk.Label(p3, foreground="#555", wraplength=840, justify="left", text=(
        "auto = the importer's own whole-map navmesh fit over every probed host. levelfit = best host after the "
        "per-level fit. recommend = host_wizard's #1 (solo) applied after the import. Or pick / type a BO7 map. "
        "A mesh has no project before the import: its ranking is shown on the summary page.")).pack(anchor="w", pady=6)
    cols = ("rank", "host", "title", "mode", "score", "nav", "start", "dead", "notes")
    tv = ttk.Treeview(p3, columns=cols, show="headings", height=8)
    for c, w in zip(cols, (40, 110, 140, 70, 60, 60, 50, 50, 300)):
        tv.heading(c, text=c)
        tv.column(c, width=w, anchor="w")
    tv.pack(fill="x", pady=4)
    tv.bind("<Double-1>", lambda e: v_host.set(tv.item(tv.focus(), "values")[1]) if tv.focus() else None)
    f3, t3 = logbox(p3, 6)
    f3.pack(fill="both", expand=True)

    def rank():
        p = st["plan"]
        if not p:
            return
        if not p.get("source_project") or p.get("method") != "from-project":
            put(t3, "A mesh has no Map Maker project before the import: pick auto / recommend, the ranking comes "
                    "on the summary page.")
            return

        def done(rows, e):
            st["rows"] = rows
            tv.delete(*tv.get_children())
            for r in rows or []:
                bd = r.get("breakdown") or {}
                tv.insert("", "end", values=(r.get("rank"), r["host"], r.get("title"), r["mode"], r["score"],
                                             "%s/%s" % (bd.get("rooms_on_nav", "-"), bd.get("rooms", "-")),
                                             "%.0f%%" % (100 * (bd.get("start_room") or 0)),
                                             "%.1f%%" % (100 * (bd.get("dead") or 0)),
                                             "; ".join(r.get("notes") or []) + ("" if r.get("usable") else " [unusable]")))
            put(t3, "double-click a row to use that host")
        run_bg(lambda lg: rank_hosts(p, modes=("solo", "survival"), log=lg), done, t3)

    # ---------------------------------------------------------------- page 4: post steps
    p4 = ttk.Frame(body)
    v_post = {k: tk.BooleanVar(value=d) for k, _l, d in POST_STEPS}
    for k, lab, _d in POST_STEPS:
        ttk.Checkbutton(p4, text=lab, variable=v_post[k]).pack(anchor="w", pady=3)
    v_per = tk.IntVar(value=2)
    pr = ttk.Frame(p4)
    pr.pack(anchor="w", pady=8)
    ttk.Label(pr, text="zombie spawns per room").pack(side="left")
    ttk.Spinbox(pr, from_=1, to=6, textvariable=v_per, width=4).pack(side="left", padx=6)

    # ---------------------------------------------------------------- page 5: run
    p5 = ttk.Frame(body)
    lab5 = ttk.Label(p5, wraplength=840, justify="left")
    lab5.pack(anchor="w")
    b_run = ttk.Button(p5, text="Import now", command=lambda: go())
    b_run.pack(anchor="w", pady=6)
    f5, t5 = logbox(p5, 18)
    f5.pack(fill="both", expand=True)

    def go():
        p = st["plan"]
        p["host"] = v_host.get().strip() or "auto"
        p["post"] = {k: bool(v.get()) for k, v in v_post.items()}
        try:
            p["spawns_per_room"] = int(v_per.get())
        except (tk.TclError, ValueError):
            p["spawns_per_room"] = 2
        t5.delete("1.0", "end")

        def done(path, e):
            if e:
                messagebox.showerror("Import failed", _err(e), parent=win)
                return
            t6.delete("1.0", "end")
            put(t6, summary_text(p))
            show(5)
        run_bg(lambda lg: do_import(p, log=lg), done, t5)

    # ---------------------------------------------------------------- page 6: summary
    p6 = ttk.Frame(body)
    f6, t6 = logbox(p6, 24)
    f6.pack(fill="both", expand=True)

    pages = [(p1, "1  Source", "A map mesh (.obj / .glb / .gltf; .fbx: convert to .glb first) or a BO3 map export "
                               "folder (D:\\zm_bo7_map_export\\<map>). Pick one, then Analyse."),
             (p2, "2  Detected settings", "Units, up axis, title and markers as detected. Change only what is wrong."),
             (p3, "3  BO7 host map", "Which BO7 map the import stands on."),
             (p4, "4  After the import", "Checks and helpers run on the new project."),
             (p5, "5  Import", "Writes data\\maps\\<key>.json (never overwrites a project). Offline: BO7 is not "
                               "started."),
             (p6, "6  Summary", "What was made and what to fix next.")]

    def refresh_nav():
        i = st["page"]
        p = st["plan"]
        ok = bool(p) and not p.get("errors")
        b_back.configure(state="normal" if (0 < i < 5 and not st["busy"]) else "disabled")
        if i == 5:
            b_next.configure(text="Close", state="normal", command=win.destroy)
        else:
            b_next.configure(text="Next >", command=lambda: show(st["page"] + 1),
                             state="normal" if (ok and not st["busy"] and i < 4) else "disabled")
        b_run.configure(state="disabled" if st["busy"] or (p or {}).get("result") else "normal")

    def show(i):
        if st["page"] == 1 and i == 2 and st["plan"]:
            save_details()
        if i == 4:
            p = st["plan"]
            lab5.configure(text="%s  ->  %s\nmethod %s, units %s, up %s, host %s, markers %s\npost: %s" % (
                p["source"], os.path.join(M.MAPS_DIR, p["key"] + ".json"), v_method.get(), p["units"], p["up"],
                v_host.get(), p.get("markers") or ("from export rooms" if p.get("markers_from_export") else "none"),
                ", ".join(k for k, v in v_post.items() if v.get()) or "none"))
        for f, _h, _s in pages:
            f.pack_forget()
        f, h, s = pages[i]
        f.pack(fill="both", expand=True)
        head.configure(text=h)
        sub.configure(text=s)
        st["page"] = i
        refresh_nav()
    b_back.configure(command=lambda: show(st["page"] - 1))
    show(0)
    win.after(100, pump)
    return win


# ===================================================================================================== CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", nargs="?", help="mesh or BO3 export folder (none: open the window)")
    ap.add_argument("--name")
    ap.add_argument("--title")
    ap.add_argument("--host", default="auto")
    ap.add_argument("--method", choices=["from-project", "import"])
    ap.add_argument("--plan-only", action="store_true")
    for k, _l, d in POST_STEPS:
        ap.add_argument("--no-" + k, action="store_true") if d else ap.add_argument("--" + k, action="store_true")
    ap.add_argument("--json", help="write the plan (+ result) here")
    a = ap.parse_args(argv)
    if not a.source:
        w = run_wizard()
        w.mainloop()
        return 0
    plan = plan_import(a.source, a.name)
    if a.title:
        plan["title"] = a.title
    if a.method:
        if a.method == "import" and plan["kind"] == "export":
            plan["markers_from_export"] = not plan.get("markers")
            plan["units"], plan["up"] = "in", "z"
        plan["method"] = a.method
    plan["host"] = a.host
    for k, _l, d in POST_STEPS:
        plan["post"][k] = (not getattr(a, "no_" + k)) if d else getattr(a, k)
    print(json.dumps({k: v for k, v in plan.items() if k != "result"}, indent=1))
    rc = 0
    if not a.plan_only:
        if plan["errors"]:
            print("cannot import: " + "; ".join(plan["errors"]))
            rc = 1
        else:
            do_import(plan)
            print()
            print(summary_text(plan))
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(plan, f, indent=1, default=str)
    return rc


if __name__ == "__main__":
    sys.exit(main())
