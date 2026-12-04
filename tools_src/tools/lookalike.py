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
  lookalike.py score   <project.json>           (12-01 LOOK SCORE per room + map -> data\maps\<map>_look_score.json)
  lookalike.py score-all [bundle.json]          (every project of an import bundle -> data\maps\look_scores.json)
  lookalike.py preview3d <project.json> --room barn   (Blender: BO3 room vs BO7 plan, same camera -> data\maps\previews)
  Module: score(project, log=print) -> dict; score_all(bundle=None, log=print) -> list; preview3d(project, room, log=print) -> paths
12-01: walls are chosen PER SEGMENT from the real BO3 materials along each wall (kind + colour, see seg_walls);
--wall-choice room gives the 11-30 per-room choice.
12-01 (2): panels overlap 4% (no seams); extra ROWS up to the real BO3 wall top, FLOOR tiles where the BO3 room has a
built floor, ROOF only with --roof on - all inside each room's entity budget (fill_rooms); Harvest props follow the farm
theme (PROP_PICKS / THEME_BAN); the score weighs wall AREA against the real wall height and adds floor / roof terms.
  lookalike.py props-sheet <project.json> --room barn   (before / after props contact sheet, theme rules off vs on)
  [--floor on|off] [--roof on|off] on build / stats / score / preview3d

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
import stop_silent_wrong_props as SSW  # noqa: E402
import lookalike_other_maps as LKO  # noqa: E402  (12-01 Muse round 2: Kino / Origins / Naboo / Tantive palettes, landmarks, picks)
import lookalike_coverage as LKC  # noqa: E402  (12-01 Muse: Mustafar + Blackwing landmarks / picks / theme bans)  (12-01 stop-silent-wrong-props: named errors, never a silent generic prop)

PROTO = os.path.dirname(HERE)
STAGING = VW.STAGING
PROP_DIR = VW.PROP_DIR
LIVE_CAP = 120
ENT_STOP = 760
ROOM_PROPS = 20          # most kitbash props per room (biggest first); 11-30 budget: the start room walls + props fit under 760
ROOM_PILLARS = 12
# 11-30 in-game test (Kowakujo): the collision pack's 66 stand-in props + 29 machines + 2 rooms left the map at 765
# entities, so nothing fit under the old 700 stop. Now:
TAKE_PROPS = True        # DEFAULT for take_props (12-01: build/stats/preview --keep-import-props turn it off). True = the look-alike deletes the import pack's stand-in props (machines stay) and shows its own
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
    prof = load_profile(proj)          # 12-01: a project look profile may set its own budget (start rooms: all at once)
    for k, v in ((prof or {}).get("budget") or {}).items():
        if k in b and k != "slice":
            b[k] = v
    if prof and (prof.get("budget") or {}).get("slice") is not None and slice_ is None:
        slice_ = prof["budget"]["slice"]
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
# 12-01 (Muse lookalike_other_maps): Kino / Origins / Naboo / Tantive had no palette (palette_of fell back to mustafar /
# blackwing). Kino + Origins rules are PROPOSED (BO3 zm_theater / zm_tomb features); Naboo + Tantive match real names.
for _p, _v in LKO.PALETTES_ADD.items():
    PALETTES.setdefault(_p, _v)
for _p, _v in LKO.MAP_THEMES_ADD.items():
    PM.MAP_THEMES.setdefault(_p, _v)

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
    """the project's visual bundle; 12-01: a re-fit project (imp_x_lf_v2 ...) without its own bundle uses the bundle of
    the project it was made from (the longest bundle name that starts its map name: imp_harvest_lf for imp_harvest_lf_v2)"""
    try:
        d = VB.default_out(proj, VB.source_mesh(proj))
    except Exception:  # noqa: BLE001
        return None
    if os.path.isfile(os.path.join(d, "manifest.json")):
        return d
    root = os.path.dirname(d)
    # 12-01: a Starting Room cut (make_startroom: import.startroom.from = the source project) uses its source's bundle
    sr_from = ((proj.get("import") or {}).get("startroom") or {}).get("from")
    if sr_from and os.path.isfile(os.path.join(root, sr_from, "manifest.json")):
        return os.path.join(root, sr_from)
    hits = [os.path.dirname(m) for m in glob.glob(os.path.join(root, "*", "manifest.json"))
            if proj["map"].startswith(os.path.basename(os.path.dirname(m)))]
    return max(hits, key=lambda h: len(os.path.basename(h))) if hits else d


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
# 12-01 (Muse lookalike_coverage, picks checked against data\prop_match candidates): Mustafar 9 + Blackwing 10 landmarks
LANDMARKS.update(LKC.merged_landmarks(LANDMARKS))
for _p, _rows in LKO.LANDMARKS_ADD.items():   # 12-01 Muse round 2: Kino 10, Origins 10, Naboo 3, Tantive 5
    LANDMARKS.setdefault(_p, list(_rows))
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
    # 12-01 Harvest (1621 farm): the closest FARM object the host can load (no hay / pumpkin / cart model exists in BO7's
    # loadable sets: grass tufts, vegetables, wicker, wooden tables stand in). First loadable wins.
    "harvest": [(r"haystack", ["ee_foliage_grass_lm_med_01_green", "ee_foliage_grass_short_01_green",
                               "foliage_clutter_berry_needles_large_01", "un_foliage_shrub_lilyturf_large_01"]),
                (r"autumn_hay$|hay_bale|_hay_", ["sat_as_industrial_rice_molding_basket_03", "foliage_clutter_berry_needles_large_01",
                                                 "as_decor_wicker_basket_02"]),
                (r"pumpkin|gourd|squash", ["food_vegetable_cabbage_bunch_rotten_01", "t10_food_fruit_watermelon_01",
                                           "as_decor_wicker_basket_03"]),
                (r"autumn_cart|wagon|wheelbarrow", ["sat_zm_wood_crafting_table", "furniture_medieval_bench_01"]),
                (r"autumn_table", ["sat_zm_wood_crafting_table", "furniture_medieval_bench_01", "as_furniture_low_dining_table"]),
                (r"scarecrow", ["tool_broom_wood_01", "building_support_wood_beam_05"]),
                (r"autumn_corn|cornstalk|wheat", ["un_foliage_shrub_burdock_large_01", "un_foliage_bush_caramina_flowers_medium_01"]),
                (r"sacks?$|sack_|grain", ["decor_decor_wicker_basket_04", "rolled_tarp_resized_01"]),
                (r"woodpile|firewood|log_pile", ["ee_construction_woodstack_01", "decor_int_rustic_wood_beam_broken_01"]),
                (r"barrel", ["decor_barrel_wood_01", "jpn_barrel_wood_01_open", "s4_jpn_barrel_wood_02"]),
                (r"bucket", ["sat_furniture_bucket_farm_wood_01", "ee_decor_sauna_bucket"]),
                (r"basket", ["as_decor_wicker_basket_01", "as_decor_wicker_basket_02", "decor_decor_wicker_basket_04"]),
                (r"crate_wood|box_wood", ["t10_storage_crate_wood_shipping_01_large_squ_01", "t10_storage_chest_wood_01"]),
                (r"stool|bench", ["ee_stool_wood_01", "furniture_medieval_bench_01"]),
                (r"autumn_fence", ["sat_zm_volcano_wall_float_01"])],
}
PROP_PICKS.update(LKC.merged_prop_picks(PROP_PICKS))   # 12-01: Mustafar 7 + Blackwing 12 hand picks (lookalike_coverage)
for _p, _rows in LKO.PROP_PICKS_ADD.items():  # 12-01 Muse round 2: Kino 3, Origins 6, Naboo 6, Tantive 5
    PROP_PICKS.setdefault(_p, list(_rows))
THEMED = True            # 12-01 theme rules on (False = the morning's matching, for before / after sheets)
# 12-01: themes whose auto matches never use these BO7 models while a farm-like candidate exists (Harvest = 1621 farm:
# no military crates, barricades, sandbags, statues, marble, tech). FARM_LIKE = the names that count as farm-like.
THEME_BAN = {"harvest": re.compile(r"military|loot|ammo|killstreak|barricade|barrier|punji|sandbag|statue|lion_dog|marble|"
                                   r"tech|server|electr|commercial|jugg|plastic|modern|inflatable|koi|sushi|cash|money|"
                                   r"crater|fxp|tarped|chest_world|meeting_room|leather|janitor|mop|tablet|chalk|t10_zm|"
                                   r"stone_lantern|bamboo")}
FARM_LIKE = re.compile(r"hay|straw|grass|pumpkin|cabbage|vegetable|fruit|melon|wicker|basket|barrel_wood|wood_01|wooden|"
                       r"bucket_farm|crafting_table|medieval|woodstack|wood_beam|broom|stool_wood|crate_wood|chest_wood|"
                       r"shrub|bush|tarp|rustic|farm")
# 12-01 (lookalike_coverage): Mustafar + Blackwing bans (farm / domestic words; Blackwing also barricade clutter). The
# Harvest ban above is unchanged. THEME_LIKE[theme] = names that count as on-theme for that map (FARM_LIKE for Harvest).
for _t, _rx in LKC.THEME_BAN_ADD.items():
    THEME_BAN.setdefault(_t, _rx)
THEME_LIKE = dict(LKC.THEME_LIKE, harvest=FARM_LIKE)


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
    """targetname -> (mins, maxs) from D:\\zm_bo7_handoff\\<key>\\entities.json (clip_mins / clip_maxs, BO3 frame).

    12-01 stop-silent-wrong-props: a missing or unreadable entities.json
    now RAISES (SSW.HandoffEntitiesError) naming the file and the map
    instead of silently returning {} — callers that can fall back to the
    project door slab (door_fills) catch it, log the named warning and
    use the slab; nothing may treat {} as "no doors". A file that exists
    but lists no clip boxes still returns {} (a true empty)."""
    k = map_key(proj)
    p = os.path.join(HANDOFF, k, "entities.json")
    return SSW.handoff_door_boxes(p, key=k)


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
    try:
        hb = handoff_door_boxes(proj)
    except SSW.HandoffEntitiesError as e:
        # 12-01 stop-silent-wrong-props: the handoff file is missing or
        # unreadable — say so once, loudly, and fall back to the project
        # door slabs (which is what {} used to mean, silently).
        log("  door fills: WARNING %s (using project door slabs)" % e)
        hb = {}
    deb = [p for p in pls if re.search(r"barricade_wall", p["m"])]
    deb_names = debris_targetnames(proj)
    slabs = {w.get("targetname"): w for w in proj.get("walls", []) if w.get("purpose") == "door"}
    pieces, cov = [], []
    for d in proj.get("doors", []):
        w = slabs.get(d["id"])
        room = SSW.door_fill_room(d, w)   # raises DoorOpensMissingError naming the door (no slab room, no opens)
        lvl = rooms.get(room, {}).get("level", 0)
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
                pieces.append({"model": model, "room": room, "level": lvl, "pos": pos,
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
    """the model the import pack spawns for this machine (its staging GSC machine rows), for the un-skin on OFF

    12-01 stop-silent-wrong-props: when the staging GSC has no
    _ip_machrows() rows, or no row near (dx, dy), this RAISES
    SSW.NoMachineRowsError naming the map, the kind and the position
    instead of silently substituting a generic crate / drum. Callers
    that can leave the machine un-skinned (machine_skins) catch it and
    record the named error in coverage; nothing substitutes."""
    if not hasattr(import_machine_model, "_rows"):
        import_machine_model._rows = {}
    key = key_of(proj)
    if key not in import_machine_model._rows:
        import_machine_model._rows[key] = SSW.load_machine_rows(STAGING, key)
    rows, n_files, n_matched = import_machine_model._rows[key]
    return SSW.machine_model_for(rows, kind, dx, dy, key=key, staging_dir=STAGING,
                                 n_files=n_files, n_matched=n_matched)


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
        try:
            orig = import_machine_model(proj, kind, q["pos"][0] - a3[0], q["pos"][1] - a3[1])
        except SSW.NoMachineRowsError as e:
            # 12-01 stop-silent-wrong-props: no staging machine row for
            # this machine — never silently substitute the generic
            # crate / drum. Leave it un-skinned (the import's small
            # marker stays) and record the named error in coverage.
            log("  machine skin skipped: %s" % e)
            cov.append(dict(row, bo7=None, how="none", why=str(e)))
            continue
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
        sil = PM.sil_best(d3, p, swap)        # 12-01: 32x32 coverage silhouettes when both sides have them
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
    total = sum(PM.weights_for(d3, p)[k] * v for k, v in parts.items())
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


def kitbash_props(proj, host, pal, log=print, sprops=None, room_cap=None, src_count=None, take_props=TAKE_PROPS):
    """src_count (12-01, optional Counter): filled with the source props per room that could be matched (score input).
    take_props False (12-01 Muse, --keep-import-props): the import pack's stand-ins stay, so kitbash props within 32 units
    (XY) of one are skipped instead of doubling up."""
    room_cap = ROOM_PROPS if room_cap is None else room_cap
    cat3 = {}
    cp = os.path.join(PROP_DIR, "bo3_catalog_%s.json" % map_key(proj))
    if os.path.isfile(cp):
        cat3 = json.load(open(cp, encoding="utf-8")).get("models", {})
    full7 = {p["name"]: p for p in PM.load_bo7(host)}
    bo7 = [p for p in full7.values() if not PM.MATCH_JUNK.search(p["name"])]
    ok = loadable_set(host)
    bo7 = [p for p in bo7 if p["name"] in ok and not LOOK_JUNK.search(p["name"])]
    if sprops is not None:          # auto-matched GrayWolf props: no body parts, kiosks, Zombies treasure, ship plates
        bo7 = [p for p in bo7 if not GW_MATCH_JUNK.search(p["name"])]
    theme = PALETTES[pal]["theme"]
    skipped = collections.Counter()
    ban = THEME_BAN.get(theme) if THEMED else None
    like = THEME_LIKE.get(theme, FARM_LIKE)
    if ban:                                  # 12-01: never a military / sci-fi / barricade pick on a themed map
        bo7_ok = [p for p in bo7 if not ban.search(p["name"])]
        # 12-01 stop-silent-wrong-props: the ban ALWAYS holds now. Before, when no on-theme candidate survived it the
        # whole ban was dropped without a word and banned props (military crates on the Harvest farm) came back.
        if not any(like.search(p["name"]) for p in bo7_ok):
            log("  props: WARNING theme '%s' on host %s: no on-theme BO7 prop loads; the theme ban still holds, so "
                "some props stay unmatched (see 'skipped') instead of getting a banned stand-in" % (theme, host))
        bo7 = bo7_ok
    by7 = {p["name"]: p for p in bo7}
    hand7 = dict(by7)                        # hand picks may name a model the auto filters drop (still loadable, not junk)
    hand7.update({n: p for n, p in full7.items() if n in ok and n not in by7 and not LOOK_JUNK.search(n)})
    picks = []
    for rx, names in PROP_PICKS.get(pal, []):
        if not (THEMED or pal != "harvest"):
            continue
        banned = [n for n in names if ban and ban.search(n)]
        if banned:   # 12-01: a hand pick the map's own theme bans is a wrong prop: say so, never place it
            log("  props: WARNING hand pick %r names theme-banned model(s) %s for theme '%s': not used"
                % (rx, ", ".join(banned), theme))
            skipped["hand pick theme-banned"] += 1
        picks.append((re.compile(rx), [n for n in names if n in hand7 and n not in banned]))
    have = [p for p in proj.get("props", []) if p.get("bo7_model")]          # spawned by the import pack already
    cache, out = {}, []
    stats_hook = collections.Counter()
    models = {}
    for sp in (source_props(proj, log) if sprops is None else sprops):
        name = sp["bo3_model"]
        if src_count is not None:
            src_count[sp["room"]] += 1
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
        if not take_props and any(math.hypot(h["pos"][0] - sp["pos"][0], h["pos"][1] - sp["pos"][1]) < 32 for h in have):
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
                except Exception as ex:  # noqa: BLE001  (the shared match table is another agent's file: never fatal)
                    hit = None
                    if not stats_hook["table_error"]:   # 12-01: never fatal, but never silent either
                        log("  props: WARNING checked match table failed (%s: %s); auto matching only"
                            % (type(ex).__name__, ex))
                    stats_hook["table_error"] += 1
                if hit and hit["bo7_model"] in by7 and hit.get("fits_scale1", True):
                    hand = [hit["bo7_model"]]
                    stats_hook["table"] += 1
            if hand:                        # hand pick (PROP_PICKS): the right kind of object beats the best shape score
                p = hand7[hand[0]]
                r = score1(d3, tok, p, theme) or {"bo7_model": p["name"], "score": 0.0, "yaw": 0, "aspect": 0.0}
                best = dict(r, p=p, d3=d3, score=max(r["score"], MIN_SCORE))
            farm = None
            for p in ([] if hand else bo7):
                if not 0.6 <= max(size) / max(max(p["size"]), 0.5) <= 1.6:
                    continue
                r = score1(d3, tok, p, theme)
                if r and r["aspect"] >= 0.3 and (best is None or r["score"] > best["score"]):
                    best = dict(r, p=p, d3=d3)
                if ban and r and r["aspect"] >= 0.3 and like.search(p["name"]) and (farm is None or r["score"] > farm["score"]):
                    farm = dict(r, p=p, d3=d3)
            # 12-01: on a themed map an on-theme object beats a slightly better-shaped generic one (per theme now)
            if farm and best and farm is not best and not like.search(best["p"]["name"]) \
                    and farm["score"] >= max(MIN_SCORE, best["score"] - 0.10):
                best = farm
                stats_hook["farm"] += 1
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
        # 12-01: one of every source object first (the barn keeps a pumpkin), then the biggest
        first, seen_src = [], set()
        for q in qs:
            if q["src"] not in seen_src:
                seen_src.add(q["src"]); first.append(q)
        qs = first + [q for q in qs if q not in first]
        kept += qs[:room_cap]
        skipped["over the room cap %d" % room_cap] += max(0, len(qs) - room_cap)
    log("  props: %d kitbash props (%d source models matched, %d from the checked match table); skipped %s"
        % (len(kept), len(models), stats_hook["table"], dict(skipped)))
    return kept, models, skipped


# ------------------------------------------------------------------------------------------------ plan
def plan(proj, host, pal=None, unit_max=60, log=print, budget=None, wall_choice=None, take_props=TAKE_PROPS):
    pal = pal or palette_of(proj)
    P = PALETTES[pal]
    budget = budget or budget_for(proj, host)
    unit_max = max(4, min(unit_max, budget["slice"]))      # a unit never needs more than the whole slice
    ok = loadable_set(host)
    kinds = room_kinds(proj, P["default"], log)
    usable = {k for k, names in P["walls"].items() if any(n in ok for n in names)}
    # 12-01 stop-silent-wrong-props: no loadable palette wall at all used
    # to pick sorted(usable)[0] -> raw IndexError. Fail with the named error.
    default = SSW.require_palette_walls(pal, host, usable, P["walls"], P["default"])

    names = {r["id"]: (r["id"] + " " + r.get("name", "")).lower() for r in proj["rooms"]}

    def kind_for(rid):
        for rx, kk in P.get("room_rules", []):
            if re.search(rx, names.get(rid, "")) and kk in usable:
                return kk
        k = (kinds.get(rid) or (None,))[0]
        return k if k in usable else default
    room_kind = {r["id"]: kind_for(r["id"]) for r in proj["rooms"]}
    forced = {rid for rid in names if any(re.search(rx, names[rid]) and kk in usable for rx, kk in P.get("room_rules", []))}
    walls, segs, seg_choice = seg_walls(proj, host, pal, room_kind, usable, forced, unit_max, log, wall_choice)
    # BO3 landmarks (GrayWolf export): tier 2, before walls and props
    lms, cov, used, pls = landmarks(proj, host, pal, log)
    skins, mcov = machine_skins(proj, host, log)
    cov = mcov + cov
    # doors / debris (rank 6 landmarks): scaled barricades that fill each blocker volume replace the plain door panels
    dfill, dcov = door_fills(proj, host, pls, log)
    cov += dcov
    filled = {q["door"] for q in dfill}
    lms = lms + dfill
    src_count = collections.Counter()
    if pls:
        props, matched, skipped = kitbash_props(proj, host, pal, log, gw_source_props(proj, pls, used, log), budget["props"],
                                                src_count, take_props)
    else:
        props, matched, skipped = kitbash_props(proj, host, pal, log, None, min(ROOM_PROPS, budget["props"]) if budget["mode"] == "survival" else ROOM_PROPS,
                                                src_count, take_props)
    for q in props:
        q.setdefault("rank", 8)
    # 12-01: a prop's collision block (haystack, cart, scarecrow) shows its matched prop, not a stone pillar / wall panels
    props_by = collections.defaultdict(list)
    for q in props:
        props_by[q["room"]].append(q["at"])

    def prop_in(room, x0, y0, x1, y1):
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in props_by.get(room, ()))
    pil, pnames = pillars(proj, host, pal)
    pil_drop = [q for q in pil if prop_in(q["room"], q["box"][0] - 24, q["box"][1] - 24, q["box"][2] + 24, q["box"][3] + 24)]
    pil = [q for q in pil if q not in pil_drop]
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
    pillar_w = collections.Counter()    # segment -> wall width the pillars stand in for (score: still covered)
    block_drop = 0
    for q in walls:                     # the pillar model stands in for the block's own face panels
        hit = any(b["box"][0] - 40 <= q["at"][0] <= b["box"][2] + 40 and b["box"][1] - 40 <= q["at"][1] <= b["box"][3] + 40
                  for b in pil_by.get(q["room"], ()) if b in kept_p)
        c = seg_choice.get(q.get("seg")) or {}
        s = segs.get(q.get("seg")) or {}
        if hit:
            covered += 1
            pillar_w[q.get("seg")] += q["w"]
        elif (not q.get("door") and c.get("from") == "placed model" and s and s["z1"] - s["z0"] <= 128
              and prop_in(q["room"], q["at"][0] - 96, q["at"][1] - 96, q["at"][0] + 96, q["at"][1] + 96)):
            block_drop += 1               # the matched prop stands in (score: the prop counts, the block face not)
            pillar_w[q.get("seg")] += q["w"]
        else:
            w2.append(q)
    w3 = [q for q in w2 if not (q.get("door") and q["door"] in filled)]
    pieces = w3 + kept_p + props + lms
    extra, fill = fill_rooms(proj, host, pal, pieces, budget, segs, seg_choice, log)
    pieces += extra
    prof = load_profile(proj)
    if prof:
        pieces, fill, cov = apply_profile(proj, host, pieces, segs, seg_choice, fill, cov, prof, log, set(pillar_w))
    if pil_drop or block_drop:
        log("  prop collision blocks: %d stone pillars + %d wall panels left out (their matched prop stands there)"
            % (len(pil_drop), block_drop))
    units = make_units(proj, pieces, unit_max)
    cov.sort(key=lambda c: (c["rank"], c["bo7"] is None, c["label"]))
    return {"palette": pal, "take_props": take_props, "units": units, "panels": pieces, "anchor_bo3": proj["anchor_bo3"], "room_kind": room_kind,
            "room_kind_measured": kinds, "pillar_models": pnames, "matched": matched, "skipped": dict(skipped),
            "walls_replaced_by_pillars": covered, "coverage": cov, "skins": skins, "budget": budget,
            "placements": len(pls), "segs": segs, "seg_choice": seg_choice, "pillar_w": dict(pillar_w),
            "src_props": dict(src_count), "room_cap_props": budget["props"] if pls or budget["mode"] == "survival" else ROOM_PROPS,
            "fill": fill, "profile": (prof or {}).get("_path")}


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
    log("  12-01 extras: stacked wall rows %d, floor tiles %d, roof tiles %d (all tier 0, inside each room's budget)"
        % (sum(1 for q in pl["panels"] if q.get("row", 1) > 1), sum(c["floor"] for c in pr.values()),
           sum(c["roof"] for c in pr.values())))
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


def takers(proj, take_props=TAKE_PROPS):
    """the import pack's stand-in props (offsets from the BO3 anchor): the look-alike replaces them"""
    a3 = proj["anchor_bo3"]
    return ["%s|%s" % (VW.fmt(p["pos"][0] - a3[0]), VW.fmt(p["pos"][1] - a3[1]))
            for p in proj.get("props", []) if p.get("bo7_model")] if take_props else []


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
    tk = takers(proj, pl.get("take_props", TAKE_PROPS))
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
    g = startroom_gsc(proj, g, key)
    return g + "\n" + "\n".join(fns)


def startroom_gsc(proj, g, key):
    """12-01: a Starting Room cut (make_startroom, import.startroom) is loaded by the ONE merged start-room loader
    (key imp_startroom, variant = dvar bw_startroom_key). The look-alike links to that loader's level fields / dvars
    instead of its own import pack's, runs only while ITS variant is the match's start room (and then switches itself
    on: bw_look_<key> 0 turns it off), and takes the look profile's stream radii."""
    prof = load_profile(proj) or {}
    for name, dflt in (("radius", 300), ("proprad", 150)):
        s_old = 'getdvarint(@"bw_look_%s_%s", %d)' % (key, name, dflt)
        if prof.get(name) and s_old in g:
            g = g.replace(s_old, 'getdvarint(@"bw_look_%s_%s", %d)' % (key, name, int(prof[name])))
    sr = (proj.get("import") or {}).get("startroom")
    if not sr:
        return g
    link = "startroom"        # make_startroom.GKEY "imp_startroom" -> level.gp_imp_startroom_* / dvars geo_imp_startroom_*
    g = g.replace("gp_imp_%s_" % key, "gp_imp_%s_" % link).replace("geo_imp_%s_" % key, "geo_imp_%s_" % link)
    old = ('    if (level.bwl_%s_want != 1 && level.bwl_%s_file == 1)\n    {\n        level.bwl_%s_want = int("1");\n    }\n'
           % (key, key, key))
    new = old + ('    // Starting Room variant %s: on by itself while it is the start room of this match, off otherwise\n'
                 '    if (getdvar(@"bw_startroom_key", "") == "%s")\n    {\n'
                 '        if (getdvar(@"bw_look_%s", "") != "0")\n        {\n            level.bwl_%s_want = int("1");\n        }\n'
                 '    }\n    else\n    {\n        level.bwl_%s_want = int("0");\n    }\n') % (proj["map"], proj["map"], key, key, key)
    g = _tsub(g, old, new)
    return ("// STARTING ROOM look-alike: variant %s of the merged loader imp_startroom (mod blackwing_startroom)\n"
            % proj["map"]) + g


def plan_json_path(proj):
    return os.path.join(PROTO, "data", "maps", proj["map"] + "_lookalike_plan.json")


def build(proj, host, pal, mod_dir, no_compile, unit_max, log=print, budget=None, take_props=TAKE_PROPS):
    pl = plan(proj, host, pal, unit_max, log, budget, take_props=take_props)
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


# ------------------------------------------------------------------------------------------------ 12-01 per-segment walls
# Each exposed wall SEGMENT (visible_walls' merged face run) gets its own BO7 wall models, chosen from the real BO3
# materials on that stretch of wall (visual bundle room OBJs: wall-facing triangles of the 'world' object within a
# strip along the segment). Kind (wood / stone / metal / rock / fence) comes first, then colour (CIE Lab distance of the
# BO3 texture mean vs the BO7 model's albedo mean), then height fit. Candidates: the palette's wall lists + every thin,
# flat, theme-safe prop the host can load (doors, shutters, panels). Room rules (palisade -> fence) still win.
# Without a visual bundle every segment uses its room's kind list (the old per-room choice).
WALL_CHOICE = "segment"          # "segment" (12-01) or "room" (11-30 behaviour)
SEG_STRIP = 48.0                 # BO3 wall triangles this close to the segment line count for it
AUTO_WALL_JUNK = re.compile(r"portal|clip|test|forcefield|banner|webbed|shield|spawn|warp|doorbuy|trial|cradle|xmodel|"
                            r"scriptable|gate|_proj$|sandbag")    # gates: see-through, never a wall
KIND_NEAR = {("wood", "fence"): 0.6, ("fence", "wood"): 0.6, ("stone", "rock"): 0.6, ("rock", "stone"): 0.6,
             ("stone", "metal"): 0.3, ("metal", "stone"): 0.3}
# local textures, never published. 12-01 Muse review: the old default was a machine-specific AbacusAI session path. It is
# kept only as a fallback when it exists on this PC (Harvest's measured materials use it); BW_EXTRA_TEX_DIRS (";"-separated)
# or --extra-tex-dirs override it, and a CONFIGURED dir that is missing is named once instead of being skipped silently.
_ABACUS_TEX = os.path.join(os.path.expanduser("~"), ".abacusai-bot", "session-home", "harvest-gdt", "applied-harvest-check",
                           "textures")
EXTRA_TEX_DIRS = [p for p in os.environ.get("BW_EXTRA_TEX_DIRS", "").split(";") if p.strip()] or     ([_ABACUS_TEX] if os.path.isdir(_ABACUS_TEX) else [])
_TEX_DIR_WARNED = set()


def extra_tex_dirs(log=print):
    out = []
    for d in EXTRA_TEX_DIRS:
        if os.path.isdir(d):
            out.append(d)
        elif d not in _TEX_DIR_WARNED:
            _TEX_DIR_WARNED.add(d)
            log("lookalike: WARNING extra texture dir does not exist: %s (from BW_EXTRA_TEX_DIRS / --extra-tex-dirs; "
                "ignoring it)" % d)
    return out
_ALLP = {}
_BIDX = {}
_TEXLAB = {}


def all_props():
    if not _ALLP:
        _ALLP.update(json.load(open(os.path.join(PROP_DIR, "bo7_props_all.json"), encoding="utf-8")))
    return _ALLP


def de(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3))) if a and b else None


def mat_kind(mat, cat):
    n = mat.lower()
    for k, rx in KIND_RX:
        if re.search(rx, n):
            return k
    ck = (cat.get(mat) or cat.get(re.sub(r"^mdl_", "", mat)) or {}).get("kind")
    return {"wood": "wood", "stone": "stone", "metal": "metal", "plant": "wood"}.get(ck)


def tex_lab(path):
    if path not in _TEXLAB:
        try:
            from PIL import Image
            im = Image.open(path).convert("RGB").resize((32, 32))
            from PIL import ImageStat
            _TEXLAB[path] = PM.lab(tuple(ImageStat.Stat(im).mean[:3]))
        except Exception:  # noqa: BLE001
            _TEXLAB[path] = None
    return _TEXLAB[path]


def find_texture(mat, dirs):
    base = re.sub(r"^mdl_", "", mat).lower()
    for d in dirs:
        if not os.path.isdir(d):
            continue
        fs = sorted(f for f in os.listdir(d) if f.lower().startswith(base) and re.search(r"\.(png|tif|tga|jpg|dds)$", f, re.I))
        fs.sort(key=lambda f: ("_c." not in f.lower(), len(f)))
        if fs:
            return os.path.join(d, fs[0])
    return None


def bundle_index(proj, log=print):
    """the visual bundle in the PROJECT frame: wall / floor triangles of each room's 'world' object, per 64 cell.
    -> {"dir", "manifest", "cells": {(lvl, ix, iy): [(cx, cy, cz, nx, ny, area, mat)]}, "floor": room -> Counter,
        "wall": room -> Counter, "mats": mat -> {"kind", "lab", "tex"}, "rooms": room -> manifest row} or None"""
    bd = bundle_dir(proj)
    mf = os.path.join(bd, "manifest.json") if bd else None
    if not mf or not os.path.isfile(mf):
        return None
    if bd in _BIDX:
        return _BIDX[bd]
    man = json.load(open(mf, encoding="utf-8"))
    cat = {}
    cp = os.path.join(PROP_DIR, "bo3_catalog_%s.json" % map_key(proj))
    if os.path.isfile(cp):
        cat = json.load(open(cp, encoding="utf-8")).get("materials", {})
    cells = collections.defaultdict(list)
    floor, wall, mtex = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter), {}
    roof = collections.defaultdict(collections.Counter)
    fcells, rcells = collections.defaultdict(set), collections.defaultdict(dict)    # 12-01 floor / roof 64-cells per room
    pfloor = {r["id"]: r["bounds"]["floor_z"] for r in proj["rooms"]}

    def raster(dst, A, B, C, val=None):
        xs, ys = (A[0], B[0], C[0]), (A[1], B[1], C[1])
        # triangle bbox in 64-cells; a cell counts when its centre is inside the triangle (2D)
        for ix in range(int(min(xs) // 64), int(max(xs) // 64) + 1):
            for iy in range(int(min(ys) // 64), int(max(ys) // 64) + 1):
                px, py = ix * 64 + 32, iy * 64 + 32
                d1 = (px - B[0]) * (A[1] - B[1]) - (A[0] - B[0]) * (py - B[1])
                d2 = (px - C[0]) * (B[1] - C[1]) - (B[0] - C[0]) * (py - C[1])
                d3 = (px - A[0]) * (C[1] - A[1]) - (C[0] - A[0]) * (py - A[1])
                if (d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0):
                    continue
                if val is None:
                    dst.add((ix, iy))
                else:
                    dst[(ix, iy)] = min(dst.get((ix, iy), 1e9), val)
    for r in man["rooms"]:
        p = os.path.join(bd, r["mesh"]["file"])
        if not os.path.isfile(p):
            continue
        tr = r.get("transform") or {}
        a3 = tr.get("anchor_bo3") or man.get("anchor_bo3") or proj["anchor_bo3"]
        a7 = tr.get("anchor_bo7") or man.get("anchor_bo7") or proj["anchor_bo7"]
        ya = -math.radians(float(tr.get("yaw", man.get("yaw", 0)) or 0))
        c, s = math.cos(ya), math.sin(ya)
        lvl = r.get("level", 0)
        mtl = os.path.join(bd, r["mesh"].get("mtl", "")) if r["mesh"].get("mtl") else None
        if mtl and os.path.isfile(mtl):
            cur = None
            for line in open(mtl, encoding="utf-8"):
                if line.startswith("newmtl"):
                    cur = line[7:].strip()
                elif line.startswith("map_Kd") and cur:
                    mtex.setdefault(cur, os.path.normpath(os.path.join(os.path.dirname(mtl), line[7:].strip())))
        V, mat, world = [], "", False          # world brushes first; placed models (hay, carts ...) when no brush is there
        for line in open(p, encoding="utf-8"):
            if line.startswith("v "):
                a = line.split()
                x, y, z = float(a[1]) - a7[0], float(a[2]) - a7[1], float(a[3]) - a7[2]
                V.append((x * c - y * s + a3[0], x * s + y * c + a3[1], z + a3[2]))
            elif line.startswith("o "):
                world = line[2:].strip() == "world"
            elif line.startswith("usemtl"):
                mat = line[7:].strip()
            elif line.startswith("f "):
                ids = [int(t.split("/")[0]) - 1 for t in line.split()[1:4]]
                A, B, C = (V[i] for i in ids)
                u = (B[0] - A[0], B[1] - A[1], B[2] - A[2]); v = (C[0] - A[0], C[1] - A[1], C[2] - A[2])
                n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
                ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
                if ln < 1e-6:
                    continue
                ar = ln / 2.0
                nz = n[2] / ln
                cx, cy, cz = (A[0] + B[0] + C[0]) / 3, (A[1] + B[1] + C[1]) / 3, (A[2] + B[2] + C[2]) / 3
                if abs(nz) < 0.5:
                    cells[(lvl, int(cx // 64), int(cy // 64))].append((cx, cy, cz, n[0] / ln, n[1] / ln, ar, mat, world,
                                                                       max(A[2], B[2], C[2])))
                    if world:
                        wall[r["room"]][mat] += ar
                elif abs(nz) > 0.7 and world:
                    fz = pfloor.get(r["room"])
                    if fz is not None and cz > fz + 120:          # 12-01: a roof / ceiling (either side of it)
                        roof[r["room"]][mat] += ar / 2.0
                        raster(rcells[r["room"]], A, B, C, cz)
                    elif nz > 0.7 and (fz is None or cz < fz + 48):
                        floor[r["room"]][mat] += ar
                        raster(fcells[r["room"]], A, B, C)
    mats = {}
    dirs = [os.path.join(bd, "textures")] + extra_tex_dirs()
    for m in set(mtex) | {k for cc in wall.values() for k in cc} | {k for cc in floor.values() for k in cc} | \
            {k for cc in roof.values() for k in cc}:
        ce = cat.get(m) or cat.get(re.sub(r"^mdl_", "", m)) or {}
        tex = mtex.get(m) if mtex.get(m) and os.path.isfile(mtex[m]) else find_texture(m, dirs)
        lab = ce.get("lab") or (tex_lab(tex) if tex else None)
        mats[m] = {"kind": mat_kind(m, cat), "lab": lab, "tex": tex, "rgb": ce.get("rgb")}
    out = {"dir": bd, "manifest": man, "cells": cells, "floor": floor, "wall": wall, "mats": mats,
           "roof": roof, "fcells": fcells, "rcells": rcells, "rooms": {r["room"]: r for r in man["rooms"]}}
    _BIDX[bd] = out
    log("  visual bundle %s: %d rooms, %d wall triangles, %d materials" % (
        bd, len(man["rooms"]), sum(len(v) for v in cells.values()), len(mats)))
    return out


def mix(counter, mats):
    """area-weighted (kind, share, lab, top materials) of a material Counter"""
    ka, la, lw = collections.Counter(), [0.0, 0.0, 0.0], 0.0
    for m, a in counter.items():
        mi = mats.get(m) or {}
        if mi.get("kind"):
            ka[mi["kind"]] += a
        if mi.get("lab"):
            for i in range(3):
                la[i] += mi["lab"][i] * a
            lw += a
    tot = sum(ka.values())
    if not tot and not lw:
        return None
    k, a = ka.most_common(1)[0] if tot else (None, 0.0)       # generic names (zm_outbreak_wall_15): colour only
    return {"kind": k, "share": round(a / tot, 2) if tot else 0.0, "lab": [round(v / lw, 1) for v in la] if lw else None,
            "mats": [m for m, _ in counter.most_common(3)]}


def seg_measure(proj, segs, log=print):
    """segment id -> {kind, share, lab, mats} from the BO3 wall triangles along it"""
    bi = bundle_index(proj, log)
    if not bi:
        return {}, None
    out = {}
    for sid, s in segs.items():
        if s["door"]:
            continue
        ax = s["axis"]                                  # "x": the line is x = const, the run goes along y
        lo, hi = s["s0"] - 8, s["s1"] + 8
        if ax == "x":
            xr, yr = (s["line"] - SEG_STRIP, s["line"] + SEG_STRIP), (lo, hi)
        else:
            xr, yr = (lo, hi), (s["line"] - SEG_STRIP, s["line"] + SEG_STRIP)
        cnt, cntp = collections.Counter(), collections.Counter()
        top, zlim = s["z1"], s["z0"] + WALL_TOP_MAX
        for ix in range(int(xr[0] // 64), int(xr[1] // 64) + 1):
            for iy in range(int(yr[0] // 64), int(yr[1] // 64) + 1):
                for cx, cy, cz, nx, ny, ar, mat, world, zt in bi["cells"].get((s["level"], ix, iy), ()):
                    if not (xr[0] <= cx <= xr[1] and yr[0] <= cy <= yr[1] and s["z0"] - 16 <= cz <= zlim):
                        continue
                    if world and abs(nx if ax == "x" else ny) < 0.7:
                        continue
                    if world and ar >= 64:       # 12-01: the real wall's top (the collision band can be lower)
                        top = max(top, min(zt, zlim))
                    if cz > s["z1"] + 16:
                        continue
                    (cnt if world else cntp)[mat] += ar
        m = mix(cnt, bi["mats"])
        if not m:                        # a prop's collision block (haystack, cart, fence): the model's own materials
            m = mix(cntp, bi["mats"])
            if m:
                m["from"] = "placed model"
                top = s["z1"]
        if m:
            m["top"] = round(top, 1)
            out[sid] = m
    return out, bi


def wall_pool(host, pal):
    """name -> {name, kinds, kind, lab, w, h, auto}: the palette's wall models + thin flat theme-safe host props"""
    ok, allp = loadable_set(host), all_props()
    P = PALETTES[pal]
    pool = {}

    def mk(n):
        d = allp[n]
        return {"name": n, "kinds": set(), "kind": d.get("kind"), "lab": d.get("lab"), "w": max(d["size"][:2]),
                "h": d["size"][2], "auto": False}
    for kind, names in P["walls"].items():
        for n in names:
            if n in ok and n in allp:
                pool.setdefault(n, mk(n))["kinds"].add(kind)
    try:
        cat = PM.load_bo7(host)
    except Exception:  # noqa: BLE001
        cat = []
    for p in cat:
        n = p["name"]
        if n in pool or n not in ok or n not in allp:
            continue
        x, y, z = p["size"]
        w, t = max(x, y), min(x, y)
        if not (w >= 60 and 72 <= z <= 260 and t <= 0.25 * w):
            continue
        if AUTO_WALL_JUNK.search(n) or LOOK_JUNK.search(n) or PM.MATCH_JUNK.search(n):
            continue
        ts = PM.theme_score(p.get("themes", []), P["theme"])
        if ts is None or ts < 0.5:
            continue
        k = p.get("kind")
        if k not in ("wood", "stone", "metal"):
            k = PM.material_kind(n + " " + " ".join(p.get("mats", [])))
        e = mk(n)
        e["kinds"].add(k if k in ("wood", "stone", "metal", "rock", "fence") else "other")
        e["auto"] = True
        pool[n] = e
    return pool


def model_kind(e):
    return sorted(e["kinds"])[0] if len(e["kinds"]) == 1 else ("+".join(sorted(e["kinds"])) if e["kinds"] else e.get("kind"))


def kind_match(kind, e):
    if kind in e["kinds"]:
        return 1.0
    return max([KIND_NEAR.get((kind, k), 0.0) for k in e["kinds"]] + [0.15])


def seg_family(kind, lab, height, pool, lists):
    """-> (family tuple of model names, info). The best-scoring model first, then NARROWER same-kind palette models whose
    colour is no further off than it (+12), then the kind's narrow filler so the segment is still fully tiled."""
    best, bs = None, -1.0
    # visible_walls' tiler only lays models whose height fits the wall (h <= wall + 24, else the lowest one): same rule
    cands = [e for e in pool.values() if e["h"] <= height + 24] or [min(pool.values(), key=lambda e: e["h"])]
    for e in cands:
        km = kind_match(kind, e)
        d = de(lab, e["lab"])
        cs = 0.5 if d is None else max(0.0, 1.0 - d / 50.0)
        fit = min(1.0, e["h"] / max(height, 1.0)) if e["h"] <= height + 24 else 0.4   # taller = more of the wall shown
        wide = min(1.0, e["w"] / 150.0)                 # entity cost: a 72-wide door costs 2-3x the pieces of a 200 panel
        s = 0.42 * km + 0.30 * cs + 0.14 * fit + 0.14 * wide
        if s > bs:
            best, bs = dict(e, km=km, cs=cs), s
    fam = [best["name"]]
    d0 = de(lab, best["lab"])
    for n in lists.get(kind, []):         # fillers only: narrower than the pick (the tiler lays the widest first)
        e = pool.get(n)
        if not e or n in fam or e["w"] >= best["w"] or e["h"] > max(height + 24, best["h"]):
            continue
        d = de(lab, e["lab"])
        if d is None or d0 is None or d <= d0 + 12:
            fam.append(n)
    filler = (lists.get(kind) or [None])[-1]
    if filler and filler not in fam:
        fam.append(filler)
    return tuple(fam), {"primary": best["name"], "primary_kind": model_kind(best), "km": round(best["km"], 2),
                        "cs": round(best["cs"], 2), "de": round(d0, 1) if d0 is not None else None, "auto": best["auto"]}


def seg_walls(proj, host, pal, room_kind, usable, forced, unit_max, log=print, wall_choice=None):
    """-> (wall panels, segs, seg_choice). Every segment's panels come from the visible_walls plan of its family."""
    P = PALETTES[pal]
    ok = loadable_set(host)
    lists = {k: [n for n in P["walls"].get(k, []) if n in ok] for k in usable}
    # 12-01 stop-silent-wrong-props: empty usable used to crash at
    # sorted(lists)[0] with a raw IndexError. Fail with the named error.
    SSW.require_seg_wall_lists(pal, host, lists)
    plans = {}

    def run(fam):
        if fam not in plans:
            pname = "look_%s_%d" % (pal, len(plans))
            VW.PALETTES[pname] = list(fam)
            plans[fam] = VW.plan(proj, host, pname, 1, unit_max, WALL_OVERLAP)
        return plans[fam]
    base = run(tuple(lists[sorted(lists)[0]]))
    segs = base["segs"]
    mode = wall_choice or WALL_CHOICE
    meas, bi = seg_measure(proj, segs, log)            # measured in both modes (the score reads it)
    pool = wall_pool(host, pal) if meas and mode == "segment" else {}
    room_mix = {rid: mix(c, bi["mats"]) for rid, c in bi["wall"].items()} if bi else {}
    choice = {}
    for sid, s in segs.items():
        if s["door"]:
            continue
        rk = room_kind.get(s["room"]) or sorted(lists)[0]
        rk = SSW.require_seg_wall_kind(pal, host, s["room"], proj.get("map", "?"), rk, lists)
        m = meas.get(sid)
        if not m and s["room"] in room_mix and room_mix[s["room"]]:
            m = dict(room_mix[s["room"]], from_room=True)
        if m and s["room"] not in forced and pool:
            kind = m["kind"] if m["kind"] in usable else rk
            fam, info = seg_family(kind, m.get("lab"), s["z1"] - s["z0"], pool, lists)
            choice[sid] = dict(m, use_kind=kind, family=fam, measured=not m.get("from_room"), **info)
        else:
            choice[sid] = {"use_kind": rk, "family": tuple(lists[rk]), "measured": bool(m and not m.get("from_room")),
                           "kind": m["kind"] if m else None, "lab": m.get("lab") if m else None,
                           "mats": m.get("mats") if m else None, "top": m.get("top") if m else None,
                           "from": m.get("from") if m else None,
                           "primary": lists[rk][0], "primary_kind": rk, "km": 1.0 if (not m or m["kind"] == rk) else
                           KIND_NEAR.get((m["kind"], rk), 0.15), "cs": None, "forced": s["room"] in forced}
    walls = [dict(q, kind="wall", long_y=base["models"][q["model"]]["long_y"]) for q in base["panels"] if q["door"]]
    for fam in sorted({c["family"] for c in choice.values()}):
        pl = run(fam)
        walls += [dict(q, kind="wall", long_y=pl["models"][q["model"]]["long_y"]) for q in pl["panels"]
                  if not q["door"] and choice.get(q["seg"], {}).get("family") == fam]
    nm = sum(1 for c in choice.values() if c.get("measured"))
    prim = collections.Counter(c["primary"] for c in choice.values())
    log("  walls per segment (%s): %d segments, %d measured from the BO3 materials, %d model families; primaries %s"
        % (mode, len(choice), nm, len(plans), ", ".join("%s %d" % kv for kv in prim.most_common(8))))
    return walls, segs, choice


# ------------------------------------------------------------------------------------------------ 12-01 (2) rows, floor, roof
# The tiler lays ONE row of panels at the collision band's height; BO3 walls are often taller (the Harvest barn: collision
# 264, real wall 384, barn door 193). fill_rooms stacks extra rows up to the REAL wall top (visual bundle, capped at the
# room ceiling), lays a floor where the BO3 room has a built floor (wood / stone / metal planks, not terrain) and,
# only with ROOF_ON, a roof. Everything is budgeted per room (big rooms: per 1024 chunk): a room stops taking extras
# at ROOM_FILL x the live cap (bw_look_<key>_cap), order row 2 > floor > row 3 > roof. Extras are tier 0 (wall dvar).
WALL_OVERLAP = 0.04      # panels overlap their neighbour by 4% of the width (no light seams between barn doors)
WALL_TOP_MAX = 448.0     # the real wall top is looked for up to this far above the collision band's bottom
WALL_ROWS_MAX = 3        # stacked panel rows per wall (row 1 = the tiler's own)
ROW_OVERLAP = 2.0        # stacked rows overlap by this much (no seam)
ROW_MIN_SHOW = 0.25      # a top row that would show less than this share of its height is left out
ROOM_FILL = 0.85         # extras stop once a room / chunk holds this share of the live cap
FILL_CHUNK = 1024.0      # rooms bigger than 1536 are budgeted per 1024 chunk
FLOOR_ON = True
ROOF_ON = False          # a roof costs 20-60 pieces per building and the host sky shows anyway: off unless --roof on
FLOOR_SCALES = (1.0, 1.5, 2.0, 2.5, 3.0)   # uniform setscale steps for floor / roof tiles: the smallest that fits wins
FLOOR_MIN_COV = 0.6      # a floor that would cover less of the BO3 floor than this is left out (patches look worse)
FLOOR_KINDS = ("wood", "stone", "metal")
FLOOR_JUNK = re.compile(r"fxp|fx_|portal|crater|lava|snow|ring|foliage|grass|root|moss|river|terrain|ground|rock|cliff|"
                        r"bush|shrub|tree|burn|splinter|broken|_dmg|_dest|cash|money|food|pizza|chalk")


_TOPFILL = {}


def top_fill(name):
    """share of a model's footprint box that its mesh really covers seen from above (slatted planks ~0.5): the floor /
    roof score counts only what is solid, so gaps between planks are not '100% floor'"""
    if name in _TOPFILL:
        return _TOPFILL[name]
    v = 1.0
    try:
        from PIL import Image, ImageDraw
        d = all_props().get(name) or {}
        ms = PM.meshes_of(d["cast"]) if d.get("cast") and os.path.isfile(d["cast"]) else []
        lo, hi = d["lo"], d["hi"]
        N = 200
        sx, sy = max(hi[0] - lo[0], 1e-3), max(hi[1] - lo[1], 1e-3)
        im = Image.new("L", (N, N), 0)
        dr = ImageDraw.Draw(im)
        n = 0
        for m in ms:
            for t in m["tris"]:
                try:
                    P = [m["pos"][j] for j in t]
                except IndexError:
                    continue
                if min(p[2] for p in P) < lo[2] + 0.6 * (hi[2] - lo[2]):
                    continue              # only the walking surface: beams under the planks sink below the host ground
                dr.polygon([((p[0] - lo[0]) / sx * (N - 1), (p[1] - lo[1]) / sy * (N - 1)) for p in P], fill=255)
                n += 1
        if n:
            v = (N * N - im.histogram()[0]) / float(N * N)
    except Exception:  # noqa: BLE001
        v = 1.0
    _TOPFILL[name] = round(v, 2)
    return _TOPFILL[name]


def built_floor(bi, rid):
    """the BO3 room's floor kind when it is a BUILT floor (wood / stone / metal covering half its floor area), else None"""
    mc = (bi or {}).get("floor", {}).get(rid)
    if not mc:
        return None
    mx = mix(mc, bi["mats"]) or {}
    k = mx.get("kind")
    tot = float(sum(mc.values()) or 1)
    if sum(a for m, a in mc.items() if TERRAIN_RX.search(m.lower())) / tot >= 0.4:
        return None                  # grass / mud / dirt (the catalog calls grass 'plant' = wood: not a plank floor)
    if k in FLOOR_KINDS and sum(a for m, a in mc.items() if (bi["mats"].get(m) or {}).get("kind") == k) / tot >= 0.5:
        return k
    return None


TERRAIN_RX = re.compile(r"grass|crab|weed|moss|leaf|leaves|soil|sand|mud|dirt|ground|terrain|gravel|field|crop|hay|straw")


def floor_pool(host, kind):
    """flat loadable models of a material kind (floor / roof tiles): [{name, sx, sy, sz, lo, hi, lab}] biggest first"""
    ok, allp = loadable_set(host), all_props()
    out = []
    for n in ok:
        d = allp.get(n)
        if not d or FLOOR_JUNK.search(n) or LOOK_JUNK.search(n) or AUTO_WALL_JUNK.search(n):
            continue
        sx, sy, sz = d["size"]
        if sz > 20 or min(sx, sy) < 40 or sx * sy < 5000:
            continue
        k = d.get("kind") if d.get("kind") in FLOOR_KINDS else PM.material_kind(n)
        if k != kind:
            continue
        out.append({"name": n, "sx": sx, "sy": sy, "sz": sz, "lo": d["lo"], "hi": d["hi"], "lab": d.get("lab")})
    return sorted(out, key=lambda m: -m["sx"] * m["sy"])


def tile_cells(fc, b, m, s):
    """tiles of model m at scale s over the 64-cell set fc (room bounds b) -> (tiles [(cx, cy, yaw)], covered cells)"""
    best = None
    for yaw in (0.0, 90.0):
        w, d = (m["sx"], m["sy"]) if yaw == 0.0 else (m["sy"], m["sx"])
        w, d = w * s * 0.98, d * s * 0.98
        ixs = [c[0] for c in fc]; iys = [c[1] for c in fc]
        X0, X1 = max(min(ixs) * 64.0, b["x0"]), min((max(ixs) + 1) * 64.0, b["x1"])
        Y0, Y1 = max(min(iys) * 64.0, b["y0"]), min((max(iys) + 1) * 64.0, b["y1"])
        nx, ny = max(1, int(math.ceil((X1 - X0) / w - 0.15))), max(1, int(math.ceil((Y1 - Y0) / d - 0.15)))
        sx0, sy0 = X0 + ((X1 - X0) - nx * w) / 2.0, Y0 + ((Y1 - Y0) - ny * d) / 2.0
        tiles, cov = [], set()
        for i in range(nx):
            for j in range(ny):
                x0, y0 = sx0 + i * w, sy0 + j * d
                inside = [(ix, iy) for ix in range(int(x0 // 64), int((x0 + w) // 64) + 1)
                          for iy in range(int(y0 // 64), int((y0 + d) // 64) + 1)
                          if x0 <= ix * 64 + 32 <= x0 + w and y0 <= iy * 64 + 32 <= y0 + d]
                hit = [c for c in inside if c in fc]
                if hit and len(hit) >= 0.5 * len(inside):
                    tiles.append((x0 + w / 2.0, y0 + d / 2.0, yaw))
                    cov.update(hit)
        if best is None or (len(cov) / len(fc) - 0.004 * len(tiles)) > (len(best[1]) / len(fc) - 0.004 * len(best[0])):
            best = (tiles, cov)
    return best


def _tile_piece(m, s, cx, cy, yaw, z, rid, lvl, kind, top):
    mx, my = (m["lo"][0] + m["hi"][0]) / 2.0 * s, (m["lo"][1] + m["hi"][1]) / 2.0 * s
    a = math.radians(yaw)
    c, si = math.cos(a), math.sin(a)
    oz = z - (m["hi"][2] if top else m["lo"][2]) * s
    return {"model": m["name"], "room": rid, "level": lvl, "pos": [cx - (mx * c - my * si), cy - (mx * si + my * c), oz],
            "yaw": yaw, "at": [cx, cy], "door": "", "w": max(m["sx"], m["sy"]) * s, "kind": kind, "scale": s,
            "tile": [m["sx"] * s, m["sy"] * s]}


def fill_rooms(proj, host, pal, pieces, budget, segs, choice, log=print):
    """-> (extra pieces, info room -> dict): stacked wall rows, floors, roofs within each room's entity budget"""
    rooms = {r["id"]: r for r in proj["rooms"]}
    allp = all_props()
    info = collections.defaultdict(lambda: collections.defaultdict(int))
    lim = int(ROOM_FILL * budget["slice"])

    def scope(q):
        b = rooms[q["room"]]["bounds"]
        if b["x1"] - b["x0"] <= 1536 and b["y1"] - b["y0"] <= 1536:
            return (q["room"],)
        return (q["room"], int(q["at"][0] // FILL_CHUNK), int(q["at"][1] // FILL_CHUNK))
    cnt = collections.Counter(scope(q) for q in pieces)
    extra = []
    bi = bundle_index(proj, lambda *a: None)
    # ---- stacked rows (candidates; placed in priority order below)
    rows = {2: [], 3: []}
    for q in pieces:
        if q["kind"] != "wall" or q.get("door") or q.get("seg") not in segs:
            continue
        s = segs[q["seg"]]
        c = choice.get(q["seg"]) or {}
        if c.get("from") == "placed model":
            continue
        ceil = rooms[s["room"]]["bounds"].get("ceiling_z")
        top = c.get("top") or s["z1"]
        if ceil and ceil > s["z0"] + 64:
            top = min(top, ceil)
        need = top - s["z0"]
        h = (allp.get(q["model"]) or {"size": [0, 0, 96]})["size"][2] * q.get("scale", 1.0)
        info[s["room"]]["wall_top"] = max(info[s["room"]]["wall_top"], int(top))
        for k in range(1, WALL_ROWS_MAX):
            zoff = k * (h - ROW_OVERLAP)
            if need - zoff < ROW_MIN_SHOW * h:
                break
            rows[k + 1].append((-s["length"], q["seg"], dict(q, pos=[q["pos"][0], q["pos"][1], q["pos"][2] + zoff],
                                                            row=k + 1, zoff=zoff)))

    def add_rows(lst, tag):
        for _l, _sid, e in sorted(lst, key=lambda t: (t[0], t[1])):
            sc = scope(e)
            if cnt[sc] < lim:
                cnt[sc] += 1
                extra.append(e)
                info[e["room"]][tag] += 1
            else:
                info[e["room"]][tag + "_over_budget"] += 1

    def surface(rid, which):
        """floor / roof tiles for one room within the budget -> pieces or None (info says why)"""
        rm = rooms[rid]
        b = rm["bounds"]
        I = info[rid]
        src = bi["fcells"].get(rid) if which == "floor" else bi["rcells"].get(rid)
        if not src:
            return None
        fc = {c for c in src if b["x0"] <= c[0] * 64 + 32 <= b["x1"] and b["y0"] <= c[1] * 64 + 32 <= b["y1"]}
        if len(fc) < 4:
            return None
        mc = (bi["floor"] if which == "floor" else bi["roof"]).get(rid, collections.Counter())
        mx = mix(mc, bi["mats"]) or {}
        kind = mx.get("kind")
        I[which + "_bo3"] = (mx.get("mats") or ["?"])[0]
        if which == "floor" and not built_floor(bi, rid):
            I["floor_note"] = "BO3 floor is %s (terrain): host ground stays" % (
                kind if kind not in FLOOR_KINDS else "mostly %s" % I["floor_bo3"])
            return None
        I[which + "_cells"] = len(fc)
        pool = floor_pool(host, kind) if kind in FLOOR_KINDS else []
        note = ""
        if not pool and which == "roof":
            pool = floor_pool(host, info[rid].get("floor_kind") or "wood")
            note = "no flat %s model on %s: %s stands in" % (kind, host, "wood planks")
        if not pool:
            I[which + "_note"] = "no loadable flat %s model on %s" % (kind or "floor / roof", host)
            return None
        lab = mx.get("lab")
        m = min(pool, key=lambda e: (de(lab, e["lab"]) if de(lab, e["lab"]) is not None else 50) - e["sx"] * e["sy"] / 2000.0)
        z = b["floor_z"] + 1.0 if which == "floor" else sorted(src[c] for c in fc)[len(fc) // 2] - 1.0
        best_need = None
        for s in FLOOR_SCALES:
            tiles, cov = tile_cells(fc, b, m, s)
            share = len(cov) / float(len(fc))
            ps = [_tile_piece(m, s, cx, cy, yw, z, rid, rm.get("level", 0), which, which == "floor") for cx, cy, yw in tiles]
            need = collections.Counter(scope(p) for p in ps)
            best_need = (len(ps), s, round(share, 2))
            if share >= FLOOR_MIN_COV and all(cnt[k] + v <= lim for k, v in need.items()):
                tf = top_fill(m["name"])
                I.update({which + "_model": m["name"], which + "_scale": s, which + "_pieces": len(ps),
                          which + "_cov": round(share * tf, 2), which + "_tiled": round(share, 2),
                          which + "_solid": tf, which + "_kind": kind})
                if tf < 0.8:
                    note = (note + "; " if note else "") + "%s is slatted: %d%% solid seen from above, host ground shows " \
                        "between the planks" % (m["name"], 100 * tf)
                if note:
                    I[which + "_note"] = note
                return ps, need
        I[which + "_need"] = best_need[0]
        I[which + "_note"] = ("%s needs %d pieces of %s at scale %.1f (%d%% of the BO3 %s); room budget left %d of %d"
                              % (which, best_need[0], m["name"], best_need[1], 100 * best_need[2], which,
                                 max(0, lim - max(cnt[k] for k in {scope({"room": rid, "at": [cx, cy]}) for cx, cy, _ in tiles} or [(rid,)])), lim))
        I[which + "_model_try"] = m["name"]
        return None

    def add_surface(which, place):
        for rid in sorted(rooms):
            got = surface(rid, which) if bi else None
            if got and place:
                ps, need = got
                for k, v in need.items():
                    cnt[k] += v
                extra.extend(ps)
            elif got:
                info[rid][which + "_need"] = info[rid].pop(which + "_pieces")
                info[rid].pop(which + "_model", None)
                info[rid][which + "_note"] = "%s OFF (--roof on): would cost %d pieces at scale %.1f" % (
                    which, info[rid][which + "_need"], info[rid].pop(which + "_scale"))
                info[rid].pop(which + "_cov", None)
    if not budget["walls"]:
        log("  rows / floor / roof: none (tier-0 wall pieces OFF in the %s budget)" % budget["mode"])
        return [], {}
    add_rows(rows[2], "row2")
    if FLOOR_ON:
        add_surface("floor", True)
    add_rows(rows[3], "row3")
    add_surface("roof", ROOF_ON)
    tot = collections.Counter(e["kind"] if e["kind"] != "wall" else "row%d" % e["row"] for e in extra)
    log("  12-01 fill (room budget %d = %.0f%% of the live cap %d): +%d pieces (%s); floors in %d rooms, roofs %s"
        % (lim, 100 * ROOM_FILL, budget["slice"], len(extra), ", ".join("%s %d" % kv for kv in sorted(tot.items())) or "-",
           len({e["room"] for e in extra if e["kind"] == "floor"}), "ON" if ROOF_ON else "OFF"))
    return extra, {r: dict(v) for r, v in info.items()}


# ------------------------------------------------------------------------------------------------ 12-01 LOOK PROFILE
# A per-project control file data\lookalike\<project map>_profile.json (made for the Starting Room cuts, usable by any
# project) for maps where the HOST scenery must be hidden (owner 12-01: host grass + fog show through; BO7 world
# scenery cannot be removed): every wall line one row of SCALED panels up to the full wall height (no stacked rows, no
# gaps), every room floor covered with flat pieces (not only BO3 built floors), hand-placed landmarks, props capped
# (walls and floors first), and the budget / stream radius of a room that is all loaded at once. Keys (all optional):
#   budget       {"slice": 180, "wallres": 0, "lmres": 0, "collrad": 0, "props": 8}   (budget_for overrides)
#   radius       look-alike stream radius default (dvar bw_look_<key>_radius; template default 300)
#   proprad      prop stream radius default (bw_look_<key>_proprad; 150)
#   walls        {"scale": true, "min_h": 256, "max_h": 320, "max_scale": 3.0, "models": [...], "overlap": 0.04,
#                 "min_seg_h": 160, "tol": 64, "gap": 128, "extend": 0, "skip_boxes": [[x0, y0, x1, y1]]}   colinear segments merge into runs (wall_runs); per run
#                 the model that reaches the height with the least overhang / fewest panels
#                 12-01 round 2 OPEN PLATFORM: "rail_boxes": [[x0, y0, x1, y1]] runs whose middle lies in a box become a low
#                 edge RAIL ("rail_h" visible height, default 48; "rail_models" default the wall models; "rail_scale" 3): one wide
#                 panel row sunk into the floor so only rail_h shows (BO3 open landing-pad edge; collision unchanged)
#   floor        {"cover": "rooms", "model": name, "scales": [..], "lift": 1, "rooms": {room id: model | null}}
#   manual       [{"label", "model", "at": [x, y], "z": floor z (default the room floor), "yaw", "scale", "sink": units
#                  pushed under the floor, "rank": 1, "room": room id}]   (BO3 frame, like the project; "room" = the
#                  unit a piece OUTSIDE every room streams with - 12-01 round B backdrop: cliffs, ridges, towers)
#   props_max    most kitbash props in all (best match first); pillars: false drops the block pillars
PROFILE_DIR = os.path.join(PROTO, "data", "lookalike")


def load_profile(proj):
    """-> the project's look profile dict or None (cached per file)"""
    if not isinstance(proj, dict) or not proj.get("map"):
        return None
    cache = load_profile.__dict__.setdefault("_c", {})
    p = os.path.join(PROFILE_DIR, proj["map"] + "_profile.json")
    if p not in cache:
        try:
            cache[p] = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None
        except ValueError as e:
            raise SystemExit("look profile %s is not valid JSON: %s" % (p, e))
        if cache[p] is not None:
            cache[p]["_path"] = p
    return cache[p]


def _scaled_at(host, name, cx, cy, zfloor, yaw, s):
    """origin of a model scaled by s whose box centre lands on (cx, cy) and whose bottom is on zfloor"""
    lo, hi = bo7_box(host, name)
    mx, my = (lo[0] + hi[0]) / 2 * s, (lo[1] + hi[1]) / 2 * s
    a = math.radians(yaw)
    c, si = math.cos(a), math.sin(a)
    return [cx - (mx * c - my * si), cy - (mx * si + my * c), zfloor - lo[2] * s]


def wall_runs(segs, skip=(), min_h=160.0, tol=64.0, gap=128.0, boxes=()):
    """12-01: exposed wall segments -> merged RUNS: colinear segments (same axis, lines within tol of each other,
    chained) whose spans touch or leave gaps <= gap become one run (a door slab cut into a comb of 64 faces = one wall
    line). Segments lower than min_h (object blocks: tables, consoles - their props stand there), door segments and
    the ids in skip (pillars / props stand in) and segments whose middle lies in one of boxes ([x0, y0, x1, y1]: a
    profile's hand-marked object blocks) are left out. -> [{axis, line, s0, s1, z0, z1, room, n, length, segs}]"""
    def in_box(s):
        m = (s["s0"] + s["s1"]) / 2.0
        x, y = (m, s["line"]) if s["axis"] == "y" else (s["line"], m)
        return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)
    cand = [(k, s) for k, s in segs.items() if not s["door"] and k not in skip and s["z1"] - s["z0"] >= min_h
            and not in_box(s)]
    par = {k: k for k, _ in cand}

    def find(k):
        while par[k] != k:
            par[k] = par[par[k]]
            k = par[k]
        return k
    for i, (ka, a) in enumerate(cand):
        for kb, b in cand[i + 1:]:
            if a["axis"] != b["axis"] or a.get("level", 0) != b.get("level", 0) or abs(a["line"] - b["line"]) > tol:
                continue
            if max(a["s0"], b["s0"]) - min(a["s1"], b["s1"]) <= gap and abs(a["z0"] - b["z0"]) < 96:
                par[find(ka)] = find(kb)
    groups = collections.defaultdict(list)
    for k, s in cand:
        groups[find(k)].append((k, s))
    runs = []
    for g in groups.values():
        L = sum(s["length"] for _k, s in g)
        main = max(g, key=lambda kv: kv[1]["length"])[1]
        nx = sum(s["n"][0] * s["length"] for _k, s in g)
        ny = sum(s["n"][1] * s["length"] for _k, s in g)
        n = [1 if nx > 0 else -1 if nx < 0 else 0, 1 if ny > 0 else -1 if ny < 0 else 0] if (nx or ny) else main["n"]
        s0, s1 = min(s["s0"] for _k, s in g), max(s["s1"] for _k, s in g)
        runs.append({"axis": main["axis"], "line": sum(s["line"] * s["length"] for _k, s in g) / L, "s0": s0, "s1": s1,
                     "z0": min(s["z0"] for _k, s in g), "z1": max(s["z1"] for _k, s in g), "room": main["room"],
                     "level": main.get("level", 0), "n": n, "length": s1 - s0, "segs": [k for k, _s in g]})
    return runs


def profile_walls(proj, host, pieces, segs, choice, prof, log=print, skip=()):
    """every exposed wall line (merged runs) -> one row of uniformly scaled panels reaching the full wall height,
    overlapping a little (no seams), replacing the tiler's rows; facing learned from the tiler's own panels.
    -> (new pieces, info)"""
    W = prof.get("walls") or {}
    ok = loadable_set(host)
    models = [n for n in W.get("models", ["door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"]) if n in ok]
    if not models:
        log("  profile walls: no loadable wall model on %s - tiler walls kept" % host)
        return pieces, {}
    dims = {}
    for n in models:
        lo, hi = bo7_box(host, n)
        dims[n] = (max(hi[0] - lo[0], hi[1] - lo[1]), hi[2] - lo[2])
    # facing: yaw = atan2(normal) + offset, the offset per model learned from the tiler's panels (visible_walls knows
    # which side of each model is its face)
    offs = collections.defaultdict(collections.Counter)
    for q in pieces:
        s = segs.get(q.get("seg"))
        if q["kind"] == "wall" and s and q["model"] in dims:
            offs[q["model"]][round((q["yaw"] - math.degrees(math.atan2(s["n"][1], s["n"][0]))) % 360.0)] += 1
    off = {n: (offs[n].most_common(1)[0][0] if offs[n] else 90.0) for n in dims}
    runs = wall_runs(segs, skip, float(W.get("min_seg_h", 160)), float(W.get("tol", 64)), float(W.get("gap", 128)),
                     W.get("skip_boxes") or ())
    used = {k for r in runs for k in r["segs"]}
    keep = [q for q in pieces if not (q["kind"] == "wall" and q.get("seg") in segs and not segs[q["seg"]]["door"])]
    out, info = [], {"runs": len(runs), "segments": len(used), "panels": 0, "length": 0.0, "facing_offset": off,
                     "left_out": len([k for k, s in segs.items() if not s["door"] and k not in used])}
    ov = float(W.get("overlap", 0.04))
    ext = float(W.get("extend", 0.0))      # runs grow this much at both ends: corners close (no see-through slit)
    rail_boxes = W.get("rail_boxes") or ()
    rail_h = float(W.get("rail_h", 48))
    rail_models = [n for n in W.get("rail_models", []) if n in ok] or models
    for n in rail_models:
        if n not in dims:
            lo, hi = bo7_box(host, n)
            dims[n] = (max(hi[0] - lo[0], hi[1] - lo[1]), hi[2] - lo[2])
            off.setdefault(n, 90.0)
    info["rails"] = 0
    for ru in runs:
        ru["s0"] -= ext
        ru["s1"] += ext
        ru["length"] = L = ru["s1"] - ru["s0"]
        if L < float(W.get("skip_short", 24)) + 2 * ext:
            continue
        c = choice.get(ru["segs"][0]) or {}
        top = max(c.get("top") or ru["z1"], ru["z1"], ru["z0"] + float(W.get("min_h", 256)))
        need = min(top - ru["z0"], float(W.get("max_h", 320)))
        mid = (ru["s0"] + ru["s1"]) / 2.0
        mx, my = (mid, ru["line"]) if ru["axis"] == "y" else (ru["line"], mid)
        rail = any(b[0] <= mx <= b[2] and b[1] <= my <= b[3] for b in rail_boxes)
        if rail:
            need = rail_h
        best = None
        for n in (rail_models if rail else models):
            lw, h = dims[n]
            sc = max(1.0, min(float(W.get("max_scale", 3.0)), need / h))
            if rail:                          # rails: a wide panel (rail_scale) sunk, only rail_h shows
                sc = float(W.get("rail_scale", 3.0))
            pw = lw * sc
            k = max(1, int(math.ceil((L - 2 * ext) / (pw * (1 - ov)) - 0.02)))   # extension: no extra panel
            if k * pw < L:                     # the extended run must still be closed
                k += 1
            over = max(0.0, pw - L) if k == 1 else 0.0
            short = max(0.0, need - h * sc)
            cost = over * 2 + short * 4 + k * 20
            if best is None or cost < best[0]:
                best = (cost, n, sc, pw, k)
        _c, n, sc, pw, k = best
        sink = max(0.0, dims[n][1] * sc - rail_h) if rail else 0.0
        if rail:
            info["rails"] += k
        yaw = (math.degrees(math.atan2(ru["n"][1], ru["n"][0])) + off[n]) % 360.0
        step = L / k
        for i in range(k):
            t = ru["s0"] + step * (i + 0.5)
            cx, cy = (t, ru["line"]) if ru["axis"] == "y" else (ru["line"], t)
            rid = ru["room"]
            for r in proj["rooms"]:          # the room the panel stands in / next to (units stream per room)
                b = r["bounds"]
                if b["x0"] - 48 <= cx <= b["x1"] + 48 and b["y0"] - 48 <= cy <= b["y1"] + 48 and r.get("level", 0) == ru["level"]:
                    rid = r["id"]
                    break
            out.append({"model": n, "room": rid, "level": ru["level"],
                        "pos": _scaled_at(host, n, cx, cy, ru["z0"] - sink, yaw, sc), "yaw": yaw, "at": [cx, cy], "door": "",
                        "w": pw, "seg": ru["segs"][0], "run_segs": ru["segs"], "kind": "wall", "long_y": True,
                        "scale": round(sc, 3), "row": 1, **({"rail": True} if rail else {})})
        info["panels"] += k
        info["length"] += L
    log("  profile walls: %d segments merged into %d runs (%.0f in) -> %d scaled panels (%s; %d as low edge rails); "
        "%d low / covered segments left to their props" % (info["segments"], info["runs"], info["length"], info["panels"],
                                                          ", ".join(models), info["rails"], info["left_out"]))
    return keep + out, info


def profile_floor(proj, host, prof, log=print):
    """every room's floor rectangle tiled with flat pieces, top just over the floor -> (pieces, info room -> dict)"""
    F = prof.get("floor") or {}
    if F.get("cover") != "rooms":
        return [], {}
    ok = loadable_set(host)
    allp = all_props()
    scales = tuple(F.get("scales", FLOOR_SCALES))
    pieces, info = [], {}
    for r in proj["rooms"]:
        rid, b = r["id"], r["bounds"]
        name = (F.get("rooms") or {}).get(rid, F.get("model"))
        if not name:
            continue
        d = allp.get(name)
        if name not in ok or not d:
            info[rid] = {"floor_note": "profile floor model %s not loadable on %s" % (name, host)}
            continue
        m = {"name": name, "sx": d["size"][0], "sy": d["size"][1], "sz": d["size"][2], "lo": d["lo"], "hi": d["hi"]}
        fc = {(ix, iy) for ix in range(int(math.floor(b["x0"] / 64.0)), int(math.ceil(b["x1"] / 64.0)))
              for iy in range(int(math.floor(b["y0"] / 64.0)), int(math.ceil(b["y1"] / 64.0)))
              if b["x0"] <= ix * 64 + 32 <= b["x1"] and b["y0"] <= iy * 64 + 32 <= b["y1"]}
        if not fc:
            continue
        best = None
        for s in scales:
            tiles, cov = tile_cells(fc, b, m, s)
            share = len(cov) / float(len(fc))
            key = (share >= 0.97, -len(tiles) if share >= 0.97 else share)
            if best is None or key > best[0]:
                best = (key, s, tiles, share)
        _k, s, tiles, share = best
        ps = [_tile_piece(m, s, cx, cy, yw, b["floor_z"] + float(F.get("lift", 1.0)), rid, r.get("level", 0), "floor", True)
              for cx, cy, yw in tiles]
        pieces += ps
        tf = top_fill(name)
        info[rid] = {"floor_model": name, "floor_scale": s, "floor_pieces": len(ps), "floor_tiled": round(share, 2),
                     "floor_solid": tf, "floor_cov": round(share * tf, 2), "floor_kind": "profile"}
    log("  profile floor: %d pieces over %d rooms" % (len(pieces), len(info)))
    return pieces, info


def profile_manual(proj, host, prof, log=print):
    """hand-placed landmarks of the profile -> (pieces, coverage rows)"""
    ok = loadable_set(host)
    rooms = proj["rooms"]
    out, cov = [], []
    for m in prof.get("manual") or []:
        n = m["model"]
        x, y = m["at"]
        rid = next((r["id"] for r in rooms if r["bounds"]["x0"] - 64 <= x <= r["bounds"]["x1"] + 64
                    and r["bounds"]["y0"] - 64 <= y <= r["bounds"]["y1"] + 64), None)
        if rid is None and m.get("room") in {r["id"] for r in rooms}:
            rid = m["room"]          # 12-01 round B: a far backdrop piece (cliff / ridge / tower) streams with this room
        row = {"rank": int(m.get("rank", 1)), "kind": "manual", "label": m.get("label", n), "where": rid or "-",
               "bo3": "hand-placed (look profile)", "src": [x, y]}
        if n not in ok or rid is None:
            cov.append(dict(row, bo7=None, how="none", why="not loadable on %s" % host if n not in ok else "outside the rooms"))
            continue
        rm = next(r for r in rooms if r["id"] == rid)
        z = float(m.get("z", rm["bounds"]["floor_z"])) - float(m.get("sink", 0.0))
        s = float(m.get("scale", 1.0))
        yaw = float(m.get("yaw", 0.0))
        lo7, hi7 = bo7_box(host, n)
        pc = {"model": n, "room": rid, "level": rm.get("level", 0), "pos": _scaled_at(host, n, x, y, z, yaw, s), "yaw": yaw,
              "at": [x, y], "door": "", "w": max(hi7[0] - lo7[0], hi7[1] - lo7[1]) * s, "kind": "landmark",
              "rank": int(m.get("rank", 1)), "src": m.get("label", n)}
        if abs(s - 1.0) > 0.001:
            pc["scale"] = s
        out.append(pc)
        cov.append(dict(row, bo7=n, how="spawned (tier 2, look profile)", why=""))
    if out:
        log("  profile manual landmarks: %d (%s)" % (len(out), ", ".join(q["src"] for q in out)))
    return out, cov


def apply_profile(proj, host, pieces, segs, choice, fill, cov, prof, log=print, skip=()):
    """-> (pieces, fill, coverage) with the profile's walls / floor / landmarks / prop cap"""
    log("  LOOK PROFILE %s" % prof.get("_path"))
    pieces = [q for q in pieces if not (q["kind"] == "wall" and q.get("row", 1) > 1) and q["kind"] not in ("floor", "roof")]
    if (prof.get("walls") or {}).get("scale"):
        pieces, _wi = profile_walls(proj, host, pieces, segs, choice, prof, log, skip)
    if prof.get("pillars") is False:
        pieces = [q for q in pieces if q["kind"] != "pillar"]
    if prof.get("props_max") is not None:
        # best match first, one per room before any room gets a second (every room keeps its signature prop)
        props = sorted([q for q in pieces if q["kind"] == "prop"], key=lambda q: -q.get("score", 0.0))
        nth = collections.Counter()
        order = []
        for q in props:
            nth[q["room"]] += 1
            order.append((nth[q["room"]], -q.get("score", 0.0), len(order), q))
        props = [o[3] for o in sorted(order, key=lambda o: o[:3])]
        drop = {id(q) for q in props[int(prof["props_max"]):]}
        if drop:
            log("  profile props: %d kept, %d dropped (walls / floors first)" % (len(props) - len(drop), len(drop)))
        pieces = [q for q in pieces if id(q) not in drop]
    fl, finfo = ([], {}) if prof.get("pad") else profile_floor(proj, host, prof, log)
    pieces += fl
    man, mcov = profile_manual(proj, host, prof, log)
    pieces += man
    if prof.get("pad"):                 # 12-01 PAD RAISE: one continuous raised pad (floor + rails + landmarks lifted)
        pieces, finfo = profile_pad(proj, host, prof, pieces, log)
    fill = {r: dict(v) for r, v in (fill or {}).items()}
    for r, v in finfo.items():
        fill.setdefault(r, {}).update(v)
    return pieces, fill, (cov or []) + mcov


# ------------------------------------------------------------------------------------------------ 12-01 PAD RAISE
# Owner 12-01 (Starting Room, Mustafar on Paradox Junction): "where the landing platform" - the profile floor tiles sat
# with their top 1 unit over the LOWEST navmesh sample, so half of them were under the host grass. A profile "pad" key
# makes the BO3 landing pad one raised, continuous slab (still notsolid: BO7 has no new collision / navmesh, players and
# zombies keep walking the host ground, so no ramps are needed; the slab is a look only):
#   pad  {"rects": [[x0, y0, x1, y1], ...]  the pad footprint (BO3 frame), tiled with NO gaps (even overlaps, never
#                                            past the outline; checkerboard +1 so overlaps never z-fight)
#         "model": flat model, "scale": 4.0, "lift": 16  pad top over the HIGHEST host ground under each tile,
#         "ground_fit": 32   most extra height a tile / piece gets to clear the highest ground under it (host navmesh
#                            grid of the geo probe; the GSC snaps a piece to the lowest of 3 navmesh samples at its origin)
#         "rail_edge": 96    rails farther than this from the pad outline are dropped (BO3 under-structure, read as clutter)
#         "lift_kinds": ["prop", "pillar", "landmark", "rail"]  pieces on the pad raised with it (full walls stay)
#         "trim": {"model", "scale", "show": 6, "min_gap": 96}  edge skirt where no rail runs: a panel sunk so it shows
#                            `show` over the pad top (the slab edge from outside)}
PAD_DIRS = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in range(0, 360, 45)]


def pad_ground(proj, host):
    """host navmesh height in the PROJECT frame (BO3 units) from the geo probe grid -> (ground(x, y), snap(x, y)) or
    None. snap = the look-alike GSC's ground snap at a piece origin (lowest of 3 samples within 64 of the highest)."""
    try:
        import map_maker_core as MM
        bg = MM.host_background(host)
    except Exception:  # noqa: BLE001
        return None
    if not bg or not bg.get("zmap") or not proj.get("anchor_bo7"):
        return None
    a3, a7 = proj["anchor_bo3"], proj["anchor_bo7"]
    yr = math.radians(float(proj.get("yaw", 0) or 0))
    c, s = math.cos(yr), math.sin(yr)
    dz = a7[2] - a3[2]
    zm, st, co = bg["zmap"], float(bg["step"]), bg["corner"]

    def g7(X, Y):
        fx, fy = (X - co[0]) / st, (Y - co[1]) / st
        i0, j0 = int(math.floor(fx)), int(math.floor(fy))
        acc = ws = 0.0
        for di in (0, 1):
            for dj in (0, 1):
                z = zm.get((i0 + di, j0 + dj))
                if z is not None:
                    w = (1 - abs(fx - i0 - di)) * (1 - abs(fy - j0 - dj))
                    acc, ws = acc + w * z, ws + w
        if ws > 1e-6:
            return acc / ws
        for r in range(1, 4):
            near = [zm[(i0 + di, j0 + dj)] for di in range(-r, r + 1) for dj in range(-r, r + 1) if (i0 + di, j0 + dj) in zm]
            if near:
                return sorted(near)[len(near) // 2]
        return None

    def to7(x, y):
        ex, ey = x - a3[0], y - a3[1]
        return a7[0] + ex * c - ey * s, a7[1] + ex * s + ey * c

    def ground(x, y):
        z = g7(*to7(x, y))
        return None if z is None else z - dz

    def snap(x, y):
        X, Y = to7(x, y)
        zs = [z for z in (g7(X, Y), g7(X + 48, Y + 48), g7(X - 48, Y - 48)) if z is not None]
        if not zs:
            return None
        hi, lo = max(zs), min(zs)
        return (lo if lo > hi - 64 else hi - 64) - dz
    return ground, snap


def profile_pad(proj, host, prof, pieces, log=print):
    """-> (pieces with the pad floor, lifted rails / landmarks / props and edge trim; info room -> dict)"""
    P = prof["pad"]
    rects = [list(map(float, r)) for r in P["rects"]]
    lift, fitmax = float(P.get("lift", 16)), float(P.get("ground_fit", 32))
    rooms = proj["rooms"]
    gr = pad_ground(proj, host)

    def inpad(x, y, pad=0.0):
        return any(r[0] - pad <= x <= r[2] + pad and r[1] - pad <= y <= r[3] + pad for r in rects)

    def near_outline(x, y, d):
        return inpad(x, y, d) and any(not inpad(x + d * ux, y + d * uy) for ux, uy in PAD_DIRS)

    def room_of(x, y):
        for pad in (0.0, 48.0, 160.0):
            for r in rooms:
                b = r["bounds"]
                if b["x0"] - pad <= x <= b["x1"] + pad and b["y0"] - pad <= y <= b["y1"] + pad:
                    return r
        return min(rooms, key=lambda r: rect_dist_b(r["bounds"], x, y))

    def extra(ox, oy, cx, cy, hx, hy):
        """height a piece with origin (ox, oy) and footprint (cx, cy) +- (hx, hy) needs over its snap ground to clear
        the highest host ground under it (0 without probe data)"""
        if gr is None:
            return 0.0
        sg = gr[1](ox, oy)
        hs = [gr[0](cx + ax * hx, cy + ay * hy) for ax in (-1, -0.5, 0, 0.5, 1) for ay in (-1, -0.5, 0, 0.5, 1)]
        hs = [h for h in hs if h is not None]
        if sg is None or not hs:
            return 0.0
        return max(0.0, min(fitmax, max(hs) - sg))

    info = collections.defaultdict(dict)
    # ---- rails: only the ones on the pad outline (inner BO3 under-structure lines read as clutter)
    edge_d = float(P.get("rail_edge", 96))
    keep, dropped = [], 0
    for q in pieces:
        if q.get("rail") and inpad(q["at"][0], q["at"][1], edge_d) and not near_outline(q["at"][0], q["at"][1], edge_d):
            dropped += 1
            continue
        keep.append(q)
    pieces = keep
    # ---- lift what stands on the pad (full walls stay on the ground: no gap under them)
    kinds = set(P.get("lift_kinds", ["prop", "pillar", "landmark", "rail"]))
    lifted = 0
    for q in pieces:
        k = "rail" if q.get("rail") else q["kind"]
        if k not in kinds or not inpad(q["at"][0], q["at"][1], 48.0):
            continue
        r = max(16.0, float(q.get("w", 64.0)) / 2.0)
        if q.get("rail"):
            e = extra(q["pos"][0], q["pos"][1], q["at"][0], q["at"][1], r if q["yaw"] % 180 > 45 else 24.0,
                      24.0 if q["yaw"] % 180 > 45 else r)
        else:
            e = extra(q["pos"][0], q["pos"][1], q["at"][0], q["at"][1], min(r, 160.0), min(r, 160.0))
        q["pos"] = [q["pos"][0], q["pos"][1], q["pos"][2] + lift + e]
        q["pad_lift"] = round(lift + e, 1)
        lifted += 1
    # ---- the slab: every rect tiled, even spacing, no gaps, nothing past the outline
    ok = loadable_set(host)
    allp = all_props()
    name, s = P.get("model"), float(P.get("scale", 4.0))
    d = allp.get(name)
    floor = []
    if not d or name not in ok:
        log("  PAD: floor model %s not loadable on %s - no slab" % (name, host))
    else:
        m = {"name": name, "sx": d["size"][0], "sy": d["size"][1], "sz": d["size"][2], "lo": d["lo"], "hi": d["hi"]}
        for ri, (x0, y0, x1, y1) in enumerate(rects):
            best = None
            for yaw in (0.0, 90.0):
                w, dd = (m["sx"] * s, m["sy"] * s) if yaw == 0.0 else (m["sy"] * s, m["sx"] * s)
                nx, ny = max(1, int(math.ceil((x1 - x0) / w - 0.001))), max(1, int(math.ceil((y1 - y0) / dd - 0.001)))
                over = max(0.0, w - (x1 - x0)) + max(0.0, dd - (y1 - y0))     # a single tile wider than the rect
                if best is None or (nx * ny, over) < (best[0], best[1]):
                    best = (nx * ny, over, yaw, w, dd, nx, ny)
            _n, _o, yaw, w, dd, nx, ny = best
            for i in range(nx):
                cx = (x0 + x1) / 2.0 if nx == 1 else x0 + w / 2.0 + i * ((x1 - x0) - w) / (nx - 1)
                for j in range(ny):
                    cy = (y0 + y1) / 2.0 if ny == 1 else y0 + dd / 2.0 + j * ((y1 - y0) - dd) / (ny - 1)
                    rm = room_of(cx, cy)
                    q = _tile_piece(m, s, cx, cy, yaw, 0.0, rm["id"], rm.get("level", 0), "floor", True)
                    e = extra(q["pos"][0], q["pos"][1], cx, cy, w / 2.0 * 0.95, dd / 2.0 * 0.95)
                    top = rm["bounds"]["floor_z"] + lift + e + ((i + j + ri) % 2)
                    q["pos"][2] += top
                    q["pad_lift"] = round(top - rm["bounds"]["floor_z"], 1)
                    floor.append(q)
                    info[rm["id"]]["floor_pieces"] = info[rm["id"]].get("floor_pieces", 0) + 1
        for rid in info:
            info[rid].update({"floor_model": name, "floor_scale": s, "floor_tiled": 1.0, "floor_solid": top_fill(name),
                              "floor_cov": round(top_fill(name), 2), "floor_kind": "profile"})
    def tile_top(x, y):
        """highest slab tile top (over its room floor) at an outline spot (24 inward)"""
        best = None
        for q in floor:
            hx, hy = q["tile"][0] / 2.0, q["tile"][1] / 2.0
            if 45 < q["yaw"] % 180 < 135:
                hx, hy = hy, hx
            if abs(q["at"][0] - x) <= hx + 32 and abs(q["at"][1] - y) <= hy + 32:
                best = q["pad_lift"] if best is None else max(best, q["pad_lift"])
        return best
    # ---- lifted pieces never stand lower than the slab tile under them (the tile top took the highest ground)
    for q in pieces:
        if "pad_lift" not in q:
            continue
        tt = tile_top(q["at"][0], q["at"][1])
        if tt is not None and tt > q["pad_lift"]:
            q["pos"] = [q["pos"][0], q["pos"][1], q["pos"][2] + tt - q["pad_lift"]]
            q["pad_lift"] = round(tt, 1)
    # ---- edge trim: outline stretches with no rail get a skirt panel (shows `show` over the pad top)
    trim = []
    T = P.get("trim") or {}
    if T.get("model") in ok:
        tn, ts, show = T["model"], float(T.get("scale", 3.0)), float(T.get("show", 6.0))
        tlo, thi = bo7_box(host, tn)
        tl = max(thi[0] - tlo[0], thi[1] - tlo[1]) * ts
        th = (thi[2] - tlo[2]) * ts
        long_x = (thi[0] - tlo[0]) > (thi[1] - tlo[1])      # the panel runs along its own x at yaw 0
        rails = []                  # every wall / rail panel: (centre, half length, runs along x)
        for q in pieces:
            if q["kind"] != "wall":
                continue
            qlo, qhi = bo7_box(host, q["model"])
            lx = (qhi[0] - qlo[0]) >= (qhi[1] - qlo[1])
            turned = 45 < q["yaw"] % 180 < 135
            rails.append((q["at"], q["w"] / 2.0, lx != turned))

        def railed(x, y, along_x):
            """a wall / rail panel runs along this outline spot (parallel, within 64 across)"""
            for ax, hw, rx in rails:
                if rx != along_x:
                    continue
                da, dc = (abs(ax[0] - x), abs(ax[1] - y)) if along_x else (abs(ax[1] - y), abs(ax[0] - x))
                if da <= hw + 16 and dc <= 64:
                    return True
            return False

        # outline samples per rect edge (a sample on another rect's inside is not outline)
        for x0, y0, x1, y1 in rects:
            for axis, line, a0, a1, nrm in (("x", y0, x0, x1, (0, -1)), ("x", y1, x0, x1, (0, 1)),
                                            ("y", x0, y0, y1, (-1, 0)), ("y", x1, y0, y1, (1, 0))):
                run = []
                t = a0 + 16
                while t < a1:
                    px, py = (t, line) if axis == "x" else (line, t)
                    out = not inpad(px + nrm[0] * 24, py + nrm[1] * 24)
                    run.append((t, out and not railed(px, py, axis == "x")))
                    t += 32
                seg = None
                for t, need in run + [(a1 + 16, False)]:
                    if need and seg is None:
                        seg = t - 16
                    elif not need and seg is not None:
                        L = (t - 16) - seg
                        if L >= float(T.get("min_gap", 96)):
                            k = max(1, int(math.ceil(L / (tl * 0.96))))
                            for i in range(k):
                                tt = seg + L * (i + 0.5) / k
                                cx, cy = (tt, line) if axis == "x" else (line, tt)
                                along_x = axis == "x"
                                yaw = 0.0 if along_x == long_x else 90.0
                                rm = room_of(cx, cy)
                                e = extra(cx, cy, cx, cy, tl / 2.0 if along_x else 24.0, 24.0 if along_x else tl / 2.0)
                                tt_top = tile_top(cx, cy)
                                if tt_top is not None:
                                    e = max(e, tt_top - lift)
                                zb = rm["bounds"]["floor_z"] + lift + e + show - th
                                trim.append({"model": tn, "room": rm["id"], "level": rm.get("level", 0),
                                             "pos": _scaled_at(host, tn, cx, cy, zb, yaw, ts), "yaw": yaw, "at": [cx, cy],
                                             "door": "", "w": tl, "kind": "wall", "scale": ts, "row": 1, "trim": True,
                                             "pad_lift": round(lift + e, 1)})
                        seg = None
    pieces = pieces + floor + trim
    ex = [q["pad_lift"] - lift for q in floor]
    log("  PAD RAISE: %d slab tiles (%s x%g) over %d rects, top = highest host ground + %g (ground fit: extra %s), "
        "%d pieces lifted with it, %d inner rails dropped, %d edge trim panels%s"
        % (len(floor), name, s, len(rects), lift,
           "median %.0f / max %.0f" % (sorted(ex)[len(ex) // 2], max(ex)) if ex else "-", lifted, dropped, len(trim),
           "" if gr else " (NO probe ground grid: flat lift only)"))
    return pieces, dict(info)


def rect_dist_b(b, x, y):
    return math.hypot(max(b["x0"] - x, 0, x - b["x1"]), max(b["y0"] - y, 0, y - b["y1"]))


# ------------------------------------------------------------------------------------------------ 12-01 LOOK SCORE
# 12-01 (2): wall AREA against the REAL wall height (visual bundle), floor and roof coverage terms (rooms whose BO3 room
# has a built floor / a roof only), so a one-row, roofless, floorless room cannot score 85 any more.
SCORE_W = {"walls": 0.28, "material": 0.13, "colour": 0.08, "props": 0.17, "entities": 0.10, "floor": 0.12, "roof": 0.12}
HARD_CAP = 820


def _proj(project):
    if isinstance(project, dict):
        return project
    return json.load(open(project, encoding="utf-8"))


def score_path(proj):
    return os.path.join(PROTO, "data", "maps", proj["map"] + "_look_score.json")


def score(project, log=print, host=None, mode=None, write=True, pl=None):
    """LOOK SCORE per room + per map (0..100): walls covered, wall material + colour match, props, entity cost.
    -> {"map", "host", "score", "rooms": [{room, score, parts, reason, ...}] (lowest first), "budget", "path"}"""
    proj = _proj(project)
    host = host or proj["bo7map"]
    bud = budget_for(proj, host, mode)
    if pl is None:
        quiet = []
        pl = plan(proj, host, None, 60, quiet.append, bud)
    segs, choice = pl.get("segs") or {}, pl.get("seg_choice") or {}
    fillinfo = pl.get("fill") or {}
    bi = bundle_index(proj, lambda *a: None)
    walls_on = bool(bud["walls"])
    seg_w = collections.Counter()
    pieces_room = collections.Counter()
    props_room = collections.defaultdict(list)
    floor_pieces = collections.defaultdict(list)
    allp = all_props()
    seg_a = collections.Counter()          # covered wall AREA (width x model height, capped at the wall's height)
    pool = wall_pool(host, pl["palette"])
    seg_km, seg_cs, seg_mw, seg_kw = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    seg_miss = collections.defaultdict(collections.Counter)
    rooms_b = {r["id"]: r["bounds"] for r in proj["rooms"]}

    def seg_h(sid):
        """the height the BO7 wall should reach: the real BO3 wall top (visual bundle), capped at the room ceiling"""
        s, c = segs[sid], choice.get(sid) or {}
        top = c.get("top") or s["z1"]
        ceil = rooms_b.get(s["room"], {}).get("ceiling_z")
        if ceil and ceil > s["z0"] + 64:
            top = min(top, ceil)
        return max(1.0, max(top, s["z1"]) - s["z0"]) if c.get("from") != "placed model" else max(1.0, s["z1"] - s["z0"])
    for q in pl["panels"]:
        pieces_room[q["room"]] += 1
        if q["kind"] == "wall" and q.get("run_segs"):
            # 12-01 look profile: one scaled panel of a merged run covers parts of several segments
            h = (allp.get(q["model"]) or {"size": [0, 0, 96]})["size"][2] * q.get("scale", 1.0)
            ax_ = 0 if segs[q["seg"]]["axis"] == "y" else 1
            p0, p1 = q["at"][ax_] - q["w"] / 2.0, q["at"][ax_] + q["w"] / 2.0
            for sid in q["run_segs"]:
                s = segs[sid]
                ow = max(0.0, min(p1, s["s1"]) - max(p0, s["s0"]))
                if ow <= 0:
                    continue
                seg_a[sid] += ow * max(0.0, min(h, seg_h(sid)))
                seg_w[sid] += ow
                c = choice.get(sid) or {}
                if (c.get("kind") or c.get("lab")) and not s["door"]:
                    e = pool.get(q["model"]) or {"kinds": {(allp.get(q["model"]) or {}).get("kind")},
                                                 "lab": (allp.get(q["model"]) or {}).get("lab")}
                    km = kind_match(c["kind"], e) if c.get("kind") else None
                    if km is not None:
                        seg_km[sid] += km * ow
                        seg_kw[sid] += ow
                    seg_mw[sid] += ow
                    d = de(c.get("lab"), e.get("lab"))
                    seg_cs[sid] += (0.5 if d is None else max(0.0, 1 - d / 50.0)) * ow
            continue
        if q["kind"] == "wall" and q.get("seg") in segs:
            s = segs[q["seg"]]
            h = (allp.get(q["model"]) or {"size": [0, 0, 96]})["size"][2] * q.get("scale", 1.0)
            seg_a[q["seg"]] += q["w"] * max(0.0, min(h, seg_h(q["seg"]) - q.get("zoff", 0.0)))
            if q.get("row", 1) > 1:
                continue                  # stacked rows add area only (length, material and colour come from row 1)
            seg_w[q["seg"]] += q["w"]
            c = choice.get(q["seg"]) or {}
            if (c.get("kind") or c.get("lab")) and not s["door"]:   # material / colour of what is really placed here
                e = pool.get(q["model"]) or {"kinds": {(allp.get(q["model"]) or {}).get("kind")},
                                             "lab": (allp.get(q["model"]) or {}).get("lab")}
                km = kind_match(c["kind"], e) if c.get("kind") else None
                if km is not None:
                    seg_km[q["seg"]] += km * q["w"]
                    seg_kw[q["seg"]] += q["w"]
                seg_mw[q["seg"]] += q["w"]
                d = de(c.get("lab"), e.get("lab"))
                seg_cs[q["seg"]] += (0.5 if d is None else max(0.0, 1 - d / 50.0)) * q["w"]
                if km is not None and km < 0.9:
                    seg_miss[q["seg"]]["BO3 %s -> BO7 %s" % (c["kind"], q["model"])] += q["w"]
        elif q["kind"] == "prop":
            props_room[q["room"]].append(q.get("score", 0.0))
        if q["kind"] == "floor" or re.search(r"floor|rug|carpet|mat_", q["model"]):
            floor_pieces[q["room"]].append(q["model"])
    for sid, w in (pl.get("pillar_w") or {}).items():
        seg_w[sid] += w
        if sid in segs:
            seg_a[sid] += w * min(seg_h(sid), segs[sid]["z1"] - segs[sid]["z0"])
    R = collections.defaultdict(lambda: {"exp": 0.0, "cov": 0.0, "area": 0.0, "acov": 0.0, "km": 0.0, "cs": 0.0, "mlen": 0.0, "clen": 0.0,
                                         "miss": collections.Counter()})
    for sid, s in segs.items():
        if s["door"]:
            continue
        r = R[s["room"]]
        r["exp"] += s["length"]
        r["cov"] += min(s["length"], seg_w.get(sid, 0.0))
        hh = seg_h(sid)
        r["area"] += s["length"] * hh
        r["acov"] += min(s["length"] * hh, seg_a.get(sid, 0.0))
        if seg_kw.get(sid):
            r["km"] += seg_km[sid] / seg_kw[sid] * s["length"]
            r["mlen"] += s["length"]
            r["miss"].update(seg_miss.get(sid, {}))
        if seg_mw.get(sid):
            r["cs"] += seg_cs[sid] / seg_mw[sid] * s["length"]
            r["clen"] += s["length"]
    slice_ = bud["slice"]
    cap = pl.get("room_cap_props") or ROOM_PROPS
    rows = []
    for rm in proj["rooms"]:
        rid = rm["id"]
        r = R.get(rid)
        parts, why = {}, []
        if r and r["exp"] > 0:
            cv = r["cov"] / r["exp"]
            ca = r["acov"] / r["area"] if r["area"] else cv
            parts["walls"] = (0.25 * cv + 0.75 * ca) if walls_on else 0.0
            if not walls_on:
                why.append("wall panels OFF in the %s budget" % bud["mode"])
            elif parts["walls"] < 0.8:
                why.append("walls %d%% of the length (%d of %d in), %d%% of the area (real wall %d in tall)"
                           % (100 * cv, r["cov"], r["exp"], 100 * ca, r["area"] / r["exp"]))
            if r["mlen"]:
                parts["material"] = r["km"] / r["mlen"]
                if parts["material"] < 0.8 and r["miss"]:
                    why.append("material: " + r["miss"].most_common(1)[0][0])
            if r["clen"]:
                parts["colour"] = r["cs"] / r["clen"]
                if parts["colour"] < 0.6:
                    why.append("wall colour off (%d%%)" % (100 * parts["colour"]))
        src = (pl.get("src_props") or {}).get(rid, 0)
        got = props_room.get(rid, [])
        if src:
            ms = sum(got) / len(got) if got else 0.0
            parts["props"] = 0.5 * min(1.0, len(got) / float(src)) + 0.5 * ms
            if parts["props"] < 0.6:
                why.append("props %d of %d placed (room cap %d), mean match %.2f" % (len(got), src, cap, ms))
        n = pieces_room.get(rid, 0)
        parts["entities"] = min(1.0, slice_ / float(max(n, 1)))
        if n > slice_:
            why.append("%d pieces > look-alike live cap %d (part never shows)" % (n, slice_))
        fl = mix(bi["floor"].get(rid, collections.Counter()), bi["mats"]) if bi else None
        if fl and floor_pieces.get(rid):
            labs = [allp[m]["lab"] for m in floor_pieces[rid] if m in allp and allp[m].get("lab")]
            if labs and fl.get("lab"):
                fs = max(0.0, 1 - de(fl["lab"], labs[0]) / 50.0)
                parts["colour"] = (parts.get("colour", fs) + fs) / 2
        fi = fillinfo.get(rid, {})
        b = rm["bounds"]
        for which in ("floor", "roof"):
            if which == "floor" and fi.get("floor_kind") == "profile":
                parts["floor"] = float(fi.get("floor_cov", 0.0))      # look profile: the whole room floor is the target
                if parts["floor"] < 0.6:
                    why.append("floor: profile cover %d%%" % (100 * parts["floor"]))
                continue
            fsrc = (bi or {}).get("fcells" if which == "floor" else "rcells", {}).get(rid) or ()
            n_src = sum(1 for c in fsrc if b["x0"] <= c[0] * 64 + 32 <= b["x1"] and b["y0"] <= c[1] * 64 + 32 <= b["y1"])
            if n_src < 4:
                continue
            if which == "floor" and not built_floor(bi, rid):
                continue                   # terrain floors: the host ground stands in, no term
            parts[which] = float(fi.get(which + "_cov", 0.0)) if walls_on else 0.0
            if parts[which] < 0.6:
                why.append("%s: %s" % (which, fi.get(which + "_note") or "no BO7 %s (%d%% covered)" % (which, 100 * parts[which])))
        tw = sum(SCORE_W[k] for k in parts)
        sc = sum(SCORE_W[k] * v for k, v in parts.items()) / tw if tw else 0.0
        worst = min(parts, key=parts.get) if parts else None
        rows.append({"room": rid, "name": rm.get("name", ""), "level": rm.get("level", 0), "score": round(100 * sc, 1),
                     "parts": {k: round(100 * v, 1) for k, v in parts.items()}, "worst": worst,
                     "reason": "; ".join(why) or (("ok (lowest: %s %d)" % (worst, 100 * parts[worst])) if parts else "nothing to show"),
                     "wall_len": round(r["exp"]) if r else 0, "wall_cov": round(r["cov"]) if r else 0,
                     "wall_area_cov": round(100 * r["acov"] / r["area"], 1) if r and r["area"] else None,
                     "props_src": src, "props_placed": len(got), "pieces": n,
                     "floor_bo3": (fl or {}).get("mats", [None])[0] if fl else None,
                     "floor_note": "BO7 floor pieces: %s" % ", ".join(sorted(set(floor_pieces[rid]))) if floor_pieces.get(rid)
                     else (fi.get("floor_note") or "host ground stays (no BO7 floor piece)"),
                     "roof_note": fi.get("roof_note") or ("BO7 roof: %s" % fi["roof_model"] if fi.get("roof_model") else None),
                     "fill": fi})
    wsum = sum(1 + r["wall_len"] / 512.0 + r["props_src"] / 10.0 for r in rows) or 1
    msc = sum(r["score"] * (1 + r["wall_len"] / 512.0 + r["props_src"] / 10.0) for r in rows) / wsum
    tot = collections.Counter(q["kind"] for q in pl["panels"])
    units = sorted(len(u["panels"]) for u in pl["units"])
    ent = {"pieces": len(pl["panels"]), "by_kind": dict(tot), "units": len(units), "max_unit": units[-1] if units else 0,
           "stacked_rows": sum(1 for q in pl["panels"] if q.get("row", 1) > 1),
           "peak_room": max(pieces_room.items(), key=lambda kv: kv[1]) if pieces_room else None,
           "live_cap": slice_, "host_free": bud["free"], "entity_stop": ENT_STOP_DEFAULT, "hard_cap": HARD_CAP,
           "peak_live_est": min(slice_, max(pieces_room.values() or [0])),
           "note": "host map ~400-500 entities + collision; look-alike capped at the slice, stops at %d, hard cap %d"
                   % (ENT_STOP_DEFAULT, HARD_CAP)}
    segn = [c for c in choice.values()]
    out = {"map": proj["map"], "title": proj.get("title", ""), "host": host, "palette": pl["palette"],
           "mode": bud["mode"], "score": round(msc, 1), "wall_choice": WALL_CHOICE,
           "segments": len(segn), "segments_measured": sum(1 for c in segn if c.get("measured")),
           "bundle": bi["dir"] if bi else None, "budget": {k: v for k, v in bud.items()}, "entities": ent,
           "weights": SCORE_W, "rooms": sorted(rows, key=lambda r: r["score"])}
    if write:
        out["path"] = score_path(proj)
        with open(out["path"], "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
    score_table(out, log)
    return out


def score_table(sc, log=print, worst=None):
    log("LOOK SCORE %s on %s (%s, palette %s): %.1f / 100   segments %d (%d measured from BO3 materials)%s"
        % (sc["map"], sc["host"], sc["mode"], sc["palette"], sc["score"], sc["segments"], sc["segments_measured"],
           "" if sc["bundle"] else "  [no visual bundle: material / colour unknown]"))
    e = sc["entities"]
    log("  entities: %d pieces in %d units (max unit %d; %s; stacked rows %d); live cap %d, host free ~%d, stop %d, hard cap %d"
        % (e["pieces"], e["units"], e["max_unit"], ", ".join("%s %d" % kv for kv in sorted(e["by_kind"].items())),
           e.get("stacked_rows", 0), e["live_cap"], e["host_free"], e["entity_stop"], e["hard_cap"]))
    log("  %-14s %5s %5s %5s %5s %5s %5s %5s %5s  %s" % ("room", "SCORE", "walls", "mat", "col", "props", "ents", "floor",
                                                       "roof", "reason (lowest first)"))
    for r in sc["rooms"][:worst] if worst else sc["rooms"]:
        p = r["parts"]
        f = lambda k: ("%5.0f" % p[k]) if k in p else "    -"
        log("  %-14s %5.0f %s %s %s %s %s %s %s  %s" % (r["room"][:14], r["score"], f("walls"), f("material"), f("colour"),
                                                       f("props"), f("entities"), f("floor"), f("roof"), r["reason"][:120]))
    if sc.get("path"):
        log("  -> %s" % sc["path"])


def score_all(bundle=None, log=print):
    """LOOK SCORE of every project in an import bundle.json (default: the newest blackwing_import_maps_v* in staging)"""
    if not bundle:
        hits = sorted(glob.glob(os.path.join(STAGING, "blackwing_import_maps_v*", "bundle.json")),
                      key=lambda p: int((re.search(r"_v(\d+)", p) or [0, 0])[1]))
        bundle = hits[-1] if hits else None
    if not bundle or not os.path.isfile(bundle):
        log("no bundle.json")
        return []
    packs = json.load(open(bundle, encoding="utf-8")).get("packs", [])
    out, seen = [], set()
    for p in packs:
        pp = p.get("project")
        if not pp or pp in seen or not os.path.isfile(pp):
            continue
        seen.add(pp)
        try:
            s = score(pp, log=lambda *a: None, host=p.get("bo7map"))
        except Exception as ex:  # noqa: BLE001  (one bad project never stops the rest)
            log("  %s: FAILED %s" % (p.get("key"), ex))
            continue
        out.append(s)
        log("%-26s %-15s %5.1f  worst: %s" % (s["map"], s["host"], s["score"], "; ".join(
            "%s %.0f (%s)" % (r["room"], r["score"], r["reason"][:60]) for r in s["rooms"][:2])))
    allrooms = sorted(((r["score"], s["map"], r) for s in out for r in s["rooms"]
                       if r["wall_len"] >= 512 or r["props_src"] >= 5), key=lambda t: t[0])
    log("WORST ROOMS over %d maps (rooms with 512+ in of wall or 5+ source props; one line per map + cause):" % len(out))
    seen_c, shown = collections.Counter(), 0
    for scv, m, r in allrooms:
        cause = (m, re.sub(r"[\d.]+", "#", r["reason"].split(";")[0])[:40])
        seen_c[cause] += 1
        if seen_c[cause] == 1 and shown < 10:
            shown += 1
            log("  %5.1f %-26s %-14s %s" % (scv, m, r["room"], r["reason"][:110]))
    sp = os.path.join(PROTO, "data", "maps", "look_scores.json")
    with open(sp, "w", encoding="utf-8") as f:
        json.dump({"bundle": bundle, "maps": [{k: s[k] for k in ("map", "host", "score", "mode", "palette", "path")}
                                              | {"worst": s["rooms"][:5]} for s in out]}, f, indent=1)
    log("  -> %s" % sp)
    return out


# ------------------------------------------------------------------------------------------------ 12-01 3D side-by-side
# Renders one room twice from the SAME camera with Blender (background): A = the real BO3 room (visual bundle OBJ,
# textures), B = the look-alike plan's BO7 pieces in that room (GrayWolf model exports converted to OBJ, cached in
# data\lookalike\preview_obj; a model with no export is its bounding box in a flat colour). Local only (Treyarch /
# Activision art): data\maps\previews\.
PREV_DIR = os.path.join(PROTO, "data", "maps", "previews")
OBJ_CACHE = os.path.join(LM_DIR, "preview_obj")
BLENDER_SCRIPT = os.path.join(HERE, "blender_lookalike_room.py")


def blender_exe():
    try:
        from import_sources import find_blender
        b = find_blender()
        if b:
            return b
    except Exception:  # noqa: BLE001
        pass
    p = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
    return p if os.path.isfile(p) else None


def model_obj(name, log=print):
    """BO7 model -> cached OBJ (+ MTL with the export's albedo, or the catalog colour when the albedo is noise)"""
    d = all_props().get(name) or {}
    cast = d.get("cast")
    if not cast or not os.path.isfile(cast):
        return None
    od = os.path.join(OBJ_CACHE, name)
    op = os.path.join(od, name + ".obj")
    if os.path.isfile(op) and os.path.getmtime(op) >= os.path.getmtime(cast):
        return op
    try:
        meshes = PM.read_cast(cast)
    except Exception as ex:  # noqa: BLE001
        log("  cast unreadable %s: %s" % (name, ex))
        return None
    os.makedirs(od, exist_ok=True)
    rgb = d.get("rgb") or (128, 128, 128)
    with open(op, "w", encoding="utf-8") as f, open(op[:-4] + ".mtl", "w", encoding="utf-8") as fm:
        f.write("# %s (BO7 GrayWolf export, local preview only)\nmtllib %s.mtl\n" % (name, name))
        base = 1
        for i, m in enumerate(meshes):
            mn = "m%d" % i
            tex = m.get("tex")
            good = bool(tex and os.path.isfile(tex) and PM._texture(tex) is not None)
            fm.write("newmtl %s\nKd %.3f %.3f %.3f\n" % ((mn,) + tuple(c / 255.0 for c in rgb)))
            if good:
                fm.write("map_Kd %s\n" % tex.replace("\\", "/"))
            if m.get("alpha", "opaque") != "opaque" and good:
                fm.write("map_d %s\n" % tex.replace("\\", "/"))
            f.write("o %s_%d\nusemtl %s\n" % (name, i, mn))
            for x, y, z in m["pos"]:
                f.write("v %.3f %.3f %.3f\n" % (x, y, z))
            uv = m["uv"] if len(m["uv"]) == len(m["pos"]) else [(0.5, 0.5)] * len(m["pos"])
            for u, v in uv:
                f.write("vt %.5f %.5f\n" % (u, 1.0 - v))
            for a, b, c in m["tris"]:
                f.write("f %d/%d %d/%d %d/%d\n" % (a + base, a + base, b + base, b + base, c + base, c + base))
            base += len(m["pos"])
    return op


def preview3d(project, room, log=print, host=None, res=(960, 600), pl=None):
    """-> {"bo3": png, "bo7": png, "pair": png, "inside_bo3", "inside_bo7", "scene": json} (data\\maps\\previews)"""
    proj = _proj(project)
    host = host or proj["bo7map"]
    rooms = {r["id"]: r for r in proj["rooms"]}
    if room not in rooms:
        raise SystemExit("no room %r in %s (rooms: %s)" % (room, proj["map"], ", ".join(sorted(rooms))))
    if pl is None:
        quiet = []
        pl = plan(proj, host, None, 60, quiet.append, budget_for(proj, host))
    bi = bundle_index(proj, log)
    br = (bi or {}).get("rooms", {}).get(room)
    if br:
        tr = br.get("transform") or {}
        a3, a7 = tr.get("anchor_bo3", proj["anchor_bo3"]), tr.get("anchor_bo7", proj["anchor_bo7"])
        yaw = float(tr.get("yaw", 0) or 0)
        bo3_obj = os.path.join(bi["dir"], br["mesh"]["file"])
    else:
        a3, a7, yaw, bo3_obj = proj["anchor_bo3"], proj["anchor_bo7"], float(proj.get("yaw", 0) or 0), None
        log("  no visual bundle room for %s: the BO3 side stays empty" % room)
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))

    def to7(p):
        x, y, z = p[0] - a3[0], p[1] - a3[1], p[2] - a3[2]
        return [a7[0] + x * c - y * s, a7[1] + x * s + y * c, a7[2] + z]
    rm = rooms[room]
    b = rm["bounds"]
    lvl = rm.get("level", 0)
    allp = all_props()
    pieces, objs, miss = [], {}, collections.Counter()
    for q in pl["panels"]:
        if rooms.get(q["room"], {}).get("level", 0) != lvl:
            continue
        x, y = q["at"]
        if not (b["x0"] - 24 <= x <= b["x1"] + 24 and b["y0"] - 24 <= y <= b["y1"] + 24):
            continue
        n = q["model"]
        if n not in objs:
            objs[n] = model_obj(n, log)
        d = allp.get(n) or {}
        if not objs[n]:
            miss[n] += 1
        pieces.append({"name": n, "obj": objs[n], "pos": to7(q["pos"]), "yaw": (q["yaw"] + yaw) % 360.0,
                       "scale": q.get("scale", 1.0), "lo": d.get("lo", [-16, -16, 0]), "hi": d.get("hi", [16, 16, 64]),
                       "rgb": d.get("rgb") or [200, 60, 200], "kind": q["kind"]})
    corners = [to7((xx, yy, b["floor_z"])) for xx in (b["x0"], b["x1"]) for yy in (b["y0"], b["y1"])]
    bb = [min(p[0] for p in corners), min(p[1] for p in corners), max(p[0] for p in corners), max(p[1] for p in corners),
          to7((0, 0, b["floor_z"]))[2], to7((0, 0, b["ceiling_z"]))[2]]
    os.makedirs(PREV_DIR, exist_ok=True)
    stem = os.path.join(PREV_DIR, "%s_%s" % (proj["map"], room))
    mtex = {m: v["tex"] for m, v in (bi or {}).get("mats", {}).items() if v.get("tex")}
    mrgb = {m: v["rgb"] for m, v in (bi or {}).get("mats", {}).items() if v.get("rgb")}
    scene = {"bo3_obj": bo3_obj, "mat_tex": mtex, "mat_rgb": mrgb, "pieces": pieces, "bounds": bb,
             "res": list(res), "out": stem, "label": "%s / %s on %s" % (proj["map"], room, host)}
    sp = stem + "_scene.json"
    with open(sp, "w", encoding="utf-8") as f:
        json.dump(scene, f, indent=0)
    blender = blender_exe()
    if not blender:
        raise SystemExit("Blender not found (set BLENDER)")
    log("  preview3d %s: %d BO7 pieces (%d models, %d without export -> boxes: %s); rendering with %s"
        % (room, len(pieces), len(objs), len(miss), ", ".join(miss) or "-", blender))
    import subprocess
    r = subprocess.run([blender, "-b", "--factory-startup", "-P", BLENDER_SCRIPT, "--", sp], capture_output=True,
                       text=True, timeout=1800)
    names = {k: "%s_%s.png" % (stem, k) for k in ("bo3", "bo7", "inside_bo3", "inside_bo7")}
    if not all(os.path.isfile(v) for v in names.values()):
        log((r.stdout or "")[-3000:] + (r.stderr or "")[-2000:])
        raise SystemExit("Blender render failed (see above)")
    out = dict(names, scene=sp)
    try:
        from PIL import Image, ImageDraw
        rows = []
        for a, bk, t in (("bo3", "bo7", "cutaway 3/4"), ("inside_bo3", "inside_bo7", "eye level")):
            A, B = Image.open(names[a]).convert("RGB"), Image.open(names[bk]).convert("RGB")
            im = Image.new("RGB", (A.width + B.width + 8, A.height + 26), (20, 22, 26))
            im.paste(A, (0, 26)); im.paste(B, (A.width + 8, 26))
            dr = ImageDraw.Draw(im)
            dr.text((6, 6), "ORIGINAL BO3 (%s)  %s" % (t, scene["label"]), fill=(235, 235, 235))
            dr.text((A.width + 14, 6), "BO7 LOOK-ALIKE PLAN (%d pieces; boxes = no export)" % len(pieces), fill=(235, 235, 235))
            rows.append(im)
        pair = Image.new("RGB", (rows[0].width, sum(r_.height for r_ in rows)), (20, 22, 26))
        y = 0
        for r_ in rows:
            pair.paste(r_, (0, y)); y += r_.height
        out["pair"] = stem + "_look3d_pair.png"
        pair.save(out["pair"])
    except ImportError:
        pass
    log("  -> %s" % out.get("pair", names["bo3"]))
    return out


def prop_sheet(project, room, log=print, host=None, px=210):
    """12-01: before / after contact sheet of one room's props (theme rules off vs on): BO3 model | before | after.
    -> png path (data\\maps\\previews\\<map>_<room>_props_before_after.png, local only)"""
    global THEMED
    from PIL import Image, ImageDraw
    proj = _proj(project)
    host = host or proj["bo7map"]
    res = {}
    old = THEMED
    try:
        for tag, on in (("before", False), ("after", True)):
            THEMED = on
            pl = plan(proj, host, None, 60, lambda *a: None, budget_for(proj, host))
            c = collections.defaultdict(collections.Counter)
            for q in pl["panels"]:
                if q["kind"] == "prop" and q["room"] == room:
                    c[q["src"]][(q["model"], round(q.get("score", 0), 2))] += 1
            res[tag] = c
    finally:
        THEMED = old
    cat3 = {}
    cp = os.path.join(PROP_DIR, "bo3_catalog_%s.json" % map_key(proj))
    if os.path.isfile(cp):
        cat3 = json.load(open(cp, encoding="utf-8")).get("models", {})
    allp = all_props()
    srcs = sorted(set(res["before"]) | set(res["after"]))
    font = PM._font(13)
    W, H = 3 * (px + 10) + 10, 34 + len(srcs) * (px + 44)
    im = Image.new("RGB", (W, H), (24, 26, 30))
    d = ImageDraw.Draw(im)
    d.text((10, 8), "%s / %s props: BO3 | BEFORE (no theme rules) | AFTER (harvest theme rules)  [local preview]"
           % (proj["map"], room), fill=(235, 235, 235), font=font)
    for i, s in enumerate(srcs):
        y = 34 + i * (px + 44)
        o3 = os.path.join(bw_paths.map_export(), map_key(proj), "models", s + ".obj")
        cells = [(s, (cat3.get(s) or {}).get("cast") or (o3 if os.path.isfile(o3) else None), (cat3.get(s) or {}).get("rgb"), "")]
        for tag in ("before", "after"):
            mm = res[tag].get(s)
            if mm:
                (n, scv), k = mm.most_common(1)[0]
                cells.append((n, (allp.get(n) or {}).get("cast"), (allp.get(n) or {}).get("rgb"), "x%d  match %.2f" % (sum(mm.values()), scv)))
            else:
                cells.append(("(none)", None, None, ""))
        for j, (n, cast, rgb, note) in enumerate(cells):
            x = 10 + j * (px + 10)
            try:
                t = PM.thumb(cast, px, rgb=rgb) if cast and os.path.isfile(cast) else Image.new("RGB", (px, px), (46, 48, 52))
            except Exception:  # noqa: BLE001
                t = Image.new("RGB", (px, px), (46, 48, 52))
            im.paste(t, (x, y))
            d.text((x, y + px + 2), n[:30], fill=(230, 230, 230), font=font)
            d.text((x, y + px + 18), (n[30:52] + "  " + note).strip()[:34], fill=(170, 200, 170), font=font)
    out = os.path.join(PREV_DIR, "%s_%s_props_before_after.png" % (proj["map"], room))
    os.makedirs(PREV_DIR, exist_ok=True)
    im.save(out)
    for s in srcs:
        b = res["before"].get(s); a = res["after"].get(s)
        log("  %-34s before %-44s after %s" % (s, b.most_common(1)[0][0][0] if b else "-", a.most_common(1)[0][0][0] if a else "-"))
    log("  -> %s" % out)
    return out


def main():
    global FLOOR_ON, ROOF_ON, EXTRA_TEX_DIRS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "stats", "preview", "switch", "score", "score-all", "preview3d", "props-sheet"])
    ap.add_argument("--floor", choices=["on", "off"], help="12-01: BO7 floor tiles where the BO3 room has a built floor (default on)")
    ap.add_argument("--roof", choices=["on", "off"], help="12-01: BO7 roof tiles where the BO3 room has a roof (default off: costly)")
    ap.add_argument("project", nargs="?", help="project json (score-all: an import bundle.json, default the newest)")
    ap.add_argument("state", nargs="?", default="status")
    ap.add_argument("--room", help="preview3d: the room id (e.g. barn)")
    ap.add_argument("--wall-choice", choices=["segment", "room"], help="walls per segment from the BO3 materials (default) "
                    "or one kind per room (11-30)")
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
    ap.add_argument("--extra-tex-dirs", help="';'-separated extra texture folders (overrides BW_EXTRA_TEX_DIRS)")
    ap.add_argument("--keep-import-props", dest="take_props", action="store_false", default=TAKE_PROPS,
                    help="build/stats/preview: keep the import pack's stand-in props (no taker rows) and skip kitbash "
                         "props within 32 units of one")
    a = ap.parse_args()
    if a.extra_tex_dirs is not None:
        EXTRA_TEX_DIRS = [p for p in a.extra_tex_dirs.split(";") if p.strip()]
    global WALL_CHOICE
    if a.wall_choice:
        WALL_CHOICE = a.wall_choice
    if a.floor:
        FLOOR_ON = a.floor == "on"
    if a.roof:
        ROOF_ON = a.roof == "on"
    if a.cmd == "score-all":
        score_all(a.project)
        return 0
    if not a.project:
        ap.error("project json needed")
    proj = json.load(open(a.project, encoding="utf-8"))
    host = a.host or proj["bo7map"]
    if a.cmd == "score":
        score(proj, host=host, mode=None if a.mode == "auto" else a.mode)
        return 0
    if a.cmd == "preview3d":
        if not a.room:
            ap.error("--room needed")
        preview3d(proj, a.room, host=host)
        return 0
    if a.cmd == "props-sheet":
        if not a.room:
            ap.error("--room needed")
        prop_sheet(proj, a.room, host=host)
        return 0
    if a.cmd == "switch":
        return switch(proj, a.state)
    bud = budget_for(proj, host, a.mode, a.slice, a.wall_reserve, a.walls)
    if a.cmd == "build":
        return build(proj, host, a.palette, a.mod_dir, a.no_compile, a.unit_max, budget=bud, take_props=a.take_props)
    pl = plan(proj, host, a.palette, a.unit_max, budget=bud, take_props=a.take_props)
    report(proj, host, pl)
    if a.cmd == "preview":
        preview(proj, host, pl)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SSW.LookalikeError as e:
        # 12-01 stop-silent-wrong-props: a named build failure, not a
        # traceback — print it cleanly and exit non-zero.
        print("lookalike: ERROR: %s" % e, file=sys.stderr)
        sys.exit(2)
