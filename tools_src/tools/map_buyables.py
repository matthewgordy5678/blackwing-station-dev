r"""map_buyables.py - buyables of a Blackwing Map Maker project: data model, checks and auto placement.
main pc helper MAP MAKER (buyables), 12-01. Offline only: reads data\maps\<key>.json, never starts BO7, never edits the
project file it was given (every write goes to a COPY: <key>_buyables.json next to it, or the --out path).

Kinds (record list in the project, record "kind"):
  wallbuy     buys  "wall-buy"        weapon (BO3 name in "what"), price, pos on a wall face, yaw = facing into the room
  perk        perks (perk id)         owner rule 11-18: every perk on every map (data\perks\perks.json = all perks)
  pap         buys  "pap"             Pack-a-Punch
  box         buys  "mystery box"     Mystery Box spot
  armor       buys  "armor wall"      owner rule 11-17: glowing armor wall buy on every map
  wunderfizz  buys  "wunderfizz"      owner rule 11-17: Der Wunderfizz on every map
  crafting    buys  "crafting table"  owner rule 11-17: crafting table on stock maps
What the BO7 import pack does with each kind at runtime: RUNTIME below (from map_import.machine_rows + the
gp_<key>_ip_machnear / _ip_muse GSC).

API for the GUI (map_maker.pyw wires it later):
  KINDS, RUNTIME, icons()                       kind table, runtime support text, canvas icons
  items(proj)                                   every buyable as one flat dict (key, id, list, index, pos, yaw, ...)
  add_item(proj, kind, pos, ...) / move_item / remove_item / snap_to_wall / fix_rooms   edit the in-memory project
  validate(proj, perks="all") -> [issue]        issue = {level error|warn|info, code, kind, id, text, pos}
  auto_place(project, kinds, dry_run=True, out=None, ...) -> {"proposals", "skipped", "project", "issues", "written"}
  save_copy(proj, out, src=None)                writes a copy, refuses the source file

CLI:  py -3.12 tools\map_buyables.py check  <project.json> [--perks all|map]
      py -3.12 tools\map_buyables.py place  <project.json> [--kinds pap,box,...] [--write] [--out copy.json]
      py -3.12 tools\map_buyables.py icons
"""
import argparse
import copy
import json
import math
import os
import re
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PERKS_JSON = os.path.join(PROTO, "data", "perks", "perks.json")

# key -> record list, record "kind" string, default price, footprint radius, wall-mounted?, max-models flag
KINDS = {
    "wallbuy":    {"list": "buys",  "kind": "wall-buy",       "label": "Wall buy",       "price": 1000, "radius": 16,
                   "on_wall": True,  "z": 56.0},
    "perk":       {"list": "perks", "kind": None,             "label": "Perk machine",   "price": 0,    "radius": 28,
                   "on_wall": False, "z": 0.0},
    "pap":        {"list": "buys",  "kind": "pap",            "label": "Pack-a-Punch",   "price": 5000, "radius": 40,
                   "on_wall": False, "z": 0.0},
    "box":        {"list": "buys",  "kind": "mystery box",    "label": "Mystery Box",    "price": 950,  "radius": 40,
                   "on_wall": False, "z": 0.0},
    "armor":      {"list": "buys",  "kind": "armor wall",     "label": "Armor wall",     "price": 2000, "radius": 20,
                   "on_wall": True,  "z": 56.0},
    "wunderfizz": {"list": "buys",  "kind": "wunderfizz",     "label": "Der Wunderfizz", "price": 1500, "radius": 32,
                   "on_wall": False, "z": 0.0},
    "crafting":   {"list": "buys",  "kind": "crafting table", "label": "Crafting table", "price": 0,    "radius": 40,
                   "on_wall": False, "z": 0.0},
}
# record kind string (any spelling seen in projects) -> key
KIND_OF = {"wall-buy": "wallbuy", "wallbuy": "wallbuy", "mystery box": "box", "box": "box", "pap": "pap",
           "armor wall": "armor", "armor": "armor", "wunderfizz": "wunderfizz", "crafting table": "crafting",
           "crafting": "crafting"}
PRICE_RANGE = {"wallbuy": (250, 10000), "box": (100, 5000), "pap": (500, 20000), "armor": (250, 10000),
               "wunderfizz": (250, 10000), "crafting": (0, 10000), "perk": (0, 0)}
PRICE_USUAL = {"box": 950, "pap": 5000}

# what the BO7 import pack does at runtime (map_import.py machine_rows + gp_<key>_ip_machnear / _ip_muse, 12-01)
USE_RADIUS = 80.0        # machine use point: distance2d < 80 and |dz| < 120; the first row in the list wins
USE_DZ = 120.0
DOOR_RADIUS = 96.0       # door use points are tested first (distance2d < 96): a door this close hides a machine
MACHINE_MODELS = 30      # perk / box / PaP stand-in models per match; wall-buys never get one
RUNTIME = {
    "wallbuy": "YES - use point (hold USE within 80). Gun = bo3_map_to_bo7.weapon_for(what): 6 BO7 stand-ins only "
               "(pistol->sat_pi_timir, shotgun->sat_sh_husky, sniper->sat_sn_caspian, lmg->sat_lm_typhon, "
               "smg->sat_sm_otter, anything else->sat_ar_eagle). Price = record price. No chalk/wall model.",
    "perk": "YES - use point; sends bw_perk_cmd buy|<shop idx> to the Blackwing perk shop, SHOP price (record price "
            "ignored). idx found by the display NAME in zm_blackwing_perks.gsc; an unknown name falls back to "
            "crc32 % 215 = a wrong perk. Stand-in model (sat_zm_large_ammo_crate) while under 30 models.",
    "pap": "YES - use point; pack_a_punch::pap_weapon on the held gun, up to level 3, refund on failure. "
           "Stand-in model sat_storage_steel_drum_rusted_01.",
    "box": "YES - use point; instant random gun from BOX_WEAPONS (12 BO7 guns), no box animation, no teddy/move. "
           "Stand-in model military_loot_crate_01_br.",
    "armor": "NO - machine_rows() skips the kind; stored in the project only.",
    "wunderfizz": "NO - machine_rows() skips the kind; stored in the project only (perk shop menu covers perks).",
    "crafting": "NO - machine_rows() skips the kind; stored in the project only.",
}
ICONS = [  # canvas: same glyph / colour language as map_maker.pyw (buys cyan, perks purple)
    {"kind": "wallbuy", "glyph": "$", "colour": "#22d3ee", "shape": "oval", "label": "Wall buy"},
    {"kind": "perk", "glyph": "P", "colour": "#a78bfa", "shape": "oval", "label": "Perk machine"},
    {"kind": "pap", "glyph": "PaP", "colour": "#f43f5e", "shape": "square", "label": "Pack-a-Punch"},
    {"kind": "box", "glyph": "?", "colour": "#facc15", "shape": "square", "label": "Mystery Box"},
    {"kind": "armor", "glyph": "A", "colour": "#38bdf8", "shape": "oval", "label": "Armor wall"},
    {"kind": "wunderfizz", "glyph": "W", "colour": "#e879f9", "shape": "oval", "label": "Der Wunderfizz"},
    {"kind": "crafting", "glyph": "C", "colour": "#fb923c", "shape": "square", "label": "Crafting table"},
]
# wall-buy picks for auto_place, cheap near the start, dearer behind more doors (BO3 names weapon_for() knows)
WALLBUY_TIERS = [("pistol_burst", 500), ("smg_standard", 1000), ("shotgun_pump", 1000), ("ar_standard", 1200),
                 ("smg_versatile", 1300), ("ar_cqb", 1500), ("sniper_bolt", 1500), ("lmg_light", 1750)]
AUTO_ORDER = ["pap", "crafting", "armor", "wunderfizz", "box", "wallbuy", "perk"]


# ============================================================================================ helpers / lookups
def icons():
    return [dict(i) for i in ICONS]


def load_project(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


_PERKS = None


def all_perks():
    """data\\perks\\perks.json rows (the source of truth for the perk shop), [] when missing"""
    global _PERKS
    if _PERKS is None:
        try:
            with open(PERKS_JSON, encoding="utf-8-sig") as fh:
                _PERKS = json.load(fh).get("perks", [])
        except (OSError, ValueError):
            _PERKS = []
    return _PERKS


def _norm(n):
    return re.sub(r"[^a-z]", "", str(n or "").lower())


def _play():
    try:
        import bo3_map_to_bo7 as B
        return B
    except Exception:  # noqa: BLE001
        return None


def shop_index(perk_rec):
    """(idx, how): the perk shop number the import pack's GSC will send for this record. how = 'name' (display name
    found in the shop), 'id' (only the perk id matches: the GSC would NOT find it), 'crc' (neither: wrong perk)"""
    B = _play()
    nm = perk_rec.get("name") or perk_rec.get("perk") or "perk"
    if B is not None and hasattr(B, "resolve_perk"):
        # 12-01 h2: the SAME lookup the build uses (map_import.machine_rows -> bo3_map_to_bo7.resolve_perk)
        idx, how = B.resolve_perk(nm, perk_rec.get("perk"), warn=lambda t: None)
        return idx, {"name": "name", "id": "id", "village": "village", "stock": "stock"}.get(how, "crc")
    pn = B.perk_names() if B else {}
    n = _norm(nm)
    if n in pn:
        return pn[n], "name"
    pid = str(perk_rec.get("perk") or "")
    for p in all_perks():
        if p.get("id") == pid:
            return int(p["idx"]), "id"
    return zlib.crc32(n.encode()) % 215, "crc"


def weapon_for(what):
    B = _play()
    if not B:
        return None
    return B.weapon_for(str(what or ""))


def _mi():
    try:
        import map_import as MI
        return MI
    except Exception:  # noqa: BLE001
        return None


def _M():
    import map_maker_core as M
    return M


def room_at(proj, x, y):
    return _M().room_at(proj.get("rooms", []), x, y)


def room_by_id(proj):
    return {r["id"]: r for r in proj.get("rooms", [])}


def room_doors(proj):
    """{room id: [door ids to buy from the start]} - map_import._room_doors (0-1 BFS, walls + doors + pads);
    own door graph when map_import cannot be imported"""
    MI = _mi()
    if MI is not None and hasattr(MI, "_room_doors"):
        try:
            return MI._room_doors(proj)
        except Exception:  # noqa: BLE001
            pass
    return _own_room_doors(proj)


def _own_room_doors(proj):
    """fallback: rooms touching (same level, boxes within 8) are joined free, doors by their 'opens' pair"""
    import collections
    rooms = proj.get("rooms", [])
    by = {r["id"]: r for r in rooms}
    edges = {r["id"]: [] for r in rooms}
    for d in proj.get("doors", []):
        o = [x for x in d.get("opens", []) if x in by]
        if len(o) >= 2 and o[0] != o[1]:
            edges[o[0]].append((o[1], d["id"]))
            edges[o[1]].append((o[0], d["id"]))
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            if a.get("level", 0) != b.get("level", 0):
                continue
            A, Bb = a["bounds"], b["bounds"]
            if A["x0"] - 8 <= Bb["x1"] and Bb["x0"] - 8 <= A["x1"] and A["y0"] - 8 <= Bb["y1"] and Bb["y0"] - 8 <= A["y1"]:
                edges[a["id"]].append((b["id"], None))
                edges[b["id"]].append((a["id"], None))
    a3 = proj.get("anchor_bo3") or [0, 0, 0]
    M = _M()
    start = M.room_at(rooms, a3[0], a3[1]) or M.nearest_room(rooms, a3[0], a3[1])
    if not start:
        return {}
    best = {start: []}
    dq = collections.deque([start])
    while dq:
        u = dq.popleft()
        for v, dr in edges[u]:
            need = best[u] + ([dr] if dr and dr not in best[u] else [])
            if v not in best or len(need) < len(best[v]):
                best[v] = need
                (dq.appendleft if len(need) == len(best[u]) else dq.append)(v)
    return best


def door_cost(proj, need):
    price = {d["id"]: int(d.get("price", 0) or 0) for d in proj.get("doors", [])}
    return sum(price.get(d, 0) for d in need)


def _wall_dist(w, x, y):
    c, h = w["center"], w["half"]
    a = -math.radians(float(w.get("yaw", 0) or 0))
    dx, dy = x - c[0], y - c[1]
    lx, ly = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
    return math.hypot(max(abs(lx) - h[0], 0.0), max(abs(ly) - h[1], 0.0))


def _walls_band(walls, x, y, z0, z1, reach):
    """walls whose box comes within `reach` of (x, y) and overlaps heights z0..z1"""
    out = []
    for w in walls:
        c, h = w["center"], w["half"]
        rr = math.hypot(h[0], h[1]) + reach
        if abs(c[0] - x) > rr or abs(c[1] - y) > rr:
            continue
        if len(c) > 2 and len(h) > 2 and (c[2] + h[2] < z0 or c[2] - h[2] > z1):
            continue
        out.append(w)
    return out


def nearest_wall(proj, x, y, z, reach=128.0):
    """(distance, wall) of the closest wall at body height (z+8 .. z+72), (None, None) when none within reach"""
    best = (None, None)
    for w in _walls_band(proj.get("walls", []), x, y, z + 8, z + 72, reach):
        d = _wall_dist(w, x, y)
        if d <= reach and (best[0] is None or d < best[0]):
            best = (d, w)
    return best


# ============================================================================================ data model
def items(proj):
    """every buyable as one flat dict: key (KINDS key), id, list (buys|perks), index, pos, yaw, room, price, what,
    perk, name. Records of an unknown buys kind get key None (shown, never placed)."""
    out = []
    for i, b in enumerate(proj.get("buys", [])):
        out.append({"key": KIND_OF.get(str(b.get("kind", "")).lower()), "id": b.get("id"), "list": "buys",
                    "index": i, "pos": list(b.get("pos", [0, 0, 0])), "yaw": float(b.get("yaw", 0) or 0),
                    "room": b.get("room", ""), "price": b.get("price"), "what": b.get("what", ""), "perk": "",
                    "name": b.get("what", "") or b.get("kind", ""), "rec": b})
    for i, p in enumerate(proj.get("perks", [])):
        out.append({"key": "perk", "id": p.get("id"), "list": "perks", "index": i,
                    "pos": list(p.get("pos", [0, 0, 0])), "yaw": float(p.get("yaw", 0) or 0), "room": p.get("room", ""),
                    "price": p.get("price"), "what": "", "perk": p.get("perk", ""), "name": p.get("name", ""),
                    "rec": p})
    return out


def _next_id(recs, prefix):
    used = {r.get("id") for r in recs}
    n = len(recs) + 1
    while "%s%d" % (prefix, n) in used:
        n += 1
    return "%s%d" % (prefix, n)


def make_record(proj, kind, pos, yaw=0.0, what="", price=None, perk=None, name=None, room=None, extra=None):
    """a new project record for KINDS key `kind` (not added)"""
    if kind not in KINDS:
        raise ValueError("unknown buyable kind %r (one of %s)" % (kind, ", ".join(KINDS)))
    pos = [round(float(v), 1) for v in pos]
    rid = room if room is not None else (_M().nearest_room(proj.get("rooms", []), pos[0], pos[1]) or "")
    if kind == "perk":
        row = perk_row(perk)
        pid = row["id"] if row else re.sub(r"[^a-z0-9]+", "_", str(perk or "perk").lower()).strip("_")
        rec = {"id": _next_id(proj.setdefault("perks", []), "perk"), "perk": pid,
               "name": name or (row["name"] if row else pid), "pos": pos, "yaw": float(yaw), "room": rid}
    else:
        k = KINDS[kind]
        if kind == "wallbuy" and price is None:
            wf = weapon_for(what)
            price = dict(WALLBUY_TIERS).get(what) or (wf[1] if wf else k["price"])
        rec = {"id": _next_id(proj.setdefault("buys", []), "buy"), "kind": k["kind"], "what": what or "",
               "price": int(price if price is not None else k["price"]), "pos": pos, "yaw": float(yaw), "room": rid}
    if extra:
        rec.update(extra)
    return rec


def perk_row(perk):
    """perks.json row for a perk id or display name (any spelling), None when unknown (12-01 h2)"""
    return next((p for p in all_perks() if p.get("id") == perk or _norm(p.get("name")) == _norm(perk)), None)


def perk_display_name(perk):
    """the shop display name for a perk id / name - what make_record writes as "name" (12-01 h2)"""
    row = perk_row(perk)
    return row["name"] if row else str(perk or "")


def fix_perk_names(proj):
    """every perk record whose name is not its shop name gets the shop name from perks.json -> ids changed"""
    changed = []
    for p in proj.get("perks", []):
        nm = p.get("name") or ""
        if nm and _norm(nm) != _norm(p.get("perk")) and shop_index(p)[1] != "crc":
            continue            # a real shop / village name (Thanksgiving names stay)
        row = perk_row(p.get("perk")) or perk_row(nm)
        if row and (p.get("perk") != row["id"] or nm != row["name"]):
            p["perk"], p["name"] = row["id"], row["name"]
            changed.append(p.get("id"))
    return changed


def add_item(proj, kind, pos, yaw=0.0, **kw):
    """adds a new record to the IN-MEMORY project (the GUI saves); returns it"""
    rec = make_record(proj, kind, pos, yaw, **kw)
    proj.setdefault(KINDS[kind]["list"], []).append(rec)
    return rec


def _find(proj, item_id):
    for lst in ("buys", "perks"):
        for r in proj.get(lst, []):
            if r.get("id") == item_id:
                return lst, r
    return None, None


def move_item(proj, item_id, pos=None, yaw=None):
    lst, r = _find(proj, item_id)
    if r is None:
        raise KeyError(item_id)
    if pos is not None:
        r["pos"] = [round(float(v), 1) for v in pos]
        r["room"] = _M().nearest_room(proj.get("rooms", []), r["pos"][0], r["pos"][1]) or ""
    if yaw is not None:
        r["yaw"] = float(yaw)
    return r


def fix_rooms(proj):
    """sets every buyable's room field to the room its spot is in; returns the ids changed"""
    M = _M()
    changed = []
    for it in items(proj):
        rid = M.nearest_room(proj.get("rooms", []), it["pos"][0], it["pos"][1])
        if rid and it["rec"].get("room") != rid:
            it["rec"]["room"] = rid
            changed.append(it["id"])
    return changed


def remove_item(proj, item_id):
    lst, r = _find(proj, item_id)
    if r is None:
        return False
    proj[lst].remove(r)
    return True


SIDE_YAW = {"x1": 90.0, "x0": 270.0, "y0": 0.0, "y1": 180.0}   # the Harvest convention: yaw faces into the room


def snap_to_wall(proj, x, y, kind="wallbuy"):
    """closest edge of the room under (x, y) -> (x, y, z, yaw) placed the way the project places that kind
    (wall-mounted: 1.5 inside the face; floor machines: radius + 8 off the wall); None outside every room"""
    rid = _M().nearest_room(proj.get("rooms", []), x, y)
    r = room_by_id(proj).get(rid)
    if not r:
        return None
    b = r["bounds"]
    k = KINDS.get(kind, KINDS["wallbuy"])
    inset = 1.5 if k["on_wall"] else k["radius"] + 8.0
    cands = {"x0": abs(x - b["x0"]), "x1": abs(b["x1"] - x), "y0": abs(y - b["y0"]), "y1": abs(b["y1"] - y)}
    side = min(cands, key=cands.get)
    px = min(max(x, b["x0"] + inset), b["x1"] - inset)
    py = min(max(y, b["y0"] + inset), b["y1"] - inset)
    if side == "x0":
        px = b["x0"] + inset
    elif side == "x1":
        px = b["x1"] - inset
    elif side == "y0":
        py = b["y0"] + inset
    else:
        py = b["y1"] - inset
    z = float(b.get("floor_z", 0.0)) + k["z"]
    return round(px, 1), round(py, 1), round(z, 1), SIDE_YAW[side]


# ============================================================================================ validation
def _issue(out, level, code, it, text):
    out.append({"level": level, "code": code, "kind": it.get("key") if it else None, "id": it.get("id") if it else None,
                "text": text, "pos": it.get("pos") if it else None})


def required_perks(perks="all"):
    """'all' = every perk in perks.json (owner rule 11-18), 'map' = none required, or a list of perk ids"""
    if perks == "all":
        return [p["id"] for p in all_perks()]
    if perks in (None, "map", "none"):
        return []
    return list(perks)


def missing_perks(proj, perks="all"):
    have = {p.get("perk") for p in proj.get("perks", [])}
    return [p for p in required_perks(perks) if p not in have]


def validate(proj, perks="all", reach=None):
    """-> [issue]; issue = {level: error|warn|info, code, kind, id, text, pos}. error = would break or be unusable
    in game; warn = owner rules / likely mistakes; info = what the runtime will really do."""
    out = []
    rooms = proj.get("rooms", [])
    rb = room_by_id(proj)
    M = _M()
    need = reach if reach is not None else room_doors(proj)
    its = items(proj)
    walls = proj.get("walls", [])
    B = _play()
    ids = [it["id"] for it in its]
    for it in its:
        k, x, y = it["key"], it["pos"][0], it["pos"][1]
        z = it["pos"][2] if len(it["pos"]) > 2 else 0.0
        if ids.count(it["id"]) > 1:
            _issue(out, "error", "dup_id", it, "%s: id used twice" % it["id"])
        if k is None:
            _issue(out, "warn", "unknown_kind", it, "%s: unknown buy kind %r (the import pack skips it)" % (
                it["id"], it["rec"].get("kind")))
            continue
        kd = KINDS[k]
        # --- inside a room (wall faces sit on the room edge: 24 units of slack)
        rid = M.room_at(rooms, x, y)
        if not rid:
            near = M.nearest_room(rooms, x, y)
            nb = rb.get(near, {}).get("bounds") if near else None
            d = math.hypot(max(nb["x0"] - x, 0, x - nb["x1"]), max(nb["y0"] - y, 0, y - nb["y1"])) if nb else 1e9
            if d <= (48.0 if kd["on_wall"] else 24.0):     # wall faces may sit in the wall's thickness
                rid = near
            else:
                _issue(out, "error", "outside", it, "%s (%s): outside every room (%.0f from %s)" % (
                    it["id"], kd["label"], d, near))
                continue
        if it["room"] and it["room"] != rid and rid in rb and it["room"] in rb:
            if not M.room_at([rb[it["room"]]], x, y):
                _issue(out, "info", "room_field", it, "%s: room field says %s, the spot is in %s (fix_rooms())" % (
                    it["id"], it["room"], rid))
        r = rb.get(rid)
        if r:
            fz, cz = float(r["bounds"].get("floor_z", 0)), float(r["bounds"].get("ceiling_z", 1e9))
            if z < fz - 24 or z > cz:
                _issue(out, "warn", "height", it, "%s: height %.0f is off room %s's floor %.0f..ceiling %.0f" % (
                    it["id"], z, rid, fz, cz))
        # --- reachable from the start
        if need:
            if rid not in need:
                _issue(out, "error", "unreachable", it, "%s (%s): room %s cannot be reached from the start" % (
                    it["id"], kd["label"], rid))
            elif need[rid]:
                _issue(out, "info", "behind_doors", it, "%s: behind %d door(s) = %d Essence (%s)" % (
                    it["id"], len(need[rid]), door_cost(proj, need[rid]), ", ".join(need[rid])))
        # --- walls
        if kd["on_wall"]:
            d, _w = nearest_wall(proj, x, y, z - kd["z"], reach=96.0)
            if d is None or d > 40.0:
                # imported maps often close a room with its box edge only: accept a spot on the room edge
                bnd = rb[rid]["bounds"] if rid in rb else None
                edge = min(abs(x - bnd["x0"]), abs(x - bnd["x1"]), abs(y - bnd["y0"]), abs(y - bnd["y1"])) if bnd else 1e9
                if edge > 24.0:
                    _issue(out, "warn", "not_on_wall", it, "%s (%s): no wall within 40 (nearest %s); it floats" % (
                        it["id"], kd["label"], "none" if d is None else "%.0f" % d))
        else:
            for w in _walls_band(walls, x, y, z + 8, z + 72, kd["radius"]):
                if w.get("kind") == "clip" and math.hypot(w["center"][0] - x, w["center"][1] - y) < 16.0:
                    continue                   # the machine's own collision clip
                dd = _wall_dist(w, x, y)
                if dd <= 1.0:
                    _issue(out, "error", "in_wall", it, "%s (%s): stands inside wall %s" % (it["id"], kd["label"],
                                                                                           w.get("id")))
                    break
        # --- price
        lo, hi = PRICE_RANGE.get(k, (0, 100000))
        pr = it["price"]
        if k == "perk":
            if pr not in (None, 0, ""):
                _issue(out, "info", "perk_price", it, "%s: price %s is ignored, the perk shop charges its own" % (
                    it["id"], pr))
        else:
            try:
                pr = int(pr)
            except (TypeError, ValueError):
                _issue(out, "error", "price", it, "%s: price %r is not a whole number" % (it["id"], pr))
                pr = None
            if pr is not None:
                if not lo <= pr <= hi:
                    _issue(out, "error", "price", it, "%s (%s): price %d outside %d..%d" % (it["id"], kd["label"],
                                                                                          pr, lo, hi))
                elif pr % 10:
                    _issue(out, "warn", "price", it, "%s: price %d is not a round number" % (it["id"], pr))
                elif k in PRICE_USUAL and pr != PRICE_USUAL[k]:
                    _issue(out, "info", "price", it, "%s: %s price %d (usual %d)" % (it["id"], kd["label"], pr,
                                                                                    PRICE_USUAL[k]))
        # --- runtime resolution
        if k == "wallbuy":
            if not str(it["what"]).strip():
                _issue(out, "error", "no_weapon", it, "%s: wall buy without a weapon" % it["id"])
            elif B is not None and not B.weapon_for(str(it["what"])):
                _issue(out, "error", "weapon", it, "%s: weapon %r has no BO7 stand-in (machine_rows would fail)" % (
                    it["id"], it["what"]))
        elif k == "perk":
            idx, how = shop_index(it["rec"])
            ok = {p["id"] for p in all_perks()}
            if all_perks() and it["perk"] not in ok:
                _issue(out, "error", "perk_unknown", it, "%s: perk id %r is not in perks.json" % (it["id"], it["perk"]))
            if how == "id":
                _issue(out, "info", "perk_name", it, "%s: name %r is not the shop name of %s; the build finds it by its "
                                                     "id (shop #%d) - Fix sets the shop name" % (
                    it["id"], it["name"], it["perk"], idx))
            elif how == "crc":
                _issue(out, "error", "perk_name", it, "%s: %r is not a shop perk; the GSC buys shop #%d (crc)" % (
                    it["id"], it["name"], idx))
        elif KINDS[k]["list"] == "buys" and k in ("armor", "wunderfizz", "crafting"):
            _issue(out, "info", "no_runtime", it, "%s: %s is stored only; the BO7 import pack has no runtime for it "
                                                  "yet" % (it["id"], kd["label"]))
    # --- overlaps and use-point shadowing (pairs)
    floor = [it for it in its if it["key"] and not KINDS[it["key"]]["on_wall"]]
    for i, a in enumerate(its):
        if not a["key"]:
            continue
        for b in its[i + 1:]:
            if not b["key"]:
                continue
            d = math.hypot(a["pos"][0] - b["pos"][0], a["pos"][1] - b["pos"][1])
            dz = abs((a["pos"][2] if len(a["pos"]) > 2 else 0) - (b["pos"][2] if len(b["pos"]) > 2 else 0))
            if dz >= USE_DZ:
                continue
            if a in floor and b in floor and d < KINDS[a["key"]]["radius"] + KINDS[b["key"]]["radius"]:
                _issue(out, "error", "overlap", a, "%s and %s overlap (%.0f apart)" % (a["id"], b["id"], d))
            elif d < 24.0:
                _issue(out, "error", "overlap", a, "%s and %s sit on one spot (%.0f apart)" % (a["id"], b["id"], d))
            elif d < USE_RADIUS:
                _issue(out, "warn", "use_shadow", a, "%s and %s are %.0f apart: both use points answer within 80, the "
                                                     "GSC takes the first row (perks before buys)" % (a["id"], b["id"], d))
    for it in its:
        if not it["key"]:
            continue
        for dr in proj.get("doors", []):
            c = dr.get("trigger", {}).get("center")
            if c and math.hypot(it["pos"][0] - c[0], it["pos"][1] - c[1]) < DOOR_RADIUS and \
                    abs((it["pos"][2] if len(it["pos"]) > 2 else 0) - c[2]) < USE_DZ:
                _issue(out, "warn", "door_shadow", it, "%s is within 96 of door %s: until the door is bought its use "
                                                       "point hides this one" % (it["id"], dr["id"]))
    # --- map-wide rules
    cnt = {k: sum(1 for it in its if it["key"] == k) for k in KINDS}
    if cnt["pap"] == 0:
        _issue(out, "error", "need_pap", None, "no Pack-a-Punch on the map")
    elif cnt["pap"] > 1:
        _issue(out, "info", "many_pap", None, "%d Pack-a-Punch machines" % cnt["pap"])
    if cnt["box"] == 0:
        _issue(out, "error", "need_box", None, "no Mystery Box spot on the map")
    if cnt["wallbuy"] == 0:
        _issue(out, "warn", "need_wallbuy", None, "no wall buys")
    for k in ("armor", "wunderfizz"):
        if cnt[k] == 0:
            _issue(out, "warn", "need_" + k, None, "owner rule 11-17: %s on every map (none placed)" % KINDS[k]["label"])
    if cnt["crafting"] == 0:
        _issue(out, "info", "need_crafting", None, "no crafting table (owner rule 11-17: required on stock maps)")
    seen = {}
    for p in proj.get("perks", []):
        seen.setdefault(p.get("perk"), []).append(p.get("id"))
    for pid, lst in seen.items():
        if len(lst) > 1:
            _issue(out, "warn", "perk_twice", {"key": "perk", "id": lst[1], "pos": None},
                   "perk %s has %d machines (%s)" % (pid, len(lst), ", ".join(lst)))
    miss = missing_perks(proj, perks)
    if miss:
        _issue(out, "warn", "perks_missing", None, "owner rule 11-18 (every perk on every map): %d of %d perks have no "
                                                   "machine (the F7 perk shop still sells them): %s%s" % (
            len(miss), len(required_perks(perks)), ", ".join(miss[:12]), " ..." if len(miss) > 12 else ""))
    models = sum(1 for it in its if it["key"] in ("perk", "box", "pap"))
    if models > MACHINE_MODELS:
        _issue(out, "info", "model_cap", None, "%d perk/box/PaP machines; only the first %d get a stand-in model, the "
                                               "rest are invisible use points" % (models, MACHINE_MODELS))
    return out


def summary(issues):
    c = {"error": 0, "warn": 0, "info": 0}
    for i in issues:
        c[i["level"]] = c.get(i["level"], 0) + 1
    return c


# ============================================================================================ auto placement
def _areas(proj, need, min_side=160.0):
    """reachable rooms grouped by zone (imported maps cut one zone into many cells) -> [area dict] sorted by door cost"""
    groups = {}
    for r in proj.get("rooms", []):
        if r["id"] not in need:
            continue
        b = r["bounds"]
        if b["x1"] - b["x0"] < min_side or b["y1"] - b["y0"] < min_side:
            continue
        g = r.get("zone") or r["id"]
        groups.setdefault(g, []).append(r)
    out = []
    for g, rs in groups.items():
        cost = min(door_cost(proj, need[r["id"]]) for r in rs)
        area = sum((r["bounds"]["x1"] - r["bounds"]["x0"]) * (r["bounds"]["y1"] - r["bounds"]["y0"]) for r in rs)
        out.append({"zone": g, "rooms": sorted(rs, key=lambda r: -(r["bounds"]["x1"] - r["bounds"]["x0"]) *
                                               (r["bounds"]["y1"] - r["bounds"]["y0"])),
                    "cost": cost, "area": area})
    out.sort(key=lambda a: (a["cost"], -a["area"], a["zone"]))
    return out


def _candidates(proj, room, kind, taken, step=64.0, reach=None):
    """spots along the room's edges for `kind`, best first: (score, x, y, z, yaw)"""
    k = KINDS[kind]
    b = room["bounds"]
    fz = float(b.get("floor_z", 0.0))
    inset = 1.5 if k["on_wall"] else k["radius"] + 8.0
    rooms = proj.get("rooms", [])
    M = _M()
    doors = [d["trigger"]["center"] for d in proj.get("doors", []) if d.get("trigger")]
    pads = [p[e] for p in proj.get("pads", []) for e in ("a", "b") if p.get(e)]
    spawns = [s["pos"] for s in proj.get("player_spawns", [])]
    out = []
    for side in ("x0", "x1", "y0", "y1"):
        along = ("y0", "y1") if side[0] == "x" else ("x0", "x1")
        lo, hi = b[along[0]] + 64.0, b[along[1]] - 64.0
        if hi < lo:
            continue
        n = max(1, int((hi - lo) // step))
        for j in range(n + 1):
            t = lo + (hi - lo) * j / n
            fixed = b[side] + (inset if side.endswith("0") else -inset)
            x, y = (fixed, t) if side[0] == "x" else (t, fixed)
            here = M.room_at(rooms, x, y)
            if here is None or (reach is not None and here not in reach):
                continue                       # overlapping cells: the spot must be in a reachable room
            z = fz + k["z"]
            if any(math.hypot(x - p[0], y - p[1]) < 120.0 and abs(z - p[2]) < USE_DZ for p in taken):
                continue
            if any(math.hypot(x - c[0], y - c[1]) < DOOR_RADIUS + 48 for c in doors):
                continue
            if any(math.hypot(x - c[0], y - c[1]) < 96 for c in pads) or \
                    any(math.hypot(x - c[0], y - c[1]) < 72 for c in spawns):
                continue
            body = _walls_band(proj.get("walls", []), x, y, fz + 8, fz + 72, k["radius"] + 64)
            dmin = min((_wall_dist(w, x, y) for w in body), default=None)
            if not k["on_wall"] and dmin is not None and dmin < 4.0:
                continue                       # inside / touching a wall
            backed = dmin is not None and dmin <= (40.0 if k["on_wall"] else k["radius"] + 48)
            mid = 1.0 - abs((t - (lo + hi) / 2.0) / max((hi - lo) / 2.0, 1.0))
            score = (2.0 if backed else 0.0) + mid
            out.append((score, round(x, 1), round(y, 1), round(z, 1), SIDE_YAW[side]))
    out.sort(key=lambda c: -c[0])
    return out


def _pick_areas(kind, areas, n, used_zone_kinds):
    """area order for a kind: PaP deepest, crafting at the start, armor first paid area, Wunderfizz middle,
    box / wall-buys / perks spread from the start outwards"""
    if not areas:
        return []
    if kind == "pap":
        return sorted(areas, key=lambda a: (-a["cost"], -a["area"]))
    if kind == "crafting":
        return list(areas)
    if kind == "armor":
        paid = [a for a in areas if a["cost"] > 0]
        return paid + [a for a in areas if a["cost"] == 0]
    if kind == "wunderfizz":
        mid = len(areas) // 2
        return sorted(areas, key=lambda a: abs(areas.index(a) - mid))
    if kind == "box":
        if n <= 1:
            return list(areas)
        idx = sorted({round(i * (len(areas) - 1) / max(n - 1, 1)) for i in range(n)})
        order = [areas[i] for i in idx] + [a for i, a in enumerate(areas) if i not in idx]
        return sorted(order, key=lambda a: used_zone_kinds.get((a["zone"], "box"), 0))   # stable: spread first
    # wallbuy / perk: areas without one of this kind first, then the fewest machines
    return sorted(areas, key=lambda a: (used_zone_kinds.get((a["zone"], kind), 0),
                                        sum(v for (z, _k), v in used_zone_kinds.items() if z == a["zone"]), a["cost"]))


def auto_place(project, kinds=None, dry_run=True, out=None, counts=None, perks="all", perk_limit=12,
               wallbuy_limit=8):
    """propose spots for the buyables a map is missing.
    project: dict or project .json path. kinds: KINDS keys (default all, in AUTO_ORDER). counts: {kind: how many to
    ADD} (default: pap/crafting/armor/wunderfizz 1 if none, box up to 3 in all, one wall-buy per zone without one
    (max wallbuy_limit), missing perks (max perk_limit)). dry_run=True writes nothing; otherwise the copy goes to `out`
    (default <key>_buyables.json next to the source) - never to the source file.
    -> {"proposals": [record + why], "skipped": [(kind, reason)], "project": copy with the proposals,
        "issues": validate(copy), "written": path or None}"""
    src = None
    if isinstance(project, str):
        src = os.path.abspath(project)
        proj = load_project(project)
    else:
        proj = copy.deepcopy(project)
    kinds = [k for k in AUTO_ORDER if k in (kinds or AUTO_ORDER)]
    bad = [k for k in (kinds or []) if k not in KINDS]
    if bad:
        raise ValueError("unknown kinds: %s" % bad)
    need = room_doors(proj)
    areas = _areas(proj, need)
    if not areas:
        areas = _areas(proj, need, min_side=64.0)
    its = items(proj)
    cnt = {k: sum(1 for it in its if it["key"] == k) for k in KINDS}
    taken = [it["pos"] if len(it["pos"]) > 2 else it["pos"] + [0.0] for it in its]
    zone_of = {}
    for a in areas:
        for r in a["rooms"]:
            zone_of[r["id"]] = a["zone"]
    used = {}
    for it in its:
        rid = room_at(proj, it["pos"][0], it["pos"][1]) or it["room"]
        z = zone_of.get(rid)
        if z and it["key"]:
            used[(z, it["key"])] = used.get((z, it["key"]), 0) + 1
    want = {"pap": 0 if cnt["pap"] else 1, "crafting": 0 if cnt["crafting"] else 1,
            "armor": 0 if cnt["armor"] else 1, "wunderfizz": 0 if cnt["wunderfizz"] else 1,
            "box": max(0, min(3, len(areas)) - cnt["box"]),
            "wallbuy": min(wallbuy_limit, sum(1 for a in areas if not used.get((a["zone"], "wallbuy")))),
            "perk": min(perk_limit, len(missing_perks(proj, perks)))}
    want.update(counts or {})
    proposals, skipped = [], []
    perk_queue = missing_perks(proj, perks)
    have_w = [str(b.get("what")) for b in proj.get("buys", []) if KIND_OF.get(str(b.get("kind"))) == "wallbuy"]
    for kind in kinds:
        n = int(want.get(kind, 0))
        if n <= 0:
            continue
        placed = 0
        for _round in range(n):
            if placed >= n:
                break
            order = _pick_areas(kind, areas, n, used)
            spot = None
            for a in order:
                for r in a["rooms"]:
                    c = _candidates(proj, r, kind, taken, reach=need)
                    if c:
                        spot = (a, r, c[0])
                        break
                if spot:
                    break
            if not spot:
                skipped.append((kind, "no free wall-side spot left in a reachable room"))
                break
            a, r, (_s, x, y, z, yaw) = spot
            extra = {"proposed": True, "why": "auto_place %s: zone %s, %d Essence of doors from the start" % (
                time.strftime("%m-%d %H:%M"), a["zone"], a["cost"])}
            if kind == "perk":
                if not perk_queue:
                    break
                pid = perk_queue.pop(0)
                rec = make_record(proj, "perk", [x, y, z], yaw, perk=pid, room=r["id"], extra=extra)
            elif kind == "wallbuy":
                tier = min(len(WALLBUY_TIERS) - 1, sorted({x["cost"] for x in areas}).index(a["cost"]))
                pool = WALLBUY_TIERS[tier:] + WALLBUY_TIERS[:tier]
                what, price = min(pool, key=lambda wp: have_w.count(wp[0]))   # least used, tier order on ties
                have_w.append(what)
                rec = make_record(proj, "wallbuy", [x, y, z], yaw, what=what, price=price, room=r["id"], extra=extra)
            else:
                rec = make_record(proj, kind, [x, y, z], yaw, room=r["id"], extra=extra)
            proj.setdefault(KINDS[kind]["list"], []).append(rec)
            proposals.append(dict(rec, key=kind))
            taken.append([x, y, z])
            used[(a["zone"], kind)] = used.get((a["zone"], kind), 0) + 1
            placed += 1
        if placed < n and not any(s[0] == kind for s in skipped):
            skipped.append((kind, "placed %d of %d" % (placed, n)))
    written = None
    if not dry_run:
        if out is None:
            if not src:
                raise ValueError("out= is needed when the project was given as a dict")
            out = os.path.join(os.path.dirname(src), "%s_buyables.json" % os.path.splitext(os.path.basename(src))[0])
        proj.setdefault("log", []).append("%s map_buyables.auto_place: %d proposals (%s)" % (
            time.strftime("%Y-%m-%d %H:%M"), len(proposals), ", ".join(sorted({p["key"] for p in proposals}))))
        written = save_copy(proj, out, src=src)
    return {"proposals": proposals, "skipped": skipped, "project": proj, "issues": validate(proj, perks, reach=need),
            "written": written}


def save_copy(proj, out, src=None):
    """writes the project to `out` (a COPY); refuses the source file and any file the project's own name owns"""
    outp = os.path.abspath(out)
    guard = [os.path.abspath(src)] if src else []
    if proj.get("map"):
        guard.append(os.path.abspath(os.path.join(PROTO, "data", "maps", proj["map"] + ".json")))
    if any(os.path.normcase(outp) == os.path.normcase(g) for g in guard):
        raise ValueError("refusing to overwrite the source project %s; give another out path" % outp)
    os.makedirs(os.path.dirname(outp) or ".", exist_ok=True)
    tmp = outp + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(proj, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, outp)
    return outp


# ============================================================================================ CLI
def _print_issues(issues, show_info=False):
    for i in issues:
        if i["level"] == "info" and not show_info:
            continue
        print("%-5s %-14s %s" % (i["level"].upper(), i["code"], i["text"]))
    print("summary:", summary(issues))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Map Maker buyables: check / auto place (writes copies only)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("check")
    c.add_argument("project")
    c.add_argument("--perks", default="all", help="all | map")
    c.add_argument("--info", action="store_true")
    p = sp.add_parser("place")
    p.add_argument("project")
    p.add_argument("--kinds", default=",".join(AUTO_ORDER))
    p.add_argument("--perks", default="all")
    p.add_argument("--perk-limit", type=int, default=12)
    p.add_argument("--write", action="store_true", help="write the copy (default: dry run)")
    p.add_argument("--out")
    sp.add_parser("icons")
    sp.add_parser("runtime")
    a = ap.parse_args(argv)
    if a.cmd == "icons":
        print(json.dumps(icons(), indent=1))
    elif a.cmd == "runtime":
        for k, v in RUNTIME.items():
            print("%-11s %s" % (k, v))
    elif a.cmd == "check":
        _print_issues(validate(load_project(a.project), a.perks), a.info)
    else:
        res = auto_place(a.project, [k.strip() for k in a.kinds.split(",") if k.strip()], dry_run=not a.write,
                         out=a.out, perks=a.perks, perk_limit=a.perk_limit)
        for pr in res["proposals"]:
            print("PROPOSE %-10s %-7s %-22s room %-14s pos %s yaw %g" % (
                pr["key"], pr["id"], pr.get("what") or pr.get("perk") or "", pr["room"], pr["pos"], pr["yaw"]))
        for k, why in res["skipped"]:
            print("SKIP    %-10s %s" % (k, why))
        _print_issues(res["issues"])
        print("written:", res["written"] or "(dry run)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
