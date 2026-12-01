"""prop_match.py - pick the BO7 props that look most like each BO3 prop / material, for the visible layer.

The visible layer of our BO3 -> BO7 map port (tools/bo3_map_to_bo7.py) rebuilds every BO3 room out of BO7's own
props: only models that Forge lists as loadable on the host map can be spawned there. This tool

  1. builds a BO7 PROP CATALOG per host map (name, bounds in game units, dominant colour, material kind,
     category, theme), from Forge's per-map list (mods\\forge_tool\\lua\\zm_builder_models_post.lua) and model
     exports made with GrayWolf (Settings > Paths, read-only use: its MCP server exports into
     <graywolf_out>; the game install is only read). <bo7_dump>\\mapzones exports are reused too.
  2. builds a BO3 CATALOG of the map's props and brush materials from <map_export>\\<map>
     (models\\*.obj + .mtl + textures, rooms\\*\\room.json; read only).
  3. scores every BO7 candidate for every BO3 prop / material (shape, size, category, colour, theme) and writes a
     mapping JSON that bo3_map_to_bo7.py reads with --prop-map (bo7 model + scale + yaw fix per BO3 model).
     Harvest Feast is a 1621 farm: theme "harvest" bans every Star Wars / sci-fi / modern-military prop.
  4. draws contact sheets (BO3 prop -> old pick -> new pick) and a before/after top-down for review.
  5. lists the BO7 props that make good WALL / FLOOR visuals over the invisible collision tiles.

Usage (py -3.12; Pillow needed for the colours and PNGs):
  py -3.12 tools\\prop_match.py names    --bo7map zm_sat_firefly          # Forge list -> candidate props + zones
  py -3.12 tools\\prop_match.py export   --bo7map zm_sat_firefly          # GrayWolf exports (long: zone loads)
  py -3.12 tools\\prop_match.py bo7cat   --bo7map zm_sat_firefly          # catalog from the exports
  py -3.12 tools\\prop_match.py bo3cat   --map harvest                    # BO3 catalog
  py -3.12 tools\\prop_match.py match    --map harvest --bo7map zm_sat_firefly --theme harvest
  py -3.12 tools\\prop_match.py render   --map harvest --bo7map zm_sat_firefly
  py -3.12 tools\\prop_match.py all      --map harvest --bo7map zm_sat_firefly --theme harvest   # bo7cat..render
  py -3.12 tools\\prop_match.py lookalike [--md <file.md>]   # 11-30: top BO3 models of Giant / Harvest / Mustafar /
        Blackwing -> BO7 stand-in + scale / yaw / confidence, gameplay landmarks, lights -> data\\prop_match\\
        lookalike_matches.json (+ lookalike_gameplay.json). Read with lookalike_match(bo3_name, host, min_conf).
Then:  py -3.12 tools\\bo3_map_to_bo7.py --map harvest_feast --prop-map data\\prop_match\\harvest_on_zm_sat_firefly.json
"""
import argparse, collections, colorsys, glob, json, math, os, re, struct, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
PROTO = bw_paths.workbench()
FORGE_LUA = os.path.join(bw_paths.kronos_mods(), "forge_tool", "lua", "zm_builder_models_post.lua")  # read only
EXPORT_ROOT = bw_paths.map_export()                                                         # read only
GW_EXE = bw_paths.graywolf()                                                                 # read-only use
GW_OUT = bw_paths.graywolf_out()                                                             # our exports
OLD_EXPORTS = [os.path.join(bw_paths.bo7_dump(), "mapzones", "zm_sat_firefly", "bo7", "models"),
               os.path.join(bw_paths.bo7_dump(), "zm_common", "bo7", "models")]              # read only
BO7_INSTALL = bw_paths.bo7_install()
OUT = os.path.join(PROTO, "data", "prop_match")
CM = 2.54            # GrayWolf writes Cast in centimetres (graywolf.json unit); game units are inches

# --------------------------------------------------------------------------------------------- names
# Not props: fx, character parts, guns, attachments, broken pieces, debris, decals, UI, vehicles' parts, tiny clutter.
NOT_PROP = re.compile(
    r"_destr|_s\d+_f\d+|_dmg|vfx|^c_|^body_|^head_|wpn_|^tm_|fxanim|_dyn(_|$)|_cine|^veh_|^fx_|decal|gib|debris|"
    r"^viewmodel|^vm_|_vm_|_wm_|_piece|chunk|_frag|shard|_lod\d|^ch_|hand_|_skin|_rig$|^p_|operator|camo|reticle|"
    r"_scope|_mag_|holo_|^ks_|^equip_|^offhand|^mp_|^br_|^dmz_|^jup_skydiving|trail|^clip\d|^collision|_coll$|"
    r"invisible|_shadow|_proxy|blood|_gore|corpse|skeleton|cable|_hanging_|cloth_sim|_sim$|_outline|_glow|"
    r"_hologram|_icon|_twig|^projectile|^ammo_|^att_|^tag_|^veh\d|^test|^streak|^eqp|^wm_|^weapon_|_mp$|"
    r"^lm_loot|^cer_|^ui_|_cig|_coin|_key_|_ticket|_pen$|_pencil|paper|_card_|viewhands|fullbody")

# Category rules: first match wins. (name regex, category)
CAT_RULES = [
    (r"(^|_)hay|straw", "hay"), (r"pumpkin|gourd|squash", "pumpkin"), (r"(^|_)corn(?!er)", "corn"),
    (r"scarecrow", "scarecrow"), (r"wheelbarrow|(^|_)carts?(_|$)|wagon", "cart"),
    (r"barrel|drum|keg|cask", "barrel"), (r"crate|box_wood|wooden_box|pallet", "crate"),
    (r"sack|_bag\b|burlap|grain", "sacks"), (r"basket|wicker", "basket"), (r"bucket|pail", "bucket"),
    (r"fence|railing|picket|gate", "fence"), (r"bench|pew", "bench"), (r"stool", "stool"),
    (r"chair|seat|armchair", "chair"), (r"(^|_)(table(?!t|ware)|desk|counter|workbench|lectern)", "table"),
    (r"shelf|rack|cabinet|cupboard|dresser|wardrobe|locker", "shelf"), (r"bed\b|bed_|mattress|cot_", "bed"),
    (r"lantern|lamp|light|torch|candle|chandelier|sconce", "light"), (r"well\b|well_", "well"),
    (r"dart|clock|painting|picture|frame|mirror|poster", "wall_decor"),
    (r"log|firewood|woodpile|wood_pile|lumber|plank|board_wood|timber", "woodpile"),
    (r"beam|post|pillar|column|support|pole", "post"), (r"wall|panel|plaster|brick|siding", "wall"),
    (r"floor|tile|rug|carpet|mat_", "floor"), (r"roof|shingle|thatch", "roof"), (r"stair|step|ladder", "stairs"),
    (r"door", "door"), (r"window|shutter", "window"), (r"stone|rock|boulder|cliff", "rock"),
    (r"tree|bush|shrub|foliage|plant|grass|hedge|vine|ivy|flower|fern", "plant"),
    (r"axe|shovel|rake|pitchfork|hoe|scythe|tool|anvil|saw", "tool"), (r"boat|canoe|rowboat", "boat"),
    (r"pot\b|pot_|vase|jar|urn|jug|pottery|clay", "vase"), (r"stove|oven|fireplace|hearth|cookfire|grill", "stove"),
    (r"tank|cylinder|canister|propane|gas_", "tank"), (r"generator|machine|engine|motor|pump", "machine"),
    (r"console|computer|monitor|server|terminal|screen|electronic|electrical|switch|radio", "electronics"),
    (r"tarp|cloth|curtain|fabric|blanket|tent|awning|banner|flag", "cloth"), (r"food|meat|bread|fruit|vegetable|apple", "food"),
    (r"trash|garbage|bin|dumpster", "trash"), (r"sign", "sign"), (r"statue|bust|sculpture|skull|bone", "statue"),
    (r"container|cargo|shipping", "container"), (r"pipe|duct|vent", "pipe"), (r"car\b|truck|van\b|bus\b|jeep", "vehicle"),
]
CAT_RULES = [(re.compile(r), c) for r, c in CAT_RULES]

# Themes: words in a BO7 name that say what world it belongs to.
THEME_WORDS = {
    "farm": r"farm|barn|hay|straw|pumpkin|corn|wheel|cart|wagon|wood|wooden|rustic|old|vintage|antique|wicker|"
            r"basket|burlap|sack|barrel|cask|keg|(^|_)log|plank|stone|(^|_)well|fence|scarecrow|rake|shovel|(^|_)axe|pitchfork|"
            r"lantern|candle|cabin|saloon|western|ranch|horse|stable|hut|village|medieval|castle|church|pew|clay|pot",
    "scifi": r"lava|tech|server|console|electronic|computer|monitor|screen|holo|reactor|scifi|space|cosmo|"
             r"ztron|alien|aether|dark_aether|lab_|laboratory|portal|_ray|laser|plasma|neon|cyber|robot|drone|"
             r"generator|capacitor|machine|turbine|antenna|satellite",
    "military": r"military|mil_|ammo|weapon|tactical|army|bunker|sandbag|hesco|jersey|barrier|concrete|missile|icbm|rocket|"
                r"helicopter|tank_|armor|plate_carrier|crate_military|radio_pack",
    "modern": r"plastic|office|modern|cafe|vending|atm|fridge|refrigerator|microwave|tv_|television|laptop|printer|"
              r"car_|truck|bus_|street|traffic|parking|gas_station|motel|diner|neon|led_|fluorescent|cooler|"
              r"dumpster|shopping|mall|store|commercial|resort|lockers|toilet|bathroom|shower|sink|electric|junction|"
              r"distribution|chain_link|chainlink|fluoresc|appliance|air_cond|sofa|couch|office|_tv|monitor|speaker|"
              r"cardboard|styrofoam|aluminum|plastic|traffic|road|asphalt|industrial|forklift|scaffold|cinder|jerry|fuel|"
              r"caution|construction|stainless|pool|disco|kbbq|meeting_room|suppressor|grenade|tablet|_emote",
    "starwars": r"_sw_|starwars|star_wars|jedi|sith|droid|clone|trooper|lightsaber|tie_|xwing|x_wing|mando|"
                r"tatooine|mustafar|imperial|rebel|hoth|endor|kashyyyk|naboo|hutt|jawa|ewok|speeder|blaster",
}
# every word must start a name part: "shutter" is not "hutt", "small" is not "mall"
THEME_WORDS = {k: re.compile(r"(?<![a-z])(?:%s)" % v) for k, v in THEME_WORDS.items()}
# A BO3 map's theme: which BO7 themes it likes (+) and bans (None).
MAP_THEMES = {
    # 12-01: giant was only setdefault()ed by lookalike.py / cmd_lookalike, so `match --theme giant` had no bans
    "giant": {"military": 0.6, "modern": 0.3, "scifi": 0.2, "farm": -0.3, "starwars": None},
    "harvest": {"farm": 1.0, "scifi": None, "starwars": None, "military": -1.0, "modern": -1.0},
    "blackwing": {"scifi": 1.0, "military": 0.4, "modern": 0.0, "farm": -0.6, "starwars": 0.5},
    "mustafar": {"scifi": 1.0, "military": 0.4, "starwars": 0.5, "farm": -0.5, "modern": -0.2},
}


def forge_sections():
    t = open(FORGE_LUA, encoding="utf-8").read()
    pool = t.split("pool=[==[", 1)[1].split("]==]", 1)[0].strip("\n").split("\n")
    a = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"; b = {c: i for i, c in enumerate(a)}
    secs = {}
    for name, _k, _n, c in re.findall(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9A-Za-z]*)"', t):
        secs[name] = [pool[b[c[j]] * 3844 + b[c[j + 1]] * 62 + b[c[j + 2]]] for j in range(0, len(c) - 2, 3)]
    return secs


def loadable(bo7map, secs=None):
    """Exactly what bo3_map_to_bo7.loadable() returns: Every mode + Zombies all maps + the map's own section."""
    secs = secs or forge_sections()
    if "Zombies: " + bo7map not in secs:
        sys.exit("Forge has no section for %s" % bo7map)
    return set(secs["Every mode"]) | set(secs["Zombies: all maps"]) | set(secs["Zombies: " + bo7map])


def category(name):
    for rx, c in CAT_RULES:
        if rx.search(name):
            return c
    return "misc"


def themes(name):
    return sorted(k for k, rx in THEME_WORDS.items() if rx.search(name))


# --------------------------------------------------------------------------------------------- GrayWolf (MCP)
class GrayWolf:
    """GrayWolf's own MCP server over stdio (GrayWolf.exe mcp). It only reads the install; exports go to GW_OUT."""

    def __init__(self):
        if not GW_EXE or not os.path.isfile(GW_EXE):
            raise bw_paths.PathMissing(bw_paths.missing_message("graywolf", "GrayWolf.exe", GW_EXE or None))
        env = dict(os.environ, GRAYWOLF_MCP_OUT=GW_OUT)
        os.makedirs(GW_OUT, exist_ok=True)
        self.p = subprocess.Popen([GW_EXE, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=env)
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "prop_match", "version": "1"}})
        self.p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); self.p.stdin.flush()

    def rpc(self, method, params):
        self.n += 1
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n").encode())
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("GrayWolf MCP closed")
            o = json.loads(line)
            if o.get("id") == self.n:
                return o

    def call(self, tool, args):
        r = self.rpc("tools/call", {"name": tool, "arguments": dict(args, install=BO7_INSTALL, game="bo7")})
        txt = "\n".join(c.get("text", "") for c in r.get("result", {}).get("content", []))
        try:
            return json.loads(txt)
        except ValueError:
            raise RuntimeError("%s: %s" % (tool, txt[:300]))

    def close(self):
        self.p.kill()


def cmd_names(a):
    """Candidate props loadable on the host map + the zone each one is exported from."""
    secs = forge_sections()
    ok = loadable(a.bo7map, secs)
    cand = sorted(n for n in ok if not NOT_PROP.search(n))
    # every prop the old regex table (bo3_map_to_bo7.py CATS / OVERRIDE) can pick competes too (and is drawn as "before")
    sys.path.insert(0, os.path.join(PROTO, "tools"))
    import importlib
    old = importlib.import_module("bo3_map_to_bo7")
    extra = {c for _cat, _rx, cs in old.CATS for c in cs} | set(old.OVERRIDE.values())
    cand = sorted(set(cand) | (extra & ok))
    os.makedirs(OUT, exist_ok=True)
    zpath = os.path.join(OUT, "bo7_zones.json")          # shared by all maps: name -> [asset name, zone]
    zones = json.load(open(zpath)) if os.path.isfile(zpath) else {}
    todo = [n for n in cand if n not in zones]
    print("%s: %d loadable, %d candidate props, %d need a zone lookup" % (a.bo7map, len(ok), len(cand), len(todo)))
    if todo:
        gw = GrayWolf()
        miss = []
        for i in range(0, len(todo), 120):
            part = todo[i:i + 120]
            r = gw.call("graywolf_find_assets", {"kinds": ["model"], "names": part, "limit": 5000})
            by = collections.defaultdict(list)
            for it in r["items"]:
                by[it["name"]].append(it)
            for n in part:
                if by.get(n):
                    zones[n] = [n, pick_zone(by[n], a.bo7map)]
                else:
                    miss.append(n)
        # names the index only knows with a prefix ("tm/<name>", "jph.._tml/<name>": tinted copies, same mesh)
        for i in range(0, len(miss), 40):
            part = miss[i:i + 40]
            r = gw.call("graywolf_find_assets", {"kinds": ["model"], "contains": part, "limit": 5000})
            for n in part:
                its = [it for it in r["items"] if it["name"].endswith("/" + n)]
                if its:
                    plain = [it for it in its if it["name"] == "tm/" + n] or its
                    z = pick_zone(plain, a.bo7map)
                    zones[n] = [next(it["name"] for it in plain if it["zone"].endswith(z + ".ff")), z]
                else:
                    zones[n] = [None, None]
        gw.close()
        json.dump(zones, open(zpath, "w"), indent=0, sort_keys=True)
    json.dump(cand, open(os.path.join(OUT, "bo7_candidates_%s.json" % a.bo7map), "w"), indent=0)
    c = collections.Counter(zones[n][1] for n in cand)
    print("zones:", ", ".join("%s %d" % kv for kv in c.most_common()))


def pick_zone(items, bo7map):
    zs = {os.path.basename(it["zone"])[:-3]: it["zone_bytes"] for it in items}
    if bo7map in zs:
        return bo7map
    return min(zs, key=lambda z: zs[z])


def export_dirs():
    """Every folder holding <model>\\<model>_LOD0.cast exports we can read."""
    out = [d for d in OLD_EXPORTS if os.path.isdir(d)]
    out += sorted(glob.glob(os.path.join(GW_OUT, "*", "bo7", "models")))
    return out


def exported_models():
    have = {}
    for d in export_dirs():
        for m in os.listdir(d):
            f = os.path.join(d, m, m + "_LOD0.cast")
            if os.path.isfile(f):
                have.setdefault(m, f)
    return have


def safe(asset):
    return asset.replace("/", "_").replace("#", "_")


def cmd_export(a):
    zones = json.load(open(os.path.join(OUT, "bo7_zones.json")))
    cand = json.load(open(os.path.join(OUT, "bo7_candidates_%s.json" % a.bo7map)))
    have = exported_models()
    byz = collections.defaultdict(list)
    for n in cand:
        asset, z = zones.get(n, [None, None])
        if asset and safe(asset) not in have and safe(n) not in have:
            byz[z].append(asset)
    print("to export:", sum(map(len, byz.values())), "models in", len(byz), "zones")
    # the host map's zone and the shared zones first, big batches (each call re-reads the zone)
    order = sorted(byz, key=lambda z: (z != a.bo7map, -len(byz[z])))
    if a.zones:
        order = [z for z in order if z in a.zones.split(",")]
    gw = GrayWolf()
    log = open(os.path.join(GW_OUT, "export_log.txt"), "a")
    for z in order:
        lst = byz[z]
        for i in range(0, len(lst), a.batch):
            part = lst[i:i + a.batch]
            name = "%s_%03d" % (z, i // a.batch)
            t = time.time()
            try:
                r = gw.call("graywolf_export", {"zones": [z], "assets": ["model:" + x for x in part], "out_name": name,
                                                "kinds": ["model"], "model_format": ["cast"], "image_format": "png"})
                msg = "%s: %d asked, %s files, %.0f MB, %d failures, %.0f s" % (
                    name, len(part), r.get("files"), (r.get("bytes") or 0) / 1e6, len(r.get("failures") or []), time.time() - t)
            except Exception as e:  # noqa: BLE001 - log and go on with the next batch
                msg = "%s: FAILED %s" % (name, e)
                gw.close(); gw = GrayWolf()
            print(msg, flush=True); log.write(time.strftime("%H:%M ") + msg + "\n"); log.flush()
    gw.close()


# --------------------------------------------------------------------------------------------- geometry
# Cast reader: node layout from the public Cast README (dtzxporter, MIT); same parser as tools\re\cast_stats.py.
ID_MODEL, ID_MESH, ID_MATERIAL, ID_FILE = 0x6C646F6D, 0x6873656D, 0x6C74616D, 0x656C6966
ELEM = {b"b": 1, b"h": 2, b"i": 4, b"l": 8, b"f": 4, b"d": 8, b"v2": 8, b"v3": 12, b"v4": 16}
FMT = {b"b": "B", b"h": "H", b"i": "I", b"l": "Q", b"f": "f"}


def _node(b, pos):
    nid, size, nhash, nprops, nchild = struct.unpack_from("<IIQII", b, pos)
    p, props, kids = pos + 24, {}, []
    for _ in range(nprops):
        ptype, nlen, count = struct.unpack_from("<HHI", b, p); p += 8
        name = b[p:p + nlen].decode("utf-8", "replace"); p += nlen
        t = struct.pack(">H", ptype).lstrip(b"\0") if ptype > 0xFF else bytes([ptype])
        if t == b"s":
            z = b.index(b"\0", p); props[name] = (t, b[p:z].decode("utf-8", "replace")); p = z + 1
            continue
        props[name] = (t, count, p); p += ELEM[t] * count
    for _ in range(nchild):
        c, p = _node(b, p); kids.append(c)
    return dict(id=nid, hash=nhash, props=props, kids=kids), pos + size


def _arr(b, prop, n=None):
    t, count, at = prop
    if t in (b"v2", b"v3"):
        k = 2 if t == b"v2" else 3
        return list(struct.iter_unpack("<%df" % k, b[at:at + 4 * k * count]))
    return list(struct.unpack_from("<%d%s" % (count, FMT[t]), b, at))


def read_cast(path):
    """-> list of meshes {pos: [(x,y,z) inches], uv: [(u,v)], tris: [(a,b,c)], mat: name, tex: albedo path, alpha}."""
    b = open(path, "rb").read()
    if b[:4] != b"cast":
        raise ValueError("not a cast file")
    side = {}
    sp = path[:-5] + ".materials.json"
    if os.path.isfile(sp):
        for m in json.load(open(sp, encoding="utf-8")).get("materials", []):
            side[m["name"]] = m
    pos, out = 16, []
    for _ in range(struct.unpack_from("<I", b, 8)[0]):
        root, pos = _node(b, pos)
        for model in root["kids"]:
            if model["id"] != ID_MODEL:
                continue
            mats = {}
            for n in model["kids"]:
                if n["id"] == ID_MATERIAL:
                    files = {f["hash"]: f["props"]["p"][1] for f in n["kids"] if f["id"] == ID_FILE and "p" in f["props"]}
                    nm = n["props"]["n"][1] if "n" in n["props"] else "%x" % n["hash"]
                    tex = None
                    for key in ("albedo", "diffuse"):
                        if key in n["props"]:
                            h = _arr(b, n["props"][key])[0]; tex = files.get(h)
                            break
                    sm = side.get(nm, {})
                    tex = tex or (sm.get("albedo") or {}).get("path")
                    mats[n["hash"]] = (nm, os.path.join(os.path.dirname(path), tex) if tex else None, sm.get("alpha", "opaque"))
            for n in model["kids"]:
                if n["id"] != ID_MESH or "vp" not in n["props"] or "f" not in n["props"]:
                    continue
                vp = [(x / CM, y / CM, z / CM) for x, y, z in _arr(b, n["props"]["vp"])]
                f = _arr(b, n["props"]["f"])
                uv = _arr(b, n["props"]["u0"]) if "u0" in n["props"] else [(0.5, 0.5)] * len(vp)
                mh = _arr(b, n["props"]["m"])[0] if "m" in n["props"] else 0
                nm, tex, alpha = mats.get(mh, ("?", None, "opaque"))
                out.append(dict(pos=vp, uv=uv, tris=[tuple(f[i:i + 3]) for i in range(0, len(f) - 2, 3)],
                                mat=nm, tex=tex, alpha=alpha, vflip=False))
    return out


def read_obj(path):
    """BO3 export OBJ (inches, Z up). One mesh per usemtl; texture from the .mtl (map_Kd)."""
    v, vt, meshes, cur = [], [], {}, None
    mtl, texs = None, {}
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("v "):
            v.append(tuple(map(float, line.split()[1:4])))
        elif line.startswith("vt "):
            vt.append(tuple(map(float, line.split()[1:3])))
        elif line.startswith("usemtl "):
            cur = line.split(None, 1)[1].strip()
            meshes.setdefault(cur, dict(pos=v, uv=vt, tris=[], tuv=[], mat=cur, tex=None, alpha="opaque", vflip=True))
        elif line.startswith("f "):
            if cur is None:
                cur = "default"; meshes.setdefault(cur, dict(pos=v, uv=vt, tris=[], tuv=[], mat=cur, tex=None, alpha="opaque", vflip=True))
            ps = [p.split("/") for p in line.split()[1:]]
            idx = [int(p[0]) - 1 for p in ps]
            tix = [int(p[1]) - 1 if len(p) > 1 and p[1] else 0 for p in ps]
            for k in range(1, len(idx) - 1):
                meshes[cur]["tris"].append((idx[0], idx[k], idx[k + 1]))
                meshes[cur]["tuv"].append((tix[0], tix[k], tix[k + 1]))
        elif line.startswith("mtllib "):
            mtl = os.path.join(os.path.dirname(path), line.split(None, 1)[1].strip())
    if mtl and os.path.isfile(mtl):
        name = None
        for line in open(mtl, encoding="utf-8", errors="replace"):
            if line.startswith("newmtl "):
                name = line.split(None, 1)[1].strip()
            elif line.startswith("map_Kd ") and name:
                texs[name] = os.path.join(os.path.dirname(mtl), line.split(None, 1)[1].strip())
    for m in meshes.values():
        m["tex"] = texs.get(m["mat"])
    return list(meshes.values())


def _tri_uv(m, i, t):
    if "tuv" in m:
        a, b, c = m["tuv"][i]; uv = m["uv"]
    else:
        a, b, c = t; uv = m["uv"]
    try:
        return ((uv[a][0] + uv[b][0] + uv[c][0]) / 3, (uv[a][1] + uv[b][1] + uv[c][1]) / 3)
    except IndexError:
        return (0.5, 0.5)


def _area(p, q, r):
    ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
    vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz), (nx, ny, nz)


# --------------------------------------------------------------------------------------------- colour
_TEX = {}


def _texture(path):
    if path not in _TEX:
        try:
            from PIL import Image
            im = Image.open(path); im.load()
            im = im.convert("RGBA")
            if max(im.size) > 128:
                im = im.resize((min(128, im.size[0]), min(128, im.size[1])), Image.NEAREST)
            bo7 = os.sep + "bo7" + os.sep in os.path.normpath(path)      # only GrayWolf's BO7 maps come out as noise
            _TEX[path] = None if bo7 and broken_texture(im) else im
        except Exception:  # noqa: BLE001 - missing / unreadable image: no colour from it
            _TEX[path] = None
    return _TEX[path]


def broken_texture(im):
    """GrayWolf writes some BO7 albedos as noise (pure yellow / red / white speckles, or black with alpha 0): a real
    colour map has few pixels that are pure black / white / primary. Those maps give no colour (the kind's does)."""
    b = im.convert("RGB").resize((48, 48), 0).tobytes()
    ext = sum(1 for i in range(0, len(b), 3) if all(c < 14 or c > 241 for c in b[i:i + 3]))
    return ext > 0.30 * (len(b) // 3)


KIND_RGB = {"wood": (118, 88, 58), "metal": (108, 108, 112), "stone": (128, 124, 116), "fabric": (150, 130, 100),
            "plant": (150, 138, 80), "organic": (170, 110, 60), "glass": (150, 168, 178), "plastic": (140, 140, 140),
            "other": (126, 118, 108)}


def _lin(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lab(rgb):
    r, g, b = (_lin(x) for x in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return (116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z)))


def describe(meshes, name_hint=""):
    """Bounds, footprint, silhouettes, colour (texture sampled at the triangles' UVs, area weighted), materials."""
    lo, hi = [1e30] * 3, [-1e30] * 3
    for m in meshes:
        for p in m["pos"] if "tuv" not in m else [m["pos"][i] for t in m["tris"] for i in t]:
            for k in range(3):
                lo[k] = min(lo[k], p[k]); hi[k] = max(hi[k], p[k])
    if lo[0] > hi[0]:
        return None
    size = [max(hi[k] - lo[k], 0.5) for k in range(3)]
    G = 8
    sil = {"top": [0] * G * G, "front": [0] * G * G, "side": [0] * G * G}
    col = [0.0, 0.0, 0.0]; wsum = 0.0; mat_area = collections.Counter(); tot = 0.0
    for m in meshes:
        im = _texture(m["tex"]) if m["tex"] else None
        step = max(1, len(m["tris"]) // 6000)
        for i in range(0, len(m["tris"]), step):
            t = m["tris"][i]
            try:
                p, q, r = (m["pos"][j] for j in t)
            except IndexError:
                continue
            ar, nrm = _area(p, q, r)
            ar *= step
            c = [(p[k] + q[k] + r[k]) / 3 for k in range(3)]
            g = [min(G - 1, int((c[k] - lo[k]) / size[k] * G)) for k in range(3)]
            sil["top"][g[1] * G + g[0]] = 1; sil["front"][g[2] * G + g[1]] = 1; sil["side"][g[2] * G + g[0]] = 1
            mat_area[m["mat"]] += ar; tot += ar
            if im is not None and ar > 0:
                u, vv = _tri_uv(m, i, t)
                u %= 1.0; vv %= 1.0
                if m["vflip"]:
                    vv = 1.0 - vv
                px = im.getpixel((min(im.size[0] - 1, int(u * im.size[0])), min(im.size[1] - 1, int(vv * im.size[1]))))
                if m["alpha"] != "opaque" and px[3] < 128:
                    continue
                for k in range(3):
                    col[k] += _lin(px[k]) * ar
                wsum += ar
    rgb = None
    if wsum > 0:
        inv = lambda x: 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        rgb = [int(round(255 * min(1, max(0, inv(col[k] / wsum))))) for k in range(3)]
    mats = [n for n, _ in mat_area.most_common()]
    kind = material_kind(" ".join(mats) + " " + name_hint)
    rgb_from = "texture"
    if rgb is None or wsum < 0.25 * max(tot, 1e-6):       # most of the surface had no readable colour map
        rgb, rgb_from = list(KIND_RGB[kind]), "kind"
    return dict(size=[round(s, 2) for s in size], lo=[round(x, 2) for x in lo], hi=[round(x, 2) for x in hi],
                rgb=rgb, rgb_from=rgb_from, lab=[round(x, 1) for x in lab(rgb)], kind=kind, mats=mats[:6],
                sil={k: "".join(map(str, v)) for k, v in sil.items()}, sil32=silhouettes32(meshes, lo, size),
                area=round(tot, 1), tris=sum(len(m["tris"]) for m in meshes))


# ------------------------------------------------------------------ 12-01 look-closer: 32x32 coverage silhouettes
# (idea + evidence from Muse's lookalike_shape_colour: the 8x8 CENTROID silhouette moved 0.30 when only the
# triangulation changed; marking every cell a triangle covers moves 0.002.) Stored as hex: bit i = cell i, row-major.
SIL32 = 32


def _cover(bits, G, a, b, c):
    """mark every GxG cell whose centre is inside the 2D triangle a, b, c (grid units) + the centroid cell"""
    (ax, ay), (bx, by), (cx, cy) = a, b, c
    d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    gx = min(G - 1, max(0, int((ax + bx + cx) / 3))); gy = min(G - 1, max(0, int((ay + by + cy) / 3)))
    bits[gy * G + gx] = 1
    if abs(d) < 1e-12:
        return
    for y in range(max(0, int(min(ay, by, cy))), min(G - 1, int(max(ay, by, cy))) + 1):
        py = y + 0.5
        for x in range(max(0, int(min(ax, bx, cx))), min(G - 1, int(max(ax, bx, cx))) + 1):
            px = x + 0.5
            l1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
            l2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
            if l1 >= -1e-9 and l2 >= -1e-9 and 1 - l1 - l2 >= -1e-9:
                bits[y * G + x] = 1


def silhouettes32(meshes, lo, size, G=SIL32):
    """{top, front, side} 32x32 silhouettes (hex) from real per-triangle coverage; views as describe(): top=(x,y),
    front=(y,z), side=(x,z). Same 6000-triangle sampling per mesh as describe()."""
    views = {"top": (0, 1), "front": (1, 2), "side": (0, 2)}
    bits = {k: [0] * G * G for k in views}
    for m in meshes:
        step = max(1, len(m["tris"]) // 6000)
        for i in range(0, len(m["tris"]), step):
            try:
                tri = [m["pos"][j] for j in m["tris"][i]]
            except IndexError:
                continue
            for k, (a, b) in views.items():
                _cover(bits[k], G, *[((q[a] - lo[a]) / size[a] * G, (q[b] - lo[b]) / size[b] * G)
                                                 for q in tri])
    return {k: "%0*x" % (G * G // 4, int("".join(map(str, reversed(v))), 2)) for k, v in bits.items()}


_S32 = {}


def _s32(s):
    """hex sil32 -> (top, front, side, top transposed) ints, cached (a catalogue has a few thousand)"""
    key = (s["top"], s["front"], s["side"])
    r = _S32.get(key)
    if r is None:
        t, f, sd = (int(x, 16) for x in key)
        G = SIL32
        tt = 0
        for i in range(G * G):
            if t >> i & 1:
                y, x = divmod(i, G)
                tt |= 1 << (x * G + y)
        r = _S32[key] = (t, f, sd, tt)
    return r


def sil32_score(a, b, swap):
    """mean IoU of the three 32x32 views; yaw 90 transposes top and trades front / side (as sil_score)"""
    A, B = _s32(a), _s32(b)
    pairs = ((A[0], B[3]), (A[1], B[2]), (A[2], B[1])) if swap else ((A[0], B[0]), (A[1], B[1]), (A[2], B[2]))
    out = []
    for x, y in pairs:
        u = bin(x | y).count("1")
        out.append(bin(x & y).count("1") / u if u else 1.0)
    return sum(out) / 3.0


def sil_best(d3, p, swap):
    """32x32 coverage IoU when BOTH descriptors carry sil32 (re-made catalogues), else the old 8x8 score"""
    if d3.get("sil32") and p.get("sil32"):
        return sil32_score(d3["sil32"], p["sil32"], swap)
    return sil_score(d3.get("sil"), p.get("sil"), swap)


def weights_for(d3, p):
    """W2 (shape + colour weigh more) only when both sides have 32x32 silhouettes; old catalogues keep W exactly"""
    return W2 if d3.get("sil32") and p.get("sil32") else W


KIND_RULES = [("plant", r"hay|straw|grass|leaf|leaves|foliage|corn|stem|plant|bush|vine|ivy|moss|flower|wheat"),
              ("fabric", r"fabric|cloth|burlap|canvas|leather|rope|sack|tarp|curtain|(?<![a-z])rug|carpet|blanket|wool|linen"),
              ("organic", r"pumpkin|food|meat|bread|fruit|turkey|pie|fish|apple|vegetable|squash|gourd"),
              ("wood", r"wood|plank|timber|bark|log|oak|pine|teak|cedar|lumber|beam|board|crate|barrel|wicker|basket|lath"),
              ("stone", r"stone|rock|brick|concrete|cement|marble|granite|cobble|masonry|plaster|stucco|mud|dirt|clay|ceramic|terracotta"),
              ("metal", r"metal|steel|iron|rust|tin_|alum|copper|brass|chrome|corrugated|sheet|drum|tank|pipe"),
              ("glass", r"glass|window|bottle"), ("plastic", r"plastic|rubber|vinyl|poly")]
KIND_RULES = [(k, re.compile(r)) for k, r in KIND_RULES]


def material_kind(text):
    t = text.lower()
    hits = [k for k, rx in KIND_RULES if rx.search(t)]
    return hits[0] if hits else "other"


# --------------------------------------------------------------------------------------------- wall-like props
# 11-30: props that can stand in for a visible wall (panels, fences, walls, containers, barriers, sandbags).
# (name regex, wall_kind): first match wins. Junk words (clocks, screens, fx planes, small clutter) never count.
WALL_KINDS = [(re.compile(r), k) for r, k in [
    (r"sandbag|hesco|gabion", "sandbag"), (r"shipping_container|(^|_)shipping(_|$)|cargo_container|(^|_)cargo(_|$)", "container"),
    (r"fence|chain_link|chainlink|picket|railing|slats", "fence"),
    (r"barrier|barricade|k_rail|t_rail|jersey|blockade", "barrier"),
    (r"(^|_)rock_.*wall|cave_wall|cliff_wall", "rock"), (r"corrugat|sheet_metal|plywood|siding", "panel"),
    (r"(^|_)panel(_|$)|partition|divider|bulkhead", "panel"), (r"(^|_)walls?(_|$)", "wall")]]
WALL_JUNK = re.compile(r"clock|mounted|hook|extinguisher|lamp|light|screen|monitor|electronic|electrical|essence|crystal|"
                       r"(^|_)tin_|paint_can|cooler|trash|barrel|fxp|_fx|gwall|ammo|arrow|peeling|signage|sign_|shower|vent|"
                       r"pipes?(_|$)|pulley|jib|machine|topper|cardboard|organism|uranium|laser|garage|moviescreen|decal|"
                       r"vermin_trial|_dest|damage|crate|door|window|glass|poster|painting|test|_ins_|portal|forcefield")


def wall_info(name, size):
    """dict(wall_like=True, wall_kind, wall_width, wall_thickness, wall_height, wall_axis) or None.
    width = the longer horizontal side (inches), axis = the model axis it runs along; height = z."""
    if WALL_JUNK.search(name):
        return None
    kind = next((k for rx, k in WALL_KINDS if rx.search(name)), None)
    if not kind:
        return None
    x, y, z = size
    w, t = max(x, y), min(x, y)
    if z < 24 or w < 40 or (kind != "container" and t > 0.6 * w):
        return None
    return dict(wall_like=True, wall_kind=kind, wall_width=round(w, 2), wall_thickness=round(t, 2), wall_height=round(z, 2),
                wall_axis="x" if x >= y else "y")


# --------------------------------------------------------------------------------------------- BO7 catalog
def cmd_bo7cat(a):
    cand = json.load(open(os.path.join(OUT, "bo7_candidates_%s.json" % a.bo7map)))
    zones = json.load(open(os.path.join(OUT, "bo7_zones.json")))
    allp = os.path.join(OUT, "bo7_props_all.json")            # descriptors, shared by every host map
    allc = json.load(open(allp)) if os.path.isfile(allp) else {}
    have = exported_models()
    new = 0
    for n in cand:
        if n in allc:
            continue
        asset = (zones.get(n) or [None])[0] or n
        f = have.get(safe(asset)) or have.get(safe(n))
        if not f:
            continue
        try:
            d = describe(read_cast(f))
        except Exception as e:  # noqa: BLE001 - a bad export: skip that prop
            print("skip", n, e); continue
        if not d:
            continue
        d.update(cast=f, zone=(zones.get(n) or [None, None])[1])
        allc[n] = d; new += 1
        if new % 200 == 0:
            print(" ..%d described" % new, flush=True)
            json.dump(allc, open(allp, "w"))
    json.dump(allc, open(allp, "w"))
    rows = []
    for n in cand:
        d = allc.get(n)
        if not d:
            continue
        mt = " ".join(d["mats"])
        rows.append(dict(name=n, size=d["size"], rgb=d["rgb"], rgb_from=d.get("rgb_from"), kind=d["kind"], category=category(n),
                         themes=sorted(set(themes(n)) | set(themes(mt))), mats=d["mats"][:3], tris=d["tris"]))
        rows[-1].update(wall_info(n, d["size"]) or {})
    json.dump(dict(bo7map=a.bo7map, count=len(rows), candidates=len(cand), props=rows),
              open(os.path.join(OUT, "bo7_catalog_%s.json" % a.bo7map), "w"), indent=0)
    c = collections.Counter(r["category"] for r in rows)
    print("%s: catalog %d props (of %d candidates, %d newly described); categories: %s" % (
        a.bo7map, len(rows), len(cand), new, ", ".join("%s %d" % kv for kv in c.most_common())))


# --------------------------------------------------------------------------------------------- BO3 catalog
BO3_STOCK_SIZE = {   # stock Treyarch props with no source in the export (no OBJ): typical sizes, inches (x, y, z)
    "p7_crate_wood_01": (40, 40, 40), "p7_crate_wood_01_short": (40, 40, 24), "p7_crate_wood_01_short_open": (40, 40, 24),
    "p7_crate_wood_01_short_open_lid": (40, 40, 4), "p7_box_wood_01_long": (64, 24, 20), "p7_box_wood_wine_storage": (24, 18, 14),
    "p7_cai_basket_reed_a": (20, 20, 14), "p7_cai_basket_reed_b": (18, 18, 18), "p7_cai_basket_reed_d": (24, 24, 10),
    "p7_cai_basket_reed_f": (16, 16, 22), "p7_tools_shovel": (8, 12, 56), "p7_cai_hallway_vent_ceiling": (48, 24, 8)}
BO3_STOCK_RGB = {"crate": (122, 92, 60), "box": (122, 92, 60), "basket": (164, 132, 84), "shovel": (110, 90, 70), "vent": (120, 120, 120)}
BRUSH_RGB = [(r"grass", (86, 104, 52)), (r"mud|dirt", (92, 72, 52)), (r"plaster", (196, 184, 160)), (r"beam|oak", (104, 76, 50)),
             (r"teak", (118, 82, 52)), (r"plank|wood", (128, 96, 64)), (r"corrugated", (70, 70, 72)), (r"chalk", (220, 220, 210)),
             (r"stone|rock", (128, 124, 116)), (r"metal", (110, 110, 112))]


def cmd_bo3cat(a):
    root = os.path.join(EXPORT_ROOT, a.map)
    placements = collections.Counter(); rooms_of = collections.defaultdict(set); missing = collections.Counter()
    for rj in glob.glob(os.path.join(root, "rooms", "*", "room.json")):
        d = json.load(open(rj)); r = os.path.basename(os.path.dirname(rj))
        for m in d.get("models", []):
            placements[m["model"]] += 1; rooms_of[m["model"]].add(r)
        for m in d.get("models_without_source", []):
            nm = m.get("model") if isinstance(m, dict) else m
            missing[nm] += 1; rooms_of[nm].add(r)
    models = {}
    for nm in sorted(set(placements) | set(missing)):
        obj = os.path.join(root, "models", nm + ".obj")
        stock = bo3_stock_cast(nm)
        if os.path.isfile(obj):
            d = describe(read_obj(obj), nm); d["source"] = "obj"
        elif stock:
            d = describe(read_cast(stock), nm); d["source"] = "BO3 game files (GrayWolf export)"; d["cast"] = stock
        else:
            s = BO3_STOCK_SIZE.get(nm, (32, 32, 32))
            rgb = next((v for k, v in BO3_STOCK_RGB.items() if k in nm), (128, 110, 90))
            d = dict(size=list(s), lo=[-s[0] / 2, -s[1] / 2, 0], hi=[s[0] / 2, s[1] / 2, s[2]], rgb=list(rgb),
                     lab=[round(x, 1) for x in lab(rgb)], kind=material_kind(nm), mats=[], sil=None, area=0, tris=0,
                     source="stock (no source: size by hand)")
        d.update(category=bo3_category(nm), placements=placements[nm] + missing[nm], rooms=sorted(rooms_of[nm]))
        models[nm] = d
    mats = brush_materials(root, a.map)
    json.dump(dict(map=a.map, models=models, materials=mats), open(os.path.join(OUT, "bo3_catalog_%s.json" % a.map), "w"), indent=0)
    print("%s: BO3 catalog %d models (%d placements), %d brush materials" % (
        a.map, len(models), sum(placements.values()) + sum(missing.values()), len(mats)))


def bo3_stock_cast(nm):
    """Stock Treyarch props (no source in the Mod Tools): GrayWolf exports of the BO3 game's own zones."""
    for f in glob.glob(os.path.join(GW_OUT, "bo3_stock_*", "bo3", "models", nm, nm + "_LOD0.cast")):
        return f
    return None


BO3_IMAGE_ALIAS = {"t7_wood_planks_rustic": "i_t7_ral_wood_planks_rustic_large_c"}   # no own image: nearest one


def bo3_image_names(mat):
    want = BO3_IMAGE_ALIAS.get(mat)
    return [want] if want else [mat + "_c", "i_" + mat + "_c", "i_mtl_" + mat + "_c"]


def bo3_stock_image(mat):
    for n in bo3_image_names(mat):
        for f in glob.glob(os.path.join(GW_OUT, "bo3_mat_*", "bo3", "images", n + ".png")):
            return f
    return None


def cmd_bo3stock(a):
    """Export, from the BO3 game's own zones (GrayWolf, read only), the stock props and the stock brush materials' colour
    maps that the map export has no source for."""
    root = os.path.join(EXPORT_ROOT, a.map)
    models, mats = set(), set()
    for rj in glob.glob(os.path.join(root, "rooms", "*", "room.json")):
        for m in json.load(open(rj)).get("models_without_source", []):
            models.add(m.get("model") if isinstance(m, dict) else m)
    mtl, name = os.path.join(root, "whole_map", a.map + ".mtl"), None
    for line in open(mtl, encoding="utf-8", errors="replace"):
        if line.startswith("newmtl "):
            name = line.split(None, 1)[1].strip(); mats.add(name)
        elif line.startswith("map_Kd ") and name:
            mats.discard(name)
    models = sorted(m for m in models if not bo3_stock_cast(m))
    mats = sorted(m for m in mats if not bo3_stock_image(m))
    print("BO3 stock: %d props, %d materials to export" % (len(models), len(mats)))
    gw = GrayWolf()
    bo3 = gw.call("graywolf_list_installs", {})
    inst = next(i["path"] for i in bo3["installs"] if i["game"] == "bo3" and i.get("source") == "Steam")
    call = lambda tool, args: gw.call(tool, dict(args, install=inst, game="bo3"))

    def cover(items):              # fewest, smallest zones holding every asset (the map's own parked .ff are skipped)
        zs, size = collections.defaultdict(set), {}
        for it in items:
            if "usermaps" in it["zone"]:
                continue
            z = os.path.basename(it["zone"])[:-3]; zs[z].add(it["name"]); size[z] = it["zone_bytes"]
        need, out = set().union(*zs.values()) if zs else set(), []
        while need:
            z = max(zs, key=lambda z: (len(zs[z] & need), -size[z]))
            out.append((z, sorted(zs[z] & need))); need -= zs[z]
        return out
    if models:
        r = gw.rpc("tools/call", {"name": "graywolf_find_assets", "arguments": {"install": inst, "game": "bo3", "kinds": ["model"], "names": models, "limit": 5000}})
        items = json.loads(r["result"]["content"][0]["text"])["items"]
        for z, names in cover(items):
            gw.rpc("tools/call", {"name": "graywolf_export", "arguments": {"install": inst, "game": "bo3", "zones": [z], "out_name": "bo3_stock_" + z,
                   "assets": ["model:" + n for n in names], "kinds": ["model"], "model_format": ["cast"], "image_format": "png"}})
            print(" props from", z, names)
    if mats:
        want = {n: m for m in mats for n in bo3_image_names(m)}
        r = gw.rpc("tools/call", {"name": "graywolf_find_assets", "arguments": {"install": inst, "game": "bo3", "kinds": ["image"], "names": sorted(want), "limit": 5000}})
        items = json.loads(r["result"]["content"][0]["text"])["items"]
        for z, names in cover(items):
            gw.rpc("tools/call", {"name": "graywolf_export", "arguments": {"install": inst, "game": "bo3", "zones": [z], "out_name": "bo3_mat_" + z,
                   "assets": ["image:" + n for n in names], "kinds": ["image"], "image_format": "png"}})
            print(" images from", z, names)
        print(" no image found for:", [m for m in mats if not bo3_stock_image(m)])
    gw.close()


def bo3_category(nm):
    n = nm.replace("zm_outbreak_autumn_", "").replace("zm_harvest_", "").replace("p7_", "")
    special = {"haystack": "hay", "hamrack": "shelf", "millstone": "rock", "lectern": "table", "cookfire": "stove",
               "post": "post", "board": "woodpile", "pew": "bench", "gum_stand": "machine", "rack": "shelf"}
    for k, v in special.items():
        if k in n:
            return v
    return category(n)


def brush_materials(root, mapname):
    """Per brush material: area on floors / walls / ceilings (from whole_map OBJ, object 'world' + doors)."""
    path = os.path.join(root, "whole_map", mapname + ".obj")
    v, cur, obj = [], None, ""
    acc = collections.defaultdict(lambda: collections.Counter())
    for line in open(path, encoding="utf-8", errors="replace"):
        c = line[:2]
        if c == "v ":
            v.append(tuple(map(float, line.split()[1:4])))
        elif c == "o ":
            obj = line[2:].strip()
        elif line.startswith("usemtl "):
            cur = line.split(None, 1)[1].strip()
        elif c == "f " and not obj.startswith("model_"):
            idx = [int(p.split("/")[0]) - 1 for p in line.split()[1:]]
            for k in range(1, len(idx) - 1):
                ar, n = _area(v[idx[0]], v[idx[k]], v[idx[k + 1]])
                if ar <= 0:
                    continue
                nz = n[2] / (2 * ar)
                acc[cur]["floor" if nz > 0.7 else "ceiling" if nz < -0.7 else "wall"] += ar
    tex = {}
    mtl = os.path.join(root, "whole_map", mapname + ".mtl"); name = None
    for line in open(mtl, encoding="utf-8", errors="replace"):
        if line.startswith("newmtl "):
            name = line.split(None, 1)[1].strip()
        elif line.startswith("map_Kd ") and name:
            tex[name] = os.path.join(os.path.dirname(mtl), line.split(None, 1)[1].strip())
    out = {}
    for m, c in acc.items():
        rgb = None
        if m not in tex:       # stock BO3 material: its colour map exported from the BO3 game files (cmd bo3stock)
            img = bo3_stock_image(m)
            if img:
                tex[m] = img
        if m in tex and _texture(tex[m]) is not None:
            im = _texture(tex[m]).convert("RGB").resize((1, 1)); rgb = list(im.getpixel((0, 0)))
        if not rgb:
            rgb = list(next((v for k, v in BRUSH_RGB if re.search(k, m)), (128, 128, 128)))
        tot = sum(c.values())
        out[m] = dict(area_sqft=round(tot / 144, 1), floor=round(c["floor"] / tot, 2), wall=round(c["wall"] / tot, 2),
                      ceiling=round(c["ceiling"] / tot, 2), rgb=rgb, lab=[round(x, 1) for x in lab(rgb)],
                      kind=material_kind(m), surface="floor" if c["floor"] >= max(c["wall"], c["ceiling"]) else
                      ("ceiling" if c["ceiling"] > c["wall"] else "wall"),
                      colour_from=("texture" if "zm_bo7_propmatch" not in tex[m] else "BO3 game image " + os.path.basename(tex[m]))
                      if m in tex else "name (stock BO3 material, no source image)")
    return out


# --------------------------------------------------------------------------------------------- matching
RELATED = {  # categories that can stand in for each other (score 0.6)
    "hay": {"sacks", "plant", "woodpile"}, "corn": {"plant", "hay"}, "pumpkin": {"food", "vase", "basket"},
    "barrel": {"bucket", "tank", "vase"}, "bucket": {"barrel", "basket", "vase"}, "crate": {"woodpile", "shelf", "container", "basket"},
    "sacks": {"hay", "cloth", "basket"}, "basket": {"bucket", "crate", "sacks"}, "bench": {"table", "stool", "chair"},
    "stool": {"chair", "bench", "barrel"}, "chair": {"stool", "bench"}, "table": {"bench", "shelf", "crate"},
    "shelf": {"table", "crate", "fence"}, "fence": {"woodpile", "wall", "post"}, "post": {"fence", "woodpile"},
    "woodpile": {"crate", "fence", "post"}, "cart": {"woodpile", "crate", "boat"}, "boat": {"cart", "woodpile"},
    "stove": {"woodpile", "rock", "barrel"}, "rock": {"stove", "woodpile"}, "well": {"barrel", "rock", "stove"},
    "scarecrow": {"hay", "statue", "post"}, "tool": {"post", "woodpile"}, "machine": {"shelf", "crate", "electronics"},
    "light": {"post"}, "pipe": {"tank", "wall"}, "wall": {"fence", "door"}, "floor": {"woodpile"},
}
# Never a stand-in for a BO3 prop: effect proxies, map chunks, scripted gameplay machines (a fake perk machine or PaP
# confuses players), emote props, loot / physics copies, test models.
MATCH_JUNK = re.compile(r"fxp|_sphere|portal|alphabet|letter_|buzzsaw|lootdrone|_phys|machine_(death|jugg|quick|speed|stamin|phd|"
                        r"deadshot|elemental|melee|vulture|crafting)|perk|_pap|pap_|mystery_box|bubble_shield|_ins_|scriptable|"
                        r"doorbuy|_emote|test|wonderfizz|bgb|gobble|ltgd_machine|_relic|_fx_|_vfx")
MODERN_CATS = {"electronics", "machine", "vehicle", "container", "pipe", "trash"}
W = dict(cat=0.26, aspect=0.16, size=0.08, sil=0.10, colour=0.14, kind=0.08, theme=0.12, name=0.06)
# 12-01 look-closer (Muse): shape + colour are what the player sees; theme is a gate (bans already drop off-theme props)
W2 = dict(cat=0.16, aspect=0.12, size=0.06, sil=0.22, colour=0.22, kind=0.14, theme=0.06, name=0.02)
STOP = {"zm", "outbreak", "autumn", "harvest", "p7", "sat", "t10", "jup", "s4", "me", "uk", "ee", "as", "un", "lm", "mx",
        "decor", "prop", "props", "tm", "cp", "iw8", "iw9", "lrg", "sml", "small", "large", "med", "medium", "new", "old"}


def tokens(n):
    return {t for t in re.split(r"[_/#\d]+", n.lower()) if t and t not in STOP and len(t) > 1}


def theme_score(prop_themes, theme):
    rules = MAP_THEMES.get(theme, {})
    s, banned = 0.5, False
    for t in prop_themes:
        w = rules.get(t, 0.0)
        if w is None:
            banned = True
        else:
            s += 0.5 * w
    return None if banned else max(0.0, min(1.0, s))


def _sil(s, swap):
    if not s:
        return None
    g = [list(map(int, s[k])) for k in ("top", "front", "side")]
    if swap:   # yaw 90: x<->y, so top transposes and front/side trade places
        return [[g[0][x * 8 + y] for y in range(8) for x in range(8)], g[2], g[1]]
    return g


def sil_score(a, b, swap):
    A, B = _sil(a, False), _sil(b, swap)
    if not A or not B:
        return 0.5
    out = []
    for p, q in zip(A, B):
        i = sum(1 for x, y in zip(p, q) if x and y); u = sum(1 for x, y in zip(p, q) if x or y)
        out.append(i / u if u else 1.0)
    return sum(out) / len(out)


def fit(d3, d7, swap, smin=0.5, smax=2.0):
    s3 = d3["size"]; s7 = list(d7["size"])
    if swap:
        s7 = [s7[1], s7[0], s7[2]]
    r = [math.log(max(s3[k], 1) / max(s7[k], 1)) for k in range(3)]
    wts = [max(s3[k], 4) for k in range(3)]          # size-weighted log scale; a 1-inch-thick axis can't decide it
    ls = sum(r[k] * wts[k] for k in range(3)) / sum(wts)
    s = max(smin, min(smax, math.exp(ls)))
    res = sum(abs(r[k] - math.log(s)) * wts[k] for k in range(3)) / sum(wts)
    return s, math.exp(-2.0 * res), math.exp(-1.2 * abs(math.log(s))), res


def score_pair(d3, tok3, p, theme):
    th = theme_score(p["themes"], theme)
    if th is None:
        return None
    cat3, cat7 = d3["category"], p["category"]
    cat = 1.0 if cat7 == cat3 else 0.6 if cat7 in RELATED.get(cat3, ()) or cat3 in RELATED.get(cat7, ()) else 0.0
    best = None
    for swap in (False, True):
        s, asp, sz, res = fit(d3, p, swap)
        sil = sil_best(d3, p, swap)
        if best is None or asp + sil > best[1] + best[3]:
            best = (s, asp, sz, sil, swap)
    s, asp, sz, sil, swap = best
    if d3.get("lab") and p.get("lab"):
        de = math.sqrt(sum((x - y) ** 2 for x, y in zip(d3["lab"], p["lab"])))
        col = math.exp(-de / 30.0)
        if p.get("rgb_from") == "kind":       # colour guessed from the material kind: half weight
            col = 0.25 + 0.5 * col
    else:
        de, col = None, 0.4
    kind = 1.0 if p["kind"] == d3["kind"] else 0.5 if "other" in (p["kind"], d3["kind"]) else 0.0
    nm = 1.0 if tok3 & (tokens(p["name"]) | tokens(" ".join(p.get("mats", [])))) else 0.0
    parts = dict(cat=cat, aspect=asp, size=sz, sil=sil, colour=col, kind=kind, theme=th, name=nm)
    total = sum(weights_for(d3, p)[k] * v for k, v in parts.items())
    if asp < 0.35:         # wrong proportions (a plank for a woodpile, a pole for a crate) look wrong at any scale
        total *= 0.75 + 0.7 * asp
    if th == 0.0:          # off-theme (modern / military on a 1621 farm): only when nothing else is close
        total *= 0.85
    return dict(bo7_model=p["name"], score=round(total, 4), scale=round(s, 3),
                yaw=90 if swap else 0, parts={k: round(v, 3) for k, v in parts.items()}, dE=None if de is None else round(de, 1))


def load_bo7(bo7map):
    cat = json.load(open(os.path.join(OUT, "bo7_catalog_%s.json" % bo7map)))["props"]
    allc = json.load(open(os.path.join(OUT, "bo7_props_all.json")))
    for p in cat:
        d = allc[p["name"]]
        p.update(lab=d["lab"], sil=d["sil"], sil32=d.get("sil32"), lo=d["lo"], hi=d["hi"], cast=d.get("cast"),
                 rgb_from=d.get("rgb_from"))
        if p["category"] in MODERN_CATS and "farm" not in p["themes"]:
            p["themes"] = sorted(set(p["themes"]) | {"modern"})
    return cat


def old_choices(models, bo7map):
    """What bo3_map_to_bo7.py picks today (its CATS / OVERRIDE regex table), for the before pictures."""
    sys.path.insert(0, os.path.join(PROTO, "tools"))
    import importlib
    m = importlib.import_module("bo3_map_to_bo7")
    ok = m.loadable(bo7map)
    return {n: m.l2_choice(n, ok) for n in models}


def offset_for(d3, p, s, yaw):
    """Model-space offset that puts the BO7 prop's (scaled, turned) box centre / bottom where the BO3 one was."""
    c3 = [(d3["lo"][k] + d3["hi"][k]) / 2 for k in range(2)]
    c7 = [(p["lo"][k] + p["hi"][k]) / 2 * s for k in range(2)]
    if yaw == 90:            # the BO7 model is turned +90 about z: (x, y) -> (-y, x)
        c7 = [-c7[1], c7[0]]
    return [round(c3[0] - c7[0], 2), round(c3[1] - c7[1], 2), round(d3["lo"][2] - p["lo"][2] * s, 2)]


PANEL_JUNK = re.compile(r"fxp|_test|test_|scale_soldier|dist_soldier|forcefield|_ring|phobos|decal|glass|window|sign|poster|"
                        r"_door_|door_|gate_frame_metal|platform_door|grate|catwalk")


def flat_panel(p):
    """(thin axis, the two big sides) when a prop is a panel / plank / slab, else None."""
    if PANEL_JUNK.search(p["name"]):
        return None
    sz = p["size"]; order = sorted(range(3), key=lambda k: sz[k])
    thin, mid, big = (sz[k] for k in order)
    if thin <= max(6.0, 0.15 * mid) and mid >= 32 and 48 <= big <= 512 and big <= 8 * mid:
        return order[0], mid, big
    return None


def cmd_match(a):
    cat3 = json.load(open(os.path.join(OUT, "bo3_catalog_%s.json" % a.map)))
    props = load_bo7(a.bo7map)
    banned = sorted(p["name"] for p in props if theme_score(p["themes"], a.theme) is None)
    bs = set(banned)
    ok_props = [p for p in props if p["name"] not in bs and not MATCH_JUNK.search(p["name"])]
    old = old_choices(cat3["models"], a.bo7map)
    fp = os.path.join(OUT, "overrides_%s.json" % a.map)
    forced = {k: v for k, v in (json.load(open(fp)) if os.path.isfile(fp) else {}).items() if not k.startswith("_")}
    out_models = {}
    for nm, d3 in sorted(cat3["models"].items()):
        tok3 = tokens(nm.replace("zm_outbreak_autumn_", "").replace("zm_harvest_", ""))
        rows = []
        for p in ok_props:
            if not 0.25 <= max(d3["size"]) / max(max(p["size"]), 0.5) <= 4.0:
                continue
            r = score_pair(d3, tok3, p, a.theme)
            if r:
                rows.append((r, p))
        rows.sort(key=lambda rp: -rp[0]["score"])
        if nm in forced:     # data\prop_match\overrides_<map>.json: a hand pick wins (if it loads on this map)
            hit = [rp for rp in rows if rp[0]["bo7_model"] == forced[nm]]
            if hit:
                rows.remove(hit[0]); rows.insert(0, hit[0]); hit[0][0]["forced"] = True
            else:
                print("  override %s -> %s ignored: not a usable prop on %s" % (nm, forced[nm], a.bo7map))
        oc = old.get(nm, (None, ""))
        if oc[0] is None and oc[1].startswith("shell"):      # the old table's "not a prop" list (shells, vents, cables ...)
            out_models[nm] = dict(bo7_model=None, why=oc[1], old=dict(bo7_model=None, why=oc[1])); continue
        if not rows:
            out_models[nm] = dict(bo7_model=None, why="no candidate", old=dict(bo7_model=oc[0], why=oc[1])); continue
        r, p = rows[0]
        out_models[nm] = dict(bo7_model=r["bo7_model"], scale=r["scale"], yaw=r["yaw"], offset=offset_for(d3, p, r["scale"], r["yaw"]),
                              score=r["score"], parts=r["parts"], dE=r["dE"], forced=bool(r.get("forced")),
                              bo3=dict(category=d3["category"], kind=d3["kind"], size=d3["size"], rgb=d3["rgb"], placements=d3["placements"]),
                              bo7=dict(category=p["category"], kind=p["kind"], size=p["size"], rgb=p["rgb"], themes=p["themes"]),
                              old=dict(bo7_model=oc[0], why=oc[1]),
                              alternates=[dict(bo7_model=x["bo7_model"], score=x["score"], scale=x["scale"], yaw=x["yaw"],
                                               offset=offset_for(d3, q, x["scale"], x["yaw"])) for x, q in rows[1:6]])
    # brush materials -> panel props (visuals over the invisible collision tiles)
    panels = [(p, flat_panel(p)) for p in ok_props]
    panels = [(p, f) for p, f in panels if f]
    out_mats = {}
    for mn, m in sorted(cat3["materials"].items()):
        if mn.startswith("zm_outbreak_chalk"):
            continue
        rows = []
        for p, (thin, mid, big) in panels:
            th = theme_score(p["themes"], a.theme)
            de = math.sqrt(sum((x - y) ** 2 for x, y in zip(m["lab"], p["lab"]))) if p.get("lab") else 60
            col = math.exp(-de / 30.0)
            kind = 1.0 if p["kind"] == m["kind"] else 0.3
            orient = 1.0 if (m["surface"] == "floor") == (thin == 2) else 0.6      # a wall panel stands, a floor panel lies
            cover = min(1.0, (mid * big) / (96.0 * 96.0))                            # bigger = fewer entities per wall
            catb = 1.0 if p["category"] in ("wall", "floor", "woodpile", "fence", "roof", "door") else 0.5
            s = 0.34 * col + 0.22 * kind + 0.12 * orient + 0.14 * cover + 0.08 * catb + 0.10 * th
            rows.append((round(s, 4), p, thin, mid, big, round(de, 1)))
        rows.sort(key=lambda r: -r[0])
        out_mats[mn] = dict(surface=m["surface"], kind=m["kind"], rgb=m["rgb"], area_sqft=m["area_sqft"], colour_from=m["colour_from"],
                            picks=[dict(bo7_model=p["name"], score=s, size=p["size"], thin_axis="xyz"[thin], panel=[round(mid, 1), round(big, 1)],
                                        rgb=p["rgb"], kind=p["kind"], dE=de) for s, p, thin, mid, big, de in rows[:6]])
    vis = {"wall": [], "floor": []}         # host-map-wide wall / floor visual list, theme filtered, biggest first
    for p, (thin, mid, big) in panels:
        vis["floor" if thin == 2 else "wall"].append(dict(bo7_model=p["name"], size=p["size"], panel=[round(mid, 1), round(big, 1)],
                                                          thin_axis="xyz"[thin], kind=p["kind"], rgb=p["rgb"], category=p["category"]))
    for k in vis:
        vis[k].sort(key=lambda e: -(e["panel"][0] * e["panel"][1]))
    res = dict(version=1, map=a.map, bo7map=a.bo7map, theme=a.theme, made=time.strftime("%Y-%m-%d %H:%M"),
               note="bo3_map_to_bo7.py --prop-map reads models{}: bo7_model, scale (x the BO3 placement scale), yaw (added to "
                    "the BO3 yaw), offset (model space, turned by the placement yaw). materials{} / surface_visuals{} are for "
                    "the collision-tile visuals (bo3_room_to_bo7_geo.py owner).",
               counts=dict(bo7_catalog=len(props), banned_by_theme=len(banned), usable=len(ok_props), bo3_models=len(out_models),
                           bo3_materials=len(out_mats), panels=len(panels)),
               models=out_models, materials=out_mats, surface_visuals=vis, banned=banned)
    path = os.path.join(OUT, "%s_on_%s.json" % (a.map, a.bo7map))
    json.dump(res, open(path, "w"), indent=1)
    ch = sum(1 for m in out_models.values() if m.get("bo7_model") and m["bo7_model"] != m["old"]["bo7_model"])
    print("%s on %s: %d BO3 models matched (%d changed from the old table), %d materials; %d usable BO7 props, %d banned by theme '%s'"
          % (a.map, a.bo7map, len(out_models), ch, len(out_mats), len(ok_props), len(banned), a.theme))
    for n, m in sorted(out_models.items(), key=lambda kv: -kv[1].get("bo3", {}).get("placements", 0)):
        print("  %-34s x%-3s old %-40s -> %-44s s%.2f %s" % (n, m.get("bo3", {}).get("placements"), m["old"]["bo7_model"],
                                                          m.get("bo7_model"), m.get("scale", 0), m.get("score")))
    print("wrote", path)


# --------------------------------------------------------------------------------------------- pictures
_MESH = {}


def meshes_of(path):
    if path not in _MESH:
        try:
            _MESH[path] = read_obj(path) if path.endswith(".obj") else read_cast(path)
        except Exception:  # noqa: BLE001 - no picture for a model we can't read
            _MESH[path] = []
        if len(_MESH) > 64:
            _MESH.pop(next(iter(_MESH)))
    return _MESH[path]


def thumb(path, px, inch_per_px=None, rgb=None, yaw=0.0, scale=1.0, bg=(46, 48, 52)):
    """Software render: 3/4 view (from +x +y, 30 deg down), textured flat shading, painter's sort. Same inch_per_px
    for every picture of a row = the sizes compare by eye. yaw / scale = how the mapping turns / scales the prop."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (px, px), bg)
    ms = meshes_of(path) if path else []
    if not ms:
        if rgb:
            ImageDraw.Draw(im).rectangle([px // 4, px // 4, 3 * px // 4, 3 * px // 4], fill=tuple(rgb))
        ImageDraw.Draw(im).text((4, px - 14), "no mesh", fill=(200, 200, 200))
        return im
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    va, ca, sa = math.radians(-135), math.cos(math.radians(-135)), math.sin(math.radians(-135))
    cp, sp = math.cos(math.radians(30)), math.sin(math.radians(30))
    L = (0.45, -0.35, 0.82)
    tris = []
    for m in ms:
        tex = _texture(m["tex"]) if m["tex"] else None
        step = max(1, len(m["tris"]) // 12000)
        for i in range(0, len(m["tris"]), step):
            t = m["tris"][i]
            try:
                P = [m["pos"][j] for j in t]
            except IndexError:
                continue
            Q = []
            for x, y, z in P:
                x, y, z = x * scale, y * scale, z * scale
                x, y = x * cy - y * sy, x * sy + y * cy             # the mapping's yaw
                xr, yr = x * ca - y * sa, x * sa + y * ca           # camera turn
                Q.append((xr, yr * sp + z * cp, yr * cp - z * sp))   # screen x, screen up, depth
            ar, n = _area(*[(q[0], q[1], -q[2]) for q in Q])
            if ar <= 1e-6:
                continue
            nl = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
            lam = abs(n[0] * L[0] + n[1] * L[1] + n[2] * L[2]) / nl
            c = rgb or (150, 150, 150)
            if tex is not None:
                u, v = _tri_uv(m, i, t); u %= 1.0; v %= 1.0
                if m["vflip"]:
                    v = 1.0 - v
                pxl = tex.getpixel((min(tex.size[0] - 1, int(u * tex.size[0])), min(tex.size[1] - 1, int(v * tex.size[1]))))
                if m["alpha"] != "opaque" and pxl[3] < 100:
                    continue
                c = pxl[:3]
            k = 0.35 + 0.75 * lam
            tris.append((sum(q[2] for q in Q) / 3, [(q[0], q[1]) for q in Q], tuple(min(255, int(ch * k)) for ch in c)))
    if not tris:
        return im
    xs = [p[0] for _, ps, _ in tris for p in ps]; ys = [p[1] for _, ps, _ in tris for p in ps]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    ipp = inch_per_px or span / (px * 0.86)
    cx, cyy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    d = ImageDraw.Draw(im)
    for _, ps, c in sorted(tris, key=lambda t: -t[0]):
        d.polygon([(px / 2 + (x - cx) / ipp, px / 2 - (y - cyy) / ipp) for x, y in ps], fill=c)
    return im


def view_span(path, scale=1.0):
    ms = meshes_of(path) if path else []
    if not ms:
        return 0
    lo, hi = [1e30] * 3, [-1e30] * 3
    for m in ms:
        for p in (m["pos"] if "tuv" not in m else [m["pos"][i] for t in m["tris"][::7] for i in t]):
            for k in range(3):
                lo[k] = min(lo[k], p[k]); hi[k] = max(hi[k], p[k])
    return scale * max(math.hypot(hi[0] - lo[0], hi[1] - lo[1]), (hi[2] - lo[2]) * 1.2)


def _font(sz):
    from PIL import ImageFont
    for f in (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"):
        try:
            return ImageFont.truetype(f, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def cmd_render(a):
    from PIL import Image, ImageDraw
    res = json.load(open(os.path.join(OUT, "%s_on_%s.json" % (a.map, a.bo7map))))
    cat3 = json.load(open(os.path.join(OUT, "bo3_catalog_%s.json" % a.map)))
    allc = json.load(open(os.path.join(OUT, "bo7_props_all.json")))
    have = exported_models()
    zones = json.load(open(os.path.join(OUT, "bo7_zones.json")))

    def cast_of(n):
        if not n:
            return None
        if n in allc and allc[n].get("cast"):
            return allc[n]["cast"]
        asset = (zones.get(n) or [None])[0] or n
        return have.get(safe(asset)) or have.get(safe(n))

    F, Fs = _font(15), _font(12)
    TH, LW = 150, 230
    rows = sorted(res["models"].items(), key=lambda kv: -cat3["models"][kv[0]]["placements"])[:a.rows]
    cols = ["BO3 original", "BEFORE (old regex table)", "AFTER (prop_match)", "alternate 1", "alternate 2"]
    W_, H_ = LW + TH * len(cols) + 10, 40 + len(rows) * (TH + 34)
    sheet = Image.new("RGB", (W_, H_), (28, 29, 32)); d = ImageDraw.Draw(sheet)
    d.text((10, 10), "%s -> %s  (theme %s): BO3 prop | before | after | alternates. Same scale per row; after = scaled + turned as mapped."
           % (a.map, a.bo7map, a.theme), fill=(230, 230, 230), font=F)
    for i, c in enumerate(cols):
        d.text((LW + i * TH + 6, 26), c, fill=(170, 200, 255), font=Fs)
    for r, (nm, m) in enumerate(rows):
        y = 44 + r * (TH + 34)
        d3 = cat3["models"][nm]
        obj = os.path.join(EXPORT_ROOT, a.map, "models", nm + ".obj")
        obj = obj if os.path.isfile(obj) else bo3_stock_cast(nm)
        alts = m.get("alternates") or []
        rgb7 = lambda n: (allc.get(n) or {}).get("rgb")
        items = [(obj, d3["rgb"], 0, 1.0), (cast_of(m["old"]["bo7_model"]), rgb7(m["old"]["bo7_model"]), 0, 1.0),
                 (cast_of(m.get("bo7_model")), rgb7(m.get("bo7_model")), m.get("yaw", 0), m.get("scale", 1.0))]
        items += [(cast_of(x["bo7_model"]), rgb7(x["bo7_model"]), x["yaw"], x["scale"]) for x in alts[:2]]
        span = max([max(d3["size"][0] ** 2 + d3["size"][1] ** 2, 1) ** 0.5, d3["size"][2] * 1.2] +
                   [view_span(p, s) for p, _, _, s in items if p])
        ipp = span / (TH * 0.86)
        for i, (p, rgb, yw, sc) in enumerate(items):
            if i > 0 and p is None:
                continue
            sheet.paste(thumb(p, TH, ipp, rgb, yw, sc), (LW + i * TH, y))
        d.text((8, y + 2), nm.replace("zm_outbreak_autumn_", "autumn_"), fill=(255, 255, 255), font=F)
        d.text((8, y + 22), "x%d  %s  %s in" % (d3["placements"], d3["category"], "x".join("%g" % round(v) for v in d3["size"])),
               fill=(190, 190, 190), font=Fs)
        if d3.get("rgb"):
            d.rectangle([8, y + 42, 40, y + 58], fill=tuple(d3["rgb"]))
        if m.get("bo7_model"):
            pr = m["parts"]
            d.text((8, y + 64), "score %.2f  scale %.2f  yaw %d" % (m["score"], m["scale"], m["yaw"]), fill=(150, 230, 150), font=Fs)
            d.text((8, y + 80), "cat %.1f asp %.2f col %.2f th %.1f" % (pr["cat"], pr["aspect"], pr["colour"], pr["theme"]),
                   fill=(150, 150, 150), font=Fs)
            if m.get("bo7", {}).get("rgb"):
                d.rectangle([46, y + 42, 78, y + 58], fill=tuple(m["bo7"]["rgb"]))
        labels = [None, m["old"]["bo7_model"] or "(none)", m.get("bo7_model") or "(none)"] + [x["bo7_model"] for x in alts[:2]]
        for i, t in enumerate(labels):
            if t:
                d.text((LW + i * TH + 2, y + TH + 2), t[:27], fill=(220, 220, 160) if i == 2 else (200, 200, 200), font=Fs)
                if len(t) > 27:
                    d.text((LW + i * TH + 2, y + TH + 16), t[27:54], fill=(160, 160, 160), font=Fs)
    p1 = os.path.join(OUT, "%s_on_%s_sheet.png" % (a.map, a.bo7map)); sheet.save(p1)
    print("wrote", p1)
    p2 = topdown(a, res, cat3, allc)
    p3 = surface_sheet(a, res, cast_of)
    print("wrote", p2); print("wrote", p3)


def topdown(a, res, cat3, allc):
    """BO3 original | before | after, top-down: every placed prop as its (scaled, turned) footprint in its colour."""
    from PIL import Image, ImageDraw
    root = os.path.join(EXPORT_ROOT, a.map)
    rooms, places = [], []
    for rj in sorted(glob.glob(os.path.join(root, "rooms", "*", "room.json"))):
        d = json.load(open(rj)); b = d.get("bounds")
        if b:
            rooms.append((os.path.basename(os.path.dirname(rj)), b))
        for m in d.get("models", []) + [x for x in d.get("models_without_source", []) if isinstance(x, dict)]:
            places.append(m)
    xs = [b["x0"] for _, b in rooms] + [b["x1"] for _, b in rooms]; ys = [b["y0"] for _, b in rooms] + [b["y1"] for _, b in rooms]
    x0, x1, y0, y1 = min(xs) - 64, max(xs) + 64, min(ys) - 64, max(ys) + 64
    S = 1500.0 / max(x1 - x0, y1 - y0)
    PW, PH = int((x1 - x0) * S), int((y1 - y0) * S)
    F = _font(18)
    img = Image.new("RGB", (PW * 3 + 40, PH + 50), (24, 25, 28)); d = ImageDraw.Draw(img)

    def box(ox, lo, hi, o, yaw_deg, rgb, scale=1.0, yaw_fix=0, off=(0, 0)):
        yw = math.radians(yaw_deg + yaw_fix); c, s = math.cos(yw), math.sin(yw)
        oc = math.cos(math.radians(yaw_deg)); osn = math.sin(math.radians(yaw_deg))
        bx, by = o[0] + off[0] * oc - off[1] * osn, o[1] + off[0] * osn + off[1] * oc
        pts = []
        for px_, py_ in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])):
            px_, py_ = px_ * scale, py_ * scale
            wx, wy = bx + px_ * c - py_ * s, by + px_ * s + py_ * c
            pts.append((ox + (wx - x0) * S, 40 + (y1 - wy) * S))
        d.polygon(pts, fill=tuple(rgb) if rgb else (90, 90, 90), outline=(0, 0, 0))

    for k, title in enumerate(["BO3 original (%s)" % a.map, "BEFORE: old regex table on %s" % a.bo7map, "AFTER: prop_match on %s" % a.bo7map]):
        ox = 10 + k * (PW + 10)
        d.rectangle([ox, 40, ox + PW, 40 + PH], fill=(52, 50, 46))
        for rn, b in rooms:
            d.rectangle([ox + (b["x0"] - x0) * S, 40 + (y1 - b["y1"]) * S, ox + (b["x1"] - x0) * S, 40 + (y1 - b["y0"]) * S],
                        outline=(110, 110, 120))
        d.text((ox + 4, 8), title, fill=(235, 235, 235), font=F)
        for m in places:
            nm = m["model"]; d3 = cat3["models"].get(nm)
            if not d3:
                continue
            yaw = (m.get("angles_pyr") or [0, 0, 0])[1]; o = m["origin"]
            mm = res["models"].get(nm, {})
            if k == 0:
                box(ox, d3["lo"], d3["hi"], o, yaw, d3["rgb"])
            elif k == 1:
                n7 = mm.get("old", {}).get("bo7_model")
                if n7 and n7 in allc:
                    box(ox, allc[n7]["lo"], allc[n7]["hi"], o, yaw, allc[n7]["rgb"])
            else:
                n7 = mm.get("bo7_model")
                if n7 and n7 in allc:
                    box(ox, allc[n7]["lo"], allc[n7]["hi"], o, yaw, allc[n7]["rgb"], mm.get("scale", 1), mm.get("yaw", 0), mm.get("offset", (0, 0))[:2])
    p = os.path.join(OUT, "%s_on_%s_topdown.png" % (a.map, a.bo7map)); img.save(p)
    return p


def surface_sheet(a, res, cast_of):
    """Wall / floor visual candidates: per BO3 brush material its best panel props, then the biggest panels overall."""
    from PIL import Image, ImageDraw
    F, Fs = _font(15), _font(12)
    TH, LW = 140, 300
    mats = sorted(res["materials"].items(), key=lambda kv: -kv[1]["area_sqft"])[:12]
    rows = [(mn, m["picks"][:6], "%s  %s  %.0f sq ft  (%s)" % (m["surface"], m["kind"], m["area_sqft"], m["colour_from"][:24]), m["rgb"])
            for mn, m in mats]
    for k in ("wall", "floor"):
        v = res["surface_visuals"][k][:12]
        rows.append(("biggest %s panels on %s" % (k, a.bo7map), v[:6], "", None))
        rows.append(("", v[6:12], "", None))
    img = Image.new("RGB", (LW + 6 * TH + 10, 30 + len(rows) * (TH + 34)), (28, 29, 32)); d = ImageDraw.Draw(img)
    d.text((8, 6), "Collision-tile visuals: BO3 brush material -> BO7 panel props (theme %s)" % a.theme, fill=(235, 235, 235), font=F)
    for r, (title, picks, sub, rgb) in enumerate(rows):
        y = 30 + r * (TH + 34)
        d.text((8, y + 4), title[:38], fill=(255, 255, 255), font=F)
        d.text((8, y + 24), sub, fill=(180, 180, 180), font=Fs)
        if rgb:
            d.rectangle([8, y + 44, 60, y + 70], fill=tuple(rgb))
        for i, pk in enumerate(picks):
            img.paste(thumb(cast_of(pk["bo7_model"]), TH, None, pk.get("rgb")), (LW + i * TH, y))
            d.text((LW + i * TH + 2, y + TH + 2), pk["bo7_model"][:26], fill=(220, 220, 160), font=Fs)
            d.text((LW + i * TH + 2, y + TH + 16), "%s in" % "x".join("%g" % round(v) for v in pk["size"]), fill=(160, 160, 160), font=Fs)
    p = os.path.join(OUT, "%s_on_%s_surfaces.png" % (a.map, a.bo7map)); img.save(p)
    return p


# --------------------------------------------------------------------------------------------- look-alike match data
# 11-30 (owner priority: the BO3 LOOK-ALIKE, BO7 props placed to look like our BO3 maps). For the most used / most
# visible BO3 models of our 4 maps: the BO7 model that best stands in, a scale (bounding sizes), a yaw fix, a confidence
# (high / med / low) and how safe the BO7 model is to spawn, or "none: skip". Written to data\prop_match\
# lookalike_matches.json; other tools read it through lookalike_match() (read-only, no side effects).
#   py -3.12 tools\prop_match.py lookalike [--top 150]
LOOK_FILE = os.path.join(OUT, "lookalike_matches.json")
LOOK_MAPS = ("giant", "harvest", "mustafar", "blackwing")
LOOK_QUOTA = {"giant": 58, "blackwing": 45, "harvest": 30, "mustafar": 24}     # top-N per map before the union (~150)
GIANT_GLB = os.path.join(EXPORT_ROOT, "giant", "graywolf", "bo3", "maps", "zm_factory.glb")
GIANT_ENTS = os.path.join(EXPORT_ROOT, "giant", "graywolf", "bo3", "maps", "zm_factory.map_ents")
# gameplay landmarks first (always kept), then the look landmarks (x1.5 in the ranking)
LOOK_LANDMARKS = [
    ("perk", r"vending|^@perk"), ("pap", r"pack_?a_?punch|^@pap"), ("box", r"magic_box|mystery_box|^@box"),
    ("power", r"power_switch|switch_box|^@power"), ("gum", r"bubblegum|gum_stand|gumball|^@gum|^@wunderfizz"),
    ("workbench", r"workbench|^@workbench"), ("door", r"door_buy|door_track_buy|door_frame_buy|^@door|teleporter_mainframe_door"),
    ("barrier", r"barricade|barbed_wire|^@barricade"), ("teleporter", r"_teleporter(_base|_floor|_pad_glass)?$|^@teleporter"),
    ("teleporter_part", r"teleporter_"),
    ("light", r"light|lamp|lantern|bulb|cookfire|torch|candle"), ("fence", r"fence|chainlink|palisade|railing"),
    ("crate", r"crate|box_wood|cargo|container|ammo_crate"), ("barrel", r"barrel|drum(?!_)|keg|watertank"),
    ("vehicle", r"veh_|truck|jeep|ship_|arc170|laat|tie_fighter|transporter|_cart|canoe|boxcar"),
    ("tree", r"tree|pine|(^|_)corn$|foliage_tree"), ("structure", r"bldg|building|arch_tower|reactor|machinelarge|ibeam")]
LOOK_LANDMARKS = [(k, re.compile(r)) for k, r in LOOK_LANDMARKS]
GAMEPLAY_LM = {"perk", "pap", "box", "power", "gum", "workbench", "door", "barrier", "teleporter"}
# too small / flat / scripted to be worth an entity in the look-alike (skipped before the ranking)
LOOK_CLUTTER = re.compile(r"newspaper|paper|decal|trash|cardboard|grass|_bolt|bracket|clamp|coupling|tension_band|socket|"
                          r"screw|strap|_cap(_|$)|_lid$|_lid_|spine|icicle|chain_metal|wire_|wires_|fxanim|skybox|^wpn_|"
                          r"^t6_wpn|^viewmodel|^c_zom|^zombie_|test_|^\?|_world$|_view$|cleaning|clock_card|glass_shard|"
                          r"teddybear|_handle$|outlet|meter\d|tie_rod|angle_plate|rockychunks|_shade$|glass_cover|"
                          r"spot_base_plate|bulb_small")
# Treyarch models placed by script (no mesh in the export): typical sizes in inches (x, y, z)
LOOK_NOMINAL = {
    "@perk_machine": (44, 36, 96), "p7_zm_vending": (44, 36, 96), "p6_anim_zm_magic_box": (64, 26, 24),
    "@mystery_box": (64, 26, 24), "@pap": (60, 40, 64), "@power_switch": (14, 28, 56), "@workbench": (40, 80, 40),
    "@gum_machine": (30, 30, 80), "@wunderfizz": (40, 40, 110), "@door_buy": (8, 96, 112), "p7_zm_der_door_buy": (8, 56, 112),
    "@barricade": (8, 64, 72), "p7_zm_der_barricade_wall_main": (8, 64, 72), "p7_zm_der_teleporter_mainframe_door": (8, 96, 120),
    "p7_cai_sign_inteactive_kiosk": (30, 20, 80), "west_ammo_crate_model": (40, 20, 16), "p7_crate_plastic_tech_01": (44, 30, 24),
    "p7_crate_plastic_tech_02": (32, 24, 20), "p7_computer_mobile_military_open": (24, 18, 16),
    "p7_zm_der_handheld_radio": (8, 4, 12), "p7_bunkbed": (40, 82, 64), "p7_bunkbed_cubicle": (48, 90, 72),
    "custom_x_sw_firstorder_stardestroyer_controlpanelwall_02": (12, 96, 96)}
# Hand picks (checked by eye against names + sizes; scale / yaw are still fitted). conf None = keep the fitted confidence.
# "" = none: skip.  Values: (bo7 model or "", confidence, why)
LOOK_HAND = {
    # gameplay landmarks: the import pack's use points stay; these are the look of the machine at that point
    "p7_zm_vending_jugg": ("t10_zm_machine_juggernog", "high", "BO7 Juggernog machine, same perk"),
    "p7_zm_vending_revive": ("t10_zm_machine_quick_revive", "high", "BO7 Quick Revive machine, same perk"),
    "p7_zm_vending_marathon": ("t10_zm_machine_staminup", "high", "BO7 Stamin-Up machine, same perk"),
    "p7_zm_vending_ads": ("t10_zm_machine_deadshot", "high", "BO7 Deadshot machine, same perk"),
    "p7_zm_vending_sleight": ("t10_zm_machine_elemental_pop", "med", "no BO7 Speed Cola: a perk machine of the same size"),
    "p7_zm_vending_doubletap2": ("t10_zm_machine_death_perception", "med", "no BO7 Double Tap: a perk machine of the same size"),
    "p7_zm_vending_three_gun": ("t10_zm_machine_phd_flopper", "low", "no BO7 Mule Kick: slim perk machine (wrong logo)"),
    "@perk_machine": ("t10_zm_machine_juggernog", "med", "our perks have no BO7 machine: a generic perk machine body"),
    "p6_anim_zm_magic_box": ("sat_zm_mystery_box_base", "high", "BO7 Mystery Box (base, all 6 hosts); full box on 4"),
    "@mystery_box": ("sat_zm_mystery_box_base", "high", "BO7 Mystery Box (base, all 6 hosts); full box on 4"),
    "@pap": ("t10_zm_pap_fxanim", "high", "BO7 Pack-a-Punch, spawned by our installed mods"),
    "@power_switch": ("t10_zm_power_switch", "high", "BO7 power switch, spawned by our mods"),
    "@workbench": ("t10_zm_machine_crafting", "high", "BO7 crafting table, spawned by the Blackwing import"),
    "@gum_machine": ("t10_zm_bgb_machine_fxanim", "high", "BO7 GobbleGum machine, spawned by our installed mods"),
    "p7_zm_zod_bubblegum_machine": ("t10_zm_bgb_machine_fxanim", "high", "BO7 GobbleGum machine, spawned by our mods"),
    "zm_harvest_gum_stand": ("t10_zm_bgb_machine_fxanim", "med", "village gum stand -> BO7 GobbleGum machine (modern look)"),
    "@wunderfizz": ("t10_zm_machine_a_mod", "med", "no BO7 Wunderfizz: the tall ammo-mod machine"),
    "@door_buy": ("t10_zm_door_metal_gate_01", "high", "BO7 zombies buy gate, spawned by our mods"),
    "p7_zm_der_door_buy_std_left": ("t10_zm_door_metal_gate_01", "high", "BO7 zombies buy gate"),
    "p7_zm_der_door_buy_std_right": ("t10_zm_door_metal_gate_01", "high", "BO7 zombies buy gate"),
    "p7_zm_der_door_buy_med": ("t10_zm_door_metal_gate_01", "high", "BO7 zombies buy gate"),
    "p7_zm_der_door_buy_lrg_left": ("door_metal_roller_01_closed_large_03", "med", "large Giant door -> roller door"),
    "p7_zm_der_door_buy_lrg_right": ("door_metal_roller_01_closed_large_03", "med", "large Giant door -> roller door"),
    "p7_zm_der_door_buy_std_lrg_left": ("door_metal_roller_01_closed_large_03", "med", "large Giant door -> roller door"),
    "p7_zm_der_door_buy_std_lrg_right": ("door_metal_roller_01_closed_large_03", "med", "large Giant door -> roller door"),
    "p7_zm_der_door_buy_std_onepiece": ("t10_zm_door_metal_gate_01", "high", "BO7 zombies buy gate"),
    "p7_zm_der_teleporter_mainframe_door": ("door_metal_roller_01_closed_large_03", "med", "mainframe shutter -> roller door"),
    "@barricade": ("barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01", "med", "boarded window -> wooden slats"),
    "p7_zm_der_barricade_wall_main": ("barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01", "med", "boarded window -> wooden slats"),
    "p7_barbed_wire_snow": ("decor_barbed_wire_razor_64_01", "high", "razor wire coil"),
    "p7_zm_der_teleporter": ("sat_zm_jumppads_machine_main", "low", "teleporter pad -> BO7 jump-pad machine"),
    "p7_zm_der_teleporter_floor": ("sat_zm_jumppads_machine_sub", "low", "teleporter floor disc -> jump-pad base"),
    # big / unique things with no BO7 twin
    "veh_t7_tu1_train_boxcar": ("sat_zm_shipping_container", "med", "boxcar -> long shipping container"),
    "zm_outbreak_ship_arc170": ("", None, "starfighter: no BO7 stand-in"),
    "zm_outbreak_ship_tie_fighter": ("", None, "starfighter: no BO7 stand-in"),
    "zm_outbreak_ship_laat_p1": ("", None, "gunship part: no BO7 stand-in"),
    "zm_outbreak_ship_laat_p2": ("", None, "gunship part: no BO7 stand-in"),
    "zm_outbreak_ship_laat_p3": ("", None, "gunship part: no BO7 stand-in"),
    "custom_rancor_sw": ("", None, "creature statue: no BO7 stand-in"),
    "swbf2_tat_skeletonbody_01": ("", None, "creature skeleton: no BO7 stand-in"),
    "swbf2_tat_skeletonbody_02": ("", None, "creature skeleton: no BO7 stand-in"),
    "custom_gonk_sw": ("sat_zm_power_switch_main_small", "low", "GONK droid -> boxy power unit"),
    "zm_outbreak_autumn_corn": ("", None, "corn stalks: no loadable BO7 crop; the farm look comes from walls + hay"),
    "zm_outbreak_autumn_scarecrow": ("", None, "no BO7 scarecrow (a post reads as junk)"),
    "zm_outbreak_autumn_canoe": ("jup_accessory_boat_paddle_01", "low", "no BO7 canoe: a paddle at least says 'boat'"),
    "zm_outbreak_autumn_barrel": ("decor_barrel_wood_01", "high", "wooden barrel (import pack already uses it)"),
    "zm_outbreak_autumn_bucket": ("ee_decor_sauna_bucket", "high", "wooden bucket (import pack already uses it)"),
    "zm_outbreak_autumn_table": ("ee_furniture_table_plastic_folding_open", "low", "import pack's pick; a wooden table would be better"),
    "zm_outbreak_autumn_pumpkin": ("sat_usa_decor_pumpkin_carved_scary_02_s1_f1", "med", "carved pumpkin (import pack uses it)"),
}
# review pass 11-30: fitted picks that looked wrong by name / size, replaced or skipped
LOOK_HAND.update({
    "p7_zm_der_switch_box": ("t10_zm_power_switch", "high", "the Giant's power switch box -> BO7 power switch"),
    "p7_zm_der_teleporter_base": ("sat_zm_teleporter_cap", "med", "teleporter base disc -> BO7 teleporter cap"),
    "p7_zm_der_teleporter": ("", None, "teleporter pad core: use the teleporter FX (gameplay_landmarks)"),
    "p7_zm_der_teleporter_main_ring": ("", None, "thin ring: no stand-in"),
    "p7_zm_der_teleporter_top": ("", None, "teleporter top: no stand-in"),
    "p7_zm_der_teleporter_tesla_rod": ("", None, "tesla rod: use the shock FX instead"),
    "p7_zm_der_teleporter_outerwall": ("", None, "teleporter shell: walls stand in"),
    "p7_zm_der_teleporter_pad_glass": ("", None, "glass disc: no stand-in"),
    "p7_zm_der_teleporter_interior_vent_top": ("", None, "small vent: no stand-in"),
    "p7_zm_der_teleporter_floor": ("floor_grate_catwalk_metal_02", "low", "teleporter floor -> metal grate"),
    "custom_container_02_sw": ("sat_storage_crate_commercial_tech_03", "low", "tall sci-fi container -> tech crate (half height)"),
    "custom_container_04_sw": ("sat_storage_crate_commercial_tech_03", "med", "long sci-fi container -> tech crate"),
    "custom_container_05_sw": ("sat_storage_crate_commercial_tech_03", "med", "long sci-fi container -> tech crate"),
    "custom_container_03__tas4_sw": ("sat_storage_crate_commercial_tech_03", "med", "sci-fi container -> tech crate"),
    "custom_cargo_sw": ("t10_storage_crate_wood_shipping_01_large_squ_01", "med", "cargo cube -> square shipping crate"),
    "zm_mus_prop_crate": ("sat_storage_crate_commercial_tech_03", "med", "Mustafar crate -> tech crate (same box)"),
    "p7_crate_plastic_tech_02": ("crate_plastic_sml_01", "med", "small plastic tech crate -> small plastic crate"),
    "p7_cai_sign_inteactive_kiosk": ("un_electronics_atm_machine", "med", "interactive kiosk -> ATM-style kiosk"),
    "p7_grating_metal_01_panel": ("drainage_sewer_grate_01", "med", "floor grate panel -> metal floor grate"),
    "p7_pipe_metal_hp_12_straight_128_white": ("", None, "long pipe: no loadable BO7 pipe"),
    "p7_pipe_metal_hp_12_straight_128_grey_dk": ("", None, "long pipe: no loadable BO7 pipe"),
    "p7_pipe_metal_hp_12_straight_64_white": ("", None, "pipe: no loadable BO7 pipe"),
    "p7_pipe_metal_hp_4_straight_64_white": ("", None, "thin pipe: no loadable BO7 pipe"),
    "p7_duct_metal_rectangle_straight_128_rust": ("", None, "duct: no loadable BO7 duct"),
    "p7_duct_metal_circular_straight_128_rust": ("", None, "duct: no loadable BO7 duct"),
    "p7_bunkbed": ("", None, "no loadable BO7 bed / bunk"),
    "p7_bunkbed_cubicle": ("", None, "no loadable BO7 bed / bunk"),
    "p7_zm_der_door_track_buy_pole": ("", None, "door track: no stand-in (the buy gate carries it)"),
    "p7_zm_der_door_track_buy_med": ("", None, "door track rail: no stand-in"),
    "p7_zm_der_door_track_buy_242": ("", None, "door track rail: no stand-in"),
    "p7_zm_der2_brick_dirty_breakout_05_wet": ("", None, "brick breakout detail: the walls stand in"),
    "p7_brick_dirty_breakout_05_snow": ("", None, "brick breakout detail: the walls stand in"),
    "p7_brick_dirty_breakout_11_wet": ("", None, "brick breakout detail: the walls stand in"),
    "p7_sandbag_stack_44_middle_snow": ("", None, "no loadable BO7 sandbags"),
    "p7_sandbag_01": ("", None, "no loadable BO7 sandbags (the armour pickup would confuse)"),
    "custom_littlereactor_sw": ("sat_zm_aether_energy_generator_main_fxanim", "med", "small reactor -> aether generator (our mods spawn it)"),
    "p7_debris_wood_plywood_2x8_cracked": ("sat_zm_floorboard_wood", "low", "plywood board -> wooden floorboard"),
    "p7_debris_wood_plywood_4x4_flat": ("", None, "flat plywood: no stand-in"),
    "p7_debris_wood_plywood_2x4_flat": ("", None, "flat plywood: no stand-in"),
    "p7_grating_metal_01_support_32x16": ("", None, "grate support: clutter"),
    "p7_snow_chunk_floor_02": ("", None, "snow chunk: no stand-in"),
    "p7_zm_der_utility_pole_arm": ("", None, "pole arm: no stand-in"),
    "swbf2_tat_hosefolding_02": ("", None, "folded hose: no stand-in"),
    "custom_transporter_sw": ("", None, "transporter vehicle: no stand-in"),
    "zm_mus_prop_holotable": ("sat_furniture_meeting_room_table_01", "med", "holotable -> long meeting table (all 6 hosts)"),
    "zm_mus_prop_holotable_damaged": ("sat_furniture_meeting_room_table_01", "med", "holotable -> long meeting table"),
    "p7_cai_hallway_vent_ceiling": ("", None, "ceiling vent run: no stand-in"),
    "zm_outbreak_autumn_post": ("", None, "short wooden post: no loadable stand-in"),
    "custom_commandpost_sw": ("construction_hatch_metal_80x80", "low", "flat command post -> metal hatch"),
    "swbf2_tat_watertank": ("ee_electrical_turbinecp_a", "low", "tall water tank -> tall turbine cabinet"),
    "zm_outbreak_autumn_sacks": ("military_luggage_army_bag_brown_green_01", "low", "grain sacks -> canvas army bag"),
    "zm_outbreak_autumn_table": ("sat_zm_wood_crafting_table", "med", "farm table -> wooden crafting table"),
    "zm_outbreak_autumn_fence": ("barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01", "low", "rail fence -> wooden slats"),
    "@barricade": ("sat_zm_window_wood_group", "med", "boarded window -> BO7 boarded window group"),
    "p7_zm_der_barricade_wall_main": ("sat_zm_window_wood_group", "med", "boarded window -> BO7 boarded window group"),
    "zm_outbreak_autumn_cookfire": ("decor_barrel_wood_01", "low", "cook fire -> wooden barrel + fire FX (gameplay_landmarks lights)"),
})
LOOK_EXTRA_JUNK = re.compile(r"execution|emote|crafting_crate|default|axis_guide|createfx|_s\d+_f\d+(?!$)|inflatable|airport|golden|"
                             r"_dmg|_dest|loot|_phys|_ghost|_relic|fxp|accessory_ui|_vm$|_noplayercoll|power_up|ammo_mod|"
                             r"essence_container_crystal|sign_alphabet|powerline|^civ_|_male_|_female_|^body_|^head_|"
                             r"parachute|carepackage|gargoyle|sushi|cat_roll|mushroom|spider_web|cocoon|treasure_chest|"
                             r"purchase_kiosk|trafficcone|domination_point|ammo_box_")
# gameplay-looking BO7 models (machines, buy gates, the import pack's use-point markers): hand picks only, never decor
LOOK_GAMEPLAY_BO7 = {"t10_zm_door_metal_gate_01", "t10_zm_power_switch", "sat_zm_large_ammo_crate", "military_loot_crate_01_br",
                     "military_dom_flag_neutral", "sat_storage_steel_drum_rusted_01", "t10_zm_machine_crafting",
                     "sat_zm_power_switch_main", "sat_zm_mystery_box_base", "sat_zm_mystery_box"}
CONF_RANK = {"high": 3, "med": 2, "low": 1, "none": 0}

# ---- gameplay landmarks (owner scope 11-30): the native BO7 look for each use point, so the maps read right now.
# FX names: only effects our installed mods already load (loadfxasset / playfx literals in cod25\kronos\mods).
# Perks: BO7 has 10 perk / ammo-mod machine bodies; each of our perks gets the one that READS like it.
PERK_BO7 = [  # (our perk name regex, BO7 machine, why)
    (r"jugg|bulwark|force_barrier|imperial_readiness|cold_blood", "t10_zm_machine_juggernog", "toughness / armour"),
    (r"revive|bacta|last_gasp|last_stand|second_self|midi_chlorian|grogu", "t10_zm_machine_quick_revive", "revive / healing"),
    (r"stamin|marathon|slide|force_leap|jedi_reflex|time_dilation|speed_cola|hyperdrive", "t10_zm_machine_staminup",
     "speed / movement / fast hands"),
    (r"deadshot|kyber_precision|bounty_hunter|vibro_edge", "t10_zm_machine_deadshot", "aim / precision / crits"),
    (r"phd|flopper|blast_dampener|force_push|mule", "t10_zm_machine_phd_flopper", "explosions / extra gun"),
    (r"double_tap|carrion|sensor|cloak|rear_guard|salvage|scavenger|deep_pockets|black_box|requisition|supply_drop",
     "t10_zm_machine_death_perception", "detection / loot / economy"),
    (r"arc_|shock|cryo|lightning|element|stasis|overcharge|power_synergy|sith_rage|wisp|squad_link",
     "t10_zm_machine_elemental_pop", "elemental / power effects"),
]
LOOK_GAMEPLAY = {
    # kind: (bo7 model, other parts, fx, scale, yaw, confidence, why)
    "perk_machine": ("per perk (perks{})", [], None, 1.0, 0, "high",
                     "BO7 perk machine bodies at the use point; '_on' variants after power. Yaw: machines face +x in BO7 "
                     "(unverified in game: check one machine's front first)"),
    "mystery_box": ("sat_zm_mystery_box_base", ["sat_zm_mystery_box (lid + base, 4 hosts)"], None, 1.0, 0, "high",
                    "the real BO7 box at BO7 size (players read it at once); base loads on all 6 hosts"),
    "pack_a_punch": ("t10_zm_pap_fxanim", ["sat_zm_pap_clean_fxanim (alt, also spawned by our mods)"],
                     "vfx_t10_gameplay_zm_field_trap_light_yellow", 1.0, 0, "high",
                     "BO7 Pack-a-Punch; yellow light FX as blackwater_lake.gsc uses (bwl_pap_light_fx)"),
    "power_switch": ("t10_zm_power_switch", ["t10_zm_power_switch_handle"], "vfx_jup_ob_gameplay_zm_tesla_shock_zmb", 1.0, 0,
                     "high", "BO7 power switch + handle; tesla shock FX on the throw"),
    "wall_buy": ("sat_zm_chalk_buy_<bo7 weapon>", ["t10_zm_chalk_buy_<weapon> (older set)"], "vfx_wallbuy_upgrade", 1.0, 0,
                 "high", "BO7 chalk outline of the BO7 gun the buy sells (301 chalk models listed; the Giant import "
                         "already maps world_t7_zm_chalk_buy_* -> sat/t10 chalk). Flat on the wall: yaw = wall normal"),
    "barrier_window": ("sat_zm_window_wood_group", ["barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01",
                                                    "ee_window_wood_painted_shutter_left_small"], None, 0.75, 0, "med",
                       "boarded window group (see hosts); where it does not load, the wooden slats, else leave the window open"),
    "door_buy": ("t10_zm_door_metal_gate_01", ["door_metal_roller_01_closed_large_03 (wide doors)"], None, 1.0, 0, "high",
                 "BO7 zombies buy gate (spawned by our mods, all 6 hosts); the price shows on the use-point hint"),
    "debris_buy": ("rubble_pile_large_04_c", ["rubble_pile_large_01_tan (3 hosts)"], None, 0.6, 0, "med",
                   "rubble pile for the Giant's 2 debris blockers (zbarrier_zm_factory_debris); price on the hint"),
    "teleporter": ("sat_zm_teleporter_base", ["sat_zm_teleporter_cap", "sat_zm_jumppads_machine_main"],
                   "vfx_sat_levels_zm_firefly_phone_booth_spawn", 0.55, 0, "med",
                   "BO7 teleporter base + cap (see hosts); elsewhere the jump-pad machine or FX only. "
                   "vfx_sat_levels_zm_locust_tube_teleport_in_screen for the screen flash"),
    "zombie_spawn": (None, ["terrain_dirt_pile_03 (dirt mound, optional)"], "vfx_t10_gameplay_zm_ai_aether_shroud_quickmove",
                     1.0, 0, "low", "BO7 zombies climb out of the ground: no model (saves entities); optional aether puff "
                                    "FX at a riser while it is used"),
    "gum_machine": ("t10_zm_bgb_machine_fxanim", [], None, 1.0, 0, "high", "BO7 GobbleGum machine (spawned by our mods)"),
    "workbench": ("t10_zm_machine_crafting", ["sat_zm_machine_crafting_table"], None, 1.0, 0, "high",
                  "BO7 crafting table (the Blackwing import spawns it)"),
    "wunderfizz": ("t10_zm_machine_a_mod", [], None, 1.0, 0, "med", "no BO7 Wunderfizz: the tall ammo-mod machine"),
}
# ---- lights / ambience: BO3 lights are baked (no light entities in the export); what is placed is light PROPS and
# FX entities. BO3 fxdef / light prop -> BO7 prop and / or an FX our mods already load. Snow / dust / fog: host ambience.
LOOK_LIGHTS = [  # (BO3 regex on fxdef or model, BO7 prop or None, BO7 fx or None, confidence, why)
    (r"fx_fire_line|fx_fire_barrel|fx_fire_furnace|fx_fire_lamp_hurricane|fx_fire_ground_rubble|fx_fire_window|cookfire",
     None, "vfx_t10_core_strk_napalm_fire_ground_med_1", "low", "fire: the only ground fire FX our mods load (strong: few, small)"),
    (r"light_lantern|hurricane_lamp|lantern", "me_gas_lantern_01", None, "med", "lantern -> BO7 gas lantern"),
    (r"light_barrel_fire|fx_smk_barrel|embers", None, "vfx_t10_core_strk_napalm_fire_ground_med_1", "low", "barrel fire glow"),
    (r"punchapunch|pap", None, "vfx_t10_gameplay_zm_field_trap_light_yellow", "med", "Pack-a-Punch tube light -> yellow trap light"),
    (r"teleporter_prong|elec_gen|teleporter_elec|elec_strike|tesla", None, "vfx_jup_ob_gameplay_zm_tesla_shock_zmb", "med",
     "electric arcs -> tesla shock FX"),
    (r"light_wall_mount|light_socket|light_shade", "t10_lighting_lamp_wall_02", None, "low", "wall lamp"),
    (r"light_cage", "ee_lighting_string_light_caged_01_tm", None, "low", "caged bulb"),
    (r"light_spot", "lm_lighting_floodlight_studio", None, "low", "spot lamp -> floodlight"),
    (r"lava|magma", None, "vfx_t10_core_strk_napalm_fire_ground_med_1", "low", "Mustafar lava glow"),
    (r"snow|dust|fog|smk_window|steam|water_drip", None, None, "none", "weather / dust / steam: the host map's own ambience"),
]
LOOK_FX_USED = {"vfx_t10_gameplay_zm_field_trap_light_yellow", "vfx_jup_ob_gameplay_zm_tesla_shock_zmb", "vfx_wallbuy_upgrade",
                "vfx_sat_levels_zm_firefly_phone_booth_spawn", "vfx_t10_gameplay_zm_ai_aether_shroud_quickmove",
                "vfx_t10_core_strk_napalm_fire_ground_med_1", "vfx_sat_levels_zm_locust_tube_teleport_in_screen"}


def look_fx_in_mods():
    """vfx_* names our installed Kronos mods load (string literals in their GSC)."""
    out = collections.Counter()
    for f in glob.glob(os.path.join(bw_paths.kronos_mods(), "**", "*.gsc"), recursive=True):
        try:
            out.update(re.findall(r'"(vfx_[a-z0-9_]+)"', open(f, encoding="utf-8", errors="replace").read()))
        except OSError:
            pass
    return out


def look_gameplay(hosts, proven, used, map_hosts):
    """gameplay_landmarks{} + lights{} for lookalike_matches.json: per kind the BO7 look, FX, scale, yaw, confidence,
    where it loads, and the per-map counts / per-perk machines."""
    fxm = look_fx_in_mods()

    def info(model):
        if not model or "<" in model or "per perk" in model:
            return dict(hosts=None, safe=None)
        return dict(hosts=hosts.get(model, []), safe="proven" if model in proven else "used" if model in used else
                    "listed" if model in hosts else "unknown")
    counts = {}
    for m in LOOK_MAPS:
        cands = [os.path.join(PROTO, "data", "maps", "imp_%s%s.json" % (m, s)) for s in ("", "_lf", "_m_lf", "_m")]
        best_n, path, pj = -1, None, {}
        for q in cands:                      # the project with the most gameplay rows (perks + buys + doors)
            if os.path.isfile(q):
                d = json.load(open(q, encoding="utf-8"))
                k = len(d.get("perks", [])) + len(d.get("buys", [])) + len(d.get("doors", []))
                if k > best_n:
                    best_n, path, pj = k, q, d
        c = collections.Counter()
        c["perk_machine"] = len(pj.get("perks", []))
        for b in pj.get("buys", []):
            c[{"mystery box": "mystery_box", "box": "mystery_box", "pap": "pack_a_punch", "wall-buy": "wall_buy",
               "wallbuy": "wall_buy"}.get(b.get("kind"), "other_buy")] += 1
        c["door_buy"] = len(pj.get("doors", []))
        c["zombie_spawn"] = len(pj.get("zombie_spawns", []))
        for p in pj.get("props", []):
            k = {"power_switch": "power_switch", "workbench": "workbench", "gumball_dispenser": "gum_machine",
                 "wunderfizz_cabinet": "wunderfizz"}.get(str(p.get("bo3_model", "")))
            if k:
                c[k] += 1
        counts[m] = dict(project=os.path.basename(path) if path else None, **{k: v for k, v in c.items() if v})
    ents = open(GIANT_ENTS, encoding="utf-8", errors="replace").read()
    cls = collections.Counter(re.findall(r'"classname" "([^"]+)"', ents))
    counts["giant"].update(barrier_window=sum(v for k, v in cls.items() if k.startswith("zbarrier_zmcore_basicwoodbarrier")),
                           debris_buy=cls.get("zbarrier_zm_factory_debris", 0), teleporter=4, power_switch=1)
    gp = {}
    for k, (model, parts, fx, sc, yaw, conf, why) in LOOK_GAMEPLAY.items():
        gp[k] = dict(bo7_model=model, parts=parts, fx=fx, fx_in_our_mods=fxm.get(fx, 0) if fx else None, scale=sc, yaw=yaw,
                     confidence=conf, why=why, per_map={m: counts[m].get(k, 0) for m in LOOK_MAPS}, **info(model))
    perks = {}
    names = set()
    for m in LOOK_MAPS:
        path = os.path.join(PROTO, "data", "maps", counts[m]["project"] or "")
        if os.path.isfile(path):
            names |= {p.get("perk") for p in json.load(open(path, encoding="utf-8")).get("perks", []) if p.get("perk")}
    for n in sorted(names):
        hit = next(((mdl, why) for rx, mdl, why in PERK_BO7 if re.search(rx, n)), ("t10_zm_machine_juggernog", "default body"))
        same = any(re.search(x, n) for x in (r"jugg", r"revive", r"stamin", r"deadshot", r"phd"))
        perks[n] = dict(bo7_model=hit[0], bo7_model_on=hit[0] + "_on", reads_as=hit[1],
                        confidence="high" if same else "med", **info(hit[0]))
    gp["perk_machine"]["perks"] = perks
    # lights: Giant FX entities + light props, Harvest cook fires, Mustafar lava
    fxdefs = collections.Counter(re.findall(r'"fxdef" "([^"]+)"', ents))
    js = _glb_json(GIANT_GLB)
    lp = collections.Counter(js["meshes"][n["mesh"]]["name"] for n in js["nodes"] if "mesh" in n and re.search(
        r"light|lamp|lantern", js["meshes"][n["mesh"]].get("name", "")) and not re.search(
        r"socket|shade|base_plate|bulb|glass_cover|_frame$", js["meshes"][n["mesh"]].get("name", "")))
    lights = {}
    for src, c in list(fxdefs.items()) + list(lp.items()) + [("zm_outbreak_autumn_cookfire", 8), ("@mustafar_lava", 1)]:
        rule = next((r for r in LOOK_LIGHTS if re.search(r[0], src)), None)
        if not rule:
            continue
        _rx, prop, fx, conf, why = rule
        lights[src] = dict(count=c, kind="fx entity" if "/" in src else "model", bo7_model=prop, fx=fx,
                           fx_in_our_mods=fxm.get(fx, 0) if fx else None, confidence=conf, why=why,
                           map="giant" if src in fxdefs or src in lp else ("harvest" if "autumn" in src else "mustafar"),
                           **info(prop))
    return gp, dict(sorted(lights.items(), key=lambda kv: -kv[1]["count"])), dict(fx_used_by_our_mods=dict(fxm.most_common()))


def _glb_json(path):
    with open(path, "rb") as f:
        f.read(12)
        ln, _t = struct.unpack("<II", f.read(8))
        return json.loads(f.read(ln))


def look_giant_usage():
    """The Giant from the real GrayWolf export: every placed prop in zm_factory.glb (name, count, bounds x median
    placement scale) + the script models in zm_factory.map_ents (perks, box, doors, barricades ...)."""
    miss = ["%s not found: %s" % (w, f) for w, f in (("Giant GLB", GIANT_GLB), ("Giant .map_ents", GIANT_ENTS))
            if not os.path.isfile(f)]
    if miss:   # 12-01: a named error, not a FileNotFoundError traceback
        raise SystemExit("look-alike: " + "; ".join(miss) + " -- export the Giant first (GrayWolf / prop_match.py export)")
    js = _glb_json(GIANT_GLB)
    bnd, scales, cnt = {}, collections.defaultdict(list), collections.Counter()
    for n in js["nodes"]:
        if "mesh" not in n or str(n.get("name", "")).startswith("world/"):
            continue
        me = js["meshes"][n["mesh"]]
        nm = me.get("name") or ""
        if nm not in bnd:
            lo, hi = [1e9] * 3, [-1e9] * 3
            for pr in me.get("primitives", []):
                acc = js["accessors"][pr["attributes"]["POSITION"]]
                if "min" in acc:
                    lo = [min(x, y) for x, y in zip(lo, acc["min"])]; hi = [max(x, y) for x, y in zip(hi, acc["max"])]
            bnd[nm] = (lo, hi) if lo[0] < 1e8 else None
        inst = n.get("extensions", {}).get("EXT_mesh_gpu_instancing")
        k = js["accessors"][next(iter(inst["attributes"].values()))]["count"] if inst else 1
        cnt[nm] += k
        m = n.get("matrix")
        scales[nm].append(math.sqrt(m[0] ** 2 + m[1] ** 2 + m[2] ** 2) if m else 1.0)
    out = {}
    for nm, c in cnt.items():
        b = bnd.get(nm)
        if not b:
            continue
        s = sorted(scales[nm])[len(scales[nm]) // 2]
        lo, hi = [v * s for v in b[0]], [v * s for v in b[1]]
        out[nm] = dict(count=c, size=[round(hi[k] - lo[k], 2) for k in range(3)], lo=[round(v, 2) for v in lo],
                       hi=[round(v, 2) for v in hi], size_from="GrayWolf glb bounds x median scale %.2f" % s)
    # script models + gameplay entities from the map's entity list
    ents = open(GIANT_ENTS, encoding="utf-8", errors="replace").read()
    models = collections.Counter(re.findall(r'"model" "([^"]+)"', ents))
    classes = collections.Counter(re.findall(r'"classname" "([^"]+)"', ents))
    for nm, c in models.items():
        if nm in out:
            out[nm]["count"] += c
            continue
        nom = next((v for k, v in LOOK_NOMINAL.items() if nm.startswith(k)), None)
        if nom:
            out[nm] = dict(count=c, size=list(nom), lo=[-nom[0] / 2, -nom[1] / 2, 0], hi=[nom[0] / 2, nom[1] / 2, nom[2]],
                           size_from="typical size (script model, no mesh in the export)")
    box = classes.get("zbarrier_zmcore_MagicBox", 0)
    if box and "p6_anim_zm_magic_box" in out:
        out["p6_anim_zm_magic_box"]["count"] = box
    bar = sum(v for k, v in classes.items() if k.startswith("zbarrier_zmcore_basicwoodbarrier"))
    if bar:
        out["@barricade"] = dict(count=bar, size=list(LOOK_NOMINAL["@barricade"]), lo=[-4, -32, 0], hi=[4, 32, 72],
                                 size_from="typical size (zbarrier window boards x%d)" % bar)
    return out


def look_project_landmarks(key):
    """Gameplay landmarks of an import project (perks, box, PaP, doors, power, workbench, gum) -> virtual @ names."""
    cands = [os.path.join(PROTO, "data", "maps", "imp_%s%s.json" % (key, s)) for s in ("_lf", "", "_m_lf", "_m")]
    best_n, path, pj = -1, None, None
    for q in cands:                          # the project with the most gameplay rows (perks + buys + doors)
        if os.path.isfile(q):
            d = json.load(open(q, encoding="utf-8"))
            k = len(d.get("perks", [])) + len(d.get("buys", [])) + len(d.get("doors", []))
            if k > best_n:
                best_n, path, pj = k, q, d
    if not path:
        return {}, None
    out = collections.Counter()
    out["@perk_machine"] += len(pj.get("perks", []))
    for b in pj.get("buys", []):
        k = {"mystery box": "@mystery_box", "box": "@mystery_box", "pap": "@pap"}.get(b.get("kind"))
        if k:
            out[k] += 1
    out["@door_buy"] += len(pj.get("doors", []))
    for p in pj.get("props", []):
        n = str(p.get("bo3_model", ""))
        k = {"power_switch": "@power_switch", "workbench": "@workbench", "gumball_dispenser": "@gum_machine",
             "wunderfizz_cabinet": "@wunderfizz"}.get(n)
        if k:
            out[k] += 1
    return {k: v for k, v in out.items() if v}, os.path.basename(path)


def look_hosts():
    """BO3 map -> BO7 host maps its import projects use (data\\maps\\imp_<map>*.json)."""
    out = collections.defaultdict(set)
    for f in glob.glob(os.path.join(PROTO, "data", "maps", "imp_*.json")):
        b = os.path.basename(f)
        if b.endswith("_plan.json") or "markers" in b:
            continue
        k = next((m for m in LOOK_MAPS if b.startswith("imp_" + m)), None)
        if not k:
            continue
        try:
            with open(f, encoding="utf-8") as fh:
                head = fh.read(4000)
            m = re.search(r'"bo7map"\s*:\s*"([^"]+)"', head)
            if m:
                out[k].add(m.group(1))
        except OSError:
            pass
    return {k: sorted(v) for k, v in out.items()}


def look_safe_sets():
    """BO7 models we already spawn: proven = setmodel literals in the installed Kronos mods + the import pack's machine
    markers + the geo probe; used = bo7_model / model in our import projects and look-alike / visual plans."""
    proven = set()
    for f in glob.glob(os.path.join(bw_paths.kronos_mods(), "**", "*.gsc"), recursive=True):
        try:
            proven |= set(re.findall(r'setmodel\(\s*"([a-z0-9_]+)"', open(f, encoding="utf-8", errors="replace").read()))
        except OSError:
            pass
    proven |= {"sat_zm_large_ammo_crate", "military_dom_flag_neutral", "military_loot_crate_01_br",
               "sat_storage_steel_drum_rusted_01"}           # map_import.MACHINE_MARK: spawned by every passing import
    try:
        import visible_walls as _vw
        for v in _vw.PROBE_OK.values():
            proven |= set(v)
    except Exception:  # noqa: BLE001
        pass
    used = set()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("bo7_model", "model", "bo7_model_spare") and isinstance(v, str) and v:
                    used.add(v)
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for f in glob.glob(os.path.join(PROTO, "data", "maps", "imp_*.json")):
        b = os.path.basename(f)
        if "markers" in b or b.endswith("_preview.png") or ".bak" in b:
            continue
        if b.endswith("_plan.json") and "lookalike" not in b and "visual" not in b:
            continue
        try:
            walk(json.load(open(f, encoding="utf-8")))
        except (OSError, ValueError):
            pass
    proven.discard("tag_origin")
    return proven, used - proven


def look_pool():
    """Every BO7 prop with a descriptor, merged over the 6 host catalogs, with the hosts it loads on."""
    allc = json.load(open(os.path.join(OUT, "bo7_props_all.json"), encoding="utf-8"))
    hosts = collections.defaultdict(list)
    for f in sorted(glob.glob(os.path.join(OUT, "bo7_candidates_*.json"))):
        h = os.path.basename(f)[len("bo7_candidates_"):-5]
        for n in json.load(open(f, encoding="utf-8")):
            hosts[n].append(h)
    try:
        import visible_walls as _vw
        for h, names in _vw.PROBE_OK.items():
            for n in names:
                if h not in hosts[n]:
                    hosts[n].append(h)
    except Exception:  # noqa: BLE001
        pass
    pool = {}
    for f in sorted(glob.glob(os.path.join(OUT, "bo7_catalog_*.json"))):
        for p in json.load(open(f, encoding="utf-8"))["props"]:
            if p["name"] in pool or p["name"] not in allc:
                continue
            d = allc[p["name"]]
            q = dict(p, lab=d["lab"], sil=d["sil"], sil32=d.get("sil32"), lo=d["lo"], hi=d["hi"], rgb_from=d.get("rgb_from"))
            if q["category"] in MODERN_CATS and "farm" not in q["themes"]:
                q["themes"] = sorted(set(q["themes"]) | {"modern"})
            pool[p["name"]] = q
    for n, d in allc.items():          # hand-pick targets missing from the catalogs (machines, gates ...)
        if n not in pool and n in hosts:
            pool[n] = dict(name=n, size=d["size"], lo=d["lo"], hi=d["hi"], lab=d["lab"], sil=d["sil"], sil32=d.get("sil32"),
                           rgb=d.get("rgb"),
                           rgb_from=d.get("rgb_from"), kind=d.get("kind", "other"), category=category(n), themes=themes(n),
                           mats=d.get("mats", []))
    return pool, {k: sorted(v) for k, v in hosts.items()}


def _face_sqft(size):
    x, y, z = size
    return max(x * z, y * z, x * y) / 144.0


def cmd_lookalike(a):
    MAP_THEMES.setdefault("giant", {"military": 0.6, "modern": 0.3, "scifi": 0.2, "farm": -0.3, "starwars": None})
    map_hosts = look_hosts()
    proven, used = look_safe_sets()
    pool, hosts = look_pool()
    print("BO7 pool: %d props with descriptors, %d loadable names, %d proven, %d used" % (len(pool), len(hosts), len(proven), len(used)))
    # ---- 1. BO3 usage per map
    usage, desc, lm_src = {}, {}, {}
    g = look_giant_usage()
    usage["giant"] = {n: v["count"] for n, v in g.items()}
    for n, v in g.items():
        desc.setdefault(n, dict(size=v["size"], lo=v["lo"], hi=v["hi"], size_from=v["size_from"], lab=None, sil=None,
                                kind=material_kind(n), category=bo3_category(n)))
    for m in ("harvest", "mustafar", "blackwing"):
        cp = os.path.join(OUT, "bo3_catalog_%s.json" % m)
        if not os.path.isfile(cp):   # 12-01: a named error, not a FileNotFoundError traceback
            raise SystemExit("look-alike: BO3 catalog not found: %s -- run prop_match.py bo3cat first" % cp)
        cat = json.load(open(cp, encoding="utf-8"))["models"]
        usage[m] = {n: d["placements"] for n, d in cat.items()}
        for n, d in cat.items():
            if n in desc:
                continue
            src = d.get("source", "")
            nom = LOOK_NOMINAL.get(n)
            if src.startswith("stock (no source") and nom:
                d = dict(d, size=list(nom), lo=[-nom[0] / 2, -nom[1] / 2, 0], hi=[nom[0] / 2, nom[1] / 2, nom[2]])
                src = "typical size (stock model, no source)"
            desc[n] = dict(d, size_from=src or "catalog")
    for m in LOOK_MAPS:
        lms, src = look_project_landmarks(m)
        lm_src[m] = src
        for n, c in lms.items():
            if m == "giant" and n in ("@perk_machine", "@mystery_box", "@door_buy"):
                continue      # the Giant's real perk / box / door models are counted from its own entity list
            usage[m][n] = usage[m].get(n, 0) + c
            nom = LOOK_NOMINAL[n]
            desc.setdefault(n, dict(size=list(nom), lo=[-nom[0] / 2, -nom[1] / 2, 0], hi=[nom[0] / 2, nom[1] / 2, nom[2]],
                                    size_from="typical size (gameplay landmark)", lab=None, sil=None, kind="metal",
                                    category="machine"))

    def landmark(n):
        return next((k for k, rx in LOOK_LANDMARKS if rx.search(n)), None)

    # ---- 2. rank per map: count x visible face (sq ft, capped) + landmark weight
    chosen, ranks = {}, {}
    for m in LOOK_MAPS:
        rows = []
        for n, c in usage[m].items():
            if n not in desc or (LOOK_CLUTTER.search(n) and n not in LOOK_HAND):
                continue
            lm = landmark(n)
            vis = min(_face_sqft(desc[n]["size"]), 60.0)
            r = c * vis
            if lm in GAMEPLAY_LM:
                r = r * 3 + 400
            elif lm:
                r *= 1.5
            rows.append((r, n, c, lm))
        rows.sort(reverse=True)
        keep = rows[:LOOK_QUOTA[m]] + [x for x in rows[LOOK_QUOTA[m]:] if x[3] in GAMEPLAY_LM]
        ranks[m] = keep
        for r, n, c, lm in keep:
            e = chosen.setdefault(n, dict(maps={}, rank=0.0, landmark=lm))
            e["maps"][m] = c
            e["rank"] = round(max(e["rank"], r), 1)
    # ---- 3. match
    rank_of_tier = {"proven": 0.05, "used": 0.025, "listed": 0.0}
    out = {}
    for n, e in sorted(chosen.items(), key=lambda kv: -kv[1]["rank"]):
        d3 = dict(desc[n]); d3.setdefault("category", bo3_category(n)); d3.setdefault("kind", material_kind(n))
        home = sorted({h for m in e["maps"] for h in map_hosts.get(m, [])})
        theme = max(e["maps"], key=lambda m: e["maps"][m])
        tok3 = tokens(n.replace("zm_outbreak_autumn_", "").replace("zm_harvest_", ""))
        big = max(d3["size"]) > 400
        rows = []
        for p in pool.values():
            if (MATCH_JUNK.search(p["name"]) or LOOK_EXTRA_JUNK.search(p["name"]) or p["name"] not in hosts
                    or p["name"] in LOOK_GAMEPLAY_BO7 or re.search(r"^t10_zm_machine|^sat_zm_machine", p["name"])):
                continue
            ratio = max(d3["size"]) / max(max(p["size"]), 0.5)
            if not 1 / 3.0 <= ratio <= 3.0:
                continue
            r = score_pair(d3, tok3, p, theme)
            if not r:
                continue
            tier = "proven" if p["name"] in proven else "used" if p["name"] in used else "listed"
            on_home = bool(set(hosts[p["name"]]) & set(home))
            adj = r["score"] + rank_of_tier[tier] + (0.03 if on_home else -0.05) + 0.02 * len(hosts[p["name"]]) / 6.0
            if d3["category"] == "misc" and p.get("category") == "misc":
                adj -= 0.5 * W["cat"]           # "misc" = "misc" says nothing about the shape: half the category weight
            rows.append((round(adj, 4), r, p, tier, on_home))
        rows.sort(key=lambda x: -x[0])
        hand = LOOK_HAND.get(n)
        why, conf, best = "", None, None
        if hand is not None:
            target, hconf, why = hand
            if target:
                hit = [x for x in rows if x[2]["name"] == target]
                if hit:
                    best = hit[0]
                elif target in pool or target in proven:
                    p = pool.get(target) or dict(name=target, size=d3["size"], lo=d3["lo"], hi=d3["hi"], lab=None, sil=None,
                                                 kind="metal", category=d3["category"], themes=[], mats=[])
                    r = score_pair(d3, tok3, p, theme) or dict(bo7_model=target, score=0.0, scale=1.0, yaw=0, parts={}, dE=None)
                    tier = "proven" if target in proven else "used" if target in used else "listed"
                    best = (r["score"], r, p, tier, bool(set(hosts.get(target, [])) & set(home)) or target in proven)
                else:
                    why += " [hand pick %s not loadable: fitted pick used]" % target
                    hconf = None
                conf = hconf
            else:
                conf = "none"
        if best is None and conf != "none":
            best = rows[0] if rows else None
            if best:
                s, r = best[0], best[1]
                catok = r["parts"].get("cat", 0) >= 1.0
                catok = catok and d3["category"] != "misc"
                conf = ("high" if s >= 0.74 and catok else "med" if s >= 0.64 and r["parts"].get("cat", 0) >= 0.6 else
                        "low" if s >= 0.56 else "none")
                why = why or ("fitted: %s %s -> %s %s" % (d3["category"], d3["kind"], best[2]["category"], best[2]["kind"]))
            else:
                conf = "none"
                why = why or "no BO7 prop within 3x the size"
        if big and hand is None:
            conf, why = "none", "big structure (%d in): the look-alike walls stand in" % max(d3["size"])
        if conf in (None, "") and best:
            conf = "med"
        if conf not in ("none", None) and best and n not in LOOK_HAND:     # a fit that needs a big setscale is weaker
            sc = best[1].get("scale", 1.0)
            if not 0.67 <= sc <= 1.5:
                conf = "low"
            elif not 0.8 <= sc <= 1.25 and conf == "high":
                conf = "med"
        if conf != "none" and best and "typical size" in d3.get("size_from", "") and conf == "high" and n not in LOOK_HAND:
            conf = "med"                      # the BO3 size is a guess: never high unless checked by hand
        row = dict(maps=e["maps"], rank=e["rank"], landmark=e["landmark"], confidence=conf, why=why,
                   bo3=dict(size=[round(v, 1) for v in d3["size"]], category=d3["category"], kind=d3["kind"],
                            size_from=d3.get("size_from", "")))
        if conf == "none" or not best:
            row.update(bo7_model=None, skip=why or "no fit")
        else:
            s, r, p, tier, on_home = best
            yaw = r.get("yaw", 0)
            row.update(bo7_model=p["name"], scale=r.get("scale", 1.0), yaw=yaw,
                       offset=offset_for(d3, p, r.get("scale", 1.0), yaw) if p.get("lo") else [0, 0, 0],
                       fits_scale1=bool(0.8 <= r.get("scale", 1.0) <= 1.25), score=round(s, 4), safe=tier,
                       hosts=hosts.get(p["name"], []), on_map_host=on_home,
                       bo7=dict(size=[round(v, 1) for v in p["size"]], category=p.get("category"), kind=p.get("kind")),
                       alternates=[dict(bo7_model=x[2]["name"], score=x[0], scale=x[1]["scale"], yaw=x[1]["yaw"], safe=x[3],
                                        hosts=hosts.get(x[2]["name"], [])) for x in rows if x[2]["name"] != p["name"]][:3])
        out[n] = row
    # ---- 4. landmark coverage per map
    cover = {}
    for m in LOOK_MAPS:
        c = collections.defaultdict(lambda: dict(models=0, placements=0, matched=0, matched_placements=0))
        for r, n, cnt, lm in ranks[m]:
            if not lm:
                continue
            c[lm]["models"] += 1; c[lm]["placements"] += cnt
            if out[n].get("bo7_model") and CONF_RANK[out[n]["confidence"]] >= 2:
                c[lm]["matched"] += 1; c[lm]["matched_placements"] += cnt
        cover[m] = dict(sorted(c.items()))
    confs = collections.Counter(v["confidence"] for v in out.values())
    res = dict(version=1, made=time.strftime("%Y-%m-%d %H:%M"),
               note="BO3 model -> BO7 stand-in for the look-alike. Read with prop_match.lookalike_match(bo3_name, host, "
                    "min_conf). bo7_model None = skip. scale = uniform fit from the bounding boxes (lookalike.py spawns "
                    "at 1: use fits_scale1, or setscale), yaw = degrees ADDED to the BO3 placement yaw, offset = model-space "
                    "x,y,z (turned by the placement yaw) that puts the BO7 box where the BO3 one was. safe: proven = "
                    "spawned by our installed mods / every import, used = in our import / look-alike plans, listed = in "
                    "Forge's loadable list only. hosts = BO7 maps it loads on. @names = gameplay landmarks of the import "
                    "projects (perks, box, PaP, doors, power, workbench, gum).",
               sources=dict(giant=dict(glb=GIANT_GLB, map_ents=GIANT_ENTS, placed_models=sum(usage["giant"].values())),
                            catalogs={m: "bo3_catalog_%s.json" % m for m in ("harvest", "mustafar", "blackwing")},
                            landmark_projects=lm_src),
               map_hosts=map_hosts, counts=dict(models=len(out), **{k: confs.get(k, 0) for k in ("high", "med", "low", "none")}),
               landmark_coverage=cover, models=out)
    gp, lights, fxu = look_gameplay(hosts, proven, used, map_hosts)
    res.update(gameplay_landmarks=gp, lights=lights, fx=fxu)
    json.dump(res, open(LOOK_FILE, "w", encoding="utf-8"), indent=1)
    json.dump(dict(version=1, made=res["made"], note="the gameplay_landmarks / lights / fx parts of lookalike_matches.json, "
                   "for tools that only place use-point looks", gameplay_landmarks=gp, lights=lights, fx=fxu),
              open(os.path.join(OUT, "lookalike_gameplay.json"), "w", encoding="utf-8"), indent=1)
    print("wrote %s: %d BO3 models (high %d, med %d, low %d, none %d)" % (
        LOOK_FILE, len(out), confs["high"], confs["med"], confs["low"], confs["none"]))
    if a.md:
        look_markdown(res, a.md)
    for n, v in sorted(out.items(), key=lambda kv: -kv[1]["rank"])[:a.top]:
        print("  %-48s %-9s %-5s %-46s s%-5s y%-3s %s" % (n[:48], ",".join("%s%d" % (k[0], c) for k, c in v["maps"].items()),
                                                      v["confidence"], v.get("bo7_model") or "-", v.get("scale", ""),
                                                      v.get("yaw", ""), v.get("safe", "")))


def look_markdown(res, path):
    L = ["# Look-alike matches: BO3 model -> BO7 stand-in", "",
         "Made %s by `tools\\prop_match.py lookalike` (data: `data\\prop_match\\lookalike_matches.json`)." % res["made"],
         "Ranked per map by placements x visible size, landmarks first. **scale** = fit from bounding boxes (the look-alike "
         "spawns at 1; `ok@1` = within 0.8-1.25). **yaw** = degrees added to the BO3 yaw. **safe**: proven = our mods "
         "already spawn it, used = in our import plans, listed = Forge list only. Maps: G Giant, H Harvest, M Mustafar, "
         "B Blackwing.", "",
         "Totals: %(models)d models, high %(high)d, med %(med)d, low %(low)d, none (skip) %(none)d." % res["counts"], "",
         "## Landmark coverage (matched = med or high)", "", "| Map | Landmark | Models | Placements | Matched models | Matched placements |",
         "|---|---|---|---|---|---|"]
    for m, c in res["landmark_coverage"].items():
        for k, v in c.items():
            L.append("| %s | %s | %d | %d | %d | %d |" % (m, k, v["models"], v["placements"], v["matched"], v["matched_placements"]))
    L += ["", "## Matches (by rank)", "", "| # | BO3 model | Maps | Landmark | BO3 size | BO7 stand-in | Scale | Yaw | Conf | Safe | Hosts | Note |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    ab = {"zm_sat_firefly": "Ash", "zm_sat_hornet": "Kow", "zm_sat_mantis": "Par", "zm_sat_ruby": "Rub",
          "zm_sat_locust": "Loc", "zm_sat_scarab": "Sca"}
    for i, (n, v) in enumerate(sorted(res["models"].items(), key=lambda kv: -kv[1]["rank"]), 1):
        maps = " ".join("%s%d" % (k[0].upper(), c) for k, c in v["maps"].items())
        sz = "x".join("%g" % round(x) for x in v["bo3"]["size"])
        if v.get("bo7_model"):
            sc = "%.2f%s" % (v["scale"], " ok@1" if v["fits_scale1"] else "")
            hs = "all 6" if len(v["hosts"]) >= 6 else ",".join(ab.get(h, h) for h in v["hosts"]) or "mods"
            L.append("| %d | `%s` | %s | %s | %s | `%s` | %s | %s | %s | %s | %s | %s |" % (
                i, n, maps, v["landmark"] or "", sz, v["bo7_model"], sc, v["yaw"], v["confidence"], v["safe"], hs,
                v["why"].replace("|", "/")))
        else:
            L.append("| %d | `%s` | %s | %s | %s | none: skip | | | none | | | %s |" % (
                i, n, maps, v["landmark"] or "", sz, (v.get("skip") or "").replace("|", "/")))
    gp = res.get("gameplay_landmarks", {})
    if gp:
        L += ["", "## Gameplay landmarks", "",
              "The native BO7 look for each use point, so the maps play and read right now. FX = an effect our installed "
              "mods already load (count = literal uses in their GSC). Counts: G Giant, H Harvest, M Mustafar, B Blackwing.", "",
              "| Landmark | BO7 model | Other parts / fallbacks | FX | Scale | Yaw | Conf | Safe | Hosts | Count G/H/M/B | Note |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for k, v in gp.items():
            hs = "" if v.get("hosts") is None else ("all 6" if len(v["hosts"]) >= 6 else ",".join(ab.get(h, h) for h in v["hosts"]) or "mods")
            pm = v["per_map"]
            L.append("| %s | `%s` | %s | %s | %s | %s | %s | %s | %s | %d/%d/%d/%d | %s |" % (
                k, v["bo7_model"] or "none", "; ".join("`%s`" % p for p in v["parts"]),
                ("`%s` (x%d)" % (v["fx"], v["fx_in_our_mods"])) if v["fx"] else "", v["scale"], v["yaw"], v["confidence"],
                v.get("safe") or "", hs, pm["giant"], pm["harvest"], pm["mustafar"], pm["blackwing"], v["why"].replace("|", "/")))
        L += ["", "### Perk machines (per perk)", "", "| Perk | BO7 machine | Reads as | Conf |", "|---|---|---|---|"]
        for n, v in gp["perk_machine"]["perks"].items():
            L.append("| %s | `%s` (`_on` after power) | %s | %s |" % (n, v["bo7_model"], v["reads_as"], v["confidence"]))
        L += ["", "### Lights and ambience", "",
              "BO3 lights are baked into the map (the export has no light entities or colours to copy); the placed parts "
              "are light props and FX entities. Snow, dust, fog and steam stay the host map's own.", "",
              "| BO3 source | Kind | Count | BO7 prop | BO7 FX | Conf | Note |", "|---|---|---|---|---|---|---|"]
        for n, v in res.get("lights", {}).items():
            L.append("| `%s` | %s | %d | %s | %s | %s | %s |" % (n, v["kind"], v["count"], ("`%s`" % v["bo7_model"]) if v["bo7_model"] else "",
                                                             ("`%s`" % v["fx"]) if v["fx"] else "", v["confidence"], v["why"]))
    L += ["", "## Hook for lookalike.py (not wired yet)", "",
          "```python", "hit = PM.lookalike_match(name, host)            # None = unknown / skip / weak / not on host",
          "if hit:  # bo7_model, scale, yaw, offset, confidence, safe", "    p = <BO7 prop by hit['bo7_model']>; myaw = hit['yaw']; o = hit['offset']",
          "```", ""]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8").write("\n".join(L))
    print("wrote", path)


_LOOK_CACHE = {}


def lookalike_matches(path=None):
    """The look-alike match table (lookalike_matches.json) as a dict, or {} when it is missing. Cached."""
    p = path or LOOK_FILE
    if p not in _LOOK_CACHE:
        try:
            _LOOK_CACHE[p] = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            _LOOK_CACHE[p] = {}
    return _LOOK_CACHE[p]


def lookalike_match(bo3_name, host=None, min_conf="med", path=None):
    """Hook for lookalike.py: the checked BO7 stand-in for a BO3 model name (or an @landmark), or None.
    host = BO7 map (e.g. zm_sat_firefly): when the pick does not load there, the best loadable alternate is returned
    (its confidence one step lower). Returns dict(bo7_model, scale, yaw, offset, confidence, safe, fits_scale1, why)."""
    m = lookalike_matches(path).get("models", {}).get(bo3_name)
    if not m or not m.get("bo7_model") or CONF_RANK.get(m["confidence"], 0) < CONF_RANK.get(min_conf, 2):
        return None
    pick = dict(bo7_model=m["bo7_model"], scale=m["scale"], yaw=m["yaw"], offset=m["offset"], confidence=m["confidence"],
                safe=m["safe"], fits_scale1=m["fits_scale1"], why=m.get("why", ""))
    if host is None or host in m.get("hosts", []) or (m["safe"] == "proven" and not m.get("hosts")):
        return pick
    down = {"high": "med", "med": "low", "low": "none"}
    for alt in m.get("alternates", []):
        if host in alt.get("hosts", []) and alt.get("score", 0) >= 0.62:
            c = down[m["confidence"]]
            if CONF_RANK[c] < CONF_RANK.get(min_conf, 2):
                return None
            return dict(bo7_model=alt["bo7_model"], scale=alt["scale"], yaw=alt["yaw"], offset=None, confidence=c,
                        safe=alt["safe"], fits_scale1=0.8 <= alt["scale"] <= 1.25, why="alternate (pick not on %s)" % host)
    return None


# --------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["names", "export", "bo3stock", "bo7cat", "bo3cat", "match", "render", "all", "lookalike"])
    ap.add_argument("--top", type=int, default=160, help="lookalike: rows printed")
    ap.add_argument("--md", help="lookalike: also write the human-readable table here")
    ap.add_argument("--bo7map", default="zm_sat_firefly")
    ap.add_argument("--map", default="harvest", help="BO3 export folder name under the map export folder (Settings > Paths)")
    ap.add_argument("--theme", help="harvest | blackwing | mustafar (default: --map)")
    ap.add_argument("--batch", type=int, default=150, help="export: models per GrayWolf call")
    ap.add_argument("--zones", help="export: only these zones (comma list)")
    ap.add_argument("--rows", type=int, default=60, help="render: most-placed BO3 models on the contact sheet")
    a = ap.parse_args()
    a.theme = a.theme or a.map
    fn = {"names": cmd_names, "export": cmd_export}
    if a.cmd == "all":
        for c in ("bo7cat", "bo3cat", "match", "render"):
            globals()["cmd_" + c](a)
    else:
        fn.get(a.cmd, globals().get("cmd_" + a.cmd))(a)


if __name__ == "__main__":
    main()
