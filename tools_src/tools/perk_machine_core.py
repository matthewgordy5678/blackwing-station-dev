r"""perk_machine_core.py - Blackwing Perk Machine Maker, the engine (no UI). Run with py -3.12.

The PERKS themselves are made in the Perk / Augment Maker (tools\perk_maker.pyw, data\perks\perks.json). This tool
designs and places the MACHINES that sell them, per map project:
    which perk (one of our 215, a BO7 stock perk, or a RANDOM perk machine = Wunderfizz style with an optional pool),
    price, look (BO7 model / BO3 model or stock prefab), glow colour, light / fx, hint text, jingle / buy sound,
    where it stands (BO3 world = Map Maker project coords) and which way its front looks (facing, degrees).

Design file (ours): data\perk_machines\<project key>.json  {"project", "machines": [...], "removed_src": [...]}

BO7 (Kronos loads no models: BO7 machine models only)
    apply()      writes the machines into the map project (data\maps\<key>.json "perks" records, from
                 "perk_machine_maker") and, for a start-room source map, the BO3 truth file's "machines" table
                 (data\maps\startroom_bo3_<map>.json) - both under edit_lock (owner "perk_machine_maker") with a backup
                 in data\perk_machines\backups. tools\map_import.py machine_rows turns them into use points.
    build_bo7()  Save & Build: the start room bundle (tools\startroom\make_startroom.py build --keep-built --out) or the
                 full import pack (tools\map_import.py build) - into D:\zm_bo7_staging\perk_machine_maker only.
BO3 (real machines allowed)
    export_bo3() -> D:\zm_bo7_staging\bo3_export\perk_machines\<key>\ : a Radiant prefab per machine + one prefab with
                 all of them placed, scripts\zm\zm_bw_perk_machines.gsc (sells each machine's perk through
                 zm_bw_perks::buy_id - tools\perk_bo3_gen.py output), sound alias rows, zone lines, a sheet patch for
                 the owner's own perk script (sheets\perks.json machine_x/y/z ...), README. Reads the owner's BO3
                 project read-only.

CLI:
    py -3.12 tools\perk_machine_core.py list                         map projects + their machine counts
    py -3.12 tools\perk_machine_core.py init <key>                   design file from the project's current machines
    py -3.12 tools\perk_machine_core.py check <key>
    py -3.12 tools\perk_machine_core.py apply <key> [--no-truth]
    py -3.12 tools\perk_machine_core.py build <key> [--full] [--hosts mantis,locust]
    py -3.12 tools\perk_machine_core.py bo3 <key> [--out DIR]
"""
import argparse
import copy
import datetime
import json
import math
import os
import re
import shutil
import subprocess
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
sys.path.insert(0, HERE)

MAPS_DIR = os.path.join(PROTO, "data", "maps")
PERKS_JSON = os.path.join(PROTO, "data", "perks", "perks.json")
LOOKS_JSON = os.path.join(PROTO, "data", "prop_match", "lookalike_gameplay.json")
DESIGN_DIR = os.environ.get("BW_PERK_MACHINES_DIR", os.path.join(PROTO, "data", "perk_machines"))
STAGING = os.environ.get("BW_PERK_MACHINES_STAGING", r"D:\zm_bo7_staging\perk_machine_maker")
BO3_OUT = os.environ.get("BW_PERK_MACHINES_BO3_OUT", r"D:\zm_bo7_staging\bo3_export\perk_machines")
BO3_PROJECT = os.environ.get("BW_BO3_PROJECT", os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                                            "zm_battlefront_outbreak"))     # READ ONLY
ACTS = r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"
LOCK_OWNER = "perk_machine_maker"
FROM_TAG = "perk_machine_maker"
PY = sys.executable

# ------------------------------------------------------------------------------------------------ BO7 looks
# BO7 machine models every zombies host loads (data\prop_match\bo7_catalog_zm_sat_*.json: all 6 hosts). "seen" = shown
# working in game by our packs (12-01 Mustafar start room: Arc = Elemental Pop, Stasis = Stamin-Up, Lottery = Death
# Perception, Dampener = PhD Flopper, all lit '_on').
BO7_MODELS = [
    ("t10_zm_machine_juggernog_on", "Juggernog (lit)", False),
    ("t10_zm_machine_quick_revive_on", "Quick Revive (lit)", True),
    ("t10_zm_machine_staminup_on", "Stamin-Up (lit)", True),
    ("t10_zm_machine_deadshot_on", "Deadshot (lit)", False),
    ("t10_zm_machine_death_perception_on", "Death Perception (lit)", True),
    ("t10_zm_machine_phd_flopper_on", "PhD Flopper (lit)", True),
    ("t10_zm_machine_elemental_pop_on", "Elemental Pop (lit)", True),
    ("t10_zm_machine_juggernog", "Juggernog (unlit)", True),
    ("t10_zm_machine_quick_revive", "Quick Revive (unlit)", False),
    ("t10_zm_machine_staminup", "Stamin-Up (unlit)", False),
    ("t10_zm_machine_deadshot", "Deadshot (unlit)", False),
    ("t10_zm_machine_death_perception", "Death Perception (unlit)", False),
    ("t10_zm_machine_phd_flopper", "PhD Flopper (unlit)", False),
    ("t10_zm_machine_elemental_pop", "Elemental Pop (unlit)", False),
    ("t10_zm_machine_a_mod", "Ammo-mod machine (tall; Wunderfizz stand-in)", True),
    ("t10_zm_machine_m_mod_on", "M-mod machine (lit)", True),
    ("sat_zm_machine_y_mod_on", "Y-mod machine (lit)", False),
    ("t10_zm_machine_speed_cola", "Speed Cola (lit by the game)", True),
]
# live on Ashes of the Damned (zm_sat_firefly) 12-03: modelexists 0 for these names, although the catalog has them.
# The built map then puts BO7's own lit machine there (map_import ip_mlook), so they are fine to pick.
NOT_A_MODEL_ON = {"zm_sat_firefly": {"t10_zm_machine_" + n for n in (
    "juggernog_on", "staminup", "staminup_on", "speed_cola", "deadshot_on", "death_perception_on")} | {"sat_zm_machine_y_mod_on"}}
BO7_MODEL_NAMES = [m for m, _, _ in BO7_MODELS]
RANDOM_BO7_MODEL = "t10_zm_machine_a_mod"
DEFAULT_BO7_MODEL = "t10_zm_machine_juggernog_on"
# hudoutline colours BO7 has (map_import OUTLINE_COLOURS) + a preview RGB for each
OUTLINE_RGB = {"red": (255, 60, 60), "orange": (255, 150, 40), "yellow": (255, 230, 60), "green": (70, 230, 90),
               "cyan": (60, 220, 240), "blue": (70, 110, 255), "purple": (190, 80, 240)}
GLOWS = ["-"] + list(OUTLINE_RGB)
# fx keywords the import loader knows (map_import.py): wbglow = looped yellow field-trap light on the spot (no entity),
# paplight = yellow + green field-trap lights on the model's tag_origin
FX_BO7 = {"-": "none", "wbglow": "yellow light on the spot (field-trap light, looped)",
          "paplight": "yellow + green lights on the machine (Pack-a-Punch style)"}
# BO7 stock perks -> the Blackwing shop perk sold for them (bo3_map_to_bo7.STOCK_PERKS + perks.json twins)
BO7_STOCK = {"Juggernog": "midi_chlorian_tonic", "Quick Revive": "second_wind", "Stamin-Up": "hyperdrive_cola",
             "Speed Cola": "imperial_readiness", "Double Tap": "hard_hitter", "Mule Kick": "bandolier_bandit",
             "Deadshot": "headhunter", "PhD Flopper": "phd_flopper", "Elemental Pop": "elemental_pop",
             "Death Perception": "death_perception", "Melee Macchiato": "melee_macchiato", "Tombstone": "tombstone"}
BO7_STOCK_MODEL = {"Juggernog": "t10_zm_machine_juggernog_on", "Quick Revive": "t10_zm_machine_quick_revive_on",
                   "Stamin-Up": "t10_zm_machine_staminup_on", "Deadshot": "t10_zm_machine_deadshot_on",
                   "Speed Cola": "t10_zm_machine_speed_cola",
                   "PhD Flopper": "t10_zm_machine_phd_flopper_on", "Elemental Pop": "t10_zm_machine_elemental_pop_on",
                   "Death Perception": "t10_zm_machine_death_perception_on"}
MACHINE_MODELS_CAP = 30      # map_import MACHINE_MODELS (perks + box + PaP models for the whole match)
PRICE_MIN, PRICE_MAX = 0, 50000

# ------------------------------------------------------------------------------------------------ BO3 looks
# stock vending prefabs (BO3 mod tools map_source/_prefabs/zm/zm_core) for BO3 stock perks
BO3_STOCK_PREFAB = {"Juggernog": "vending_juggernaut_struct", "Quick Revive": "vending_revive_struct",
                    "Speed Cola": "vending_sleight_struct", "Double Tap": "vending_doubletap_struct",
                    "Stamin-Up": "vending_marathon_struct", "Deadshot": "vending_deadshot_struct",
                    "Mule Kick": "vending_additionalprimaryweapon_struct"}
BO3_STOCK_MODEL = {"Juggernog": "p7_zm_vending_jugg", "Quick Revive": "p7_zm_vending_revive",
                   "Speed Cola": "p7_zm_vending_sleight", "Double Tap": "p7_zm_vending_doubletap2",
                   "Stamin-Up": "p7_zm_vending_marathon", "Deadshot": "p7_zm_vending_ads",
                   "Mule Kick": "p7_zm_vending_three_gun"}
BO3_RANDOM_MODEL = "p9_sur_machine_perk"          # the owner's Wunderfizz cabinet (map2 sheets/fizz.json)
BO3_FALLBACK_MODEL = "p7_zm_vending_jugg"
BO3_ALIAS_HEADER_FALLBACK = "Name,Behavior,Storage,FileSpec,FileSpecSustain,FileSpecRelease,Template,Loadspec"
# BO3 cabinets: front looks -Y at yaw 0 (startroom_bo3_mustafar.json: "machine_angles_yaw 0 ... facing 270")
BO3_FRONT = 270.0


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def load_json(p, default=None):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        if default is not None:
            return default
        raise


def dump_json(obj, p, indent=1):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=indent)
    os.replace(tmp, p)
    return p


def norm_id(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")


# ------------------------------------------------------------------------------------------------ perks
_PERKS = None


def perks(reload=False):
    """data\\perks\\perks.json perks (the Perk / Augment Maker's 215)"""
    global _PERKS
    if _PERKS is None or reload:
        _PERKS = load_json(PERKS_JSON, {"perks": []}).get("perks", [])
    return _PERKS


def perk_by_id(pid):
    pid = norm_id(pid)
    for p in perks():
        if p["id"] == pid:
            return p
    return None


def rgb_hex(h):
    h = str(h or "").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return None
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def nearest_glow(rgb):
    """an RGB -> the nearest BO7 hudoutline colour (hue first, so pale / dark colours still pick their family)"""
    if not rgb:
        return "-"
    import colorsys
    r, g, b = [v / 255.0 for v in rgb]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    best, bd = "-", 9e9
    for name, c in OUTLINE_RGB.items():
        h2, s2, _ = colorsys.rgb_to_hsv(*[x / 255.0 for x in c])
        dh = min(abs(h - h2), 1 - abs(h - h2))
        d = dh * 4 + abs(s - s2) * 0.5
        if d < bd:
            best, bd = name, d
    return best


_LOOKS = None


def perk_look(pid):
    """the BO6/BO7 machine model listed for a perk (lookalike_gameplay.json perk_machine.perks.<id>.bo7_model_on)"""
    global _LOOKS
    if _LOOKS is None:
        try:
            pm = load_json(LOOKS_JSON)["gameplay_landmarks"]["perk_machine"]["perks"]
            _LOOKS = {k: v.get("bo7_model_on") or v.get("bo7_model") for k, v in pm.items()}
        except Exception:  # noqa: BLE001
            _LOOKS = {}
    return _LOOKS.get(norm_id(pid))


_OWNER_ROWS = None


def owner_perk_rows():
    """the owner's BO3 sheets/perks.json rows by id (READ ONLY; map2 copy first, else the root sheets)"""
    global _OWNER_ROWS
    if _OWNER_ROWS is None:
        _OWNER_ROWS = {}
        for rel in (("map2", "sheets", "perks.json"), ("sheets", "perks.json")):
            fp = os.path.join(BO3_PROJECT, *rel)
            if os.path.isfile(fp):
                try:
                    _OWNER_ROWS = {r["id"]: r for r in load_json(fp) if isinstance(r, dict) and r.get("id")}
                except Exception:  # noqa: BLE001
                    _OWNER_ROWS = {}
                break
    return _OWNER_ROWS


_OWNER_ALIASES = None


def owner_aliases():
    """alias names the owner's BO3 project already has (sound\\aliases\\*.csv, READ ONLY) + the CSV header"""
    global _OWNER_ALIASES
    if _OWNER_ALIASES is None:
        names, header = set(), None
        d = os.path.join(BO3_PROJECT, "sound", "aliases")
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if not fn.lower().endswith(".csv"):
                    continue
                try:
                    with open(os.path.join(d, fn), encoding="utf-8", errors="replace") as f:
                        for i, ln in enumerate(f):
                            if i == 0:
                                header = header or ln.rstrip("\r\n")
                                continue
                            n = ln.split(",", 1)[0].strip()
                            if n and not n.startswith("#"):
                                names.add(n)
                except OSError:
                    pass
        _OWNER_ALIASES = (names, header)
    return _OWNER_ALIASES


# ------------------------------------------------------------------------------------------------ machines
def blank_machine(mid="m1"):
    return {"id": mid, "kind": "perk", "perk": "", "stock": "", "pool": [], "label": "", "hint": "", "price": 0,
            "bo7_model": "", "glow": "", "fx": "-", "sound": "", "pos": [0.0, 0.0, 0.0], "facing": 270.0,
            "room": "", "src_id": "",
            "bo3": {"model": "", "prefab": "", "jingle": "", "sting": "", "light": "", "light_radius": 110, "fx": ""}}


def new_machine(design, kind="perk", perk="", stock="", pos=None, facing=270.0):
    """a machine with every look filled from the perk (model, glow, price 0 = the shop price, BO3 model / jingle)"""
    used = {m["id"] for m in design.get("machines", [])}
    i = 1
    while "m%d" % i in used:
        i += 1
    m = blank_machine("m%d" % i)
    m.update(kind=kind, perk=norm_id(perk), stock=stock, facing=float(facing))
    if pos:
        m["pos"] = [round(float(v), 1) for v in pos]
    fill_defaults(m)
    return m


def machine_perk_id(m):
    """the perks.json id this machine sells ('' for a random machine)"""
    if m.get("kind") == "random":
        return ""
    if m.get("kind") == "stock":
        return BO7_STOCK.get(m.get("stock") or "", "")
    return norm_id(m.get("perk"))


def machine_name(m):
    if m.get("label"):
        return m["label"]
    if m.get("kind") == "random":
        return "Der Wunderfizz"
    if m.get("kind") == "stock":
        return m.get("stock") or "stock perk"
    p = perk_by_id(m.get("perk"))
    return p["name"] if p else (m.get("perk") or "perk")


def fill_defaults(m):
    """empty look fields <- defaults from the perk (never overwrites what the user set)"""
    pid = machine_perk_id(m)
    p = perk_by_id(pid) if pid else None
    if not m.get("bo7_model"):
        if m.get("kind") == "random":
            m["bo7_model"] = RANDOM_BO7_MODEL
        elif m.get("kind") == "stock":
            m["bo7_model"] = BO7_STOCK_MODEL.get(m.get("stock"), "") or perk_look(pid) or DEFAULT_BO7_MODEL
        else:
            m["bo7_model"] = perk_look(pid) or DEFAULT_BO7_MODEL
    if not m.get("glow"):      # "" = not chosen yet; "-" = no glow (chosen)
        m["glow"] = nearest_glow(rgb_hex(p.get("rgb"))) if p else ("purple" if m.get("kind") == "random" else "-")
    if m.get("kind") == "random" and not m.get("price"):
        m["price"] = 1500
    b3 = m.setdefault("bo3", {})
    for k, v in blank_machine()["bo3"].items():
        b3.setdefault(k, v)
    orow = owner_perk_rows().get(pid) if pid else None
    if not b3.get("model") and not b3.get("prefab"):
        if m.get("kind") == "random":
            b3["model"] = BO3_RANDOM_MODEL
        elif m.get("kind") == "stock" and m.get("stock") in BO3_STOCK_PREFAB:
            b3["prefab"] = BO3_STOCK_PREFAB[m["stock"]]
        elif orow and orow.get("machine_model"):
            b3["model"] = orow["machine_model"]
        elif orow and orow.get("machine_model_stock"):
            b3["model"] = orow["machine_model_stock"]
        else:
            b3["model"] = BO3_FALLBACK_MODEL
    if not b3.get("jingle"):
        b3["jingle"] = (orow or {}).get("jingle_alias") or ("zmb_bw_perk_%s_jingle" % pid if pid else "")
    if not b3.get("sting"):
        b3["sting"] = (orow or {}).get("sting_alias") or ("zmb_bw_perk_%s_sting" % pid if pid else "")
    if not b3.get("light"):
        b3["light"] = (orow or {}).get("light_color") or rgb_light(m)
    return m


def rgb_light(m):
    """BO3 light _color "r g b" (0-1) from the perk colour, else the glow colour"""
    pid = machine_perk_id(m)
    p = perk_by_id(pid) if pid else None
    rgb = rgb_hex(p.get("rgb")) if p else None
    if not rgb:
        rgb = OUTLINE_RGB.get(m.get("glow") or "", (255, 255, 255))
    return " ".join("%g" % round(c / 255.0, 2) for c in rgb)


def preview_rgb(m):
    """the colour the preview paints the machine (its glow, else the perk colour, else grey)"""
    if m.get("glow") in OUTLINE_RGB:
        return OUTLINE_RGB[m["glow"]]
    pid = machine_perk_id(m)
    p = perk_by_id(pid) if pid else None
    return rgb_hex(p.get("rgb")) if p else (150, 150, 150)


def shop_price(m):
    """the price a player pays at Lv.1 (0 in the design = the Blackwing shop price of the perk)"""
    if int(m.get("price") or 0) > 0:
        return int(m["price"])
    pid = machine_perk_id(m)
    p = perk_by_id(pid) if pid else None
    return int(p.get("cost", 2000)) if p else 2000


def hint_text(m):
    """the BO7 hint the loader prints: Hold [Use] for <hint> [Cost: N]"""
    return "Hold [Use] for %s [Cost: %d]" % (m.get("hint") or machine_name(m), shop_price(m))


# ------------------------------------------------------------------------------------------------ projects
SKIP_SUFFIX = re.compile(r"(_plan|_look_score|_rd|_zombiewp|_swap_props|_markers|_profile)$")


def list_projects():
    """map project keys in data\\maps (imp_*.json Map Maker projects; start-room variants left out)"""
    out = []
    for fn in sorted(os.listdir(MAPS_DIR)):
        if not fn.endswith(".json") or not fn.startswith("imp_"):
            continue
        k = fn[:-5]
        if SKIP_SUFFIX.search(k) or "_start_zm_" in k:
            continue
        out.append(k)
    return out


def startroom_maps():
    """{source project key: (start-room map name, BO3 truth file or None, hosts or None)} from make_startroom MAPS"""
    try:
        sys.path.insert(0, os.path.join(HERE, "startroom"))
        import make_startroom as SR   # noqa: WPS433
        return {v["src"]: (k, v.get("bo3"), v.get("hosts")) for k, v in SR.MAPS.items()}
    except Exception:  # noqa: BLE001
        return {}


def project_path(key):
    return os.path.join(MAPS_DIR, key + ".json")


def load_project(key):
    return load_json(project_path(key))


def design_path(key):
    return os.path.join(DESIGN_DIR, key + ".json")


def truth_path(key):
    sr = startroom_maps().get(key)
    if sr and sr[1]:
        p = os.path.join(MAPS_DIR, sr[1])
        return p if os.path.isfile(p) else None
    return None


def design_from_project(key, proj=None):
    """a design holding the project's current perk machines (each keeps its project id in src_id)"""
    proj = proj if proj is not None else load_project(key)
    truth = (load_json(truth_path(key), {}) if truth_path(key) else {}).get("machines") or {}
    d = {"format": "blackwing_perk_machines", "version": 1, "project": key, "title": proj.get("title", key),
         "made": now(), "machines": [], "removed_src": []}
    for pk in proj.get("perks", []):
        t = truth.get(norm_id(pk.get("perk")), {}) if isinstance(truth, dict) else {}
        m = blank_machine("m%d" % (len(d["machines"]) + 1))
        rnd = bool(pk.get("random")) or norm_id(pk.get("perk")) in ("random", "wunderfizz", "random_perk")
        pid = norm_id(pk.get("perk"))
        kind = "random" if rnd else "perk"
        st = None
        if not rnd and not perk_by_id(pid):
            st = next((s for s in BO7_STOCK if norm_id(s) == pid or norm_id(s) == norm_id(pk.get("name"))), None)
            if st:
                kind = "stock"
        m.update(kind=kind, perk="" if rnd else pid, stock=st if kind == "stock" else "",
                 label=pk.get("name") or "", pos=[float(v) for v in pk["pos"]], room=pk.get("room") or "",
                 src_id=pk.get("id") if pk.get("from") != FROM_TAG else (pk.get("src_id") or ""),
                 price=int(t.get("price", pk.get("price", 0)) or 0),
                 facing=float(t.get("facing", pk.get("facing", float(pk.get("yaw", 0) or 0) + 90.0)) or 0) % 360.0,
                 glow=t.get("glow", pk.get("glow")) or "-",     # an imported machine keeps "no glow"
                 fx=t.get("fx", pk.get("fx")) or "-",
                 # the look the importer gives it today (map_import: record model, else the perk id's BO6 machine)
                 bo7_model=t.get("bo7_model", pk.get("bo7_model")) or perk_look(pk.get("perk")) or "",
                 hint=t.get("hint", pk.get("hint")) or "", sound=t.get("sound", pk.get("sound")) or "",
                 pool=list(t.get("pool", pk.get("pool")) or []))
        if pk.get("bo3"):
            m["bo3"].update(pk["bo3"])
        fill_defaults(m)
        d["machines"].append(m)
    return d


def load_design(key, create=True):
    p = design_path(key)
    if os.path.isfile(p):
        d = load_json(p)
        for m in d.get("machines", []):
            fill_defaults(m)
        return d
    if not create:
        return None
    return design_from_project(key)


def save_design(d):
    d["saved"] = now()
    return dump_json(d, design_path(d["project"]))


# ------------------------------------------------------------------------------------------------ checks
def validate(d, proj=None):
    """-> [(level, text)] level bad / warn / ok"""
    out = []
    ids = set()
    pids = {p["id"] for p in perks()}
    models = 0
    for m in d.get("machines", []):
        tag = "%s (%s)" % (m.get("id"), machine_name(m))
        if m.get("id") in ids:
            out.append(("bad", "%s: machine id used twice" % tag))
        ids.add(m.get("id"))
        k = m.get("kind")
        if k not in ("perk", "stock", "random"):
            out.append(("bad", "%s: kind %r (perk / stock / random)" % (tag, k)))
        if k == "perk" and m.get("perk") not in pids:
            out.append(("bad", "%s: perk %r is not in data\\perks\\perks.json" % (tag, m.get("perk"))))
        if k == "stock" and m.get("stock") not in BO7_STOCK:
            out.append(("bad", "%s: stock perk %r unknown (%s)" % (tag, m.get("stock"), ", ".join(BO7_STOCK))))
        if k == "stock" and m.get("stock") in BO7_STOCK:
            out.append(("ok", "%s: BO7 sells it as our %s (BO3: %s)" % (
                tag, BO7_STOCK[m["stock"]], "stock prefab " + BO3_STOCK_PREFAB[m["stock"]]
                if m["stock"] in BO3_STOCK_PREFAB else "zm_bw_perks twin")))
        if k == "random":
            bad = [p for p in m.get("pool") or [] if p not in pids]
            if bad:
                out.append(("bad", "%s: pool perks not in perks.json: %s" % (tag, ", ".join(bad))))
            if len(m.get("pool") or []) > 60:
                out.append(("warn", "%s: pool of %d - the BO7 row keeps the first 60" % (tag, len(m["pool"]))))
        try:
            pr = int(m.get("price") or 0)
            if not PRICE_MIN <= pr <= PRICE_MAX:
                out.append(("bad", "%s: price %d outside %d..%d" % (tag, pr, PRICE_MIN, PRICE_MAX)))
        except (TypeError, ValueError):
            out.append(("bad", "%s: price %r is not a number" % (tag, m.get("price"))))
        mdl = m.get("bo7_model") or ""
        if mdl and mdl != "-":
            models += 1
            if mdl not in BO7_MODEL_NAMES:
                out.append(("bad", "%s: BO7 model %r is not a known BO7 machine (Kronos cannot load our models)" % (tag, mdl)))
            elif not dict((a, c) for a, _, c in BO7_MODELS)[mdl]:
                out.append(("warn", "%s: %s is in every host's catalog but not yet seen in game" % (tag, mdl)))
            for host, names in NOT_A_MODEL_ON.items():
                if mdl in names:
                    out.append(("ok", "%s: %s is not a model on %s: the map shows BO7's own lit machine there" % (
                        tag, mdl, host)))
        if (m.get("glow") or "-") not in GLOWS:
            out.append(("bad", "%s: glow %r (one of %s)" % (tag, m.get("glow"), ", ".join(GLOWS))))
        if (m.get("fx") or "-") not in FX_BO7:
            out.append(("bad", "%s: BO7 fx %r (one of %s)" % (tag, m.get("fx"), ", ".join(FX_BO7))))
        if m.get("sound") and not re.fullmatch(r"[A-Za-z0-9_]+", m["sound"]):
            out.append(("bad", "%s: sound alias %r (letters, digits, _)" % (tag, m["sound"])))
        if re.search(r"[,|\"]", (m.get("hint") or "") + (m.get("label") or "")):
            out.append(("warn", "%s: , | and \" in the hint are written as spaces" % tag))
        pos = m.get("pos")
        if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (int, float)) for v in pos)):
            out.append(("bad", "%s: pos must be [x, y, z]" % tag))
        elif proj and proj.get("rooms"):
            if not _room_holding(proj, pos):
                out.append(("warn", "%s: %s is not inside any room of %s (the room cut may drop it)" % (
                    tag, pos, proj.get("map"))))
    if proj is not None:
        bmods = sum(1 for b in proj.get("buys", []) if str(b.get("kind")) in ("mystery box", "pap", "box"))
        if models + bmods > MACHINE_MODELS_CAP:
            out.append(("warn", "%d machine models + %d box / PaP > %d per match: the last ones get no model" % (
                models, bmods, MACHINE_MODELS_CAP)))
    if not d.get("machines"):
        out.append(("warn", "no machines"))
    if not any(lv == "bad" for lv, _ in out):
        out.append(("ok", "%d machines OK (%d BO7 models)" % (len(d.get("machines", [])), models)))
    return out


def _room_holding(proj, pos):
    for r in proj.get("rooms", []):
        b = r.get("bounds") or {}
        if b and b["x0"] - 8 <= pos[0] <= b["x1"] + 8 and b["y0"] - 8 <= pos[1] <= b["y1"] + 8:
            fz = float(b.get("floor_z", pos[2]))
            if fz - 200 <= pos[2] <= fz + 260:
                return r["id"]
    return None


def _nearest_room(proj, pos):
    rid = _room_holding(proj, pos)
    if rid or not proj.get("rooms"):
        return rid or ""

    def dist(r):
        b = r["bounds"]
        return math.hypot(max(b["x0"] - pos[0], 0, pos[0] - b["x1"]), max(b["y0"] - pos[1], 0, pos[1] - b["y1"]))
    return min(proj["rooms"], key=dist)["id"]


# ------------------------------------------------------------------------------------------------ BO7 apply
def project_record(m, proj):
    """design machine -> a project "perks" record (map_import machine_rows reads every field)"""
    pid = machine_perk_id(m)
    clean = lambda t: re.sub(r"[,|\"]", " ", str(t or "")).strip()   # noqa: E731
    rec = {"id": "pmm_" + norm_id(m["id"]), "perk": "wunderfizz" if m["kind"] == "random" else pid,
           "name": clean(machine_name(m)), "pos": [round(float(v), 1) for v in m["pos"]],
           "yaw": round((float(m.get("facing", 270)) - 90.0) % 360.0, 1), "facing": round(float(m.get("facing", 270)) % 360.0, 1),
           "room": m.get("room") or _nearest_room(proj, m["pos"]), "bo7_model": m.get("bo7_model") or "",
           "price": int(m.get("price") or 0), "glow": m.get("glow") or "-", "fx": m.get("fx") or "-",
           "from": FROM_TAG, "src_id": m.get("src_id") or "", "machine": m["id"]}
    if m.get("hint"):
        rec["hint"] = clean(m["hint"])
    if m.get("sound"):
        rec["sound"] = m["sound"]
    if m["kind"] == "random":
        rec["random"] = True
        rec["pool"] = list(m.get("pool") or [])
    if m["kind"] == "stock":
        rec["stock"] = m.get("stock")
    rec["bo3"] = dict(m.get("bo3") or {})
    return rec


def truth_entry(m):
    e = {"price": int(m.get("price") or 0), "facing": round(float(m.get("facing", 270)) % 360.0, 1),
         "glow": m.get("glow") or "-", "fx": m.get("fx") or "-", "bo7_model": m.get("bo7_model") or "",
         "by": FROM_TAG}
    if m.get("hint"):
        e["hint"] = m["hint"]
    if m.get("sound"):
        e["sound"] = m["sound"]
    if m["kind"] == "random":
        e["random"] = True
        e["pool"] = list(m.get("pool") or [])
    return e


def _backup(path):
    bd = os.path.join(DESIGN_DIR, "backups")
    os.makedirs(bd, exist_ok=True)
    dst = os.path.join(bd, "%s.%s.bak" % (os.path.basename(path), datetime.datetime.now().strftime("%Y%m%d_%H%M%S")))
    shutil.copy2(path, dst)
    return dst


def _locked(path, fn, log=print):
    """run fn() holding the edit lock of path (owner perk_machine_maker); raises RuntimeError when someone else has it"""
    try:
        import edit_lock as EL
    except ImportError:
        log("  (edit_lock.py not importable: writing without a lock)")
        return fn()
    if not EL.acquire(path, LOCK_OWNER, ttl=600, wait=10, note="Perk Machine Maker apply"):
        who = EL.who_has(path) or {}
        raise RuntimeError("%s is locked by %s - try again later" % (os.path.basename(path), who.get("owner", "?")))
    try:
        return fn()
    finally:
        EL.release(path, LOCK_OWNER)


def apply(d, write_project=True, write_truth=True, log=print, maps_dir=None):
    """design -> project perks (+ start-room truth machines). -> summary dict"""
    key = d["project"]
    mdir = maps_dir or MAPS_DIR
    pp = os.path.join(mdir, key + ".json")
    res = {"project": pp, "records": 0, "removed": [], "truth": None, "backups": []}
    bad = [t for lv, t in validate(d) if lv == "bad"]
    if bad:
        raise ValueError("fix first: " + "; ".join(bad[:5]))

    def do_project():
        proj = load_json(pp)
        res["backups"].append(_backup(pp))
        drop = {m.get("src_id") for m in d["machines"] if m.get("src_id")} | set(d.get("removed_src") or [])
        keep = []
        for pk in proj.get("perks", []):
            if pk.get("from") == FROM_TAG or pk.get("id") in drop:
                if pk.get("from") != FROM_TAG:
                    res["removed"].append(pk.get("id"))
                continue
            keep.append(pk)
        recs = [project_record(m, proj) for m in d["machines"]]
        proj["perks"] = keep + recs
        proj["saved"] = now()
        dump_json(proj, pp)
        res["records"] = len(recs)
        log("  %s: %d machines written (%d project perks replaced, %d kept)" % (
            os.path.basename(pp), len(recs), len(res["removed"]), len(keep)))
    if write_project:
        _locked(pp, do_project, log)
    tp = None
    if write_truth:
        sr = startroom_maps().get(key)
        if sr and sr[1]:
            tp = os.path.join(mdir, sr[1])
    if tp and os.path.isfile(tp):
        def do_truth():
            t = load_json(tp)
            res["backups"].append(_backup(tp))
            mt = t.setdefault("machines", {})
            for m in d["machines"]:
                k = "wunderfizz" if m["kind"] == "random" else machine_perk_id(m)
                old = mt.get(k) if isinstance(mt.get(k), dict) else {}
                mt[k] = dict(old, **truth_entry(m))
            mt["_perk_machine_maker"] = "%s: entries with by=perk_machine_maker written by tools\\perk_machine_maker.pyw" % now()
            dump_json(t, tp)
            res["truth"] = tp
            log("  %s: machines table updated (%d entries)" % (os.path.basename(tp), len(d["machines"])))
        _locked(tp, do_truth, log)
    return res


# ------------------------------------------------------------------------------------------------ BO7 build
def build_bo7(d, full=False, hosts=None, log=print, staging=None, dry=False):
    """Save & Build into the staging folder only. -> (ok, command, output tail)"""
    key = d["project"]
    st = staging or STAGING
    os.makedirs(st, exist_ok=True)
    sr = startroom_maps().get(key)
    if sr and not full:
        m, _bo3, mh = sr
        hs = hosts or mh or ["firefly", "ruby", "locust", "hornet"]
        cmd = [PY, "-I", os.path.join(HERE, "startroom", "make_startroom.py"), "build", "--maps", m,
               "--hosts", ",".join(hs), "--keep-built", "--out", st]
    else:
        cmd = [PY, "-I", os.path.join(HERE, "map_import.py"), "build", project_path(key), "--mod-dir",
               os.path.join(st, "mods", "blackwing_import_%s" % key)]
    log("  build: " + " ".join('"%s"' % c if " " in c else c for c in cmd))
    if dry:
        return True, cmd, ""
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=PROTO)
    out = (r.stdout or "") + (r.stderr or "")
    ok = r.returncode == 0 and ("BUILD OK" in out or ("make_startroom" in cmd[2] and "BUILD FAILED" not in out))
    with open(os.path.join(st, "last_build_%s.log" % key), "w", encoding="utf-8") as f:
        f.write(out)
    # the importer writes <GKEY>_plan.json next to the project; a full-pack build leaves <key>_plan.json (kept: the
    # Map Maker writes the same file)
    return ok, cmd, out[-3000:]


# ------------------------------------------------------------------------------------------------ BO3 export
BO3_GSC = r'''// zm_bw_perk_machines.gsc - GENERATED by tools\perk_machine_core.py (Blackwing Perk Machine Maker). DO NOT EDIT.
// Map project: @KEY@ (@N@ machines, @STAMP@)
// Sells each placed machine's perk through zm_bw_perks (tools\perk_bo3_gen.py output: zm_bw_perks::buy_id).
// Radiant: every machine prefab holds a script_struct targetname "bw_perk_vend" in front of the cabinet:
//   script_noteworthy  perk id (perks.json) or "random"     script_string  random pool "id,id,..." (empty = all perks)
//   zombie_cost        price (0 = the perk's own cost)       script_label   hint name
//   script_sound       jingle alias (played now and then)    script_parameters  sting alias (played on a buy)
// and an optional script_struct targetname "bw_perk_vend_fx" (script_fxid = an fx registered below).
// UNVERIFIED in game: written by the tool, compiled only.
#using scripts\codescripts\struct;
#using scripts\shared\array_shared;
#using scripts\shared\flag_shared;
#using scripts\shared\laststand_shared;
#using scripts\shared\system_shared;
#using scripts\shared\util_shared;
#using scripts\zm\zm_bw_perks;

@PRECACHE@
#namespace zm_bw_perk_machines;

// = REGISTER_SYSTEM_EX( "zm_bw_perk_machines", &__init__, &__main__, undefined ) written out (no #insert needed)
function autoexec __init__sytem__()
{
    system::register("zm_bw_perk_machines", &__init__, &__main__, undefined);
}

function __init__()
{
@FXREG@
}

function __main__()
{
    level thread setup();
}

function setup()
{
    level flag::wait_till("initial_blackscreen_passed");
    a = struct::get_array("bw_perk_vend", "targetname");
    for(i = 0; i < a.size; i++)
        a[i] thread vend();
    a = struct::get_array("bw_perk_vend_fx", "targetname");
    for(i = 0; i < a.size; i++)
    {
        if(IsDefined(a[i].script_fxid) && IsDefined(level._effect[a[i].script_fxid]))
            PlayFX(level._effect[a[i].script_fxid], a[i].origin, (0, 0, 1));
    }
}

function vend()
{
    level endon("end_game");
    t = Spawn("trigger_radius_use", self.origin + (0, 0, 40), 0, 64, 96);
    t SetCursorHint("HINT_NOICON");
    hint = "Hold ^3[{+activate}]^7 for a perk";
    if(IsDefined(self.script_label))
        hint = self.script_label;
    t SetHintString(hint);
    t TriggerIgnoreTeam();
    cost = 0;
    if(IsDefined(self.zombie_cost))
        cost = Int(self.zombie_cost);
    if(IsDefined(self.script_sound) && self.script_sound != "")
        self thread jingle();
    while(true)
    {
        t waittill("trigger", who);
        if(!IsPlayer(who) || !IsAlive(who) || who laststand::player_is_in_laststand())
            continue;
        id = self.script_noteworthy;
        if(!IsDefined(id))
            continue;
        if(id == "random")
            id = who pick_random(self.script_string);
        if(!IsDefined(id) || !IsDefined(level.bw_by_id) || !IsDefined(level.bw_by_id[id]))
        {
            wait(0.3);
            continue;
        }
        r = level.bw_by_id[id];
        old = r.cost;
        if(cost > 0)
            r.cost = cost;
        ok = who zm_bw_perks::buy_id(id);
        r.cost = old;
        if(IsDefined(ok) && ok && IsDefined(self.script_parameters) && self.script_parameters != "")
            PlaySoundAtPosition(self.script_parameters, self.origin);
        wait(0.3);
    }
}

// a perk the player does not hold yet, from the pool ("" = every registered perk); 24 tries
function pick_random(pool)
{
    ids = undefined;
    if(IsDefined(pool) && pool != "")
        ids = StrTok(pool, ",");
    else if(IsDefined(level.bw_by_id))
        ids = GetArrayKeys(level.bw_by_id);
    if(!IsDefined(ids) || !ids.size)
        return undefined;
    pick = undefined;
    for(i = 0; i < 24; i++)
    {
        pick = ids[RandomInt(ids.size)];
        if(!(self zm_bw_perks::has_id(pick)))
            return pick;
    }
    return pick;
}

function jingle()
{
    level endon("end_game");
    while(true)
    {
        wait(RandomFloatRange(60, 150));
        ps = GetPlayers();
        for(i = 0; i < ps.size; i++)
        {
            if(IsAlive(ps[i]) && DistanceSquared(ps[i].origin, self.origin) < 600 * 600)
            {
                PlaySoundAtPosition(self.script_sound, self.origin);
                break;
            }
        }
    }
}
'''


def bo3_light_rgb(m):
    v = str((m.get("bo3") or {}).get("light") or rgb_light(m))
    nums = re.findall(r"[0-9.]+", v)[:3]
    return " ".join(nums) if len(nums) == 3 else "1 1 1"


def _bo3_prefab_text(m, W):
    """one machine in LOCAL coords (origin = the cabinet's foot, angles 0 = BO3 front -Y)"""
    b3 = m.get("bo3") or {}
    pid = machine_perk_id(m)
    if b3.get("prefab"):
        W.prefab(b3["prefab"], (0, 0, 0), 0)
        W.count("stock_prefab")
    else:
        W.entity([("classname", "script_model"), ("angles", "0 0 0"), ("model", b3.get("model") or BO3_FALLBACK_MODEL),
                  ("origin", "0 0 0"), ("targetname", "bw_perk_vend_model")])
        W.entity([("classname", "script_model"), ("angles", "0 0 0"), ("model", "zm_collision_perks1"),
                  ("origin", "0 0 0"), ("targetname", "bw_perk_vend_clip")])
        W.count("cabinet")
    # the buy point: BO3 stock-prefab machines sell their stock perk themselves (no bw struct)
    if not (b3.get("prefab") and m.get("kind") == "stock"):
        price = int(m.get("price") or 0)
        hint = "Hold ^3[{+activate}]^7 for %s [Cost: %d]" % (re.sub(r'["\\]', "'", m.get("hint") or machine_name(m)),
                                                            shop_price(m))
        keys = [("angles", "0 0 0"), ("origin", "0 -40 0"), ("targetname", "bw_perk_vend"),
                ("script_noteworthy", "random" if m["kind"] == "random" else pid),
                ("zombie_cost", str(price)), ("script_label", hint), ("_color", "0 1 1")]
        if m["kind"] == "random" and m.get("pool"):
            keys.append(("script_string", ",".join(m["pool"])))
        if b3.get("jingle"):
            keys.append(("script_sound", b3["jingle"]))
        if b3.get("sting"):
            keys.append(("script_parameters", b3["sting"]))
        W.struct(keys)
    W.entity([("classname", "light"), ("PRIMARY_TYPE", "PRIMARY_OMNI"), ("ENABLE_FALLOFF", "1"), ("_color", bo3_light_rgb(m)),
              ("def", "white_light"), ("name", "perk_spot_light_%s" % norm_id(m["id"])), ("origin", "0 -24 104"),
              ("radius", str(int(b3.get("light_radius") or 110))), ("stops", "6"), ("shadowUpdate", "Never"),
              ("client_server", "ClientSide"), ("lightingstate1", "1"), ("lightingstate2", "1"),
              ("lightingstate3", "1"), ("lightingstate4", "1")], layer="000_Global/Lights")
    if b3.get("fx"):
        W.struct([("angles", "-90 0 0"), ("origin", "0 0 4"), ("targetname", "bw_perk_vend_fx"),
                  ("script_fxid", "bw_pm_" + norm_id(b3["fx"]))])
    return W.text()


def bo3_yaw(m):
    """Radiant angles yaw for a cabinet whose front looks m["facing"] (BO3 cabinets look -Y at yaw 0)"""
    return round((float(m.get("facing", 270)) - BO3_FRONT) % 360.0, 1)


def export_bo3(d, out=None, log=print, compile_check=True):
    """-> report dict; files under <out>\\<project>\\"""
    import export_to_bo3 as X     # Writer / prefab writing of the BO3 Map Maker export
    key = d["project"]
    root = os.path.join(out or BO3_OUT, key)
    pre_rel = "blackwing/perk_machines/%s" % key
    pre_dir = os.path.join(root, "map_source", "_prefabs", "blackwing", "perk_machines", key)
    for sub in (pre_dir, os.path.join(root, "scripts", "zm"), os.path.join(root, "sound", "aliases"),
                os.path.join(root, "zone")):
        os.makedirs(sub, exist_ok=True)
    rep = {"project": key, "out": root, "made": now(), "machines": [], "models": [], "aliases_new": [],
           "aliases_known": [], "fx": [], "checks": [], "warnings": []}
    allw = X.Writer(key + "/perk_machines/all")
    fxs = []
    for m in d["machines"]:
        fill_defaults(m)
        W = X.Writer("%s/perk_machines/%s" % (key, m["id"]))
        text = _bo3_prefab_text(m, W)
        fn = "pm_%s.map" % norm_id(m["id"])
        with open(os.path.join(pre_dir, fn), "w", encoding="utf-8", newline="\r\n") as f:
            f.write(text)
        b3 = m.get("bo3") or {}
        allw.prefab(fn[:-4], tuple(m["pos"]), bo3_yaw(m), path="_prefabs/" + pre_rel)
        if b3.get("model") and not b3.get("prefab"):
            rep["models"].append(b3["model"])
        if b3.get("fx"):
            fxs.append(b3["fx"])
        rep["machines"].append({"id": m["id"], "name": machine_name(m), "kind": m["kind"], "perk": machine_perk_id(m),
                                "prefab": "_prefabs/%s/%s" % (pre_rel, fn), "pos": m["pos"], "angles_yaw": bo3_yaw(m),
                                "as": ("stock prefab " + b3["prefab"]) if b3.get("prefab") else "cabinet " + b3.get("model", "")})
    with open(os.path.join(pre_dir, "all_%s.map" % key), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(allw.text())
    # GSC
    fxs = sorted(set(fxs))
    rep["fx"] = fxs
    pre = "\n".join('#precache( "fx", "%s" );' % fx for fx in fxs)
    reg = "\n".join('    level._effect["bw_pm_%s"] = "%s";' % (norm_id(fx), fx) for fx in fxs) or "    // no fx"
    gsc = BO3_GSC.replace("@KEY@", key).replace("@N@", str(len(d["machines"]))).replace("@STAMP@", now()) \
        .replace("@PRECACHE@", pre).replace("@FXREG@", reg)
    gp = os.path.join(root, "scripts", "zm", "zm_bw_perk_machines.gsc")
    with open(gp, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(gsc)
    # sound aliases: the owner's existing aliases are reused; new names get a row pointing at a .wav to add
    known, header = owner_aliases()
    cols = (header or BO3_ALIAS_HEADER_FALLBACK).split(",")
    rows = []
    for m in d["machines"]:
        b3 = m.get("bo3") or {}
        for a in (b3.get("jingle"), b3.get("sting")):
            if not a:
                continue
            if a in known:
                rep["aliases_known"].append(a)
                continue
            if a in rep["aliases_new"]:
                continue
            rep["aliases_new"].append(a)
            row = [""] * len(cols)
            vals = {"Name": a, "FileSpec": "blackwing\\perk_machines\\%s.wav" % a, "Template": "OUTBREAK_3D_MOD",
                    "VolMin": "70", "VolMax": "70", "DistMin": "150", "DistMaxDry": "700", "DistMaxWet": "900"}
            for i, c in enumerate(cols):
                row[i] = vals.get(c, "")
            rows.append(",".join(row))
    with open(os.path.join(root, "sound", "aliases", "zm_bw_perk_machines.csv"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(",".join(cols) + "\n" + "\n".join(rows) + ("\n" if rows else ""))
    # zone
    zl = ["// Blackwing Perk Machine Maker (%s): add to <map>\\zone_source\\<map>.zone" % key,
          "scriptparsetree,scripts/zm/zm_bw_perk_machines.gsc"]
    zl += ["xmodel,%s" % mdl for mdl in sorted(set(rep["models"]))]
    zl += ["xmodel,zm_collision_perks1"] if rep["models"] else []
    zl += ["fx,%s" % fx for fx in fxs]
    if rows:
        zl.append("sound,zm_bw_perk_machines")
    with open(os.path.join(root, "zone", "zm_bw_perk_machines.zone"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(zl) + "\n")
    # sheet patch for the owner's own perk script (outbreak_perk_slots fixed machines read sheets/perks.json rows)
    patch = []
    orows = owner_perk_rows()
    for m in d["machines"]:
        pid = machine_perk_id(m)
        if not pid:
            continue
        b3 = m.get("bo3") or {}
        patch.append({"id": pid, "in_owner_sheet": pid in orows, "machine_x": round(m["pos"][0]),
                      "machine_y": round(m["pos"][1]), "machine_z": round(m["pos"][2]),
                      "machine_angles_yaw": bo3_yaw(m), "machine_model": b3.get("model") or "",
                      "cost": shop_price(m), "light_color": bo3_light_rgb(m), "jingle_alias": b3.get("jingle") or "",
                      "sting_alias": b3.get("sting") or ""})
    dump_json({"_about": "fields to paste into the owner's BO3 sheets/perks.json rows (this tool never writes his "
                         "project). machine_angles_yaw: BO3 cabinets look -Y at yaw 0.", "rows": patch},
              os.path.join(root, "owner_sheet_patch.json"))
    with open(os.path.join(root, "README.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write(README_BO3.format(key=key, n=len(d["machines"]), stamp=now(), pre=pre_rel,
                                  new=", ".join(rep["aliases_new"]) or "none"))
    # checks
    for m in rep["machines"]:
        pt = os.path.join(root, "map_source", m["prefab"].replace("/", os.sep))
        with open(pt, encoding="utf-8") as f:
            txt = f.read()
        okb = txt.count("{") == txt.count("}") and txt.startswith("iwmap 4")
        rep["checks"].append(("prefab %s" % m["id"], okb))
    if compile_check and os.path.isfile(ACTS):
        # the GSC uses no #insert macros, so acts compiles the whole file (the #using targets are not resolved)
        rc, txt = _acts_bo3(gp, root)
        rep["checks"].append(("acts gscc -g bo3 compiles", rc == 0))
        rep["acts_exit"] = rc
        if rc != 0:
            rep["warnings"] += [l for l in txt.splitlines() if l.strip()][-5:]
    rep["ok"] = all(ok for _, ok in rep["checks"])
    dump_json(rep, os.path.join(root, "report.json"))
    log("  BO3 export %s: %d machine prefabs + all_%s.map, GSC, %d new alias rows, zone, README -> %s" % (
        "OK" if rep["ok"] else "WITH PROBLEMS", len(rep["machines"]), key, len(rows), root))
    return rep


def _acts_bo3(gsc_path, work):
    """acts gscc -g bo3 on a copy (the BO3 Mod Tools headers are not there: only errors in our own lines count)"""
    tmp = os.path.join(work, "_acts")
    os.makedirs(tmp, exist_ok=True)
    try:
        p = _acts_run([ACTS, "gscc", "-g", "bo3", "-p", "pc", "-o", os.path.join(tmp, "out"), gsc_path],
                           capture_output=True, text=True, timeout=300)
        txt = (p.stdout or "") + (p.stderr or "")
        rc = p.returncode
    except (OSError, subprocess.SubprocessError) as ex:
        txt, rc = "acts did not run: %s" % ex, -1
    shutil.rmtree(tmp, ignore_errors=True)
    return rc, txt


README_BO3 = r"""BLACKWING PERK MACHINES FOR BLACK OPS III - {key} ({n} machines, generated {stamp})
==========================================================================================
Made by tools\perk_machine_maker.pyw (Blackwing Perk Machine Maker). Nothing here was copied into any BO3 map or mod.

Files
  map_source\_prefabs\{pre}\pm_<id>.map     one prefab per machine (local: origin = cabinet foot, front -Y)
  map_source\_prefabs\{pre}\all_{key}.map   every machine placed at its map spot + facing (Map Maker coords =
                                            BO3 world units): place THIS prefab at 0 0 0 in your map
  scripts\zm\zm_bw_perk_machines.gsc        sells each machine's perk (needs zm_bw_perks.gsc from tools\perk_bo3_gen.py)
  sound\aliases\zm_bw_perk_machines.csv     alias rows for jingles / stings your project does not have yet ({new})
  zone\zm_bw_perk_machines.zone             zone lines
  owner_sheet_patch.json                    machine_x / y / z / yaw / model / light / jingle for sheets\perks.json rows
                                            (outbreak_perk_slots.gsc fixed machines) if you use YOUR perk script instead
  report.json                               what was written + checks

Install
 1. copy map_source\_prefabs\blackwing\ into <BO3 root>\map_source\_prefabs\  (Radiant: Misc > Prefab, pick
    all_{key}.map, place at 0 0 0 - or place single pm_<id>.map prefabs yourself)
 2. copy scripts\zm\zm_bw_perk_machines.gsc next to zm_bw_perks.gsc (usermaps\<map>\scripts\zm\) and add
        #using scripts\zm\zm_bw_perk_machines;
    to your map's main GSC. Set dvar bw_perks_machine 0 if you do not want zm_bw_perks' own rotating BLACKWING FIZZ.
 3. add the zone lines; put each NEW alias .wav at sound_assets\blackwing\perk_machines\<alias>.wav (or change the alias
    in the tool to one you have).
 4. Light: each prefab has an omni light (perk colour, radius from the tool) over the cabinet - compile lights.

Stock perks (Juggernog, Quick Revive, Speed Cola, Double Tap, Stamin-Up, Deadshot, Mule Kick) use the STOCK vending prefab
(_prefabs/zm/zm_core/vending_*_struct.map) and sell the real stock perk: no bw_perk_vend struct is written for them.
UNVERIFIED in game: prefabs + GSC are generated and syntax-checked, not played.
"""


# ------------------------------------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Perk Machine Maker (engine)")
    ap.add_argument("cmd", choices=["list", "init", "check", "apply", "build", "bo3"])
    ap.add_argument("key", nargs="?")
    ap.add_argument("--no-truth", action="store_true")
    ap.add_argument("--full", action="store_true", help="build the full import pack, not the start room")
    ap.add_argument("--hosts", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        srm = startroom_maps()
        for k in list_projects():
            dp = design_path(k)
            print("%-34s %s%s" % (k, "design " if os.path.isfile(dp) else "       ",
                                  "start room: %s" % srm[k][0] if k in srm else ""))
        return 0
    if not a.key:
        ap.error("key needed")
    if a.cmd == "init":
        d = design_from_project(a.key)
        print(save_design(d), len(d["machines"]), "machines")
        return 0
    d = load_design(a.key)
    if a.cmd == "check":
        proj = load_project(a.key)
        bad = 0
        for lv, t in validate(d, proj):
            print("%-4s %s" % (lv, t))
            bad += lv == "bad"
        return 1 if bad else 0
    if a.cmd == "apply":
        save_design(d)
        print(json.dumps(apply(d, write_truth=not a.no_truth), indent=1))
        return 0
    if a.cmd == "build":
        ok, _cmd, tail = build_bo7(d, full=a.full, hosts=a.hosts.split(",") if a.hosts else None, dry=a.dry)
        print(tail)
        print("BUILD", "OK" if ok else "FAILED")
        return 0 if ok else 1
    if a.cmd == "bo3":
        rep = export_bo3(d, a.out)
        return 0 if rep["ok"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
