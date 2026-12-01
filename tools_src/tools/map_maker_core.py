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
    return {"lines": L, "room_tiles": room_tiles, "free": free, "reach": reach,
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
    if a.cmd == "build":
        return 0 if build(load_project(a.project), a.no_compile) else 1
    return switch(a.what, a.debug)


if __name__ == "__main__":
    sys.exit(main())
