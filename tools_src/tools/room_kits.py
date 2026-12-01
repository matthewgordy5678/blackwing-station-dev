r"""room_kits.py - ROOM KIT library for the Blackwing Map Maker (12-01).

A kit = one or more rooms of a project + everything in them (walls without door slabs, props, wall-buys / box /
Wunderfizz / armor wall, perks, player + zombie spawns), stored RELATIVE to the kit origin (centre of the rooms'
floor rectangle, lowest floor z) in data\room_kits\<name>.json, with a top-down preview data\room_kits\<name>.png.

It reuses the Map Maker room clipboard (map_maker_core.copy_room / paste_room): a kit is a list of clipboard packets,
so placing a kit is N clipboard pastes (unique ids, tools\dedupe_room_ids.py safety net, per-room budget check against
the map's room cap). Doors are not stored (they need rooms on both sides; add them in the Map Maker).

API
  save_kit(project, room_ids, name, tags=())        -> kit dict (also written to data\room_kits\<name>.json + .png)
  list_kits(tag=None)                                -> [{"name", "tags", "rooms", "counts", "size", "source", "path", "preview"}]
  load_kit(name_or_path)                             -> kit dict
  place_kit(project, kit, at=(x, y, z), yaw=0, out=None, allow_overlap=False)
                                                     -> (draft, report); draft = COPY of project with the kit pasted,
                                                        yaw in 90 degree steps; out = path to save the draft (optional)
  render_preview(kit, path)                          -> PNG path
  seed_kits()                                        -> the 3 starter kits (Harvest barn, Mustafar corridor, Blackwing room)

  py -3.12 room_kits.py list [--tag T]
  py -3.12 room_kits.py save <project.json> <room_id[,room_id..]> <name> [--tags a,b]
  py -3.12 room_kits.py place <project.json> <kit> <x> <y> <z> [--yaw 90] [--out draft.json]
  py -3.12 room_kits.py seed
"""
import argparse
import copy
import glob
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)          # -I drops the script folder from sys.path
import map_maker_core as M  # noqa: E402

KIT_SCHEMA = "blackwing.room-kit/1"
KITS_DIR = os.path.join(M.PROTO, "data", "room_kits")
LAYERS = M.CLIP_LAYERS            # walls, props, buys, perks, player_spawns, zombie_spawns

SEEDS = [  # (project file, rooms, kit name, tags)
    ("harvest.json", ["barn"], "harvest_barn", ["harvest", "barn", "wood", "thanksgiving"]),
    ("imp_mustafar_m_lf_v2.json", ["r11"], "mustafar_corridor", ["mustafar", "corridor", "metal", "star wars"]),
    ("imp_blackwing_ashes_v2.json", ["r237"], "blackwing_room", ["blackwing", "room", "station"]),
]


# ------------------------------------------------------------------------------------------------ helpers
def _proj(project):
    if isinstance(project, dict):
        return project, None
    return M.load_project(project), project


def _safe_name(name):
    n = re.sub(r"[^A-Za-z0-9_-]+", "_", str(name)).strip("_")[:64]
    if not n:
        raise ValueError("kit name is empty")
    return n


def kit_path(name):
    return os.path.join(KITS_DIR, _safe_name(name) + ".json")


def _shift_packet(pk, d):
    """move a clipboard packet by d = [dx, dy, dz] in place (room bounds, item positions, wall bands)"""
    b = pk["room"]["bounds"]
    for keys, v in ((("x0", "x1"), d[0]), (("y0", "y1"), d[1]), (("floor_z", "ceiling_z"), d[2])):
        for k in keys:
            if k in b:
                b[k] = round(b[k] + v, 2)
    for k in LAYERS:
        for o in pk["layers"].get(k, []):
            fld = "center" if k == "walls" else "pos"
            p = list(o[fld]) + [0.0] * (3 - len(o[fld]))
            o[fld] = M.rd([p[0] + d[0], p[1] + d[1], p[2] + d[2]])
            if k == "walls" and "band" in o:
                o["band"] = M.rd([o["band"][0] + d[2], o["band"][1] + d[2]])
    return pk


def _rot_xy(x, y, q):
    """rotate (x, y) by q quarter turns counter-clockwise (BO yaw: +90 turns +X into +Y)"""
    for _ in range(q % 4):
        x, y = -y, x
    return x, y


def _rotate_packet(pk, q):
    """rotate a packet (kit-relative, origin 0 0) by q quarter turns in place. Axis-aligned room rectangles stay axis-
    aligned; wall half sizes swap on odd turns, floor_side follows the turn, item yaws add q * 90."""
    q %= 4
    if not q:
        return pk
    b = pk["room"]["bounds"]
    xs, ys = [], []
    for x in (b["x0"], b["x1"]):
        for y in (b["y0"], b["y1"]):
            rx, ry = _rot_xy(x, y, q)
            xs.append(rx)
            ys.append(ry)
    b.update({"x0": round(min(xs), 2), "x1": round(max(xs), 2), "y0": round(min(ys), 2), "y1": round(max(ys), 2)})
    for k in LAYERS:
        for o in pk["layers"].get(k, []):
            fld = "center" if k == "walls" else "pos"
            p = list(o[fld])
            p[0], p[1] = _rot_xy(p[0], p[1], q)
            o[fld] = M.rd(p)
            if k == "walls":
                if q % 2 and "half" in o:
                    h = list(o["half"])
                    o["half"] = [h[1], h[0]] + h[2:]
                fs = o.get("floor_side")
                if fs and len(fs) == 2:
                    ax, sg = int(fs[0]), int(fs[1])
                    for _ in range(q):            # +X -> +Y, +Y -> -X
                        ax, sg = (1, sg) if ax == 0 else (0, -sg)
                    o["floor_side"] = [ax, sg]
            elif "yaw" in o:
                o["yaw"] = round((float(o.get("yaw") or 0) + 90.0 * q) % 360.0, 2)
    return pk


# ------------------------------------------------------------------------------------------------ save / list / load
def save_kit(project, room_ids, name, tags=(), write=True):
    """rooms of a project (dict or path) -> kit (relative to its origin). Writes data\\room_kits\\<name>.json + .png"""
    proj, src_path = _proj(project)
    if isinstance(room_ids, str):
        room_ids = [room_ids]
    room_ids = list(dict.fromkeys(room_ids))
    if not room_ids:
        raise ValueError("a kit needs at least one room")
    packets = [M.copy_room(proj, rid, save=False) for rid in room_ids]   # raises on missing / duplicate ids
    bs = [p["room"]["bounds"] for p in packets]
    origin = [round((min(b["x0"] for b in bs) + max(b["x1"] for b in bs)) / 2.0, 2),
              round((min(b["y0"] for b in bs) + max(b["y1"] for b in bs)) / 2.0, 2),
              round(min(float(b.get("floor_z", 0.0)) for b in bs), 2)]
    for pk in packets:
        _shift_packet(pk, [-origin[0], -origin[1], -origin[2]])
    inside = set(room_ids)
    doors = [d["id"] for d in proj.get("doors", []) if inside & set(d.get("opens") or [])]
    counts = {k: sum(len(p["layers"].get(k, [])) for p in packets) for k in LAYERS}
    nb = [p["room"]["bounds"] for p in packets]
    size = [round(max(b["x1"] for b in nb) - min(b["x0"] for b in nb), 1),
            round(max(b["y1"] for b in nb) - min(b["y0"] for b in nb), 1),
            round(max(b.get("ceiling_z", b.get("floor_z", 0.0) + M.CAP) for b in nb), 1)]
    kit = {"schema": KIT_SCHEMA, "name": _safe_name(name), "tags": sorted({str(t).strip().lower() for t in tags if str(t).strip()}),
           "source": proj.get("map"), "source_title": proj.get("title", ""), "source_path": src_path,
           "source_host": proj.get("bo7map"), "source_origin": origin, "made": M.now(), "rooms": room_ids,
           "size": size, "counts": counts, "doors_skipped": doors, "packets": packets}
    if write:
        os.makedirs(KITS_DIR, exist_ok=True)
        p = kit_path(name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(kit, f, indent=1)
        kit["path"] = p
        kit["preview"] = render_preview(kit, os.path.splitext(p)[0] + ".png")
    return kit


def load_kit(kit):
    if isinstance(kit, dict):
        k = kit
    else:
        p = kit if os.path.isfile(str(kit)) else kit_path(kit)
        with open(p, encoding="utf-8") as f:
            k = json.load(f)
        k["path"] = p
    if not isinstance(k, dict) or k.get("schema") != KIT_SCHEMA:
        raise ValueError("not a room kit")
    return k


def list_kits(tag=None):
    """-> kit summaries, by name; tag filters (case-insensitive, exact tag)"""
    out = []
    t = str(tag).strip().lower() if tag else None
    for p in sorted(glob.glob(os.path.join(KITS_DIR, "*.json"))):
        try:
            k = load_kit(p)
        except (OSError, ValueError):
            continue
        if t and t not in k.get("tags", []):
            continue
        png = os.path.splitext(p)[0] + ".png"
        out.append({"name": k["name"], "tags": k.get("tags", []), "rooms": len(k["packets"]), "counts": k.get("counts", {}),
                    "size": k.get("size"), "source": k.get("source"), "path": p,
                    "preview": png if os.path.isfile(png) else None})
    return out


# ------------------------------------------------------------------------------------------------ place
def place_kit(project, kit, at=(0.0, 0.0, 0.0), yaw=0, out=None, allow_overlap=False):
    """-> (draft, report). draft = deep COPY of the project with the kit's origin on at (BO3 units of the project),
    turned by yaw (multiple of 90). Every room goes through map_maker_core.paste_room (unique ids, dedupe, per-room
    budget). report: rooms [(kit room -> new id)], counts, tiles per room, cap, over_budget, notes, out."""
    proj, _ = _proj(project)
    k = load_kit(kit)
    if len(at) < 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in at[:3]):
        raise ValueError("place spot needs finite x y z")
    if abs(float(yaw) / 90.0 - round(float(yaw) / 90.0)) > 1e-6:
        raise ValueError("kit yaw must be a multiple of 90 (rooms are axis-aligned rectangles)")
    q = int(round(float(yaw) / 90.0)) % 4
    packets = []
    for pk in k["packets"]:
        p = _rotate_packet(copy.deepcopy(pk), q)
        packets.append(_shift_packet(p, [float(at[0]), float(at[1]), float(at[2])]))
    # overlap check for the whole kit first (so nothing half-pastes)
    if not allow_overlap:
        clash = sorted({r["id"] for pk in packets for r in proj["rooms"] if M._bounds_clash(pk["room"]["bounds"], r["bounds"])})
        if clash:
            raise ValueError("the kit would overlap room(s) %s - pick another spot" % ", ".join(clash[:8]))
    draft = proj
    rep = {"kit": k["name"], "at": M.rd(at[:3]), "yaw": 90 * q, "rooms": [], "counts": {kk: 0 for kk in LAYERS},
           "tiles": {}, "cap": None, "over_budget": False, "notes": []}
    for pk in packets:
        c = M._room_center(pk["room"])
        draft, r = M.paste_room(draft, pk, c, allow_overlap=True)    # shift is 0: the packet is already in place
        rep["rooms"].append((pk["room"]["id"], r["room"]))
        for kk, v in r["counts"].items():
            rep["counts"][kk] += v
        rep["tiles"][r["room"]] = r["tiles"]
        rep["cap"] = r["cap"] if r["cap"] is not None else rep["cap"]
        rep["over_budget"] |= r["over_budget"]
        rep["notes"] += [n for n in r["notes"] if not n.startswith("doors not pasted")]
    if k.get("doors_skipped"):
        rep["notes"].append("doors not in kits (add them with Add > door): %s" % ", ".join(k["doors_skipped"]))
    # paste_room renames each time; one name for the kit draft
    key = re.sub(r"[^a-z0-9_]", "_", str(proj["map"]).lower())
    draft["map"] = key[:32] + "_kit"
    draft["title"] = "%s (kit %s draft)" % (proj.get("title", proj["map"]), k["name"])
    draft.setdefault("log", []).append("%s room kit %s placed at %s yaw %d: %s" % (
        M.now(), k["name"], M.rd(at[:3]), 90 * q, ", ".join("%s->%s" % rr for rr in rep["rooms"])))
    if rep["over_budget"]:
        rep["notes"].append("OVER BUDGET: a kit room has more tiles than the room cap %s (it would never stream in)" % rep["cap"])
    if out:
        M.save_project(draft, out)
        rep["out"] = out
    return draft, rep


# ------------------------------------------------------------------------------------------------ preview
def render_preview(kit, path, px=384):
    """top-down picture of a kit: rooms, walls (rotated boxes), props, buys, perks, spawns"""
    from PIL import Image, ImageDraw
    k = load_kit(kit)
    bs = [p["room"]["bounds"] for p in k["packets"]]
    x0, x1 = min(b["x0"] for b in bs), max(b["x1"] for b in bs)
    y0, y1 = min(b["y0"] for b in bs), max(b["y1"] for b in bs)
    for p in k["packets"]:
        for w in p["layers"].get("walls", []):
            r = math.hypot(w["half"][0], w["half"][1])
            x0, x1 = min(x0, w["center"][0] - r), max(x1, w["center"][0] + r)
            y0, y1 = min(y0, w["center"][1] - r), max(y1, w["center"][1] + r)
    pad = 48.0
    ext = max(x1 - x0, y1 - y0) + 2 * pad
    ss = 2
    W = px * ss
    s = W / ext
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0

    def P(x, y):
        return ((x - cx) * s + W / 2.0, (cy - y) * s + W / 2.0)
    img = Image.new("RGB", (W, W), (18, 22, 32))
    d = ImageDraw.Draw(img, "RGBA")
    for p in k["packets"]:
        b = p["room"]["bounds"]
        a, c = P(b["x0"], b["y1"]), P(b["x1"], b["y0"])
        d.rectangle([a, c], fill=(52, 84, 126, 255), outline=(120, 160, 210, 255), width=ss)
    for p in k["packets"]:
        for w in p["layers"].get("walls", []):
            hx, hy = w["half"][0], w["half"][1]
            t = math.radians(float(w.get("yaw") or 0))
            ct, st = math.cos(t), math.sin(t)
            pts = [P(w["center"][0] + ex * ct - ey * st, w["center"][1] + ex * st + ey * ct)
                   for ex, ey in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
            d.polygon(pts, fill=(225, 232, 240, 200))
    dot = lambda q, r, col, shape="o": (d.ellipse if shape == "o" else d.rectangle)(
        [q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=col, outline=(0, 0, 0, 255))
    for p in k["packets"]:
        L = p["layers"]
        for o in L.get("props", []):
            dot(P(*o["pos"][:2]), 3 * ss, (170, 140, 100, 255))
        for o in L.get("zombie_spawns", []):
            dot(P(*o["pos"][:2]), 3 * ss, (230, 60, 60, 255))
        for o in L.get("player_spawns", []):
            dot(P(*o["pos"][:2]), 4 * ss, (90, 255, 120, 255))
        for o in L.get("buys", []):
            dot(P(*o["pos"][:2]), 4 * ss, (255, 170, 90, 255), "s")
        for o in L.get("perks", []):
            dot(P(*o["pos"][:2]), 5 * ss, (70, 220, 255, 255))
    o = P(0, 0)
    d.line([o[0] - 6 * ss, o[1], o[0] + 6 * ss, o[1]], fill=(255, 255, 0, 255), width=ss)
    d.line([o[0], o[1] - 6 * ss, o[0], o[1] + 6 * ss], fill=(255, 255, 0, 255), width=ss)
    c = k.get("counts", {})
    d.text((6 * ss, 6 * ss), "%s  %dx%d  walls %d props %d buys %d perks %d" % (
        k["name"], k["size"][0], k["size"][1], c.get("walls", 0), c.get("props", 0), c.get("buys", 0), c.get("perks", 0)),
        fill=(235, 240, 250, 255))
    img = img.resize((px, px), Image.LANCZOS)
    img.save(path, optimize=True)
    return path


# ------------------------------------------------------------------------------------------------ seeds
def seed_kits(log=print):
    out = []
    for fn, rooms, name, tags in SEEDS:
        p = os.path.join(M.MAPS_DIR, fn)
        if not os.path.isfile(p):
            log("seed %s: %s missing, skipped" % (name, p))
            continue
        k = save_kit(p, rooms, name, tags)
        log("seed %-18s %s %s -> %s (walls %d, props %d, buys %d, perks %d, zombie spawns %d)" % (
            name, fn, ",".join(rooms), k["path"], k["counts"]["walls"], k["counts"]["props"], k["counts"]["buys"],
            k["counts"]["perks"], k["counts"]["zombie_spawns"]))
        out.append(k)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Map Maker room kits")
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("list")
    a.add_argument("--tag")
    a = sp.add_parser("save")
    a.add_argument("project")
    a.add_argument("rooms")
    a.add_argument("name")
    a.add_argument("--tags", default="")
    a = sp.add_parser("place")
    a.add_argument("project")
    a.add_argument("kit")
    a.add_argument("xyz", nargs=3, type=float)
    a.add_argument("--yaw", type=float, default=0)
    a.add_argument("--out")
    a.add_argument("--allow-overlap", action="store_true")
    sp.add_parser("seed")
    o = ap.parse_args(argv)
    if o.cmd == "list":
        for k in list_kits(o.tag):
            print("%-20s %-40s rooms %d  %s  from %s" % (k["name"], ",".join(k["tags"]), k["rooms"], k["counts"], k["source"]))
    elif o.cmd == "save":
        k = save_kit(o.project, o.rooms.split(","), o.name, [t for t in o.tags.split(",") if t])
        print("saved %s (%s)" % (k["path"], k["counts"]))
    elif o.cmd == "place":
        _d, r = place_kit(o.project, o.kit, o.xyz, o.yaw, o.out, o.allow_overlap)
        print(json.dumps(r, indent=1))
    elif o.cmd == "seed":
        seed_kits()
    return 0


if __name__ == "__main__":
    sys.exit(main())
