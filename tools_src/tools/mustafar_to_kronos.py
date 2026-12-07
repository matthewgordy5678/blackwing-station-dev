"""mustafar_to_kronos.py - build the Mustafar layout for BO7 Kowakujo (zm_sat_hornet) through Kronos.

Reads <map_export>\\mustafar\\rooms\\<room>\\room.json and writes:
  cod25\\kronos\\mods\\blackwing_rooms\\scripts\\zm_blackwing_mustafar.gsc   (layers, see header there)
  blackwing_bo7_prototype\\mustafar_layout.png                              (top-down plan)
  blackwing_bo7_prototype\\data\\mustafar_layer2_plan.json                   (bo3_models -> closest BO7 model)

Every BO7 model used is checked against the models Forge Tools says load on zm_sat_hornet
("Every mode" + "Zombies: all maps" + "Zombies: zm_sat_hornet" sections of zm_builder_models_post.lua).
Run:  python -I tools\\mustafar_to_kronos.py
"""
import argparse, json, math, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
from bo7_native.modular_room_adapter import MapCoordinateTransform  # noqa: E402
EXPORT = os.path.join(bw_paths.map_export(), "mustafar", "rooms")
KRONOS = bw_paths.kronos_mods()
PROTO = bw_paths.workbench()
OUT_GSC = os.path.join(KRONOS, r"blackwing_rooms\scripts\zm_blackwing_mustafar.gsc")
OUT_PNG = os.path.join(PROTO, "mustafar_layout.png")
OUT_L2 = os.path.join(PROTO, r"data\mustafar_layer2_plan.json")
MAP = "zm_sat_hornet"   # Kowakujo

# Key areas: landing pad start -> ramp -> halls -> control (PaP) -> control middle -> stairs -> control02 (power)
# plus the obsidian catwalk and the east lava stairs/hall.
ROOMS = ["hangar", "pad_overlook", "hangar_ramp", "hangar_halls", "hall_ribbed_1", "control",
         "control_middle", "control2_stairs", "control02", "walkway", "lava_stairs", "lava_hall"]

ORIGIN = (-960.0, -3520.0, 128.0)   # The room.json frame's start point (installed blackwing_rooms frame; MUSTAFAR-ANCHOR-220b).

# Floor panel: me_corrugated_metal4x8, 48 x 1.5 x 96 with the 96 along LOCAL Z (LOD0 lo (-24,-1,-48) hi (24,0.5,48), data/assets/index.json).
# MUSTAFAR-FLOOR-216b (Dependency, 12-07; same fix as STATION-FLOOR-214): angles (0,0,0) stood it upright; roll 90 lays it flat
# (96 along y) and its top is then 0.5 x scale above the row z, so z = floor_z - FLOOR_TOP x scale puts the walk surface at floor_z.
FLOOR = "me_corrugated_metal4x8"; FLOOR_W, FLOOR_L, FLOOR_S = 48.0, 96.0, 8.0   # -> 384 x 768 tiles
FLOOR_ROLL, FLOOR_TOP = 90, 0.5
POST = "jup_pillar_stone_ornate_24x24x128"; POST_STEP = 640.0                     # room edge posts
DOOR = "t10_zm_door_metal_gate_01"
MARK = {"start": "prop_flag_neutral", "perk": "sat_zm_large_ammo_crate", "wallbuy": "military_dom_flag_neutral",
        "box": "military_loot_crate_01_br", "pap": "sat_storage_steel_drum_rusted_01",
        "power": "decor_barrel_metal_rusty_01"}

# Layer 2: BO3 prop -> closest BO7 model loaded on Kowakujo (buildings zm_mus_bldg_* are the shell = layer 1 job).
L2MAP = {"zm_mus_prop_crate": "military_crate_large_stackable_02", "p7_crate_plastic_tech_01": "sat_storage_crate_commercial_tech_03",
         "p7_crate_plastic_tech_02": "sat_storage_crate_commercial_tech_03", "zm_mus_prop_holotable": "t10_electronics_console_control_med_b_01_noplayercoll",
         "zm_mus_prop_holotable_damaged": "t10_electronics_console_control_med_b_01_noplayercoll", "zm_mus_prop_console": "sat_electronics_server_console_resort_01",
         "p7_computer_mobile_military_open": "sat_electronics_server_console_resort_02", "p7_cai_sign_inteactive_kiosk": "sat_electronics_server_console_resort_03",
         "p7_zm_der_handheld_radio": "sat_storage_steel_drum_rusted_01"}


def loadable():
    with open(os.path.join(KRONOS, r"forge_tool\lua\zm_builder_models_post.lua"), encoding="utf-8") as f:
        t = f.read()
    pool = t.split("pool=[==[", 1)[1].split("]==]", 1)[0].strip("\n").split("\n")
    a = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"; b = {c: i for i, c in enumerate(a)}
    s = set()
    for name, _k, _n, c in re.findall(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9A-Za-z]*)"', t):
        if name in ("Every mode", "Zombies: all maps", "Zombies: " + MAP):
            s.update(pool[b[c[j]] * 3844 + b[c[j + 1]] * 62 + b[c[j + 2]]] for j in range(0, len(c) - 2, 3))
    return s


def map_project_origin(project_root=None):
    """MUSTAFAR-ANCHOR-220b: the source origin of the export room.json frame every row here is built from.

    The rows use room.json bounds (hangar floor_z 128), so the origin is that frame's start point ORIGIN, the frame of the
    installed blackwing_rooms Mustafar. The saved Map Maker anchor (data/maps/imp_mustafar.json, measured from the OBJ:
    -944,-3504,118) belongs to the Map Maker / import-pack frame; using it here moved every row by (-16,-16,+10).
    A --transform-config source_origin still overrides this. project_root is kept for callers and is not read."""
    return list(ORIGIN), "room_json_start_frame"


def build_coordinate_transform(config=None, *, project_root=None):
    """Build the shared transform for every generated Mustafar surface and gameplay placement."""
    values = dict(config or {})
    default_origin, _origin_basis = map_project_origin(project_root)
    values.setdefault("source_origin", default_origin)
    values.setdefault("host_anchor", default_origin)
    values.setdefault("position_offset", [0.0, 0.0, 0.0])
    values.setdefault("yaw_degrees", 0.0)
    values.setdefault("unit_scale", 1.0)
    values.setdefault("source_unit", "BO3_game_unit")
    values.setdefault("target_unit", "BO7_game_unit")
    values.setdefault("source_frame", "BO3_Radiant_Z_up")
    values.setdefault("target_frame", "BO7_host_anchor_relative_unverified")
    return MapCoordinateTransform.from_dict(values)


def uniform_scale(value):
    """Read Radiant scalar/vector/string scale values without losing the first authored axis."""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else 1.0
    elif isinstance(value, str):
        parts = value.replace(",", " ").split()
        value = parts[0] if parts else 1.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 1.0


def row(model, x, y, z, p=0, yw=0, r=0, sc=1.0, coordinate_transform=None):
    transform = coordinate_transform or build_coordinate_transform()
    target = transform.transform_point((x, y, z))
    relative = tuple(target[i] - transform.host_anchor[i] for i in range(3))
    angles = transform.transform_angles((p, yw, r))
    scale = float(sc) * transform.unit_scale
    return "%s,%.1f,%.1f,%.1f,%g,%g,%g,%g" % (
        model, *relative, angles[0], angles[1], angles[2], scale)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Prepare the hybrid Mustafar host-map package using the shared map transform.")
    ap.add_argument("--transform-config", help="JSON map-coordinate-transform/1 contract")
    ap.add_argument("--output-gsc", default=OUT_GSC, help="Generated script path (default: legacy configured path)")
    ap.add_argument("--output-png", default=OUT_PNG, help="Generated source-layout preview path")
    ap.add_argument("--output-layer2", default=OUT_L2, help="Generated source/runtime model placement report")
    args = ap.parse_args(argv)
    transform_config = {}
    if args.transform_config:
        with open(args.transform_config, encoding="utf-8-sig") as f:
            transform_config = json.load(f)
    _source_origin, source_origin_basis = map_project_origin()
    if transform_config.get("source_origin") is not None:
        source_origin_basis = "explicit_transform_config"
    coordinate_transform = build_coordinate_transform(transform_config)
    ok = loadable()
    rooms = {}
    for room in ROOMS:
        with open(os.path.join(EXPORT, room, "room.json"), encoding="utf-8") as f:
            rooms[room] = json.load(f)
    floor, marks, props, l2plan, boxes = [], [], [], [], []
    tw, tl = FLOOR_W * FLOOR_S, FLOOR_L * FLOOR_S
    for name, d in rooms.items():
        b = d["bounds"]; x0, y0, x1, y1, fz = b["x0"], b["y0"], b["x1"], b["y1"], b["floor_z"]
        nx, ny = max(1, math.ceil((x1 - x0) / tw)), max(1, math.ceil((y1 - y0) / tl))
        # one row of thinner tiles for narrow rooms: shrink the scale so the floor never overhangs much
        for i in range(nx):
            for j in range(ny):
                cx = x0 + (i + 0.5) * (x1 - x0) / nx; cy = y0 + (j + 0.5) * (y1 - y0) / ny
                sc = round(min(FLOOR_S, (x1 - x0) / nx / FLOOR_W * 1.02, (y1 - y0) / ny / FLOOR_L * 1.02), 2)
                floor.append(row(FLOOR, cx, cy, fz - FLOOR_TOP * sc, 0, 0, FLOOR_ROLL, sc, coordinate_transform))
                boxes.append(("floor", cx - FLOOR_W * sc / 2, cy - FLOOR_L * sc / 2, cx + FLOOR_W * sc / 2, cy + FLOOR_L * sc / 2))
        # edge posts (corners + every POST_STEP), outline the room footprint
        for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            n = max(1, int(math.hypot(bx - ax, by - ay) // POST_STEP))
            for k in range(n):
                px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
                floor.append(row(POST, px, py, fz, coordinate_transform=coordinate_transform)); boxes.append(("post", px - 16, py - 16, px + 16, py + 16))
        for dr in d["doors"]:
            o = dr["origin"]; marks.append(("door", dr.get("zombie_cost", "?"), o, fz))
        for p in d["perk_machines"]:
            marks.append(("perk", p.get("perk"), p["origin"], fz))
        for w in d["wall_buys"]:
            marks.append(("wallbuy", w.get("zombie_weapon_upgrade") or w.get("weapon") or w.get("model", "?"), w["origin"], fz))
        for m in d["mystery_box"]:
            if m.get("classname", "").startswith("zbarrier"): marks.append(("box", "950", m["origin"], fz))
        for pf in d["prefabs"]:
            if "weapon_upgrade" in pf["model"]: marks.append(("pap", "pack_a_punch", pf["origin"], fz))
            if "power_switch" in pf["model"]: marks.append(("power", "power_switch", pf["origin"], fz))
        if d["player_start_points"]:
            marks.append(("start", "initial_spawn", list(coordinate_transform.source_origin), fz))
        for m in d["models"]:
            to = L2MAP.get(m["model"])
            if m["model"].startswith("zm_mus_bldg_"): continue
            mapped = coordinate_transform.transform_point(m["origin"])
            l2plan.append({"room": name, "bo3_model": m["model"], "origin": m["origin"],
                           "angles": m["angles_pyr"], "bo7_model": to,
                           "runtime_position": list(mapped),
                           "runtime_offset": [mapped[i] - coordinate_transform.host_anchor[i] for i in range(3)],
                           "runtime_angles": coordinate_transform.transform_angles(m["angles_pyr"]),
                           "runtime_scale": uniform_scale(m.get("scale", 1.0)) * coordinate_transform.unit_scale,
            "coordinate_transform": {**coordinate_transform.to_dict(),
                                     "source_anchor_basis": source_origin_basis}})
            if to:
                o = m["origin"]; z = o[2] if o[2] > fz - 64 else fz
                props.append(row(to, o[0], o[1], z, *m["angles_pyr"], coordinate_transform=coordinate_transform))
    mrows, mdata = [], []
    for kind, what, o, fz in marks:
        z = o[2] if o[2] > fz - 64 else fz
        model = DOOR if kind == "door" else MARK[kind]
        mrows.append(row(model, o[0], o[1], z, coordinate_transform=coordinate_transform))
        mapped = coordinate_transform.transform_point((o[0], o[1], z))
        relative = [mapped[i] - coordinate_transform.host_anchor[i] for i in range(3)]
        mdata.append("%s,%s,%.1f,%.1f,%.1f" % (kind, what, *relative))
        boxes.append((kind, o[0] - 24, o[1] - 24, o[0] + 24, o[1] + 24))
    used = {r.split(",")[0] for r in floor + mrows + props}
    bad = sorted(used - ok)
    assert not bad, "not loadable on %s: %s" % (MAP, bad)
    print("floor plan", len(floor), "markers", len(mrows), "props", len(props))
    write_gsc(floor, mrows, props, mdata, coordinate_transform, args.output_gsc,
              source_origin_basis=source_origin_basis)
    os.makedirs(os.path.dirname(os.path.abspath(args.output_layer2)), exist_ok=True)
    with open(args.output_layer2, "w", encoding="utf-8") as f:
        json.dump(l2plan, f, indent=1)
    render(rooms, boxes, args.output_png)


def arr(name, rows):
    return "%s()\n{\n    return [\n%s\n    ];\n}\n" % (name, ",\n".join('        "%s"' % r for r in rows))


def write_gsc(floor, mrows, props, mdata, coordinate_transform=None, output_path=None,
              *, source_origin_basis="unspecified"):
    coordinate_transform = coordinate_transform or build_coordinate_transform()
    output_path = output_path or OUT_GSC
    n1, n2, n3 = len(floor), len(mrows), len(props)
    hdr = """// zm_blackwing_mustafar.gsc  (GENERATED by blackwing_bo7_prototype/tools/mustafar_to_kronos.py - do not hand edit)
// Mustafar (our BO3 map 2) rebuilt from BO7 props on top of Kowakujo (%(map)s), in switchable layers.
// Only runs on %(map)s (set bw_mustafar_anymap 1 to allow any map). Console / menu dvars:
//   set bw_mustafar 1          layer 1 FLOOR PLAN: %(n1)d props (floors at the real room sizes + edge posts)
//   set bw_mustafar_marks 1    gameplay markers: %(n2)d props (start, perks, wall-buys, box, PaP, power, doors)
//   set bw_mustafar_props 1    layer 2 ASSETS (first pass): %(n3)d props (crates/consoles/holotables)
//   set <dvar> 0               removes that layer
//   set bw_mustafar_anchor "x y z"   place the BO3 landing-pad start at these world coords (default: host position,
//                                    read once when the first layer spawns; set all layers 0 to re-anchor)
// Row: model,dx,dy,dz,pitch,yaw,roll,scale  (offset from the shared map anchor).
// Gameplay data rows: kind,what,dx,dy,dz  (for the gameplay pass; doors carry their BO3 cost).
// Shared transform: source=%(source)s host=%(host)s offset=%(offset)s yaw=%(yaw)g scale=%(scale)g.
// Source anchor basis: %(anchor_basis)s.
""" % dict(map=MAP, n1=n1, n2=n2, n3=n3,
           source=" ".join("%g" % v for v in coordinate_transform.source_origin),
           host=" ".join("%g" % v for v in coordinate_transform.host_anchor),
           offset=" ".join("%g" % v for v in coordinate_transform.position_offset),
           yaw=coordinate_transform.yaw_degrees, scale=coordinate_transform.unit_scale,
           anchor_basis=source_origin_basis)
    body = """
autoexec bw_mustafar_autoexec()
{
    level thread bw_mustafar_watch();
}

bw_mustafar_map_ok()
{
    m = getdvar(@"mapname", "");
    if (isdefined(level.script) && level.script != "")
    {
        m = level.script;
    }
    level.bw_mus_mapok = int("0");
    if (m == "%(map)s" || getdvarint(@"bw_mustafar_anymap", 0) == 1)
    {
        level.bw_mus_mapok = int("1");
    }
}

bw_mustafar_watch()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    level.bw_mus_props = [];
    level.bw_mus_props[0] = [];
    level.bw_mus_props[1] = [];
    level.bw_mus_props[2] = [];
    level.bw_mus_on = [];
    level.bw_mus_on[0] = 0;
    level.bw_mus_on[1] = 0;
    level.bw_mus_on[2] = 0;
    level.bw_mus_anchored = int("0");
    for (;;)
    {
        wait 1;
        bw_mustafar_map_ok();
        if (level.bw_mus_mapok != 1)
        {
            continue;
        }
        bw_mustafar_layer(0, getdvarint(@"bw_mustafar", 0));
        bw_mustafar_layer(1, getdvarint(@"bw_mustafar_marks", 0));
        bw_mustafar_layer(2, getdvarint(@"bw_mustafar_props", 0));
        if (!level.bw_mus_on[0] && !level.bw_mus_on[1] && !level.bw_mus_on[2])
        {
            level.bw_mus_anchored = int("0");
        }
    }
}

bw_mustafar_layer(idx, want)
{
    if (want == 1 && !level.bw_mus_on[idx])
    {
        bw_mustafar_spawn(idx);
    }
    else if (want != 1 && level.bw_mus_on[idx])
    {
        bw_mustafar_clear(idx);
    }
}

bw_mustafar_set_anchor()
{
    if (level.bw_mus_anchored)
    {
        return;
    }
    a = getdvar(@"bw_mustafar_anchor", "");
    if (a != "" && a != "player")
    {
        f = strtok(a, " ");
        if (f.size >= 3)
        {
            level.bw_mus_base = (float(f[0]), float(f[1]), float(f[2]));
            level.bw_mus_anchored = int("1");
            return;
        }
    }
    if (!isdefined(level.players) || level.players.size == 0)
    {
        return;
    }
    level.bw_mus_base = level.players[0].origin;
    level.bw_mus_anchored = int("1");
}

bw_mustafar_spawn(idx)
{
    bw_mustafar_set_anchor();
    if (!level.bw_mus_anchored)
    {
        return;
    }
    if (idx == 0)
    {
        rows = bw_mustafar_floor_rows();
    }
    else if (idx == 1)
    {
        rows = bw_mustafar_mark_rows();
    }
    else
    {
        rows = bw_mustafar_prop_rows();
    }
    base = level.bw_mus_base;
    level.bw_mus_props[idx] = [];
    for (i = 0; i < rows.size; i++)
    {
        f = strtok(rows[i], ",");
        m = spawn("script_model", base + (float(f[1]), float(f[2]), float(f[3])));
        if (!isdefined(m))
        {
            continue;
        }
        m setmodel(f[0]);
        m.angles = (float(f[4]), float(f[5]), float(f[6]));
        if (float(f[7]) != 1)
        {
            m setscale(float(f[7]));
        }
        if (idx != 1)
        {
            m solid();
        }
        level.bw_mus_props[idx][level.bw_mus_props[idx].size] = m;
    }
    level.bw_mus_on[idx] = 1;
    iprintln("[Mustafar] layer " + idx + ": spawned " + level.bw_mus_props[idx].size + " props");
}

bw_mustafar_clear(idx)
{
    foreach (m in level.bw_mus_props[idx])
    {
        if (isdefined(m))
        {
            m delete();
        }
    }
    level.bw_mus_props[idx] = [];
    level.bw_mus_on[idx] = 0;
    iprintln("[Mustafar] layer " + idx + " cleared");
}

""" % dict(map=MAP)
    src = hdr + body + arr("bw_mustafar_floor_rows", floor) + "\n" + arr("bw_mustafar_mark_rows", mrows) + "\n" + \
        arr("bw_mustafar_prop_rows", props) + "\n" + arr("bw_mustafar_gameplay_rows", mdata)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(src)


def render(rooms, boxes, path=None):
    from PIL import Image, ImageDraw
    xs = [v for d in rooms.values() for v in (d["bounds"]["x0"], d["bounds"]["x1"])]
    ys = [v for d in rooms.values() for v in (d["bounds"]["y0"], d["bounds"]["y1"])]
    X0, X1, Y0, Y1 = min(xs) - 200, max(xs) + 200, min(ys) - 200, max(ys) + 200
    S = 0.12; W, H = int((X1 - X0) * S), int((Y1 - Y0) * S)
    im = Image.new("RGB", (W + 260, H), (30, 14, 10)); g = ImageDraw.Draw(im)
    P = lambda x, y: ((x - X0) * S, (Y1 - y) * S)
    for n, d in rooms.items():
        b = d["bounds"]; g.rectangle([P(b["x0"], b["y1"]), P(b["x1"], b["y0"])], outline=(255, 120, 40), width=3)
        g.text(P(b["x0"] + 20, b["y1"] - 20), n, fill=(255, 200, 120))
    col = {"floor": (110, 110, 120), "post": (200, 200, 200), "door": (255, 60, 60), "perk": (60, 200, 255), "wallbuy": (80, 255, 80),
           "box": (255, 255, 60), "pap": (200, 60, 255), "power": (255, 160, 0), "start": (255, 255, 255)}
    for k, a, b2, c, d2 in sorted(boxes, key=lambda t: t[0] != "floor"):
        fill = None if k == "floor" else col[k]
        g.rectangle([P(a, d2), P(c, b2)], outline=col[k], fill=fill)
    for i, (k, c) in enumerate(col.items()):
        g.rectangle([W + 20, 20 + i * 24, W + 36, 36 + i * 24], fill=c); g.text((W + 44, 22 + i * 24), k, fill=(255, 255, 255))
    g.text((W + 20, 20 + len(col) * 24 + 10), "Mustafar on Kowakujo\nlayer 1 floor plan\nnorth = up, BO3 coords", fill=(255, 255, 255))
    im.save(path or OUT_PNG)


if __name__ == "__main__":
    main()
