"""Mode Maker checks (12-25): what the game scripts REALLY do with a rule, so a wrong value is stopped before it is written.

mode_build.validate and mode_blocks.validate_ruleset use this file. Every problem says four things:
    field   the exact field               ("bw_p2_maxz")
    why     what the script does with it  ("the script turns 1-3 into 4 zombies")
    fix     what to do                    ("use 0 or 4-24")
    repair  the same thing as data, when one click can do it   {"rules": {"bw_p2_maxz": "4"}}
A problem is still a tuple (level, where, message), so older code that unpacks three values keeps working.

ERROR = the write is blocked: the value is refused, changed by the script, or can never do what it says.
WARN  = it works, but not all of it, or it was never tried in the game.

The numbers come from the scripts in mods\\blackwing_menu\\gsc_src (file and line stand beside each rule), read on 12-25.
Nothing here writes a file or touches the game.

    py -3.12 mode_checks.py            the test switch and the rules of the present modes, in plain words
"""
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

GSC_INT_MAX = 2147483647
CURSED = ("sat_zm_category_r_mod", "sat_zm_category_r_mod_survival")   # gametypes where level.bw_cursed is set
IMAGE_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")
NUMBER_RE = re.compile(r"^-?\d{1,9}(\.\d{1,6})?$")
NAME_MAX, DESC_MIN, DESC_MAX, ID_MAX = 32, 10, 220, 24


class Problem(tuple):
    """(level, where, message) + field / why / fix / repair"""

    def __new__(cls, level, where, message, field="", why="", fix="", repair=None):
        self = tuple.__new__(cls, (level, where, message))
        self.field, self.why, self.fix, self.repair = field, why or message, fix, repair
        return self

    @property
    def level(self):
        return self[0]

    @property
    def where(self):
        return self[1]

    @property
    def message(self):
        return self[2]

    def row(self):
        return {"level": self[0], "where": self[1], "field": self.field, "why": self.why, "fix": self.fix,
                "message": self[2], "repair": self.repair}

    def line(self):
        return "%s  %s  %s: %s%s" % (self[0], self[1], self.field or "-", self.why, "  ->  " + self.fix if self.fix else "")


def problem(level, where, field, why, fix="", repair=None, message=None):
    return Problem(level, where, message or ("%s: %s" % (field, why) if field else why), field, why, fix, repair)


def errors(probs):
    return [p for p in probs if p[0] == "ERROR"]


# ===================================================================================================== rule helpers
def num(rules, key, default=0):
    """the number the script gets for a rule (getdvarint / getdvarfloat); a missing or broken value = its default"""
    v = rules.get(key)
    if v is None or v == "":
        return default
    try:
        f = float(str(v))
    except ValueError:
        return default
    if f != f or f in (float("inf"), float("-inf")):
        return default
    return int(f) if f == int(f) else f


def on(rules, key):
    return num(rules, key) >= 1


# ===================================================================================================== limits
# One rule by itself. (rule, is it wrong?, why, fix, repair value)
LIMITS = [
    ("bw_p2_maxz", lambda v: 1 <= v <= 3, "the script turns 1, 2 and 3 into 4 zombies (parity2_qol.gsc:112)",
     "0 = BO7's own number, else 4 to 24", "4"),
    ("bw_bf_hunt_scale", lambda v: 1 <= v <= 100,
     "the script only makes the Hunter bigger: 1 to 100 does nothing (bf_modes.gsc:765)", "0 = normal size, else 101 to 300",
     "0"),
    ("bw_rule_start_round", lambda v: v == 1, "round 1 is where every match starts: the script skips it (rules.gsc:409)",
     "0, or 2 and up", "0"),
]

# A rule that does nothing without another one. (rule, needed text, needed?, level, why, fix, repair)
NEEDS = [
    ("bw_bf_teams", lambda r: on(r, "bw_bf_lockdown"), "ERROR", "teams only exist in LOCKDOWN (bf_modes.gsc:245)",
     "switch bw_bf_lockdown on, or set the teams to 0", {"bw_bf_teams": "0"}),
    ("bw_bf_hunt_scale", lambda r: on(r, "bw_bf_hunt"), "ERROR", "there is no Hunter without bw_bf_hunt (bf_modes.gsc:61)",
     "switch bw_bf_hunt on, or set the size to 0", {"bw_bf_hunt_scale": "0"}),
    ("bw_p2_ending", lambda r: on(r, "bw_p2_goal"), "ERROR",
     "the match only ends after the TEAM GOAL, and there is no goal: it would never end (parity2_luck.gsc:514, 587)",
     "pick a TEAM GOAL (bw_p2_goal), or switch the ending off", {"bw_p2_ending": "0"}),
]
HERO_NUMBERS = ("bw_ha_villain_from", "bw_ha_villain_hp", "bw_ha_villain_pts", "bw_ha_ult_kill")
GOAL_ROUND = {4: 20, 5: 30, 6: 50}
GOAL_ESSENCE = {1: 50000, 2: 100000, 3: 250000}


def _relics(rules):
    return [k for k in ("bw_relic_broke", "bw_relic_lowhp", "bw_relic_slow") if on(rules, k)]


# Two rules that fight. (name, test, field, level, why, fix, repair)
CONFLICTS = [
    ("knife and gun ladder", lambda r: on(r, "bw_knife_only") and (on(r, "bw_gungame") or on(r, "bw_sw_gauntlet")),
     "bw_knife_only", "ERROR",
     "Knife only takes every gun away four times a second, so the gun ladder can never go on (menu.gsc:728)",
     "take Knife only or the gun ladder out", {"bw_knife_only": "0"}),
    ("two gun ladders", lambda r: on(r, "bw_gungame") and on(r, "bw_sw_gauntlet"), "bw_gungame", "ERROR",
     "the Star Wars ladder switches the BO7 ladder off (weapons.gsc:753)", "keep one of the two ladders", {"bw_gungame": "0"}),
    ("god mode and dying rules", lambda r: on(r, "bw_godmode") and (on(r, "bw_rule_hardcore") or on(r, "bw_rule_vampire")),
     "bw_godmode", "WARN", "God mode wins: Hardcore and Vampire can not hurt anybody", "take God mode out", {"bw_godmode": "0"}),
    ("no regen and fast regen", lambda r: on(r, "bw_fast_regen") and (on(r, "bw_rule_hardcore") or on(r, "bw_rule_vampire")),
     "bw_fast_regen", "WARN", "Hardcore / Vampire stop healing, so Fast regen does nothing (rules.gsc:358)",
     "take Fast regen out", {"bw_fast_regen": "0"}),
    ("ammo rules with a knife", lambda r: on(r, "bw_knife_only") and (on(r, "bw_inf_ammo") or on(r, "bw_round_ammo")
                                                                      or on(r, "bw_rule_headshots")),
     "bw_knife_only", "WARN", "with Knife only nobody has a gun: ammo rules and Headshots only do nothing",
     "take the ammo / headshot rules out", {"bw_inf_ammo": "0", "bw_round_ammo": "0", "bw_rule_headshots": "0"}),
    ("refill and endless ammo", lambda r: on(r, "bw_inf_ammo") and on(r, "bw_round_ammo"), "bw_round_ammo", "WARN",
     "ammo never runs out, so the refill every round does nothing", "take the refill out", {"bw_round_ammo": "0"}),
    ("start broke with start points", lambda r: on(r, "bw_relic_broke") and on(r, "bw_start_points"), "bw_start_points", "WARN",
     "the relic Start broke wins in Cursed: the start points are not paid (modes.gsc:718)", "keep one of the two",
     {"bw_start_points": "0"}),
]


def label_of(cat, key):
    return (cat.get(key) or {}).get("label") or key


def check_rules(rules, own, where, cat, template=None, plain=None):
    """problems of the rules a mode REALLY sets. rules = all of them (plain base first), own = the ones it names itself:
    only those are blamed, a base value nobody chose is not an error"""
    out = []

    def add(level, key, why, fix, repair=None):
        out.append(problem(level, where, key, why, fix, {"rules": repair} if repair else None,
                           "%s (%s): %s" % (label_of(cat, key), key, why)))

    for key, bad, why, fix, value in LIMITS:
        if key in own and bad(num(rules, key)):
            add("ERROR", key, why, fix, {key: value})
    for key, have, level, why, fix, repair in NEEDS:
        if key in own and on(rules, key) and not have(rules):
            add(level, key, why, fix, repair)
    if on(rules, "bw_bf_teams") and on(rules, "bw_bf_lockdown") and "bw_bf_teams" in own:
        pass  # needs 2 players: said in the rule's own text, it is how the mode is meant
    if not on(rules, "bw_hero_assault"):
        for key in HERO_NUMBERS:
            if key in own:
                add("WARN", key, "only HERO ASSAULT reads this (heroassault.gsc:174)", "switch bw_hero_assault on, or take it out")
    if "bw_par_chaos_s" in own and num(rules, "bw_par_mutators") not in (1, 3, 9):
        add("WARN", "bw_par_chaos_s", "only the CHAOS mutator uses this time (parity_modes.gsc:270)",
            "set bw_par_mutators to CHAOS, both or random, or take the time out")
    for key in _relics(rules):
        if key in own and template not in CURSED:
            add("ERROR", key, "relics only work in Cursed. In any other mode this one only lowers the XP (menu.gsc:764-772)",
                "start the mode from Cursed (template), or take the relic out", {key: "0"})
    start, goal = num(rules, "bw_rule_start_round"), num(rules, "bw_p2_goal")
    if goal in GOAL_ROUND and start >= GOAL_ROUND[goal]:
        add("ERROR", "bw_rule_start_round", "the match would start at round %d, past the goal round %d: the goal is reached at once"
            % (start, GOAL_ROUND[goal]), "start below round %d or pick a later goal" % GOAL_ROUND[goal])
    if goal in GOAL_ESSENCE:
        have = num(rules, "bw_start_points") + (min(start * 1000, 100000) if start > 1 else 0)
        if have >= GOAL_ESSENCE[goal]:
            add("ERROR", "bw_start_points", "one player starts with %d Essence, the goal is %d: it is reached at once" % (
                have, GOAL_ESSENCE[goal]), "give less at the start or pick a bigger goal")
    for _name, test, key, level, why, fix, repair in CONFLICTS:
        if test(rules) and any(k in own for k in repair) | (key in own):
            rep = {k: v for k, v in repair.items() if on(rules, k)}
            add(level, key, why, fix, rep)
    return out


# ===================================================================================================== names, text, picture
def check_id(where, value, field="id"):
    if re.fullmatch(r"[a-z][a-z0-9_]{1,23}", str(value or "")):
        return []
    from_name = safe_id(value)
    return [problem("ERROR", where, field, "id must be 2-24 small letters / digits / _ (starting with a letter)",
                    "for example '%s'" % from_name, {"id": from_name},
                    "id must be 2-24 small letters / digits / _ (starting with a letter)")]


def safe_id(text, used=()):
    """an id the game can use, made from any name: small letters / digits / _, a letter first, at most 24, not in used"""
    s = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_") or "mode"
    if not s[0].isalpha():
        s = "m_" + s
    s = s[:ID_MAX].strip("_")
    if len(s) < 2:
        s += "_1"
    base, n = s, 2
    while s in used:
        tail = "_%d" % n
        s = base[:ID_MAX - len(tail)].rstrip("_") + tail
        n += 1
    return s


def safe_name(text, used=()):
    """a name nobody uses yet ('Gun Gauntlet' -> 'Gun Gauntlet 2'), at most 32 characters"""
    base = str(text or "").strip()[:NAME_MAX].strip() or "New mode"
    low = {str(u).strip().lower() for u in used}
    s, n = base, 2
    while s.lower() in low:
        tail = " %d" % n
        s = base[:NAME_MAX - len(tail)].rstrip() + tail
        n += 1
    return s


def check_texts(where, name, desc, name_field="name", desc_field="description"):
    out = []
    name, desc = (name or "").strip(), (desc or "").strip()
    if not 2 <= len(name) <= NAME_MAX:
        out.append(problem("ERROR", where, name_field, "name must be 2-32 characters (now %d)" % len(name), "a shorter name"
                           if len(name) > NAME_MAX else "type a name", {"name": name[:NAME_MAX].strip()} if len(name) > NAME_MAX
                           else None, "name must be 2-32 characters"))
    if not DESC_MIN <= len(desc) <= DESC_MAX:
        out.append(problem("ERROR", where, desc_field, "description must be 10-220 characters (now %d)" % len(desc),
                           "%d characters less" % (len(desc) - DESC_MAX) if len(desc) > DESC_MAX else "say in one line what the mode is",
                           None, "description must be 10-220 characters (now %d)" % len(desc)))
    for field, s in ((name_field, name), (desc_field, desc)):
        if any(ord(c) < 32 for c in s):
            out.append(problem("ERROR", where, field, "no line breaks / control characters in the name or description",
                               "write it in one line", None, "no line breaks / control characters in the name or description"))
        elif any(ord(c) > 126 for c in s):
            bad = "".join(sorted({c for c in s if ord(c) > 126}))[:12]
            out.append(problem("WARN", where, field, "BO7 may show a box for: %s" % bad, "use plain English letters", None,
                               "non-English characters may show as boxes in BO7"))
        if re.search(r"\^(?![0-9])", s):
            out.append(problem("WARN", where, field, "^ starts a color code in BO7 (^1 to ^9): the next letter would vanish",
                               "take the ^ out"))
    return out


def picture_size(path):
    """(width, height) of a png / jpg / tga, None when the file is not a picture"""
    try:
        with open(path, "rb") as fh:
            b = fh.read(65536)
    except OSError:
        return None
    if b[:8] == b"\x89PNG\r\n\x1a\n" and len(b) >= 24:
        return struct.unpack(">II", b[16:24])
    if path.lower().endswith(".tga") and len(b) >= 18:
        return struct.unpack("<HH", b[12:16])
    if b[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF:
                return None
            k, n = b[i + 1], struct.unpack(">H", b[i + 2:i + 4])[0]
            if 0xC0 <= k <= 0xCF and k not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", b[i + 5:i + 9])
                return w, h
            i += 2 + n
    return None


def picture_files(folder):
    """{name without ending: path} of the pictures the mod can show"""
    out = {}
    try:
        for f in os.listdir(folder):
            stem, ext = os.path.splitext(f)
            if ext.lower() in (".png", ".jpg", ".tga"):
                out[stem] = os.path.join(folder, f)
    except OSError:
        pass
    return out


def check_picture(where, name, pictures, folder="mods\\blackwing_menu\\images", field="image"):
    if not name:
        return []
    msg = "picture '%s' is not in %s" % (name, folder)
    if not IMAGE_RE.match(str(name)):
        return [problem("ERROR", where, field, "a picture name is 1-64 letters / digits / _ , without folder and ending",
                        "for example bw_mode_%s" % safe_id(os.path.splitext(os.path.basename(str(name)))[0]), {"image": ""}, msg)]
    if name not in pictures:
        near = [p for p in pictures if name.lower() in p.lower() or p.lower() in name.lower()][:3]
        return [problem("ERROR", where, field, "there is no picture '%s' in %s" % (name, folder),
                        ("did you mean %s? " % ", ".join(near) if near else "") + "empty = BO7's own picture", {"image": ""}, msg)]
    path = pictures[name] if isinstance(pictures, dict) else None
    if path:
        size = picture_size(path)
        if not size or not size[0] or not size[1]:
            return [problem("ERROR", where, field, "the file of picture '%s' is broken or not a picture" % name,
                            "make the picture again, or leave it empty", {"image": ""})]
        if max(size) > 4096:
            return [problem("WARN", where, field, "picture '%s' is %d x %d: too big for a menu card" % (name, size[0], size[1]),
                            "1024 x 576 is enough")]
    return []


# ===================================================================================================== rule sets
def usable(rows, stats):
    return [r for r in rows or [] if (stats.get(r.get("stat")) or {}).get("gsc")]


def whole(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def check_blocks(rs, blocks, stats, price_fn, weapons=()):
    """the checks between blocks (one field alone is checked by mode_blocks.check_field): what can never happen in the game.
    blocks = {name: block with its defaults filled in}"""
    out = []
    rid = rs.get("id") or "?"

    def add(level, block, field, why, fix, repair=None):
        out.append(problem(level, "%s/%s" % (rid, block), field, why, fix, {"block": block, "set": repair} if repair else None))

    eco, shop, wv, pk, mt = (blocks[b] for b in ("economy", "shop", "waves", "pick3", "meta"))
    live = {b: bool(blocks[b].get("on")) for b in ("economy", "shop", "waves", "pick3", "meta")}
    cur = eco.get("currency") if live["economy"] else "points"
    n = lambda bl, k: whole(bl.get(k)) or 0  # noqa: E731
    waves = live["waves"] and bool(wv.get("bosses"))

    # --- money
    if live["economy"]:
        if cur == "points" and n(eco, "cap"):
            add("WARN", "economy", "cap", "a cap only works for ammo and for a counter, never for points", "set it to 0", {"cap": 0})
        if eco.get("stock_points") != "convert" and n(eco, "convert_per") not in (0, 10):
            add("WARN", "economy", "convert_per", "only used when the stock points are converted", "set Stock points payout to convert")
        if n(eco, "points_hold") and eco.get("stock_points") != "off":
            add("WARN", "economy", "points_hold", "only used when the stock points payout is off", "set Stock points payout to off")
        if n(eco, "per_boss") and not waves:
            add("WARN", "economy", "per_boss", "there is no boss without the Boss waves block: never paid", "switch Boss waves on")
        if cur in ("ammo", "counter") and live["shop"] and not any(
                n(eco, k) for k in ("start", "per_kill", "per_kill_round", "per_headshot", "per_round", "round_grow", "per_boss")) \
                and eco.get("stock_points") != "convert":
            add("ERROR", "economy", "per_kill", "nobody can ever earn any %s, so nothing in the shop can be bought"
                % (eco.get("label") or cur), "pay something per kill, per round or at the start")
        w = str(eco.get("weapon") or "")
        if cur == "ammo" and w not in ("", "spawn") and weapons and w not in weapons and w + "_mp" not in weapons:
            add("WARN", "economy", "weapon", "'%s' is not in our list of BO7 guns: if BO7 does not have it, nobody gets a gun" % w,
                "'spawn', or a name like sat_pi_alcor")
    cap = n(eco, "cap") if live["economy"] and cur in ("ammo", "counter") else 0

    # --- shop, cards and meta upgrades that can not work
    lists = (("shop", shop.get("items"), "step", "max"), ("pick3", pk.get("pool"), "value", None),
             ("meta", mt.get("upgrades"), "step", "max"))
    for b, rows, _amount, _mx in lists:
        if not live[b]:
            continue
        for i, row in enumerate(rows or [], 1):
            st, tag = row.get("stat"), "row %d (%s)" % (i, row.get("id") or "?")
            if st == "start_bonus" and b != "meta":
                add("ERROR", b, tag, "Starting currency is paid once, before anybody can buy or pick: it does nothing here",
                    "use it in Meta progression, or take another stat")
            if st in ("boss_damage_pct", "wave_refund") and not waves:
                add("WARN", b, tag, "%s needs the Boss waves block" % (stats.get(st) or {}).get("label", st), "switch Boss waves on")
            if st == "currency_cap" and not cap:
                add("WARN", b, tag, "there is no cap to raise (economy cap 0, or the currency is points)", "set a cap, or take another stat")
            if st == "mag_topup" and cur == "ammo":
                pass  # bullets into the clip are extra bullets: that is what the item is for
    if live["shop"]:
        room = cap + sum((whole(r.get("step")) or 0) * (whole(r.get("max")) or 0)
                         for r in shop.get("items") or [] if r.get("stat") == "currency_cap")
        for i, row in enumerate(shop.get("items") or [], 1):
            p, mx, grow = whole(row.get("price")), whole(row.get("max")), whole(row.get("grow"))
            if p is None or mx is None or grow is None or not 1 <= mx <= 50:
                continue
            tag = "row %d (%s)" % (i, row.get("id") or "?")
            prices = [price_fn(p, row.get("curve"), grow, lv) for lv in range(mx)]
            if prices[-1] > GSC_INT_MAX:
                lv = next(k for k, x in enumerate(prices) if x > GSC_INT_MAX)
                add("ERROR", "shop", tag, "the price of level %d is more than a game number can hold (%d): it turns negative = free"
                    % (lv + 1, GSC_INT_MAX), "a smaller Grow, or at most %d levels" % lv)
            elif cap and prices[0] > room:
                add("ERROR", "shop", tag, "costs %d, but nobody can hold more than %d" % (prices[0], room), "a lower price or a higher cap")
            elif cap and prices[-1] > room:
                lv = next(k for k, x in enumerate(prices) if x > room)
                add("WARN", "shop", tag, "from level %d on it costs more than the most anybody can hold (%d)" % (lv + 1, room),
                    "a smaller Grow, fewer levels or a higher cap")

    # --- boss waves
    if live["waves"]:
        frozen = cur == "points" and bool(wv.get("no_wall_buys"))
        if wv.get("lose") == "down_if_broke" and frozen:
            add("ERROR", "waves", "lose", "the points are frozen (= 0) in the wave, and 'out of currency = down' looks at them: the whole "
                "team goes down 1.5 seconds after every boss wave starts", "switch 'Points frozen' off, or the lose rule to none",
                {"lose": "none"})
        if live["economy"] and eco.get("stock_points") == "off" and cur != "points" and wv.get("no_wall_buys"):
            pass  # points are held anyway: freezing them again changes nothing
        late = n(wv, "boss_count") + n(wv, "boss_grow") * max(0, (60 - n(wv, "first")) // max(1, n(wv, "every")))
        if late > 24:
            add("WARN", "waves", "boss_grow", "by round 60 a wave has %d bosses; BO7 has room for about 24 enemies at once and one boss "
                "comes every 3 seconds" % late, "a smaller 'bosses each later wave'")
        if n(wv, "every") == 1 and not wv.get("hold_round"):
            add("WARN", "waves", "every", "a wave every round, but a new one only starts when the last boss is dead: some are left out",
                "let the round wait for the boss (hold_round), or use every 2 or more")
    if live["pick3"] and len(usable(pk.get("pool"), stats)) < 3 <= len(pk.get("pool") or []):
        add("ERROR", "pick3", "pool", "only %d cards work in the game (at least 3 are needed), so an offer never comes"
            % len(usable(pk.get("pool"), stats)), "add cards with a stat the script can do")
    if live["meta"]:
        ways = [n(mt, "per_rounds") and n(mt, "every_rounds")] + ([n(mt, "per_boss"), n(mt, "per_wave")] if waves else [])
        if not any(ways) and any(n(mt, k) for k in ("per_boss", "per_wave", "per_rounds")):
            add("ERROR", "meta", "per_boss", "no way to earn tokens: bosses and waves need the Boss waves block, rounds need 'every N rounds'",
                "switch Boss waves on, or give tokens every N rounds")
        if n(mt, "per_rounds") and not n(mt, "every_rounds"):
            add("WARN", "meta", "per_rounds", "never paid: 'Every N rounds' is 0", "set Every N rounds to 5 for example", {"every_rounds": 5})
        if mt.get("upgrades") and not usable(mt.get("upgrades"), stats):
            add("ERROR", "meta", "upgrades", "none of these upgrades works in the game yet", "take a stat the script can do")
    if live["shop"] and shop.get("items") and not usable(shop.get("items"), stats):
        add("ERROR", "shop", "items", "none of these items works in the game yet", "take a stat the script can do")
    return out


# ===================================================================================================== test switch / release
def kronos_dir():
    env = os.environ.get("BW_MODEMAKER_KRONOS")
    if env:
        return env
    try:
        import bw_paths
        return bw_paths.kronos()
    except Exception:  # noqa: BLE001 - tool copied without bw_paths
        return os.path.join(os.path.dirname(os.path.dirname(HERE)), "cod25", "kronos")


def test_switch(kronos=None):
    """{on, mode, name, n, asked, file, broken}: what the mode test switch file says right now"""
    p = os.path.join(kronos or kronos_dir(), "blackwing_modetest", "settings.json")
    out = {"on": False, "mode": "", "name": "", "n": 0, "asked": "", "file": p, "broken": False}
    if not os.path.isfile(p):
        return out
    out["on"] = True   # the file alone is enough: the game script opens it at every match
    try:
        with open(p, encoding="utf-8-sig") as fh:
            v = (json.load(fh) or {}).get("values") or {}
        out.update(mode=str(v.get("mode") or ""), name=str(v.get("name") or ""), n=whole(v.get("n")) or 0,
                   asked=str(v.get("asked") or ""))
        out["broken"] = not out["mode"]
    except (OSError, ValueError, AttributeError):
        out["broken"] = True
    return out


def switch_words(sw):
    if not sw["on"]:
        return "TEST SWITCH IS OFF. Matches are normal."
    if sw["broken"]:
        return "TEST SWITCH IS ON, but its file is broken. Switch it off."
    return "TEST SWITCH IS ON: every match now plays '%s'. Switch it off before you give the mod to anybody." % (sw["name"] or sw["mode"])


def release_problems(kind="release", kronos=None):
    """may this leave the PC? kind = 'release' (zip, export for another game: blocked) or 'mod' (own game: only said)"""
    sw = test_switch(kronos)
    if not sw["on"]:
        return []
    who = sw["name"] or sw["mode"] or "broken file"
    if kind == "mod":
        return [problem("WARN", "test switch", "modetest", "the test switch is ON (%s): your matches play that mode until you switch it off"
                        % who, "Test in BO7 > Switch the test OFF", {"switch": "off"})]
    return [problem("ERROR", "test switch", "modetest", "the test switch is ON (%s). Nothing is given out while it is on" % who,
                    "Test in BO7 > Switch the test OFF, then do it again", {"switch": "off"})]


def main(_argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    print(switch_words(test_switch()))
    import mode_build
    data = mode_build.load_data()
    probs = mode_build.validate(data)
    for p in probs:
        print(p.line() if isinstance(p, Problem) else p)
    print("%d modes, %d errors, %d notes" % (len(data["modes"]), len(errors(probs)), len(probs) - len(errors(probs))))
    return 1 if errors(probs) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
