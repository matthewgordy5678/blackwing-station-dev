r"""studio_2d3d_core.py - the no-window half of BLACKWING 2D/3D STUDIO (tools\studio_2d3d.pyw), 12-01.

One window for the older CoDs (World at War T4, Black Ops 1 T5), Black Ops III and BO7 (Kronos), in two parts:

MAP DESIGNER  a 2D top-down editor next to a live 3D view. It does NOT have its own map format or exporters: every
              edit goes through tools\map_maker_core.py (add_room, add_edge_door, add_spawn, wall_boxes_from_line +
              add_wall, delete_obj, move_obj ...) and tools\map_buyables.py (box, perks, wall-buys, PaP, armor,
              Wunderfizz), so a project saved here opens in the Map Maker and back (same data\maps\<key>.json).
              Export = the Map Maker's own targets: BO3 (export_to_bo3 via map_maker_core.build_bo3), WaW / BO1
              (export_to_oldcod via map_maker_core.build_oldcod). BO7 = the look-alike path: lookalike.plan() preview
              here, Build / Test in the Map Maker (nothing is built into kronos\mods from this tool).
              3D view = tools\map_preview3d.py's scene + projector (pure Tk canvas; no OpenGL lib is installed).
ASSET PART    2D: icons / HUD pictures / textures / faces / loading screens / lobby cards: draw (our own vector
              symbols: perk_badges_v2.badge, make_augment_icons.emblem), import, resize to the target's limits, preview,
              write to the asset library (asset_hub_core.import_asset) or, for BO7, stage a PNG under the mod's
              images\ name (optional install into kronos\mods\<mod>\images only when BO7 is closed, with a backup).
              3D: hub-library models (asset_hub_core.library) viewed with model_viewer_core, checked against the
              target limits (asset_hub_core.TARGETS + data\<game>_export\model_map.json for WaW / BO1), simplified
              (Blender headless decimate when installed, else model_convert.simplify through import_asset's budget
              fit) and re-exported through asset_hub_core.import_asset. BO7 cannot load new models: its 3D part is
              the Asset Hub's BO7 model browser (asset_hub_bo7: pick BO7's own models for look-alikes).

CLI (headless):
    py -3.12 tools\studio_2d3d_core.py info
    py -3.12 tools\studio_2d3d_core.py check-model <library entry dir> --target waw
    py -3.12 tools\studio_2d3d_core.py image <in.png> --target bo7 --preset face --name bw_face_test --stage
"""
import argparse
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LOCK_OWNER = "claude-studio-2d3d"
TARGETS = ("bo3", "waw", "bo1", "cod4", "cod2", "bo7")
TARGET_LABEL = {"bo3": "BO3 (Black Ops III)", "waw": "WaW (World at War, T4)", "bo1": "BO1 (Black Ops, T5)",
                "cod4": "CoD4 (Modern Warfare, IW3)", "cod2": "CoD2 (IW2)", "bo7": "BO7 (Kronos)"}
STAGING = os.environ.get("BW_STUDIO_STAGING") or r"D:\zm_bo7_staging\studio_2d3d"
UNIT_M = 0.0254          # one CoD unit = one inch


def norm_target(t):
    t = (t or "").strip().lower().replace(" ", "")
    t = {"blackops3": "bo3", "t7": "bo3", "worldatwar": "waw", "t4": "waw", "blackops1": "bo1", "t5": "bo1",
         "blackops": "bo1", "iw3": "cod4", "cod4mw": "cod4", "iw2": "cod2",
         "blackops7": "bo7", "kronos": "bo7"}.get(t, t)
    if t not in TARGETS:
        raise ValueError("target must be one of %s, not %r" % ("/".join(TARGETS), t))
    return t


def _mm():
    import map_maker_core as MM
    return MM


def _mb():
    import map_buyables as MB
    return MB


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


# ===================================================================================================== MAP DESIGNER
TOOLS = ("select", "room", "wall", "door", "player", "zombie", "box", "perk", "wallbuy", "pap", "armor", "wunderfizz",
         "trap", "measure", "erase")
TOOL_LABEL = {"select": "Select / move", "room": "Room (drag)", "wall": "Wall (drag a line)",
              "door": "Door (click a shared edge)", "player": "Player spawn", "zombie": "Zombie riser",
              "box": "Mystery Box", "perk": "Perk machine", "wallbuy": "Wall-buy", "pap": "Pack-a-Punch",
              "armor": "Armor wall", "wunderfizz": "Wunderfizz", "trap": "Trap (placeholder)",
              "measure": "Measure (drag)", "erase": "Erase (click)"}
BUY_TOOLS = ("box", "perk", "wallbuy", "pap", "armor", "wunderfizz")
# layer -> project list(s) it shows; "traps" is the Studio's own placeholder list (exporters ignore unknown keys)
LAYERS = {"rooms": ("rooms",), "walls": ("walls",), "doors": ("doors",), "spawns": ("player_spawns", "zombie_spawns"),
          "buyables": ("buys", "perks"), "props": ("props",), "traps": ("traps",), "grid": ()}
TRAP_NOTE = ("placeholder: kept in the project as 'traps' (the Map Maker and the exporters ignore it); build the real "
             "trap in Radiant / the Trap tools")


def new_map(title, target="bo3", bo7map="zm_sat_firefly", key=None):
    """a blank, drawable Map Maker project (map_maker_core.new_blank_project) + the Studio's target note"""
    proj = _mm().new_blank_project(title, bo7map=bo7map, key=key)
    proj["studio"] = {"target": norm_target(target), "made_by": "Blackwing 2D/3D Studio", "made": stamp()}
    proj.setdefault("traps", [])
    proj["import"]["source"] = "drawn in the 2D/3D Studio"
    return proj


def load_map(path):
    proj = _mm().load_project(path)
    proj.setdefault("traps", [])
    proj.setdefault("pads", [])
    return proj


def save_map(proj, path=None):
    """map_maker_core.save_project under an edit lock (the Map Maker may have the same file open)"""
    MM = _mm()
    path = path or os.path.join(MM.MAPS_DIR, proj["map"] + ".json")
    try:
        import edit_lock as EL
        if not EL.acquire(path, LOCK_OWNER, ttl=120, wait=5, note="Studio 2D/3D save"):
            info = EL.who_has(path) or {}
            raise RuntimeError("%s is locked by %s" % (os.path.basename(path), info.get("owner")))
        try:
            return MM.save_project(proj, path)
        finally:
            EL.release(path, LOCK_OWNER)
    except ImportError:
        return MM.save_project(proj, path)


def target_of(proj):
    return ((proj.get("studio") or {}).get("target")) or "bo3"


def snap(v, grid):
    return _mm().snap_grid(v, grid)


def measure(a, b):
    """CoD units (inches) between two points -> dict (dx, dy, dist, metres, feet)"""
    dx, dy = float(b[0]) - float(a[0]), float(b[1]) - float(a[1])
    d = math.hypot(dx, dy)
    return {"dx": dx, "dy": dy, "dist": d, "metres": d * UNIT_M, "feet": d / 12.0,
            "text": "%d units (%.2f m, %.1f ft)  dx %d dy %d" % (round(d), d * UNIT_M, d / 12.0, round(dx), round(dy))}


def apply_tool(proj, tool, a, b=None, grid=32.0, level=0, **kw):
    """one edit with the tool on the 2D map. a = press point, b = release point (drag tools). -> (layer, record or
    list, message). Raises ValueError with a readable message when the click does not fit (no room, no edge...)."""
    MM = _mm()
    if tool == "room":
        if b is None:
            raise ValueError("drag a rectangle to draw a room")
        rect = (snap(a[0], grid), snap(a[1], grid), snap(b[0], grid), snap(b[1], grid))
        room, added, cut = MM.add_room(proj, rect, level=level, auto_walls=kw.get("auto_walls", True),
                                       name=kw.get("name"))
        return "rooms", room, "room %s: %dx%d units, %d walls added, %d cut" % (
            room["id"], abs(rect[2] - rect[0]), abs(rect[3] - rect[1]), len(added), cut)
    if tool == "wall":
        if b is None:
            raise ValueError("drag a line to draw a wall")
        boxes = MM.wall_boxes_from_line(a[0], a[1], b[0], b[1], thick=float(kw.get("thick", 16.0)), snap=grid)
        if not boxes:
            raise ValueError("wall too short")
        out = [MM.add_wall(proj, cx, cy, hx, hy, height=float(kw.get("height", MM.CAP))) for cx, cy, hx, hy in boxes]
        return "walls", out, "%d wall box(es)" % len(out)
    if tool == "door":
        d = MM.add_edge_door(proj, a[0], a[1], width=float(kw.get("width", MM.DOOR_WIDTH)), level=level,
                             price=kw.get("price"))
        if kw.get("zone"):
            d["zone_b"] = kw["zone"]
        return "doors", d, "door %s, price %d, opens %s" % (d["id"], d["price"], "+".join(d.get("opens", [])))
    if tool in ("player", "zombie"):
        layer, o = MM.add_spawn(proj, tool, a[0], a[1], level=level, grid=grid)
        return layer, o, "%s %s in %s" % (layer[:-1].replace("_", " "), o["id"], o.get("room"))
    if tool in BUY_TOOLS:
        MB = _mb()
        rid, x, y, fz = MM.place_spot(proj, a[0], a[1], level, grid=grid)
        extra = {}
        if tool == "perk":
            extra["perk"] = kw.get("perk") or "juggernog"
        if tool == "wallbuy" and kw.get("what"):
            extra["what"] = kw["what"]
        if kw.get("price") is not None and tool != "perk":
            extra["price"] = int(kw["price"])
        rec = MB.add_item(proj, tool, (x, y, fz + MB.KINDS[tool]["z"]), float(kw.get("yaw", 0.0)), room=rid or "",
                          **extra)
        return MB.KINDS[tool]["list"], rec, "%s %s in %s" % (MB.KINDS[tool]["label"], rec["id"], rid)
    if tool == "trap":
        rid, x, y, fz = MM.place_spot(proj, a[0], a[1], level, grid=grid)
        traps = proj.setdefault("traps", [])
        used = {t.get("id") for t in traps}
        n = len(traps) + 1
        while "trap%d" % n in used:
            n += 1
        t = {"id": "trap%d" % n, "kind": kw.get("kind", "electric"), "price": int(kw.get("price") or 1000),
             "pos": [round(x, 1), round(y, 1), round(fz, 1)], "room": rid or "", "note": TRAP_NOTE}
        traps.append(t)
        return "traps", t, "trap %s (placeholder)" % t["id"]
    if tool == "measure":
        if b is None:
            raise ValueError("drag to measure")
        return None, measure(a, b), measure(a, b)["text"]
    if tool == "erase":
        hit = pick(proj, a[0], a[1], tol=float(kw.get("tol", 24.0)))
        if not hit:
            raise ValueError("nothing here to erase")
        delete(proj, *hit)
        return hit[0], hit[1], "deleted %s %s" % (hit[0], hit[1].get("id"))
    raise ValueError("unknown tool %r" % tool)


def _pos2(o):
    if "pos" in o:
        return o["pos"][0], o["pos"][1]
    if "trigger" in o:
        return o["trigger"]["center"][0], o["trigger"]["center"][1]
    if "center" in o:
        return o["center"][0], o["center"][1]
    return None


def pick(proj, x, y, tol=24.0, layers=None):
    """the object under (x, y): points first (spawns, buyables, traps, props), then doors, walls, rooms -> (layer, obj)"""
    vis = layers or LAYERS
    best = None
    for lay in ("player_spawns", "zombie_spawns", "buys", "perks", "traps", "props"):
        if not any(lay in LAYERS[k] for k in vis if k in LAYERS):
            continue
        for o in proj.get(lay, []) or []:
            p = _pos2(o)
            if p is None:
                continue
            d = math.hypot(p[0] - x, p[1] - y)
            if d <= tol and (best is None or d < best[0]):
                best = (d, lay, o)
    if best:
        return best[1], best[2]
    for lay in ("doors", "walls"):
        for o in proj.get(lay, []) or []:
            c, h = (o["trigger"]["center"], o["trigger"]["half"]) if lay == "doors" else (o["center"], o["half"])
            if abs(c[0] - x) <= h[0] + 4 and abs(c[1] - y) <= h[1] + 4:
                return lay, o
    rid = _mm().room_at(proj.get("rooms", []), x, y)
    if rid:
        return "rooms", _mm().room_by_id(proj, rid)
    return None


def delete(proj, layer, obj):
    if layer == "traps":
        proj["traps"].remove(obj)
        return
    if layer == "rooms":
        # a room takes its own auto walls with it (Map Maker draws them per room)
        proj["walls"] = [w for w in proj["walls"] if w.get("auto_room") != obj["id"]]
    _mm().delete_obj(proj, layer, obj)


def move(proj, layer, obj, dx, dy):
    if layer == "traps":
        obj["pos"][0] += dx
        obj["pos"][1] += dy
        return
    _mm().move_obj(proj, layer, obj, dx, dy)


def set_door(proj, door, price=None, zone=None, width=None):
    """door properties: price, the zone it opens (zone_b), width (re-laid on its edge by map_maker_core.resize_door)"""
    if price is not None:
        door["price"] = int(price)
    if zone is not None:
        door["zone_b"] = str(zone)
    if width is not None:
        _mm().resize_door(proj, door, float(width))
    return door


def counts(proj):
    MBk = {}
    for b in proj.get("buys", []):
        MBk[b.get("kind", "?")] = MBk.get(b.get("kind", "?"), 0) + 1
    return {"rooms": len(proj.get("rooms", [])), "walls": len(proj.get("walls", [])),
            "doors": len(proj.get("doors", [])), "player_spawns": len(proj.get("player_spawns", [])),
            "zombie_spawns": len(proj.get("zombie_spawns", [])), "perks": len(proj.get("perks", [])),
            "traps": len(proj.get("traps", [])), "props": len(proj.get("props", [])), **{"buy:" + k: v for k, v in MBk.items()}}


def map_checks(proj, target=None):
    """quick per-target checks for the designer (the full Validate stays in the Map Maker) -> [(level, text)]"""
    t = norm_target(target or target_of(proj))
    c = counts(proj)
    out = []
    add = lambda lv, tx: out.append((lv, tx))  # noqa: E731
    if not c["rooms"]:
        add("bad", "no rooms yet: draw one with the Room tool")
    if not c["player_spawns"]:
        add("bad", "no player spawn (Player spawn tool)")
    if not c["zombie_spawns"]:
        add("warn", "no zombie risers (Zombie riser tool)")
    if not any(b.get("kind") == "mystery box" for b in proj.get("buys", [])):
        add("warn", "no Mystery Box")
    if not any(b.get("kind") == "pap" for b in proj.get("buys", [])):
        add("warn", "no Pack-a-Punch")
    if c["traps"]:
        add("info", "%d trap placeholder(s): not exported (%s)" % (c["traps"], TRAP_NOTE))
    if t in ("waw", "bo1"):
        try:
            import oldcod_target as OT
            lim = OT.model_map(t)["limits"]
        except Exception:  # noqa: BLE001
            lim = {"max_players": 4, "max_ai_alive": 24}
        if c["player_spawns"] > int(lim.get("max_players", 4)):
            add("warn", "%d player spawns: %s has %d players, extra spawns are ignored" % (
                c["player_spawns"], t.upper(), lim.get("max_players", 4)))
        elif c["player_spawns"] < int(lim.get("max_players", 4)):
            add("info", "%d player spawn(s): add %d for full co-op" % (c["player_spawns"],
                                                                       int(lim.get("max_players", 4)) - c["player_spawns"]))
        add("info", "%s zombies walk on path nodes (no navmesh): place nodes in Radiant after export; max %d AI alive"
            % (t.upper(), lim.get("max_ai_alive", 24)))
        add("info", "%s export is UNVERIFIED: the WaW / BO1 Mod Tools are not installed on this PC" % t.upper())
    elif t == "bo3":
        if c["player_spawns"] < 4:
            add("info", "%d player spawn(s): BO3 co-op wants 4" % c["player_spawns"])
    else:
        add("info", "BO7 cannot load new maps: the look-alike path places BO7's own models on a host map "
                    "(preview the plan here; Build / Test in BO7 in the Map Maker)")
    if not out:
        add("ok", "nothing missing for %s" % t.upper())
    return out


def export_map(path, target, kind="map", extra=(), log=print):
    """the SAVED project -> the Map Maker's exporter for the target. -> list of result dicts
    bo3: map_maker_core.build_bo3 (export_to_bo3 -> D:\\zm_bo7_staging\\bo3_export)
    waw / bo1: map_maker_core.build_oldcod (export_to_oldcod -> D:\\zm_bo7_staging\\<game>_export)
    bo7: no file export (BO7 cannot load maps): returns the look-alike plan summary; build it in the Map Maker"""
    MM = _mm()
    t = norm_target(target)
    if t == "bo3":
        return MM.build_bo3(path, kind=kind, extra=extra)
    if t in ("waw", "bo1"):
        return MM.build_oldcod(path, t, kind)
    if t in ("cod4", "cod2"):
        import iw_classic_gen as IC
        return [IC.export("map", t, project=path, say=log)]
    return [lookalike_summary(load_map(path), log=log)]


def lookalike_plan(proj, log=None):
    """lookalike.plan() for the project's host (the same call map_preview3d makes) -> plan dict"""
    import lookalike
    quiet = []
    host = proj.get("bo7map", "zm_sat_firefly")
    return lookalike.plan(proj, host, None, 60, (log or quiet.append), lookalike.budget_for(proj, host))


def lookalike_summary(proj, log=print):
    try:
        pl = lookalike_plan(proj)
        n = len(pl.get("panels", []))
        return {"ok": True, "target": "bo7", "pieces": n, "plan": pl,
                "note": "look-alike plan: %d BO7 pieces. Build + Test in BO7 from the Map Maker (Build pack)." % n}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "target": "bo7", "pieces": 0, "plan": None,
                "note": "look-alike plan failed (%s); the Map Maker's Build pack is the BO7 path" % e}


def scene3d(proj, layers=None, plan=None):
    """map_preview3d.build_scene + the Studio's trap placeholders (orange points)"""
    import map_preview3d as P3
    L = {k: True for k in P3.LAYERS}
    L["plan"] = bool(plan)
    if layers:
        L.update({k: v for k, v in layers.items() if k in L})
    sc = P3.build_scene(proj, None, L, plan)
    if (layers or {}).get("traps", True):
        for t in proj.get("traps", []) or []:
            sc.add_point(t["pos"], "#ff8c1a", 6, "trap:" + t.get("id", ""))
    return sc


# ===================================================================================================== ASSET PART: 2D
# Image presets per target: (w, h) or None = keep size (only clamped to the target's max side).
# BO7 sizes / folders = what our live mods use (surveyed 12-01, read only): blackwing_menu bw_perk_* 64x64,
# bw_aug_* / bw_face_* 256x256, blackwing_hud pictures, <mod>_loading 1920x1080, <mod>_card 1280x720.
IMAGE_PRESETS = {
    "bo7": {
        "perk badge": {"size": (64, 64), "mod": "blackwing_menu", "prefix": "bw_perk_"},
        "augment icon": {"size": (256, 256), "mod": "blackwing_menu", "prefix": "bw_aug_"},
        "face": {"size": (256, 256), "mod": "blackwing_menu", "prefix": "bw_face_"},
        "HUD picture": {"size": None, "mod": "blackwing_hud", "prefix": "bw_hud_"},
        "loading screen": {"size": (1920, 1080), "mod": "<map mod>", "prefix": "", "suffix": "_loading"},
        "lobby card": {"size": (1280, 720), "mod": "<map mod>", "prefix": "", "suffix": "_card"},
        "minimap": {"size": (1024, 1024), "mod": "blackwing_minimap", "prefix": "bw_mm_"},
    },
    "bo3": {
        "perk icon": {"size": (128, 128)}, "HUD picture": {"size": None}, "face": {"size": (256, 256)},
        "loading screen": {"size": (2048, 1024)}, "texture": {"size": None},
    },
    "waw": {
        "perk icon": {"size": (64, 64)}, "HUD picture": {"size": None}, "face": {"size": (128, 128)},
        "loading screen": {"size": (1024, 512)}, "texture": {"size": None},
    },
    "bo1": {
        "perk icon": {"size": (64, 64)}, "HUD picture": {"size": None}, "face": {"size": (128, 128)},
        "loading screen": {"size": (1024, 512)}, "texture": {"size": None},
    },
}
# image limits per target: max side, power of two, and the per-map picture budget we know of
IMAGE_LIMITS = {
    "bo3": {"max_side": 4096, "pow2": True, "budget": 512, "budget_used": 451,
            "budget_note": "BO3: 512 registered HUD materials per map, our scripts use ~451 (11-12 Com_ERROR): "
                           "replace an existing picture, don't add"},
    "waw": {"max_side": 2048, "pow2": True, "hud_side": 1024, "budget": None,
            "budget_note": "WaW: power-of-two only, keep HUD pictures <= 256 and textures <= 1024 (small image memory)"},
    "bo1": {"max_side": 2048, "pow2": True, "hud_side": 1024, "budget": None,
            "budget_note": "BO1: power-of-two only, keep HUD pictures <= 256 and textures <= 1024"},
    "bo7": {"max_side": 4096, "pow2": False, "budget": None,
            "budget_note": "BO7 (Kronos v1.42 images\\*.png by name): no image limit found in our logs / data; "
                           "replacing an existing name is safer than adding new ones"},
}


def presets(target):
    return list(IMAGE_PRESETS[norm_target(target)])


def target_size(target, preset, w, h):
    """the output size for an image of w x h: the preset's size, else clamped to max side (+ power of two for
    BO3 / WaW / BO1, texture_pow2_mips.pow2_size 'nearest')"""
    t = norm_target(target)
    p = IMAGE_PRESETS[t].get(preset) or {}
    lim = IMAGE_LIMITS[t]
    if p.get("size"):
        return tuple(p["size"])
    mx = lim["max_side"]
    if lim.get("hud_side") and preset == "HUD picture":
        mx = min(mx, 256)
    if lim["pow2"]:
        import texture_pow2_mips as TPM
        (w2, h2), _info = TPM.pow2_size(w, h, "nearest", mx)
        return w2, h2
    k = min(1.0, float(mx) / max(w, h))
    return max(1, int(round(w * k))), max(1, int(round(h * k)))


def fit_image(im, size, mode="fit", bg=(0, 0, 0, 0)):
    """resize to size: fit = letterbox (keeps aspect), fill = crop to fill, stretch = ignore aspect -> RGBA"""
    from PIL import Image
    im = im.convert("RGBA")
    W, H = size
    if mode == "stretch" or im.size == (W, H):
        return im.resize((W, H), Image.LANCZOS)
    k = (max if mode == "fill" else min)(W / im.width, H / im.height)
    r = im.resize((max(1, int(round(im.width * k))), max(1, int(round(im.height * k)))), Image.LANCZOS)
    out = Image.new("RGBA", (W, H), bg)
    out.alpha_composite(r, ((W - r.width) // 2, (H - r.height) // 2)) if mode == "fit" else \
        out.alpha_composite(r.crop(((r.width - W) // 2, (r.height - H) // 2, (r.width - W) // 2 + W,
                                    (r.height - H) // 2 + H)))
    return out


def image_problems(target, im, preset=None):
    """checks of a finished image against the target -> [(level, text)]"""
    t = norm_target(target)
    lim = IMAGE_LIMITS[t]
    w, h = im.size
    out = []
    if max(w, h) > lim["max_side"]:
        out.append(("bad", "%dx%d is over the %s max side %d" % (w, h, t.upper(), lim["max_side"])))
    if lim["pow2"] and (w & (w - 1) or h & (h - 1)):
        out.append(("bad", "%dx%d is not a power of two (%s needs it)" % (w, h, t.upper())))
    if lim.get("hud_side") and preset in ("perk icon", "HUD picture", "face") and max(w, h) > 256:
        out.append(("warn", "%dx%d is big for a %s HUD picture (keep <= 256)" % (w, h, t.upper())))
    p = (IMAGE_PRESETS[t].get(preset) or {}).get("size")
    if p and tuple(p) != (w, h):
        out.append(("warn", "%s pictures are %dx%d in our mods, this is %dx%d" % (preset, p[0], p[1], w, h)))
    out.append(("info", lim["budget_note"]))
    return out


def draw_badge(symbol, colour=(70, 150, 255), size=256, style="emblem"):
    """our own vector symbol (augment_symbols) as a perk badge (perk_badges_v2 shield, 64-style) or an augment
    emblem (make_augment_icons round emblem) -> RGBA image of size x size"""
    from PIL import Image
    col = tuple(int(c) for c in colour)
    if style == "badge":
        import perk_badges_v2 as PB
        top = tuple(min(255, int(x * .92 + 24)) for x in col)
        bot = tuple(int(x * .58) for x in col)
        return PB.badge(symbol, top, bot, size)
    import augment_symbols as A
    import make_augment_icons as MAI
    art = A.render(symbol)
    if art is None:
        raise ValueError("no symbol %r" % symbol)
    im = MAI.emblem(col, art)
    return im if im.size == (size, size) else im.resize((size, size), Image.LANCZOS)


def symbol_names():
    try:
        import augment_symbols as A
        return sorted(getattr(A, "NAMES", None) or getattr(A, "SYM", {}).keys())
    except Exception:  # noqa: BLE001
        return []


def safe_image_name(name):
    return re.sub(r"[^a-z0-9_]+", "_", (name or "").lower()).strip("_") or "studio_image"


def bo7_image_name(preset, name, mod=None):
    """the name our mods' Lua uses for this preset: prefix + name (+ suffix), e.g. face + 'anakin' -> bw_face_anakin"""
    p = IMAGE_PRESETS["bo7"].get(preset) or {}
    n = safe_image_name(name)
    pre, suf = p.get("prefix", ""), p.get("suffix", "")
    if pre and not n.startswith(pre):
        n = pre + n
    if suf and not n.endswith(suf):
        n = n + suf
    return n


def kronos_mods_dir():
    try:
        import bw_paths
        return bw_paths.kronos_mods()
    except Exception:  # noqa: BLE001
        return r"C:\BO7 Kronos\cod25\kronos\mods"


def bo7_mod_images(mod, mods_dir=None):
    d = os.path.join(mods_dir or kronos_mods_dir(), mod, "images")
    if not os.path.isdir(d):
        return d, []
    return d, sorted(f[:-4] for f in os.listdir(d) if f.lower().endswith(".png"))


def bo7_image_budget(mod, name, mods_dir=None):
    """read-only look at the mod's images folder -> {count, replaces, text}"""
    d, names = bo7_mod_images(mod, mods_dir)
    rep = name in names
    return {"dir": d, "count": len(names), "replaces": rep,
            "text": "%s: %d images now; %s" % (mod, len(names),
                                               "REPLACES the existing %s.png (safer)" % name if rep else
                                               "adds a NEW image name %s (needs a Lua reference to show)" % name)}


def stage_bo7_image(im, mod, name, staging=None):
    """writes <staging>\\bo7_images\\<mod>\\images\\<name>.png + a stage.json row. Never touches kronos\\mods."""
    root = os.path.join(staging or STAGING, "bo7_images", mod, "images")
    os.makedirs(root, exist_ok=True)
    p = os.path.join(root, name + ".png")
    im.save(p)
    man = os.path.join(staging or STAGING, "bo7_images", "stage.json")
    rows = []
    try:
        with open(man, encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        pass
    rows = [r for r in rows if not (r.get("mod") == mod and r.get("name") == name)]
    rows.append({"mod": mod, "name": name, "file": p, "size": list(im.size), "staged": stamp(),
                 "install_to": "kronos\\mods\\%s\\images\\%s.png" % (mod, name)})
    with open(man, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    return p


def bo7_running():
    """cod25-cod.exe running? (tasklist, like box_maker_core / release_maker_core)"""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
        return "cod25-cod.exe" in out or "cod25.exe" in out
    except Exception:  # noqa: BLE001
        return True      # unknown = treat as running (never write into a live game's folder)


def install_bo7_image(staged_png, mod, name, mods_dir=None, backup_dir=None, check_running=bo7_running):
    """copy a staged PNG into kronos\\mods\\<mod>\\images\\<name>.png - ONLY when BO7 is closed; an existing file is
    backed up first (<staging>\\bo7_images\\backup\\<stamp>\\<mod>\\<name>.png). -> dict"""
    if check_running and check_running():
        raise RuntimeError("BO7 is running: close it first (or keep it staged for main Claude to install)")
    d = os.path.join(mods_dir or kronos_mods_dir(), mod, "images")
    if not os.path.isdir(os.path.dirname(d)):
        raise RuntimeError("no such mod folder: %s" % os.path.dirname(d))
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, name + ".png")
    bak = None
    if os.path.isfile(dst):
        bdir = os.path.join(backup_dir or os.path.join(STAGING, "bo7_images", "backup"),
                            datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), mod)
        os.makedirs(bdir, exist_ok=True)
        bak = os.path.join(bdir, name + ".png")
        shutil.copy2(dst, bak)
    shutil.copy2(staged_png, dst)
    return {"installed": dst, "backup": bak}


def write_image_to_library(im, name, target, lib_root=None, licence="own", source="own", author="", log=print,
                           hash_file=None):
    """BO3 / WaW / BO1: the finished image -> asset_hub_core.import_asset (texture kind) for that target ->
    library entry (pow2 / tga per the target, manifest + hashes). -> import result dict"""
    import asset_hub_core as HUB
    t = norm_target(target)
    work = tempfile.mkdtemp(prefix="studio2d_")
    try:
        p = os.path.join(work, safe_image_name(name) + ".png")
        im.save(p)
        cand = [c for c in HUB.scan([p]) if c["kind"] == "texture"][0]
        meta = {"source": source, "licence": licence, "author": author, "name": safe_image_name(name),
                "title": name}
        opts = {"targets": [t], "max_tex": IMAGE_LIMITS[t]["max_side"]}
        return HUB.import_asset(cand, meta, opts, lib_root=lib_root, log=log, hash_file=hash_file)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ===================================================================================================== ASSET PART: 3D
def model_limits(target):
    """per-target model limits: asset_hub_core.TARGETS (+ the WaW / BO1 model_map limits of the oldcod port)"""
    import asset_hub_core as HUB
    t = norm_target(target)
    spec = dict(HUB.TARGETS.get(t) or HUB.TARGETS["waw"])      # CoD4 / CoD2: the World at War engine family, same limits
    lim = {"tris": spec["lod0_tris"], "surface_verts": spec["surface_verts"], "bones": spec["bones"],
           "max_tex": spec["max_tex"], "materials": None, "tris_comfortable": None, "placeholder": spec["placeholder"]}
    if t in ("waw", "bo1"):
        try:
            import oldcod_target as OT
            ml = OT.model_map(t)["limits"]
            lim.update({"materials": ml.get("max_materials_per_model"), "tris_comfortable": ml.get("max_tris_comfortable"),
                        "bones": min(lim["bones"] or 9999, ml.get("max_bones", 128)),
                        "max_tex": min(lim["max_tex"], ml.get("max_texture_side", 2048))})
        except Exception:  # noqa: BLE001
            lim.update({"materials": 32, "tris_comfortable": 20000})
    return lim


def _hub_lib():
    import asset_hub_core as HUB
    return HUB.DEFAULT_LIB


def library_models(lib_root=None, text=""):
    import asset_hub_core as HUB
    words = [w for w in (text or "").lower().split() if w]
    return [m for m in HUB.library(lib_root) if m.get("kind") == "model" and all(w in m["name"].lower() for w in words)]


def load_entry_model(entry_dir):
    """model_viewer_core.Model of a library entry (its converted bw_models LOD0), or None"""
    import model_viewer_core as MVC
    for sub in ("bw_models", ""):
        folders = MVC.find_models(os.path.join(entry_dir, sub) if sub else entry_dir)
        if folders:
            return MVC.load_model(folders[0])
    return None


def _manifest(entry_dir):
    import asset_hub_core as HUB
    try:
        with open(os.path.join(entry_dir, HUB.MANIFEST_NAME), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def model_stats(model=None, manifest=None, entry_dir=None):
    """tris / verts / materials / bones / largest texture of a model (+ its manifest)"""
    st = {"tris": 0, "verts": 0, "materials": 0, "bones": 0, "max_tex": 0, "surface_verts": 0}
    if model is not None:
        st["tris"] = int(model.tris(0))
        surfs = model.lods[0] if model.lods else []
        st["verts"] = int(sum(len(s.pos) for s in surfs))
        st["surface_verts"] = int(max([len(s.pos) for s in surfs] or [0]))
        st["materials"] = len({s.material for s in surfs})
    man = manifest or (_manifest(entry_dir) if entry_dir else {})
    cl = man.get("cleanup") or {}
    if not st["tris"] and cl.get("lod0_tris"):
        st["tris"], st["verts"] = int(cl["lod0_tris"]), int(cl.get("verts") or 0)
    st["bones"] = int(cl.get("joints_in_source") or 0)
    if entry_dir:
        try:
            from PIL import Image
            for dp, _d, fns in os.walk(entry_dir):
                if "work" in dp.split(os.sep):
                    continue
                for fn in fns:
                    if fn.lower().endswith((".png", ".tga")):
                        try:
                            with Image.open(os.path.join(dp, fn)) as im:
                                st["max_tex"] = max(st["max_tex"], max(im.size))
                        except OSError:
                            pass
        except ImportError:
            pass
    return st


def check_model_limits(stats, target):
    """-> {"ok": bool, "rows": [(level, text)], "limits": {...}, "ratio": decimate ratio to fit (1.0 = fits)}"""
    t = norm_target(target)
    lim = model_limits(t)
    rows = []
    if t == "bo7":
        rows.append(("info", "BO7 (Kronos) cannot load new models: use the BO7 model browser and pick BO7's own model "
                             "for a look-alike"))
        return {"ok": False, "rows": rows, "limits": lim, "ratio": 1.0, "bo7": True}
    ok = True
    if stats["tris"] > lim["tris"]:
        ok = False
        rows.append(("bad", "%d triangles > %s LOD0 budget %d: simplify" % (stats["tris"], t.upper(), lim["tris"])))
    elif lim.get("tris_comfortable") and stats["tris"] > lim["tris_comfortable"]:
        rows.append(("warn", "%d triangles: heavy for %s (comfortable %d)" % (stats["tris"], t.upper(),
                                                                             lim["tris_comfortable"])))
    else:
        rows.append(("ok", "%d triangles (budget %d)" % (stats["tris"], lim["tris"])))
    if stats.get("surface_verts", 0) > lim["surface_verts"]:
        ok = False
        rows.append(("bad", "a surface has %d verts > %d" % (stats["surface_verts"], lim["surface_verts"])))
    if lim["bones"] and stats["bones"] > lim["bones"]:
        ok = False
        rows.append(("bad", "%d bones > %d (%s)" % (stats["bones"], lim["bones"], t.upper())))
    elif stats["bones"]:
        rows.append(("ok", "%d bones (max %d)" % (stats["bones"], lim["bones"])))
    if lim.get("materials") and stats["materials"] > lim["materials"]:
        ok = False
        rows.append(("bad", "%d materials > %d" % (stats["materials"], lim["materials"])))
    if stats["max_tex"] > lim["max_tex"]:
        ok = False
        rows.append(("bad", "largest texture %d px > %d (re-export resizes it)" % (stats["max_tex"], lim["max_tex"])))
    elif stats["max_tex"]:
        rows.append(("ok", "largest texture %d px (max %d)" % (stats["max_tex"], lim["max_tex"])))
    budget = min(x for x in (lim["tris"], lim.get("tris_comfortable")) if x)
    ratio = 1.0 if stats["tris"] <= budget else max(0.01, float(budget) / max(1, stats["tris"]))
    return {"ok": ok, "rows": rows, "limits": lim, "ratio": ratio, "bo7": False}


def entry_source_file(entry_dir):
    """the mesh to simplify / re-export: the hub's own work OBJ (inches, Z up) first, else the original input"""
    man = _manifest(entry_dir)
    name = man.get("name") or os.path.basename(entry_dir)
    obj = os.path.join(entry_dir, "work", "bundle", "rooms", name, name + ".obj")
    if os.path.isfile(obj):
        return obj, "in", "z"
    for i in man.get("inputs", []):
        f = i.get("file")
        if f and os.path.isfile(f) and f.lower().endswith(tuple(__import__("asset_hub_core").MODEL_EXT)):
            return f, "auto", "auto"
    return None, None, None


BLENDER_DECIMATE = r'''
import bpy, sys
a = sys.argv[sys.argv.index("--") + 1:]
src, dst, ratio = a[0], a[1], float(a[2])
bpy.ops.wm.read_factory_settings(use_empty=True)
if hasattr(bpy.ops.wm, "obj_import"):
    bpy.ops.wm.obj_import(filepath=src, forward_axis="Y", up_axis="Z")
else:
    bpy.ops.import_scene.obj(filepath=src, axis_forward="Y", axis_up="Z")
for ob in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
    m = ob.modifiers.new("dec", "DECIMATE")
    m.ratio = ratio
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier=m.name)
if hasattr(bpy.ops.wm, "obj_export"):
    bpy.ops.wm.obj_export(filepath=dst, forward_axis="Y", up_axis="Z", export_materials=True)
else:
    bpy.ops.export_scene.obj(filepath=dst, axis_forward="Y", axis_up="Z")
print("DECIMATED", dst)
'''


def blender_decimate(src_obj, dst_obj, ratio, blender=None, timeout=900):
    """Blender headless DECIMATE (collapse) of an OBJ -> dst_obj. -> (ok, log tail). Blender from asset_hub_core."""
    import asset_hub_core as HUB
    exe = blender or HUB.find_blender()
    if not exe:
        return False, "Blender not found"
    work = os.path.dirname(dst_obj)
    os.makedirs(work, exist_ok=True)
    script = os.path.join(work, "_studio_decimate.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write(BLENDER_DECIMATE)
    r = subprocess.run([exe, "-b", "--factory-startup", "--python", script, "--", src_obj, dst_obj, "%.4f" % ratio],
                       capture_output=True, text=True, errors="replace", timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    ok = r.returncode == 0 and os.path.isfile(dst_obj)
    # carry the textures next to the OBJ (the MTL points at ../../textures/... in the hub bundle)
    if ok:
        sd = os.path.dirname(src_obj)
        for rel in ("../../textures",):
            t = os.path.normpath(os.path.join(sd, rel))
            if os.path.isdir(t):
                for fn in os.listdir(t):
                    shutil.copy2(os.path.join(t, fn), os.path.join(work, fn))
    return ok, (r.stdout + r.stderr)[-800:]


def simplify_and_export(entry_dir, target, ratio=None, use_blender=True, lib_root=None, name=None, log=print,
                        blender=None, hash_file=None):
    """simplify a library model for the target and write it back to the library through asset_hub_core.import_asset
    (new entry <name>_<target>_lo, same source + licence as the original). Blender decimate when available (and
    use_blender), then import_asset fits LOD0 to the target budget anyway (model_convert.simplify). -> result dict"""
    import asset_hub_core as HUB
    t = norm_target(target)
    if t == "bo7":
        raise ValueError("BO7 cannot load new models: pick a BO7 model in the BO7 model browser instead")
    man = _manifest(entry_dir)
    if not man:
        raise ValueError("no asset_manifest.json in %s" % entry_dir)
    src, units, up = entry_source_file(entry_dir)
    if not src:
        raise ValueError("no source mesh kept for %s (re-import it in the Asset Hub)" % man.get("name"))
    if ratio is None:
        st = model_stats(load_entry_model(entry_dir), man, entry_dir)
        ratio = check_model_limits(st, t)["ratio"]
    work = tempfile.mkdtemp(prefix="studio3d_")
    used = "import_asset budget fit (model_convert.simplify)"
    try:
        mesh = src
        if use_blender and ratio < 0.999 and src.lower().endswith(".obj"):
            dst = os.path.join(work, "dec", os.path.splitext(os.path.basename(src))[0] + ".obj")
            ok, tail = blender_decimate(src, dst, ratio, blender=blender)
            if ok:
                mesh, used = dst, "Blender decimate %.3f + import_asset budget fit" % ratio
            else:
                log("Blender decimate failed, using model_convert.simplify: %s" % tail[-200:])
        cands = [c for c in HUB.scan([mesh]) if c["kind"] == "model"]
        if not cands:
            raise ValueError("no model in %s" % mesh)
        cand = cands[0]
        if not cand.get("textures"):
            cand["textures"] = [os.path.join(os.path.dirname(mesh), f) for f in os.listdir(os.path.dirname(mesh))
                                if f.lower().endswith(HUB.IMAGE_EXT)]
        lic = man.get("licence") or {}
        meta = {"source": (man.get("source") or {}).get("key", "own"), "licence": lic.get("id", "own"),
                "author": lic.get("author", ""), "url": lic.get("url", ""), "title": lic.get("title", ""),
                "where": (man.get("source") or {}).get("game_or_site", ""),
                "name": name or "%s_%s_lo" % (man.get("name", "model"), t)}
        lim = model_limits(t)
        opts = {"targets": [t], "units": units, "up": up, "fit_budget": True, "max_tex": lim["max_tex"]}
        res = HUB.import_asset(cand, meta, opts, lib_root=lib_root, log=log, hash_file=hash_file)
        res["method"] = used
        res["ratio"] = ratio
        return res
    finally:
        shutil.rmtree(work, ignore_errors=True)


def bo7_models(text="", limit=200):
    """BO7's OWN models (asset_hub_bo7.search) for look-alikes -> rows (name + describe text)"""
    import asset_hub_bo7 as B7
    try:
        rows = B7.search(text, limit=limit)
    except Exception as e:  # noqa: BLE001
        return [], "BO7 model index not available (%s): Asset Hub > BO7 models > Rebuild index" % e
    return rows, "%d BO7 models" % len(rows)


def open_asset_hub():
    """start the Asset Hub window (its 'BO7 models' tab is the BO7 model browser)"""
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(exe):
        exe = sys.executable
    return subprocess.Popen([exe, os.path.join(HERE, "asset_hub.pyw")], cwd=HERE)


# ===================================================================================================== info / CLI
def backend_3d():
    """which 3D backend this PC can use: an OpenGL lib if one is installed, else the pure-Tk renderers"""
    import importlib.util as U
    gl = [m for m in ("moderngl", "OpenGL", "vispy", "pyglet") if U.find_spec(m)]
    return {"opengl_libs": gl, "used": "tk-canvas (map_preview3d) + PIL software renderer (model_viewer_core)",
            "note": "no OpenGL Python lib installed; nothing pip-installed" if not gl else
                    "OpenGL libs present (%s) but the Tk renderers are used for one code path" % ", ".join(gl)}


def info():
    import asset_hub_core as HUB
    return {"targets": TARGETS, "backend_3d": backend_3d(), "blender": HUB.find_blender(),
            "library": HUB.DEFAULT_LIB, "staging": STAGING,
            "model_limits": {t: model_limits(t) for t in TARGETS}, "image_limits": IMAGE_LIMITS}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    c = sub.add_parser("check-model")
    c.add_argument("entry")
    c.add_argument("--target", default="waw")
    i = sub.add_parser("image")
    i.add_argument("src")
    i.add_argument("--target", default="bo7")
    i.add_argument("--preset", default="face")
    i.add_argument("--name", required=True)
    i.add_argument("--mod", default=None)
    i.add_argument("--stage", action="store_true", help="BO7: stage the PNG (never installs)")
    a = ap.parse_args(argv)
    if a.cmd == "info":
        print(json.dumps(info(), indent=1, default=str))
        return 0
    if a.cmd == "check-model":
        st = model_stats(load_entry_model(a.entry), None, a.entry)
        r = check_model_limits(st, a.target)
        print(json.dumps({"stats": st, "check": r}, indent=1, default=str))
        return 0 if r["ok"] else 1
    from PIL import Image
    im = Image.open(a.src)
    t = norm_target(a.target)
    out = fit_image(im, target_size(t, a.preset, *im.size))
    for lv, tx in image_problems(t, out, a.preset):
        print("%-5s %s" % (lv, tx))
    if t == "bo7" and a.stage:
        mod = a.mod or IMAGE_PRESETS["bo7"][a.preset]["mod"]
        name = bo7_image_name(a.preset, a.name)
        print(bo7_image_budget(mod, name)["text"])
        print("staged", stage_bo7_image(out, mod, name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
