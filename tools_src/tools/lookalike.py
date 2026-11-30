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


def kitbash_props(proj, host, pal, log=print):
    cat3 = {}
    cp = os.path.join(PROP_DIR, "bo3_catalog_%s.json" % map_key(proj))
    if os.path.isfile(cp):
        cat3 = json.load(open(cp, encoding="utf-8")).get("models", {})
    bo7 = [p for p in PM.load_bo7(host) if not PM.MATCH_JUNK.search(p["name"])]
    ok = loadable_set(host)
    bo7 = [p for p in bo7 if p["name"] in ok and not LOOK_JUNK.search(p["name"])]
    theme = PALETTES[pal]["theme"]
    have = [p for p in proj.get("props", []) if p.get("bo7_model")]          # spawned by the import pack already
    cache, out, skipped = {}, [], collections.Counter()
    models = {}
    for sp in source_props(proj, log):
        name = sp["bo3_model"]
        d = cat3.get(name)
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
            for p in bo7:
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
        kept += qs[:ROOM_PROPS]
        skipped["over the room cap %d" % ROOM_PROPS] += max(0, len(qs) - ROOM_PROPS)
    log("  props: %d kitbash props (%d source models matched); skipped %s" % (len(kept), len(models), dict(skipped)))
    return kept, models, skipped


# ------------------------------------------------------------------------------------------------ plan
def plan(proj, host, pal=None, unit_max=60, log=print):
    pal = pal or palette_of(proj)
    P = PALETTES[pal]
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
    props, matched, skipped = kitbash_props(proj, host, pal, log)
    pieces = w2 + kept_p + props
    units = make_units(proj, pieces, unit_max)
    return {"palette": pal, "units": units, "panels": pieces, "anchor_bo3": proj["anchor_bo3"], "room_kind": room_kind,
            "room_kind_measured": kinds, "pillar_models": pnames, "matched": matched, "skipped": dict(skipped),
            "walls_replaced_by_pillars": covered}


def make_units(proj, pieces, unit_max):
    """visible_walls' unit rule: one unit per room, rooms over unit_max split into 512 chunks"""
    rooms = {r["id"]: r for r in proj["rooms"]}
    ax, ay, az = proj["anchor_bo3"]
    by_room = collections.defaultdict(list)
    for p in pieces:
        by_room[(p["room"], 1 if p["kind"] == "prop" else 0)].append(p)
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
                name += "_p"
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
    log("look-alike %s on %s, palette %s: %d pieces (walls %d, pillars %d, props %d) in %d rooms / %d units"
        % (proj["map"], host, pl["palette"], len(pl["panels"]), sum(c["wall"] for c in pr.values()),
           sum(c["pillar"] for c in pr.values()), sum(c["prop"] for c in pr.values()), len(pr), len(pl["units"])))
    if us:
        log("  per unit: median %d, p90 %d, max %d (live cap %d, entity stop %d)" % (
            us[len(us) // 2], us[int(len(us) * 0.9)], us[-1], LIVE_CAP, ENT_STOP))
    log("  models: " + ", ".join("%s %d" % kv for kv in collections.Counter(q["model"] for q in pl["panels"]).most_common()))
    log("  room   kind(measured)        walls pillars props")
    for rid in sorted(pr, key=lambda r: -sum(pr[r].values())):
        mk = pl["room_kind_measured"].get(rid)
        log("  %-12s %-6s %-14s %5d %5d %5d" % (rid, pl["room_kind"].get(rid, "?"), "(%s %.0f%%)" % (mk[0], 100 * mk[1]) if mk else "",
                                                 pr[rid]["wall"], pr[rid]["pillar"], pr[rid]["prop"]))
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

bwl_@KEY@_restore()
{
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
        }""", """        // walls / pillars (tier 0) of every near room before any props (tier 1); props only within proprad
        level.bwl_@KEY@_lim = level.bwl_@KEY@_rad;
        level.bwl_@KEY@_sc = level.bwl_@KEY@_near;
        if (level.bwl_@KEY@_uf.size > 9 && level.bwl_@KEY@_uf[9] == "1")
        {
            level.bwl_@KEY@_lim = level.bwl_@KEY@_prad;
            level.bwl_@KEY@_sc = level.bwl_@KEY@_near + 100000;
        }
        if (level.bwl_@KEY@_near <= level.bwl_@KEY@_lim && level.bwl_@KEY@_sc < level.bwl_@KEY@_bestd)
        {
            level.bwl_@KEY@_best = level.bwl_@KEY@_ui;
            level.bwl_@KEY@_bestd = level.bwl_@KEY@_sc;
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
    return t + TAKEOVER


def takers(proj):
    """the import pack's stand-in props (offsets from the BO3 anchor): the look-alike replaces them"""
    a3 = proj["anchor_bo3"]
    return ["%s|%s" % (VW.fmt(p["pos"][0] - a3[0]), VW.fmt(p["pos"][1] - a3[1]))
            for p in proj.get("props", []) if p.get("bo7_model")] if TAKE_PROPS else []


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
                                               VW.fmt(p["yaw"]), p["door"] or "-"))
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
    a7 = proj["anchor_bo7"]
    crad = int(proj.get("budget", {}).get("radius", 600) or 600)
    rep_ = {"@KEY@": key, "@MAP@": proj["map"], "@TITLE@": proj.get("title", ""), "@HOST@": host,
            "@NPANELS@": str(len(rows)), "@PALETTE@": pl["palette"], "@NUNITS@": str(len(units)),
            "@ANCHOR@": "%g %g %g" % tuple(a7), "@ANCHOR3@": "%g %g %g" % (ax, ay, az), "@APPENDS@": "\n".join(appends),
            "@COLLRAD@": str(COLL_RADIUS), "@CRAD0@": str(crad)}
    g = template()
    for k, v in rep_.items():
        g = g.replace(k, v)
    g = g.replace("Unit: name|cx|cy|floor|first|count|hx|hy|room ", "Unit: name|cx|cy|floor|first|count|hx|hy|room|tier ")
    return g + "\n" + "\n".join(fns)


def plan_json_path(proj):
    return os.path.join(PROTO, "data", "maps", proj["map"] + "_lookalike_plan.json")


def build(proj, host, pal, mod_dir, no_compile, unit_max, log=print):
    pl = plan(proj, host, pal, unit_max, log)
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
                   "per_model": collections.Counter(q["model"] for q in pl["panels"])}, f, indent=1)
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
    a = ap.parse_args()
    proj = json.load(open(a.project, encoding="utf-8"))
    host = a.host or proj["bo7map"]
    if a.cmd == "switch":
        return switch(proj, a.state)
    if a.cmd == "build":
        return build(proj, host, a.palette, a.mod_dir, a.no_compile, a.unit_max)
    pl = plan(proj, host, a.palette, a.unit_max)
    report(proj, host, pl)
    if a.cmd == "preview":
        preview(proj, host, pl)
    return 0


if __name__ == "__main__":
    sys.exit(main())
