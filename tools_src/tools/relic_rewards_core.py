r"""relic_rewards_core.py - the relic TIER REWARDS (every 3 relic points = the next tier) as a list you can edit (12-02).

Data: data\relics\rewards.json. From it this makes:
  gsc_src\zm_blackwing_parity_holocrons.gsc   the block between the two BW TIER REWARDS lines (what each tier gives)
  lua\blackwing_menu_post.lua                 HOLO_TIER_REWARDS (the texts on the relic page and in F7)

    py -3.12 tools\relic_rewards_core.py check     validate + compile in a temp folder, change nothing
    py -3.12 tools\relic_rewards_core.py write     back up, then write both (refused while BO7 runs)
After write: gsc_bundle.py install, gsc_pool_check.py --quiet, release_check.py (the Relic Maker does all of it).
Tiers 1-3 are BO7's own rewards and stay as they are.
"""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import relic_maker_core as RM  # noqa: E402

JSON = os.path.join(RM.RELIC_DIR, "rewards.json")
GSC = os.path.join(RM.MOD, "gsc_src", "zm_blackwing_parity_holocrons.gsc")
LUA = RM.LUA_MENU
A, B = "    // <BW TIER REWARDS> made by tools\\relic_rewards_core.py from data\\relics\\rewards.json: edit that, not these lines\n", "    // </BW TIER REWARDS>\n"
POINTS_PER_TIER, MAX_TIERS = 3, 300
BO7_TIERS = ["Golden Armor (BO7's relics only)", "Ultra Weapon Rarity (BO7's relics only)", "Pack-a-Punch IV (BO7's relics only)"]
# type -> label, level field, nothing-value, kind (mult / int / flag), lowest, highest, text
TYPES = {
    "points_mult": ("Points x", "bw_ph_mult", "1.0", "mult", 1.1, 25, "Points x%s"),
    "damage_pct": ("Guns do n% more damage", "bw_ph_dm", "1.0", "pct", 5, 1000, "Your guns do %d%% more damage"),
    "speed_pct": ("Move n% faster", "bw_ph_rspd", "1.0", "pct", 1, 50, "You move %d%% faster"),
    "health": ("Extra max health", "bw_ph_rhp", None, "int", 10, 1000, "+%d max health"),
    "perks": ("Free random perks at the start (total)", "bw_ph_rperk", None, "int", 1, 12, "%d free random perks"),
    "pap": ("Start with Pack-a-Punch level", "bw_ph_rpap", None, "int", 1, 3, "Start with Pack-a-Punch level %d"),
    "powerups": ("Random power-ups every round", "bw_ph_rpu", None, "int", 1, 4, "%d power-ups every round"),
    "essence": ("Essence every round", "bw_ph_ress", None, "int", 50, 10000, "%d Essence every round"),
    "kill_heal": ("Every kill heals n health", "bw_ph_rheal", None, "int", 1, 100, "Every kill heals you %d"),
    "instakill": ("Insta-Kill seconds every round", "bw_ph_rik", None, "int", 5, 60, "Insta-Kill for %d s every round"),
    "max_ammo": ("Max Ammo every round", "bw_ph_rammo", None, "flag", 1, 1, "Max Ammo every round"),
    "armor": ("Start with full armor", "bw_ph_rarm", None, "flag", 1, 1, "Start with full armor"),
    "armor_refill": ("Armor refilled every round", "bw_ph_rref", None, "flag", 1, 1, "Your armor is refilled every round"),
}


def load():
    with open(JSON, encoding="utf-8-sig") as fh:
        return json.load(fh)


def save(R):
    RM.write(JSON, json.dumps(R, indent=1) + "\n")


def auto_text(typ, value):
    t = TYPES[typ]
    if t[3] == "flag":
        return t[6]
    if typ == "perks" and int(value) == 1:
        return "One free random perk"
    if typ == "powerups" and int(value) == 1:
        return "A random power-up every round"
    return t[6] % (("%g" % value) if t[3] == "mult" else int(value))


def validate(R):
    """(errors, notes)"""
    errs, notes, best = [], [], {}
    rows = R.get("tiers") or []
    if not 1 <= len(rows) <= MAX_TIERS - 3:
        errs.append("between 4 and %d tiers" % MAX_TIERS)
    for i, r in enumerate(rows):
        n = i + 4
        t = TYPES.get(r.get("type"))
        if not t:
            errs.append("tier %d: unknown reward %r" % (n, r.get("type")))
            continue
        v = r.get("value")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not t[4] <= v <= t[5] or (t[3] != "mult" and v != int(v)):
            errs.append("tier %d: %s must be %g to %g" % (n, t[0], t[4], t[5]))
            continue
        s = r.get("text") or ""
        if not 1 <= len(s) <= 54 or any(c in s for c in '"\\\r\n{}'):
            errs.append("tier %d: the text must be 1 to 54 normal characters" % n)
        if r["type"] in best and best[r["type"]] >= v:
            notes.append("tier %d gives nothing new: an earlier tier already gives %s" % (n, auto_text(r["type"], best[r["type"]])))
        best[r["type"]] = max(v, best.get(r["type"], v))
    return errs, notes


def gsc_block(R):
    out = [A]
    for _l, f, zero, _k, _lo, _hi, _t in TYPES.values():
        out.append("    level.%s = %s;\n" % (f, zero or "level.bw_hz"))
    best = {}
    for i, r in enumerate(R["tiers"]):
        t, v = TYPES[r["type"]], r["value"]
        if best.get(r["type"], -1) >= v:
            continue
        best[r["type"]] = v
        num = "%.2f" % v if t[3] == "mult" else "%.2f" % (1 + v / 100.0) if t[3] == "pct" else "%d" % v
        out.append("    if (level.bw_ph_tier >= %d)\n    {\n        level.%s = %s;\n    }\n" % (i + 4, t[1], num))
    return "".join(out) + B


def put_gsc(src, R):
    if src.count(A) != 1 or src.count(B) != 1:
        raise ValueError("the BW TIER REWARDS lines are missing in " + os.path.basename(GSC))
    i, j = src.index(A), src.index(B) + len(B)
    return src[:i] + gsc_block(R) + src[j:]


def put_lua(src, R):
    i = src.index("  local HOLO_TIER_REWARDS = {\n")
    j = src.index("  }\n", i) + 4
    rows = BO7_TIERS + [r["text"] for r in R["tiers"]]
    return src[:i] + "  local HOLO_TIER_REWARDS = {\n" + "".join('    "%s",\n' % s for s in rows) + "  }\n" + src[j:]


def build(write=False, say=print):
    import relic_hunt_core as RH
    R = load()
    errs, notes = validate(R)
    for n in notes:
        say("note  " + n)
    if errs:
        say("FAIL  rewards: " + "; ".join(errs[:6]))
        return False
    g0, l0 = RM.read(GSC), RM.read(LUA)
    g, lt = put_gsc(g0, R), put_lua(l0, R)
    with tempfile.TemporaryDirectory(prefix="bw_rew_") as t:
        p = os.path.join(t, os.path.basename(GSC))
        RM.write(p, g)
        ok, det = RM.compile_gsc(p, t)
        q = os.path.join(t, "menu.lua")
        RM.write(q, lt)
        ok2, det2 = RM.lua_compiles(q)
    say("%s  reward script compiles: %s" % ("PASS" if ok else "FAIL", det))
    say("%s  menu with %d tier texts compiles %s" % ("PASS" if ok2 else "FAIL", len(R["tiers"]) + 3, det2))
    if not (ok and ok2) or not write:
        return bool(ok and ok2)
    if RH.bo7_running():
        say("STOP  BO7 is running: nothing written. Close it and press the button again.")
        return False
    if g == g0 and lt == l0:
        say("written: no change")
        return True
    say("backup: " + RM.backup([GSC, LUA], "tier rewards"))
    if g != g0:
        RM.write(GSC, g)
    if lt != l0:
        RM.write(LUA, lt)
    say("written: " + ", ".join(os.path.basename(p) for p, c in ((GSC, g != g0), (LUA, lt != l0)) if c))
    return True


def main(argv):
    if argv[:1] in (["check"], ["write"]):
        return 0 if build(argv[0] == "write") else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
