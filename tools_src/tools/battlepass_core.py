"""Blackwing BATTLE PASS MAKER - data side (main pc helper PASS MAKER, 11-29). The window is battlepass_maker.pyw.

data\\battlepass\\season.json is the one source of truth for the BLACKWING PASS. "Write to mod" turns it into
  mods\\blackwing_menu\\lua\\blackwing_battlepass_data_post.lua   (tier table the page draws; same format as before)
  mods\\blackwing_menu\\scripts\\zm_blackwing_battlepass.gsc       (only its BW PASS MAKER block: tier count, XP per tier,
                                                                    XP rules, Essence + free-perk tiers, season number)
Owner rule (11-28): NOTHING is locked behind the pass or the calendar. Rewards are extras; every hero, perk and mode
stays free to use. The pass is cosmetic + progress only.

Command line (tests / headless):
  py -3.12 battlepass_core.py --extract              read the live Lua + GSC and write data\\battlepass\\season.json
  py -3.12 battlepass_core.py --check                check season.json, stage + test everything, change nothing
  py -3.12 battlepass_core.py --write                the same, then back up and write into the mod
  py -3.12 battlepass_core.py --preview out.png [tier]   draw the page with season.json (mock of the real page Lua)
  py -3.12 battlepass_core.py --roundtrip            prove season.json -> Lua/GSC gives the live files byte for byte
Needs Python 3.12 with lupa (Pillow for the preview)."""
import copy
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
    BACKUP_ROOT = os.environ.get("BW_PASSMAKER_BACKUP") or bw_paths.backups()
    ACTS = bw_paths.acts()
except ImportError:  # pragma: no cover
    bw_paths = None
    KRONOS = r"C:\BO7 Kronos\cod25\kronos"
    WORKBENCH = os.path.dirname(HERE)
    BACKUP_ROOT = os.environ.get("BW_PASSMAKER_BACKUP") or r"D:\zm_bo7_backups"
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")

MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
LUA_DATA = os.path.join(MOD, "lua", "blackwing_battlepass_data_post.lua")
LUA_PAGE = os.path.join(MOD, "lua", "blackwing_battlepass_post.lua")
LUA_HEROES = os.path.join(MOD, "lua", "blackwing_heroes_data_post.lua")
LUA_PERKS = os.path.join(MOD, "lua", "blackwing_perks_data_post.lua")
GSC = os.path.join(MOD, "gsc_src", "zm_blackwing_battlepass.gsc")  # GSC 64 LIMIT: sources, gsc_bundle.py bundles them
IMAGES = os.path.join(MOD, "images")
SEASON_DIR = os.path.join(WORKBENCH, "data", "battlepass")
SEASON_JSON = os.path.join(SEASON_DIR, "season.json")
CHARS_JSON = os.path.join(WORKBENCH, "data", "characters", "characters.json")
STOCK_IMAGES = r"E:\zm_bo7\ui\bo7\images"  # optional: BO7's own pictures for the preview (xp token, lock, check)

KINDS = ("essence", "card", "title", "perk")
KIND_LABEL = {"essence": "Essence", "card": "Hero calling card", "title": "Title", "perk": "Free perk"}
RARITIES = ("common", "uncommon", "rare", "epic", "legendary", "ultra")
# the page's own colours (blackwing_battlepass_post.lua RARITY)
RARITY_RGB = {"common": "#9aa3ad", "uncommon": "#47c26b", "rare": "#3d8bff", "epic": "#a75cff",
              "legendary": "#ffa21f", "ultra": "#ff4d3d"}
CELLS = 10        # cards per page on the pass page
MAX_PAGES = 6     # page buttons (230 px each, from x 40) must end before BACK at x 1600
NO_LOCK_LINE = "NOTHING IS LOCKED BEHIND THE PASS"
GSC_BEGIN = "    // ===== BW PASS MAKER BEGIN"
GSC_END = "    // ===== BW PASS MAKER END =====\n"

LUA_HEADER_SEED = "-- Blackwing Pass tier data (from BO3 sheets/battle_pass.json, Season 0: 30 tiers x 5000 XP).\n"
LUA_HEADER_REST = (
    "-- Owner 11-28: \"dont lock anything behind the battlepass\": every reward is an extra, nothing in the game waits on it.\n"
    "-- Every hero stays playable without the pass: the hero tiers are portrait calling cards, never unlocks.\n"
    "-- Rewards are paid by scripts/zm_blackwing_battlepass.gsc (host, first spawn of every match + right away when claimed\n"
    "-- in a match). That GSC keeps its own copy of the Essence amounts (level.bw_bp_ess) and perk tiers (level.bw_bp_perk):\n"
    "-- change both together.\n"
    "-- kind: essence = +amount starting Essence every match once claimed (real)\n"
    "--       title   = a title you can equip (shown on the pass page and in the tier toasts)\n"
    "--       card    = a portrait calling card you can equip (BO3 gave Salvage on these tiers; BO7 has no safe Salvage give)\n"
    "--       perk    = that BO7 perk FREE at the start of every match once claimed (real; BO3 did the same at first spawn)\n"
    "--                 (11-29: was \"badge\" = keepsake; the page shows kind \"perk\" by its name, desc = text for the page)\n")


# ------------------------------------------------------------------ small helpers
def read(p):
    with open(p, encoding="utf-8", newline="") as fh:
        return fh.read()


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp_passmaker"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.replace(tmp, p)


def sha(p):
    with open(p, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def lua_str(s):
    s = str(s)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def image_path(name):
    return os.path.join(IMAGES, name + ".png") if name else ""


def image_exists(name):
    return bool(name) and os.path.isfile(image_path(name))


def nice_name(cap):
    """'HAN SOLO (BATTLEFRONT II 2017)' -> 'Han Solo' (words with digits stay as they are: R2-D2, BB-8)"""
    base = re.sub(r"\s*\(.*\)\s*$", "", str(cap or "")).strip()
    out = []
    for w in base.split():
        out.append(w if re.search(r"\d", w) else "-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")))
    return " ".join(out)


# ------------------------------------------------------------------ reference data (heroes, perks)
def load_heroes():
    """Character Maker heroes with a portrait: [{idx, name, cap, img, nice}]"""
    try:
        with open(CHARS_JSON, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for h in d.get("heroes") or []:
        r = h.get("row") or {}
        img = r.get("img") or ""
        if img:
            out.append({"idx": h.get("idx", r.get("idx")), "name": r.get("name") or "", "img": img,
                        "nice": nice_name(r.get("name"))})
    return out


def load_perks():
    """BO7 perks the GSC can give free (BLACKWING_BO7_PERKS in blackwing_perks_data_post.lua): [{id, icon, name}]"""
    try:
        t = read(LUA_PERKS)
    except OSError:
        return []
    m = re.search(r'rawset\(_G, "BLACKWING_BO7_PERKS", \{(.*?)\n  \}\)', t, re.S)
    out = []
    for row in re.findall(r"\{([^{}]*)\}", m.group(1) if m else ""):
        f = dict(re.findall(r'(\w+)="([^"]*)"', row))
        if f.get("id"):
            out.append({"id": f["id"], "icon": f.get("icon", ""), "name": f.get("name", f["id"])})
    return out


# ------------------------------------------------------------------ page rules (same as blackwing_battlepass_post.lua)
def default_rarity(t, i, n):
    if i == n:
        return "ultra"
    k = t.get("type")
    if k == "essence":
        a = int(t.get("amount") or 0)
        return "legendary" if a >= 1000 else "epic" if a >= 750 else "rare" if a >= 500 else "uncommon"
    return {"card": "epic", "perk": "legendary", "title": "rare"}.get(k, "common")


def default_desc(t):
    k = t.get("type")
    if k == "essence":
        return "Once claimed: +%d starting Essence at the start of every Zombies match." % int(t.get("amount") or 0)
    if k == "title":
        return "A title for your Blackwing Pass. Claim it, then press Enter again to equip it."
    if k == "card":
        return "A portrait calling card for your Blackwing Pass. Claim it, then press Enter again to equip it."
    return ""


def default_picture(t):
    return {"essence": "bw_bp_essence", "title": "bw_bp_title"}.get(t.get("type"), "")


def display_name(t):
    if t.get("type") == "essence":
        return "+%s Essence" % "{:,}".format(int(t.get("amount") or 0))
    return t.get("name") or ""


def gsc_perk_name(t):
    n = t.get("name") or t.get("reward_id") or ""
    return re.sub(r"^free\s+", "", n, flags=re.I)


# ------------------------------------------------------------------ read the live files
def lua_runtime():
    from lupa import lua51
    return lua51.LuaRuntime(unpack_returned_tuples=True)


def read_data_lua(text):
    """run blackwing_battlepass_data_post.lua in lupa and return BLACKWING_PASS_DATA as plain Python"""
    L = lua_runtime()
    fn = L.eval("function(s) local f, e = loadstring(s, 'data'); if not f then return e end; f(); return nil end")
    e = fn(text)
    if e is not None:
        raise ValueError("data Lua does not run: %s" % e)
    P = L.globals().BLACKWING_PASS_DATA
    if P is None:
        raise ValueError("data Lua made no BLACKWING_PASS_DATA")

    def conv(v):
        if hasattr(v, "keys") and not isinstance(v, (str, bytes)):
            keys = list(v.keys())
            if keys and all(isinstance(k, int) for k in keys):
                return [conv(v[k]) for k in sorted(keys)]
            return {str(k): conv(v[k]) for k in keys}
        return v
    return conv(P)


def read_gsc_rules(text):
    def num(name, dflt):
        m = re.search(r"level\.%s = (?:(\d+)|int\(\"0\"\));" % name, text)
        return (int(m.group(1)) if m.group(1) else 0) if m else dflt
    rules = {"per_kill": num("bw_bp_xp_kill", None), "per_round": num("bw_bp_xp_round", None),
             "per_match": num("bw_bp_xp_match", None)}
    # before the PASS MAKER patch the numbers were literals in the code
    if rules["per_kill"] is None:
        m = re.search(r"bw_bp_kn \* (\d+)", text)
        rules["per_kill"] = int(m.group(1)) if m else 25
    if rules["per_round"] is None:
        m = re.search(r"bw_bp_add_xp\((\d+)\);", text)
        rules["per_round"] = int(m.group(1)) if m else 250
    if rules["per_match"] is None:
        m = re.search(r"level\.bw_bp_xp \+ (\d+);", text)
        rules["per_match"] = int(m.group(1)) if m else 1000
    return rules


def extract(lua_text=None, gsc_text=None, heroes=None):
    """live Lua (+ GSC XP rules) -> season dict"""
    P = read_data_lua(lua_text if lua_text is not None else read(LUA_DATA))
    rules = read_gsc_rules(gsc_text if gsc_text is not None else read(GSC))
    heroes = load_heroes() if heroes is None else heroes
    by_img = {h["img"]: h for h in heroes}
    tier_xp = int(P.get("tier_xp") or 5000)
    src = P.get("tiers") or []
    n = len(src)
    tiers = []
    for i, t in enumerate(src, 1):
        k = t.get("kind")
        if k == "badge":
            k = "perk"
        row = {"tier": i, "xp": int(t.get("xp") or i * tier_xp), "type": k}
        if k == "essence":
            row["amount"] = int(t.get("amount") or 0)
            row["reward_id"] = str(row["amount"])
        elif k == "card":
            row["reward_id"] = t.get("img") or ""
            h = by_img.get(row["reward_id"])
            if h:
                row["hero_idx"] = h["idx"]
        elif k == "perk":
            row["reward_id"] = t.get("perk") or ""
        else:
            row["reward_id"] = t.get("name") or ""
        row["name"] = t.get("name") or display_name(row)
        row["rarity"] = t.get("rarity") or default_rarity(row, i, n)
        row["description"] = t.get("desc") or default_desc(row)
        row["picture"] = t.get("img") or default_picture(row)
        tiers.append(row)
    return {
        "about": "Blackwing BATTLE PASS MAKER source of truth (tools\\battlepass_maker.pyw). Write to mod regenerates "
                 "mods\\blackwing_menu\\lua\\blackwing_battlepass_data_post.lua and the BW PASS MAKER block of "
                 "scripts\\zm_blackwing_battlepass.gsc. Owner rule: nothing is locked behind the pass or the calendar; "
                 "the pass is cosmetic and progress only. xp = TOTAL pass XP needed for that tier.",
        "version": 1,
        "season": int(P.get("season") or 0),
        "season_name": P.get("season_name") or "",
        "clock_text": P.get("clock_text") or "",
        "tier_xp": tier_xp,
        "xp_rules": rules,
        "tiers": tiers,
    }


def load_season():
    with open(SEASON_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def save_season(S, path=None):
    path = path or SEASON_JSON
    S = renumber(copy.deepcopy(S))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        json.dump(S, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def renumber(S):
    for i, t in enumerate(S.get("tiers") or [], 1):
        t["tier"] = i
    return S


def even_xp(S):
    tx = int(S.get("tier_xp") or 5000)
    return all(int(t.get("xp") or 0) == i * tx for i, t in enumerate(S["tiers"], 1))


# ------------------------------------------------------------------ write: Lua
def lua_from_season(S, nl="\n"):
    n = len(S["tiers"])
    tx = int(S.get("tier_xp") or 5000)
    seed = int(S.get("season") or 0) == 0 and n == 30 and tx == 5000
    head = LUA_HEADER_SEED if seed else (
        "-- Blackwing Pass tier data (written by tools\\battlepass_maker.pyw from data\\battlepass\\season.json, "
        "Season %d: %d tiers).\n" % (int(S.get("season") or 0), n))
    even = even_xp(S)
    out = [head, LUA_HEADER_REST, "do\n", "  local P = {\n",
           "    season = %d,\n" % int(S.get("season") or 0),
           "    season_name = %s,\n" % lua_str(S.get("season_name") or ""),
           "    clock_text = %s,\n" % lua_str(S.get("clock_text") or ""),
           "    tier_xp = %d,\n" % tx]
    r = S.get("xp_rules") or {}
    for key, dflt in (("per_kill", 25), ("per_round", 250), ("per_match", 1000)):  # the page's text; only when changed
        if int(r.get(key, dflt)) != dflt:
            out.append("    xp_%s = %d,\n" % (key[4:], int(r[key])))
    out.append("    tiers = {\n")
    for i, t in enumerate(S["tiers"], 1):
        k = t["type"]
        parts = ['kind = "%s"' % k]
        if k == "essence":
            parts.append("amount = %d" % int(t.get("amount") or 0))
            if (t.get("name") or display_name(t)) != display_name(t):
                parts.append("name = %s" % lua_str(t["name"]))
        else:
            parts.append("name = %s" % lua_str(t.get("name") or ""))
        if k == "perk":
            parts.append("perk = %s" % lua_str(t.get("reward_id") or ""))
        pic = t.get("picture") or ""
        if k in ("card", "perk") or (pic and pic != default_picture(t)):
            parts.append("img = %s" % lua_str(pic))
        if (t.get("rarity") or "") and t["rarity"] != default_rarity(t, i, n):
            parts.append("rarity = %s" % lua_str(t["rarity"]))
        if not even:
            parts.append("xp = %d" % int(t.get("xp") or 0))
        desc = t.get("description") or ""
        line = "      { " + ", ".join(parts)
        if desc and desc != default_desc(t):
            line += "," + "\n        desc = %s }," % lua_str(desc)
        else:
            line += " },"
        out.append(line + "\n")
    out += ["    },\n", "  }\n", '  rawset(_G, "BLACKWING_PASS_DATA", P)\n', "end\n"]
    return "".join(out).replace("\n", nl)


# ------------------------------------------------------------------ write: GSC block
def gnum(v):
    v = int(v)
    return 'int("0")' if v == 0 else str(v)


def gsc_block(S):
    T = S["tiers"]
    n = len(T)
    r = S.get("xp_rules") or {}
    L = ["    // ===== BW PASS MAKER BEGIN (tools\\battlepass_maker.pyw writes this block from data\\battlepass\\season.json) =====",
         "    level.bw_bp_season = %s;" % gnum(S.get("season") or 0),
         "    level.bw_bp_tier_xp = %s;" % gnum(S.get("tier_xp") or 5000),
         "    level.bw_bp_tiers = %d;" % n,
         "    level.bw_bp_xp_kill = %s;" % gnum(r.get("per_kill", 25)),
         "    level.bw_bp_xp_round = %s;" % gnum(r.get("per_round", 250)),
         "    level.bw_bp_xp_match = %s;" % gnum(r.get("per_match", 1000)),
         '    level.bw_bp_claimed = "%s";' % ("0" * n),
         "    // total XP needed for each tier",
         "    level.bw_bp_need = [];"]
    L += ["    level.bw_bp_need[%d] = %s;" % (i, gnum(t["xp"])) for i, t in enumerate(T, 1)]
    L += ['    // Essence per tier (the BO3 "points" tiers); 0 = not an Essence tier.',
          "    level.bw_bp_ess = [];", "    level.bw_bp_i = 1;", "    while (level.bw_bp_i <= level.bw_bp_tiers)", "    {",
          '        level.bw_bp_ess[level.bw_bp_i] = int("0");', "        level.bw_bp_i = level.bw_bp_i + 1;", "    }"]
    L += ["    level.bw_bp_ess[%d] = %d;" % (i, int(t["amount"])) for i, t in enumerate(T, 1)
          if t["type"] == "essence" and int(t.get("amount") or 0) > 0]
    perks = [(i, t) for i, t in enumerate(T, 1) if t["type"] == "perk"]
    seed = [(i, t["reward_id"]) for i, t in perks] == [(15, "specialty_quickrevive"), (25, "specialty_juggernog")]
    L += ["", "    // Free-perk tiers (BO3 tiers 15 + 25 gave the perk at first spawn)." if seed else
          "    // Free-perk tiers (that BO7 perk free at the start of every match once claimed).",
          "    level.bw_bp_perk = [];", "    level.bw_bp_perk_name = [];"]
    for i, t in perks:
        L += ['    level.bw_bp_perk[%d] = "%s";' % (i, t["reward_id"]),
              '    level.bw_bp_perk_name[%d] = "%s";' % (i, gsc_perk_name(t).replace('"', "'").replace("\\", "/"))]
    L += ["    level.bw_bp_perk_tiers = [];"]
    L += ["    level.bw_bp_perk_tiers[level.bw_bp_perk_tiers.size] = %d;" % i for i, _t in perks]
    L += ["", ""]
    return "\n".join(L) + GSC_END[:-1] + "\n"


def patch_gsc(gsc_text, S):
    nl = "\r\n" if "\r\n" in gsc_text else "\n"
    t = gsc_text.replace("\r\n", "\n")
    a = t.find(GSC_BEGIN)
    b = t.find(GSC_END)
    if a < 0 or b < a:
        raise ValueError("zm_blackwing_battlepass.gsc has no BW PASS MAKER block (markers missing)")
    return (t[:a] + gsc_block(S) + t[b + len(GSC_END):]).replace("\n", nl)


# ------------------------------------------------------------------ checks
def check(S, heroes=None, perks=None):
    """[(level, tier_or_0, message)] level = ERROR / WARN / OK"""
    heroes = load_heroes() if heroes is None else heroes
    perks = load_perks() if perks is None else perks
    hero_img = {h["img"] for h in heroes}
    perk_ids = {p["id"] for p in perks}
    out = []
    T = S.get("tiers") or []
    n = len(T)
    if n < 1:
        out.append(("ERROR", 0, "the pass has no tiers"))
    if n > CELLS * MAX_PAGES:
        out.append(("ERROR", 0, "%d tiers: the page has room for %d page buttons = at most %d tiers"
                    % (n, MAX_PAGES, CELLS * MAX_PAGES)))
    if n and n % CELLS:
        out.append(("WARN", 0, "%d tiers is not a multiple of %d: the last page shows only %d cards"
                    % (n, CELLS, n % CELLS)))
    try:
        if int(S.get("tier_xp") or 0) < 1:
            out.append(("ERROR", 0, "tier XP must be 1 or more"))
    except (TypeError, ValueError):
        out.append(("ERROR", 0, "tier XP is not a number"))
    r = S.get("xp_rules") or {}
    for k in ("per_kill", "per_round", "per_match"):
        try:
            if int(r.get(k)) < 0:
                out.append(("ERROR", 0, "XP %s can not be below 0" % k.replace("_", " ")))
        except (TypeError, ValueError):
            out.append(("ERROR", 0, "XP %s is not a number" % k.replace("_", " ")))
    if not (S.get("season_name") or "").strip():
        out.append(("WARN", 0, "the season has no name"))
    prev = 0
    seen_cards = {}
    for i, t in enumerate(T, 1):
        k = t.get("type")
        if k not in KINDS:
            out.append(("ERROR", i, "unknown reward type %r" % k))
            continue
        try:
            xp = int(t.get("xp"))
        except (TypeError, ValueError):
            out.append(("ERROR", i, "XP is not a number"))
            xp = prev
        if xp <= prev:
            out.append(("ERROR", i, "XP %s is not more than tier %d (%s): XP must go up every tier" % (xp, i - 1, prev)))
        prev = max(prev, xp)
        if t.get("rarity") not in RARITIES:
            out.append(("ERROR", i, "rarity %r is not one of %s" % (t.get("rarity"), ", ".join(RARITIES))))
        pic = t.get("picture") or ""
        if not pic:
            out.append(("ERROR", i, "no picture"))
        elif not image_exists(pic):
            out.append(("ERROR", i, "picture %s.png is not in mods\\blackwing_menu\\images" % pic))
        for f in ("name", "description"):
            if any(c in str(t.get(f) or "") for c in "\r\n"):
                out.append(("ERROR", i, "%s has a line break" % f))
        if k == "essence":
            try:
                if int(t.get("amount")) < 1:
                    out.append(("ERROR", i, "Essence amount must be 1 or more"))
            except (TypeError, ValueError):
                out.append(("ERROR", i, "Essence amount is not a number"))
        elif k == "card":
            rid = t.get("reward_id") or ""
            if rid not in hero_img:
                out.append(("ERROR", i, "hero %r is not in the Character Maker data (characters.json)" % rid))
            if pic != rid:
                out.append(("WARN", i, "card picture %s differs from the hero portrait %s (the page shows the portrait "
                                       "and equips by picture)" % (pic, rid)))
            if not (t.get("name") or "").strip():
                out.append(("ERROR", i, "the card has no name"))
            if rid in seen_cards:
                out.append(("WARN", i, "same hero card as tier %d" % seen_cards[rid]))
            seen_cards.setdefault(rid, i)
        elif k == "title":
            if not (t.get("name") or "").strip():
                out.append(("ERROR", i, "the title has no name"))
        elif k == "perk":
            if t.get("reward_id") not in perk_ids:
                out.append(("ERROR", i, "perk %r is not a BO7 perk the pass can give (BLACKWING_BO7_PERKS)"
                            % t.get("reward_id")))
            if any(c in (t.get("name") or "") for c in '"\\'):
                out.append(("ERROR", i, "perk name can not hold \" or \\ (it goes into the GSC)"))
    titles = [t.get("name") for t in T if t.get("type") == "title"]
    for nm in set(titles):
        if titles.count(nm) > 1:
            out.append(("WARN", 0, "title %r is on %d tiers" % (nm, titles.count(nm))))
    if not [m for m in out if m[0] == "ERROR"]:
        out.append(("OK", 0, "%d tiers, %d pages of %d, XP %s..%s" % (n, -(-n // CELLS), CELLS,
                                                                       T[0]["xp"] if T else 0, T[-1]["xp"] if T else 0)))
    return out


# ------------------------------------------------------------------ mock run of the real page (preview + test)
MOCK = r'''
OPS = {}
LOGS = {}
DV = { bw_bp_img_ready = "1", bw_bp_xp = XPVAL, bw_bp_claimed = CLAIMVAL, bw_bp_title = TITLEVAL, bw_bp_card = CARDVAL }
local function newEl(kind)
  local e = { kind = kind, kids = {} }
  local mt = {}
  mt.__index = function(t, k)
    if k == "SetAnchorsAndPosition" then return function(self, a, b, c, d, l, r, tp, bt) self.l, self.r, self.t, self.b = l, r, tp, bt end end
    if k == "SetRGB" then return function(self, c) self.rgb = c end end
    if k == "SetAlpha" then return function(self, a) self.a = a end end
    if k == "setText" then return function(self, s) self.text = s end end
    if k == "SetFontSize" then return function(self, s) self.size = s end end
    if k == "SetAlignment" then return function(self, s) self.align = s end end
    if k == "setImage" then return function(self, m) self.img = m.name end end
    if k == "addElement" then return function(self, c) c.parent = self; self.kids[#self.kids + 1] = c end end
    if k == "getParent" then return function(self) return self.parent end end
    if k == "closeTree" then return function(self) self.closed = true end end
    if k == "Wait" then return function(self) local a = {}; rawset(_G, "LASTANIM", a); return a end end
    return function() end
  end
  return setmetatable(e, mt)
end
ROOT = newEl("root")
LUI = {
  UIElement = { new = function() return newEl("el") end },
  UIImage = { new = function() return newEl("img") end },
  UIStyledText = { new = function() return newEl("text") end },
  GetRoot = function() return ROOT end,
  UIRoot = { QueueInput = function() return "orig" end, QueueMouseInput = function() return "origm" end },
  TabManager = { SetTabs = function(self, list) self.list = list; return true end },
  FlowManager = { RequestAddMenu = function() end },
}
FONT_HANDLE = { PrimaryBold = "pb", SecondaryRegular = "sr" }
local mats = {}
function RegisterMaterial(n)
  mats[n] = mats[n] or setmetatable({ name = n }, { __tostring = function(t) return "material " .. n .. " 0xabcdef" .. #n end })
  return mats[n]
end
Engine = { InFrontend = function() return true end, ExecNow = function(s) local k, v = s:match('^set (%S+) "(.*)"$'); if k then DV[k] = v end end }
Dvar = { GetDvarString = function(k) return DV[k] end, SetDvarString = function(k, v) DV[k] = v end }
KRONOS = { log = function(s) LOGS[#LOGS + 1] = s end }
'''

OPEN_TAB = r'''
local tm = setmetatable({}, { __index = function() return function() end end })
local list = {
  { name = "Home", id = "h1", focusFunction = function() end },
  { name = "All Games", id = "h2", focusFunction = function() end },
  { name = "Store", id = "h3", focusFunction = function() end },
  { name = "Battle Pass", id = "h4", focusFunction = function() end },
}
LUI.TabManager.SetTabs(tm, list)
for _, t in ipairs(list) do if t.bwPass then t.focusFunction() end end
'''

DUMP = r'''
OUT = {}
local B = BLACKWING_PASS
local p = B and B.panel
local function walk(e, ox, oy)
  for _, c in ipairs(rawget(e, "kids")) do
    if not rawget(c, "closed") then
      local g = function(k) return rawget(c, k) end
      OUT[#OUT+1] = { kind = g("kind"), l = (g("l") or 0) + ox, r = (g("r") or 0) + ox, t = (g("t") or 0) + oy, b = (g("b") or 0) + oy,
        rgb = g("rgb") or 0xffffff, a = g("a") or 1, text = g("text"), size = g("size"), align = g("align"), img = g("img") }
      walk(c, ox + (g("l") or 0), oy + (g("t") or 0))
    end
  end
end
if p then OUT[#OUT+1] = { kind = "panel", l = p.l, r = p.r, t = p.t, b = p.b }; walk(p, p.l, p.t) end
'''


def mock_page(data_text, sel=1, xp=None, claimed=None, title="", card="", page_text=None):
    """run the real page Lua with a mock BO7 UI; returns {ops, new_globals, tiers, logs, error}"""
    page_text = page_text if page_text is not None else read(LUA_PAGE)
    L = lua_runtime()
    P = read_data_lua(data_text)
    n = len(P.get("tiers") or [])
    tx = int(P.get("tier_xp") or 5000)
    if xp is None:
        xp = int(tx * min(n, max(sel, 1)) + tx // 2) if n else 0
    if claimed is None:
        reached = min(n, xp // tx)
        claimed = "1" * max(0, reached - 1) + "0" * (n - max(0, reached - 1))
    rep = {"XPVAL": lua_str(str(xp)), "CLAIMVAL": lua_str(claimed), "TITLEVAL": lua_str(title), "CARDVAL": lua_str(card)}
    m = MOCK
    for k, v in rep.items():
        m = m.replace(k, v)
    res = {"ops": [], "new_globals": "", "tiers": n, "logs": [], "error": None}
    try:
        L.execute(m)
        L.execute(data_text)
        for extra in (LUA_HEROES, LUA_PERKS):
            if os.path.isfile(extra):
                L.execute(read(extra))
        L.execute("BEFORE = {}; for k in pairs(_G) do BEFORE[k] = true end")
        L.execute(page_text)
        res["new_globals"] = L.eval('(function() local s = {} for k in pairs(_G) do if not BEFORE[k] then '
                                    's[#s+1] = tostring(k) end end table.sort(s) return table.concat(s, ",") end)()')
        L.execute(OPEN_TAB)
        keys = ["downarrow"] * ((max(sel, 1) - 1) // CELLS) + ["rightarrow"] * ((max(sel, 1) - 1) % CELLS)
        if keys:
            L.execute("local qi = LUI.UIRoot.QueueInput\nfor _, k in ipairs({%s}) do qi(ROOT, 0, 'r', true, nil, nil, nil, 0, 0, false, k); "
                      "qi(ROOT, 0, 'r', false, nil, nil, nil, 0, 0, false, k) end" % ",".join(lua_str(k) for k in keys))
        L.execute(DUMP)
        res["ops"] = [dict(o) for o in L.eval("OUT").values()]
        res["logs"] = [str(s) for s in L.eval("LOGS").values()]
        res["sel"] = int(L.eval("BLACKWING_PASS and BLACKWING_PASS.sel or 0"))
    except Exception as e:  # noqa: BLE001
        res["error"] = str(e)[:600]
    return res


def render_ops(ops, out_path=None, scale=1.0):
    """draw the mock page ops with Pillow (1920x1080, the BO7 top bar faked)"""
    from PIL import Image, ImageDraw, ImageFont
    stock = {"icon_xp_token": "f79dbdbfb9508ea", "battlepass_lock": "3838ab1c5eca1d0d",
             "challenges_challenge_complete_check": "79f0ac5c8ae610af"}
    out = Image.new("RGBA", (1920, 1080), (40, 44, 52, 255))
    d = ImageDraw.Draw(out)

    def tf(sz):
        for f in ("arialbd.ttf", "segoeuib.ttf"):
            try:
                return ImageFont.truetype(f, max(6, int(sz)))
            except OSError:
                continue
        return ImageFont.load_default()
    fonts = {}

    def font(sz):
        if sz not in fonts:
            fonts[sz] = tf(sz * 0.78)
        return fonts[sz]
    d.rectangle([0, 0, 1920, 140], fill=(20, 22, 26, 255))
    d.text((60, 60), "BO7 TOP BAR:  HOME   ALL GAMES   STORE   BATTLE PASS   BLACKWING PASS", fill=(200, 200, 200), font=tf(26))

    def col(rgb, a):
        rgb = int(rgb or 0)
        return ((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255, int(255 * a))
    cache = {}
    for o in ops:
        if o.get("kind") == "panel":
            continue
        l, r, t, b = int(o["l"]), int(o["r"]), int(o["t"]), int(o["b"])
        if r <= l or b <= t:
            continue
        a = float(o.get("a") or 1)
        if o["kind"] == "img":
            n = o.get("img")
            if n:
                path = os.path.join(STOCK_IMAGES, "ximage_%s.png" % stock[n]) if n in stock else image_path(n)
                if os.path.exists(path):
                    if path not in cache:
                        cache[path] = Image.open(path).convert("RGBA")
                    im = cache[path].resize((r - l, b - t))
                    rgb = int(o.get("rgb") or 0xffffff)
                    if rgb != 0xffffff:
                        cr = col(rgb, 1)
                        rr, gg, bb, aa = im.split()
                        rr = rr.point(lambda v, c=cr[0]: v * c // 255)
                        gg = gg.point(lambda v, c=cr[1]: v * c // 255)
                        bb = bb.point(lambda v, c=cr[2]: v * c // 255)
                        im = Image.merge("RGBA", (rr, gg, bb, aa))
                    if a < 1:
                        im.putalpha(im.split()[3].point(lambda v: int(v * a)))
                    out.alpha_composite(im, (l, t))
                else:
                    d.rectangle([l, t, r, b], outline=(255, 0, 255, 255))
            else:
                out.alpha_composite(Image.new("RGBA", (r - l, b - t), col(o.get("rgb", 0), a)), (l, t))
        elif o["kind"] == "text" and o.get("text"):
            f = font(o.get("size") or 18)
            d = ImageDraw.Draw(out)
            tw = d.textlength(str(o["text"]), font=f)
            al = o.get("align") or 0
            x = l if al == 0 else ((l + r - tw) / 2 if al == 1 else r - tw)
            d.text((x, t), str(o["text"]), fill=col(o.get("rgb", 0xffffff), a), font=f)
    img = out.convert("RGB")
    if scale != 1.0:
        img = img.resize((int(1920 * scale), int(1080 * scale)), Image.LANCZOS)
    if out_path:
        img.save(out_path)
    return img


def preview(S, sel=1, out_path=None, scale=1.0):
    res = mock_page(lua_from_season(S), sel=sel)
    if res["error"]:
        raise RuntimeError("page mock failed: " + res["error"])
    return render_ops(res["ops"], out_path, scale), res


# ------------------------------------------------------------------ check + write
def run(cmd, cwd=None, timeout=300):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def build(S, apply=False, say=print):
    """stage Lua + GSC, run every check, and (apply=True, all checks passed) back up + write into the mod.
    Returns {ok, steps:[(ok, name, detail)], backup, changed, stage}"""
    S = renumber(copy.deepcopy(S))
    R = {"ok": False, "steps": [], "backup": None, "changed": [], "stage": None, "warnings": []}

    def step(ok, name, detail=""):
        R["steps"].append((bool(ok), name, detail))
        say("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))
        return ok
    heroes, perks = load_heroes(), load_perks()
    msgs = check(S, heroes, perks)
    errs = [m for m in msgs if m[0] == "ERROR"]
    R["warnings"] = ["tier %d: %s" % (m[1], m[2]) if m[1] else m[2] for m in msgs if m[0] == "WARN"]
    step(not errs, "season checks", ("%d problems: " % len(errs) + "; ".join(
        ("tier %d: %s" % (m[1], m[2]) if m[1] else m[2]) for m in errs[:6])) if errs else "%d warnings" % len(R["warnings"]))
    live_lua, live_gsc, page = read(LUA_DATA), read(GSC), read(LUA_PAGE)
    seen = {p: sha(p) for p in (LUA_DATA, GSC)}
    nl = "\r\n" if "\r\n" in live_lua else "\n"
    new_lua = lua_from_season(S, nl)
    try:
        new_gsc = patch_gsc(live_gsc, S)
    except ValueError as e:
        step(False, "GSC block", str(e))
        return R
    st = tempfile.mkdtemp(prefix="bw_passmaker_")
    R["stage"] = st
    p_lua = os.path.join(st, "lua", os.path.basename(LUA_DATA))
    p_gsc = os.path.join(st, "scripts", os.path.basename(GSC))
    write(p_lua, new_lua)
    write(p_gsc, new_gsc)
    # Lua: runs in lupa (5.1) and gives back exactly the tiers in season.json
    try:
        back = extract(new_lua, new_gsc, heroes)
        same = [(t["type"], t["reward_id"], t["xp"], t["rarity"], t["picture"], t["description"], display_name(t) if t["type"] == "essence" else t["name"])
                for t in back["tiers"]] == \
               [(t["type"], t["reward_id"], int(t["xp"]), t["rarity"], t["picture"], t["description"], display_name(t) if t["type"] == "essence" else t["name"])
                for t in S["tiers"]]
        step(same and back["season"] == int(S["season"]) and back["season_name"] == S["season_name"],
             "Lua runs (lupa) and reads back the same %d tiers" % len(back["tiers"]))
    except Exception as e:  # noqa: BLE001
        step(False, "Lua runs (lupa)", str(e)[:300])
    try:
        L = lua_runtime()
        e = L.eval("function(s) local f, e = loadstring(s, 'page'); if not f then return e end; return nil end")(page)
        step(e is None, "page Lua compiles (blackwing_battlepass_post.lua, Lua 5.1 syntax)", "" if e is None else str(e))
    except Exception as e:  # noqa: BLE001
        step(False, "page Lua compiles", str(e)[:300])
    step(NO_LOCK_LINE in page, "page still says \"%s\"" % NO_LOCK_LINE)
    m = mock_page(new_lua, sel=len(S["tiers"]))
    ok = not m["error"] and len(m["ops"]) > 50 and m.get("sel") == len(S["tiers"])
    # the page owns exactly one global table (BLACKWING_PASS); LASTANIM is the mock's own
    extra = [g for g in m["new_globals"].split(",") if g and g not in ("BLACKWING_PASS", "LASTANIM")]
    step(ok and not extra, "page mock run with the new tiers (no new Lua globals)",
         m["error"] or "%d draw ops, last tier selected, unexpected globals: %s" % (len(m["ops"]), ",".join(extra) or "none"))
    texts = [str(o.get("text") or "") for o in m["ops"]]
    step(any("TIER" in x and "/ %d" % len(S["tiers"]) in x for x in texts), "page shows TIER x / %d" % len(S["tiers"]))
    # GSC: acts compiles it, no literal zero, block numbers match
    g = new_gsc.replace("\r\n", "\n")
    need = re.findall(r"level\.bw_bp_need\[(\d+)\] = ", g)
    step(len(need) == len(S["tiers"]) and re.search(r"level\.bw_bp_tiers = %d;" % len(S["tiers"]), g),
         "GSC block: %d tiers, %d Essence tiers, %d free-perk tiers" % (
             len(need), len(re.findall(r"level\.bw_bp_ess\[\d+\] = \d+;", g)), len(re.findall(r"level\.bw_bp_perk\[\d+\] = ", g))))
    acts = ACTS if ACTS and os.path.isfile(ACTS) else None
    if not acts:
        note = getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
        say("SKIP GSC compile - " + note)
        R["warnings"].append(note)
    else:
        base = os.path.join(st, "compiled", "zm_blackwing_battlepass")
        os.makedirs(os.path.dirname(base), exist_ok=True)
        code, txt = run([acts, "-t", "gscc", "-g", "bo7_19", "-p", "pc", "-o", base, p_gsc], cwd=os.path.dirname(acts))
        if step(code == 0 and os.path.isfile(base + ".gscc"), "GSC compiles (acts gscc -g bo7_19 -p pc)",
                ("%d bytes" % os.path.getsize(base + ".gscc")) if os.path.isfile(base + ".gscc") else txt.strip()[-500:]):
            asm = base + "_asm"
            run([acts, "-t", "gscd", "-a", "-o", asm, base + ".gscc"], cwd=os.path.dirname(acts))
            zero, files = 0, 0
            for root, _d, fs in os.walk(asm):
                for fn in fs:
                    files += 1
                    with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                        zero += len(re.findall(r"\bGetZero\b", fh.read()))
            step(zero == 0 and files > 0, "no literal zero (GetZero) in the GSC", "GetZero = %d" % zero)
    R["ok"] = all(s[0] for s in R["steps"])
    if not apply or not R["ok"]:
        return R
    # apply: nobody changed the files meanwhile, back up, write, verify
    moved = [p for p, h in seen.items() if sha(p) != h]
    if moved:
        R["ok"] = step(False, "nobody else changed the files during the check", ", ".join(moved))
        return R
    todo = [(LUA_DATA, new_lua), (GSC, new_gsc)]
    todo = [(p, t) for p, t in todo if read(p) != t]
    sj = json.dumps(renumber(copy.deepcopy(S)), indent=1, ensure_ascii=False) + "\n"
    old_sj = read(SEASON_JSON) if os.path.isfile(SEASON_JSON) else None
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_passmaker")
    k = 2
    while os.path.exists(bdir):
        bdir = os.path.join(BACKUP_ROOT, "%s_passmaker_%d" % (stamp, k))
        k += 1
    os.makedirs(bdir)
    man = []
    for p in [p for p, _t in todo] + ([SEASON_JSON] if old_sj is not None else []):
        rel = re.sub(r"[:\\/]+", "_", p)
        shutil.copy2(p, os.path.join(bdir, rel))
        man.append({"file": p, "backup": rel})
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Battle Pass Maker backup %s. To undo: copy each backup over 'file' (or press "
                 "'Restore last backup' in the Battle Pass Maker).\n" % stamp)
        fh.write(json.dumps(man, indent=1))
    R["backup"] = bdir
    say("backup: " + bdir)
    for p, t in todo:
        write(p, t)
        R["changed"].append(p)
    if old_sj != sj:
        write(SEASON_JSON, sj)
        R["changed"].append(SEASON_JSON)
    bad = [p for p, t in todo if read(p) != t]
    R["ok"] = step(not bad, "written into the mod", ("%d files changed" % len(R["changed"])) if not bad else "not equal: " + ", ".join(bad))
    return R


def last_backup():
    if not os.path.isdir(BACKUP_ROOT):
        return None
    ds = [os.path.join(BACKUP_ROOT, d) for d in os.listdir(BACKUP_ROOT) if "_passmaker" in d
          and os.path.isfile(os.path.join(BACKUP_ROOT, d, "RESTORE.txt"))]
    return max(ds, key=os.path.getmtime) if ds else None


def restore(bdir):
    with open(os.path.join(bdir, "RESTORE.txt"), encoding="utf-8") as fh:
        txt = fh.read()
    man = json.loads(txt[txt.index("["):])
    done = []
    for m in man:
        if m.get("backup"):
            shutil.copy2(os.path.join(bdir, m["backup"]), m["file"])
            done.append(m["file"])
    return done


def new_season(S, number, name, clock, keep_tiers=True):
    N = copy.deepcopy(S)
    N["season"] = int(number)
    N["season_name"] = name
    N["clock_text"] = clock
    if not keep_tiers:
        tx = int(N.get("tier_xp") or 5000)
        N["tiers"] = []
        for i in range(1, 31):
            t = {"tier": i, "xp": i * tx, "type": "essence", "amount": 250 * (1 + (i - 1) // 10)}
            t["reward_id"] = str(t["amount"])
            t["name"] = display_name(t)
            t["rarity"] = default_rarity(t, i, 30)
            t["description"] = default_desc(t)
            t["picture"] = "bw_bp_essence"
            N["tiers"].append(t)
    return N


def main(argv):
    if "--extract" in argv:
        S = extract()
        save_season(S)
        print("wrote", SEASON_JSON, "%d tiers" % len(S["tiers"]))
        return 0
    if "--roundtrip" in argv:
        S = load_season() if os.path.isfile(SEASON_JSON) else extract()
        a = lua_from_season(S, "\r\n" if "\r\n" in read(LUA_DATA) else "\n") == read(LUA_DATA)
        b = patch_gsc(read(GSC), S) == read(GSC)
        print("Lua identical:", a, " GSC identical:", b)
        return 0 if a and b else 1
    if "--preview" in argv:
        out = argv[argv.index("--preview") + 1]
        sel = int(argv[argv.index("--preview") + 2]) if len(argv) > argv.index("--preview") + 2 else 1
        _img, res = preview(load_season(), sel, out)
        print("saved", out, len(res["ops"]), "ops, new globals:", res["new_globals"] or "none")
        return 0
    if "--check" in argv or "--write" in argv:
        R = build(load_season(), apply="--write" in argv)
        for w in R["warnings"]:
            print("WARN", w)
        print("RESULT", json.dumps({k: R[k] for k in ("ok", "backup", "changed", "stage")}))
        return 0 if R["ok"] else 1
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
