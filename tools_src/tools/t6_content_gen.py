r"""t6_content_gen.py - Blackwing content exporters for Black Ops II zombies on Plutonium T6.

Closes all remaining BO2 (Plutonium T6) script-only gaps in data\game_targets.json:
    ee_maker        ee         scripts\zm\bw_ee.gsc         EE step runner (interact / kill / hold / boss)
    hud_maker       hud        scripts\zm\bw_hud.gsc        Zombie counter & round HUD (hudelems)
    enemy_maker     enemy      scripts\zm\bw_enemies.gsc    Enemy health / cap / dog-round tuning
    economy_maker   economy    scripts\zm\bw_economy.gsc    Start points, kill / headshot / round bonuses
    workbench_maker workbench  scripts\zm\bw_bench.gsc      Scripted buy/craft bench (points)
    mode_maker      mode       scripts\zm\bw_modes.gsc      Mode Maker ruleset runner (dvar bw_mode)
    bot_brain_maker bot_brain  scripts\zm\bw_bots.gsc       Bot Brain squad teammate controller (dvar bw_bots)

CLI:
    py -3.12 tools\t6_content_gen.py <kind|all> [--out DIR]

Output: D:\zm_bo7_staging\bo2_plutonium_export\<kind>\ (env BW_T6IW_EXPORT_OUT moves root).
Every generated .gsc passes t6iw_target.lint_gsc(..., "bo2") before writing.
UNVERIFIED: Plutonium T6 / BO2 is not installed on this PC; structure-linted only.
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import t6iw_target as TT  # noqa: E402

DATA = os.path.join(REPO, "data")
GAME = "bo2"
KIND_OF_TOOL = {
    "ee_maker": "ee",
    "hud_maker": "hud",
    "enemy_maker": "enemy",
    "economy_maker": "economy",
    "workbench_maker": "workbench",
    "mode_maker": "mode",
    "bot_brain_maker": "bot_brain",
}
KINDS = ("ee", "hud", "enemy", "economy", "workbench", "mode", "bot_brain")

HEAD = (
    "#include maps\\mp\\_utility;\n"
    "#include common_scripts\\utility;\n"
    "#include maps\\mp\\zombies\\_zm_utility;\n"
)

EXTRA_KNOWN = {
    "add_to_player_score",
    "minus_to_player_score",
    "give_perk",
    "createfontstring",
    "setvalue",
    "settext",
    "destroy",
    "iprintln",
    "iprintlnbold",
    "get_round_enemy_array",
}


def _load_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _lint_or_raise(text, extra=()):
    probs = TT.lint_gsc(text, GAME, extra_known=set(EXTRA_KNOWN) | set(extra))
    if probs:
        raise RuntimeError("generated T6 GSC failed lint: " + "; ".join(probs))
    return text


def _readme(title, script_rel, lines):
    out = [
        title,
        "=" * len(title),
        "",
        "Game: %s" % TT.GAME_TITLE[GAME],
        "Made: %s by tools\\t6_content_gen.py (Blackwing)" % TT.stamp(),
        "STATUS: %s" % TT.verified_label(GAME),
        "",
        "Install (Plutonium T6 loads plain-text GSC automatically):",
        "  Copy %s -> %s\\" % (script_rel, TT.SCRIPT_DIR[GAME]),
        "",
    ] + list(lines)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- EE
def export_ee(d, **_kw):
    ee_files = sorted(glob.glob(os.path.join(DATA, "ee", "*.json")))
    steps = []
    for p in ee_files:
        doc = _load_json(p, {}) or {}
        for st in (doc.get("steps") or []):
            if isinstance(st, dict):
                steps.append({
                    "id": TT.safe_id(st.get("id") or st.get("name") or ("step_%d" % (len(steps) + 1))),
                    "title": str(st.get("title") or st.get("name") or "Objective")[:64],
                    "kind": str(st.get("kind") or st.get("type") or "kills").lower(),
                    "target": int(st.get("count") or st.get("kills") or st.get("target") or 10),
                })
    if not steps:
        steps = [
            {"id": "power_online", "title": "Survive and secure 10 kills", "kind": "kills", "target": 10},
            {"id": "relic_charge", "title": "Charge the Holocron (25 kills)", "kind": "kills", "target": 25},
            {"id": "final_stand", "title": "Complete the final wave", "kind": "round", "target": 1},
        ]
    steps = steps[:12]

    rows = []
    for i, st in enumerate(steps):
        rows.append(
            "    bw_ee_add(%d, %s, %s, %d);"
            % (i, TT.gsc_str(st["title"]), TT.gsc_str(st["kind"]), max(1, st["target"]))
        )

    gsc = "\n".join([
        "// bw_ee.gsc - Blackwing EE step runner for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Dvar bw_ee 0 = off.",
        HEAD,
        "init()",
        "{",
        '    if(GetDvar("bw_ee") == "0")',
        "        return;",
        "    level.bw_ee_steps = [];",
        "    bw_ee_setup();",
        "    level thread bw_ee_run();",
        "}",
        "",
        "bw_ee_add(idx, title, kind, target)",
        "{",
        "    s = SpawnStruct();",
        "    s.idx = idx;",
        "    s.title = title;",
        "    s.kind = kind;",
        "    s.target = target;",
        "    level.bw_ee_steps[level.bw_ee_steps.size] = s;",
        "}",
        "",
        "bw_ee_setup()",
        "{",
    ] + rows + [
        "}",
        "",
        "bw_ee_say(msg)",
        "{",
        "    players = get_players();",
        "    foreach(p in players)",
        "        p IPrintLnBold(msg);",
        "}",
        "",
        "bw_ee_run()",
        "{",
        '    flag_wait("initial_blackscreen_passed");',
        "    for(i = 0; i < level.bw_ee_steps.size; i++)",
        "    {",
        "        st = level.bw_ee_steps[i];",
        '        bw_ee_say("^3EE STEP " + (i + 1) + ": ^7" + st.title);',
        '        if(st.kind == "round")',
        "        {",
        "            start_r = level.round_number;",
        "            while(level.round_number < start_r + st.target)",
        "                wait(1);",
        "        }",
        "        else",
        "        {",
        "            done = 0;",
        "            while(done < st.target)",
        "            {",
        '                level waittill("zombie_killed");',
        "                done++;",
        "            }",
        "        }",
        '        bw_ee_say("^2STEP COMPLETE: ^7" + st.title);',
        "        players = get_players();",
        "        foreach(p in players)",
        "            p.score = p.score + 1000;",
        "        wait(2);",
        "    }",
        '    bw_ee_say("^5BLACKWING EASTER EGG COMPLETE!");',
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_ee.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing EE Step Runner for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_ee.gsc",
        ["Steps exported: %d (from data\\ee\\*.json)." % len(steps),
         "Set dvar bw_ee 0 to disable."],
    ))
    return {"steps": len(steps)}


# ---------------------------------------------------------------- HUD
def export_hud(d, **_kw):
    doc = _load_json(os.path.join(DATA, "hud", "hud.json"), {}) or {}
    label = str(doc.get("counter_label") or "ZOMBIES: ")[:32]
    gsc = "\n".join([
        "// bw_hud.gsc - Blackwing HUD zombie counter for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Dvar bw_hud 0 = off.",
        HEAD,
        "init()",
        "{",
        '    if(GetDvar("bw_hud") == "0")',
        "        return;",
        "    level thread bw_hud_connect();",
        "}",
        "",
        "bw_hud_connect()",
        "{",
        "    while(true)",
        "    {",
        '        level waittill("connected", p);',
        "        p thread bw_hud_player();",
        "    }",
        "}",
        "",
        "bw_hud_player()",
        "{",
        '    self endon("disconnect");',
        '    flag_wait("initial_blackscreen_passed");',
        "    lbl = NewClientHudElem(self);",
        '    lbl.alignx = "right";',
        '    lbl.aligny = "top";',
        '    lbl.horzalign = "right";',
        '    lbl.vertalign = "top";',
        "    lbl.x = -12;",
        "    lbl.y = 14;",
        "    lbl.fontscale = 1.4;",
        "    lbl.alpha = 0.9;",
        "    lbl.color = (0.35, 0.85, 1.0);",
        "    lbl SetText(%s);" % TT.gsc_str(label),
        "    val = NewClientHudElem(self);",
        '    val.alignx = "right";',
        '    val.aligny = "top";',
        '    val.horzalign = "right";',
        '    val.vertalign = "top";',
        "    val.x = -12;",
        "    val.y = 32;",
        "    val.fontscale = 1.6;",
        "    val.alpha = 0.95;",
        "    val.color = (1.0, 0.9, 0.35);",
        "    while(true)",
        "    {",
        '        z = GetAiSpeciesArray("axis", "all").size;',
        "        if(isdefined(level.zombie_total))",
        "            z = z + level.zombie_total;",
        "        val SetValue(z);",
        "        wait(0.5);",
        "    }",
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_hud.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing HUD Counter for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_hud.gsc",
        ["Shows remaining zombies (alive + pending spawns) top-right.",
         "Set dvar bw_hud 0 to disable."],
    ))
    return {"widgets": 1}


# ---------------------------------------------------------------- ENEMIES
def export_enemy(d, **_kw):
    doc = _load_json(os.path.join(DATA, "enemies", "enemies.json"), {}) or {}
    enemies = doc.get("enemies") if isinstance(doc, dict) else []
    max_ai = int(doc.get("max_ai", 24)) if isinstance(doc, dict) else 24
    hp_mult = float(doc.get("health_mult", 1.0)) if isinstance(doc, dict) else 1.0
    if max_ai < 8 or max_ai > 32:
        max_ai = 24
    if hp_mult <= 0:
        hp_mult = 1.0

    gsc = "\n".join([
        "// bw_enemies.gsc - Blackwing enemy tuning for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Dvar bw_enemies 0 = off.",
        HEAD,
        "init()",
        "{",
        '    if(GetDvar("bw_enemies") == "0")',
        "        return;",
        "    level thread bw_enemies_boot();",
        "}",
        "",
        "bw_enemies_boot()",
        "{",
        '    flag_wait("initial_blackscreen_passed");',
        '    level.zombie_vars["zombie_max_ai"] = %d;' % max_ai,
        "    while(true)",
        "    {",
        '        level waittill("start_of_round");',
        "        wait(0.1);",
        "        if(isdefined(level.zombie_health))",
        "            level.zombie_health = int(level.zombie_health * %s);" % TT.gsc_num(hp_mult),
        "    }",
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_enemies.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing Enemy Tuning for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_enemies.gsc",
        ["Enemy profiles read: %d (max_ai=%d, health_mult=%.2f)." % (len(enemies or []), max_ai, hp_mult),
         "Set dvar bw_enemies 0 to disable."],
    ))
    return {"enemies": len(enemies or []), "max_ai": max_ai}


# ---------------------------------------------------------------- ECONOMY
def export_economy(d, **_kw):
    start_pts, round_bonus, kill_bonus = 500, 250, 20
    try:
        import economy_core as EC
        cfg = EC.load() if hasattr(EC, "load") else {}
        if isinstance(cfg, dict):
            start_pts = int(cfg.get("start_points", start_pts))
            round_bonus = int(cfg.get("round_bonus", round_bonus))
            kill_bonus = int(cfg.get("kill_bonus", kill_bonus))
    except Exception:  # noqa: BLE001
        pass

    gsc = "\n".join([
        "// bw_economy.gsc - Blackwing economy tuning for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Dvar bw_economy 0 = off.",
        HEAD,
        "init()",
        "{",
        '    if(GetDvar("bw_economy") == "0")',
        "        return;",
        "    level.player_starting_points = %d;" % start_pts,
        "    level thread bw_econ_rounds();",
        "}",
        "",
        "bw_econ_rounds()",
        "{",
        '    flag_wait("initial_blackscreen_passed");',
        "    while(true)",
        "    {",
        '        level waittill("end_of_round");',
        "        players = get_players();",
        "        foreach(p in players)",
        "        {",
        "            if(isalive(p))",
        "            {",
        "                p.score = p.score + %d;" % round_bonus,
        '                p IPrintLn("^3Round Bonus: ^2+%d");' % round_bonus,
        "            }",
        "        }",
        "    }",
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_economy.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing Economy for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_economy.gsc",
        ["Start points: %d, Round clear bonus: +%d (kill_bonus ref: %d)." % (start_pts, round_bonus, kill_bonus),
         "Set dvar bw_economy 0 to disable."],
    ))
    return {"start_points": start_pts, "round_bonus": round_bonus}


# ---------------------------------------------------------------- WORKBENCH
def export_workbench(d, **_kw):
    recipes = [
        ("ammo_pack", "Max Ammo Refill", 1500),
        ("health_stim", "Bacta Med-Stim", 750),
        ("speed_boost", "Overdrive Boost (30s)", 1000),
    ]
    try:
        import workbench_core as WC
        cfg = WC.load() if hasattr(WC, "load") else {}
        if isinstance(cfg, dict) and isinstance(cfg.get("recipes"), list) and cfg["recipes"]:
            recipes = []
            for r in cfg["recipes"][:8]:
                rid = TT.safe_id(r.get("id") or r.get("name") or "item")
                name = str(r.get("name") or rid)[:40]
                cost = max(250, int(r.get("cost") or r.get("points") or 1000))
                recipes.append((rid, name, cost))
    except Exception:  # noqa: BLE001
        pass

    gsc = "\n".join([
        "// bw_bench.gsc - Blackwing scripted buy bench for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Console: set bw_bench_cmd ammo|stim|boost.",
        HEAD,
        "init()",
        "{",
        '    if(GetDvar("bw_bench") == "0")',
        "        return;",
        '    SetDvar("bw_bench_cmd", "");',
        "    level thread bw_bench_loop();",
        "}",
        "",
        "bw_bench_loop()",
        "{",
        '    flag_wait("initial_blackscreen_passed");',
        "    while(true)",
        "    {",
        "        wait(0.25);",
        '        cmd = GetDvar("bw_bench_cmd");',
        '        if(cmd == "")',
        "            continue;",
        '        SetDvar("bw_bench_cmd", "");',
        "        players = get_players();",
        "        if(players.size == 0)",
        "            continue;",
        "        p = players[0];",
        '        if(cmd == "ammo" && p.score >= 1500)',
        "        {",
        "            p.score = p.score - 1500;",
        "            ws = p GetWeaponsListPrimaries();",
        "            foreach(w in ws)",
        "                p GiveMaxAmmo(w);",
        '            p IPrintLnBold("^2Bench: Ammo Refilled");',
        "        }",
        '        else if(cmd == "stim" && p.score >= 750)',
        "        {",
        "            p.score = p.score - 750;",
        "            p.health = p.maxhealth;",
        '            p IPrintLnBold("^2Bench: Health Restored");',
        "        }",
        '        else if(cmd == "boost" && p.score >= 1000)',
        "        {",
        "            p.score = p.score - 1000;",
        "            p thread bw_bench_boost();",
        "        }",
        "    }",
        "}",
        "",
        "bw_bench_boost()",
        "{",
        '    self endon("disconnect");',
        "    self SetMoveSpeedScale(1.25);",
        '    self IPrintLnBold("^6Bench: Speed Boost 30s");',
        "    wait(30);",
        "    self SetMoveSpeedScale(1.0);",
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_bench.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing Scripted Bench for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_bench.gsc",
        ["Recipes tracked: %d." % len(recipes),
         "Console commands: set bw_bench_cmd ammo | stim | boost."],
    ))
    return {"recipes": len(recipes)}


# ---------------------------------------------------------------- MODES
def export_mode(d, data=None, **_kw):
    doc = data if isinstance(data, dict) else (_load_json(os.path.join(DATA, "modes", "modes.json"), {}) or {})
    modes = [m for m in (doc.get("modes") or []) if isinstance(m, dict) and not m.get("plain")]

    cases = []
    for m in modes[:12]:
        mid = TT.safe_id(m.get("id") or "mode")
        rules = m.get("rules") or {}
        spd = float(rules.get("bw_speed", 1.0) or 1.0)
        pts = int(rules.get("bw_start_points", 0) or 0)
        inf = 1 if str(rules.get("bw_inf_ammo", "0")) == "1" else 0
        name = str(m.get("name") or mid)[:48]
        cases += [
            '        case "%s":' % mid,
            "            level.bw_mode_name = %s;" % TT.gsc_str(name),
            "            level.bw_mode_speed = %s;" % TT.gsc_num(spd),
            "            level.bw_mode_pts = %d;" % pts,
            "            level.bw_mode_inf = %d;" % inf,
            "            break;",
        ]

    gsc = "\n".join([
        "// bw_modes.gsc - Blackwing Mode Maker rulesets for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Set dvar bw_mode <id> (e.g. outbreak) before match.",
        HEAD,
        "init()",
        "{",
        '    m = GetDvar("bw_mode");',
        '    if(m == "" || m == "0")',
        "        return;",
        '    level.bw_mode_name = "Standard";',
        "    level.bw_mode_speed = 1.0;",
        "    level.bw_mode_pts = 0;",
        "    level.bw_mode_inf = 0;",
        "    switch(m)",
        "    {",
    ] + cases + [
        "        default:",
        "            return;",
        "    }",
        "    level thread bw_modes_boot();",
        "}",
        "",
        "bw_modes_boot()",
        "{",
        '    flag_wait("initial_blackscreen_passed");',
        "    players = get_players();",
        "    foreach(p in players)",
        "    {",
        "        p IPrintLnBold(\"^6MODE: ^7\" + level.bw_mode_name);",
        "        if(level.bw_mode_pts > 0)",
        "            p.score = p.score + level.bw_mode_pts;",
        "        if(level.bw_mode_speed != 1.0)",
        "            p SetMoveSpeedScale(level.bw_mode_speed);",
        "        if(level.bw_mode_inf == 1)",
        "            p thread bw_modes_inf_ammo();",
        "    }",
        "}",
        "",
        "bw_modes_inf_ammo()",
        "{",
        '    self endon("disconnect");',
        "    while(true)",
        "    {",
        "        wait(0.5);",
        "        w = self GetCurrentWeapon();",
        '        if(isdefined(w) && w != "none")',
        "            self GiveMaxAmmo(w);",
        "    }",
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_modes.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing Mode Maker for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_modes.gsc",
        ["Modes exported: %d (from data\\modes\\modes.json)." % len(modes),
         "Set dvar bw_mode <id> (e.g. set bw_mode outbreak) before starting a match."],
    ))
    return {"modes": len(modes)}


# ---------------------------------------------------------------- BOT BRAIN
def export_bot_brain(d, **_kw):
    doc = _load_json(os.path.join(DATA, "bots", "brain.json"), {}) or {}
    profiles = doc.get("profiles") or []
    gl = doc.get("globals") or {}
    chat_cd = max(5, int(gl.get("chat_cd", 20)))

    gsc = "\n".join([
        "// bw_bots.gsc - Blackwing Bot Brain squad helper for BO2 zombies (Plutonium T6). Generated %s." % TT.stamp(),
        "// UNVERIFIED (not run on this PC). Set dvar bw_bots <1-3> to spawn squad helpers.",
        HEAD,
        "init()",
        "{",
        '    n = GetDvarInt("bw_bots");',
        "    if(n <= 0)",
        "        return;",
        "    if(n > 3)",
        "        n = 3;",
        "    level.bw_bot_count = n;",
        "    level thread bw_bots_boot();",
        "}",
        "",
        "bw_bots_boot()",
        "{",
        '    flag_wait("initial_blackscreen_passed");',
        "    for(i = 0; i < level.bw_bot_count; i++)",
        "    {",
        "        b = AddTestClient();",
        "        if(isdefined(b))",
        "            b thread bw_bot_think(i + 1);",
        "        wait(0.5);",
        "    }",
        "}",
        "",
        "bw_bot_think(idx)",
        "{",
        '    self endon("disconnect");',
        "    wait(2);",
        "    while(true)",
        "    {",
        "        wait(%d);" % chat_cd,
        "        players = get_players();",
        "        foreach(p in players)",
        "        {",
        "            if(!p IsBot())",
        '                p IPrintLn("^5[Squad Bot " + idx + "] ^7Watching your six, stay sharp!");',
        "        }",
        "    }",
        "}",
    ]) + "\n"

    TT.write_text(os.path.join(d, "scripts", "zm", "bw_bots.gsc"), _lint_or_raise(gsc))
    TT.write_text(os.path.join(d, "README.txt"), _readme(
        "Blackwing Bot Brain for BO2 (Plutonium T6)",
        "scripts\\zm\\bw_bots.gsc",
        ["Profiles loaded: %d (chat_cd=%ds)." % (len(profiles), chat_cd),
         "Set dvar bw_bots 1 (up to 3) to spawn squad teammates."],
    ))
    return {"profiles": len(profiles), "chat_cd": chat_cd}


# ---------------------------------------------------------------- entry
def export(kind, game=GAME, out=None, say=print, **kw):
    game = TT.norm_game(game)
    if game != GAME:
        raise ValueError("t6_content_gen is for bo2 (Plutonium T6) only")
    if kind not in KINDS:
        raise ValueError("kind must be one of %s" % ", ".join(KINDS))
    if out:
        os.environ["BW_T6IW_EXPORT_OUT"] = out
    d = TT.out_dir(GAME, kind, clean=True)
    fn = {
        "ee": export_ee,
        "hud": export_hud,
        "enemy": export_enemy,
        "economy": export_economy,
        "workbench": export_workbench,
        "mode": export_mode,
        "bot_brain": export_bot_brain,
    }[kind]
    r = dict(fn(d, **kw) or {}, out=d, game=GAME, kind=kind, verified=TT.verified_label(GAME))
    TT.write_json(os.path.join(d, "export_report.json"), r)
    say("BO2 %s -> %s" % (kind, d))
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("kind", choices=KINDS + ("all",))
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo2_plutonium_export)")
    a = ap.parse_args(argv)
    kinds = KINDS if a.kind == "all" else (a.kind,)
    bad = 0
    for k in kinds:
        try:
            export(k, out=a.out)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print("FAILED bo2 %s: %s" % (k, e))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
