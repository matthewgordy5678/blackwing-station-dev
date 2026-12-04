#!/usr/bin/env python3
"""
room_to_kronos.py - turn a room from the BO3 map export folder (room.json + <room>.obj) into the
prop-placement JSON that Kilo's prototype uses (data/spawn_bay_proto.json format), plus a
gameplay block for a later pass.

Kilo's files are not touched. Outputs:
  --room spawn_bay --out data/spawn_bay_proto_v2.json      one room
  --all                                                    every room of every map ->
                                                           data/rooms/<map>/<room>.json + data/rooms/index.json
  --gsc scripts/zm_blackwing_proto_v2.gsc                  also write the opt-in GSC loader with the room baked in
  --png X:/.../fit.png                                     top-down fit picture (Pillow)

How geometry becomes props
  * The OBJ "world" and "script_brushmodel_*" objects are split back into brushes: each brush is a closed
    convex mesh written consecutively, so triangles are collected until every edge is used twice.
  * Each brush -> its axis-aligned box (AABB), clipped to the room box +-32 (walls on room edges are kept,
    the 400-high wall tails above the ceiling are trimmed). Brushes that are not boxes (slanted faces) are
    flagged "approx": true.
  * World Builder only supports UNIFORM scale (setscale), so boxes are tiled with real BO7 pool models:
      thin slab (middle size >= 48)  -> PANEL  construction_hatch_metal_80x80, scaled, tiled on its plane
      thin/long bar (middle < 48)    -> BLOCK  pillar_concrete_64x256, scaled to the bar's width, stacked
    Model sizes are taken from the asset names; their exact bounds/pivots are NOT verified in-game.
  * Units: BO7 (IW engine) uses the same inch-based world units as BO3, so no unit conversion (1:1).
  * Coordinates: source records stay intact in BO3 Radiant space. Runtime records use one map-level transform
    from the saved Map Maker anchor when available, so every room and gameplay layer shares the same frame.
"""
import argparse, copy, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
from bo7_native.modular_room_adapter import (MapCoordinateTransform, resolve_map_source_anchor,
                                             transform_spatial_record)  # noqa: E402
EXPORT = bw_paths.map_export()
MAPS = {"blackwing": "blackwing_station", "mustafar": "mustafar", "harvest": "harvest_feast"}
PANEL = {"model": "construction_hatch_metal_80x80", "size": [80.0, 80.0, 4.0], "pivot": "center"}
BLOCK = {"model": "pillar_concrete_64x256", "size": [64.0, 64.0, 256.0], "pivot": "base_center"}
MAX_TILES_PER_BOX = 48
CLIP_PAD = 32.0
MIN_DIM = 2.0

# Clearance envelopes are deliberately conservative approximations, not collision data.
# Player structs use their exported 32-unit radius when present; respawn radii (1000/2000)
# describe a spawn region, so use the same 32-unit player radius for those points.
PLAYER_RADIUS = 32.0
PLAYER_MARGIN = 8.0
PLAYER_HEIGHT = 72.0
INTERACT_XY_RADIUS = 80.0
INTERACT_HEIGHT = 128.0
WALLBUY_XY_RADIUS = 48.0
WALLBUY_Z_BELOW = 56.0
WALLBUY_Z_ABOVE = 64.0


def key(p):
    return (round(p[0], 1), round(p[1], 1), round(p[2], 1))


def read_brushes(obj_path):
    """Return list of {'obj', 'mtl', 'pts'} brushes from world / script_brushmodel objects."""
    V = []
    obj = None
    mtl = None
    out = []
    cur = None
    edges = {}
    want = False
    with open(obj_path, "r", errors="replace") as f:
        for line in f:
            c = line[:2]
            if c == "v ":
                p = line.split()
                V.append(key((float(p[1]), float(p[2]), float(p[3]))))
            elif c == "o ":
                obj = line[2:].strip()
                want = obj == "world" or obj.startswith("script_brushmodel")
                cur = None
            elif line.startswith("usemtl"):
                mtl = line.split(None, 1)[1].strip()
            elif c == "f " and want:
                ids = [V[int(t.split("/")[0]) - 1] for t in line.split()[1:]]
                if cur is None:
                    cur = {"obj": obj, "mtl": {}, "pts": set()}
                    edges = {}
                    out.append(cur)
                cur["pts"].update(ids)
                cur["mtl"][mtl] = cur["mtl"].get(mtl, 0) + 1
                for i in range(len(ids)):
                    e = (ids[i], ids[(i + 1) % len(ids)])
                    e = e if e < (e[1], e[0]) else (e[1], e[0])
                    if edges.get(e):
                        del edges[e]
                    else:
                        edges[e] = 1
                if not edges:
                    cur = None
    return out


def brush_box(b):
    xs, ys, zs = zip(*b["pts"])
    lo = [min(xs), min(ys), min(zs)]
    hi = [max(xs), max(ys), max(zs)]
    corners = all(
        (p[0] in (lo[0], hi[0])) and (p[1] in (lo[1], hi[1])) and (p[2] in (lo[2], hi[2])) for p in b["pts"]
    )
    return lo, hi, not (corners and len(b["pts"]) <= 8)


def surface_of(lo, hi, bounds):
    d = [hi[i] - lo[i] for i in range(3)]
    t = d.index(min(d))
    if t == 2:
        mid = (lo[2] + hi[2]) / 2
        return "ceiling" if mid >= bounds["ceiling_z"] - 8 else "floor"
    return "wall"


def tile_axis(lo, hi, step):
    """centres of n tiles of length step covering [lo,hi] (last ones overlap)."""
    L = hi - lo
    n = max(1, int(math.ceil(L / step - 1e-6)))
    if n == 1:
        return [(lo + hi) / 2]
    a, b = lo + step / 2, hi - step / 2
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def box_to_props(lo, hi, surface, material, box_id):
    d = [hi[i] - lo[i] for i in range(3)]
    order = sorted(range(3), key=lambda i: d[i])
    t, m, l = order  # thin, middle, long axes
    props = []
    if d[m] >= 48:
        # PANEL: hatch 80x80 lying in the plane of axes (m, l); thickness axis t.
        s = min(4.0, max(0.2, d[m] / PANEL["size"][0]))
        while True:
            step = PANEL["size"][0] * s
            nm = math.ceil(d[m] / step - 1e-6)
            nl = math.ceil(d[l] / step - 1e-6)
            if nm * nl <= MAX_TILES_PER_BOX or s >= 16:
                break
            s *= 1.25
        step = PANEL["size"][0] * s
        if t == 2:
            ang = [0, 0, 0]
        elif t == 0:
            ang = [90, 0, 0]  # pitch 90: panel stands up, faces X
        else:
            ang = [90, 90, 0]  # yaw 90 then pitch 90: stands up, faces Y
        ct = (lo[t] + hi[t]) / 2
        for a in tile_axis(lo[m], hi[m], step):
            for b in tile_axis(lo[l], hi[l], step):
                o = [0, 0, 0]
                o[t], o[m], o[l] = ct, a, b
                props.append(_prop(PANEL["model"], o, ang, s, surface, material, box_id))
    else:
        # BLOCK: pillar 64x64x256, its long (Z) axis along the box's long axis l.
        s = max(0.05, max(d[t], d[m]) / BLOCK["size"][0])
        step = BLOCK["size"][2] * s
        if step < d[l] / MAX_TILES_PER_BOX:
            step = d[l] / MAX_TILES_PER_BOX
        n = max(1, math.ceil(d[l] / step - 1e-6))
        step = d[l] / n
        if l == 2:
            ang = [0, 0, 0]
        elif l == 0:
            ang = [90, 0, 0]   # pitch 90: model +Z -> world +X (grows from its base along +X)
        else:
            ang = [90, 90, 0]
        c = [(lo[i] + hi[i]) / 2 for i in range(3)]
        for k in range(n):
            o = list(c)
            o[l] = lo[l] + step * k  # base of each segment (pivot = base centre)
            props.append(_prop(BLOCK["model"], o, ang, s, surface, material, box_id))
    return props


def _prop(model, o, ang, s, surface, material, box_id):
    s = round(s, 3)
    return {
        "model": model,
        "origin": [round(o[0], 1), round(o[1], 1), round(o[2], 1)],
        "angles": list(ang),
        "scale": [s, s, s],
        "surface": surface,
        "material": material,
        "fit_box": box_id,
        "solid": True,
    }


def prop_bounds(p):
    """Conservative world AABB using the named pool-model dimensions/pivots above.

    The model dimensions and pivots are assumptions from asset names. The three
    rotations emitted by box_to_props are axis aligned; their bounds are handled
    explicitly here instead of attempting to infer arbitrary Euler rotations.
    """
    s = float(p["scale"][0])
    o = [float(x) for x in p["origin"]]
    ang = p["angles"]
    if p["model"] == PANEL["model"]:
        if ang == [0, 0, 0]:       # panel thickness along Z
            half = [40.0 * s, 40.0 * s, 2.0 * s]
        elif ang == [90, 0, 0]:    # panel thickness along X
            half = [2.0 * s, 40.0 * s, 40.0 * s]
        elif ang == [90, 90, 0]:   # panel thickness along Y
            half = [40.0 * s, 2.0 * s, 40.0 * s]
        else:
            raise ValueError("unexpected panel rotation: %r" % (ang,))
        center = o
    elif p["model"] == BLOCK["model"]:
        half_width = 32.0 * s
        half_length = 128.0 * s
        if ang == [0, 0, 0]:       # base pivot; long axis grows along +Z
            center = [o[0], o[1], o[2] + half_length]
            half = [half_width, half_width, half_length]
        elif ang == [90, 0, 0]:    # base pivot; long axis grows along +X
            center = [o[0] + half_length, o[1], o[2]]
            half = [half_length, half_width, half_width]
        elif ang == [90, 90, 0]:   # base pivot; long axis grows along +Y
            center = [o[0], o[1] + half_length, o[2]]
            half = [half_width, half_length, half_width]
        else:
            raise ValueError("unexpected block rotation: %r" % (ang,))
    else:
        raise ValueError("unexpected prototype model: %s" % p["model"])
    return [[center[i] - half[i] for i in range(3)],
            [center[i] + half[i] for i in range(3)]]


def clearance_volumes(rj, bounds):
    """Source-backed door and gameplay keep-outs plus documented player envelopes."""
    out = []
    for door in rj.get("doors", []):
        bbox = door.get("bbox")
        if bbox and len(bbox) == 2:
            out.append({"kind": "door", "name": door.get("script_flag") or door.get("target"),
                        "min": bbox[0], "max": bbox[1], "source": "doors[].bbox"})

    floor_z = float(bounds["floor_z"])
    for key_name in ("player_start_points", "player_respawn_points"):
        for index, point in enumerate(rj.get(key_name, [])):
            origin = point.get("origin")
            if not origin or len(origin) != 3:
                continue
            # Treat origin as feet-level world placement; player collision height is
            # approximated as 72 units. Ignore region-sized respawn radius metadata.
            radius = PLAYER_RADIUS + PLAYER_MARGIN
            out.append({"kind": "player", "name": "%s[%d]" % (key_name, index),
                        "min": [origin[0] - radius, origin[1] - radius, floor_z],
                        "max": [origin[0] + radius, origin[1] + radius,
                                max(floor_z, float(origin[2])) + PLAYER_HEIGHT],
                        "source": key_name + "[].origin; assumed radius=32+8, height=72"})

    for index, machine in enumerate(rj.get("perk_machines", [])):
        origin = machine.get("origin")
        if origin:
            r = INTERACT_XY_RADIUS
            out.append({"kind": "perk", "name": machine.get("targetname") or "perk[%d]" % index,
                        "min": [origin[0] - r, origin[1] - r, floor_z],
                        "max": [origin[0] + r, origin[1] + r, floor_z + INTERACT_HEIGHT],
                        "source": "perk_machines[].origin; assumed 80-unit radius, 128-unit height"})
    for index, buy in enumerate(rj.get("wall_buys", [])):
        origin = buy.get("origin")
        if origin:
            r = WALLBUY_XY_RADIUS
            out.append({"kind": "wall_buy", "name": buy.get("targetname") or "wall_buy[%d]" % index,
                        "min": [origin[0] - r, origin[1] - r,
                                max(floor_z, float(origin[2]) - WALLBUY_Z_BELOW)],
                        "max": [origin[0] + r, origin[1] + r,
                                float(origin[2]) + WALLBUY_Z_ABOVE],
                        "source": "wall_buys[].origin; assumed 48-unit radius, z -56/+64"})
    for index, box in enumerate(rj.get("mystery_box", [])):
        origin = box.get("origin")
        if origin:
            r = INTERACT_XY_RADIUS
            out.append({"kind": "mystery_box", "name": box.get("targetname") or "mystery_box[%d]" % index,
                        "min": [origin[0] - r, origin[1] - r, floor_z],
                        "max": [origin[0] + r, origin[1] + r, floor_z + INTERACT_HEIGHT],
                        "source": "mystery_box[].origin; assumed 80-unit radius, 128-unit height"})
    return out


def intersects(a, b):
    """Return whether two [min,max] AABBs overlap with positive volume."""
    return all(a[0][i] < b[1][i] and a[1][i] > b[0][i] for i in range(3))


def is_horizontal_boundary_panel(p):
    """Floor/ceiling panels are support/boundary surfaces, not doorway blockers."""
    return (p["model"] == PANEL["model"] and p["angles"] == [0, 0, 0]
            and p["surface"] in ("floor", "ceiling"))


def gameplay(rj):
    keep = ["connections", "doors", "door_brushes", "player_start_points", "player_respawn_points",
            "zombie_spawns", "perk_machines", "wall_buys", "mystery_box", "barricades", "ammo_crates", "prefabs",
            "volumes"]
    g = {k: rj.get(k, []) for k in keep}
    g["lights"] = [{"origin": l.get("origin"), "color": l.get("_color"), "radius": l.get("radius")}
                   for l in rj.get("lights", [])]
    return g


def convert_room(map_dir, room):
    rdir = os.path.join(EXPORT, map_dir, "rooms", room)
    rj = json.load(open(os.path.join(rdir, "room.json"), encoding="utf-8"))
    b = rj["bounds"]
    obj = os.path.join(rdir, room + ".obj")
    brushes = read_brushes(obj) if os.path.exists(obj) else []
    clo = [b["x0"] - CLIP_PAD, b["y0"] - CLIP_PAD, b["floor_z"] - CLIP_PAD]
    chi = [b["x1"] + CLIP_PAD, b["y1"] + CLIP_PAD, b["ceiling_z"] + CLIP_PAD]
    boxes, props = [], []
    for br in brushes:
        lo, hi, approx = brush_box(br)
        lo = [max(lo[i], clo[i]) for i in range(3)]
        hi = [min(hi[i], chi[i]) for i in range(3)]
        if any(hi[i] - lo[i] < MIN_DIM * (0 if i == 0 else 0) for i in range(3)) or any(hi[i] <= lo[i] for i in range(3)):
            continue
        if sorted(hi[i] - lo[i] for i in range(3))[1] < MIN_DIM:
            continue
        mat = max(br["mtl"], key=br["mtl"].get)
        door = br["obj"][len("script_brushmodel_"):].rsplit("_", 1)[0] if br["obj"] != "world" else None
        surf = "door" if door else surface_of(lo, hi, b)
        bid = len(boxes)
        boxes.append({"id": bid, "min": lo, "max": hi, "surface": surf, "material": mat, "approx": approx,
                      "door": door})
        made = box_to_props(lo, hi, surf, mat, bid)
        # Shift horizontal slab centers to the room side of the source boundary.
        # PANEL is center-pivoted and its named thickness is 4 units before scale.
        for p in made:
            if p["model"] == PANEL["model"] and p["angles"] == [0, 0, 0]:
                half_thickness = PANEL["size"][2] * p["scale"][0] / 2.0
                if surf == "floor":
                    p["origin"][2] = round(b["floor_z"] + half_thickness, 1)
                elif surf == "ceiling":
                    p["origin"][2] = round(b["ceiling_z"] - half_thickness, 1)
        props.extend(made)
    clearance = clearance_volumes(rj, b)
    kept_props = []
    removed = []
    for p in props:
        # A floor/ceiling panel may meet a volume at its boundary while remaining
        # the required walkable/overhead surface. Filter actual obstruction models.
        if is_horizontal_boundary_panel(p):
            kept_props.append(p)
            continue
        pb = prop_bounds(p)
        hit = next((c for c in clearance if intersects(pb, [c["min"], c["max"]])), None)
        if hit:
            removed.append({"fit_box": p["fit_box"], "model": p["model"], "clearance": hit["name"],
                            "clearance_kind": hit["kind"]})
        else:
            kept_props.append(p)
    props = kept_props
    cx, cy = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
    big_models = [m for m in rj.get("models", [])]
    return {
        "format": "blackwing_proto v2 (Kilo's spawn_bay_proto.json keys + extras)",
        "room_id": room,
        "room_name": rj.get("display_name"),
        "map": rj.get("map"),
        "zone": rj.get("zone"),
        "box": [b["x0"], b["y0"], b["x1"], b["y1"]],
        "floor_z": b["floor_z"],
        "ceiling": b["ceiling_z"],
        "open_sky": rj.get("open_sky"),
        "floor_material": (rj.get("sheet_row") or {}).get("floor_material", "unknown"),
        "wall_material": (rj.get("sheet_row") or {}).get("wall_material", "unknown"),
        "source_map": rdir,
        "units": "inches (BO3 unit == BO7 unit, 1:1, Z up, BO3 Radiant world coordinates)",
        "anchor": [cx, cy, b["floor_z"]],
        "prop_library": {"panel": PANEL, "block": BLOCK,
                         "note": "uniform scale only (World Builder setscale); dimensions and pivots inferred from asset names, unverified"},
        "brush_count": len(brushes),
        "fit_box_count": len(boxes),
        "prop_count": len(props),
        "fit_boxes": boxes,
        "props": props,
        "clearance_policy": {
            "volumes": clearance,
            "removed_prop_count": len(removed),
            "removed_props": removed,
            "assumptions": [
                "Panel is centered, 80x80x4 before uniform scale; block uses 64x64x256 before scale with a base-center pivot.",
                "Player origins are treated as feet-level; clearance is 32+8 units in XY and 72 units tall.",
                "Respawn region radius fields are ignored as physical body radii.",
                "Perk and Mystery Box clearance is 80 units in XY and 128 units high; wall-buy is 48 units in XY and 56/64 units below/above its origin.",
                "Horizontal floor and ceiling panels remain as support/boundary surfaces even where their AABBs touch a keep-out volume."
            ]
        },
        "gameplay": gameplay(rj),
        "bo3_models": [{"model": m["model"], "origin": m["origin"], "angles": m.get("angles_pyr"),
                        "scale": m.get("scale")} for m in big_models],
        "bo3_models_without_source": rj.get("models_without_source", []),
    }


def map_extent_anchor(rooms):
    """Return one stable source-space origin shared by every room in a map."""
    boxes = [r.get("box") for r in rooms if isinstance(r.get("box"), (list, tuple)) and len(r["box"]) == 4]
    if not boxes:
        return [0.0, 0.0, 0.0]
    return [(min(float(b[0]) for b in boxes) + max(float(b[2]) for b in boxes)) / 2.0,
            (min(float(b[1]) for b in boxes) + max(float(b[3]) for b in boxes)) / 2.0,
            0.0]


def configured_map_anchor(map_name, rooms, config=None, *, project_root=None):
    """Prefer an explicit transform or Map Maker BO3 anchor; use bounds center only as a labeled fallback."""
    values = dict(config or {})
    return resolve_map_source_anchor(
        map_name, project_root=project_root, explicit=values.get("source_origin"),
        fallback=map_extent_anchor(rooms), fallback_basis="bounds_center_fallback")


def coordinate_transform_for_room(room, config=None, *, shared_anchor=None):
    """Build the common map transform; defaults preserve the original 1:1 room workflow."""
    anchor = tuple(float(v) for v in (shared_anchor if shared_anchor is not None else room["anchor"]))
    values = dict(config or {})
    values.setdefault("source_origin", list(anchor))
    values.setdefault("host_anchor", list(anchor))
    values.setdefault("position_offset", [0.0, 0.0, 0.0])
    values.setdefault("yaw_degrees", 0.0)
    values.setdefault("unit_scale", 1.0)
    values.setdefault("source_unit", "BO3_game_unit")
    values.setdefault("target_unit", "BO7_game_unit")
    values.setdefault("source_frame", "BO3_Radiant_Z_up")
    values.setdefault("target_frame", "BO7_host_anchor_relative_unverified")
    return MapCoordinateTransform.from_dict(values)


def transform_room_package(room, transform, *, source_origin_basis=None):
    """Add target-frame placements without replacing the original BO3 room data."""
    result = copy.deepcopy(room)
    b = room["box"]
    source_bounds = [float(b[0]), float(b[1]), float(room["floor_z"]),
                     float(b[2]), float(b[3]), float(room["ceiling"])]
    target_bounds = transform.transform_bounds(source_bounds)
    result["source_room_dimensions"] = [float(b[2]) - float(b[0]),
                                        float(b[3]) - float(b[1]),
                                        float(room["ceiling"]) - float(room["floor_z"])]
    result["runtime_bounds"] = target_bounds
    result["coordinate_transform"] = transform.to_dict()
    result["source_origin_basis"] = source_origin_basis or "explicit_transform_or_room_anchor"
    result["runtime_anchor"] = list(transform.host_anchor)
    result["runtime_anchor_mode"] = "player_origin_or_explicit_world_anchor"

    runtime_props = []
    for source in room.get("props", []):
        item = copy.deepcopy(source)
        point = transform.transform_point(source["origin"])
        item["source_origin"] = list(source["origin"])
        item["origin"] = list(point)
        item["runtime_offset"] = [point[i] - transform.host_anchor[i] for i in range(3)]
        item["source_angles"] = copy.deepcopy(source.get("angles", [0.0, 0.0, 0.0]))
        item["angles"] = transform.transform_angles(item["source_angles"])
        source_scale = source.get("scale", [1.0, 1.0, 1.0])
        base_scale = float(source_scale[0] if isinstance(source_scale, (list, tuple)) else source_scale)
        item["source_scale"] = copy.deepcopy(source_scale)
        item["scale"] = [base_scale * transform.unit_scale] * 3
        runtime_props.append(item)
    result["runtime_props"] = runtime_props
    result["runtime_gameplay"] = transform_spatial_record(room.get("gameplay", {}), transform)
    result["runtime_bo3_models"] = transform_spatial_record(room.get("bo3_models", []), transform)

    collision = []
    for source in room.get("fit_boxes", []):
        lo, hi = source.get("min"), source.get("max")
        if not (isinstance(lo, (list, tuple)) and isinstance(hi, (list, tuple))
                and len(lo) == 3 and len(hi) == 3):
            continue
        bounds = transform.transform_bounds([*lo, *hi])
        center = [(bounds[i] + bounds[i + 3]) / 2.0 for i in range(3)]
        half = [(bounds[i + 3] - bounds[i]) / 2.0 for i in range(3)]
        collision.append({"id": source.get("id"), "min": bounds[:3], "max": bounds[3:],
                          "center": center, "half": half,
                          "representation": "transformed_aabb_overapproximation",
                          "source_fit_box": source.get("id")})
    result["runtime_collision_bounds"] = collision
    result["runtime_coordinate_status"] = "prepared_offline_runtime_unverified"
    return result


def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def write_gsc(path, room):
    a = room.get("runtime_anchor", room["anchor"])
    host = tuple(float(v) for v in a)
    props = room.get("runtime_props") or room["props"]
    rows = []
    for p in props:
        o = p.get("runtime_offset")
        if o is None:
            o = [p["origin"][i] - host[i] for i in range(3)]
        angles = p.get("angles", [0.0, 0.0, 0.0])
        scale = p.get("scale", [1.0, 1.0, 1.0])
        rows.append('"%s,%.1f,%.1f,%.1f,%g,%g,%g,%g"' % (p["model"], o[0], o[1], o[2],
                                                        angles[0], angles[1], angles[2], scale[0]))
    data = "\n        ".join("rows[rows.size] = %s;" % r for r in rows)
    src = (GSC_TEMPLATE.replace("@ROOM@", room["room_id"])
           .replace("@COUNT@", str(len(rows)))
           .replace("@DATA@", data)
           .replace("@AX@", "%.1f" % a[0])
           .replace("@AY@", "%.1f" % a[1])
           .replace("@AZ@", "%.1f" % a[2]))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(src)


GSC_TEMPLATE = r'''// zm_blackwing_proto_v2.gsc  (GENERATED by tools/room_to_kronos.py - do not hand edit)
// Opt-in v2 room loader for the Blackwing BO7 prototype. Kilo's zm_blackwing_proto.gsc / Lua loader are
// unchanged and stay the default. Nothing happens unless the dvar bw_proto_v2 is set to 1:
//   console:  set bw_proto_v2 1        (spawns room "@ROOM@", @COUNT@ props, around the host player)
//             set bw_proto_v2 0        (removes them)
//   optional: set bw_proto_v2_anchor world   (use the BO3 world coordinates instead of the player position)
// Each row: model,dx,dy,dz,pitch,yaw,roll,uniform_scale (one shared map anchor; target-frame offsets).

autoexec bw_proto_v2_autoexec()
{
    level thread bw_proto_v2_watch();
}

bw_proto_v2_rows()
{
    rows = [];
        @DATA@
    return rows;
}

bw_proto_v2_watch()
{
    level.bw_proto_v2_props = [];
    level.bw_proto_v2_on = int("0");
    for (;;)
    {
        wait 1;
        level.bw_proto_v2_want = getdvarint(@"bw_proto_v2", int("0"));
        if (level.bw_proto_v2_want == 1 && !level.bw_proto_v2_on)
        {
            bw_proto_v2_spawn();
        }
        else if (level.bw_proto_v2_want != 1 && level.bw_proto_v2_on)
        {
            bw_proto_v2_clear();
        }
    }
}

bw_proto_v2_spawn()
{
    if (!isdefined(level.players) || level.players.size == int("0"))
    {
        return;
    }
    base = level.players[int("0")].origin;
    if (getdvar(@"bw_proto_v2_anchor", "player") == "world")
    {
        base = (@AX@, @AY@, @AZ@);
    }
    rows = bw_proto_v2_rows();
    for (i = int("0"); i < rows.size; i++)
    {
        f = strtok(rows[i], ",");
        m = spawn("script_model", base + (float(f[1]), float(f[2]), float(f[3])));
        if (!isdefined(m))
        {
            continue;
        }
        m setmodel(f[int("0")]);
        m.angles = (float(f[4]), float(f[5]), float(f[6]));
        if (float(f[7]) != 1)
        {
            m setscale(float(f[7]));
        }
        m solid();
        level.bw_proto_v2_props[level.bw_proto_v2_props.size] = m;
    }
    level.bw_proto_v2_on = 1;
    iprintln("[BlackwingProto v2] @ROOM@: spawned " + level.bw_proto_v2_props.size + " props");
}

bw_proto_v2_clear()
{
    foreach (m in level.bw_proto_v2_props)
    {
        if (isdefined(m))
        {
            m delete();
        }
    }
    level.bw_proto_v2_props = [];
    level.bw_proto_v2_on = int("0");
    iprintln("[BlackwingProto v2] cleared");
}
'''


def render_png(room, path):
    from PIL import Image, ImageDraw
    b = room["box"]
    pad = 96
    x0, y0, x1, y1 = b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad
    W = 1100
    sc = W / max(x1 - x0, y1 - y0)
    H = int((y1 - y0) * sc) + 40
    img = Image.new("RGB", (int((x1 - x0) * sc) * 2 + 30, H), (250, 250, 250))
    d = ImageDraw.Draw(img)
    off2 = int((x1 - x0) * sc) + 30

    def P(x, y, ox=0):
        return (ox + (x - x0) * sc, 30 + (y1 - y) * sc)

    # left: OBJ brush outlines (raw brushes, unclipped), right: prop boxes
    for i, ox in enumerate((0, off2)):
        d.rectangle([P(b[0], b[3], ox), P(b[2], b[1], ox)], outline=(0, 0, 255), width=2)
    d.text((5, 5), "OBJ brushes (grey=floor/ceiling, black=walls, red=doors), blue = room box", fill=(0, 0, 0))
    d.text((off2 + 5, 5), "v2 props: %d (footprints, green=panel, orange=block); grey = OBJ outline" % room["prop_count"],
           fill=(0, 0, 0))
    for bx in room["fit_boxes"]:
        lo, hi = bx["min"], bx["max"]
        col = {"door": (220, 0, 0), "wall": (0, 0, 0)}.get(bx["surface"], (170, 170, 170))
        for ox in (0, off2):
            d.rectangle([P(lo[0], hi[1], ox), P(hi[0], lo[1], ox)], outline=col if ox == 0 else (200, 200, 200),
                        width=2 if ox == 0 else 1)
    for p in room["props"]:
        o, s = p["origin"], p["scale"][0]
        if p["model"] == PANEL["model"]:
            h = PANEL["size"][0] * s / 2
            if p["angles"][0] == 0:
                ex, ey = h, h
            elif p["angles"][1] == 0:
                ex, ey = 2, h
            else:
                ex, ey = h, 2
            col = (0, 160, 0)
            cx, cy = o[0], o[1]
        else:
            h = BLOCK["size"][0] * s / 2
            L = BLOCK["size"][2] * s
            col = (230, 120, 0)
            if p["angles"][0] == 0:
                ex, ey, cx, cy = h, h, o[0], o[1]
            elif p["angles"][1] == 0:
                ex, ey, cx, cy = L / 2, h, o[0] + L / 2, o[1]
            else:
                ex, ey, cx, cy = h, L / 2, o[0], o[1] + L / 2
        d.rectangle([P(cx - ex, cy + ey, off2), P(cx + ex, cy - ey, off2)], outline=col, width=1)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    img.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default="blackwing", choices=list(MAPS))
    ap.add_argument("--room", default="spawn_bay")
    ap.add_argument("--out")
    ap.add_argument("--gsc")
    ap.add_argument("--png")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--rooms-dir", default=os.path.join(os.path.dirname(__file__), "..", "data", "rooms"))
    ap.add_argument("--transform-config", help="JSON using blackwing.map-coordinate-transform/1 fields")
    a = ap.parse_args(argv)
    transform_config = {}
    if a.transform_config:
        with open(a.transform_config, encoding="utf-8-sig") as f:
            transform_config = json.load(f)
    if a.all:
        index = {"format": "blackwing_proto v2", "maps": {}}
        for mdir, mname in MAPS.items():
            rroot = os.path.join(EXPORT, mdir, "rooms")
            ent = []
            raw_rooms = []
            for room in sorted(os.listdir(rroot)):
                if room.startswith("_") or not os.path.exists(os.path.join(rroot, room, "room.json")):
                    continue
                r = convert_room(mdir, room)
                raw_rooms.append(r)
            map_config = transform_config.get("maps", {}).get(mname, transform_config) if isinstance(transform_config, dict) else {}
            bounds_center = map_extent_anchor(raw_rooms)
            c, anchor_basis = configured_map_anchor(mname, raw_rooms, map_config)
            map_transform = coordinate_transform_for_room(raw_rooms[0], map_config, shared_anchor=c) if raw_rooms else None
            for r in raw_rooms:
                placed = transform_room_package(r, map_transform, source_origin_basis=anchor_basis) if map_transform else r
                write_json(os.path.join(a.rooms_dir, mname, r["room_id"] + ".json"), placed)
                ent.append({"room": r["room_id"], "name": r["room_name"], "zone": r["zone"], "file": mname + "/" + r["room_id"] + ".json",
                            "box": r["box"], "floor_z": r["floor_z"], "brushes": r["brush_count"],
                            "props": r["prop_count"], "source_room_dimensions": placed.get("source_room_dimensions"),
                            "coordinate_transform": placed.get("coordinate_transform")})
                print(mname, r["room_id"], r["brush_count"], r["prop_count"])
            index["maps"][mname] = {"export_dir": mdir, "map_anchor": c, "map_anchor_basis": anchor_basis,
                                    "map_bounds_center": bounds_center,
                                    "coordinate_transform": map_transform.to_dict() if map_transform else None, "rooms": ent,
                                    "room_count": len(ent), "prop_total": sum(e["props"] for e in ent)}
        write_json(os.path.join(a.rooms_dir, "index.json"), index)
        return
    r = convert_room(a.map, a.room)
    map_config = transform_config.get("maps", {}).get(MAPS[a.map], transform_config) if isinstance(transform_config, dict) else {}
    source_anchor, anchor_basis = configured_map_anchor(MAPS[a.map], [r], map_config)
    tx = coordinate_transform_for_room(r, map_config, shared_anchor=source_anchor)
    r = transform_room_package(r, tx, source_origin_basis=anchor_basis)
    if a.out:
        write_json(a.out, r)
    if a.gsc:
        write_gsc(a.gsc, r)
        src = open(a.gsc, encoding="utf-8").read()
        src = src.replace("@AX@", "%g" % r["runtime_anchor"][0]).replace("@AY@", "%g" % r["runtime_anchor"][1]).replace(
            "@AZ@", "%g" % r["runtime_anchor"][2])
        open(a.gsc, "w", encoding="utf-8", newline="\n").write(src)
    if a.png:
        render_png(r, a.png)
    print(a.room, "brushes", r["brush_count"], "boxes", r["fit_box_count"], "props", r["prop_count"])


if __name__ == "__main__":
    main()
