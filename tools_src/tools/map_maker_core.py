r"""map_maker_core.py - the no-window half of the Blackwing MAP MAKER (tools\map_maker.pyw). main pc helper MAP MAKER, 11-29.

Our BO3 maps on a BO7 host map, as an editable PROJECT (data\maps\<map>.json):
  rooms, walls (BO3 collision boxes + drawn walls), doors (price, rooms it opens, slab boxes), buy spots (wall-buy,
  mystery box, Wunderfizz, armor wall), perk machines, zombie / player spawns, props (BO3 model -> BO7 stand-in).
It does not re-implement the port: it reuses
  tools\bo3_room_to_bo7_geo.py   tile_box / check_box / tile_obb / load_catalog / survey_grid (the proven tiler)
  tools\harvest_pack.py          run_build (the pack builder: GSC + Lua + compile check + nav check), run_switch
The project is an overlay on the pack's tiled plan (data\geo_port\harvest_pack_firefly_geo.json): unchanged boxes keep
their tiles, moved / new boxes are re-tiled with the probe catalog read FRESH from
kronos\geo_port_probe\<bo7map>.json each time (another agent may add classes, e.g. probe v0.8).
Proven BO7 rules it follows: only the player-tested, UNTURNED brush classes block (task_col 70x151x173 / 69x123x204 /
69x86x197, perk_machine_choice_clip 70x116x147); turned clones and props never block; ~264 entities free, rooms stream
one at a time; zombies use BO7's navmesh (tiles cut it ~45 units).

Commands (py -3.12 or E:\bw_tools_build\venv\Scripts\python.exe, with -I):
  map_maker_core.py new-harvest [--out data\maps\harvest.json]     project from the current Harvest pack
  map_maker_core.py check <project.json>                           live checks as text
  map_maker_core.py build <project.json> [--no-compile]             derived plan -> harvest_pack builder -> mod
  map_maker_core.py switch on|off|status                            the pack's Test-in-BO7 switch (never starts BO7)
"""
import argparse
import copy
import json
import re
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)          # -I drops the script folder from sys.path
import bo3_room_to_bo7_geo as geo  # noqa: E402

PROTO = geo.PROTO                 # bw_paths workbench (tools exe) or the folder above tools\\
MAPS_DIR = os.path.join(PROTO, "data", "maps")
KRONOS = geo.KRONOS
PROBE_DIR = os.path.join(KRONOS, "geo_port_probe")

HARVEST = {
    "map": "harvest", "title": "Harvest Feast", "bo7map": "zm_sat_firefly", "bo7_title": "Ashes of the Damned",
    "builder": "harvest_pack",
    "base_plan": os.path.join(PROTO, "data", "geo_port", "harvest_pack_firefly_geo.json"),
    "build_info": os.path.join(PROTO, "data", "geo_port", "harvest_pack_firefly_build.json"),
}
BUY_KINDS = ("wall-buy", "mystery box", "wunderfizz", "armor wall")
FLOOR_PAD = 12.0          # zombie / player capsule radius-ish, used by the 2D checks
SINK, CAP = 8.0, 256.0    # collision band of a drawn wall: floor-8 .. floor+256 (harvest_pack defaults)


# ===================================================================================================== small helpers
def now():
    return time.strftime("%Y-%m-%d %H:%M")


def rd(v, n=2):
    return [round(float(x), n) for x in v]


def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def probe_path(bo7map):
    """probe v0.9 writes kronos\\geo_port_probe_<short>\\<map>.json (one store per map); older probes wrote the shared
    kronos\\geo_port_probe\\<map>.json. The newer of the two wins."""
    short = re.sub(r"[^a-z0-9]", "", bo7map.lower().replace("zm_sat_", "").replace("zm_", "")) or "map"
    cands = [p for p in (os.path.join(KRONOS, "geo_port_probe_" + short, bo7map + ".json"),
                         os.path.join(PROBE_DIR, bo7map + ".json")) if os.path.isfile(p)]
    if not cands:
        return os.path.join(PROBE_DIR, bo7map + ".json")
    return max(cands, key=os.path.getmtime)


def probe_valid(bo7map):
    """-> (ok, why). The probe's in-memory store is shared by every map of one game session (before v0.9): a later map
    saved its few keys on top of the previous map's grid and done marker. Stale = done marker later than its own
    clock, or another map's name."""
    p = probe_path(bo7map)
    try:
        v = load_json(p).get("values", {})
    except (OSError, ValueError):
        return False, "no probe json"
    if v.get("mapname") and v.get("mapname") != bo7map:
        return False, "written on %s" % v.get("mapname")
    try:
        if v.get("marker_done") is not None and float(v["marker_done"]) > float(v.get("time", 0)) + 1:
            return False, "stale: its done marker (%s) is from an earlier map of the same game session (time %s)" % (
                v["marker_done"], v.get("time"))
    except (TypeError, ValueError):
        pass
    if not str(v.get("result", "")).startswith("PASS"):
        return False, "no PASS result (%s)" % str(v.get("result", ""))[:40]
    return True, "ok"


def probe_values(bo7map):
    p = probe_path(bo7map)
    if not os.path.isfile(p):
        return {}
    try:
        return load_json(p).get("values", {})
    except (OSError, ValueError):
        return {}


def room_at(rooms, x, y):
    """the room whose floor rectangle holds (x, y); corridors (way_*) win over big rooms; None outside"""
    best = None
    for r in rooms:
        b = r["bounds"]
        if b["x0"] <= x <= b["x1"] and b["y0"] <= y <= b["y1"]:
            area = (b["x1"] - b["x0"]) * (b["y1"] - b["y0"])
            if best is None or area < best[0]:
                best = (area, r["id"])
    return best[1] if best else None


def nearest_room(rooms, x, y):
    rid = room_at(rooms, x, y)
    if rid:
        return rid

    def d(r):
        b = r["bounds"]
        return math.hypot(max(b["x0"] - x, 0, x - b["x1"]), max(b["y0"] - y, 0, y - b["y1"]))
    return min(rooms, key=d)["id"] if rooms else None


def room_by_id(proj, rid):
    for r in proj["rooms"]:
        if r["id"] == rid:
            return r
    return None


# ===================================================================================================== asset lookups
_ASSET_INDEX = None


def _asset_index():
    """tools\\asset_index.py (Asset Browser API, another agent) when it exists: search(kind, text), get(name)"""
    global _ASSET_INDEX
    if _ASSET_INDEX is None:
        try:
            import asset_index  # noqa: F401
            _ASSET_INDEX = asset_index
        except Exception:      # noqa: BLE001  (missing or broken: use the stub below)
            _ASSET_INDEX = False
    return _ASSET_INDEX or None


_STUB_CACHE = {}


def _stub_rows(kind):
    if kind in _STUB_CACHE:
        return _STUB_CACHE[kind]
    rows = []
    try:
        if kind == "model":
            j = load_json(os.path.join(PROTO, "data", "prop_match", "bo7_props_all.json"))
            for k, v in sorted(j.items()):
                sz = v.get("size") or [0, 0, 0]
                rows.append((k, "%s  (%dx%dx%d, %s)" % (k, sz[0], sz[1], sz[2], v.get("kind", ""))))
        elif kind == "weapon":
            j = load_json(os.path.join(PROTO, "data", "weapons_map.json"))
            for g in j.get("guns", []):
                rows.append((g["key"], "%s  = %s (BO7 %s, wall %s)" % (g["key"], g.get("our_name", ""),
                                                                       g.get("bo7_name", g.get("bo7_stem", "")),
                                                                       g.get("wall_cost", "-"))))
        elif kind == "perk":
            j = load_json(os.path.join(PROTO, "data", "perks", "perks.json"))
            for p in j.get("perks", []):
                rows.append((p["id"], "%s  = %s (%s)" % (p["id"], p.get("name", ""), p.get("cost", ""))))
    except (OSError, ValueError, KeyError):
        pass
    _STUB_CACHE[kind] = rows
    return rows


def asset_search(kind, text="", limit=400):
    """-> [(name, label)]. kind: model | weapon | perk (| anything asset_index knows). Swappable: the Asset Browser
    API is used when tools\\asset_index.py exists, else our own data files."""
    ai = _asset_index()
    if ai is not None and hasattr(ai, "search"):
        try:
            out = []
            for r in ai.search(kind, text)[:limit]:
                if isinstance(r, dict):
                    n = r.get("name") or r.get("id") or str(r)
                    out.append((n, r.get("label") or n))
                elif isinstance(r, (list, tuple)):
                    out.append((str(r[0]), str(r[1] if len(r) > 1 else r[0])))
                else:
                    out.append((str(r), str(r)))
            if out:
                return out
        except Exception:      # noqa: BLE001
            pass
    t = (text or "").lower().split()
    return [r for r in _stub_rows(kind) if all(w in r[1].lower() for w in t)][:limit]


_PORT = None
_PORT_CACHE = {}


def _port_module():
    global _PORT
    if _PORT is None:
        try:
            import bo3_asset_port  # noqa: F401  (another agent's tool; never edited here)
            _PORT = bo3_asset_port if hasattr(bo3_asset_port, "port_asset") else False
        except Exception:      # noqa: BLE001
            _PORT = False
    return _PORT or None


def _prop_match(mapkey, bo7map):
    p = os.path.join(PROTO, "data", "prop_match", "%s_on_%s.json" % (mapkey, bo7map))
    try:
        return load_json(p).get("models", {})
    except (OSError, ValueError):
        return {}


def port_asset(bo3_name, mapkey="harvest", bo7map="zm_sat_firefly"):
    """BO3 asset -> {path: substitute|texture|sound|future, bo7_name, score, reason}. tools\\bo3_asset_port.py
    when present; stub = the prop_match result for this map (data\\prop_match\\<map>_on_<bo7map>.json)."""
    key = (bo3_name, mapkey, bo7map)
    if key in _PORT_CACHE:
        return _PORT_CACHE[key]
    res = None
    m = _port_module()
    if m is not None:
        try:
            try:
                r = m.port_asset(bo3_name, map=mapkey)
            except TypeError:
                r = m.port_asset(bo3_name)
            if isinstance(r, dict) and isinstance(r.get("paths"), dict):
                # bo3_asset_port: paths A substitute, B texture, C real model (future), D sound; best = works today
                names = {"A": "substitute", "B": "texture", "C": "future", "D": "sound"}
                best = r.get("best")
                pa = r["paths"].get(best) if best else None
                a = r["paths"].get("A") or {}
                if pa is None:
                    pa = a if a.get("bo7_model") else (r["paths"].get("D") or a or {})
                res = {"path": (names.get(best, best) if best else "none today (%s)" % (pa.get("status") or "?")),
                       "bo7_name": pa.get("bo7_model") or a.get("bo7_model") or "",
                       "score": pa.get("score") or a.get("score") or 0, "reason": pa.get("reason", ""),
                       "from": "bo3_asset_port"}
                if not res["bo7_name"] and not best:
                    res = None      # nothing from the port tool: fall back to the prop_match data below
            elif isinstance(r, dict):
                res = {"path": r.get("path", "?"), "bo7_name": r.get("bo7_name") or "", "score": r.get("score") or 0,
                       "reason": r.get("reason", ""), "from": "bo3_asset_port"}
        except Exception as e:  # noqa: BLE001
            res = {"path": "?", "bo7_name": "", "score": 0, "reason": "bo3_asset_port error: %s" % e,
                   "from": "bo3_asset_port"}
    if res is None:
        pm = _prop_match(mapkey, bo7map).get(bo3_name)
        if pm and pm.get("bo7_model"):
            res = {"path": "substitute", "bo7_name": pm["bo7_model"], "score": round(float(pm.get("score", 0)), 3),
                   "reason": "prop_match look-alike (scale %s)" % pm.get("scale", 1), "from": "stub prop_match"}
        else:
            res = {"path": "future", "bo7_name": "", "score": 0, "reason": "no BO7 stand-in yet (real model = future)",
                   "from": "stub"}
    _PORT_CACHE[key] = res
    return res


def asset_port_source():
    return "tools\\bo3_asset_port.py" if _port_module() is not None else "stub (prop_match data)"


def bo3_assets(proj):
    """every BO3 model in the open map: [{bo3, count, path, bo7_name, score, reason, override}]"""
    cnt = {}
    for p in proj.get("props", []):
        if p.get("bo3_model"):
            cnt[p["bo3_model"]] = cnt.get(p["bo3_model"], 0) + 1
    ov = proj.get("asset_overrides", {})
    out = []
    for name in sorted(cnt):
        own = [p for p in proj["props"] if p.get("bo3_model") == name and p.get("bo7_model")]
        if own:     # imported props carry their own shape + size match (map_import.py)
            r = {"path": "substitute", "bo7_name": own[0]["bo7_model"], "score": own[0].get("match_score", 0),
                 "reason": "shape + size match at import (prop_match scoring), source size %s" % own[0].get("src_size"),
                 "from": "map_import"}
        else:
            r = dict(port_asset(name, proj["map"], proj["bo7map"]))
        r.update({"bo3": name, "count": cnt[name], "override": ov.get(name, "")})
        out.append(r)
    return out


def stand_in(proj, bo3_name):
    ov = proj.get("asset_overrides", {}).get(bo3_name)
    return ov if ov else port_asset(bo3_name, proj["map"], proj["bo7map"]).get("bo7_name", "")


def prop_stand_in(proj, prop):
    """a prop placed in the Map Maker names its BO7 model itself; a BO3 prop uses its BO3 model's stand-in"""
    if prop.get("bo7_model"):
        return prop["bo7_model"]
    return stand_in(proj, prop["bo3_model"]) if prop.get("bo3_model") else ""


# ===================================================================================================== project from a plan
def _export_room(mapkey, room):
    p = os.path.join(geo.EXPORT, geo.MAPS[mapkey][1], "rooms", room, "room.json")
    try:
        return load_json(p)
    except (OSError, ValueError):
        return {}


def new_project(spec=HARVEST):
    """project from the builder's current plan + the BO3 room exports + the probe (anchor = where the host spawns)"""
    plan = load_json(spec["base_plan"])
    mapkey = plan["map"]
    vals = probe_values(spec["bo7map"])
    anc7 = [0.0, 0.0, 0.0]
    if vals.get("nav_origin"):
        anc7 = [float(t) for t in str(vals["nav_origin"]).split()][:3]
    anc_file = os.path.join(PROTO, "data", "geo_port", "harvest_pack_firefly_anchor.json")         if spec.get("builder") == "harvest_pack" else None
    if anc_file and os.path.isfile(anc_file):
        try:
            aj = load_json(anc_file)
            if int(aj.get("yaw", 0)) % 360 == 0 and len(aj.get("anchor_bo7", [])) >= 3:
                anc7 = [float(v) for v in aj["anchor_bo7"][:3]]
        except (OSError, ValueError):
            pass
    budget = {"cap": 820, "base": 503, "visible": 53, "radius": 600, "layers": "play"}
    try:
        bi = load_json(spec["build_info"])["budget"]
        budget.update({"cap": bi["cap"], "base": bi["base_entities"], "visible": bi["visible_entities"],
                       "radius": bi["radius"], "layers": " ".join(bi.get("visible_layers", ["play"]))})
    except (OSError, ValueError, KeyError):
        pass
    proj = {"format": "blackwing_map_maker", "version": 1, "map": mapkey, "title": spec["title"],
            "bo7map": spec["bo7map"], "bo7_title": spec.get("bo7_title", spec["bo7map"]), "builder": spec["builder"],
            "base_plan": spec["base_plan"], "made": now(), "saved": "",
            "anchor_bo3": plan["anchor_bo3"], "anchor_bo7": anc7, "yaw": 0,
            "anchor_note": "BO7 point where the BO3 anchor lands. In game the pack anchors on the host's position once "
                           "alive (= probe spot 1, the spawn); this value only lines up the background.",
            "budget": budget, "rooms": [], "walls": [], "doors": [], "buys": [], "perks": [],
            "zombie_spawns": [], "player_spawns": [], "props": [], "asset_overrides": {}, "log": []}
    seen_door = {}
    seen_pos = set()
    for r in plan["rooms"]:
        proj["rooms"].append({"id": r["room"], "name": r.get("display_name") or r["room"], "zone": r.get("zone", ""),
                              "bounds": r["bounds"]})
        for b in r["boxes"]:
            if not b.get("collision") or b.get("merged_into") or b.get("shared_with"):
                continue
            proj["walls"].append({"id": b["id"], "room": r["room"], "purpose": b["purpose"],
                                  "targetname": b.get("targetname", ""), "center": rd(b["center"]),
                                  "half": rd(b["half"]), "yaw": b.get("yaw", 0.0),
                                  "band": rd(b.get("band") or [b["center"][2] - b["half"][2], b["center"][2] + b["half"][2]]),
                                  "src": "bo3", "kind": b.get("kind", "")})
        for d in r.get("doors", []):
            tg = d.get("target") or d.get("sheet_door_id")
            if not tg or tg in seen_door:
                continue
            (lx, ly, lz), (hx, hy, hz) = d["bbox"]
            seen_door[tg] = True
            proj["doors"].append({"id": tg, "price": int(float(d.get("zombie_cost", 1000))),
                                  "zone_a": d.get("zone_a", ""), "zone_b": d.get("zone_b", ""), "opens": [],
                                  "flag": d.get("script_flag", ""),
                                  "trigger": {"center": rd([(lx + hx) / 2, (ly + hy) / 2, (lz + hz) / 2]),
                                              "half": rd([(hx - lx) / 2, (hy - ly) / 2, (hz - lz) / 2])}})
    zone_room = {}
    for r in proj["rooms"]:
        if r["zone"] and not r["id"].startswith("way_"):
            zone_room.setdefault(r["zone"], r["id"])
    for d in proj["doors"]:
        d["opens"] = [zone_room[z] for z in (d["zone_a"], d["zone_b"]) if z in zone_room]
    n = {"buy": 0, "perk": 0, "zs": 0, "ps": 0, "prop": 0}
    for r in plan["rooms"]:
        rj = _export_room(mapkey, r["room"])
        rid = r["room"]
        for w in rj.get("wall_buys", []):
            n["buy"] += 1
            proj["buys"].append({"id": "buy%d" % n["buy"], "kind": "wall-buy", "what": w.get("zombie_weapon_upgrade", ""),
                                 "price": 0, "pos": rd(w["origin"]), "yaw": _yaw(w.get("angles")), "room": rid})
        for m in rj.get("mystery_box", []):
            if m.get("targetname") != "treasure_chest_use":
                continue
            n["buy"] += 1
            proj["buys"].append({"id": "buy%d" % n["buy"], "kind": "mystery box", "what": "",
                                 "price": int(float(m.get("zombie_cost", 950))), "pos": rd(m["origin"]),
                                 "yaw": _yaw(m.get("angles")), "room": rid})
        for p in rj.get("perk_machines", []):
            n["perk"] += 1
            proj["perks"].append({"id": "perk%d" % n["perk"], "perk": p.get("perk", ""), "name": p.get("name", ""),
                                  "pos": rd(p["origin"]), "yaw": 0, "room": rid})
        for z in r.get("zombie_spawns", []):
            o = z.get("origin")
            if o:
                n["zs"] += 1
                proj["zombie_spawns"].append({"id": "zs%d" % n["zs"], "pos": rd(o), "room": rid,
                                              "kind": z.get("script_noteworthy", "")})
        for s in r.get("player_start_points", []):
            k = tuple(round(v) for v in s["origin"][:2])
            if k in seen_pos:
                continue
            seen_pos.add(k)
            n["ps"] += 1
            proj["player_spawns"].append({"id": "ps%d" % n["ps"], "pos": rd(s["origin"]), "yaw": _yaw(s.get("angles")),
                                          "room": rid})
        for m in rj.get("models", []):
            n["prop"] += 1
            proj["props"].append({"id": "prop%d" % n["prop"], "bo3_model": m["model"], "pos": rd(m["origin"]),
                                  "yaw": float((m.get("angles_pyr") or [0, 0, 0])[1]), "scale": m.get("scale", 1.0),
                                  "room": rid})
    # wall-buy prices from our weapons map (BO3's own price lives in the weapon table)
    try:
        cost = {g["key"]: g.get("wall_cost") for g in load_json(os.path.join(PROTO, "data", "weapons_map.json"))["guns"]}
        for b in proj["buys"]:
            if b["kind"] == "wall-buy" and cost.get(b["what"]):
                b["price"] = int(cost[b["what"]])
    except (OSError, ValueError, KeyError):
        pass
    proj["log"].append("%s made from %s" % (now(), os.path.basename(spec["base_plan"])))
    return proj


def _yaw(angles):
    try:
        return float(str(angles).split()[1])
    except (IndexError, ValueError):
        return 0.0


def save_project(proj, path=None):
    path = path or os.path.join(MAPS_DIR, proj["map"] + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    proj["saved"] = now()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(proj, f, indent=1)
    os.replace(tmp, path)
    return path


def load_project(path):
    proj = load_json(path)
    if proj.get("format") != "blackwing_map_maker":
        raise ValueError("%s is not a Map Maker project" % path)
    return proj


# ===================================================================================================== tiling
_PLAN_CACHE = {}
_TILE_CACHE = {}


def synthetic_plan(proj):
    """an imported map has no BO3 plan: an empty one (rooms only) so every project wall is tiled as 'added'"""
    p = probe_path(proj["bo7map"]) if proj.get("bo7map") else ""
    if os.path.isfile(p):
        cat, name = geo.load_catalog(p, False)
    else:
        cat, name = geo.ASSUMED_CATALOG, "assumed"
    return {"tool": "tools/map_maker_core.py", "version": 1, "map": proj["map"], "source": proj.get("import", {}).get("source", ""),
            "catalog": name, "catalog_entries": cat, "scale_ok": False, "cap": CAP, "anchor_bo3": proj["anchor_bo3"],
            "anchor_source": "map maker import", "bsp_extras": {"bsp": "n/a (imported mesh)"},
            "rooms": [{"room": r["id"], "display_name": r["name"], "zone": r["zone"], "bounds": r["bounds"], "boxes": [],
                       "tiles": [], "doors": [], "door_brushes": [],
                       "player_start_points": [{"origin": s["pos"]} for s in proj["player_spawns"] if s["room"] == r["id"]],
                       "zombie_spawns": [{"origin": s["pos"]} for s in proj["zombie_spawns"] if s["room"] == r["id"]]}
                      for r in proj["rooms"]],
            "total_tiles": 0}


def base_plan(proj):
    p = proj["base_plan"]
    if not p:
        return synthetic_plan(proj)
    st = os.path.getmtime(p)
    c = _PLAN_CACHE.get(p)
    if c and c[0] == st:
        return c[1]
    plan = load_json(p)
    _PLAN_CACHE[p] = (st, plan)
    return plan


def fresh_catalog(proj):
    """the probe catalog, read fresh every time (another agent may push-test new classes). -> (entries, name, note)"""
    p = probe_path(proj["bo7map"])
    if not os.path.isfile(p):
        plan = base_plan(proj)
        return plan["catalog_entries"], plan["catalog"], "no probe json: using the plan's own classes"
    cat, name = geo.load_catalog(p, False)
    have = set(c["key"] for c in base_plan(proj)["catalog_entries"])
    new = sorted(set(c["key"] for c in cat) - have)
    gone = sorted(have - set(c["key"] for c in cat))
    note = ""
    if new or gone:
        note = "probe catalog changed since the base plan was tiled (new %s, gone %s): Re-tile all to use it everywhere" % (
            ",".join(new) or "-", ",".join(gone) or "-")
    return cat, name, note


def configure_tiler(catalog):
    """the same tiler settings run_geo uses for a player-tested catalog (harvest_pack: picket 16)"""
    geo.PICKET = 16.0
    tested = any(c.get("player_tested") for c in catalog)
    geo.YAW_ONLY = tested
    geo.NO_TURN = any(c.get("no_turn") for c in catalog)
    geo.WALL_OVERHANG = (40.0 if geo.NO_TURN else 32.0) if tested else 20.0


def tile_wall(w, catalog, catfull, room_tiles):
    """one project wall -> (plan box record, tiles). Same steps as run_geo: best fit, then neighbours, then forced."""
    zlo, zhi = w["band"]
    c = [w["center"][0], w["center"][1], (zlo + zhi) / 2.0]
    h = [w["half"][0], w["half"][1], max(4.0, (zhi - zlo) / 2.0)]
    purpose = w["purpose"]
    rec = {"id": w["id"], "kind": w.get("kind") or "drawn", "purpose": purpose, "targetname": w.get("targetname", ""),
           "materials": [], "center": rd(w["center"]), "half": rd(w["half"]), "yaw": w.get("yaw", 0.0), "fill": 1.0,
           "slope": 0.0, "collision": True, "band": rd(w["band"]), "map_maker": w.get("src", "edited")}
    flag = ("d:" + w.get("targetname", "")) if purpose == "door" else purpose[0]
    fs, bf = w.get("floor_side"), float(w.get("back_free", 0.0) or 0.0)
    if fs:
        rec["floor_side"], rec["back_free"] = fs, bf
    t = geo.tile_box(c, h, rec["yaw"], purpose, catalog, False, floor_side=fs, back_free=bf)
    tiles = []
    if t is not None:
        chk = geo.check_box(c, h, rec["yaw"], purpose, t["tiles"], catfull, t["relaxed"], floor_side=fs, back_free=bf)
        rec["tiling"] = {"count": t["count"], "cls": t["cls"], "scale": t["scale"],
                         "coverage": round(chk["covered"] / max(1, chk["samples"]), 4), "protrusion": chk["protrusion"],
                         "sticks_out": chk["sticks_out"], "missed": chk["missed"][:8], "over_limit": t["over_limit"],
                         "relaxed": t["relaxed"]}
        tiles = t["tiles"]
    else:
        chk = geo.check_box(c, h, rec["yaw"], purpose, room_tiles, catfull, True) if room_tiles else None
        if chk and chk["covered"] / float(max(1, chk["samples"])) >= 0.95:
            rec["tiling"] = {"count": 0, "cls": "-", "coverage": round(chk["covered"] / float(chk["samples"]), 4),
                             "by_neighbours": True, "protrusion": 0.0, "sticks_out": 0.0, "missed": [], "relaxed": False}
        else:
            ft = geo.tile_box(c, h, rec["yaw"], purpose, catalog, False, 96, "forced")
            own = geo.check_box(c, h, rec["yaw"], purpose, ft["tiles"], catfull, "forced")
            rec["tiling"] = {"count": ft["count"], "cls": ft["cls"], "scale": 1.0,
                             "coverage": round(own["covered"] / float(max(1, own["samples"])), 4),
                             "protrusion": own["sticks_out"], "sticks_out": own["sticks_out"], "missed": own["missed"][:8],
                             "relaxed": "forced", "over_limit": False}
            tiles = ft["tiles"]
    for tt in tiles:
        tt["box"] = w["id"]
        tt["flag"] = flag
    return rec, tiles


# 11-30 ENTITY BUDGET (main pc helper): every tile is one cloned host brush = one map entity, and the host has no wider
# brush class (Ashes: all 4 player-tested classes are ~70 wide on x and cannot turn; Kowakujo: 46-58 x 41-44), so
# tiles cannot be swapped for bigger ones. What CAN go: the import makes one box per run of blocked 32-cells, so a
# straight wall is often 2-4 short boxes in a line, each tiled on its own (a 96 box needs 2 tiles across where the
# 288 line needs 4 for 3 boxes). Imported maps (THIN_WALLS on) merge such neighbours when the merged box needs FEWER
# tiles than its parts; the merged box is the union (never less collision), its extra width across the line <= 8.
# A union may also take in a one-cell (32) step between two pieces of a staircase edge, but only when it does NOT
# narrow any passage: every gap of 48+ to another wall box / door slab stays 48+, no door trigger, pad end, spawn,
# buy or perk spot comes inside it.
IMPORT_MERGE = True
MERGE_ALIGN = 32.0     # the two boxes' faces across the line may differ this much (one import cell)
MERGE_GAP = 16.0       # a gap along the line up to this is closed by the merge (player capsule ~30)
MERGE_PASS = 48.0      # a passage at least this wide between boxes must stay at least this wide
MERGE_SPOT = 24.0      # gameplay spots keep this much room from a merged box
# ONE ROW: an import wall is floor-8 .. floor+256 (264), one unit more than two rows of the tallest Ashes class
# (69x86x197, 69x123x204), so every wall took TWO rows. A wall whose band is 208..272 tall is cut to IMPORT_ROW_TOP
# above its band bottom + 8 (= floor+200 for a normal wall) when that saves tiles: one row of 197 (+6 inset at each
# end) covers it. 200 is far above a BO7 jump + mantle. Only hosts with a class 196+ tall gain (Ashes); on Kowakujo
# (tallest 158) nothing changes. 0 = off.
IMPORT_ROW_TOP = 200.0


def _wall_key(w, cat_name, catfull):
    return (w["id"], tuple(w["center"][:2]), tuple(w["half"][:2]), tuple(w["band"]), w["purpose"],
            w.get("targetname", ""), w.get("yaw", 0.0), cat_name, tuple(sorted(catfull)), geo.THIN_WALLS,
            tuple(w.get("floor_side") or ()), w.get("back_free", 0.0))


_COUNT_CACHE = {}


def _fit_count(w, catalog):
    """tiles the best (strict or relaxed) fit of a wall needs; None = no fit (forced / neighbour path: never merged)"""
    zlo, zhi = w["band"]
    key = (tuple(round(v, 2) for v in w["center"][:2]), tuple(round(v, 2) for v in w["half"][:2]),
           round(zlo, 2), round(zhi, 2), w["purpose"], tuple(w.get("floor_side") or ()),
           round(float(w.get("back_free", 0.0) or 0.0), 2), tuple(c["key"] for c in catalog), geo.THIN_WALLS)
    if key in _COUNT_CACHE:
        return _COUNT_CACHE[key]
    c = [w["center"][0], w["center"][1], (zlo + zhi) / 2.0]
    h = [w["half"][0], w["half"][1], max(4.0, (zhi - zlo) / 2.0)]
    t = geo.tile_box(c, h, w.get("yaw", 0.0), w["purpose"], catalog, False, floor_side=w.get("floor_side"),
                     back_free=float(w.get("back_free", 0.0) or 0.0))
    n = None if t is None else t["count"]
    if len(_COUNT_CACHE) > 200000:
        _COUNT_CACHE.clear()
    _COUNT_CACHE[key] = n
    return n


def _merge_pair(a, b):
    """two import boxes in one line (same purpose / floor side, faces across the line within MERGE_ALIGN, gap along
    it <= MERGE_GAP) -> their union as a wall dict (id of a), else None"""
    if a["purpose"] != b["purpose"] or tuple(a.get("floor_side") or ()) != tuple(b.get("floor_side") or ()):
        return None
    la = [a["center"][i] - a["half"][i] for i in (0, 1)]
    ha = [a["center"][i] + a["half"][i] for i in (0, 1)]
    lb = [b["center"][i] - b["half"][i] for i in (0, 1)]
    hb = [b["center"][i] + b["half"][i] for i in (0, 1)]
    for k in (0, 1):
        o = 1 - k
        if abs(la[o] - lb[o]) > MERGE_ALIGN or abs(ha[o] - hb[o]) > MERGE_ALIGN:
            continue
        if max(lb[k] - ha[k], la[k] - hb[k]) > MERGE_GAP:
            continue
        lo = [min(la[i], lb[i]) for i in (0, 1)]
        hi = [max(ha[i], hb[i]) for i in (0, 1)]
        z0, z1 = min(a["band"][0], b["band"][0]), max(a["band"][1], b["band"][1])
        m = copy.deepcopy(a)
        m["center"] = [(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, (z0 + z1) / 2.0]
        m["half"] = [(hi[0] - lo[0]) / 2.0, (hi[1] - lo[1]) / 2.0, (z1 - z0) / 2.0]
        m["band"] = [z0, z1]
        if m.get("floor_side"):
            m["back_free"] = min(float(a.get("back_free", 0.0) or 0.0), float(b.get("back_free", 0.0) or 0.0))
        return m
    return None


def _box_gap(a, b):
    """2D distance between two wall boxes (0 when they touch / overlap); None when their height bands do not overlap"""
    if a["band"][1] <= b["band"][0] or b["band"][1] <= a["band"][0]:
        return None
    d = [max(0.0, abs(a["center"][i] - b["center"][i]) - a["half"][i] - b["half"][i]) for i in (0, 1)]
    return (d[0] ** 2 + d[1] ** 2) ** 0.5


def _in_box(p, w, pad):
    return (abs(p[0] - w["center"][0]) <= w["half"][0] + pad and abs(p[1] - w["center"][1]) <= w["half"][1] + pad
            and w["band"][0] - 64 <= p[2] <= w["band"][1] + 16)


def _merge_safe(m, pa, pb, others, spots, triggers):
    """the union m of boxes pa + pb takes no passage, spot or door trigger away (see MERGE_PASS / MERGE_SPOT)"""
    for o in others:
        g = _box_gap(m, o)
        if g is None or g >= MERGE_PASS:
            continue
        ga, gb = _box_gap(pa, o), _box_gap(pb, o)
        if min(x for x in (ga, gb, 1e9) if x is not None) >= MERGE_PASS:
            return False                       # a passage of 48+ next to the parts would get narrower than 48
    for p in spots:
        if _in_box(p, m, MERGE_SPOT) and not (_in_box(p, pa, MERGE_SPOT) or _in_box(p, pb, MERGE_SPOT)):
            return False
    for t in triggers:
        if _box_gap(m, t) == 0.0 and _box_gap(pa, t) != 0.0 and _box_gap(pb, t) != 0.0:
            return False
    return True


def merge_import_walls(walls, catalog, catfull, rooms_by, proj):
    """imported maps: merge wall / block boxes of one room that lie in a line when the union needs fewer tiles than the
    parts and narrows nothing (best gain first, repeated). -> (new wall list, {merged id: [part walls]})"""
    spots = [list(o["pos"]) for lay in ("player_spawns", "zombie_spawns", "buys", "perks") for o in proj.get(lay, [])
             if o.get("pos")]
    for pd in proj.get("pads", []):
        for e in ("a", "b"):
            if pd.get(e):
                spots.append(list(pd[e]))
    triggers = []
    for d in proj.get("doors", []):
        tr = d.get("trigger") or {}
        if tr.get("center") and tr.get("half"):
            c, h = tr["center"], tr["half"]
            triggers.append({"center": c, "half": h, "band": [c[2] - h[2] - 64, c[2] + h[2] + 64]})
    out, by_room = [], {}
    for w in walls:
        if (w["purpose"] in ("wall", "block") and not w.get("targetname") and abs(float(w.get("yaw", 0.0) or 0.0)) < 0.01
                and w.get("room") in rooms_by):
            by_room.setdefault(w["room"], []).append(w)
        else:
            out.append(w)
    if IMPORT_ROW_TOP > 0:
        for rid, ws in by_room.items():
            for n, w in enumerate(ws):
                z0, z1 = w["band"]
                if IMPORT_ROW_TOP + 8.0 < z1 - z0 <= 272.0:
                    t = copy.deepcopy(w)
                    t["band"] = [z0, z0 + IMPORT_ROW_TOP + 8.0]
                    t["center"] = [w["center"][0], w["center"][1], z0 + (IMPORT_ROW_TOP + 8.0) / 2.0]
                    t["half"] = [w["half"][0], w["half"][1], (IMPORT_ROW_TOP + 8.0) / 2.0]
                    ct, cw = _fit_count(t, catalog), _fit_count(w, catalog)
                    if ct is not None and cw is not None and ct < cw:
                        t["row_cut"] = [z0, z1]
                        ws[n] = t
    parts = {}
    for rid in sorted(by_room):
        items = [[w, [w], _fit_count(w, catalog)] for w in by_room[rid]]
        ids = set(w["id"] for w in by_room[rid])
        rb = rooms_by[rid]["bounds"]
        fixed = [w for w in walls if w["id"] not in ids
                 and rb["x0"] - 400 <= w["center"][0] <= rb["x1"] + 400 and rb["y0"] - 400 <= w["center"][1] <= rb["y1"] + 400]
        while True:
            best = None
            for i in range(len(items)):
                ca = items[i][2]
                if ca is None:
                    continue
                for j in range(i + 1, len(items)):
                    cb = items[j][2]
                    if cb is None:
                        continue
                    m = _merge_pair(items[i][0], items[j][0])
                    if m is None:
                        continue
                    cm = _fit_count(m, catalog)
                    if cm is None or cm >= ca + cb:
                        continue
                    if best is not None and ca + cb - cm <= best[0]:
                        continue
                    others = [x[0] for k, x in enumerate(items) if k != i and k != j] + fixed
                    if not _merge_safe(m, items[i][0], items[j][0], others, spots, triggers):
                        continue
                    if best is None or ca + cb - cm > best[0]:
                        best = (ca + cb - cm, i, j, m, cm)
            if best is None:
                break
            _g, i, j, m, cm = best
            items[i] = [m, items[i][1] + items[j][1], cm]
            del items[j]
        for w, ps, _c in items:
            if len(ps) > 1:
                w = dict(w, id=ps[0]["id"])
                parts[w["id"]] = ps
            out.append(w)
    return out, parts


def _same(a, b, tol=0.05):
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


def derive_plan(proj):
    """base plan + project edits -> a full plan dict harvest_pack.run_build accepts. Unchanged boxes keep their tiles;
    moved / resized / new boxes are re-tiled with the fresh probe catalog; deleted ones lose theirs."""
    base = base_plan(proj)
    catalog, cat_name, note = fresh_catalog(proj)
    configure_tiler(catalog)
    # 11-30 thin-walls fixes (flush walls, tall tiles, thinnest fit first): imports only; the Harvest pack keeps the
    # tiling it was tested with
    geo.THIN_WALLS = proj.get("builder") != "harvest_pack"
    catfull = {c["key"]: c["full"] for c in base["catalog_entries"]}
    catfull.update({c["key"]: c["full"] for c in catalog})
    entries = {c["key"]: c for c in base["catalog_entries"]}
    for c in catalog:
        entries.setdefault(c["key"], c)
    walls = {w["id"]: w for w in proj["walls"]}
    base_box = {}
    for r in base["rooms"]:
        for b in r["boxes"]:
            if b.get("collision") and not b.get("merged_into") and not b.get("shared_with"):
                base_box[b["id"]] = (r["room"], b)
    doors = {d["id"]: d for d in proj["doors"]}
    plan = {k: v for k, v in base.items() if k != "rooms"}
    plan["rooms"] = []
    plan["catalog_entries"] = list(entries.values())
    plan["map_maker"] = {"project": proj["map"], "derived": now(), "catalog_now": cat_name, "note": note,
                         "changed": [], "deleted": [], "added": []}
    proj_rooms = {r["id"] for r in proj["rooms"]}
    retile = []
    for r in base["rooms"]:
        nr = {k: v for k, v in r.items() if k not in ("boxes", "tiles", "doors", "stats")}
        nr["boxes"], nr["tiles"] = [], []
        keep_ids = set()
        for b in r["boxes"]:
            bid = b["id"]
            if bid in base_box and base_box[bid][0] == r["room"]:
                w = walls.get(bid)
                if w is None:
                    plan["map_maker"]["deleted"].append(bid)
                    continue
                if (w["room"] == r["room"] and _same(w["center"][:2], b["center"][:2]) and _same(w["half"], b["half"])
                        and _same(w["band"], b.get("band", w["band"])) and abs(w.get("yaw", 0) - b.get("yaw", 0)) < 0.01
                        and w["purpose"] == b["purpose"] and w.get("targetname", "") == b.get("targetname", "")):
                    keep_ids.add(bid)
                    nr["boxes"].append(b)
                else:
                    retile.append(w)
                    plan["map_maker"]["changed"].append(bid)
                continue
            if b.get("merged_into") and b["merged_into"] not in walls:
                continue
            nr["boxes"].append(b)
        nr["tiles"] = [t for t in r["tiles"] if t["box"] in keep_ids]
        # door triggers: from the project (price, zones, position); a door the project dropped is gone
        nd = []
        for d in r.get("doors", []):
            tg = d.get("target") or d.get("sheet_door_id")
            pd = doors.get(tg)
            if pd is None:
                continue
            nd.append(_door_rec(pd, d))
        nr["doors"] = nd
        plan["rooms"].append(nr)
    known_door_rooms = {}
    for nr in plan["rooms"]:
        for d in nr["doors"]:
            known_door_rooms.setdefault(d["target"], []).append(nr["room"])
    rooms_by = {nr["room"]: nr for nr in plan["rooms"]}
    for pd in proj["doors"]:
        if pd["id"] not in known_door_rooms:
            c = pd["trigger"]["center"]
            rid = nearest_room(proj["rooms"], c[0], c[1])
            if rid in rooms_by:
                rooms_by[rid]["doors"].append(_door_rec(pd, None))
    for w in proj["walls"]:
        if w["id"] not in base_box:
            retile.append(w)
            plan["map_maker"]["added"].append(w["id"])
    # 11-30 entity budget: imported maps merge neighbouring wall boxes in a line (fewer, longer boxes -> fewer tiles)
    merged_parts = {}
    if geo.THIN_WALLS and IMPORT_MERGE:
        retile, merged_parts = merge_import_walls(retile, catalog, catfull, rooms_by, proj)
    for w in retile:
        rid = w["room"] if w["room"] in rooms_by else nearest_room(proj["rooms"], w["center"][0], w["center"][1])
        if rid not in rooms_by or rid not in proj_rooms:
            continue
        nr = rooms_by[rid]
        if w["id"] in merged_parts:
            # a merged box: one plan record (tiled) + one record per part it replaced (count 0, merged_into)
            hit = _TILE_CACHE.get(("merged",) + _wall_key(w, cat_name, catfull))
            if hit is None:
                hit = tile_wall(w, catalog, catfull, nr["tiles"])
                _TILE_CACHE[("merged",) + _wall_key(w, cat_name, catfull)] = hit
            rec, tiles = hit
            rec = copy.deepcopy(rec)
            rec["merged"] = [p["id"] for p in merged_parts[w["id"]]]
            nr["boxes"].append(rec)
            nr["tiles"].extend(dict(t) for t in tiles)
            for p in merged_parts[w["id"]]:
                if p["id"] == w["id"]:
                    continue
                nr["boxes"].append({"id": p["id"], "kind": p.get("kind") or "drawn", "purpose": p["purpose"],
                                    "targetname": p.get("targetname", ""), "materials": [], "center": rd(p["center"]),
                                    "half": rd(p["half"]), "yaw": p.get("yaw", 0.0), "fill": 1.0, "slope": 0.0,
                                    "collision": True, "band": rd(p["band"]), "map_maker": p.get("src", "edited"),
                                    "merged_into": w["id"],
                                    "tiling": {"count": 0, "cls": "-", "coverage": 1.0, "merged_into": w["id"]}})
            continue
        # imported maps re-tile every wall on every live check: cache by the wall's shape + the catalog in use
        ck = (w["id"], tuple(w["center"][:2]), tuple(w["half"][:2]), tuple(w["band"]), w["purpose"],
              w.get("targetname", ""), w.get("yaw", 0.0), cat_name, tuple(sorted(catfull)), geo.THIN_WALLS,
              tuple(w.get("floor_side") or ()), w.get("back_free", 0.0))
        hit = _TILE_CACHE.get(ck)
        if hit is None:
            hit = tile_wall(w, catalog, catfull, nr["tiles"])
            if len(_TILE_CACHE) > 200000:
                _TILE_CACHE.clear()
            _TILE_CACHE[ck] = hit
        rec, tiles = hit
        nr["boxes"].append(copy.deepcopy(rec))
        nr["tiles"].extend(dict(t) for t in tiles)
    for nr in plan["rooms"]:
        old = next((r for r in base["rooms"] if r["room"] == nr["room"]), {})
        st = dict(old.get("stats", {}))
        st["tiles"] = len(nr["tiles"])
        st["doorways_blocked"] = doorway_blocked_room(nr, catfull)
        nr["stats"] = st
    plan["total_tiles"] = sum(len(r["tiles"]) for r in plan["rooms"])
    return plan, catfull


def _door_rec(pd, old):
    c, h = pd["trigger"]["center"], pd["trigger"]["half"]
    rec = dict(old or {"classname": "trigger_use", "targetname": "zombie_door"})
    rec.update({"origin": [c[0], c[1], c[2]], "bbox": [[c[0] - h[0], c[1] - h[1], c[2] - h[2]],
                                                       [c[0] + h[0], c[1] + h[1], c[2] + h[2]]],
                "target": pd["id"], "sheet_door_id": pd["id"], "zombie_cost": str(int(pd["price"])),
                "zone_a": pd.get("zone_a", ""), "zone_b": pd.get("zone_b", ""),
                "script_flag": pd.get("flag") or ("enter_" + pd["id"].replace("door_", ""))})
    return rec


def doorway_blocked_room(nr, catfull):
    out = []
    boxes = {b["id"]: b for b in nr["boxes"]}
    for d in nr["doors"]:
        (lx, ly, lz), (hx, hy, _hz) = d["bbox"]
        core = ((lx + hx) / 2.0, (ly + hy) / 2.0, lz + 40.0)
        for t in nr["tiles"]:
            if t["flag"].startswith("d:"):
                continue
            bx = boxes.get(t["box"])
            if bx and bx["center"][2] + bx["half"][2] <= lz + 72.0:
                continue
            if geo.inside_obb(core, geo.tile_obb(t, catfull[t["cls"]])):
                out.append({"door": d.get("target", ""), "tile_box": t["box"]})
    return out


# ===================================================================================================== background (BO7 host)
def to_bo7(proj, x, y, z=0.0):
    a3, a7 = proj["anchor_bo3"], proj["anchor_bo7"]
    r = geo.rot_z((x - a3[0], y - a3[1], z - a3[2]), proj.get("yaw", 0))
    return (a7[0] + r[0], a7[1] + r[1], a7[2] + r[2])


def from_bo7(proj, x, y, z=0.0):
    a3, a7 = proj["anchor_bo3"], proj["anchor_bo7"]
    r = geo.rot_z((x - a7[0], y - a7[1], z - a7[2]), -proj.get("yaw", 0))
    return (a3[0] + r[0], a3[1] + r[1], a3[2] + r[2])


_BG = {}


def host_background(bo7map):
    """the probe's navmesh grid (all spots merged) + census brushes, in BO7 world units. None without a probe."""
    p = probe_path(bo7map)
    if not os.path.isfile(p):
        return None
    st = os.path.getmtime(p)
    if bo7map in _BG and _BG[bo7map][0] == st:
        return _BG[bo7map][1]
    vals = probe_values(bo7map)
    out = {"cells": [], "step": 128.0, "windows": [], "brushes": [], "entities": vals.get("entities"),
           "result": vals.get("result", "")}
    try:
        sg = geo.survey_grid(vals)
        out["step"] = sg["step"]
        cx0, cy0 = sg["corner"]
        for j, row in enumerate(sg["grid"]):
            for i, v in enumerate(row):
                if v is not None:
                    out["cells"].append((cx0 + i * sg["step"], cy0 + j * sg["step"], sg["zref"] + v))
        for s in geo.survey_spots(vals):
            o, half = s["origin"], s["n"] * s["step"]
            out["windows"].append((o[0] - half, o[1] - half, o[0] + half, o[1] + half))
    except SystemExit:
        pass
    for k, v in vals.items():
        if k[:1] == "b" and k[1:].isdigit() and isinstance(v, str):
            parts = v.split("|")
            try:
                o = [float(t) for t in parts[1].split()]
                full = [float(t) for t in parts[3].split()]
                ang = [float(t) for t in parts[2].split()]
            except (IndexError, ValueError):
                continue
            out["brushes"].append({"name": parts[0], "origin": o, "full": full, "yaw": ang[1] if len(ang) > 1 else 0.0})
    out.setdefault("corner", (0.0, 0.0))
    try:
        out["corner"] = tuple(geo.survey_grid(vals)["corner"])
    except SystemExit:
        pass
    out["zmap"] = {}
    for x, y, z in out["cells"]:
        out["zmap"][nav_cell(out, x, y)] = z
    _BG[bo7map] = (st, out)
    return out


def nav_cell(bg, x7, y7):
    """grid index of the probe navmesh cell holding a BO7 point (cells are centred on corner + i * step)"""
    cx0, cy0 = bg["corner"]
    return (int(round((x7 - cx0) / bg["step"])), int(round((y7 - cy0) / bg["step"])))


def nav_state(bg, x7, y7):
    """'nav' on host navmesh, 'none' surveyed but no navmesh, 'unknown' outside every probe window"""
    if bg is None:
        return "unknown"
    if nav_cell(bg, x7, y7) in bg["zmap"]:
        return "nav"
    for x0, y0, x1, y1 in bg["windows"]:
        if x0 <= x7 <= x1 and y0 <= y7 <= y1:
            return "none"
    return "unknown"


# ===================================================================================================== host dead zones
# 11-30: on Paradox Junction imported wall tiles fail to block the player in ONE host area (the Cul-de-sac start area)
# and nowhere else, whatever the source brush, spawn order or tile height. The cause is on the host side, so those
# areas are kept free of imported rooms: data\maps\host_deadzones.json lists, per host map, hand-set boxes plus boxes
# clustered from every pack's self-test bad spots (shared store geo_imp_cfg <key>_badspots). The auto anchor (host
# search) and the level fit keep every level, the start level too, out of them.
DEADZONE_FILE = os.path.join(MAPS_DIR, "host_deadzones.json")
DEADZONE_PAD = 300.0        # padding round every box (BO7 units)
DEADZONE_CLUSTER = 2000.0   # bad spots closer than this join one auto box


def _dz_default():
    return {"version": 1, "pad": DEADZONE_PAD, "cluster": DEADZONE_CLUSTER,
            "note": "Host areas where imported wall tiles do not block the player. boxes = set by hand, auto = "
                    "clustered from the self-test bad spots (points). Every box gets pad on each side. Written by "
                    "map_maker_core.seed_deadzones (also run by the host search and --level-fit).",
            "hosts": {}}


def load_deadzones():
    d = load_json(DEADZONE_FILE) if os.path.isfile(DEADZONE_FILE) else None
    if not isinstance(d, dict):
        d = _dz_default()
    d.setdefault("hosts", {})
    return d


def _cluster(points, dist):
    """single-link clusters of (x, y) points -> list of point lists"""
    left = list(points)
    out = []
    while left:
        grp = [left.pop()]
        i = 0
        while i < len(grp):
            gx, gy = grp[i]
            keep = []
            for p in left:
                if math.hypot(p[0] - gx, p[1] - gy) <= dist:
                    grp.append(p)
                else:
                    keep.append(p)
            left = keep
            i += 1
        out.append(grp)
    return out


def seed_deadzones(save=True, log=None):
    """add every pack's saved self-test bad spots (shared store <key>_badspots) to the dead zone file as points of
    the pack's host map, then re-cluster each host's points into its auto boxes. -> the file dict"""
    d = load_deadzones()
    pad = float(d.get("pad", DEADZONE_PAD))
    dist = float(d.get("cluster", DEADZONE_CLUSTER))
    try:
        sv = load_json(os.path.join(KRONOS, "geo_imp_cfg", "settings.json")).get("values", {})
    except Exception:
        sv = {}
    added = 0
    for k, v in sorted(sv.items()):
        if not k.endswith("_badspots"):
            continue
        key = k[:-len("_badspots")]
        try:
            host = load_json(os.path.join(MAPS_DIR, key + ".json")).get("bo7map")
        except Exception:
            host = None
        if not host:
            continue
        h = d["hosts"].setdefault(host, {"boxes": [], "points": [], "auto": []})
        h.setdefault("points", [])
        for part in str(v).split(";"):
            xy = part.split()
            if len(xy) != 2:
                continue
            try:
                p = [round(float(xy[0])), round(float(xy[1]))]
            except ValueError:
                continue
            if any(abs(q["xy"][0] - p[0]) <= 32 and abs(q["xy"][1] - p[1]) <= 32 for q in h["points"]):
                continue
            h["points"].append({"xy": p, "from": key, "seen": now()})
            added += 1
    changed = added > 0
    for host, h in d["hosts"].items():
        auto = []
        for grp in _cluster([tuple(q["xy"]) for q in h.get("points", [])], dist):
            xs = [p[0] for p in grp]
            ys = [p[1] for p in grp]
            auto.append({"box": [min(xs), min(ys), max(xs), max(ys)], "pad": pad, "points": len(grp)})
        auto.sort(key=lambda b: b["box"])
        if auto != h.get("auto"):
            h["auto"] = auto
            changed = True
    if changed and save:
        os.makedirs(os.path.dirname(DEADZONE_FILE), exist_ok=True)
        with open(DEADZONE_FILE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, indent=1)
    if log and added:
        log("dead zones: %d new self-test bad spots added to %s" % (added, DEADZONE_FILE))
    return d


def host_deadzones(bo7map, d=None):
    """padded boxes (x0, y0, x1, y1) in BO7 world units where imported levels must not go, for one host map"""
    if d is None:
        d = load_deadzones()
    h = d.get("hosts", {}).get(bo7map) or {}
    out = []
    for b in list(h.get("boxes", [])) + list(h.get("auto", [])):
        try:
            x0, y0, x1, y1 = [float(v) for v in b["box"]]
        except (KeyError, TypeError, ValueError):
            continue
        p = float(b.get("pad", d.get("pad", DEADZONE_PAD)))
        out.append((min(x0, x1) - p, min(y0, y1) - p, max(x0, x1) + p, max(y0, y1) + p))
    return out


def dead_cells(bg, bo7map, boxes=None):
    """every host grid cell (navmesh or not) that a point inside a dead zone maps to (nav_cell)"""
    if boxes is None:
        boxes = host_deadzones(bo7map)
    out = set()
    if bg is None:
        return out
    for x0, y0, x1, y1 in boxes:
        i0, j0 = nav_cell(bg, x0, y0)
        i1, j1 = nav_cell(bg, x1, y1)
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                out.add((i, j))
    return out

# ===================================================================================================== survival arenas
# 11-30: BO7 Survival plays in one arena (zone) of a map. data\maps\host_arenas.json lists them per host with a centre
# + radius; the centre comes from the file, else from a v1.1 probe run IN that Survival match (spawn_<gametype>) or
# its zone rows (z<N> whose targetname / script_noteworthy is the zone). An import can put its start level there.
ARENA_FILE = os.path.join(MAPS_DIR, "host_arenas.json")


def load_arenas():
    try:
        return load_json(ARENA_FILE)
    except Exception:  # noqa: BLE001
        return {"hosts": {}}


def arena_info(name, bo7map=None):
    """-> (host, arena dict with "center" [x, y, z] or None, "radius") for an arena name ("farm", "castle", ...)"""
    d = load_arenas()
    for host, arenas in d.get("hosts", {}).items():
        if bo7map and host != bo7map:
            continue
        a = arenas.get(name)
        if a is None:
            continue
        a = dict(a)
        if not a.get("center"):
            vals = probe_values(host) if os.path.isfile(probe_path(host)) else {}
            sp = vals.get("spawn_" + a.get("mode", "zm_rb_survival"))
            if sp and a.get("single_arena", False):
                a["center"] = [float(t) for t in str(sp).split()][:3]
                a["center_from"] = "probe spawn_" + a.get("mode", "zm_rb_survival")
            else:
                pts = []
                for k, v in vals.items():
                    if k[:1] == "z" and k[1:].isdigit() and isinstance(v, str):
                        parts = v.split("|")
                        if len(parts) >= 4 and a.get("zone") and a["zone"].lower() in (parts[1].lower(), parts[2].lower()):
                            try:
                                pts.append([float(t) for t in parts[3].split()][:3])
                            except ValueError:
                                pass
                if pts:
                    a["center"] = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
                    a["center_from"] = "probe zone rows (%d)" % len(pts)
        return host, a
    return None, None


# ===================================================================================================== auto anchor
def _room_samples(proj, sample=64.0):
    """(dx, dy from the BO3 anchor, room index) over every room floor; start room = the one holding the anchor"""
    a = proj["anchor_bo3"]
    pts = []
    for ri, r in enumerate(proj["rooms"]):
        b = r["bounds"]
        x = b["x0"] + sample / 2
        while x < b["x1"]:
            y = b["y0"] + sample / 2
            while y < b["y1"]:
                pts.append((x - a[0], y - a[1], ri))
                y += sample
            x += sample
    start = room_at(proj["rooms"], a[0], a[1])
    si = next((i for i, r in enumerate(proj["rooms"]) if r["id"] == start), -1)
    return pts, si


IMPORT_FIT_TOL = 300.0   # imported maps: tiles follow the host ground (loader ground snap), so a room only needs host
                         # navmesh under it within this height of the anchor (= map_import.IMPORT_FLAT_TOL)


def fit_tol(proj):
    """height tolerance of the navmesh fit: 40 for the Harvest pack (no ground snap), 300 for imports"""
    return 40.0 if proj.get("builder") == "harvest_pack" else IMPORT_FIT_TOL


def fit_score(proj, anchor7, yaw, flat_tol=None, pts=None):
    """share of room floor on host navmesh at about the anchor's height: {total, start, rooms_on, per_room}"""
    bg = host_background(proj["bo7map"])
    if bg is None:
        return None
    if flat_tol is None:
        flat_tol = fit_tol(proj)
    if pts is None:
        pts, si = _room_samples(proj)
    else:
        pts, si = pts
    hit, n = {}, {}
    dcells = dead_cells(bg, proj["bo7map"])
    ndead = 0
    a3z = proj["anchor_bo3"][2]
    for dx, dy, ri in pts:
        r = geo.rot_z((dx, dy, 0.0), yaw)
        c = nav_cell(bg, anchor7[0] + r[0], anchor7[1] + r[1])
        z = bg["zmap"].get(c)
        n[ri] = n.get(ri, 0) + 1
        if c in dcells:
            ndead += 1
        # each room against ITS OWN floor height in BO7 (levels moved by the level fit sit at other heights)
        if z is not None and abs(z - (anchor7[2] + proj["rooms"][ri]["bounds"]["floor_z"] - a3z)) <= flat_tol:
            hit[ri] = hit.get(ri, 0) + 1
    tot = sum(n.values())
    per = {proj["rooms"][ri]["id"]: round(hit.get(ri, 0) / float(n[ri]), 3) for ri in n}
    return {"total": round(sum(hit.values()) / float(max(1, tot)), 4),
            "start": round(hit.get(si, 0) / float(max(1, n.get(si, 1))), 4),
            "rooms_on": sum(1 for v in per.values() if v >= 0.5), "rooms": len(per), "per_room": per,
            "dead": round(ndead / float(max(1, tot)), 4)}


def auto_anchor(proj, flat_tol=None, region=None):
    """try every probe navmesh cell as the landing spot of the BO3 anchor, at yaw 0 / 90 / 180 / 270 (whole layout
    turned; walls stay axis-aligned). Best = start room on navmesh first (5% buckets), then the most room floor.
    Pure Python (no numpy in the tools venv / exes): start room scored for every cell, the full map only for the
    cells in the top start-room bucket (at most 400 per yaw).
    Host dead zones (host_deadzones.json): a spot that puts any room floor (any level) in one is skipped; only when
    every spot does is the old best taken (result "dead_zone": "unavoidable").
    -> {"best", "best_yaw0", "per_yaw": {yaw: best of that yaw}, "current": score now, ...}"""
    bg = host_background(proj["bo7map"])
    if bg is None or not bg["zmap"]:
        return None
    if flat_tol is None:
        flat_tol = fit_tol(proj)
    seed_deadzones()
    dcells = dead_cells(bg, proj["bo7map"])
    pts, si = _room_samples(proj)
    step = bg["step"]
    zmap = bg["zmap"]
    cands = list(zmap.items())
    if region:      # survival arena: the anchor (the start) must land within region = (x, y, radius)
        rx, ry, rr = region
        cands = [((i, j), z) for (i, j), z in cands
                 if math.hypot(bg["corner"][0] + i * step - rx, bg["corner"][1] + j * step - ry) <= rr]
        if not cands:
            return None
    per_yaw = {}
    for yaw in (0, 90, 180, 270):
        offs_all, offs_start = {}, {}
        for dx, dy, ri in pts:
            r = geo.rot_z((dx, dy, 0.0), yaw)
            k = (int(round(r[0] / step)), int(round(r[1] / step)))
            offs_all[k] = offs_all.get(k, 0) + 1
            if ri == si:
                offs_start[k] = offs_start.get(k, 0) + 1
        n_all = float(len(pts))
        n_start = float(max(1, sum(offs_start.values())))

        def frac(offs, n, ci, cj, cz):
            hit = 0
            for (dx, dy), w in offs.items():
                z = zmap.get((ci + dx, cj + dy))
                if z is not None and abs(z - cz) <= flat_tol:
                    hit += w
            return hit / n
        ss = [(frac(offs_start, n_start, i, j, z) if offs_start else 0.0, (i, j), z) for (i, j), z in cands]
        dead_note = ""
        if dcells:
            # skip spots that put any room floor in a dead zone (bounding box first, then cell by cell)
            oi = [k[0] for k in offs_all]
            oj = [k[1] for k in offs_all]
            ob = (min(oi), min(oj), max(oi), max(oj))
            di = [c[0] for c in dcells]
            dj = [c[1] for c in dcells]
            db = (min(di), min(dj), max(di), max(dj))

            def clear(i, j):
                if i + ob[2] < db[0] or i + ob[0] > db[2] or j + ob[3] < db[1] or j + ob[1] > db[3]:
                    return True
                return not any((i + dx, j + dy) in dcells for dx, dy in offs_all)
            ok = [c for c in ss if clear(c[1][0], c[1][1])]
            if ok:
                ss = ok
            else:
                dead_note = "unavoidable"
        top = max(int(s * 20) for s, _k, _z in ss)
        short = sorted([c for c in ss if int(c[0] * 20) == top], key=lambda c: -c[0])[:400]
        best = None
        for s, (i, j), z in short:
            t = frac(offs_all, n_all, i, j, z)
            if best is None or t > best[0]:
                best = (t, i, j, z)
        _t, i, j, z = best
        a7 = [bg["corner"][0] + i * step, bg["corner"][1] + j * step, z]
        per_yaw[yaw] = {"yaw": yaw, "anchor_bo7": [round(v, 1) for v in a7],
                        "score": fit_score(proj, a7, yaw, flat_tol, (pts, si)),
                        "dead_zone": dead_note or ("avoided" if dcells else "none")}
    best = max(per_yaw.values(), key=lambda r: (math.floor(r["score"]["start"] * 20), r["score"]["total"]))
    return {"best": best, "best_yaw0": per_yaw[0], "per_yaw": per_yaw,
            "current": fit_score(proj, proj["anchor_bo7"], proj.get("yaw", 0), flat_tol, (pts, si)),
            "current_anchor": list(proj["anchor_bo7"]),
            "probe": probe_path(proj["bo7map"]), "probe_cells": len(zmap), "flat_tol": flat_tol}


ANCHOR_FILES = {"harvest_pack": os.path.join(PROTO, "data", "geo_port", "harvest_pack_firefly_anchor.json")}


def apply_auto_anchor(proj, res):
    """use the best YAW 0 result (the loader turns tiles with its yaw dvar, and turned clones lose their player
    collision; the visible layer has no yaw), store it in the project and where harvest_pack build reads it"""
    pick = res["best_yaw0"]
    proj["anchor_bo7"], proj["yaw"] = pick["anchor_bo7"], 0
    proj["anchor_note"] = ("auto anchor %s: %.0f%% of room floor on host navmesh (start room %.0f%%); "
                           "harvest_pack bakes it in as the visible layer's default anchor" % (
                               now(), 100 * pick["score"]["total"], 100 * pick["score"]["start"]))
    out = {"anchor_bo7": pick["anchor_bo7"], "yaw": 0, "score": pick["score"]["total"],
           "start_room_score": pick["score"]["start"], "made": now(), "by": "tools\\map_maker_core.py auto-anchor",
           "per_room": pick["score"]["per_room"],
           "other_yaws": {str(y): {"anchor_bo7": r["anchor_bo7"], "score": r["score"]["total"],
                                   "start": r["score"]["start"]} for y, r in res["per_yaw"].items()},
           "before": {"anchor_bo7": res.get("current_anchor"), "score": res["current"]["total"] if res["current"] else None},
           "probe": res["probe"], "probe_cells": res["probe_cells"],
           "note": "Only yaw 0 is used: other yaws would turn every tile (no player collision) and the visible layer "
                   "has no yaw option. The probe surveyed only its 5 spots, so cells outside them count as off."}
    p = ANCHOR_FILES.get(proj.get("builder"))
    if p:
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, indent=1)
    return p, out


# ===================================================================================================== live checks
def _tile_rects(plan, catfull, include_doors=True):
    """tile footprints at player height as 2D OBBs: (cx, cy, axis0, axis1, h0, h1, zlo, zhi, is_door)"""
    out = []
    for r in plan["rooms"]:
        for t in r["tiles"]:
            if t["cls"] not in catfull:
                continue
            c, axes, hs = geo.tile_obb(t, catfull[t["cls"]])
            # horizontal extent
            ex = sum(abs(axes[j][0]) * hs[j] for j in range(3))
            ey = sum(abs(axes[j][1]) * hs[j] for j in range(3))
            ez = sum(abs(axes[j][2]) * hs[j] for j in range(3))
            is_door = t["flag"].startswith("d:")
            if is_door and not include_doors:
                continue
            out.append((c[0], c[1], ex, ey, c[2] - ez, c[2] + ez, is_door, r["room"]))
    return out


def run_checks(proj, plan=None, catfull=None):
    """-> {"lines": [(level, text)], "room_tiles": {room: n}, "free": n, ...}. level: ok | warn | bad | info"""
    if plan is None:
        plan, catfull = derive_plan(proj)
    L = []
    bud = proj["budget"]
    free = bud["cap"] - bud["base"] - bud["visible"]
    unit = None
    if proj.get("builder") != "harvest_pack":
        try:   # imports: the loader's real budget (work cap, zombie margin, measured host base, props + machines)
            import map_import as _MI
            free, unit = _MI.room_free(proj), _MI.unit_cap(proj)
        except Exception:  # noqa: BLE001
            pass
    room_tiles = {r["room"]: len(r["tiles"]) for r in plan["rooms"]}
    note = plan.get("map_maker", {}).get("note")
    if note:
        L.append(("warn", note))
    # 1. entity budget per room
    over = [(n, t) for n, t in room_tiles.items() if t > free]
    tight = [(n, t) for n, t in room_tiles.items() if free * 0.9 < t <= free]
    if unit is not None:      # imports: one streamed room must fit a THIRD of the free budget (map_import.ROOM_SHARE)
        over = [(n, t) for n, t in room_tiles.items() if t > unit]
        tight = [(n, t) for n, t in room_tiles.items() if unit * 0.9 < t <= unit]
        L.append(("bad" if over else "ok", "Entities: %d free per room under the loader's work cap (map %d measured / "
                  "probe), each room at most %d (a third); biggest room %s %d%s"
                  % (free, (_MI.host_base(proj) if unit is not None else bud["base"]), unit,
                     *max(room_tiles.items(), key=lambda kv: kv[1]),
                     ("; OVER: " + ", ".join("%s %d" % kv for kv in over)) if over else "")))
    else:
        L.append(("bad" if over else "ok", "Entities: %d free per room (cap %d - map %d - visible %d); biggest room %s %d%s"
                  % (free, bud["cap"], bud["base"], bud["visible"], *max(room_tiles.items(), key=lambda kv: kv[1]),
                     ("; OVER: " + ", ".join("%s %d" % kv for kv in over)) if over else "")))
    if tight:
        L.append(("warn", "Nearly full (over 90%%): %s" % ", ".join("%s %d" % kv for kv in tight)))
    # 2. doorways
    blocked = [b for r in plan["rooms"] for b in r["stats"].get("doorways_blocked", [])]
    L.append(("bad" if blocked else "ok", "Doorways: %s" % (
        "none blocked" if not blocked else "BLOCKED " + ", ".join("%s by %s" % (b["door"], b["tile_box"]) for b in blocked[:8]))))
    slabs = {}
    for r in plan["rooms"]:
        for t in r["tiles"]:
            if t["flag"].startswith("d:"):
                slabs[t["flag"][2:]] = slabs.get(t["flag"][2:], 0) + 1
    no_slab = [d["id"] for d in proj["doors"] if not slabs.get(d["id"])]
    if no_slab:
        L.append(("warn", "Doors with no collision slab (open before you buy them): %s" % ", ".join(no_slab)))
    nozone = [d["id"] for d in proj["doors"] if not d.get("zone_a") or not d.get("zone_b")]
    if nozone:
        L.append(("warn", "Doors without two rooms to open (the pack matches the play layer's door by its zone pair): %s"
                  % ", ".join(nozone)))
    unpriced = [d["id"] for d in proj["doors"] if int(d.get("price", 0)) <= 0]
    if unpriced:
        L.append(("warn", "Doors with no price: %s" % ", ".join(unpriced)))
    # 3. reachability (2D grid over the room floors, doors open)
    rects = _tile_rects(plan, catfull)
    reach = reachability(proj, rects)
    if reach["unreached"]:
        L.append(("bad", "Rooms you can't reach (doors open): %s" % ", ".join(reach["unreached"])))
    else:
        L.append(("ok", "Every room reachable with the doors open (%d of %d floor cells free, %d cut off)"
                  % (reach["reached"], reach["free"], reach["cut_off"])))
    if reach["closed_reach"]:
        L.append(("info", "Doors closed, the start reaches: %s" % ", ".join(reach["closed_reach"])))
    # 4. spawns free
    bad_z = [s["id"] for s in proj["zombie_spawns"] if _in_rects(rects, s["pos"])]
    bad_p = [s["id"] for s in proj["player_spawns"] if _in_rects(rects, s["pos"])]
    out_z = [s["id"] for s in proj["zombie_spawns"] if not room_at(proj["rooms"], s["pos"][0], s["pos"][1])]
    L.append(("bad" if bad_z or bad_p else "ok", "Spawns: %d zombie, %d player; inside a wall: %s" % (
        len(proj["zombie_spawns"]), len(proj["player_spawns"]), ", ".join(bad_z + bad_p) or "none")))
    if out_z:
        L.append(("warn", "Zombie spawns outside every room: %s" % ", ".join(out_z)))
    # wall-buys hang on walls by design; a machine / box whose spot is inside a tile is still usable from the side
    bad_b = [b["id"] for b in proj["buys"] + proj["perks"] if b.get("kind") != "wall-buy" and _in_rects(rects, b["pos"], pad=0.0)]
    if bad_b:
        L.append(("info", "Machines / boxes standing inside a wall tile (walls stick out up to 40; check you can reach "
                          "them): %d - %s" % (len(bad_b), ", ".join(bad_b[:12]) + (" ..." if len(bad_b) > 12 else ""))))
    # 5. host navmesh under the rooms and under edited walls
    bg = host_background(proj["bo7map"])
    if bg is None:
        L.append(("warn", "No probe json for %s: navmesh checks skipped" % proj["bo7map"]))
    else:
        per = {}
        for r in proj["rooms"]:
            b = r["bounds"]
            cnt = {"nav": 0, "none": 0, "unknown": 0}
            x = b["x0"] + 32
            while x < b["x1"]:
                y = b["y0"] + 32
                while y < b["y1"]:
                    p7 = to_bo7(proj, x, y, b["floor_z"])
                    cnt[nav_state(bg, p7[0], p7[1])] += 1
                    y += 128
                x += 128
            per[r["id"]] = cnt
        off = [n for n, c in per.items() if c["none"] > c["nav"] and (c["nav"] + c["none"]) > 0]
        unk = [n for n, c in per.items() if c["nav"] + c["none"] == 0]
        L.append(("bad" if off else ("warn" if unk else "ok"),
                  "Host navmesh under the rooms (surveyed part only): %d rooms mostly on navmesh%s%s" % (
                      len(per) - len(off) - len(unk), ("; mostly NO navmesh (zombies can't walk there): "
                                                       + ", ".join(off)) if off else "",
                      ("; not surveyed by the probe: " + ", ".join(unk)) if unk else "")))
        ed = set(plan.get("map_maker", {}).get("changed", []) + plan.get("map_maker", {}).get("added", []))
        if ed:
            c = {"nav": 0, "none": 0, "unknown": 0}
            for r in plan["rooms"]:
                for t in r["tiles"]:
                    if t["box"] in ed:
                        p7 = to_bo7(proj, t["pos"][0], t["pos"][1])
                        c[nav_state(bg, p7[0], p7[1])] += 1
            L.append(("warn" if c["none"] else "ok", "Edited walls: %d tiles over host navmesh (they cut it ~45 units), "
                      "%d over no navmesh, %d not surveyed" % (c["nav"], c["none"], c["unknown"])))
        per_room_nav = per
        fs = fit_score(proj, proj["anchor_bo7"], proj.get("yaw", 0))
        if fs:
            L.append(("ok" if fs["total"] >= 0.6 else ("warn" if fs["total"] >= 0.3 else "bad"),
                      "Navmesh fit: %.0f%% of room floor on host navmesh within %d of the anchor's height (start room %.0f%%, "
                      "%d of %d rooms over half on). Map settings > Auto anchor searches for a better spot."
                      % (100 * fs["total"], fit_tol(proj), 100 * fs["start"], fs["rooms_on"], fs["rooms"])))
    mm = plan.get("map_maker", {})
    L.append(("info", "Tiles %d (edited boxes: %d moved/changed, %d new, %d deleted); catalog now: %s" % (
        plan["total_tiles"], len(mm.get("changed", [])), len(mm.get("added", [])), len(mm.get("deleted", [])),
        mm.get("catalog_now", "?"))))
    return {"lines": L, "room_tiles": room_tiles, "free": free, "room_cap": unit if unit is not None else free,
            "reach": reach,
            "nav": per_room_nav if bg is not None else {}, "total_tiles": plan["total_tiles"]}


def _in_rects(rects, p, pad=FLOOR_PAD):
    x, y = p[0], p[1]
    z = (p[2] if len(p) > 2 else 0.0) + 30.0
    for cx, cy, ex, ey, zlo, zhi, _d, _r in rects:
        if abs(x - cx) <= ex + pad and abs(y - cy) <= ey + pad and zlo <= z <= zhi + 30:
            return True
    return False


def reachability(proj, rects, step=32.0):
    rooms = proj["rooms"]
    cells = {}
    for r in rooms:
        b = r["bounds"]
        for ix in range(int(math.floor(b["x0"] / step)), int(math.ceil(b["x1"] / step))):
            for iy in range(int(math.floor(b["y0"] / step)), int(math.ceil(b["y1"] / step))):
                cells.setdefault((ix, iy), b["floor_z"])

    def blocked_set(skip_doors):
        out = set()
        for cx, cy, ex, ey, zlo, zhi, is_door, _r in rects:
            if skip_doors and is_door:
                continue
            for ix in range(int(math.floor((cx - ex - FLOOR_PAD) / step)), int(math.floor((cx + ex + FLOOR_PAD) / step)) + 1):
                px = (ix + 0.5) * step
                if abs(px - cx) > ex + FLOOR_PAD:
                    continue
                for iy in range(int(math.floor((cy - ey - FLOOR_PAD) / step)), int(math.floor((cy + ey + FLOOR_PAD) / step)) + 1):
                    py = (iy + 0.5) * step
                    if abs(py - cy) > ey + FLOOR_PAD:
                        continue
                    f = cells.get((ix, iy))
                    if f is not None and zlo <= f + 56 and zhi >= f + 30:
                        out.add((ix, iy))
        return out

    def flood(block):
        a = proj["anchor_bo3"]
        free = [k for k in cells if k not in block]
        if not free:
            return set()
        start = min(free, key=lambda k: ((k[0] + 0.5) * step - a[0]) ** 2 + ((k[1] + 0.5) * step - a[1]) ** 2)
        seen, todo = {start}, [start]
        while todo:
            ix, iy = todo.pop()
            nbs = [(ix + 1, iy), (ix - 1, iy), (ix, iy + 1), (ix, iy - 1)] + jumps.get((ix, iy), [])
            for n in nbs:
                if n in cells and n not in block and n not in seen:
                    seen.add(n)
                    todo.append(n)
        return seen

    # teleport pads (imported maps: levels moved onto the host ground) join the cells under their two ends
    jumps = {}
    for pd in proj.get("pads", []):
        ka = (int(math.floor(pd["a"][0] / step)), int(math.floor(pd["a"][1] / step)))
        kb = (int(math.floor(pd["b"][0] / step)), int(math.floor(pd["b"][1] / step)))
        near_a = [(ka[0] + dx, ka[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        near_b = [(kb[0] + dx, kb[1] + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
        for x in near_a:
            jumps.setdefault(x, []).extend(near_b)
        for x in near_b:
            jumps.setdefault(x, []).extend(near_a)

    b_open, b_closed = blocked_set(True), blocked_set(False)
    r_open, r_closed = flood(b_open), flood(b_closed)

    def rooms_hit(seen):
        hit = []
        for r in rooms:
            b = r["bounds"]
            if any(b["x0"] <= (k[0] + 0.5) * step <= b["x1"] and b["y0"] <= (k[1] + 0.5) * step <= b["y1"] for k in seen):
                hit.append(r["id"])
        return hit
    hit_open = set(rooms_hit(r_open))
    free = len(cells) - len(b_open)
    return {"unreached": [r["id"] for r in rooms if r["id"] not in hit_open], "reached": len(r_open), "free": free,
            "cut_off": free - len(r_open),
            "closed_reach": [x for x in rooms_hit(r_closed) if not x.startswith("way_")]}


def full_nav_check(proj):
    """harvest_pack's own offline check on the exact BO3 navmesh (.hkt): reachable cells, rooms, zombie spawns"""
    import harvest_pack as hp
    if proj.get("builder") != "harvest_pack":
        return {"error": "no source navmesh for an imported map: the live checks (2D reachability, spawns, host navmesh) apply"}
    plan, _cf = derive_plan(proj)
    return hp.nav_check(plan)


# ===================================================================================================== editing helpers
def new_id(proj, prefix):
    used = set()
    for k in ("rooms", "walls", "doors", "buys", "perks", "zombie_spawns", "player_spawns", "props", "pads"):
        used |= {o["id"] for o in proj.get(k, []) if isinstance(o, dict) and "id" in o}
    i = 1
    while "%s%d" % (prefix, i) in used:
        i += 1
    return "%s%d" % (prefix, i)


def wall_boxes_from_line(x0, y0, x1, y1, thick=16.0, snap=16.0):
    """a drawn line -> axis-aligned wall boxes (BO7: turned clones lose their player collision, so walls never turn).
    Near-axis lines give one box; diagonals become a staircase of short axis-aligned pieces."""
    sn = (lambda v: round(v / snap) * snap) if snap else (lambda v: v)
    x0, y0, x1, y1 = sn(x0), sn(y0), sn(x1), sn(y1)
    dx, dy = x1 - x0, y1 - y0
    ln = math.hypot(dx, dy)
    if ln < 8:
        return []
    ang = abs(math.degrees(math.atan2(dy, dx))) % 180
    if min(ang, 180 - ang) <= 12:          # along x
        return [((x0 + x1) / 2.0, (y0 + y1) / 2.0, abs(dx) / 2.0, thick / 2.0)]
    if abs(ang - 90) <= 12:                # along y
        return [((x0 + x1) / 2.0, (y0 + y1) / 2.0, thick / 2.0, abs(dy) / 2.0)]
    n = max(2, int(math.ceil(ln / 96.0)))
    out = []
    for k in range(n):
        ax, ay = x0 + dx * k / n, y0 + dy * k / n
        bx, by = x0 + dx * (k + 1) / n, y0 + dy * (k + 1) / n
        out.append(((ax + bx) / 2.0, (ay + by) / 2.0, abs(bx - ax) / 2.0 + thick / 2.0, abs(by - ay) / 2.0 + thick / 2.0))
    return out


def add_wall(proj, cx, cy, hx, hy, height=CAP, purpose="wall", targetname=""):
    rid = nearest_room(proj["rooms"], cx, cy)
    fz = room_by_id(proj, rid)["bounds"]["floor_z"] if rid else 0.0
    w = {"id": new_id(proj, "mm_w"), "room": rid, "purpose": purpose, "targetname": targetname,
         "center": rd([cx, cy, fz + height / 2.0]), "half": rd([hx, hy, height / 2.0]), "yaw": 0.0,
         "band": rd([fz - SINK, fz + min(height, CAP)]), "src": "drawn", "kind": "drawn"}
    proj["walls"].append(w)
    return w


def add_door(proj, cx, cy, along="x", width=256.0, price=1000):
    rid = nearest_room(proj["rooms"], cx, cy)
    fz = room_by_id(proj, rid)["bounds"]["floor_z"] if rid else 0.0
    did = new_id(proj, "door_new")
    hx, hy = (width / 2.0, 8.0) if along == "x" else (8.0, width / 2.0)
    tx, ty = (width / 2.0, 64.0) if along == "x" else (64.0, width / 2.0)
    zone = room_by_id(proj, rid)["zone"] if rid else ""
    d = {"id": did, "price": int(price), "zone_a": zone, "zone_b": "", "opens": [rid] if rid else [],
         "flag": "enter_" + did, "trigger": {"center": rd([cx, cy, fz + 48]), "half": rd([tx, ty, 48])}}
    proj["doors"].append(d)
    w = add_wall(proj, cx, cy, hx, hy, 192.0, "door", did)
    return d, w


def door_slabs(proj, did):
    return [w for w in proj["walls"] if w["purpose"] == "door" and w.get("targetname") == did]


def move_obj(proj, layer, obj, dx, dy):
    """move one object (doors carry their slab walls along); keeps the room assignment current"""
    if layer == "doors":
        c = obj["trigger"]["center"]
        c[0], c[1] = round(c[0] + dx, 2), round(c[1] + dy, 2)
        for w in door_slabs(proj, obj["id"]):
            move_obj(proj, "walls", w, dx, dy)
        return
    if layer == "walls":
        obj["center"][0] = round(obj["center"][0] + dx, 2)
        obj["center"][1] = round(obj["center"][1] + dy, 2)
        if obj.get("src") == "bo3":
            obj["src"] = "bo3 moved"
        obj["room"] = nearest_room(proj["rooms"], obj["center"][0], obj["center"][1])
        return
    obj["pos"][0] = round(obj["pos"][0] + dx, 2)
    obj["pos"][1] = round(obj["pos"][1] + dy, 2)
    obj["room"] = nearest_room(proj["rooms"], obj["pos"][0], obj["pos"][1])


def set_door_opens(proj, door, room_ids):
    door["opens"] = list(room_ids)
    zones = [room_by_id(proj, r)["zone"] for r in room_ids if room_by_id(proj, r)]
    door["zone_a"] = zones[0] if zones else ""
    door["zone_b"] = zones[1] if len(zones) > 1 else ""


def delete_obj(proj, layer, obj):
    if layer == "doors":
        for w in door_slabs(proj, obj["id"]):
            proj["walls"].remove(w)
    proj[layer].remove(obj)


# ===================================================================================================== 12-01 validation
VALIDATE_OVERLAP = 0.25      # two walls overlap when the shared floor area is over this share of the smaller one
POS_LAYERS = ("buys", "perks", "zombie_spawns", "player_spawns", "props")
ALL_ID_LAYERS = ("rooms", "walls", "doors", "buys", "perks", "zombie_spawns", "player_spawns", "props", "pads")


def _wall_aabb(w):
    """2D axis-aligned footprint of a (possibly turned) wall box: (x0, y0, x1, y1)"""
    cx, cy = w["center"][0], w["center"][1]
    hx, hy = w["half"][0], w["half"][1]
    a = math.radians(float(w.get("yaw", 0) or 0))
    ex = abs(math.cos(a)) * hx + abs(math.sin(a)) * hy
    ey = abs(math.sin(a)) * hx + abs(math.cos(a)) * hy
    return cx - ex, cy - ey, cx + ex, cy + ey


def _wall_band(w):
    b = w.get("band")
    if isinstance(b, (list, tuple)) and len(b) == 2:
        return float(b[0]), float(b[1])
    return w["center"][2] - w["half"][2], w["center"][2] + w["half"][2]


def overlapping_walls(proj, share=VALIDATE_OVERLAP, cell=256.0):
    """-> [(id_a, id_b, share of the smaller, share of the bigger)] for walls whose footprints AND height bands overlap; spatial hash, so a
    1,700-wall import is a few ms. Door slabs are skipped (they sit in a doorway on purpose)."""
    walls = [w for w in proj.get("walls", []) if w.get("purpose") != "door"]
    grid = {}
    boxes = []
    for i, w in enumerate(walls):
        bx = _wall_aabb(w)
        boxes.append((bx, _wall_band(w)))
        for gx in range(int(math.floor(bx[0] / cell)), int(math.floor(bx[2] / cell)) + 1):
            for gy in range(int(math.floor(bx[1] / cell)), int(math.floor(bx[3] / cell)) + 1):
                grid.setdefault((gx, gy), []).append(i)
    seen, out = set(), []
    for members in grid.values():
        for ai in range(len(members)):
            for bi in range(ai + 1, len(members)):
                i, j = members[ai], members[bi]
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                (a, az), (b, bz) = boxes[i], boxes[j]
                ix = min(a[2], b[2]) - max(a[0], b[0])
                iy = min(a[3], b[3]) - max(a[1], b[1])
                iz = min(az[1], bz[1]) - max(az[0], bz[0])
                if ix <= 0.5 or iy <= 0.5 or iz <= 0.5:
                    continue
                aa, ab = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
                f = ix * iy / (min(aa, ab) or 1.0)
                if f >= share:
                    out.append((walls[i]["id"], walls[j]["id"], round(f, 2), round(ix * iy / (max(aa, ab) or 1.0), 2)))
    return out


def validate(proj, res=None):
    """the Validation panel: -> [{"level": bad|warn|info, "kind", "text", "layer", "id"}]; layer/id = what a click selects.
    res = run_checks() result (for tiles per room); computed when not given."""
    out = []

    def add(level, kind, text, layer=None, oid=None):
        out.append({"level": level, "kind": kind, "text": text, "layer": layer, "id": oid})

    # 1. duplicate ids (rooms: tools\dedupe_room_ids.py fixes them; other layers: any id used twice)
    for layer in ALL_ID_LAYERS:
        cnt = {}
        for o in proj.get(layer, []) or []:
            if isinstance(o, dict) and o.get("id") is not None:
                cnt[o["id"]] = cnt.get(o["id"], 0) + 1
        for oid, n in sorted(cnt.items()):
            if n > 1:
                add("bad", "duplicate id", "%s id %s used %d times%s" % (
                    layer, oid, n, " (Fix: dedupe_room_ids.py fix)" if layer == "rooms" else ""), layer, oid)
    room_ids = {r["id"] for r in proj.get("rooms", [])}
    # 2. rooms over the per-room tile budget
    if res is None:
        try:
            res = run_checks(proj)
        except Exception as e:  # noqa: BLE001
            add("warn", "budget", "tile budget not checked: %s" % e)
            res = {}
    cap = res.get("room_cap", res.get("free"))
    if cap:
        for rid, n in sorted((res.get("room_tiles") or {}).items(), key=lambda kv: -kv[1]):
            if n > cap:
                add("bad", "over budget", "room %s: %d tiles, over the %d per-room budget" % (rid, n, cap), "rooms", rid)
    # 3. rooms with no zombie spawns (corridors way_* are fine)
    zs = {}
    for s in proj.get("zombie_spawns", []):
        zs[s.get("room")] = zs.get(s.get("room"), 0) + 1
    for r in proj.get("rooms", []):
        if not r["id"].startswith("way_") and not zs.get(r["id"]):
            add("warn", "no spawns", "room %s (%s) has no zombie spawns" % (r["id"], r.get("name", "")), "rooms", r["id"])
    if not proj.get("player_spawns"):
        add("bad", "no spawns", "the map has no player spawn")
    # 4. doors not between two rooms
    for d in proj.get("doors", []):
        op = [x for x in dict.fromkeys(d.get("opens") or [])]
        missing = [x for x in op if x not in room_ids]
        if missing:
            add("bad", "door", "door %s opens unknown room(s) %s" % (d["id"], ", ".join(missing)), "doors", d["id"])
        elif len(op) < 2:
            add("warn", "door", "door %s opens %d room(s), not two (%s)" % (d["id"], len(op), ", ".join(op) or "none"),
                "doors", d["id"])
        elif d.get("zone_a") and d.get("zone_a") == d.get("zone_b"):
            add("warn", "door", "door %s: both sides are zone %s" % (d["id"], d["zone_a"]), "doors", d["id"])
    # 5. overlapping walls. Machine-made walls (BO3 / imported / fence layers) meet in L-corners and stack fence
    # layers on purpose, and a wall on a room edge is copied into both rooms (each streams alone): those are one info
    # line each. Listed one by one: any drawn / pasted / moved wall that overlaps another.
    W = {w["id"]: w for w in proj.get("walls", [])}
    machine = ("bo3", "imported", "fence", "chunk fence")
    shared = same = 0
    for a, b, fs, fl in overlapping_walls(proj):
        wa, wb = W.get(a, {}), W.get(b, {})
        ma, mb = str(wa.get("src", "")) in machine, str(wb.get("src", "")) in machine
        if ma and mb:
            if fl >= 0.9 and wa.get("room") != wb.get("room"):
                shared += 1
            elif fl >= 0.9:
                same += 1
            continue
        edited = b if ma else a
        add("warn", "overlap", "walls %s and %s overlap (%d%% of the smaller one%s)" % (
            a, b, 100 * fs, ", same box twice" if fl >= 0.9 else ""), "walls", edited)
    if same:
        add("info", "overlap", "%d imported wall boxes repeat another box of the same room (fence layer over a wall); "
                               "the importer made them" % same)
    if shared:
        add("info", "overlap", "%d wall boxes sit in two rooms at once (room edges; fine: each room streams alone)" % shared)
    # 6. things that name a room that does not exist
    for layer in ("walls",) + POS_LAYERS:
        for o in proj.get(layer, []):
            if o.get("room") and o["room"] not in room_ids:
                add("warn", "room ref", "%s %s names room %s, which does not exist" % (layer, o["id"], o["room"]),
                    layer, o["id"])
    # 7. (12-01 r3) rooms no route reaches: map_import._room_doors (open edges, door pairs, pads), with the likely
    # reason (tools\map_reach.py). The reach map is kept in res["reach_map"] for the Map Maker's reachability view.
    if proj.get("rooms"):
        try:
            import map_reach as _MR
            rm = _MR.reach_map(proj)
            if isinstance(res, dict):
                res["reach_map"] = rm
            for rid, ws in _MR.unreachable_reasons(proj, rm).items():
                add("bad", "unreachable", "room %s unreachable: %s%s" % (
                    rid, ws[0], (" (+%d more reason(s))" % (len(ws) - 1)) if len(ws) > 1 else ""), "rooms", rid)
        except Exception as e:  # noqa: BLE001
            add("info", "unreachable", "route check skipped: %s" % e)
    order = {"bad": 0, "warn": 1, "info": 2}
    out.sort(key=lambda p: order.get(p["level"], 3))
    return out


# ===================================================================================================== 12-01 room clipboard
CLIP_SCHEMA = "blackwing.room-clipboard/1"
CLIP_LAYERS = ("walls", "props", "buys", "perks", "player_spawns", "zombie_spawns")
CLIPBOARD_FILE = os.path.join(MAPS_DIR, "_room_clipboard.json")


def _room_center(room):
    b = room["bounds"]
    return [(b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0, float(b.get("floor_z", 0.0))]


def copy_room(proj, rid, save=True):
    """one room + everything in it (walls without door slabs, props, buys, perks, spawns) -> clipboard packet.
    Layout data only: no meshes, textures, compiled collision or navmesh."""
    rooms = [r for r in proj["rooms"] if r["id"] == rid]
    if len(rooms) != 1:
        raise ValueError("room %s: %d rooms have that id (fix duplicates first)" % (rid, len(rooms)))
    pk = {"schema": CLIP_SCHEMA, "source": proj["map"], "source_title": proj.get("title", ""), "made": now(),
          "room": copy.deepcopy(rooms[0]),
          "layers": {k: copy.deepcopy([o for o in proj.get(k, []) if o.get("room") == rid]) for k in CLIP_LAYERS},
          "doors_skipped": [d["id"] for d in proj.get("doors", []) if rid in (d.get("opens") or [])]}
    if save:
        os.makedirs(MAPS_DIR, exist_ok=True)
        with open(CLIPBOARD_FILE, "w", encoding="utf-8", newline="\n") as f:
            json.dump(pk, f, indent=1)
    return pk


def load_clipboard():
    try:
        pk = load_json(CLIPBOARD_FILE)
    except (OSError, ValueError):
        return None
    return pk if isinstance(pk, dict) and pk.get("schema") == CLIP_SCHEMA else None


def _bounds_clash(a, b, zpad=0.0):
    za0, za1 = a.get("floor_z", 0.0), a.get("ceiling_z", a.get("floor_z", 0.0) + CAP)
    zb0, zb1 = b.get("floor_z", 0.0), b.get("ceiling_z", b.get("floor_z", 0.0) + CAP)
    return (a["x0"] < b["x1"] and b["x0"] < a["x1"] and a["y0"] < b["y1"] and b["y0"] < a["y1"]
            and za0 - zpad < zb1 and zb0 - zpad < za1)


def paste_room(dest, packet, at, allow_overlap=False):
    """-> (draft, report). draft = a deep COPY of dest with the clipboard room centred (floor) on at = [x, y, z] in dest's
    BO3 units. Ids are made unique (<newroom>_<oldid>) and tools\\dedupe_room_ids.py runs over the draft; doors
    and door slabs are not pasted (they need two rooms). report: room, counts, tiles, cap, over_budget, notes."""
    if not isinstance(packet, dict) or packet.get("schema") != CLIP_SCHEMA:
        raise ValueError("not a room clipboard")
    if len(at) < 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in at[:3]):
        raise ValueError("paste spot needs finite x y z")
    src = packet["room"]
    c = _room_center(src)
    sh = [at[0] - c[0], at[1] - c[1], at[2] - c[2]]
    draft = copy.deepcopy(dest)
    used = set()
    for k in ALL_ID_LAYERS:
        used |= {o["id"] for o in draft.get(k, []) if isinstance(o, dict) and "id" in o}
    zones = {r.get("zone") for r in draft["rooms"]}

    def unique(base):
        base = re.sub(r"[^A-Za-z0-9_-]", "_", str(base))[:96] or "x"
        k, n = base, 2
        while k in used:
            k = "%s_%d" % (base, n)
            n += 1
        used.add(k)
        return k

    room = copy.deepcopy(src)
    room["id"] = unique(src["id"] if src["id"] not in used else "%s_p" % src["id"])
    z = room.get("zone") or room["id"]
    zk, n = z, 2
    while zk in zones:
        zk = "%s_p%d" % (z, n)
        n += 1
    room["zone"] = zk
    room["name"] = "%s (pasted)" % src.get("name", src["id"])
    b = room["bounds"]
    for keys, d in ((("x0", "x1"), sh[0]), (("y0", "y1"), sh[1]), (("floor_z", "ceiling_z"), sh[2])):
        for k in keys:
            if k in b:
                b[k] = round(b[k] + d, 2)
    clash = [r["id"] for r in draft["rooms"] if _bounds_clash(b, r["bounds"])]
    if clash and not allow_overlap:
        raise ValueError("the pasted room would overlap room(s) %s - pick another spot" % ", ".join(clash[:8]))
    counts, notes = {}, []
    draft["rooms"].append(room)
    for k in CLIP_LAYERS:
        draft.setdefault(k, [])
        counts[k] = 0
        for o in packet["layers"].get(k, []):
            if k == "walls" and o.get("purpose") == "door":
                notes.append("door slab %s not pasted" % o["id"])
                continue
            v = copy.deepcopy(o)
            fld = "center" if k == "walls" else "pos"
            p = v[fld]
            v[fld] = rd([p[0] + sh[0], p[1] + sh[1], (p[2] if len(p) > 2 else c[2]) + sh[2]])
            if k == "walls":
                if "band" in v:
                    v["band"] = rd([v["band"][0] + sh[2], v["band"][1] + sh[2]])
                v["src"] = "pasted"
            v["room"] = room["id"]
            v["id"] = unique("%s_%s" % (room["id"], o["id"]))
            draft[k].append(v)
            counts[k] += 1
    if packet.get("doors_skipped"):
        notes.append("doors not pasted (they need two rooms; add one with Add > door): %s" % ", ".join(packet["doors_skipped"]))
    # safety net: the shared dedupe tool (re-assigns by position when a room id still clashes)
    try:
        import dedupe_room_ids as _dd
        if _dd.duplicates(draft):
            notes += _dd.fix_project(draft)
    except ImportError:
        notes.append("dedupe_room_ids.py not found: duplicate check skipped")
    key = re.sub(r"[^a-z0-9_]", "_", str(dest["map"]).lower())
    draft["map"] = (key[:32] + "_paste")
    draft["title"] = "%s (room paste draft)" % dest.get("title", dest["map"])
    draft.setdefault("log", []).append("%s room paste: %s/%s -> %s at %s (draft of %s)" % (
        now(), packet.get("source"), src["id"], room["id"], rd(at[:3]), dest["map"]))
    # budget: tile the draft and compare the new room against the per-room cap
    tiles, cap = None, None
    try:
        plan, catfull = derive_plan(draft)
        rr = run_checks(draft, plan, catfull)
        tiles = rr["room_tiles"].get(room["id"], 0)
        cap = rr.get("room_cap", rr.get("free"))
    except Exception as e:  # noqa: BLE001
        notes.append("budget not checked: %s" % e)
    rep = {"room": room["id"], "source": "%s/%s" % (packet.get("source"), src["id"]), "counts": counts, "tiles": tiles,
           "cap": cap, "over_budget": bool(tiles is not None and cap and tiles > cap), "overlaps": clash, "notes": notes}
    return draft, rep


# ===================================================================================================== 12-01 room tests
TEST_SCHEMA = "blackwing.room-test/1"
DBG_DIR = os.path.join(KRONOS, "geo_port_dbg")
SELFTEST_RX = re.compile(r"walls (\d+)/(\d+) blocked(?:[^,]*)?, door ([^,]*), pad ([^,]*), nav rooms (\d+)/(\d+)")
FAILWALL_RX = re.compile(r"walls (\d+)/(\d+) blocked \(fail:([^)]*)\)")
BADSPOT_RX = re.compile(r"([A-Za-z0-9_\-]+) @ (-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?);")


def _sha(path=None, data=None):
    import hashlib
    h = hashlib.sha256()
    if data is not None:
        h.update(data)
    else:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


def _safe_key(v):
    if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", v):
        raise ValueError("id %r can not be used in a folder name" % (v,))
    return v


def prepare_room_test(proj_path, room_id, build_file, out_dir, max_walls=40):
    """AbacusAI's room test handoff (reviewed + adapted 12-01): <out>/<map>/<room>/<build sha>/handoff.json +
    results.template.json. Reads the SAVED project; never builds, installs or starts anything. Checks: floor walk,
    block:<wall> and mantle:<wall> per room wall (first max_walls by length). Positions are BO7 world units."""
    raw = open(proj_path, "rb").read()
    proj = json.loads(raw)
    rooms = [r for r in proj["rooms"] if r["id"] == room_id]
    if len(rooms) != 1:
        raise ValueError("room %s: %d rooms have that id" % (room_id, len(rooms)))
    b = rooms[0]["bounds"]
    plan, catfull = derive_plan(proj)
    tiles = sum(len(r["tiles"]) for r in plan["rooms"] if r["room"] == room_id)
    checks = run_checks(proj, plan, catfull)
    z = b.get("floor_z", 0.0)

    def pt(x, y, zz=z):
        return [round(v, 1) for v in to_bo7(proj, x, y, zz)]
    sp = [s for s in proj.get("player_spawns", []) if s.get("room") == room_id]
    route = None
    if sp:
        sx, sy = sp[0]["pos"][0], sp[0]["pos"][1]
        end = min(sx + 384, b["x1"] - 64)
        if end <= sx:
            end = max(sx - 384, b["x0"] + 64)
        if b["x0"] <= end <= b["x1"] and end != sx and b["y0"] <= sy <= b["y1"]:
            route = [pt(sx, sy), pt(end, sy)]
    cy = (b["y0"] + b["y1"]) / 2.0
    route = route or [pt(b["x0"] + 0.25 * (b["x1"] - b["x0"]), cy), pt(b["x0"] + 0.75 * (b["x1"] - b["x0"]), cy)]
    items = [{"id": "floor", "positions": route,
              "instruction": "Walk both ways, pause at endpoints, and record settled Z and any falls or repositioning."}]
    walls = [w for w in proj["walls"] if w.get("room") == room_id and w.get("purpose") == "wall"]
    walls.sort(key=lambda w: -max(w["half"][0], w["half"][1]))
    for prefix, text in (("block", "Walk and sprint into the loaded wall; test its seams."),
                         ("mantle", "Try a standing jump and a sprint-jump; record any crossing.")):
        for w in walls[:max_walls]:
            items.append({"id": "%s:%s" % (prefix, _safe_key(w["id"])), "positions": [pt(w["center"][0], w["center"][1])],
                          "instruction": text})
    if len({c["id"] for c in items}) != len(items):
        raise ValueError("duplicate wall ids in room %s (fix duplicates first)" % room_id)
    bsha = _sha(build_file)
    folder = os.path.join(out_dir, _safe_key(proj["map"]), _safe_key(room_id), bsha)
    os.makedirs(folder, exist_ok=False)
    ho = {"schema": TEST_SCHEMA, "map": proj["map"], "room": room_id, "host": proj["bo7map"],
          "draft_sha256": _sha(data=raw), "draft_file": os.path.abspath(proj_path), "build_sha256": bsha,
          "build_file": os.path.basename(build_file), "made": now(),
          "build_identity_scope": "SHA-256 of the existing file selected by the operator; not proof it was built from "
                                  "this draft or loaded in game.",
          "wall_tiles": tiles, "walls_listed": min(len(walls), max_walls), "walls_in_room": len(walls),
          "map_maker_checks": checks["lines"], "spawn_positions": [pt(*s["pos"][:3]) for s in sp],
          "scope": "BO7 runtime test of stock overlay; not original-asset registration. Planned coordinates are before "
                   "runtime snap.",
          "control": "Stock only -> fully streamed overlay -> stock only. Stock obstruction, unloaded sections or no "
                     "movement make a result Inconclusive.",
          "checks": items}
    tpl = {"build_sha256": bsha, "date": None,
           "checks": [{"id": c["id"], "status": "Inconclusive", "position": None, "note": "Not tested"} for c in items]}
    for name, data in (("handoff.json", ho), ("results.template.json", tpl)):
        with open(os.path.join(folder, name), "x", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    return folder


def import_room_results(proj, results_file, proj_path=None):
    """results.json (Pass / Fail / Inconclusive per check, next to its handoff.json) -> report:
    {room, date, build_sha256, rows, fails: [(wall_id, check_id, bo7 [x, y] or None)], warnings}.
    Hard errors: wrong schema / map / build checksum, unknown or missing check ids, bad status. A draft changed since
    the handoff (any save changes it) is only a warning."""
    folder = os.path.dirname(os.path.abspath(results_file))
    res = load_json(results_file)
    ho = load_json(os.path.join(folder, "handoff.json"))
    warn = []
    if ho.get("schema") != TEST_SCHEMA:
        raise ValueError("handoff.json is not a %s handoff" % TEST_SCHEMA)
    if ho.get("map") != proj.get("map"):
        raise ValueError("these results are for map %s, the open project is %s" % (ho.get("map"), proj.get("map")))
    bsha = ho.get("build_sha256", "")
    if not re.fullmatch(r"[0-9a-f]{64}", bsha or "") or res.get("build_sha256") != bsha:
        raise ValueError("results build checksum differs from the handoff")
    if os.path.basename(folder) != bsha:
        warn.append("folder name is not the build checksum (moved?)")
    if proj_path and os.path.isfile(proj_path) and _sha(proj_path) != ho.get("draft_sha256"):
        warn.append("the saved project changed since the handoff was made: wall ids may have moved")
    if res.get("date") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(res["date"])):
        warn.append("date %r is not YYYY-MM-DD" % res["date"])
    exp = [c["id"] for c in ho.get("checks", [])]
    rows = res.get("checks") or []
    got = [c.get("id") for c in rows]
    if len(got) != len(set(got)) or set(got) != set(exp):
        raise ValueError("missing, duplicate or unknown check ids (expected %d, got %d)" % (len(exp), len(got)))
    wall_ids = {w["id"] for w in proj.get("walls", [])}
    fails = []
    for r in rows:
        if r.get("status") not in ("Pass", "Fail", "Inconclusive"):
            raise ValueError("check %s: status must be Pass, Fail or Inconclusive" % r.get("id"))
        p = r.get("position")
        if p is not None and not (isinstance(p, list) and 2 <= len(p) <= 3 and all(
                isinstance(v, (int, float)) and math.isfinite(v) for v in p[:2])):
            raise ValueError("check %s: position must be [x, y, z] or null" % r["id"])
        kind, _, wid = r["id"].partition(":")
        if r["status"] == "Fail" and kind in ("block", "mantle"):
            if wid not in wall_ids:
                warn.append("failing wall %s is not in the open project" % wid)
                continue
            fails.append((wid, r["id"], [float(p[0]), float(p[1])] if p else None))
    return {"room": ho.get("room"), "date": res.get("date"), "build_sha256": bsha, "rows": rows, "fails": fails,
            "warnings": warn, "folder": folder}


def parse_selftest(text):
    """the import pack self-test summary 'walls B/N blocked, door .., pad .., nav rooms R/T; walls B/N blocked
    (fail: e0_b37 x3, iw12 x1); ...' -> dict (None when it is not one)"""
    m = SELFTEST_RX.search(text or "")
    if not m:
        return None
    out = {"walls_blocked": int(m.group(1)), "walls_tested": int(m.group(2)), "door": m.group(3).strip(),
           "pad": m.group(4).strip(), "nav_ok": int(m.group(5)), "nav_rooms": int(m.group(6)), "fail_walls": {}}
    f = FAILWALL_RX.search(text)
    if f:
        for part in f.group(3).split(","):
            mm = re.match(r"\s*([A-Za-z0-9_\-]+)(?: x(\d+))?", part)
            if mm:
                out["fail_walls"][mm.group(1)] = int(mm.group(2) or 1)
    return out


def selftest_dbg(key):
    """kronos\\geo_port_dbg\\<key>.json -> {selftest text, parsed, badspots [(wall id, bo7 x, bo7 y)]}"""
    p = os.path.join(DBG_DIR, key + ".json")
    try:
        vals = load_json(p).get("values", {})
    except (OSError, ValueError):
        return {"path": p, "found": False, "selftest": "", "parsed": None, "badspots": []}
    st = vals.get(key + ".selftest", "") or ""
    raw = vals.get(key + ".selftest_badspots", "") or ""
    bad = [(m.group(1), float(m.group(2)), float(m.group(3))) for m in BADSPOT_RX.finditer(raw)]
    if not bad:   # older packs logged plain "x y;" spots without the wall id
        bad = [(None, float(a), float(b)) for a, b in re.findall(r"(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?);", raw)]
    return {"path": p, "found": True, "selftest": st, "parsed": parse_selftest(st), "badspots": bad}


def selftest_fail_marks(proj, text=None):
    """failing walls from a self-test summary (pasted text, or the dbg json of this map) + its bad spots ->
    [(wall_id, label, bo7 [x, y] or None)] for walls that exist in proj; plus the summary dict."""
    d = selftest_dbg(proj["map"])
    parsed = parse_selftest(text) if text else d["parsed"]
    ids = {w["id"] for w in proj.get("walls", [])}
    marks, seen = [], set()
    for wid, x, y in d["badspots"]:
        if wid is None:     # plain spot: the nearest wall within 160 units
            b3 = from_bo7(proj, x, y)
            best = min(proj.get("walls", []), default=None, key=lambda w: math.hypot(w["center"][0] - b3[0],
                                                                                    w["center"][1] - b3[1]))
            if best is not None and math.hypot(best["center"][0] - b3[0], best["center"][1] - b3[1]) <= 160:
                wid = best["id"]
        if wid in ids and wid not in seen:
            marks.append((wid, "self-test: %s" % wid, [x, y]))
            seen.add(wid)
    for wid, n in ((parsed or {}).get("fail_walls") or {}).items():
        if wid in ids and wid not in seen:
            marks.append((wid, "self-test: %s x%d" % (wid, n), None))
            seen.add(wid)
    return marks, parsed, d


# ===================================================================================================== 12-01 prefs
PREFS = os.path.join(os.path.expanduser("~"), ".blackwing_map_maker.json")


def load_prefs():
    try:
        d = load_json(PREFS)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(**kw):
    d = load_prefs()
    d.update(kw)
    try:
        with open(PREFS, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
    except OSError:
        pass
    return d


# ===================================================================================================== build + switch
def play_overrides(proj):
    """what the visible play layer (bo3_map_to_bo7.py, blackwing_rooms owner) needs to follow our edits"""
    return {"map": proj["map"], "bo7map": proj["bo7map"], "made": now(), "anchor_bo3": proj["anchor_bo3"],
            "note": "Written by tools\\map_maker.pyw Build pack. The collision pack uses the door positions; prices, "
                    "buy spots, perks, spawns and props are for the visible play layer (bo3_map_to_bo7.py) to read.",
            "doors": [{"id": d["id"], "price": d["price"], "zone_a": d["zone_a"], "zone_b": d["zone_b"],
                       "opens": d["opens"], "trigger": d["trigger"]} for d in proj["doors"]],
            "buys": proj["buys"], "perks": proj["perks"], "zombie_spawns": proj["zombie_spawns"],
            "player_spawns": proj["player_spawns"],
            "props": [dict(p, bo7_model=prop_stand_in(proj, p)) for p in proj["props"]],
            "asset_overrides": proj.get("asset_overrides", {})}


def build(proj, no_compile=False):
    """derived plan -> data\\maps\\<map>_plan.json -> harvest_pack.run_build (the existing builder, called not copied)"""
    if proj.get("builder") == "import_pack":
        import map_import
        return map_import.build_pack(proj, no_compile)
    if proj.get("builder") != "harvest_pack":
        print("no pack builder for %s yet (only Harvest Feast has one: tools\\harvest_pack.py)" % proj["map"])
        return False
    import harvest_pack as hp
    plan, _cf = derive_plan(proj)
    os.makedirs(MAPS_DIR, exist_ok=True)
    pp = os.path.join(MAPS_DIR, proj["map"] + "_plan.json")
    with open(pp, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
    with open(os.path.join(MAPS_DIR, proj["map"] + "_play.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(play_overrides(proj), f, indent=1)
    mm = plan["map_maker"]
    print("map maker: plan %s (%d tiles; %d changed, %d new, %d deleted boxes)" % (
        pp, plan["total_tiles"], len(mm["changed"]), len(mm["added"]), len(mm["deleted"])))
    probe = probe_path(proj["bo7map"])
    ns = argparse.Namespace(plan=pp, catalog=probe if os.path.isfile(probe) else "assumed", props=False,
                            scale_ok=False, cap=CAP, no_bsp=False, layers="auto", radius=int(proj["budget"]["radius"]),
                            ent_cap=int(proj["budget"]["cap"]), mod_dir=hp.MOD_DIR, no_compile=no_compile)
    ok = hp.run_build(ns)
    print("BUILD %s" % ("OK" if ok else "FAILED"))
    return ok


def switch(cmd, debug=False, proj=None):
    if proj is not None and proj.get("builder") == "import_pack":
        import map_import
        return map_import.switch(proj, cmd, debug)   # debug = the import pack self-test
    import harvest_pack as hp
    return hp.run_switch(cmd, debug, None)


def switch_state(proj=None):
    if proj is not None and proj.get("builder") == "import_pack":
        import map_import
        return map_import.switch_state(proj)
    import harvest_pack as hp
    return hp.switch_state()


# ===================================================================================================== 12-01 wave 2
# Map Maker settings live in the shared bw_paths config file (Settings > Paths), under the key "map_maker", plus the
# top-level "blender" path (find_blender reads env BLENDER, which the GUI sets from it). Nothing here writes a project.
HOSTS_W2 = [("zm_sat_hornet", "Kowakujo"), ("zm_sat_firefly", "Ashes of the Damned"),
            ("zm_sat_mantis", "Paradox Junction"), ("zm_sat_ruby", "Astra Malorum"), ("zm_sat_locust", "Totenreich")]
MM_DEFAULTS = {"tile_budget": 50, "live_cap": 120, "default_host": {}}
BUNDLE_CANDIDATES = [r"D:\zm_bo7_staging\mods\blackwing_import_maps_v13_test\bundle.json",
                     r"D:\zm_bo7_staging\mods\blackwing_import_maps_v10\bundle.json"]


def mm_settings():
    """Map Maker settings: {"tile_budget", "live_cap", "default_host": {map key: host}} merged over the defaults"""
    d = copy.deepcopy(MM_DEFAULTS)
    try:
        import bw_paths
        got = bw_paths.load().get("map_maker")
        if isinstance(got, dict):
            for k in ("tile_budget", "live_cap"):
                try:
                    d[k] = int(got.get(k, d[k]))
                except (TypeError, ValueError):
                    pass
            if isinstance(got.get("default_host"), dict):
                d["default_host"] = {str(k): str(v) for k, v in got["default_host"].items() if v}
    except Exception:  # noqa: BLE001
        pass
    return d


def save_mm_settings(mm, paths=None):
    """writes mm (map maker block) and paths ({bw_paths key: value, '' = unset}) into the bw_paths config -> file"""
    import bw_paths
    d = dict(bw_paths.load(refresh=True))
    d["map_maker"] = {"tile_budget": int(mm.get("tile_budget", 50)), "live_cap": int(mm.get("live_cap", 120)),
                      "default_host": dict(mm.get("default_host") or {})}
    for k, v in (paths or {}).items():
        v = (v or "").strip()
        if v:
            d[k] = bw_paths.normalize_kronos_root(v) if k == "kronos_root" else os.path.normpath(v)
        else:
            d.pop(k, None)
    bw_paths.save(d)
    return bw_paths.settings_file()


def default_host(map_key):
    return mm_settings()["default_host"].get(map_key or "")


def blender_path():
    """configured Blender (config 'blender', env BLENDER) or the installed one (import_sources.find_blender)"""
    try:
        import bw_paths
        p = bw_paths.get("blender")
        if p:
            return p
    except Exception:  # noqa: BLE001
        pass
    try:
        from import_sources import find_blender
        return find_blender() or ""
    except Exception:  # noqa: BLE001
        return os.environ.get("BLENDER", "")


def check_paths(paths):
    """{key: path} -> [(key, path, ok, why)]; dirs must exist (kronos_root must hold cod25\\kronos), files / exes too.
    Blank = default / off (ok)."""
    import bw_paths
    kinds = {k: kind for k, _lab, kind, _h in bw_paths.KEYS}
    kinds["blender"] = "exe"
    out = []
    for k, p in paths.items():
        p = (p or "").strip()
        if not p:
            out.append((k, p, True, "blank = default"))
            continue
        if k == "kronos_root":
            ok = bw_paths.valid_kronos_root(bw_paths.normalize_kronos_root(p))
            out.append((k, p, ok, "ok" if ok else "no cod25\\kronos inside"))
        elif kinds.get(k) == "dir":
            out.append((k, p, os.path.isdir(p), "ok" if os.path.isdir(p) else "folder not found"))
        else:
            ok = os.path.isfile(p)
            if ok and kinds.get(k) == "exe" and not p.lower().endswith(".exe"):
                out.append((k, p, False, "not an .exe"))
            else:
                out.append((k, p, ok, "ok" if ok else "file not found"))
    return out


def settings_problems(proj, res, mm=None):
    """Validate-tab rows from the Settings budgets: rooms over the tile budget, rooms whose tiles + props + machines
    pass the live cap (look-alike / streamed pieces per room)"""
    mm = mm or mm_settings()
    out = []
    tb, lc = int(mm.get("tile_budget") or 0), int(mm.get("live_cap") or 0)
    rt = (res or {}).get("room_tiles") or {}
    per = {}
    for lay in ("props", "buys", "perks"):
        for o in proj.get(lay, []):
            per[o.get("room")] = per.get(o.get("room"), 0) + 1
    for rid, n in sorted(rt.items(), key=lambda kv: -kv[1]):
        if tb and n > tb:
            out.append({"level": "warn", "kind": "tile budget", "layer": "rooms", "id": rid,
                        "text": "room %s: %d tiles, over the Settings tile budget %d" % (rid, n, tb)})
        if lc and n + per.get(rid, 0) > lc:
            out.append({"level": "warn", "kind": "live cap", "layer": "rooms", "id": rid,
                        "text": "room %s: %d tiles + %d props/machines = %d, over the live cap %d" % (
                            rid, n, per.get(rid, 0), n + per.get(rid, 0), lc)})
    return out


def buy_problems(proj, issues):
    """map_buyables.validate issues -> Validate-tab rows (click selects the buy / perk)"""
    where = {}
    for lay in ("buys", "perks"):
        for o in proj.get(lay, []):
            where[o.get("id")] = lay
    lv = {"error": "bad", "warn": "warn", "info": "info"}
    return [{"level": lv.get(i.get("level"), "info"), "kind": "buy " + str(i.get("code", "")),
             "text": i.get("text", ""), "layer": where.get(i.get("id")), "id": i.get("id") if where.get(i.get("id")) else None}
            for i in issues]


def ee_problems(issues):
    lv = {"error": "bad", "warn": "warn", "info": "info"}
    return [{"level": lv.get(i.get("level"), "info"), "kind": "ee " + str(i.get("code", "")),
             "text": "%s: %s" % (i.get("id") or "-", i.get("text", "")), "layer": None, "id": None} for i in issues]


def host_copy(proj, pick, base_path=None):
    """a COPY of proj moved to the host_wizard pick (host, anchor_bo7, yaw 0) -> written path. Never the source."""
    P = copy.deepcopy(proj)
    h = pick["host"]
    P["bo7map"] = h
    P["bo7_title"] = pick.get("title") or HOST_TITLES.get(h, h)
    P["anchor_bo7"] = [float(v) for v in pick["anchor_bo7"]]
    P["yaw"] = 0
    P["map"] = (proj["map"][:36] + "_hw")[:40]
    P["title"] = "%s (on %s)" % (proj.get("title", proj["map"]), P["bo7_title"])
    P["anchor_note"] = "host_wizard %s: %s %s, score %s" % (now(), h, pick.get("mode", ""), pick.get("score"))
    P.setdefault("log", []).append(P["anchor_note"])
    base = base_path or os.path.join(MAPS_DIR, proj["map"] + ".json")
    dst = os.path.splitext(base)[0] + "_host_%s.json" % h
    if base_path and os.path.abspath(dst) == os.path.abspath(base_path):
        raise ValueError("refusing to overwrite the source project")
    return save_project(P, dst)


def current_bundle():
    """(bundle.json path, [{key, title, bo7map, project}]) of the newest import-maps bundle (v13_test, else v10)"""
    for b in BUNDLE_CANDIDATES:
        if os.path.isfile(b):
            d = load_json(b)
            return b, [p for p in d.get("packs", []) if p.get("project")]
    return None, []


def batch_ready(projects, log=print, on_item=None, runner=None):
    """map_ready.run on every project path, one by one (fixes declined, copies only, never installs).
    on_item(index, row) after each. -> [{key, project, ok, status, step, text, copy}]"""
    if runner is None:
        import map_ready
        runner = map_ready.run
    rows = []
    for i, p in enumerate(projects):
        key = os.path.splitext(os.path.basename(p))[0]
        log("===== batch %d/%d: %s" % (i + 1, len(projects), p))
        last = {"i": None, "st": None, "t": ""}

        def step(si, st, t, last=last):
            if st != "run":
                last.update(i=si, st=st, t=t)
        row = {"key": key, "project": p, "ok": False, "status": "?", "step": "", "text": "", "copy": None}
        if not os.path.isfile(p):
            row.update(status="MISSING", text="project file not found")
        else:
            try:
                r = runner(p, ask=None, log=lambda *a: log("  " + " ".join(map(str, a))), on_step=step)
                row["ok"], row["copy"] = bool(r.get("ok")), r.get("copy")
                bad = next((s for s in r.get("steps", []) if s[1] == "error"), None)
                if row["ok"]:
                    row.update(status="READY", text="built in staging, dry-run test passed")
                elif bad:
                    row.update(status="stopped at %s" % bad[0], step=bad[0], text=bad[2])
                else:
                    row.update(status="stopped", text=last["t"])
            except (Exception, SystemExit) as e:  # noqa: BLE001
                row.update(status="stopped (crash)", text="%s: %s" % (type(e).__name__, e))
        log("  -> %s %s" % (row["status"], row["text"][:160]))
        rows.append(row)
        if on_item:
            on_item(i, row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    n = sp.add_parser("new-harvest")
    n.add_argument("--out", default=None)
    c = sp.add_parser("check")
    c.add_argument("project")
    c.add_argument("--full", action="store_true", help="also the exact BO3 navmesh check (harvest_pack.nav_check)")
    b = sp.add_parser("build")
    b.add_argument("project")
    b.add_argument("--no-compile", action="store_true")
    aa = sp.add_parser("auto-anchor", help="search the probe navmesh for the best anchor (yaw 0/90/180/270)")
    aa.add_argument("project")
    aa.add_argument("--write", action="store_true", help="use the best yaw-0 result: project + harvest_pack anchor file")
    v = sp.add_parser("validate", help="the Validation panel's problem list (12-01)")
    v.add_argument("project")
    st = sp.add_parser("selftest", help="failing walls from kronos/geo_port_dbg/<map>.json (12-01)")
    st.add_argument("project")
    st.add_argument("--text", default=None, help="a pasted self-test summary line instead of the dbg json")
    s = sp.add_parser("switch")
    s.add_argument("what", choices=["on", "off", "status"])
    s.add_argument("--debug", action="store_true")
    a = ap.parse_args()
    if a.cmd == "new-harvest":
        print(save_project(new_project(HARVEST), a.out))
        return 0
    if a.cmd == "check":
        proj = load_project(a.project)
        res = run_checks(proj)
        for lv, t in res["lines"]:
            print("%-4s %s" % (lv.upper(), t))
        if a.full:
            nav = full_nav_check(proj)
            print(json.dumps({k: v for k, v in nav.items() if k != "per_room"}, indent=1)[:3000])
        return 0
    if a.cmd == "auto-anchor":
        proj = load_project(a.project)
        res = auto_anchor(proj)
        if res is None:
            print("no probe navmesh for " + proj["bo7map"])
            return 1
        print("now   %s yaw %s: %.1f%% (start room %.1f%%)" % (res["current_anchor"], proj.get("yaw", 0),
                                                            100 * res["current"]["total"], 100 * res["current"]["start"]))
        for y, r in sorted(res["per_yaw"].items()):
            print("yaw %3d best %s: %.1f%% (start room %.1f%%, %d of %d rooms over half)" % (
                y, r["anchor_bo7"], 100 * r["score"]["total"], 100 * r["score"]["start"], r["score"]["rooms_on"],
                r["score"]["rooms"]))
        if a.write:
            p, out = apply_auto_anchor(proj, res)
            save_project(proj, a.project)
            print("wrote %s and %s (yaw 0: %s, %.1f%%)" % (p, a.project, out["anchor_bo7"], 100 * out["score"]))
        return 0
    if a.cmd == "validate":
        probs = validate(load_project(a.project))
        for pr in probs:
            print("%-4s %-14s %s" % (pr["level"].upper(), pr["kind"], pr["text"]))
        print("%d problem(s): %d bad, %d warn" % (len(probs), sum(p["level"] == "bad" for p in probs),
                                                  sum(p["level"] == "warn" for p in probs)))
        return 1 if any(p["level"] == "bad" for p in probs) else 0
    if a.cmd == "selftest":
        marks, parsed, d = selftest_fail_marks(load_project(a.project), a.text)
        print("dbg json: %s (%s)" % (d["path"], "found" if d["found"] else "missing"))
        print("summary: %s" % (a.text or d["selftest"] or "-"))
        print("parsed: %s" % json.dumps(parsed))
        for wid, lab, pos in marks:
            print("FAIL %s %s" % (wid, pos or ""))
        return 0
    if a.cmd == "build":
        return 0 if build(load_project(a.project), a.no_compile) else 1
    return switch(a.what, a.debug)


if __name__ == "__main__":
    sys.exit(main())
