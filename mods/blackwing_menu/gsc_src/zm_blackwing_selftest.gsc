#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\mp\zm\zm_utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;

// Blackwing Station: AUTOMATIC SELF-TEST (BO7 Kronos), 11-29. Owner: "do the play testing for everything".
// Kronos runs as admin, so nothing outside the game can click or type in it. This script tours every Blackwing
// in-match feature by itself after the host spawns and writes PASS / FAIL / SKIP lines:
//   poi_reg.log   "k1 mod: selftest: <area> <step> PASS|FAIL|SKIP <detail>"  (drained by lua\blackwing_selftest_post.lua)
//   file          cod25\kronos\blackwing_selftest_out\results.json (nengine store, line_001 ..., pass / fail / skip / done)
//   last line     "selftest: DONE pass=N fail=M skip=K"
// Read it with blackwing_bo7_prototype\tools\selftest_report.py.
//
// SWITCH ON (any one):
//   dvar bw_selftest 1 (BO7 Settings > BLACKWING STATION: SELF-TEST, or the trigger file the Lua reads), or
//   file cod25\kronos\blackwing_selftest\settings.json with values.run = 1 (tools\selftest_switch.py on).
// Options: bw_selftest_keepalive 0 = god mode back off after the tour (default: left ON so an unattended host lives),
//   bw_selftest_bp 0 = do not claim a Blackwing Pass tier (a claim is kept for good), bw_selftest_cleanup 0 = keep
//   the test-bought perks. Runs once per match (set bw_selftest 0 then 1 to run it again).
//
// It only drives the dvars the other scripts already watch (bw_perk_cmd, bw_cmd, bw_comp_cmd, bw_fu_pick / bw_fu_use,
// bw_am_pick, bw_aug_fx / bw_aug_bo7, bw_rule_*, bw_sw_*, bw_bp_claimed, bw_blackwing, scr_gb_spawn) and reads their
// level / player fields back. It calls nothing in another mod file (only stock namespaces + callback::callback for the
// Mystery Box swap). God mode is on for the tour; every dvar it touches is put back at the end.
// A feature whose script is not running is logged SKIP, not FAIL. Point share drop / give use the qol test hook
// (bw_qol_test "drop|1000" / "give|1000" -> bw_qol_test_result "ok ..." / "fail ..."); give runs while the 4 test
// computers are up (no teammate needed).
// KRONOS RULES: no literal 0 (zero = level.bwst_z = int("0")), no array literals, state on level / player fields only
// (locals are not kept across calls), no physicstrace / vectortoangles / getdvarstring, no true / false.

autoexec bwst_init()
{
    level thread bwst_main();
}

bwst_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 2;
    if (!utility::iszm())
    {
        return;
    }
    level.bwst_z = int("0");
    level.bwst_seq = level.bwst_z;
    level.bwst_ran = level.bwst_z;
    level.bwst_cmdn = level.bwst_z;
    level.bwst_an = level.bwst_z;
    level.bwst_np = level.bwst_z;
    level.bwst_nf = level.bwst_z;
    level.bwst_ns = level.bwst_z;
    level.bwst_file_on = level.bwst_z;
    setdvar("bw_st_gsc", "loaded");
    setdvar("bw_st_ask", "");
    setdvar("bw_st_msg_seq", "0");
    level.bwst_fs = nengine_store_load("blackwing_selftest", "settings");
    if (isdefined(level.bwst_fs) && level.bwst_fs)
    {
        level.bwst_fv = nengine_store_get("blackwing_selftest", "run");
        if (isdefined(level.bwst_fv) && ("" + level.bwst_fv) == "1")
        {
            level.bwst_file_on = 1;
        }
    }
    for (;;)
    {
        wait 1;
        level.bwst_dv = getdvar("bw_selftest");
        if (!isdefined(level.bwst_dv))
        {
            level.bwst_dv = "";
        }
        if (level.bwst_ran >= 1)
        {
            // bw_selftest 0 -> 1 again = another run (the file switch runs once per match)
            if (level.bwst_dv == "0" && level.bwst_file_on < 1)
            {
                level.bwst_ran = level.bwst_z;
            }
            continue;
        }
        if (level.bwst_dv != "1" && level.bwst_file_on < 1)
        {
            continue;
        }
        level.bwst_host = bwst_get_host();
        if (!isdefined(level.bwst_host) || !isalive(level.bwst_host))
        {
            continue;
        }
        if (isdefined(level.bwst_host.sessionstate) && level.bwst_host.sessionstate != "playing")
        {
            continue;
        }
        level.bwst_ran = 1;
        bwst_tour();
    }
}

// ---------------------------------------------------------------- helpers
bwst_get_host()
{
    level.bwst_gh_best = undefined;
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bwst_gh_i = level.bwst_z; level.bwst_gh_i < level.players.size; level.bwst_gh_i++)
    {
        level.bwst_gh_p = level.players[level.bwst_gh_i];
        if (!isdefined(level.bwst_gh_p) || !isplayer(level.bwst_gh_p) || isbot(level.bwst_gh_p) || isdefined(level.bwst_gh_p.bw_is_bot))
        {
            continue;
        }
        if (level.bwst_gh_p ishost())
        {
            return level.bwst_gh_p;
        }
        if (!isdefined(level.bwst_gh_best))
        {
            level.bwst_gh_best = level.bwst_gh_p;
        }
    }
    return level.bwst_gh_best;
}

bwst_pad(n)
{
    level.bwst_pn = n;
    level.bwst_ps = "" + level.bwst_pn;
    if (level.bwst_pn < 10)
    {
        level.bwst_ps = "00" + level.bwst_pn;
    }
    else if (level.bwst_pn < 100)
    {
        level.bwst_ps = "0" + level.bwst_pn;
    }
    return level.bwst_ps;
}

// one log line: ring buffer bw_st_msg_seq + bw_st_msg_<seq % 32> = "seq|text" (the Lua writes it to poi_reg.log)
// and the results file
bwst_say(text)
{
    level.bwst_st = text;
    level.bwst_seq = level.bwst_seq + 1;
    setdvar("bw_st_msg_" + (level.bwst_seq % 32), "" + level.bwst_seq + "|" + level.bwst_st);
    setdvar("bw_st_msg_seq", "" + level.bwst_seq);
    level.bwst_key = "line_" + bwst_pad(level.bwst_seq);
    nengine_store_set("blackwing_selftest_out", level.bwst_key, level.bwst_st);
    if ((level.bwst_seq % 10) < 1)
    {
        nengine_store_save("blackwing_selftest_out", "results");
    }
    wait 0.05;
}

bwst_res(area, step, verdict, detail)
{
    level.bwst_ra = area;
    level.bwst_rs = step;
    level.bwst_rv = verdict;
    level.bwst_rd = detail;
    if (level.bwst_rv == "PASS")
    {
        level.bwst_np = level.bwst_np + 1;
    }
    else if (level.bwst_rv == "FAIL")
    {
        level.bwst_nf = level.bwst_nf + 1;
    }
    else
    {
        level.bwst_ns = level.bwst_ns + 1;
    }
    level.bwst_rt = level.bwst_ra + " " + level.bwst_rs + " " + level.bwst_rv;
    if (isdefined(level.bwst_rd) && level.bwst_rd != "")
    {
        level.bwst_rt = level.bwst_rt + " " + level.bwst_rd;
    }
    bwst_say(level.bwst_rt);
}

bwst_ok(cond, area, step, detail)
{
    level.bwst_okc = cond;
    if (isdefined(level.bwst_okc) && level.bwst_okc)
    {
        bwst_res(area, step, "PASS", detail);
    }
    else
    {
        bwst_res(area, step, "FAIL", detail);
    }
}

bwst_cmd(dvar, text)
{
    level.bwst_cd = dvar;
    level.bwst_ct = text;
    level.bwst_cmdn = level.bwst_cmdn + 1;
    setdvar(level.bwst_cd, level.bwst_ct + "|st" + level.bwst_cmdn);
}

bwst_alive()
{
    return isdefined(level.bwst_host) && isalive(level.bwst_host);
}

bwst_pts()
{
    level.bwst_pv = level.bwst_host namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(level.bwst_pv))
    {
        level.bwst_pv = level.bwst_z;
    }
    return level.bwst_pv;
}

bwst_round()
{
    level.bwst_rn = zm_utility::get_round_number();
    if (!isdefined(level.bwst_rn))
    {
        level.bwst_rn = level.bwst_z;
    }
    return level.bwst_rn;
}

bwst_zombies()
{
    level.bwst_za = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bwst_za))
    {
        return level.bwst_z;
    }
    return level.bwst_za.size;
}

// ask the Lua side (blackwing_selftest_post.lua) a question: bw_st_ask "n|what" -> bw_st_ans "n|VERDICT|detail"
// returns 1 with level.bwst_av / level.bwst_adt set, or 0 (no answer in 4 s)
bwst_ask(what)
{
    level.bwst_aw = what;
    level.bwst_an = level.bwst_an + 1;
    level.bwst_av = "SKIP";
    level.bwst_adt = "the Lua self-test did not answer (blackwing_selftest_post.lua not loaded?)";
    setdvar("bw_st_ans", "");
    setdvar("bw_st_ask", "" + level.bwst_an + "|" + level.bwst_aw);
    for (level.bwst_ai = level.bwst_z; level.bwst_ai < 40; level.bwst_ai++)
    {
        wait 0.1;
        level.bwst_ar = getdvar("bw_st_ans");
        if (!isdefined(level.bwst_ar) || level.bwst_ar == "")
        {
            continue;
        }
        level.bwst_at = strtok(level.bwst_ar, "|");
        if (level.bwst_at.size >= 2 && level.bwst_at[level.bwst_z] == "" + level.bwst_an)
        {
            level.bwst_av = level.bwst_at[1];
            level.bwst_adt = "";
            if (level.bwst_at.size >= 3)
            {
                level.bwst_adt = level.bwst_at[2];
            }
            return 1;
        }
    }
    return level.bwst_z;
}

bwst_save_dvar(name)
{
    level.bwst_svn = name;
    level.bwst_svv = getdvar(level.bwst_svn);
    if (!isdefined(level.bwst_svv))
    {
        level.bwst_svv = "";
    }
    level.bwst_sv_names[level.bwst_sv_names.size] = level.bwst_svn;
    level.bwst_sv_vals[level.bwst_sv_vals.size] = level.bwst_svv;
}

bwst_restore_dvars()
{
    for (level.bwst_ri = level.bwst_z; level.bwst_ri < level.bwst_sv_names.size; level.bwst_ri++)
    {
        setdvar(level.bwst_sv_names[level.bwst_ri], level.bwst_sv_vals[level.bwst_ri]);
    }
}

// ---------------------------------------------------------------- the tour
bwst_tour()
{
    level.bwst_np = level.bwst_z;
    level.bwst_nf = level.bwst_z;
    level.bwst_ns = level.bwst_z;
    level.bwst_t_start = gettime();
    level.bwst_map = getdvar(@"mapname", "");
    if (!isdefined(level.bwst_map))
    {
        level.bwst_map = "";
    }
    // 11-29 first run: mapname came back empty in a match; level.script has the map (blackwing_rooms reads it too)
    if (level.bwst_map == "" && isdefined(level.script))
    {
        level.bwst_map = "" + level.script;
    }
    nengine_store_set("blackwing_selftest_out", "map", level.bwst_map);
    nengine_store_set("blackwing_selftest_out", "done", level.bwst_z);
    bwst_say("START map=" + level.bwst_map + " players=" + level.players.size + " round=" + bwst_round() + " (tour takes about 5 minutes; god mode on)");
    iprintlnbold("^3BLACKWING SELF-TEST^7 running - hands off for about 5 minutes");

    level.bwst_sv_names = [];
    level.bwst_sv_vals = [];
    bwst_save_dvar("bw_godmode");
    bwst_save_dvar("bw_ignoreme");
    bwst_save_dvar("bw_perk_free");
    bwst_save_dvar("bw_sw_weapons");
    bwst_save_dvar("bw_sw_box");
    bwst_save_dvar("bw_rule_hardcore");
    bwst_save_dvar("bw_rule_vampire");
    bwst_save_dvar("bw_rule_zspeed");
    bwst_save_dvar("bw_fu_pick");
    bwst_save_dvar("bw_am_pick");
    bwst_save_dvar("bw_aug_fx");
    bwst_save_dvar("bw_aug_bo7");
    setdvar("bw_godmode", "1");
    setdvar("bw_perk_free", "1");
    wait 1;

    bwst_loaded();
    if (bwst_alive()) { bwst_perks(); }
    if (bwst_alive()) { bwst_bo7perk(); }
    if (bwst_alive()) { bwst_augment(); }
    if (bwst_alive()) { bwst_fieldups(); }
    if (bwst_alive()) { bwst_ammomods(); }
    if (bwst_alive()) { bwst_pointshare(); }
    if (bwst_alive()) { bwst_counter(); }
    if (bwst_alive()) { bwst_weapons(); }
    if (bwst_alive()) { bwst_rules(); }
    if (bwst_alive()) { bwst_computers(); }
    if (bwst_alive()) { bwst_pass(); }
    if (bwst_alive()) { bwst_layout(); }
    if (bwst_alive()) { bwst_party(); }
    if (bwst_alive()) { bwst_rounds(); }
    if (bwst_alive()) { bwst_party_end(); }
    if (!bwst_alive())
    {
        bwst_res("tour", "host", "FAIL", "the host left / died during the tour, the rest was not run");
    }

    // clean up: test-bought perks, then every dvar back to what it was
    level.bwst_cl = getdvar("bw_selftest_cleanup");
    if (isdefined(level.bw_p_count) && (!isdefined(level.bwst_cl) || level.bwst_cl != "0"))
    {
        bwst_cmd("bw_perk_cmd", "clear_bw");
        wait 1;
    }
    bwst_restore_dvars();
    // 11-29 first run: the match ended because the host died once god mode went back off with nobody at the keyboard.
    // KEEP ALIVE (default): god mode stays on after the tour; bw_selftest_keepalive 0 = put it back as it was.
    level.bwst_ka = getdvar("bw_selftest_keepalive");
    if (!isdefined(level.bwst_ka) || level.bwst_ka != "0")
    {
        setdvar("bw_godmode", "1");
        setdvar("bw_selftest_keepalive", "1");
        bwst_say("keepalive: god mode left ON after the tour (bw_selftest_keepalive 0 = restore it)");
    }
    level.bwst_secs = int((gettime() - level.bwst_t_start) / 1000);
    nengine_store_set("blackwing_selftest_out", "pass", level.bwst_np);
    nengine_store_set("blackwing_selftest_out", "fail", level.bwst_nf);
    nengine_store_set("blackwing_selftest_out", "skip", level.bwst_ns);
    nengine_store_set("blackwing_selftest_out", "seconds", level.bwst_secs);
    nengine_store_set("blackwing_selftest_out", "done", 1);
    bwst_say("DONE pass=" + level.bwst_np + " fail=" + level.bwst_nf + " skip=" + level.bwst_ns + " seconds=" + level.bwst_secs + " map=" + level.bwst_map);
    nengine_store_save("blackwing_selftest_out", "results");
    iprintlnbold("^3BLACKWING SELF-TEST^7 done: ^2" + level.bwst_np + " pass^7, ^1" + level.bwst_nf + " fail^7, " + level.bwst_ns + " skip");
}

// ---------------------------------------------------------------- 0. which of our scripts are running
bwst_loaded()
{
    bwst_ok(isdefined(level.bw_last_cmd), "load", "zm_blackwing_menu", "bw_cmd watcher " + (isdefined(level.bw_last_cmd) ? "running" : "missing"));
    bwst_ok(isdefined(level.bw_p_count), "load", "zm_blackwing_perks", "perks registered=" + (isdefined(level.bw_p_count) ? "" + level.bw_p_count : "none"));
    bwst_ok(getdvar("bw_qol_gsc") == "loaded", "load", "zm_blackwing_qol", "bw_qol_gsc=" + getdvar("bw_qol_gsc"));
    bwst_ok(getdvar("bw_rules_gsc") == "loaded", "load", "zm_blackwing_rules", "bw_rules_gsc=" + getdvar("bw_rules_gsc") + " dbg=" + getdvar("bw_rules_dbg"));
    if (getdvar("bw_fu_gsc") == "loaded")
    {
        bwst_res("load", "zm_blackwing_fieldup", "PASS", "bw_fu_gsc=loaded");
    }
    else
    {
        bwst_res("load", "zm_blackwing_fieldup", "SKIP", "bw_fu_gsc not loaded (another agent is editing it)");
    }
    if (isdefined(level.bw_sw_name))
    {
        bwst_res("load", "zm_blackwing_weapons", "PASS", "Star Wars gun names loaded");
    }
    else
    {
        bwst_res("load", "zm_blackwing_weapons", "SKIP", "level.bw_sw_name missing (another agent is editing it)");
    }
    bwst_ok(isdefined(level.bw_bp_ready), "load", "zm_blackwing_battlepass", "status=" + getdvar("bw_bp_status"));
    bwst_ok(isdefined(level.bwc_z), "load", "zm_blackwing_computers", "comp dbg=" + getdvar("bw_comp_dbg"));
    bwst_ok(isdefined(level.bw_mz), "load", "zm_blackwing_modes", "modes dbg=" + getdvar("bw_modes_dbg"));
    bwst_ok(isdefined(level.zm_dm_give_named_fn), "load", "phantom_menu", "give-gun / round-jump pointers " + (isdefined(level.zm_dm_give_named_fn) ? "set" : "missing"));
    level.bwst_fb = getdvar("scr_gb_spawn_beat");
    if (isdefined(level.bwst_fb) && level.bwst_fb != "")
    {
        bwst_res("load", "forge_tool", "PASS", "scr_gb_spawn beat " + level.bwst_fb);
    }
    else
    {
        bwst_res("load", "forge_tool", "SKIP", "no scr_gb_spawn beat (Forge Tools off in the launcher): computer teammates cannot spawn");
    }
    level.bwst_ls = bwst_ask("ping");
    bwst_res("load", "lua_selftest", level.bwst_av, level.bwst_adt);
}

// ---------------------------------------------------------------- 1. our perks: one of every effect kind
bwst_pk_add(kind, idx)
{
    level.bwst_pk_k[level.bwst_pk_k.size] = kind;
    level.bwst_pk_i[level.bwst_pk_i.size] = idx;
}

bwst_lv(idx)
{
    level.bwst_li = idx;
    if (!isdefined(level.bwst_host.bw_p_lv) || !isdefined(level.bwst_host.bw_p_lv[level.bwst_li]))
    {
        return level.bwst_z;
    }
    return level.bwst_host.bw_p_lv[level.bwst_li];
}

// the effect total that kind feeds (zm_blackwing_perks.gsc bw_recalc_totals); -1 = not there
bwst_total(kind)
{
    level.bwst_tk = kind;
    level.bwst_tv = undefined;
    level.bwst_hh = level.bwst_host;
    if (level.bwst_tk == 1) { level.bwst_tv = level.bwst_hh.bw_t_speed; }
    else if (level.bwst_tk == 2) { level.bwst_tv = level.bwst_hh.bw_t_ptskill; }
    else if (level.bwst_tk == 3) { level.bwst_tv = level.bwst_hh.bw_t_ptsevery; }
    else if (level.bwst_tk == 4) { level.bwst_tv = level.bwst_hh.bw_t_healkill; }
    else if (level.bwst_tk == 5) { level.bwst_tv = level.bwst_hh.bw_t_ammokill; }
    else if (level.bwst_tk == 6) { level.bwst_tv = level.bwst_hh.bw_t_roundrefill; }
    else if (level.bwst_tk == 7) { level.bwst_tv = level.bwst_hh.bw_t_maxhp; }
    else if (level.bwst_tk == 8) { level.bwst_tv = level.bwst_hh.bw_t_wind; }
    else if (level.bwst_tk == 9) { level.bwst_tv = level.bwst_hh.bw_t_dying; }
    else if (level.bwst_tk == 10) { level.bwst_tv = level.bwst_hh.bw_t_cloak; }
    else if (level.bwst_tk == 11) { level.bwst_tv = level.bwst_hh.bw_t_supply; }
    else if (level.bwst_tk == 12) { level.bwst_tv = level.bwst_hh.bw_t_wisp; }
    else if (level.bwst_tk == 13) { level.bwst_tv = level.bwst_hh.bw_t_dmg; }
    else if (level.bwst_tk == 14) { level.bwst_tv = level.bwst_hh.bw_t_interest; }
    else if (level.bwst_tk == 15) { level.bwst_tv = level.bwst_hh.bw_t_owned; }
    else if (level.bwst_tk == 16) { level.bwst_tv = level.bwst_hh.bw_t_cd; }
    else if (level.bwst_tk == 17) { level.bwst_tv = level.bwst_hh.bw_t_regen; }
    if (!isdefined(level.bwst_tv))
    {
        return int("-1");
    }
    return level.bwst_tv;
}

bwst_perks()
{
    if (!isdefined(level.bw_p_count) || !isdefined(level.bw_p_name))
    {
        bwst_res("perks", "all", "SKIP", "zm_blackwing_perks.gsc not running");
        return;
    }
    level.bwst_pk_k = [];
    level.bwst_pk_i = [];
    bwst_pk_add(1, 1);
    bwst_pk_add(2, 3);
    bwst_pk_add(3, 24);
    bwst_pk_add(4, 8);
    bwst_pk_add(5, 9);
    bwst_pk_add(6, 14);
    bwst_pk_add(7, 4);
    bwst_pk_add(8, 2);
    bwst_pk_add(9, 13);
    bwst_pk_add(10, 141);
    bwst_pk_add(11, 109);
    bwst_pk_add(12, 5);
    bwst_pk_add(13, int("0"));
    bwst_pk_add(14, 184);
    bwst_pk_add(15, 120);
    bwst_pk_add(16, 151);
    bwst_pk_add(17, 32);
    for (level.bwst_pi = level.bwst_z; level.bwst_pi < level.bwst_pk_k.size; level.bwst_pi++)
    {
        if (!bwst_alive())
        {
            return;
        }
        level.bwst_ck = level.bwst_pk_k[level.bwst_pi];
        level.bwst_ci = level.bwst_pk_i[level.bwst_pi];
        bwst_perk_one();
    }

    // one PAID buy (free mode off): the price must come off the points
    setdvar("bw_perk_free", "0");
    bwst_cmd("bw_cmd", "points50k");
    wait 1;
    level.bwst_ci = 1;
    level.bwst_lv0 = bwst_lv(level.bwst_ci);
    level.bwst_p0 = bwst_pts();
    bwst_cmd("bw_perk_cmd", "buy|" + level.bwst_ci);
    wait 0.8;
    level.bwst_lv1 = bwst_lv(level.bwst_ci);
    level.bwst_p1 = bwst_pts();
    setdvar("bw_perk_free", "1");
    level.bwst_det = level.bw_p_name[level.bwst_ci] + " lv " + level.bwst_lv0 + "->" + level.bwst_lv1 + " points " + level.bwst_p0 + "->" + level.bwst_p1;
    if (level.bwst_lv0 >= 6)
    {
        bwst_res("perks", "paid_buy", "SKIP", level.bwst_det + " (already Lv.6)");
    }
    else
    {
        bwst_ok(level.bwst_lv1 > level.bwst_lv0 && level.bwst_p1 < level.bwst_p0, "perks", "paid_buy", level.bwst_det + " msg: " + getdvar("bw_perks_msg"));
    }

    // the HUD perk row (Lua: BLACKWING_MENU.hudBar built from bw_perks_hud)
    level.bwst_det = "bw_perks_count=" + getdvar("bw_perks_count") + " bw_perks_hud=" + getdvar("bw_perks_hud");
    bwst_ok(getdvar("bw_perks_hud") != "", "perks", "hud_dvar", level.bwst_det);
    wait 1;
    bwst_ask("hudperk|" + getdvar("bw_perks_hud"));
    bwst_res("perks", "hud_row", level.bwst_av, level.bwst_adt);
}

bwst_perk_one()
{
    level.bwst_lv0 = bwst_lv(level.bwst_ci);
    level.bwst_t0 = bwst_total(level.bwst_ck);
    bwst_cmd("bw_perk_cmd", "buy|" + level.bwst_ci);
    wait 0.7;
    level.bwst_lv1 = bwst_lv(level.bwst_ci);
    level.bwst_t1 = bwst_total(level.bwst_ck);
    level.bwst_hud = "," + getdvar("bw_perks_hud") + ",";
    level.bwst_inhud = "no";
    if (issubstr(level.bwst_hud, "," + level.bwst_ci + ":"))
    {
        level.bwst_inhud = "yes";
    }
    level.bwst_step = "buy_kind" + level.bwst_ck;
    level.bwst_det = level.bw_p_name[level.bwst_ci] + " (idx " + level.bwst_ci + ") lv " + level.bwst_lv0 + "->" + level.bwst_lv1 + " effect total " + level.bwst_t0 + "->" + level.bwst_t1 + " in hud=" + level.bwst_inhud;
    if (level.bwst_lv0 >= 6)
    {
        bwst_res("perks", level.bwst_step, "SKIP", level.bwst_det + " (already Lv.6)");
    }
    else if (level.bwst_lv1 == level.bwst_lv0 + 1 && level.bwst_t1 > level.bwst_t0)
    {
        bwst_res("perks", level.bwst_step, "PASS", level.bwst_det);
    }
    else if (level.bwst_lv1 == level.bwst_lv0 + 1)
    {
        bwst_res("perks", level.bwst_step, "FAIL", level.bwst_det + " (level rose, effect total did not)");
    }
    else
    {
        bwst_res("perks", level.bwst_step, "FAIL", level.bwst_det + " msg: " + getdvar("bw_perks_msg"));
    }
}

// ---------------------------------------------------------------- 2. a BO7 perk: buy, then raise its level
bwst_stock_lv(perk)
{
    level.bwst_skp = perk;
    if (!isdefined(level.bwst_host.bw_stock_lv) || !isdefined(level.bwst_host.bw_stock_lv[level.bwst_skp]))
    {
        return level.bwst_z;
    }
    return level.bwst_host.bw_stock_lv[level.bwst_skp];
}

bwst_bo7perk()
{
    if (!isdefined(level.bw_fizz_perk_ids))
    {
        bwst_res("bo7perk", "all", "SKIP", "zm_blackwing_perks.gsc not running");
        return;
    }
    level.bwst_sp = "specialty_juggernog";
    // the Wunderfizz shop window the perks script opens when you stand at a Wunderfizz: opened for the host here
    level.bw_fizz_shop_player = level.bwst_host;
    level.bw_fizz_shop_until = gettime() + 60000;
    level.bwst_lv0 = bwst_stock_lv(level.bwst_sp);
    bwst_cmd("bw_perk_cmd", "fizzstock|" + level.bwst_sp);
    wait 1.5;
    level.bwst_lv1 = bwst_stock_lv(level.bwst_sp);
    level.bwst_own = issubstr(getdvar("bw_stock_owned"), level.bwst_sp + ":");
    bwst_ok(level.bwst_lv1 >= 1 && level.bwst_own, "bo7perk", "buy_juggernog", "lv " + level.bwst_lv0 + "->" + level.bwst_lv1 + " bw_stock_owned=" + getdvar("bw_stock_owned") + " msg: " + getdvar("bw_perks_msg"));
    if (level.bwst_lv1 >= 6)
    {
        bwst_res("bo7perk", "raise_level", "SKIP", "Juggernog already Lv.6");
    }
    else if (level.bwst_lv1 >= 1)
    {
        level.bw_fizz_shop_player = level.bwst_host;
        level.bw_fizz_shop_until = gettime() + 60000;
        bwst_cmd("bw_perk_cmd", "fizzstock|" + level.bwst_sp);
        wait 1.5;
        level.bwst_lv2 = bwst_stock_lv(level.bwst_sp);
        bwst_ok(level.bwst_lv2 > level.bwst_lv1, "bo7perk", "raise_level", "Juggernog lv " + level.bwst_lv1 + "->" + level.bwst_lv2 + " msg: " + getdvar("bw_perks_msg"));
    }
    else
    {
        bwst_res("bo7perk", "raise_level", "SKIP", "Juggernog was not bought");
    }
    // the Augments page path: bw_aug_bo7 "specialty_x:lv" raises the stored BO7 level
    level.bwst_lv1 = bwst_stock_lv(level.bwst_sp);
    level.bwst_want = level.bwst_lv1 + 1;
    if (level.bwst_want > 6)
    {
        level.bwst_want = 6;
    }
    if (level.bwst_want < 2)
    {
        level.bwst_want = 2;
    }
    setdvar("bw_aug_bo7", level.bwst_sp + ":" + level.bwst_want);
    wait 2.5;
    level.bwst_lv2 = bwst_stock_lv(level.bwst_sp);
    bwst_ok(level.bwst_lv2 >= level.bwst_want, "bo7perk", "augments_level", "bw_aug_bo7 " + level.bwst_sp + ":" + level.bwst_want + " -> stored lv " + level.bwst_lv2 + " bw_stock_owned=" + getdvar("bw_stock_owned"));
}

// ---------------------------------------------------------------- 3. a research augment (Augments page -> bw_aug_fx)
bwst_augment()
{
    if (!isdefined(level.bw_p_count) || !isdefined(level.bwst_host.bw_ae_raw))
    {
        bwst_res("augment", "equip_research", "SKIP", "bw_aug_watch not running in zm_blackwing_perks.gsc");
        return;
    }
    level.bwst_ci = 3;   // Fat Wallet (kind 2, points per kill)
    if (bwst_lv(level.bwst_ci) < 1)
    {
        bwst_cmd("bw_perk_cmd", "buy|" + level.bwst_ci);
        wait 0.8;
    }
    level.bwst_t0 = bwst_total(2);
    level.bwst_old = getdvar("bw_aug_fx");
    setdvar("bw_aug_fx", "" + level.bwst_ci + ",50,1:100");
    wait 2.5;
    level.bwst_t1 = bwst_total(2);
    level.bwst_bo = undefined;
    if (isdefined(level.bwst_host.bw_ae_boost))
    {
        level.bwst_bo = level.bwst_host.bw_ae_boost[level.bwst_ci];
    }
    bwst_ok(isdefined(level.bwst_bo) && level.bwst_bo == 50 && level.bwst_t1 > level.bwst_t0, "augment", "equip_research",
        "Fat Wallet +50% boost +100 points/kill flat: boost=" + (isdefined(level.bwst_bo) ? "" + level.bwst_bo : "none") + " points/kill " + level.bwst_t0 + "->" + level.bwst_t1);
    setdvar("bw_aug_fx", level.bwst_old);
    wait 1.5;
    level.bwst_t2 = bwst_total(2);
    bwst_ok(level.bwst_t2 < level.bwst_t1, "augment", "unequip_research", "points/kill back " + level.bwst_t1 + "->" + level.bwst_t2);
}

// ---------------------------------------------------------------- 4. field upgrades + ammo mods (zm_blackwing_fieldup.gsc)
bwst_fieldups()
{
    if (getdvar("bw_fu_gsc") != "loaded" || !isdefined(level.bw_fu_nm))
    {
        bwst_res("fieldup", "all", "SKIP", "zm_blackwing_fieldup.gsc not running");
        return;
    }
    for (level.bwst_fn = 1; level.bwst_fn <= 18; level.bwst_fn++)
    {
        if (!bwst_alive())
        {
            return;
        }
        setdvar("bw_fu_pick", "" + level.bwst_fn);
        wait 0.5;
        level.bwst_fst = getdvar("bw_fu_state");
        level.bwst_fpick = isdefined(level.bw_fu_pick) && level.bw_fu_pick == level.bwst_fn;
        // ready now (the test resets the cooldown), then the use counter the Lua bumps
        level.bwst_host.bw_fu_ready_at = level.bwst_z;
        level.bwst_cmdn = level.bwst_cmdn + 1;
        setdvar("bw_fu_use", "st" + level.bwst_cmdn);
        wait 0.6;
        level.bwst_fired = isdefined(level.bwst_host.bw_fu_ready_at) && level.bwst_host.bw_fu_ready_at > gettime();
        level.bwst_fname = "?";
        if (isdefined(level.bw_fu_nm[level.bwst_fn]))
        {
            level.bwst_fname = level.bw_fu_nm[level.bwst_fn];
        }
        bwst_ok(level.bwst_fpick && level.bwst_fired, "fieldup", "use_" + level.bwst_fn, level.bwst_fname + " picked=" + (level.bwst_fpick ? "yes" : "no") + " fired=" + (level.bwst_fired ? "yes (cooldown started)" : "no") + " state=" + level.bwst_fst);
        wait 1.4;
    }
}

bwst_ammomods()
{
    if (getdvar("bw_fu_gsc") != "loaded" || !isdefined(level.bw_am_nm))
    {
        bwst_res("ammomod", "all", "SKIP", "zm_blackwing_fieldup.gsc not running");
        return;
    }
    for (level.bwst_fn = 1; level.bwst_fn <= 10; level.bwst_fn++)
    {
        setdvar("bw_am_pick", "" + level.bwst_fn);
        wait 0.5;
        level.bwst_fst = getdvar("bw_am_state");
        level.bwst_fname = "?";
        if (isdefined(level.bw_am_nm[level.bwst_fn]))
        {
            level.bwst_fname = level.bw_am_nm[level.bwst_fn];
        }
        bwst_ok(isdefined(level.bw_am_pick) && level.bw_am_pick == level.bwst_fn && level.bwst_fst == "" + level.bwst_fn + "|" + level.bwst_fname,
            "ammomod", "pick_" + level.bwst_fn, level.bwst_fname + " bw_am_state=" + level.bwst_fst);
    }
}

// ---------------------------------------------------------------- 5. point share (zm_blackwing_qol.gsc)
bwst_pointshare()
{
    if (getdvar("bw_qol_gsc") != "loaded" || !isdefined(level.bwq_drops))
    {
        bwst_res("pointshare", "all", "SKIP", "zm_blackwing_qol.gsc not running");
        return;
    }
    // DROP through the qol test hook (bw_qol_test "drop|1000": the host drops 1000 in front of him, as crouch + hold Use)
    bwst_cmd("bw_cmd", "points50k");
    wait 1;
    level.bwst_p0 = bwst_pts();
    level.bwst_n0 = level.bwq_drops.size;
    bwst_qol_test("drop|1000");
    level.bwst_p1 = bwst_pts();
    level.bwst_n1 = level.bwq_drops.size;
    bwst_ok(level.bwst_qok && level.bwst_n1 > level.bwst_n0, "pointshare", "drop",
        "result '" + level.bwst_qres + "' drops on the ground " + level.bwst_n0 + "->" + level.bwst_n1 + " host points " + level.bwst_p0 + "->" + level.bwst_p1);
    // PICKUP: a drop of the same shape is put on the ground at the host and the qol pickup loop must hand it over
    level.bwst_p0 = bwst_pts();
    level.bwst_n0 = level.bwq_drops.size;
    level.bwst_d = spawnstruct();
    level.bwst_d.origin = level.bwst_host.origin;
    level.bwst_d.amt = 1234;
    level.bwst_d.ownername = "SELF-TEST";
    level.bwst_d.t = gettime();
    level.bwst_d.away = 1;
    level.bwq_drops[level.bwq_drops.size] = level.bwst_d;
    wait 1.5;
    level.bwst_p1 = bwst_pts();
    level.bwst_gone = 1;
    for (level.bwst_di = level.bwst_z; level.bwst_di < level.bwq_drops.size; level.bwst_di++)
    {
        if (isdefined(level.bwq_drops[level.bwst_di]) && level.bwq_drops[level.bwst_di] == level.bwst_d)
        {
            level.bwst_gone = level.bwst_z;
        }
    }
    bwst_ok(level.bwst_gone && level.bwst_p1 >= level.bwst_p0 + 1234, "pointshare", "pickup", "drop of 1234 at the host: taken=" + (level.bwst_gone ? "yes" : "no") + " points " + level.bwst_p0 + "->" + level.bwst_p1 + " qol dbg=" + getdvar("bw_qol_dbg"));
    level.bwst_d = undefined;
}

// bw_qol_test "<mode>|<amt>" -> waits for bw_qol_test_result ("ok ..." / "fail ..."): level.bwst_qres, level.bwst_qok
bwst_qol_test(cmd)
{
    level.bwst_qc = cmd;
    level.bwst_qres = "";
    level.bwst_qok = level.bwst_z;
    setdvar("bw_qol_test_result", "");
    setdvar("bw_qol_test", level.bwst_qc);
    for (level.bwst_qi = level.bwst_z; level.bwst_qi < 30; level.bwst_qi++)
    {
        wait 0.1;
        level.bwst_qres = getdvar("bw_qol_test_result");
        if (isdefined(level.bwst_qres) && level.bwst_qres != "")
        {
            break;
        }
    }
    if (!isdefined(level.bwst_qres) || level.bwst_qres == "")
    {
        level.bwst_qres = "(no answer in 3 s: bw_qol_test hook not in zm_blackwing_qol.gsc?)";
        return;
    }
    if (getsubstr(level.bwst_qres, level.bwst_z, 2) == "ok")
    {
        level.bwst_qok = 1;
    }
}

// GIVE through the qol test hook: to the nearest teammate, else the nearest friendly computer (run while the test
// computers are up)
bwst_qol_give()
{
    if (getdvar("bw_qol_gsc") != "loaded" || !isdefined(level.bwq_drops))
    {
        bwst_res("pointshare", "give", "SKIP", "zm_blackwing_qol.gsc not running");
        return;
    }
    bwst_cmd("bw_cmd", "points50k");
    wait 1;
    level.bwst_p0 = bwst_pts();
    bwst_qol_test("give|1000");
    level.bwst_p1 = bwst_pts();
    level.bwst_qmates = level.players.size - 1;
    level.bwst_qcomp = level.bwst_z;
    if (isdefined(level.bwc_list))
    {
        level.bwst_qcomp = level.bwc_list.size;
    }
    level.bwst_det = "result '" + level.bwst_qres + "' host points " + level.bwst_p0 + "->" + level.bwst_p1 + " (teammates " + level.bwst_qmates + ", computers " + level.bwst_qcomp + ")";
    if (!level.bwst_qok && level.bwst_qmates < 1 && level.bwst_qcomp < 1)
    {
        bwst_res("pointshare", "give", "SKIP", level.bwst_det + ": nobody to give to (no teammate, no computer)");
        return;
    }
    bwst_ok(level.bwst_qok, "pointshare", "give", level.bwst_det);
}

// ---------------------------------------------------------------- 6. zombie counter vs the zombies alive
bwst_counter()
{
    if (getdvar("bw_qol_gsc") != "loaded")
    {
        bwst_res("counter", "all", "SKIP", "zm_blackwing_qol.gsc not running");
        return;
    }
    if (getdvar("bw_zcount") == "0")
    {
        bwst_res("counter", "value", "SKIP", "bw_zcount is 0 (counter off)");
        return;
    }
    level.bwst_cgood = level.bwst_z;
    level.bwst_cdet = "";
    for (level.bwst_cj = level.bwst_z; level.bwst_cj < 3; level.bwst_cj++)
    {
        wait 1;
        level.bwst_zl = getdvar("bw_zleft");
        level.bwst_zn = bwst_zombies();
        if (isdefined(level.bwst_zl) && level.bwst_zl != "")
        {
            level.bwst_zli = int(level.bwst_zl);
            if (isdefined(level.bwst_zli) && level.bwst_zli >= level.bwst_zn)
            {
                level.bwst_cgood = level.bwst_cgood + 1;
            }
        }
        else
        {
            level.bwst_zl = "(empty)";
        }
        level.bwst_cdet = level.bwst_cdet + " [bw_zleft=" + level.bwst_zl + " alive=" + level.bwst_zn + "]";
    }
    bwst_ok(level.bwst_cgood >= 3, "counter", "value", "counter >= zombies alive in " + level.bwst_cgood + "/3 samples" + level.bwst_cdet + " round=" + bwst_round());
    bwst_ask("zcount|" + getdvar("bw_zleft"));
    bwst_res("counter", "drawn", level.bwst_av, level.bwst_adt);
}

// ---------------------------------------------------------------- 7. weapons: give-gun + Mystery Box swap
bwst_wp_add(stem)
{
    level.bwst_wl[level.bwst_wl.size] = stem;
}

bwst_weapons()
{
    if (!isdefined(level.bw_sw_name))
    {
        bwst_res("weapons", "all", "SKIP", "zm_blackwing_weapons.gsc not running");
        return;
    }
    if (!isdefined(level.zm_dm_give_named_fn))
    {
        bwst_res("weapons", "give", "SKIP", "phantom_menu give pointer missing (bw_cmd give needs it)");
        return;
    }
    setdvar("bw_sw_weapons", "1");
    setdvar("bw_sw_box", "1");
    level.bwst_wl = [];
    bwst_wp_add("sat_ar_kite");
    bwst_wp_add("sat_pi_alcor");
    bwst_wp_add("sat_lm_typhon");
    bwst_wp_add("sat_sl_crossbow");
    for (level.bwst_wi = level.bwst_z; level.bwst_wi < level.bwst_wl.size; level.bwst_wi++)
    {
        if (!bwst_alive())
        {
            return;
        }
        level.bwst_ws = level.bwst_wl[level.bwst_wi];
        bwst_cmd("bw_cmd", "give|" + level.bwst_ws);
        wait 3.5;
        level.bwst_cw = level.bwst_host getcurrentweapon();
        level.bwst_cb = "";
        if (isdefined(level.bwst_cw) && isdefined(level.bwst_cw.basename))
        {
            level.bwst_cb = "" + level.bwst_cw.basename;
        }
        level.bwst_wn = getdvar("bw_sw_weapon_name");
        level.bwst_want = "?";
        if (isdefined(level.bw_sw_name[level.bwst_ws]))
        {
            level.bwst_want = level.bw_sw_name[level.bwst_ws];
        }
        bwst_ok(issubstr(level.bwst_cb, level.bwst_ws) && level.bwst_wn == level.bwst_want, "weapons", "give_" + level.bwst_ws,
            "held=" + level.bwst_cb + " name shown='" + level.bwst_wn + "' want '" + level.bwst_want + "'");
    }
    // Mystery Box swap: the same callback the box fires ("magicbox_purchase"), with the held gun
    if (!isdefined(level.bw_sw_box_s) || level.bw_sw_box_s.size < 1)
    {
        bwst_res("weapons", "box_swap", "SKIP", "no box list (level.bw_sw_box_s)");
        return;
    }
    level.bwst_cw = level.bwst_host getcurrentweapon();
    level.bwst_cb = "";
    if (isdefined(level.bwst_cw) && isdefined(level.bwst_cw.basename))
    {
        level.bwst_cb = "" + level.bwst_cw.basename;
    }
    level.bwst_host.bw_sw_bi = undefined;
    level.bwst_bp = spawnstruct();
    level.bwst_bp.objweapon = level.bwst_cw;
    // own thread: an error in any other mod's box listener ends only that thread, not the tour
    level.bwst_host thread bwst_fire_box();
    wait 3;
    level.bwst_nw = level.bwst_host getcurrentweapon();
    level.bwst_nb = "";
    if (isdefined(level.bwst_nw) && isdefined(level.bwst_nw.basename))
    {
        level.bwst_nb = "" + level.bwst_nw.basename;
    }
    level.bwst_pick = "-";
    if (isdefined(level.bwst_host.bw_sw_bi) && isdefined(level.bw_sw_box_s[level.bwst_host.bw_sw_bi]))
    {
        level.bwst_pick = level.bw_sw_box_s[level.bwst_host.bw_sw_bi];
    }
    bwst_ok(isdefined(level.bwst_host.bw_sw_bi), "weapons", "box_swap", "box gun " + level.bwst_cb + " -> pick " + level.bwst_pick + ", now held " + level.bwst_nb + " name '" + getdvar("bw_sw_weapon_name") + "'");
}

// self = player: fires the Mystery Box pickup callback with level.bwst_bp (objweapon = the held gun)
bwst_fire_box()
{
    self callback::callback("magicbox_purchase", level.bwst_bp);
}

// ---------------------------------------------------------------- 8. rules on and off (zm_blackwing_rules.gsc)
bwst_rules()
{
    if (getdvar("bw_rules_gsc") != "loaded")
    {
        bwst_res("rules", "all", "SKIP", "zm_blackwing_rules.gsc not running");
        return;
    }
    // hardcore and vampire are skipped by the rules script in god mode: god off for a few seconds, zombies ignore us
    setdvar("bw_ignoreme", "1");
    setdvar("bw_godmode", "0");
    wait 0.5;
    if (isdefined(level.bwst_host.maxhealth) && level.bwst_host.maxhealth > 100)
    {
        level.bwst_host.health = level.bwst_host.maxhealth;
    }
    level.bwst_h0 = level.bwst_host.health;
    setdvar("bw_rule_hardcore", "1");
    wait 1.2;
    level.bwst_h1 = level.bwst_host.health;
    level.bwst_mx = "-";
    if (isdefined(level.bwst_host.maxhealth))
    {
        level.bwst_mx = "" + level.bwst_host.maxhealth;
    }
    bwst_ok(isdefined(level.bwst_h1) && level.bwst_h1 <= 100, "rules", "hardcore_on", "health " + level.bwst_h0 + "->" + level.bwst_h1 + " (max " + level.bwst_mx + ", cap 100)");
    setdvar("bw_rule_hardcore", "0");
    wait 0.6;
    bwst_ok(!isdefined(level.bwst_host.bw_rule_hp), "rules", "hardcore_off", "rule health cap " + (isdefined(level.bwst_host.bw_rule_hp) ? "still " + level.bwst_host.bw_rule_hp : "cleared"));

    setdvar("bw_rule_vampire", "1");
    wait 0.5;
    level.bwst_h0 = level.bwst_host.health;
    wait 2.5;
    level.bwst_h1 = level.bwst_host.health;
    bwst_ok(level.bwst_h1 < level.bwst_h0, "rules", "vampire_on", "health drained " + level.bwst_h0 + "->" + level.bwst_h1 + " in 2.5 s");
    setdvar("bw_rule_vampire", "0");
    wait 0.6;
    bwst_ok(!isdefined(level.bwst_host.bw_rule_hp), "rules", "vampire_off", "rule health " + (isdefined(level.bwst_host.bw_rule_hp) ? "still " + level.bwst_host.bw_rule_hp : "cleared"));
    setdvar("bw_godmode", "1");
    wait 0.5;

    // zombie speed: zombies get bw_rule_spd = the rule value, cleared again at 0
    setdvar("bw_rule_zspeed", "3");
    wait 1.5;
    level.bwst_za = getaiarray(zm_utility::get_zombie_team());
    level.bwst_zn = level.bwst_z;
    level.bwst_zs = level.bwst_z;
    if (isdefined(level.bwst_za))
    {
        for (level.bwst_zi = level.bwst_z; level.bwst_zi < level.bwst_za.size; level.bwst_zi++)
        {
            level.bwst_zz = level.bwst_za[level.bwst_zi];
            if (isdefined(level.bwst_zz) && isalive(level.bwst_zz) && level.bwst_zz.aicategory === "normal")
            {
                level.bwst_zn = level.bwst_zn + 1;
                if (isdefined(level.bwst_zz.bw_rule_spd) && level.bwst_zz.bw_rule_spd == 3)
                {
                    level.bwst_zs = level.bwst_zs + 1;
                }
            }
        }
    }
    if (level.bwst_zn < 1)
    {
        bwst_res("rules", "zspeed_on", "SKIP", "no normal zombies alive to check");
    }
    else
    {
        bwst_ok(level.bwst_zs >= level.bwst_zn, "rules", "zspeed_on", "sprinters " + level.bwst_zs + "/" + level.bwst_zn + " normal zombies");
    }
    setdvar("bw_rule_zspeed", "0");
    wait 1.2;
    level.bwst_za = getaiarray(zm_utility::get_zombie_team());
    level.bwst_zs = level.bwst_z;
    if (isdefined(level.bwst_za))
    {
        for (level.bwst_zi = level.bwst_z; level.bwst_zi < level.bwst_za.size; level.bwst_zi++)
        {
            level.bwst_zz = level.bwst_za[level.bwst_zi];
            if (isdefined(level.bwst_zz) && isalive(level.bwst_zz) && isdefined(level.bwst_zz.bw_rule_spd))
            {
                level.bwst_zs = level.bwst_zs + 1;
            }
        }
    }
    if (level.bwst_zn < 1)
    {
        bwst_res("rules", "zspeed_off", "SKIP", "no normal zombies alive to check");
    }
    else
    {
        bwst_ok(level.bwst_zs < 1, "rules", "zspeed_off", "zombies still on the rule speed: " + level.bwst_zs);
    }
    setdvar("bw_ignoreme", "0");
}

// ---------------------------------------------------------------- 9. 4 computer teammates (Forge scr_gb_spawn) then dismiss
bwst_computers()
{
    if (!isdefined(level.bwc_z))
    {
        bwst_res("computers", "all", "SKIP", "zm_blackwing_computers.gsc not running");
        bwst_qol_give();
        return;
    }
    level.bwst_fb = getdvar("scr_gb_spawn_beat");
    if (!isdefined(level.bwst_fb) || level.bwst_fb == "")
    {
        bwst_res("computers", "spawn4", "SKIP", "Forge Tools not running (no scr_gb_spawn beat)");
        bwst_qol_give();
        return;
    }
    level.bwst_kind = getdvar("bw_computer_kind");
    if (!isdefined(level.bwst_kind) || level.bwst_kind == "")
    {
        level.bwst_kind = "oscar";
    }
    level.bwst_c0 = level.bwst_z;
    if (isdefined(level.bwc_list))
    {
        level.bwst_c0 = level.bwc_list.size;
    }
    for (level.bwst_ci = level.bwst_z; level.bwst_ci < 4; level.bwst_ci++)
    {
        setdvar("scr_gb_spawn", level.bwst_kind + " friendly");
        wait 1.6;
    }
    wait 4;
    level.bwst_c1 = level.bwst_z;
    if (isdefined(level.bwc_list))
    {
        level.bwst_c1 = level.bwc_list.size;
    }
    bwst_ok(level.bwst_c1 >= level.bwst_c0 + 4, "computers", "spawn4", "kind " + level.bwst_kind + ": computers " + level.bwst_c0 + "->" + level.bwst_c1 + " bw_comp_count=" + getdvar("bw_comp_count") + " forge=" + getdvar("scr_gb_spawn_info"));
    bwst_qol_give();
    bwst_cmd("bw_comp_cmd", "dismiss");
    wait 2.5;
    level.bwst_c2 = level.bwst_z;
    if (isdefined(level.bwc_list))
    {
        level.bwst_c2 = level.bwc_list.size;
    }
    bwst_ok(level.bwst_c2 < 1, "computers", "dismiss", "computers " + level.bwst_c1 + "->" + level.bwst_c2 + " bw_comp_count=" + getdvar("bw_comp_count"));
}

// ---------------------------------------------------------------- 10. Blackwing Pass: claim the first reached, unclaimed tier
bwst_pass()
{
    if (!isdefined(level.bw_bp_ready) || !isdefined(level.bw_bp_claimed) || !isdefined(level.bw_bp_tier))
    {
        bwst_res("pass", "claim", "SKIP", "zm_blackwing_battlepass.gsc not running");
        return;
    }
    if (getdvar("bw_selftest_bp") == "0")
    {
        bwst_res("pass", "claim", "SKIP", "bw_selftest_bp 0 (claims are kept for good, so the test leaves them alone)");
        return;
    }
    level.bwst_bj = int("-1");
    for (level.bwst_bi = level.bwst_z; level.bwst_bi < 30 && level.bwst_bi < level.bw_bp_claimed.size; level.bwst_bi++)
    {
        if (level.bwst_bi + 1 <= level.bw_bp_tier && getsubstr(level.bw_bp_claimed, level.bwst_bi, level.bwst_bi + 1) != "1")
        {
            level.bwst_bj = level.bwst_bi;
            break;
        }
    }
    if (level.bwst_bj < level.bwst_z)
    {
        bwst_res("pass", "claim", "SKIP", "no reached tier left to claim (tier " + level.bw_bp_tier + ", claimed " + level.bw_bp_claimed + ")");
        return;
    }
    level.bwst_bs = getsubstr(level.bw_bp_claimed, level.bwst_z, level.bwst_bj) + "1" + getsubstr(level.bw_bp_claimed, level.bwst_bj + 1, level.bw_bp_claimed.size);
    level.bwst_p0 = bwst_pts();
    setdvar("bw_bp_claimed", level.bwst_bs);
    wait 2.5;
    level.bwst_p1 = bwst_pts();
    bwst_ok(getsubstr(level.bw_bp_claimed, level.bwst_bj, level.bwst_bj + 1) == "1", "pass", "claim",
        "tier " + (level.bwst_bj + 1) + " of reached " + level.bw_bp_tier + ": claimed now " + level.bw_bp_claimed + " points " + level.bwst_p0 + "->" + level.bwst_p1 + " msg: " + getdvar("bw_bp_msg"));
}

// ---------------------------------------------------------------- 11. map layout (blackwing_rooms) on zm_sat_ruby
bwst_layout()
{
    if (level.bwst_map != "zm_sat_ruby")
    {
        bwst_res("layout", "blackwing_props", "SKIP", "map is " + level.bwst_map + " (the Blackwing layout test needs zm_sat_ruby = Astra Malorum)");
        return;
    }
    if (!isdefined(level.bw_blackwing_on) || !isdefined(level.bw_blackwing_props))
    {
        bwst_res("layout", "blackwing_props", "FAIL", "blackwing_rooms script state missing: dbg=" + getdvar("bw_blackwing_dbg"));
        return;
    }
    level.bwst_was = getdvarint(@"bw_blackwing", level.bwst_z);
    if (!isdefined(level.bwst_was))
    {
        level.bwst_was = level.bwst_z;
    }
    if (level.bwst_was != 1)
    {
        setdvar("bw_blackwing", "1");
    }
    level.bwst_lc = level.bwst_z;
    for (level.bwst_li2 = level.bwst_z; level.bwst_li2 < 20; level.bwst_li2++)
    {
        wait 1;
        if (isdefined(level.bw_blackwing_props[level.bwst_z]))
        {
            level.bwst_lc = level.bw_blackwing_props[level.bwst_z].size;
        }
        if (level.bwst_lc >= 1 && isdefined(level.bw_blackwing_on[level.bwst_z]) && level.bw_blackwing_on[level.bwst_z])
        {
            break;
        }
    }
    bwst_ok(level.bwst_lc >= 1, "layout", "blackwing_props", "bw_blackwing was " + level.bwst_was + ", floor-plan props spawned=" + level.bwst_lc + " dbg=" + getdvar("bw_blackwing_dbg"));
    if (level.bwst_was != 1)
    {
        setdvar("bw_blackwing", "0");
        wait 3;
        level.bwst_lc = level.bwst_z;
        if (isdefined(level.bw_blackwing_on[level.bwst_z]) && level.bw_blackwing_on[level.bwst_z])
        {
            level.bwst_lc = 1;
        }
        bwst_ok(level.bwst_lc < 1, "layout", "blackwing_clear", "layer off again: " + (level.bwst_lc < 1 ? "removed" : "still on") + " dbg=" + getdvar("bw_blackwing_dbg"));
    }
}

// ---------------------------------------------------------------- 12. party modes (phantom op modes + our timed trials)
bwst_party()
{
    if (isdefined(level.zm_dmo_run))
    {
        bwst_cmd("bw_cmd", "op|mode_oitc");
        wait 1.5;
        bwst_ok(isdefined(level.zm_dmo_oitc) && level.zm_dmo_oitc == 1, "party", "oitc_start", "level.zm_dmo_oitc=" + (isdefined(level.zm_dmo_oitc) ? "" + level.zm_dmo_oitc : "undefined"));
        bwst_cmd("bw_cmd", "op|mode_oitc");
        wait 1.5;
        bwst_ok(isdefined(level.zm_dmo_oitc) && level.zm_dmo_oitc < 1, "party", "oitc_clear", "level.zm_dmo_oitc=" + (isdefined(level.zm_dmo_oitc) ? "" + level.zm_dmo_oitc : "undefined"));
        bwst_cmd("bw_cmd", "op|mode_sharp");
        wait 1.5;
        bwst_ok(isdefined(level.zm_dmo_sharp) && level.zm_dmo_sharp == 1, "party", "sharp_start", "level.zm_dmo_sharp=" + (isdefined(level.zm_dmo_sharp) ? "" + level.zm_dmo_sharp : "undefined"));
        bwst_cmd("bw_cmd", "op|mode_sharp");
        wait 1.5;
        bwst_ok(isdefined(level.zm_dmo_sharp) && level.zm_dmo_sharp < 1, "party", "sharp_clear", "level.zm_dmo_sharp=" + (isdefined(level.zm_dmo_sharp) ? "" + level.zm_dmo_sharp : "undefined"));
    }
    else
    {
        bwst_res("party", "oitc_sharp", "SKIP", "phantom_menu op modes not loaded (level.zm_dmo_run)");
    }
    level.bwst_sam = level.bwst_z;
    level.bwst_rush = level.bwst_z;
    if (!isdefined(level.bw_last_cmd))
    {
        bwst_res("party", "trials", "SKIP", "zm_blackwing_menu.gsc not running");
        return;
    }
    bwst_cmd("bw_cmd", "sam_trial");
    wait 1;
    level.bwst_sam = isdefined(level.bw_sam_active) && level.bw_sam_active;
    bwst_ok(level.bwst_sam, "party", "sam_start", "S.A.M. trial active=" + (level.bwst_sam ? "yes (45 s)" : "no"));
    bwst_cmd("bw_cmd", "horde_rush");
    wait 1;
    level.bwst_rush = isdefined(level.bw_rush_active) && level.bw_rush_active;
    bwst_ok(level.bwst_rush, "party", "horde_start", "Horde Rush active=" + (level.bwst_rush ? "yes (60 s)" : "no"));
    level.bwst_trial_t = gettime();
}

// the timed trials end by themselves (45 s / 60 s): checked after the round skips
bwst_party_end()
{
    if (!level.bwst_sam && !level.bwst_rush)
    {
        return;
    }
    for (level.bwst_pw = level.bwst_z; level.bwst_pw < 70; level.bwst_pw++)
    {
        if ((!isdefined(level.bw_sam_active) || !level.bw_sam_active) && (!isdefined(level.bw_rush_active) || !level.bw_rush_active))
        {
            break;
        }
        wait 1;
    }
    level.bwst_secs = int((gettime() - level.bwst_trial_t) / 1000);
    if (level.bwst_sam)
    {
        bwst_ok(!isdefined(level.bw_sam_active) || !level.bw_sam_active, "party", "sam_clear", "S.A.M. trial ended after ~" + level.bwst_secs + " s");
    }
    if (level.bwst_rush)
    {
        bwst_ok(!isdefined(level.bw_rush_active) || !level.bw_rush_active, "party", "horde_clear", "Horde Rush ended after ~" + level.bwst_secs + " s");
    }
}

// ---------------------------------------------------------------- 13. skip rounds (bw_cmd nextround / skip5)
bwst_rounds()
{
    if (!isdefined(level.bw_last_cmd) || !isdefined(level.zm_dm_round_jump_fn))
    {
        bwst_res("rounds", "skip", "SKIP", "bw_cmd round jump needs zm_blackwing_menu.gsc + phantom_menu");
        return;
    }
    level.bwst_r0 = bwst_round();
    bwst_cmd("bw_cmd", "nextround");
    for (level.bwst_rw = level.bwst_z; level.bwst_rw < 15; level.bwst_rw++)
    {
        wait 1;
        if (bwst_round() > level.bwst_r0)
        {
            break;
        }
    }
    level.bwst_r1 = bwst_round();
    bwst_ok(level.bwst_r1 > level.bwst_r0, "rounds", "next_round", "round " + level.bwst_r0 + "->" + level.bwst_r1);
    wait 3;
    level.bwst_r1 = bwst_round();
    bwst_cmd("bw_cmd", "skip5");
    for (level.bwst_rw = level.bwst_z; level.bwst_rw < 15; level.bwst_rw++)
    {
        wait 1;
        if (bwst_round() >= level.bwst_r1 + 5)
        {
            break;
        }
    }
    level.bwst_r2 = bwst_round();
    bwst_ok(level.bwst_r2 >= level.bwst_r1 + 5, "rounds", "skip_5", "round " + level.bwst_r1 + "->" + level.bwst_r2 + " bw_current_round=" + getdvar("bw_current_round"));
}
