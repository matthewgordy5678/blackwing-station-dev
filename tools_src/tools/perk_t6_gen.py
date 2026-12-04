r"""Blackwing Perk / Augment Maker - BO2 zombies on PLUTONIUM T6 output (Target: BO2). Run with py -3.12.

The same 215 perks and trigger x effect rows as the BO7 build, the BO3 output and the WaW / BO1 output. The engine is the
Black Ops 1 (T5) engine of perk_oldcod_gen.py moved to T6 paths (BO2 has the same limits as BO1 for these perks: no
slide, no double jump; the hit-taken cuts are healed back right after the hit):

    py -3.12 perk_t6_gen.py [--perks <perks.json>] [--out <dir>] [--price-scale 1.0] [--check]

Output (<out> = D:\zm_bo7_staging\bo2_plutonium_export\perks):
    scripts\zm\bw_perks.gsc      one plain-text GSC file Plutonium loads by itself (init() runs on every zombies map)
    README.txt                   install steps + what is approximate / missing
    perks_report.json            per perk: translated or why not
Buying: a spawned trigger_radius with a fixed hint ("Hold [Use] for a BLACKWING FIZZ perk") at a struct targetname
"bw_perk_machine" if the map has one, else 70 units beside the first stock perk machine (trigger "zombie_vending"),
else where player 1 is. The perk on offer changes every 8 s (printed to players near it - names are never put into the
hint, so the configstring budget is not used up).
UNVERIFIED: Plutonium / BO2 are not on this PC - the GSC passed the Blackwing T6 structure lint only.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import perk_oldcod_gen as PG  # noqa: E402
import oldcod_target as OT  # noqa: E402
import t6iw_target as TT  # noqa: E402

DEFAULT_PERKS = PG.DEFAULT_PERKS
GAME = "bo2"
GSC_REL = os.path.join("scripts", "zm", "bw_perks.gsc")

# T5 (BO1) -> T6 (BO2) names. UNVERIFIED but these are the names the public T6 zombie scripts use.
T6_SUBST = [
    ("#include maps\\_utility;", "#include maps\\mp\\_utility;"),
    ("#include common_scripts\\utility;", "#include common_scripts\\utility;"),
    ("#include maps\\_zombiemode_utility;", "#include maps\\mp\\zombies\\_zm_utility;"),
    ("maps\\_zombiemode_score::", "maps\\mp\\zombies\\_zm_score::"),
    ("maps\\_laststand::player_is_in_laststand", "maps\\mp\\zombies\\_zm_laststand::player_is_in_laststand"),
    ("maps\\_zombiemode_powerups::powerup_drop", "maps\\mp\\zombies\\_zm_powerups::powerup_drop"),
    ('"electricity_on"', '"power_on"'),
    ('flag_wait("all_players_connected")', 'flag_wait("initial_blackscreen_passed")'),
]
TRIGGER_AT = "    level.bw_machine_at = at;\n"
TRIGGER_T6 = TRIGGER_AT + """    trig = Spawn("trigger_radius", at, 0, 70, 72);
    trig SetCursorHint("HINT_NOICON");
    trig SetHintString("Hold ^3[{+activate}]^7 for a BLACKWING FIZZ perk");
    level.bw_machine_trig = trig;
"""

README = r"""BLACKWING PERKS FOR BLACK OPS II ZOMBIES (PLUTONIUM T6) - generated {stamp}, {n} of {total} perks
{bar}
STATUS: {verified}
Private-server / offline only (Plutonium runs its own servers). Never for games with online anti-cheat.

Files
   scripts\zm\bw_perks.gsc   the whole engine + the perk rows (plain-text GSC, no assets, no menus)

Install (nothing to compile - Plutonium loads the source)
1. copy scripts\zm\bw_perks.gsc to  {script_dir}\bw_perks.gsc
   (only one map: {script_dir}\<map>\bw_perks.gsc, e.g. ...\zm\zm_tomb\  - UNVERIFIED per-map folder convention)
2. start a Plutonium BO2 zombies game (solo / private match). init() runs by itself.

In game
   - BLACKWING FIZZ: a use-trigger beside the first stock perk machine (or at a struct "bw_perk_machine").
     Hold USE for 0.5 s to buy the perk on offer; the offer changes every 8 s and is printed to players near it.
     Buying a perk you hold raises its level (6 levels, +25 % a level, price x0.5 x the new level).
   - Console:  bw_perk_cmd "give headhunter"   bw_perk_cmd giveall   bw_perk_cmd clear   bw_perk_cmd list
   - Dvars: bw_perks 0 = off, bw_perks_machine 0 = no trigger, bw_perks_keep 1 = keep after a down,
     bw_perks_power 1 = sold only after flag "power_on".
   - The Menu Maker's BO2 menu can give these perks (it sets bw_perk_cmd).

Approximate on T6 (same as BO1 - no pre-damage hook is used, so no stock file is replaced)
{approx}

Not translated ({nu}) - see perks_report.json "untranslated"
{untranslated}

UNVERIFIED names the script relies on (fix them in the .gsc if Plutonium's console names one; the rows stay the same):
   maps\mp\zombies\_zm_score::add_to_player_score / minus_to_player_score,
   maps\mp\zombies\_zm_laststand::player_is_in_laststand, maps\mp\zombies\_zm_powerups::powerup_drop,
   flag "initial_blackscreen_passed" / "power_on", trigger "zombie_vending", zombie fields animname / damagemod /
   damagelocation / moveplaybackrate, player "damage" / "spawned_player" and level "connected" notifies.
   BO2 keeps 24 zombies alive at once: perks that hit many zombies are capped at 24 a use.
"""


def make_gsc(perks, price_scale=1.0):
    gsc, good, report = PG.make_gsc(perks, "bo1", price_scale)
    for a, b in T6_SUBST:
        gsc = gsc.replace(a, b)
    gsc = gsc.replace(OT.GAME_TITLE["bo1"] + " zombies", TT.GAME_TITLE[GAME]).replace(OT.GAME_TITLE["bo1"], TT.GAME_TITLE[GAME])
    gsc = gsc.replace("tools/perk_oldcod_gen.py", "tools/perk_t6_gen.py (T5 engine of perk_oldcod_gen.py, T6 paths)")
    gsc = gsc.replace("Call maps\\_zm_bw_perks::init(); after maps\\_zombiemode::main();",
                      "Plutonium T6 runs init() by itself (scripts\\zm\\).")
    gsc = gsc.replace("UNVERIFIED: written from the documented T4 / T5 zombiemode scripts",
                      "UNVERIFIED: written from the public T6 zombie scripts")
    if TRIGGER_AT not in gsc:
        raise RuntimeError("perk_oldcod_gen engine changed: the machine spot line was not found")
    gsc = gsc.replace(TRIGGER_AT, TRIGGER_T6, 1)
    for rep in report:
        rep[GAME] = rep.pop("bo1")
    return gsc, good, report


def run(perks_path=DEFAULT_PERKS, out=None, price_scale=1.0, do_check=True):
    res = {"ok": False, "game": GAME, "out": None, "perks": 0, "translated": 0, "untranslated": [], "approx": [],
           "checks": [], "errors": [], "verified": TT.verified_label(GAME)}
    with open(perks_path, encoding="utf-8") as fh:
        data = json.load(fh)
    perks = [p for p in data["perks"] if not p.get("hidden")]
    res["perks"] = len(perks)
    out = os.path.abspath(out or TT.out_dir(GAME, "perks"))
    os.makedirs(out, exist_ok=True)
    res["out"] = out
    gsc, good, report = make_gsc(perks, price_scale)
    res["translated"] = len(good)
    res["untranslated"] = [{"id": r["id"], "why": r[GAME][len("NOT TRANSLATED: "):].replace("Black Ops 1", "Black Ops II")}
                           for r in report if r[GAME].startswith("NOT")]
    res["approx"] = [{"id": r["id"], "how": r[GAME][len("ok (approx: "):-1]} for r in report if r[GAME].startswith("ok (")]
    TT.write_text(os.path.join(out, GSC_REL), gsc)
    approx_txt = "\n".join("   - effect %d: %s" % (e, t) for e, t in sorted(PG.APPROX.items()))
    un = "\n".join("   - %s: %s" % (u["id"], u["why"]) for u in res["untranslated"]) or "   (none)"
    TT.write_text(os.path.join(out, "README.txt"), README.format(
        stamp=TT.stamp(), n=len(good), total=len(perks), bar="=" * 100, verified=res["verified"],
        script_dir=TT.SCRIPT_DIR[GAME], approx=approx_txt, nu=len(res["untranslated"]), untranslated=un))
    if do_check:
        eng = PG.check_engine(gsc)
        lint = TT.lint_gsc(gsc, GAME, extra_known=OT.ENGINE_T4T5 | OT.ENGINE_T5_ONLY)
        res["errors"] += ["engine: " + p for p in eng] + ["lint: " + p for p in lint]
        n = gsc.count("    bw_reg(")
        res["checks"] += [{"check": "engine handles every claimed trigger / effect", "ok": not eng},
                          {"check": "T6 structure lint", "ok": not lint, "detail": "; ".join(lint)},
                          {"check": "rows written", "ok": n == len(good), "detail": "%d rows" % n},
                          {"check": "use trigger spawned", "ok": 'Spawn("trigger_radius"' in gsc}]
        if n != len(good):
            res["errors"].append("rows written %d != %d" % (n, len(good)))
    TT.write_json(os.path.join(out, "perks_report.json"), {"result": res, "perks": report})
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing perks -> BO2 zombies GSC for Plutonium T6")
    ap.add_argument("--perks", default=DEFAULT_PERKS)
    ap.add_argument("--out", default=None)
    ap.add_argument("--price-scale", type=float, default=1.0)
    ap.add_argument("--check", action="store_true", help="(always on; kept for the Perk Maker's command line)")
    a = ap.parse_args(argv)
    res = run(a.perks, a.out, a.price_scale)
    print("wrote %s (%d of %d perks, %d not translated) - %s" % (res["out"], res["translated"], res["perks"],
                                                               len(res["untranslated"]), res["verified"]))
    for e in res["errors"]:
        print("FAIL " + e)
    print("RESULT " + json.dumps(res), flush=True)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
