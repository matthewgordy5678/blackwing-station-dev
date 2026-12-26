"""Blackwing Mode Maker BUILDING BLOCKS: rule-set modes made from data (12-01, owner 'claude-mode-maker').

A RULE SET is a new way to play, built only from blocks the Mode Maker window can combine (saved as data in
data\\modes\\rulesets.json, never as hand-written code):

    economy  what money is: points (stock Essence) | ammo of the starting weapon | a custom counter; rewards per
             kill / headshot / round / boss; stock points payout kept, switched off or converted into the currency
    shop     upgrades bought with that currency (damage %, headshot %, magazine top-up per kill, currency cap,
             kill bonus, max health, Speed Cola, ...): price curve (linear / exp), max level. F7 rows from the data.
    waves    boss waves every N rounds (bosses picked from the Enemy Maker, data\\enemies\\enemies.json), rules during
             the wave (no power-ups, points frozen = no wall buys / box / doors, Mystery Box hidden), round held while
             a boss lives, lose rule (out of currency during the wave = you go down), win reward
    pick3    every N rounds 3 random upgrades from a pool (roguelite), pick one in F7 (auto pick after a timeout)
    meta     persistent between matches (Kronos store kronos\\blackwing_rs_<id>\\meta.json, nengine_store_* like the
             battle pass): tokens earned from bosses / waves / rounds, a pre-match upgrade list in F7, reset (refund)

How it reaches the game (no new GSC script: the 64-script Kronos cap):
  * GSC: the rule-set RUNTIME is appended to the Mode Maker's own generated zm_blackwing_modemaker.gsc (it is bundled
    into zm_bwb_core by gsc_bundle.py) = 0 extra script slots. It is a no-op unless dvar bw_rs_mode names a rule set.
  * Select Match card: the rule set's "card" becomes a mode whose rules set bw_rs_mode=<id> (+ its own dvars).
  * Lua: lua\\blackwing_modeshop_post.lua adds one tab "MODE SHOP" to the F7 menu (BLACKWING_MENU.TABS, no new
    global). Lua -> GSC by dvars: bw_rs_cmd "buy|n|seq" / "pick|k|seq" / "meta|n|seq" / "metareset|1|seq",
    bw_rs_meta_q (pre-match meta buys "<ruleset>:<upgrade>,..."); GSC -> Lua: bw_rs_cash, bw_rs_lv, bw_rs_hud,
    bw_rs_pick, bw_rs_meta, bw_rs_msg, bw_rs_dbg, bw_rs_gsc.

    py -3.12 mode_blocks.py check   [--rulesets <file>]       block checks only
    py -3.12 mode_blocks.py preview <id> [--rounds 30]        round-by-round currency table
    py -3.12 mode_blocks.py example                           writes Bullet Bank into data\\modes\\rulesets.json
    py -3.12 mode_blocks.py stage [--out D:\\zm_bo7_staging\\mode_maker] [--rulesets <file>] [--data <modes.json>]
              STAGED MOD (never the live mod): merged modes + Lua block, zm_blackwing_modemaker.gsc with the runtime,
              blackwing_modeshop_post.lua, every check (lupa, no new globals, acts gscc + 0 GetZero). Last line
              "RESULT <json>".
"""
import copy
import datetime
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import mode_build as MB  # noqa: E402
import mode_checks as MC  # noqa: E402  12-25: what the scripts really do with a value
import mode_extinction as EXT  # noqa: E402  12-25: the Extinction block (catalogue + its own checks)
import mode_sim as SIM  # noqa: E402  12-25: the round-by-round match, same math as GSC_RUNTIME

RULESETS_JSON = os.environ.get("BW_MODEBLOCKS_RULESETS") or os.path.join(MB.WORKBENCH, "data", "modes", "rulesets.json")
ENEMIES_JSON = os.environ.get("BW_MODEBLOCKS_ENEMIES") or os.path.join(MB.WORKBENCH, "data", "enemies", "enemies.json")
STAGE_ROOT = os.environ.get("BW_MODEBLOCKS_STAGE") or r"D:\zm_bo7_staging\mode_maker"
SHOP_LUA = "blackwing_modeshop_post.lua"
MODE_DVAR = "bw_rs_mode"
BLOCKS = ["economy", "shop", "waves", "pick3", "meta"]
BLOCK_TITLES = {"economy": "Economy", "shop": "Shop", "waves": "Boss waves", "pick3": "Pick 1 of 3",
                "meta": "Meta progression"}
# 12-25 EXTINCTION is a block of its own kind: one whole mode, not a part to combine with the five blocks above.
EXT_BLOCK = "extinction"
EXT_READY = False      # True only when the Extinction game script really plays (drill, hives, enemies, escape): until then no rule
                       # set with it can go into the game. The timer-only script of 12-25 does not count.
EXT_WHY = "the Extinction runtime is staged and still needs in-game verification"
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,23}$")
WEAPON_RE = re.compile(r"^[A-Za-z0-9_]{2,64}$")

# ----------------------------------------------------------------------------------------------------- stats
# What an upgrade (shop item, pick-1-of-3 card, meta upgrade) can change. gsc = the runtime applies it;
# proven = the same engine calls work in another Blackwing script already (else: needs an in-game test).
STATS = {
    "damage_pct": {"label": "Damage %", "unit": "%", "gsc": True, "proven": True,
                   "how": "zombie damage callback multiplies the player's damage (zm_blackwing_rules pattern)"},
    "headshot_pct": {"label": "Headshot damage %", "unit": "%", "gsc": True, "proven": True,
                     "how": "extra % when the hit location is head / helmet / neck"},
    "boss_damage_pct": {"label": "Boss damage %", "unit": "%", "gsc": True, "proven": True,
                        "how": "extra % against boss-wave bosses"},
    "kill_bonus": {"label": "Currency per kill", "unit": "", "gsc": True, "proven": True,
                   "how": "added to every kill reward"},
    "mag_topup": {"label": "Magazine top-up per kill", "unit": " rounds", "gsc": True, "proven": True,
                  "how": "setweaponammoclip on the held gun after a kill, up to its clip size (perks pattern)"},
    "currency_cap": {"label": "Currency cap", "unit": "", "gsc": True, "proven": False,
                     "how": "raises the most currency you can hold (ammo: BO7 may clamp the reserve lower)"},
    "max_health": {"label": "Max health", "unit": " HP", "gsc": True, "proven": True,
                   "how": "self.maxhealth + N (perks max-HP pattern)"},
    "reload_perk": {"label": "Speed Cola (fast reload)", "unit": "", "gsc": True, "proven": True,
                    "how": "gives specialty_speedcola through the perk queue (level.bw_pq_add) at level 1"},
    "start_bonus": {"label": "Starting currency", "unit": "", "gsc": True, "proven": True,
                    "how": "added to the starting currency (meta upgrades)"},
    "wave_refund": {"label": "Currency at boss-wave start", "unit": "", "gsc": True, "proven": True,
                    "how": "paid to every player when a boss wave starts"},
    "fire_rate": {"label": "Fire rate", "unit": "%", "gsc": False, "proven": False,
                  "how": "no BO7 GSC call for fire rate is known yet (GSC CAN'T DO IT YET)"},
    "extra_slot": {"label": "Extra weapon slot", "unit": "", "gsc": False, "proven": False,
                   "how": "Mule Kick's slot cannot be given from GSC yet (GSC CAN'T DO IT YET)"},
}
CURRENCIES = [("points", "Points (stock Essence)"), ("ammo", "Ammo of the starting weapon"),
              ("counter", "Custom counter")]
STOCK_POINTS = [("keep", "keep the stock points payout"), ("off", "off (held at 'points hold')"),
                ("convert", "convert gains into the currency")]
CURVES = [("linear", "linear: base + grow x level"), ("exp", "exponential: base x (1 + grow%)^level")]
LOSE_RULES = [("none", "none"), ("down_if_broke", "out of currency during the wave = you go down")]

# ----------------------------------------------------------------------------------------------------- schema
# field = (key, label, kind, extra). kind: bool | int (lo, hi) | text (max len) | choice [(value, label)]
FIELDS = {
    "economy": [
        ("currency", "Currency", "choice", CURRENCIES),
        ("weapon", "Starting weapon ('spawn' = the stock start pistol, else a BO7 weapon name)", "text", 64),
        ("take_spawn", "Take the spawn weapon when giving another one", "bool", None),
        ("label", "Currency name (HUD / menu)", "text", 16),
        ("start", "Starting amount", "int", (0, 100000)),
        ("per_kill", "Per kill", "int", (0, 100000)),
        ("per_kill_round", "+ this x round number per kill", "int", (0, 1000)),
        ("per_headshot", "Extra per headshot kill", "int", (0, 100000)),
        ("per_round", "Per round reached (from round 2)", "int", (0, 100000)),
        ("round_grow", "+ this x round number every round", "int", (0, 10000)),
        ("per_boss", "Extra for killing a boss", "int", (0, 100000)),
        ("cap", "Cap (0 = none)", "int", (0, 1000000)),
        ("stock_points", "Stock points payout", "choice", STOCK_POINTS),
        ("points_hold", "Points hold (off: points never go above this)", "int", (0, 1000000)),
        ("convert_per", "Convert: points per 1 currency", "int", (1, 100000)),
    ],
    "shop": [],
    "waves": [
        ("every", "Boss wave every N rounds", "int", (1, 100)),
        ("first", "First boss wave at round", "int", (1, 200)),
        ("boss_count", "Bosses in the first wave", "int", (1, 10)),
        ("boss_grow", "+ bosses each later wave", "int", (0, 5)),
        ("hp_pct", "Boss health % (of its Enemy Maker health)", "int", (10, 2000)),
        ("no_pickups", "No power-ups during the wave", "bool", None),
        ("no_wall_buys", "Points frozen during the wave (no wall buys / box / doors)", "bool", None),
        ("no_box", "Mystery Box hidden during the wave", "bool", None),
        ("hold_round", "The round cannot end while a boss lives", "bool", None),
        ("lose", "Lose rule", "choice", LOSE_RULES),
        ("reward", "Win: currency to every player when the wave is cleared", "int", (0, 100000)),
        ("text", "Wave start message", "text", 80),
    ],
    "pick3": [
        ("every", "Offer every N rounds", "int", (1, 100)),
        ("first", "First offer at round", "int", (1, 200)),
        ("timeout", "Seconds to pick (then a random one)", "int", (5, 300)),
    ],
    "meta": [
        ("per_boss", "Tokens per boss killed", "int", (0, 100)),
        ("per_wave", "Tokens per boss wave cleared", "int", (0, 100)),
        ("every_rounds", "Every N rounds reached (0 = off) ...", "int", (0, 100)),
        ("per_rounds", "... this many tokens", "int", (0, 100)),
        ("reset_allowed", "Reset row (refunds every token spent)", "bool", None),
    ],
}
# list editors: (list key, columns)  column = (key, label, kind, extra)
LISTS = {
    "shop": ("items", [("id", "id", "text", 16), ("name", "Name", "text", 28), ("stat", "Stat", "stat", None),
                       ("step", "Per level", "int", (1, 10000)), ("max", "Max level", "int", (1, 50)),
                       ("price", "Price", "int", (1, 1000000)), ("curve", "Curve", "choice", CURVES),
                       ("grow", "Grow", "int", (0, 10000))]),
    "pick3": ("pool", [("id", "id", "text", 16), ("name", "Name", "text", 28), ("stat", "Stat", "stat", None),
                       ("value", "Value", "int", (1, 10000)), ("weight", "Weight", "int", (1, 1000))]),
    "meta": ("upgrades", [("id", "id", "text", 16), ("name", "Name", "text", 28), ("stat", "Stat", "stat", None),
                          ("step", "Per level", "int", (1, 10000)), ("max", "Max level", "int", (1, 20)),
                          ("price", "Tokens", "int", (1, 1000)), ("grow", "Grow", "int", (0, 1000))]),
}
DEFAULTS = {
    "economy": {"on": False, "currency": "points", "weapon": "spawn", "take_spawn": False, "label": "points",
                "start": 0, "per_kill": 0, "per_kill_round": 0, "per_headshot": 0, "per_round": 0, "round_grow": 0, "per_boss": 0,
                "cap": 0, "stock_points": "keep", "points_hold": 0, "convert_per": 10},
    "shop": {"on": False, "items": []},
    "waves": {"on": False, "every": 5, "first": 5, "bosses": [], "boss_count": 1, "boss_grow": 0, "hp_pct": 100,
              "no_pickups": False, "no_wall_buys": False, "no_box": False, "hold_round": True, "lose": "none",
              "reward": 0, "text": "BOSS WAVE"},
    "pick3": {"on": False, "every": 5, "first": 3, "timeout": 30, "pool": []},
    "meta": {"on": False, "per_boss": 1, "per_wave": 2, "every_rounds": 0, "per_rounds": 0, "reset_allowed": True,
             "upgrades": []},
}


def new_ruleset(rid, name):
    rs = {"id": rid, "name": name, "ship": False,
          "card": {"description": "%s: a rule-set mode made with the Mode Maker blocks." % name, "image": "",
                   "template": "sat_zm_category_classic", "plain": True, "rules": {}},
          "blocks": {}}
    for b in BLOCKS:
        rs["blocks"][b] = copy.deepcopy(DEFAULTS[b])
    return rs


def ext_on(rs):
    return bool(((rs.get("blocks") or {}).get(EXT_BLOCK) or {}).get("on"))


def ext_config(rs):
    """the Extinction settings of a rule set with every default filled in, the way mode_extinction wants them"""
    out = EXT.wizard_template()
    mine = copy.deepcopy((rs.get("blocks") or {}).get(EXT_BLOCK) or {})
    for k in ("loadout", "skill_levels"):
        if isinstance(mine.get(k), dict):
            mine[k] = dict(out[k], **mine[k])
    out.update(mine)
    out.pop("on", None)
    return out


def template_ruleset(kind, rid, name, desc=None):
    """the rule set behind a wizard template of mode_build ('purge', 'extinction')"""
    rs = new_ruleset(rid, name)
    if desc:
        rs["card"]["description"] = desc
    if kind == "purge":
        rs["blocks"]["waves"].update(on=True, every=5, first=5, bosses=["tactical_droid"], boss_count=1, boss_grow=0, no_pickups=True,
                                     hold_round=True, text="PURGE - find the Tactical Droid")
    elif kind == "extinction":
        rs["blocks"][EXT_BLOCK] = {k: v for k, v in EXT.wizard_template().items() if k not in ("id", "name", "mode_kind")}
        rs["blocks"][EXT_BLOCK]["on"] = True
    else:
        raise KeyError(kind)
    return rs


def block(rs, name):
    """the block with every default filled in (the stored data is never changed)"""
    out = copy.deepcopy(DEFAULTS[name])
    out.update((rs.get("blocks") or {}).get(name) or {})
    return out


# ----------------------------------------------------------------------------------------------------- data
def load_rulesets(path=None):
    p = path or RULESETS_JSON
    if not os.path.isfile(p):
        return {"version": 1, "rulesets": []}
    with open(p, encoding="utf-8") as fh:
        d = json.load(fh)
    d.setdefault("rulesets", [])
    return d


def save_rulesets(d, path=None):
    p = path or RULESETS_JSON
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isfile(p):
        shutil.copy2(p, p + ".bak")
    d["note"] = ("Blackwing Mode Maker RULE SETS (tools\\mode_blocks.py, Rule sets tab). Each = blocks economy / shop / "
                 "waves / pick3 / meta + a Select Match card. ship=false: only the staged build includes it.")
    d["saved"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, p)


def load_enemies(path=None):
    try:
        with open(path or ENEMIES_JSON, encoding="utf-8") as fh:
            d = json.load(fh)
        return {e["id"]: e for e in d.get("enemies") or [] if e.get("id")}
    except (OSError, ValueError):
        return {}


def boss_choices(enemies=None):
    """Enemy Maker enemies that make sense as a boss (specials first)"""
    en = load_enemies() if enemies is None else enemies
    return sorted(en, key=lambda k: (en[k].get("kind") != "special", k))


# ----------------------------------------------------------------------------------------------------- checks
def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def check_field(kind, extra, v):
    if kind == "bool":
        return None if isinstance(v, bool) or v in (0, 1) else "must be on / off"
    if kind == "int":
        i = _int(v)
        if i is None or isinstance(v, bool):
            return "must be a whole number"
        if not extra[0] <= i <= extra[1]:
            return "must be %d..%d" % extra
        return None
    if kind == "text":
        s = str(v or "")
        if len(s) > extra:
            return "at most %d characters" % extra
        if any(c in s for c in '|"\\') or any(ord(c) < 32 or ord(c) > 126 for c in s):
            return 'no | " \\ or non-English characters'
        return None
    if kind == "choice":
        return None if v in [c[0] for c in extra] else "must be one of " + ", ".join(c[0] for c in extra)
    if kind == "stat":
        return None if v in STATS else "unknown stat (one of %s)" % ", ".join(STATS)
    return None


def validate_ruleset(rs, enemies=None, all_ids=None):
    """[(level, where, message)] ERROR blocks a build, WARN is a note"""
    P = []
    rid = rs.get("id") or "?"
    en = load_enemies() if enemies is None else enemies

    def err(where, msg, lvl="ERROR", field="", why="", fix="", repair=None):
        P.append(MC.Problem(lvl, "%s/%s" % (rid, where), msg, field or where, why, fix, repair))

    if not ID_RE.match(rid):
        err("id", "id must be 2-24 small letters / digits / _ (starting with a letter)", fix="for example '%s'" % MC.safe_id(rid))
    if all_ids and all_ids.count(rid) > 1:
        err("id", "id is used by another rule set")
    on = {b: bool(block(rs, b).get("on")) for b in BLOCKS}
    ext = ext_on(rs)
    if ext:
        for p in EXT.validate(ext_config(rs)):
            err(EXT_BLOCK, "%s: %s" % (p["field"], p["why"]), "ERROR" if p["level"] == "error" else "WARN", p["field"], p["why"], p["fix"])
        both = [BLOCK_TITLES[b] for b in BLOCKS if on[b]]
        if both:
            err(EXT_BLOCK, "Extinction has its own money, waves and upgrades: %s would run beside it" % ", ".join(both), field="on",
                fix="switch those blocks off, or Extinction")
        if not EXT_READY:
            err(EXT_BLOCK, EXT_WHY, "ERROR" if rs.get("ship") else "WARN", "ship", fix="leave 'goes into the game' off until the script is ready")
    if not any(on.values()) and not ext:
        err("blocks", "no block is on: this rule set changes nothing", "WARN")
    for b in BLOCKS:
        bl = block(rs, b)
        if not bl.get("on"):
            continue
        for key, label, kind, extra in FIELDS[b]:
            e = check_field(kind, extra, bl.get(key))
            if e:
                err(b, "%s: %s" % (label, e), field=key, why="'%s' %s" % (bl.get(key), e),
                    fix="for example %s" % (DEFAULTS[b][key],), repair={"block": b, "set": {key: DEFAULTS[b][key]}})
        if b in LISTS:
            lk, cols = LISTS[b]
            rows = bl.get(lk) or []
            seen = set()
            for i, row in enumerate(rows, 1):
                for key, label, kind, extra in cols:
                    e = check_field(kind, extra, row.get(key))
                    if e:
                        err(b, "row %d (%s) %s: %s" % (i, row.get("id", "?"), label, e), field="row %d %s" % (i, key))
                if row.get("id") in seen:
                    err(b, "row %d: id '%s' used twice" % (i, row.get("id")))
                seen.add(row.get("id"))
                if not re.fullmatch(r"[a-z][a-z0-9_]{0,15}", str(row.get("id") or "")):
                    err(b, "row %d: id must be small letters / digits / _" % i)
                st = STATS.get(row.get("stat"))
                if st and not st["gsc"]:
                    err(b, "row %d (%s): GSC CAN'T DO IT YET - %s" % (i, row.get("id"), st["how"]), "WARN")
    eco = block(rs, "economy")
    cur = eco["currency"] if on["economy"] else "points"
    if on["economy"]:
        if cur == "ammo" and not (eco.get("weapon") == "spawn" or WEAPON_RE.match(str(eco.get("weapon") or ""))):
            err("economy", "an ammo economy needs a starting weapon ('spawn' = the stock start pistol, or a BO7 "
                           "weapon name)")
        if cur == "points" and eco.get("stock_points") != "keep":
            err("economy", "currency 'points' needs the stock points payout kept")
        if cur in ("ammo", "counter") and _int(eco.get("cap")) and _int(eco.get("cap")) < (_int(eco.get("start")) or 0):
            err("economy", "the cap is below the starting amount")
        if cur == "counter" and not (eco.get("label") or "").strip():
            err("economy", "a custom counter needs a name")
        if cur == "ammo":
            err("economy", "needs an in-game test: BO7 may clamp a gun's reserve below the cap (the bullets above "
                           "it are lost)", "WARN")
        if cur == "points" and not any((_int(eco.get(k)) or 0) for k in ("per_kill", "per_headshot", "per_round",
                                                                          "per_boss", "start")):
            err("economy", "points economy with no extra rewards: same as stock", "WARN")
    if on["shop"] and not (block(rs, "shop").get("items")):
        err("shop", "the shop is on but has no items")
    wv = block(rs, "waves")
    if on["waves"]:
        bosses = wv.get("bosses") or []
        if not bosses:
            err("waves", "boss waves need a boss (pick one from the Enemy Maker list)")
        for b in bosses:
            if en and b not in en:
                err("waves", "boss '%s' is not in the Enemy Maker data (data\\enemies\\enemies.json)" % b)
        if wv.get("lose") == "down_if_broke" and cur == "points":
            err("waves", "'out of currency = down' with points: going broke on points is normal play", "WARN")
        if wv.get("lose") == "down_if_broke":
            err("waves", "needs an in-game test: going down is done with dodamage(health + 1000)", "WARN")
        if wv.get("no_box"):
            err("waves", "needs an in-game test: the box comes back with magicbox::hide_magicbox(0) after the wave",
                "WARN")
    pk = block(rs, "pick3")
    if on["pick3"] and len(pk.get("pool") or []) < 3:
        err("pick3", "pick 1 of 3 needs at least 3 upgrades in the pool")
    if on["pick3"] and on["waves"] and _int(pk.get("every")) and _int(wv.get("every")):
        both = [r for r in range(1, 61) if r >= pk["first"] and (r - pk["first"]) % pk["every"] == 0
                and r >= wv["first"] and (r - wv["first"]) % wv["every"] == 0]
        if both:
            err("pick3", "an offer and a boss wave start on the same round (%s): fine, just busy" %
                ", ".join(map(str, both[:4])), "WARN")
    mt = block(rs, "meta")
    if on["meta"]:
        if not mt.get("upgrades"):
            err("meta", "meta progression needs at least one upgrade")
        if not any((_int(mt.get(k)) or 0) for k in ("per_boss", "per_wave", "per_rounds")):
            err("meta", "no way to earn tokens (per boss / per wave / per N rounds are all 0)")
        if (_int(mt.get("every_rounds")) or 0) >= 1 and not (_int(mt.get("per_rounds")) or 0):
            err("meta", "every N rounds is set but gives 0 tokens", "WARN")
    card = rs.get("card") or {}
    P += MC.check_texts("%s/card" % rid, rs.get("name"), card.get("description"))
    P += MC.check_picture("%s/card" % rid, card.get("image") or "", MC.picture_files(MB.IMAGES))
    if card.get("template", "sat_zm_category_classic") not in MB.TEMPLATES:
        err("card", "template must be one of " + ", ".join(MB.TEMPLATES))
    for k in (card.get("rules") or {}):
        if k == MODE_DVAR:
            err("card", "%s is set by the rule set itself" % MODE_DVAR)
    if not any(p[0] == "ERROR" for p in P):   # numbers are numbers from here on
        P += MC.check_blocks(rs, {b: block(rs, b) for b in BLOCKS}, STATS, price)
    return P


def validate_all(d, enemies=None):
    ids = [r.get("id") for r in d.get("rulesets") or []]
    out = []
    for rs in d.get("rulesets") or []:
        out += validate_ruleset(rs, enemies, ids)
    return out


# ----------------------------------------------------------------------------------------------------- prices / preview
def price(base, curve, grow, lv):
    """the price of the NEXT level when the item is at level lv (same integer math as the GSC / Lua)"""
    base, grow, lv = int(base), int(grow), int(lv)
    if curve == "exp":
        v = base
        for _ in range(lv):
            v = int(v * (100 + grow) / 100)
        return v
    return base + grow * lv


zombies_in_round, zombie_hp = SIM.zombies_in_round, SIM.zombie_hp


def card_rules(rs, data=None):
    """every rule the card of this rule set really sets (plain base first)"""
    card = rs.get("card") or {}
    base = {}
    if card.get("plain", True):
        try:
            base = dict((MB.load_data() if data is None else data).get("plain_rules") or {})
        except (OSError, ValueError):
            base = {}
    base.update(card.get("rules") or {})
    return base


def preview(rs, rounds=30, gun_damage=100, headshot_share=30, headshot_mult=2.0, players=1, enemies=None, accuracy=100,
            meta_levels=None, data=None):
    """the match round by round (mode_sim.simulate), or hive by hive for Extinction"""
    if ext_on(rs):
        return ext_rows(ext_config(rs))
    return SIM.simulate({b: block(rs, b) for b in BLOCKS}, STATS, price, rounds, gun_damage, headshot_share, headshot_mult, players,
                        load_enemies() if enemies is None else enemies, card_rules(rs, data), accuracy, meta_levels)


def ext_rows(cfg):
    """Extinction, one row per hive, in the same keys as the round table"""
    out = []
    for r in EXT.preview(cfg):
        won = "teeth_payout" in r
        out.append({"round": r["hive"], "kills": 12 + r["hive"] * 4, "zombie_hp": 0, "earned": 0, "ammo_used": 0, "shop": 0, "start": 0,
                    "balance": r["cash"], "bought": "", "tokens": r.get("teeth_payout", 0), "wave": won, "broke": False, "down": False,
                    "won": won, "mult": r["score_mult"], "score": r["total_score"], "points": r["skill_points"], "cap": r["wallet_cap"],
                    "events": r["events"] + (" -> ESCAPED, %d Teeth" % r["teeth_payout"] if won else "")})
    return out


def preview_summary(rs, rows, label=None):
    """plain lines under the table"""
    if ext_on(rs):
        last = rows[-1]
        return ["Every relic: +20%% score and Teeth. Now x%.1f." % last["mult"],
                "If all %d hives fall and you escape: %d Teeth, score %d." % (len(rows), last["tokens"], last["score"]),
                "LOSE: everybody down, the drill lost, or the escape time runs out."]
    return SIM.summary(rows, label or block(rs, "economy").get("label") or "currency")


def preview_text(rows, label="currency"):
    out = ["round  kills  zHP     earned  ammo  shop   balance  tokens  events / bought"]
    for r in rows:
        out.append("%5d  %5d  %6d  %6d  %5d  %5d  %7d  %6d  %s" % (
            r["round"], r["kills"], r["zombie_hp"], r["earned"], r["ammo_used"], r["shop"], r["balance"],
            r["tokens"], " | ".join(x for x in (r["events"], r["bought"]) if x)))
    return "\n".join(out)


# ----------------------------------------------------------------------------------------------------- modes merge
def ext_rules(rs):
    """the dvars the card sets for Extinction (staged/extinction_mode_1225/CONTRACT.md, section 3)"""
    c = ext_config(rs)
    lo = c["loadout"]

    def no(ids, v):
        return ids.index(v) + 1 if v in ids else 0
    ids = {k: [i["id"] for i in v] for k, v in EXT.LOADOUT_SLOTS.items()}
    load = [no(EXT.CLASS_ORDER, lo["class"]), no(EXT.CLASS_ORDER, lo.get("class2")), no(ids["pistol"], lo["pistol"]), no(ids["ammo"], lo["ammo"]),
            no(ids["team_support"], lo["team_support"]), no(ids["strike_package"], lo["strike_package"]), no(ids["equalizer"], lo["equalizer"])]
    return {"bw_ext": "1", "bw_ext_diff": str(no([k for k, _ in EXT.DIFFICULTIES], c["difficulty"])), "bw_ext_chaos": b01(c["chaos_mode"]),
            "bw_ext_prof": str([k for k, _ in EXT.MAP_PROFILES].index(c["map_profile"])), "bw_ext_relics": str(EXT.relic_mask(c["relics"])),
            "bw_ext_load": "-".join(str(n) for n in load)}


def card_mode(data, rs, used_idx, used_base):
    """the Select Match mode a rule set adds (index / row block = the first free ones)"""
    card = rs.get("card") or {}
    idx = next((i for i in range(MB.INDEX_LO, MB.INDEX_HI + 1) if i not in used_idx), None)
    base = next((b for b in MB.ROW_BLOCKS if b not in used_base), None)
    rules = {"bw_game_mode": rs["id"]} if card.get("plain", True) else {}
    rules.update(card.get("rules") or {})
    rules[MODE_DVAR] = rs["id"]
    if ext_on(rs):
        rules.update(ext_rules(rs))
    return {"id": rs["id"], "name": rs["name"], "description": (card.get("description") or "").strip(),
            "image": card.get("image") or "", "template": card.get("template") or "sat_zm_category_classic",
            "plain": bool(card.get("plain", True)), "index": card.get("index") or idx,
            "row_base": card.get("row_base") or base, "rules": rules, "made_by": "ruleset", "ruleset": rs["id"]}


def merged_modes(data, rulesets, ship_only=False):
    """modes.json + one mode per rule set (ship_only: only the rule sets marked ship); the rule sets used"""
    d = copy.deepcopy(data)
    used = []
    cards = {m["id"]: m for m in d["modes"]}
    for rs in rulesets.get("rulesets") or []:
        if ship_only and not rs.get("ship"):
            continue
        used.append(rs)
        if rs["id"] in cards:
            # The saved card owns its title, slot and unrelated rules. Keep
            # its linked loadout in sync with the edited rule set on stage.
            rules = cards[rs["id"]].get("rules") or {}
            if rules.get(MODE_DVAR) == rs["id"]:
                for k in [k for k in rules if k == "bw_ext" or k.startswith("bw_ext_")]:
                    del rules[k]  # switched off or changed: nothing old stays on the card
                if ext_on(rs):
                    rules.update(ext_rules(rs))
            continue
        m = card_mode(d, rs, {x.get("index") for x in d["modes"]}, {x.get("row_base") for x in d["modes"]})
        d["modes"].append(m)
        cards[m["id"]] = m
    return d, used


# ----------------------------------------------------------------------------------------------------- GSC
GSC_USINGS = ["scripts\\common\\weapon", "scripts\\common\\callbacks",
              "scripts\\common\\ai\\aitypes\\shared\\zombie\\zombie_utils", "scripts\\mp\\zm\\zm_utility",
              "scripts\\mp\\zm\\spawners\\zone_spawner", "scripts\\mp\\mp_agent", "scripts\\mp\\currency",
              "scripts\\mp\\magicbox"]


def gsc_s(v):
    """a GSC string literal (the data is checked: no | or quotes in text fields)"""
    s = str(v).replace("\\", "/").replace('"', "'").replace("|", "/").replace("\n", " ")
    return '"' + s + '"'


def tok(v):
    """one field of a |-row: never empty (strtok drops empty fields)"""
    s = str(v if v is not None else "").replace("|", "/").replace('"', "'").strip()
    return s if s else "-"


def b01(v):
    return "1" if v else "0"


def boss_row(eid, enemies):
    e = enemies.get(eid) or {}
    h = e.get("health") or {}
    fb = enemies.get(e.get("fallback") or "") or {}
    return "|".join(tok(x) for x in (
        eid, e.get("name", eid), e.get("subclass") or "-", e.get("aitype") or "-", fb.get("subclass") or "-",
        fb.get("aitype") or "-", h.get("mode") or "stock", int(h.get("base", 150)), int(h.get("per_round", 0)),
        int(h.get("per_player_pct", 0)), int(h.get("max", 0)), int(h.get("pct", 100))))


def gsc_data_fn(rulesets, enemies=None):
    en = load_enemies() if enemies is None else enemies
    L = ["// GENERATED rule-set data (tools\\mode_blocks.py from data\\modes\\rulesets.json): edit the data, not this.",
         "bw_rs_data()", "{", "    level.bw_rs_stats = [];"]
    for k, st in STATS.items():
        if st["gsc"]:
            L.append("    level.bw_rs_stats[level.bw_rs_stats.size] = %s;" % gsc_s(k))
    for rs in rulesets:
        eco, shop, wv, pk, mt = (block(rs, b) for b in BLOCKS)
        cur = eco["currency"] if eco.get("on") else "points"
        kv = [("id", rs["id"]), ("name", rs["name"]), ("cur", cur),
              ("weapon", eco.get("weapon") or "spawn"), ("take_spawn", b01(eco.get("take_spawn"))),
              ("label", eco.get("label") or cur), ("start", eco.get("start", 0) if eco.get("on") else 0),
              ("kill", eco.get("per_kill", 0) if eco.get("on") else 0),
              ("kill_round", eco.get("per_kill_round", 0) if eco.get("on") else 0),
              ("head", eco.get("per_headshot", 0) if eco.get("on") else 0),
              ("round", eco.get("per_round", 0) if eco.get("on") else 0),
              ("round_grow", eco.get("round_grow", 0) if eco.get("on") else 0),
              ("boss_pay", eco.get("per_boss", 0) if eco.get("on") else 0),
              ("cap", eco.get("cap", 0) if eco.get("on") else 0),
              ("stock", eco.get("stock_points", "keep") if eco.get("on") else "keep"),
              ("hold", eco.get("points_hold", 0)), ("conv", eco.get("convert_per", 10)),
              ("shop", b01(shop.get("on"))),
              ("wave", b01(wv.get("on") and wv.get("bosses"))), ("wevery", wv.get("every", 5)),
              ("wfirst", wv.get("first", 5)), ("bcount", wv.get("boss_count", 1)), ("bgrow", wv.get("boss_grow", 0)),
              ("hpmult", wv.get("hp_pct", 100)), ("nopu", b01(wv.get("no_pickups"))),
              ("freeze", b01(wv.get("no_wall_buys"))), ("nobox", b01(wv.get("no_box"))),
              ("whold", b01(wv.get("hold_round"))), ("lose", wv.get("lose", "none")),
              ("wreward", wv.get("reward", 0)), ("wtext", wv.get("text") or "BOSS WAVE"),
              ("pick", b01(pk.get("on") and len(pk.get("pool") or []) >= 3)), ("pevery", pk.get("every", 5)),
              ("pfirst", pk.get("first", 3)), ("ptime", pk.get("timeout", 30)),
              ("meta", b01(mt.get("on") and mt.get("upgrades"))), ("m_boss", mt.get("per_boss", 0)),
              ("m_wave", mt.get("per_wave", 0)), ("m_every", mt.get("every_rounds", 0)),
              ("m_rounds", mt.get("per_rounds", 0)), ("m_reset", b01(mt.get("reset_allowed")))]
        L += ["    if (level.bw_rs_id == %s)" % gsc_s(rs["id"]), "    {"]
        for k, v in kv:
            L.append("        bw_rs_kv(%s, %s);" % (gsc_s(k), gsc_s(v)))
        if shop.get("on"):
            for it in shop.get("items") or []:
                if STATS.get(it.get("stat"), {}).get("gsc"):
                    L.append("        level.bw_rs_it[level.bw_rs_it.size] = %s;" % gsc_s("|".join(tok(x) for x in (
                        it["id"], it["name"], it["stat"], it["step"], it["max"], it["price"], it.get("curve", "linear"),
                        it.get("grow", 0)))))
        if pk.get("on"):
            for it in pk.get("pool") or []:
                if STATS.get(it.get("stat"), {}).get("gsc"):
                    L.append("        level.bw_rs_pl[level.bw_rs_pl.size] = %s;" % gsc_s("|".join(tok(x) for x in (
                        it["id"], it["name"], it["stat"], it["value"], it.get("weight", 100)))))
        if mt.get("on"):
            for it in mt.get("upgrades") or []:
                if STATS.get(it.get("stat"), {}).get("gsc"):
                    L.append("        level.bw_rs_mt[level.bw_rs_mt.size] = %s;" % gsc_s("|".join(tok(x) for x in (
                        it["id"], it["name"], it["stat"], it["step"], it["max"], it["price"], it.get("grow", 0)))))
        if wv.get("on"):
            for b in wv.get("bosses") or []:
                L.append("        level.bw_rs_bs[level.bw_rs_bs.size] = %s;" % gsc_s(boss_row(b, en)))
        L.append("    }")
    L += ["}", ""]
    return "\n".join(L)


# The runtime. Kronos rules: no literal 0 (level.bw_rs_z), every value on level / entity fields (locals do not
# survive a wait or a call), loop counters on fields with one name per function, no calls into our other files
# (level.bw_pq_add is a function pointer the perks script leaves on level: the sanctioned route).
GSC_RUNTIME = r'''
// ===================================================================================================== RULE SETS
// Mode Maker BUILDING BLOCKS runtime (tools\mode_blocks.py, data\modes\rulesets.json). OFF unless dvar bw_rs_mode
// names a rule set (its Select Match card or the Mode Maker test switch sets it). Blocks: ECONOMY (points | ammo of
// the starting weapon | counter, rewards, stock payout off / convert), SHOP (F7 MODE SHOP tab, bw_rs_cmd), BOSS WAVES
// (Enemy Maker bosses, rules during the wave, lose = out of currency -> down), PICK 1 OF 3, META (Kronos store
// kronos\blackwing_rs_<id>\meta.json). Out: bw_rs_gsc, bw_rs_dbg, bw_rs_cash, bw_rs_lv, bw_rs_hud, bw_rs_pick,
// bw_rs_meta, bw_rs_msg.

autoexec bw_rs_init()
{
    level thread bw_rs_main();
}

bw_rs_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.5;
    if (!utility::iszm())
    {
        return;
    }
    level.bw_rs_z = int("0");
    setdvar("bw_rs_gsc", "loaded");
    level.bw_rs_id = getdvar("bw_rs_mode");
    if (!isdefined(level.bw_rs_id) || level.bw_rs_id == "" || level.bw_rs_id == "0")
    {
        bw_rs_dbg("no rule-set mode (bw_rs_mode is empty)");
        return;
    }
    level.bw_rs_c = [];
    level.bw_rs_it = [];
    level.bw_rs_pl = [];
    level.bw_rs_mt = [];
    level.bw_rs_bs = [];
    bw_rs_data();
    if (!isdefined(level.bw_rs_c["id"]))
    {
        bw_rs_dbg("unknown rule set " + level.bw_rs_id);
        return;
    }
    bw_rs_parse();
    level.bw_rs_rn = level.bw_rs_z;
    level.bw_rs_wave = level.bw_rs_z;
    level.bw_rs_wave_no = level.bw_rs_z;
    level.bw_rs_offer_on = level.bw_rs_z;
    level.bw_rs_offer_seq = level.bw_rs_z;
    level.bw_rs_msg_seq = level.bw_rs_z;
    level.bw_rs_pub = level.bw_rs_z;
    level.bw_rs_last_hud = "";
    level.bw_rs_wb = [];
    setdvar("bw_rs_pick", "");
    setdvar("bw_rs_lv", "");
    setdvar("bw_rs_cash", "-");
    // a command left over from an earlier match is not run again
    level.bw_rs_last_cmd = getdvar("bw_rs_cmd");
    if (!isdefined(level.bw_rs_last_cmd))
    {
        level.bw_rs_last_cmd = "";
    }
    bw_rs_meta_load();
    level callback::add("on_zombie_ai_killed", &bw_rs_on_killed);
    level callback::add(#"on_ai_killed", &bw_rs_on_killed);
    level zombie_utils::register_zombie_agent_damage_callback(&bw_rs_on_damage);
    level.bw_rs_prev_ce = level.var_83fdd8a41f82d910;
    level.var_83fdd8a41f82d910 = &bw_rs_round_can_end;
    level thread bw_rs_pu_watch();
    level thread bw_rs_cmd_loop();
    level thread bw_rs_tick();
    bw_rs_dbg("rule set " + level.bw_rs_id + " on: " + level.bw_rs_it_n + " shop items, " + level.bw_rs_pl_n + " pool, " + level.bw_rs_mt_n + " meta, " + level.bw_rs_bs_n + " bosses, currency " + level.bw_rs_c["cur"]);
}

bw_rs_dbg(s)
{
    setdvar("bw_rs_dbg", s);
}

bw_rs_kv(k, v)
{
    level.bw_rs_c[k] = v;
}

bw_rs_n(k)
{
    if (!isdefined(level.bw_rs_c[k]) || level.bw_rs_c[k] == "" || level.bw_rs_c[k] == "-")
    {
        return level.bw_rs_z;
    }
    return int(level.bw_rs_c[k]);
}

bw_rs_parse()
{
    level.bw_rs_it_id = [];
    level.bw_rs_it_nm = [];
    level.bw_rs_it_st = [];
    level.bw_rs_it_sp = [];
    level.bw_rs_it_mx = [];
    level.bw_rs_it_pr = [];
    level.bw_rs_it_cv = [];
    level.bw_rs_it_gr = [];
    for (level.bw_rs_pi = level.bw_rs_z; level.bw_rs_pi < level.bw_rs_it.size; level.bw_rs_pi++)
    {
        level.bw_rs_pp = strtok(level.bw_rs_it[level.bw_rs_pi], "|");
        level.bw_rs_it_id[level.bw_rs_pi] = level.bw_rs_pp[level.bw_rs_z];
        level.bw_rs_it_nm[level.bw_rs_pi] = level.bw_rs_pp[1];
        level.bw_rs_it_st[level.bw_rs_pi] = level.bw_rs_pp[2];
        level.bw_rs_it_sp[level.bw_rs_pi] = int(level.bw_rs_pp[3]);
        level.bw_rs_it_mx[level.bw_rs_pi] = int(level.bw_rs_pp[4]);
        level.bw_rs_it_pr[level.bw_rs_pi] = int(level.bw_rs_pp[5]);
        level.bw_rs_it_cv[level.bw_rs_pi] = level.bw_rs_pp[6];
        level.bw_rs_it_gr[level.bw_rs_pi] = int(level.bw_rs_pp[7]);
    }
    level.bw_rs_it_n = level.bw_rs_it.size;
    level.bw_rs_pl_id = [];
    level.bw_rs_pl_nm = [];
    level.bw_rs_pl_st = [];
    level.bw_rs_pl_v = [];
    level.bw_rs_pl_w = [];
    level.bw_rs_pl_wsum = level.bw_rs_z;
    for (level.bw_rs_pi = level.bw_rs_z; level.bw_rs_pi < level.bw_rs_pl.size; level.bw_rs_pi++)
    {
        level.bw_rs_pp = strtok(level.bw_rs_pl[level.bw_rs_pi], "|");
        level.bw_rs_pl_id[level.bw_rs_pi] = level.bw_rs_pp[level.bw_rs_z];
        level.bw_rs_pl_nm[level.bw_rs_pi] = level.bw_rs_pp[1];
        level.bw_rs_pl_st[level.bw_rs_pi] = level.bw_rs_pp[2];
        level.bw_rs_pl_v[level.bw_rs_pi] = int(level.bw_rs_pp[3]);
        level.bw_rs_pl_w[level.bw_rs_pi] = int(level.bw_rs_pp[4]);
        level.bw_rs_pl_wsum = level.bw_rs_pl_wsum + level.bw_rs_pl_w[level.bw_rs_pi];
    }
    level.bw_rs_pl_n = level.bw_rs_pl.size;
    level.bw_rs_mt_id = [];
    level.bw_rs_mt_nm = [];
    level.bw_rs_mt_st = [];
    level.bw_rs_mt_sp = [];
    level.bw_rs_mt_mx = [];
    level.bw_rs_mt_pr = [];
    level.bw_rs_mt_gr = [];
    level.bw_rs_mt_lv = [];
    for (level.bw_rs_pi = level.bw_rs_z; level.bw_rs_pi < level.bw_rs_mt.size; level.bw_rs_pi++)
    {
        level.bw_rs_pp = strtok(level.bw_rs_mt[level.bw_rs_pi], "|");
        level.bw_rs_mt_id[level.bw_rs_pi] = level.bw_rs_pp[level.bw_rs_z];
        level.bw_rs_mt_nm[level.bw_rs_pi] = level.bw_rs_pp[1];
        level.bw_rs_mt_st[level.bw_rs_pi] = level.bw_rs_pp[2];
        level.bw_rs_mt_sp[level.bw_rs_pi] = int(level.bw_rs_pp[3]);
        level.bw_rs_mt_mx[level.bw_rs_pi] = int(level.bw_rs_pp[4]);
        level.bw_rs_mt_pr[level.bw_rs_pi] = int(level.bw_rs_pp[5]);
        level.bw_rs_mt_gr[level.bw_rs_pi] = int(level.bw_rs_pp[6]);
        level.bw_rs_mt_lv[level.bw_rs_pi] = level.bw_rs_z;
    }
    level.bw_rs_mt_n = level.bw_rs_mt.size;
    level.bw_rs_bs_nm = [];
    level.bw_rs_bs_sub = [];
    level.bw_rs_bs_ait = [];
    level.bw_rs_bs_fsub = [];
    level.bw_rs_bs_fait = [];
    level.bw_rs_bs_hm = [];
    level.bw_rs_bs_hb = [];
    level.bw_rs_bs_hr = [];
    level.bw_rs_bs_hpl = [];
    level.bw_rs_bs_hmax = [];
    level.bw_rs_bs_hpct = [];
    for (level.bw_rs_pi = level.bw_rs_z; level.bw_rs_pi < level.bw_rs_bs.size; level.bw_rs_pi++)
    {
        level.bw_rs_pp = strtok(level.bw_rs_bs[level.bw_rs_pi], "|");
        level.bw_rs_bs_nm[level.bw_rs_pi] = level.bw_rs_pp[1];
        level.bw_rs_bs_sub[level.bw_rs_pi] = level.bw_rs_pp[2];
        level.bw_rs_bs_ait[level.bw_rs_pi] = level.bw_rs_pp[3];
        level.bw_rs_bs_fsub[level.bw_rs_pi] = level.bw_rs_pp[4];
        level.bw_rs_bs_fait[level.bw_rs_pi] = level.bw_rs_pp[5];
        level.bw_rs_bs_hm[level.bw_rs_pi] = level.bw_rs_pp[6];
        level.bw_rs_bs_hb[level.bw_rs_pi] = int(level.bw_rs_pp[7]);
        level.bw_rs_bs_hr[level.bw_rs_pi] = int(level.bw_rs_pp[8]);
        level.bw_rs_bs_hpl[level.bw_rs_pi] = int(level.bw_rs_pp[9]);
        level.bw_rs_bs_hmax[level.bw_rs_pi] = int(level.bw_rs_pp[10]);
        level.bw_rs_bs_hpct[level.bw_rs_pi] = int(level.bw_rs_pp[11]);
    }
    level.bw_rs_bs_n = level.bw_rs_bs.size;
}

// the price of the next level (same integer math as tools\mode_blocks.py price())
bw_rs_price(base, curve, grow, lv)
{
    level.bw_rs_prb = base;
    level.bw_rs_prc = curve;
    level.bw_rs_prg = grow;
    level.bw_rs_prl = lv;
    if (level.bw_rs_prc == "exp")
    {
        level.bw_rs_prv = level.bw_rs_prb;
        for (level.bw_rs_prk = level.bw_rs_z; level.bw_rs_prk < level.bw_rs_prl; level.bw_rs_prk++)
        {
            level.bw_rs_prv = int(level.bw_rs_prv * (100 + level.bw_rs_prg) / 100);
        }
        return level.bw_rs_prv;
    }
    return level.bw_rs_prb + level.bw_rs_prg * level.bw_rs_prl;
}

bw_rs_say(txt)
{
    level.bw_rs_sayt = txt;
    level.bw_rs_msg_seq = level.bw_rs_msg_seq + 1;
    setdvar("bw_rs_msg", "" + level.bw_rs_msg_seq + "|" + level.bw_rs_sayt);
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_rs_si = level.bw_rs_z; level.bw_rs_si < level.players.size; level.bw_rs_si++)
    {
        if (isdefined(level.players[level.bw_rs_si]) && isplayer(level.players[level.bw_rs_si]))
        {
            level.players[level.bw_rs_si] iprintlnbold(level.bw_rs_sayt);
        }
    }
}

// the first real (not bot) player: the F7 menu's owner
bw_rs_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_rs_hi = level.bw_rs_z; level.bw_rs_hi < level.players.size; level.bw_rs_hi++)
    {
        level.bw_rs_hp = level.players[level.bw_rs_hi];
        if (isdefined(level.bw_rs_hp) && isplayer(level.bw_rs_hp) && !isbot(level.bw_rs_hp) && !isdefined(level.bw_rs_hp.bw_is_bot))
        {
            return level.bw_rs_hp;
        }
    }
    return undefined;
}

// ---------------------------------------------------------------- players (self = player)
bw_rs_player_setup()
{
    self endon(#"disconnect");
    self.bw_rs_on = 1;
    self.bw_rs_lv = [];
    for (self.bw_rs_ui = level.bw_rs_z; self.bw_rs_ui < level.bw_rs_it_n; self.bw_rs_ui++)
    {
        self.bw_rs_lv[self.bw_rs_ui] = level.bw_rs_z;
    }
    self.bw_rs_pk = [];
    for (self.bw_rs_ui = level.bw_rs_z; self.bw_rs_ui < level.bw_rs_pl_n; self.bw_rs_ui++)
    {
        self.bw_rs_pk[self.bw_rs_ui] = level.bw_rs_z;
    }
    self.bw_rs_t = [];
    self.bw_rs_cash = level.bw_rs_z;
    self.bw_rs_stash = level.bw_rs_z;
    self.bw_rs_acc = level.bw_rs_z;
    self.bw_rs_mh = level.bw_rs_z;
    self bw_rs_recalc();
    if (level.bw_rs_c["cur"] == "ammo")
    {
        self bw_rs_get_weapon();
    }
    self.bw_rs_start = bw_rs_n("start") + self.bw_rs_t["start_bonus"];
    if (level.bw_rs_c["cur"] == "ammo")
    {
        self bw_rs_set_ammo(self.bw_rs_start);
    }
    else if (level.bw_rs_c["cur"] == "counter")
    {
        self.bw_rs_cash = self.bw_rs_start;
    }
    else if (self.bw_rs_start >= 1)
    {
        self currency::add_currency_amount(#"essence", self.bw_rs_start, #"bw_pm_bonus");
    }
    self.bw_rs_ready = 1;
    self iprintlnbold("^3" + level.bw_rs_c["name"] + "^7: " + self.bw_rs_start + " " + level.bw_rs_c["label"] + " - F7 > MODE SHOP");
}

bw_rs_get_weapon()
{
    if (level.bw_rs_c["weapon"] != "spawn")
    {
        self.bw_rs_bw = weapon::buildweapon(level.bw_rs_c["weapon"], getweapondefaultattachments(level.bw_rs_c["weapon"]));
        if (isdefined(self.bw_rs_bw) && !isnullweapon(self.bw_rs_bw))
        {
            self.bw_rs_wl = [];
            self.bw_rs_wl[self.bw_rs_wl.size] = self.bw_rs_bw;
            self loadweaponsforplayer(self.bw_rs_wl, 1);
            for (self.bw_rs_try = level.bw_rs_z; self.bw_rs_try < 30; self.bw_rs_try++)
            {
                if (self hasloadedviewweapons(self.bw_rs_wl))
                {
                    break;
                }
                wait 0.1;
            }
            self.bw_rs_old = self getcurrentweapon();
            if (level.bw_rs_c["take_spawn"] == "1" && isdefined(self.bw_rs_old) && !isnullweapon(self.bw_rs_old) && self.bw_rs_old != self.bw_rs_bw
                && isdefined(self.bw_rs_old.basename) && !issubstr(self.bw_rs_old.basename, "_me_"))
            {
                self takeweapon(self.bw_rs_old);
                wait 0.1;
            }
            self.bw_rs_gz = level.bw_rs_z;
            self giveweapon(self.bw_rs_bw, undefined, self.bw_rs_gz, -1, self.bw_rs_gz);
            self switchtoweapon(self.bw_rs_bw);
            self.bw_rs_w = self.bw_rs_bw;
            return;
        }
        bw_rs_dbg("could not build " + level.bw_rs_c["weapon"] + ": the spawn weapon is the currency");
    }
    for (self.bw_rs_try = level.bw_rs_z; self.bw_rs_try < 50; self.bw_rs_try++)
    {
        self.bw_rs_cw = self getcurrentweapon();
        if (isdefined(self.bw_rs_cw) && !isnullweapon(self.bw_rs_cw))
        {
            break;
        }
        wait 0.1;
    }
    self.bw_rs_w = self.bw_rs_cw;
}

// the currency gun is still held (after Pack-a-Punch / a swap the held gun becomes the currency gun)
bw_rs_ammo_ok()
{
    if (isdefined(self.bw_rs_w) && self hasweapon(self.bw_rs_w))
    {
        return 1;
    }
    self.bw_rs_cw2 = self getcurrentweapon();
    if (isdefined(self.bw_rs_cw2) && !isnullweapon(self.bw_rs_cw2) && isdefined(self.bw_rs_cw2.basename) && !issubstr(self.bw_rs_cw2.basename, "_me_"))
    {
        self.bw_rs_w = self.bw_rs_cw2;
        return 1;
    }
    return level.bw_rs_z;
}

bw_rs_set_ammo(total)
{
    self.bw_rs_sa = total;
    if (!(self bw_rs_ammo_ok()))
    {
        return;
    }
    self.bw_rs_sa_cs = weaponclipsize(self.bw_rs_w);
    if (!isdefined(self.bw_rs_sa_cs) || self.bw_rs_sa_cs > self.bw_rs_sa)
    {
        self.bw_rs_sa_cs = self.bw_rs_sa;
    }
    self setweaponammoclip(self.bw_rs_w, self.bw_rs_sa_cs);
    self setweaponammostock(self.bw_rs_w, self.bw_rs_sa - self.bw_rs_sa_cs);
}

bw_rs_get()
{
    if (level.bw_rs_c["cur"] == "ammo")
    {
        if (!(self bw_rs_ammo_ok()))
        {
            return level.bw_rs_z;
        }
        self.bw_rs_gc = self getweaponammoclip(self.bw_rs_w);
        self.bw_rs_gs = self getweaponammostock(self.bw_rs_w);
        if (!isdefined(self.bw_rs_gc))
        {
            self.bw_rs_gc = level.bw_rs_z;
        }
        if (!isdefined(self.bw_rs_gs))
        {
            self.bw_rs_gs = level.bw_rs_z;
        }
        return self.bw_rs_gc + self.bw_rs_gs;
    }
    if (level.bw_rs_c["cur"] == "counter")
    {
        return self.bw_rs_cash;
    }
    self.bw_rs_gp = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_rs_gp))
    {
        return level.bw_rs_z;
    }
    return self.bw_rs_gp;
}

bw_rs_cap()
{
    if (bw_rs_n("cap") < 1)
    {
        return level.bw_rs_z;
    }
    return bw_rs_n("cap") + self.bw_rs_t["currency_cap"];
}

bw_rs_add(n)
{
    self.bw_rs_an = n;
    if (!isdefined(self.bw_rs_an) || self.bw_rs_an < 1)
    {
        return;
    }
    self.bw_rs_acap = self bw_rs_cap();
    if (self.bw_rs_acap >= 1 && level.bw_rs_c["cur"] != "points")
    {
        self.bw_rs_ahave = self bw_rs_get();
        if (self.bw_rs_ahave + self.bw_rs_an > self.bw_rs_acap)
        {
            self.bw_rs_an = self.bw_rs_acap - self.bw_rs_ahave;
        }
        if (self.bw_rs_an < 1)
        {
            return;
        }
    }
    if (level.bw_rs_c["cur"] == "ammo")
    {
        if (self bw_rs_ammo_ok())
        {
            self.bw_rs_as = self getweaponammostock(self.bw_rs_w);
            if (!isdefined(self.bw_rs_as))
            {
                self.bw_rs_as = level.bw_rs_z;
            }
            self setweaponammostock(self.bw_rs_w, self.bw_rs_as + self.bw_rs_an);
        }
        return;
    }
    if (level.bw_rs_c["cur"] == "counter")
    {
        self.bw_rs_cash = self.bw_rs_cash + self.bw_rs_an;
        return;
    }
    self currency::add_currency_amount(#"essence", self.bw_rs_an, #"bw_pm_bonus");
}

// 1 = paid, 0 = not enough
bw_rs_take(n)
{
    self.bw_rs_tn = n;
    if (!isdefined(self.bw_rs_tn) || self.bw_rs_tn < 1)
    {
        return 1;
    }
    if (self bw_rs_get() < self.bw_rs_tn)
    {
        return level.bw_rs_z;
    }
    if (level.bw_rs_c["cur"] == "ammo")
    {
        self.bw_rs_ts = self getweaponammostock(self.bw_rs_w);
        if (!isdefined(self.bw_rs_ts))
        {
            self.bw_rs_ts = level.bw_rs_z;
        }
        if (self.bw_rs_ts >= self.bw_rs_tn)
        {
            self setweaponammostock(self.bw_rs_w, self.bw_rs_ts - self.bw_rs_tn);
            return 1;
        }
        self setweaponammostock(self.bw_rs_w, level.bw_rs_z);
        self.bw_rs_tc = self getweaponammoclip(self.bw_rs_w);
        self setweaponammoclip(self.bw_rs_w, self.bw_rs_tc - (self.bw_rs_tn - self.bw_rs_ts));
        return 1;
    }
    if (level.bw_rs_c["cur"] == "counter")
    {
        self.bw_rs_cash = self.bw_rs_cash - self.bw_rs_tn;
        return 1;
    }
    self currency::sub_currency_amount(#"essence", self.bw_rs_tn);
    return 1;
}

// stat totals: shop levels x step + picks x value + meta levels x step
bw_rs_recalc()
{
    for (self.bw_rs_ri = level.bw_rs_z; self.bw_rs_ri < level.bw_rs_stats.size; self.bw_rs_ri++)
    {
        self.bw_rs_t[level.bw_rs_stats[self.bw_rs_ri]] = level.bw_rs_z;
    }
    for (self.bw_rs_ri = level.bw_rs_z; self.bw_rs_ri < level.bw_rs_it_n; self.bw_rs_ri++)
    {
        if (isdefined(self.bw_rs_t[level.bw_rs_it_st[self.bw_rs_ri]]) && self.bw_rs_lv[self.bw_rs_ri] >= 1)
        {
            self.bw_rs_t[level.bw_rs_it_st[self.bw_rs_ri]] = self.bw_rs_t[level.bw_rs_it_st[self.bw_rs_ri]] + level.bw_rs_it_sp[self.bw_rs_ri] * self.bw_rs_lv[self.bw_rs_ri];
        }
    }
    for (self.bw_rs_ri = level.bw_rs_z; self.bw_rs_ri < level.bw_rs_pl_n; self.bw_rs_ri++)
    {
        if (isdefined(self.bw_rs_t[level.bw_rs_pl_st[self.bw_rs_ri]]) && self.bw_rs_pk[self.bw_rs_ri] >= 1)
        {
            self.bw_rs_t[level.bw_rs_pl_st[self.bw_rs_ri]] = self.bw_rs_t[level.bw_rs_pl_st[self.bw_rs_ri]] + level.bw_rs_pl_v[self.bw_rs_ri] * self.bw_rs_pk[self.bw_rs_ri];
        }
    }
    for (self.bw_rs_ri = level.bw_rs_z; self.bw_rs_ri < level.bw_rs_mt_n; self.bw_rs_ri++)
    {
        if (isdefined(self.bw_rs_t[level.bw_rs_mt_st[self.bw_rs_ri]]) && level.bw_rs_mt_lv[self.bw_rs_ri] >= 1)
        {
            self.bw_rs_t[level.bw_rs_mt_st[self.bw_rs_ri]] = self.bw_rs_t[level.bw_rs_mt_st[self.bw_rs_ri]] + level.bw_rs_mt_sp[self.bw_rs_ri] * level.bw_rs_mt_lv[self.bw_rs_ri];
        }
    }
}

bw_rs_recalc_all()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_rs_rai = level.bw_rs_z; level.bw_rs_rai < level.players.size; level.bw_rs_rai++)
    {
        if (isdefined(level.players[level.bw_rs_rai]) && isdefined(level.players[level.bw_rs_rai].bw_rs_ready))
        {
            level.players[level.bw_rs_rai] bw_rs_recalc();
        }
    }
}

bw_rs_apply_stats()
{
    if (isdefined(self.maxhealth) && self.bw_rs_t["max_health"] != self.bw_rs_mh)
    {
        self.bw_rs_mhd = self.bw_rs_t["max_health"] - self.bw_rs_mh;
        self.bw_rs_mh = self.bw_rs_t["max_health"];
        self.maxhealth = self.maxhealth + self.bw_rs_mhd;
        if (self.bw_rs_mhd >= 1)
        {
            self.health = self.health + self.bw_rs_mhd;
        }
        if (self.health > self.maxhealth)
        {
            self.health = self.maxhealth;
        }
    }
    if (self.bw_rs_t["reload_perk"] >= 1 && !isdefined(self.bw_rs_rl) && isdefined(level.bw_pq_add))
    {
        self.bw_rs_rl = 1;
        self [[ level.bw_pq_add ]]("specialty_speedcola", "stock", "mode shop");
    }
}

bw_rs_player_tick()
{
    // ECONOMY: stock points payout off / converted (and frozen during a boss wave)
    self.bw_rs_frz = (level.bw_rs_wave >= 1 && level.bw_rs_c["freeze"] == "1");
    if (self.bw_rs_frz || (level.bw_rs_c["cur"] != "points" && level.bw_rs_c["stock"] != "keep"))
    {
        self.bw_rs_pp = self currency::get_currency_amount(#"essence");
        self.bw_rs_hold = bw_rs_n("hold");
        if (self.bw_rs_frz)
        {
            self.bw_rs_hold = level.bw_rs_z;
        }
        if (isdefined(self.bw_rs_pp) && self.bw_rs_pp > self.bw_rs_hold)
        {
            self.bw_rs_extra = self.bw_rs_pp - self.bw_rs_hold;
            self currency::sub_currency_amount(#"essence", self.bw_rs_extra);
            if (self.bw_rs_frz && (level.bw_rs_c["cur"] == "points" || level.bw_rs_c["stock"] == "keep"))
            {
                self.bw_rs_stash = self.bw_rs_stash + self.bw_rs_extra;
            }
            else if (level.bw_rs_c["stock"] == "convert" && bw_rs_n("conv") >= 1)
            {
                self.bw_rs_acc = self.bw_rs_acc + self.bw_rs_extra;
                self.bw_rs_cv = int(self.bw_rs_acc / bw_rs_n("conv"));
                if (self.bw_rs_cv >= 1)
                {
                    self.bw_rs_acc = self.bw_rs_acc - self.bw_rs_cv * bw_rs_n("conv");
                    self bw_rs_add(self.bw_rs_cv);
                }
            }
        }
    }
    self bw_rs_apply_stats();
    // BOSS WAVE lose rule: out of currency = down (1.5 s grace: a kill can still pay)
    if (level.bw_rs_wave >= 1 && level.bw_rs_c["lose"] == "down_if_broke" && isalive(self) && !istrue(self.inlaststand))
    {
        if (self bw_rs_get() < 1)
        {
            if (!isdefined(self.bw_rs_broke_t))
            {
                self.bw_rs_broke_t = gettime();
            }
            else if (gettime() - self.bw_rs_broke_t > 1500)
            {
                self.bw_rs_broke_t = undefined;
                self iprintlnbold("^1OUT OF " + level.bw_rs_c["label"] + "^7 - you go down!");
                self dodamage(self.health + 1000, self.origin);
            }
        }
        else
        {
            self.bw_rs_broke_t = undefined;
        }
    }
}

// ---------------------------------------------------------------- kills (self = the AI) and damage (self = zombie)
bw_rs_on_killed(params)
{
    if (!isdefined(self) || isdefined(self.bw_rs_paid) || !isdefined(params))
    {
        return;
    }
    self.bw_rs_paid = 1;
    level.bw_rs_kp = params;
    level.bw_rs_kc = undefined;
    level.bw_rs_ka = level.bw_rs_kp.eattacker;
    if (isdefined(level.bw_rs_ka))
    {
        if (isplayer(level.bw_rs_ka))
        {
            level.bw_rs_kc = level.bw_rs_ka;
        }
        else if (isdefined(level.bw_rs_ka.owner) && isplayer(level.bw_rs_ka.owner))
        {
            level.bw_rs_kc = level.bw_rs_ka.owner;
        }
    }
    if (!isdefined(level.bw_rs_kc))
    {
        level.bw_rs_ka = level.bw_rs_kp.einflictor;
        if (isdefined(level.bw_rs_ka) && isplayer(level.bw_rs_ka))
        {
            level.bw_rs_kc = level.bw_rs_ka;
        }
    }
    level.bw_rs_khs = level.bw_rs_z;
    if (isdefined(level.bw_rs_kp.shitloc) && (level.bw_rs_kp.shitloc == "head" || level.bw_rs_kp.shitloc == "helmet" || level.bw_rs_kp.shitloc == "neck"))
    {
        level.bw_rs_khs = 1;
    }
    level.bw_rs_kboss = level.bw_rs_z;
    if (isdefined(self.bw_rs_boss))
    {
        level.bw_rs_kboss = 1;
        if (level.bw_rs_c["meta"] == "1" && bw_rs_n("m_boss") >= 1)
        {
            bw_rs_meta_earn(bw_rs_n("m_boss"), "boss down");
        }
    }
    if (isdefined(level.bw_rs_kc) && isdefined(level.bw_rs_kc.bw_rs_ready))
    {
        level.bw_rs_kc bw_rs_pay_kill();
    }
}

bw_rs_pay_kill()
{
    self.bw_rs_kpay = bw_rs_n("kill") + bw_rs_n("kill_round") * level.bw_rs_rn + self.bw_rs_t["kill_bonus"];
    if (level.bw_rs_khs >= 1)
    {
        self.bw_rs_kpay = self.bw_rs_kpay + bw_rs_n("head");
    }
    if (level.bw_rs_kboss >= 1)
    {
        self.bw_rs_kpay = self.bw_rs_kpay + bw_rs_n("boss_pay");
    }
    self bw_rs_add(self.bw_rs_kpay);
    if (self.bw_rs_t["mag_topup"] >= 1)
    {
        self.bw_rs_mw = self getcurrentweapon();
        if (isdefined(self.bw_rs_mw) && !isnullweapon(self.bw_rs_mw))
        {
            self.bw_rs_mc = self getweaponammoclip(self.bw_rs_mw);
            self.bw_rs_ms = weaponclipsize(self.bw_rs_mw);
            if (isdefined(self.bw_rs_mc) && isdefined(self.bw_rs_ms) && self.bw_rs_mc < self.bw_rs_ms)
            {
                self.bw_rs_mc = self.bw_rs_mc + self.bw_rs_t["mag_topup"];
                if (self.bw_rs_mc > self.bw_rs_ms)
                {
                    self.bw_rs_mc = self.bw_rs_ms;
                }
                self setweaponammoclip(self.bw_rs_mw, self.bw_rs_mc);
            }
        }
    }
}

// -1 = damage left alone, else the damage to deal (cursed_reimagined convention, as zm_blackwing_rules)
bw_rs_on_damage(ds)
{
    self.bw_rs_ds = ds;
    if (!isdefined(self.bw_rs_ds) || !isdefined(self.bw_rs_ds.idamage) || !isdefined(self.bw_rs_ds.eattacker) || !isplayer(self.bw_rs_ds.eattacker))
    {
        return -1;
    }
    self.bw_rs_dp = self.bw_rs_ds.eattacker;
    if (!isdefined(self.bw_rs_dp.bw_rs_ready))
    {
        return -1;
    }
    self.bw_rs_pct = 100 + self.bw_rs_dp.bw_rs_t["damage_pct"];
    if (isdefined(self.bw_rs_boss))
    {
        self.bw_rs_pct = self.bw_rs_pct + self.bw_rs_dp.bw_rs_t["boss_damage_pct"];
    }
    if (self.bw_rs_dp.bw_rs_t["headshot_pct"] >= 1 && isdefined(self.bw_rs_ds.shitloc)
        && (self.bw_rs_ds.shitloc == "head" || self.bw_rs_ds.shitloc == "helmet" || self.bw_rs_ds.shitloc == "neck"))
    {
        self.bw_rs_pct = self.bw_rs_pct + self.bw_rs_dp.bw_rs_t["headshot_pct"];
    }
    if (self.bw_rs_pct == 100)
    {
        return -1;
    }
    self.bw_rs_out = int(self.bw_rs_ds.idamage * self.bw_rs_pct / 100);
    if (self.bw_rs_out < 1)
    {
        self.bw_rs_out = 1;
    }
    return self.bw_rs_out;
}

// ---------------------------------------------------------------- rounds, boss waves, pick 1 of 3
bw_rs_tick()
{
    level endon(#"game_ended");
    for (;;)
    {
        wait 0.25;
        level.bw_rs_now = zm_utility::get_round_number();
        if (isdefined(level.bw_rs_now) && level.bw_rs_now >= 1 && level.bw_rs_now != level.bw_rs_rn)
        {
            level.bw_rs_rn = level.bw_rs_now;
            bw_rs_new_round();
        }
        if (isdefined(level.players))
        {
            for (level.bw_rs_ti = level.bw_rs_z; level.bw_rs_ti < level.players.size; level.bw_rs_ti++)
            {
                level.bw_rs_tp = level.players[level.bw_rs_ti];
                if (!isdefined(level.bw_rs_tp) || !isplayer(level.bw_rs_tp))
                {
                    continue;
                }
                if (!isdefined(level.bw_rs_tp.bw_rs_on))
                {
                    if (isalive(level.bw_rs_tp))
                    {
                        level.bw_rs_tp thread bw_rs_player_setup();
                    }
                    continue;
                }
                if (isdefined(level.bw_rs_tp.bw_rs_ready))
                {
                    level.bw_rs_tp bw_rs_player_tick();
                }
            }
        }
        if (level.bw_rs_wave >= 1)
        {
            bw_rs_wave_tick();
        }
        if (level.bw_rs_offer_on >= 1 && gettime() > level.bw_rs_offer_until)
        {
            bw_rs_pick_apply(randomint(level.bw_rs_offer.size) + 1);
        }
        level.bw_rs_pub = level.bw_rs_pub + 1;
        if (level.bw_rs_pub % 2 < 1)
        {
            bw_rs_publish();
        }
    }
}

bw_rs_pay_all(n)
{
    level.bw_rs_pan = n;
    if (!isdefined(level.players) || level.bw_rs_pan < 1)
    {
        return;
    }
    for (level.bw_rs_pai = level.bw_rs_z; level.bw_rs_pai < level.players.size; level.bw_rs_pai++)
    {
        if (isdefined(level.players[level.bw_rs_pai]) && isdefined(level.players[level.bw_rs_pai].bw_rs_ready))
        {
            level.players[level.bw_rs_pai] bw_rs_add(level.bw_rs_pan);
        }
    }
}

bw_rs_new_round()
{
    if (level.bw_rs_rn >= 2)
    {
        bw_rs_pay_all(bw_rs_n("round") + bw_rs_n("round_grow") * level.bw_rs_rn);
    }
    if (level.bw_rs_c["meta"] == "1" && bw_rs_n("m_every") >= 1 && bw_rs_n("m_rounds") >= 1 && level.bw_rs_rn % bw_rs_n("m_every") < 1)
    {
        bw_rs_meta_earn(bw_rs_n("m_rounds"), "round " + level.bw_rs_rn);
    }
    if (level.bw_rs_c["wave"] == "1" && level.bw_rs_wave < 1 && level.bw_rs_rn >= bw_rs_n("wfirst") && (level.bw_rs_rn - bw_rs_n("wfirst")) % bw_rs_n("wevery") < 1)
    {
        bw_rs_wave_start();
    }
    if (level.bw_rs_c["pick"] == "1" && level.bw_rs_rn >= bw_rs_n("pfirst") && (level.bw_rs_rn - bw_rs_n("pfirst")) % bw_rs_n("pevery") < 1)
    {
        bw_rs_pick_offer();
    }
}

bw_rs_box(hide)
{
    level.bw_rs_bxh = hide;
    if (!isdefined(level.a_s_magicboxes))
    {
        return;
    }
    for (level.bw_rs_bxi = level.bw_rs_z; level.bw_rs_bxi < level.a_s_magicboxes.size; level.bw_rs_bxi++)
    {
        level.bw_rs_bxs = level.a_s_magicboxes[level.bw_rs_bxi];
        if (isdefined(level.bw_rs_bxs))
        {
            level.bw_rs_bxs magicbox::hide_magicbox(level.bw_rs_bxh);
        }
    }
}

bw_rs_wave_start()
{
    level.bw_rs_wave = 1;
    level.bw_rs_wave_no = level.bw_rs_wave_no + 1;
    level.bw_rs_wb = [];
    level.bw_rs_wave_need = bw_rs_n("bcount") + bw_rs_n("bgrow") * (level.bw_rs_wave_no - 1);
    if (level.bw_rs_wave_need < 1)
    {
        level.bw_rs_wave_need = 1;
    }
    level.bw_rs_wave_spawned = level.bw_rs_z;
    level.bw_rs_wave_fail = level.bw_rs_z;
    level.bw_rs_next_boss = gettime() + 3000;
    level.bw_rs_boss_k = (level.bw_rs_wave_no - 1) % level.bw_rs_bs_n;
    if (level.bw_rs_c["freeze"] == "1" && isdefined(level.players))
    {
        // points frozen: what each player has is kept aside and given back when the wave is cleared
        for (level.bw_rs_wsi = level.bw_rs_z; level.bw_rs_wsi < level.players.size; level.bw_rs_wsi++)
        {
            level.bw_rs_wsp = level.players[level.bw_rs_wsi];
            if (isdefined(level.bw_rs_wsp) && isdefined(level.bw_rs_wsp.bw_rs_ready))
            {
                level.bw_rs_wsp.bw_rs_wpp = level.bw_rs_wsp currency::get_currency_amount(#"essence");
                if (isdefined(level.bw_rs_wsp.bw_rs_wpp) && level.bw_rs_wsp.bw_rs_wpp >= 1)
                {
                    level.bw_rs_wsp.bw_rs_stash = level.bw_rs_wsp.bw_rs_stash + level.bw_rs_wsp.bw_rs_wpp;
                    level.bw_rs_wsp currency::sub_currency_amount(#"essence", level.bw_rs_wsp.bw_rs_wpp);
                }
            }
        }
    }
    if (level.bw_rs_c["nobox"] == "1")
    {
        bw_rs_box(1);
    }
    if (isdefined(level.players))
    {
        for (level.bw_rs_wsi = level.bw_rs_z; level.bw_rs_wsi < level.players.size; level.bw_rs_wsi++)
        {
            level.bw_rs_wsp = level.players[level.bw_rs_wsi];
            if (isdefined(level.bw_rs_wsp) && isdefined(level.bw_rs_wsp.bw_rs_ready) && level.bw_rs_wsp.bw_rs_t["wave_refund"] >= 1)
            {
                level.bw_rs_wsp bw_rs_add(level.bw_rs_wsp.bw_rs_t["wave_refund"]);
            }
        }
    }
    bw_rs_say(level.bw_rs_c["wtext"] + " (" + level.bw_rs_wave_need + " x " + level.bw_rs_bs_nm[level.bw_rs_boss_k] + ")");
    bw_rs_dbg("boss wave " + level.bw_rs_wave_no + " round " + level.bw_rs_rn + ": " + level.bw_rs_wave_need + " x " + level.bw_rs_bs_nm[level.bw_rs_boss_k]);
}

bw_rs_wave_tick()
{
    if (level.bw_rs_wave_spawned + level.bw_rs_wave_fail < level.bw_rs_wave_need && gettime() >= level.bw_rs_next_boss)
    {
        level.bw_rs_next_boss = gettime() + 3000;
        bw_rs_boss_spawn();
    }
    level.bw_rs_alive_b = level.bw_rs_z;
    for (level.bw_rs_wti = level.bw_rs_z; level.bw_rs_wti < level.bw_rs_wb.size; level.bw_rs_wti++)
    {
        if (isdefined(level.bw_rs_wb[level.bw_rs_wti]) && isalive(level.bw_rs_wb[level.bw_rs_wti]))
        {
            level.bw_rs_alive_b = level.bw_rs_alive_b + 1;
        }
    }
    if (level.bw_rs_wave_spawned + level.bw_rs_wave_fail >= level.bw_rs_wave_need && level.bw_rs_alive_b < 1)
    {
        bw_rs_wave_end();
    }
}

bw_rs_wave_end()
{
    level.bw_rs_wave = level.bw_rs_z;
    if (level.bw_rs_c["nobox"] == "1")
    {
        bw_rs_box(level.bw_rs_z);
    }
    if (isdefined(level.players))
    {
        for (level.bw_rs_wei = level.bw_rs_z; level.bw_rs_wei < level.players.size; level.bw_rs_wei++)
        {
            level.bw_rs_wep = level.players[level.bw_rs_wei];
            if (isdefined(level.bw_rs_wep) && isdefined(level.bw_rs_wep.bw_rs_ready) && level.bw_rs_wep.bw_rs_stash >= 1)
            {
                level.bw_rs_wep currency::add_currency_amount(#"essence", level.bw_rs_wep.bw_rs_stash, #"bw_pm_bonus");
                level.bw_rs_wep.bw_rs_stash = level.bw_rs_z;
            }
        }
    }
    if (level.bw_rs_wave_spawned < 1)
    {
        bw_rs_say("^3Boss wave skipped^7: no boss type could spawn on this map");
        return;
    }
    bw_rs_pay_all(bw_rs_n("wreward"));
    if (level.bw_rs_c["meta"] == "1" && bw_rs_n("m_wave") >= 1)
    {
        bw_rs_meta_earn(bw_rs_n("m_wave"), "boss wave cleared");
    }
    bw_rs_say("^2BOSS WAVE " + level.bw_rs_wave_no + " CLEARED^7 +" + bw_rs_n("wreward") + " " + level.bw_rs_c["label"]);
}

bw_rs_spawn_pos()
{
    level.bw_rs_spos = undefined;
    level.bw_rs_loc = zone_spawner::select_spawn_loc("zombie_base", undefined, 1);
    if (isdefined(level.bw_rs_loc) && isdefined(level.bw_rs_loc.origin))
    {
        level.bw_rs_spos = level.bw_rs_loc.origin;
        return;
    }
    level.bw_rs_sp_p = bw_rs_host();
    if (isdefined(level.bw_rs_sp_p) && isalive(level.bw_rs_sp_p))
    {
        level.bw_rs_spos = getclosestpointonnavmesh(level.bw_rs_sp_p.origin + anglestoforward((level.bw_rs_z, randomint(360), level.bw_rs_z)) * (600 + randomint(500)));
    }
}

bw_rs_try_type(sub, ait)
{
    level.bw_rs_tt_s = sub;
    level.bw_rs_tt_a = ait;
    level.bw_rs_sty = undefined;
    if (level.bw_rs_tt_s != "-" && level.bw_rs_tt_s != "any")
    {
        level.bw_rs_sty = getaitypefromsubclass(level.bw_rs_tt_s);
    }
    if (!isdefined(level.bw_rs_sty) && level.bw_rs_tt_a != "-")
    {
        level.bw_rs_sty = level.bw_rs_tt_a;
    }
    if (!isdefined(level.bw_rs_sty) || !isdefined(level.bw_rs_spos))
    {
        return undefined;
    }
    return mp_agent::spawnnewagentaitype(level.bw_rs_sty, level.bw_rs_spos, (level.bw_rs_z, randomint(360), level.bw_rs_z), zm_utility::get_zombie_team());
}

bw_rs_boss_spawn()
{
    level.bw_rs_bk = level.bw_rs_boss_k;
    bw_rs_spawn_pos();
    level.bw_rs_bai = bw_rs_try_type(level.bw_rs_bs_sub[level.bw_rs_bk], level.bw_rs_bs_ait[level.bw_rs_bk]);
    if (!isdefined(level.bw_rs_bai))
    {
        level.bw_rs_bai = bw_rs_try_type(level.bw_rs_bs_fsub[level.bw_rs_bk], level.bw_rs_bs_fait[level.bw_rs_bk]);
    }
    if (!isdefined(level.bw_rs_bai))
    {
        level.bw_rs_wave_fail = level.bw_rs_wave_fail + 1;
        bw_rs_dbg("boss " + level.bw_rs_bs_nm[level.bw_rs_bk] + " could not spawn (type not loaded on this map?)");
        return;
    }
    level.bw_rs_wave_spawned = level.bw_rs_wave_spawned + 1;
    level.bw_rs_bai.bw_rs_boss = 1;
    level.bw_rs_bhp = undefined;
    if (level.bw_rs_bs_hm[level.bw_rs_bk] == "linear")
    {
        level.bw_rs_bhp = level.bw_rs_bs_hb[level.bw_rs_bk] + level.bw_rs_bs_hr[level.bw_rs_bk] * (level.bw_rs_rn - 1);
    }
    else if (isdefined(level.bw_rs_bai.maxhealth))
    {
        level.bw_rs_bhp = level.bw_rs_bai.maxhealth;
    }
    if (isdefined(level.bw_rs_bhp))
    {
        level.bw_rs_bhp = int(level.bw_rs_bhp * level.bw_rs_bs_hpct[level.bw_rs_bk] / 100);
        level.bw_rs_bhp = int(level.bw_rs_bhp * bw_rs_n("hpmult") / 100);
        if (isdefined(level.players) && level.players.size > 1 && level.bw_rs_bs_hpl[level.bw_rs_bk] >= 1)
        {
            level.bw_rs_bhp = int(level.bw_rs_bhp * (100 + level.bw_rs_bs_hpl[level.bw_rs_bk] * (level.players.size - 1)) / 100);
        }
        if (level.bw_rs_bs_hmax[level.bw_rs_bk] >= 1 && level.bw_rs_bhp > level.bw_rs_bs_hmax[level.bw_rs_bk])
        {
            level.bw_rs_bhp = level.bw_rs_bs_hmax[level.bw_rs_bk];
        }
        if (level.bw_rs_bhp < 1)
        {
            level.bw_rs_bhp = 1;
        }
        level.bw_rs_bai.maxhealth = level.bw_rs_bhp;
        level.bw_rs_bai.health = level.bw_rs_bhp;
    }
    level.bw_rs_wb[level.bw_rs_wb.size] = level.bw_rs_bai;
    bw_rs_dbg("boss " + level.bw_rs_bs_nm[level.bw_rs_bk] + " spawned (" + level.bw_rs_sty + ")");
}

// stock round-end check: false = the round logic sends another wave while a boss lives
bw_rs_round_can_end(rn)
{
    level.bw_rs_cer = rn;
    if (level.bw_rs_wave >= 1 && level.bw_rs_c["whold"] == "1")
    {
        return level.bw_rs_z;
    }
    if (isdefined(level.bw_rs_prev_ce))
    {
        return [[ level.bw_rs_prev_ce ]](level.bw_rs_cer);
    }
    return 1;
}

bw_rs_pu_watch()
{
    level endon(#"game_ended");
    for (;;)
    {
        level waittill(#"powerup_dropped", e_pu);
        level.bw_rs_pu = e_pu;
        if (level.bw_rs_wave >= 1 && level.bw_rs_c["nopu"] == "1" && isdefined(level.bw_rs_pu))
        {
            level.bw_rs_pu delete();
        }
    }
}

bw_rs_pool_roll()
{
    level.bw_rs_rr = randomint(level.bw_rs_pl_wsum);
    for (level.bw_rs_rri = level.bw_rs_z; level.bw_rs_rri < level.bw_rs_pl_n; level.bw_rs_rri++)
    {
        level.bw_rs_rr = level.bw_rs_rr - level.bw_rs_pl_w[level.bw_rs_rri];
        if (level.bw_rs_rr < 1)
        {
            return level.bw_rs_rri;
        }
    }
    return level.bw_rs_pl_n - 1;
}

bw_rs_pick_offer()
{
    if (level.bw_rs_pl_n < 3 || level.bw_rs_pl_wsum < 1)
    {
        return;
    }
    level.bw_rs_offer = [];
    for (level.bw_rs_oi = level.bw_rs_z; level.bw_rs_offer.size < 3 && level.bw_rs_oi < 60; level.bw_rs_oi++)
    {
        level.bw_rs_ok = bw_rs_pool_roll();
        level.bw_rs_dup = level.bw_rs_z;
        for (level.bw_rs_oj = level.bw_rs_z; level.bw_rs_oj < level.bw_rs_offer.size; level.bw_rs_oj++)
        {
            if (level.bw_rs_offer[level.bw_rs_oj] == level.bw_rs_ok)
            {
                level.bw_rs_dup = 1;
            }
        }
        if (level.bw_rs_dup < 1)
        {
            level.bw_rs_offer[level.bw_rs_offer.size] = level.bw_rs_ok;
        }
    }
    if (level.bw_rs_offer.size < 1)
    {
        return;
    }
    level.bw_rs_offer_seq = level.bw_rs_offer_seq + 1;
    level.bw_rs_offer_on = 1;
    level.bw_rs_offer_until = gettime() + bw_rs_n("ptime") * 1000;
    level.bw_rs_otxt = "" + level.bw_rs_offer_seq;
    level.bw_rs_osay = "";
    for (level.bw_rs_oj = level.bw_rs_z; level.bw_rs_oj < level.bw_rs_offer.size; level.bw_rs_oj++)
    {
        level.bw_rs_otxt = level.bw_rs_otxt + "|" + level.bw_rs_pl_nm[level.bw_rs_offer[level.bw_rs_oj]];
        level.bw_rs_osay = level.bw_rs_osay + " / " + level.bw_rs_pl_nm[level.bw_rs_offer[level.bw_rs_oj]];
    }
    setdvar("bw_rs_pick", level.bw_rs_otxt);
    bw_rs_say("^3PICK 1 OF 3^7 (F7 > MODE SHOP, " + bw_rs_n("ptime") + " s)" + level.bw_rs_osay);
}

bw_rs_pick_apply(k)
{
    level.bw_rs_pa = k;
    if (level.bw_rs_offer_on < 1 || level.bw_rs_pa < 1 || level.bw_rs_pa > level.bw_rs_offer.size)
    {
        return;
    }
    level.bw_rs_offer_on = level.bw_rs_z;
    level.bw_rs_pidx = level.bw_rs_offer[level.bw_rs_pa - 1];
    setdvar("bw_rs_pick", "");
    if (isdefined(level.players))
    {
        for (level.bw_rs_pki = level.bw_rs_z; level.bw_rs_pki < level.players.size; level.bw_rs_pki++)
        {
            level.bw_rs_pkp = level.players[level.bw_rs_pki];
            if (isdefined(level.bw_rs_pkp) && isdefined(level.bw_rs_pkp.bw_rs_ready))
            {
                level.bw_rs_pkp.bw_rs_pk[level.bw_rs_pidx] = level.bw_rs_pkp.bw_rs_pk[level.bw_rs_pidx] + 1;
                level.bw_rs_pkp bw_rs_recalc();
            }
        }
    }
    bw_rs_say("Upgrade: ^2" + level.bw_rs_pl_nm[level.bw_rs_pidx]);
}

// ---------------------------------------------------------------- SHOP (self = the buyer)
bw_rs_buy(i)
{
    self.bw_rs_bi = i;
    if (level.bw_rs_c["shop"] != "1" || self.bw_rs_bi < level.bw_rs_z || self.bw_rs_bi >= level.bw_rs_it_n)
    {
        return;
    }
    if (self.bw_rs_lv[self.bw_rs_bi] >= level.bw_rs_it_mx[self.bw_rs_bi])
    {
        self iprintln(level.bw_rs_it_nm[self.bw_rs_bi] + " is MAX level");
        return;
    }
    self.bw_rs_bp = bw_rs_price(level.bw_rs_it_pr[self.bw_rs_bi], level.bw_rs_it_cv[self.bw_rs_bi], level.bw_rs_it_gr[self.bw_rs_bi], self.bw_rs_lv[self.bw_rs_bi]);
    if (!(self bw_rs_take(self.bw_rs_bp)))
    {
        self iprintln("You need " + self.bw_rs_bp + " " + level.bw_rs_c["label"] + " for " + level.bw_rs_it_nm[self.bw_rs_bi]);
        return;
    }
    self.bw_rs_lv[self.bw_rs_bi] = self.bw_rs_lv[self.bw_rs_bi] + 1;
    self bw_rs_recalc();
    self iprintln("^2" + level.bw_rs_it_nm[self.bw_rs_bi] + "^7 Lv." + self.bw_rs_lv[self.bw_rs_bi] + " (-" + self.bw_rs_bp + " " + level.bw_rs_c["label"] + ")");
}

bw_rs_cmd_loop()
{
    level endon(#"game_ended");
    for (;;)
    {
        wait 0.2;
        level.bw_rs_cmd = getdvar("bw_rs_cmd");
        if (!isdefined(level.bw_rs_cmd) || level.bw_rs_cmd == "" || level.bw_rs_cmd == level.bw_rs_last_cmd)
        {
            continue;
        }
        level.bw_rs_last_cmd = level.bw_rs_cmd;
        level.bw_rs_cp = strtok(level.bw_rs_cmd, "|");
        if (level.bw_rs_cp.size < 2)
        {
            continue;
        }
        level.bw_rs_ca = level.bw_rs_cp[level.bw_rs_z];
        level.bw_rs_cn = int(level.bw_rs_cp[1]);
        level.bw_rs_buyer = bw_rs_host();
        if (level.bw_rs_ca == "buy" && isdefined(level.bw_rs_buyer) && isdefined(level.bw_rs_buyer.bw_rs_ready))
        {
            level.bw_rs_buyer bw_rs_buy(level.bw_rs_cn - 1);
        }
        else if (level.bw_rs_ca == "pick")
        {
            bw_rs_pick_apply(level.bw_rs_cn);
        }
        else if (level.bw_rs_ca == "meta")
        {
            bw_rs_meta_buy(level.bw_rs_cn - 1, 1);
        }
        else if (level.bw_rs_ca == "metareset")
        {
            bw_rs_meta_reset();
        }
    }
}

bw_rs_publish()
{
    level.bw_rs_ph = bw_rs_host();
    if (!isdefined(level.bw_rs_ph) || !isdefined(level.bw_rs_ph.bw_rs_ready))
    {
        return;
    }
    level.bw_rs_pc = level.bw_rs_ph bw_rs_get();
    level.bw_rs_plv = "";
    for (level.bw_rs_pbi = level.bw_rs_z; level.bw_rs_pbi < level.bw_rs_it_n; level.bw_rs_pbi++)
    {
        if (level.bw_rs_pbi >= 1)
        {
            level.bw_rs_plv = level.bw_rs_plv + ",";
        }
        level.bw_rs_plv = level.bw_rs_plv + level.bw_rs_ph.bw_rs_lv[level.bw_rs_pbi];
    }
    level.bw_rs_ptx = level.bw_rs_c["label"] + " " + level.bw_rs_pc;
    level.bw_rs_pcap = level.bw_rs_ph bw_rs_cap();
    if (level.bw_rs_pcap >= 1)
    {
        level.bw_rs_ptx = level.bw_rs_ptx + "/" + level.bw_rs_pcap;
    }
    if (level.bw_rs_wave >= 1)
    {
        level.bw_rs_ptx = level.bw_rs_ptx + " | BOSS WAVE " + level.bw_rs_wave_no;
    }
    else if (level.bw_rs_c["wave"] == "1")
    {
        level.bw_rs_pnext = bw_rs_n("wfirst");
        while (level.bw_rs_pnext <= level.bw_rs_rn)
        {
            level.bw_rs_pnext = level.bw_rs_pnext + bw_rs_n("wevery");
        }
        level.bw_rs_ptx = level.bw_rs_ptx + " | boss wave at round " + level.bw_rs_pnext;
    }
    if (level.bw_rs_ptx != level.bw_rs_last_hud)
    {
        level.bw_rs_last_hud = level.bw_rs_ptx;
        setdvar("bw_rs_hud", level.bw_rs_ptx);
        setdvar("bw_rs_cash", "" + level.bw_rs_pc);
        setdvar("bw_rs_lv", level.bw_rs_plv);
    }
    else if (getdvar("bw_rs_lv") != level.bw_rs_plv)
    {
        setdvar("bw_rs_lv", level.bw_rs_plv);
    }
}

// ---------------------------------------------------------------- META (Kronos store, kept between matches)
bw_rs_meta_load()
{
    level.bw_rs_store = "blackwing_rs_" + level.bw_rs_id;
    level.bw_rs_mbank = level.bw_rs_z;
    if (level.bw_rs_c["meta"] != "1")
    {
        return;
    }
    if (nengine_store_load(level.bw_rs_store, "meta"))
    {
        level.bw_rs_mv = nengine_store_get(level.bw_rs_store, "bank");
        if (isdefined(level.bw_rs_mv))
        {
            level.bw_rs_mbank = int("" + level.bw_rs_mv);
        }
        for (level.bw_rs_mli = level.bw_rs_z; level.bw_rs_mli < level.bw_rs_mt_n; level.bw_rs_mli++)
        {
            level.bw_rs_mv = nengine_store_get(level.bw_rs_store, "lv_" + level.bw_rs_mt_id[level.bw_rs_mli]);
            if (isdefined(level.bw_rs_mv))
            {
                level.bw_rs_mt_lv[level.bw_rs_mli] = int("" + level.bw_rs_mv);
                if (level.bw_rs_mt_lv[level.bw_rs_mli] > level.bw_rs_mt_mx[level.bw_rs_mli])
                {
                    level.bw_rs_mt_lv[level.bw_rs_mli] = level.bw_rs_mt_mx[level.bw_rs_mli];
                }
            }
        }
    }
    // pre-match buys from the F7 menu: bw_rs_meta_q = "<ruleset>:<upgrade>,..." ("<ruleset>:reset" refunds all);
    // the entries of other rule sets stay queued
    level.bw_rs_mq = getdvar("bw_rs_meta_q");
    if (isdefined(level.bw_rs_mq) && level.bw_rs_mq != "")
    {
        level.bw_rs_mqt = strtok(level.bw_rs_mq, ",");
        level.bw_rs_mrest = "";
        for (level.bw_rs_mqi = level.bw_rs_z; level.bw_rs_mqi < level.bw_rs_mqt.size; level.bw_rs_mqi++)
        {
            level.bw_rs_mqp = strtok(level.bw_rs_mqt[level.bw_rs_mqi], ":");
            if (level.bw_rs_mqp.size < 2 || level.bw_rs_mqp[level.bw_rs_z] != level.bw_rs_id)
            {
                if (level.bw_rs_mrest != "")
                {
                    level.bw_rs_mrest = level.bw_rs_mrest + ",";
                }
                level.bw_rs_mrest = level.bw_rs_mrest + level.bw_rs_mqt[level.bw_rs_mqi];
                continue;
            }
            if (level.bw_rs_mqp[1] == "reset")
            {
                bw_rs_meta_reset();
                continue;
            }
            for (level.bw_rs_mqj = level.bw_rs_z; level.bw_rs_mqj < level.bw_rs_mt_n; level.bw_rs_mqj++)
            {
                if (level.bw_rs_mt_id[level.bw_rs_mqj] == level.bw_rs_mqp[1])
                {
                    bw_rs_meta_buy(level.bw_rs_mqj, level.bw_rs_z);
                }
            }
        }
        setdvar("bw_rs_meta_q", level.bw_rs_mrest);
    }
    bw_rs_meta_save();
}

bw_rs_meta_save()
{
    if (level.bw_rs_c["meta"] != "1")
    {
        return;
    }
    nengine_store_set(level.bw_rs_store, "bank", level.bw_rs_mbank);
    for (level.bw_rs_msi = level.bw_rs_z; level.bw_rs_msi < level.bw_rs_mt_n; level.bw_rs_msi++)
    {
        nengine_store_set(level.bw_rs_store, "lv_" + level.bw_rs_mt_id[level.bw_rs_msi], level.bw_rs_mt_lv[level.bw_rs_msi]);
    }
    nengine_store_set(level.bw_rs_store, "status", "ok");
    nengine_store_save(level.bw_rs_store, "meta");
    level.bw_rs_mtx = level.bw_rs_id + "|" + level.bw_rs_mbank + "|";
    for (level.bw_rs_msi = level.bw_rs_z; level.bw_rs_msi < level.bw_rs_mt_n; level.bw_rs_msi++)
    {
        if (level.bw_rs_msi >= 1)
        {
            level.bw_rs_mtx = level.bw_rs_mtx + ",";
        }
        level.bw_rs_mtx = level.bw_rs_mtx + level.bw_rs_mt_lv[level.bw_rs_msi];
    }
    setdvar("bw_rs_meta", level.bw_rs_mtx);
}

bw_rs_meta_earn(n, why)
{
    level.bw_rs_men = n;
    level.bw_rs_mwhy = why;
    level.bw_rs_mbank = level.bw_rs_mbank + level.bw_rs_men;
    bw_rs_meta_save();
    bw_rs_say("+" + level.bw_rs_men + " meta tokens (" + level.bw_rs_mwhy + "), bank " + level.bw_rs_mbank);
}

// i = upgrade index, now = 1 in a match (stats change at once + message), 0 at load (the queue)
bw_rs_meta_buy(i, now)
{
    level.bw_rs_mbi = i;
    level.bw_rs_mnow = now;
    if (level.bw_rs_c["meta"] != "1" || level.bw_rs_mbi < level.bw_rs_z || level.bw_rs_mbi >= level.bw_rs_mt_n)
    {
        return;
    }
    if (level.bw_rs_mt_lv[level.bw_rs_mbi] >= level.bw_rs_mt_mx[level.bw_rs_mbi])
    {
        return;
    }
    level.bw_rs_mprice = level.bw_rs_mt_pr[level.bw_rs_mbi] + level.bw_rs_mt_gr[level.bw_rs_mbi] * level.bw_rs_mt_lv[level.bw_rs_mbi];
    if (level.bw_rs_mbank < level.bw_rs_mprice)
    {
        if (level.bw_rs_mnow >= 1)
        {
            bw_rs_say("Need " + level.bw_rs_mprice + " meta tokens (bank " + level.bw_rs_mbank + ")");
        }
        return;
    }
    level.bw_rs_mbank = level.bw_rs_mbank - level.bw_rs_mprice;
    level.bw_rs_mt_lv[level.bw_rs_mbi] = level.bw_rs_mt_lv[level.bw_rs_mbi] + 1;
    if (level.bw_rs_mnow >= 1)
    {
        bw_rs_meta_save();
        bw_rs_recalc_all();
        bw_rs_say("META ^2" + level.bw_rs_mt_nm[level.bw_rs_mbi] + "^7 Lv." + level.bw_rs_mt_lv[level.bw_rs_mbi]);
    }
}

bw_rs_meta_reset()
{
    if (level.bw_rs_c["meta"] != "1" || level.bw_rs_c["m_reset"] != "1")
    {
        return;
    }
    for (level.bw_rs_mri = level.bw_rs_z; level.bw_rs_mri < level.bw_rs_mt_n; level.bw_rs_mri++)
    {
        for (level.bw_rs_mrj = level.bw_rs_z; level.bw_rs_mrj < level.bw_rs_mt_lv[level.bw_rs_mri]; level.bw_rs_mrj++)
        {
            level.bw_rs_mbank = level.bw_rs_mbank + level.bw_rs_mt_pr[level.bw_rs_mri] + level.bw_rs_mt_gr[level.bw_rs_mri] * level.bw_rs_mrj;
        }
        level.bw_rs_mt_lv[level.bw_rs_mri] = level.bw_rs_z;
    }
    bw_rs_meta_save();
    bw_rs_recalc_all();
    bw_rs_say("META reset: every token refunded, bank " + level.bw_rs_mbank);
}
'''


def gen_gsc_runtime(rulesets, enemies=None):
    """the rule-set section appended to zm_blackwing_modemaker.gsc ('' when there is no rule set)"""
    if not rulesets:
        return ""
    return GSC_RUNTIME + "\n" + gsc_data_fn(rulesets, enemies)


def add_usings(gsc_text):
    """the #using lines the runtime needs, after the generated file's own first #using"""
    have = set(re.findall(r"^#using\s+([^;]+);", gsc_text, re.M))
    extra = ["#using %s;" % u for u in GSC_USINGS if u not in have]
    if not extra:
        return gsc_text
    lines = gsc_text.split("\n")
    at = max(i for i, ln in enumerate(lines) if ln.startswith("#using")) + 1 if any(
        ln.startswith("#using") for ln in lines) else 0
    return "\n".join(lines[:at] + extra + lines[at:])


def gen_gsc(data, rulesets, enemies=None):
    """the full zm_blackwing_modemaker.gsc: the Mode Maker part (mode_build.gen_gsc) + the rule-set runtime"""
    base = MB.gen_gsc(data)
    if not rulesets:
        return base
    return add_usings(base) + gen_gsc_runtime(rulesets, enemies)


# ----------------------------------------------------------------------------------------------------- Lua
def lua_val(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(int(v))
    if isinstance(v, dict):
        return "{ " + ", ".join("%s = %s" % (k, lua_val(x)) for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "{ " + ", ".join(lua_val(x) for x in v) + " }"
    return MB.lua_str(v)


def item_desc(row, kind):
    st = STATS.get(row.get("stat"), {})
    amount = row.get("step", row.get("value", 0))
    unit = st.get("unit", "")
    if kind == "pool":
        return "%s: +%s%s (%s)." % (row.get("name"), amount, unit, st.get("label", row.get("stat")))
    return "+%s%s %s per level, up to Lv %s." % (amount, unit, st.get("label", row.get("stat")).lower(), row.get("max"))


def lua_rulesets_table(rulesets):
    out = []
    for rs in rulesets:
        eco, shop, wv, pk, mt = (block(rs, b) for b in BLOCKS)
        cur = eco["currency"] if eco.get("on") else "points"
        t = {"id": rs["id"], "name": rs["name"], "label": eco.get("label") or cur, "cur": cur,
             "shop": bool(shop.get("on")), "meta": bool(mt.get("on") and mt.get("upgrades")),
             "reset": bool(mt.get("reset_allowed")),
             "items": [{"id": it["id"], "name": it["name"], "max": int(it["max"]), "price": int(it["price"]),
                        "curve": it.get("curve", "linear"), "grow": int(it.get("grow", 0)),
                        "desc": item_desc(it, "shop")}
                       for it in (shop.get("items") or []) if STATS.get(it.get("stat"), {}).get("gsc")]
             if shop.get("on") else [],
             "upgrades": [{"id": it["id"], "name": it["name"], "max": int(it["max"]), "price": int(it["price"]),
                           "grow": int(it.get("grow", 0)), "desc": item_desc(it, "meta")}
                          for it in (mt.get("upgrades") or []) if STATS.get(it.get("stat"), {}).get("gsc")]
             if mt.get("on") else []}
        out.append(t)
    return out


LUA_TEMPLATE = r'''-- Blackwing Station: MODE SHOP for the rule-set modes (BO7 Kronos). GENERATED by tools\mode_blocks.py (Mode Maker
-- Rule sets tab) from data\modes\rulesets.json on @@STAMP@@: edit the data, not this file.
-- Adds ONE tab "MODE SHOP" to the F7 menu (BLACKWING_MENU.TABS, the table blackwing_menu_post.lua publishes; no new
-- global). Rows: the active rule set's currency / next boss wave (dvar bw_rs_hud), a pending PICK 1 OF 3, the shop
-- items with their next price, and the META upgrades (kept between matches). Lua -> GSC (zm_blackwing_modemaker.gsc
-- rule-set runtime): bw_rs_cmd "buy|n|seq", "pick|k|seq", "meta|n|seq", "metareset|1|seq"; before a match the meta
-- rows queue "<ruleset>:<upgrade>" in bw_rs_meta_q (applied at the next match load of that rule set).
do
  local G = _G
  local RS = @@DATA@@
  local BY = {}
  for _, r in ipairs(RS) do BY[r.id] = r end

  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)

  local function log(s)
    local K = rawget(G, "KRONOS")
    if type(K) == "table" and type(K.log) == "function" then pcall(K.log, "blackwing mode shop: " .. tostring(s)) end
  end
  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end
  local function dkey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function getDvar(name, def)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dkey(name), s) end
    local eng = rawget(G, "Engine")
    local exec = field(eng, "ExecNow") or field(eng, "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
  end
  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end
  local function status(msg)
    local BM = rawget(G, "BLACKWING_MENU")
    local api = type(BM) == "table" and BM.api or nil
    if type(api) == "table" and type(api.setStatus) == "function" then pcall(api.setStatus, msg) end
    log(msg)
  end
  local function split(s, sep)
    local out, i = {}, 1
    s = tostring(s or "")
    while true do
      local j = string.find(s, sep, i, true)
      if not j then
        if i <= #s then out[#out + 1] = string.sub(s, i) end
        return out
      end
      if j > i then out[#out + 1] = string.sub(s, i, j - 1) end
      i = j + 1
    end
  end
  -- same integer math as the GSC bw_rs_price / tools\mode_blocks.py price()
  local function price(base, curve, grow, lv)
    if curve == "exp" then
      local v = base
      for _ = 1, lv do v = math.floor(v * (100 + grow) / 100) end
      return v
    end
    return base + grow * lv
  end
  local function send(action, n)
    local last = split(getDvar("bw_rs_cmd", ""), "|")
    local seq = (tonumber(last[3] or "0") or 0) + 1
    setDvar("bw_rs_cmd", action .. "|" .. tostring(n) .. "|" .. tostring(seq))
  end
  local function activeId()
    local id = getDvar("bw_rs_mode", "")
    if BY[id] then return id end
    return nil
  end
  local function shopLevels()
    local out = {}
    for i, v in ipairs(split(getDvar("bw_rs_lv", ""), ",")) do out[i] = tonumber(v) or 0 end
    return out
  end
  -- bw_rs_meta = "<ruleset>|<bank>|lv1,lv2,..." (published by the GSC; kept for the session)
  local function metaState(rid)
    local p = split(getDvar("bw_rs_meta", ""), "|")
    if p[1] ~= rid then return nil end
    local lv = {}
    for i, v in ipairs(split(p[3] or "", ",")) do lv[i] = tonumber(v) or 0 end
    return { bank = tonumber(p[2] or "0") or 0, lv = lv }
  end
  local function queued(rid, uid)
    local n = 0
    for _, t in ipairs(split(getDvar("bw_rs_meta_q", ""), ",")) do
      if t == rid .. ":" .. uid then n = n + 1 end
    end
    return n
  end
  local function queue(tokenStr)
    local q = getDvar("bw_rs_meta_q", "")
    setDvar("bw_rs_meta_q", (q == "") and tokenStr or (q .. "," .. tokenStr))
  end

  local function metaRows(items, r)
    if not r.meta then return end
    for i, u in ipairs(r.upgrades) do
      items[#items + 1] = {
        label = "META " .. r.name .. ": " .. u.name,
        desc = u.desc .. " Kept between matches. Before a match it is queued and bought at the next match start.",
        val = function()
          local st = metaState(r.id)
          local lv = st and (st.lv[i] or 0) or 0
          local q = queued(r.id, u.id)
          if lv >= u.max then return "MAX Lv." .. tostring(lv) end
          local s = "Lv." .. tostring(lv) .. " - " .. tostring(u.price + u.grow * lv) .. " tokens"
          if q > 0 then s = s .. " (+" .. tostring(q) .. " queued)" end
          if st then s = s .. " / bank " .. tostring(st.bank) end
          return s
        end,
        act = function()
          if inMatch() and activeId() == r.id then
            send("meta", i)
            status("Meta upgrade asked: " .. u.name)
          else
            queue(r.id .. ":" .. u.id)
            status(u.name .. " queued: bought at the next " .. r.name .. " match start (if the bank allows)")
          end
        end }
    end
    if r.reset then
      items[#items + 1] = {
        label = "META " .. r.name .. ": RESET",
        desc = "Sets every meta upgrade of " .. r.name .. " back to Lv.0 and refunds every token spent.",
        val = function() return "RESET" end,
        act = function()
          if inMatch() and activeId() == r.id then send("metareset", 1) else queue(r.id .. ":reset") end
          status(r.name .. ": meta reset asked")
        end }
    end
  end

  local function build()
    local items = {}
    local id = activeId()
    if not id then
      local names = {}
      for _, r in ipairs(RS) do names[#names + 1] = r.name end
      items[#items + 1] = { label = "No rule-set mode is on",
        desc = "Pick a rule-set mode on Select Match (" .. table.concat(names, ", ") .. "); its shop shows here. "
          .. "The META rows below work before a match too.",
        val = function() return "-" end, act = function() status("Pick a rule-set mode on Select Match first.") end }
      for _, r in ipairs(RS) do metaRows(items, r) end
      return items
    end
    local r = BY[id]
    items[#items + 1] = { label = r.name .. ": " .. string.upper(r.label),
      desc = getDvar("bw_rs_hud", "Start the match: the rule set's GSC publishes your " .. r.label .. " here."),
      val = function() return getDvar("bw_rs_cash", "-") end,
      act = function() status(getDvar("bw_rs_hud", r.name)) end }
    local pk = split(getDvar("bw_rs_pick", ""), "|")
    for k = 2, #pk do
      items[#items + 1] = { label = "PICK 1 OF 3: " .. pk[k], desc = "Take this upgrade (the whole team gets it).",
        val = function() return "TAKE" end,
        act = function() send("pick", k - 1); status("Picked: " .. pk[k]) end }
    end
    if r.shop then
      for i, it in ipairs(r.items) do
        items[#items + 1] = { label = it.name, desc = it.desc,
          val = function()
            local lv = shopLevels()[i] or 0
            if lv >= it.max then return "MAX Lv." .. tostring(lv) end
            return "Lv." .. tostring(lv) .. " - " .. tostring(price(it.price, it.curve, it.grow, lv)) .. " " .. r.label
          end,
          act = function()
            if not inMatch() then status("Buy " .. it.name .. " during the match.") return end
            send("buy", i)
            status("Buying " .. it.name)
          end }
      end
    end
    metaRows(items, r)
    return items
  end

  local TAB = { name = "MODE SHOP", dynamic = build, generated = "@@STAMP@@" }
  local function attach()
    local BM = rawget(G, "BLACKWING_MENU")
    if type(BM) ~= "table" or type(BM.TABS) ~= "table" then return false end
    for i, t in ipairs(BM.TABS) do
      if type(t) == "table" and t.name == TAB.name then BM.TABS[i] = TAB; return true end
    end
    BM.TABS[#BM.TABS + 1] = TAB
    return true
  end
  if attach() then
    log("MODE SHOP tab added (" .. tostring(#RS) .. " rule sets)")
  else
    log("BLACKWING_MENU.TABS not found (blackwing_menu_post.lua not loaded first?): no MODE SHOP tab")
  end
end
'''


def gen_shop_lua(rulesets):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    data = "{\n" + "".join("    %s,\n" % lua_val(t) for t in lua_rulesets_table(rulesets)) + "  }"
    return LUA_TEMPLATE.replace("@@DATA@@", data).replace("@@STAMP@@", stamp)


LUA_STUB_MENU = """
BLACKWING_MENU = { TABS = { { name = "PLAY", items = {} } }, api = { setStatus = function(s) LAST_STATUS = s end } }
"""


def check_shop_lua(src, rulesets):
    """[(ok, name, detail)]: lupa syntax, runs with stub game tables, no new global, the tab builds rows both with no
    mode and with each rule set active, every row's val() gives a string and act() runs"""
    out = []
    try:
        L = MB.lua_runtime()
    except ImportError:
        return [(False, "Lua check (lupa)", "lupa is missing for %s" % sys.executable)]
    e = MB.lua_syntax(src, SHOP_LUA)
    out.append((e is None, "Lua syntax (lupa): " + SHOP_LUA, e or "%d bytes" % len(src)))
    if e:
        return out
    L.execute(MB.STUBS)
    L.execute(LUA_STUB_MENU)
    L.execute("DV = {}; Dvar.GetDvarString = function(k) return DV[k] end; "
              "Dvar.SetDvarString = function(k, v) DV[k] = v end; Engine.InFrontend = function() return INFRONT end; "
              "INFRONT = true")
    before = set(L.eval(MB.GLOBALS_FN).values())
    fn = L.eval("function(s) local f, e = loadstring(s, 'shop'); if not f then return e end; local ok, e2 = pcall(f); "
                "if not ok then return tostring(e2) end; return nil end")
    e = fn(src)
    out.append((e is None, "Lua runs (stub game tables)", "" if e is None else str(e)[:300]))
    new = sorted(set(L.eval(MB.GLOBALS_FN).values()) - before)
    out.append((not new, "Lua makes no new globals", ", ".join(new[:8])))
    n_tabs = L.eval("#BLACKWING_MENU.TABS")
    out.append((n_tabs == 2 and L.eval("BLACKWING_MENU.TABS[2].name") == "MODE SHOP", "MODE SHOP tab attached",
                "%s tabs" % n_tabs))
    run_rows = L.eval("""function(active, infront)
        DV.bw_rs_mode = active; INFRONT = infront
        DV.bw_rs_lv = "1,0,2"; DV.bw_rs_cash = "57"; DV.bw_rs_pick = "3|A|B|C"
        DV.bw_rs_meta = (active or "x") .. "|5|1,0"
        local items = BLACKWING_MENU.TABS[2].dynamic()
        local n = 0
        for _, it in ipairs(items) do
          local v = it.val()
          if type(v) ~= "string" then return "val of " .. tostring(it.label) .. " is " .. type(v) end
          local ok, e = pcall(it.act, 1)
          if not ok then return "act of " .. tostring(it.label) .. ": " .. tostring(e) end
          n = n + 1
        end
        return n
    end""")
    r = run_rows(None, True)
    out.append((isinstance(r, int) and r >= 1, "tab rows with no rule-set mode (pre-match)", str(r)))
    q = L.eval("DV.bw_rs_meta_q or ''")
    for rs in rulesets:
        r = run_rows(rs["id"], False)
        out.append((isinstance(r, int) and r >= 2, "tab rows in a %s match (val + act of each)" % rs["id"], str(r)))
    cmd = L.eval("DV.bw_rs_cmd or ''")
    out.append((bool(re.fullmatch(r"[a-z]+\|\d+\|\d+", cmd or "")), "a row sends bw_rs_cmd 'action|n|seq'", cmd))
    out.append((True, "pre-match meta queue", q or "(empty)"))
    return out


# ----------------------------------------------------------------------------------------------------- Bullet Bank
def bullet_bank():
    rs = new_ruleset("bullet_bank", "Bullet Bank")
    rs["card"] = {"description": "Ammo is money: kills pay bullets, spend them on gun upgrades in F7 > MODE SHOP. "
                                 "A boss wave every 5th round: run dry and you go down.",
                  "image": "", "template": "sat_zm_category_classic", "plain": True, "rules": {}}
    b = rs["blocks"]
    b["economy"].update(on=True, currency="ammo", weapon="spawn", take_spawn=False, label="bullets", start=48,
                        per_kill=3, per_kill_round=1, per_headshot=3, per_round=10, round_grow=2, per_boss=40, cap=240,
                        stock_points="off", points_hold=0, convert_per=10)
    b["shop"].update(on=True, items=[
        {"id": "dmg", "name": "Hollow Points", "stat": "damage_pct", "step": 15, "max": 10, "price": 40,
         "curve": "exp", "grow": 25},
        {"id": "head", "name": "Marksman", "stat": "headshot_pct", "step": 25, "max": 5, "price": 30,
         "curve": "linear", "grow": 20},
        {"id": "mag", "name": "Quick Mag", "stat": "mag_topup", "step": 2, "max": 5, "price": 35, "curve": "linear",
         "grow": 25},
        {"id": "bank", "name": "Bigger Bank", "stat": "currency_cap", "step": 60, "max": 6, "price": 25,
         "curve": "linear", "grow": 20},
        {"id": "scav", "name": "Scavenger", "stat": "kill_bonus", "step": 1, "max": 5, "price": 50, "curve": "exp",
         "grow": 40},
        {"id": "kevlar", "name": "Kevlar", "stat": "max_health", "step": 25, "max": 4, "price": 45,
         "curve": "linear", "grow": 30},
        {"id": "reload", "name": "Speed Loader", "stat": "reload_perk", "step": 1, "max": 1, "price": 80,
         "curve": "linear", "grow": 0}])
    b["waves"].update(on=True, every=5, first=5, bosses=["mangler_elite", "abomination"], boss_count=1, boss_grow=1,
                      hp_pct=100, no_pickups=True, no_wall_buys=True, no_box=True, hold_round=True,
                      lose="down_if_broke", reward=60, text="^1BOSS WAVE^7 - every bullet counts")
    b["pick3"].update(on=True, every=5, first=3, timeout=30, pool=[
        {"id": "p_dmg", "name": "Overpressure +10% damage", "stat": "damage_pct", "value": 10, "weight": 100},
        {"id": "p_head", "name": "Steady Aim +20% headshot", "stat": "headshot_pct", "value": 20, "weight": 100},
        {"id": "p_boss", "name": "Giant Slayer +20% boss dmg", "stat": "boss_damage_pct", "value": 20,
         "weight": 70},
        {"id": "p_kill", "name": "Tithe +1 bullet a kill", "stat": "kill_bonus", "value": 1, "weight": 60},
        {"id": "p_mag", "name": "Reflex +1 mag top-up", "stat": "mag_topup", "value": 1, "weight": 80},
        {"id": "p_cap", "name": "Deep Pouch +40 cap", "stat": "currency_cap", "value": 40, "weight": 80}])
    b["meta"].update(on=True, per_boss=2, per_wave=3, every_rounds=10, per_rounds=1, reset_allowed=True, upgrades=[
        {"id": "breaker", "name": "Boss Breaker", "stat": "boss_damage_pct", "step": 10, "max": 5, "price": 3,
         "grow": 2},
        {"id": "pockets", "name": "Deep Pockets", "stat": "start_bonus", "step": 24, "max": 5, "price": 2,
         "grow": 2},
        {"id": "chest", "name": "War Chest", "stat": "wave_refund", "step": 20, "max": 5, "price": 3, "grow": 2},
        {"id": "skin", "name": "Thick Skin", "stat": "max_health", "step": 15, "max": 3, "price": 4, "grow": 3}])
    return rs


def write_example(path=None):
    d = load_rulesets(path)
    d["rulesets"] = [r for r in d["rulesets"] if r.get("id") != "bullet_bank"] + [bullet_bank()]
    save_rulesets(d, path)
    return d


# ----------------------------------------------------------------------------------------------------- stage
def stage(out_root=None, rulesets_path=None, data_path=None, log=print):
    """build the STAGED mod (never the live one): returns the result dict (ok, dir, steps, errors, warnings)"""
    res = {"ok": False, "dir": None, "steps": [], "errors": [], "warnings": []}

    def step(name, ok, detail=""):
        res["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
        log("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + str(detail)) if detail else ""))
        if not ok:
            res["errors"].append("%s: %s" % (name, detail))

    root = out_root or STAGE_ROOT
    live_mods = os.path.normcase(os.path.join(MB.KRONOS, "mods"))
    if os.path.normcase(os.path.abspath(root)).startswith(live_mods):
        step("stage folder is outside kronos\\mods", False, root)
        return res
    st = os.path.join(root, datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    res["dir"] = st
    data = MB.load_data(data_path)
    rsd = load_rulesets(rulesets_path)
    en = load_enemies()
    probs = validate_all(rsd, en)
    for lvl, where, msg in probs:
        (res["errors"] if lvl == "ERROR" else res["warnings"]).append("%s: %s" % (where, msg))
    n_err = len([p for p in probs if p[0] == "ERROR"])
    step("rule-set block checks", n_err == 0, "%d rule sets, %d problems, %d notes" % (
        len(rsd["rulesets"]), n_err, len(probs) - n_err))
    if n_err:
        return res
    merged, used = merged_modes(data, rsd)
    mprobs = MB.validate(merged, rulesets={rs["id"]: True for rs in used})
    m_err = [p for p in mprobs if p[0] == "ERROR"]
    for p in mprobs:
        if p[0] != "ERROR" and "GSC CAN'T" not in p[2]:
            res["warnings"].append("%s: %s" % (p[1], p[2]))
    step("mode checks (modes.json + rule-set cards)", not m_err, "%d modes; %s" % (
        len(merged["modes"]), "; ".join("%s: %s" % (p[1], p[2]) for p in m_err[:4])))
    if res["errors"]:
        return res
    project = merged  # the staged project keeps a draft Extinction card, the staged menu does not
    try:
        merged = MB.menu_data(project)
    except SystemExit as e:
        step("cards for the menu", False, e)
        return res
    if merged is not project:
        res["warnings"].append("Extinction stays in the project only: its game script is missing or switched off")
    mod = os.path.join(st, "mods", "blackwing_menu")
    lua_dir = os.path.join(mod, "lua")
    gsc_dir = os.path.join(mod, "gsc_src")
    os.makedirs(lua_dir)
    os.makedirs(gsc_dir)
    MB.write_text(os.path.join(lua_dir, MB.LUA_NAME), MB.patch_lua(MB.read_text(MB.LUA_PATH), MB.gen_block(merged)))
    shop_src = gen_shop_lua(used)
    MB.write_text(os.path.join(lua_dir, SHOP_LUA), shop_src)
    gsc_p = os.path.join(gsc_dir, MB.GSC_NAME)
    MB.write_text(gsc_p, gen_gsc(merged, used, en))
    MB.write_text(os.path.join(st, "data", "modes.json"), MB.json_text(MB.normalize(MB.modes_only(project))))
    MB.write_text(os.path.join(st, "data", "rulesets.json"), json.dumps(rsd, indent=2, ensure_ascii=False) + "\n")
    step("staged", True, st)
    # Lua: the modes file the same way Write to mod checks it, then the shop file
    saved = dict(MB.RESULT)
    MB.RESULT.update({"ok": False, "steps": [], "errors": [], "warnings": []})
    stage_like = os.path.join(st, "_mb")
    os.makedirs(os.path.join(stage_like, "lua"))
    os.makedirs(os.path.join(stage_like, "scripts"))
    shutil.copy2(os.path.join(lua_dir, MB.LUA_NAME), os.path.join(stage_like, "lua", MB.LUA_NAME))
    shutil.copy2(gsc_p, os.path.join(stage_like, "scripts", MB.GSC_NAME))
    MB.check_lua(merged, stage_like)
    MB.check_gsc(merged, stage_like)
    for s in MB.RESULT["steps"]:  # mode_build printed these already
        res["steps"].append(s)
        if not s["ok"]:
            res["errors"].append("%s: %s" % (s["step"], s["detail"]))
    res["warnings"] += MB.RESULT["warnings"]
    MB.RESULT.clear()
    MB.RESULT.update(saved)
    comp = os.path.join(stage_like, "compiled")
    if os.path.isdir(comp):
        shutil.move(comp, os.path.join(st, "compiled"))
    shutil.rmtree(stage_like, ignore_errors=True)
    for ok, name, detail in check_shop_lua(shop_src, used):
        step(name, ok, detail)
    # data function: every rule set's rows reach the GSC
    g = MB.read_text(gsc_p)
    want = sum(len([i for i in (block(r, "shop").get("items") or []) if STATS[i["stat"]]["gsc"]])
               for r in used if block(r, "shop").get("on"))
    got = len(re.findall(r"level\.bw_rs_it\[level\.bw_rs_it\.size\] = ", g))
    step("GSC shop rows = data", got == want, "%d rows" % got)
    step("script count: no new GSC script (runtime inside %s, bundled into zm_bwb_core)" % MB.GSC_NAME, True,
         "+0 Kronos slots")
    res["ok"] = not res["errors"]
    with open(os.path.join(st, "RESULT.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    with open(os.path.join(st, "README.txt"), "w", encoding="utf-8") as fh:
        fh.write("Mode Maker STAGED build %s (tools\\mode_blocks.py stage). NOT installed.\n"
                 "To install by hand later (BO7 closed): copy mods\\blackwing_menu\\lua\\*.lua and gsc_src\\%s into\n"
                 "kronos\\mods\\blackwing_menu\\ (same sub-folders), then py -3 tools\\gsc_bundle.py install.\n"
                 "Rule sets: %s\n" % (os.path.basename(st), MB.GSC_NAME, ", ".join(r["id"] for r in used)))
    return res


# ----------------------------------------------------------------------------------------------------- CLI
def main(argv):
    if not argv or argv[0] not in ("check", "preview", "example", "stage"):
        print(__doc__)
        return 2
    rp = argv[argv.index("--rulesets") + 1] if "--rulesets" in argv else None
    if argv[0] == "example":
        d = write_example(rp)
        print("wrote %s: %d rule sets" % (rp or RULESETS_JSON, len(d["rulesets"])))
        return 0
    if argv[0] == "check":
        probs = validate_all(load_rulesets(rp))
        for p in probs:
            print("%-5s %s: %s" % p)
        e = len([p for p in probs if p[0] == "ERROR"])
        print("%d errors, %d notes" % (e, len(probs) - e))
        return 1 if e else 0
    if argv[0] == "preview":
        rid = argv[1] if len(argv) > 1 else ""
        rs = next((r for r in load_rulesets(rp)["rulesets"] if r["id"] == rid), None)
        if not rs:
            print("no rule set '%s'" % rid)
            return 1
        n = int(argv[argv.index("--rounds") + 1]) if "--rounds" in argv else 30
        print(preview_text(preview(rs, n)))
        return 0
    out = argv[argv.index("--out") + 1] if "--out" in argv else None
    dp = argv[argv.index("--data") + 1] if "--data" in argv else None
    try:
        res = stage(out, rp, dp)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        res = {"ok": False, "errors": ["%s: %s" % (type(e).__name__, e)]}
    print("ALL CHECKS PASSED (staged, not installed)" if res.get("ok") else "CHECKS FAILED")
    print("RESULT " + json.dumps(res), flush=True)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
