#!/usr/bin/env python3
"""export_to_bo3.py - a Blackwing Map Maker project -> a Black Ops III mod-tools Radiant map (.map).

The Map Maker layout (data/maps/<key>.json: rooms, walls, doors with prices, zombie / player spawns, wall-buys,
perks, props, pads) is written as a T7 Radiant "iwmap 4" file in the same text format the owner's BO3 project uses
(tools/gen_map.py there: box winding, entity keys, door / zone / spawner naming), so the layout can be opened in
Radiant and finished in Black Ops III, where the full look works.

Map Maker coordinates ARE BO3 world units (the imports keep the BO3 source's space; anchor_bo3 is the BO3 start
spot), so nothing is moved or scaled.

What is written (see the README next to the .map for what to finish in Radiant):
  worldspawn  floors (one slab per room), walls (vis/imported/drawn -> --wall-mat, clip -> --clip-mat, platforms ->
              --floor-mat), optional ceilings (--ceilings)
  zones       one info_volume per zone (a brush per room), targetname <zone>, target <zone minus _zone>_spawners
  zombies     script_struct riser_location / dog_location per spawn, targetname = its zone's spawner name
  players     info_player_start + initial_spawn_points + one player_respawn_point (+4 respawn spots) per zone
  doors       trigger_use targetname zombie_door, zombie_cost, script_flag, target -> script_brushmodel slab(s)
  buys        stock prefabs where the name is known (spawnable_weapon_*, vending_*_struct, PaP, magic box), else
              script_structs (weapon_upgrade / bw_perk_spot) with a "_bw_note" key
  props       misc_model (model = the BO3 model name the project keeps)
  extras      sun / umbra / fpstool / exposure volumes over the whole layout, a reflection probe per zone,
              teleport pads as script_struct pairs, zone_links.gsc (add_adjacent_zone lines for the map script)

Offline only. Never runs the BO3 linker, compiler or Radiant. Writes only under D:\\zm_bo7_staging\\bo3_export\\<key>\\.

Usage:
  py -3.12 tools\\export_to_bo3.py imp_harvest_lf_v2
  py -3.12 tools\\export_to_bo3.py imp_mustafar_m_lf_v2 --ceilings --imported-as clip
  py -3.12 tools\\export_to_bo3.py <key> --compare C:\\...\\map_source\\zm\\zm_harvest_feast.map
"""
import argparse, json, math, os, re, sys, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo3_model_map  # noqa: E402  (BO7 / look-alike / importer-id prop names -> BO3 xmodel names)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
MAPS_DIR = os.path.join(REPO, "data", "maps")
OUT_ROOT = r"D:\zm_bo7_staging\bo3_export"
BO3_PROJECT = os.environ.get("BW_BO3_PROJECT", os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak"))   # read only (gun models)
DEFAULT_COMPARE = os.path.join(BO3_PROJECT, "map_source", "zm", "zm_harvest_feast.map")
TOOLS_PREFAB_DIRS = [   # read only: to confirm prefab names on this PC (the lists below are the fallback)
    r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130\map_source\_prefabs\zm\zm_core",
    r"E:\SteamLibrary\steamapps\common\Call of Duty Black Ops III\map_source\_prefabs\zm\zm_core",
    r"C:\Program Files (x86)\Steam\steamapps\common\Call of Duty Black Ops III\map_source\_prefabs\zm\zm_core",
]

# ---- stock prefabs (BO3 mod tools map_source/_prefabs/zm/zm_core, listed 2026-12-01) ----
STOCK_WALLBUY = {"ar_cqb", "ar_longburst", "ar_marksman", "ar_standard", "bouncingbetty", "bowie", "frag_grenade",
                 "pistol_burst", "pistol_fullauto", "shotgun_pump", "smg_fastfire", "smg_standard", "smg_versatile"}
STOCK_PERK = {   # our perk id / name words -> stock vending prefab
    "juggernog": "vending_juggernaut_struct", "jugg": "vending_juggernaut_struct", "juggernaut": "vending_juggernaut_struct",
    "armorvest": "vending_juggernaut_struct",
    "quick_revive": "vending_revive_struct", "revive": "vending_revive_struct", "quickrevive": "vending_revive_struct",
    "speed_cola": "vending_sleight_struct", "sleight": "vending_sleight_struct", "fastreload": "vending_sleight_struct",
    "double_tap": "vending_doubletap_struct", "doubletap": "vending_doubletap_struct", "rof": "vending_doubletap_struct",
    "stamin_up": "vending_marathon_struct", "staminup": "vending_marathon_struct", "marathon": "vending_marathon_struct",
    "deadshot": "vending_deadshot_struct", "deadshot_daiquiri": "vending_deadshot_struct",
    "mule_kick": "vending_additionalprimaryweapon_struct", "mulekick": "vending_additionalprimaryweapon_struct",
    "additionalprimaryweapon": "vending_additionalprimaryweapon_struct",
}
PREFAB_PATH = "_prefabs/zm/zm_core"
# 12-01 community West perks installed in the mod tools (map_source/_prefabs/zm/west/perks/vending_<perk>_struct.map)
WEST_PREFAB_PATH = "_prefabs/zm/west/perks"
WEST_PREFAB_DIRS = [os.path.join(os.path.dirname(d), "west", "perks") for d in TOOLS_PREFAB_DIRS]
# the Map Maker's "BO3 prefab" target: <out>/<key>/map_source/_prefabs/blackwing/<key>.map (Radiant: place / import prefab)
PREFAB_SUBDIR = os.path.join("map_source", "_prefabs", "blackwing")

# ---- the owner's map conventions (copied from map_source/zm/zm_harvest_feast.map, written by his gen_map.py) ----
HEADER = ["iwmap 4", '"script_startingnumber" 0', '"000_Global" flags expanded  active', '"000_Global/Lights" flags ',
          '"The Map" flags expanded ']
WORLD_KEYS = [("classname", "worldspawn"), ("lightingquality", "1024"), ("samplescale", "1"),
              ("skyboxmodel", "skybox_default_day"), ("ssi", "default_day"), ("wsi", "default_day"), ("fsi", "default"),
              ("gravity", "800"), ("lutmaterial", "luts_t7_default"), ("numOmniShadowSlices", "24"),
              ("numSpotShadowSlices", "64"), ("sky_intensity_factor0", "1"), ("sky_intensity_factor1", "1"),
              ("state_alias_1", "State 1"), ("state_alias_2", "State 2"), ("state_alias_3", "State 3"),
              ("state_alias_4", "State 4")]
START_STRING = "zclassic_start_room zcleansed_start_room zgrief_start_room"
VOL_BELOW, VOL_ABOVE = 64.0, 64.0       # zone volume reaches this far below the floor / above the ceiling
FLOOR_THICK = 16.0


def fmt(v):
    v = round(float(v), 3)
    return "%g" % (0.0 if v == 0 else v)


def fvec(p):
    return " ".join(fmt(c) for c in p)


class Writer:
    def __init__(self, key):
        self.ns = uuid.uuid5(uuid.NAMESPACE_URL, "blackwing/export_to_bo3/" + key)
        self.n = 0
        self.ents = []          # entity 0 = worldspawn, filled at the end
        self.world = []
        self.stats = {}

    def guid(self):             # deterministic: a re-export of the same project diffs cleanly
        self.n += 1
        return "{" + str(uuid.uuid5(self.ns, str(self.n))).upper() + "}"

    def count(self, what, n=1):
        self.stats[what] = self.stats.get(what, 0) + n

    def box(self, center, half, yaw, mat, scale=128):
        """one brush; at yaw 0 the faces and their point order are exactly gen_map.box() (the owner's working winding).
        A turned box is the same six faces with every point turned about the centre (winding is kept by a rotation)."""
        cx, cy, cz = center
        hx, hy, hz = half
        x0, y0, z0, x1, y1, z1 = -hx, -hy, -hz, hx, hy, hz
        faces = [((x1, y1, z0), (x0, y1, z0), (x0, y0, z0)), ((x0, y0, z1), (x0, y1, z1), (x1, y1, z1)),
                 ((x0, y0, z1), (x1, y0, z1), (x1, y0, z0)), ((x1, y0, z1), (x1, y1, z1), (x1, y1, z0)),
                 ((x1, y1, z1), (x0, y1, z1), (x0, y1, z0)), ((x0, y1, z1), (x0, y0, z1), (x0, y0, z0))]
        a = math.radians(float(yaw or 0.0))
        ca, sa = math.cos(a), math.sin(a)
        if abs(sa) < 1e-9:
            ca, sa = (1.0 if ca > 0 else -1.0), 0.0
        tail = f"{mat} {scale} {scale} 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0"
        lines = ["{", f' guid "{self.guid()}"']
        for f in faces:
            pts = " ".join("( %s %s %s )" % (fmt(cx + x * ca - y * sa), fmt(cy + x * sa + y * ca), fmt(cz + z)) for x, y, z in f)
            lines.append(f" {pts} {tail}")
        lines.append("}")
        return lines

    def aabb(self, x0, y0, z0, x1, y1, z1, mat, scale=128):
        return self.box(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), ((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2), 0, mat, scale)

    def entity(self, keys, brushes=(), layer=None):
        lines = ["{", f'guid "{self.guid()}"']
        if layer:
            lines.append(f'layer "{layer}"')
        for k, v in keys:
            lines.append('"%s" "%s"' % (k, str(v).replace('"', "'")))
        for i, b in enumerate(brushes):
            lines.append(f"// brush {i}")
            lines += b
        lines.append("}")
        self.ents.append(lines)

    def struct(self, keys):
        self.entity([("classname", "script_struct")] + keys)

    def prefab(self, model, origin, yaw=None, path=PREFAB_PATH, extra=()):
        keys = [("classname", "misc_prefab")]
        if yaw is not None:
            keys.append(("angles", "0 %s 0" % fmt(yaw % 360)))
        keys += [("model", f"{path}/{model}.map"), ("origin", fvec(origin))] + list(extra)
        self.entity(keys)

    def text(self):
        lines = list(HEADER)
        allents = []
        world_lines = ["{", f'guid "{self.guid()}"'] + ['"%s" "%s"' % kv for kv in WORLD_KEYS]
        for i, b in enumerate(self.world):
            world_lines.append(f"// brush {i}")
            world_lines += b
        world_lines.append("}")
        allents = [world_lines] + self.ents
        for i, e in enumerate(allents):
            lines.append(f"// entity {i}")
            lines += e
        return "\n".join(lines) + "\n"


def gun_models():
    """weapon -> world model, from the owner's BO3 sheets (sheets/wall_weapons.json + mapN/sheets), read only"""
    out = {}
    try:
        import bw_paths
        root = bw_paths.bo3_project() or BO3_PROJECT
    except Exception:
        root = BO3_PROJECT
    files = [os.path.join(root, "sheets", "wall_weapons.json")]
    if os.path.isdir(root):
        files += [os.path.join(root, d, "sheets", "wall_weapons.json") for d in sorted(os.listdir(root))]
    for f in files:
        if os.path.isfile(f):
            try:
                with open(f, encoding="utf-8") as fh:
                    for r in json.load(fh):
                        if isinstance(r, dict) and r.get("kind") == "wall_weapon" and r.get("weapon") and r.get("model"):
                            out.setdefault(r["weapon"], r["model"])
            except (OSError, ValueError):
                pass
    return out


def spawners_name(zone):
    return zone[:-5] + "_spawners" if zone.endswith("_zone") else zone + "_spawners"


def stock_prefabs():
    for d in TOOLS_PREFAB_DIRS:
        if os.path.isdir(d):
            return {os.path.splitext(n)[0] for n in os.listdir(d) if n.endswith(".map")}, d
    return None, None


def load_project(arg):
    path = arg if arg.lower().endswith(".json") and os.path.isfile(arg) else os.path.join(MAPS_DIR, arg + ".json")
    if not os.path.isfile(path):
        raise SystemExit(f"project not found: {path}")
    with open(path, encoding="utf-8") as f:
        proj = json.load(f)
    if proj.get("format") != "blackwing_map_maker":
        raise SystemExit(f"{path}: not a Blackwing Map Maker project (format {proj.get('format')!r})")
    return proj, path


def wall_z(w, mode):
    c, h = w["center"], w["half"]
    band = w.get("band")
    if mode == "band" and isinstance(band, (list, tuple)) and len(band) == 2:
        return float(band[0]), float(band[1])
    if len(h) > 2 and h[2] > 0:
        return c[2] - h[2], c[2] + h[2]
    return float(band[0]), float(band[1])


def export(proj, key, args):
    W = Writer(key)
    notes = []           # what needs finishing in Radiant (README)
    sidecar = {"key": key, "title": proj.get("title"), "buys": [], "perks": [], "doors": [], "pads": []}
    rooms = proj.get("rooms", [])
    room_by_id = {r["id"]: r for r in rooms}
    prefab_names, prefab_dir = stock_prefabs()
    west_names = set()
    for d in WEST_PREFAB_DIRS:
        if os.path.isdir(d):
            west_names = {os.path.splitext(n)[0] for n in os.listdir(d) if n.endswith(".map")}
            break
    is_prefab = getattr(args, "kind", "map") == "prefab"
    guns = gun_models()

    def has_prefab(name):
        return prefab_names is None or name in prefab_names

    def floor_of(room_id, default=0.0):
        r = room_by_id.get(room_id)
        return float(r["bounds"].get("floor_z", default)) if r else default

    # ---- whole-layout bounds (volumes) ----
    xs, ys, zs = [], [], []
    for r in rooms:
        b = r["bounds"]
        xs += [b["x0"], b["x1"]]; ys += [b["y0"], b["y1"]]; zs += [b.get("floor_z", 0), b.get("ceiling_z", 256)]
    for w in proj.get("walls", []):
        z0, z1 = wall_z(w, args.height)
        xs += [w["center"][0] - w["half"][0], w["center"][0] + w["half"][0]]
        ys += [w["center"][1] - w["half"][1], w["center"][1] + w["half"][1]]
        zs += [z0, z1]
    if not xs:
        raise SystemExit("project has no rooms or walls")
    BX0, BY0, BX1, BY1 = min(xs) - 256, min(ys) - 256, max(xs) + 256, max(ys) + 256
    BZ0, BZ1 = min(zs) - 128, max(zs) + 256

    # ---- world: floors, ceilings, walls ----
    seen_floor = set()
    for r in rooms:
        b = r["bounds"]
        fz = float(b.get("floor_z", 0.0))
        k = (b["x0"], b["y0"], b["x1"], b["y1"], fz)
        if k in seen_floor or b["x1"] <= b["x0"] or b["y1"] <= b["y0"]:
            continue
        seen_floor.add(k)
        W.world.append(W.aabb(b["x0"], b["y0"], fz - FLOOR_THICK, b["x1"], b["y1"], fz, args.floor_mat, 256))
        W.count("floors")
        if args.ceilings and b.get("ceiling_z") is not None and b["ceiling_z"] > fz + 64:
            cz = float(b["ceiling_z"])
            W.world.append(W.aabb(b["x0"], b["y0"], cz, b["x1"], b["y1"], cz + FLOOR_THICK, args.ceiling_mat, 128))
            W.count("ceilings")

    door_walls = {}
    for w in proj.get("walls", []):
        if w.get("purpose") == "door":
            door_walls.setdefault(w.get("targetname") or "", []).append(w)
            continue
        z0, z1 = wall_z(w, args.height)
        if z1 - z0 < 1 or w["half"][0] <= 0 or w["half"][1] <= 0:
            W.count("walls_skipped_flat")
            continue
        kind, purpose = w.get("kind") or "", w.get("purpose") or "wall"
        if purpose == "platform":
            mat = args.floor_mat
        elif kind == "clip" or (kind == "imported" and args.imported_as == "clip"):
            mat = args.clip_mat
        else:
            mat = args.wall_mat
        W.world.append(W.box((w["center"][0], w["center"][1], (z0 + z1) / 2), (w["half"][0], w["half"][1], (z1 - z0) / 2),
                             w.get("yaw", 0.0), mat))
        W.count("walls_" + ("clip" if mat == args.clip_mat else purpose))

    # ---- zones: one info_volume per zone, a brush per room ----
    zones = []
    for r in rooms:
        if r["zone"] not in zones:
            zones.append(r["zone"])
    for z in zones:
        brushes = []
        for r in rooms:
            if r["zone"] != z:
                continue
            b = r["bounds"]
            fz, cz = float(b.get("floor_z", 0)), float(b.get("ceiling_z", float(b.get("floor_z", 0)) + 256))
            brushes.append(W.aabb(b["x0"], b["y0"], fz - VOL_BELOW, b["x1"], b["y1"], max(cz, fz + 128) + VOL_ABOVE, "volume", 64))
        W.entity([("classname", "info_volume"), ("script_noteworthy", "player_volume"), ("target", spawners_name(z)),
                  ("targetname", z)], brushes)
        W.count("zones")

    # ---- players ----
    ps = proj.get("player_spawns", [])
    start_room = None
    if ps:
        start_room = room_by_id.get(ps[0].get("room"))
    if start_room is None and rooms:
        start_room = rooms[0]
    start_zone = start_room["zone"] if start_room else (zones[0] if zones else "start_zone")
    spots = [(p["pos"], float(p.get("yaw", 0) or 0)) for p in ps]
    if not spots and start_room:
        b = start_room["bounds"]
        spots = [([(b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, b.get("floor_z", 0) + 28], 0.0)]
    if len(spots) < 4:      # BO3 wants one initial spawn per player: fill a ring around the first spot
        (x, y, z), yw = spots[0]
        for dx, dy in ((64, 0), (-64, 0), (0, 64), (0, -64), (64, 64), (-64, -64)):
            if len(spots) >= 4:
                break
            spots.append(([x + dx, y + dy, z], yw))
        notes.append(f"Only {len(ps)} player spawn(s) in the project: {len(spots) - len(ps)} initial spawn(s) were added 64 units around "
                     "the first one. Check they stand on the floor and not in a wall.")
    p0, y0 = spots[0]
    W.entity([("classname", "info_player_start"), ("angles", f"0 {fmt(y0)} 0"), ("origin", fvec((p0[0], p0[1], p0[2] + 12)))])
    half = (len(spots) + 1) // 2
    for i, (p, yw) in enumerate(spots):
        W.entity([("classname", "script_struct"), ("_color", "1 1 0"), ("angles", f"0 {fmt(yw)} 0"), ("origin", fvec(p)),
                  ("radius", "32"), ("script_int", "1" if i < half else "2"), ("script_noteworthy", "initial_spawn"),
                  ("script_string", "zcleansed_start_room"), ("targetname", "initial_spawn_points")])
        W.count("initial_spawns")
    W.struct([("angles", f"0 {fmt(y0)} 0"), ("origin", fvec(p0)), ("radius", "2000"), ("script_int", "2000"),
              ("script_noteworthy", "start_room"), ("script_string", START_STRING), ("target", "initial_spawn_points"),
              ("targetname", "player_respawn_point"), ("_color", "1 0 0")])
    for z in zones:      # a respawn point in each zone (the zone's biggest room) + 4 respawn spots
        zr = max((r for r in rooms if r["zone"] == z), key=lambda r: (r["bounds"]["x1"] - r["bounds"]["x0"]) * (r["bounds"]["y1"] - r["bounds"]["y0"]))
        b = zr["bounds"]
        cx, cy, fz = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, float(b.get("floor_z", 0)) + 28
        W.struct([("angles", "0 90 0"), ("origin", fvec((cx, cy, fz))), ("radius", "1000"), ("script_int", "1000"),
                  ("script_noteworthy", z), ("script_string", START_STRING), ("target", z + "_respawn_spots"),
                  ("targetname", "player_respawn_point"), ("_color", "1 0 0")])
        sx = min(48.0, max(0.0, (b["x1"] - b["x0"]) / 2 - 24))
        sy = min(48.0, max(0.0, (b["y1"] - b["y0"]) / 2 - 24))
        for dx, dy in ((-sx, -sy), (sx, -sy), (-sx, sy), (sx, sy)):
            W.struct([("angles", "0 90 0"), ("origin", fvec((cx + dx, cy + dy, fz))), ("radius", "32"), ("script_string", "x"),
                      ("targetname", z + "_respawn_spots"), ("_color", "1 1 0")])
            W.count("respawn_spots")
    notes.append("Respawn points / spots sit at the middle of each zone's biggest room (no navmesh check): move any that land on a prop.")

    # ---- zombie spawners (structs; the map keeps the stock actor_spawner entities) ----
    zone_of_room = {r["id"]: r["zone"] for r in rooms}
    for s in proj.get("zombie_spawns", []):
        z = zone_of_room.get(s.get("room"))
        if z is None:
            W.count("zombie_spawns_no_zone")
            continue
        kind = s.get("kind") or "auto"
        kind = {"riser": "riser_location", "dog": "dog_location", "spawn": "spawn_location", "faller": "faller_location"}.get(kind, kind)
        if kind not in ("riser_location", "dog_location", "spawn_location", "wait_location", "faller_location"):
            kind = args.auto_spawn
        W.struct([("angles", "0 %s 0" % fmt(s.get("yaw", 0) or 0)), ("origin", fvec(s["pos"])), ("script_noteworthy", kind),
                  ("script_string", "find_flesh"), ("targetname", spawners_name(z)), ("_color", "1 0 0")])
        W.count("zombie_" + kind)
    ax, ay = (BX0 + BX1) / 2, BY0 + 64      # the spawner actors stand outside the play space, as in the owner's maps
    if is_prefab:      # the map the prefab goes into keeps its own actor spawners
        notes.append("Prefab: no actor_spawner entities written (the map you import into keeps its own zombie / dog spawners).")
    else:
        W.entity([("classname", "actor_spawner_zm_factory_zombie"), ("ALERTONSPAWN", "0"), ("MAKEROOM", "1"), ("SCRIPT_FORCESPAWN", "1"),
                ("angles", "0 270 0"), ("count", "9999"), ("export", "1"), ("script_disable_bleeder", "1"), ("script_forcespawn", "1"),
                ("SPAWNER", "1"), ("_color", "1 0.25 0"), ("engageMaxDist", "700"), ("engageMinDist", "250"), ("model", "c_zom_test_body1"),
                ("script_dropammo", "1"), ("sm_active_count_max", "3"), ("sm_active_count_min", "3"), ("spawnflags", "19"),
                ("origin", fvec((ax, ay, BZ1 - 64))), ("script_noteworthy", "zombie_spawner")])
        W.entity([("classname", "actor_spawner_zm_factory_zombie_dog"), ("ALERTONSPAWN", "0"), ("MAKEROOM", "1"), ("angles", "0 90 0"),
                ("export", "3"), ("origin", fvec((ax - 128, ay, BZ1 - 64))), ("script_forcespawn", "1"), ("script_noteworthy", "zombie_dog_spawner"),
                ("targetname", "special_dog_spawner"), ("SPAWNER", "1"), ("_color", "1 0.25 0"), ("count", "1"), ("engageMaxDist", "768"),
                ("engageMinDist", "256"), ("model", "zombie_wolf"), ("script_dropammo", "1"), ("sm_active_count_max", "3"),
                ("sm_active_count_min", "3"), ("spawnflags", "3")])

    # ---- doors: trigger_use (zombie_door) -> script_brushmodel slab(s) that sink into the floor ----
    for d in proj.get("doors", []):
        did = d["id"]
        t = d.get("trigger") or {}
        tc, th = t.get("center"), t.get("half")
        slabs = door_walls.get(did, [])
        if tc is None and slabs:
            w0 = slabs[0]
            tc, th = w0["center"], [w0["half"][0] + 56, w0["half"][1] + 56, 48]
        if tc is None:
            notes.append(f"Door {did}: no trigger box and no door wall in the project; not exported.")
            continue
        tz0 = tc[2] - th[2]
        flag = d.get("flag") or ("enter_" + did)
        W.entity([("classname", "trigger_use"), ("script_flag", flag), ("target", did), ("targetname", "zombie_door"),
                  ("zombie_cost", str(int(d.get("price", 1000)))), ("cursorhint", "HINT_ACTIVATE")],
                 [W.aabb(tc[0] - th[0], tc[1] - th[1], tz0, tc[0] + th[0], tc[1] + th[1], tz0 + max(96.0, 2 * th[2]), "trigger", 64)])
        made = 0
        for w in slabs:
            z0, z1 = wall_z(w, "box")
            W.entity([("classname", "script_brushmodel"), ("DYNAMICPATH", "1"), ("script_string", "move"),
                      ("script_vector", fvec((0, 0, -((z1 - z0) + 16)))), ("script_transition_time", "2.0"), ("targetname", did),
                      ("shadow_casting", "1"), ("spawnflags", "1")],
                     [W.box((w["center"][0], w["center"][1], (z0 + z1) / 2), (w["half"][0], w["half"][1], (z1 - z0) / 2), w.get("yaw", 0), args.door_mat)])
            made += 1
        if not made:     # no door wall: a 16-thick slab across the trigger's long side, 192 high
            fz = tz0
            if th[0] >= th[1]:
                sc, sh = (tc[0], tc[1], fz + 96), (th[0], 8, 96)
            else:
                sc, sh = (tc[0], tc[1], fz + 96), (8, th[1], 96)
            W.entity([("classname", "script_brushmodel"), ("DYNAMICPATH", "1"), ("script_string", "move"),
                      ("script_vector", fvec((0, 0, -208))), ("script_transition_time", "2.0"), ("targetname", did),
                      ("shadow_casting", "1"), ("spawnflags", "1")], [W.box(sc, sh, 0, args.door_mat)])
            made = 1
            notes.append(f"Door {did}: the project has no door wall for it; a plain slab was made from its trigger box. Check its size.")
        W.count("doors")
        W.count("door_slabs", made)
        sidecar["doors"].append({"id": did, "price": d.get("price"), "flag": flag, "zone_a": d.get("zone_a"), "zone_b": d.get("zone_b"), "slabs": made})

    # ---- wall-buys, PaP, box, other buys ----
    box_done = 0
    for b in proj.get("buys", []):
        kind, what, pos, yaw = b.get("kind", ""), b.get("what") or "", b["pos"], float(b.get("yaw", 0) or 0)
        rec = {"id": b["id"], "kind": kind, "what": what, "pos": pos, "yaw": yaw, "room": b.get("room")}
        if kind == "wall-buy":
            pref = "spawnable_weapon_" + what
            if what in STOCK_WALLBUY and has_prefab(pref):
                # stock prefab: origin on the floor at the wall face (gen_map: x = wall face + 1.5, z = 0), angles = our yaw
                W.prefab(pref, (pos[0], pos[1], floor_of(b.get("room"), pos[2] - 56)), yaw)
                rec["as"] = "prefab " + pref
                W.count("wallbuys_prefab")
            else:
                tgt = f"bw_wallbuy_{b['id']}"
                # the two structs a stock wall-buy prefab holds (gen_map.py's extra wall weapons): the buy point and,
                # 2 units to its left, the struct the gun model hangs on. Model from the owner's wall_weapons sheets.
                model = guns.get(what, "")
                W.struct([("angles", f"0 {fmt(yaw)} 0"), ("origin", fvec(pos)), ("target", tgt), ("targetname", "weapon_upgrade"),
                          ("zombie_weapon_upgrade", what or "none")])
                side = (-2 * math.cos(math.radians(yaw)), -2 * math.sin(math.radians(yaw)))
                mk = [("angles", f"0 {fmt(yaw)} 0")] + ([("model", model)] if model else []) + [
                    ("origin", fvec((pos[0] + side[0], pos[1] + side[1], pos[2] - 2))), ("targetname", tgt)]
                if not model:
                    mk.append(("_bw_note", "set the 'model' key to the gun's world model"))
                W.struct(mk)
                rec["as"] = "weapon_upgrade struct + model " + (model or "(MISSING)")
                W.count("wallbuys_struct")
        elif kind in ("pap", "pack-a-punch", "packapunch"):
            W.prefab("vending_weapon_upgrade_spawnable", (pos[0], pos[1], pos[2]), yaw)
            rec["as"] = "prefab vending_weapon_upgrade_spawnable"
            W.count("pap")
        elif kind in ("mystery box", "box", "magic box"):
            # the owner's maps: a zbarrier box + its start_chest struct (one stock spot; extra spots get their own name)
            name = "start_chest" if box_done == 0 else f"bw_chest_{box_done + 1}"
            W.entity([("classname", "zbarrier_zmcore_MagicBox"), ("angles", f"0 {fmt(yaw)} 0"), ("origin", fvec(pos)),
                      ("script_noteworthy", name + "_zbarrier"), ("barrieranimtime", "0"), ("showalternatemodel", "0"),
                      ("showupgradedmodel", "0"), ("type", "zmcore_MagicBox"),
                      ("zbarrierboardanim1", "o_zombie_magic_box_fake_idle_twitch_a"), ("zbarrierboardanim2", "o_zombie_magic_box_leave"),
                      ("zbarrierboardanim3", "o_zombie_magic_box_close"), ("zbarrierboardanim4", "o_zombie_magic_box_teddy_rise"),
                      ("zbarrierboardanim5", "o_zombie_magic_box_teddy_rise"), ("zbarrierboardmodel1", "p6_anim_zm_magic_box_fake"),
                      ("zbarrierboardmodel2", "p6_anim_zm_magic_box"), ("zbarrierboardmodel3", "p6_anim_zm_magic_box"),
                      ("zbarrierboardmodel4", "tag_origin"), ("zbarrierboardmodel5", "tag_origin"), ("zbarriernumboards", "5"),
                      ("zbarriertearanim1", "o_zombie_magic_box_fake_idle_twitch_b"), ("zbarriertearanim2", "o_zombie_magic_box_arrive"),
                      ("zbarriertearanim3", "o_zombie_magic_box_open"), ("zbarriertearanim4", "o_zombie_magic_box_weapon_rise"),
                      ("zbarriertearanim5", "o_zombie_magic_box_weapon_dual_rise")])
            W.struct([("angles", f"0 {fmt(yaw)} 0"), ("origin", fvec(pos)), ("script_noteworthy", name), ("targetname", "treasure_chest_use"),
                      ("zombie_cost", str(int(b.get("price") or 950)))])
            box_done += 1
            rec["as"] = "zbarrier_zmcore_MagicBox + treasure_chest_use"
            W.count("boxes")
        elif kind in ("power", "power switch"):
            W.prefab("power_switch", (pos[0], pos[1], pos[2] + 1), yaw)
            rec["as"] = "prefab power_switch"
            W.count("power")
        else:
            W.struct([("angles", f"0 {fmt(yaw)} 0"), ("origin", fvec(pos)), ("targetname", "bw_buy_spot"), ("script_noteworthy", kind or "buy"),
                      ("script_string", what), ("zombie_cost", str(int(b.get("price") or 0))), ("_bw_note", f"Blackwing buy '{kind}' {what}: build in Radiant")])
            rec["as"] = "script_struct bw_buy_spot"
            W.count("buys_other")
        sidecar["buys"].append(rec)

    # ---- perks ----
    for p in proj.get("perks", []):
        pid = (p.get("perk") or "").lower()
        words = {pid, pid.replace("_", ""), (p.get("name") or "").lower().replace(" ", "_"), (p.get("name") or "").lower().replace(" ", "").replace("-", "")}
        stock = next((STOCK_PERK[w] for w in words if w in STOCK_PERK), None)
        west = next(("vending_%s_struct" % w for w in sorted(words) if w and "vending_%s_struct" % w in west_names), None)
        rec = {"id": p["id"], "perk": pid, "name": p.get("name"), "pos": p["pos"], "yaw": p.get("yaw", 0), "room": p.get("room")}
        if stock and has_prefab(stock):
            W.prefab(stock, p["pos"], float(p.get("yaw", 0) or 0))
            rec["as"] = "prefab " + stock
            W.count("perks_prefab")
        elif west:
            W.prefab(west, p["pos"], float(p.get("yaw", 0) or 0), path=WEST_PREFAB_PATH)
            rec["as"] = "prefab %s/%s (West perks)" % (WEST_PREFAB_PATH, west)
            W.count("perks_prefab_west")
        else:
            W.struct([("angles", "0 %s 0" % fmt(p.get("yaw", 0) or 0)), ("origin", fvec(p["pos"])), ("targetname", "bw_perk_spot"),
                      ("script_noteworthy", pid), ("script_string", p.get("name") or pid), ("_color", "0 1 1"),
                      ("_bw_note", f"custom perk {p.get('name') or pid}: no stock vending prefab; the map's perk script / West perk prefab goes here")])
            rec["as"] = "script_struct bw_perk_spot"
            W.count("perks_struct")
        sidecar["perks"].append(rec)

    # ---- props ----
    props_as = getattr(args, "props_as", None) or ("script_model" if getattr(args, "kind", "map") == "prefab" else "misc_model")
    sidecar["props_as"] = props_as
    sidecar["xmodels"] = {}
    sidecar["props_unmapped"] = {}
    if not args.no_props:
        mm = bo3_model_map.load()
        for pr in proj.get("props", []):
            m, how = bo3_model_map.resolve(pr, mm)
            if not m:
                W.count("props_no_bo3_model")
                k7 = pr.get("bo7_model") or "(no model)"
                sidecar["props_unmapped"][k7] = sidecar["props_unmapped"].get(k7, 0) + 1
                continue
            keys = [("classname", props_as), ("angles", "0 %s 0" % fmt(pr.get("yaw", 0) or 0)), ("model", m), ("origin", fvec(pr["pos"]))]
            if props_as == "script_model":
                keys.append(("targetname", "bw_prop"))
            sc = float(pr.get("scale", 1.0) or 1.0)
            if abs(sc - 1.0) > 1e-3:
                keys.append(("modelscale", fmt(sc)))
            W.entity(keys)
            W.count("props")
            W.count("props_" + how.split(":")[0].rstrip("?") + ("_unverified" if how.endswith("?") else ""))
            sidecar["xmodels"][m] = sidecar["xmodels"].get(m, 0) + 1

    # ---- teleport pads (levels without stairs) ----
    for pd in proj.get("pads", []) or []:
        a, b = f"bw_pad_{pd['id']}_a", f"bw_pad_{pd['id']}_b"
        W.struct([("origin", fvec(pd["a"])), ("targetname", a), ("target", b), ("script_noteworthy", "bw_teleport_pad"), ("_color", "0 0 1"),
                  ("_bw_note", "teleport pad (no stairs between levels): build stairs or a teleporter")])
        W.struct([("origin", fvec(pd["b"])), ("targetname", b), ("target", a), ("script_noteworthy", "bw_teleport_pad"), ("_color", "0 0 1")])
        W.count("pads")
        sidecar["pads"].append(pd)

    # ---- global volumes (as the owner's maps have them) + one reflection probe per zone ----
    for cls, mat, extra, layer in () if is_prefab else (
            ("volume_sun", "sun_volume", [("grid_density", "32"), ("shadowBiasScale", "1"), ("shadowSplitDistance", "2000"), ("streamLighting", "1"),
                                          ("ssi1", "default_day"), ("ssi2", "default_day")], None),
            ("umbra_volume", "umbra_volume", [], None),
            ("volume_fpstool", "volume_fpstool", [], None),
            ("volume_exposure", "exposure_volume", [("blend_maxs", "0 0 0"), ("blend_mins", "0 0 0"), ("ev", "8"), ("evmax", "8.5"), ("evmin", "7.5"),
                                                    ("secondsLerpToDarker", "1"), ("secondsLerpToLighter", "1"), ("AUTO_PRIORITY", "1"), ("BANK_1", "1"),
                                                    ("priority", "1"), ("spawnflags", "2049")], "000_Global/Lights")):
        W.entity([("classname", cls)] + extra, [W.aabb(BX0, BY0, BZ0, BX1, BY1, BZ1, mat, 32)], layer=layer)
    for z in ([] if is_prefab else zones):
        zr = max((r for r in rooms if r["zone"] == z), key=lambda r: (r["bounds"]["x1"] - r["bounds"]["x0"]) * (r["bounds"]["y1"] - r["bounds"]["y0"]))
        b = zr["bounds"]
        W.entity([("classname", "reflection_probe"), ("origin", fvec(((b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, float(b.get("floor_z", 0)) + 80))),
                  ("radius", "1024"), ("ao_power", "2"), ("ao_range", "16"), ("ao_strength", "1"), ("blend_maxs", "3 3 3"), ("blend_mins", "3 3 3"),
                  ("box", "1"), ("client_server", "ClientSide"), ("debugColor", "1 1 1"), ("debug_render_index_x", "64"), ("exploderFade", "1"),
                  ("grid_density", "16"), ("high_detail", "1"), ("in_play_space", "1"), ("name", "probe_" + z), ("placement_offset", "72"),
                  ("size_max", "72 72 72"), ("size_min", "72 72 72")])
        W.count("probes")

    # ---- zone links for the map's GSC ----
    links, seen = [], set()
    for d in proj.get("doors", []):
        za, zb = d.get("zone_a"), d.get("zone_b")
        flag = d.get("flag") or ("enter_" + d["id"])
        if not za or not zb or za == zb:
            notes.append(f"Door {d['id']} ({d.get('price')}) has both sides in zone '{za}': it opens nothing in BO3 zones; "
                         "split the zone in Radiant or leave it as a plain door.")
            continue
        links.append((za, zb, flag, "door " + d["id"]))
        seen.add(frozenset((za, zb)))

    def touch(a, b, gap=48):
        A, B = a["bounds"], b["bounds"]
        if abs(float(A.get("floor_z", 0)) - float(B.get("floor_z", 0))) > 96:
            return False
        return not (A["x1"] + gap < B["x0"] or B["x1"] + gap < A["x0"] or A["y1"] + gap < B["y0"] or B["y1"] + gap < A["y0"])
    for i, a in enumerate(rooms):
        for b in rooms[i + 1:]:
            pair = frozenset((a["zone"], b["zone"]))
            if a["zone"] != b["zone"] and pair not in seen and touch(a, b):
                seen.add(pair)
                links.append((a["zone"], b["zone"], "always_on", f"rooms {a['id']} / {b['id']} touch, no door"))
    gsc = ["// zone_links.gsc - written by tools/export_to_bo3.py for '%s'. Paste into the map's .gsc." % key,
           "// usage: level.zone_manager_init_func = &bw_zone_init;  then  zm_zonemgr::manage_zones( \"%s\" ) runs as usual." % start_zone,
           "// 'always_on' links are rooms of different zones that touch with no door: check each one in Radiant.",
           "function bw_zone_init()", "{", "\tlevel flag::init( \"always_on\" );", "\tlevel flag::set( \"always_on\" );"]
    for za, zb, flag, why in links:
        gsc.append(f"\tzm_zonemgr::add_adjacent_zone( \"{za}\", \"{zb}\", \"{flag}\" );    // {why}")
    gsc += ["}", ""]
    sidecar["zone_links"] = [{"a": a, "b": b, "flag": f, "why": w} for a, b, f, w in links]
    sidecar["start_zone"] = start_zone
    sidecar["zones"] = zones
    return W, notes, sidecar, "\n".join(gsc), (BX0, BY0, BZ0, BX1, BY1, BZ1), prefab_dir


# ---------------------------------------------------------------- validation ----
FACE_RE = re.compile(r"^\(\s*(\S+)\s+(\S+)\s+(\S+)\s*\)\s+\(\s*(\S+)\s+(\S+)\s+(\S+)\s*\)\s+\(\s*(\S+)\s+(\S+)\s+(\S+)\s*\)\s+(\S+)((?:\s+\S+)*)$")


def parse_map(text):
    """-> (header lines, [entity dict {keys: [(k, v)], brushes: [[(p0,p1,p2,mat,ntail)]], meshes: n}]). Raises on bad structure."""
    lines = text.splitlines()
    i, header, ents = 0, [], []
    while i < len(lines) and not lines[i].startswith("// entity"):
        header.append(lines[i]); i += 1
    expect = 0
    while i < len(lines):
        ln = lines[i].strip()
        if not ln:
            i += 1; continue
        m = re.match(r"^// entity (\d+)$", ln)
        if not m:
            raise ValueError(f"line {i + 1}: expected '// entity N', got {ln[:60]!r}")
        if int(m.group(1)) != expect:
            raise ValueError(f"line {i + 1}: entity number {m.group(1)}, expected {expect}")
        expect += 1
        i += 1
        if lines[i].strip() != "{":
            raise ValueError(f"line {i + 1}: entity does not open with '{{'")
        i += 1
        ent = {"keys": [], "brushes": [], "meshes": 0}
        while True:
            ln = lines[i].strip()
            if ln == "}":
                i += 1; break
            mb = re.match(r"^// brush (\d+)$", ln)
            if mb:
                i += 1
                if lines[i].strip() != "{":
                    raise ValueError(f"line {i + 1}: brush does not open with '{{'")
                depth, faces, mesh = 1, [], False
                i += 1
                while depth:
                    s = lines[i].strip()
                    if s == "{" or s.endswith("{"):
                        depth += 1
                    elif s == "}":
                        depth -= 1
                    elif s == "mesh":
                        mesh = True
                    elif s.startswith("("):
                        fm = FACE_RE.match(s)
                        if fm and not mesh:
                            g = [float(x) for x in fm.groups()[:9]]
                            faces.append((tuple(g[0:3]), tuple(g[3:6]), tuple(g[6:9]), fm.group(10), len(fm.group(11).split())))
                    i += 1
                if mesh:
                    ent["meshes"] += 1
                else:
                    ent["brushes"].append(faces)
                continue
            kv = re.match(r'^"([^"]*)"\s+"([^"]*)"$', ln)
            if kv:
                ent["keys"].append((kv.group(1), kv.group(2)))
            elif not (ln.startswith("guid ") or ln.startswith("layer ")):
                raise ValueError(f"line {i + 1}: unexpected {ln[:60]!r}")
            i += 1
        ents.append(ent)
    return header, ents


def _sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def _dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def check_brush(faces):
    """6 planes, none degenerate, the brush centre on the same side of every plane (gen_map's winding: normal points in)."""
    if len(faces) < 4:
        return "fewer than 4 faces"
    pts = [p for f in faces for p in f[:3]]
    c = tuple(sum(p[k] for p in pts) / len(pts) for k in range(3))
    sides = []
    for f in faces:
        n = _cross(_sub(f[1], f[0]), _sub(f[2], f[0]))
        ln = math.sqrt(_dot(n, n))
        if ln < 1e-6:
            return "degenerate plane"
        sides.append(_dot(n, _sub(c, f[0])) / ln)
    if all(s > 1e-3 for s in sides):
        return None
    if all(s < -1e-3 for s in sides):
        return "inverted winding"
    return "centre not inside all planes (flat or broken brush)"


def validate(text, compare_path, sidecar_counts):
    rep = {"ok": True, "problems": [], "checks": {}}
    header, ents = parse_map(text)
    rep["checks"]["entities"] = len(ents)
    rep["checks"]["world_brushes"] = len(ents[0]["brushes"])
    bad = {}
    nb = 0
    tails = set()
    for e in ents:
        for b in e["brushes"]:
            nb += 1
            err = check_brush(b)
            if err:
                bad[err] = bad.get(err, 0) + 1
            for f in b:
                tails.add(f[4])
    rep["checks"]["brushes"] = nb
    if bad:
        rep["ok"] = False
        rep["problems"].append(f"bad brushes: {bad}")
    if tails != {13}:      # "256 256 0 0 0 0 lightmap_gray 16384 16384 0 0 0 0": 13 tokens after the material, as the owner's maps
        rep["ok"] = False
        rep["problems"].append(f"face lines carry {sorted(tails)} tokens after the material (the owner's maps: 13)")
    if text.count("{") != text.count("}"):
        rep["ok"] = False
        rep["problems"].append("unbalanced braces")
    cls = {}
    for e in ents:
        c = dict(e["keys"]).get("classname", "?")
        cls[c] = cls.get(c, 0) + 1
    rep["checks"]["classnames"] = dict(sorted(cls.items(), key=lambda kv: -kv[1]))
    if ents[0]["keys"][0] != ("classname", "worldspawn"):
        rep["ok"] = False
        rep["problems"].append("entity 0 is not worldspawn")
    # door wiring: every zombie_door targets at least one script_brushmodel with that targetname
    names = {}
    for e in ents:
        k = dict(e["keys"])
        if k.get("classname") == "script_brushmodel":
            names[k.get("targetname")] = names.get(k.get("targetname"), 0) + 1
    for e in ents:
        k = dict(e["keys"])
        if k.get("targetname") == "zombie_door" and not names.get(k.get("target")):
            rep["ok"] = False
            rep["problems"].append(f"zombie_door {k.get('target')} has no slab")
    # spawner wiring: each zone volume's target names spawner structs that exist
    targets = {}
    for e in ents:
        k = dict(e["keys"])
        if k.get("classname") == "script_struct" and k.get("script_noteworthy") in ("riser_location", "dog_location", "spawn_location"):
            targets[k.get("targetname")] = targets.get(k.get("targetname"), 0) + 1
    empty = [dict(e["keys"]).get("targetname") for e in ents if dict(e["keys"]).get("classname") == "info_volume"
             and not targets.get(dict(e["keys"]).get("target"))]
    rep["checks"]["zones_without_zombie_spawns"] = empty
    # comparison with a real map of the owner's
    if compare_path and os.path.isfile(compare_path):
        with open(compare_path, encoding="utf-8", errors="replace") as f:
            rtext = f.read()
        rhead, rents = parse_map(rtext)
        cmpr = {"file": compare_path, "header_same_first_line": rhead[:1] == header[:1]}
        rtails = {f[4] for e in rents for b in e["brushes"] for f in b}
        cmpr["face_numbers_real"] = sorted(rtails)
        if rtails != tails:
            rep["ok"] = False
            rep["problems"].append(f"face token count differs from the real map ({sorted(tails)} vs {sorted(rtails)})")
        rbad = sum(1 for e in rents for b in e["brushes"] if check_brush(b))
        cmpr["real_brushes_failing_our_check"] = rbad
        cmpr["real_brushes"] = sum(len(e["brushes"]) for e in rents)

        def keysets(es):
            out = {}
            for e in es:
                k = dict(e["keys"])
                sig = (k.get("classname"), k.get("script_noteworthy") if k.get("classname") == "script_struct" else k.get("targetname") if k.get("classname") == "trigger_use" else "")
                if k.get("classname") == "script_struct" and k.get("targetname", "").endswith("_respawn_spots"):
                    sig = ("script_struct", "<respawn spot>")
                if k.get("classname") == "script_struct" and k.get("targetname") == "player_respawn_point" and k.get("script_noteworthy") != "start_room":
                    sig = ("script_struct", "<zone respawn point>")
                out.setdefault(sig, set()).update(k.keys())
            return out
        ours, real = keysets(ents), keysets(rents)
        diffs = {}
        for sig in sorted(set(ours) & set(real), key=str):
            missing = sorted(real[sig] - ours[sig])
            if missing:
                diffs["/".join(x for x in sig if x)] = missing
        cmpr["shared_entity_kinds"] = len(set(ours) & set(real))
        cmpr["keys_real_has_we_lack"] = diffs
        cmpr["kinds_only_in_real"] = sorted("/".join(x for x in s if x) for s in set(real) - set(ours))
        rep["compare"] = cmpr
        if rbad:
            rep["problems"].append(f"{rbad} brushes of the real map fail the winding check (check is stricter than Radiant)")
    rep["checks"]["export_counts"] = sidecar_counts
    return rep


def build_parser():
    ap = argparse.ArgumentParser(description="Blackwing Map Maker project -> BO3 Radiant .map (whole map or prefab)")
    ap.add_argument("project", nargs="+", help="project key(s) in data/maps (e.g. imp_harvest_lf_v2) or a .json path")
    ap.add_argument("--kind", choices=("map", "prefab"), default="map",
                    help="map = a whole Radiant map (+ sun / probes / actor spawners); prefab = map_source/_prefabs/blackwing/<key>.map "
                         "to import into an existing map (layout + gameplay entities only)")
    ap.add_argument("--props-as", choices=("misc_model", "script_model"), default=None,
                    help="prop entity class (default: misc_model for --kind map, script_model for --kind prefab)")
    ap.add_argument("--name", help="output map name (default zm_bw_<key>; prefab: <key>)")
    ap.add_argument("--wall-mat", default="core_corrugated_metal_dark", help="material for visible walls (stock T7 material; 'caulk' = invisible)")
    ap.add_argument("--floor-mat", default="t7_metal_floor_square_pattern_01", help="material for floors and platforms")
    ap.add_argument("--ceiling-mat", default="caulk", help="material for ceilings (with --ceilings)")
    ap.add_argument("--clip-mat", default="clip", help="material for clip-only walls")
    ap.add_argument("--door-mat", default="t7_wood_beam_worn_oak", help="material for door slabs")
    ap.add_argument("--ceilings", action="store_true", help="also write a ceiling slab per room")
    ap.add_argument("--imported-as", choices=("wall", "clip"), default="wall", help="mesh-imported walls (Mustafar): textured or clip")
    ap.add_argument("--height", choices=("box", "band"), default="box", help="wall height from the wall box (BO3 source) or the BO7 collision band")
    ap.add_argument("--auto-spawn", default="riser_location", help="zombie spawn kind for 'auto' spawns")
    ap.add_argument("--no-props", action="store_true", help="skip props")
    ap.add_argument("--compare", default=DEFAULT_COMPARE, help="a real BO3 .map to compare structure with (read only)")
    ap.add_argument("--out-root", default=OUT_ROOT)
    return ap


def zone_snippet(key, name, side, kind):
    """the lines to add to the map's .zone (+ what the .gsc needs), as a text file next to the export"""
    L = ["// %s_add_to_zone.zone - written by tools/export_to_bo3.py for '%s' (%s). Merge into the map's zone_source\\<map>.zone." % (name, key, kind),
         "// Props are %s entities." % side.get("props_as", "misc_model")]
    if side.get("props_as") == "script_model":
        L.append("// script_models need their xmodel in the zone (misc_models are pulled in by the map compile):")
        for m in sorted(side.get("xmodels") or {}):
            L.append("xmodel,%s" % m)
    else:
        L.append("// misc_model props are compiled into the map: no xmodel lines needed. Models used: " + ", ".join(sorted(side.get("xmodels") or {})))
    west = [p for p in side.get("perks", []) if "West perks" in p.get("as", "")]
    if west:
        L.append("// West perk prefabs placed (%s): add that perk pack's own zone lines / scripts as its readme says." % ", ".join(p["perk"] for p in west))
    L += ["", "// ---- the map's .gsc ----",
          "// 1. paste zone_links.gsc (function bw_zone_init) and set  level.zone_manager_init_func = &bw_zone_init;  before zm_usermap::main()",
          "// 2. start zone for zm_zonemgr::manage_zones: \"%s\"" % side.get("start_zone"),
          "// 3. doors are stock zombie_door triggers (zombie_cost, script_flag): no extra script needed",
          "// 4. bw_perk_spot / bw_buy_spot / bw_teleport_pad structs are markers for things BO3 has no stock prefab for (see README)"]
    return "\n".join(L) + "\n"


def run(argv=None, log=print):
    """export each project; -> [result dict: key, map, out_dir, ok, counts, problems, kind]"""
    args = build_parser().parse_args(argv)
    root = os.path.abspath(args.out_root)
    if os.path.normcase(root) != os.path.normcase(os.path.abspath(OUT_ROOT)) and not os.path.normcase(root).startswith(os.path.normcase(os.path.abspath(OUT_ROOT)) + os.sep):
        raise SystemExit(f"--out-root must be under {OUT_ROOT}")
    results = []
    for pa in args.project:
        proj, src = load_project(pa)
        key = re.sub(r"[^A-Za-z0-9_]", "_", os.path.splitext(os.path.basename(src))[0])
        default_name = key if args.kind == "prefab" else "zm_bw_" + key
        name = args.name if (args.name and len(args.project) == 1) else default_name
        out_dir = os.path.join(root, key)
        map_dir = os.path.join(out_dir, PREFAB_SUBDIR) if args.kind == "prefab" else out_dir
        os.makedirs(map_dir, exist_ok=True)
        W, notes, side, gsc, bounds, prefab_dir = export(proj, key, args)
        text = W.text()
        map_path = os.path.join(map_dir, name + ".map")
        with open(map_path, "w", encoding="ascii", errors="replace", newline="\r\n") as f:
            f.write(text)
        with open(map_path, encoding="ascii") as f:     # read back what is on disk
            back = f.read()
        rep = validate(back, args.compare if args.kind == "map" else None, W.stats)
        rep["map"] = map_path
        with open(os.path.join(out_dir, "zone_links.gsc"), "w", encoding="ascii", errors="replace", newline="\r\n") as f:
            f.write(gsc)
        side["counts"] = W.stats
        side["bounds"] = bounds
        side["source"] = src
        side["prefab_dir"] = prefab_dir
        side["kind"] = args.kind
        side["map"] = map_path
        with open(os.path.join(out_dir, name + "_add_to_zone.zone"), "w", encoding="ascii", errors="replace", newline="\r\n") as f:
            f.write(zone_snippet(key, name, side, args.kind))
        with open(os.path.join(out_dir, "export_info.json"), "w", encoding="utf-8") as f:
            json.dump(side, f, indent=1)
        with open(os.path.join(out_dir, "validation.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1, default=list)
        write_readme(out_dir, name, key, proj, src, W.stats, notes, side, rep, args)
        log(f"[export_to_bo3] {key} ({args.kind}): {map_path}")
        log("  counts: " + ", ".join(f"{k} {v}" for k, v in sorted(W.stats.items())))
        log(f"  validation: {'OK' if rep['ok'] else 'PROBLEMS'} - {rep['checks']['entities']} entities, {rep['checks']['brushes']} brushes"
            + ("; " + "; ".join(rep["problems"]) if rep["problems"] else ""))
        if "compare" in rep:
            c = rep["compare"]
            log(f"  compare vs {os.path.basename(c['file'])}: {c['shared_entity_kinds']} shared entity kinds, missing keys {c['keys_real_has_we_lack'] or 'none'}")
        results.append({"key": key, "kind": args.kind, "map": map_path, "out_dir": out_dir, "ok": rep["ok"],
                        "problems": rep["problems"], "counts": dict(W.stats)})
    return results


def main(argv=None):
    res = run(argv)
    return 0 if all(r["ok"] for r in res) else 1


def write_readme(out_dir, name, key, proj, src, stats, notes, side, rep, args):
    custom_perks = [p for p in side["perks"] if p["as"].startswith("script_struct")]
    struct_buys = [b for b in side["buys"] if "struct" in b["as"] or "MISSING" in b["as"]]
    L = [f"# {name}.map - BO3 Radiant export of '{key}'", "",
         f"Source: `{src}` ({proj.get('title') or ''}). Written by `tools/export_to_bo3.py`. Coordinates are BO3 units, unchanged.",
         "Nothing here was compiled; open it in Radiant (BO3 mod tools) and finish the list below.", "",
         "## Files", (f"- `map_source/_prefabs/blackwing/{name}.map` - a Radiant PREFAB (iwmap 4): layout + gameplay entities, "
                      "no sun / volumes / probes / actor spawners" if args.kind == "prefab" else
                      f"- `{name}.map` - the Radiant map (iwmap 4, the same text format as the owner's map_source/zm maps)"),
         "- `zone_links.gsc` - `add_adjacent_zone` lines for the map script (doors + touching rooms)",
         f"- `{name}_add_to_zone.zone` - xmodel lines for the props (script_model) + the .gsc steps",
         "- `export_info.json` - what became what (buys, perks, doors, pads, zones)", "- `validation.json` - parse-back + comparison report", "",
         "## Exported", ""]
    for k, v in sorted(stats.items()):
        L.append(f"- {k}: {v}")
    L += ["", f"Start zone: `{side['start_zone']}` ({len(side['zones'])} zones). Validation: {'OK' if rep['ok'] else 'PROBLEMS: ' + '; '.join(rep['problems'])}.", "",
          "## Finish in Radiant", "",
          ("1. PREFAB: copy the folder `map_source\\_prefabs\\blackwing\\` into `<Black Ops III install>\\map_source\\_prefabs\\` "
           "(this PC: D:\\SteamLibrary\\steamapps\\common\\Call of Duty Black Ops III 455130). In Radiant open your map, then "
           "File > Import Prefab... (or drag it from the Prefab Browser, _prefabs/blackwing) and set its origin to 0 0 0 so the "
           "coordinates stay the Map Maker's (= BO3 units). Right-click > Prefab > Stamp to edit the pieces. The map you import "
           "into keeps its own sun / lights / actor spawners and needs only ONE info_player_start: delete the prefab's if it has one."
           if args.kind == "prefab" else
           "1. Copy the .map to `<BO3 mod tools>\\map_source\\zm\\` (or into a usermaps map's map_source), open it in Radiant."),
          f"2. Walls are plain `{args.wall_mat}` boxes, floors `{args.floor_mat}`, clip walls `{args.clip_mat}`. Retexture / replace with real geometry and prefabs; add caulk on hidden faces.",
          "3. Ceilings / roofs / sky: " + ("ceiling slabs were written (caulk)." if args.ceilings else "none written (use --ceilings for slabs); outdoor areas need a sky brush box."),
          "4. Lights: only global volumes and one reflection probe per zone are placed. Add lights, then bake.",
          "5. Doors: each `zombie_door` trigger moves its slab(s) 16 units below the floor on open. Change script_vector for slide / rise doors and give the slab a door material.",
          "6. Zones: paste `zone_links.gsc` into the map .gsc; check every `always_on` link (rooms that merely touch). Start zone = " + f"`{side['start_zone']}` (manage_zones).",
          "7. Navmesh: zombies need a navmesh / path nodes over every floor (bake in Radiant / the linker).",
          "8. Zombie spawns are script_structs only (riser / dog); move any that sit in walls. The two actor_spawner entities sit above the play space as in the owner's maps.",
          "9. Barricade windows are not in the Map Maker format: add `barricade_reciever_wood` prefabs where zombies should break in.",
          f"10. Props are {side.get('props_as')} entities; names come from the prop's bo3_model or data\\bo3_export\\model_map.json "
          "(BO7 / look-alike name -> BO3 xmodel). script_models need the xmodel lines from `*_add_to_zone.zone`. `modelscale` is set when the scale is not 1."
          + (" Unmapped props (skipped; add them to model_map.json 'manual'): " + json.dumps(side.get("props_unmapped"))
             if side.get("props_unmapped") else ""),
          "11. Compile / link the map yourself in the BO3 Mod Tools launcher (this export never runs the linker)."]
    if struct_buys:
        L += ["", "## Wall-buys / buys without a stock prefab", "",
              "Written as the two structs a wall-buy prefab holds (weapon_upgrade + model struct, gun model from the owner's "
              "wall_weapons sheets). The weapon must be in the map's weapon table / zone; add a chalk outline decal on the wall.", ""]
        for b in struct_buys:
            L.append(f"- {b['id']} {b['kind']} `{b['what']}` at {b['pos']} yaw {b['yaw']} (room {b['room']}): {b['as']}")
    if custom_perks:
        L += ["", "## Custom perks (no stock vending prefab: `bw_perk_spot` structs)", "",
              "Place the map's own perk machine (perk card script / West perk prefab) on each spot:", ""]
        for p in custom_perks:
            L.append(f"- {p['id']} `{p['perk']}` {p['name']} at {p['pos']} yaw {p['yaw']} (room {p['room']})")
    if side["pads"]:
        L += ["", "## Teleport pads (levels with no stairs found)", "", "Each pad is a pair of `bw_teleport_pad` structs; build stairs, a lift or a teleporter:", ""]
        for pd in side["pads"]:
            L.append(f"- {pd['id']}: {pd['a']} -> {pd['b']} ({pd.get('why', '')})")
    if notes:
        L += ["", "## Notes from the export", ""] + [f"- {n}" for n in notes]
    c = rep.get("compare")
    if c:
        L += ["", "## Structure check against the owner's map", "",
              f"Compared with `{c['file']}`: {c['shared_entity_kinds']} entity kinds in common, face lines carry {c['face_numbers_real']} numbers in both. "
              f"Keys the real map has that this export leaves out: {json.dumps(c['keys_real_has_we_lack']) if c['keys_real_has_we_lack'] else 'none'}."]
    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
