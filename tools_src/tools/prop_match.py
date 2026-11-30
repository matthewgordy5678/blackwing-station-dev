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
                sil={k: "".join(map(str, v)) for k, v in sil.items()},
                area=round(tot, 1), tris=sum(len(m["tris"]) for m in meshes))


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
        sil = sil_score(d3.get("sil"), p.get("sil"), swap)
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
    total = sum(W[k] * v for k, v in parts.items())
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
        p.update(lab=d["lab"], sil=d["sil"], lo=d["lo"], hi=d["hi"], cast=d.get("cast"), rgb_from=d.get("rgb_from"))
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


# --------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["names", "export", "bo3stock", "bo7cat", "bo3cat", "match", "render", "all"])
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
