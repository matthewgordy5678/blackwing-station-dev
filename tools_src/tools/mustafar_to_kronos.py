"""mustafar_to_kronos.py - build the Mustafar layout for BO7 Kowakujo (zm_sat_hornet) through Kronos.

Reads D:\\zm_bo7_map_export\\mustafar\\rooms\\<room>\\room.json and writes:
  cod25\\kronos\\mods\\blackwing_rooms\\scripts\\zm_blackwing_mustafar.gsc   (layers, see header there)
  blackwing_bo7_prototype\\mustafar_layout.png                              (top-down plan)
  blackwing_bo7_prototype\\data\\mustafar_layer2_plan.json                   (bo3_models -> closest BO7 model)

Every BO7 model used is checked against the models Forge Tools says load on zm_sat_hornet
("Every mode" + "Zombies: all maps" + "Zombies: zm_sat_hornet" sections of zm_builder_models_post.lua).
Run:  python -I tools\\mustafar_to_kronos.py
"""
import json, math, os, re

EXPORT = r"D:\zm_bo7_map_export\mustafar\rooms"
KRONOS = r"C:\BO7 Kronos\cod25\kronos\mods"
PROTO = r"C:\BO7 Kronos\blackwing_bo7_prototype"
OUT_GSC = os.path.join(KRONOS, r"blackwing_rooms\scripts\zm_blackwing_mustafar.gsc")
OUT_PNG = os.path.join(PROTO, "mustafar_layout.png")
OUT_L2 = os.path.join(PROTO, r"data\mustafar_layer2_plan.json")
MAP = "zm_sat_hornet"   # Kowakujo

# Key areas: landing pad start -> ramp -> halls -> control (PaP) -> control middle -> stairs -> control02 (power)
# plus the obsidian catwalk and the east lava stairs/hall.
ROOMS = ["hangar", "pad_overlook", "hangar_ramp", "hangar_halls", "hall_ribbed_1", "control",
         "control_middle", "control2_stairs", "control02", "walkway", "lava_stairs", "lava_hall"]

ORIGIN = (-960.0, -3520.0, 128.0)   # BO3 initial player spawn on the landing pad = the anchor point

# Floor panel: me_corrugated_metal4x8 assumed 48 x 96 x ~2 lying flat (check in game).
FLOOR = "me_corrugated_metal4x8"; FLOOR_W, FLOOR_L, FLOOR_S = 48.0, 96.0, 8.0   # -> 384 x 768 tiles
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
    t = open(os.path.join(KRONOS, r"forge_tool\lua\zm_builder_models_post.lua"), encoding="utf-8").read()
    pool = t.split("pool=[==[", 1)[1].split("]==]", 1)[0].strip("\n").split("\n")
    a = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"; b = {c: i for i, c in enumerate(a)}
    s = set()
    for name, _k, _n, c in re.findall(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9A-Za-z]*)"', t):
        if name in ("Every mode", "Zombies: all maps", "Zombies: " + MAP):
            s.update(pool[b[c[j]] * 3844 + b[c[j + 1]] * 62 + b[c[j + 2]]] for j in range(0, len(c) - 2, 3))
    return s


def row(model, x, y, z, p=0, yw=0, r=0, sc=1.0):
    return "%s,%.1f,%.1f,%.1f,%g,%g,%g,%g" % (model, x - ORIGIN[0], y - ORIGIN[1], z - ORIGIN[2], p, yw, r, sc)


def main():
    ok = loadable()
    rooms = {r: json.load(open(os.path.join(EXPORT, r, "room.json"))) for r in ROOMS}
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
                floor.append(row(FLOOR, cx, cy, fz - 2, 0, 0, 0, sc))
                boxes.append(("floor", cx - FLOOR_W * sc / 2, cy - FLOOR_L * sc / 2, cx + FLOOR_W * sc / 2, cy + FLOOR_L * sc / 2))
        # edge posts (corners + every POST_STEP), outline the room footprint
        for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            n = max(1, int(math.hypot(bx - ax, by - ay) // POST_STEP))
            for k in range(n):
                px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
                floor.append(row(POST, px, py, fz)); boxes.append(("post", px - 16, py - 16, px + 16, py + 16))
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
            marks.append(("start", "initial_spawn", list(ORIGIN), fz))
        for m in d["models"]:
            to = L2MAP.get(m["model"])
            if m["model"].startswith("zm_mus_bldg_"): continue
            l2plan.append({"room": name, "bo3_model": m["model"], "origin": m["origin"], "angles": m["angles_pyr"], "bo7_model": to})
            if to:
                o = m["origin"]; z = o[2] if o[2] > fz - 64 else fz
                props.append(row(to, o[0], o[1], z, *m["angles_pyr"]))
    mrows, mdata = [], []
    for kind, what, o, fz in marks:
        z = o[2] if o[2] > fz - 64 else fz
        model = DOOR if kind == "door" else MARK[kind]
        mrows.append(row(model, o[0], o[1], z))
        mdata.append("%s,%s,%.1f,%.1f,%.1f" % (kind, what, o[0] - ORIGIN[0], o[1] - ORIGIN[1], z - ORIGIN[2]))
        boxes.append((kind, o[0] - 24, o[1] - 24, o[0] + 24, o[1] + 24))
    used = {r.split(",")[0] for r in floor + mrows + props}
    bad = sorted(used - ok)
    assert not bad, "not loadable on %s: %s" % (MAP, bad)
    print("floor plan", len(floor), "markers", len(mrows), "props", len(props))
    write_gsc(floor, mrows, props, mdata)
    json.dump(l2plan, open(OUT_L2, "w"), indent=1)
    render(rooms, boxes)


def arr(name, rows):
    return "%s()\n{\n    return [\n%s\n    ];\n}\n" % (name, ",\n".join('        "%s"' % r for r in rows))


def write_gsc(floor, mrows, props, mdata):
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
// Row: model,dx,dy,dz,pitch,yaw,roll,scale  (offset from the BO3 start point (-960,-3520,128), inches).
// Gameplay data rows: kind,what,dx,dy,dz  (for the gameplay pass; doors carry their BO3 cost).
""" % dict(map=MAP, n1=n1, n2=n2, n3=n3)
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
    open(OUT_GSC, "w", newline="\n").write(src)


def render(rooms, boxes):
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
    im.save(OUT_PNG)


if __name__ == "__main__":
    main()
