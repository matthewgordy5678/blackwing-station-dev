r"""map_relic_spots.py - relic portal places + relic trial places of an own map (Map Maker, 12-03).

Project layer "relic_spots" (missing = none, the built pack stays byte-identical):
  {"id", "kind": "portal" | "arena", "band": 1 easy green | 2 medium orange | 3 hard red, "pos": [x, y, floor z], "yaw",
   "room", "after": "" | "power" | "boss" | "quest"}
portal = where a relic portal opens (the ring's middle is 56 above the floor, the ring looks along yaw);
arena = the relic trial place: the squad is moved there for the trial and back to the portal after it.

In game the pack fills level.bw_relic_spots and level.bw_relic_arena once the squad stands on the map, keeps each
portal's .open (doors bought) up to date and empties both when the pack is switched off. The Relic Hunt script
(tools\relic_hunt_gsc.txt) reads them; nothing else does.
"""
import math
import re

LAYER = "relic_spots"
RING_UP = 56.0          # BO7's own portals: middle of the ring above the floor
WALL_OUT = 3.0          # the ring stands this far off the wall
SNAP = 96.0             # a new portal this near a wall is put on it
ARENA_MIN = 450.0       # like the Relic Hunt script: a trial place nearer than this is no trip
ARENA_SIZE = 600.0      # room side for a trial
BANDS = {1: ("easy", "green", "#4ade80"), 2: ("medium", "orange", "#fb923c"), 3: ("hard", "red", "#f87171")}
ARENA_COLOUR = "#c084fc"
AFTER = {"": "nothing (opens when the relic steps are done)", "power": "the power is on", "boss": "the Easter egg boss is killed",
         "quest": "the Easter egg is finished"}
ADD_KINDS = {"relic portal: easy (green)": ("portal", 1), "relic portal: medium (orange)": ("portal", 2),
             "relic portal: hard (red)": ("portal", 3), "relic trial place": ("arena", 1)}
BAND_CHOICES = ["%d %s (%s)" % (b, w, c) for b, (w, c, _h) in BANDS.items()]
AFTER_CHOICES = ["nothing", "power", "boss", "quest"]


def _M():
    import map_maker_core as M
    return M


def spots(proj, kind=None):
    return [o for o in proj.get(LAYER, []) or [] if isinstance(o, dict) and (kind is None or o.get("kind") == kind)]


def band_of(o):
    try:
        return int(o.get("band", 1))
    except (TypeError, ValueError):
        return 0


def colour(o):
    if o.get("kind") == "arena":
        return ARENA_COLOUR
    return BANDS.get(band_of(o), BANDS[1])[2]


def label(o):
    if o.get("kind") == "arena":
        return "relic trial place"
    return "relic portal, %s (%s)" % BANDS.get(band_of(o), ("?", "?", ""))[:2]


def parse_band(text):
    """'2 medium (orange)' / '2' / 'medium' / 'orange' -> 2"""
    t = str(text).strip().lower()
    for b, (w, c, _h) in BANDS.items():
        if t.split(" ")[0] in (str(b), w, c):
            return b
    raise ValueError("difficulty must be easy, medium or hard")


def parse_after(text):
    t = str(text).strip().lower()
    t = "" if t in ("nothing", "none") else t
    if t not in AFTER:
        raise ValueError("opens only after must be: " + ", ".join(AFTER_CHOICES))
    return t


def _wall_boxes(proj, z):
    """(x0, y0, x1, y1, id) of every wall / block box at the height of the ring (door slabs: they open)"""
    M = _M()
    out = []
    for w in proj.get("walls", []) or []:
        if not isinstance(w, dict) or w.get("purpose") in ("door", "platform"):
            continue
        try:
            lo, hi = M._wall_band(w)
            if lo <= z + RING_UP <= hi:
                out.append(M._wall_aabb(w) + (w.get("id"),))
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    return out


def snap_to_wall(proj, x, y, z, reach=SNAP):
    """the nearest wall face within reach -> (x, y, yaw looking away from the wall) or None"""
    best = None
    for x0, y0, x1, y1, _i in _wall_boxes(proj, z):
        for px, py, yaw, along in ((x0 - WALL_OUT, y, 180.0, y0 <= y <= y1), (x1 + WALL_OUT, y, 0.0, y0 <= y <= y1),
                                   (x, y0 - WALL_OUT, 270.0, x0 <= x <= x1), (x, y1 + WALL_OUT, 90.0, x0 <= x <= x1)):
            d = math.hypot(px - x, py - y)
            outside = (x <= x0 if yaw == 180.0 else x >= x1 if yaw == 0.0 else y <= y0 if yaw == 270.0 else y >= y1)
            if along and outside and d <= reach and (best is None or d < best[0]):
                best = (d, px, py, yaw)
    return best[1:] if best else None


def add(proj, kind, x, y, band=1, level=None, grid=None, snap=True):
    """a new portal (put on the wall when one is near) or trial place in the room under x, y -> the record"""
    M = _M()
    rid, gx, gy, fz = M.place_spot(proj, x, y, level, inset=0.0 if kind == "portal" else 48.0, grid=None if kind == "portal" else grid)
    yaw = 90.0
    hit = snap_to_wall(proj, gx, gy, fz) if kind == "portal" and snap else None
    if hit:
        gx, gy, yaw = hit
    o = {"id": M.new_id(proj, "relic"), "kind": kind, "pos": M.rd([gx, gy, fz]), "yaw": yaw, "room": rid}
    if kind == "portal":
        o.update(band=int(band), after="")
    proj.setdefault(LAYER, []).append(o)
    return o


# ===================================================================================================== Validate
def problems(proj, rm=None):
    """Validate rows ({level, kind, text, layer, id, fix}); no relic places -> []"""
    allo = proj.get(LAYER, []) or []
    if not allo:
        return []
    M = _M()
    rows = []

    def row(level, kind, text, oid=None):
        rows.append({"level": level, "kind": kind, "text": text, "layer": LAYER, "id": oid, "fix": None})
    rooms = {r["id"]: r for r in proj.get("rooms", []) or [] if isinstance(r, dict) and r.get("id") is not None}
    try:
        need = _need(proj)
    except Exception as e:  # noqa: BLE001
        need = None
        row("warn", "relic", "relic places: the way to them was not checked (%s)" % e)
    try:
        bg = M.host_background(proj.get("bo7map", ""))
    except Exception:  # noqa: BLE001
        bg = None
    good = []
    for n, o in enumerate(allo):
        oid = o.get("id") if isinstance(o, dict) else None
        try:
            kind, p = o["kind"], [float(v) for v in o["pos"][:3]]
            float(o.get("yaw", 0) or 0)
            if len(p) < 3 or kind not in ("portal", "arena") or oid is None:
                raise ValueError("kind / position / id")
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            row("bad", "malformed", "relic place #%d is malformed (%s): the build leaves it out" % (n + 1, e), oid)
            continue
        name = "%s %s" % (label(o), oid)
        if kind == "portal" and band_of(o) not in BANDS:
            row("bad", "relic", "%s: the difficulty must be 1 easy, 2 medium or 3 hard" % name, oid)
            continue
        if kind == "portal" and (o.get("after") or "") not in AFTER:
            row("bad", "relic", "%s: 'opens only after' must be nothing, power, boss or quest" % name, oid)
            continue
        rid = _room(proj, o)
        if rid is None:
            row("bad", "relic outside", "%s stands outside every room: the build leaves it out" % name, oid)
            continue
        good.append(o)
        if need is not None and rid not in need:
            if kind == "portal":
                row("bad", "relic unreachable", "%s is in room %s, which no route reaches: the build leaves it out" % (name, rid), oid)
            else:
                row("info", "relic", "%s is in room %s, which no route reaches: fine, the squad is moved there and back"
                    % (name, rid), oid)
        fz = float(rooms[rid]["bounds"].get("floor_z", 0.0))
        if abs(p[2] - fz) > 64:
            row("warn", "relic floor", "%s is %d %s the floor of room %s" % (
                name, abs(p[2] - fz), "above" if p[2] > fz else "under", rid), oid)
        pad = 0.0 if kind == "portal" else 16.0
        for x0, y0, x1, y1, wid in _wall_boxes(proj, p[2]):
            if x0 - pad < p[0] < x1 + pad and y0 - pad < p[1] < y1 + pad:
                row("bad", "relic in wall", "%s stands inside wall %s: move it in front of the wall" % (name, wid), oid)
                break
        if bg is not None:
            try:
                x7, y7, _z = M.to_bo7(proj, p[0], p[1], p[2])
                near = any(M.nav_state(bg, x7 + dx, y7 + dy) != "none" for dx in (-60, 0, 60) for dy in (-60, 0, 60))
            except Exception:  # noqa: BLE001
                near = True
            if not near:
                row("warn", "relic navmesh", "%s has no BO7 ground (navmesh) near it: the game skips this place" % name, oid)
        if kind == "arena":
            b = rooms[rid]["bounds"]
            side = min(b["x1"] - b["x0"], b["y1"] - b["y0"])
            if side < ARENA_SIZE:
                row("warn", "relic trial", "%s: room %s is only %d wide; a trial needs about %d" % (name, rid, side, ARENA_SIZE), oid)
            ds = [math.dist(p[:2], q["pos"][:2]) for q in spots(proj, "portal") if len(q.get("pos") or []) >= 2]
            if ds and min(ds) < ARENA_MIN:
                row("warn", "relic trial", "%s is only %d from a relic portal: put it %d or more away" % (name, min(ds), ARENA_MIN), oid)
    ports = [o for o in good if o["kind"] == "portal"]
    if good and not ports:
        row("warn", "relic", "there is a relic trial place but no relic portal: no relics are hunted on this map")
    if ports and len(ports) == len([o for o in ports if o.get("after")]) and _ee_waits(proj) \
            and all(o.get("after") in ("boss", "quest") for o in ports):
        row("bad", "relic", "an Easter egg step waits for a won relic trial, but every relic portal waits for the Easter egg: "
                            "let one portal open after nothing or power")
    return rows


def _ee_waits(proj):
    try:
        import map_ee_steps as ES
        doc = ES.load(proj.get("map", ""))
        return any(s.get("trigger") == "relic" for s in (doc or {}).get("steps", []))
    except Exception:  # noqa: BLE001
        return False


def _room(proj, o):
    """the room the place stands in (its own room when that holds it: rooms can overlap / lie above each other)"""
    M = _M()
    x, y = o["pos"][0], o["pos"][1]
    for r in proj.get("rooms", []) or []:
        b = r["bounds"]
        if r["id"] == o.get("room") and b["x0"] - 8 <= x <= b["x1"] + 8 and b["y0"] - 8 <= y <= b["y1"] + 8:
            return r["id"]
    return M.room_at(proj.get("rooms", []), x, y)


def _need(proj):
    """{room id: [doors to buy]} from the start; rooms missing = no route"""
    import map_import as MI
    return MI._room_doors(proj)


# ===================================================================================================== pack GSC
def pack_rows(proj, log=print):
    """-> rows "kind,band,after,doors,dx,dy,dz,yaw,radius" (doors "a+b" or "-"; "x" = the room has no route)"""
    import map_import as MI
    need = _need(proj)
    rooms = {r["id"]: r for r in proj.get("rooms", [])}
    out = []
    for o in spots(proj):
        try:
            p = [float(v) for v in o["pos"][:3]]
            kind, b, after = o["kind"], band_of(o), o.get("after") or ""
            rid = _room(proj, o)
            if len(p) < 3 or kind not in ("portal", "arena") or (kind == "portal" and (b not in BANDS or after not in AFTER)):
                raise ValueError("bad values")
        except (KeyError, TypeError, ValueError, IndexError) as e:
            log("  WARNING relic place %s left out (%s)" % (o.get("id"), e))
            continue
        if rid is None or (kind == "portal" and rid not in need):
            log("  WARNING relic place %s left out (%s)" % (o.get("id"), "outside every room" if rid is None else "no route to room " + rid))
            continue
        doors = "x" if rid not in need else "+".join(re.sub(r"[,+ |\"]", "_", str(d)) for d in need[rid]) or "-"
        bd = rooms[rid]["bounds"]
        scale = MI._runtime_local_point(proj, [p[0] + 100.0, p[1], p[2]])[0] - MI._runtime_local_point(proj, p)[0]
        rad = min(p[0] - bd["x0"], bd["x1"] - p[0], p[1] - bd["y0"], bd["y1"] - p[1]) - 48.0
        rad = max(160.0, min(800.0, rad * abs(scale) / 100.0))
        out.append("%s,%d,%s,%s,%.1f,%.1f,%.1f,%g,%.0f" % (
            kind, b if kind == "portal" else 1, (after if kind == "portal" else "") or "-", doors,
            *MI._runtime_local_point(proj, p), float(o.get("yaw", 0) or 0), rad))
    return out


TICK = r'''
// ---------------------------------------------------------------- relic places (Map Maker: relic portal / relic trial place)
// rows "kind,band,after,doors,dx,dy,dz,yaw,radius"
gp_@KEY@_rel_rows()
{
    r = [];
@ROWS@
    return r;
}

// every gate check, just before it: fills level.bw_relic_spots / level.bw_relic_arena for the Relic Hunt script once the
// squad stands on the map (again when the anchor moves), empties them when this pack is switched off
gp_@KEY@_rel_tick()
{
    if (!isdefined(level.gp_@KEY@_want) || level.gp_@KEY@_want != 1)
    {
        if (isdefined(level.gp_@KEY@_rel_bb))
        {
            level.gp_@KEY@_rel_bb = undefined;
            level.bw_relic_spots = undefined;
            level.bw_relic_arena = undefined;
        }
        return;
    }
    if (!isdefined(level.gp_@KEY@_anchored) || level.gp_@KEY@_anchored != 1 || !isdefined(level.gp_@KEY@_base) || !isdefined(level.players))
    {
        return;
    }
    level.gp_@KEY@_rel_in = int("0");
    for (level.gp_@KEY@_rel_i = int("0"); level.gp_@KEY@_rel_i < level.players.size; level.gp_@KEY@_rel_i++)
    {
        level.gp_@KEY@_rel_p = level.players[level.gp_@KEY@_rel_i];
        if (!isdefined(level.gp_@KEY@_rel_p))
        {
            continue;
        }
        if (isdefined(level.gp_@KEY@_rel_p.gp_@KEY@_sm) && level.gp_@KEY@_rel_p.gp_@KEY@_sm >= 1)
        {
            level.gp_@KEY@_rel_in = int("1");
        }
        if (isdefined(level.gp_@KEY@_rel_p.bw_relic_moved))
        {
            // the trial moved this player (maybe to a lower floor): not a fall, not a put-back by the host
            level.gp_@KEY@_rel_p.bw_relic_moved = undefined;
            if (isdefined(level.gp_@KEY@_rel_p.gp_@KEY@_sm) && level.gp_@KEY@_rel_p.gp_@KEY@_sm >= 1)
            {
                level.gp_@KEY@_rel_p.gp_@KEY@_sm = int("2");
                level.gp_@KEY@_rel_p.gp_@KEY@_smt = level.gp_@KEY@_rel_p.origin;
            }
        }
    }
    if (!isdefined(level.gp_@KEY@_rel_bb))
    {
        if (level.gp_@KEY@_rel_in != 1)
        {
            return;
        }
        level.gp_@KEY@_rel_new = int("1");
    }
    else
    {
        level.gp_@KEY@_rel_new = int("0");
        if (distancesquared(level.gp_@KEY@_rel_bb, level.gp_@KEY@_base) > 1)
        {
            level.gp_@KEY@_rel_new = int("1");
        }
    }
    if (level.gp_@KEY@_rel_new == 1)
    {
        level.gp_@KEY@_rel_bb = level.gp_@KEY@_base;
        level.gp_@KEY@_rel_l = gp_@KEY@_rel_rows();
        level.gp_@KEY@_rel_s = [];
        level.gp_@KEY@_rel_a = [];
        for (level.gp_@KEY@_rel_i = int("0"); level.gp_@KEY@_rel_i < level.gp_@KEY@_rel_l.size; level.gp_@KEY@_rel_i++)
        {
            level.gp_@KEY@_rel_f = strtok(level.gp_@KEY@_rel_l[level.gp_@KEY@_rel_i], ",");
            level.gp_@KEY@_dx = float(level.gp_@KEY@_rel_f[4]);
            level.gp_@KEY@_dy = float(level.gp_@KEY@_rel_f[5]);
            level.gp_@KEY@_dz = float(level.gp_@KEY@_rel_f[6]);
            gp_@KEY@_world();
            // onto the host ground like the machines (ip_machz reads ip_f: a row without its field 11)
            level.gp_@KEY@_ip_f = level.gp_@KEY@_rel_f;
            gp_@KEY@_ip_machz();
            level.gp_@KEY@_rel_o = spawnstruct();
            level.gp_@KEY@_rel_o.need = level.gp_@KEY@_rel_f[3];
            level.gp_@KEY@_rel_o.open = int("0");
            level.gp_@KEY@_rel_o.rad = float(level.gp_@KEY@_rel_f[8]);
            if (level.gp_@KEY@_rel_f[int("0")] == "arena")
            {
                level.gp_@KEY@_rel_o.origin = level.gp_@KEY@_w;
                level.gp_@KEY@_rel_o.angles = (float("0"), float(level.gp_@KEY@_rel_f[7]) + level.gp_@KEY@_ry, float("0"));
                level.gp_@KEY@_rel_a[level.gp_@KEY@_rel_a.size] = level.gp_@KEY@_rel_o;
                continue;
            }
            level.gp_@KEY@_rel_o.origin = level.gp_@KEY@_w + (float("0"), float("0"), float("@UP@"));
            level.gp_@KEY@_rel_o.angles = (float("90"), float(level.gp_@KEY@_rel_f[7]) + level.gp_@KEY@_ry, float("0"));
            level.gp_@KEY@_rel_o.band = int(level.gp_@KEY@_rel_f[1]);
            level.gp_@KEY@_rel_o.after = "";
            if (level.gp_@KEY@_rel_f[2] != "-")
            {
                level.gp_@KEY@_rel_o.after = level.gp_@KEY@_rel_f[2];
            }
            level.gp_@KEY@_rel_s[level.gp_@KEY@_rel_s.size] = level.gp_@KEY@_rel_o;
        }
        level.bw_relic_spots = level.gp_@KEY@_rel_s;
        level.bw_relic_arena = level.gp_@KEY@_rel_a;
        gp_@KEY@_log("relics", "" + level.gp_@KEY@_rel_s.size + " relic portals, " + level.gp_@KEY@_rel_a.size + " trial places");
    }
    // a portal behind a door that is not bought yet stays shut
    level.gp_@KEY@_rel_b = " ";
    if (isdefined(level.gp_@KEY@_ip_bought))
    {
        level.gp_@KEY@_rel_b = " " + level.gp_@KEY@_ip_bought + " ";
    }
    for (level.gp_@KEY@_rel_i = int("0"); level.gp_@KEY@_rel_i < level.gp_@KEY@_rel_s.size; level.gp_@KEY@_rel_i++)
    {
        level.gp_@KEY@_rel_o = level.gp_@KEY@_rel_s[level.gp_@KEY@_rel_i];
        if (level.gp_@KEY@_rel_o.open == 1)
        {
            continue;
        }
        level.gp_@KEY@_rel_o.open = int("1");
        if (level.gp_@KEY@_rel_o.need == "-")
        {
            continue;
        }
        level.gp_@KEY@_rel_t = strtok(level.gp_@KEY@_rel_o.need, "+");
        for (level.gp_@KEY@_rel_k = int("0"); level.gp_@KEY@_rel_k < level.gp_@KEY@_rel_t.size; level.gp_@KEY@_rel_k++)
        {
            if (!issubstr(level.gp_@KEY@_rel_b, " " + level.gp_@KEY@_rel_t[level.gp_@KEY@_rel_k] + " "))
            {
                level.gp_@KEY@_rel_o.open = int("0");
            }
        }
    }
}
'''


def import_gate(s, key, proj, log=print):
    """map_import.gen_import_gsc hook: adds the rows + tick to the pack. No portal in the project -> s unchanged."""
    if not spots(proj):
        return s
    rows = pack_rows(proj, log)
    np_ = len([r for r in rows if r.startswith("portal,")])
    if not np_:
        log("  relic places: no usable portal, nothing written")
        return s
    gate = "        gp_%s_ip_gate();\n" % key
    if s.count(gate) != 1:
        raise SystemExit("loader template changed (gate call) - update map_relic_spots.import_gate")
    s = s.replace(gate, "        gp_%s_rel_tick();\n" % key + gate)
    body = TICK.replace("@ROWS@", "\n".join('    r[r.size] = "%s";' % r for r in rows)).replace("@UP@", "%g" % RING_UP)
    log("  relic places: %d portals, %d trial places" % (np_, len(rows) - np_))
    return s.rstrip("\n") + "\n" + body.replace("@KEY@", key)
