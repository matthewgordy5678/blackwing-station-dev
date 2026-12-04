r"""zm_t6_gen.py - Mystery Box list + Rounds + map add-ons -> BLACK OPS II zombies scripts for PLUTONIUM T6
(Target: BO2 of the Gun Tool / Box Maker list, the Round Maker and the stock-map add-ons; 12-01, claude-plutonium-iw4x).

    py -3.12 tools\zm_t6_gen.py [--box-list all] [--rounds-key *] [--maps zm_tomb,zm_prison|all] [--rounds 60]
                                [--lists data\box_lists.json] [--rounds-data data\rounds\rounds.json] [--addons <json>]

Plain-text GSC that Plutonium loads by itself from %LOCALAPPDATA%\Plutonium\storage\t6\scripts\zm\ (init() runs on
every zombies map; each script picks its part by level.script, so one copy serves all six stock maps):
  scripts\zm\bw_box.gsc     the Box Maker list (read only, box_maker_core) mapped onto each stock map's guns: only our
                            guns stay in the box (level.zombie_weapons[g].is_in_box) + weights through
                            level.customrandomweaponweights (a gun the map does not carry becomes a same-class stand-in
                            that it does carry, or is left out - Plutonium cannot add weapons a map's fastfile lacks)
  scripts\zm\bw_rounds.gsc  the Round Maker profile (read only, round_build.table) baked per round: zombie count (solo +
                            4-player, scaled for 2-3), health, move speed, start points, max alive (BO2 cap 24)
  scripts\zm\bw_addons.gsc  data\bo2_plutonium_export\addons.json: extra wall-buys and perk spots by script (use
                            triggers + hint, no geometry / models); dvar bw_addons_where 1 prints your position
Output: D:\zm_bo7_staging\bo2_plutonium_export\box_rounds\ (+ README.txt, report.json).
UNVERIFIED: Plutonium / BO2 not on this PC; GSC passed the Blackwing T6 structure lint only.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t6iw_target as TT  # noqa: E402

REPO = os.path.dirname(HERE)
GAME = "bo2"
ADDONS = os.path.join(REPO, "data", "bo2_plutonium_export", "addons.json")
STOCK_MAPS = ("zm_transit", "zm_nuked", "zm_highrise", "zm_prison", "zm_buried", "zm_tomb")
HEAD = """#include maps\\mp\\_utility;
#include common_scripts\\utility;
#include maps\\mp\\zombies\\_zm_utility;
"""


def gun_class(name, mm):
    """class of a T6 gun name (from the bo3-id table, else by its name)"""
    for k, v in mm["weapons_by_bo3_id"].items():
        if v == name:
            return k.split("_")[0]
    for k, v in mm["weapons_by_class"].items():
        if v == name:
            return k
    n = name.lower()
    for cls, words in (("wonder", ("ray", "slip", "slow", "blunder", "staff")), ("sniper", ("dsr", "barret", "svu", "ballista")),
                       ("shotgun", ("870", "saiga", "srm", "ksg", "rottweil")), ("lmg", ("rpd", "hamr", "lsat", "mg08", "minigun")),
                       ("smg", ("mp5", "ak74u", "pdw", "qcw", "mp40", "thompson", "uzi", "evo")),
                       ("pistol", ("1911", "seven", "beretta", "judge", "kard", "python", "rnma", "c96")),
                       ("launcher", ("rpg", "m32"))):
        if any(w in n for w in words):
            return cls
    return "ar"


def map_guns(box, mm, map_id):
    """[(our id, weight, t6 gun, how)] for one stock map; gun None = left out"""
    import zm_oldcod_gen as ZO
    have = mm["maps"][map_id]["guns"]
    info = ZO.gun_info()
    rows, used = [], set()
    for gid, w, ww in box:
        name, how = ZO.to_old(gid, ww, info, mm)
        if name not in have:
            cls = "wonder" if ww else gun_class(name, mm)
            alt = [g for g in have if gun_class(g, mm) == cls and g not in used] or \
                  [g for g in have if gun_class(g, mm) == cls]
            if alt:
                how = "stand-in on %s (%s not on this map)" % (map_id, name)
                name = alt[0]
            else:
                rows.append((gid, w, None, "left out (no %s gun on %s)" % (cls, map_id)))
                continue
        used.add(name)
        rows.append((gid, w, name, how))
    return rows


def box_gsc(per_map):
    L = ["// bw_box.gsc - Blackwing Mystery Box list for BO2 zombies (Plutonium T6). Generated %s by tools/zm_t6_gen.py." % TT.stamp(),
         "// UNVERIFIED (not run on this PC). Dvar bw_box 0 = stock box.", HEAD,
         "init()", "{", '    if(GetDvar("bw_box") == "0")', "        return;", "    level thread bw_box_boot();", "}", "",
         "bw_box_boot()", "{", '    flag_wait("initial_blackscreen_passed");', "    level.bw_box_w = [];",
         "    switch(level.script)", "    {"]
    for m in per_map:
        L += ['        case "%s":' % m, "            bw_box_%s();" % m, "            break;"]
    L += ["        default:", "            return;", "    }",
          "    found = 0;", "    keys = GetArrayKeys(level.bw_box_w);",
          "    foreach(k in keys)", "    {", "        if(isdefined(level.zombie_weapons[k]))", "            found++;", "    }",
          "    if(found == 0)", "        return;",
          "    keys = GetArrayKeys(level.zombie_weapons);", "    foreach(k in keys)", "    {",
          "        if(isdefined(level.bw_box_w[k]))", "            level.zombie_weapons[k].is_in_box = 1;", "        else",
          "            level.zombie_weapons[k].is_in_box = 0;", "    }",
          "    level.customrandomweaponweights = ::bw_box_weights;", "}", "",
          "// the stock box passes its key list through this hook: every gun is repeated by its weight (1-10)",
          "bw_box_weights(keys)", "{", "    out = [];", "    foreach(k in keys)", "    {", "        w = 1;",
          "        if(isdefined(level.bw_box_w[k]))", "            w = level.bw_box_w[k];",
          "        for(i = 0; i < w; i++)", "            out[out.size] = k;", "    }", "    return out;", "}"]
    for m, rows in per_map.items():
        merged = {}
        for _gid, w, g, _how in rows:
            if g:
                merged[g] = merged.get(g, 0) + int(w)
        top = max(merged.values()) if merged else 1
        L += ["", "bw_box_%s()" % m, "{"]
        L += ["    level.bw_box_w[%s] = %d;" % (TT.gsc_str(g), max(1, round(10 * merged[g] / top))) for g in sorted(merged)]
        if not merged:
            L.append("    // nothing of the list fits this map: the stock box stays")
        L.append("}")
    return "\n".join(L) + "\n"


def speed_value(mix):
    """Round Maker walk/run/sprint/super % -> T6 level.zombie_move_speed (0-35 walk, 36-70 run, 71+ sprint)"""
    w, r, s, x = (list(mix) + [0, 0, 0, 0])[:4]
    tot = max(1, w + r + s + x)
    return int((r * 50 + (s + x) * 80) / tot)


def rounds_gsc(prof_key, s, t1, t4, start_points, max_ai):
    L = ["// bw_rounds.gsc - Blackwing Round Maker profile '%s' for BO2 zombies (Plutonium T6). Generated %s by" % (prof_key, TT.stamp()),
         "// tools/zm_t6_gen.py. Rounds 1-%d baked in; later rounds stay stock. UNVERIFIED. Dvar bw_rounds 0 = stock." % len(t1), HEAD,
         "init()", "{", '    if(GetDvar("bw_rounds") == "0")', "        return;",
         "    level.player_starting_points = %d;" % start_points, "    bw_rounds_data();", "    level thread bw_rounds_boot();", "}", "",
         "bw_rounds_boot()", "{", "    waittillframeend;", "    level.player_starting_points = %d;" % start_points,
         '    flag_wait("initial_blackscreen_passed");']
    if max_ai:
        L.append('    level.zombie_vars["zombie_max_ai"] = %d;' % max_ai)
    L += ["    while(true)", "    {", '        level waittill("start_of_round");', "        wait(0.05);",
          "        r = level.round_number;", "        if(!isdefined(r) || r >= level.bw_r_c1.size)", "            continue;",
          "        n = get_players().size;", "        if(n < 1)", "            n = 1;", "        if(n > 4)", "            n = 4;",
          "        level.zombie_total = level.bw_r_c1[r] + int((level.bw_r_c4[r] - level.bw_r_c1[r]) * (n - 1) / 3);",
          "        level.zombie_health = level.bw_r_hp[r];", "        level.zombie_move_speed = level.bw_r_sp[r];", "    }", "}", "",
          "bw_rounds_data()", "{", "    level.bw_r_c1 = [];", "    level.bw_r_c4 = [];", "    level.bw_r_hp = [];", "    level.bw_r_sp = [];",
          "    level.bw_r_c1[0] = 0;", "    level.bw_r_c4[0] = 0;", "    level.bw_r_hp[0] = 150;", "    level.bw_r_sp[0] = 0;"]
    for a, b in zip(t1, t4):
        rn = a["round"]
        c1 = a["count"] if a["count"] is not None else a["target"]
        c4 = b["count"] if b["count"] is not None else b["target"]
        L.append("    level.bw_r_c1[%d] = %d; level.bw_r_c4[%d] = %d; level.bw_r_hp[%d] = %d; level.bw_r_sp[%d] = %d;" % (
            rn, int(c1 or 0), rn, int(c4 or 0), rn, int(a["health"] or 150), rn, speed_value(a["speed"])))
    L.append("}")
    return "\n".join(L) + "\n"


def addons_gsc(addons, mm, maps):
    L = ["// bw_addons.gsc - Blackwing map add-ons for stock BO2 zombie maps (Plutonium T6). Generated %s by" % TT.stamp(),
         "// tools/zm_t6_gen.py from data/bo2_plutonium_export/addons.json. Script only (use triggers + hints). UNVERIFIED.",
         "// Dvars: bw_addons 0 = off, bw_addons_where 1 = print player 1's position every second (to place spots).", HEAD,
         "init()", "{", '    if(GetDvar("bw_addons") == "0")', "        return;", "    level thread bw_addons_boot();",
         "    level thread bw_addons_where();", "}", "",
         "bw_addons_boot()", "{", '    flag_wait("initial_blackscreen_passed");', "    base = (0, 0, 0);",
         '    s = getstructarray("initial_spawn_points", "targetname");', "    if(s.size)", "        base = s[0].origin;",
         "    switch(level.script)", "    {"]
    used = [m for m in maps if addons.get(m)]
    for m in used:
        L += ['        case "%s":' % m, "            bw_addons_%s(base);" % m, "            break;"]
    L += ["        default:", "            break;", "    }", "}", "",
          "bw_addons_where()", "{", "    while(true)", "    {", "        wait(1);", '        if(GetDvar("bw_addons_where") != "1")',
          "            continue;", "        ps = get_players();", "        if(ps.size)",
          '            ps[0] IPrintLn("pos " + ps[0].origin + "  level.script " + level.script);', "    }", "}", "",
          "bw_spot(at, hint)", "{", '    t = Spawn("trigger_radius", at, 0, 48, 72);', '    t SetCursorHint("HINT_NOICON");',
          "    t SetHintString(hint);", "    return t;", "}", "",
          "bw_can_pay(p, cost)", "{", "    if(!isplayer(p) || !isalive(p) || !p UseButtonPressed())", "        return false;",
          "    if(p maps\\mp\\zombies\\_zm_laststand::player_is_in_laststand())", "        return false;",
          "    if(p.score < cost)", "    {", '        p IPrintLn("Not enough points (" + cost + ")");', "        return false;", "    }",
          "    return true;", "}", "",
          "bw_wallbuy(at, gun, label, cost)", "{", "    if(!isdefined(level.zombie_weapons[gun]))", "        return;",
          '    t = bw_spot(at, "Hold ^3[{+activate}]^7 for " + label + " [Cost: " + cost + "]");',
          "    while(true)", "    {", '        t waittill("trigger", p);', "        c = cost;", "        if(isplayer(p) && p HasWeapon(gun))",
          "            c = int(cost / 2);", "        if(!bw_can_pay(p, c))", "            continue;",
          "        p maps\\mp\\zombies\\_zm_score::minus_to_player_score(c);", "        if(p HasWeapon(gun))",
          "            p GiveMaxAmmo(gun);", "        else", "            p maps\\mp\\zombies\\_zm_weapons::weapon_give(gun);",
          "        wait(1);", "    }", "}", "",
          "bw_perkspot(at, perk, label, cost)", "{",
          '    t = bw_spot(at, "Hold ^3[{+activate}]^7 for " + label + " [Cost: " + cost + "]");',
          "    while(true)", "    {", '        t waittill("trigger", p);', "        if(isplayer(p) && p HasPerk(perk))", "        {",
          "            wait(0.5);", "            continue;", "        }", "        if(!bw_can_pay(p, cost))", "            continue;",
          "        p maps\\mp\\zombies\\_zm_score::minus_to_player_score(cost);",
          "        p thread maps\\mp\\zombies\\_zm_perks::give_perk(perk, 1);", "        wait(1);", "    }", "}"]
    report = []
    for m in used:
        L += ["", "bw_addons_%s(base)" % m, "{"]
        for sp in addons[m]:
            at = sp.get("origin")
            pos = "(%s, %s, %s)" % tuple(TT.gsc_num(v) for v in at) if at else \
                "base + (%s, %s, %s)" % tuple(TT.gsc_num(v) for v in (sp.get("offset") or [0, 0, 0]))
            ok = True
            if sp.get("kind") == "wallbuy":
                g = sp["gun"]
                ok = g in mm["maps"][m]["guns"]
                L.append("    level thread bw_wallbuy(%s, %s, %s, %d);" % (pos, TT.gsc_str(g), TT.gsc_str(sp.get("label") or g.replace("_zm", "").upper()),
                                                                          int(sp.get("cost", 1000))))
            elif sp.get("kind") == "perk":
                pk = sp["perk"]
                ok = pk in mm["maps"][m]["perks"]
                L.append("    level thread bw_perkspot(%s, %s, %s, %d);" % (pos, TT.gsc_str(pk), TT.gsc_str(mm["perk_names"].get(pk, pk)),
                                                                            int(sp.get("cost", 2000))))
            else:
                ok = False
            report.append({"map": m, "spot": sp, "known_on_map": ok, "placeholder_position": not at})
        L.append("}")
    return "\n".join(L) + "\n", report


README = """BLACKWING BOX + ROUNDS + MAP ADD-ONS FOR BLACK OPS II ZOMBIES (PLUTONIUM T6) - generated {stamp}
{bar}
STATUS: {verified}
Private-server / offline only (Plutonium). Never for games with online anti-cheat.

Files (copy all three to {script_dir}\\ ; Plutonium runs init() of each on every zombies map)
   scripts\\zm\\bw_box.gsc     Box Maker list '{box_list}' on each stock map (dvar bw_box 0 = stock box)
   scripts\\zm\\bw_rounds.gsc  Round Maker profile '{rkey}', rounds 1-{nr} (dvar bw_rounds 0 = stock rounds)
   scripts\\zm\\bw_addons.gsc  extra wall-buys + perk spots (dvar bw_addons 0 = off; bw_addons_where 1 = show position)

Box per map
{box}

Rounds: start points {sp}, max alive {maxai} (BO2 cap 24), counts solo/4p, health, speed (T6 move speed 0-35 walk,
36-70 run, 71+ sprint) - see report.json. Later rounds keep BO2's own formula.

Add-ons
{addons}
   The default spot positions are PLACEHOLDER offsets from the first player start: set bw_addons_where 1 in the
   console, walk to a free wall / corner, then put the printed numbers into data\\bo2_plutonium_export\\addons.json
   ("origin": [x, y, z]) and run this tool again.

UNVERIFIED names (fix in the .gsc if Plutonium's console names one): level.zombie_weapons[g].is_in_box,
level.customrandomweaponweights, level notify "start_of_round", level.zombie_total / zombie_health / zombie_move_speed,
level.player_starting_points, zombie_vars["zombie_max_ai"], _zm_weapons::weapon_give, _zm_perks::give_perk,
_zm_score::minus_to_player_score, flag "initial_blackscreen_passed", the stock gun / perk names in model_map.json.
"""


def run(box_list="all", rounds_key="*", maps=None, n_rounds=60, lists_path=None, rounds_data=None, addons_path=ADDONS, out=None,
        rounds_dict=None):
    """rounds_dict = the Round Maker's data as it is in the window (saved or not); else rounds_data / the saved file"""
    import box_maker_core as B
    import round_build as R
    mm = TT.model_map(GAME)
    maps = [m for m in (maps or STOCK_MAPS)]
    res = {"ok": False, "game": GAME, "out": None, "box": {}, "rounds": {}, "addons": [], "errors": [],
           "verified": TT.verified_label(GAME)}
    for m in maps:
        if m not in mm["maps"]:
            raise ValueError("unknown stock BO2 map %r (one of %s)" % (m, ", ".join(STOCK_MAPS)))
    out = os.path.abspath(out or TT.out_dir(GAME, "box_rounds"))
    res["out"] = out
    lists = B.load_lists(lists_path) if lists_path else B.load_lists()
    box = [(g, w, ww) for g, w, ww, _src in B.effective(lists, box_list)]
    per_map = {m: map_guns(box, mm, m) for m in maps}
    res["box"] = {m: [{"ours": a, "weight": w, "gun": g, "how": h} for a, w, g, h in rows] for m, rows in per_map.items()}
    data = rounds_dict if rounds_dict is not None else (R.load(rounds_data) if rounds_data else R.load())
    s = R.settings_for(data, rounds_key)
    t1, t4 = R.table(s, n_rounds, 1), R.table(s, n_rounds, 4)
    sp = int(s.get("start_points") or 500)
    max_ai = min(int(s.get("max_alive") or 0), mm["limits"]["max_ai"])
    res["rounds"] = {"key": rounds_key, "rounds": len(t1), "start_points": sp, "max_alive": max_ai,
                     "max_alive_asked": s.get("max_alive"),
                     "first": [{"round": a["round"], "count_1p": a["count"], "count_4p": b["count"], "health": a["health"],
                                "speed": speed_value(a["speed"])} for a, b in list(zip(t1, t4))[:10]]}
    with open(addons_path, encoding="utf-8") as fh:
        addons = json.load(fh).get("maps", {})
    files = {"bw_box": box_gsc(per_map), "bw_rounds": rounds_gsc(rounds_key, s, t1, t4, sp, max_ai)}
    files["bw_addons"], res["addons"] = addons_gsc(addons, mm, maps)
    for nm, txt in files.items():
        TT.write_text(os.path.join(out, "scripts", "zm", nm + ".gsc"), txt)
        for p in TT.lint_gsc(txt, GAME):
            res["errors"].append("%s lint: %s" % (nm, p))
    for a in res["addons"]:
        if not a["known_on_map"]:
            res["errors"].append("add-on on %s names %s, which model_map.json does not list for that map"
                                 % (a["map"], a["spot"].get("gun") or a["spot"].get("perk")))
    btxt = []
    for m, rows in res["box"].items():
        btxt.append("   %s (%s): %d guns" % (m, mm["maps"][m]["title"], len({r["gun"] for r in rows if r["gun"]})))
        btxt += ["      %-24s w%-3s -> %-20s %s" % (r["ours"], r["weight"], r["gun"] or "-", r["how"]) for r in rows]
    atxt = "\n".join("   %s: %s %s cost %s%s" % (a["map"], a["spot"].get("kind"), a["spot"].get("gun") or a["spot"].get("perk"),
                                                a["spot"].get("cost"), " (placeholder position)" if a["placeholder_position"] else "")
                     for a in res["addons"]) or "   (none)"
    TT.write_text(os.path.join(out, "README.txt"), README.format(
        stamp=TT.stamp(), bar="=" * 100, verified=res["verified"], script_dir=TT.SCRIPT_DIR[GAME], box_list=box_list,
        rkey=rounds_key, nr=len(t1), box="\n".join(btxt), sp=sp, maxai=max_ai or "stock", addons=atxt))
    TT.write_json(os.path.join(out, "report.json"), res)
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Box list + rounds + map add-ons -> BO2 zombies GSC (Plutonium T6)")
    ap.add_argument("--box-list", default="all", help="Box Maker list id (all, mustafar, imp_harvest, ...)")
    ap.add_argument("--rounds-key", default="*", help="Round Maker profile key (* = All maps)")
    ap.add_argument("--maps", default="all", help="stock BO2 maps, comma separated, or all")
    ap.add_argument("--rounds", type=int, default=60)
    ap.add_argument("--lists", default=None)
    ap.add_argument("--rounds-data", default=None)
    ap.add_argument("--addons", default=ADDONS)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    maps = None if a.maps == "all" else [m.strip() for m in a.maps.split(",") if m.strip()]
    r = run(a.box_list, a.rounds_key, maps, a.rounds, a.lists, a.rounds_data, a.addons, a.out)
    print("[bo2] %s: box on %d maps, rounds %d, add-ons %d -> %s" % ("OK" if r["ok"] else "PROBLEMS", len(r["box"]),
                                                                     r["rounds"]["rounds"], len(r["addons"]), r["out"]))
    for e in r["errors"]:
        print("FAIL " + e)
    print("RESULT " + json.dumps({k: r[k] for k in ("ok", "game", "out", "errors", "verified")}))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
