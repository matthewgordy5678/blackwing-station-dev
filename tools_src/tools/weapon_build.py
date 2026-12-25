"""Blackwing Weapon Maker: data, checks and SAVE & BUILD (main pc helper WEAPON MAKER, 11-29). No window here.
Run the checks with py -3.12 (lupa). The window is tools\\weapon_maker.pyw.

    py -3.12 weapon_build.py check                                   checks of data\\weapons_map.json only (no files written)
    py -3.12 weapon_build.py build --stage <dir> [--pending <p.json>]  CHECK: stage every generated file, run every check
    py -3.12 weapon_build.py build --stage <dir> [--pending <p.json>] --apply --pack
                                                                     SAVE & BUILD: the same, then (only when all checks
                                                                     pass) back up, copy, pack the scripts for BO7
                          without --pack (Text Maker)                copy only: BO7 gets the script with the next packing
    py -3.12 weapon_build.py undo [--backup <dir>]                   the last Save & Build back out of the game (only while nobody
                                                                     changed its files since)
    py -3.12 weapon_build.py export [--out <dir>]                    weapon list for the owner's sheet (CSV + Markdown)

SOURCE OF TRUTH: data\\weapons_map.json. tools\\bo3_weapons_to_bo7.py stays the generator: this file calls its own
write_gsc / write_lua / write_review with HERE pointed at the stage folder, so the game files come out exactly as the
generator makes them. (A plain "bo3_weapons_to_bo7.py" run re-imports from BO3; it refuses once this tool saved edits.)

pending.json (written by weapon_maker.pyw): {"guns": {key: gun | null}, "order": [new keys], "gauntlet": [19 keys] | null}
  Only those guns / the gauntlet change; everything else is read fresh from weapons_map.json at build time.
Build steps: 1 merge  2 checks (names, stems, Harvest rule, effect values, gauntlet)  3 stage (weapons_map.json, review,
  zm_blackwing_weapons.gsc, blackwing_weapons_post.lua)  4 lupa (Lua 5.1) runs the Lua (rows + gun count, no new
  globals), acts gscc -g bo7 -p pc compiles the GSC, gscd -a shows 0 GetZero  5 (--apply, BO7 closed) backup to
  <backups>\\<MMDD_HHMM>_weaponmaker\\ (+RESTORE.txt), copy, gsc_bundle.py install (Kronos only loads the bundles in
  scripts\\), look into the bundle. When any of that fails, the files this build copied are put back (gsc_bundle puts its own
  back); a file another tool changed meanwhile is left alone. The friends' Drive zip is not made here: that is the Release
  Maker's work, after a test.
The last line printed is "RESULT <json>".
"""
import copy
import csv
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_weapons_to_bo7 as W  # noqa: E402

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    import bw_paths
    WORKBENCH = bw_paths.workbench()
    KRONOS = bw_paths.kronos()
    BACKUP_ROOT = os.environ.get("BW_WEAPONMAKER_BACKUP") or bw_paths.backups()
    ACTS = bw_paths.acts()
except ImportError:
    bw_paths = None
    WORKBENCH = os.path.dirname(HERE)
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    BACKUP_ROOT = os.environ.get("BW_WEAPONMAKER_BACKUP") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
if os.environ.get("BW_WEAPONMAKER_WORKBENCH"):      # tests: a sandbox copy of the workbench + mod folder
    WORKBENCH = os.environ["BW_WEAPONMAKER_WORKBENCH"]
if os.environ.get("BW_WEAPONMAKER_KRONOS"):
    KRONOS = os.environ["BW_WEAPONMAKER_KRONOS"]

MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
DATA_JSON = os.path.join(WORKBENCH, "data", "weapons_map.json")
REVIEW_MD = os.path.join(WORKBENCH, "data", "weapons_review.md")
EXPORT_DIR = os.path.join(WORKBENCH, "data", "weapons_export")
# one line per Save & Build that changed weapons_map.json; while it exists, a plain bo3_weapons_to_bo7.py run refuses to
# re-import from BO3 (that would throw the edits away). weapons_map.json itself gets no stamp (round trips stay exact).
SAVE_LOG = os.path.join(WORKBENCH, "data", "weapon_maker_log.json")
GSC_NAME, LUA_NAME = "zm_blackwing_weapons.gsc", "blackwing_weapons_post.lua"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def targets():
    """game / workbench file -> path inside the stage folder"""
    return [
        (DATA_JSON, os.path.join("data", "weapons_map.json")),
        (REVIEW_MD, os.path.join("data", "weapons_review.md")),
        (os.path.join(WORKBENCH, "staged", "weapons", "scripts", GSC_NAME), os.path.join("staged", "weapons", "scripts", GSC_NAME)),
        (os.path.join(WORKBENCH, "staged", "weapons", "lua", LUA_NAME), os.path.join("staged", "weapons", "lua", LUA_NAME)),
        (os.path.join(MOD, "gsc_src", GSC_NAME), os.path.join("staged", "weapons", "scripts", GSC_NAME)),  # GSC 64 LIMIT: source
        (os.path.join(MOD, "lua", LUA_NAME), os.path.join("staged", "weapons", "lua", LUA_NAME)),
    ]


# ===================================================================================================== words
GROUPS = {  # group -> (plain name, gets a Settings > ARMORY give row)
    "sw": ("Star Wars", True), "ww": ("Wonder weapon", True), "hol": ("Holiday", True),
    "cl1": ("Classic: rifles / LMGs / snipers / launchers", True), "cl2": ("Classic: SMGs / shotguns / pistols", True),
    "saber": ("Lightsaber", True), "bo7": ("BO7 native (BO7's own gun, no give row)", False),
    "equip": ("Equipment (BO7's own, no give row)", False),
}
GIVE_GROUPS = [k for k, _n, _d in W.ROWS]
RARITY = W.RARITY_WORDS                                     # 0 Common .. 5 Wonder
RARITY_RGB = ["#FFFFFF", "#7CE36B", "#4AA8FF", "#B36BFF", "#FFD27A", "#FF7A3D"]   # = the Lua label colours (RAR)
SABER_ELEMENTS = {1: "Freeze (blue)", 2: "Burn (red)", 3: "Chain lightning (purple)", 4: "Throw weak zombies (green)"}
HOLIDAY_MAPS = {"harvest": "Harvest Feast (Thanksgiving)", "yule": "Yuletide (Christmas)", "hoth": "Hoth", "all": "every map"}

# effect kind -> plain name, what it does, [(arg name, unit, default, min, max)] in the GSC's order (template bw_wp_fx_one).
# units: "s10" = tenths of a second (shown as seconds), "pct" = %, "r" = game units (about 40 = 1 metre), "n" = a count.
FX_KINDS = {
    "slow": ("Slow", "every hit slows the zombie", [("walk speed left", "pct", 50, 5, 95), ("for", "s10", 20, 1, 200)]),
    "freeze": ("Freeze", "N hits freeze the zombie solid; can chill the zombies around it",
               [("hits to freeze", "n", 3, 1, 20), ("frozen for", "s10", 30, 1, 200), ("chill radius (0 = none)", "r", 0, 0, 600),
                ("chilled walk speed", "pct", 45, 5, 95)]),
    "stun": ("Stun", "the zombie hit stops for a moment", [("stopped for", "s10", 15, 1, 100)]),
    "chain": ("Chain lightning", "lightning jumps from zombie to zombie",
              [("jumps", "n", 4, 1, 12), ("jump range", "r", 260, 50, 800), ("damage (% of max health)", "pct", 40, 0, 100),
               ("stun each", "s10", 15, 0, 100)]),
    "burn": ("Burn", "sets the zombie on fire", [("burns for", "s10", 30, 5, 200), ("total damage (% of max health)", "pct", 25, 1, 100)]),
    "blast": ("Blast", "an explosion around the hit", [("radius", "r", 120, 20, 600), ("damage (% of max health)", "pct", 25, 1, 100)]),
    "fling": ("Rag-doll weak zombies", "kills zombies below a health share with a rag-doll, staggers the rest (no push)",
              [("kills below (% health left)", "pct", 60, 1, 100), ("stagger", "s10", 15, 0, 100)]),
    "cloud": ("Poison cloud", "a cloud that slows and hurts every zombie in it",
              [("radius", "r", 140, 40, 600), ("lasts", "s10", 40, 5, 300), ("damage a tick (% of max health)", "pct", 6, 1, 30),
               ("walk speed in it", "pct", 60, 5, 95)]),
    "pop": ("Kills pop", "a kill explodes and hurts the zombies next to it",
            [("radius", "r", 120, 20, 600), ("damage (% of max health)", "pct", 30, 1, 100)]),
    "heal": ("Heal on kill", "a kill gives the player health back", [("health back", "n", 10, 1, 100)]),
    "random": ("Random", "a random card each hit: freeze, rag-doll, burn, chain or stun", []),
    "timefreeze": ("Time-freeze", "the zombie freezes in time, then takes a bonus hit",
                   [("frozen for", "s10", 30, 5, 200), ("bonus hit (% of max health)", "pct", 50, 1, 100)]),
    "vortex": ("Hold and crush", "holds every zombie near the hit, then crushes them",
               [("radius", "r", 180, 40, 600), ("held for", "s10", 30, 5, 200), ("crush damage (% of max health)", "pct", 40, 1, 100)]),
    "flare": ("Flare", "a flare that blows up after a delay",
              [("delay", "s10", 20, 1, 100), ("radius", "r", 160, 40, 600), ("damage (% of max health)", "pct", 50, 1, 100)]),
    "flash": ("Flash", "a blinding flash holds every zombie near the hit", [("radius", "r", 180, 40, 600), ("held for", "s10", 25, 1, 100)]),
    "saber": ("Lightsaber element", "melee hits deal extra damage plus the element; N kills awaken the blade (stronger)",
              [("element", "n", 1, 1, 4), ("melee damage (% of max health)", "pct", 50, 1, 300), ("kills to awaken", "n", 40, 1, 1000)]),
}
FX_ORDER = ["slow", "freeze", "stun", "chain", "burn", "blast", "cloud", "pop", "heal", "random", "timefreeze", "vortex", "flare",
            "flash", "fling", "saber"]
NOT_POSSIBLE = "Knock-back (push) and pull are not possible: BO7 has no proven call to move a zombie."

# where a BO7 stem loads (<bo7_dump>\inventory.md + the generator's BO7 notes). "all" = every Zombies map.
HOST_MAPS = ["zm_sat_firefly", "zm_sat_hornet", "zm_sat_locust", "zm_sat_mantis", "zm_sat_ruby", "zm_sat_scarab", "zm_sat_ztron4"]
MAP_ONLY = {"sat_ww_firefly": "zm_sat_firefly", "sat_ww_hornet": "zm_sat_hornet", "sat_ww_locust": "zm_sat_locust",
            "sat_ww_mantis": "zm_sat_mantis", "sat_ww_ruby": "zm_sat_ruby", "sat_ww_scarab": "zm_sat_scarab",
            "sat_ar_ztrondg2": "zm_sat_ztron4", "sat_pi_ztronraygun": "zm_sat_ztron4", "sat_lm_ztronjetgun": "zm_sat_ztron4",
            "sat_lm_ztrondeathmachine": "zm_sat_ztron4"}
STAR_WARS_WORDS = re.compile(r"\b(blaster|saber|sith|jedi|force|wookiee|droid|clone|imperial|rebel|mandalorian|beskar|kyber|"
                             r"bowcaster|tusken|e-11|e-5|dl-44|dc-1\d\w*|a280|se-14|rg-4d|z-6|stormtrooper|vader|emperor)\b", re.I)


def stem_map(stem):
    """'all' or the one map a stem loads on"""
    return MAP_ONLY.get(W.short(stem), "all") if stem else "all"


def stem_label(stem):
    b = W.BO7.get(stem)
    if not b:
        return "%s (unknown)" % stem
    where = stem_map(stem)
    return "%s - %s (%s%s)" % (stem, b[0], "every map" if where == "all" else where + " only", "" if b[3] else ", not proven")


def is_star_wars(g):
    if "star_wars" in g:
        return bool(g["star_wars"])
    if g.get("group") in ("sw", "saber"):
        return True
    if g.get("group") == "ww" and g.get("map") == "all":     # Map 1 / Mustafar wonder weapons (Star Wars names)
        return True
    return False


def give_able(g):
    return g.get("status") == "mapped" and g.get("group") in GIVE_GROUPS


def fx_parts(fx):
    """'chain.4.260.50.20+slow.45.20' -> [('chain', [4, 260, 50, 20]), ('slow', [45, 20])]; '-' -> []"""
    out = []
    if not fx or fx == "-":
        return out
    for part in fx.split("+"):
        t = part.split(".")
        args = []
        for x in t[1:]:
            try:
                args.append(int(x))
            except ValueError:
                args.append(x)
        out.append((t[0], args))
    return out


def fx_join(parts):
    s = "+".join(".".join([k] + [str(int(a)) for a in args]) for k, args in parts)
    return s or "-"


def show_arg(unit, v):
    if not isinstance(v, int):
        return str(v)
    if unit == "s10":
        return ("%.1f s" % (v / 10.0)).replace(".0 s", " s")
    if unit == "pct":
        return "%d%%" % v
    return str(v)


def fx_words(fx):
    """plain words for an effect string"""
    parts = fx_parts(fx)
    if not parts:
        return "no effect"
    out = []
    for k, args in parts:
        spec = FX_KINDS.get(k)
        if not spec:
            out.append("unknown effect '%s'" % k)
            continue
        if k == "saber":
            el = args[0] if args else 1
            bits = [SABER_ELEMENTS.get(el, "element %s" % el)]
            if len(args) > 1:
                bits.append("melee +%s%% max health" % args[1])
            bits.append("awakens after %s kills" % (args[2] if len(args) > 2 else 40))
            out.append("Lightsaber: " + ", ".join(bits))
            continue
        bits = ["%s %s" % (a[0], show_arg(a[1], args[i])) for i, a in enumerate(spec[2]) if i < len(args)]
        out.append(spec[0] + (": " + ", ".join(bits) if bits else ""))
    return " + ".join(out)


def gauntlet_of(data):
    return list(data.get("gauntlet") or [])


def where_list(g, data):
    """plain availability tags: box, wall, gauntlet #N, give, wonder / build / map (from the data, not the 'where' text)"""
    tags = []
    if g.get("box_sw", 0) > 0 or g.get("box_hv", 0) > 0:
        tags.append("box")
    if any(str(w).startswith("wall") for w in g.get("where") or []):
        tags.append("wall")
    gg = gauntlet_of(data)
    if g["key"] in gg:
        tags.append("gauntlet #%d" % (gg.index(g["key"]) + 1))
    if give_able(g):
        tags.append("give")
    for w in g.get("where") or []:
        w = str(w)
        if w.startswith(("wonder weapon", "EE build", "buildable", "shrine")):
            tags.append(w.split(" (")[0])
    return tags


# ===================================================================================================== load / save
def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def load_data(path=None):
    with open(path or DATA_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def json_bytes(data, like=None):
    """the generator's style: json.dump(indent=1, ensure_ascii=False), CRLF when the old file has it, no newline at the end"""
    txt = json.dumps(data, indent=1, ensure_ascii=False)
    crlf = True
    if like and os.path.isfile(like):
        with open(like, "rb") as fh:
            crlf = b"\r\n" in fh.read(4096)
    if crlf:
        txt = txt.replace("\n", "\r\n")
    return txt.encode("utf-8")


def recompute(data):
    """what bo3_weapons_to_bo7.main() derives from the gun rows: gsc_index, the default names per theme, counts"""
    out = data["guns"]
    gun_rows = [e for e in out if give_able(e)]
    for e in out:
        if not give_able(e):
            e.pop("gsc_index", None)
    for i, e in enumerate(gun_rows):
        e["gsc_index"] = i
    pref_sw = {"sw": 0, "ww": 1, "cl1": 2, "cl2": 2, "hol": 9, "saber": 9}
    pref_hv = {"hol": 0, "cl1": 1, "cl2": 1, "sw": 9, "ww": 9, "saber": 9}
    dsw, dhv = {}, {}
    for e in sorted(gun_rows, key=lambda e: (pref_sw[e["group"]], -e["box_sw"], -e["confidence"])):
        if pref_sw[e["group"]] < 9:
            dsw.setdefault(W.short(e["bo7_stem"]), e["key"])
    for e in sorted(gun_rows, key=lambda e: (pref_hv[e["group"]], -e["box_hv"], -e["confidence"])):
        if pref_hv[e["group"]] < 9 and (e["group"] != "hol" or e["map"] in ("all", "harvest")) and not is_star_wars(e):
            dhv.setdefault(W.short(e["bo7_stem"]), e["key"])
    skipped, parked = data.get("skipped") or [], data.get("parked") or []
    c = data.get("counts") or {}
    c.update({
        "bo3_total": len(out) + len(skipped),
        "v1_already_mapped": len([e for e in out if e.get("v1")]),
        "newly_mapped": len([e for e in out if not e.get("v1") and e["status"] == "mapped"]),
        "bo7_native": len([e for e in out if e["status"] == "native"]),
        "not_possible": len([e for e in out if e["status"] == "not_possible"]) + len(skipped),
        "partial_effects": len([e for e in out if str(e.get("fx_note", "")).startswith("partial")]),
        "parked_pack_guns_not_in_bo3_build": len(parked),
        "give_rows": {k: len([e for e in gun_rows if e["group"] == k]) for k in GIVE_GROUPS},
        "box_sw": len([e for e in gun_rows if e["box_sw"] > 0]), "box_hv": len([e for e in gun_rows if e["box_hv"] > 0]),
    })
    data["counts"] = c
    data["count"] = len(out)
    data["default_sw"], data["default_hv"] = dsw, dhv
    return data


def set_stems(g, stems):
    """new BO7 stems: the derived fields follow (as the generator's add() sets them)"""
    g["bo7_stems"] = list(stems)
    st = g["bo7_stems"]
    b7 = W.BO7.get(st[0], (st[0], "?", "", False)) if st else ("", "", "", False)
    g["bo7_name"], g["bo7_class"] = b7[0], b7[1]
    g["bo7_stem"] = st[0] if st else ""
    g["proven_give"] = bool(st) and any(W.BO7.get(s, ("", "", "", False))[3] for s in st)


def set_gauntlet_where(data, gauntlet):
    """the gauntlet changed: every gun's 'gauntlet #N' text follows (in place, so the other 'where' entries keep order)"""
    data["gauntlet"] = list(gauntlet)
    for g in data["guns"]:
        wh = list(g.get("where") or [])
        old = [i for i, w in enumerate(wh) if re.fullmatch(r"gauntlet #\d+", str(w))]
        want = ("gauntlet #%d" % (gauntlet.index(g["key"]) + 1)) if g["key"] in gauntlet else None
        if old and want:
            wh[old[0]] = want
            for i in reversed(old[1:]):
                del wh[i]
        elif old:
            for i in reversed(old):
                del wh[i]
        elif want:
            at = len([w for w in wh if str(w) == "box" or str(w).startswith("wall")])
            wh.insert(at, want)
        if wh != (g.get("where") or []):
            g["where"] = wh


def slug(s):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", (s or "").lower())).strip("_")


def new_gun(data, name, stems, group, rarity=2, fx="-", box_sw=0, box_hv=0, wall_cost=0, pap_name=None, gmap="all",
            star_wars=None):
    """a gun made with the Weapon Maker (key wm_<name>)"""
    used = {g["key"] for g in data["guns"]}
    base = "wm_" + (slug(name) or "gun")
    key, n = base, 2
    while key in used:
        key = "%s_%d" % (base, n)
        n += 1
    b7 = W.BO7.get(stems[0], ("", "", "", False)) if stems else ("", "", "", False)
    g = {"key": key, "bo3_id": "weapon_maker:" + key, "bo3_class": "maker", "group": group, "map": gmap,
         "our_name": name, "pap_name": pap_name or (name + " (Upgraded)"), "bo7_stems": list(stems),
         "feel": "made with the Weapon Maker; BO7 feel: %s" % b7[2], "confidence": 3, "where": [],
         "box_sw": int(box_sw), "box_hv": int(box_hv), "wall_cost": int(wall_cost), "fx": fx or "-",
         "fx_note": "made with the Weapon Maker" if fx and fx != "-" else "", "source": "weapon_maker " + datetime.date.today().isoformat(),
         "status": "mapped", "v1": False, "rarity": int(rarity), "made_by": "weapon_maker"}
    if star_wars is not None:
        g["star_wars"] = bool(star_wars)
    set_stems(g, stems)
    if g["box_sw"] or g["box_hv"]:
        g["where"].append("box")
    return g


# ===================================================================================================== checks
def validate(data, changed=None):
    """[(level 'ERROR'/'WARN', key, message)]. changed = keys new or renamed in this session (their duplicate names are errors)"""
    changed = set(changed or [])
    probs = []
    guns = data["guns"]
    keys = [g["key"] for g in guns]
    for k in sorted({k for k in keys if keys.count(k) > 1}):
        probs.append(("ERROR", k, "two guns have the key '%s'" % k))
    names = {}
    for g in guns:
        if give_able(g):
            names.setdefault(g["our_name"].strip().lower(), []).append(g["key"])
    for nm, ks in names.items():
        if len(ks) > 1:
            lvl = "ERROR" if changed & set(ks) else "WARN"
            for k in ks:
                probs.append((lvl, k, "the name '%s' is used by %d guns (%s)" % (nm, len(ks), ", ".join(ks))))
    for g in guns:
        k = g["key"]
        if g.get("status") != "mapped":
            continue
        if not g.get("our_name", "").strip():
            probs.append(("ERROR", k, "no name"))
        for f in ("our_name", "pap_name"):
            v = str(g.get(f) or "")
            if "|" in v or '"' in v or "\\" in v:
                probs.append(("WARN", k, "%s has | \" or \\ (the game file swaps them out)" % f))
            if len(v) > 40:
                probs.append(("WARN", k, "%s is long (%d letters); the label by the ammo may cut it" % (f, len(v))))
        if not g.get("pap_name", "").strip():
            probs.append(("WARN", k, "no Pack-a-Punch name"))
        st = g.get("bo7_stems") or []
        if not st:
            probs.append(("ERROR", k, "no BO7 gun chosen"))
        for s in st:
            if s not in W.BO7:
                probs.append(("ERROR", k, "BO7 gun '%s' does not exist on any host map (not in the BO7 list)" % s))
        if len(st) != len(set(st)):
            probs.append(("WARN", k, "the same BO7 gun is in the list twice"))
        if st and all(stem_map(s) != "all" for s in st if s in W.BO7):
            maps = sorted({stem_map(s) for s in st})
            probs.append(("WARN", k, "every BO7 gun in the list loads only on %s: on other maps it cannot be given (add an "
                                     "every-map gun at the end)" % ", ".join(maps)))
        r = g.get("rarity")
        if not isinstance(r, int) or not 0 <= r <= 5:
            probs.append(("ERROR", k, "rarity must be 0..5"))
        for f, lo, hi in (("box_sw", 0, 50), ("box_hv", 0, 50)):
            v = g.get(f)
            if not isinstance(v, int) or not lo <= v <= hi:
                probs.append(("ERROR", k, "%s must be a whole number %d..%d" % (f, lo, hi)))
        wc = g.get("wall_cost")
        if not isinstance(wc, int) or not 0 <= wc <= 100000:
            probs.append(("ERROR", k, "wall cost must be a whole number 0..100000"))
        elif wc % 10:
            probs.append(("WARN", k, "wall cost %d is not a round number" % wc))
        if is_star_wars(g) and (g.get("box_hv") or 0) > 0:
            probs.append(("ERROR", k, "Star Wars gun in the Harvest box pool (Harvest = NO Star Wars): set the Harvest weight to 0"))
        if not is_star_wars(g) and (g.get("box_hv") or 0) > 0:
            for f in ("our_name", "pap_name"):
                m = STAR_WARS_WORDS.search(str(g.get(f) or ""))
                if m:
                    probs.append(("ERROR", k, "in the Harvest box pool but its %s has the Star Wars word '%s'" % (f, m.group(0))))
        # effect
        parts = fx_parts(g.get("fx"))
        if g.get("group") == "saber" and not any(p[0] == "saber" for p in parts):
            probs.append(("WARN", k, "a lightsaber with no saber element effect"))
        for kind, args in parts:
            spec = FX_KINDS.get(kind)
            if not spec:
                probs.append(("ERROR", k, "effect '%s' is not one the game can do" % kind))
                continue
            if any(not isinstance(a, int) for a in args):
                probs.append(("ERROR", k, "effect %s: every number must be a whole number" % kind))
                continue
            if len(args) > len(spec[2]):
                probs.append(("ERROR", k, "effect %s has %d numbers (at most %d)" % (kind, len(args), len(spec[2]))))
            for i, a in enumerate(args[:len(spec[2])]):
                nm, unit, _d, lo, hi = spec[2][i]
                if not lo <= a <= hi:
                    probs.append(("ERROR", k, "effect %s: %s = %s is outside the sane range %s..%s"
                                  % (spec[0], nm, show_arg(unit, a), show_arg(unit, lo), show_arg(unit, hi))))
        if len(parts) > 3:
            probs.append(("WARN", k, "%d effects on one gun (one zombie gets all of them every hit)" % len(parts)))
        kinds = [p[0] for p in parts]
        if "saber" in kinds and kinds.index("saber") != 0:
            probs.append(("ERROR", k, "the lightsaber element must be the first effect (the Awakened count is read from it)"))
        if kinds.count("saber") > 1:
            probs.append(("ERROR", k, "two lightsaber elements on one gun"))
        if [p[0] for p in parts].count("saber") and g.get("group") != "saber":
            probs.append(("WARN", k, "the saber element works on melee hits only"))
    # gauntlet
    gg = gauntlet_of(data)
    by = {g["key"]: g for g in guns}
    if len(gg) != 19:
        probs.append(("WARN", "gauntlet", "the Gun Gauntlet has %d rungs (it had 19)" % len(gg)))
    for i, k in enumerate(gg):
        if not k:
            probs.append(("ERROR", "gauntlet", "rung %d is empty" % (i + 1)))
        elif k not in by:
            probs.append(("ERROR", "gauntlet", "rung %d: gun '%s' does not exist (the game skips the rung)" % (i + 1, k)))
        elif not give_able(by[k]):
            probs.append(("ERROR", "gauntlet", "rung %d: %s cannot be given (no give row), the game skips the rung" % (i + 1, by[k]["our_name"])))
    for k in sorted({k for k in gg if k and gg.count(k) > 1}):
        probs.append(("WARN", "gauntlet", "%s is on %d rungs" % (by.get(k, {}).get("our_name", k), gg.count(k))))
    return probs


# ===================================================================================================== build
RESULT = {"ok": False, "steps": [], "errors": [], "warnings": [], "changed": [], "backup": None, "would_change": []}


def say(msg):
    try:
        print(msg, flush=True)
    except (OSError, ValueError):                            # the window was closed: nobody reads this any more, but the work goes on to its end
        sys.stdout = open(os.devnull, "w", encoding="utf-8")


def step(name, ok, detail=""):
    RESULT["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
    say("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))
    if not ok:
        RESULT["errors"].append("%s: %s" % (name, detail))


def run(cmd, cwd=None, timeout=600):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout, creationflags=NOWIN)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def merge(pending):
    """pending edits on top of weapons_map.json as it is now"""
    data = load_data()
    by = {g["key"]: i for i, g in enumerate(data["guns"])}
    pg = pending.get("guns") or {}
    removed = []
    for k, g in pg.items():
        if g is None:
            if k in by:
                if data["guns"][by[k]].get("made_by") != "weapon_maker":
                    raise SystemExit("refused: only guns made with the Weapon Maker can be removed (%s)" % k)
                removed.append(k)
            continue
        if k in by:
            data["guns"][by[k]] = copy.deepcopy(g)
    if removed:
        data["guns"] = [g for g in data["guns"] if g["key"] not in removed]
    have = {g["key"] for g in data["guns"]}
    for k in pending.get("order") or []:
        g = pg.get(k)
        if g is not None and k not in have:
            data["guns"].append(copy.deepcopy(g))
            have.add(k)
    if pending.get("gauntlet") is not None:
        set_gauntlet_where(data, pending["gauntlet"])
    else:
        gg = [k for k in gauntlet_of(data) if k not in removed]
        if gg != gauntlet_of(data):
            set_gauntlet_where(data, gg)
    recompute(data)
    return data, removed


def stage(data, st):
    if os.path.isdir(st):
        shutil.rmtree(st)
    os.makedirs(os.path.join(st, "data"))
    old_here = W.HERE
    try:
        W.HERE = st
        W.write_review(data)
        W.stage(data, live_gsc_path=os.path.join(MOD, "gsc_src", GSC_NAME))
    finally:
        W.HERE = old_here
    with open(os.path.join(st, "data", "weapons_map.json"), "wb") as fh:
        fh.write(json_bytes(data, DATA_JSON))
    # the review: the generator writes text mode (CRLF on Windows); keep the live file's style byte for byte
    rp = os.path.join(st, "data", "weapons_review.md")
    with open(rp, "rb") as fh:
        b = fh.read()
    if os.path.isfile(REVIEW_MD):
        with open(REVIEW_MD, "rb") as fh:
            live_crlf = b"\r\n" in fh.read(4096)
        b = b.replace(b"\r\n", b"\n")
        if live_crlf:
            b = b.replace(b"\n", b"\r\n")
        with open(rp, "wb") as fh:
            fh.write(b)


def check_data(data, changed):
    n_err = n_warn = 0
    for lvl, k, msg in validate(data, changed):
        line = "%s: %s" % (k, msg)
        if lvl == "ERROR":
            n_err += 1
            RESULT["errors"].append(line)
        else:
            n_warn += 1
            RESULT["warnings"].append(line)
    step("weapon checks", n_err == 0, "%d guns, %d problems, %d notes" % (len(data["guns"]), n_err, n_warn))


def check_lua(data, st):
    try:
        from lupa import lua51
    except ImportError:
        step("Lua check (lupa)", False, "lupa is missing for %s (run with py -3.12)" % sys.executable)
        return
    p = os.path.join(st, "staged", "weapons", "lua", LUA_NAME)
    with open(p, encoding="utf-8") as fh:
        src = fh.read()
    L = lua51.LuaRuntime(unpack_returned_tuples=True)
    before = set(L.eval("(function() local t = {} for k in pairs(_G) do t[#t + 1] = tostring(k) end return t end)()").values())
    fn = L.eval("function(s, n) local f, e = loadstring(s, n); if not f then return e end; local ok, e2 = pcall(f); "
                "if not ok then return tostring(e2) end; return nil end")
    e = fn(src, LUA_NAME)
    step("Lua runs: " + LUA_NAME, e is None, "" if e is None else str(e)[:400])
    if e is not None:
        return
    after = set(L.eval("(function() local t = {} for k in pairs(_G) do t[#t + 1] = tostring(k) end return t end)()").values())
    new = sorted(after - before - {"BLACKWING_WEAPONS"})
    step("Lua makes no new globals (only BLACKWING_WEAPONS)", not new, ", ".join(new[:8]))
    B = L.globals().BLACKWING_WEAPONS
    guns = [g for g in data["guns"] if "gsc_index" in g]
    items = B["items"] if B is not None else None
    n_items = len(items) if items is not None else 0
    bad = []
    for i in range(1, n_items + 1):
        it = items[i]
        g = guns[i - 1] if i - 1 < len(guns) else None
        if g is None or str(it[1]) != g["group"] or int(it[3]) != g["gsc_index"] + 1 or not str(it[2]).startswith(g["our_name"]):
            bad.append(str(i))
    step("BLACKWING_WEAPONS gun list", n_items == len(guns) and not bad,
         "%d guns (want %d)%s" % (n_items, len(guns), (", wrong rows: " + ", ".join(bad[:6])) if bad else ""))
    rows = B["rows"] if B is not None else None
    n_rows = len(rows) if rows is not None else 0
    want_rows = len([k for k in GIVE_GROUPS if any(g["group"] == k for g in guns)]) + 3
    step("Settings > ARMORY rows", n_rows == want_rows, "%d rows (want %d: give rows + effects / step-down / names)" % (n_rows, want_rows))


def check_gsc(data, st):
    p = os.path.join(st, "staged", "weapons", "scripts", GSC_NAME)
    with open(p, encoding="utf-8") as fh:
        t = fh.read()
    guns = [g for g in data["guns"] if "gsc_index" in g]
    defs = re.findall(r'level\.bw_wp_def\[level\.bw_wp_def\.size\] = "([^"]*)";', t)
    keys = [d.split("|")[0] for d in defs]
    step("GSC gun rows", keys == [g["key"] for g in guns], "%d rows (want %d)" % (len(keys), len(guns)))
    m = re.search(r'level\.bw_sw_gg_k = strtok\("([^"]*)", " "\);', t)
    gg = m.group(1).split() if m else []
    step("GSC Gun Gauntlet ladder", gg == [k for k in gauntlet_of(data) if k], "%d rungs" % len(gg))
    if not ACTS or not os.path.isfile(ACTS):
        # TOOLS EXE 11-29 (owner's rule for the .exe tools): no acts.exe = the compile check is SKIPPED with a note
        msg = getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
        say("SKIP GSC compile - " + msg)
        RESULT["steps"].append({"step": "GSC compile", "ok": True, "detail": msg})
        RESULT["warnings"].append(msg + " - the GSC was not compiled on this PC")
        return
    base = os.path.join(st, "compiled", "zm_blackwing_weapons")
    os.makedirs(os.path.dirname(base), exist_ok=True)
    code, txt = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, p], cwd=os.path.dirname(ACTS))
    gscc = base + ".gscc"
    if code != 0 or not os.path.isfile(gscc):
        step("GSC compiles: " + GSC_NAME, False, txt.strip()[-800:])
        return
    step("GSC compiles: " + GSC_NAME + " (acts gscc -g bo7 -p pc)", True, "%d bytes" % os.path.getsize(gscc))
    asm = base + "_asm"
    if os.path.isdir(asm):
        shutil.rmtree(asm)
    run([ACTS, "-t", "gscd", "-a", "-o", asm, gscc], cwd=os.path.dirname(ACTS))
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    step("no literal zero (GetZero) in " + GSC_NAME, zero == 0 and files > 0,
         "GetZero = %d" % zero if files else "gscd wrote nothing to read")


def mtime(p):
    return os.path.getmtime(p) if os.path.exists(p) else None


def bo7_open():
    """names of a running BO7, [] = closed (a test copy of the mod folder has nothing to do with the game)"""
    if os.environ.get("BW_WEAPONMAKER_KRONOS"):
        return []
    import box_maker_core                                    # here, not at the top: it loads this file itself
    return box_maker_core.bo7_running()


def read_text(p):
    try:
        with open(p, encoding="utf-8-sig", errors="replace") as fh:
            return fh.read().replace("\r\n", "\n")
    except OSError:
        return ""


def in_game_text():
    """the weapon script as BO7 gets it: out of the bundle in scripts\\ (Kronos never reads gsc_src). "" = not there. A loose copy does
    not count: that is an old one, or one BO7 refuses"""
    d = os.path.join(MOD, "scripts")
    mark = "// ======== source: "
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.lower().endswith(".gsc"):
            t = read_text(os.path.join(d, f))
            if mark + GSC_NAME in t:
                return t.split(mark + GSC_NAME, 1)[1].split("\n", 1)[1].split(mark, 1)[0]
    return ""


def script_lines(t):
    """without the lines the bundler moves or adds (#using, #namespace, empty ones)"""
    return [ln.rstrip() for ln in t.split("\n") if ln.strip() and not re.match(r"\s*(// \()?#(using|namespace)\b", ln)]


def not_in_game(gsc=None):
    """True = this weapon script (default: the saved one in gsc_src) is not the one BO7 loads"""
    t = read_text(gsc or os.path.join(MOD, "gsc_src", GSC_NAME))
    return bool(t) and script_lines(t) != script_lines(in_game_text())


def left_in_game():
    """True = gsc_src has no weapon script (any more), but BO7 still loads one"""
    return not os.path.isfile(os.path.join(MOD, "gsc_src", GSC_NAME)) and bool(in_game_text())


def guns_in_game():
    """keys of the guns in the script BO7 loads"""
    return {d.split("|")[0] for d in re.findall(r'level\.bw_wp_def\[level\.bw_wp_def\.size\] = "([^"]*)";', in_game_text())}


def pack_scripts():
    """gsc_bundle.py install: Kronos only loads the bundles. (ok, its last line). It is never cut off (every compile in it has its
    own time limit): stopped halfway, half of the bundles would be new and half old"""
    e = dict(os.environ)
    if e.get("BW_WEAPONMAKER_KRONOS"):                       # tests: the bundler must stay in the same copy, never in the real game
        e.update(BW_GSCBUNDLE_KRONOS=KRONOS, BW_TESTALL_RUNNING="1")
    if e.get("BW_WEAPONMAKER_WORKBENCH"):
        e["BW_GSCBUNDLE_WORKBENCH"] = WORKBENCH
    if e.get("BW_WEAPONMAKER_BACKUP"):
        e["BW_BACKUPS"] = BACKUP_ROOT
    last = ""
    try:
        p = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "gsc_bundle.py"), "install"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=e, creationflags=NOWIN)
        for ln in p.stdout:
            if ln.strip():
                last = ln.strip()
                say("  " + ln.rstrip())
        code = p.wait()
    except OSError as ex:
        code, last = -1, str(ex)
    return code == 0, last[:400]


def can_pack():
    """"" or why the scripts cannot be packed (asked before anything is copied)"""
    if bool(os.environ.get("BW_WEAPONMAKER_KRONOS")) != bool(os.environ.get("BW_WEAPONMAKER_WORKBENCH")):
        return "a test copy needs both BW_WEAPONMAKER_KRONOS and BW_WEAPONMAKER_WORKBENCH. Nothing was changed"
    if not ACTS or not os.path.isfile(ACTS):
        return "acts.exe is missing (Settings > Paths). BO7 cannot use the change without it, so nothing was changed"
    return ""


def bytes_of(p):
    """None = not there"""
    try:
        with open(p, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def put_in(done, dst, src):
    """the file src becomes dst in one go (src None = dst goes away). done[dst] = (what was there, what this build puts there)"""
    new = None
    if src:
        with open(src, "rb") as fh:
            new = fh.read()
    done[dst] = (bytes_of(dst), new)
    if new is None:
        os.remove(dst)
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".tmp_wm"
    try:
        with open(tmp, "wb") as fh:
            fh.write(new)
        os.replace(tmp, dst)
    except OSError:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def put_back(done, packed_before=None):
    """only the files put_in() changed, and only while they are still what it wrote: packing takes minutes, another tool may have saved
    its own work meanwhile. The end is told in RESULT: "back" = True (all back) or the files that are not, "theirs" = left alone"""
    import gsc_bundle
    left, theirs = [], []
    for p, (old, new) in done.items():
        now = bytes_of(p)
        if now == old:
            continue
        if now != new:
            theirs.append(p)
        else:
            left += gsc_bundle._put_back({p: old})
    # packed_before = in_game_text() of before. Packing puts its own files back when it fails; but BO7 can have the new script all the
    # same (another tool packed it meanwhile, or it was packed next to the bundles): then the old one is packed again
    if packed_before is not None and script_lines(in_game_text()) != script_lines(packed_before) and (not_in_game() or left_in_game()):
        say("packing the scripts as they were before ...")
        if not pack_scripts()[0] or not_in_game() or left_in_game():
            left.append(os.path.join(MOD, "scripts"))
    RESULT["back"], RESULT["theirs"], RESULT["changed"] = left or True, theirs, []
    if left:
        say("FAIL NOT PUT BACK: " + ", ".join(left))
    else:
        say("PUT BACK: every file this build changed is as it was before.")
    if theirs:
        say("NOTE left alone, another tool changed them meanwhile: " + ", ".join(theirs))
    return not left and not theirs


def pack_and_look(gsc=None, gone=False):
    """the last step of Save & Build and of Undo: only after it the game really has the script (gsc = the one it must have; gone = it
    must have none: Undo of the save that made the script)"""
    say("packing the scripts for BO7 - this can take a few minutes ...")
    ok, last = pack_scripts()
    step("packed for BO7 (gsc_bundle)", ok, last)
    if ok:
        out = bool(in_game_text()) if gone else not_in_game(gsc)
        step("BO7 has no weapon script any more, as before" if gone else "BO7 has the weapon script now", not out,
             "it is %s in the packed scripts - see the lines above" % ("still" if gone else "not") if out else "")
        RESULT["packed"] = not RESULT["errors"]


def apply(st, seen, do_pack=False):
    running = bo7_open()
    if running:
        step("BO7 is closed", False, "BO7 is running (%s). Close it, then press Save & Build again" % ", ".join(running))
        return
    moved = [p for p, t in seen.items() if mtime(p) != t]
    if moved:
        step("nobody else changed the files during the build", False, ", ".join(os.path.basename(p) for p in moved)
             + " changed meanwhile - press Save & Build again")
        return
    todo = [(dst, os.path.join(st, rel)) for dst, rel in targets()]
    todo = [(d, s) for d, s in todo if not os.path.isfile(d) or sha(d) != sha(s)]
    gsc = os.path.join(st, "staged", "weapons", "scripts", GSC_NAME)
    late = not_in_game(gsc)
    pack = late and do_pack
    if not todo and not pack:
        step("copied into the game folders", True, "nothing to copy: " + ("the files are there already" if late else "the game has all of this already"))
        RESULT["late"] = late
        return
    why = can_pack() if pack else ""
    if why:
        step("the scripts can be packed for BO7", False, why)
        return
    done, packed_before = {}, in_game_text() if pack else None
    bdir = backup(todo) if todo else None
    try:
        for dst, src in todo:
            put_in(done, dst, src)
            RESULT["changed"].append(dst)
        bad = [d for d, s in todo if not os.path.isfile(d) or sha(d) != sha(s)]
        step("copied into the game folders", not bad, ("%d files changed" % len(todo)) if not bad else "not equal: " + ", ".join(bad))
        if pack and not bad:
            pack_and_look(gsc)
    except Exception as e:  # noqa: BLE001 - half of the files new and half old would be the worst: all back
        step("copied into the game folders", False, "%s: %s" % (type(e).__name__, e))
    if RESULT["errors"]:
        if put_back(done, packed_before) and bdir:           # that backup is of no use any more: Undo must not offer it
            try:
                os.rename(bdir, bdir + "_put_back")
                RESULT["backup"] = bdir + "_put_back"
            except OSError:
                pass
        return
    RESULT["late"] = late and not pack
    if any(d == DATA_JSON for d, _s in todo):
        try:
            save_log(bdir)
        except OSError as e:                                 # the save itself is good
            RESULT["warnings"].append("the list of saves (%s) was not written: %s" % (SAVE_LOG, e))


def backup(todo):
    """copies of the files that change + RESTORE.txt; sha1_after = what this build writes (Undo looks at it)"""
    now = datetime.datetime.now()
    stamp = now.strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_weaponmaker")
    n = 2
    while any(os.path.exists(bdir + x) for x in ("", "_restored", "_put_back")):
        bdir = os.path.join(BACKUP_ROOT, "%s_weaponmaker_%d" % (stamp, n))
        n += 1
    os.makedirs(bdir)
    manifest = []
    for dst, src in todo:
        m = {"file": dst, "backup": None, "sha1_after": sha(src), "when": now.strftime("%Y-%m-%d %H:%M")}
        if os.path.isfile(dst):
            rel = re.sub(r"[:\\/]+", "_", dst)
            shutil.copy2(dst, os.path.join(bdir, rel))
            m.update(backup=rel, sha1=sha(dst))
        manifest.append(m)
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Weapon Maker backup %s. To undo this build use 'Undo the last Save & Build' in the Weapon Tool "
                 "(it also packs the scripts for BO7 again). By hand: copy each backup file back over 'file'; delete the files "
                 "whose backup is null (they were new); then run tools\\gsc_bundle.py install.\n" % now.strftime("%Y-%m-%d %H:%M"))
        fh.write(json.dumps(manifest, indent=1))
    RESULT["backup"] = bdir
    say("backup: " + bdir)
    return bdir


def save_log(bdir):
    log = {"note": "Blackwing Weapon Maker saves. data/weapons_map.json is the source of truth; bo3_weapons_to_bo7.py "
                   "refuses a plain re-import from BO3 while this file exists (use --from-bo3 to force it).", "saves": []}
    try:
        with open(SAVE_LOG, encoding="utf-8") as fh:
            log = json.load(fh)
    except (OSError, ValueError):
        pass
    log.setdefault("saves", []).append({"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "backup": bdir,
                                        "guns": sorted(RESULT.get("pending_keys") or []), "removed": RESULT.get("removed") or [],
                                        "gauntlet": bool(RESULT.get("pending_gauntlet"))})
    with open(SAVE_LOG, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(log, fh, indent=1, ensure_ascii=False)
        fh.write("\n")


# ===================================================================================================== undo
def long_date(s):
    try:
        d = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")
        return "%d %s, %s" % (d.day, d.strftime("%B %Y"), d.strftime("%H:%M"))
    except (TypeError, ValueError):
        return str(s)


def last_save():
    """the newest Save & Build that may be undone: {"dir", "files", "when"}, else {"why": plain words}. Only while every file
    is still the one that build wrote (sha1_after): an old backup, or files that were saved again later (also on the Mystery Box
    ... tabs), would bring old scripts into the game."""
    try:
        dirs = sorted([os.path.join(BACKUP_ROOT, d) for d in os.listdir(BACKUP_ROOT) if re.match(r"\d{4}_\d{4}_weaponmaker(_\d+)?$", d)],
                      key=os.path.getmtime, reverse=True)
    except OSError:
        dirs = []
    ours = {os.path.normcase(os.path.abspath(d)) for d, _r in targets()}
    why = "there is no Save & Build to undo"
    for n, bdir in enumerate(dirs[:50]):
        when = long_date(datetime.datetime.fromtimestamp(os.path.getmtime(bdir)).strftime("%Y-%m-%d %H:%M"))
        try:
            with open(os.path.join(bdir, "RESTORE.txt"), encoding="utf-8") as fh:
                txt = fh.read()
            man = json.loads(txt[txt.index("["):])
            when = long_date(man[0].get("when")) if man[0].get("when") else when
            if any(not m.get("sha1_after") or os.path.normcase(os.path.abspath(m["file"])) not in ours for m in man):
                no = "the newest backup (%s) is too old: it would bring old scripts into the game" % when
            elif any(not os.path.isfile(m["file"]) or sha(m["file"]) != m["sha1_after"] for m in man):
                no = "the guns were changed again after the save of %s" % when
            elif any(m.get("backup") and not os.path.isfile(os.path.join(bdir, m["backup"])) for m in man):
                no = "files are missing in the backup of %s" % when
            else:
                return {"dir": bdir, "files": man, "when": when}
        except (OSError, ValueError, KeyError, IndexError):
            no = "the backup of %s cannot be read" % when
        if n == 0:
            why = no
    return {"why": why}


def undo(argv):
    """the files of the last Save & Build as they were before it, and the scripts packed again; all or nothing"""
    try:
        running, s = bo7_open(), last_save()
        want = argv[argv.index("--backup") + 1] if "--backup" in argv else s.get("dir")
        if running:
            step("BO7 is closed", False, "BO7 is running (%s). Close it, then try again" % ", ".join(running))
        elif "dir" not in s or os.path.normcase(want) != os.path.normcase(s["dir"]):
            step("a save to undo", False, s.get("why") or "the files changed meanwhile")
        else:
            script = os.path.normcase(os.path.abspath(os.path.join(MOD, "gsc_src", GSC_NAME)))
            m = next((m for m in s["files"] if os.path.normcase(os.path.abspath(m["file"])) == script), None)
            gone = m is not None and not m.get("backup")     # that save made the script: it goes away, and out of BO7 too
            old = os.path.join(s["dir"], m["backup"]) if m is not None and not gone else None
            pack = bool(in_game_text()) if gone else not_in_game(old)
            if pack and can_pack():
                step("the scripts can be packed for BO7", False, can_pack())
            else:
                done, packed_before = {}, in_game_text() if pack else None
                try:
                    for m in s["files"]:                     # no backup = new in that build (its hash was looked at): it goes away
                        put_in(done, m["file"], os.path.join(s["dir"], m["backup"]) if m.get("backup") else None)
                        RESULT["changed"].append(m["file"])
                    step("the files of before %s are back" % s["when"], True, "%d files" % len(s["files"]))
                    if pack:
                        pack_and_look(old, gone)
                except Exception as e:  # noqa: BLE001
                    step("the files are back", False, "%s: %s" % (type(e).__name__, e))
                if RESULT["errors"]:
                    put_back(done, packed_before)
                else:
                    RESULT["backup"] = s["dir"]
                    try:
                        os.rename(s["dir"], s["dir"] + "_restored")
                        RESULT["backup"] += "_restored"
                    except OSError as e:
                        RESULT["warnings"].append("the backup folder kept its name: %s" % e)
    except Exception as e:  # noqa: BLE001
        import traceback
        RESULT["errors"].append("%s: %s" % (type(e).__name__, e))
        say(traceback.format_exc())
    RESULT["ok"] = RESULT["applied"] = not RESULT["errors"]
    return finish("UNDONE")


def finish(done):
    """the last lines: never "installed" when it did not happen"""
    if RESULT["ok"] and RESULT.get("late"):
        why = "BO7 does not have the new weapon script yet: press 2. Save & Build in the Weapon Tool (or run gsc_bundle.py install)"
        RESULT["warnings"].append(why)
        say("ALL CHECKS PASSED - COPIED. " + why)
    elif RESULT["ok"]:
        say(("ALL CHECKS PASSED" if done == "INSTALLED" else "PASS") + ("" if not RESULT.get("applied") else " - " + (
            done if RESULT["changed"] or RESULT.get("packed") else "nothing to change, the game has all of this already")))
    elif RESULT.get("back") is True:
        say("NOT %s - every file is as it was before%s" % (done, (", but another tool changed these meanwhile and they were left alone: "
                                                                  + ", ".join(RESULT["theirs"])) if RESULT.get("theirs") else ""))
    elif RESULT.get("back"):
        say("NOT %s - these files could NOT be put back: %s. Backup: %s" % (done, ", ".join(RESULT["back"]), RESULT["backup"]))
    else:
        say("CHECKS FAILED - nothing was copied" if done == "INSTALLED" else "NOT %s - nothing was changed" % done)
    say("RESULT " + json.dumps(RESULT))
    return 0 if RESULT["ok"] else 1


def build(argv):
    st = argv[argv.index("--stage") + 1]
    pending = {}
    if "--pending" in argv:
        with open(argv[argv.index("--pending") + 1], encoding="utf-8") as fh:
            pending = json.load(fh)
    do_apply, do_pack = "--apply" in argv, "--pack" in argv
    if do_apply and not bo7_open():                          # a menu mod without sources: first its own scripts, so Undo can bring the old one back
        import gsc_bundle
        n = gsc_bundle.fill_sources()
        if n:
            say("%d scripts of the menu mod were unpacked into gsc_src" % n)
    try:
        seen = {d: mtime(d) for d, _r in targets()}
        say("1/5 merging your changes with weapons_map.json as it is now")
        live = {g["key"]: g for g in load_data()["guns"]}
        data, removed = merge(pending)
        # a duplicate name is a problem when this build (re)named one of the guns; old duplicates stay notes
        changed = {k for k, g in (pending.get("guns") or {}).items()
                   if g is not None and (k not in live or live[k].get("our_name") != g.get("our_name"))}
        RESULT["removed"] = removed
        RESULT["pending_keys"] = sorted((pending.get("guns") or {}).keys())
        RESULT["pending_gauntlet"] = pending.get("gauntlet") is not None
        say("2/5 checks")
        check_data(data, changed)
        say("3/5 staging the game files (the generator's own writers) into " + st)
        stage(data, st)
        step("staged", True, "%d guns, %d with a give row" % (len(data["guns"]), len([g for g in data["guns"] if "gsc_index" in g])))
        say("4/5 Lua + GSC checks")
        check_lua(data, st)
        check_gsc(data, st)
        RESULT["would_change"] = [d for d, r in targets() if not os.path.isfile(d) or sha(d) != sha(os.path.join(st, r))]
        say("files that change: %d" % len(RESULT["would_change"]))
        for c in RESULT["would_change"]:
            say("  " + c)
        ok = not RESULT["errors"]
        if do_apply and ok:
            say("5/5 backup + copy" + (" + pack for BO7" if do_pack else ""))
            apply(st, seen, do_pack)
            ok = not RESULT["errors"]
        RESULT["ok"] = ok
        RESULT["applied"] = bool(do_apply and ok)
    except SystemExit as e:
        RESULT["errors"].append(str(e))
        say("STOPPED: %s" % e)
    except Exception as e:  # noqa: BLE001
        import traceback
        RESULT["errors"].append("%s: %s" % (type(e).__name__, e))
        say(traceback.format_exc())
    return finish("INSTALLED")


# ===================================================================================================== export
def export(data, out_dir=None):
    out_dir = out_dir or EXPORT_DIR
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
    cp = os.path.join(out_dir, "weapons_%s.csv" % stamp)
    mp = os.path.join(out_dir, "weapons_%s.md" % stamp)
    rows = []
    gg = gauntlet_of(data)
    for g in data["guns"]:
        rows.append({
            "key": g["key"], "our name": g["our_name"], "PaP name": g.get("pap_name") or "",
            "kind": GROUPS.get(g["group"], (g["group"],))[0], "rarity": RARITY[g["rarity"]] if isinstance(g.get("rarity"), int) and 0 <= g["rarity"] <= 5 else g.get("rarity"),
            "BO7 gun": g.get("bo7_name") or "", "BO7 stems (first that loads wins)": " > ".join(g.get("bo7_stems") or []),
            "box Star Wars": g.get("box_sw", 0), "box Harvest": g.get("box_hv", 0), "wall cost": g.get("wall_cost") or "",
            "gauntlet rung": (gg.index(g["key"]) + 1) if g["key"] in gg else "", "available": ", ".join(where_list(g, data)),
            "effect": fx_words(g.get("fx")), "effect code": g.get("fx") or "-", "effect status": g.get("fx_note") or "",
            "Star Wars": "yes" if is_star_wars(g) else "", "map": g.get("map") or "", "status": g.get("status"),
            "made with Weapon Maker": "yes" if g.get("made_by") == "weapon_maker" else "",
        })
    cols = list(rows[0].keys())
    with open(cp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    md = ["# Blackwing weapons for BO7 (%s)" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "",
          "%d guns. Each is an existing BO7 gun with our name and effects. The real BO3 guns are on the Weapon Tool's Armory page, not in this list." % len(rows),
          "", "## Gun Gauntlet", ""]
    by = {g["key"]: g for g in data["guns"]}
    md += ["%d. %s" % (i + 1, by[k]["our_name"] if k in by else "(empty: %s)" % k) for i, k in enumerate(gg)]
    md += ["", "## All guns", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        md.append("| " + " | ".join(str(r[c]).replace("|", "/") for c in cols) + " |")
    with open(mp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(md) + "\n")
    return cp, mp


def main(argv):
    if not argv or argv[0] not in ("check", "build", "undo", "export"):
        print(__doc__)
        return 2
    if argv[0] == "check":
        data = load_data()
        probs = validate(data)
        for lvl, k, m in probs:
            print("%-5s %s: %s" % (lvl, k, m))
        e = len([p for p in probs if p[0] == "ERROR"])
        print("%d guns, %d errors, %d notes" % (len(data["guns"]), e, len(probs) - e))
        return 1 if e else 0
    if argv[0] == "export":
        out = argv[argv.index("--out") + 1] if "--out" in argv else None
        print("exported:\n  %s\n  %s" % export(load_data(), out))
        return 0
    return undo(argv[1:]) if argv[0] == "undo" else build(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
