r"""lookalike.py - LOOK-ALIKE mode ("Look-alike (BO7 parts)"): an imported map's look kitbashed out of BO7 models.

BO7 (Kronos v1.42) cannot load new models, so the real visuals wait in visual_bundle.py. Until then this builds the
map's LOOK from props the host can already load, at scale 1 with yaw, streamed per room near the player:
  * walls   - every exposed wall line tiled with wall-like models (tools/visible_walls.py's planner), the model set
              chosen PER ROOM from the source room's colour category (wood / stone / metal / rock, measured from the
              real source materials in the visual bundle, else from the map palette's default);
  * pillars - small free-standing solid blocks of the collision layout (<= 96 x 96) get one column / console model;
  * props   - every placed source model (crates, consoles, barrels, rocks, radios ...) from the map export's
              rooms\<room>\room.json, matched to a BO7 prop by shape, size AT SCALE 1, colour, material kind, category
              and theme (prop_match's descriptors); the props the import pack already spawns are skipped.
Per-map palettes (PALETTES): mustafar = metal / industrial / rock, harvest = wood / village, giant = factory / brick,
blackwing = sci-fi metal. Models must be loadable on the host (bo7_candidates_<host>.json or probe-proven).

A separate pack mods/blackwing_lookalike_<key> (staging only; `switch` installs it). It replaces the visible-walls
pack (blackwing_visual_<key>): run one or the other, not both (they share the same entity headroom).

  lookalike.py build   <project.json> [--host H] [--palette P] [--mod-dir DIR] [--no-compile] [--unit-max 60]
  lookalike.py stats   <project.json> ...       (plan only: counts per room, budget)
  lookalike.py preview <project.json> ...       (top-down PNG: data\maps\<map>_lookalike_preview.png)
  lookalike.py switch  <project.json> on|off|status

Runtime (the visible-walls loader, renamed bwl_ / bw_look_): one step per second, at most ONE action per 1.5 s, whole
units only, walls before props (props within 150), hysteresis (in at 300, out at 800 after 10 s), live cap bw_look_<key>_cap 120, no builds above
bw_look_<key>_entstop 760 map entities, pressure release above 800, yields to the collision layer; replaces the import pack's stand-in props and sets its stream radius to 450 while on. Status: dvar
geo_look_<key>_st. ON with dvar bw_look_<key> 1 or kronos\geo_look_cfg\settings.json values.run / <key>_run = 1.
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths  # noqa: E402
import visible_walls as VW  # noqa: E402  (planner, unit rows, GSC template: read-only use)
import prop_match as PM  # noqa: E402  (descriptors + scoring: read-only use)
import visual_bundle as VB  # noqa: E402  (frames)

PROTO = os.path.dirname(HERE)
STAGING = VW.STAGING
PROP_DIR = VW.PROP_DIR
LIVE_CAP = 120
ENT_STOP = 760
ROOM_PROPS = 20          # most kitbash props per room (biggest first); 11-30 budget: the start room walls + props fit under 760
ROOM_PILLARS = 12
# 11-30 in-game test (Kowakujo): the collision pack's 66 stand-in props + 29 machines + 2 rooms left the map at 765
# entities, so nothing fit under the old 700 stop. Now:
TAKE_PROPS = True        # the look-alike deletes the import pack's stand-in props (machines stay) and shows its own
ENT_STOP_DEFAULT = 760   # builds stop here (hard cap 820); pressure release above stop + 40 = 800
PROP_RADIUS = 150        # prop units stream only this close (walls / pillars at the full radius, and always first)
COLL_RADIUS = 450        # the collision pack's stream radius while the look-alike is on (0 = leave it)
MIN_SCORE = 0.50
# never a kitbash piece: scripted / animated execution and emote props, damage states, pool toys, modern furniture
LOOK_JUNK = re.compile(r"execution|emote|crafting|default|axis_guide|createfx|_s\d+_f\d+|inflatable|airport|golden|_dmg|_dest|loot|_phys|_ghost|_relic")
PROP_MAX = 400.0         # source models bigger than this are building shells (the walls stand in for them)

# ------------------------------------------------------------------------------------------------ budget split (11-30)
# Walls (the collision pack's invisible tiles) and the look-alike share ONE entity budget: map cap ~820, import work cap
# 740, look-alike stop 760. Per mode the look-alike gets a SLICE (most pieces live) and keeps a WALL RESERVE free under
# the stop for collision rooms that stream in next; collision always wins (the look-alike yields / evicts for it).
# Inside the slice: landmarks (tier 2) > walls (tier 0) > clutter props (tier 1). Every number is a build option
# (--mode / --slice / --wall-reserve / --walls) and a dvar in game (bw_look_<key>_cap / _wallres / _walls).
#   free   = host entities free under the 760 stop with nothing imported (measured: Standard ~330, Survival ~225)
#   slice  = bw_look_<key>_cap      most look-alike pieces live
#   wallres= bw_look_<key>_wallres  kept free for the collision layer (a build needs map + unit + wallres <= stop)
#   walls  = bw_look_<key>_walls    1 = tier-0 wall panels stream too (door panels are landmarks and always on)
#   collrad= bw_look_<key>_collrad  collision stream radius while on (0 = leave the import pack's own radius)
#   props  = most clutter props per room
BUDGETS = {
    "standard": {"free": 330, "slice": 110, "wallres": 60, "walls": 1, "collrad": 300, "props": 12, "lmres": 25, "lmkeep": 300},
    "survival": {"free": 225, "slice": 40, "wallres": 40, "walls": 0, "collrad": 0, "props": 4, "lmres": 20, "lmkeep": 300},
}
#   lmres  = bw_look_<key>_lmres   landmark slice collision can never take; lmkeep = bw_look_<key>_lmkeep protect radius
# measured 11-30 first run: Ashes Standard starts at ~519 map entities -> ~240 free under 760
HOST_FREE = {("zm_sat_firefly", "standard"): 240}           # (host, mode) -> measured free entities, when a host differs from the table above


def mode_of(proj, mode=None):
    if mode and mode != "auto":
        return mode
    k = (proj.get("map", "") + " " + str(proj.get("mode", ""))).lower()
    return "survival" if re.search(r"farm|surviv", k) else "standard"


def budget_for(proj, host, mode=None, slice_=None, wallres=None, walls=None):
    m = mode_of(proj, mode)
    b = dict(BUDGETS[m], mode=m)
    b["free"] = HOST_FREE.get((host, m), b["free"])
    if slice_ is not None:
        b["slice"] = int(slice_)
    if wallres is not None:
        b["wallres"] = int(wallres)
    if walls is not None:
        b["walls"] = 1 if walls in (1, "1", "on", True) else 0
    b["slice"] = max(1, min(200, b["slice"]))
    b["coll_share"] = max(0, b["free"] - b["slice"])
    return b

# Per-map palettes. walls[kind] = wall models in preference order (widest that fits first, the rest as fillers);
# "default" names the kind used when a room's kind has no loadable model. Unloadable names are dropped per host.
PALETTES = {
    "harvest": {"theme": "harvest", "default": "wood", "room_kind": "wood", "room_rules": [(r"palisade", "fence")],
                "walls": {"wood": ["sat_construction_door_farm_barn_door_01", "sat_zm_volcano_wall_float_02",
                                   "sat_construction_wall_farm_shed_swatch_01", "sat_zm_volcano_wall_float_01",
                                   "sat_jpn_door_antique_large_01", "me_corrugated_metal4x8"],
                          "fence": ["cp_rave_punji_barrier", "sat_zm_volcano_wall_float_01", "me_corrugated_metal4x8"],
                          "stone": ["ee_wall_precast_concrete_02", "sat_zm_volcano_wall_float_02", "me_corrugated_metal4x8"],
                          "metal": ["door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"]},
                "pillar": ["building_support_wood_beam_05", "jup_pillar_stone_ornate_24x24x128"]},
    "mustafar": {"theme": "mustafar", "default": "metal", "room_kind": "metal",
                 "walls": {"metal": ["door_metal_roller_01_closed_large_03", "sat_zm_platform_door_metal_02",
                                     "building_saba_elevator_door", "me_corrugated_metal4x8"],
                           "rock": ["me_rock_cave_wall_01_dark", "me_rock_cave_wall_corner_03_skirt", "me_corrugated_metal4x8"],
                           "stone": ["me_rock_cave_wall_01_dark", "door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"]},
                 "pillar": ["sat_electronics_server_console_resort_01", "electrical_server_machine_01",
                            "electrical_distribution_box_02"]},
    "giant": {"theme": "giant", "default": "stone", "room_kind": "stone",
              "walls": {"stone": ["ee_wall_precast_concrete_02", "t10_barrier_concrete_barricade_t_rail_extended_01",
                                  "me_corrugated_metal4x8"],
                        "metal": ["wall_mounted_pipes_01", "fence_garden_metal_06", "door_metal_roller_01_closed_large_03",
                                  "me_corrugated_metal4x8"],
                        "wood": ["barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01",
                                 "sat_construction_wall_farm_shed_swatch_01", "me_corrugated_metal4x8"],
                        "fence": ["barrier_chain_link_fence_96_01_b", "me_corrugated_metal4x8"]},
              "pillar": ["pillar_metal_support_ship_deck_arch", "building_support_wood_beam_05"]},
    "blackwing": {"theme": "blackwing", "default": "metal", "room_kind": "metal",
                  "walls": {"metal": ["sat_zm_platform_door_metal_02", "sat_zm_ashwood_door_metal_01",
                                      "door_metal_roller_01_closed_large_03", "vent_metal_wall_large_01",
                                      "me_corrugated_metal4x8"],
                            "holo": ["zm_forcefield_test_plane", "door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"],
                            "stone": ["ee_wall_precast_concrete_02", "me_corrugated_metal4x8"],
                            "rock": ["me_rock_cave_wall_01_dark", "me_corrugated_metal4x8"]},
                  "pillar": ["electrical_server_machine_01", "electronics_code_decryption_console_server",
                             "sat_electronics_server_console_resort_01"]},
}
PM.MAP_THEMES.setdefault("giant", {"military": 0.6, "modern": 0.3, "scifi": 0.2, "farm": -0.3, "starwars": None})

KIND_RX = [("rock", r"lava|rock|cliff|cave|terrain|volcan|basalt|ground|dirt|mud|ash"),
           ("fence", r"fence|palisade|stake|picket"),
           ("wood", r"wood|plank|timber|bark|log|oak|pine|beam|board|lath|thatch|hay|straw"),
           ("stone", r"stone|brick|concrete|cement|plaster|stucco|cobble|masonry|marble|tile"),
           ("metal", r"metal|steel|iron|rust|corrugat|alum|grate|pipe|panel|tech|sci|durasteel|hull|ship")]


def map_key(proj):
    imp = proj.get("import") or {}
    if imp.get("from_project"):
        return imp["from_project"]
    src = (imp.get("source") or "").replace("\\", "/")
    m = re.search(r"zm_bo7_map_export/([^/]+)/", src)
    if m:
        return m.group(1)
    k = re.sub(r"^imp_|_lf$|_fb$|_m$|_start.*$", "", proj["map"])
    return k


def palette_of(proj, name=None):
    k = name or map_key(proj)
    for p in PALETTES:
        if k.startswith(p) or p in k:
            return p
    return "blackwing" if "swbf" in k or "tantive" in k else "mustafar"


def key_of(proj):
    return VW.key_of(proj)


def mod_name(proj):
    return "blackwing_lookalike_" + key_of(proj)


def loadable_set(host):
    cp = os.path.join(PROP_DIR, "bo7_candidates_%s.json" % host)
    s = set(json.load(open(cp, encoding="utf-8"))) if os.path.isfile(cp) else set()
    return s | VW.PROBE_OK.get(host, set())


# ------------------------------------------------------------------------------------------------ room colour category
def bundle_dir(proj):
    try:
        return VB.default_out(proj, VB.source_mesh(proj))
    except Exception:  # noqa: BLE001
        return None


def room_kinds(proj, default, log=print):
    """room -> (kind, share) from the area of the source's WALL faces per material (visual bundle room OBJs)"""
    bd = bundle_dir(proj)
    out = {}
    mf = os.path.join(bd, "manifest.json") if bd else None
    if not mf or not os.path.isfile(mf):
        log("  no visual bundle (%s): every room uses the palette's default kind %s" % (bd, default))
        return out
    cat = {}
    cp = os.path.join(PROP_DIR, "bo3_catalog_%s.json" % map_key(proj))
    if os.path.isfile(cp):
        cat = json.load(open(cp, encoding="utf-8")).get("materials", {})

    def kind_of(mat):
        n = mat.lower()
        for k, rx in KIND_RX:
            if re.search(rx, n):
                return k
        ck = (cat.get(mat) or cat.get(re.sub(r"^mdl_", "", mat)) or {}).get("kind")
        return {"wood": "wood", "stone": "stone", "metal": "metal", "plant": "wood"}.get(ck)

    man = json.load(open(mf, encoding="utf-8"))
    for r in man["rooms"]:
        p = os.path.join(bd, r["mesh"]["file"])
        if not os.path.isfile(p):
            continue
        V, mat, area = [], "", collections.Counter()
        for line in open(p, encoding="utf-8"):
            if line.startswith("v "):
                a = line.split()
                V.append((float(a[1]), float(a[2]), float(a[3])))
            elif line.startswith("usemtl"):
                mat = line[7:].strip()
            elif line.startswith("f "):
                ids = [int(t.split("/")[0]) - 1 for t in line.split()[1:4]]
                a, b, c = (V[i] for i in ids)
                u = (b[0] - a[0], b[1] - a[1], b[2] - a[2]); v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
                n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
                ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
                if ln > 1e-6 and abs(n[2]) / ln < 0.5:          # wall-facing
                    k = kind_of(mat)
                    if k:
                        area[k] += ln / 2.0
        tot = sum(area.values())
        if tot > 0:
            k, a = area.most_common(1)[0]
            out[r["room"]] = (k, round(a / tot, 2))
    return out


# ------------------------------------------------------------------------------------------------ walls
def wall_plans(proj, host, pal, kinds_needed, unit_max, log=print):
    """kind -> visible_walls plan made with that kind's model list (filtered to the host)"""
    ok = loadable_set(host)
    plans = {}
    for kind in kinds_needed:
        names = [n for n in PALETTES[pal]["walls"].get(kind, []) if n in ok]
        if not names:
            continue
        pname = "look_%s_%s" % (pal, kind)
        VW.PALETTES[pname] = names
        plans[kind] = VW.plan(proj, host, pname, 1, unit_max)
        log("  walls %-6s %s" % (kind, ", ".join(names)))
    return plans


# ------------------------------------------------------------------------------------------------ pillars
def pillars(proj, host, pal):
    ok = loadable_set(host)
    names = [n for n in PALETTES[pal]["pillar"] if n in ok]
    if not names:
        return [], []
    models = VW.load_models(host, names)
    rooms = {r["id"]: r for r in proj["rooms"]}
    cells = {}
    for w in proj["walls"]:
        if w.get("purpose") not in ("wall", "block"):
            continue
        r = rooms.get(w["room"])
        if r is None:
            continue
        lvl = r.get("level", 0)
        cx, cy, cz = w["center"]; hx, hy, hz = w["half"]
        a = math.radians(w.get("yaw", 0) or 0)
        ex = abs(hx * math.cos(a)) + abs(hy * math.sin(a)); ey = abs(hx * math.sin(a)) + abs(hy * math.cos(a))
        z0, z1 = w.get("band") or (cz - hz, cz + hz)
        for ix in range(int(math.floor((cx - ex) / VW.G + 0.01)), int(math.ceil((cx + ex) / VW.G - 0.01))):
            for iy in range(int(math.floor((cy - ey) / VW.G + 0.01)), int(math.ceil((cy + ey) / VW.G - 0.01))):
                c = cells.setdefault((lvl, ix, iy), [w["room"], z0, z1])
                c[1], c[2] = min(c[1], z0), max(c[2], z1)
    seen, out = set(), []
    for k in cells:
        if k in seen:
            continue
        comp, st = [], [k]
        seen.add(k)
        while st:
            c = st.pop(); comp.append(c)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0], c[1] + dx, c[2] + dy)
                if n in cells and n not in seen:
                    seen.add(n); st.append(n)
        if len(comp) > 9:
            continue
        xs = [c[1] for c in comp]; ys = [c[2] for c in comp]
        if max(xs) - min(xs) > 2 or max(ys) - min(ys) > 2:
            continue
        x0, x1 = min(xs) * VW.G, (max(xs) + 1) * VW.G
        y0, y1 = min(ys) * VW.G, (max(ys) + 1) * VW.G
        room = cells[comp[0]][0]
        z0 = min(cells[c][1] for c in comp); z1 = max(cells[c][2] for c in comp)
        fit = [m for m in models.values() if m["h"] <= (z1 - z0) + 24] or list(models.values())
        m = max(fit, key=lambda q: q["h"])
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ox, oy, oz, yaw = VW.place(m, cx, cy, z0, 1.0, 0.0)
        out.append({"model": m["name"], "room": room, "level": comp[0][0], "pos": [ox, oy, oz], "yaw": yaw,
                    "at": [cx, cy], "door": "", "w": m["w"], "kind": "pillar", "box": [x0, y0, x1, y1]})
    return out, names


# ------------------------------------------------------------------------------------------------ BO3 landmarks
# 11-30: maps exported with GrayWolf (disk-export) carry EVERY placed BO3 model in <export>\<key>\graywolf\bo3\maps\*.glb.
# Only the glTF JSON chunk is read (node matrices + accessor min / max): no vertices, a few seconds for 28k models.
LM_DIR = os.path.join(PROTO, "data", "lookalike")


def gw_glb(proj):
    key = map_key(proj)
    for pat in (os.path.join(bw_paths.map_export(), key, "graywolf", "*", "maps", "*.glb"),
                os.path.join(bw_paths.map_export(), key, "graywolf", "*.glb")):
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[0]
    return None


def gw_placements(proj, log=print):
    """every placed static model of the GrayWolf map export: {m, o, yaw, s, lo, hi, wlo, whi} (BO3 world, inches)"""
    glb = gw_glb(proj)
    if not glb:
        return []
    os.makedirs(LM_DIR, exist_ok=True)
    cache = os.path.join(LM_DIR, "%s_bo3_placements.json" % map_key(proj))
    stamp = "%s|%d|%d" % (os.path.basename(glb), os.path.getsize(glb), int(os.path.getmtime(glb)))
    if os.path.isfile(cache):
        try:
            c = json.load(open(cache, encoding="utf-8"))
            if c.get("stamp") == stamp:
                return c["placements"]
        except (OSError, ValueError):
            pass
    import struct
    with open(glb, "rb") as fh:
        head = fh.read(20)
        ln, typ = struct.unpack("<I4s", head[12:20])
        if head[:4] != b"glTF" or typ != b"JSON":
            log("  %s: not a GLB with a JSON chunk" % glb)
            return []
        js = json.loads(fh.read(ln).decode("utf-8"))
    sc = js["scenes"][js.get("scene", 0)]["nodes"]
    root = js["nodes"][sc[0]]
    mb = {}
    for mi, m in enumerate(js.get("meshes", [])):
        lo, hi = [1e9] * 3, [-1e9] * 3
        for pr in m.get("primitives", []):
            a = js["accessors"][pr["attributes"]["POSITION"]]
            if "min" in a and "max" in a:
                lo = [min(lo[k], a["min"][k]) for k in range(3)]
                hi = [max(hi[k], a["max"][k]) for k in range(3)]
        mb[mi] = (m.get("name") or "mesh%d" % mi, lo, hi)
    out = []
    for ci in root.get("children", []):
        n = js["nodes"][ci]
        nm = n.get("name", "")
        if "mesh" not in n or not re.match(r"(smodel|dynent)", nm):
            continue
        c = n.get("matrix") or [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        name, lo, hi = mb[n["mesh"]]
        if lo[0] > hi[0]:
            continue
        cs = [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
        W = [(c[0] * x + c[4] * y + c[8] * z + c[12], c[1] * x + c[5] * y + c[9] * z + c[13],
              c[2] * x + c[6] * y + c[10] * z + c[14]) for x, y, z in cs]
        out.append({"m": name, "o": [round(c[12], 1), round(c[13], 1), round(c[14], 1)],
                    "yaw": round(math.degrees(math.atan2(c[1], c[0])) % 360.0, 1),
                    "s": round(math.sqrt(c[0] ** 2 + c[1] ** 2 + c[2] ** 2), 3),
                    "lo": [round(v, 1) for v in lo], "hi": [round(v, 1) for v in hi],
                    "wlo": [round(min(p[k] for p in W), 1) for k in range(3)],
                    "whi": [round(max(p[k] for p in W), 1) for k in range(3)]})
    with open(cache, "w", encoding="utf-8") as f:
        json.dump({"stamp": stamp, "glb": glb, "placements": out}, f)
    log("  GrayWolf placements: %d models read from %s (cached %s)" % (len(out), glb, cache))
    return out


def gw_markers(proj):
    """perk / box / pap markers of the GrayWolf conversion (real BO3 yaws)"""
    key = map_key(proj)
    for p in sorted(glob.glob(os.path.join(bw_paths.map_export(), key, "graywolf", "conv", "*_markers.json"))):
        try:
            return json.load(open(p, encoding="utf-8")).get("props", [])
        except (OSError, ValueError):
            pass
    return []


# Landmark rules per palette, in owner priority order (rank 1 = most important). Each: kind, label, BO3 name regex,
# cluster join distance (parts closer than this are one landmark), BO7 picks (first loadable that fits; "+" lists
# models placed together), min parts, door (the landmark vanishes with the nearest bought door).
# Ranks 1-3 (Pack-a-Punch, perks, Mystery Box) are the import pack's working machines: RE-SKINNED (no new entity).
LANDMARKS = {
    "giant": [
        (4, "mainframe", "Mainframe (teleporter core, Pack-a-Punch room)", r"teleporter_mf_", 420,
         ["sat_zm_jumppads_machine_main+sat_zm_jumppads_machine_sub"], 3, False),
        (4, "teleporter", "Teleporter", r"p7_zm_der(2)?_teleporter_(?!mf_)", 260,
         ["sat_zm_jumppads_machine_main+sat_zm_jumppads_machine_sub", "sat_zm_jumppads_machine_main"], 3, False),
        (5, "power", "Power switch", r"zm_der_switch_box", 120, ["t10_zm_power_switch", "sat_zm_power_switch_main"], 1, False),
        (6, "rolldoor", "Rolling garage door", r"zm_der_door_rolling", 160, ["door_metal_roller_01_closed_large_03"], 1, False),
        (6, "metaldoor", "Rusted metal door", r"zm_der_door_metal_rusted_(left|right)", 90,
         ["door_industrial_metal_mp_01", "t10_door_metal_door_commercial_01_grey"], 1, False),
        (7, "diffengine", "Difference engine", r"difference_engine", 220,
         ["t10_ava_machinery_elevator_dbl_01_int_set", "sat_zm_jumppads_machine_main", "electronics_control_console_01"], 3, False),
        (7, "transformer", "Transformer", r"zm_der_transformer_|teleporter_transformer", 160,
         ["decor_gas_storage_tank_01", "t10_storage_service_tank_01_sml", "ee_electrical_turbinecp_a"], 2, False),
        (7, "generator", "Generator", r"generator_(01|large)", 150,
         ["ee_electrical_turbinecp_a", "jup_machinery_reactor_pipeline_pump_03", "me_electric_generator_01"], 1, False),
        (7, "furnace", "Furnace", r"zm_der_furnace", 140, ["t10_vent_rus_roof_01", "decor_gas_storage_tank_01"], 1, False),
        (7, "archtower", "Arch tower", r"zm_der_arch_tower", 300, ["sat_zm_clock_tower_broken", "jup_military_uav_tower_short_01"], 1, False),
        (7, "pole", "Utility pole", r"utility_pole_512", 120, ["building_support_wood_beam_05", "sat_us_street_light_01"], 1, False),
        (7, "gantry", "Gantry", r"zm_der_gantry_", 220, ["pillar_metal_support_ship_deck_arch"], 1, False),
        (7, "boxcar", "Train boxcar", r"train_boxcar", 100, [], 1, False),
        (7, "crane", "Crane (vista)", r"vista_crane", 100, [], 1, False),
        (8, "dumpster", "Dumpster", r"dumpster_metal_large", 100, ["ee_trash_dumpster_01"], 1, False),
        (8, "labcage", "Lab cage", r"zm_der_lab_cage", 120, ["t10_zm_door_metal_gate_01", "fence_garden_metal_06"], 1, False),
        (8, "labcab", "Lab cabinet", r"zm_der_cabinet_lab_(top|bottom)", 90,
         ["t10_furniture_cabinet_metal_closed_standing_01_white"], 1, False),
        (8, "roofvent", "Roof vent", r"zm_der_roof_vent|roof_vent_turbine", 100,
         ["roof_vent_unit_small_01", "t10_electronics_hvac_roof_vent_01", "t10_vent_rus_roof_01"], 1, False),
        (8, "workbench", "Workbench / desk", r"desk_metal_old_01_body", 90,
         ["ee_furniture_table_metal_industrial", "uk_garage_workbench_02"], 1, False),
        (8, "shelf", "Industrial shelf", r"shelf_industrial_vintage", 60, ["t10_furniture_cabinet_metal_closed_standing_01_white"], 1, False),
    ],
}
RANK_NAMES = {1: "Pack-a-Punch", 2: "perk machines", 3: "Mystery Box / wall-buys", 4: "teleporters / mainframe", 5: "power switch",
              6: "doors / barriers", 7: "big structures", 8: "signature props"}
# the import pack's working machines -> BO7 machine models (re-skin, 0 entities). First loadable wins.
MACHINE_SKIN = [
    (r"quick|revive", ["t10_zm_machine_quick_revive_on", "t10_zm_machine_quick_revive"]),
    (r"jugg|armorvest", ["t10_zm_machine_juggernog_on", "t10_zm_machine_juggernog"]),
    (r"stamin", ["t10_zm_machine_staminup_on", "t10_zm_machine_staminup"]),
    (r"deadshot", ["t10_zm_machine_deadshot_on", "t10_zm_machine_deadshot"]),
    (r"phd|flopper", ["t10_zm_machine_phd_flopper_on", "t10_zm_machine_phd_flopper"]),
    (r"double|tap", ["t10_zm_machine_elemental_pop_on", "t10_zm_machine_elemental_pop"]),
    (r"speed|fastreload", ["t10_zm_machine_d_mod", "t10_zm_machine_a_mod"]),
    (r"mule|additionalprimary", ["t10_zm_machine_m_mod_on", "t10_zm_machine_m_mod"]),
    (r"death_perc", ["t10_zm_machine_death_perception_on", "t10_zm_machine_death_perception"]),
    (r".", ["t10_zm_machine_elemental_pop_on", "t10_zm_machine_d_mod"]),
]
BOX_SKIN = ["sat_zm_mystery_box", "t10_zm_crate_chest_world_01_lrg_gold"]
PAP_SKIN = ["t10_zm_weapon_machine", "sat_zm_pap_clean_falloff"]
# placed models never worth an entity (small clutter, building kit, decals, fx); signature props need max size >= 36
CLUTTER = re.compile(r"debris|rubble|brick|ibeam|bracket|conduit|pipe|bolt|plate|tie_rod|clamp|strap|coupling|elbow|news|"
                     r"paper|book|glass|shard|icicle|snow|grass|foliage|light|bulb|socket|decal|wire|chain|rebar|plank|"
                     r"board|lath|drywall|plaster|coal|rock|sign|poster|handrail|stair|step|fence|cable|fxanim|chemistry|"
                     r"beaker|flask|jar|cleaning|towel|cipher|puzzle|map_frame|clock|nameplate|spring|piston|grating|"
                     r"grate|duct|vent|window|door|meter|electrical_box|outlet|switch|teleporter|transformer|gold_brick|"
                     r"zombie_|teddy|trap_|tire|cardboard|catwalk|support|utility_pole|gantry|corrugated|wood_plank|"
                     r"rug|sink|cloth|drape|tarp|flag|skull|brain|spine|rat|radio|phonograph|lamp|frame|track|"
                     r"difference_engine|furnace|generator|dumpster|lab_cage|cabinet_lab|roof|desk|shelf|arch_tower|"
                     r"crane|boxcar|vista|moon|plane|robot|wolf|^c_|veh_|burn_pile|drawer")
# auto matches for GrayWolf props never use these BO7 models (body parts, kiosks, Zombies treasure, ship plates)
GW_MATCH_JUNK = re.compile(r"head|body|abom|corpse|kiosk|purchase|ztron|treasure|luggage|burnt|_ship_rust|t10_zm_|sat_zm_")
# hand picks for signature props per palette: (BO3 name regex, BO7 models in preference order; first loadable wins)
PROP_PICKS = {
    "giant": [(r"barrel_metal_55gal", ["sat_storage_steel_drum_rusted_01", "decor_barrel_metal_rusty_01"]),
              (r"sandbag_stack", ["t10_barrier_concrete_barricade_k_rail_01", "barrier_traffic_concrete_block_01_painted"]),
              (r"file_cab_metal", ["t10_furniture_cabinet_metal_closed_standing_01_white", "uk_file_cabinet_garage_05"]),
              (r"crate_wood_01(_short)?(_open)?$", ["p7_crate_wood_01_short", "p7_crate_wood_01_short_open"]),
              (r"box_wood_01_long|box_wood_wine", ["military_crate_large_stackable_02", "storage_wooden_crate_slot_01"]),
              (r"pallet_wood", ["un_industrial_wooden_pallet_01"])],
}


def loadable_pick(picks, ok):
    for p in picks:
        if all(n in ok for n in p.split("+")):
            return p.split("+")
    return None


def cluster(parts, join):
    """single-linkage groups of placements whose world boxes come within join of each other (2D)"""
    n = len(parts)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    cell = collections.defaultdict(list)
    for i, p in enumerate(parts):
        cell[(int(p["o"][0] // max(join, 1)), int(p["o"][1] // max(join, 1)))].append(i)
    for (cx, cy), ids in cell.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in cell.get((cx + dx, cy + dy), ()):
                    for i in ids:
                        if i < j:
                            a, b = parts[i], parts[j]
                            gx = max(0.0, max(a["wlo"][0], b["wlo"][0]) - min(a["whi"][0], b["whi"][0]))
                            gy = max(0.0, max(a["wlo"][1], b["wlo"][1]) - min(a["whi"][1], b["whi"][1]))
                            gz = abs(a["o"][2] - b["o"][2])
                            if math.hypot(gx, gy) <= join and gz < 256:
                                par[find(i)] = find(j)
    groups = collections.defaultdict(list)
    for i in range(n):
        groups[find(i)].append(parts[i])
    return list(groups.values())


def bo7_box(host, name):
    """(lo, hi) of a BO7 model from the prop catalogs"""
    if not hasattr(bo7_box, "_all"):
        p = os.path.join(PROP_DIR, "bo7_props_all.json")
        bo7_box._all = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    d = bo7_box._all.get(name)
    if d and d.get("lo") and d.get("hi"):
        return d["lo"], d["hi"]
    return [-16.0, -16.0, 0.0], [16.0, 16.0, 64.0]


def place_at(host, name, cx, cy, zfloor, yaw):
    """origin + yaw that put the BO7 model's box centre on (cx, cy) and its bottom on zfloor"""
    lo, hi = bo7_box(host, name)
    mx, my = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    return [cx - (mx * c - my * s), cy - (mx * s + my * c), zfloor - lo[2]]


def landmarks(proj, host, pal, log=print):
    """-> (pieces, coverage rows, used placement ids, reskin rows) for the BO3 landmarks of the GrayWolf export"""
    rules = LANDMARKS.get(pal, [])
    ok = loadable_set(host)
    offs = VB.level_offsets(proj)
    boxes, idx = VB.room_boxes(proj, offs)
    pls = gw_placements(proj, log) if rules else []
    pieces, cov, used, taken = [], [], set(), []
    doors = [(d["id"], d["trigger"]["center"], d.get("marker_name") or "") for d in proj.get("doors", []) if d.get("trigger")]
    for rank, kind, label, rx, join, picks, minp, isdoor in rules:
        rxc = re.compile(rx)
        parts = [dict(p, i=i) for i, p in enumerate(pls) if rxc.search(p["m"])]
        if not parts:
            cov.append({"rank": rank, "kind": kind, "label": label, "where": "-", "bo3": "not in this map's export",
                        "bo7": None, "how": "none", "why": "no %s placement found" % rx})
            continue
        groups = [g for g in cluster(parts, join) if len(g) >= minp]
        num = 0
        for gi, g in enumerate(sorted(groups, key=lambda g: (round(min(p["o"][0] for p in g)), round(min(p["o"][1] for p in g))))):
            lo = [min(p["wlo"][k] for p in g) for k in range(3)]
            hi = [max(p["whi"][k] for p in g) for k in range(3)]
            big = max(g, key=lambda p: (p["whi"][0] - p["wlo"][0]) * (p["whi"][1] - p["wlo"][1]))
            cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
            zf = min(p["o"][2] for p in g)
            # one stand-in per spot: a later rule's group inside an earlier landmark of the same rank (the mainframe's
            # own pad, made of teleporter parts) is part of it
            if any(rk == rank and math.hypot(cx - x, cy - y) < 300 for rk, x, y in taken):
                used.update(p["i"] for p in g)
                continue
            taken.append((rank, cx, cy))
            num += 1
            names = collections.Counter(re.sub(r"_\d+$", "", p["m"]) for p in g)
            row = {"rank": rank, "kind": kind, "label": "%s %d" % (label, num) if len(groups) > 1 else label,
                   "bo3": "%d parts (%s)" % (len(g), ", ".join(n for n, _ in names.most_common(2))),
                   "src": [round(cx), round(cy), round(zf)], "size": [round(hi[k] - lo[k]) for k in range(3)]}
            r = VB.assign(boxes, idx, [cx, cy, zf + 8])
            if r is None:
                cov.append(dict(row, where="outside the imported layout", bo7=None, how="none",
                                why="its spot is not inside any imported room"))
                continue
            pick = loadable_pick(picks, ok)
            if not pick:
                cov.append(dict(row, where=r["id"], bo7=None, how="none",
                                why="no loadable BO7 look-alike on %s" % host if picks else "no BO7 model of this kind"))
                continue
            off = offs[r["level"]]
            door = ""
            if isdoor and doors:
                dn = min(doors, key=lambda d: math.hypot(d[1][0] - cx - off[0], d[1][1] - cy - off[1]))
                if math.hypot(dn[1][0] - cx - off[0], dn[1][1] - cy - off[1]) < 320:
                    door = dn[0]
            yaw = round(big["yaw"] / 90.0) * 90.0 % 360.0 if kind not in ("barricade", "rolldoor", "metaldoor") else big["yaw"]
            sc, note = 1.0, ""
            px, py = cx + off[0], cy + off[1]
            if rank <= 5 and len(pick) == 1:       # interactable (power switch): pull back out of walls, keep the lane
                cands = [x for x in (loadable_pick([q], ok) for q in picks) if x and len(x) == 1]
                fit = fit_lane(wall_boxes(proj), r["level"], host, [c[0] for c in cands], px, py, zf + off[2], yaw)
                log("  pullback: %s lane %d %s%s" % (kind, fit["lane"], fit["status"],
                                                     " (%s, moved %g, scale %.2f)" % (fit["model"], fit["moved"], fit["scale"]) if fit["model"] else ""))
                if not fit["model"]:
                    cov.append(dict(row, where=r["id"], bo7=None, how="none",
                                    why="pullback skipped: no model keeps a %d lane" % LANE))
                    continue
                pick, px, py, sc = [fit["model"]], fit["x"], fit["y"], fit["scale"]
                note = ", pullback %g in, lane %d %s" % (fit["moved"], fit["lane"], fit["status"])
            for n in pick:
                yaw = (yaw + yaw_offset(n)) % 360.0 if len(pick) == 1 else yaw
                pos = place_at(host, n, px, py, zf + off[2], yaw)
                lo7, hi7 = bo7_box(host, n)
                pc = {"model": n, "room": r["id"], "level": r["level"], "pos": pos, "yaw": yaw,
                      "at": [px, py], "door": door, "w": max(hi7[0] - lo7[0], hi7[1] - lo7[1]),
                      "kind": "landmark", "rank": rank, "src": kind}
                if sc < 0.999:
                    pc["scale"] = sc
                    pc["pos"][2] = zf + off[2] - lo7[2] * sc
                pieces.append(pc)
            used.update(p["i"] for p in g)
            cov.append(dict(row, where=r["id"], bo7="+".join(pick), how="spawned (tier 2)" + note + (", gone with %s" % door if door else ""),
                            why=""))
    return pieces, cov, used, pls


def wall_boxes(proj):
    """level -> [(x0, y0, x1, y1, z0, z1)] of the solid wall / block boxes (project frame, axis-aligned extents)"""
    rooms = {r["id"]: r for r in proj["rooms"]}
    out = collections.defaultdict(list)
    for w in proj.get("walls", []):
        if w.get("purpose") not in ("wall", "block"):
            continue
        lvl = rooms.get(w["room"], {}).get("level", 0)
        cx, cy, cz = w["center"]; hx, hy, hz = w["half"]
        a = math.radians(w.get("yaw", 0) or 0)
        ex = abs(hx * math.cos(a)) + abs(hy * math.sin(a)); ey = abs(hx * math.sin(a)) + abs(hy * math.cos(a))
        z0, z1 = w.get("band") or (cz - hz, cz + hz)
        out[lvl].append((cx - ex, cy - ey, cx + ex, cy + ey, z0, z1))
    return out


def _footprint(host, model, yaw, sc=1.0):
    lo, hi = bo7_box(host, model)
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    cs = [((px * c - py * s) * sc, (px * s + py * c) * sc) for px in (lo[0], hi[0]) for py in (lo[1], hi[1])]
    return (min(p[0] for p in cs), max(p[0] for p in cs), min(p[1] for p in cs), max(p[1] for p in cs),
            (hi[2] - lo[2]) * sc)


def push_out(walls, lvl, host, model, x, y, z, yaw, limit=48.0, sc=1.0):
    """11-30 owner rule: a stand-in wider / deeper than the BO3 original must not poke through a wall. Its footprint
    (model box at this yaw) is moved out of every wall box it overlaps, along the shallower axis, away from the wall.
    -> (x, y, moved inches, (dx, dy) pull direction or None)"""
    fx0, fx1, fy0, fy1, h = _footprint(host, model, yaw, sc)
    ox, oy = x, y
    for _ in range(4):
        hit = False
        for (x0, y0, x1, y1, z0, z1) in walls.get(lvl, ()):
            if z1 < z + 8 or z0 > z + h - 8:
                continue
            ax0, ax1, ay0, ay1 = x + fx0, x + fx1, y + fy0, y + fy1
            px = min(ax1, x1) - max(ax0, x0)
            py = min(ay1, y1) - max(ay0, y0)
            if px <= 0.5 or py <= 0.5:
                continue
            hit = True
            if px < py:
                x += (px + 2) * (1 if (ax0 + ax1) / 2 >= (x0 + x1) / 2 else -1)
            else:
                y += (py + 2) * (1 if (ay0 + ay1) / 2 >= (y0 + y1) / 2 else -1)
        if not hit:
            break
    d = math.hypot(x - ox, y - oy)
    if d > limit:                       # never wander off the BO3 spot: clamp along the push direction
        x, y = ox + (x - ox) * limit / d, oy + (y - oy) * limit / d
        d = limit
    return x, y, round(d, 1), (((x - ox) / d, (y - oy) / d) if d > 0.5 else None)


def lane_ahead(walls, lvl, host, model, x, y, z, yaw, sc, dirv, reach=200.0):
    """free distance from the footprint's front edge (side facing dirv) to the next wall / block (3 rays, 4-inch steps)"""
    fx0, fx1, fy0, fy1, h = _footprint(host, model, yaw, sc)
    dx, dy = dirv
    if abs(dx) >= abs(dy):              # front edge = the x side facing dirv
        ex = x + (fx1 if dx > 0 else fx0)
        starts = [(ex, y + fy0 + 2), (ex, y + (fy0 + fy1) / 2), (ex, y + fy1 - 2)]
        dirv = (1.0 if dx > 0 else -1.0, 0.0)
    else:
        ey = y + (fy1 if dy > 0 else fy0)
        starts = [(x + fx0 + 2, ey), (x + (fx0 + fx1) / 2, ey), (x + fx1 - 2, ey)]
        dirv = (0.0, 1.0 if dy > 0 else -1.0)
    near = [b for b in walls.get(lvl, ()) if not (b[5] < z + 16 or b[4] > z + max(h, 72) - 8)]
    best = reach
    for sx, sy in starts:
        t = 2.0
        while t < best:
            px, py = sx + dirv[0] * t, sy + dirv[1] * t
            if any(b[0] <= px <= b[2] and b[1] <= py <= b[3] for b in near):
                best = t
                break
            t += 4.0
    return best


LANE = 72                # walking lane kept in front of an interactable stand-in (owner: 64-80)


def fit_lane(walls, lvl, host, names, x, y, z, yaw, lane=None):
    """pull back + lane check over candidate models (narrowest last), then scale-down; -> dict(model, x, y, scale,
    moved, lane, status ok / narrowed / scaled / skipped)"""
    lane = LANE if lane is None else lane
    fdir = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
    last = None
    for i, n in enumerate(names):
        for sc in ((1.0,) if i < len(names) - 1 else (1.0, 0.9, 0.8, 0.7)):
            px, py, moved, pdir = push_out(walls, lvl, host, n, x, y, z, yaw, sc=sc)
            ln = lane_ahead(walls, lvl, host, n, px, py, z, yaw, sc, pdir or fdir)
            last = ln
            if ln >= lane:
                st = "ok" if i == 0 and sc == 1.0 else "narrowed" if sc == 1.0 else "scaled"
                return {"model": n, "x": px, "y": py, "scale": sc, "moved": moved, "lane": int(ln), "status": st}
    return {"model": None, "x": x, "y": y, "scale": 1.0, "moved": 0, "lane": int(last or 0), "status": "skipped"}


HANDOFF = os.path.join(os.path.dirname(bw_paths.map_export()), "zm_bo7_handoff")


def handoff_door_boxes(proj):
    """targetname -> (mins, maxs) from D:\\zm_bo7_handoff\\<key>\\entities.json (clip_mins / clip_maxs, BO3 frame), if there"""
    p = os.path.join(HANDOFF, map_key(proj), "entities.json")
    out = {}
    if not os.path.isfile(p):
        return out
    try:
        d = json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return out
    ents = d if isinstance(d, list) else d.get("entities") or d.get("doors") or []
    for e in ents if isinstance(ents, list) else []:
        if isinstance(e, dict) and e.get("clip_mins") and e.get("clip_maxs"):
            for k in ("targetname", "target", "name"):
                if e.get(k):
                    out[str(e[k])] = (e["clip_mins"], e["clip_maxs"])
    return out


def debris_targetnames(proj):
    """BO3 targetnames of debris / barricade blockers from the GrayWolf .map_ents (zbarrier debris, barricade models)"""
    g = gw_glb(proj)
    out = set()
    if not g:
        return out
    for f in glob.glob(os.path.join(os.path.dirname(g), "*.map_ents")):
        txt = open(f, encoding="utf-8", errors="replace").read()
        for e in re.findall(r"\{([^{}]*)\}", txt):
            d = dict(re.findall(r'"([^"]+)" "([^"]*)"', e))
            if d.get("targetname") and re.search(r"debris|barricade", d.get("classname", "") + " " + d.get("model", "")):
                out.add(d["targetname"])
    return out


DOOR_FILL = {"debris": ["barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01", "sat_zm_gate_frame_wooden_01_left"],
             "door": ["door_metal_roller_01_closed_large_03", "sat_zm_platform_door_metal_01", "me_corrugated_metal4x8"]}


def door_fills(proj, host, pls, log=print):
    """11-30 owner rule: every buyable door / debris gets scaled barricade or debris props that FILL its blocker volume
    (clip mins / maxs from the handoff entities.json when there, else the project's door slab), gone when bought.
    Rank 6 landmarks (tier 2, in the slice). -> (pieces, coverage rows)"""
    ok = loadable_set(host)
    rooms = {r["id"]: r for r in proj["rooms"]}
    offs = VB.level_offsets(proj)
    hb = handoff_door_boxes(proj)
    deb = [p for p in pls if re.search(r"barricade_wall", p["m"])]
    deb_names = debris_targetnames(proj)
    slabs = {w.get("targetname"): w for w in proj.get("walls", []) if w.get("purpose") == "door"}
    pieces, cov = [], []
    for d in proj.get("doors", []):
        w = slabs.get(d["id"])
        lvl = rooms.get(w["room"] if w else (d.get("opens") or ["?"])[0], {}).get("level", 0)
        off = offs[lvl]
        src = "project door slab"
        mn = d.get("marker_name") or ""
        if mn in hb:
            lo3, hi3 = hb[mn]
            x0, y0, z0 = lo3[0] + off[0], lo3[1] + off[1], lo3[2] + off[2]
            x1, y1, z1 = hi3[0] + off[0], hi3[1] + off[1], hi3[2] + off[2]
            src = "handoff clip_mins / clip_maxs"
        elif w:
            cx, cy, cz = w["center"]; hx, hy, hz = w["half"]
            a = math.radians(w.get("yaw", 0) or 0)
            ex = abs(hx * math.cos(a)) + abs(hy * math.sin(a)); ey = abs(hx * math.sin(a)) + abs(hy * math.cos(a))
            x0, x1, y0, y1, z0, z1 = cx - ex, cx + ex, cy - ey, cy + ey, cz - hz, cz + hz
        else:
            cov.append({"rank": 6, "kind": "door", "label": "Door %s (%s)" % (d["id"], mn or "-"), "where": "/".join(d.get("opens", [])),
                        "bo3": d.get("why", ""), "src": [0, 0], "bo7": None, "how": "none", "why": "no blocker volume known"})
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        is_deb = mn in deb_names or any(math.hypot(p["o"][0] + off[0] - cx, p["o"][1] + off[1] - cy) < 200 for p in deb)
        kind = "debris" if is_deb else "door"
        model = next((n for n in DOOR_FILL[kind] if n in ok), None)
        label = "%s %s (%s, %s)" % ("Debris" if is_deb else "Door", d["id"], mn or "-", d.get("price", ""))
        if not model:
            cov.append({"rank": 6, "kind": "door", "label": label, "where": "/".join(d.get("opens", [])), "bo3": src,
                        "src": [round(cx), round(cy)], "bo7": None, "how": "none", "why": "no loadable barricade model"})
            continue
        lo7, hi7 = bo7_box(host, model)
        s7 = [hi7[k] - lo7[k] for k in range(3)]
        along_x = (x1 - x0) >= (y1 - y0)
        width, height = max(x1 - x0, y1 - y0), max(16.0, z1 - z0)
        w7 = max(s7[0], s7[1])
        long_y = s7[1] >= s7[0]                      # the model's long side
        yaw = (90.0 if long_y else 0.0) if along_x else (0.0 if long_y else 90.0)
        # uniform setscale only: pick columns n x rows m and a scale that cover the most of the doorway, fewest pieces
        best = None
        for n in range(1, 5):
            for m in range(1, 4):
                sc = max(0.4, min(2.5, min(width / (n * w7), height / (m * s7[2]))))
                cover = min(1.0, n * w7 * sc / width) * min(1.0, m * s7[2] * sc / height)
                key = (round(cover - 0.06 * (n * m - 1), 3), -(n * m))      # each extra piece must buy 6% more cover
                if best is None or key > best[0]:
                    best = (key, n, m, sc)
        _k, n, m, sc = best
        step, a = width / n, math.radians(yaw)
        mx, my = (lo7[0] + hi7[0]) / 2 * sc, (lo7[1] + hi7[1]) / 2 * sc
        for i in range(n):
            t = -width / 2 + step * (i + 0.5)
            px, py = (cx + t, cy) if along_x else (cx, cy + t)
            for j in range(m):
                pos = [px - (mx * math.cos(a) - my * math.sin(a)), py - (mx * math.sin(a) + my * math.cos(a)),
                       z0 + j * s7[2] * sc - lo7[2] * sc]
                pieces.append({"model": model, "room": (w or {}).get("room") or d["opens"][0], "level": lvl, "pos": pos,
                               "yaw": yaw, "at": [px, py], "door": d["id"], "w": w7 * sc, "kind": "landmark", "rank": 6,
                               "src": kind, "scale": round(sc, 3)})
        cov.append({"rank": 6, "kind": "door", "label": label, "where": "/".join(d.get("opens", [])), "bo3": src,
                    "src": [round(cx), round(cy)], "size": [round(x1 - x0), round(y1 - y0), round(z1 - z0)],
                    "bo7": "%s x%d (%dx%d) @ scale %.2f" % (model, n * m, n, m, sc),
                    "how": "fills the %dx%d doorway from the %s (tier 2), gone when bought" % (round(width), round(height), src),
                    "why": ""})
    return pieces, cov


YAW_FILE = os.path.join(LM_DIR, "yaw_offsets.json")


def yaw_offset(model):
    """per-BO7-model yaw correction (degrees) from data/lookalike/yaw_offsets.json {"models": {name: deg}} - the
    BO7 machines' facing is unverified: fix it there after the first screenshot and rebuild (dvar machyaw = live test)"""
    if not hasattr(yaw_offset, "_d"):
        try:
            yaw_offset._d = json.load(open(YAW_FILE, encoding="utf-8")).get("models", {})
        except (OSError, ValueError):
            yaw_offset._d = {}
    return float(yaw_offset._d.get(model, 0) or 0)


def import_machine_model(proj, kind, dx, dy):
    """the model the import pack spawns for this machine (its staging GSC machine rows), for the un-skin on OFF"""
    if not hasattr(import_machine_model, "_rows"):
        import_machine_model._rows = {}
    key = key_of(proj)
    if key not in import_machine_model._rows:
        rows = []
        for g in glob.glob(os.path.join(STAGING, "blackwing_import_%s" % key, "scripts", "*.gsc")):
            txt = open(g, encoding="utf-8", errors="replace").read()
            m = re.search(r"_ip_machrows\(\)\s*\{(.*?)return r;", txt, re.S)
            for row in re.findall(r'r\[r\.size\] = "([^"]+)";', m.group(1) if m else ""):
                f = row.split(",")
                if len(f) >= 9:
                    rows.append((f[0], float(f[3]), float(f[4]), f[7]))
        import_machine_model._rows[key] = rows
    rows = import_machine_model._rows[key]
    near = [r for r in rows if math.hypot(r[1] - dx, r[2] - dy) < 24]
    if near:
        return near[0][3]
    return {"perk": "sat_zm_large_ammo_crate", "box": "military_loot_crate_01_br", "pap": "sat_storage_steel_drum_rusted_01"}[kind]


def machine_skins(proj, host, log=print):
    """the import pack's working machines (perks / box / Pack-a-Punch) -> BO7 machine models, re-skinned in place"""
    ok = loadable_set(host)
    a3 = proj["anchor_bo3"]
    offs = VB.level_offsets(proj)
    rooms = {r["id"]: r for r in proj["rooms"]}
    marks = gw_markers(proj)
    walls = wall_boxes(proj)
    rows, cov = [], []
    items = [("perk", q.get("perk") or q.get("name", ""), q.get("name") or q.get("perk"), q) for q in proj.get("perks", [])]
    items += [("pap" if "pap" in (q.get("kind") or "") or "pack" in (q.get("kind") or "") else
               "box" if "box" in (q.get("kind") or "") else "", q.get("kind", ""), q.get("kind", ""), q)
              for q in proj.get("buys", [])]
    for kind, what, label, q in items:
        if kind not in ("perk", "box", "pap"):
            continue
        rank = {"pap": 1, "perk": 2, "box": 3}[kind]
        if kind == "perk":
            names = next(c for rx, c in MACHINE_SKIN if re.search(rx, what.lower()))
        else:
            names = PAP_SKIN if kind == "pap" else BOX_SKIN
        n = next((x for x in names if x in ok), None)
        lvl = rooms.get(q.get("room"), {}).get("level", 0)
        off = offs[lvl]
        src = [q["pos"][0] - off[0], q["pos"][1] - off[1]]
        mk = [m for m in marks if m.get("kind") == kind]
        yaw = float(q.get("yaw", 0) or 0)
        if mk:
            m = min(mk, key=lambda m: math.hypot(m["pos"][0] - src[0], m["pos"][1] - src[1]))
            if math.hypot(m["pos"][0] - src[0], m["pos"][1] - src[1]) < 160:
                yaw = float(m.get("yaw", 0) or 0) % 360.0
        row = {"rank": rank, "kind": kind, "label": "%s (%s)" % ({"pap": "Pack-a-Punch", "box": "Mystery Box"}.get(kind, "Perk"), label),
               "where": q.get("room", "?"), "bo3": q.get("from", ""), "src": [round(v) for v in src]}
        if not n:
            cov.append(dict(row, bo7=None, how="none", why="no loadable BO7 machine model on %s" % host))
            continue
        # footprint vs the walls: the model moves out of any wall it pokes into (<= 48) while keeping a walking lane to the
        # opposite side; else a narrower model, else scaled down, else skipped (the import's small marker stays). The USE
        # spot stays at the BO3 spot (the import pack's machine row), so nobody buys through a wall.
        cands = [x for x in names if x in ok]
        fit = fit_lane(walls, lvl, host, cands, q["pos"][0], q["pos"][1], q["pos"][2], yaw)
        role = "%s %s" % (kind, label)
        log("  pullback: %s lane %d %s%s" % (role, fit["lane"], fit["status"],
                                             " (%s, moved %g, scale %.2f)" % (fit["model"], fit["moved"], fit["scale"]) if fit["model"] else ""))
        if not fit["model"]:
            cov.append(dict(row, bo7=None, how="none", why="pullback skipped: no model keeps a %d lane (use trigger + the "
                            "import's small marker stay)" % LANE))
            continue
        n, px, py, sc = fit["model"], fit["x"], fit["y"], fit["scale"]
        lo, _hi = bo7_box(host, n)
        orig = import_machine_model(proj, kind, q["pos"][0] - a3[0], q["pos"][1] - a3[1])
        myaw = (yaw + yaw_offset(n)) % 360.0
        rows.append("%s|%s|%s|%s|%s|%s|%s|%s|%s|%s" % (VW.fmt(q["pos"][0] - a3[0]), VW.fmt(q["pos"][1] - a3[1]),
                                                       VW.fmt(q["pos"][2] - a3[2]), n, VW.fmt(myaw), VW.fmt(-lo[2] * sc),
                                                       VW.fmt(px - a3[0]), VW.fmt(py - a3[1]), "%.3f" % sc, orig))
        cov.append(dict(row, bo7=n, how="re-skin of the import machine (0 new entities); pullback %g in, lane %d %s%s; "
                        "use spot unchanged" % (fit["moved"], fit["lane"], fit["status"],
                                                ", scale %.2f" % sc if sc < 0.999 else ""), why=""))
    # BO3 machine spots the import left out (outside the fitted layout), and wall-buys (the import spawns none here)
    have_wb = any("wall" in (q.get("kind") or "") for q in proj.get("buys", []))
    for m in marks:
        if m.get("kind") == "wallbuy" and not have_wb:
            cov.append({"rank": 3, "kind": "wallbuy", "label": "Wall-buy (%s)" % m.get("what", ""), "where": "not imported",
                        "bo3": "marker", "src": [round(v) for v in m["pos"]], "bo7": None, "how": "none",
                        "why": "the import has no wall-buy machine to re-skin (chalk models sat_zm_chalk_buy_* are ready)"})
        if m.get("kind") not in ("perk", "box", "pap"):
            continue
        near = [c for c in cov if c["kind"] == m["kind"] and math.hypot(c["src"][0] - m["pos"][0], c["src"][1] - m["pos"][1]) < 200]
        if not near:
            cov.append({"rank": {"pap": 1, "perk": 2, "box": 3}[m["kind"]], "kind": m["kind"],
                        "label": "%s (%s)" % ({"pap": "Pack-a-Punch", "box": "Mystery Box"}.get(m["kind"], "Perk"), m.get("what", "")),
                        "where": "not imported", "bo3": "marker", "src": [round(v) for v in m["pos"]], "bo7": None, "how": "none",
                        "why": "the import has no machine here (outside the fitted layout)"})
    return rows, cov


# ------------------------------------------------------------------------------------------------ props
def source_props(proj, log=print):
    """placed source models from the map export's room.json files, moved into the project frame"""
    key = map_key(proj)
    root = os.path.join(bw_paths.map_export(), key, "rooms")
    offs = VB.level_offsets(proj)
    boxes, idx = VB.room_boxes(proj, offs)
    seen, out = set(), []
    for f in sorted(glob.glob(os.path.join(root, "*", "room.json"))):
        try:
            rj = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for m in rj.get("models", []) + rj.get("models_without_source", []):
            if not isinstance(m, dict):
                continue
            name = m.get("model") or m.get("name")
            o = m.get("origin")
            if not name or not o:
                continue
            k = (name, round(o[0]), round(o[1]), round(o[2]))
            if k in seen:
                continue
            seen.add(k)
            r = VB.assign(boxes, idx, o)
            if r is None:
                continue
            off = offs[r["level"]]
            ang = m.get("angles_pyr") or m.get("angles") or [0, 0, 0]
            out.append({"bo3_model": name, "pos": [o[0] + off[0], o[1] + off[1], o[2] + off[2]],
                        "yaw": float(ang[1]), "pitch_roll": [float(ang[0]), float(ang[2])],
                        "scale": float(m.get("scale", 1.0) or 1.0), "room": r["id"], "level": r["level"]})
    log("  source props: %d placements in %s" % (len(out), root))
    return out


def score1(d3, tok3, p, theme):
    """prop_match.score_pair with the scale fixed at 1"""
    th = PM.theme_score(p["themes"], theme)
    if th is None:
        return None
    cat3, cat7 = d3["category"], p["category"]
    cat = 1.0 if cat7 == cat3 else 0.6 if cat7 in PM.RELATED.get(cat3, ()) or cat3 in PM.RELATED.get(cat7, ()) else 0.0
    best = None
    for swap in (False, True):
        _s, asp, sz, _res = PM.fit(d3, p, swap, 1.0, 1.0)
        sil = PM.sil_score(d3.get("sil"), p.get("sil"), swap)
        if best is None or asp + sil > best[0] + best[2]:
            best = (asp, sz, sil, swap)
    asp, sz, sil, swap = best
    if d3.get("lab") and p.get("lab"):
        de = math.sqrt(sum((x - y) ** 2 for x, y in zip(d3["lab"], p["lab"])))
        col = math.exp(-de / 30.0)
        if p.get("rgb_from") == "kind":
            col = 0.25 + 0.5 * col
    else:
        col = 0.4
    kind = 1.0 if p["kind"] == d3["kind"] else 0.5 if "other" in (p["kind"], d3["kind"]) else 0.0
    nm = 1.0 if tok3 & (PM.tokens(p["name"]) | PM.tokens(" ".join(p.get("mats", [])))) else 0.0
    parts = dict(cat=cat, aspect=asp, size=sz, sil=sil, colour=col, kind=kind, theme=th, name=nm)
    total = sum(PM.W[k] * v for k, v in parts.items())
    if asp < 0.35:
        total *= 0.75 + 0.7 * asp
    if th == 0.0:
        total *= 0.85
    return {"bo7_model": p["name"], "score": round(total, 4), "yaw": 90 if swap else 0, "aspect": round(asp, 3)}


def gw_source_props(proj, pls, used, log=print):
    """signature props from the GrayWolf placements: not a landmark, not clutter, max size 36..PROP_MAX"""
    offs = VB.level_offsets(proj)
    boxes, idx = VB.room_boxes(proj, offs)
    out = []
    for i, p in enumerate(pls):
        if i in used or CLUTTER.search(p["m"]):
            continue
        sz = [(p["hi"][k] - p["lo"][k]) * p["s"] for k in range(3)]
        if max(sz) < 36 or max(sz) > PROP_MAX:
            continue
        r = VB.assign(boxes, idx, p["o"])
        if r is None:
            continue
        off = offs[r["level"]]
        out.append({"bo3_model": p["m"],
                    "pos": [p["o"][0] + off[0], p["o"][1] + off[1], p["o"][2] + off[2]], "yaw": float(p["yaw"]),
                    "pitch_roll": [0.0, 0.0], "scale": float(p["s"]), "room": r["id"], "level": r["level"],
                    "lo": p["lo"], "hi": p["hi"]})
    log("  signature props (GrayWolf placements, clutter left out): %d candidates" % len(out))
    return out


def kitbash_props(proj, host, pal, log=print, sprops=None, room_cap=None):
    room_cap = ROOM_PROPS if room_cap is None else room_cap
    cat3 = {}
    cp = os.path.join(PROP_DIR, "bo3_catalog_%s.json" % map_key(proj))
    if os.path.isfile(cp):
        cat3 = json.load(open(cp, encoding="utf-8")).get("models", {})
    bo7 = [p for p in PM.load_bo7(host) if not PM.MATCH_JUNK.search(p["name"])]
    ok = loadable_set(host)
    bo7 = [p for p in bo7 if p["name"] in ok and not LOOK_JUNK.search(p["name"])]
    if sprops is not None:          # auto-matched GrayWolf props: no body parts, kiosks, Zombies treasure, ship plates
        bo7 = [p for p in bo7 if not GW_MATCH_JUNK.search(p["name"])]
    by7 = {p["name"]: p for p in bo7}
    picks = [(re.compile(rx), [n for n in names if n in by7]) for rx, names in PROP_PICKS.get(pal, [])]
    theme = PALETTES[pal]["theme"]
    have = [p for p in proj.get("props", []) if p.get("bo7_model")]          # spawned by the import pack already
    cache, out, skipped = {}, [], collections.Counter()
    stats_hook = collections.Counter()
    models = {}
    for sp in (source_props(proj, log) if sprops is None else sprops):
        name = sp["bo3_model"]
        d = cat3.get(name)
        if not d and sp.get("lo"):       # GrayWolf placement: a descriptor from its model box (no colour / silhouette)
            d = {"size": [sp["hi"][k] - sp["lo"][k] for k in range(3)], "lo": sp["lo"], "hi": sp["hi"],
                 "category": PM.category(name), "kind": PM.material_kind(name), "lab": None, "sil": None}
        if not d:
            skipped["no descriptor"] += 1
            continue
        sc = sp["scale"]
        size = [v * sc for v in d["size"]]
        if max(size) > PROP_MAX:
            skipped["building shell"] += 1
            continue
        if not TAKE_PROPS and any(math.hypot(h["pos"][0] - sp["pos"][0], h["pos"][1] - sp["pos"][1]) < 32 for h in have):
            skipped["import pack spawns it"] += 1
            continue
        ck = (name, round(sc, 3))
        if ck not in cache:
            d3 = dict(d, size=size, lo=[v * sc for v in d["lo"]], hi=[v * sc for v in d["hi"]])
            d3.setdefault("category", PM.category(name))
            tok = PM.tokens(name)
            best = None
            hand = next((names for rx, names in picks if rx.search(name) and names), None)
            hit = None
            if not hand and hasattr(PM, "lookalike_match"):
                try:
                    hit = PM.lookalike_match(name, host, min_conf="med")
                except Exception:  # noqa: BLE001  (the shared match table is another agent's file: never fatal)
                    hit = None
                if hit and hit["bo7_model"] in by7 and hit.get("fits_scale1", True):
                    hand = [hit["bo7_model"]]
                    stats_hook["table"] += 1
            if hand:                        # hand pick (PROP_PICKS): the right kind of object beats the best shape score
                p = by7[hand[0]]
                r = score1(d3, tok, p, theme) or {"bo7_model": p["name"], "score": 0.0, "yaw": 0, "aspect": 0.0}
                best = dict(r, p=p, d3=d3, score=max(r["score"], MIN_SCORE))
            for p in ([] if hand else bo7):
                if not 0.6 <= max(size) / max(max(p["size"]), 0.5) <= 1.6:
                    continue
                r = score1(d3, tok, p, theme)
                if r and r["aspect"] >= 0.3 and (best is None or r["score"] > best["score"]):
                    best = dict(r, p=p, d3=d3)
            cache[ck] = best if best and best["score"] >= MIN_SCORE else None
        best = cache[ck]
        if not best:
            skipped["no BO7 prop fits at scale 1"] += 1
            continue
        p, d3 = best["p"], best["d3"]
        myaw = best["yaw"]
        o = PM.offset_for(d3, p, 1.0, myaw)
        a = math.radians(sp["yaw"])
        c, s = math.cos(a), math.sin(a)
        pos = [sp["pos"][0] + o[0] * c - o[1] * s, sp["pos"][1] + o[0] * s + o[1] * c, sp["pos"][2] + o[2]]
        vol = size[0] * size[1] * size[2]
        out.append({"model": p["name"], "room": sp["room"], "level": sp["level"], "pos": pos,
                    "yaw": (sp["yaw"] + myaw) % 360.0, "at": pos[:2], "door": "", "w": max(p["size"][:2]),
                    "kind": "prop", "src": name, "score": best["score"], "vol": vol})
        models[name] = p["name"]
    # per-room cap: biggest first
    by_room = collections.defaultdict(list)
    for q in out:
        by_room[q["room"]].append(q)
    kept = []
    for rid, qs in by_room.items():
        qs.sort(key=lambda q: -q["vol"])
        kept += qs[:room_cap]
        skipped["over the room cap %d" % room_cap] += max(0, len(qs) - room_cap)
    log("  props: %d kitbash props (%d source models matched, %d from the checked match table); skipped %s"
        % (len(kept), len(models), stats_hook["table"], dict(skipped)))
    return kept, models, skipped


# ------------------------------------------------------------------------------------------------ plan
def plan(proj, host, pal=None, unit_max=60, log=print, budget=None):
    pal = pal or palette_of(proj)
    P = PALETTES[pal]
    budget = budget or budget_for(proj, host)
    unit_max = max(4, min(unit_max, budget["slice"]))      # a unit never needs more than the whole slice
    ok = loadable_set(host)
    kinds = room_kinds(proj, P["default"], log)
    usable = {k for k, names in P["walls"].items() if any(n in ok for n in names)}
    default = P["default"] if P["default"] in usable else sorted(usable)[0]

    names = {r["id"]: (r["id"] + " " + r.get("name", "")).lower() for r in proj["rooms"]}

    def kind_for(rid):
        for rx, kk in P.get("room_rules", []):
            if re.search(rx, names.get(rid, "")) and kk in usable:
                return kk
        k = (kinds.get(rid) or (None,))[0]
        return k if k in usable else default
    room_kind = {r["id"]: kind_for(r["id"]) for r in proj["rooms"]}
    plans = wall_plans(proj, host, pal, sorted(set(room_kind.values())), unit_max, log)
    walls = []
    for kind, pl in plans.items():
        walls += [dict(q, kind="wall", long_y=pl["models"][q["model"]]["long_y"]) for q in pl["panels"]
                  if room_kind.get(q["room"]) == kind]
    pil, pnames = pillars(proj, host, pal)
    pil_by = collections.defaultdict(list)
    for q in pil:
        pil_by[q["room"]].append(q)
    per_room_p = collections.Counter()
    kept_p = []
    for q in sorted(pil, key=lambda q: q["room"]):
        if per_room_p[q["room"]] < ROOM_PILLARS:
            per_room_p[q["room"]] += 1
            kept_p.append(q)
    covered = 0
    w2 = []
    for q in walls:                     # the pillar model stands in for the block's own face panels
        hit = any(b["box"][0] - 40 <= q["at"][0] <= b["box"][2] + 40 and b["box"][1] - 40 <= q["at"][1] <= b["box"][3] + 40
                  for b in pil_by.get(q["room"], ()) if b in kept_p)
        if hit:
            covered += 1
        else:
            w2.append(q)
    # BO3 landmarks (GrayWolf export): tier 2, before walls and props
    lms, cov, used, pls = landmarks(proj, host, pal, log)
    skins, mcov = machine_skins(proj, host, log)
    cov = mcov + cov
    # doors / debris (rank 6 landmarks): scaled barricades that fill each blocker volume replace the plain door panels
    dfill, dcov = door_fills(proj, host, pls, log)
    cov += dcov
    filled = {q["door"] for q in dfill}
    w3 = [q for q in w2 if not (q.get("door") and q["door"] in filled)]
    lms = lms + dfill
    if pls:
        props, matched, skipped = kitbash_props(proj, host, pal, log, gw_source_props(proj, pls, used, log), budget["props"])
    else:
        props, matched, skipped = kitbash_props(proj, host, pal, log, None, min(ROOM_PROPS, budget["props"]) if budget["mode"] == "survival" else ROOM_PROPS)
    for q in props:
        q.setdefault("rank", 8)
    pieces = w3 + kept_p + props + lms
    units = make_units(proj, pieces, unit_max)
    cov.sort(key=lambda c: (c["rank"], c["bo7"] is None, c["label"]))
    return {"palette": pal, "units": units, "panels": pieces, "anchor_bo3": proj["anchor_bo3"], "room_kind": room_kind,
            "room_kind_measured": kinds, "pillar_models": pnames, "matched": matched, "skipped": dict(skipped),
            "walls_replaced_by_pillars": covered, "coverage": cov, "skins": skins, "budget": budget,
            "placements": len(pls)}


def make_units(proj, pieces, unit_max):
    """visible_walls' unit rule: one unit per room, rooms over unit_max split into 512 chunks"""
    rooms = {r["id"]: r for r in proj["rooms"]}
    ax, ay, az = proj["anchor_bo3"]
    by_room = collections.defaultdict(list)
    for p in pieces:
        by_room[(p["room"], {"prop": 1, "landmark": 2}.get(p["kind"], 0))].append(p)
    units = []
    for rid, tier in sorted(by_room, key=lambda r: (rooms[r[0]].get("level", 0), r[0], r[1])):
        ps = by_room[(rid, tier)]
        b = rooms[rid]["bounds"]
        groups = {(): ps}
        if len(ps) > unit_max:
            groups = collections.defaultdict(list)
            for p in ps:
                groups[(math.floor(p["at"][0] / VW.CHUNK), math.floor(p["at"][1] / VW.CHUNK))].append(p)
        for gk, gp in sorted(groups.items()):
            if gk:
                x0 = max(b["x0"], gk[0] * VW.CHUNK); x1 = min(b["x1"], (gk[0] + 1) * VW.CHUNK)
                y0 = max(b["y0"], gk[1] * VW.CHUNK); y1 = min(b["y1"], (gk[1] + 1) * VW.CHUNK)
                name = "%s_%d_%d" % (rid, gk[0], gk[1])
            else:
                x0, x1, y0, y1 = b["x0"], b["x1"], b["y0"], b["y1"]
                name = rid
            if tier:
                name += "_p" if tier == 1 else "_lm"
            if tier == 2:      # landmarks: most important first, so a cut unit keeps them
                gp = sorted(gp, key=lambda q: (q.get("rank", 9), q["model"]))
            xs = [p["at"][0] for p in gp] + [x0, x1]
            ys = [p["at"][1] for p in gp] + [y0, y1]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            # a split that is still over the cap is cut by count (never more than the live cap per unit)
            for ci in range(0, len(gp), unit_max):
                part = gp[ci:ci + unit_max]
                units.append({"name": name + ("" if ci == 0 else "_%d" % (ci // unit_max)), "room": rid, "tier": tier,
                              "cx": (x0 + x1) / 2 - ax, "cy": (y0 + y1) / 2 - ay, "hx": (x1 - x0) / 2,
                              "hy": (y1 - y0) / 2, "floor": b["floor_z"] - az, "panels": part})
    return units


def report(proj, host, pl, log=print):
    pr = collections.defaultdict(collections.Counter)
    for q in pl["panels"]:
        pr[q["room"]][q["kind"]] += 1
    us = sorted(len(u["panels"]) for u in pl["units"])
    b = pl.get("budget") or budget_for(proj, host)
    log("look-alike %s on %s, palette %s: %d pieces (landmarks %d, walls %d, pillars %d, props %d) in %d rooms / %d units"
        % (proj["map"], host, pl["palette"], len(pl["panels"]), sum(c["landmark"] for c in pr.values()),
           sum(c["wall"] for c in pr.values()), sum(c["pillar"] for c in pr.values()), sum(c["prop"] for c in pr.values()),
           len(pr), len(pl["units"])))
    if us:
        log("  per unit: median %d, p90 %d, max %d (live cap = slice %d, entity stop %d)" % (
            us[len(us) // 2], us[int(len(us) * 0.9)], us[-1], b["slice"], ENT_STOP_DEFAULT))
    log("  BUDGET (%s): ~%d free under the %d stop -> look-alike slice %d (bw_look_%s_cap), collision ~%d; wall reserve %d "
        "(bw_look_%s_wallres); wall panels %s (bw_look_%s_walls); collision radius while on %s; landmarks > walls > props"
        % (b["mode"], b["free"], ENT_STOP_DEFAULT, b["slice"], key_of(proj), b["coll_share"], b["wallres"], key_of(proj),
           "ON" if b["walls"] else "OFF", key_of(proj), b["collrad"] or "unchanged"))
    if pl.get("skins"):
        log("  machines re-skinned in place (0 entities): %d" % len(pl["skins"]))
    cov = pl.get("coverage") or []
    if cov:
        got = [c for c in cov if c["bo7"]]
        log("  LANDMARKS COVERED %d of %d:" % (len(got), len(cov)))
        for c in cov:
            log("   %s [%d %s] %-46s %-12s -> %s%s" % ("+" if c["bo7"] else "-", c["rank"], RANK_NAMES.get(c["rank"], ""),
                                                   c["label"][:46], c["where"][:12], c["bo7"] or "NONE",
                                                   ("  (" + c["how"] + ")") if c["bo7"] else ("  (" + c["why"] + ")")))
    log("  models: " + ", ".join("%s %d" % kv for kv in collections.Counter(q["model"] for q in pl["panels"]).most_common()))
    log("  room   kind(measured)        landm walls pillars props")
    for rid in sorted(pr, key=lambda r: -sum(pr[r].values())):
        mk = pl["room_kind_measured"].get(rid)
        log("  %-12s %-6s %-14s %5d %5d %5d %5d" % (rid, pl["room_kind"].get(rid, "?"), "(%s %.0f%%)" % (mk[0], 100 * mk[1]) if mk else "",
                                                     pr[rid]["landmark"], pr[rid]["wall"], pr[rid]["pillar"], pr[rid]["prop"]))
    return pr


# ------------------------------------------------------------------------------------------------ GSC + pack
def _tsub(t, old, new, n=1):
    if t.count(old) != n:
        raise SystemExit("visible_walls GSC template changed (%r found %d times) - update lookalike.py" % (old[:70], t.count(old)))
    return t.replace(old, new)


TAKEOVER = r'''
// 11-30: the look-alike shows its OWN versions of the collision pack's stand-in props, so it deletes that pack's copies
// (matched by position; machine models stay) and tells it so with dvar geo_imp_@KEY@_props 0 (a future import template
// can skip spawning them). While on it also sets the collision stream radius geo_imp_@KEY@_radius to
// bw_look_@KEY@_collrad (@COLLRAD@; 0 = leave it); off restores @CRAD0@ and props 1.
// Dvar bw_look_@KEY@_takeprops 1 (0 = leave the import props alone)
bwl_@KEY@_takeover()
{
    level.bwl_@KEY@_tk = level.bwl_@KEY@_tk + 1;
    if (level.bwl_@KEY@_tk % 5 != 1)
    {
        return;
    }
    level.bwl_@KEY@_cr = getdvarint(@"bw_look_@KEY@_collrad", @COLLRAD@);
    if (level.bwl_@KEY@_cr >= 128 && getdvar(@"geo_imp_@KEY@_radius", "") != "" + level.bwl_@KEY@_cr)
    {
        setdvar(@"geo_imp_@KEY@_radius", "" + level.bwl_@KEY@_cr);
        level.bwl_@KEY@_tkon = int("1");
        bwl_@KEY@_log("collrad", "collision stream radius set to " + level.bwl_@KEY@_cr);
    }
    if (getdvarint(@"bw_look_@KEY@_takeprops", 1) != 1)
    {
        return;
    }
    if (getdvar(@"geo_imp_@KEY@_props", "") != "0")
    {
        setdvar(@"geo_imp_@KEY@_props", "0");
        level.bwl_@KEY@_tkon = int("1");
    }
    if (!isdefined(level.gp_imp_@KEY@_ip_props) || !isdefined(level.bwl_@KEY@_takers))
    {
        return;
    }
    if (!isdefined(level.bwl_@KEY@_tkw) || !isdefined(level.bwl_@KEY@_tkb) || distance(level.bwl_@KEY@_tkb, level.bwl_@KEY@_base) > 1)
    {
        level.bwl_@KEY@_tkw = [];
        level.bwl_@KEY@_tkb = level.bwl_@KEY@_base;
        for (level.bwl_@KEY@_ti = int("0"); level.bwl_@KEY@_ti < level.bwl_@KEY@_takers.size; level.bwl_@KEY@_ti++)
        {
            level.bwl_@KEY@_tf = strtok(level.bwl_@KEY@_takers[level.bwl_@KEY@_ti], "|");
            level.bwl_@KEY@_dx = float(level.bwl_@KEY@_tf[int("0")]);
            level.bwl_@KEY@_dy = float(level.bwl_@KEY@_tf[1]);
            level.bwl_@KEY@_dz = float("0");
            bwl_@KEY@_world();
            level.bwl_@KEY@_tkw[level.bwl_@KEY@_tkw.size] = level.bwl_@KEY@_w;
        }
    }
    level.bwl_@KEY@_ipl = level.gp_imp_@KEY@_ip_props;
    level.bwl_@KEY@_tn = int("0");
    for (level.bwl_@KEY@_ti = int("0"); level.bwl_@KEY@_ti < level.bwl_@KEY@_ipl.size; level.bwl_@KEY@_ti++)
    {
        level.bwl_@KEY@_te = level.bwl_@KEY@_ipl[level.bwl_@KEY@_ti];
        if (!isdefined(level.bwl_@KEY@_te))
        {
            continue;
        }
        for (level.bwl_@KEY@_tj = int("0"); level.bwl_@KEY@_tj < level.bwl_@KEY@_tkw.size; level.bwl_@KEY@_tj++)
        {
            if (distance2d(level.bwl_@KEY@_te.origin, level.bwl_@KEY@_tkw[level.bwl_@KEY@_tj]) < 12)
            {
                level.bwl_@KEY@_te delete();
                level.bwl_@KEY@_tn = level.bwl_@KEY@_tn + 1;
                break;
            }
        }
        if (level.bwl_@KEY@_ti % 16 == 15)
        {
            wait 0.05;
        }
    }
    if (level.bwl_@KEY@_tn > int("0"))
    {
        level.bwl_@KEY@_taken = level.bwl_@KEY@_taken + level.bwl_@KEY@_tn;
        bwl_@KEY@_log("takeover", "" + level.bwl_@KEY@_tn + " import stand-in props removed (" + level.bwl_@KEY@_taken + " in all); the look-alike shows its own");
    }
}

// 11-30: level.bwl_@KEY@_rg for unit level.bwl_@KEY@_ui = 1 when its room's collision is LOADED (or the collision pack
// is not running / follow is off / the room is not one of its rooms), 0 when not loaded: units stream with the rooms.
bwl_@KEY@_roomgate()
{
    level.bwl_@KEY@_rg = int("1");
    if (getdvarint(@"bw_look_@KEY@_follow", 1) != 1 || !isdefined(level.gp_imp_@KEY@_rooms) || !isdefined(level.gp_imp_@KEY@_spawned))
    {
        return;
    }
    if (!isdefined(level.bwl_@KEY@_uri) || !isdefined(level.bwl_@KEY@_urn) || level.bwl_@KEY@_urn != level.gp_imp_@KEY@_rooms.size)
    {
        bwl_@KEY@_roomidx();
    }
    level.bwl_@KEY@_rx = level.bwl_@KEY@_uri[level.bwl_@KEY@_ui];
    if (!isdefined(level.bwl_@KEY@_rx) || level.bwl_@KEY@_rx < int("0"))
    {
        return;
    }
    if (!isdefined(level.gp_imp_@KEY@_spawned[level.bwl_@KEY@_rx]) || level.gp_imp_@KEY@_spawned[level.bwl_@KEY@_rx] == int("0"))
    {
        level.bwl_@KEY@_rg = int("0");
    }
}

// unit -> index of the collision room of the same name (-1 none); made once per collision room list
bwl_@KEY@_roomidx()
{
    level.bwl_@KEY@_urn = level.gp_imp_@KEY@_rooms.size;
    level.bwl_@KEY@_rnm = [];
    for (level.bwl_@KEY@_qi = int("0"); level.bwl_@KEY@_qi < level.gp_imp_@KEY@_rooms.size; level.bwl_@KEY@_qi++)
    {
        level.bwl_@KEY@_qf = strtok(level.gp_imp_@KEY@_rooms[level.bwl_@KEY@_qi], "|");
        level.bwl_@KEY@_rnm[level.bwl_@KEY@_rnm.size] = level.bwl_@KEY@_qf[int("0")];
    }
    level.bwl_@KEY@_uri = [];
    level.bwl_@KEY@_qn = int("0");
    for (level.bwl_@KEY@_qi = int("0"); level.bwl_@KEY@_qi < level.bwl_@KEY@_units.size; level.bwl_@KEY@_qi++)
    {
        level.bwl_@KEY@_qf = strtok(level.bwl_@KEY@_units[level.bwl_@KEY@_qi], "|");
        level.bwl_@KEY@_qx = int("-1");
        for (level.bwl_@KEY@_qj = int("0"); level.bwl_@KEY@_qj < level.bwl_@KEY@_rnm.size; level.bwl_@KEY@_qj++)
        {
            if (level.bwl_@KEY@_rnm[level.bwl_@KEY@_qj] == level.bwl_@KEY@_qf[8])
            {
                level.bwl_@KEY@_qx = level.bwl_@KEY@_qj;
                level.bwl_@KEY@_qn = level.bwl_@KEY@_qn + 1;
                break;
            }
        }
        level.bwl_@KEY@_uri[level.bwl_@KEY@_uri.size] = level.bwl_@KEY@_qx;
    }
    bwl_@KEY@_log("follow", "" + level.bwl_@KEY@_qn + " of " + level.bwl_@KEY@_units.size + " units follow a collision room (" + level.bwl_@KEY@_urn + " rooms)");
}

// 11-30: the import pack's working machines (perk / box / Pack-a-Punch) are RE-SKINNED as BO7 machines: no new entity.
// Row: dx|dy|dz|model|yaw|lift|pdx|pdy|scale - matched at (dx, dy) = the use spot (unchanged), the model stands at the
// pulled-back (pdx, pdy) so it never pokes through a wall. Dvars bw_look_@KEY@_machines 1, bw_look_@KEY@_machyaw 0.
bwl_@KEY@_reskin()
{
    if (level.bwl_@KEY@_tk % 5 != 3 || getdvarint(@"bw_look_@KEY@_machines", 1) != 1)
    {
        return;
    }
    if (!isdefined(level.gp_imp_@KEY@_ip_props) || !isdefined(level.bwl_@KEY@_rsk) || level.bwl_@KEY@_rsk.size < 1)
    {
        return;
    }
    level.bwl_@KEY@_ipl = level.gp_imp_@KEY@_ip_props;
    level.bwl_@KEY@_rn2 = int("0");
    for (level.bwl_@KEY@_ri2 = int("0"); level.bwl_@KEY@_ri2 < level.bwl_@KEY@_rsk.size; level.bwl_@KEY@_ri2++)
    {
        level.bwl_@KEY@_rf = strtok(level.bwl_@KEY@_rsk[level.bwl_@KEY@_ri2], "|");
        if (level.bwl_@KEY@_rf.size < 9)
        {
            continue;
        }
        level.bwl_@KEY@_dx = float(level.bwl_@KEY@_rf[int("0")]);
        level.bwl_@KEY@_dy = float(level.bwl_@KEY@_rf[1]);
        level.bwl_@KEY@_dz = float(level.bwl_@KEY@_rf[2]);
        bwl_@KEY@_world();
        level.bwl_@KEY@_rw = level.bwl_@KEY@_w;
        level.bwl_@KEY@_dx = float(level.bwl_@KEY@_rf[6]);
        level.bwl_@KEY@_dy = float(level.bwl_@KEY@_rf[7]);
        bwl_@KEY@_world();
        for (level.bwl_@KEY@_ti = int("0"); level.bwl_@KEY@_ti < level.bwl_@KEY@_ipl.size; level.bwl_@KEY@_ti++)
        {
            level.bwl_@KEY@_te = level.bwl_@KEY@_ipl[level.bwl_@KEY@_ti];
            if (!isdefined(level.bwl_@KEY@_te) || isdefined(level.bwl_@KEY@_te.bwl_rs))
            {
                continue;
            }
            if (distance2d(level.bwl_@KEY@_te.origin, level.bwl_@KEY@_rw) < 16)
            {
                level.bwl_@KEY@_te.bwl_rs = level.bwl_@KEY@_te.origin;
                level.bwl_@KEY@_te.bwl_rm = level.bwl_@KEY@_rf[9];
                level.bwl_@KEY@_te setmodel(level.bwl_@KEY@_rf[3]);
                level.bwl_@KEY@_te setscale(float(level.bwl_@KEY@_rf[8]));
                level.bwl_@KEY@_te.origin = (level.bwl_@KEY@_w[int("0")], level.bwl_@KEY@_w[1], level.bwl_@KEY@_te.origin[2] + float(level.bwl_@KEY@_rf[5]));
                level.bwl_@KEY@_te.angles = (float("0"), float(level.bwl_@KEY@_rf[4]) + level.bwl_@KEY@_ry + float(getdvar(@"bw_look_@KEY@_machyaw", "0")), float("0"));
                level.bwl_@KEY@_rn2 = level.bwl_@KEY@_rn2 + 1;
                break;
            }
        }
    }
    if (level.bwl_@KEY@_rn2 > int("0"))
    {
        level.bwl_@KEY@_tkon = int("1");
        level.bwl_@KEY@_rskn = level.bwl_@KEY@_rskn + level.bwl_@KEY@_rn2;
        bwl_@KEY@_log("machines", "" + level.bwl_@KEY@_rn2 + " machine stand-ins re-skinned as BO7 machines (" + level.bwl_@KEY@_rskn + " in all; use spots unchanged, no new entities)");
    }
}

// look-alike off: re-skinned machines get their import model, place and size back
bwl_@KEY@_unskin()
{
    if (!isdefined(level.gp_imp_@KEY@_ip_props))
    {
        return;
    }
    level.bwl_@KEY@_ipl = level.gp_imp_@KEY@_ip_props;
    for (level.bwl_@KEY@_ti = int("0"); level.bwl_@KEY@_ti < level.bwl_@KEY@_ipl.size; level.bwl_@KEY@_ti++)
    {
        level.bwl_@KEY@_te = level.bwl_@KEY@_ipl[level.bwl_@KEY@_ti];
        if (!isdefined(level.bwl_@KEY@_te) || !isdefined(level.bwl_@KEY@_te.bwl_rs))
        {
            continue;
        }
        level.bwl_@KEY@_te setmodel(level.bwl_@KEY@_te.bwl_rm);
        level.bwl_@KEY@_te setscale(float("1"));
        level.bwl_@KEY@_te.origin = level.bwl_@KEY@_te.bwl_rs;
        level.bwl_@KEY@_te.bwl_rs = undefined;
    }
    level.bwl_@KEY@_rskn = int("0");
}

bwl_@KEY@_restore()
{
    bwl_@KEY@_unskin();
    if (!isdefined(level.bwl_@KEY@_tkon) || level.bwl_@KEY@_tkon != 1)
    {
        return;
    }
    level.bwl_@KEY@_tkon = int("0");
    setdvar(@"geo_imp_@KEY@_props", "1");
    if (getdvarint(@"bw_look_@KEY@_collrad", @COLLRAD@) >= 128)
    {
        setdvar(@"geo_imp_@KEY@_radius", "@CRAD0@");
    }
    bwl_@KEY@_log("takeover", "look-alike off: collision radius @CRAD0@ and import props flag 1 restored (the props it removed come back when the import pack restarts)");
}
'''


def template():
    t = VW.GSC_TEMPLATE
    for a, b in (("geo_vis_cfg", "geo_look_cfg"), ("geo_vis_", "geo_look_"), ("bw_vis_", "bw_look_"), ("bwv_", "bwl_"),
                 ("zm_blackwing_visual_", "zm_blackwing_lookalike_"), ('"vis_@KEY@', '"look_@KEY@'),
                 ("tools/visible_walls.py", "tools/lookalike.py (loader from tools/visible_walls.py)"),
                 ("// VISIBLE WALLS for", "// LOOK-ALIKE (BO7 parts) for"), ('"vis @KEY@', '"look @KEY@'),
                 ("BO7 stand-in props (palette", "BO7 kitbash pieces - walls, pillars, props - (palette")):
        t = t.replace(a, b)
    K = "level.bwl_@KEY@_"
    t = _tsub(t, 'getdvarint(@"bw_look_@KEY@_entstop", 700);', 'getdvarint(@"bw_look_@KEY@_entstop", %d);' % ENT_STOP_DEFAULT)
    t = _tsub(t, K + "stop = 700;", K + "stop = %d;" % ENT_STOP_DEFAULT)
    t = _tsub(t, K + "stop + 60", K + "stop + 40", 2)
    t = _tsub(t, "//   bw_look_@KEY@_entstop 700  no builds when the map would pass this many entities; above entstop + 60 the",
              "//   bw_look_@KEY@_entstop %d  no builds when the map would pass this many entities; above entstop + 40 the" % ENT_STOP_DEFAULT)
    t = _tsub(t, "//   bw_look_@KEY@_cap 120      most visible props live",
              "//   bw_look_@KEY@_cap 120      most visible props live\n"
              "//   bw_look_@KEY@_proprad %d   prop units (tier 1) stream only this close; walls / pillars (tier 0) always first\n"
              "//   bw_look_@KEY@_collrad %d   collision stream radius while on (0 = leave it)\n"
              "//   bw_look_@KEY@_takeprops 1  the import pack's stand-in props are replaced by the look-alike's" % (PROP_RADIUS, COLL_RADIUS))
    t = _tsub(t, """    if (gettime() - level.bwl_@KEY@_lastact < 1500)
    {
        return;
    }""", """    level.bwl_@KEY@_prad = getdvarint(@"bw_look_@KEY@_proprad", %d);
    if (level.bwl_@KEY@_prad < int("0") || level.bwl_@KEY@_prad > level.bwl_@KEY@_rad)
    {
        level.bwl_@KEY@_prad = level.bwl_@KEY@_rad;
    }
    if (gettime() - level.bwl_@KEY@_lastact < 1500)
    {
        return;
    }""" % PROP_RADIUS)
    t = _tsub(t, """        if (level.bwl_@KEY@_near <= level.bwl_@KEY@_rad && level.bwl_@KEY@_near < level.bwl_@KEY@_bestd)
        {
            level.bwl_@KEY@_best = level.bwl_@KEY@_ui;
            level.bwl_@KEY@_bestd = level.bwl_@KEY@_near;
        }""", """        // landmarks (tier 2) first, then walls / pillars (tier 0), then props (tier 1, only within proprad). A unit
        // whose room's collision is not loaded waits (bw_look_@KEY@_follow 1).
        if (level.bwl_@KEY@_rg == int("0"))
        {
            continue;
        }
        level.bwl_@KEY@_lim = level.bwl_@KEY@_rad;
        level.bwl_@KEY@_sc = level.bwl_@KEY@_near;
        if (level.bwl_@KEY@_tier == 1)
        {
            level.bwl_@KEY@_lim = level.bwl_@KEY@_prad;
            level.bwl_@KEY@_sc = level.bwl_@KEY@_near + 100000;
        }
        else if (level.bwl_@KEY@_tier == 2)
        {
            level.bwl_@KEY@_sc = level.bwl_@KEY@_near - 100000;
        }
        else if (getdvarint(@"bw_look_@KEY@_walls", @WALLS@) != 1)
        {
            continue;
        }
        if (level.bwl_@KEY@_near <= level.bwl_@KEY@_lim && level.bwl_@KEY@_sc < level.bwl_@KEY@_bestd)
        {
            level.bwl_@KEY@_best = level.bwl_@KEY@_ui;
            level.bwl_@KEY@_bestd = level.bwl_@KEY@_sc;
        }""")
    # 11-30: tier + room gate per unit (right after its distance), tracking of live units by tier / unloaded rooms
    t = _tsub(t, """        bwl_@KEY@_rect_near(float(level.bwl_@KEY@_uf[1]), float(level.bwl_@KEY@_uf[2]), float(level.bwl_@KEY@_uf[6]), float(level.bwl_@KEY@_uf[7]));
        if (level.bwl_@KEY@_live[level.bwl_@KEY@_ui] != int("0"))""",
              """        bwl_@KEY@_rect_near(float(level.bwl_@KEY@_uf[1]), float(level.bwl_@KEY@_uf[2]), float(level.bwl_@KEY@_uf[6]), float(level.bwl_@KEY@_uf[7]));
        level.bwl_@KEY@_tier = int("0");
        if (level.bwl_@KEY@_uf.size > 9)
        {
            level.bwl_@KEY@_tier = int(level.bwl_@KEY@_uf[9]);
        }
        bwl_@KEY@_roomgate();
        if (level.bwl_@KEY@_live[level.bwl_@KEY@_ui] != int("0"))""")
    t = _tsub(t, """            level.bwl_@KEY@_held = gettime() - level.bwl_@KEY@_tload[level.bwl_@KEY@_ui];""",
              """            level.bwl_@KEY@_held = gettime() - level.bwl_@KEY@_tload[level.bwl_@KEY@_ui];
            if (level.bwl_@KEY@_held >= 3000 && (level.bwl_@KEY@_rg == int("0") || (level.bwl_@KEY@_tier == int("0") && getdvarint(@"bw_look_@KEY@_walls", @WALLS@) != 1)))
            {
                level.bwl_@KEY@_unl = level.bwl_@KEY@_ui;
            }
            if (level.bwl_@KEY@_tier == 1 && level.bwl_@KEY@_near > level.bwl_@KEY@_clutd)
            {
                level.bwl_@KEY@_clut = level.bwl_@KEY@_ui;
                level.bwl_@KEY@_clutd = level.bwl_@KEY@_near;
            }
            if (level.bwl_@KEY@_tier == 2)
            {
                level.bwl_@KEY@_nlm = level.bwl_@KEY@_nlm + int(level.bwl_@KEY@_uf[5]);
                if (level.bwl_@KEY@_near > level.bwl_@KEY@_lmkeep && level.bwl_@KEY@_near > level.bwl_@KEY@_lmud)
                {
                    level.bwl_@KEY@_lmu = level.bwl_@KEY@_ui;
                    level.bwl_@KEY@_lmud = level.bwl_@KEY@_near;
                }
            }
            if (level.bwl_@KEY@_tier == int("0") && level.bwl_@KEY@_near > level.bwl_@KEY@_walld)
            {
                level.bwl_@KEY@_wallu = level.bwl_@KEY@_ui;
                level.bwl_@KEY@_walld = level.bwl_@KEY@_near;
            }""")
    t = _tsub(t, """    level.bwl_@KEY@_anyd = int("-1");""", """    level.bwl_@KEY@_anyd = int("-1");
    level.bwl_@KEY@_unl = int("-1");
    level.bwl_@KEY@_clut = int("-1");
    level.bwl_@KEY@_clutd = int("-1");
    level.bwl_@KEY@_wallu = int("-1");
    level.bwl_@KEY@_walld = int("-1");
    level.bwl_@KEY@_nlm = int("0");
    level.bwl_@KEY@_lmu = int("-1");
    level.bwl_@KEY@_lmud = int("-1");
    level.bwl_@KEY@_lmkeep = getdvarint(@"bw_look_@KEY@_lmkeep", @LMKEEP@);
    level.bwl_@KEY@_lmres = getdvarint(@"bw_look_@KEY@_lmres", @LMRES@);""")
    # a unit whose room's collision streamed out (or walls switched off) goes before anything else is built
    t = _tsub(t, """    // 1. a unit the players left streams out""", """    if (level.bwl_@KEY@_unl >= int("0"))
    {
        bwl_@KEY@_evict(level.bwl_@KEY@_unl, "its room's collision streamed out (or walls off)");
        return;
    }
    // 1. a unit the players left streams out""")
    # budget split: wall reserve under the stop; landmarks evict clutter (then walls), walls evict clutter
    t = _tsub(t, """    if (level.bwl_@KEY@_nlive + level.bwl_@KEY@_need > level.bwl_@KEY@_cap || level.bwl_@KEY@_nents + level.bwl_@KEY@_need + level.bwl_@KEY@_cneed > level.bwl_@KEY@_stop)
    {""", """    level.bwl_@KEY@_wres = getdvarint(@"bw_look_@KEY@_wallres", @WALLRES@);
    if (level.bwl_@KEY@_wres < level.bwl_@KEY@_cneed)
    {
        level.bwl_@KEY@_wres = level.bwl_@KEY@_cneed;
    }
    level.bwl_@KEY@_btier = int("0");
    if (level.bwl_@KEY@_uf.size > 9)
    {
        level.bwl_@KEY@_btier = int(level.bwl_@KEY@_uf[9]);
    }
    if (level.bwl_@KEY@_btier == 2 && level.bwl_@KEY@_nlm + level.bwl_@KEY@_need <= level.bwl_@KEY@_lmres)
    {
        level.bwl_@KEY@_wres = int("0");
    }
    if (level.bwl_@KEY@_nlive + level.bwl_@KEY@_need > level.bwl_@KEY@_cap || level.bwl_@KEY@_nents + level.bwl_@KEY@_need + level.bwl_@KEY@_wres > level.bwl_@KEY@_stop)
    {
        level.bwl_@KEY@_vic = int("-1");
        if (level.bwl_@KEY@_btier == 2 && level.bwl_@KEY@_clut >= int("0"))
        {
            level.bwl_@KEY@_vic = level.bwl_@KEY@_clut;
        }
        else if (level.bwl_@KEY@_btier == 2 && level.bwl_@KEY@_wallu >= int("0"))
        {
            level.bwl_@KEY@_vic = level.bwl_@KEY@_wallu;
        }
        else if (level.bwl_@KEY@_btier == int("0") && level.bwl_@KEY@_clut >= int("0"))
        {
            level.bwl_@KEY@_vic = level.bwl_@KEY@_clut;
        }
        if (level.bwl_@KEY@_vic >= int("0"))
        {
            bwl_@KEY@_evict(level.bwl_@KEY@_vic, "landmarks > walls > props: space for " + level.bwl_@KEY@_uf[int("0")]);
            return;
        }""")
    t = _tsub(t, '" + collision " + level.bwl_@KEY@_cneed + " vs "', '" + wall reserve " + level.bwl_@KEY@_wres + " vs "')
    # slice = live cap
    t = _tsub(t, 'getdvarint(@"bw_look_@KEY@_cap", 120);', 'getdvarint(@"bw_look_@KEY@_cap", @LOOKCAP@);')
    t = _tsub(t, K + "cap = 120;", K + "cap = @LOOKCAP@;", 2)
    t = _tsub(t, "//   bw_look_@KEY@_cap 120      most visible props live",
              "//   bw_look_@KEY@_cap @LOOKCAP@      most look-alike pieces live (the look-alike's SLICE of the entity budget)\n"
              "//   bw_look_@KEY@_wallres @WALLRES@  entities kept free under entstop for the collision layer (walls win)\n"
              "//   bw_look_@KEY@_walls @WALLS@      1 = tier-0 wall panels stream too; landmarks (tier 2) always, props (tier 1) last\n"
              "//   bw_look_@KEY@_follow 1     units only for rooms whose collision is LOADED; freed when it streams out\n"
              "//   bw_look_@KEY@_machines 1   re-skin the import pack's perk / box / Pack-a-Punch stand-ins as BO7 machines\n"
              "//   bw_look_@KEY@_machyaw 0    extra yaw for the re-skinned machines (if they face the wrong way)")
    # rows may carry a 7th field: uniform scale (door fills, narrowed interactables)
    t = _tsub(t, """    level.bwl_@KEY@_m setmodel(level.bwl_@KEY@_f[int("0")]);""", """    level.bwl_@KEY@_m setmodel(level.bwl_@KEY@_f[int("0")]);
    if (level.bwl_@KEY@_f.size > 6)
    {
        level.bwl_@KEY@_m setscale(float(level.bwl_@KEY@_f[6]));
    }""")
    t = _tsub(t, """        bwl_@KEY@_doors();
        bwl_@KEY@_stream();""", """        bwl_@KEY@_doors();
        bwl_@KEY@_takeover();
        bwl_@KEY@_stream();""")
    t = _tsub(t, """            level.bwl_@KEY@_anchored = int("0");
            level.bwl_@KEY@_state = "off";""", """            level.bwl_@KEY@_anchored = int("0");
            bwl_@KEY@_restore();
            level.bwl_@KEY@_state = "off";""")
    t = _tsub(t, """    level.bwl_@KEY@_ok = int("1");""", """    level.bwl_@KEY@_ok = int("1");
    level.bwl_@KEY@_tk = int("0");
    level.bwl_@KEY@_taken = int("0");
    if (!isdefined(level.bwl_@KEY@_tkon))
    {
        level.bwl_@KEY@_tkon = int("0");
    }
    level.bwl_@KEY@_takers = bwl_@KEY@_takerows();""")
    t = _tsub(t, '", evictions " + level.bwl_@KEY@_evicts', '", import props replaced " + level.bwl_@KEY@_taken + ", evictions " + level.bwl_@KEY@_evicts')
    t = _tsub(t, """        bwl_@KEY@_takeover();""", """        bwl_@KEY@_takeover();
        bwl_@KEY@_reskin();""")
    t = _tsub(t, '", import props replaced " + level.bwl_@KEY@_taken', '", machines re-skinned " + level.bwl_@KEY@_rskn + ", import props replaced " + level.bwl_@KEY@_taken')
    t = _tsub(t, """    level.bwl_@KEY@_takers = bwl_@KEY@_takerows();""", """    level.bwl_@KEY@_takers = bwl_@KEY@_takerows();
    level.bwl_@KEY@_rsk = bwl_@KEY@_reskinrows();
    if (!isdefined(level.bwl_@KEY@_rskn))
    {
        level.bwl_@KEY@_rskn = int("0");
    }""")
    t = _tsub(t, """        if (level.bwl_@KEY@_far >= int("0"))
        {
            level.bwl_@KEY@_any = level.bwl_@KEY@_far;
        }
        bwl_@KEY@_evict(level.bwl_@KEY@_any, "yield: a collision room needs " + level.bwl_@KEY@_cneed + ", " + level.bwl_@KEY@_cfree + " free under its work cap");
        level.bwl_@KEY@_cool = gettime() + 20000;
        return;""", """        // 11-30 first run: only clutter, then wall panels, then landmarks FAR from every player (beyond lmkeep) and
        // above the landmark slice (lmres) yield; landmarks in / next to a player's room are kept
        level.bwl_@KEY@_yields = level.bwl_@KEY@_yields - 1;
        level.bwl_@KEY@_vic = int("-1");
        if (level.bwl_@KEY@_clut >= int("0"))
        {
            level.bwl_@KEY@_vic = level.bwl_@KEY@_clut;
        }
        else if (level.bwl_@KEY@_wallu >= int("0"))
        {
            level.bwl_@KEY@_vic = level.bwl_@KEY@_wallu;
        }
        else if (level.bwl_@KEY@_lmu >= int("0") && level.bwl_@KEY@_nlm > level.bwl_@KEY@_lmres)
        {
            level.bwl_@KEY@_vic = level.bwl_@KEY@_lmu;
        }
        if (level.bwl_@KEY@_vic >= int("0"))
        {
            level.bwl_@KEY@_yields = level.bwl_@KEY@_yields + 1;
            level.bwl_@KEY@_yf = strtok(level.bwl_@KEY@_units[level.bwl_@KEY@_vic], "|");
            bwl_@KEY@_log("yield", "yielded: " + level.bwl_@KEY@_yf[int("0")] + " for a collision room needing " + level.bwl_@KEY@_cneed + " (" + level.bwl_@KEY@_cfree + " free); landmarks live " + level.bwl_@KEY@_nlm);
            bwl_@KEY@_evict(level.bwl_@KEY@_vic, "yielded: a collision room needs " + level.bwl_@KEY@_cneed + ", " + level.bwl_@KEY@_cfree + " free under its work cap");
            level.bwl_@KEY@_cool = gettime() + 20000;
            return;
        }
        bwl_@KEY@_log("keep", "landmark kept: a collision room needs " + level.bwl_@KEY@_cneed + ", " + level.bwl_@KEY@_cfree + " free; landmarks live " + level.bwl_@KEY@_nlm + " (slice " + level.bwl_@KEY@_lmres + ", near players within " + level.bwl_@KEY@_lmkeep + " protected)");""")
    t = _tsub(t, """        bwl_@KEY@_evict(level.bwl_@KEY@_any, "pressure: map entities """, """        if (level.bwl_@KEY@_clut >= int("0"))
        {
            level.bwl_@KEY@_any = level.bwl_@KEY@_clut;
        }
        else if (level.bwl_@KEY@_wallu >= int("0"))
        {
            level.bwl_@KEY@_any = level.bwl_@KEY@_wallu;
        }
        else if (level.bwl_@KEY@_lmu >= int("0"))
        {
            level.bwl_@KEY@_any = level.bwl_@KEY@_lmu;
        }
        bwl_@KEY@_evict(level.bwl_@KEY@_any, "pressure: map entities """)
    t = _tsub(t, "//   bw_look_@KEY@_follow 1", "//   bw_look_@KEY@_lmres @LMRES@     landmark slice: collision never takes it (landmark builds inside it skip wallres)\n"
              "//   bw_look_@KEY@_lmkeep @LMKEEP@   landmarks this close to a player (their room + neighbours) never yield\n"
              "//   bw_look_@KEY@_follow 1")
    return t + TAKEOVER


def takers(proj):
    """the import pack's stand-in props (offsets from the BO3 anchor): the look-alike replaces them"""
    a3 = proj["anchor_bo3"]
    return ["%s|%s" % (VW.fmt(p["pos"][0] - a3[0]), VW.fmt(p["pos"][1] - a3[1]))
            for p in proj.get("props", []) if p.get("bo7_model")] if TAKE_PROPS else []


def gz(v):
    """a GSC int default: Kronos has no literal 0"""
    return str(int(v)) if int(v) else 'int("0")'


def gen_gsc(proj, host, pl):
    """visible_walls.gen_gsc with a 10th unit field (tier: 0 walls / pillars, 1 props) and the taker rows"""
    key = key_of(proj)
    ax, ay, az = pl["anchor_bo3"]
    rows, units = [], []
    for u in pl["units"]:
        first = len(rows)
        for p in u["panels"]:
            x, y, z = p["pos"]
            rows.append("%s|%s|%s|%s|%s|%s" % (p["model"], VW.fmt(x - ax), VW.fmt(y - ay), VW.fmt(z - az),
                                               VW.fmt(p["yaw"]), p["door"] or "-")
                        + ("|%.3f" % p["scale"] if abs(p.get("scale", 1.0) - 1.0) > 0.001 else ""))
        units.append("%s|%s|%s|%s|%d|%d|%s|%s|%s|%d" % (u["name"], VW.fmt(u["cx"]), VW.fmt(u["cy"]), VW.fmt(u["floor"]),
                                                       first, len(u["panels"]), VW.fmt(u["hx"]), VW.fmt(u["hy"]), u["room"],
                                                       u.get("tier", 0)))
    fns, appends = [], []
    n = VW.ROWS_PER_FN
    for i in range(0, len(rows), n):
        body = "\n".join('    r[r.size] = "%s";' % r for r in rows[i:i + n])
        fns.append("bwl_%s_rows_%d()\n{\n    r = [];\n%s\n    return r;\n}\n" % (key, i // n + 1, body))
        appends.append("    bwl_%s_append(bwl_%s_rows_%d());" % (key, key, i // n + 1))
    for i in range(0, len(units), n):
        body = "\n".join('    r[r.size] = "%s";' % r for r in units[i:i + n])
        fns.append("bwl_%s_unitrows_%d()\n{\n    r = [];\n%s\n    return r;\n}\n" % (key, i // n + 1, body))
        appends.append("    bwl_%s_append_units(bwl_%s_unitrows_%d());" % (key, key, i // n + 1))
    tk = takers(proj)
    fns.append("bwl_%s_takerows()\n{\n    r = [];\n%s\n    return r;\n}\n" % (
        key, "\n".join('    r[r.size] = "%s";' % r for r in tk)))
    fns.append("bwl_%s_reskinrows()\n{\n    r = [];\n%s\n    return r;\n}\n" % (
        key, "\n".join('    r[r.size] = "%s";' % r for r in pl.get("skins", []))))
    b = pl.get("budget") or budget_for(proj, host)
    a7 = proj["anchor_bo7"]
    crad = int(proj.get("budget", {}).get("radius", 600) or 600)
    rep_ = {"@KEY@": key, "@MAP@": proj["map"], "@TITLE@": proj.get("title", ""), "@HOST@": host,
            "@NPANELS@": str(len(rows)), "@PALETTE@": pl["palette"], "@NUNITS@": str(len(units)),
            "@ANCHOR@": "%g %g %g" % tuple(a7), "@ANCHOR3@": "%g %g %g" % (ax, ay, az), "@APPENDS@": "\n".join(appends),
            "@COLLRAD@": gz(b["collrad"]), "@CRAD0@": str(crad), "@LOOKCAP@": str(b["slice"]),
            "@WALLRES@": gz(b["wallres"]), "@WALLS@": gz(b["walls"]), "@LMRES@": gz(b["lmres"]),
            "@LMKEEP@": gz(b["lmkeep"])}
    g = template()
    for k, v in rep_.items():
        g = g.replace(k, v)
    g = g.replace("Unit: name|cx|cy|floor|first|count|hx|hy|room ", "Unit: name|cx|cy|floor|first|count|hx|hy|room|tier ")
    return g + "\n" + "\n".join(fns)


def plan_json_path(proj):
    return os.path.join(PROTO, "data", "maps", proj["map"] + "_lookalike_plan.json")


def build(proj, host, pal, mod_dir, no_compile, unit_max, log=print, budget=None):
    pl = plan(proj, host, pal, unit_max, log, budget)
    pr = report(proj, host, pl, log)
    gsc = gen_gsc(proj, host, pl)
    z = VW.literal_zero_check(gsc)
    if z:
        raise SystemExit("literal 0 in the generated GSC (%d)" % len(z))
    mod = mod_dir or os.path.join(STAGING, mod_name(proj))
    os.makedirs(os.path.join(mod, "scripts"), exist_ok=True)
    key = key_of(proj)
    gp = os.path.join(mod, "scripts", "zm_blackwing_lookalike_%s.gsc" % key)
    with open(gp, "w", encoding="utf-8", newline="\n") as f:
        f.write(gsc)
    with open(os.path.join(mod, "mod.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"name": "Blackwing Imported Map Look-alike: %s" % proj.get("title", key), "author": "Blackwing Station",
                   "version": "0.1", "type": "script",
                   "description": "Look-alike (BO7 parts), palette %s, for blackwing_import_%s on %s. OFF unless dvar "
                                  "bw_look_%s 1 or kronos/geo_look_cfg/settings.json values.run = 1. Use instead of "
                                  "blackwing_visual_%s, not with it." % (pl["palette"], key, host, key, key)}, f, indent=4)
    with open(plan_json_path(proj), "w", encoding="utf-8") as f:
        json.dump({"project": proj["map"], "host": host, "palette": pl["palette"], "pieces": len(pl["panels"]),
                   "live_cap": LIVE_CAP, "entity_stop": ENT_STOP, "room_kind": pl["room_kind"],
                   "room_kind_measured": pl["room_kind_measured"], "matched_props": pl["matched"],
                   "skipped_props": pl["skipped"], "walls_replaced_by_pillars": pl["walls_replaced_by_pillars"],
                   "per_room": {r: dict(c) for r, c in pr.items()},
                   "units": [{k: v for k, v in u.items() if k != "panels"} | {"count": len(u["panels"])} for u in pl["units"]],
                   "per_model": collections.Counter(q["model"] for q in pl["panels"]),
                   "budget": pl.get("budget"), "landmarks_covered": pl.get("coverage", []),
                   "machine_skins": pl.get("skins", [])}, f, indent=1)
    cov = pl.get("coverage") or []
    if cov:
        os.makedirs(LM_DIR, exist_ok=True)
        cp = os.path.join(LM_DIR, proj["map"] + "_landmarks.txt")
        with open(cp, "w", encoding="utf-8") as f:
            f.write("LANDMARKS COVERED %d of %d - %s on %s (%s budget: slice %d, wall reserve %d, walls %s)\n"
                    % (sum(1 for c in cov if c["bo7"]), len(cov), proj["map"], host, pl["budget"]["mode"],
                       pl["budget"]["slice"], pl["budget"]["wallres"], "on" if pl["budget"]["walls"] else "off"))
            for c in cov:
                f.write("%s [%d %s] %s | %s | BO3 %s | -> %s | %s\n" % ("+" if c["bo7"] else "-", c["rank"],
                        RANK_NAMES.get(c["rank"], ""), c["label"], c["where"], c.get("bo3", ""), c["bo7"] or "NONE",
                        c["how"] if c["bo7"] else c["why"]))
        log("  landmark list %s" % cp)
    preview(proj, host, pl, log)
    log("mod   %s\n  gsc %s (%d bytes)" % (mod, gp, os.path.getsize(gp)))
    ok = True
    if not no_compile:
        ok = VW.geo.compile_check(gp) is not False
    log("BUILD %s" % ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def preview_path(proj):
    return os.path.join(PROTO, "data", "maps", proj["map"] + "_lookalike_preview.png")


def preview(proj, host, pl, log=print):
    """top-down picture of the plan (rooms, wall pieces by model, pillars, props) for the Map Maker option"""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        log("  preview skipped (no Pillow)")
        return None
    rooms = proj["rooms"]
    lvl0 = [r for r in rooms if r.get("level", 0) == 0] or rooms
    x0 = min(r["bounds"]["x0"] for r in lvl0) - 128; x1 = max(r["bounds"]["x1"] for r in lvl0) + 128
    y0 = min(r["bounds"]["y0"] for r in lvl0) - 128; y1 = max(r["bounds"]["y1"] for r in lvl0) + 128
    W = 1100
    s = W / max(x1 - x0, y1 - y0)
    H = int((y1 - y0) * s) + 60
    Wd = int((x1 - x0) * s)
    im = Image.new("RGB", (max(Wd, 600), H), (26, 28, 32))
    d = ImageDraw.Draw(im)

    def tp(x, y):
        return ((x - x0) * s, (y1 - y) * s)
    ids0 = {r["id"] for r in lvl0}
    for r in lvl0:
        b = r["bounds"]
        d.rectangle([tp(b["x0"], b["y1"]), tp(b["x1"], b["y0"])], outline=(70, 74, 82))
    pal = [(214, 160, 90), (120, 170, 220), (160, 200, 120), (220, 120, 120), (190, 150, 220), (200, 200, 120),
           (120, 210, 200), (230, 180, 160)]
    col = {}
    for q in pl["panels"]:
        if q["room"] not in ids0:
            continue
        c = col.setdefault(q["model"], pal[len(col) % len(pal)])
        x, y = q["at"]
        if q["kind"] == "wall":
            hw = q["w"] / 2.0
            dx, dy = math.cos(math.radians(q["yaw"])), math.sin(math.radians(q["yaw"]))
            # the panel runs perpendicular to its normal (yaw points the thin axis or is turned for long-x models)
            if not q.get("long_y", True):
                dx, dy = -dy, dx
            ax_, ay_ = -dy * hw, dx * hw
            d.line([tp(x - ax_, y - ay_), tp(x + ax_, y + ay_)], fill=c, width=3)
        elif q["kind"] == "pillar":
            px, py = tp(x, y)
            d.rectangle([px - 4, py - 4, px + 4, py + 4], fill=c)
        else:
            px, py = tp(x, y)
            d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=c)
    y = H - 52
    d.text((8, y), "LOOK-ALIKE (BO7 parts)  %s on %s  palette %s  level 0 shown  - lines walls, squares pillars, dots props"
           % (proj["map"], host, pl["palette"]), fill=(230, 230, 230))
    xx = 8
    for n, c in list(col.items())[:8]:
        d.rectangle([xx, y + 20, xx + 10, y + 30], fill=c)
        d.text((xx + 14, y + 19), n[:34], fill=(200, 200, 200))
        xx += 14 + 7 * min(34, len(n)) + 16
        if xx > im.size[0] - 120:
            break
    out = preview_path(proj)
    im.save(out)
    log("  preview %s" % out)
    return out



def switch(proj, cmd, log=print):
    stage = os.path.join(STAGING, mod_name(proj))
    live = os.path.join(VW.geo.KRONOS, "mods", mod_name(proj))
    vis = os.path.join(VW.geo.KRONOS, "mods", VW.mod_name(proj))
    sp = os.path.join(VW.geo.KRONOS, "geo_look_cfg", "settings.json")
    key = key_of(proj)
    if cmd in ("on", "off"):
        if cmd == "on":
            if not os.path.isdir(stage):
                log("build the pack first")
                return 1
            if os.path.isdir(vis):
                log("the visible-walls pack %s is installed: switch it off first (visible_walls.py switch ... off)" % vis)
                return 1
            if os.path.isdir(live):
                shutil.rmtree(live)
            shutil.copytree(stage, live)
            log("installed %s (+1 GSC script: Kronos links 64 per match)" % live)
        elif os.path.isdir(live):
            shutil.rmtree(live)
            log("parked: removed %s (staging copy kept)" % live)
        try:
            s = json.load(open(sp, encoding="utf-8"))
        except (OSError, ValueError):
            s = {"dvars": {}, "values": {}, "version": 1}
        s.setdefault("values", {})
        s["values"]["run"] = 1 if cmd == "on" else 0
        s["values"][key + "_run"] = 1 if cmd == "on" else 0
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(s, f, indent=4)
    log("%s look-alike: %s" % (key, "installed in mods" if os.path.isdir(live) else
                               "parked in staging" if os.path.isdir(stage) else "not built"))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "stats", "preview", "switch"])
    ap.add_argument("project")
    ap.add_argument("state", nargs="?", default="status")
    ap.add_argument("--host")
    ap.add_argument("--palette", choices=sorted(PALETTES))
    ap.add_argument("--unit-max", type=int, default=60)
    ap.add_argument("--mod-dir")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--mode", choices=["auto", "standard", "survival"], default="auto",
                    help="budget table (BUDGETS): auto = survival for *farm* / *survival* projects")
    ap.add_argument("--slice", type=int, help="look-alike live cap (default from the mode)")
    ap.add_argument("--wall-reserve", type=int, help="entities kept free for collision rooms (default from the mode)")
    ap.add_argument("--walls", choices=["on", "off"], help="tier-0 wall panels stream by default (dvar bw_look_<key>_walls)")
    a = ap.parse_args()
    proj = json.load(open(a.project, encoding="utf-8"))
    host = a.host or proj["bo7map"]
    if a.cmd == "switch":
        return switch(proj, a.state)
    bud = budget_for(proj, host, a.mode, a.slice, a.wall_reserve, a.walls)
    if a.cmd == "build":
        return build(proj, host, a.palette, a.mod_dir, a.no_compile, a.unit_max, budget=bud)
    pl = plan(proj, host, a.palette, a.unit_max, budget=bud)
    report(proj, host, pl)
    if a.cmd == "preview":
        preview(proj, host, pl)
    return 0


if __name__ == "__main__":
    sys.exit(main())
