"""Blackwing BO7 PERK SWEEP: poi_reg.log or results.json -> markdown tables, failures first.

    py -3 perktest_report.py                      (last sweep in cod25\\poi_reg.log, else kronos\\blackwing_perktest_out\\results.json)
    py -3 perktest_report.py --json [<file>]      (read the results file instead of the log)
    py -3 perktest_report.py --log <poi_reg.log>
    py -3 perktest_report.py --out report.md      (write instead of print)
    py -3 perktest_report.py --coverage           (only the coverage table: which effects are really measured)
    py -3 perktest_report.py --fx                 (12-01 PERK SWEEP v2: only the per-perk table perk -> tested -> verdict)

Lines come from scripts\\zm_blackwing_perktest.gsc:
  "<perk_id> <name> L1 V v | L6 V v | <effect> base b L1 v .. L6 v LEVELS PASS|STEP|FLAT|FAIL|SKIP | L1 '..' L6 '..' NOTE .."
  "AUG <item> slot<N> <major|minor|extra|full|augoff|auglevel> <name> PASS|FAIL|SKIP <baseline> -> <measured> (detail)"
  "FX p<idx>:<id> PASS|FAIL|NOSCRIPT|SKIP site=K|D|H|P t=<trigger> e=<effect> fired=0|1 ran=1|0|inline|cont|- lv=<..>
       how=real|forced|..|fixture | <name> | <detail>"            (12-01: kind 20 = fx engine, one per perk)
  "FXSETUP hook PASS|FAIL bw_fx_hook='wrapped' ..."             (player-damage hook status)
LEVELS: PASS = up at every level; STEP = up overall but some levels equal; FLAT = Lv.6 same as Lv.1; FAIL = Lv.1 shows no
effect, or a level is lower than the one before.
"""
import json
import os
import re
import sys

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    ROOT = bw_paths.cod25()
except ImportError:
    ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25")
DEF_LOG = os.path.join(ROOT, "poi_reg.log")
DEF_JSON = os.path.join(ROOT, "kronos", "blackwing_perktest_out", "results.json")
PREFIX = "k1 mod: perktest: "

LEVEL_RE = re.compile(r"^(?P<id>\S+) (?P<name>.+?) L1 (?P<l1>PASS|FAIL|SKIP) (?P<l1v>\S+) \| L6 (?P<l6>PASS|FAIL|SKIP) (?P<l6v>\S+) \| (?P<rest>.*)$")
REST_RE = re.compile(r"^(?P<effect>.+?) base (?P<base>\S+) L1 (?P<v1>\S+) L2 (?P<v2>\S+) L3 (?P<v3>\S+) L4 (?P<v4>\S+) L5 (?P<v5>\S+) "
                     r"L6 (?P<v6>\S+) LEVELS (?P<lv>\S+)(?P<tail>.*)$")
AUG_RE = re.compile(r"^AUG (?P<item>\S+) slot(?P<slot>\S+) (?P<label>\S+) (?P<name>.+?) (?P<v>PASS|FAIL|SKIP) (?P<base>\S+) -> (?P<meas>\S+)(?: \((?P<det>.*)\))?$")
FX_RE = re.compile(r"^FX (?P<id>p(?P<idx>\d+):\S+) (?P<v>PASS|FAIL|NOSCRIPT|SKIP) site=(?P<site>\S+) t=(?P<t>-?\d+) e=(?P<e>-?\d+) "
                   r"fired=(?P<fired>\S+) ran=(?P<ran>\S+) lv=(?P<lv>\S+) how=(?P<how>\S+) \| (?P<name>.*?) \| (?P<det>.*)$")
RANK = {"FAIL": 0, "FLAT": 1, "STEP": 2, "SKIP": 3, "NOSCRIPT": 3, "PASS": 4}
SITE_NAME = {"K": "kill", "D": "hit dealt", "H": "hit taken", "P": "state / round"}
# the 17 old effect kinds + kind 20 (12-01 fx engine: own trigger x effect per perk, data\perks\perks.json "fx")
KIND_NAME = {1: "speed", 2: "points/kill", 3: "points/5 kills", 4: "heal/kill", 5: "ammo/kill", 6: "round refill",
             7: "max health", 8: "second wind", 9: "dying wish", 10: "cloak", 11: "supply drop", 12: "zap",
             13: "damage", 14: "interest", 15: "lottery", 16: "cooldown cut", 17: "regen", 20: "fx trigger+effect"}
PERKS_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "perks", "perks.json")


def perks_table(path=None):
    """[{idx, id, name, kind, trigger, effect}] from data\\perks\\perks.json ([] when missing)"""
    try:
        with open(path or PERKS_JSON, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return []
    rows = d.get("perks", d) if isinstance(d, dict) else d
    out = []
    for r in rows:
        fx = r.get("fx") or {}
        out.append({"idx": int(r.get("idx", -1)), "id": r.get("id", ""), "name": r.get("name", ""),
                    "kind": int(r.get("kind", 0) or 0), "trigger": fx.get("trigger", ""), "effect": fx.get("effect", "")})
    return out

COVERAGE = [
    # kind, effect, how it is measured, REAL / FIELD
    (1, "move speed", "bw_p_speed_last = the scale the perks loop passes to setmovespeedscale (no speed getter exists in our builtins)", "FIELD"),
    (2, "points per kill", "Essence before / after 1 kill counted in through bw_p_kill_q (the on_ai_killed counter); SETUP checks one real kill", "REAL"),
    (3, "points every 5 kills", "Essence before / after 5 counted kills", "REAL"),
    (4, "heal per kill", "health at 40% -> after 2 counted kills (god mode off < 1.5 s, zombies ignore the host)", "REAL"),
    (5, "ammo per kill", "clip set to 1 -> clip after 2 counted kills (getweaponammoclip)", "REAL"),
    (6, "round refill", "Essence from the round-end pay after a 'between_round_over' notify", "REAL"),
    (7, "max health", "player.maxhealth", "REAL"),
    (8, "second wind", "health set to 30% -> healed to full by the perks loop (cooldown field zeroed first)", "REAL"),
    (9, "dying wish", "health set to 15% -> berserk on (bw_p_dying_on) + full health", "REAL"),
    (10, "cloak", "the perks loop's own still timer (bw_p_still_ms) when it cloaks; ignoreme is forced by bw_ignoreme during the sweep", "FIELD"),
    (11, "supply drop", "drop forced (bw_supply_next = 1); measured = the cooldown it sets + the drop message", "FIELD"),
    (12, "zap", "zombies near the host set to 1000 hp, zap forced; zaps/min from the cooldown it sets + damage per hit read off the zombie", "REAL"),
    (13, "damage", "a zombie set to 1000 hp with its scale mark cleared; the perks loop divides its health: 1000 / hp after", "REAL"),
    (14, "interest", "5000 Essence banked, Essence from the round-end pay", "REAL"),
    (15, "lottery", "how many of our perks the host owns after each buy (each buy gives a free random one)", "REAL"),
    (16, "cooldown cut", "cooldown of a forced zap (Electric Cherry Lv.1 as the helper)", "FIELD"),
    (17, "regen", "health gained in 1 s from 50%", "REAL"),
    ("BO7", "BO7 perk levels", "owned in bw_stock_owned; Lv.2-6 bonus measured with the kind above (Jugg 7, QR 17, Stamin-Up 1, Deadshot 13, "
            "Speed Cola 5, the rest 2); Augments page: fresh buy at the bw_aug_bo7 level + raise of an owned perk", "REAL"),
    ("AUG", "research augments (our perks)", "bw_aug_fx written exactly as pushFx writes it; each slot measured with its effect kind vs the "
            "perk at Lv.1 with nothing equipped; slot 9 = 2nd minor; full = 1 major + 2 minors; augoff = bw_ph_aug_off 1", "REAL (per kind above)"),
    (20, "fx engine (199 perks, own trigger x effect)", "buy Lv.1, its trigger forced: K = a real lethal dodamage by the host "
         "(means of death per trigger), D = a real dodamage on a test zombie (3000 hp), H = a dodamage on the host from a zombie / the "
         "world with god mode off (needs bw_fx_hook = wrapped), P = the 0.25 s state tick; state flags forced through "
         "self.bw_fx_force, 'last' fields as fixtures, chance set to 100. Read back: bw_fx_fired[x] (gate passed) + bw_fx_done[x] "
         "(queued effect finished) or the inline field (bw_zd_ret damage, health drop vs a no-perk hit, bw_fx_spd / creg / cck / "
         "csprint / armor / stack). Then Lv.6: bw_fx_m[x] must rise. NOT scriptable: lethal hit (t75), special-enemy / far-zombie "
         "triggers when none is alive", "REAL trigger path + effect mark (state forced)"),
    ("AM", "ammo mod augments", "bw_am_aug / bw_am_fx -> zm_blackwing_fieldup.gsc multipliers (bw_am_mch/mdm/mcd/mrd/mhl) and bw_amx values", "FIELD"),
    ("FU", "field upgrade augments", "bw_fu_aug / bw_fu_fx -> bw_fu_mc/mp/md/mr and bw_fux; the first cooldown augment is FIRED for real "
           "(bw_fu_use) and the cooldown read back", "FIELD + 1 REAL cooldown"),
]


def lines_from_log(path):
    """The lines of the LAST perk sweep in the log (from its last START)."""
    rows = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            i = raw.find(PREFIX)
            if i < 0:
                continue
            msg = raw[i + len(PREFIX):].rstrip("\r\n")
            if msg.startswith("START "):
                rows = []
            rows.append(msg)
    return rows


def lines_from_json(path):
    with open(path, encoding="utf-8") as fh:
        v = json.load(fh).get("values", {})
    keys = sorted(k for k in v if k.startswith("line_"))
    return [str(v[k]) for k in keys], v


def parse_fx(lines):
    """the FX lines (last one per perk wins)"""
    out = {}
    for msg in lines:
        m = FX_RE.match(msg)
        if m:
            d = m.groupdict()
            out[int(d["idx"])] = d
    return out


def fx_table(lines, perks=None):
    """per-perk table: every perk of perks.json -> tested? -> verdict (PASS / FAIL / NOT-SCRIPTABLE / SKIP / not run)"""
    fx = parse_fx(lines)
    levels = {d["id"].split(":")[0]: d for d in parse(lines)[0]}
    perks = perks if perks is not None else perks_table()
    if not perks:
        perks = [{"idx": i, "id": d["id"].split(":", 1)[-1], "name": d["name"], "kind": 20, "trigger": "", "effect": ""}
                 for i, d in sorted(fx.items())]
    rows, cnt = [], {}
    for p in sorted(perks, key=lambda r: r["idx"]):
        key = "p%d" % p["idx"]
        if p["idx"] in fx:
            d = fx[p["idx"]]
            v = "NOT-SCRIPTABLE" if d["v"] == "NOSCRIPT" else d["v"]
            how = "%s %s, fired=%s ran=%s lv=%s, %s" % (SITE_NAME.get(d["site"], d["site"]), d["how"], d["fired"], d["ran"],
                                                         d["lv"], d["det"])
            tested = "yes" if v in ("PASS", "FAIL") else "no"
        elif key in levels:
            d = levels[key]
            v = d["verdict"] if d["verdict"] in ("PASS", "FAIL", "SKIP") else ("PASS" if d["verdict"] in ("STEP",) else "FAIL")
            how = "old kind %s: levels %s (L1 %s, LEVELS %s)" % (KIND_NAME.get(p["kind"], p["kind"]), d.get("effect", ""), d["l1"], d.get("lv", ""))
            tested = "yes" if v in ("PASS", "FAIL") else "no"
        else:
            v, tested, how = "not run", "no", "no line in this sweep"
        cnt[v] = cnt.get(v, 0) + 1
        trig = (" / ".join(x for x in (p.get("trigger"), p.get("effect")) if x)) or KIND_NAME.get(p["kind"], str(p["kind"]))
        rows.append((RANK.get(v, 5), p["idx"], "| %s | %s | %s | %s | %s | %s | %s |" % (
            p["idx"], p["id"], md_escape(p["name"]), md_escape(trig), tested, v, md_escape(how)[:260])))
    out = ["## Perk FX check: perk -> tested -> verdict (failures first)", "",
           "Totals: " + ", ".join("%s %d" % (k, cnt[k]) for k in sorted(cnt, key=lambda x: RANK.get(x, 5))), "",
           "| idx | perk | name | trigger / effect | tested | verdict | how / detail |", "|---|---|---|---|---|---|---|"]
    out += [r[2] for r in sorted(rows)]
    out.append("")
    return "\n".join(out)


def parse(lines):
    levels, augs, other = [], [], []
    for msg in lines:
        if msg.startswith("FX "):
            other.append(msg)
            continue
        m = AUG_RE.match(msg)
        if m:
            augs.append(m.groupdict())
            continue
        m = LEVEL_RE.match(msg)
        if m:
            d = m.groupdict()
            r = REST_RE.match(d["rest"])
            if r:
                d.update(r.groupdict())
                d["note"] = ""
                t = d.get("tail") or ""
                n = t.find(" NOTE ")
                if n >= 0:
                    d["note"] = t[n + 6:].strip()
                    t = t[:n]
                d["texts"] = t.strip(" |")
            else:
                d.update({"effect": "", "base": "-", "lv": d["l1"], "note": d["rest"], "texts": ""})
                for k in range(1, 7):
                    d["v%d" % k] = "-"
            d["verdict"] = "FAIL" if d["l1"] == "FAIL" else ("SKIP" if d["l1"] == "SKIP" else d["lv"])
            levels.append(d)
            continue
        other.append(msg)
    return levels, augs, other


def md_escape(s):
    return str(s).replace("|", "/")


def report(lines, meta=None, src=""):
    levels, augs, other = parse(lines)
    out = ["# Blackwing BO7 perk sweep", "", "Source: `%s`" % src, ""]
    done = [o for o in other if o.startswith("DONE ")]
    start = [o for o in other if o.startswith("START ")]
    if start:
        out.append("- " + start[-1])
    if done:
        out.append("- **" + done[-1] + "**")
    else:
        out.append("- **no DONE line yet** (sweep still running or stopped): %d lines so far" % len(lines))
    for o in other:
        if o.startswith(("SETUP", "FXSETUP", "WAIT", "gate", "keepalive", "sweep", "(lost")):
            out.append("- " + o)
    out.append("")
    cnt = {}
    for d in levels:
        cnt[d["verdict"]] = cnt.get(d["verdict"], 0) + 1
    acnt = {}
    for a in augs:
        acnt[a["v"]] = acnt.get(a["v"], 0) + 1
    out.append("Perk level lines: " + ", ".join("%s %d" % (k, cnt[k]) for k in sorted(cnt, key=lambda x: RANK.get(x, 9))))
    out.append("")
    out.append("Augment lines: " + ", ".join("%s %d" % (k, acnt[k]) for k in sorted(acnt, key=lambda x: RANK.get(x, 9))))
    out.append("")

    if parse_fx(lines):
        out.append(fx_table(lines))
    out.append("## Perk levels (failures first)")
    out.append("")
    out.append("| verdict | perk | name | effect | base | L1 | L2 | L3 | L4 | L5 | L6 | note |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for d in sorted(levels, key=lambda x: (RANK.get(x["verdict"], 9), x["id"])):
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            d["verdict"], d["id"], md_escape(d["name"]), md_escape(d["effect"]), d["base"], d["v1"], d["v2"], d["v3"], d["v4"],
            d["v5"], d["v6"], md_escape((d["note"] + " " + d["texts"]).strip())[:220]))
    out.append("")

    out.append("## Augments (failures first)")
    out.append("")
    out.append("| verdict | item | slot | type | name | baseline | measured | detail |")
    out.append("|---|---|---|---|---|---|---|---|")
    for a in sorted(augs, key=lambda x: (RANK.get(x["v"], 9), x["item"], x["slot"])):
        out.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            a["v"], a["item"], a["slot"], a["label"], md_escape(a["name"]), a["base"], a["meas"], md_escape(a.get("det") or "")[:240]))
    out.append("")

    # failure patterns worth a look
    boost_fail = [a for a in augs if a["v"] == "FAIL" and "perk_boost cannot change" in (a.get("det") or "")]
    already = [a for a in augs if a["v"] == "FAIL" and "already has it" in (a.get("det") or "")]
    if boost_fail or already:
        out.append("## Patterns")
        out.append("")
        if boost_fail:
            out.append("- %d perk_boost augments do nothing because their perk's kind adds the LEVEL, not the value, in "
                       "bw_recalc_totals (kinds 6, 8, 9, 10, 11, 12, 14, 15)." % len(boost_fail))
        if already:
            out.append("- %d Second Wind / Dying Wish augments do nothing on a perk that already has that effect (the code "
                       "only checks >= 1)." % len(already))
        out.append("")
    out.append(coverage())
    return "\n".join(out) + "\n"


def coverage():
    out = ["## Coverage: what is really measured", "", "| kind | effect | how | measured |", "|---|---|---|---|"]
    for k, e, how, real in COVERAGE:
        out.append("| %s | %s | %s | %s |" % (k, e, md_escape(how), real))
    out.append("")
    return "\n".join(out)


def main(argv):
    out_path = None
    if "--out" in argv:
        out_path = argv[argv.index("--out") + 1]
    if "--coverage" in argv:
        text = coverage()
    elif "--fx" in argv and "--json" not in argv and "--log" not in argv:
        lines = lines_from_log(DEF_LOG) if os.path.isfile(DEF_LOG) else []
        if not any(m.startswith("FX ") for m in lines) and os.path.isfile(DEF_JSON):
            lines = lines_from_json(DEF_JSON)[0]
        if not lines:
            print("no perk sweep lines found (log %s, results %s)" % (DEF_LOG, DEF_JSON))
            return 1
        text = fx_table(lines)
    else:
        lines, meta, src = None, None, ""
        if "--json" in argv:
            i = argv.index("--json")
            p = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else DEF_JSON
            lines, meta = lines_from_json(p)
            src = p
        else:
            p = argv[argv.index("--log") + 1] if "--log" in argv else DEF_LOG
            if os.path.isfile(p):
                lines = lines_from_log(p)
                src = p
            if not lines and os.path.isfile(DEF_JSON):
                lines, meta = lines_from_json(DEF_JSON)
                src = DEF_JSON
        if not lines:
            print("no perk sweep lines found (log %s, results %s)" % (DEF_LOG, DEF_JSON))
            return 1
        text = report(lines, meta, src)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("wrote", out_path)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
