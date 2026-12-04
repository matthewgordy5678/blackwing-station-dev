r"""zm_oldcod_gen.py - Mystery Box list + Rounds settings -> World at War (T4) / Black Ops 1 (T5) zombiemode scripts
(Target: WaW / BO1 of the Box Maker and the per-map zombie settings; 12-01, claude-old-cod-waw-bo1).

    py -3.12 tools\zm_oldcod_gen.py --game waw|bo1|both --map <map id> [--lists data\box_lists.json]
                                    [--count-pct 100] [--settings data\map_zombie_settings.json]

Box   : the map's list from the Box Maker (tools\box_maker_core.load_lists / effective - read only; the suggested lists
        when data\box_lists.json does not exist). Each gun -> this game's gun (data\<game>_export\model_map.json:
        weapons_by_bo3_id, a word match, then weapons_by_class = a stand-in, flagged). maps\_zm_bw_box.gsc:
          bw_box_include()  include_weapon(<gun>, true) for every gun - call it where the map calls include_weapons()
          bw_box_init()     after maps\_zombiemode::main(): only our guns stay in the box (is_in_box), BO1 also the
                            weights (level.weapon_weighting_funcs, one tiny function per weight). WaW: even odds.
Rounds: data\map_zombie_settings.json for the map (max_alive, spawn_delay_pct, health_pct, health_per_round_pct,
        speed_floor) + --count-pct -> maps\_zm_bw_rounds.gsc bw_rounds_init() (after maps\_zombiemode::main()):
          level.zombie_vars["zombie_max_ai"] (capped at 24), ["zombie_spawn_delay"] x pct, and a watcher that scales
          level.zombie_health / level.zombie_total each time the stock round code sets them, and keeps
          level.zombie_move_speed at the floor (walk 0 / run 36 / sprint 71 on the stock 0-35-70 scale).
Output: D:\zm_bo7_staging\<game>_export\box_rounds\ (maps\*.gsc, README.txt, box_rounds_report.json).
UNVERIFIED: WaW / BO1 Mod Tools are not on this PC; the GSC passed the Blackwing structure lint only.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402

REPO = os.path.dirname(HERE)
SETTINGS = os.path.join(REPO, "data", "map_zombie_settings.json")
WEAPONS = os.path.join(REPO, "data", "weapons_map.json")
SPEED = {"walk": 0, "run": 36, "sprint": 71, "super": 71}
MAX_AI = 24


def load_box(map_id, lists_path=None):
    """[(gun id, weight, ww)] from the Box Maker (read only)"""
    import box_maker_core as B
    lists = B.load_lists(lists_path) if lists_path else B.load_lists()
    return [(g, w, ww) for g, w, ww, _src in B.effective(lists, map_id)]


def gun_info():
    with open(WEAPONS, encoding="utf-8") as fh:
        d = json.load(fh)
    return {g["key"]: g for g in d.get("guns", []) if g.get("key")}


def to_old(gid, ww, info, mm):
    """-> (old gun name, how) how = exact / word / stand-in"""
    import port_bo3_map_oldcod as PORT
    g = info.get(gid, {})
    bo3 = g.get("bo3_id") or ""
    if gid.startswith("bo7:"):
        stem = gid[4:]
        cls = (stem.split("_") + ["", ""])[1]
        cls = {"pi": "pistol", "sm": "smg", "ar": "ar", "lm": "lmg", "sh": "shotgun", "sn": "sniper", "la": "launcher",
               "ww": "wonder", "me": "melee"}.get(cls[:2], "ar")
        return mm["weapons_by_class"].get(cls, mm["weapons_by_class"]["ar"]), "stand-in (BO7 gun %s)" % stem
    if bo3 in mm["weapons_by_bo3_id"]:
        return mm["weapons_by_bo3_id"][bo3], "exact"
    w = PORT.match_gun(bo3 or gid, mm)
    if w:
        return w, "word"
    cls = "wonder" if (ww or g.get("group") == "ww") else (g.get("bo3_class") or "ar")
    return mm["weapons_by_class"].get(cls, mm["weapons_by_class"]["ar"]), "stand-in (%s, class %s)" % (gid, cls)


BOX_GSC = r"""// _zm_bw_box.gsc - Blackwing Mystery Box list for @@TITLE@@ (map '@@MAP@@', @@N@@ guns). Generated @@STAMP@@ by
// tools/zm_oldcod_gen.py. UNVERIFIED (not compiled on this PC). See README.txt.
#include maps\_utility;
#include common_scripts\utility;
#include maps\_zombiemode_utility;

// call in place of / after the map's include_weapons(), BEFORE maps\_zombiemode::main();
bw_box_include()
{
@@INCLUDES@@
}

// call AFTER maps\_zombiemode::main();
bw_box_init()
{
    level.bw_box_guns = [];
@@OURS@@
    keys = GetArrayKeys(level.zombie_weapons);
    for(i = 0; i < keys.size; i++)
    {
        if(!isdefined(level.bw_box_guns[keys[i]]))
            level.zombie_weapons[keys[i]].is_in_box = false;
        else
            level.zombie_weapons[keys[i]].is_in_box = true;
    }
@@WEIGHTS@@
}
@@WFUNCS@@
"""

ROUNDS_GSC = r"""// _zm_bw_rounds.gsc - Blackwing round settings for @@TITLE@@ (map '@@MAP@@'). Generated @@STAMP@@ by
// tools/zm_oldcod_gen.py. UNVERIFIED (not compiled on this PC). Call bw_rounds_init(); after maps\_zombiemode::main();
#include maps\_utility;
#include common_scripts\utility;
#include maps\_zombiemode_utility;

bw_rounds_init()
{
    if(GetDvar("bw_rounds") == "0")
        return;
    level.bw_r_hp_pct = @@HP_PCT@@;
    level.bw_r_hp_round_pct = @@HP_ROUND_PCT@@;
    level.bw_r_count_pct = @@COUNT_PCT@@;
    level.bw_r_speed_from = @@SPEED_FROM@@;
    level.bw_r_speed_min = @@SPEED_MIN@@;
@@MAXAI@@
@@DELAY@@
    level thread bw_rounds_watch();
}

bw_rounds_mult(r)
{
    m = level.bw_r_hp_pct / 100;
    for(i = 1; i < r; i++)
        m = m * (1 + level.bw_r_hp_round_pct / 100);
    return m;
}

// the stock round code sets level.zombie_health / level.zombie_total / level.zombie_move_speed at each round start:
// every new stock value is scaled once (a value we set ourselves is left alone)
bw_rounds_watch()
{
    level.bw_r_hp_set = -1;
    level.bw_r_total_last = -1;
    while(true)
    {
        wait(0.05);
        r = 1;
        if(isdefined(level.round_number))
            r = level.round_number;
        if(isdefined(level.zombie_health) && level.zombie_health != level.bw_r_hp_set)
        {
            level.zombie_health = int(level.zombie_health * bw_rounds_mult(r));
            if(level.zombie_health < 1)
                level.zombie_health = 1;
            level.bw_r_hp_set = level.zombie_health;
        }
        if(isdefined(level.zombie_total))
        {
            if(level.zombie_total > level.bw_r_total_last && level.bw_r_count_pct != 100)
                level.zombie_total = int(level.zombie_total * level.bw_r_count_pct / 100);
            level.bw_r_total_last = level.zombie_total;
        }
        if(level.bw_r_speed_from > 0 && r >= level.bw_r_speed_from && isdefined(level.zombie_move_speed)
            && level.zombie_move_speed < level.bw_r_speed_min)
            level.zombie_move_speed = level.bw_r_speed_min;
    }
}
"""

README = """BLACKWING MYSTERY BOX + ROUNDS FOR {title} - map '{map}' (generated {stamp})
{bar}
STATUS: {verified}

Files: maps\\_zm_bw_box.gsc, maps\\_zm_bw_rounds.gsc, box_rounds_report.json

Install (<root> = the {short} folder with bin\\ raw\\ mods\\)
1. copy maps\\*.gsc to <root>\\raw\\maps\\ (map build) or <root>\\mods\\<map>\\maps\\ (mod build)
2. in maps\\<map>.gsc:
       maps\\_zm_bw_box::bw_box_include();        // where the map calls include_weapons(), BEFORE _zombiemode::main()
       maps\\_zombiemode::main();
       maps\\_zm_bw_box::bw_box_init();
       maps\\_zm_bw_rounds::bw_rounds_init();
3. zone ({zone}): rawfile,maps/_zm_bw_box.gsc  and  rawfile,maps/_zm_bw_rounds.gsc  - plus every gun of the list
   below that the map does not load yet (weapon,sp/<gun> lines; the stock {short} zombie guns ship with the game)
4. build as usual. Dvar bw_rounds 0 turns the round settings off.

Box ({n} guns; {box_note})
{guns}

Rounds
{rounds}

Limits
   - {short} keeps at most {maxai} zombies alive (zombie_max_ai): a higher Map Maker / Enemy Maker cap is cut to {maxai}.
   - Star Wars / BO7 guns have no {short} weapon file: each became the stand-in named above (a real port needs the
     weapon file + models made in the {short} Mod Tools).
   - UNVERIFIED names: include_weapon, level.zombie_weapons[...].is_in_box, level.weapon_weighting_funcs (BO1),
     level.zombie_vars["zombie_max_ai"/"zombie_spawn_delay"], level.zombie_health / zombie_total / zombie_move_speed.
"""


def run(game, map_id, lists_path=None, settings_path=SETTINGS, count_pct=100, out=None):
    game = OT.norm_game(game)
    mm = OT.model_map(game)
    res = {"ok": False, "game": game, "map": map_id, "out": None, "guns": [], "rounds": {}, "errors": [],
           "verified": OT.verified_label(game)}
    out = os.path.abspath(out or OT.out_dir(game, "box_rounds"))
    res["out"] = out
    # ---- box
    info = gun_info()
    eff = load_box(map_id, lists_path)
    merged = {}
    for gid, w, ww in eff:
        name, how = to_old(gid, ww, info, mm)
        res["guns"].append({"ours": gid, "weight": w, "ww": ww, "gun": name, "how": how})
        merged[name] = merged.get(name, 0) + int(w)
    wmax = max(merged.values()) if merged else 1
    inc = ["    include_weapon(%s, true);" % OT.gsc_str(g) for g in sorted(merged)] or ["    // (the box list is empty)"]
    ours = ["    level.bw_box_guns[%s] = true;" % OT.gsc_str(g) for g in sorted(merged)]
    weights, funcs = [], []
    if game == "bo1" and merged:
        weights.append("    if(!isdefined(level.weapon_weighting_funcs))\n        level.weapon_weighting_funcs = [];")
        used = set()
        for g in sorted(merged):
            n = max(1, round(10 * merged[g] / wmax))
            used.add(n)
            weights.append("    level.weapon_weighting_funcs[%s] = ::bw_box_w%d;" % (OT.gsc_str(g), n))
        for n in sorted(used):
            funcs.append("\nbw_box_w%d()\n{\n    return %d;\n}" % (n, n))
    box = (BOX_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@MAP@@", map_id).replace("@@N@@", str(len(merged)))
           .replace("@@STAMP@@", OT.stamp()).replace("@@INCLUDES@@", "\n".join(inc)).replace("@@OURS@@", "\n".join(ours))
           .replace("@@WEIGHTS@@", "\n".join(weights)).replace("@@WFUNCS@@", "".join(funcs)))
    # ---- rounds
    with open(settings_path, encoding="utf-8") as fh:
        S = json.load(fh)
    st = dict(S.get("defaults", {}))
    m = S.get("maps", {}).get(map_id) or S.get("maps", {}).get("imp_" + map_id) or {}
    if m.get("same_as"):
        m = S["maps"].get(m["same_as"], {})
    st.update({k: v for k, v in m.items() if k in st or k in ("title",)})
    max_alive = int(st.get("max_alive") or 0)
    floor = sorted(st.get("speed_floor") or [], key=lambda f: f.get("from", 0))
    sp_from = int(floor[0]["from"]) if floor else 0
    sp_min = SPEED.get(floor[0].get("speed", "walk"), 0) if floor else 0
    rd = {"max_alive": min(max_alive, MAX_AI) if max_alive else 0, "max_alive_asked": max_alive,
          "spawn_delay_pct": st.get("spawn_delay_pct", 100), "health_pct": st.get("health_pct", 100),
          "health_per_round_pct": st.get("health_per_round_pct", 0), "count_pct": count_pct,
          "speed_floor_from": sp_from, "speed_floor_value": sp_min, "settings_found": bool(m)}
    res["rounds"] = rd
    rounds = (ROUNDS_GSC.replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@MAP@@", map_id).replace("@@STAMP@@", OT.stamp())
              .replace("@@HP_PCT@@", OT.gsc_num(rd["health_pct"])).replace("@@HP_ROUND_PCT@@", OT.gsc_num(rd["health_per_round_pct"]))
              .replace("@@COUNT_PCT@@", OT.gsc_num(count_pct)).replace("@@SPEED_FROM@@", str(sp_from))
              .replace("@@SPEED_MIN@@", str(sp_min))
              .replace("@@MAXAI@@", '    level.zombie_vars["zombie_max_ai"] = %d;' % rd["max_alive"] if rd["max_alive"] else
                       "    // max alive: stock")
              .replace("@@DELAY@@", '    if(isdefined(level.zombie_vars["zombie_spawn_delay"]))\n        level.zombie_vars["zombie_spawn_delay"] = '
                       'level.zombie_vars["zombie_spawn_delay"] * %s / 100;' % OT.gsc_num(rd["spawn_delay_pct"])
                       if rd["spawn_delay_pct"] != 100 else "    // spawn delay: stock"))
    OT.write_text(os.path.join(out, "maps", "_zm_bw_box.gsc"), box)
    OT.write_text(os.path.join(out, "maps", "_zm_bw_rounds.gsc"), rounds)
    for nm, txt in (("_zm_bw_box", box), ("_zm_bw_rounds", rounds)):
        for p in OT.lint_gsc(txt, game, extra_known={"maps"}):
            res["errors"].append("%s lint: %s" % (nm, p))
    guns = "\n".join("   %-28s weight %-4s -> %-22s %s" % (g["ours"], g["weight"], g["gun"], g["how"]) for g in res["guns"]) \
        or "   (empty list: the box keeps the map's stock guns)"
    rtxt = "\n".join("   %s: %s" % kv for kv in rd.items())
    OT.write_text(os.path.join(out, "README.txt"), README.format(
        title=OT.GAME_TITLE[game].upper(), map=map_id, stamp=OT.stamp(), bar="=" * 100, verified=res["verified"],
        short=OT.TARGET_NAMES[game], zone=mm["zone_file"], n=len(merged), box_note=mm["box_note"], guns=guns,
        rounds=rtxt, maxai=MAX_AI))
    OT.write_json(os.path.join(out, "box_rounds_report.json"), res)
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Mystery Box list + round settings -> WaW / BO1 GSC")
    ap.add_argument("--game", required=True, help="waw / bo1 / both")
    ap.add_argument("--map", default="all", help="map id of the Box Maker list / map_zombie_settings (e.g. mustafar, imp_harvest)")
    ap.add_argument("--lists", default=None)
    ap.add_argument("--settings", default=SETTINGS)
    ap.add_argument("--count-pct", type=float, default=100)
    a = ap.parse_args(argv)
    games = OT.GAMES if a.game == "both" else (OT.norm_game(a.game),)
    allres = []
    for g in games:
        r = run(g, a.map, a.lists, a.settings, a.count_pct)
        allres.append(r)
        print("[%s] %s: %d box guns (%d stand-ins), rounds %s -> %s" % (
            g, "OK" if r["ok"] else "PROBLEMS", len(r["guns"]), sum("stand-in" in x["how"] for x in r["guns"]), r["rounds"], r["out"]))
        for e in r["errors"]:
            print("FAIL " + e)
    print("RESULT " + json.dumps(allres))
    return 0 if all(r["ok"] for r in allres) else 1


if __name__ == "__main__":
    sys.exit(main())
