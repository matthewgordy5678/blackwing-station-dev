r"""mustafar_flatten.py - MUSTAFAR FLATTENED: one zombie ground level for zm_sat_hornet (Kowakujo).

Why: BO7 zombies only walk the HOST map's baked navmesh (docs\own_map_port_tool.md Q3). Mustafar has 9 floor levels
(BO3 floor z -348 / -347 / -346 / -99 / -68 / -63 / 32 / 96 / 128). Ported 1:1, the halls sit 96 under the hangar
anchor, the trusses 476 under it, and zombies cannot follow players between them.

What it does (own tool, nothing downloaded; it IMPORTS bo3_room_to_bo7_geo.py and never edits it):
  build     Reads the BO3 Mustafar room export (D:\zm_bo7_map_export\mustafar, read only) + the Radiant .map
            (map_source\zm\zm_battlefront_mustafar.map, read only) + our BO3 navmesh (data\re\bo3_navmesh, read only)
            and writes a TRANSFORMED ROOM SET that both generators read unchanged:
              data\geo_port\mustafar_flat\export\rooms\<room>\room.json     (bo3_map_to_bo7.py --map <export dir>)
              data\geo_port\mustafar_flat\export\map_source\zm_battlefront_mustafar_flat.map   (brushes, moved)
            Every room is moved by dz so its floor lands on ONE ground level (BO3 z 32); stair / ramp step brushes
            between levels are dropped (the host ground is the floor now); brushes that span rooms with a different
            dz are split per room group. Islands (Truss North, Truss South, Collector Arm) can be moved elsewhere
            (--islands <fit json>) and are then joined by teleport pads (islands GSC).
            Then runs the collision tiler (bo3_room_to_bo7_geo.run_geo, through its module API) on the transformed
            set for the assumed / ideal / ideal+scale catalogs, and writes:
              mustafar_flat_layout.json   transformed layout, islands, removed steps, gameplay changes, tile counts
              mustafar_flat_layout.png    top-down plan (rooms by island, perks / doors / PaP / box / power / pads)
              mustafar_flat_tiles.json    per-room tile counts (flat vs the 1:1 port)
              mustafar_flat_<cat>_fit.png the tiler's own fit check
            GSC (collision loader + islands script) goes to --gsc-out (default: the session scratch), compile-checked
            with acts (bo7_19) and the GetZero / builtin audit of the geo tool. Nothing is written into a live mod.
  fit       <kronos\geo_port_probe\zm_sat_hornet.json>: fits the flat CORE on the host navmesh (anchor + yaw), then
            checks each island in place; if it is not on navmesh there it tries the same spot on another host level,
            then the nearest flat navmesh patch (pads), else marks it player-only. -> fit json for build --islands.
  selftest  offline checks (transform, step removal, split brushes, fit on a synthetic grid, islands GSC compile).

Usage:
  py -3.12 -I tools\mustafar_flatten.py build [--no-tiles] [--gsc-out <dir>] [--islands <fit json>]
        [--player-only antenna,truss_n,truss_s] [--catalog assumed|ideal|<probe json>]
  py -3.12 -I tools\mustafar_flatten.py fit "C:\BO7 Kronos\cod25\kronos\geo_port_probe\zm_sat_hornet.json"
  py -3.12 -I tools\mustafar_flatten.py selftest

Kronos GSC rules (generated islands script): no literal 0 (int("0") / float("0")), arrays built by append, all
state on level / entity fields, no cross-file calls (it only READS level.bw_mustafar_flat_base / _anchored of the
visible layer), no physicstrace / vectortoangles / getdvarstring.
"""
import argparse, copy, glob, json, math, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import bo3_room_to_bo7_geo as geo  # noqa: E402  (module API only; that file is owned by maptool PHASE 1b)

SRC_KEY = "mustafar"
KEY = "mustafar_flat"
BO7MAP = "zm_sat_hornet"
OUT = os.path.join(PROTO, "data", "geo_port", "mustafar_flat")
EXPORT_DIR = os.path.join(OUT, "export")
MAP_NAME = "zm_battlefront_mustafar_flat.map"
NAV_JSON = os.path.join(PROTO, "data", "re", "bo3_navmesh", "zm_battlefront_mustafar.json")
SCRATCH = os.environ.get("MFLAT_SCRATCH") or os.path.join(os.environ.get("TEMP", "."), "mustafar_flatten")
GROUND_Z = 32.0          # BO3 floor z of the main complex: every room's floor lands here
STEP_TOL = 8.0
WIDE = 0.6               # a step spans >= 60% of its room across one axis (stairs / ramps), props / railings do not

# Islands: the parts beyond one door that can move as a block if the host ground is not walkable there.
ISLANDS = {
    "core": {"title": "Main complex", "door": None},
    "truss_n": {"title": "Truss North", "door": "door_truss_n",
                "rooms": ["truss_n_neck", "truss_n_stair", "truss_n_w", "truss_n_e"]},
    "truss_s": {"title": "Truss South", "door": "door_truss_s",
                "rooms": ["truss_s_neck", "truss_s_stair", "truss_s_w", "truss_s_e"]},
    "antenna": {"title": "Collector Arm + Dish", "door": "door_antenna",
                "rooms": ["antenna_walk_w", "antenna_walk_e", "antenna_step", "antenna_base"]},
}
ISLAND_COLORS = {"core": (214, 228, 240), "truss_n": (240, 222, 196), "truss_s": (232, 214, 238), "antenna": (210, 236, 214)}


def island_of(room):
    for k, v in ISLANDS.items():
        if room in v.get("rooms", []):
            return k
    return "core"


# ---------------------------------------------------------------- inputs
def load_inputs():
    rooms = geo.all_rooms(SRC_KEY)
    rj = {r: geo.load_room(SRC_KEY, r) for r in rooms}
    nav = nav_by_room(rooms, {r: rj[r]["bounds"] for r in rooms})
    return rooms, rj, nav


def nav_by_room(rooms, B):
    """BO3 navmesh walkable area per room (polygon shoelace, centroid inside the room box at its height)."""
    out = {r: {"area": 0.0, "zmin": None, "zmax": None} for r in rooms}
    if not os.path.isfile(NAV_JSON):
        return out
    with open(NAV_JSON, encoding="utf-8") as f:
        nav = json.load(f)
    V = nav["vertices"]
    for face in nav["faces"]:
        p = [V[i] for i in face]
        a = cx = cy = 0.0
        for i in range(len(p)):
            x0, y0, x1, y1 = p[i][0], p[i][1], p[(i + 1) % len(p)][0], p[(i + 1) % len(p)][1]
            c = x0 * y1 - x1 * y0
            a += c
            cx += (x0 + x1) * c
            cy += (y0 + y1) * c
        a /= 2.0
        if abs(a) < 1e-6:
            continue
        cx, cy, cz = cx / (6 * a), cy / (6 * a), sum(q[2] for q in p) / len(p)
        for r in rooms:
            b = B[r]
            if b["x0"] <= cx <= b["x1"] and b["y0"] <= cy <= b["y1"] and b["floor_z"] - 80 <= cz <= b["ceiling_z"]:
                o = out[r]
                o["area"] += abs(a)
                o["zmin"] = cz if o["zmin"] is None else min(o["zmin"], cz)
                o["zmax"] = cz if o["zmax"] is None else max(o["zmax"], cz)
                break
    for r in rooms:
        b = B[r]
        ra = float((b["x1"] - b["x0"]) * (b["y1"] - b["y0"]))
        out[r]["frac"] = round(min(1.0, out[r]["area"] / ra), 3) if ra else 0.0
        out[r]["area"] = round(out[r]["area"])
        for k in ("zmin", "zmax"):
            if out[r][k] is not None:
                out[r][k] = round(out[r][k], 1)
    return out


def touching(A, C, gap=0.0):
    return not (A["x1"] + gap < C["x0"] or C["x1"] + gap < A["x0"] or A["y1"] + gap < C["y0"] or C["y1"] + gap < A["y0"])


# ---------------------------------------------------------------- transform plan
def plan_transform(rooms, rj, island_moves=None):
    """-> {room: {dz, dx, dy, island, z_hi}}: every floor onto GROUND_Z (+ island offsets from a fit)."""
    B = {r: rj[r]["bounds"] for r in rooms}
    island_moves = island_moves or {}
    T = {}
    for r in rooms:
        b = B[r]
        # the highest floor this room leads up to (stairs / ramps climb from its own floor to that one)
        z_hi = max([B[o]["floor_z"] for o in rooms if o != r and touching(b, B[o])] + [b["floor_z"]])
        isl = island_of(r)
        mv = island_moves.get(isl, {})
        T[r] = {"dz": GROUND_Z - b["floor_z"] + float(mv.get("dz", 0.0)), "dx": float(mv.get("dx", 0.0)),
                "dy": float(mv.get("dy", 0.0)), "island": isl, "z_hi": z_hi, "floor_z": b["floor_z"]}
    return T


def is_step(box, kind, b, z_hi, room_w, room_h):
    """a stair step / ramp fill between this room's floor and the higher floor it leads to: structural (not clip),
    starts on the low floor, ends between the two floors, and spans most of the room across one axis."""
    if kind not in ("vis", "caulk") or z_hi - b["floor_z"] <= STEP_TOL:
        return False
    hx, hy, hz = box["half"]
    bot, top = box["center"][2] - hz, box["center"][2] + hz
    if bot > b["floor_z"] + 16 or top <= b["floor_z"] + STEP_TOL or top > z_hi + STEP_TOL:
        return False
    if box["yaw"] not in (0.0,):
        hx = hy = max(hx, hy)
    return 2 * hx >= WIDE * room_w or 2 * hy >= WIDE * room_h


def box_faces(lo, hi, mat):
    """an axis-aligned box brush as 6 three-point planes (both windings are tried by geo.brush_solid)."""
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    return [((x0, 0, 0), (x0, 1, 0), (x0, 0, 1), mat), ((x1, 0, 0), (x1, 0, 1), (x1, 1, 0), mat),
            ((0, y0, 0), (0, y0, 1), (1, y0, 0), mat), ((0, y1, 0), (1, y1, 0), (0, y1, 1), mat),
            ((0, 0, z0), (1, 0, z0), (0, 1, z0), mat), ((0, 0, z1), (0, 1, z1), (1, 0, z1), mat)]


def shift_faces(faces, d):
    return [(tuple(p[i] + d[i] for i in range(3)), tuple(q[i] + d[i] for i in range(3)),
             tuple(s[i] + d[i] for i in range(3)), m) for p, q, s, m in faces]


def door_room(lo, hi, rooms, B, fallback):
    """a door sits on the boundary of two rooms: it moves with the one whose floor its bottom stands on
    (door_lava_hall: the low lava_stairs side, not the raised control02), the main complex first on a tie."""
    best, bk = fallback, None
    for r in rooms:
        br = B[r]
        if hi[0] < br["x0"] - 8 or lo[0] > br["x1"] + 8 or hi[1] < br["y0"] - 8 or lo[1] > br["y1"] + 8:
            continue
        k = (abs(br["floor_z"] - lo[2]), island_of(r) != "core", r != fallback)
        if bk is None or k < bk:
            best, bk = r, k
    return best


def transform_brushes(brushes, rooms, rj, T):
    """-> (moved brush list in geo.map_brushes format, removed steps, stats)."""
    B = {r: rj[r]["bounds"] for r in rooms}
    out, removed = [], []
    st = {"in": len(brushes), "moved": 0, "split": 0, "split_pieces": 0, "steps_removed": 0, "degenerate": 0}
    for b in brushes:
        s = geo.brush_solid(b["faces"])
        if not s:
            st["degenerate"] += 1
            continue
        box = geo.fit_box(s)
        owner = geo.brush_owner(box, rooms, B)
        if b["kind"] == "door":
            owner = door_room(s["lo"], s["hi"], rooms, B, owner)
        bo = B[owner]
        t = T[owner]
        if is_step(box, b["kind"], bo, t["z_hi"], bo["x1"] - bo["x0"], bo["y1"] - bo["y0"]):
            st["steps_removed"] += 1
            removed.append({"room": owner, "brush": "e%s_b%s" % (b["ent"], b["brush"]), "materials": b["materials"][:2],
                            "lo": [round(v, 1) for v in s["lo"]], "hi": [round(v, 1) for v in s["hi"]]})
            continue
        lo, hi = s["lo"], s["hi"]
        # rooms the brush really reaches INTO (> 1 unit in x and y). A wall on a room's edge sits outside its box and
        # simply moves with its owner. On Mustafar only two door slabs reach into two levels (door_room above).
        touch = []
        for r in rooms:
            br = B[r]
            if (min(hi[0], br["x1"]) - max(lo[0], br["x0"]) > 1.0 and min(hi[1], br["y1"]) - max(lo[1], br["y0"]) > 1.0
                    and hi[2] > br["floor_z"] - 64 and lo[2] < br["ceiling_z"] + 64):
                touch.append(r)
        groups = set((T[r]["dx"], T[r]["dy"], T[r]["dz"]) for r in touch)
        axis = box["yaw"] == 0.0 and box["fill"] >= 0.85
        if len(groups) <= 1 or not axis or b["kind"] == "door":
            d = (t["dx"], t["dy"], t["dz"])
            out.append(dict(b, faces=shift_faces(b["faces"], d), _room=owner, _solid=None))
            st["moved"] += 1
            continue
        # one box brush reaching into rooms that move differently: one piece per such room (clipped to its box), the
        # owner's piece keeps the rest (trimmed back from the other rooms), each moved with its room
        st["split"] += 1
        mat = b["faces"][0][3]
        if owner not in touch:
            touch.append(owner)
        for r in touch:
            br = B[r]
            if r == owner:
                px0, px1, py0, py1 = lo[0], hi[0], lo[1], hi[1]
                for o in touch:
                    if o == owner or (T[o]["dx"], T[o]["dy"], T[o]["dz"]) == (t["dx"], t["dy"], t["dz"]):
                        continue
                    bo2 = B[o]
                    if bo2["x0"] >= br["x1"] - 1:
                        px1 = min(px1, bo2["x0"])
                    elif bo2["x1"] <= br["x0"] + 1:
                        px0 = max(px0, bo2["x1"])
                    elif bo2["y0"] >= br["y1"] - 1:
                        py1 = min(py1, bo2["y0"])
                    elif bo2["y1"] <= br["y0"] + 1:
                        py0 = max(py0, bo2["y1"])
            elif (T[r]["dx"], T[r]["dy"], T[r]["dz"]) == (t["dx"], t["dy"], t["dz"]):
                continue
            else:
                px0, px1 = max(lo[0], br["x0"]), min(hi[0], br["x1"])
                py0, py1 = max(lo[1], br["y0"]), min(hi[1], br["y1"])
            if px1 - px0 < 1.0 or py1 - py0 < 1.0:
                continue
            faces = box_faces((px0, py0, lo[2]), (px1, py1, hi[2]), mat)
            out.append(dict(b, faces=shift_faces(faces, (T[r]["dx"], T[r]["dy"], T[r]["dz"])),
                            brush="%s_s%d" % (b["brush"], len(out)), _room=r, _solid=None))
            st["split_pieces"] += 1
    for b in out:
        b.pop("_solid", None)
    return out, removed, st


def fmt(v):
    return ("%.4f" % v).rstrip("0").rstrip(".") if abs(v - round(v)) > 1e-6 else "%d" % int(round(v))


def write_map(path, brushes, ents_keys):
    """minimal iwmap 4 file: worldspawn (+ the brush entities, door slabs keep their targetname)."""
    by_ent = {}
    for b in brushes:
        by_ent.setdefault(b["ent"], []).append(b)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("iwmap 4\n// GENERATED by blackwing_bo7_prototype/tools/mustafar_flatten.py from zm_battlefront_mustafar.map:"
                " every room moved onto one ground level (BO3 z %g); stair / ramp steps removed. Collision source only.\n"
                % GROUND_Z)
        for ent in sorted(by_ent, key=lambda e: (e != 0, e)):
            keys = ents_keys.get(ent, {"classname": "worldspawn"})
            f.write("// entity %d\n{\n" % ent)
            for k in ("classname", "targetname", "script_string"):
                if k in keys:
                    f.write('"%s" "%s"\n' % (k, keys[k]))
            for b in by_ent[ent]:
                f.write("{\n")
                for p, q, s, m in b["faces"]:
                    f.write("( %s %s %s ) ( %s %s %s ) ( %s %s %s ) %s 64 64 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0\n"
                            % tuple([fmt(v) for v in p] + [fmt(v) for v in q] + [fmt(v) for v in s] + [m]))
                f.write("}\n")
            f.write("}\n")


# ---------------------------------------------------------------- export transform (room.json)
POS_KEYS = ("origin",)


def move_any(o, d):
    """recursively move every 'origin' (x y z list) and 'bbox' ([lo, hi]) in a room.json value."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k in POS_KEYS and isinstance(v, list) and len(v) == 3 and all(isinstance(t, (int, float)) for t in v):
                o[k] = [round(v[0] + d[0], 2), round(v[1] + d[1], 2), round(v[2] + d[2], 2)]
            elif k == "bbox" and isinstance(v, list) and len(v) == 2:
                o[k] = [[round(v[i][j] + d[j], 2) for j in range(3)] for i in range(2)]
            else:
                move_any(v, d)
    elif isinstance(o, list):
        for v in o:
            move_any(v, d)


def transform_room(rj, t, role, removed, ctx=None):
    """ctx = (room id, rooms, bounds, T): doors / door slabs on a boundary move with door_room()'s room."""
    d = (t["dx"], t["dy"], t["dz"])
    r = copy.deepcopy(rj)
    if ctx:
        me, rooms, B, T = ctx
        for k in ("doors", "door_brushes"):
            for e in r.get(k, []):
                bb = e.get("bbox")
                o = door_room(bb[0], bb[1], rooms, B, me) if bb else me
                move_any(e, (T[o]["dx"], T[o]["dy"], T[o]["dz"]))
    for k in ([] if ctx else ["doors", "door_brushes"]) + ["player_start_points", "player_respawn_points", "zombie_spawns", "perk_machines",
              "wall_buys", "mystery_box", "barricades", "ammo_crates", "prefabs", "lights", "volumes", "other", "models"]:
        move_any(r.get(k, []), d)
    b = r["bounds"]
    r["bounds"] = {"x0": b["x0"] + d[0], "y0": b["y0"] + d[1], "x1": b["x1"] + d[0], "y1": b["y1"] + d[1],
                   "floor_z": b["floor_z"] + d[2], "ceiling_z": b["ceiling_z"] + d[2]}
    # perk machine origins come from perks.json with z = 0 = "on the floor": put them on the moved floor (the play
    # layer's zfix only lifts a z more than 64 under the floor, so a 0 would leave them 32 under the ground level)
    for i, p in enumerate(r.get("perk_machines", [])):
        if abs(rj["perk_machines"][i]["origin"][2]) < 1e-6:
            p["origin"][2] = r["bounds"]["floor_z"]
    if role == "player_only":
        r["zombie_spawns"] = []
    r["flatten"] = {"tool": "tools/mustafar_flatten.py", "dx": d[0], "dy": d[1], "dz": d[2], "island": t["island"],
                    "role": role, "bo3_floor_z": rj["bounds"]["floor_z"], "ground_z": GROUND_Z,
                    "steps_removed": len(removed)}
    return r


# ---------------------------------------------------------------- gameplay items + changes
def items_of(d):
    fz = d["bounds"]["floor_z"]
    out = []
    for p in d.get("perk_machines", []):
        o = p["origin"]
        # z = 0 in the export means "on the floor" (machine spot from perks.json)
        out.append(("perk", p.get("name") or p.get("perk"), [o[0], o[1], fz] if abs(o[2]) < 1e-6 else o))
    for w in d.get("wall_buys", []):
        out.append(("wallbuy", w.get("zombie_weapon_upgrade", "?"), w["origin"]))
    for m in d.get("mystery_box", []):
        if m.get("classname", "").startswith("zbarrier"):
            out.append(("box", "Mystery Box", m["origin"]))
    for pf in d.get("prefabs", []):
        if "weapon_upgrade" in pf["model"]:
            out.append(("pap", "Pack-a-Punch", pf["origin"]))
        elif "power_switch" in pf["model"]:
            out.append(("power", "Power switch", pf["origin"]))
        elif "bgb" in pf["model"]:
            out.append(("gum", "GobbleGum machine", pf["origin"]))
    for dr in d.get("doors", []):
        out.append(("door", "%s (%s, %s/%s)" % (dr.get("target"), dr.get("zombie_cost"), dr.get("zone_a"), dr.get("zone_b")),
                    dr["origin"]))
    if d.get("player_start_points"):
        out.append(("start", "%d player starts" % len(d["player_start_points"]), d["player_start_points"][0]["origin"]))
    for s in d.get("zombie_spawns", []):
        out.append(("zspawn", s.get("targetname", ""), s["origin"]))
    for s in d.get("player_respawn_points", []):
        out.append(("respawn", s.get("targetname", ""), s["origin"]))
    return [(k, w, [o[0], o[1], o[2] if o[2] > fz - 64 else fz]) for k, w, o in out]


# ---------------------------------------------------------------- options (evaluated, numbers from the data)
def evaluate_options(rooms, rj, nav, T, removed):
    B = {r: rj[r]["bounds"] for r in rooms}
    overlaps = []
    for i, a in enumerate(rooms):
        for c in rooms[i + 1:]:
            A, C = B[a], B[c]
            if min(A["x1"], C["x1"]) - max(A["x0"], C["x0"]) > 0 and min(A["y1"], C["y1"]) - max(A["y0"], C["y0"]) > 0:
                overlaps.append([a, c])
    nav_rooms = [r for r in rooms if nav[r]["frac"] >= 0.3]
    no_nav = [r for r in rooms if nav[r]["frac"] < 0.3]
    levels = sorted(set(B[r]["floor_z"] for r in rooms))
    def ext(rs):
        return [min(B[r]["x0"] for r in rs), min(B[r]["y0"] for r in rs), max(B[r]["x1"] for r in rs), max(B[r]["y1"] for r in rs)]
    core = [r for r in rooms if island_of(r) == "core"]
    return {
        "levels_bo3": levels,
        "xy_overlaps_between_rooms": overlaps,
        "bo3_navmesh_rooms": nav_rooms,
        "bo3_no_navmesh_rooms": no_nav,
        "footprint_all": ext(rooms), "footprint_core": ext(core),
        "options": [
            {"name": "A. flatten in place (all rooms onto one ground level, steps removed)",
             "verdict": "CHOSEN",
             "why": "no two Mustafar rooms overlap in x/y (%d overlaps), so every room can drop or rise to one level "
                    "without moving sideways; perks, doors, PaP keep their x/y; %d stair/ramp step brushes removed; "
                    "zombies walk one connected host navmesh (no teleports needed when the host ground fits)" % (len(overlaps), len(removed))},
            {"name": "B. stack rooms side by side",
             "verdict": "not needed as a layout; kept as the ISLAND fallback",
             "why": "side-by-side repacking only matters where floors overlap; Mustafar has none. It is used only if the "
                    "host has no flat navmesh under an outer part: that island moves to the nearest flat host patch and "
                    "its door becomes a pad pair (fit + build --islands)"},
            {"name": "C. upper walkways as decoration + teleport pads",
             "verdict": "already how it ends up for interior catwalks",
             "why": "the collector / hangar catwalks and roofs start >= 112 above their floor: the tiler marks them "
                    "'overhead' (no collision) = decoration. In BO3 no zombie walked them either (BO3 navmesh z 30-126 only). "
                    "Pads are generated only for moved islands"},
            {"name": "D. a few raised areas player-only (no zombies) with buyables",
             "verdict": "optional per island (--player-only), off by default",
             "why": "a raised player-only floor needs platform tiles (entity cost) and invites camping; there are no "
                    "perks / PaP in the outer parts (only respawn + zombie spots). Offered for an island the host cannot "
                    "fit at all, with a 45 s 'heat' timer that sends players back (Mustafar lava heat)"},
        ],
    }


def gameplay_changes(rooms, rj, rj_new, removed, roles):
    """every buyable / door / start that moves (old BO3 spot -> flat spot), the stairs that became floor, islands."""
    ch, seen = [], set()
    for r in rooms:
        for (k, what, o), (_k2, _w2, n) in zip(items_of(rj[r]), items_of(rj_new[r])):
            if k in ("zspawn", "respawn") or (k == "door" and what in seen):
                continue
            seen.add(what)
            if all(abs(o[i] - n[i]) < 0.5 for i in range(3)):
                continue
            dz = n[2] - o[2]
            moved_xy = abs(o[0] - n[0]) > 0.5 or abs(o[1] - n[1]) > 0.5
            ch.append({"kind": k, "what": what, "room": r, "bo3": [round(v) for v in o], "flat": [round(v) for v in n],
                       "note": ("moved %d, %d" % (n[0] - o[0], n[1] - o[1]) if moved_xy else "same x/y")
                               + (", %s %d" % ("down" if dz < 0 else "up", abs(round(dz))) if abs(dz) >= 0.5 else "")})
    steps = {}
    for s in removed:
        steps.setdefault(s["room"], []).append(s)
    for r, ss in sorted(steps.items()):
        hi = max(s["hi"][2] for s in ss)
        lo = min(s["lo"][2] for s in ss)
        ch.append({"kind": "stairs", "what": "%d step / ramp brushes removed (BO3 z %d..%d)" % (len(ss), lo, hi), "room": r,
                   "note": "now a flat floor on the host ground; walls of the stairwell kept"})
    for isl, role in roles.items():
        if role != "ground":
            ch.append({"kind": "island", "what": ISLANDS[isl]["title"], "room": ",".join(ISLANDS[isl]["rooms"]),
                       "note": "player-only: zombie spots removed, pads in/out, heat timer"})
    return ch


# ---------------------------------------------------------------- pads + islands
def pads_for(rooms, rj, T, roles):
    """a pad pair per island that does not sit where the 1:1 layout put it (moved / own level / player-only)."""
    pads = []
    for isl, meta in ISLANDS.items():
        if isl == "core":
            continue
        rs = meta["rooms"]
        t = T[rs[0]]
        moved = abs(t["dx"]) > 0.5 or abs(t["dy"]) > 0.5 or abs(t["dz"] - (GROUND_Z - rj[rs[0]]["bounds"]["floor_z"])) > 0.5
        if not moved and roles.get(isl, "ground") == "ground":
            continue
        door = None
        for r in rooms:
            for dr in rj[r].get("doors", []):
                if dr.get("target") == meta["door"]:
                    door = dr
        if not door:
            continue
        o = door["origin"]
        # the door's normal points from the core into the island (island rooms' centre side)
        ib = rj[rs[0]]["bounds"]
        icx, icy = (ib["x0"] + ib["x1"]) / 2.0, (ib["y0"] + ib["y1"]) / 2.0
        bb = door["bbox"]
        if (bb[1][0] - bb[0][0]) < (bb[1][1] - bb[0][1]):
            n = (1.0 if icx > o[0] else -1.0, 0.0)
        else:
            n = (0.0, 1.0 if icy > o[1] else -1.0)
        z = GROUND_Z
        core_pad = (o[0] + n[0] * 40, o[1] + n[1] * 40, z)
        core_arrive = (o[0] - n[0] * 96, o[1] - n[1] * 96, z)
        isl_pad = (o[0] + n[0] * 40 + t["dx"], o[1] + n[1] * 40 + t["dy"], z + (t["dz"] - (GROUND_Z - rj[rs[0]]["bounds"]["floor_z"])))
        isl_arrive = (o[0] + n[0] * 136 + t["dx"], o[1] + n[1] * 136 + t["dy"], isl_pad[2])
        pads.append({"island": isl, "door": meta["door"], "role": roles.get(isl, "ground"),
                     "core_pad": [round(v, 1) for v in core_pad], "core_arrive": [round(v, 1) for v in core_arrive],
                     "island_pad": [round(v, 1) for v in isl_pad], "island_arrive": [round(v, 1) for v in isl_arrive]})
    return pads


def island_rects(rooms, rj, T):
    out = {}
    for r in rooms:
        t = T[r]
        b = rj[r]["bounds"]
        out.setdefault(t["island"], []).append([b["x0"] + t["dx"], b["y0"] + t["dy"], b["x1"] + t["dx"], b["y1"] + t["dy"],
                                                GROUND_Z + t["dz"] - (GROUND_Z - b["floor_z"])])
    return out


# ---------------------------------------------------------------- islands GSC (pads, zombie hand-over, heat)
ISL_TMPL = r'''// zm_mustafar_flat_islands.gsc  (GENERATED by blackwing_bo7_prototype/tools/mustafar_flatten.py - do not hand edit)
// MUSTAFAR FLATTENED on @BO7MAP@: teleport pads for islands that do not sit on the same host navmesh as the main
// complex (@PADS@ pads), and the zombie hand-over between islands (a zombie whose nearest player is on another
// island is moved to that island's zombie spot, nearest navmesh point). Player-only islands get no zombies and a
// heat timer (dvar mflat_heat, default @HEAT@ s) that sends the player back.
// Self-contained: no calls into other mod files; it only READS level.bw_mustafar_flat_base / _anchored (visible layer).
// Kronos rules: no literal 0, append-built arrays, level / entity fields only.
// Dvars: set mflat_islands 1 (on; default 0), mflat_anchor "x y z" (else the visible layer's anchor),
//        mflat_islands_anymap 1 (run on any map), mflat_heat <s>.
// Rows: island|x0|y0|x1|y1|dz|role   (layout frame: offset from the BO3 anchor @ANCHOR@)
//       pad|island|ax|ay|az|bx|by|bz  (stand on a for 0.75 s -> b; a/b = core pad -> island arrive, island pad -> core arrive)
//       zspot|island|x|y|z
@USINGS@
autoexec mflat_autoexec()
{
    level thread mflat_main();
}

mflat_log(msg)
{
    level.mflat_lm = msg;
    if (isdefined(level.mflat_last) && level.mflat_last == level.mflat_lm)
    {
        return;
    }
    level.mflat_last = level.mflat_lm;
    setdvar(@"mflat_dbg", "mflat " + level.mflat_lm);
    nengine_store_set("geo_port_dbg", "mustafar_flat_islands.last", level.mflat_lm);
    nengine_store_save("geo_port_dbg", "mustafar_flat_islands");
}

mflat_init()
{
    level.mflat_isl = [];
    level.mflat_pads = [];
    level.mflat_zs = [];
    level.mflat_src = mflat_rows();
    for (level.mflat_k = int("0"); level.mflat_k < level.mflat_src.size; level.mflat_k++)
    {
        level.mflat_f = strtok(level.mflat_src[level.mflat_k], "|");
        if (level.mflat_f[int("0")] == "island")
        {
            level.mflat_isl[level.mflat_isl.size] = level.mflat_src[level.mflat_k];
        }
        else if (level.mflat_f[int("0")] == "pad")
        {
            level.mflat_pads[level.mflat_pads.size] = level.mflat_src[level.mflat_k];
        }
        else if (level.mflat_f[int("0")] == "zspot")
        {
            level.mflat_zs[level.mflat_zs.size] = level.mflat_src[level.mflat_k];
        }
    }
    level.mflat_anchored = int("0");
    level.mflat_ok = int("1");
}

mflat_map_ok()
{
    level.mflat_mn = getdvar(@"mapname", "");
    if (!isdefined(level.mflat_mn))
    {
        level.mflat_mn = "";
    }
    level.mflat_ls = "";
    if (isdefined(level.script))
    {
        level.mflat_ls = "" + level.script;
    }
    level.mflat_mapok = int("0");
    if (level.mflat_mn == "@BO7MAP@" || level.mflat_ls == "@BO7MAP@" || getdvarint(@"mflat_islands_anymap", int("0")) == 1)
    {
        level.mflat_mapok = int("1");
    }
}

mflat_main()
{
    level.mflat_wt = int("0");
    while (!isdefined(level.gamemodebundle) && level.mflat_wt < 400)
    {
        wait 0.05;
        level.mflat_wt = level.mflat_wt + 1;
    }
    mflat_init();
    mflat_log("init: " + level.mflat_isl.size + " islands, " + level.mflat_pads.size + " pads, " + level.mflat_zs.size + " zombie spots");
    for (;;)
    {
        wait 0.25;
        if (!isdefined(level.mflat_ok) || !isdefined(level.mflat_pads))
        {
            mflat_init();
        }
        if (getdvarint(@"mflat_islands", int("0")) != 1)
        {
            level.mflat_anchored = int("0");
            mflat_log("off (set mflat_islands 1)");
            continue;
        }
        mflat_map_ok();
        if (level.mflat_mapok != 1)
        {
            mflat_log("on, but this is not @BO7MAP@ (" + level.mflat_mn + ")");
            continue;
        }
        if (level.mflat_anchored != 1)
        {
            mflat_anchor();
            continue;
        }
        mflat_pad_tick();
        if (!isdefined(level.mflat_zt))
        {
            level.mflat_zt = int("0");
        }
        level.mflat_zt = level.mflat_zt + 1;
        if (level.mflat_zt >= 4)
        {
            level.mflat_zt = int("0");
            mflat_zombie_tick();
            mflat_heat_tick();
        }
    }
}

mflat_anchor()
{
    level.mflat_a = getdvar(@"mflat_anchor", "");
    if (isdefined(level.mflat_a) && level.mflat_a != "")
    {
        level.mflat_af = strtok(level.mflat_a, " ");
        if (level.mflat_af.size >= 3)
        {
            level.mflat_base = (float(level.mflat_af[int("0")]), float(level.mflat_af[1]), float(level.mflat_af[2]));
            level.mflat_anchored = int("1");
            mflat_log("anchor from dvar " + level.mflat_a);
            return;
        }
    }
    if (isdefined(level.bw_mustafar_flat_anchored) && level.bw_mustafar_flat_anchored == 1 && isdefined(level.bw_mustafar_flat_base))
    {
        level.mflat_base = level.bw_mustafar_flat_base;
        level.mflat_anchored = int("1");
        mflat_log("anchor from the visible layer " + int(level.mflat_base[int("0")]) + " " + int(level.mflat_base[1]) + " " + int(level.mflat_base[2]));
        return;
    }
    mflat_log("waiting for an anchor (visible layer bw_mustafar_flat or dvar mflat_anchor)");
}

// level.mflat_px / _py (layout frame) -> level.mflat_in = island name the point is in ("" = none)
mflat_island_at()
{
    level.mflat_in = "";
    for (level.mflat_ii = int("0"); level.mflat_ii < level.mflat_isl.size; level.mflat_ii++)
    {
        level.mflat_if = strtok(level.mflat_isl[level.mflat_ii], "|");
        if (level.mflat_px >= float(level.mflat_if[2]) - 32 && level.mflat_px <= float(level.mflat_if[4]) + 32 && level.mflat_py >= float(level.mflat_if[3]) - 32 && level.mflat_py <= float(level.mflat_if[5]) + 32)
        {
            level.mflat_in = level.mflat_if[1];
            level.mflat_inrole = level.mflat_if[7];
            return;
        }
    }
}

mflat_pad_tick()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.mflat_pi = int("0"); level.mflat_pi < level.players.size; level.mflat_pi++)
    {
        level.mflat_p = level.players[level.mflat_pi];
        if (!isdefined(level.mflat_p) || !isalive(level.mflat_p))
        {
            continue;
        }
        if (!isdefined(level.mflat_p.mflat_cool))
        {
            level.mflat_p.mflat_cool = int("0");
            level.mflat_p.mflat_on = int("0");
        }
        if (gettime() < level.mflat_p.mflat_cool)
        {
            continue;
        }
        level.mflat_hit = int("-1");
        for (level.mflat_qi = int("0"); level.mflat_qi < level.mflat_pads.size; level.mflat_qi++)
        {
            level.mflat_q = strtok(level.mflat_pads[level.mflat_qi], "|");
            level.mflat_pa = level.mflat_base + (float(level.mflat_q[2]), float(level.mflat_q[3]), float(level.mflat_q[4]));
            if (distance2d(level.mflat_p.origin, level.mflat_pa) < 40 && abs(level.mflat_p.origin[2] - level.mflat_pa[2]) < 72)
            {
                level.mflat_hit = level.mflat_qi;
                break;
            }
        }
        if (level.mflat_hit < int("0"))
        {
            level.mflat_p.mflat_on = int("0");
            continue;
        }
        level.mflat_p.mflat_on = level.mflat_p.mflat_on + 1;
        if (level.mflat_p.mflat_on == 1)
        {
            level.mflat_p iprintlnbold("Pad: hold still...");
        }
        if (level.mflat_p.mflat_on < 3)
        {
            continue;
        }
        level.mflat_q = strtok(level.mflat_pads[level.mflat_hit], "|");
        level.mflat_pb = level.mflat_base + (float(level.mflat_q[5]), float(level.mflat_q[6]), float(level.mflat_q[7]) + 8);
        level.mflat_p setorigin(level.mflat_pb);
        level.mflat_p.mflat_on = int("0");
        level.mflat_p.mflat_cool = gettime() + 3000;
        level.mflat_p.mflat_since = gettime();
        mflat_log("pad " + level.mflat_q[1] + " used by player " + level.mflat_pi);
    }
}

// a zombie whose nearest living player is on another island: move it to a zombie spot of that island
mflat_zombie_tick()
{
    if (level.mflat_zs.size == int("0") || !isdefined(level.players))
    {
        return;
    }
    if (isdefined(level.zombie_team))
    {
        level.mflat_ai = getaiarray(level.zombie_team);
    }
    else
    {
        level.mflat_ai = getaiarray("team_two_hundred");
    }
    level.mflat_moved = int("0");
    for (level.mflat_zi = int("0"); level.mflat_zi < level.mflat_ai.size; level.mflat_zi++)
    {
        if (level.mflat_moved >= 3)
        {
            return;
        }
        level.mflat_z = level.mflat_ai[level.mflat_zi];
        if (!isdefined(level.mflat_z) || !isalive(level.mflat_z))
        {
            continue;
        }
        if (isdefined(level.mflat_z.mflat_next) && gettime() < level.mflat_z.mflat_next)
        {
            continue;
        }
        level.mflat_px = level.mflat_z.origin[int("0")] - level.mflat_base[int("0")];
        level.mflat_py = level.mflat_z.origin[1] - level.mflat_base[1];
        mflat_island_at();
        level.mflat_zisl = level.mflat_in;
        level.mflat_best = int("-1");
        level.mflat_bd = 999999;
        for (level.mflat_pi = int("0"); level.mflat_pi < level.players.size; level.mflat_pi++)
        {
            level.mflat_p = level.players[level.mflat_pi];
            if (!isdefined(level.mflat_p) || !isalive(level.mflat_p))
            {
                continue;
            }
            level.mflat_d = distance2d(level.mflat_p.origin, level.mflat_z.origin);
            if (level.mflat_d < level.mflat_bd)
            {
                level.mflat_bd = level.mflat_d;
                level.mflat_best = level.mflat_pi;
            }
        }
        if (level.mflat_best < int("0"))
        {
            return;
        }
        level.mflat_p = level.players[level.mflat_best];
        level.mflat_px = level.mflat_p.origin[int("0")] - level.mflat_base[int("0")];
        level.mflat_py = level.mflat_p.origin[1] - level.mflat_base[1];
        mflat_island_at();
        if (level.mflat_in == "" || level.mflat_in == level.mflat_zisl || level.mflat_inrole == "player_only")
        {
            continue;
        }
        level.mflat_cand = [];
        for (level.mflat_si = int("0"); level.mflat_si < level.mflat_zs.size; level.mflat_si++)
        {
            level.mflat_sf = strtok(level.mflat_zs[level.mflat_si], "|");
            if (level.mflat_sf[1] == level.mflat_in)
            {
                level.mflat_cand[level.mflat_cand.size] = level.mflat_base + (float(level.mflat_sf[2]), float(level.mflat_sf[3]), float(level.mflat_sf[4]));
            }
        }
        level.mflat_z.mflat_next = gettime() + 4000;
        if (level.mflat_cand.size == int("0"))
        {
            continue;
        }
        level.mflat_nav = getclosestpointonnavmesh(level.mflat_cand[randomint(level.mflat_cand.size)]);
        if (!isdefined(level.mflat_nav))
        {
            continue;
        }
        level.mflat_z forceteleport(level.mflat_nav + (float("0"), float("0"), 8), (float("0"), randomint(360), float("0")));
        level.mflat_moved = level.mflat_moved + 1;
    }
}

// player-only islands: after mflat_heat seconds the heat sends the player back through the island's pad
mflat_heat_tick()
{
    level.mflat_heat = getdvarint(@"mflat_heat", @HEAT@);
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.mflat_pi = int("0"); level.mflat_pi < level.players.size; level.mflat_pi++)
    {
        level.mflat_p = level.players[level.mflat_pi];
        if (!isdefined(level.mflat_p) || !isalive(level.mflat_p))
        {
            continue;
        }
        level.mflat_px = level.mflat_p.origin[int("0")] - level.mflat_base[int("0")];
        level.mflat_py = level.mflat_p.origin[1] - level.mflat_base[1];
        mflat_island_at();
        if (level.mflat_in == "" || level.mflat_inrole != "player_only")
        {
            level.mflat_p.mflat_hot = int("0");
            continue;
        }
        if (!isdefined(level.mflat_p.mflat_hot))
        {
            level.mflat_p.mflat_hot = int("0");
        }
        level.mflat_p.mflat_hot = level.mflat_p.mflat_hot + 1;
        if (level.mflat_p.mflat_hot == level.mflat_heat - 10)
        {
            level.mflat_p iprintlnbold("The heat is rising - 10 seconds");
        }
        if (level.mflat_p.mflat_hot < level.mflat_heat)
        {
            continue;
        }
        for (level.mflat_qi = int("0"); level.mflat_qi < level.mflat_pads.size; level.mflat_qi++)
        {
            level.mflat_q = strtok(level.mflat_pads[level.mflat_qi], "|");
            if (level.mflat_q[1] == level.mflat_in + "_out")
            {
                level.mflat_p setorigin(level.mflat_base + (float(level.mflat_q[5]), float(level.mflat_q[6]), float(level.mflat_q[7]) + 8));
                level.mflat_p iprintlnbold("Driven back by the heat");
                break;
            }
        }
        level.mflat_p.mflat_hot = int("0");
    }
}
'''


def gen_islands_gsc(plan, heat=45):
    anc = plan["anchor_bo3"]
    rows = []
    for isl, rects in plan["island_rects"].items():
        role = plan["island_roles"].get(isl, "ground")
        for x0, y0, x1, y1, fz in rects:
            rows.append("island|%s|%.1f|%.1f|%.1f|%.1f|%.1f|%s" % (isl, x0 - anc[0], y0 - anc[1], x1 - anc[0], y1 - anc[1],
                                                                fz - anc[2], role))
    for p in plan["pads"]:
        a, b = p["core_pad"], p["island_arrive"]
        rows.append("pad|%s_in|%.1f|%.1f|%.1f|%.1f|%.1f|%.1f" % (p["island"], a[0] - anc[0], a[1] - anc[1], a[2] - anc[2],
                                                               b[0] - anc[0], b[1] - anc[1], b[2] - anc[2]))
        a, b = p["island_pad"], p["core_arrive"]
        rows.append("pad|%s_out|%.1f|%.1f|%.1f|%.1f|%.1f|%.1f" % (p["island"], a[0] - anc[0], a[1] - anc[1], a[2] - anc[2],
                                                                b[0] - anc[0], b[1] - anc[1], b[2] - anc[2]))
    for z in plan["zombie_spots"]:
        rows.append("zspot|%s|%.1f|%.1f|%.1f" % (z["island"], z["pos"][0] - anc[0], z["pos"][1] - anc[1], z["pos"][2] - anc[2]))
    body = "mflat_rows()\n{\n    r = [];\n" + "".join('    r[r.size] = "%s";\n' % r for r in rows) + "    return r;\n}\n"
    s = ISL_TMPL
    for k, v in (("@USINGS@", geo.USINGS), ("@BO7MAP@", BO7MAP), ("@PADS@", str(2 * len(plan["pads"]))),
                 ("@HEAT@", str(int(heat))), ("@ANCHOR@", "%g %g %g" % tuple(anc))):
        s = s.replace(k, v)
    return s + "\n" + body


# ---------------------------------------------------------------- PNG
def render_layout(plan, rj_new, path, removed):
    from PIL import Image, ImageDraw
    xs, ys = [], []
    for r in plan["rooms"]:
        b = r["bounds_flat"]
        xs += [b["x0"], b["x1"]]
        ys += [b["y0"], b["y1"]]
    pad = 220
    x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
    W = 1500
    sc = W / float(max(x1 - x0, y1 - y0))
    Wp, Hm = int((x1 - x0) * sc), int((y1 - y0) * sc)
    H = Hm + 190
    img = Image.new("RGB", (Wp, H), (250, 250, 247))
    dr = ImageDraw.Draw(img, "RGBA")
    def P(x, y):
        return ((x - x0) * sc, (y1 - y) * sc)
    for r in plan["rooms"]:
        b = r["bounds_flat"]
        col = ISLAND_COLORS.get(r["island"], (220, 220, 220))
        if r["role"] == "player_only":
            col = (250, 200, 200)
        dr.rectangle([P(b["x0"], b["y1"]), P(b["x1"], b["y0"])], fill=col + (255,), outline=(60, 60, 60), width=2)
        if r["bo3_nav_frac"] < 0.3:
            # no BO3 navmesh here: zombies never walked it in BO3 (hatched)
            for k in range(int(b["x0"]), int(b["x1"]), 96):
                a, c = P(k, b["y0"]), P(min(k + (b["y1"] - b["y0"]), b["x1"]), b["y0"] + min(b["y1"] - b["y0"], b["x1"] - k))
                dr.line([a, c], fill=(150, 150, 150, 120), width=1)
    for s in removed:
        t = plan["transform"][s["room"]]
        lo, hi = s["lo"], s["hi"]
        dr.rectangle([P(lo[0] + t["dx"], hi[1] + t["dy"]), P(hi[0] + t["dx"], lo[1] + t["dy"])],
                     fill=(160, 110, 60, 110), outline=(120, 70, 30, 200))
    for r in plan["rooms"]:
        b = r["bounds_flat"]
        cx, cy = P((b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0)
        dz = r["dz"]
        lab = r["room"]
        sub = "z %d->%d" % (r["bo3_floor_z"], r["bo3_floor_z"] + dz) if abs(dz) > 0.5 else "z %d" % r["bo3_floor_z"]
        w1 = dr.textlength(lab) if hasattr(dr, "textlength") else 6 * len(lab)
        w2 = dr.textlength(sub) if hasattr(dr, "textlength") else 6 * len(sub)
        if (b["x1"] - b["x0"]) * sc > 60 and (b["y1"] - b["y0"]) * sc > 26:
            dr.text((cx - w1 / 2, cy - 12), lab, fill=(20, 20, 20))
            dr.text((cx - w2 / 2, cy + 1), sub, fill=(150, 30, 30) if abs(dz) > 0.5 else (60, 60, 60))
    MK = {"perk": (128, 40, 170), "wallbuy": (60, 60, 200), "box": (220, 170, 0), "pap": (220, 30, 30), "power": (0, 170, 200),
          "gum": (240, 80, 170), "start": (30, 80, 230)}
    for r in plan["rooms"]:
        for it in r["items_flat"]:
            k, o = it["kind"], it["pos"]
            x, y = P(o[0], o[1])
            if k == "door":
                dr.rectangle([x - 6, y - 6, x + 6, y + 6], fill=(240, 140, 20, 255), outline=(90, 50, 0, 255))
            elif k == "zspawn":
                dr.line([x - 4, y - 4, x + 4, y + 4], fill=(200, 0, 0, 220), width=2)
                dr.line([x - 4, y + 4, x + 4, y - 4], fill=(200, 0, 0, 220), width=2)
            elif k == "respawn":
                dr.ellipse([x - 3, y - 3, x + 3, y + 3], outline=(30, 80, 230, 255))
            elif k in MK:
                rad = 9 if k in ("pap", "box", "power", "gum", "start") else 6
                dr.ellipse([x - rad, y - rad, x + rad, y + rad], fill=MK[k] + (255,), outline=(0, 0, 0, 255))
                if k in ("pap", "box", "power", "gum", "start"):
                    t = {"pap": "PaP", "box": "BOX", "power": "POWER", "gum": "GUM", "start": "START"}[k]
                    dr.text((x + 11, y - 6), t, fill=MK[k])
    for p in plan["pads"]:
        for a, b in ((p["core_pad"], p["island_arrive"]), (p["island_pad"], p["core_arrive"])):
            ax, ay = P(a[0], a[1])
            bx, by = P(b[0], b[1])
            dr.ellipse([ax - 7, ay - 7, ax + 7, ay + 7], outline=(0, 150, 60, 255), width=3)
            dr.line([ax, ay, bx, by], fill=(0, 150, 60, 160), width=2)
    tt = plan["tiles"]
    y = Hm + 8
    dr.rectangle([0, Hm, Wp, H], fill=(255, 255, 255, 255))
    dr.text((10, y), "MUSTAFAR FLATTENED on %s - every floor on one ground level (BO3 z %g). anchor BO3 %s. %d rooms, %d islands, %d step "
                     "brushes removed, %d pads" % (BO7MAP, GROUND_Z, " ".join("%g" % v for v in plan["anchor_bo3"]), len(plan["rooms"]),
                                                   len(plan["island_rects"]), len(removed), 2 * len(plan["pads"])), fill=(0, 0, 0))
    y += 18
    if tt:
        dr.text((10, y), "collision tiles (flat / 1:1 port): " + "   ".join(
            "%s %d / %s (max room %d)" % (k, v["tiles"], v.get("baseline", "?"), v["max_room"]) for k, v in tt.items()), fill=(0, 0, 0))
    y += 22
    lx = 10
    for k, col in ISLAND_COLORS.items():
        dr.rectangle([lx, y, lx + 16, y + 12], fill=col, outline=(60, 60, 60))
        dr.text((lx + 20, y), ISLANDS[k]["title"][:40], fill=(30, 30, 30))
        lx += 26 + int(6.2 * min(40, len(ISLANDS[k]["title"])))
    y += 20
    dr.text((10, y), "z a->b = BO3 floor z before -> after (red = moved). hatched = no BO3 navmesh (BO3 zombies never walked it). "
                     "brown = stair / ramp steps removed.", fill=(40, 40, 40))
    y += 16
    lx = 10
    for k, col in MK.items():
        dr.ellipse([lx, y + 1, lx + 10, y + 11], fill=col, outline=(0, 0, 0))
        dr.text((lx + 14, y), {"perk": "perk", "wallbuy": "wall buy", "box": "Mystery Box", "pap": "Pack-a-Punch",
                               "power": "power", "gum": "GobbleGum", "start": "player start"}[k], fill=(30, 30, 30))
        lx += 110
    dr.rectangle([lx, y, lx + 10, y + 10], fill=(240, 140, 20), outline=(90, 50, 0))
    dr.text((lx + 14, y), "door", fill=(30, 30, 30))
    lx += 70
    dr.text((lx, y), "x = zombie spot, o = respawn, green ring = pad", fill=(30, 30, 30))
    y += 18
    dr.text((10, y), "1 px = %.1f BO3 units. North = up (BO3 +y)." % (1.0 / sc), fill=(90, 90, 90))
    img.save(path)
    return True


# ---------------------------------------------------------------- build
def build(a):
    os.makedirs(OUT, exist_ok=True)
    rooms, rj, nav = load_inputs()
    moves, roles = {}, {k: "ground" for k in ISLANDS}
    if a.islands:
        with open(a.islands, encoding="utf-8") as f:
            fj = json.load(f)
        for k, v in fj.get("islands", {}).items():
            if v.get("decision") in ("relocated", "own_level"):
                moves[k] = v["move"]
            if v.get("decision") == "player_only":
                roles[k] = "player_only"
    for k in [t.strip() for t in (a.player_only or "").split(",") if t.strip()]:
        if k not in ISLANDS or k == "core":
            sys.exit("unknown island %r (islands: %s)" % (k, ", ".join(x for x in ISLANDS if x != "core")))
        roles[k] = "player_only"
    T = plan_transform(rooms, rj, moves)
    src = geo.map_source(SRC_KEY)
    brushes = geo.map_brushes(src)
    ents = geo.parse_map(src)
    ents_keys = {e["index"]: e["keys"] for e in ents}
    moved, removed, bst = transform_brushes(brushes, rooms, rj, T)
    print("map %s: %d brushes -> %d (%d split into %d pieces), %d stair / ramp steps removed"
          % (os.path.basename(src), bst["in"], len(moved), bst["split"], bst["split_pieces"], bst["steps_removed"]))
    # transformed export
    exp_rooms = os.path.join(EXPORT_DIR, "rooms")
    os.makedirs(exp_rooms, exist_ok=True)
    os.makedirs(os.path.join(EXPORT_DIR, "map_source"), exist_ok=True)
    for old in glob.glob(os.path.join(exp_rooms, "*", "room.json")):
        if os.path.basename(os.path.dirname(old)) not in rooms:
            os.remove(old)
    rj_new = {}
    for r in rooms:
        rem = [s for s in removed if s["room"] == r]
        role = roles.get(T[r]["island"], "ground")
        rj_new[r] = transform_room(rj[r], T[r], role, rem, (r, rooms, {x: rj[x]["bounds"] for x in rooms}, T))
        os.makedirs(os.path.join(exp_rooms, r), exist_ok=True)
        with open(os.path.join(exp_rooms, r, "room.json"), "w", encoding="utf-8") as f:
            json.dump(rj_new[r], f, indent=1)
    mp = os.path.join(EXPORT_DIR, "map_source", MAP_NAME)
    write_map(mp, moved, ents_keys)
    with open(os.path.join(EXPORT_DIR, "map_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"map": "Mustafar (flattened)", "source": "tools/mustafar_flatten.py from D:\\zm_bo7_map_export\\mustafar + "
                   + src, "ground_z": GROUND_Z, "rooms": {r: {"zone": rj[r].get("zone"), "dz": T[r]["dz"]} for r in rooms}}, f, indent=1)
    # anchor: the visible layer's rule (first start of the start room, at its floor) = BO3 (-960,-3520,128) moved
    st = next(r for r in rooms if rj[r].get("player_start_points"))
    o = rj_new[st]["player_start_points"][0]["origin"]
    anchor = [o[0], o[1], float(rj_new[st]["bounds"]["floor_z"])]
    plan = {"tool": "tools/mustafar_flatten.py", "version": 1, "map": KEY, "source_map": SRC_KEY, "bo7map": BO7MAP,
            "ground_z_bo3": GROUND_Z, "anchor_bo3": anchor, "anchor_bo3_original": geo.bo3_anchor(SRC_KEY)[0],
            "anchor_note": "BO3 point that lands on the in-game anchor: the hangar start moved onto the ground level. "
                           "Visible layer: bo3_map_to_bo7.py --map <export> --name mustafar_flat uses the same point.",
            "inputs": {"rooms": os.path.join(geo.EXPORT, "mustafar"), "map": src, "bo3_navmesh": NAV_JSON},
            "outputs": {"export_rooms": exp_rooms, "map": mp},
            "brush_stats": bst, "transform": T, "island_roles": roles, "island_moves": moves}
    plan["analysis"] = evaluate_options(rooms, rj, nav, T, removed)
    plan["rooms"] = []
    for r in rooms:
        b, bn = rj[r]["bounds"], rj_new[r]["bounds"]
        plan["rooms"].append({"room": r, "name": rj[r].get("display_name", ""), "zone": rj[r].get("zone", ""),
                              "island": T[r]["island"], "role": roles.get(T[r]["island"], "ground"),
                              "bo3_floor_z": b["floor_z"], "dz": T[r]["dz"], "dx": T[r]["dx"], "dy": T[r]["dy"],
                              "bounds_bo3": b, "bounds_flat": bn, "bo3_nav_frac": nav[r]["frac"], "bo3_nav_z": [nav[r]["zmin"], nav[r]["zmax"]],
                              "steps_removed": sum(1 for s in removed if s["room"] == r),
                              "items_flat": [{"kind": k, "what": w, "pos": [round(v, 1) for v in p]} for k, w, p in items_of(rj_new[r])]})
    plan["removed_steps"] = removed
    plan["pads"] = pads_for(rooms, rj, T, roles)
    plan["island_rects"] = island_rects(rooms, rj, T)
    plan["zombie_spots"] = [{"island": T[r]["island"], "room": r, "pos": it["pos"]} for r in rooms
                            for it in [x for x in plan["rooms"] if x["room"] == r][0]["items_flat"] if it["kind"] == "zspawn"]
    plan["gameplay_changes"] = gameplay_changes(rooms, rj, rj_new, removed, roles)
    plan["tiles"] = {}
    tiles_rows = {}
    gsc_dir = a.gsc_out or os.path.join(SCRATCH, "gsc")
    if not a.no_tiles:
        tiles_rows = run_tiles(a, anchor, gsc_dir, plan)
    # islands GSC only when there is something to do (pads / player-only); else the layout is one connected navmesh
    if plan["pads"]:
        os.makedirs(gsc_dir, exist_ok=True)
        gp = os.path.join(gsc_dir, "zm_mustafar_flat_islands.gsc")
        with open(gp, "w", encoding="utf-8", newline="\n") as f:
            f.write(gen_islands_gsc(plan))
        print("islands gsc %s" % gp)
        if not a.no_compile:
            plan["islands_gsc_ok"] = geo.compile_check(gp)
    else:
        print("islands gsc: not needed (all islands on the ground level in place, no player-only island)")
    lp = os.path.join(OUT, "mustafar_flat_layout.json")
    with open(lp, "w", encoding="utf-8") as f:
        json.dump(plan, f, indent=1)
    if tiles_rows:
        with open(os.path.join(OUT, "mustafar_flat_tiles.json"), "w", encoding="utf-8") as f:
            json.dump({"tool": "tools/mustafar_flatten.py", "summary": plan["tiles"], "per_room": tiles_rows}, f, indent=1)
    try:
        png = os.path.join(OUT, "mustafar_flat_layout.png")
        render_layout(plan, rj_new, png, removed)
        print("png %s" % png)
    except ImportError:
        print("png skipped (no Pillow: use py -3.12)")
    print("layout %s" % lp)
    print_summary(plan)
    return plan


BASELINE = {"assumed": 7770, "ideal": 4896, "ideal_scale": 4149}   # 1:1 port, phase-1b defaults (own_map_port_tool.md 3b)


def run_tiles(a, anchor, gsc_dir, plan):
    """the geo tool's own pipeline on the transformed set (module API, its files untouched)."""
    geo.MAPS[KEY] = (MAP_NAME, "export", BO7MAP)
    geo.MAP_DIRS = [os.path.join(EXPORT_DIR, "map_source")] + [d for d in geo.MAP_DIRS if d != os.path.join(EXPORT_DIR, "map_source")]
    geo.EXPORT = OUT                   # geo reads EXPORT\<folder>\rooms\<room>\room.json -> OUT\export\rooms\...
    geo.OUT_DATA = OUT
    geo.PLAY_PREFIX[KEY] = "bw_" + KEY
    os.environ.setdefault("BO3BO7_COMPILE_DIR", os.path.join(SCRATCH, "compile"))
    runs = [("assumed", "assumed", False), ("ideal", "ideal", False), ("ideal_scale", "ideal", True)]
    if a.catalog not in (None, "", "assumed", "ideal"):
        runs = [("probe", a.catalog, False), ("probe_scale", a.catalog, True)]
    per_room = {}
    for tag, cat, scale in runs:
        ns = argparse.Namespace(map=KEY, rooms="all", catalog=cat, anchor_bo3=" ".join("%g" % v for v in anchor),
                                gsc_out=gsc_dir, props=False, scale_ok=scale, cap=256.0, name="%s_%s" % (KEY, tag),
                                no_gsc=(tag != "ideal" or a.no_gsc), no_merge=False, picket=16.0, sink=8.0,
                                no_merge2=False, no_compile=a.no_compile)
        print("--- collision tiles, catalog %s%s" % (cat, " + scale" if scale else ""))
        p = geo.run_geo(ns)
        rs = p["rooms"]
        mx = max(rs, key=lambda r: len(r["tiles"]))
        plan["tiles"][tag] = {"tiles": p["total_tiles"], "baseline": BASELINE.get(tag), "max_room": len(mx["tiles"]),
                              "max_room_name": mx["room"], "median_room": sorted(len(r["tiles"]) for r in rs)[len(rs) // 2],
                              "by_purpose": {k: sum(1 for r in rs for t in r["tiles"] if (t["flag"][:1] if not t["flag"].startswith("d:") else "d") == k[:1])
                                             for k in ("wall", "block", "platform", "door")},
                              "collision_boxes": sum(r["stats"]["collision_boxes"] for r in rs),
                              "global_coverage": p["global_check"]["coverage"], "boxes_under_95": p["global_check"]["n_below_95"],
                              "doorways_blocked": sum(len(r["stats"]["doorways_blocked"]) for r in rs),
                              "by_island": {k: sum(len(r["tiles"]) for r in rs if island_of(r["room"]) == k) for k in ISLANDS}}
        for r in rs:
            per_room.setdefault(r["room"], {})[tag] = len(r["tiles"])
        if tag != "ideal":
            # keep the PNG, drop the big plan JSON (rebuild in ~15 s); the ideal plan feeds the loader
            jp = os.path.join(OUT, "%s_%s_geo.json" % (KEY, tag))
            if os.path.isfile(jp):
                os.remove(jp)
    return per_room


def print_summary(plan):
    print("\n=== MUSTAFAR FLATTENED ===")
    for o in plan["analysis"]["options"]:
        print("  %-70s %s" % (o["name"], o["verdict"]))
    for k, v in plan["tiles"].items():
        print("  tiles %-12s %5d (1:1 port %s)  max room %d %s  coverage %.4f  under95 %d  doors blocked %d"
              % (k, v["tiles"], v["baseline"], v["max_room"], v["max_room_name"], v["global_coverage"], v["boxes_under_95"],
                 v["doorways_blocked"]))
    print("  gameplay changes: %d (see mustafar_flat_layout.json gameplay_changes)" % len(plan["gameplay_changes"]))


# ---------------------------------------------------------------- fit on the host navmesh (probe JSON)
def fit(a):
    import numpy as np
    with open(a.json, encoding="utf-8") as f:
        j = json.load(f)
    vals = j.get("values", j)
    lp = os.path.join(OUT, "mustafar_flat_layout.json")
    if not os.path.isfile(lp):
        sys.exit("run build first (%s missing)" % lp)
    with open(lp, encoding="utf-8") as f:
        plan = json.load(f)
    res = fit_plan(plan, vals, a.tol)
    out = a.out or os.path.join(OUT, "mustafar_flat_fit_%s.json" % (vals.get("mapname") or "probe"))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))
    print("fit %s  ->  py -3.12 -I tools\\mustafar_flatten.py build --islands \"%s\"" % (out, out))
    return res


def fit_plan(plan, vals, tol=24.0):
    """core fitted like geo.survey (anchor + yaw); each island then: in place on the core's level -> 'in_place';
    in place on ONE other host level -> 'own_level' (pads, keeps the descent); else the nearest flat patch -> 'relocated'
    (pads); else 'player_only'."""
    import numpy as np
    sg = geo.survey_grid(vals)
    anc = plan["anchor_bo3"]
    rects = {k: [(x0 - anc[0], y0 - anc[1], x1 - anc[0], y1 - anc[1]) for x0, y0, x1, y1, _z in v]
             for k, v in plan["island_rects"].items()}
    core = geo.fit_footprint(sg, rects["core"], tol)
    G = np.array([[np.nan if v is None else v for v in row] for row in sg["grid"]], dtype=float)
    step, (cx0, cy0), zref = sg["step"], sg["corner"], sg["zref"]
    H, W = G.shape
    yaw, A = core["yaw"], core["anchor"]
    base = A[2] - zref
    def samples(rs, dx=0.0, dy=0.0):
        pts = []
        for x0, y0, x1, y1 in rs:
            x = x0 + step / 2.0
            while x < x1:
                y = y0 + step / 2.0
                while y < y1:
                    w = geo.rot_z((x + dx, y + dy, 0.0), yaw)
                    pts.append((int(round((A[0] + w[0] - cx0) / step)), int(round((A[1] + w[1] - cy0) / step))))
                    y += step
                x += step
        return pts
    def heights(pts):
        out = []
        for i, jj in pts:
            out.append(G[jj, i] if 0 <= jj < H and 0 <= i < W else np.nan)
        return np.array(out)
    res = {"probe_map": vals.get("mapname", ""), "tol": tol, "core": core, "islands": {}}
    occupied = set(samples(rects["core"]))
    later = []
    for isl, rs in rects.items():
        if isl == "core":
            continue
        h = heights(samples(rs))
        n = len(h)
        same = float(np.sum(np.abs(h - base) <= tol)) / max(1, n)
        rec = {"samples": n, "in_place_same_level": round(same, 3)}
        res["islands"][isl] = rec
        if same >= 0.9:
            rec["decision"] = "in_place"
            occupied |= set(samples(rs))
            continue
        hv = h[~np.isnan(h)]
        lvl = float(np.median(hv)) if len(hv) else None
        own = float(np.sum(np.abs(h - lvl) <= tol)) / max(1, n) if lvl is not None else 0.0
        rec["in_place_own_level"] = round(own, 3)
        if lvl is not None and own >= 0.9:
            rec["decision"] = "own_level"
            rec["move"] = {"dx": 0.0, "dy": 0.0, "dz": round(lvl - base, 1)}
            occupied |= set(samples(rs))
            continue
        later.append(isl)
    for isl in later:
        rs, rec = rects[isl], res["islands"][isl]
        n = rec["samples"]
        # nearest free flat patch (not under the core or a placed island), searched every 2 cells up to 4000
        best = None
        R = int(4000 / step)
        for dj in range(-R, R + 1, 2):
            for di in range(-R, R + 1, 2):
                if best is not None and math.hypot(di, dj) >= best[0]:
                    continue
                lx, ly = geo.rot_z((di * step, dj * step, 0.0), -yaw)[:2]
                sp = samples(rs, lx, ly)
                if any(c in occupied for c in sp):
                    continue
                hh = heights(sp)
                ok = hh[~np.isnan(hh)]
                if len(ok) < 0.9 * n:
                    continue
                lv = float(np.median(ok))
                f = float(np.sum(np.abs(hh - lv) <= tol)) / max(1, n)
                if f >= 0.9:
                    best = (math.hypot(di, dj), lx, ly, lv - base, f)
        if best:
            occupied |= set(samples(rs, best[1], best[2]))
            rec["decision"] = "relocated"
            rec["move"] = {"dx": round(best[1], 1), "dy": round(best[2], 1), "dz": round(best[3], 1)}
            rec["fraction"] = round(best[4], 3)
        else:
            rec["decision"] = "player_only"
    return res


# ---------------------------------------------------------------- selftest
def selftest(_a):
    ok = True
    rooms, rj, nav = load_inputs()
    T = plan_transform(rooms, rj)
    # 1. every floor on the ground level
    bad = [r for r in rooms if abs(rj[r]["bounds"]["floor_z"] + T[r]["dz"] - GROUND_Z) > 1e-6]
    print("1 floors on ground level: %s" % ("OK" if not bad else "FAIL %s" % bad))
    ok &= not bad
    # 2. steps: the known stairwells lose their steps, nothing else does
    brushes = geo.map_brushes(geo.map_source(SRC_KEY))
    moved, removed, st = transform_brushes(brushes, rooms, rj, T)
    by = {}
    for s in removed:
        by[s["room"]] = by.get(s["room"], 0) + 1
    want = {"hangar_ramp", "control2_stairs", "lava_stairs", "truss_n_stair", "truss_s_stair", "antenna_walk_w"}
    miss = sorted(want - set(by))
    extra = sorted(set(by) - want - {"antenna_step"})
    print("2 steps removed per room %s: %s" % (by, "OK" if not miss and not extra else "FAIL missing %s extra %s" % (miss, extra)))
    ok &= not miss and not extra
    # 3. no removed step is a clip brush or taller than the level change
    tall = [s for s in removed if s["hi"][2] > T[s["room"]]["z_hi"] + STEP_TOL]
    print("3 removed steps stay between the two floors: %s" % ("OK" if not tall else "FAIL %d" % len(tall)))
    ok &= not tall
    # 4. moving changes no brush's class in its room (no floor slab turned into a floating platform etc.)
    B0 = {r: rj[r]["bounds"] for r in rooms}
    B1 = {r: transform_room(rj[r], T[r], "ground", [])["bounds"] for r in rooms}
    def classes(bl, B):
        out = {}
        for b in bl:
            s = geo.brush_solid(b["faces"])
            if not s:
                out[(b["ent"], b["brush"])] = "degenerate"
                continue
            bx = geo.fit_box(s)
            out[(b["ent"], b["brush"])] = geo.classify(bx, b["kind"], B[geo.brush_owner(bx, rooms, B)])
        return out
    c0 = classes([b for b in brushes if (b["ent"], b["brush"]) in set((m["ent"], m["brush"]) for m in moved)], B0)
    c1 = classes(moved, B1)
    diff = [(k, c0.get(k), v) for k, v in c1.items() if k in c0 and c0[k] != v]
    print("4 brush classes unchanged by the move: %s (%d brushes kept, %d split)" % (
        "OK" if not diff else "FAIL %d %s" % (len(diff), diff[:6]), len(moved), st["split"]))
    ok &= not diff
    # 5. export transform: control02 drops 64, its perks land on the new floor, door_lava_hall stays with the low
    #    lava_stairs side (its slab and trigger stand on z 32)
    r = "control02"
    n = transform_room(rj[r], T[r], "ground", [], (r, rooms, B0, T))
    d0, d1 = rj[r]["doors"][0]["origin"][2], n["doors"][0]["origin"][2]
    w0, w1 = rj[r]["wall_buys"][0]["origin"][2], n["wall_buys"][0]["origin"][2]
    good = (d1 == d0 and abs((w1 - w0) - T[r]["dz"]) < 1e-6 and n["bounds"]["floor_z"] == GROUND_Z
            and n["perk_machines"][0]["origin"][2] == GROUND_Z)
    print("5 room.json transform (door z %g -> %g, wall buy %g -> %g, perk z %g, floor %g): %s"
          % (d0, d1, w0, w1, n["perk_machines"][0]["origin"][2], n["bounds"]["floor_z"], "OK" if good else "FAIL"))
    ok &= good
    # 6. fit on a synthetic host grid: flat plain + a lower terrace under Truss North, nothing under the antenna
    anc = [-960.0, -3520.0, GROUND_Z]
    plan = {"anchor_bo3": anc, "island_rects": island_rects(rooms, rj, T)}
    # host world = layout BO3 point - BO3 anchor (the host anchor is world 0 0 0). Navmesh: flat under the core and
    # Truss South, a terrace 384 lower under Truss North, nothing under the antenna, one free flat patch south-east.
    step, n_ = 64.0, 90
    org = (2496.0, 3072.0, 0.0)
    def in_rects(px, py, rs):
        return any(x0 <= px <= x1 and y0 <= py <= y1 for x0, y0, x1, y1, _z in rs)
    rows = []
    for jj in range(2 * n_ + 1):
        line = ""
        for i in range(2 * n_ + 1):
            px, py = org[0] + (i - n_) * step + anc[0], org[1] + (jj - n_) * step + anc[1]
            h = None
            if in_rects(px, py, plan["island_rects"]["core"]) or in_rects(px, py, plan["island_rects"]["truss_s"]):
                h = 0.0
            elif in_rects(px, py, plan["island_rects"]["truss_n"]):
                h = -384.0
            elif 3900 <= px <= 6080 and -1800 <= py <= 900:
                h = 0.0
            line += "." if h is None else geo.DIG[max(0, min(63, int(round(h / 16.0)) + 32))]
        rows.append(line)
    vals = {"nav_step": step, "nav_half_cells": n_, "nav_origin": "%g %g %g" % org}
    for jj, line in enumerate(rows):
        vals["n%d" % jj] = line
    try:
        res = fit_plan(plan, vals, 24.0)
        dec = {k: v["decision"] for k, v in res["islands"].items()}
        good = (res["core"]["fraction"] > 0.99 and dec.get("truss_s") == "in_place" and dec.get("truss_n") == "own_level"
                and dec.get("antenna") in ("relocated", "player_only"))
        print("6 fit on a synthetic grid: core %.3f yaw %d, islands %s: %s" % (res["core"]["fraction"], res["core"]["yaw"], dec,
                                                                             "OK" if good else "FAIL"))
        ok &= good
    except ImportError:
        print("6 fit skipped (no numpy)")
    # 7. islands GSC (a demo with Truss North moved + antenna player-only) compiles with GetZero 0
    T2 = plan_transform(rooms, rj, {"truss_n": {"dx": 0.0, "dy": 900.0, "dz": -384.0}})
    roles = {k: "ground" for k in ISLANDS}
    roles["antenna"] = "player_only"
    plan2 = {"anchor_bo3": [-960.0, -3520.0, GROUND_Z], "island_rects": island_rects(rooms, rj, T2), "island_roles": roles,
             "pads": pads_for(rooms, rj, T2, roles),
             "zombie_spots": [{"island": T2[r]["island"], "pos": [z["origin"][0] + T2[r]["dx"], z["origin"][1] + T2[r]["dy"],
                                                                  z["origin"][2] + T2[r]["dz"]]}
                              for r in rooms for z in rj[r]["zombie_spawns"]]}
    print("7 demo pads: %s" % [(p["island"], p["role"]) for p in plan2["pads"]])
    good = len(plan2["pads"]) == 2
    d = os.path.join(SCRATCH, "selftest")
    os.makedirs(d, exist_ok=True)
    gp = os.path.join(d, "zm_mustafar_flat_islands.gsc")
    with open(gp, "w", encoding="utf-8", newline="\n") as f:
        f.write(gen_islands_gsc(plan2))
    os.environ.setdefault("BO3BO7_COMPILE_DIR", os.path.join(SCRATCH, "compile"))
    c = geo.compile_check(gp)
    lit = literal_zero_scan(gp)
    print("7 islands GSC compile: %s, literal-0 scan: %s" % ("OK" if c else "FAIL" if c is False else "skipped", lit or "none"))
    ok &= good and c is not False and not lit
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def literal_zero_scan(gsc):
    """a bare 0 token in code (not inside a string, not part of a number like 0.25 / 10 / 1000)."""
    hits = []
    with open(gsc, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            code = re.sub(r'"[^"\n]*"', '""', line.split("//")[0])
            if re.search(r"(?<![\w.])0(?![\w.])", code):
                hits.append(n)
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build")
    b.add_argument("--no-tiles", action="store_true", help="skip the collision tiler runs")
    b.add_argument("--no-gsc", action="store_true", help="no collision loader GSC")
    b.add_argument("--no-compile", action="store_true")
    b.add_argument("--gsc-out", default=None, help="where generated GSC goes (default: %%TEMP%%\\mustafar_flatten\\gsc)")
    b.add_argument("--islands", default=None, help="fit json from 'fit' (moves / player-only per island)")
    b.add_argument("--player-only", default=None, help="comma list of islands to make player-only: truss_n,truss_s,antenna")
    b.add_argument("--catalog", default="assumed", help="assumed (runs assumed/ideal/ideal+scale) | <probe json>")
    f = sp.add_parser("fit")
    f.add_argument("json")
    f.add_argument("--tol", type=float, default=24.0)
    f.add_argument("--out", default=None)
    sp.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "build":
        build(a)
    elif a.cmd == "fit":
        fit(a)
    else:
        sys.exit(selftest(a))


if __name__ == "__main__":
    main()
