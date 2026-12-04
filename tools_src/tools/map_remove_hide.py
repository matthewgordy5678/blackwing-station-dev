r"""map_remove_hide.py - REMOVE / HIDE host props, for EVERY map project (12-01, claude-remove-hide).

One shared piece for the Map Maker's "Remove / Hide" panel, the import packs (tools\map_import.py, the pack GATE) and
the Starting Room bundle (tools\startroom\make_startroom.py). It generalizes the start room's 12-01 "clear_host" step:
the SAME GSC and the SAME project settings everywhere.

Project settings (Map Maker project JSON, key "remove_hide"; missing = off, the pack is then byte-identical):
    {"mode": "off" | "near" | "all" | "pick",
     "margin": 1200,                       near: our rooms rectangle + this many units
     "picked": [{"host": "zm_sat_mantis", "model": "...", "origin": [x, y, z], "delete": false}, ...]}
    off   nothing (no GSC emitted)
    near  hide loose host props near our rooms (rooms rectangle + margin, |dz| <= 700 of the anchor)
    all   hide ALL loose host props on the map
    pick  hide the hand-picked ones (model + spot, BO7 world coordinates from the host dump)

In game (BO7, inside the pack's own GSC - no new script file; Kronos rules: no literal 0, level fields only):
  * at script start, before any pack of ours spawns anything, every PLAIN host script_model is listed: no targetname,
    no script_noteworthy, no bw_ours field, a model name, model not on the keep list (KEEP_WORDS: box, PaP, perks,
    wall-buys, doors / debris, quest / EE items, power switches, ...). Players / AI / triggers / brushes are never
    script_models, so they are never touched. Our own props (packs, look-alike pieces) spawn later, so they are
    never in the list.
  * once the pack is on and anchored, the mode is applied with hide(): REVERSIBLE (dvar bw_clear_host 0 shows them
    again; changing mode / margin re-applies). hide() keeps the entity: it does NOT free entity budget.
  * dvars: bw_clear_host (1 / 0), bw_clear_mode (project | off | near | all | pick, or 0-3), bw_clear_margin
    (-1 = project), bw_clear_delete (1 = picked rows marked delete are deleted - only models proven harmless in
    data\remove_hide\delete_proven.json can be marked, none yet), status bw_clear_host_st.
  * houses / terrain / grass are WORLD GEOMETRY (not entities): no script can remove them.

BO3 / WaW / BO1 targets: export_hide_script() writes a small start-of-match script that hides the same kind of props
(script_models by model name, plain ones only) - UNVERIFIED there (see the file header it writes).

    py -3.12 tools\map_remove_hide.py preview <project.json> [--host zm_sat_mantis] [--mode near --margin 1200]
    py -3.12 tools\map_remove_hide.py list <host> [--search table]          plain host props from the dump
    py -3.12 tools\map_remove_hide.py gsc <project.json> [--key K]           the GSC block the pack gets
    py -3.12 tools\map_remove_hide.py export <project.json> --target bo3|waw|bo1 [--out DIR]
"""
import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
WORKBENCH = os.path.dirname(HERE)
DATA = os.path.join(WORKBENCH, "data")
PROVEN_FILE = os.path.join(DATA, "remove_hide", "delete_proven.json")
STAGING = r"D:\zm_bo7_staging\remove_hide"

MODES = ("off", "near", "all", "pick")
MODE_NUM = {"off": 0, "near": 1, "all": 2, "pick": 3}
MODE_TEXT = {"off": "Off",
             "near": "Hide loose props near my rooms",
             "all": "Hide ALL loose host props on the map",
             "pick": "Pick by hand"}
DEFAULT_MARGIN = 1200.0        # the Mustafar start room value the owner saw in game (12-01 claude-sr-bounds)
MARGIN_MAX = 6000.0
DZ_MAX = 700.0                 # near: props more than this above / below the anchor are left alone
PICK_R, PICK_DZ = 48.0, 96.0   # pick: a row matches the same model within this distance of its spot
MAX_PICK_ROWS = 400            # constants per GSC function stay far under the ~2400 limit

# the in-game keep list: a model containing any of these is NEVER hidden (gameplay). The start room's CLEAR_BLOCK
# (12-01) plus the safe words of map_clear_replace.PROTECTED_MODEL_WORDS (too generic ones like "lock" - matches
# "block" - or "key" / "board" / "lift" left out: they would keep ordinary clutter).
KEEP_WORDS = ["mystery_box", "ammo_crate", "perk", "pap", "packapunch", "crafting", "wunderfizz", "exfil", "armor",
              "wallbuy", "weapon", "spawner", "door", "gate", "trap", "quest", "power", "elevator", "zipline",
              "teleport",
              "mystery", "magic_box", "magicbox", "vending", "pack_a_punch", "craft", "buildable", "easter", "ee_",
              "generator", "debris", "barricade", "barrier", "chalk", "wall_buy", "switch", "lever", "button",
              "trigger", "objective", "rift", "portal", "altar", "aether", "audio_log", "workbench", "gobble", "gum_",
              "ammo",
              # Muse map_hide / map_remove_all (12-01) HOST_KEEP_SUBSTRINGS: the host's own spawn path
              "riser", "player_start", "info_player"]
WORLD_NOTE = ("Houses, terrain, grass, rocks and other map geometry are WORLD GEOMETRY, not entities: no script can "
              "remove them. Only loose script_model props can be hidden.")
HIDE_NOTE = ("hide() keeps the entity: hiding does NOT free entity budget. Only a proven-safe delete frees one. A hidden "
             "prop stays solid unless 'pass through' is ticked.")


# ===================================================================================================== settings
def settings(proj):
    """the project's remove_hide settings, normalised (a missing section = off)"""
    s = dict((proj or {}).get("remove_hide") or {})
    mode = str(s.get("mode") or "off").lower()
    if mode not in MODES:
        mode = "off"
    try:
        margin = float(s.get("margin", DEFAULT_MARGIN))
    except (TypeError, ValueError):
        margin = DEFAULT_MARGIN
    margin = max(0.0, min(MARGIN_MAX, margin))
    picked = []
    for p in s.get("picked") or []:
        try:
            o = [float(v) for v in p["origin"]][:3]
            if len(o) == 3 and str(p.get("model") or ""):
                picked.append({"host": str(p.get("host") or ""), "model": str(p["model"]), "origin": o,
                               "delete": bool(p.get("delete"))})
        except (KeyError, TypeError, ValueError):
            continue
    # ghost (Muse map_hide --ghost): hidden props also notsolid() so players / zombies pass through; default off =
    # a hidden prop stays SOLID (an invisible wall, not a hole)
    return {"mode": mode, "margin": margin, "picked": picked, "ghost": bool(s.get("ghost"))}


def set_settings(proj, mode=None, margin=None, picked=None, ghost=None):
    """write remove_hide into the project dict (in memory); mode off with no picks removes the section"""
    s = settings(proj)
    if mode is not None:
        if mode not in MODES:
            raise ValueError("mode must be one of %s" % ", ".join(MODES))
        s["mode"] = mode
    if margin is not None:
        s["margin"] = max(0.0, min(MARGIN_MAX, float(margin)))
    if ghost is not None:
        s["ghost"] = bool(ghost)
    if picked is not None:
        s["picked"] = settings({"remove_hide": {"picked": picked}})["picked"]
    if s["mode"] == "off" and not s["picked"]:
        proj.pop("remove_hide", None)
    else:
        proj["remove_hide"] = s
    return s


def is_on(proj):
    return settings(proj)["mode"] != "off"


# ===================================================================================================== host dump
def kronos_dir():
    try:
        import bw_paths
        return bw_paths.kronos()
    except Exception:  # noqa: BLE001
        return os.path.join(os.path.dirname(WORKBENCH), "cod25", "kronos")


def dump_path(host):
    return os.path.join(kronos_dir(), "bw_host_dump", "%s.json" % host)


def parse_dump(values):
    """kronos\\bw_host_dump\\<host>.json "values": e<N> = classname|targetname|noteworthy|model|x y z|dist"""
    out = []
    for k, v in (values or {}).items():
        if not re.fullmatch(r"e\d+", str(k)):
            continue
        f = str(v).split("|")
        if len(f) < 5:
            continue
        try:
            o = [float(t) for t in f[4].split()][:3]
        except ValueError:
            continue
        if len(o) < 3:
            continue
        nul = lambda t: "" if t in ("-", "") else t  # noqa: E731
        try:
            dist = float(f[5]) if len(f) > 5 else None
        except ValueError:
            dist = None
        out.append({"id": k, "classname": nul(f[0]), "targetname": nul(f[1]), "noteworthy": nul(f[2]),
                    "model": nul(f[3]), "origin": o, "dist": dist})
    out.sort(key=lambda e: int(e["id"][1:]))
    return out


def load_dump(host, path=None):
    """-> (entities, info) ; entities [] when there is no dump for that host"""
    p = path or dump_path(host)
    try:
        with open(p, encoding="utf-8-sig") as fh:
            vals = json.load(fh).get("values", {})
    except (OSError, ValueError, AttributeError):
        return [], {"path": p, "found": False, "summary": ""}
    return parse_dump(vals), {"path": p, "found": True, "summary": str(vals.get("summary", ""))}


def keep_word(model):
    low = str(model or "").lower()
    for w in KEEP_WORDS:
        if w in low:
            return w
    return None


def keep_reason(e, ours=()):
    """why the in-game clear never touches this entity (the GSC applies the same rules), or None = hideable"""
    if e.get("classname") != "script_model":
        return "not a loose prop (%s)" % (e.get("classname") or "no classname")
    if e.get("targetname"):
        return "named %s (stock scripts use it)" % e["targetname"]
    if e.get("noteworthy"):
        return "script_noteworthy %s (stock scripts use it)" % e["noteworthy"]
    if not e.get("model"):
        return "no model name"
    w = keep_word(e["model"])
    if w:
        return "gameplay (%s) - always kept" % w
    if e["model"] in ours:
        return "our own look-alike / pack prop model"
    return None


def ours_models(proj):
    """models our own packs spawn on this host (pack props, machines, look-alike pieces): never offered for picking"""
    out = set()
    for p in (proj or {}).get("props") or []:
        for k in ("bo7_model", "stand_in"):
            if p.get(k):
                out.add(str(p[k]))
    host = (proj or {}).get("bo7map") or ""
    ld = os.path.join(DATA, "lookalike")
    md = os.path.join(DATA, "maps")
    files = []
    for d in (ld, md):
        try:
            files += [os.path.join(d, f) for f in os.listdir(d)
                      if f.endswith(".json") and ("lookalike" in f or "profile" in f) and (not host or host in f)]
        except OSError:
            pass

    def walk(x, key=""):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "per_model" and isinstance(v, dict):
                    out.update(str(m) for m in v.keys())
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, key)
        elif isinstance(x, str) and key in ("bo7", "model", "bo7_model", "bo7_model_on"):
            if re.fullmatch(r"[A-Za-z0-9_:]+", x) and len(x) > 4:
                out.add(x)
    for f in files:
        try:
            with open(f, encoding="utf-8-sig") as fh:
                walk(json.load(fh))
        except (OSError, ValueError):
            continue
    return out


def delete_proven(host=None):
    """{model: evidence} of models whose delete() is PROVEN harmless in our logs (data\\remove_hide\\delete_proven.json:
    {"<host> or *": {"<model>": "log evidence"}}). Empty until a test proves one."""
    try:
        with open(PROVEN_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for h, rows in d.items():
        if h.startswith("_") or not isinstance(rows, dict):
            continue
        if h == "*" or host is None or h == host:
            out.update({str(m): str(ev) for m, ev in rows.items()})
    return out


# ===================================================================================================== geometry
def startroom_yaw(proj):
    """the yaw the loader turns the layout by: start-room variants set dvar geo_<key>_yaw from the placement; a plain
    import pack does not bake proj["yaw"] (map_import), so 0"""
    if ((proj or {}).get("import") or {}).get("startroom") is not None:
        return float(proj.get("yaw") or 0.0)
    return 0.0


def rooms_rect(proj):
    """our rooms rectangle relative to the BO3 anchor (the loader's dx / dy frame), no margin"""
    a3 = proj["anchor_bo3"]
    b = [r["bounds"] for r in proj.get("rooms") or [] if r.get("bounds")]
    if not b:
        return [0.0, 0.0, 0.0, 0.0]
    return [min(v["x0"] for v in b) - a3[0], min(v["y0"] for v in b) - a3[1],
            max(v["x1"] for v in b) - a3[0], max(v["y1"] for v in b) - a3[1]]


def to_local(proj, origin, yaw=None):
    """a host world point -> the loader's room frame (the GSC does the same with the live anchor)"""
    a7 = proj["anchor_bo7"]
    ry = math.radians(startroom_yaw(proj) if yaw is None else yaw)
    dx, dy = origin[0] - a7[0], origin[1] - a7[1]
    c, s = math.cos(ry), math.sin(ry)
    return dx * c + dy * s, dy * c - dx * s, origin[2] - a7[2]


def to_world(proj, x, y, yaw=None):
    a7 = proj["anchor_bo7"]
    ry = math.radians(startroom_yaw(proj) if yaw is None else yaw)
    c, s = math.cos(ry), math.sin(ry)
    return a7[0] + x * c - y * s, a7[1] + x * s + y * c


def in_near(proj, e, margin, rect=None, yaw=None):
    r = rect or rooms_rect(proj)
    x, y, dz = to_local(proj, e["origin"], yaw)
    return r[0] - margin <= x <= r[2] + margin and r[1] - margin <= y <= r[3] + margin and abs(dz) <= DZ_MAX


def _same_spot(e, p):
    return (e.get("model") == p["model"] and math.hypot(e["origin"][0] - p["origin"][0],
                                                         e["origin"][1] - p["origin"][1]) <= PICK_R
            and abs(e["origin"][2] - p["origin"][2]) <= PICK_DZ)


# ===================================================================================================== preview
def preview(proj, ents=None, host=None, mode=None, margin=None, picked=None):
    """what the in-game step would do with these settings, on the dumped host entities.
    -> {"mode", "margin", "total" (plain hideable host props in the dump), "hide", "delete", "kept" [(ent, why)],
        "rows" [{ent, state: hide|delete|keep|leave, why}], "frees", "notes" [...], "dump" info}"""
    s = settings(proj)
    mode = mode or s["mode"]
    margin = s["margin"] if margin is None else float(margin)
    picked = s["picked"] if picked is None else picked
    host = host or proj.get("bo7map")
    info = {"found": ents is not None, "path": "(given)", "summary": ""}
    if ents is None:
        ents, info = load_dump(host)
    ours = ours_models(proj)
    proven = delete_proven(host)
    rect = rooms_rect(proj) if proj.get("anchor_bo3") and proj.get("rooms") else None
    hp = [p for p in picked if not p.get("host") or p["host"] == host]
    rows, kept = [], []
    nh = nd = total = 0
    for e in ents:
        why = keep_reason(e, ours)
        if why:
            kept.append((e, why))
            rows.append({"ent": e, "state": "keep", "why": why})
            continue
        total += 1
        st = "leave"
        if mode == "all":
            st = "hide"
        elif mode == "near" and rect is not None and proj.get("anchor_bo7"):
            st = "hide" if in_near(proj, e, margin, rect) else "leave"
        elif mode == "pick":
            p = next((p for p in hp if _same_spot(e, p)), None)
            if p is not None:
                st = "delete" if p.get("delete") and e["model"] in proven else "hide"
        nh += st == "hide"
        nd += st == "delete"
        rows.append({"ent": e, "state": st, "why": ""})
    notes = [WORLD_NOTE, HIDE_NOTE]
    if not info.get("found"):
        notes.insert(0, "No host dump for %s yet (kronos\\bw_host_dump\\%s.json): the counts are unknown until one is "
                        "made in game; 'all' still hides every loose prop there." % (host, host))
    elif info.get("summary"):
        notes.insert(0, "Dump: %s (only entities near the host start are dumped; 'all' also hides ones farther out)"
                     % info["summary"])
    if mode == "pick":
        miss = [p for p in hp if not any(_same_spot(e, p) for e in ents)]
        if miss:
            notes.append("%d picked row(s) match nothing in the dump (moved / other host?)" % len(miss))
    return {"mode": mode, "margin": margin, "host": host, "total": total, "hide": nh, "delete": nd,
            "kept": kept, "rows": rows, "frees": nd, "notes": notes, "dump": info, "rect": rect,
            "text": "will hide %d of %d loose host props%s (%d always kept)" % (
                nh + nd, total, (", delete %d" % nd) if nd else "", len(kept))}


def budget_line(proj, pv):
    """entity math for the panel: hide frees nothing, delete frees one each"""
    try:
        import map_budget as MB
        base = MB.OWNER_BASE.get(proj.get("bo7map"))
    except Exception:  # noqa: BLE001
        base = None
    return "Entity budget: host base %s; this step frees %d entit%s (%s)." % (
        "~%d" % base if base else "?", pv["frees"], "y" if pv["frees"] == 1 else "ies",
        "hide keeps them" if not pv["frees"] else "delete")


def plot_rows(proj, pv):
    """top-view data for the panel: [(x, y, state)] in world coords + our rooms (world rects) + the near box polygon"""
    pts = [(r["ent"]["origin"][0], r["ent"]["origin"][1], r["state"]) for r in pv["rows"]]
    rooms, box = [], None
    if proj.get("anchor_bo3") and proj.get("anchor_bo7"):
        a3 = proj["anchor_bo3"]
        for r in proj.get("rooms") or []:
            b = r.get("bounds")
            if b:
                rooms.append([to_world(proj, x - a3[0], y - a3[1]) for x, y in (
                    (b["x0"], b["y0"]), (b["x1"], b["y0"]), (b["x1"], b["y1"]), (b["x0"], b["y1"]))])
        if pv.get("rect") and pv["mode"] == "near":
            r, m = pv["rect"], pv["margin"]
            box = [to_world(proj, x, y) for x, y in ((r[0] - m, r[1] - m), (r[2] + m, r[1] - m),
                                                      (r[2] + m, r[3] + m), (r[0] - m, r[3] + m))]
    return {"points": pts, "rooms": rooms, "box": box}


def host_props(host, proj=None, search=""):
    """the pick list: plain hideable host props from the dump (search = model substring)"""
    ents, _info = load_dump(host)
    ours = ours_models(proj) if proj else set()
    q = (search or "").lower().strip()
    return [e for e in ents if keep_reason(e, ours) is None and (not q or q in e["model"].lower())]


def live_status():
    """the last in-game status line (dvar bw_clear_host_st as the pack logs it: 'clear' rows in geo_port_dbg)"""
    d = os.path.join(kronos_dir(), "geo_port_dbg")
    best = None
    try:
        names = os.listdir(d)
    except OSError:
        return None
    for f in names:
        p = os.path.join(d, f)
        try:
            with open(p, encoding="utf-8-sig") as fh:
                vals = json.load(fh).get("values", {})
        except (OSError, ValueError, AttributeError):
            continue
        for k, v in vals.items():
            if k.endswith(".clear"):
                t = os.path.getmtime(p)
                if best is None or t > best[0]:
                    best = (t, "%s: %s" % (k[:-6], v))
    return best[1] if best else None


# ===================================================================================================== BO7 GSC
RH_GSC = r"""
// ---------------------------------------------------------------- REMOVE / HIDE host props (tools/map_remove_hide.py)
// Plain host script_models (no targetname / script_noteworthy / bw_ours, a model not on the keep list) are listed at
// script start, before any pack of ours spawns. Mode = level.gp_@G@_vclr (project remove_hide: 1 near our rooms
// rectangle + margin, 2 all, 3 picked rows); dvar bw_clear_mode overrides (project / off / near / all / pick or 0-3),
// bw_clear_margin overrides the margin (-1 = project). hide() is reversible (bw_clear_host 0 = show all again) and
// keeps the entity. Picked rows marked delete are deleted only with bw_clear_delete 1. Status: bw_clear_host_st.
gp_@G@_clr_block(m)
{
    if (!isdefined(level.gp_@G@_clr_bw))
    {
        level.gp_@G@_clr_bw = [];
@WORDS@
    }
    for (level.gp_@G@_clr_bi = int("0"); level.gp_@G@_clr_bi < level.gp_@G@_clr_bw.size; level.gp_@G@_clr_bi++)
    {
        if (issubstr(m, level.gp_@G@_clr_bw[level.gp_@G@_clr_bi]))
        {
            return int("1");
        }
    }
    return int("0");
}

gp_@G@_clr_snap()
{
    if (getdvar("bw_clear_host") == "")
    {
        setdvar("bw_clear_host", "1");
    }
    if (getdvar("bw_clear_mode") == "")
    {
        setdvar("bw_clear_mode", "project");
    }
    if (getdvar("bw_clear_margin") == "")
    {
        setdvar("bw_clear_margin", "-1");
    }
    if (getdvar("bw_clear_delete") == "")
    {
        setdvar("bw_clear_delete", "0");
    }
    level.gp_@G@_clr_l = [];
    level.gp_@G@_clr_h = [];
    level.gp_@G@_clr_bym = [];
    level.gp_@G@_clr_done = int("0");
    level.gp_@G@_clr_sig = "";
    level.gp_@G@_clr_a = getentarray("script_model", "classname");
    for (level.gp_@G@_clr_i = int("0"); level.gp_@G@_clr_i < level.gp_@G@_clr_a.size; level.gp_@G@_clr_i++)
    {
        level.gp_@G@_clr_e = level.gp_@G@_clr_a[level.gp_@G@_clr_i];
        if (!isdefined(level.gp_@G@_clr_e) || !isdefined(level.gp_@G@_clr_e.model) || isdefined(level.gp_@G@_clr_e.bw_ours))
        {
            continue;
        }
        if (isdefined(level.gp_@G@_clr_e.targetname) && level.gp_@G@_clr_e.targetname != "")
        {
            continue;
        }
        if (isdefined(level.gp_@G@_clr_e.script_noteworthy) && level.gp_@G@_clr_e.script_noteworthy != "")
        {
            continue;
        }
        level.gp_@G@_clr_m = "" + level.gp_@G@_clr_e.model;
        if (level.gp_@G@_clr_m == "" || gp_@G@_clr_block(level.gp_@G@_clr_m) == 1)
        {
            continue;
        }
        level.gp_@G@_clr_l[level.gp_@G@_clr_l.size] = level.gp_@G@_clr_e;
        if (!isdefined(level.gp_@G@_clr_bym[level.gp_@G@_clr_m]))
        {
            level.gp_@G@_clr_bym[level.gp_@G@_clr_m] = [];
        }
        level.gp_@G@_clr_bym[level.gp_@G@_clr_m][level.gp_@G@_clr_bym[level.gp_@G@_clr_m].size] = level.gp_@G@_clr_e;
    }
}

gp_@G@_clr_mode()
{
    level.gp_@G@_clr_md = int("0");
    if (isdefined(level.gp_@G@_vclr))
    {
        level.gp_@G@_clr_md = level.gp_@G@_vclr;
    }
    level.gp_@G@_clr_dm = getdvar(@"bw_clear_mode", "project");
    if (level.gp_@G@_clr_dm == "off" || level.gp_@G@_clr_dm == "0")
    {
        level.gp_@G@_clr_md = int("0");
    }
    else if (level.gp_@G@_clr_dm == "near" || level.gp_@G@_clr_dm == "1")
    {
        level.gp_@G@_clr_md = int("1");
    }
    else if (level.gp_@G@_clr_dm == "all" || level.gp_@G@_clr_dm == "2")
    {
        level.gp_@G@_clr_md = int("2");
    }
    else if (level.gp_@G@_clr_dm == "pick" || level.gp_@G@_clr_dm == "3")
    {
        level.gp_@G@_clr_md = int("3");
    }
    if (level.gp_@G@_clr_md == 1 && !isdefined(level.gp_@G@_vcx0))
    {
        level.gp_@G@_clr_md = int("0");
    }
    level.gp_@G@_clr_mg = float("0");
    if (isdefined(level.gp_@G@_vcm))
    {
        level.gp_@G@_clr_mg = level.gp_@G@_vcm;
    }
    level.gp_@G@_clr_dg = float(getdvar(@"bw_clear_margin", "-1"));
    if (level.gp_@G@_clr_dg >= int("0"))
    {
        level.gp_@G@_clr_mg = level.gp_@G@_clr_dg;
    }
    level.gp_@G@_clr_gh = int("0");
    if (isdefined(level.gp_@G@_vgh))
    {
        level.gp_@G@_clr_gh = level.gp_@G@_vgh;
    }
    level.gp_@G@_clr_dok = int("0");
    if (getdvar(@"bw_clear_delete", "0") == "1")
    {
        level.gp_@G@_clr_dok = int("1");
    }
}

gp_@G@_clr_show()
{
    if (!isdefined(level.gp_@G@_clr_h))
    {
        level.gp_@G@_clr_h = [];
    }
    for (level.gp_@G@_clr_i = int("0"); level.gp_@G@_clr_i < level.gp_@G@_clr_h.size; level.gp_@G@_clr_i++)
    {
        if (isdefined(level.gp_@G@_clr_h[level.gp_@G@_clr_i]))
        {
            level.gp_@G@_clr_h[level.gp_@G@_clr_i] show();
            if (isdefined(level.gp_@G@_clr_hgh) && level.gp_@G@_clr_hgh == 1)
            {
                level.gp_@G@_clr_h[level.gp_@G@_clr_i] solid();
            }
        }
    }
    level.gp_@G@_clr_h = [];
}

gp_@G@_clr_pick()
{
    if (!isdefined(level.gp_@G@_clr_rows))
    {
        return;
    }
    for (level.gp_@G@_clr_ri = int("0"); level.gp_@G@_clr_ri < level.gp_@G@_clr_rows.size; level.gp_@G@_clr_ri++)
    {
        level.gp_@G@_clr_f = strtok(level.gp_@G@_clr_rows[level.gp_@G@_clr_ri], ",");
        if (level.gp_@G@_clr_f.size < 5 || !isdefined(level.gp_@G@_clr_bym[level.gp_@G@_clr_f[int("0")]]))
        {
            level.gp_@G@_clr_miss = level.gp_@G@_clr_miss + 1;
            continue;
        }
        level.gp_@G@_clr_t = (float(level.gp_@G@_clr_f[1]), float(level.gp_@G@_clr_f[2]), float(level.gp_@G@_clr_f[3]));
        level.gp_@G@_clr_cl = level.gp_@G@_clr_bym[level.gp_@G@_clr_f[int("0")]];
        level.gp_@G@_clr_hit = int("0");
        for (level.gp_@G@_clr_j = int("0"); level.gp_@G@_clr_j < level.gp_@G@_clr_cl.size; level.gp_@G@_clr_j++)
        {
            level.gp_@G@_clr_e = level.gp_@G@_clr_cl[level.gp_@G@_clr_j];
            if (!isdefined(level.gp_@G@_clr_e) || isdefined(level.gp_@G@_clr_e.bw_ours))
            {
                continue;
            }
            if (distance2d(level.gp_@G@_clr_e.origin, level.gp_@G@_clr_t) > @PICKR@ || abs(level.gp_@G@_clr_e.origin[2] - level.gp_@G@_clr_t[2]) > @PICKDZ@)
            {
                continue;
            }
            level.gp_@G@_clr_hit = level.gp_@G@_clr_hit + 1;
            if (level.gp_@G@_clr_f[4] == "1" && level.gp_@G@_clr_dok == 1)
            {
                level.gp_@G@_clr_e delete();
                level.gp_@G@_clr_nd = level.gp_@G@_clr_nd + 1;
                continue;
            }
            level.gp_@G@_clr_e hide();
            if (level.gp_@G@_clr_gh == 1)
            {
                level.gp_@G@_clr_e notsolid();
            }
            level.gp_@G@_clr_h[level.gp_@G@_clr_h.size] = level.gp_@G@_clr_e;
        }
        if (level.gp_@G@_clr_hit == int("0"))
        {
            level.gp_@G@_clr_miss = level.gp_@G@_clr_miss + 1;
        }
    }
}

gp_@G@_clr_apply()
{
    level.gp_@G@_clr_h = [];
    level.gp_@G@_clr_hgh = level.gp_@G@_clr_gh;
    level.gp_@G@_clr_nd = int("0");
    level.gp_@G@_clr_miss = int("0");
    if (level.gp_@G@_clr_md == 3)
    {
        gp_@G@_clr_pick();
        return;
    }
    level.gp_@G@_clr_ry = float(getdvar(@"geo_@G@_yaw", "0"));
    level.gp_@G@_clr_c = cos(level.gp_@G@_clr_ry);
    level.gp_@G@_clr_s = sin(level.gp_@G@_clr_ry);
    for (level.gp_@G@_clr_i = int("0"); level.gp_@G@_clr_i < level.gp_@G@_clr_l.size; level.gp_@G@_clr_i++)
    {
        level.gp_@G@_clr_e = level.gp_@G@_clr_l[level.gp_@G@_clr_i];
        if (!isdefined(level.gp_@G@_clr_e) || isdefined(level.gp_@G@_clr_e.bw_ours))
        {
            continue;
        }
        if (level.gp_@G@_clr_md == 1)
        {
            level.gp_@G@_clr_d = level.gp_@G@_clr_e.origin - level.gp_@G@_base;
            level.gp_@G@_clr_x = level.gp_@G@_clr_d[int("0")] * level.gp_@G@_clr_c + level.gp_@G@_clr_d[1] * level.gp_@G@_clr_s;
            level.gp_@G@_clr_y = level.gp_@G@_clr_d[1] * level.gp_@G@_clr_c - level.gp_@G@_clr_d[int("0")] * level.gp_@G@_clr_s;
            if (level.gp_@G@_clr_x < level.gp_@G@_vcx0 - level.gp_@G@_clr_mg || level.gp_@G@_clr_x > level.gp_@G@_vcx1 + level.gp_@G@_clr_mg || level.gp_@G@_clr_y < level.gp_@G@_vcy0 - level.gp_@G@_clr_mg || level.gp_@G@_clr_y > level.gp_@G@_vcy1 + level.gp_@G@_clr_mg || abs(level.gp_@G@_clr_d[2]) > @DZMAX@)
            {
                continue;
            }
        }
        level.gp_@G@_clr_e hide();
        if (level.gp_@G@_clr_gh == 1)
        {
            level.gp_@G@_clr_e notsolid();
        }
        level.gp_@G@_clr_h[level.gp_@G@_clr_h.size] = level.gp_@G@_clr_e;
    }
}

gp_@G@_clr_tick()
{
    if (!isdefined(level.gp_@G@_clr_l) || !isdefined(level.gp_@G@_vclr))
    {
        return;
    }
    gp_@G@_clr_mode();
    level.gp_@G@_clr_on = int("0");
    if (level.gp_@G@_clr_md >= 1 && isdefined(level.gp_@G@_want) && level.gp_@G@_want == 1 && isdefined(level.gp_@G@_anchored) && level.gp_@G@_anchored == 1 && isdefined(level.gp_@G@_base) && getdvar(@"bw_clear_host", "1") != "0")
    {
        level.gp_@G@_clr_on = int("1");
    }
    level.gp_@G@_clr_ns = "" + level.gp_@G@_clr_md + "/" + int(level.gp_@G@_clr_mg) + "/" + level.gp_@G@_clr_dok + "/" + level.gp_@G@_clr_gh;
    if (level.gp_@G@_clr_on == 1 && (level.gp_@G@_clr_done != 1 || level.gp_@G@_clr_ns != level.gp_@G@_clr_sig))
    {
        gp_@G@_clr_show();
        level.gp_@G@_clr_done = int("1");
        level.gp_@G@_clr_sig = level.gp_@G@_clr_ns;
        gp_@G@_clr_apply();
        setdvar("bw_clear_host_st", "mode " + level.gp_@G@_clr_md + ": hid " + level.gp_@G@_clr_h.size + ", deleted " + level.gp_@G@_clr_nd + " (of " + level.gp_@G@_clr_l.size + " plain host script_models; bw_clear_host 0 = show)");
        gp_@G@_log("clear", "mode " + level.gp_@G@_clr_md + " margin " + int(level.gp_@G@_clr_mg) + ": hid " + level.gp_@G@_clr_h.size + ", deleted " + level.gp_@G@_clr_nd + ", picked rows not found " + level.gp_@G@_clr_miss + " (of " + level.gp_@G@_clr_l.size + " plain host script_models)");
    }
    else if (level.gp_@G@_clr_on != 1 && level.gp_@G@_clr_done == 1)
    {
        level.gp_@G@_clr_done = int("0");
        level.gp_@G@_clr_sig = "";
        level.gp_@G@_clr_n = level.gp_@G@_clr_h.size;
        gp_@G@_clr_show();
        setdvar("bw_clear_host_st", "host props shown again (" + level.gp_@G@_clr_n + ")");
        gp_@G@_log("clear", "shown again: " + level.gp_@G@_clr_n + " host props");
    }
}
"""


def _gnum(v):
    """a GSC float with no literal 0 (string inside float())"""
    return 'float("%d")' % int(round(float(v)))


def gsc_functions(gkey):
    """the shared clear functions for loader key gkey (functions gp_<gkey>_clr_*; level.gp_<gkey>_* fields)"""
    words = "\n".join('        level.gp_%s_clr_bw[level.gp_%s_clr_bw.size] = "%s";' % (gkey, gkey, w) for w in KEEP_WORDS)
    return (RH_GSC.replace("@WORDS@", words).replace("@PICKR@", "%d" % PICK_R).replace("@PICKDZ@", "%d" % PICK_DZ)
            .replace("@DZMAX@", "%d" % DZ_MAX).replace("@G@", gkey))


def _gsc_str(s):
    return str(s).replace('"', "").replace(",", "").replace("\n", " ").replace("\r", " ")


def cfg_lines(gkey, s, rect, host=None, indent="    "):
    """GSC lines setting one pack / variant's remove_hide fields (level.gp_<gkey>_vclr, _vcm, _vcx0.., _clr_rows)"""
    L = "level.gp_%s" % gkey
    out = ['%s_vclr = int("%d");' % (L, MODE_NUM[s["mode"]]), "%s_vcm = %s;" % (L, _gnum(s["margin"])),
           '%s_vgh = int("%d");' % (L, 1 if s.get("ghost") else 0), "%s_clr_rows = [];" % L]
    if rect:
        for nm, v in zip(("vcx0", "vcy0", "vcx1", "vcy1"), rect):
            out.append("%s_%s = %s;" % (L, nm, _gnum(v)))
    proven = delete_proven(host)
    for p in pick_rows(s, host)[:MAX_PICK_ROWS]:
        out.append('%s_clr_rows[%s_clr_rows.size] = "%s,%d,%d,%d,%d";' % (
            L, L, _gsc_str(p["model"]), round(p["origin"][0]), round(p["origin"][1]), round(p["origin"][2]),
            1 if p.get("delete") and p["model"] in proven else 2))
    # the delete flag column: "1" = delete (proven model + bw_clear_delete 1), anything else = hide
    return [indent + l for l in out]


def pick_rows(s, host=None):
    return [p for p in s["picked"] if not host or not p.get("host") or p["host"] == host]


def pack_gsc(proj, key=None):
    """-> (cfg function text, functions text) for an import pack, or None when remove_hide is off"""
    s = settings(proj)
    if s["mode"] == "off":
        return None
    key = key or proj["map"]
    rect = rooms_rect(proj) if proj.get("rooms") and proj.get("anchor_bo3") else None
    cfg = "gp_%s_clr_cfg()\n{\n%s\n}\n" % (key, "\n".join(cfg_lines(key, s, rect, proj.get("bo7map"))))
    return cfg, gsc_functions(key)


def startroom_clear(src_proj, info, work_proj):
    """the Starting Room variant's clear settings: the SOURCE project's remove_hide (Map Maker panel) when it has one,
    else the MAPS entry's clear_host / clear_margin (12-01). -> {"s": settings, "rect": rooms rect} or None (off)"""
    if src_proj is not None and src_proj.get("remove_hide") is not None:
        s = settings(src_proj)
    elif (info or {}).get("clear_host"):
        s = settings({"remove_hide": {"mode": "near", "margin": float(info.get("clear_margin", DEFAULT_MARGIN))}})
    else:
        return None
    if s["mode"] == "off":
        return None
    return {"s": s, "rect": rooms_rect(work_proj), "host": work_proj.get("bo7map")}


def import_gate(s, key, proj, log=print):
    """map_import.gen_import_gsc hook: s = the loader text (geo loader with the pack gate inserted). Adds the cfg +
    snapshot before the loader's main start line, the tick right after the pack gate call, the functions at the end.
    remove_hide off -> s unchanged (byte-identical pack)."""
    pg = pack_gsc(proj, key)
    if pg is None:
        return s
    cfg, funcs = pg
    start = '    gp_%s_log("start", "waiting for level.gamemodebundle (max 20 s)");\n' % key
    gate = "        gp_%s_ip_gate();\n" % key
    if s.count(start) != 1 or s.count(gate) != 1:
        raise SystemExit("loader template changed (main start / gate call) - update map_remove_hide.import_gate")
    s = s.replace(start, "    gp_%s_clr_cfg();\n    gp_%s_clr_snap();\n" % (key, key) + start)
    s = s.replace(gate, gate + "        gp_%s_clr_tick();\n" % key)
    st = settings(proj)
    log("  remove/hide: mode %s%s%s (in game: hide(), bw_clear_host 0 = show)" % (
        st["mode"], (" margin %d" % st["margin"]) if st["mode"] == "near" else "",
        (" %d picked rows" % len(pick_rows(st, proj.get("bo7map")))) if st["mode"] == "pick" else ""))
    return s.rstrip("\n") + "\n\n" + cfg + funcs


# ===================================================================================================== BO3 / WaW / BO1
OLD_TARGETS = ("bo3", "waw", "bo1")


def export_hide_script(proj, target, out_dir=None):
    """the hide list as a start-of-match script for an older engine. Hides plain script_models (no targetname) whose
    model is on the list (picked models; near / all = every plain one, near limited to the rooms box round the
    player start). -> (path, text). UNVERIFIED in those games (no compile here)."""
    if target not in OLD_TARGETS:
        raise ValueError("target must be one of %s" % ", ".join(OLD_TARGETS))
    s = settings(proj)
    key = re.sub(r"\W", "_", proj["map"])
    models = sorted(set(p["model"] for p in s["picked"]))
    rect = rooms_rect(proj) if proj.get("rooms") and proj.get("anchor_bo3") else [0, 0, 0, 0]
    m = s["margin"]
    box = [rect[0] - m, rect[1] - m, rect[2] + m, rect[3] + m]
    a3 = proj.get("anchor_bo3") or [0.0, 0.0, 0.0]
    mode = s["mode"]


    head = ("// bw_hide_%s - GENERATED by tools/map_remove_hide.py (Map Maker Remove / Hide, target %s). DO NOT EDIT.\n"
            "// Mode %s. Hides plain script_models (no targetname / script_noteworthy, model not on the keep list)%s.\n"
            "// LIMITS: only script_models can be hidden; brushes, static models (misc_model) and terrain are compiled\n"
            "// into the BSP and cannot be removed by script. Hidden props keep their collision in some engines\n"
            "// (%s). UNVERIFIED: not compiled or run in %s on this PC. Dvar bw_clear_host 0 = do nothing.\n"
            % (key, target.upper(), mode,
               {"near": " inside our rooms box (BO3 frame, anchor %d %d) + %d" % (a3[0], a3[1], m),
                "all": " anywhere on the map", "pick": " whose model is one of the %d picked models" % len(models),
                "off": " - OFF: nothing is hidden"}[mode],
               "BO3: notsolid() is called too" if target == "bo3" else "WaW / BO1: notsolid() is called too",
               {"bo3": "BO3", "waw": "World at War", "bo1": "Black Ops 1"}[target]))
    cond = {"near": "(o[0] >= %d && o[0] <= %d && o[1] >= %d && o[1] <= %d)" % (
        a3[0] + box[0], a3[0] + box[2], a3[1] + box[1], a3[1] + box[3]),
        "all": "true", "pick": "bw_hide_in(m, picks)", "off": "false"}[mode]
    if target == "bo3":
        text = head + """#using scripts\\shared\\callbacks_shared;
#using scripts\\shared\\flag_shared;

#namespace bw_hide_%(k)s;

function autoexec __init__()
{
    level thread bw_hide_run();
}

function bw_hide_in(m, lst)
{
    foreach (w in lst)
    {
        if (IsSubStr(m, w))
        {
            return true;
        }
    }
    return false;
}

function bw_hide_run()
{
    level flag::wait_till("initial_blackscreen_passed");
    if (GetDvarString("bw_clear_host") == "0")
    {
        return;
    }
    keep = [];
%(keepl)s
    picks = [];
%(pickl)s
    n = 0;
    foreach (e in GetEntArray("script_model", "classname"))
    {
        if (!isdefined(e) || !isdefined(e.model) || e.model == "" || isdefined(e.targetname) || isdefined(e.script_noteworthy))
        {
            continue;
        }
        m = e.model;
        o = e.origin;
        if (bw_hide_in(m, keep) || !%(cond)s)
        {
            continue;
        }
        e Hide();
        e NotSolid();
        n++;
    }
    IPrintLn("bw_hide_%(k)s: hid " + n + " props");
}
""" % {"k": key, "cond": cond,
       "keepl": "\n".join('    keep[keep.size] = "%s";' % w for w in KEEP_WORDS),
       "pickl": "\n".join('    picks[picks.size] = "%s";' % _gsc_str(x) for x in models)}
        rel = os.path.join("scripts", "zm", "bw_hide_%s.gsc" % key)
    else:
        text = head + """#include maps\\_utility;

// call bw_hide_%(k)s() once from the map's main() after maps\\_zombiemode::main();
bw_hide_in(m, lst)
{
    for (i = 0; i < lst.size; i++)
    {
        if (IsSubStr(m, lst[i]))
        {
            return true;
        }
    }
    return false;
}

bw_hide_%(k)s()
{
    level thread bw_hide_run();
}

bw_hide_run()
{
    flag_wait("all_players_connected");
    if (GetDvar("bw_clear_host") == "0")
    {
        return;
    }
    keep = [];
%(keepl)s
    picks = [];
%(pickl)s
    ents = GetEntArray("script_model", "classname");
    n = 0;
    for (i = 0; i < ents.size; i++)
    {
        e = ents[i];
        if (!isdefined(e) || !isdefined(e.model) || e.model == "" || isdefined(e.targetname) || isdefined(e.script_noteworthy))
        {
            continue;
        }
        m = e.model;
        o = e.origin;
        if (bw_hide_in(m, keep) || !%(cond)s)
        {
            continue;
        }
        e Hide();
        e NotSolid();
        n++;
    }
    IPrintLn("bw_hide_%(k)s: hid " + n + " props");
}
""" % {"k": key, "cond": cond,
       "keepl": "\n".join('    keep[keep.size] = "%s";' % w for w in KEEP_WORDS),
       "pickl": "\n".join('    picks[picks.size] = "%s";' % _gsc_str(x) for x in models)}
        rel = os.path.join("maps", "bw_hide_%s.gsc" % key)
    out_dir = out_dir or os.path.join(STAGING, target, key)
    path = os.path.join(out_dir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    with open(os.path.join(out_dir, "README.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("Remove / Hide for %s (%s)\n\n%s\n\nInstall: copy %s into your %s mod / map folder and %s.\n"
                 "Only plain script_models are hidden; world geometry stays. UNVERIFIED in %s.\n" % (
                     proj.get("title", key), target.upper(), head, rel, target.upper(),
                     "add it to the zone file (scriptparsetree)" if target == "bo3"
                     else "call bw_hide_%s() from the map's main() after _zombiemode::main()" % key, target.upper()))
    return path, text


# ===================================================================================================== CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("preview")
    p.add_argument("project")
    p.add_argument("--host")
    p.add_argument("--mode", choices=MODES)
    p.add_argument("--margin", type=float)
    li = sp.add_parser("list")
    li.add_argument("host")
    li.add_argument("--search", default="")
    g = sp.add_parser("gsc")
    g.add_argument("project")
    g.add_argument("--key")
    e = sp.add_parser("export")
    e.add_argument("project")
    e.add_argument("--target", choices=OLD_TARGETS, required=True)
    e.add_argument("--out")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        rows = host_props(a.host, None, a.search)
        for r in rows:
            print("%-6s %-70s %s" % (r["id"], r["model"], " ".join("%d" % v for v in r["origin"])))
        print("%d plain host props" % len(rows))
        return 0
    with open(a.project, encoding="utf-8") as fh:
        proj = json.load(fh)
    if a.cmd == "preview":
        pv = preview(proj, host=a.host, mode=a.mode, margin=a.margin)
        print(pv["text"])
        print(budget_line(proj, pv))
        for n in pv["notes"]:
            print("  - " + n)
        return 0
    if a.cmd == "gsc":
        pg = pack_gsc(proj, a.key)
        print("(remove_hide is off: no GSC)" if pg is None else pg[0] + pg[1])
        return 0
    if a.cmd == "export":
        path, _t = export_hide_script(proj, a.target, a.out)
        print(path)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
