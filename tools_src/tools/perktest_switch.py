"""Switch the Blackwing BO7 PERK SWEEP on / off with no clicks (run it BEFORE the game starts or before the match loads).

    py -3 perktest_switch.py on [--full|--quick]     (default --full)
    py -3 perktest_switch.py off
    py -3 perktest_switch.py status
    py -3 perktest_switch.py on --fx [--only <ids>]   (12-01 PERK SWEEP v2: FX check = every perk's own effect, no augments)
    py -3 perktest_switch.py on --only <ids>   (11-29 PERK MAKER: just these perks; perk ids or idx numbers, comma list;
                                               a_3 / f_19 = ammo mod 3 / field upgrade 19)

'on' writes two small files (Kronos reads both at game start), same pattern as selftest_switch.py:
  1. kronos\\mods\\blackwing_menu\\lua\\blackwing_perktest_on_post.lua - sets BLACKWING_PERKTEST_ON = "1" / "2"; the
     perk-sweep Lua (blackwing_perktest_post.lua) then keeps setting dvar bw_perktest to it until it reads back.
  2. kronos\\blackwing_perktest\\settings.json - nengine store read by zm_blackwing_perktest.gsc: values.run = 1 (FULL)
     or 2 (QUICK) runs the sweep even when the Lua side could not make the dvar.
'off' removes both (a running game keeps its dvar until restart).
FULL  = all 215 perks (levels 1-6 + 9 augment slots + full loadout each) + 15 BO7 perks + 10 ammo mods + 18 field
        upgrades, about 100 minutes (lines stream into the log as it goes).
QUICK = one perk per effect kind (17) + 6 BO7 perks + 1 ammo mod + 1 field upgrade, same checks, about 11 minutes.
ONLY  = (--only) just the listed perks: levels 1-6 + 9 augment slots + full loadout each, about a minute a perk. It writes
        the store file only (values.run = 3, values.only = "idx,idx") and removes the Lua trigger, whose "1" / "2" would win.
FX    = (--fx) every perk's OWN effect only: the 199 kind-20 (fx engine) perks get a trigger + effect check (buy Lv.1,
        force the trigger - real kill / hit dealt / hit taken / state tick -, read the perk script's fired + effect marks,
        then Lv.6 must raise the level multiplier); the 16 old-kind perks get levels 1-6. No augments / BO7 / ammo / field.
        About 20-30 minutes. Writes the store file only (values.run = 4, values.only optional). Lines "perktest: FX ...".
        Needs the staged zm_blackwing_perks.gsc marks (bw_fx_fired / bw_fx_done / bw_fx_force); without them every
        fx perk FAILs "trigger did not fire".
The sweep waits for the self-test (and the geo probe) when they are on, then runs once per match.
Results: py -3 perktest_report.py   (kronos\\blackwing_perktest_out\\results.json + "k1 mod: perktest:" in poi_reg.log)
"""
import json
import os
import sys

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
TRIGGER = os.path.join(KRONOS, "mods", "blackwing_menu", "lua", "blackwing_perktest_on_post.lua")
STORE_DIR = os.path.join(KRONOS, "blackwing_perktest")
STORE = os.path.join(STORE_DIR, "settings.json")
OUT_DIR = os.path.join(KRONOS, "blackwing_perktest_out")
RESULTS = os.path.join(OUT_DIR, "results.json")
MODES = {"1": "FULL", "2": "QUICK", "3": "ONLY", "4": "FX"}
PERKS_LUA = os.path.join(KRONOS, "mods", "blackwing_menu", "lua", "blackwing_perks_data_post.lua")


def resolve_items(spec):
    """'lavaheart,a_3,f_19' -> ([213], [3], [19])"""
    perks, am, fu, rest = [], [], [], []
    for tok in [t.strip() for t in spec.split(",") if t.strip()]:
        low = tok.lower()
        if low[:2] in ("a_", "f_") and low[2:].isdigit() and int(low[2:]) >= 1:
            (am if low[0] == "a" else fu).append(int(low[2:]))
        else:
            rest.append(tok)
    if rest:
        perks = resolve_only(",".join(rest))
    return perks, sorted(set(am)), sorted(set(fu))


def resolve_only(spec):
    """'lavaheart,12' -> [213, 12] (perk ids from blackwing_perks_data_post.lua, or idx numbers)"""
    import re
    try:
        with open(PERKS_LUA, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        raise SystemExit("cannot read %s - the perks Lua is not installed yet (Perk Maker Save & Build first)"
                         % PERKS_LUA)
    rows = {m.group(2): int(m.group(1)) for m in re.finditer(r'\{ idx=(\d+), id="([^"]+)"', text)}
    out, bad = [], []
    for tok in [t.strip() for t in spec.split(",") if t.strip()]:
        if tok.isdigit() and int(tok) in rows.values():
            out.append(int(tok))
        elif tok in rows:
            out.append(rows[tok])
        else:
            bad.append(tok)
    if bad:
        raise SystemExit("unknown perk(s): " + ", ".join(bad))
    return sorted(set(out))


def lua_text(mode):
    return "\n".join([
        "-- Blackwing PERK SWEEP trigger (made by blackwing_bo7_prototype\\tools\\perktest_switch.py; delete = off).",
        "-- Only a flag; blackwing_perktest_post.lua sets dvar bw_perktest from it (\"1\" FULL, \"2\" QUICK).",
        "do",
        "  rawset(_G, \"BLACKWING_PERKTEST_ON\", \"%s\")" % mode,
        "end",
    ]) + "\n"


def status():
    print("trigger lua : %s" % ("ON  " + TRIGGER if os.path.isfile(TRIGGER) else "off (no " + TRIGGER + ")"))
    run = None
    if os.path.isfile(STORE):
        try:
            with open(STORE, encoding="utf-8") as fh:
                run = json.load(fh).get("values", {}).get("run")
        except (OSError, ValueError):
            run = "unreadable"
    if run is not None:
        only = ""
        try:
            with open(STORE, encoding="utf-8") as fh:
                vv = json.load(fh).get("values", {})
            only = "".join("  %s=%s" % (k, vv[k]) for k in ("only", "only_a", "only_f") if vv.get(k))
        except (OSError, ValueError):
            pass
        print("store file  : run=%s (%s)%s  %s" % (run, MODES.get(str(run), "?"), only, STORE))
    else:
        print("store file  : off (no " + STORE + ")")
    if os.path.isfile(RESULTS):
        try:
            with open(RESULTS, encoding="utf-8") as fh:
                v = json.load(fh).get("values", {})
            print("last results: %s  done=%s mode=%s pass=%s fail=%s skip=%s flat=%s step=%s noscript=%s seconds=%s"
                  % (RESULTS, v.get("done"), v.get("mode"), v.get("pass"), v.get("fail"), v.get("skip"), v.get("flat"),
                     v.get("step"), v.get("noscript"), v.get("seconds")))
        except (OSError, ValueError):
            print("last results: %s (unreadable)" % RESULTS)
    else:
        print("last results: (none yet)")


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "on" and "--fx" in argv:
        only = []
        if "--only" in argv:
            i = argv.index("--only")
            if i + 1 >= len(argv):
                print("--only needs perk ids, e.g. --fx --only lavaheart,headhunter")
                return 2
            only = resolve_only(argv[i + 1])
        if os.path.isfile(TRIGGER):
            os.remove(TRIGGER)   # its "1" / "2" would win over run = 4
        os.makedirs(STORE_DIR, exist_ok=True)
        os.makedirs(OUT_DIR, exist_ok=True)
        # 12-01 testfix: always write only / only_a / only_f. A MISSING key reads back in the GSC as a defined value
        # ("" + it = "0"), so the FX sweep ran ONLY perk 0 + ammo mod 0 + field upgrade 0 (live: "PHASE perks: 1").
        vals = {"run": 4, "only": "", "only_a": "", "only_f": ""}
        if only:
            vals["only"] = ",".join(str(n) for n in only)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": vals, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("perk sweep ON (FX check: %s) for the next match load." % (("idx " + vals["only"]) if only else "all perks"))
    elif cmd == "on" and "--only" in argv:
        i = argv.index("--only")
        if i + 1 >= len(argv):
            print("--only needs perk ids, e.g. --only lavaheart,cornucopia")
            return 2
        only, only_a, only_f = resolve_items(argv[i + 1])
        if not (only or only_a or only_f):
            print("--only: nothing given")
            return 2
        if os.path.isfile(TRIGGER):
            os.remove(TRIGGER)
        os.makedirs(STORE_DIR, exist_ok=True)
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            vals = {"run": 3, "only": ",".join(str(n) for n in only), "only_a": "", "only_f": ""}   # 12-01: no missing keys
            if only_a:
                vals["only_a"] = ",".join(str(n) for n in only_a)
            if only_f:
                vals["only_f"] = ",".join(str(n) for n in only_f)
            json.dump({"dvars": {}, "values": vals, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("perk sweep ON (ONLY %d perk(s): idx %s; ammo mods %s; field upgrades %s) for the next match load."
              % (len(only), ",".join(map(str, only)) or "-", ",".join(map(str, only_a)) or "-", ",".join(map(str, only_f)) or "-"))
    elif cmd == "on":
        mode = "2" if "--quick" in argv else "1"
        mod_dir = os.path.dirname(os.path.dirname(TRIGGER))  # kronos/mods/blackwing_menu
        if not os.path.isdir(mod_dir):
            print("no %s - install blackwing_menu first (One-Click Release / Write to mod), then try again" % mod_dir)
            return 1
        os.makedirs(os.path.dirname(TRIGGER), exist_ok=True)
        with open(TRIGGER, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(lua_text(mode))
        os.makedirs(STORE_DIR, exist_ok=True)
        os.makedirs(OUT_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": int(mode)}, "version": 1}, fh, indent=4)
            fh.write("\n")
        print("perk sweep ON (%s) for the next match load." % MODES[mode])
    elif cmd == "off":
        for p in (TRIGGER, STORE):
            if os.path.isfile(p):
                os.remove(p)
        print("perk sweep OFF (trigger files removed; dvar bw_perktest stays as it is in a running game).")
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
