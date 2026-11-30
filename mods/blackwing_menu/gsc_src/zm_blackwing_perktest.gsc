#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\mp\zm\zm_utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;

// Blackwing Station: PERK SWEEP (BO7 Kronos), main pc helper 11-29. Owner: "I need you to test each perk next" and
// "see if the level and augments work". Runs with NO input after the host spawns (after the self-test tour when that
// is on) and measures the REAL effect of every perk level, every research augment slot, the BO7 perk levels, the ammo
// mod / field upgrade augments and the holocron augment switch:
//   poi_reg.log  "k1 mod: perktest: <perk_id> <name> L1 PASS|FAIL|SKIP <v> | L6 PASS|FAIL <v> | <effect> base <b> L1 .. L6 <v> LEVELS PASS|STEP|FLAT|FAIL"
//                "k1 mod: perktest: AUG <item> slot<N> <major|minor|extra|full|augoff> <name> PASS|FAIL|SKIP <baseline> -> <measured> (...)"
//                (drained from the ring buffer bw_pt_msg_seq + bw_pt_msg_<n % 64> by lua\blackwing_perktest_post.lua)
//   file         cod25\kronos\blackwing_perktest_out\results.json (nengine store: line_0001 ..., pass / fail / skip / done)
//   last line    "perktest: DONE pass=N fail=M skip=K flat=F step=S seconds=X"
// Report: py -3 blackwing_bo7_prototype\tools\perktest_report.py   Switch: tools\perktest_switch.py on [--quick|--full] | off
//
// SWITCH: dvar bw_perktest 1 = FULL (all 215 perks + 15 BO7 perks + 10 ammo mods + 18 field upgrades), 2 = QUICK (one
// perk per effect kind, 6 BO7 perks, 1 ammo mod, 1 field upgrade; every level and every slot of those), or the store
// file cod25\kronos\blackwing_perktest\settings.json values.run = 1 / 2. Runs once per match (bw_perktest 0 then 1 again).
// 11-29 PERK MAKER: values.run = 3 + values.only = "idx,idx" = ONLY those perks (levels + slots; no BO7 / ammo / field phase).
// It waits while the self-test (level.bwst_secs not set yet) or the geo probe (dvar geo_probe_marker not done) runs.
//
// It only drives dvars the other scripts already watch: bw_perk_cmd (buy / clear_bw / fizzstock), bw_aug_fx, bw_aug_bo7,
// bw_am_pick / bw_am_aug / bw_am_fx, bw_fu_pick / bw_fu_aug / bw_fu_fx / bw_fu_use, bw_ph_aug_off, bw_godmode,
// bw_ignoreme, bw_perk_free, bw_perk_limit, bw_tester_hp, bw_inf_ammo, and reads the perk script's fields back. No call
// into another mod file. TEST FIXTURES (host only): cooldown fields are zeroed so a trigger can be measured again
// (bw_p_wind_cd, bw_p_dying_cd/_until, bw_wisp_next, bw_supply_next, bw_fu_ready_at, level.bw_rs_last), kills are
// counted in with bw_p_kill_q (the counter the on_ai_killed callback fills), a test zombie's health is set to 1000 and
// put back, the round-end notify "between_round_over" is sent for the round-refill / interest perks. Everything else
// (dvars, Essence, the host's own perks and BO7 perk levels) is put back at the end. God mode stays ON after the sweep
// (bw_perktest_keepalive 0 = restore it; an unattended solo host would die).
// MEASURED (real effect) vs FIELD: see perktest_report.py --coverage. Health tests switch god mode off for < 1.5 s while
// bw_ignoreme keeps the zombies away (the menu's god mode refills health every 0.25 s).
// 11-29 PERK FIXES 2: every wait loop is timed in ms (gettime), not frames: the server runs about 30 Hz, so "90 frames"
// was 3 s (Cloaking Device Lv.1 needs 3 s) and the 28-frame damage wait missed the 1 s scaling pass.
// KRONOS RULES: no literal 0 (level.bwpt_z = int("0")), no array literals, no true / false, every value on level /
// player fields (locals do not survive script calls), index loops only (no foreach), no cross-file calls.

autoexec bwpt_init()
{
    level thread bwpt_main();
}

bwpt_main()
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
    level.bwpt_z = int("0");
    level.bwpt_seq = level.bwpt_z;
    level.bwpt_ran = level.bwpt_z;
    level.bwpt_cmdn = level.bwpt_z;
    level.bwpt_file_mode = level.bwpt_z;
    level.bwpt_wait_s = level.bwpt_z;
    level.bwpt_wait_said = level.bwpt_z;
    setdvar("bw_pt_gsc", "loaded");
    setdvar("bw_pt_msg_seq", "0");
    setdvar("bw_perktest_state", "idle");
    bwpt_tables();
    bwpt_gen_data();
    level.bwpt_fs = nengine_store_load("blackwing_perktest", "settings");
    if (isdefined(level.bwpt_fs) && level.bwpt_fs)
    {
        level.bwpt_fv = nengine_store_get("blackwing_perktest", "run");
        if (isdefined(level.bwpt_fv))
        {
            level.bwpt_fvs = "" + level.bwpt_fv;
            if (level.bwpt_fvs == "1")
            {
                level.bwpt_file_mode = 1;
            }
            else if (level.bwpt_fvs == "2")
            {
                level.bwpt_file_mode = 2;
            }
            // 11-29 PERK MAKER: run = 3 = ONLY the perks in values.only ("idx,idx,..."; tools\perktest_switch.py --only)
            else if (level.bwpt_fvs == "3")
            {
                level.bwpt_file_mode = 3;
                level.bwpt_only_s = "";
                level.bwpt_ov = nengine_store_get("blackwing_perktest", "only");
                if (isdefined(level.bwpt_ov))
                {
                    level.bwpt_only_s = "" + level.bwpt_ov;
                }
                // ammo mods / field upgrades: values.only_a / only_f = "n,n" (perktest_switch.py --only a_3,f_19)
                level.bwpt_only_as = "";
                level.bwpt_only_fs = "";
                level.bwpt_ov = nengine_store_get("blackwing_perktest", "only_a");
                if (isdefined(level.bwpt_ov))
                {
                    level.bwpt_only_as = "" + level.bwpt_ov;
                }
                level.bwpt_ov = nengine_store_get("blackwing_perktest", "only_f");
                if (isdefined(level.bwpt_ov))
                {
                    level.bwpt_only_fs = "" + level.bwpt_ov;
                }
            }
        }
    }
    for (;;)
    {
        wait 1;
        level.bwpt_dv = getdvar("bw_perktest");
        if (!isdefined(level.bwpt_dv))
        {
            level.bwpt_dv = "";
        }
        if (level.bwpt_ran >= 1)
        {
            if (level.bwpt_dv == "0" && level.bwpt_file_mode < 1)
            {
                level.bwpt_ran = level.bwpt_z;
            }
            continue;
        }
        level.bwpt_mode = level.bwpt_z;
        if (level.bwpt_dv == "1")
        {
            level.bwpt_mode = 1;
        }
        else if (level.bwpt_dv == "2")
        {
            level.bwpt_mode = 2;
        }
        else if (level.bwpt_file_mode >= 1)
        {
            level.bwpt_mode = level.bwpt_file_mode;
        }
        if (level.bwpt_mode < 1)
        {
            continue;
        }
        level.bwpt_p = bwpt_get_host();
        if (!isdefined(level.bwpt_p) || !isalive(level.bwpt_p))
        {
            continue;
        }
        if (isdefined(level.bwpt_p.sessionstate) && level.bwpt_p.sessionstate != "playing")
        {
            continue;
        }
        if (!isdefined(level.bw_p_count) || !isdefined(level.bwpt_p.bw_p_loop_beat) || !isdefined(level.bwpt_p.bw_ae_raw))
        {
            continue;
        }
        if (!bwpt_gate())
        {
            continue;
        }
        level.bwpt_ran = 1;
        bwpt_sweep();
    }
}

// 1 = nothing else is touring the host: the self-test is off or done, the geo probe is not mid-tour (max 25 min wait)
bwpt_gate()
{
    level.bwpt_wait_s = level.bwpt_wait_s + 1;
    level.bwpt_gw = "";
    level.bwpt_st_on = level.bwpt_z;
    if (getdvar("bw_selftest") == "1" || (isdefined(level.bwst_file_on) && level.bwst_file_on >= 1))
    {
        level.bwpt_st_on = 1;
    }
    // the self-test script itself not loaded at all (no level.bwst_z after a minute): do not wait for it
    if (level.bwpt_st_on && !isdefined(level.bwst_z) && level.bwpt_wait_s >= 60)
    {
        level.bwpt_st_on = level.bwpt_z;
    }
    if (level.bwpt_st_on && !isdefined(level.bwst_secs))
    {
        level.bwpt_gw = "self-test";
    }
    level.bwpt_gm = getdvar("geo_probe_marker");
    if (level.bwpt_gw == "" && isdefined(level.bwpt_gm) && level.bwpt_gm != "" && level.bwpt_gm != "done")
    {
        level.bwpt_gw = "geo probe (" + level.bwpt_gm + ")";
    }
    if (level.bwpt_gw == "")
    {
        return 1;
    }
    if (level.bwpt_wait_s >= 1500)
    {
        bwpt_say("gate: waited 25 min for the " + level.bwpt_gw + ", starting anyway");
        return 1;
    }
    if (level.bwpt_wait_said < 1)
    {
        level.bwpt_wait_said = 1;
        setdvar("bw_perktest_state", "waiting");
        bwpt_say("WAIT for the " + level.bwpt_gw + " to finish first (max 25 min)");
    }
    return level.bwpt_z;
}

// ---------------------------------------------------------------- tables
bwpt_tables()
{
    // effect kinds of zm_blackwing_perks.gsc (bw_p_reg kind 1..17): what the measurer reports, and which way is better
    level.bwpt_kn = [];
    level.bwpt_dir = [];
    level.bwpt_kreal = [];
    bwpt_kreg(1, "speed x", 1, int("0"));
    bwpt_kreg(2, "pts/kill", 1, 1);
    bwpt_kreg(3, "pts/5 kills", 1, 1);
    bwpt_kreg(4, "heal/2 kills", 1, 1);
    bwpt_kreg(5, "clip/2 kills", 1, 1);
    bwpt_kreg(6, "round-end pay", 1, 1);
    bwpt_kreg(7, "max health", 1, 1);
    bwpt_kreg(8, "second wind", 1, 1);
    bwpt_kreg(9, "dying wish", 1, 1);
    bwpt_kreg(10, "cloak after ms", -1, int("0"));
    bwpt_kreg(11, "supply cooldown s", -1, int("0"));
    bwpt_kreg(12, "zaps/min", 1, 1);
    bwpt_kreg(13, "damage x", 1, 1);
    bwpt_kreg(14, "interest on 5000", 1, 1);
    bwpt_kreg(15, "perks owned", 1, 1);
    bwpt_kreg(16, "zap cooldown ms", -1, 1);
    bwpt_kreg(17, "regen hp/s", 1, 1);
    // bw_aug_fx flat code (PERK_CODE in blackwing_augments_post.lua) -> the effect kind that shows it
    level.bwpt_c2k = [];
    level.bwpt_c2k[int("0")] = int("0");
    level.bwpt_c2k[1] = 2;
    level.bwpt_c2k[2] = 7;
    level.bwpt_c2k[3] = 1;
    level.bwpt_c2k[4] = 13;
    level.bwpt_c2k[5] = 17;
    level.bwpt_c2k[6] = 5;
    level.bwpt_c2k[7] = 6;
    level.bwpt_c2k[8] = 3;
    level.bwpt_c2k[9] = 4;
    level.bwpt_c2k[10] = 12;
    level.bwpt_c2k[11] = 9;
    level.bwpt_c2k[12] = 8;
    // BO7 perks (zm_blackwing_perks.gsc bw_fizz_perk_ids) + the effect their Lv.2-6 bonus adds (bw_recalc_totals)
    level.bwpt_sk_id = [];
    level.bwpt_sk_nm = [];
    level.bwpt_sk_k = [];
    level.bwpt_sk_q = [];
    bwpt_skreg("specialty_juggernog", "Jugger-Nog", 7, 1);
    bwpt_skreg("specialty_quickrevive", "Quick Revive", 17, 1);
    bwpt_skreg("specialty_staminup", "Stamin-Up", 1, 1);
    bwpt_skreg("specialty_deadshot", "Deadshot Daiquiri", 13, 1);
    bwpt_skreg("specialty_speedcola", "Speed Cola", 5, 1);
    bwpt_skreg("specialty_d_mod", "Double Tap", 2, 1);
    bwpt_skreg("specialty_phd_flopper", "PhD Flopper", 2, int("0"));
    bwpt_skreg("specialty_z_mod", "Mule Kick", 2, int("0"));
    bwpt_skreg("specialty_y_mod", "Widow's Wine", 2, int("0"));
    bwpt_skreg("specialty_death_perception", "Death Perception", 2, int("0"));
    bwpt_skreg("specialty_vulture_aid", "Vulture Aid", 2, int("0"));
    bwpt_skreg("specialty_elemental_pop", "Elemental Pop", 2, int("0"));
    bwpt_skreg("specialty_m_mod", "Melee Macchiato", 2, int("0"));
    bwpt_skreg("specialty_w_mod", "Wisp Tea", 2, int("0"));
    bwpt_skreg("specialty_tombstone", "Tombstone Soda", 2, int("0"));
    // generic augment percents, in the order the augments Lua writes them
    level.bwpt_am_ord = [];
    level.bwpt_am_ord[level.bwpt_am_ord.size] = "chance";
    level.bwpt_am_ord[level.bwpt_am_ord.size] = "damage";
    level.bwpt_am_ord[level.bwpt_am_ord.size] = "cooldown";
    level.bwpt_am_ord[level.bwpt_am_ord.size] = "radius";
    level.bwpt_am_ord[level.bwpt_am_ord.size] = "heal";
    level.bwpt_fu_ord = [];
    level.bwpt_fu_ord[level.bwpt_fu_ord.size] = "cooldown";
    level.bwpt_fu_ord[level.bwpt_fu_ord.size] = "power";
    level.bwpt_fu_ord[level.bwpt_fu_ord.size] = "duration";
    level.bwpt_fu_ord[level.bwpt_fu_ord.size] = "radius";
}

bwpt_kreg(k, name, dir, real)
{
    level.bwpt_kr_k = k;
    level.bwpt_kn[level.bwpt_kr_k] = name;
    level.bwpt_dir[level.bwpt_kr_k] = dir;
    level.bwpt_kreal[level.bwpt_kr_k] = real;
}

bwpt_skreg(id, name, k, quick)
{
    level.bwpt_sk_id[level.bwpt_sk_id.size] = id;
    level.bwpt_sk_nm[level.bwpt_sk_nm.size] = name;
    level.bwpt_sk_k[level.bwpt_sk_k.size] = k;
    level.bwpt_sk_q[level.bwpt_sk_q.size] = quick;
}

// ---------------------------------------------------------------- helpers
bwpt_get_host()
{
    level.bwpt_gh_best = undefined;
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bwpt_gh_i = level.bwpt_z; level.bwpt_gh_i < level.players.size; level.bwpt_gh_i++)
    {
        level.bwpt_gh_p = level.players[level.bwpt_gh_i];
        if (!isdefined(level.bwpt_gh_p) || !isplayer(level.bwpt_gh_p) || isbot(level.bwpt_gh_p) || isdefined(level.bwpt_gh_p.bw_is_bot))
        {
            continue;
        }
        if (level.bwpt_gh_p ishost())
        {
            return level.bwpt_gh_p;
        }
        if (!isdefined(level.bwpt_gh_best))
        {
            level.bwpt_gh_best = level.bwpt_gh_p;
        }
    }
    return level.bwpt_gh_best;
}

bwpt_pad4(n)
{
    level.bwpt_pn = n;
    level.bwpt_ps = "" + level.bwpt_pn;
    if (level.bwpt_pn < 10)
    {
        level.bwpt_ps = "000" + level.bwpt_pn;
    }
    else if (level.bwpt_pn < 100)
    {
        level.bwpt_ps = "00" + level.bwpt_pn;
    }
    else if (level.bwpt_pn < 1000)
    {
        level.bwpt_ps = "0" + level.bwpt_pn;
    }
    return level.bwpt_ps;
}

// one log line: ring buffer bw_pt_msg_seq + bw_pt_msg_<seq % 64> (the Lua writes it to poi_reg.log) + the results file
bwpt_say(text)
{
    level.bwpt_st = text;
    level.bwpt_seq = level.bwpt_seq + 1;
    setdvar("bw_pt_msg_" + (level.bwpt_seq % 64), "" + level.bwpt_seq + "|" + level.bwpt_st);
    setdvar("bw_pt_msg_seq", "" + level.bwpt_seq);
    level.bwpt_key = "line_" + bwpt_pad4(level.bwpt_seq);
    nengine_store_set("blackwing_perktest_out", level.bwpt_key, level.bwpt_st);
    if ((level.bwpt_seq % 25) < 1)
    {
        nengine_store_save("blackwing_perktest_out", "results");
    }
    wait 0.05;
}

// verdict counters + the line
bwpt_count(v)
{
    level.bwpt_cv = v;
    if (level.bwpt_cv == "PASS")
    {
        level.bwpt_np = level.bwpt_np + 1;
    }
    else if (level.bwpt_cv == "FAIL")
    {
        level.bwpt_nf = level.bwpt_nf + 1;
    }
    else if (level.bwpt_cv == "FLAT")
    {
        level.bwpt_nflat = level.bwpt_nflat + 1;
    }
    else if (level.bwpt_cv == "STEP")
    {
        level.bwpt_nstep = level.bwpt_nstep + 1;
    }
    else
    {
        level.bwpt_ns = level.bwpt_ns + 1;
    }
}

bwpt_save_dvar(name)
{
    level.bwpt_svn = name;
    level.bwpt_svv = getdvar(level.bwpt_svn);
    if (!isdefined(level.bwpt_svv))
    {
        level.bwpt_svv = "";
    }
    level.bwpt_sv_names[level.bwpt_sv_names.size] = level.bwpt_svn;
    level.bwpt_sv_vals[level.bwpt_sv_vals.size] = level.bwpt_svv;
}

bwpt_restore_dvars()
{
    for (level.bwpt_ri = level.bwpt_z; level.bwpt_ri < level.bwpt_sv_names.size; level.bwpt_ri++)
    {
        setdvar(level.bwpt_sv_names[level.bwpt_ri], level.bwpt_sv_vals[level.bwpt_ri]);
    }
}

bwpt_alive()
{
    return isdefined(level.bwpt_p) && isalive(level.bwpt_p);
}

// a number as text with at most 2 decimals
bwpt_f(v)
{
    level.bwpt_fv_in = v;
    if (!isdefined(level.bwpt_fv_in))
    {
        return "-";
    }
    level.bwpt_fv_neg = "";
    if (level.bwpt_fv_in < level.bwpt_z)
    {
        level.bwpt_fv_neg = "-";
        level.bwpt_fv_in = level.bwpt_z - level.bwpt_fv_in;
    }
    level.bwpt_fv_w = int(level.bwpt_fv_in);
    level.bwpt_fv_c = int((level.bwpt_fv_in - level.bwpt_fv_w) * 100 + 0.5);
    if (level.bwpt_fv_c >= 100)
    {
        level.bwpt_fv_w = level.bwpt_fv_w + 1;
        level.bwpt_fv_c = level.bwpt_fv_c - 100;
    }
    if (level.bwpt_fv_c < 1)
    {
        return level.bwpt_fv_neg + level.bwpt_fv_w;
    }
    if (level.bwpt_fv_c < 10)
    {
        return level.bwpt_fv_neg + level.bwpt_fv_w + ".0" + level.bwpt_fv_c;
    }
    return level.bwpt_fv_neg + level.bwpt_fv_w + "." + level.bwpt_fv_c;
}

// 1 when a is better than b in direction dir (+1 more is better, -1 less is better)
bwpt_better(a, b, dir)
{
    level.bwpt_ba = a;
    level.bwpt_bb = b;
    level.bwpt_bd = dir;
    if (!isdefined(level.bwpt_ba) || !isdefined(level.bwpt_bb))
    {
        return level.bwpt_z;
    }
    if (level.bwpt_bd >= 1)
    {
        return level.bwpt_ba > level.bwpt_bb + 0.001;
    }
    return level.bwpt_ba < level.bwpt_bb - 0.001;
}

bwpt_pts()
{
    level.bwpt_pv = level.bwpt_p namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(level.bwpt_pv))
    {
        level.bwpt_pv = level.bwpt_z;
    }
    return level.bwpt_pv;
}

bwpt_setpts(v)
{
    level.bwpt_spv = v;
    level.bwpt_p namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwpt_spv);
}

// bw_perk_cmd with a unique tail; waits until zm_blackwing_perks.gsc took it (its handler runs in the same frame)
bwpt_cmd(text)
{
    level.bwpt_ct = text;
    level.bwpt_cmdn = level.bwpt_cmdn + 1;
    level.bwpt_cfull = level.bwpt_ct + "|pt" + level.bwpt_cmdn;
    setdvar("bw_perk_cmd", level.bwpt_cfull);
    for (level.bwpt_cw = gettime() + 3000; gettime() < level.bwpt_cw; level.bwpt_wt = gettime())
    {
        waitframe();
        if (isdefined(level.bw_perk_last_cmd) && level.bw_perk_last_cmd == level.bwpt_cfull)
        {
            waitframe();
            return 1;
        }
    }
    return level.bwpt_z;
}

bwpt_clear()
{
    bwpt_cmd("clear_bw");
    wait 0.3;
}

bwpt_buy(idx)
{
    level.bwpt_by = idx;
    return bwpt_cmd("buy|" + level.bwpt_by);
}

bwpt_lv(idx)
{
    level.bwpt_li = idx;
    if (!isdefined(level.bwpt_p.bw_p_lv) || !isdefined(level.bwpt_p.bw_p_lv[level.bwpt_li]))
    {
        return level.bwpt_z;
    }
    return level.bwpt_p.bw_p_lv[level.bwpt_li];
}

bwpt_pid(idx)
{
    level.bwpt_pidx = idx;
    if (isdefined(level.bwpt_pid) && isdefined(level.bwpt_pid[level.bwpt_pidx]))
    {
        return level.bwpt_pid[level.bwpt_pidx];
    }
    return "perk" + level.bwpt_pidx;
}

// god mode via the menu's own dvar; off = wait for the menu loop (0.25 s) to let go
bwpt_god(on)
{
    level.bwpt_go = on;
    if (level.bwpt_go >= 1)
    {
        setdvar("bw_godmode", "1");
        if (isdefined(level.bwpt_p.maxhealth))
        {
            level.bwpt_p.health = level.bwpt_p.maxhealth;
        }
    }
    else
    {
        setdvar("bw_godmode", "0");
        wait 0.3;
    }
}

// n kills counted in exactly as the on_ai_killed callback of zm_blackwing_perks.gsc counts them
bwpt_kills(n)
{
    level.bwpt_kq = n;
    if (!isdefined(level.bw_killcb_seen))
    {
        level.bw_killcb_seen = 1;
        level.bwpt_kfake = 1;
    }
    if (!isdefined(level.bwpt_p.bw_p_kill_q))
    {
        level.bwpt_p.bw_p_kill_q = level.bwpt_z;
    }
    level.bwpt_p.bw_p_kill_q = level.bwpt_p.bw_p_kill_q + level.bwpt_kq;
}

bwpt_is_enemy(e)
{
    level.bwpt_ie = e;
    if (!isdefined(level.bwpt_ie) || !isalive(level.bwpt_ie) || isplayer(level.bwpt_ie) || !isdefined(level.bwpt_ie.health) || !isdefined(level.bwpt_ie.origin))
    {
        return level.bwpt_z;
    }
    if (level.bwpt_ie.health >= 25000)
    {
        return level.bwpt_z;
    }
    if (isdefined(level.bwpt_ie.team) && isdefined(level.bwpt_p.team) && level.bwpt_ie.team == level.bwpt_p.team)
    {
        return level.bwpt_z;
    }
    return 1;
}

bwpt_find_zombie()
{
    level.bwpt_zm = undefined;
    level.bwpt_fz_a = getaiarray();
    if (!isdefined(level.bwpt_fz_a))
    {
        return level.bwpt_z;
    }
    for (level.bwpt_fz_i = level.bwpt_z; level.bwpt_fz_i < level.bwpt_fz_a.size; level.bwpt_fz_i++)
    {
        level.bwpt_fz_e = level.bwpt_fz_a[level.bwpt_fz_i];
        if (bwpt_is_enemy(level.bwpt_fz_e))
        {
            level.bwpt_zm = level.bwpt_fz_e;
            return 1;
        }
    }
    return level.bwpt_z;
}

bwpt_count_zombies()
{
    level.bwpt_cz_n = level.bwpt_z;
    level.bwpt_cz_a = getaiarray();
    if (!isdefined(level.bwpt_cz_a))
    {
        return level.bwpt_z;
    }
    for (level.bwpt_cz_i = level.bwpt_z; level.bwpt_cz_i < level.bwpt_cz_a.size; level.bwpt_cz_i++)
    {
        if (bwpt_is_enemy(level.bwpt_cz_a[level.bwpt_cz_i]))
        {
            level.bwpt_cz_n = level.bwpt_cz_n + 1;
        }
    }
    return level.bwpt_cz_n;
}

// equip a research augment string for our perks (what blackwing_augments_post.lua pushFx writes); waits for
// zm_blackwing_perks.gsc bw_aug_watch (1 s poll) to take it: it sets bw_ae_raw, then parses + recalcs in the same frame
bwpt_set_aug(fx)
{
    level.bwpt_sa = fx;
    setdvar("bw_aug_fx", level.bwpt_sa);
    for (level.bwpt_saw = gettime() + 3000; gettime() < level.bwpt_saw; level.bwpt_wt = gettime())
    {
        if (isdefined(level.bwpt_p.bw_ae_raw) && level.bwpt_p.bw_ae_raw == level.bwpt_sa)
        {
            waitframe();
            return 1;
        }
        waitframe();
    }
    return level.bwpt_z;
}

// ---------------------------------------------------------------- measurers (one per effect kind)
// each sets level.bwpt_mv (number), level.bwpt_mt (text), level.bwpt_mskip (1 = could not measure)
bwpt_measure(k)
{
    level.bwpt_mk = k;
    level.bwpt_mskip = level.bwpt_z;
    level.bwpt_mv = level.bwpt_z;
    level.bwpt_mt = "";
    if (!bwpt_alive())
    {
        level.bwpt_mskip = 1;
        level.bwpt_mt = "host gone";
        return;
    }
    // 11-29 PERK FIXES: a downed host runs no perk effects at all (the perks loop skips everything in last stand);
    // the 11-29 quick sweep read Mainframe Surge / Wunder Charge while downed and failed every slot of both
    if (isdefined(level.bwpt_p.inlaststand) && level.bwpt_p.inlaststand)
    {
        level.bwpt_mskip = 1;
        level.bwpt_mt = "host downed (last stand)";
        bwpt_god(1);
        return;
    }
    if (level.bwpt_mk == 1)
    {
        bwpt_m_speed();
    }
    else if (level.bwpt_mk == 2)
    {
        bwpt_m_points(1);
    }
    else if (level.bwpt_mk == 3)
    {
        bwpt_m_points(5);
    }
    else if (level.bwpt_mk == 4)
    {
        bwpt_m_healkill();
    }
    else if (level.bwpt_mk == 5)
    {
        bwpt_m_ammo();
    }
    else if (level.bwpt_mk == 6)
    {
        bwpt_m_roundpay(level.bwpt_z);
    }
    else if (level.bwpt_mk == 7)
    {
        wait 0.35;
        level.bwpt_mv = level.bwpt_p.maxhealth;
        level.bwpt_mt = "maxhealth " + level.bwpt_mv;
    }
    else if (level.bwpt_mk == 8)
    {
        bwpt_m_wind();
    }
    else if (level.bwpt_mk == 9)
    {
        bwpt_m_dying();
    }
    else if (level.bwpt_mk == 10)
    {
        bwpt_m_cloak();
    }
    else if (level.bwpt_mk == 11)
    {
        bwpt_m_supply();
    }
    else if (level.bwpt_mk == 12)
    {
        bwpt_m_zap(12);
    }
    else if (level.bwpt_mk == 13)
    {
        bwpt_m_dmg();
    }
    else if (level.bwpt_mk == 14)
    {
        bwpt_m_roundpay(1);
    }
    else if (level.bwpt_mk == 15)
    {
        bwpt_m_owned();
    }
    else if (level.bwpt_mk == 16)
    {
        bwpt_m_zap(16);
    }
    else if (level.bwpt_mk == 17)
    {
        bwpt_m_regen();
    }
    else
    {
        level.bwpt_mskip = 1;
        level.bwpt_mt = "no measurer for kind " + level.bwpt_mk;
    }
}

// kind 1: the move speed scale the perks loop passed to setmovespeedscale (bw_p_speed_last)
bwpt_m_speed()
{
    wait 0.35;
    level.bwpt_mv = 1.0;
    if (isdefined(level.bwpt_p.bw_p_speed_last))
    {
        level.bwpt_mv = level.bwpt_p.bw_p_speed_last;
    }
    level.bwpt_mt = "setmovespeedscale " + bwpt_f(level.bwpt_mv);
}

// kinds 2 / 3: Essence gained from n kills (counted in through bw_p_kill_q, paid by the perks loop)
bwpt_m_points(n)
{
    level.bwpt_mpn = n;
    level.bwpt_m0 = bwpt_pts();
    bwpt_kills(level.bwpt_mpn);
    wait 0.4;
    level.bwpt_mv = bwpt_pts() - level.bwpt_m0;
    level.bwpt_mt = "+" + level.bwpt_mv + " Essence for " + level.bwpt_mpn + " kill(s)";
}

// kind 4: health gained from 2 kills, starting at 40% (above the Second Wind / Dying Wish triggers)
bwpt_m_healkill()
{
    bwpt_god(level.bwpt_z);
    level.bwpt_p.health = int(level.bwpt_p.maxhealth * 0.4) + 1;
    waitframe();
    level.bwpt_m0 = level.bwpt_p.health;
    bwpt_kills(2);
    wait 0.4;
    level.bwpt_mv = level.bwpt_p.health - level.bwpt_m0;
    level.bwpt_mt = "hp " + level.bwpt_m0 + " -> " + level.bwpt_p.health + " after 2 kills";
    bwpt_god(1);
}

// kind 5: rounds put in the clip by 2 kills (clip set to 1 first)
bwpt_m_ammo()
{
    level.bwpt_mw = level.bwpt_p getcurrentweapon();
    if (!isdefined(level.bwpt_mw) || isnullweapon(level.bwpt_mw))
    {
        level.bwpt_mskip = 1;
        level.bwpt_mt = "no weapon in hand";
        return;
    }
    level.bwpt_p setweaponammoclip(level.bwpt_mw, 1);
    waitframe();
    level.bwpt_m0 = level.bwpt_p getweaponammoclip(level.bwpt_mw);
    bwpt_kills(2);
    wait 0.4;
    level.bwpt_m1 = level.bwpt_p getweaponammoclip(level.bwpt_mw);
    level.bwpt_mv = level.bwpt_m1 - level.bwpt_m0;
    level.bwpt_mt = "clip " + level.bwpt_m0 + " -> " + level.bwpt_m1 + " after 2 kills";
    level.bwpt_p setweaponammoclip(level.bwpt_mw, 999);
}

// kinds 6 / 14: the round-end pay (bw_perks_round_pay) from a "between_round_over" notify; 14 banks 5000 first
bwpt_m_roundpay(interest)
{
    level.bwpt_mri = interest;
    while (isdefined(level.bwpt_rn_next) && gettime() < level.bwpt_rn_next)
    {
        waitframe();
    }
    if (level.bwpt_mri >= 1)
    {
        bwpt_setpts(5000);
        waitframe();
    }
    level.bwpt_m0 = bwpt_pts();
    level.bw_rs_last = level.bwpt_z;
    level notify(#"between_round_over");
    level.bwpt_rn_next = gettime() + 1200;
    wait 0.3;
    level.bwpt_mv = bwpt_pts() - level.bwpt_m0;
    level.bwpt_mt = "+" + level.bwpt_mv + " Essence at round end" + (level.bwpt_mri >= 1 ? " (5000 banked)" : "");
}

// kind 8: at 30% health the perks loop heals to full (cooldown field zeroed first, Dying Wish held off)
// 11-29 PERK FIXES: Second Wind is graded now (strength = levels x boost + augments): the value is triggers per 10 min
// from the cooldown the loop set (bw_p_wind_cdlen; Lv.1 60 s = 10.00, Lv.6 26.7 s = 22.50), 0 = not triggered
bwpt_m_wind()
{
    bwpt_god(level.bwpt_z);
    level.bwpt_p.bw_p_dying_cd = gettime() + 600000;
    level.bwpt_p.bw_p_wind_cd = level.bwpt_z;
    level.bwpt_p.bw_p_wind_cdlen = undefined;
    level.bwpt_m0 = int(level.bwpt_p.maxhealth * 0.3);
    level.bwpt_p.health = level.bwpt_m0;
    wait 0.45;
    level.bwpt_m1 = level.bwpt_p.health;
    if (isdefined(level.bwpt_p.bw_p_wind_cdlen) && level.bwpt_p.bw_p_wind_cdlen >= 1)
    {
        level.bwpt_mv = 600000.0 / level.bwpt_p.bw_p_wind_cdlen;
        level.bwpt_mt = "hp " + level.bwpt_m0 + " -> " + level.bwpt_m1 + ", cooldown " + bwpt_f(level.bwpt_p.bw_p_wind_cdlen / 1000.0) + " s, burst "
            + (isdefined(level.bwpt_p.bw_p_wind_len) ? bwpt_f(level.bwpt_p.bw_p_wind_len / 1000.0) : "-") + " s (= " + bwpt_f(level.bwpt_mv) + " per 10 min)";
    }
    else
    {
        level.bwpt_mt = "not triggered (hp " + level.bwpt_m0 + " -> " + level.bwpt_m1 + " of " + level.bwpt_p.maxhealth + ")";
    }
    bwpt_god(1);
    level.bwpt_p.bw_p_wind_cd = level.bwpt_z;
    level.bwpt_p.bw_p_wind_boost_until = level.bwpt_z;
    level.bwpt_p.bw_p_dying_cd = level.bwpt_z;
}

// kind 9: at 15% health the berserk starts (bw_p_dying_on) with full health (Second Wind held off)
bwpt_m_dying()
{
    bwpt_god(level.bwpt_z);
    level.bwpt_p.bw_p_wind_cd = gettime() + 600000;
    level.bwpt_p.bw_p_dying_cd = level.bwpt_z;
    level.bwpt_p.bw_p_dying_len = undefined;
    level.bwpt_m0 = int(level.bwpt_p.maxhealth * 0.15);
    if (level.bwpt_m0 < 1)
    {
        level.bwpt_m0 = 1;
    }
    level.bwpt_p.health = level.bwpt_m0;
    wait 0.45;
    level.bwpt_m1 = level.bwpt_p.health;
    // 11-29 PERK FIXES: Dying Wish is graded now: the value is the berserk length in s (bw_p_dying_len; Lv.1 8, Lv.6 13)
    if (isdefined(level.bwpt_p.bw_p_dying_on) && level.bwpt_p.bw_p_dying_on >= 1)
    {
        level.bwpt_mv = 1;
        if (isdefined(level.bwpt_p.bw_p_dying_len) && level.bwpt_p.bw_p_dying_len >= 1)
        {
            level.bwpt_mv = level.bwpt_p.bw_p_dying_len / 1000.0;
        }
        level.bwpt_mt = "berserk " + bwpt_f(level.bwpt_mv) + " s, cooldown "
            + (isdefined(level.bwpt_p.bw_p_dying_cdlen) ? bwpt_f(level.bwpt_p.bw_p_dying_cdlen / 1000.0) : "-") + " s, hp " + level.bwpt_m0 + " -> " + level.bwpt_m1;
    }
    else
    {
        level.bwpt_mt = "not triggered (hp " + level.bwpt_m0 + " -> " + level.bwpt_m1 + ")";
    }
    bwpt_god(1);
    level.bwpt_p.bw_p_dying_until = gettime();
    wait 0.3;
    level.bwpt_p.bw_p_dying_cd = level.bwpt_z;
    level.bwpt_p.bw_p_wind_cd = level.bwpt_z;
}

// kind 10: how long the host has to stand still before the perks loop cloaks him (its own still timer at the flip)
bwpt_m_cloak()
{
    level.bwpt_p.bw_p_cloak_on = level.bwpt_z;
    level.bwpt_p.bw_p_still_ms = level.bwpt_z;
    level.bwpt_p.bw_p_last_pos = level.bwpt_p.origin;
    level.bwpt_mv = 9999;
    level.bwpt_mt = "no cloak within 4.5 s standing still";
    for (level.bwpt_ck = gettime() + 4500; gettime() < level.bwpt_ck; level.bwpt_wt = gettime())
    {
        waitframe();
        if (isdefined(level.bwpt_p.bw_p_cloak_on) && level.bwpt_p.bw_p_cloak_on >= 1)
        {
            level.bwpt_mv = level.bwpt_p.bw_p_still_ms;
            level.bwpt_mt = "cloaked after " + level.bwpt_mv + " ms still (ignoreme " + (isdefined(level.bwpt_p.ignoreme) ? "" + level.bwpt_p.ignoreme : "-") + ")";
            break;
        }
    }
}

// kind 11: the cooldown the loop sets after a Rebel Supply Drop (drop forced by bw_supply_next = 1)
bwpt_m_supply()
{
    level.bwpt_p.bw_supply_next = 1;
    level.bwpt_mv = 9999;
    level.bwpt_mt = "no drop";
    for (level.bwpt_sp = gettime() + 1000; gettime() < level.bwpt_sp; level.bwpt_wt = gettime())
    {
        waitframe();
        if (level.bwpt_p.bw_supply_next != 1)
        {
            break;
        }
    }
    if (level.bwpt_p.bw_supply_next > 1 && isdefined(level.bwpt_p.bw_p_now))
    {
        level.bwpt_mv = (level.bwpt_p.bw_supply_next - level.bwpt_p.bw_p_now) / 1000.0;
        level.bwpt_mt = "dropped (" + getdvar("bw_perks_msg") + "), next in " + bwpt_f(level.bwpt_mv) + " s";
    }
    level.bwpt_p.bw_supply_next = gettime() + 600000;
}

// kinds 12 / 16: force a zap (bw_wisp_next = 0) at up to 6 zombies within 320 (one is moved next to the host when
// none is there) whose health is set to 1000: 12 = zaps per minute (+ damage per hit), 16 = the zap cooldown in ms
bwpt_m_zap(mode)
{
    level.bwpt_zmode = mode;
    level.bwpt_zt = [];
    level.bwpt_zt_hp = [];
    level.bwpt_zt_a = getaiarrayinradius(level.bwpt_p.origin, 300);
    if (isdefined(level.bwpt_zt_a))
    {
        for (level.bwpt_zi = level.bwpt_z; level.bwpt_zi < level.bwpt_zt_a.size && level.bwpt_zt.size < 6; level.bwpt_zi++)
        {
            if (bwpt_is_enemy(level.bwpt_zt_a[level.bwpt_zi]))
            {
                level.bwpt_zt[level.bwpt_zt.size] = level.bwpt_zt_a[level.bwpt_zi];
            }
        }
    }
    if (level.bwpt_zt.size < 1 && bwpt_find_zombie())
    {
        level.bwpt_zm forceteleport(level.bwpt_p.origin + (40, 40, 2), level.bwpt_zm.angles);
        waitframe();
        level.bwpt_zt[level.bwpt_zt.size] = level.bwpt_zm;
    }
    for (level.bwpt_zi = level.bwpt_z; level.bwpt_zi < level.bwpt_zt.size; level.bwpt_zi++)
    {
        level.bwpt_zt_hp[level.bwpt_zi] = level.bwpt_zt[level.bwpt_zi].health;
        level.bwpt_zt[level.bwpt_zi].health = 1000;
    }
    level.bwpt_zcd = -1;
    level.bwpt_p.bw_wisp_next = level.bwpt_z;
    for (level.bwpt_zw = gettime() + 1000; gettime() < level.bwpt_zw; level.bwpt_wt = gettime())
    {
        waitframe();
        if (level.bwpt_p.bw_wisp_next >= 1)
        {
            level.bwpt_zcd = level.bwpt_p.bw_wisp_next - level.bwpt_p.bw_p_now;
            break;
        }
    }
    wait 0.1;
    level.bwpt_zdmg = level.bwpt_z;
    level.bwpt_zhit = level.bwpt_z;
    for (level.bwpt_zi = level.bwpt_z; level.bwpt_zi < level.bwpt_zt.size; level.bwpt_zi++)
    {
        level.bwpt_ze = level.bwpt_zt[level.bwpt_zi];
        if (!isdefined(level.bwpt_ze) || !isalive(level.bwpt_ze))
        {
            level.bwpt_zhit = level.bwpt_zhit + 1;
            if (level.bwpt_zdmg < 1000)
            {
                level.bwpt_zdmg = 1000;
            }
            continue;
        }
        level.bwpt_zd1 = 1000 - level.bwpt_ze.health;
        if (level.bwpt_zd1 >= 1)
        {
            level.bwpt_zhit = level.bwpt_zhit + 1;
            if (level.bwpt_zd1 > level.bwpt_zdmg)
            {
                level.bwpt_zdmg = level.bwpt_zd1;
            }
        }
        if (isdefined(level.bwpt_zt_hp[level.bwpt_zi]) && level.bwpt_zt_hp[level.bwpt_zi] >= 1)
        {
            level.bwpt_ze.health = level.bwpt_zt_hp[level.bwpt_zi];
        }
    }
    level.bwpt_zinfo = "targets " + level.bwpt_zt.size + ", hit " + level.bwpt_zhit + ", dmg/hit " + level.bwpt_zdmg;
    if (level.bwpt_zmode == 16)
    {
        level.bwpt_mv = 99999;
        level.bwpt_mt = "no zap";
        if (level.bwpt_zcd >= 1)
        {
            level.bwpt_mv = level.bwpt_zcd;
            level.bwpt_mt = "zap cooldown " + level.bwpt_zcd + " ms";
        }
        return;
    }
    level.bwpt_mv = level.bwpt_z;
    level.bwpt_mt = "no zap (" + level.bwpt_zinfo + ")";
    if (level.bwpt_zcd >= 1)
    {
        level.bwpt_mv = 60000.0 / level.bwpt_zcd;
        level.bwpt_mt = "zap every " + bwpt_f(level.bwpt_zcd / 1000.0) + " s, " + level.bwpt_zinfo;
    }
    level.bwpt_mdmg = level.bwpt_zdmg;
}

// kind 13: a zombie's health is set to 1000 and its "already scaled" mark cleared; the perks loop (1 s) divides it by
// 1 + damage bonus. Measured = 1000 / health after.
bwpt_m_dmg()
{
    if (!bwpt_find_zombie())
    {
        level.bwpt_mskip = 1;
        level.bwpt_mv = 1.0;
        if (isdefined(level.bwpt_p.bw_t_dmg))
        {
            level.bwpt_mv = 1.0 + level.bwpt_p.bw_t_dmg;
        }
        level.bwpt_mt = "no zombie (totals say x" + bwpt_f(level.bwpt_mv) + ")";
        return;
    }
    level.bwpt_dz = level.bwpt_zm;
    level.bwpt_dz_hp = level.bwpt_dz.health;
    level.bwpt_dz.bw_dmg_scaled = undefined;
    level.bwpt_dz.health = 1000;
    for (level.bwpt_dw = gettime() + 2600; gettime() < level.bwpt_dw; level.bwpt_wt = gettime())
    {
        waitframe();
        if (!isdefined(level.bwpt_dz) || !isalive(level.bwpt_dz) || isdefined(level.bwpt_dz.bw_dmg_scaled))
        {
            break;
        }
    }
    if (!isdefined(level.bwpt_dz) || !isalive(level.bwpt_dz) || level.bwpt_dz.health < 1)
    {
        level.bwpt_mskip = 1;
        level.bwpt_mt = "the test zombie died";
        return;
    }
    level.bwpt_dh = level.bwpt_dz.health;
    level.bwpt_mv = 1000.0 / level.bwpt_dh;
    level.bwpt_mt = "x" + bwpt_f(level.bwpt_mv) + " (zombie hp 1000 -> " + level.bwpt_dh + ")";
    if (level.bwpt_dz_hp >= 1)
    {
        level.bwpt_dz.health = level.bwpt_dz_hp;
    }
}

// kind 15: how many of our perks the host owns (a lottery perk gives a free random one with each buy)
bwpt_m_owned()
{
    waitframe();
    level.bwpt_mv = level.bwpt_z;
    for (level.bwpt_oi = level.bwpt_z; level.bwpt_oi < level.bw_p_count; level.bwpt_oi++)
    {
        if (isdefined(level.bwpt_p.bw_p_lv) && isdefined(level.bwpt_p.bw_p_lv[level.bwpt_oi]) && level.bwpt_p.bw_p_lv[level.bwpt_oi] >= 1)
        {
            level.bwpt_mv = level.bwpt_mv + 1;
        }
    }
    level.bwpt_mt = "" + level.bwpt_mv + " perks owned";
}

// kind 17: health gained in 1 s from 50%
bwpt_m_regen()
{
    bwpt_god(level.bwpt_z);
    level.bwpt_p.health = int(level.bwpt_p.maxhealth * 0.5);
    waitframe();
    level.bwpt_m0 = level.bwpt_p.health;
    wait 1;
    level.bwpt_m1 = level.bwpt_p.health;
    level.bwpt_mv = level.bwpt_m1 - level.bwpt_m0;
    level.bwpt_mt = "hp " + level.bwpt_m0 + " -> " + level.bwpt_m1 + " in 1 s";
    bwpt_god(1);
}

// ---------------------------------------------------------------- level verdict
// inputs: level.bwpt_base, level.bwpt_lv_v[1..n] (n = level.bwpt_lv_n), level.bwpt_lv_s[] skip flags, level.bwpt_vk kind,
// level.bwpt_l1_own (stock perks: L1 = owned). Sets bwpt_v_l1 / bwpt_v_l6 / bwpt_v_lv
bwpt_level_verdict()
{
    level.bwpt_vd = level.bwpt_dir[level.bwpt_vk];
    level.bwpt_v_l1 = "SKIP";
    level.bwpt_v_l6 = "SKIP";
    level.bwpt_v_lv = "SKIP";
    if (level.bwpt_lv_n < 1 || level.bwpt_base_s >= 1 || level.bwpt_lv_s[1] >= 1)
    {
        return;
    }
    if (isdefined(level.bwpt_l1_own))
    {
        level.bwpt_v_l1 = (level.bwpt_l1_own >= 1) ? "PASS" : "FAIL";
    }
    else
    {
        level.bwpt_v_l1 = bwpt_better(level.bwpt_lv_v[1], level.bwpt_base, level.bwpt_vd) ? "PASS" : "FAIL";
    }
    if (level.bwpt_lv_n < 6)
    {
        level.bwpt_v_lv = "FAIL";
        level.bwpt_v_l6 = "FAIL";
        return;
    }
    level.bwpt_v_up = level.bwpt_z;
    level.bwpt_v_dn = level.bwpt_z;
    level.bwpt_v_sk = level.bwpt_z;
    for (level.bwpt_vl = 2; level.bwpt_vl <= 6; level.bwpt_vl++)
    {
        if (level.bwpt_lv_s[level.bwpt_vl] >= 1)
        {
            level.bwpt_v_sk = level.bwpt_v_sk + 1;
            continue;
        }
        if (bwpt_better(level.bwpt_lv_v[level.bwpt_vl], level.bwpt_lv_v[level.bwpt_vl - 1], level.bwpt_vd))
        {
            level.bwpt_v_up = level.bwpt_v_up + 1;
        }
        else if (bwpt_better(level.bwpt_lv_v[level.bwpt_vl - 1], level.bwpt_lv_v[level.bwpt_vl], level.bwpt_vd))
        {
            level.bwpt_v_dn = level.bwpt_v_dn + 1;
        }
    }
    if (level.bwpt_lv_s[6] >= 1)
    {
        level.bwpt_v_l6 = "SKIP";
    }
    else if (isdefined(level.bwpt_l1_own))
    {
        level.bwpt_v_l6 = bwpt_better(level.bwpt_lv_v[6], level.bwpt_lv_v[1], level.bwpt_vd) ? "PASS" : "FAIL";
    }
    else
    {
        level.bwpt_v_l6 = (bwpt_better(level.bwpt_lv_v[6], level.bwpt_base, level.bwpt_vd) && !bwpt_better(level.bwpt_lv_v[1], level.bwpt_lv_v[6], level.bwpt_vd)) ? "PASS" : "FAIL";
    }
    if (level.bwpt_v_sk >= 1)
    {
        level.bwpt_v_lv = "SKIP";
    }
    else if (level.bwpt_v_dn >= 1 || level.bwpt_v_l1 == "FAIL")
    {
        level.bwpt_v_lv = "FAIL";
    }
    else if (level.bwpt_v_up >= 5)
    {
        level.bwpt_v_lv = "PASS";
    }
    else if (bwpt_better(level.bwpt_lv_v[6], level.bwpt_lv_v[1], level.bwpt_vd))
    {
        level.bwpt_v_lv = "STEP";
    }
    else
    {
        level.bwpt_v_lv = "FLAT";
    }
}

// the one level line: "<id> <name> L1 V v | L6 V v | <effect> base b L1 v .. L6 v LEVELS V | L1 '<text>' L6 '<text>'"
bwpt_level_line()
{
    level.bwpt_ll = level.bwpt_tid + " " + level.bwpt_tn + " L1 " + level.bwpt_v_l1 + " " + bwpt_f(level.bwpt_lv_v[1]);
    level.bwpt_ll = level.bwpt_ll + " | L6 " + level.bwpt_v_l6 + " " + (level.bwpt_lv_n >= 6 ? bwpt_f(level.bwpt_lv_v[6]) : "-");
    level.bwpt_ll = level.bwpt_ll + " | " + level.bwpt_kn[level.bwpt_vk] + " base " + bwpt_f(level.bwpt_base);
    for (level.bwpt_lq = 1; level.bwpt_lq <= 6; level.bwpt_lq++)
    {
        if (level.bwpt_lq <= level.bwpt_lv_n)
        {
            level.bwpt_ll = level.bwpt_ll + " L" + level.bwpt_lq + " " + (level.bwpt_lv_s[level.bwpt_lq] >= 1 ? "skip" : bwpt_f(level.bwpt_lv_v[level.bwpt_lq]));
        }
        else
        {
            level.bwpt_ll = level.bwpt_ll + " L" + level.bwpt_lq + " -";
        }
    }
    level.bwpt_ll = level.bwpt_ll + " LEVELS " + level.bwpt_v_lv;
    if (level.bwpt_lv_n >= 1)
    {
        level.bwpt_ll = level.bwpt_ll + " | L1 '" + level.bwpt_lv_t[1] + "'";
    }
    if (level.bwpt_lv_n >= 6)
    {
        level.bwpt_ll = level.bwpt_ll + " L6 '" + level.bwpt_lv_t[6] + "'";
    }
    if (level.bwpt_lv_note != "")
    {
        level.bwpt_ll = level.bwpt_ll + " NOTE " + level.bwpt_lv_note;
    }
    // the line verdict for the counters: the worse of L1 and LEVELS
    level.bwpt_lc = level.bwpt_v_lv;
    if (level.bwpt_v_l1 == "FAIL")
    {
        level.bwpt_lc = "FAIL";
    }
    else if (level.bwpt_v_l1 == "SKIP")
    {
        level.bwpt_lc = "SKIP";
    }
    bwpt_count(level.bwpt_lc);
    bwpt_say(level.bwpt_ll);
}

// ---------------------------------------------------------------- one of our perks: levels 1..6
bwpt_test_perk(idx)
{
    level.bwpt_ti = idx;
    level.bwpt_tk = level.bw_p_kind[level.bwpt_ti];
    level.bwpt_tn = level.bw_p_name[level.bwpt_ti];
    level.bwpt_tid = "p" + level.bwpt_ti + ":" + bwpt_pid(level.bwpt_ti);
    level.bwpt_vk = level.bwpt_tk;
    level.bwpt_l1_own = undefined;
    level.bwpt_lv_note = "";
    bwpt_clear();
    if (level.bwpt_tk == 16)
    {
        // a cooldown perk shows on a zap: Electric Cherry (kind 12) Lv.1 as the helper
        bwpt_buy(165);
        level.bwpt_lv_note = "zap helper Electric Cherry Lv.1";
    }
    bwpt_measure(level.bwpt_tk);
    level.bwpt_base = level.bwpt_mv;
    level.bwpt_base_s = level.bwpt_mskip;
    level.bwpt_lv_v = [];
    level.bwpt_lv_t = [];
    level.bwpt_lv_s = [];
    level.bwpt_lv_d = [];
    level.bwpt_lv_n = level.bwpt_z;
    for (level.bwpt_tl = 1; level.bwpt_tl <= 6; level.bwpt_tl++)
    {
        bwpt_buy(level.bwpt_ti);
        if (bwpt_lv(level.bwpt_ti) != level.bwpt_tl)
        {
            level.bwpt_lv_note = level.bwpt_lv_note + " buy Lv." + level.bwpt_tl + " did not happen (lv " + bwpt_lv(level.bwpt_ti) + ", msg '" + getdvar("bw_perks_msg") + "')";
            break;
        }
        level.bwpt_mdmg = undefined;
        bwpt_measure(level.bwpt_tk);
        level.bwpt_lv_v[level.bwpt_tl] = level.bwpt_mv;
        level.bwpt_lv_t[level.bwpt_tl] = level.bwpt_mt;
        level.bwpt_lv_s[level.bwpt_tl] = level.bwpt_mskip;
        level.bwpt_lv_d[level.bwpt_tl] = level.bwpt_mdmg;
        level.bwpt_lv_n = level.bwpt_tl;
    }
    if (level.bwpt_base_s >= 1)
    {
        level.bwpt_lv_note = level.bwpt_lv_note + " baseline: " + level.bwpt_mt;
    }
    bwpt_level_verdict();
    // zap perks: the damage per hit must rise with the level too (450 + 35 per level on a 1000 hp zombie)
    if (level.bwpt_tk == 12 && level.bwpt_lv_n >= 6 && isdefined(level.bwpt_lv_d[1]) && isdefined(level.bwpt_lv_d[6])
        && level.bwpt_lv_d[1] >= 1 && level.bwpt_lv_d[6] >= 1)
    {
        level.bwpt_lv_note = level.bwpt_lv_note + " dmg/hit L1 " + level.bwpt_lv_d[1] + " L6 " + level.bwpt_lv_d[6];
        if (!(level.bwpt_lv_d[6] > level.bwpt_lv_d[1]) && level.bwpt_v_lv == "PASS")
        {
            level.bwpt_v_lv = "STEP";
        }
    }
    bwpt_level_line();
}

// ---------------------------------------------------------------- research augments of one of our perks
bwpt_parse(raw)
{
    level.bwpt_pr_raw = raw;
    level.bwpt_sl_kind = [];
    level.bwpt_sl_typ = [];
    level.bwpt_sl_code = [];
    level.bwpt_sl_val = [];
    level.bwpt_sl_name = [];
    level.bwpt_pr_parts = strtok(level.bwpt_pr_raw, ";");
    for (level.bwpt_pr_i = level.bwpt_z; level.bwpt_pr_i < level.bwpt_pr_parts.size; level.bwpt_pr_i++)
    {
        level.bwpt_pr_f = strtok(level.bwpt_pr_parts[level.bwpt_pr_i], ",");
        if (!isdefined(level.bwpt_pr_f) || level.bwpt_pr_f.size < 6)
        {
            continue;
        }
        level.bwpt_pr_s = int(level.bwpt_pr_f[int("0")]);
        if (level.bwpt_pr_s < 1 || level.bwpt_pr_s > 9)
        {
            continue;
        }
        level.bwpt_sl_kind[level.bwpt_pr_s] = level.bwpt_pr_f[1];
        level.bwpt_sl_typ[level.bwpt_pr_s] = level.bwpt_pr_f[2];
        level.bwpt_sl_code[level.bwpt_pr_s] = level.bwpt_pr_f[3];
        level.bwpt_sl_val[level.bwpt_pr_s] = level.bwpt_pr_f[4];
        level.bwpt_sl_name[level.bwpt_pr_s] = level.bwpt_pr_f[5];
    }
}

// the effect kind that shows slot s of the perk being tested (0 = none)
bwpt_slot_mk(s)
{
    level.bwpt_smk_s = s;
    if (!isdefined(level.bwpt_sl_typ[level.bwpt_smk_s]))
    {
        return level.bwpt_z;
    }
    if (level.bwpt_sl_typ[level.bwpt_smk_s] == "b")
    {
        return level.bwpt_ak;
    }
    if (level.bwpt_sl_typ[level.bwpt_smk_s] == "f")
    {
        level.bwpt_smk_c = int(level.bwpt_sl_code[level.bwpt_smk_s]);
        if (level.bwpt_smk_c >= 1 && level.bwpt_smk_c <= 12)
        {
            return level.bwpt_c2k[level.bwpt_smk_c];
        }
    }
    return level.bwpt_z;
}

// bw_aug_fx for the slots in level.bwpt_eq: "idx,boost%,code:value/code:value" (pushFx format)
bwpt_fx_build()
{
    level.bwpt_fb_boost = level.bwpt_z;
    level.bwpt_fb_fl = "";
    for (level.bwpt_fb_i = level.bwpt_z; level.bwpt_fb_i < level.bwpt_eq.size; level.bwpt_fb_i++)
    {
        level.bwpt_fb_s = level.bwpt_eq[level.bwpt_fb_i];
        if (level.bwpt_sl_typ[level.bwpt_fb_s] == "b")
        {
            level.bwpt_fb_boost = level.bwpt_fb_boost + int(level.bwpt_sl_val[level.bwpt_fb_s]);
        }
        else if (level.bwpt_sl_typ[level.bwpt_fb_s] == "f")
        {
            if (level.bwpt_fb_fl != "")
            {
                level.bwpt_fb_fl = level.bwpt_fb_fl + "/";
            }
            level.bwpt_fb_fl = level.bwpt_fb_fl + level.bwpt_sl_code[level.bwpt_fb_s] + ":" + level.bwpt_sl_val[level.bwpt_fb_s];
        }
    }
    return "" + level.bwpt_ai + "," + level.bwpt_fb_boost + "," + level.bwpt_fb_fl;
}

bwpt_slot_label(s)
{
    level.bwpt_slb = s;
    if (level.bwpt_sl_typ[level.bwpt_slb] == "x")
    {
        return "extra";
    }
    if (level.bwpt_sl_kind[level.bwpt_slb] == "M")
    {
        return "major";
    }
    return "minor";
}

bwpt_aug_line(slot, label, name, verdict, base, meas, detail)
{
    level.bwpt_al_t = "AUG " + level.bwpt_tid + " slot" + slot + " " + label + " " + name + " " + verdict + " " + base + " -> " + meas;
    level.bwpt_al_d = detail;
    if (isdefined(level.bwpt_al_d) && level.bwpt_al_d != "")
    {
        level.bwpt_al_t = level.bwpt_al_t + " (" + level.bwpt_al_d + ")";
    }
    level.bwpt_al_v = verdict;
    bwpt_count(level.bwpt_al_v);
    bwpt_say(level.bwpt_al_t);
}

// kinds a perk_boost % cannot change. 11-29 PERK FIXES: bw_recalc_totals now adds level x boost for 6 / 8 / 9 / 10 / 11 /
// 12 / 14, so only 15 (the lottery: a free perk on each buy, no total) is left
bwpt_kind_levelbased(k)
{
    level.bwpt_klb = k;
    return level.bwpt_klb == 15;
}

bwpt_aug_perk(idx)
{
    level.bwpt_ai = idx;
    level.bwpt_ak = level.bw_p_kind[level.bwpt_ai];
    level.bwpt_tid = "p" + level.bwpt_ai + ":" + bwpt_pid(level.bwpt_ai);
    if (!isdefined(level.bwpt_aug_p) || !isdefined(level.bwpt_aug_p[level.bwpt_ai]))
    {
        level.bwpt_tid = "p" + level.bwpt_ai;
        bwpt_aug_line("-", "all", level.bw_p_name[level.bwpt_ai], "SKIP", "-", "-", "no research tree in the generated table");
        return;
    }
    bwpt_parse(level.bwpt_aug_p[level.bwpt_ai]);
    bwpt_clear();
    if (level.bwpt_ak == 16)
    {
        bwpt_buy(165);
    }
    bwpt_buy(level.bwpt_ai);
    bwpt_set_aug("");
    // baselines (perk Lv.1, nothing equipped) for every effect kind the slots show
    level.bwpt_abv = [];
    level.bwpt_abs = [];
    for (level.bwpt_as = 1; level.bwpt_as <= 9; level.bwpt_as++)
    {
        level.bwpt_amk = bwpt_slot_mk(level.bwpt_as);
        if (level.bwpt_amk >= 1 && !isdefined(level.bwpt_abv[level.bwpt_amk]))
        {
            bwpt_measure(level.bwpt_amk);
            level.bwpt_abv[level.bwpt_amk] = level.bwpt_mv;
            level.bwpt_abs[level.bwpt_amk] = level.bwpt_mskip;
        }
    }
    level.bwpt_slot_v = [];
    level.bwpt_xs = level.bwpt_z;
    level.bwpt_m1s = level.bwpt_z;
    level.bwpt_m2s = level.bwpt_z;
    level.bwpt_mjs = level.bwpt_z;
    for (level.bwpt_as = 1; level.bwpt_as <= 9; level.bwpt_as++)
    {
        if (!isdefined(level.bwpt_sl_typ[level.bwpt_as]))
        {
            continue;
        }
        level.bwpt_at = level.bwpt_sl_typ[level.bwpt_as];
        if (level.bwpt_at == "x")
        {
            level.bwpt_xs = level.bwpt_as;
            continue;
        }
        if (level.bwpt_at == "n")
        {
            bwpt_aug_line(level.bwpt_as, bwpt_slot_label(level.bwpt_as), level.bwpt_sl_name[level.bwpt_as], "SKIP", "-", "-",
                "effect '" + level.bwpt_sl_code[level.bwpt_as] + "' is not carried by bw_aug_fx");
            continue;
        }
        if (level.bwpt_sl_kind[level.bwpt_as] == "M" && level.bwpt_mjs < 1)
        {
            level.bwpt_mjs = level.bwpt_as;
        }
        else if (level.bwpt_sl_kind[level.bwpt_as] == "m" && level.bwpt_m1s < 1)
        {
            level.bwpt_m1s = level.bwpt_as;
        }
        else if (level.bwpt_sl_kind[level.bwpt_as] == "m" && level.bwpt_m2s < 1)
        {
            level.bwpt_m2s = level.bwpt_as;
        }
        bwpt_aug_slot(level.bwpt_as);
    }
    bwpt_aug_extra();
    bwpt_aug_full();
    if (level.bwpt_mode == 2 || !isdefined(level.bwpt_augoff_done[level.bwpt_ak]))
    {
        level.bwpt_augoff_done[level.bwpt_ak] = 1;
        bwpt_aug_off();
    }
    bwpt_set_aug("");
}

bwpt_aug_slot(s)
{
    level.bwpt_ss = s;
    level.bwpt_smk = bwpt_slot_mk(level.bwpt_ss);
    level.bwpt_eq = [];
    level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_ss;
    level.bwpt_sfx = bwpt_fx_build();
    if (!bwpt_set_aug(level.bwpt_sfx))
    {
        bwpt_aug_line(level.bwpt_ss, bwpt_slot_label(level.bwpt_ss), level.bwpt_sl_name[level.bwpt_ss], "FAIL", "-", "-",
            "bw_aug_watch did not take bw_aug_fx '" + level.bwpt_sfx + "' in 3 s");
        return;
    }
    if (level.bwpt_smk < 1)
    {
        bwpt_aug_line(level.bwpt_ss, bwpt_slot_label(level.bwpt_ss), level.bwpt_sl_name[level.bwpt_ss], "SKIP", "-", "-", "no effect kind for this slot");
        return;
    }
    bwpt_measure(level.bwpt_smk);
    level.bwpt_slot_v[level.bwpt_ss] = level.bwpt_mv;
    level.bwpt_sv = "FAIL";
    level.bwpt_sn = "";
    if (level.bwpt_abs[level.bwpt_smk] >= 1 || level.bwpt_mskip >= 1)
    {
        level.bwpt_sv = "SKIP";
    }
    else if (bwpt_better(level.bwpt_mv, level.bwpt_abv[level.bwpt_smk], level.bwpt_dir[level.bwpt_smk]))
    {
        level.bwpt_sv = "PASS";
    }
    else if (level.bwpt_sl_typ[level.bwpt_ss] == "b" && bwpt_kind_levelbased(level.bwpt_smk))
    {
        level.bwpt_sn = "; perk_boost cannot change this kind: bw_recalc_totals adds the LEVEL for it, not the value";
    }
    else if (level.bwpt_sl_typ[level.bwpt_ss] == "f" && (level.bwpt_smk == 8 || level.bwpt_smk == 9) && level.bwpt_abv[level.bwpt_smk] >= 1)
    {
        level.bwpt_sn = "; the perk already has it and the strength did not show (bw_p_wind_cdlen / bw_p_dying_len)";
    }
    bwpt_aug_line(level.bwpt_ss, bwpt_slot_label(level.bwpt_ss), level.bwpt_sl_name[level.bwpt_ss], level.bwpt_sv,
        bwpt_f(level.bwpt_abv[level.bwpt_smk]), bwpt_f(level.bwpt_mv),
        level.bwpt_kn[level.bwpt_smk] + " " + level.bwpt_sl_typ[level.bwpt_ss] + ":" + level.bwpt_sl_code[level.bwpt_ss] + "=" + level.bwpt_sl_val[level.bwpt_ss] + "; " + level.bwpt_mt + level.bwpt_sn);
}

// slot 9 EXTRA SLOT = a 2nd minor counts: equip minor 1 + minor 2, the 2nd one's effect must show on top
bwpt_aug_extra()
{
    if (level.bwpt_xs < 1)
    {
        bwpt_aug_line(9, "extra", "-", "SKIP", "-", "-", "this tree has no Extra Slot (fallback tree)");
        return;
    }
    if (level.bwpt_m1s < 1 || level.bwpt_m2s < 1)
    {
        bwpt_aug_line(level.bwpt_xs, "extra", level.bwpt_sl_name[level.bwpt_xs], "SKIP", "-", "-", "fewer than 2 minor augments");
        return;
    }
    level.bwpt_eq = [];
    level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m1s;
    level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m2s;
    level.bwpt_xfx = bwpt_fx_build();
    bwpt_set_aug(level.bwpt_xfx);
    level.bwpt_xk2 = bwpt_slot_mk(level.bwpt_m2s);
    level.bwpt_xk1 = bwpt_slot_mk(level.bwpt_m1s);
    if (level.bwpt_xk2 < 1)
    {
        bwpt_aug_line(level.bwpt_xs, "extra", level.bwpt_sl_name[level.bwpt_xs], "SKIP", "-", "-", "2nd minor has no effect kind");
        return;
    }
    bwpt_measure(level.bwpt_xk2);
    level.bwpt_xref = level.bwpt_abv[level.bwpt_xk2];
    level.bwpt_xrn = "nothing equipped";
    if (level.bwpt_xk1 == level.bwpt_xk2 && isdefined(level.bwpt_slot_v[level.bwpt_m1s]))
    {
        level.bwpt_xref = level.bwpt_slot_v[level.bwpt_m1s];
        level.bwpt_xrn = "minor 1 alone";
    }
    level.bwpt_xv = "FAIL";
    if (level.bwpt_mskip >= 1 || level.bwpt_abs[level.bwpt_xk2] >= 1)
    {
        level.bwpt_xv = "SKIP";
    }
    else if (bwpt_better(level.bwpt_mv, level.bwpt_xref, level.bwpt_dir[level.bwpt_xk2]))
    {
        level.bwpt_xv = "PASS";
    }
    bwpt_aug_line(level.bwpt_xs, "extra", level.bwpt_sl_name[level.bwpt_xs], level.bwpt_xv, bwpt_f(level.bwpt_xref), bwpt_f(level.bwpt_mv),
        "2nd minor " + level.bwpt_sl_name[level.bwpt_m2s] + " (" + level.bwpt_kn[level.bwpt_xk2] + ") on top of " + level.bwpt_sl_name[level.bwpt_m1s]
        + ", ref = " + level.bwpt_xrn + "; bw_aug_fx '" + level.bwpt_xfx + "'");
}

// a full loadout: 1 major + 2 minors at once; every effect kind involved must show
bwpt_aug_full()
{
    level.bwpt_eq = [];
    level.bwpt_fnm = "";
    if (level.bwpt_mjs >= 1)
    {
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_mjs;
        level.bwpt_fnm = level.bwpt_sl_name[level.bwpt_mjs];
    }
    if (level.bwpt_m1s >= 1)
    {
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m1s;
        level.bwpt_fnm = level.bwpt_fnm + "+" + level.bwpt_sl_name[level.bwpt_m1s];
    }
    if (level.bwpt_m2s >= 1)
    {
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m2s;
        level.bwpt_fnm = level.bwpt_fnm + "+" + level.bwpt_sl_name[level.bwpt_m2s];
    }
    level.bwpt_full_fx = "";
    level.bwpt_full_mk = level.bwpt_z;
    if (level.bwpt_eq.size < 1)
    {
        bwpt_aug_line("F", "full", "-", "SKIP", "-", "-", "no augments to equip");
        return;
    }
    level.bwpt_full_fx = bwpt_fx_build();
    bwpt_set_aug(level.bwpt_full_fx);
    level.bwpt_fdone = [];
    level.bwpt_fb_txt = "";
    level.bwpt_fm_txt = "";
    level.bwpt_fdet = "";
    level.bwpt_fv = "PASS";
    for (level.bwpt_fi = level.bwpt_z; level.bwpt_fi < level.bwpt_eq.size; level.bwpt_fi++)
    {
        level.bwpt_fk = bwpt_slot_mk(level.bwpt_eq[level.bwpt_fi]);
        if (level.bwpt_fk < 1 || isdefined(level.bwpt_fdone[level.bwpt_fk]))
        {
            continue;
        }
        level.bwpt_fdone[level.bwpt_fk] = 1;
        bwpt_measure(level.bwpt_fk);
        if (level.bwpt_full_mk < 1)
        {
            level.bwpt_full_mk = level.bwpt_fk;
            level.bwpt_full_v = level.bwpt_mv;
        }
        if (level.bwpt_fb_txt != "")
        {
            level.bwpt_fb_txt = level.bwpt_fb_txt + "/";
            level.bwpt_fm_txt = level.bwpt_fm_txt + "/";
            level.bwpt_fdet = level.bwpt_fdet + ", ";
        }
        level.bwpt_fb_txt = level.bwpt_fb_txt + bwpt_f(level.bwpt_abv[level.bwpt_fk]);
        level.bwpt_fm_txt = level.bwpt_fm_txt + bwpt_f(level.bwpt_mv);
        level.bwpt_fdet = level.bwpt_fdet + level.bwpt_kn[level.bwpt_fk];
        if (level.bwpt_mskip >= 1 || level.bwpt_abs[level.bwpt_fk] >= 1)
        {
            if (level.bwpt_fv == "PASS")
            {
                level.bwpt_fv = "SKIP";
            }
        }
        else if (!bwpt_better(level.bwpt_mv, level.bwpt_abv[level.bwpt_fk], level.bwpt_dir[level.bwpt_fk]))
        {
            level.bwpt_fv = "FAIL";
        }
    }
    bwpt_aug_line("F", "full", level.bwpt_fnm, level.bwpt_fv, level.bwpt_fb_txt, level.bwpt_fm_txt, level.bwpt_fdet + "; bw_aug_fx '" + level.bwpt_full_fx + "'");
}

// holocron ysalamiri: bw_ph_aug_off 1 must zero the augment effects (full loadout still equipped)
bwpt_aug_off()
{
    if (level.bwpt_full_mk < 1 || level.bwpt_full_fx == "")
    {
        return;
    }
    level.bwpt_ofk = level.bwpt_full_mk;
    if (!bwpt_better(level.bwpt_full_v, level.bwpt_abv[level.bwpt_ofk], level.bwpt_dir[level.bwpt_ofk]))
    {
        bwpt_aug_line("H", "augoff", "bw_ph_aug_off", "SKIP", bwpt_f(level.bwpt_abv[level.bwpt_ofk]), bwpt_f(level.bwpt_full_v), "the loadout showed no effect to switch off");
        return;
    }
    setdvar("bw_ph_aug_off", "1");
    wait 2.3;
    bwpt_measure(level.bwpt_ofk);
    level.bwpt_of1 = level.bwpt_mv;
    level.bwpt_ofv = "PASS";
    level.bwpt_ofd = level.bwpt_kn[level.bwpt_ofk] + " with augments " + bwpt_f(level.bwpt_full_v) + ", ysalamiri on -> " + bwpt_f(level.bwpt_of1);
    if (bwpt_better(level.bwpt_of1, level.bwpt_abv[level.bwpt_ofk], level.bwpt_dir[level.bwpt_ofk]))
    {
        // still on: does it switch off after a recalc (an augment string change makes bw_aug_watch recalc)?
        bwpt_set_aug(level.bwpt_full_fx + ";");
        bwpt_measure(level.bwpt_ofk);
        level.bwpt_ofv = "FAIL";
        level.bwpt_ofd = level.bwpt_ofd + "; still on after 2.3 s (nothing recalcs when bw_ph_aug_off changes)";
        if (!bwpt_better(level.bwpt_mv, level.bwpt_abv[level.bwpt_ofk], level.bwpt_dir[level.bwpt_ofk]))
        {
            level.bwpt_ofd = level.bwpt_ofd + ", off only after a recalc (" + bwpt_f(level.bwpt_mv) + ")";
        }
        else
        {
            level.bwpt_ofd = level.bwpt_ofd + ", still on after a recalc (" + bwpt_f(level.bwpt_mv) + ")";
        }
        level.bwpt_of1 = level.bwpt_mv;
    }
    bwpt_aug_line("H", "augoff", "bw_ph_aug_off", level.bwpt_ofv, bwpt_f(level.bwpt_abv[level.bwpt_ofk]), bwpt_f(level.bwpt_of1), level.bwpt_ofd);
    setdvar("bw_ph_aug_off", "0");
    bwpt_set_aug(level.bwpt_full_fx);
}

// ---------------------------------------------------------------- BO7 perks: buy, levels 1..6, Augments page level
bwpt_stock_lv(id)
{
    level.bwpt_slid = id;
    if (!isdefined(level.bwpt_p.bw_stock_lv) || !isdefined(level.bwpt_p.bw_stock_lv[level.bwpt_slid]))
    {
        return level.bwpt_z;
    }
    return level.bwpt_p.bw_stock_lv[level.bwpt_slid];
}

bwpt_stock_owned(id)
{
    level.bwpt_soid = id;
    return issubstr(getdvar("bw_stock_owned"), level.bwpt_soid + ":");
}

bwpt_stock_buy(id)
{
    level.bwpt_sbid = id;
    level.bw_fizz_shop_player = level.bwpt_p;
    level.bw_fizz_shop_until = gettime() + 60000;
    return bwpt_cmd("fizzstock|" + level.bwpt_sbid);
}

bwpt_test_stock(i)
{
    level.bwpt_si = i;
    level.bwpt_sid = level.bwpt_sk_id[level.bwpt_si];
    level.bwpt_tn = level.bwpt_sk_nm[level.bwpt_si];
    level.bwpt_tk = level.bwpt_sk_k[level.bwpt_si];
    level.bwpt_vk = level.bwpt_tk;
    level.bwpt_tid = "bo7:" + level.bwpt_sid;
    level.bwpt_lv_note = "";
    bwpt_clear();
    if (!isdefined(level.bwpt_p.bw_stock_lv))
    {
        level.bwpt_p.bw_stock_lv = [];
    }
    if (!isdefined(level.bwpt_p.bw_aug_bo7lv))
    {
        level.bwpt_p.bw_aug_bo7lv = [];
    }
    level.bwpt_s_was = level.bwpt_p.bw_stock_lv[level.bwpt_sid];
    // 1. a FRESH buy starts at the level picked on the Augments page (bw_aug_bo7 "id:3")
    if (!bwpt_stock_owned(level.bwpt_sid))
    {
        setdvar("bw_aug_bo7", level.bwpt_sid + ":3");
        for (level.bwpt_sw = gettime() + 3000; gettime() < level.bwpt_sw; level.bwpt_wt = gettime())
        {
            waitframe();
            if (isdefined(level.bwpt_p.bw_aug_bo7lv[level.bwpt_sid]) && level.bwpt_p.bw_aug_bo7lv[level.bwpt_sid] == 3)
            {
                break;
            }
        }
        bwpt_stock_buy(level.bwpt_sid);
        bwpt_clear();
        level.bwpt_s_l = bwpt_stock_lv(level.bwpt_sid);
        if (!bwpt_stock_owned(level.bwpt_sid))
        {
            bwpt_aug_line("-", "auglevel", "fresh_buy", "SKIP", "-", "-", "BO7 did not grant " + level.bwpt_sid + " on this map (msg '" + getdvar("bw_perks_msg") + "')");
            level.bwpt_p.bw_aug_bo7lv[level.bwpt_sid] = undefined;
            bwpt_count("SKIP");
            bwpt_say(level.bwpt_tid + " " + level.bwpt_tn + " L1 SKIP - | L6 SKIP - | not available on this map");
            return;
        }
        bwpt_aug_line("-", "auglevel", "fresh_buy", (level.bwpt_s_l == 3 ? "PASS" : "FAIL"), "Lv1", "Lv" + level.bwpt_s_l,
            "Augments page picked Lv.3 (bw_aug_bo7), then a fresh buy; bw_stock_owned '" + getdvar("bw_stock_owned") + "'");
        level.bwpt_p.bw_aug_bo7lv[level.bwpt_sid] = undefined;
    }
    else
    {
        bwpt_aug_line("-", "auglevel", "fresh_buy", "SKIP", "-", "-", "already owned before the sweep (a fresh buy cannot be tested)");
    }
    // 2. levels 1..6 through the Wunderfizz upgrade path (fizzstock on an owned perk raises it)
    level.bwpt_p.bw_stock_lv[level.bwpt_sid] = 1;
    bwpt_clear();
    level.bwpt_lv_v = [];
    level.bwpt_lv_t = [];
    level.bwpt_lv_s = [];
    level.bwpt_lv_n = level.bwpt_z;
    level.bwpt_l1_own = bwpt_stock_owned(level.bwpt_sid) && issubstr(getdvar("bw_stock_owned"), level.bwpt_sid + ":1,");
    for (level.bwpt_tl = 1; level.bwpt_tl <= 6; level.bwpt_tl++)
    {
        if (level.bwpt_tl >= 2)
        {
            bwpt_stock_buy(level.bwpt_sid);
            if (bwpt_stock_lv(level.bwpt_sid) != level.bwpt_tl)
            {
                level.bwpt_lv_note = level.bwpt_lv_note + " upgrade to Lv." + level.bwpt_tl + " did not happen (lv " + bwpt_stock_lv(level.bwpt_sid) + ", msg '" + getdvar("bw_perks_msg") + "')";
                break;
            }
        }
        bwpt_measure(level.bwpt_tk);
        if (level.bwpt_tl == 1)
        {
            level.bwpt_base = level.bwpt_mv;
            level.bwpt_base_s = level.bwpt_mskip;
        }
        level.bwpt_lv_v[level.bwpt_tl] = level.bwpt_mv;
        level.bwpt_lv_t[level.bwpt_tl] = level.bwpt_mt;
        level.bwpt_lv_s[level.bwpt_tl] = level.bwpt_mskip;
        level.bwpt_lv_n = level.bwpt_tl;
    }
    level.bwpt_lv_note = level.bwpt_lv_note + " bw_stock_owned '" + getdvar("bw_stock_owned") + "'";
    bwpt_level_verdict();
    bwpt_level_line();
    level.bwpt_l1_own = undefined;
    // 3. the Augments page path on an owned perk: bw_aug_bo7 "id:5" raises the stored level
    level.bwpt_p.bw_stock_lv[level.bwpt_sid] = 2;
    bwpt_clear();
    setdvar("bw_aug_bo7", level.bwpt_sid + ":5");
    for (level.bwpt_sw = gettime() + 3000; gettime() < level.bwpt_sw; level.bwpt_wt = gettime())
    {
        waitframe();
        if (bwpt_stock_lv(level.bwpt_sid) >= 5)
        {
            break;
        }
    }
    level.bwpt_s_l = bwpt_stock_lv(level.bwpt_sid);
    bwpt_measure(level.bwpt_tk);
    level.bwpt_s_v = "FAIL";
    if (level.bwpt_s_l >= 5)
    {
        level.bwpt_s_v = "PASS";
    }
    bwpt_aug_line("-", "auglevel", "augments_page_raise", level.bwpt_s_v, "Lv2", "Lv" + level.bwpt_s_l,
        "bw_aug_bo7 '" + level.bwpt_sid + ":5' -> bw_stock_lv; " + level.bwpt_kn[level.bwpt_tk] + " now " + bwpt_f(level.bwpt_mv)
        + " (Lv.5 in the level run: " + (level.bwpt_lv_n >= 5 ? bwpt_f(level.bwpt_lv_v[5]) : "-") + ")");
    // put the level back (Lv.1 when it was not set before) and drop the Augments-page pick of this test
    level.bwpt_p.bw_aug_bo7lv[level.bwpt_sid] = undefined;
    if (isdefined(level.bwpt_s_was) && level.bwpt_s_was >= 1)
    {
        level.bwpt_p.bw_stock_lv[level.bwpt_sid] = level.bwpt_s_was;
    }
    else
    {
        level.bwpt_p.bw_stock_lv[level.bwpt_sid] = 1;
    }
    bwpt_clear();
}

// ---------------------------------------------------------------- ammo mod / field upgrade augments
// level.bwpt_ib_aug / level.bwpt_ib_fx for the slots in level.bwpt_eq (pushFx: summed generic percents + specific list)
bwpt_item_build()
{
    level.bwpt_ib_sum = [];
    for (level.bwpt_ib_j = level.bwpt_z; level.bwpt_ib_j < level.bwpt_ib_ord.size; level.bwpt_ib_j++)
    {
        level.bwpt_ib_sum[level.bwpt_ib_j] = level.bwpt_z;
    }
    level.bwpt_ib_fx = "";
    for (level.bwpt_ib_i = level.bwpt_z; level.bwpt_ib_i < level.bwpt_eq.size; level.bwpt_ib_i++)
    {
        level.bwpt_ib_s = level.bwpt_eq[level.bwpt_ib_i];
        if (level.bwpt_sl_typ[level.bwpt_ib_s] == "g")
        {
            for (level.bwpt_ib_j = level.bwpt_z; level.bwpt_ib_j < level.bwpt_ib_ord.size; level.bwpt_ib_j++)
            {
                if (level.bwpt_ib_ord[level.bwpt_ib_j] == level.bwpt_sl_code[level.bwpt_ib_s])
                {
                    level.bwpt_ib_sum[level.bwpt_ib_j] = level.bwpt_ib_sum[level.bwpt_ib_j] + float(level.bwpt_sl_val[level.bwpt_ib_s]);
                }
            }
        }
        else if (level.bwpt_sl_typ[level.bwpt_ib_s] == "s")
        {
            if (level.bwpt_ib_fx != "")
            {
                level.bwpt_ib_fx = level.bwpt_ib_fx + ",";
            }
            level.bwpt_ib_fx = level.bwpt_ib_fx + level.bwpt_sl_code[level.bwpt_ib_s] + ":" + level.bwpt_sl_val[level.bwpt_ib_s];
        }
    }
    level.bwpt_ib_aug = "";
    for (level.bwpt_ib_j = level.bwpt_z; level.bwpt_ib_j < level.bwpt_ib_ord.size; level.bwpt_ib_j++)
    {
        if (level.bwpt_ib_j >= 1)
        {
            level.bwpt_ib_aug = level.bwpt_ib_aug + ",";
        }
        level.bwpt_ib_aug = level.bwpt_ib_aug + int(level.bwpt_ib_sum[level.bwpt_ib_j]);
    }
}

// write the two dvars and wait for zm_blackwing_fieldup.gsc (1 s poll) to read both
bwpt_item_set(aug, fx)
{
    level.bwpt_is_a = aug;
    level.bwpt_is_f = fx;
    if (level.bwpt_il == "a")
    {
        setdvar("bw_am_aug", level.bwpt_is_a);
        setdvar("bw_am_fx", level.bwpt_is_f);
    }
    else
    {
        setdvar("bw_fu_aug", level.bwpt_is_a);
        setdvar("bw_fu_fx", level.bwpt_is_f);
    }
    for (level.bwpt_isw = gettime() + 3000; gettime() < level.bwpt_isw; level.bwpt_wt = gettime())
    {
        waitframe();
        if (level.bwpt_il == "a" && level.bw_am_aug_last == level.bwpt_is_a && level.bw_amx_last == level.bwpt_is_f)
        {
            waitframe();
            return 1;
        }
        if (level.bwpt_il == "f" && level.bw_fu_aug_last == level.bwpt_is_a && level.bw_fux_last == level.bwpt_is_f)
        {
            waitframe();
            return 1;
        }
    }
    return level.bwpt_z;
}

// the multiplier zm_blackwing_fieldup.gsc keeps for one generic augment name
bwpt_item_mult(name)
{
    level.bwpt_imn = name;
    if (level.bwpt_il == "a")
    {
        if (level.bwpt_imn == "chance") { return level.bw_am_mch; }
        if (level.bwpt_imn == "damage") { return level.bw_am_mdm; }
        if (level.bwpt_imn == "cooldown") { return level.bw_am_mcd; }
        if (level.bwpt_imn == "radius") { return level.bw_am_mrd; }
        if (level.bwpt_imn == "heal") { return level.bw_am_mhl; }
        return undefined;
    }
    if (level.bwpt_imn == "cooldown") { return level.bw_fu_mc; }
    if (level.bwpt_imn == "power") { return level.bw_fu_mp; }
    if (level.bwpt_imn == "duration") { return level.bw_fu_md; }
    if (level.bwpt_imn == "radius") { return level.bw_fu_mr; }
    return undefined;
}

// 1 when every generic sum and every specific effect of the current level.bwpt_eq shows in fieldup's fields
bwpt_item_check()
{
    level.bwpt_ic_ok = 1;
    level.bwpt_ic_b = "";
    level.bwpt_ic_m = "";
    level.bwpt_ic_d = "";
    for (level.bwpt_ic_j = level.bwpt_z; level.bwpt_ic_j < level.bwpt_ib_ord.size; level.bwpt_ic_j++)
    {
        if (level.bwpt_ib_sum[level.bwpt_ic_j] < 0.5)
        {
            continue;
        }
        level.bwpt_ic_n = level.bwpt_ib_ord[level.bwpt_ic_j];
        level.bwpt_ic_pct = level.bwpt_ib_sum[level.bwpt_ic_j];
        if (level.bwpt_ic_pct > 500)
        {
            level.bwpt_ic_pct = 500;
        }
        if (level.bwpt_ic_n == "cooldown")
        {
            if (level.bwpt_ic_pct > 70)
            {
                level.bwpt_ic_pct = 70;
            }
            level.bwpt_ic_exp = 1.0 - int(level.bwpt_ic_pct) / 100.0;
        }
        else
        {
            level.bwpt_ic_exp = 1.0 + int(level.bwpt_ic_pct) / 100.0;
        }
        level.bwpt_ic_got = bwpt_item_mult(level.bwpt_ic_n);
        if (level.bwpt_ic_b != "")
        {
            level.bwpt_ic_b = level.bwpt_ic_b + "/";
            level.bwpt_ic_m = level.bwpt_ic_m + "/";
            level.bwpt_ic_d = level.bwpt_ic_d + ", ";
        }
        level.bwpt_ic_b = level.bwpt_ic_b + "x1";
        level.bwpt_ic_m = level.bwpt_ic_m + "x" + bwpt_f(level.bwpt_ic_got);
        level.bwpt_ic_d = level.bwpt_ic_d + level.bwpt_ic_n + " mult (want x" + bwpt_f(level.bwpt_ic_exp) + ")";
        if (!isdefined(level.bwpt_ic_got) || level.bwpt_ic_got < level.bwpt_ic_exp - 0.01 || level.bwpt_ic_got > level.bwpt_ic_exp + 0.01)
        {
            level.bwpt_ic_ok = level.bwpt_z;
        }
    }
    for (level.bwpt_ic_i = level.bwpt_z; level.bwpt_ic_i < level.bwpt_eq.size; level.bwpt_ic_i++)
    {
        level.bwpt_ic_s = level.bwpt_eq[level.bwpt_ic_i];
        if (level.bwpt_sl_typ[level.bwpt_ic_s] != "s")
        {
            continue;
        }
        level.bwpt_ic_n = level.bwpt_sl_code[level.bwpt_ic_s];
        // 11-29 PERK FIXES 3: equipped slots with the same effect name add up in zm_blackwing_fieldup.gsc (execute
        // thresholds capped at 50): expect the sum, and check each effect name once
        level.bwpt_ic_dupe = level.bwpt_z;
        for (level.bwpt_ic_k = level.bwpt_z; level.bwpt_ic_k < level.bwpt_ic_i; level.bwpt_ic_k++)
        {
            if (level.bwpt_sl_typ[level.bwpt_eq[level.bwpt_ic_k]] == "s" && level.bwpt_sl_code[level.bwpt_eq[level.bwpt_ic_k]] == level.bwpt_ic_n)
            {
                level.bwpt_ic_dupe = 1;
            }
        }
        if (level.bwpt_ic_dupe >= 1)
        {
            continue;
        }
        level.bwpt_ic_exp = float(level.bwpt_z);
        for (level.bwpt_ic_k = level.bwpt_ic_i; level.bwpt_ic_k < level.bwpt_eq.size; level.bwpt_ic_k++)
        {
            if (level.bwpt_sl_typ[level.bwpt_eq[level.bwpt_ic_k]] == "s" && level.bwpt_sl_code[level.bwpt_eq[level.bwpt_ic_k]] == level.bwpt_ic_n)
            {
                level.bwpt_ic_exp = level.bwpt_ic_exp + float(level.bwpt_sl_val[level.bwpt_eq[level.bwpt_ic_k]]);
            }
        }
        if ((level.bwpt_ic_n == "exec_threshold" || level.bwpt_ic_n == "exec_threshold_head") && level.bwpt_ic_exp > 50)
        {
            level.bwpt_ic_exp = 50.0;
        }
        level.bwpt_ic_got = undefined;
        if (level.bwpt_il == "a" && isdefined(level.bw_amx) && isdefined(level.bw_amx[level.bwpt_ic_n]))
        {
            level.bwpt_ic_got = level.bw_amx[level.bwpt_ic_n];
        }
        if (level.bwpt_il == "f" && isdefined(level.bw_fux) && isdefined(level.bw_fux[level.bwpt_ic_n]))
        {
            level.bwpt_ic_got = level.bw_fux[level.bwpt_ic_n];
        }
        if (level.bwpt_ic_b != "")
        {
            level.bwpt_ic_b = level.bwpt_ic_b + "/";
            level.bwpt_ic_m = level.bwpt_ic_m + "/";
            level.bwpt_ic_d = level.bwpt_ic_d + ", ";
        }
        level.bwpt_ic_b = level.bwpt_ic_b + "0";
        level.bwpt_ic_m = level.bwpt_ic_m + bwpt_f(level.bwpt_ic_got);
        level.bwpt_ic_d = level.bwpt_ic_d + level.bwpt_ic_n + " (want " + bwpt_f(level.bwpt_ic_exp) + ")";
        if (!isdefined(level.bwpt_ic_got) || level.bwpt_ic_got < level.bwpt_ic_exp - 0.01 || level.bwpt_ic_got > level.bwpt_ic_exp + 0.01)
        {
            level.bwpt_ic_ok = level.bwpt_z;
        }
    }
    if (level.bwpt_ic_b == "")
    {
        level.bwpt_ic_ok = -1;
    }
}

// fire the picked field upgrade (bw_fu_use counter) with its cooldown zeroed; returns the cooldown it set in ms (-1 = none)
bwpt_fu_fire()
{
    level.bwpt_ff_h = level.bw_fu_host;
    if (!isdefined(level.bwpt_ff_h))
    {
        level.bwpt_ff_h = level.bwpt_p;
    }
    level.bwpt_ff_h.bw_fu_ready_at = level.bwpt_z;
    level.bwpt_ff_t0 = gettime();
    level.bwpt_cmdn = level.bwpt_cmdn + 1;
    setdvar("bw_fu_use", "pt" + level.bwpt_cmdn);
    for (level.bwpt_ffw = gettime() + 2000; gettime() < level.bwpt_ffw; level.bwpt_wt = gettime())
    {
        waitframe();
        if (isdefined(level.bwpt_ff_h.bw_fu_ready_at) && level.bwpt_ff_h.bw_fu_ready_at > level.bwpt_ff_t0 && isdefined(level.bwpt_ff_h.bw_ft_now))
        {
            return level.bwpt_ff_h.bw_fu_ready_at - level.bwpt_ff_h.bw_ft_now;
        }
    }
    return -1;
}

bwpt_test_item(letter, n)
{
    level.bwpt_il = letter;
    level.bwpt_in = n;
    if (level.bwpt_il == "a")
    {
        level.bwpt_ib_ord = level.bwpt_am_ord;
        level.bwpt_tid = "am" + level.bwpt_in;
        level.bwpt_iraw = level.bwpt_aug_a[level.bwpt_in];
        level.bwpt_inm = level.bwpt_aug_a_nm[level.bwpt_in];
        setdvar("bw_am_pick", "" + level.bwpt_in);
    }
    else
    {
        level.bwpt_ib_ord = level.bwpt_fu_ord;
        level.bwpt_tid = "fu" + level.bwpt_in;
        level.bwpt_iraw = level.bwpt_aug_f[level.bwpt_in];
        level.bwpt_inm = level.bwpt_aug_f_nm[level.bwpt_in];
        setdvar("bw_fu_pick", "" + level.bwpt_in);
    }
    if (!isdefined(level.bwpt_iraw))
    {
        bwpt_aug_line("-", "all", "-", "SKIP", "-", "-", "no research tree in the generated table");
        return;
    }
    bwpt_parse(level.bwpt_iraw);
    level.bwpt_eq = [];
    bwpt_item_build();
    bwpt_item_set(level.bwpt_ib_aug, level.bwpt_ib_fx);
    wait 0.3;
    // a field upgrade's real cooldown: fired once with nothing equipped
    level.bwpt_icd0 = -1;
    level.bwpt_icd_done = level.bwpt_z;
    if (level.bwpt_il == "f")
    {
        level.bwpt_icd0 = bwpt_fu_fire();
        bwpt_say(level.bwpt_tid + " " + level.bwpt_inm + " fired with no augments: cooldown " + level.bwpt_icd0 + " ms (table " + (level.bw_fu_cdt[level.bwpt_in] * 1000) + ")");
    }
    level.bwpt_xs = level.bwpt_z;
    level.bwpt_m1s = level.bwpt_z;
    level.bwpt_m2s = level.bwpt_z;
    level.bwpt_mjs = level.bwpt_z;
    for (level.bwpt_is = 1; level.bwpt_is <= 9; level.bwpt_is++)
    {
        if (!isdefined(level.bwpt_sl_typ[level.bwpt_is]))
        {
            continue;
        }
        level.bwpt_it = level.bwpt_sl_typ[level.bwpt_is];
        if (level.bwpt_it == "x")
        {
            level.bwpt_xs = level.bwpt_is;
            continue;
        }
        if (level.bwpt_it != "n")
        {
            if (level.bwpt_sl_kind[level.bwpt_is] == "M" && level.bwpt_mjs < 1)
            {
                level.bwpt_mjs = level.bwpt_is;
            }
            else if (level.bwpt_sl_kind[level.bwpt_is] == "m" && level.bwpt_m1s < 1)
            {
                level.bwpt_m1s = level.bwpt_is;
            }
            else if (level.bwpt_sl_kind[level.bwpt_is] == "m" && level.bwpt_m2s < 1)
            {
                level.bwpt_m2s = level.bwpt_is;
            }
        }
        level.bwpt_eq = [];
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_is;
        bwpt_item_eval(level.bwpt_is, bwpt_slot_label(level.bwpt_is), level.bwpt_sl_name[level.bwpt_is]);
    }
    // slot 9 extra = two minors at once
    if (level.bwpt_xs >= 1 && level.bwpt_m1s >= 1 && level.bwpt_m2s >= 1)
    {
        level.bwpt_eq = [];
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m1s;
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m2s;
        bwpt_item_eval(level.bwpt_xs, "extra", level.bwpt_sl_name[level.bwpt_xs] + " (" + level.bwpt_sl_name[level.bwpt_m1s] + "+" + level.bwpt_sl_name[level.bwpt_m2s] + ")");
    }
    else
    {
        bwpt_aug_line(9, "extra", "-", "SKIP", "-", "-", (level.bwpt_xs < 1 ? "this tree has no Extra Slot (fallback tree)" : "fewer than 2 minor augments"));
    }
    level.bwpt_eq = [];
    level.bwpt_ifn = "";
    if (level.bwpt_mjs >= 1)
    {
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_mjs;
        level.bwpt_ifn = level.bwpt_sl_name[level.bwpt_mjs];
    }
    if (level.bwpt_m1s >= 1)
    {
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m1s;
        level.bwpt_ifn = level.bwpt_ifn + "+" + level.bwpt_sl_name[level.bwpt_m1s];
    }
    if (level.bwpt_m2s >= 1)
    {
        level.bwpt_eq[level.bwpt_eq.size] = level.bwpt_m2s;
        level.bwpt_ifn = level.bwpt_ifn + "+" + level.bwpt_sl_name[level.bwpt_m2s];
    }
    if (level.bwpt_eq.size >= 1)
    {
        bwpt_item_eval("F", "full", level.bwpt_ifn);
    }
    level.bwpt_eq = [];
    bwpt_item_build();
    bwpt_item_set(level.bwpt_ib_aug, level.bwpt_ib_fx);
}

bwpt_item_eval(slot, label, name)
{
    level.bwpt_ie_slot = slot;
    level.bwpt_ie_lab = label;
    level.bwpt_ie_nm = name;
    bwpt_item_build();
    if (!bwpt_item_set(level.bwpt_ib_aug, level.bwpt_ib_fx))
    {
        bwpt_aug_line(level.bwpt_ie_slot, level.bwpt_ie_lab, level.bwpt_ie_nm, "FAIL", "-", "-",
            "zm_blackwing_fieldup.gsc did not read '" + level.bwpt_ib_aug + "' / '" + level.bwpt_ib_fx + "' in 3 s");
        return;
    }
    bwpt_item_check();
    level.bwpt_ie_v = "FAIL";
    if (level.bwpt_ic_ok >= 1)
    {
        level.bwpt_ie_v = "PASS";
    }
    else if (level.bwpt_ic_ok <= -1)
    {
        level.bwpt_ie_v = "SKIP";
        level.bwpt_ic_b = "-";
        level.bwpt_ic_m = "-";
        level.bwpt_ic_d = "no effect name to check";
    }
    level.bwpt_ic_d = level.bwpt_ic_d + "; field check";
    // field upgrades: the first cooldown augment is also checked for real (fired, cooldown read back)
    if (level.bwpt_il == "f" && level.bwpt_icd_done < 1 && level.bwpt_icd0 >= 1 && level.bwpt_ib_sum[level.bwpt_z] >= 0.5)
    {
        level.bwpt_icd_done = 1;
        level.bwpt_icd1 = bwpt_fu_fire();
        level.bwpt_ic_d = level.bwpt_ic_d + "; REAL fire: cooldown " + level.bwpt_icd0 + " -> " + level.bwpt_icd1 + " ms";
        if (!(level.bwpt_icd1 >= 1 && level.bwpt_icd1 < level.bwpt_icd0))
        {
            level.bwpt_ie_v = "FAIL";
        }
    }
    bwpt_aug_line(level.bwpt_ie_slot, level.bwpt_ie_lab, level.bwpt_ie_nm, level.bwpt_ie_v, level.bwpt_ic_b, level.bwpt_ic_m, level.bwpt_ic_d);
}

// ---------------------------------------------------------------- the sweep
bwpt_sweep()
{
    level.bwpt_np = level.bwpt_z;
    level.bwpt_nf = level.bwpt_z;
    level.bwpt_ns = level.bwpt_z;
    level.bwpt_nflat = level.bwpt_z;
    level.bwpt_nstep = level.bwpt_z;
    level.bwpt_augoff_done = [];
    level.bwpt_t_start = gettime();
    setdvar("bw_perktest_state", "running");
    level.bwpt_map = "";
    if (isdefined(level.script))
    {
        level.bwpt_map = "" + level.script;
    }
    level.bwpt_mname = (level.bwpt_mode == 2) ? "QUICK" : "FULL";
    if (level.bwpt_mode == 3)
    {
        level.bwpt_mname = "ONLY";
    }
    nengine_store_set("blackwing_perktest_out", "map", level.bwpt_map);
    nengine_store_set("blackwing_perktest_out", "mode", level.bwpt_mname);
    nengine_store_set("blackwing_perktest_out", "done", level.bwpt_z);
    bwpt_say("START " + level.bwpt_mname + " map=" + level.bwpt_map + " players=" + level.players.size + " perks=" + level.bw_p_count
        + " zombies=" + bwpt_count_zombies() + " (" + (level.bwpt_mode == 3 ? "about 1 minute a perk" : (level.bwpt_mode == 2 ? "about 11 minutes" : "about 100 minutes")) + "; god mode on)");
    iprintlnbold("^3BLACKWING PERK SWEEP^7 (" + level.bwpt_mname + ") running - hands off");

    level.bwpt_sv_names = [];
    level.bwpt_sv_vals = [];
    bwpt_save_dvar("bw_godmode");
    bwpt_save_dvar("bw_ignoreme");
    bwpt_save_dvar("bw_perk_free");
    bwpt_save_dvar("bw_perk_limit");
    bwpt_save_dvar("bw_tester_hp");
    bwpt_save_dvar("bw_inf_ammo");
    bwpt_save_dvar("bw_aug_fx");
    bwpt_save_dvar("bw_aug_bo7");
    bwpt_save_dvar("bw_am_pick");
    bwpt_save_dvar("bw_am_aug");
    bwpt_save_dvar("bw_am_fx");
    bwpt_save_dvar("bw_fu_pick");
    bwpt_save_dvar("bw_fu_aug");
    bwpt_save_dvar("bw_fu_fx");
    bwpt_save_dvar("bw_ph_aug_off");
    setdvar("bw_godmode", "1");
    setdvar("bw_ignoreme", "1");
    setdvar("bw_perk_free", "1");
    setdvar("bw_perk_limit", "0");
    setdvar("bw_tester_hp", "0");
    setdvar("bw_inf_ammo", "0");
    setdvar("bw_ph_aug_off", "0");
    level.bwpt_pts0 = bwpt_pts();
    // the host's own perks, put back at the end
    level.bwpt_orig = [];
    for (level.bwpt_oi2 = level.bwpt_z; level.bwpt_oi2 < level.bw_p_count; level.bwpt_oi2++)
    {
        level.bwpt_orig[level.bwpt_oi2] = bwpt_lv(level.bwpt_oi2);
    }
    bwpt_set_aug("");
    wait 1;
    bwpt_setup();

    // 1. our perks: levels 1..6, then every research slot
    level.bwpt_list = [];
    if (level.bwpt_mode == 3)
    {
        // 11-29 PERK MAKER: just the perks the Perk Maker asked for (values.only of the store file)
        level.bwpt_only_t = strtok(isdefined(level.bwpt_only_s) ? level.bwpt_only_s : "", ",");
        for (level.bwpt_qi = level.bwpt_z; level.bwpt_qi < level.bwpt_only_t.size; level.bwpt_qi++)
        {
            level.bwpt_qn = int(level.bwpt_only_t[level.bwpt_qi]);
            if (isdefined(level.bwpt_qn) && level.bwpt_qn >= level.bwpt_z && level.bwpt_qn < level.bw_p_count)
            {
                level.bwpt_list[level.bwpt_list.size] = level.bwpt_qn;
            }
        }
    }
    else if (level.bwpt_mode == 2)
    {
        for (level.bwpt_qk = 1; level.bwpt_qk <= 17; level.bwpt_qk++)
        {
            for (level.bwpt_qi = level.bwpt_z; level.bwpt_qi < level.bw_p_count; level.bwpt_qi++)
            {
                if (level.bw_p_kind[level.bwpt_qi] == level.bwpt_qk && isdefined(level.bwpt_aug_p[level.bwpt_qi]) && !isdefined(level.bwpt_aug_src[level.bwpt_qi]))
                {
                    level.bwpt_list[level.bwpt_list.size] = level.bwpt_qi;
                    break;
                }
            }
        }
    }
    else
    {
        for (level.bwpt_qi = level.bwpt_z; level.bwpt_qi < level.bw_p_count; level.bwpt_qi++)
        {
            level.bwpt_list[level.bwpt_list.size] = level.bwpt_qi;
        }
    }
    bwpt_say("PHASE perks: " + level.bwpt_list.size + " perks x (levels 1-6 + 9 augment slots + full loadout)");
    for (level.bwpt_li2 = level.bwpt_z; level.bwpt_li2 < level.bwpt_list.size; level.bwpt_li2++)
    {
        if (!bwpt_alive())
        {
            break;
        }
        bwpt_test_perk(level.bwpt_list[level.bwpt_li2]);
        if (!bwpt_alive())
        {
            break;
        }
        bwpt_aug_perk(level.bwpt_list[level.bwpt_li2]);
        if ((level.bwpt_li2 % 10) == 9)
        {
            iprintlnbold("^3PERK SWEEP^7 " + (level.bwpt_li2 + 1) + "/" + level.bwpt_list.size + " perks (" + int((gettime() - level.bwpt_t_start) / 60000) + " min)");
            nengine_store_save("blackwing_perktest_out", "results");
        }
    }
    bwpt_clear();
    bwpt_set_aug("");

    // 2. BO7 perks
    bwpt_say("PHASE bo7 perks" + (level.bwpt_mode == 3 ? " (skipped: ONLY mode)" : ""));
    for (level.bwpt_ski = level.bwpt_z; level.bwpt_ski < level.bwpt_sk_id.size; level.bwpt_ski++)
    {
        if (!bwpt_alive() || level.bwpt_mode == 3)
        {
            break;
        }
        if (level.bwpt_mode == 2 && level.bwpt_sk_q[level.bwpt_ski] < 1)
        {
            continue;
        }
        if (!isdefined(level.bw_fizz_perk_ids) || !isdefined(level.bw_fizz_perk_ids[level.bwpt_sk_id[level.bwpt_ski]]))
        {
            level.bwpt_tid = "bo7:" + level.bwpt_sk_id[level.bwpt_ski];
            bwpt_count("SKIP");
            bwpt_say(level.bwpt_tid + " " + level.bwpt_sk_nm[level.bwpt_ski] + " L1 SKIP - | L6 SKIP - | not in bw_fizz_perk_ids");
            continue;
        }
        bwpt_test_stock(level.bwpt_ski);
    }

    // 3. ammo mods + 4. field upgrades (augment slots)
    if (level.bwpt_mode == 3)
    {
        // 11-29 AUGMENTS MAKER: only the listed ammo mods / field upgrades
        level.bwpt_oa = strtok(isdefined(level.bwpt_only_as) ? level.bwpt_only_as : "", ",");
        level.bwpt_of = strtok(isdefined(level.bwpt_only_fs) ? level.bwpt_only_fs : "", ",");
        if (level.bwpt_oa.size + level.bwpt_of.size < 1)
        {
            bwpt_say("PHASE ammo mods / field upgrades (none asked for: ONLY mode)");
        }
        else if (getdvar("bw_fu_gsc") == "loaded" && isdefined(level.bw_am_aug_last) && isdefined(level.bw_fu_aug_last))
        {
            bwpt_say("PHASE ONLY ammo mods " + level.bwpt_oa.size + ", field upgrades " + level.bwpt_of.size);
            for (level.bwpt_oi = level.bwpt_z; level.bwpt_oi < level.bwpt_oa.size; level.bwpt_oi++)
            {
                level.bwpt_on = int(level.bwpt_oa[level.bwpt_oi]);
                if (bwpt_alive() && isdefined(level.bwpt_on) && isdefined(level.bwpt_aug_a[level.bwpt_on]))
                {
                    bwpt_test_item("a", level.bwpt_on);
                }
            }
            for (level.bwpt_oi = level.bwpt_z; level.bwpt_oi < level.bwpt_of.size; level.bwpt_oi++)
            {
                level.bwpt_on = int(level.bwpt_of[level.bwpt_oi]);
                if (bwpt_alive() && isdefined(level.bwpt_on) && isdefined(level.bwpt_aug_f[level.bwpt_on]))
                {
                    bwpt_test_item("f", level.bwpt_on);
                }
            }
            if (isdefined(level.bw_fu_host))
            {
                level.bw_fu_host.bw_fu_ready_at = level.bwpt_z;
            }
        }
        else
        {
            bwpt_count("SKIP");
            bwpt_say("AUG am/fu all - all SKIP - -> - (zm_blackwing_fieldup.gsc not running: bw_fu_gsc '" + getdvar("bw_fu_gsc") + "')");
        }
    }
    else if (getdvar("bw_fu_gsc") == "loaded" && isdefined(level.bw_am_aug_last) && isdefined(level.bw_fu_aug_last))
    {
        bwpt_say("PHASE ammo mods");
        for (level.bwpt_ami = 1; isdefined(level.bwpt_aug_a[level.bwpt_ami]); level.bwpt_ami++)
        {
            if (!bwpt_alive() || (level.bwpt_mode == 2 && level.bwpt_ami >= 2))
            {
                break;
            }
            bwpt_test_item("a", level.bwpt_ami);
        }
        bwpt_say("PHASE field upgrades");
        level.bwpt_fuq = level.bwpt_z;
        for (level.bwpt_fui = 1; isdefined(level.bwpt_aug_f[level.bwpt_fui]); level.bwpt_fui++)
        {
            if (!bwpt_alive())
            {
                break;
            }
            if (level.bwpt_mode == 2)
            {
                if (level.bwpt_fuq >= 1 || !isdefined(level.bwpt_aug_f_src[level.bwpt_fui]) || level.bwpt_aug_f_src[level.bwpt_fui] != "data")
                {
                    continue;
                }
                level.bwpt_fuq = 1;
            }
            bwpt_test_item("f", level.bwpt_fui);
        }
        if (isdefined(level.bw_fu_host))
        {
            level.bw_fu_host.bw_fu_ready_at = level.bwpt_z;
        }
    }
    else
    {
        bwpt_count("SKIP");
        bwpt_say("AUG am/fu all - all SKIP - -> - (zm_blackwing_fieldup.gsc not running: bw_fu_gsc '" + getdvar("bw_fu_gsc") + "')");
    }
    if (!bwpt_alive())
    {
        bwpt_count("FAIL");
        bwpt_say("sweep host FAIL - -> - (the host left / died during the sweep, the rest was not run)");
    }
    bwpt_finish();
}

// zombies, the kill callback, the weapon in hand
bwpt_setup()
{
    level.bwpt_su_n = bwpt_count_zombies();
    level.bwpt_su_w = level.bwpt_p getcurrentweapon();
    level.bwpt_su_wt = "none";
    if (isdefined(level.bwpt_su_w) && !isnullweapon(level.bwpt_su_w))
    {
        level.bwpt_su_clip = level.bwpt_p getweaponammoclip(level.bwpt_su_w);
        level.bwpt_su_wt = "yes (clip " + (isdefined(level.bwpt_su_clip) ? "" + level.bwpt_su_clip : "-") + ")";
    }
    level.bwpt_su_rn = zm_utility::get_round_number();
    if (!isdefined(level.bwpt_su_rn))
    {
        level.bwpt_su_rn = "-";
    }
    bwpt_say("SETUP zombies " + level.bwpt_su_n + ", weapon in hand " + level.bwpt_su_wt + ", round " + level.bwpt_su_rn
        + ", killcb " + (isdefined(level.bw_killcb_seen) ? "seen" : "not seen yet") + ", stock lv " + (isdefined(level.bwpt_p.bw_stock_lv) ? "set" : "unset")
        + ", maxhealth " + level.bwpt_p.maxhealth);
    // one REAL kill: the on_ai_killed callback of zm_blackwing_perks.gsc must credit it to the host
    // 11-29 PERK FIXES: the perks script now counts a kill from zombie_init's "on_zombie_ai_killed" (at the death) and
    // the generic on_ai_killed (after the death animation), once. Checked: the host's never-zeroed bw_p_kills_total
    // must go up, within 0.5 s = PASS, later (up to 4 s) = STEP (kill perks pay late), never = FAIL.
    if (bwpt_find_zombie())
    {
        level.bw_kp = undefined;
        level.bwpt_su_z = level.bwpt_zm;
        level.bwpt_su_k0 = level.bwpt_z;
        if (isdefined(level.bwpt_p.bw_p_kills_total))
        {
            level.bwpt_su_k0 = level.bwpt_p.bw_p_kills_total;
        }
        level.bwpt_su_ze0 = isdefined(level.bw_pk_n_zev) ? level.bw_pk_n_zev : -1;
        level.bwpt_su_ge0 = isdefined(level.bw_pk_n_gen) ? level.bw_pk_n_gen : -1;
        level.bwpt_su_t0 = gettime();
        level.bwpt_su_z dodamage(level.bwpt_su_z.health + 100, level.bwpt_su_z.origin, level.bwpt_p, level.bwpt_p, "MOD_ELEMENTAL_ELEC", "<explicitweaponnone>", "none", undefined, 65536);
        level.bwpt_su_ms = -1;
        for (level.bwpt_su_w = level.bwpt_z; level.bwpt_su_w < 80; level.bwpt_su_w++)
        {
            if (isdefined(level.bwpt_p.bw_p_kills_total) && level.bwpt_p.bw_p_kills_total > level.bwpt_su_k0)
            {
                level.bwpt_su_ms = gettime() - level.bwpt_su_t0;
                break;
            }
            wait 0.05;
        }
        level.bwpt_su_dead = (!isdefined(level.bwpt_su_z) || !isalive(level.bwpt_su_z)) ? "dead" : "STILL ALIVE (hp " + level.bwpt_su_z.health + ")";
        level.bwpt_su_ev = "zombie event +" + ((isdefined(level.bw_pk_n_zev) && level.bwpt_su_ze0 >= level.bwpt_z) ? "" + (level.bw_pk_n_zev - level.bwpt_su_ze0) : "?")
            + ", on_ai_killed +" + ((isdefined(level.bw_pk_n_gen) && level.bwpt_su_ge0 >= level.bwpt_z) ? "" + (level.bw_pk_n_gen - level.bwpt_su_ge0) : "?");
        level.bwpt_su_v = "FAIL";
        if (level.bwpt_su_ms >= level.bwpt_z && level.bwpt_su_ms <= 500)
        {
            level.bwpt_su_v = "PASS";
        }
        else if (level.bwpt_su_ms >= level.bwpt_z)
        {
            level.bwpt_su_v = "STEP";
        }
        level.bwpt_su_ok = level.bwpt_su_ms >= level.bwpt_z;
        bwpt_count(level.bwpt_su_v);
        bwpt_say("SETUP killcallback " + level.bwpt_su_v + " a real kill "
            + (level.bwpt_su_ok ? "was credited to the host after " + level.bwpt_su_ms + " ms" : "was NOT credited to the host in 4 s")
            + " (zombie " + level.bwpt_su_dead + "; " + level.bwpt_su_ev + "; dvar bw_perks_kills '" + getdvar("bw_perks_kills") + "')");
    }
    else
    {
        bwpt_count("SKIP");
        bwpt_say("SETUP killcallback SKIP no zombie for a real kill (damage / zap measurements will SKIP until zombies spawn)");
    }
}

bwpt_finish()
{
    setdvar("bw_perktest_state", "restoring");
    bwpt_set_aug("");
    bwpt_clear();
    // the host's own perks back (free, through the same buy path)
    level.bwpt_rb = level.bwpt_z;
    for (level.bwpt_oi3 = level.bwpt_z; level.bwpt_oi3 < level.bw_p_count; level.bwpt_oi3++)
    {
        if (!bwpt_alive())
        {
            break;
        }
        for (level.bwpt_oj = 1; level.bwpt_oj <= level.bwpt_orig[level.bwpt_oi3]; level.bwpt_oj++)
        {
            bwpt_buy(level.bwpt_oi3);
            level.bwpt_rb = level.bwpt_rb + 1;
        }
    }
    if (bwpt_alive())
    {
        level.bwpt_p.bw_supply_next = level.bwpt_z;
        level.bwpt_p.bw_wisp_next = level.bwpt_z;
        level.bwpt_p.bw_p_wind_cd = level.bwpt_z;
        level.bwpt_p.bw_p_dying_cd = level.bwpt_z;
        bwpt_setpts(level.bwpt_pts0);
    }
    if (isdefined(level.bwpt_kfake))
    {
        level.bw_killcb_seen = undefined;
    }
    bwpt_restore_dvars();
    level.bwpt_ka = getdvar("bw_perktest_keepalive");
    if (!isdefined(level.bwpt_ka) || level.bwpt_ka != "0")
    {
        setdvar("bw_godmode", "1");
        bwpt_say("keepalive: god mode left ON after the sweep (bw_perktest_keepalive 0 = restore it); " + level.bwpt_rb + " perk levels of the host given back, Essence back to " + level.bwpt_pts0);
    }
    level.bwpt_secs = int((gettime() - level.bwpt_t_start) / 1000);
    nengine_store_set("blackwing_perktest_out", "pass", level.bwpt_np);
    nengine_store_set("blackwing_perktest_out", "fail", level.bwpt_nf);
    nengine_store_set("blackwing_perktest_out", "skip", level.bwpt_ns);
    nengine_store_set("blackwing_perktest_out", "flat", level.bwpt_nflat);
    nengine_store_set("blackwing_perktest_out", "step", level.bwpt_nstep);
    nengine_store_set("blackwing_perktest_out", "seconds", level.bwpt_secs);
    nengine_store_set("blackwing_perktest_out", "lines", level.bwpt_seq + 1);
    nengine_store_set("blackwing_perktest_out", "done", 1);
    bwpt_say("DONE pass=" + level.bwpt_np + " fail=" + level.bwpt_nf + " skip=" + level.bwpt_ns + " flat=" + level.bwpt_nflat + " step=" + level.bwpt_nstep
        + " seconds=" + level.bwpt_secs + " mode=" + level.bwpt_mname + " map=" + level.bwpt_map);
    nengine_store_save("blackwing_perktest_out", "results");
    setdvar("bw_perktest_state", "done");
    iprintlnbold("^3PERK SWEEP^7 done: ^2" + level.bwpt_np + " pass^7, ^1" + level.bwpt_nf + " fail^7, " + level.bwpt_nflat + " flat, " + level.bwpt_ns + " skip");
}

// ===== BEGIN GENERATED by blackwing_bo7_prototype\tools\perktest_gen.py - do not edit by hand =====
// source: lupa (game Lua files); perks 215, ammo mods 10, field upgrades 18
bwpt_gen_perks_0()
{
    level.bwpt_aug_p[int("0")] = "1,m,f,4,4,Brow Shot;" + "2,M,b,b,25,Clean Kill;" + "3,m,f,1,10,Scalp Bounty;" + "4,M,f,4,6,Trophy Wall;" + "5,m,b,b,20,Steady Eye;" + "6,M,f,10,1,Chain Bounty;" + "7,m,f,3,5,Quick Scope;" + "8,M,f,4,8,Bounty Board;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[int("0")] = "headhunter";
    level.bwpt_aug_p[1] = "1,m,f,3,5,Light Grip;" + "2,M,b,b,25,Dead Still;" + "3,m,f,4,4,Calm Breath;" + "4,M,f,2,30,Bracing;" + "5,m,f,4,5,Sure Aim;" + "6,M,f,4,8,Hold Fast;" + "7,m,f,6,2,Quick Sights;" + "8,M,f,4,6,Iron Will;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[1] = "steady_hands";
    level.bwpt_aug_p[2] = "1,m,f,5,3,Deep Breath;" + "2,M,f,12,1,Third Wind;" + "3,m,f,3,5,Fresh Legs;" + "4,M,f,4,8,Adrenaline;" + "5,m,f,2,25,Iron Lungs;" + "6,M,f,11,1,Rally;" + "7,m,f,4,4,Gasp Strike;" + "8,M,f,10,1,Rebound;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[2] = "second_wind";
    level.bwpt_aug_p[3] = "1,m,f,1,10,Loose Change;" + "2,M,b,b,25,Interest;" + "3,m,f,8,50,Coin Purse;" + "4,M,f,4,6,Big Spender;" + "5,m,f,6,2,Tip Jar;" + "6,M,f,10,1,Jackpot;" + "7,m,f,2,20,Penny Saved;" + "8,M,f,12,1,Rainy Day Fund;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[3] = "fat_wallet";
    level.bwpt_aug_p[4] = "1,m,f,2,20,Cast Iron;" + "2,M,f,2,40,Wrought Iron;" + "3,m,f,2,25,Rivets;" + "4,M,f,4,8,Anvil;" + "5,m,f,5,3,Forge Heat;" + "6,M,f,2,30,Iron Curtain;" + "7,m,f,4,4,Steel Fist;" + "8,M,f,11,1,Last Plate;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[4] = "iron_skin";
    level.bwpt_aug_p[5] = "1,m,f,4,5,Static Charge;" + "2,M,f,10,1,Big Bang;" + "3,m,f,1,10,Pad Hopper;" + "4,M,f,11,1,Phase Guard;" + "5,m,f,3,5,Quick Link;" + "6,M,f,4,6,Flux Capacity;" + "7,m,f,5,3,Spark Gap;" + "8,M,f,4,7,Feedback Loop;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[5] = "teleport_shock";
    level.bwpt_aug_p[6] = "1,m,f,1,10,Dog Tags;" + "2,M,f,4,6,Pack Breaker;" + "3,m,f,8,50,Leash;" + "4,M,f,10,1,Fire Collar;" + "5,m,f,2,20,Muzzle;" + "6,M,f,2,30,Kennel Master;" + "7,m,f,6,2,Bone Toss;" + "8,M,f,12,1,Alpha Kill;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[6] = "hound_hunter";
    level.bwpt_aug_p[7] = "1,m,f,2,20,Grounded;" + "2,M,f,10,1,Live Rail;" + "3,m,f,1,10,Trap Toll;" + "4,M,f,11,1,Rubber Boots;" + "5,m,f,8,50,Fuse Box;" + "6,M,b,b,25,Overcharge Trap;" + "7,m,f,4,4,Lever Arm;" + "8,M,f,2,30,Insulated;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[7] = "trap_master";
    level.bwpt_aug_p[8] = "1,m,f,5,3,Bootstrap;" + "2,M,f,9,10,Full Reboot;" + "3,m,f,1,10,Data Packet;" + "4,M,f,11,1,Firewall;" + "5,m,f,2,25,Cache;" + "6,M,f,4,10,Overclock;" + "7,m,f,3,5,Patch Cable;" + "8,M,f,12,1,Backup Drive;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[8] = "mainframe_surge";
    level.bwpt_aug_p[9] = "1,m,f,6,2,Spare Tube;" + "2,M,b,b,25,Arc Chain;" + "3,m,f,1,10,Tesla Toll;" + "4,M,f,4,6,Fast Coil;" + "5,m,f,4,5,Live Bulb;" + "6,M,f,10,1,Storm Cell;" + "7,m,f,2,20,Ground Wire;" + "8,M,f,9,10,Recharge;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[9] = "wunder_charge";
    level.bwpt_aug_p[10] = "1,m,f,4,5,Center Stage;" + "2,M,f,4,6,Standing Ovation;" + "3,m,f,1,10,Applause;" + "4,M,f,10,1,Limelight;" + "5,m,b,b,20,Opening Night;" + "6,M,f,11,1,Curtain Call;" + "7,m,f,2,20,Stage Fright;" + "8,M,f,4,8,Leading Role;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[10] = "spotlight";
    level.bwpt_aug_p[11] = "1,m,f,1,10,Reel Change;" + "2,M,b,b,25,Double Feature;" + "3,m,f,3,5,Film Splice;" + "4,M,f,11,1,Final Reel;" + "5,m,f,9,5,Popcorn;" + "6,M,f,10,1,Matinee;" + "7,m,f,2,20,Usher;" + "8,M,f,4,6,Box Office;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[11] = "projectionist";
    level.bwpt_aug_p[12] = "1,m,f,4,4,Heavy Boot;" + "2,M,f,2,30,Gas Mask;" + "3,m,f,1,10,Stomp Pay;" + "4,M,f,10,1,Floor Sweep;" + "5,m,f,4,4,Low Aim;" + "6,M,b,b,25,Ground Pound;" + "7,m,f,2,20,Kneepads;" + "8,M,f,4,6,Exterminator;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[12] = "crawler_crusher";
    level.bwpt_aug_p[13] = "1,m,f,2,25,Stage Dive;" + "2,M,f,10,1,Big Finale;" + "3,m,f,1,10,Hand Clap;" + "4,M,f,11,1,Bow Out;" + "5,m,f,2,20,Front Row;" + "6,M,f,12,1,Second Act;" + "7,m,f,5,3,Backstage;" + "8,M,f,4,6,Showstopper;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[13] = "encore";
    level.bwpt_aug_p[14] = "1,m,f,2,25,Snack Bar;" + "2,M,f,4,10,Second Half;" + "3,m,f,3,5,Lobby Coffee;" + "4,M,f,11,1,Fresh Reel;" + "5,m,f,5,3,Restroom Break;" + "6,M,f,4,7,Program Notes;" + "7,m,f,8,50,Ticket Booth;" + "8,M,f,2,40,House Lights;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[14] = "intermission";
    level.bwpt_aug_p[15] = "1,m,f,2,20,Tight Buckles;" + "2,M,f,2,30,Locked Ward;" + "3,m,f,2,25,Padded Sleeves;" + "4,M,f,2,40,Restraint;" + "5,m,f,4,4,Strap Kick;" + "6,M,f,11,1,Escape Artist;" + "7,m,f,1,10,Ward Round;" + "8,M,f,12,1,Calm Patient;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[15] = "straitjacket";
    level.bwpt_aug_p[16] = "1,m,f,4,4,Prod;" + "2,M,f,4,7,Long Shock;" + "3,m,f,1,10,High Setting;" + "4,M,f,10,1,Discharge;" + "5,m,f,4,6,Live Probe;" + "6,M,f,4,8,Kill Switch;" + "7,m,f,2,20,Rubber Grip;" + "8,M,f,2,30,Static Field;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[16] = "shock_collar";
    level.bwpt_aug_p[17] = "1,m,f,2,25,Soft Landing;" + "2,M,f,10,1,Shock Drop;" + "3,m,f,2,20,Cushion;" + "4,M,f,11,1,Bounce Back;" + "5,m,f,3,5,Feather Fall;" + "6,M,f,2,30,Rubber Room;" + "7,m,f,4,4,Wall Push;" + "8,M,f,2,40,Quiet Room;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[17] = "padded_cell";
    level.bwpt_aug_p[18] = "1,m,f,2,20,Bare Copper;" + "2,M,f,10,1,Short Fuse;" + "3,m,f,1,10,Hot Line;" + "4,M,f,4,6,Surge;" + "5,m,f,4,5,Spark Gap;" + "6,M,f,11,1,Grounding;" + "7,m,f,2,25,Fuse Wire;" + "8,M,f,4,7,Arc Flash;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[18] = "live_wire";
    level.bwpt_aug_p[19] = "1,m,f,3,5,Late Hours;" + "2,M,f,4,8,Graveyard Shift;" + "3,m,f,1,10,Overtime Pay;" + "4,M,f,2,30,Night Watch;" + "5,m,f,4,4,Flashlight;" + "6,M,f,10,1,Lights Out;" + "7,m,f,5,3,Coffee Break;" + "8,M,f,9,10,Head Nurse;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[19] = "night_shift";
    level.bwpt_aug_p[20] = "1,m,f,1,10,Exact Change;" + "2,M,b,b,25,Rush Hour Fare;" + "3,m,f,8,50,Transfer Slip;" + "4,M,f,4,6,Express Route;" + "5,m,f,3,5,Bus Pass;" + "6,M,f,12,1,Last Stop;" + "7,m,f,2,20,Seat Belt;" + "8,M,f,10,1,Night Route;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[20] = "bus_fare";
    level.bwpt_aug_p[21] = "1,m,f,3,5,Dust Trail;" + "2,M,f,2,30,Overpass;" + "3,m,f,1,10,Diner Tip;" + "4,M,f,10,1,Main Street;" + "5,m,f,3,7,Fresh Laces;" + "6,M,b,b,25,Hit and Run;" + "7,m,f,5,3,Gas Up;" + "8,M,f,12,1,Last Stop;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[21] = "road_runner";
    level.bwpt_aug_p[22] = "1,m,f,2,20,Hot Soles;" + "2,M,f,10,1,Fire Wake;" + "3,m,f,3,5,Ash Walker;" + "4,M,f,11,1,Heat Proof;" + "5,m,f,1,10,Cinder Pay;" + "6,M,f,4,10,Scorch Kick;" + "7,m,f,5,3,Cool Down;" + "8,M,f,4,6,Flash Point;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[22] = "lava_boots";
    level.bwpt_aug_p[23] = "1,m,f,4,5,Local Legend;" + "2,M,f,4,6,Sheriff Star;" + "3,m,f,1,10,Hometown Pay;" + "4,M,f,4,8,Last Stand Hero;" + "5,m,f,4,4,Steady Aim;" + "6,M,f,10,1,Town Crier;" + "7,m,f,4,10,Brass Knuckle;" + "8,M,b,b,25,Hero Moment;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[23] = "town_hero";
    level.bwpt_aug_p[24] = "1,m,f,1,10,Loose Change;" + "2,M,b,b,25,Big Score;" + "3,m,f,2,20,Vault Door;" + "4,M,f,2,30,Getaway;" + "5,m,f,8,50,Safe Cracker;" + "6,M,f,10,1,Heist Crew;" + "7,m,f,6,2,Fast Count;" + "8,M,f,12,1,Insurance;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[24] = "bank_job";
    level.bwpt_aug_p[25] = "1,m,f,2,20,Cell Bars;" + "2,M,f,11,1,Solitary;" + "3,m,f,2,25,Lockdown;" + "4,M,f,2,30,Riot Gear;" + "5,m,f,5,3,Yard Time;" + "6,M,f,2,40,Hard Time;" + "7,m,f,1,10,Contraband;" + "8,M,f,4,8,Shakedown;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[25] = "electric_cherry_cell";
    level.bwpt_aug_p[26] = "1,m,f,3,5,Ghost Step;" + "2,M,f,12,1,Second Life;" + "3,m,f,1,10,Spirit Purse;" + "4,M,f,10,1,Soul Shock;" + "5,m,f,5,3,Grave Breath;" + "6,M,f,11,1,Limbo;" + "7,m,f,6,2,Ether Mag;" + "8,M,f,4,6,Haunting;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[26] = "afterlife";
    level.bwpt_aug_p[27] = "1,m,f,4,4,Head Count;" + "2,M,f,4,6,Iron Gate;" + "3,m,f,1,10,Key Ring;" + "4,M,b,b,25,Master Key;" + "5,m,b,b,20,Watchtower;" + "6,M,f,10,1,Final Lock;" + "7,m,f,6,2,Spare Key;" + "8,M,f,4,8,Warden Order;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[27] = "warden_key";
    level.bwpt_aug_p[28] = "1,m,f,6,2,Drum Feed;" + "2,M,b,b,25,Spray Down;" + "3,m,f,1,10,Chicago Pay;" + "4,M,f,4,6,Mob Boss;" + "5,m,f,4,5,Oiled Bolt;" + "6,M,f,10,1,Rat-a-Tat;" + "7,m,f,2,20,Fedora;" + "8,M,f,4,8,Last Drum;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[28] = "tommy_gun";
    level.bwpt_aug_p[29] = "1,m,f,4,4,Sharp Edge;" + "2,M,f,4,10,Long Stun;" + "3,m,f,1,10,Prison Shiv;" + "4,M,f,4,7,Quick Jab;" + "5,m,f,3,5,Back Pocket;" + "6,M,f,9,10,Shank Spree;" + "7,m,f,2,20,Taped Grip;" + "8,M,f,10,1,Shiv Storm;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[29] = "shank";
    level.bwpt_aug_p[30] = "1,m,f,2,20,Soft Landing;" + "2,M,f,10,1,Ground Pound;" + "3,m,f,3,5,Free Fall;" + "4,M,f,2,30,Updraft;" + "5,m,f,2,25,Ledge Grip;" + "6,M,b,b,25,Skydive;" + "7,m,f,5,3,Wind Shear;" + "8,M,f,4,8,Long Drop;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[30] = "vertigo";
    level.bwpt_aug_p[31] = "1,m,f,4,5,Top Floor;" + "2,M,f,4,6,Skyline;" + "3,m,f,4,4,Window Seat;" + "4,M,f,4,8,Corner Office;" + "5,m,f,2,20,Steel Beam;" + "6,M,b,b,25,Express Lift;" + "7,m,b,b,20,Glass Wall;" + "8,M,f,10,1,Roof Access;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[31] = "high_rise";
    level.bwpt_aug_p[32] = "1,m,f,5,3,Smooth Jazz;" + "2,M,f,11,1,Hold Music;" + "3,m,f,1,10,Box Tune;" + "4,M,f,9,10,Muzak Heal;" + "5,m,f,2,25,Easy Listening;" + "6,M,f,2,40,Ding Ding;" + "7,m,f,2,20,Lounge Chair;" + "8,M,f,2,30,Encore Floor;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[32] = "lift_music";
    level.bwpt_aug_p[33] = "1,m,f,3,5,Grip Tape;" + "2,M,f,4,10,Summit;" + "3,m,f,2,20,Handhold;" + "4,M,f,2,30,Rope Swing;" + "5,m,f,5,3,Chalk Bag;" + "6,M,b,b,25,Peak Shot;" + "7,m,f,2,25,Carabiner;" + "8,M,f,12,1,Hard Fall;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[33] = "climber";
    level.bwpt_aug_p[34] = "1,m,f,1,10,Doorman;" + "2,M,b,b,25,Top Tier;" + "3,m,f,5,3,Room Service;" + "4,M,f,2,30,Valet;" + "5,m,f,8,50,Minibar;" + "6,M,f,9,10,Rooftop Pool;" + "7,m,f,2,20,Silk Robe;" + "8,M,f,4,6,Gold Key;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[34] = "penthouse";
    level.bwpt_aug_p[35] = "1,m,f,3,5,Deck Hand;" + "2,M,f,10,1,Rogue Wave;" + "3,m,f,5,3,Rum Ration;" + "4,M,f,2,30,Rolling Deck;" + "5,m,f,2,20,Sea Salt;" + "6,M,f,4,6,Crows Nest;" + "7,m,f,4,4,Keel Haul;" + "8,M,f,12,1,Man Overboard;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[35] = "sea_legs";
    level.bwpt_aug_p[36] = "1,m,f,2,20,Frost Vein;" + "2,M,f,11,1,Glacier;" + "3,m,f,3,5,Cold Snap;" + "4,M,f,10,1,Blizzard;" + "5,m,f,2,25,Numb;" + "6,M,f,2,40,Permafrost;" + "7,m,f,5,3,Thaw;" + "8,M,f,2,30,Hoarfrost;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[36] = "ice_blood";
    level.bwpt_aug_p[37] = "1,m,f,4,4,Barbed Tip;" + "2,M,f,4,6,Big Catch;" + "3,m,f,1,10,Whaler Pay;" + "4,M,b,b,25,Reel In;" + "5,m,b,b,20,Tide Mark;" + "6,M,f,10,1,Spear Line;" + "7,m,f,6,2,Rope Coil;" + "8,M,f,4,8,Deep Water;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[37] = "harpoon";
    level.bwpt_aug_p[38] = "1,m,f,8,50,Salvage Crate;" + "2,M,f,11,1,Life Raft;" + "3,m,f,9,5,Bilge Water;" + "4,M,f,9,10,Flotsam;" + "5,m,f,2,25,Lifebuoy;" + "6,M,f,10,1,Storm Surge;" + "7,m,f,2,20,Barnacle;" + "8,M,f,12,1,Mayday;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[38] = "shipwreck";
    level.bwpt_aug_p[39] = "1,m,f,6,2,Lamp Oil;" + "2,M,f,10,1,Fog Horn;" + "3,m,f,5,3,Lighthouse;" + "4,M,f,11,1,Guiding Light;" + "5,m,f,2,25,Keeper Coat;" + "6,M,f,12,1,Rescue Flare;" + "7,m,f,1,10,Signal Fire;" + "8,M,f,4,6,Lens Glare;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[39] = "beacon";
    level.bwpt_aug_p[40] = "1,m,f,1,10,Lucky Coin;" + "2,M,b,b,25,Jackpot;" + "3,m,f,2,20,Four Leaf;" + "4,M,f,12,1,Snake Eyes;" + "5,m,f,3,5,Rabbit Foot;" + "6,M,f,4,6,All In;" + "7,m,f,2,25,Horseshoe;" + "8,M,f,10,1,Wild Card;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[40] = "wildcard_luck";
    level.bwpt_aug_p[41] = "1,m,f,2,20,Thick Skin;" + "2,M,f,11,1,Rawhide;" + "3,m,f,2,25,Leather Back;" + "4,M,f,2,40,Scar Tissue;" + "5,m,f,5,3,Callus;" + "6,M,f,2,30,Bulwark Hide;" + "7,m,f,4,4,Tanned;" + "8,M,f,12,1,Hard Shell;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[41] = "tough_hide";
    level.bwpt_aug_p[42] = "1,m,f,3,5,Light Step;" + "2,M,f,2,30,Side Step;" + "3,m,f,6,2,Toe Tap;" + "4,M,b,b,25,Fast Break;" + "5,m,f,5,3,Spring Heel;" + "6,M,f,11,1,Blur;" + "7,m,f,2,20,Tiptoe;" + "8,M,f,10,1,Slide Tackle;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[42] = "quick_feet";
    level.bwpt_aug_p[43] = "1,m,f,4,5,Heavy Hand;" + "2,M,f,4,6,Knockout;" + "3,m,f,4,4,Iron Fist;" + "4,M,b,b,25,Haymaker;" + "5,m,b,b,20,Clean Hit;" + "6,M,f,4,8,Brawler;" + "7,m,f,4,4,Glass Jaw;" + "8,M,f,10,1,Shockwave;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[43] = "hard_hitter";
    level.bwpt_aug_p[44] = "1,m,f,6,2,Seconds;" + "2,M,f,9,10,Full Plate;" + "3,m,f,5,3,Gravy Bowl;" + "4,M,f,11,1,Big Appetite;" + "5,m,f,2,25,Hearty;" + "6,M,f,12,1,Doggy Bag;" + "7,m,f,1,10,Tip Jar Pay;" + "8,M,f,2,40,Dessert;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[44] = "second_helping";
    level.bwpt_aug_p[45] = "1,m,f,3,5,Bog Stride;" + "2,M,f,10,1,Swamp Stomp;" + "3,m,f,5,3,Peat Moss;" + "4,M,f,2,30,Murk;" + "5,m,f,2,20,Wading Pole;" + "6,M,f,4,6,Gator Jaw;" + "7,m,f,2,25,Reed Cover;" + "8,M,f,4,8,Sinkhole;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[45] = "mud_boots";
    level.bwpt_aug_p[46] = "1,m,f,9,5,Bloodsucker;" + "2,M,f,9,10,Feeding;" + "3,m,f,5,3,Swamp Tonic;" + "4,M,f,11,1,Clot;" + "5,m,f,2,25,Thick Blood;" + "6,M,b,b,25,Latch On;" + "7,m,f,2,20,Slime Coat;" + "8,M,f,4,8,Drain;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[46] = "leech";
    level.bwpt_aug_p[47] = "1,m,f,4,5,Hut Lamp;" + "2,M,f,4,6,Box Guard;" + "3,m,f,2,20,Thatch Roof;" + "4,M,f,11,1,Swamp Fort;" + "5,m,f,6,2,Lantern Oil;" + "6,M,b,b,25,Watchman;" + "7,m,f,2,25,Crate Lid;" + "8,M,f,10,1,Gate Keeper;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[47] = "hut_warden";
    level.bwpt_aug_p[48] = "1,m,f,1,10,Glow Bug;" + "2,M,b,b,25,Swarm Light;" + "3,m,f,3,5,Night Light;" + "4,M,f,2,30,Flicker;" + "5,m,f,8,50,Lantern Jar;" + "6,M,f,10,1,Spark Swarm;" + "7,m,f,5,3,Dim Glow;" + "8,M,f,4,6,Will o Wisp;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[48] = "firefly";
    level.bwpt_aug_p[49] = "1,m,f,2,20,Leash;" + "2,M,f,4,6,Alpha Call;" + "3,m,f,1,10,Bone Treat;" + "4,M,f,2,40,Choke Chain;" + "5,m,f,3,5,Dog Whistle;" + "6,M,f,10,1,Pack Breaker;" + "7,m,f,2,25,Muzzle;" + "8,M,f,2,30,Kennel Lock;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[49] = "hound_tamer";
    level.bwpt_aug_p[50] = "1,m,f,3,5,Moon Hop;" + "2,M,f,10,1,Crater Drop;" + "3,m,f,2,20,Float;" + "4,M,f,2,30,Zero G;" + "5,m,f,2,25,Space Suit;" + "6,M,b,b,25,Orbit Shot;" + "7,m,f,5,3,Tether;" + "8,M,f,4,8,Gravity Well;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[50] = "low_gravity";
    level.bwpt_aug_p[51] = "1,m,f,4,5,Ignition;" + "2,M,f,4,6,Liftoff;" + "3,m,f,3,5,Thruster;" + "4,M,b,b,25,Booster;" + "5,m,f,6,2,Fuel Line;" + "6,M,f,4,8,Max Q;" + "7,m,f,2,20,Heat Tile;" + "8,M,f,10,1,Stage Sep;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[51] = "launch_ready";
    level.bwpt_aug_p[52] = "1,m,f,1,10,Banana Bunch;" + "2,M,f,10,1,Monkey Bomb;" + "3,m,f,3,5,Cymbal Crash;" + "4,M,f,2,40,Primate Grip;" + "5,m,f,8,50,Barrel Roll;" + "6,M,f,4,6,Big Ape;" + "7,m,f,4,4,Tail Swing;" + "8,M,f,2,30,Peel Slip;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[52] = "monkey_business";
    level.bwpt_aug_p[53] = "1,m,f,2,20,Static Field;" + "2,M,f,10,1,Solar Flare;" + "3,m,f,1,10,Ion Charge;" + "4,M,f,4,7,Ray Burst;" + "5,m,f,5,3,Photon;" + "6,M,f,11,1,Supernova;" + "7,m,f,4,5,Arc Light;" + "8,M,f,2,30,Pulsar;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[53] = "cosmic_ray";
    level.bwpt_aug_p[54] = "1,m,f,6,2,T Minus;" + "2,M,f,10,1,Final Count;" + "3,m,f,5,3,Pad Clear;" + "4,M,f,12,1,Abort Switch;" + "5,m,f,2,25,Flight Suit;" + "6,M,f,11,1,Hold Point;" + "7,m,f,1,10,Bonus Burn;" + "8,M,f,4,6,Go For Launch;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[54] = "countdown";
    level.bwpt_aug_p[55] = "1,m,f,5,3,Prayer Wheel;" + "2,M,f,11,1,Inner Calm;" + "3,m,f,2,20,Incense;" + "4,M,f,9,10,Mantra;" + "5,m,f,2,25,Temple Robe;" + "6,M,f,2,40,Stillness;" + "7,m,f,1,10,Offering;" + "8,M,f,2,30,Lotus Guard;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[55] = "monk_spirit";
    level.bwpt_aug_p[56] = "1,m,f,3,5,Rope Bridge;" + "2,M,f,2,30,Waterfall;" + "3,m,f,2,20,Stone Step;" + "4,M,f,10,1,Trail Blazer;" + "5,m,f,5,3,Moss Grip;" + "6,M,b,b,25,Cliff Edge;" + "7,m,f,4,4,Bamboo Pole;" + "8,M,f,12,1,Last Ledge;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[56] = "sure_footed";
    level.bwpt_aug_p[57] = "1,m,f,4,4,Stake Point;" + "2,M,f,10,1,Pressure Plate;" + "3,m,f,1,10,Pit Trap;" + "4,M,f,4,7,Tripwire;" + "5,m,f,4,5,Stone Dart;" + "6,M,f,4,6,Bear Trap;" + "7,m,f,2,20,Vine Wrap;" + "8,M,f,9,10,Hidden Pit;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[57] = "spike_trap";
    level.bwpt_aug_p[58] = "1,m,f,2,20,Fire Hide;" + "2,M,f,11,1,Flame Wall;" + "3,m,f,2,25,Char Coat;" + "4,M,f,10,1,Burn Back;" + "5,m,f,5,3,Soot Skin;" + "6,M,f,4,8,Inferno;" + "7,m,f,4,5,Ember Glow;" + "8,M,f,2,30,Ash Cloud;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[58] = "napalm_skin";
    level.bwpt_aug_p[59] = "1,m,f,1,10,Gold Leaf;" + "2,M,f,4,6,Golden Idol;" + "3,m,f,8,50,Temple Toll;" + "4,M,b,b,25,Tribute;" + "5,m,f,3,5,Gilded Step;" + "6,M,f,10,1,Shrine Blast;" + "7,m,f,5,3,Gold Dust;" + "8,M,f,9,10,Offering Bowl;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[59] = "shrine_gold";
}

bwpt_gen_perks_1()
{
    level.bwpt_aug_p[60] = "1,m,f,3,5,Light Lungs;" + "2,M,f,10,1,Crater Slam;" + "3,m,f,2,20,Pressure Seal;" + "4,M,f,2,30,Drift;" + "5,m,f,2,25,Air Tank;" + "6,M,b,b,25,High Arc;" + "7,m,f,5,3,Oxygen Boost;" + "8,M,f,12,1,Vacuum;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[60] = "thin_air";
    level.bwpt_aug_p[61] = "1,m,f,1,10,Bypass Code;" + "2,M,b,b,25,Jackpot Hack;" + "3,m,f,8,50,Pocket Device;" + "4,M,f,4,6,System Override;" + "5,m,f,6,2,Spare Battery;" + "6,M,f,10,1,Root Access;" + "7,m,f,2,20,Firewall;" + "8,M,f,12,1,Hard Reset;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[61] = "hacker_kit";
    level.bwpt_aug_p[62] = "1,m,f,2,25,Pressure Seal;" + "2,M,f,10,1,Decompression;" + "3,m,f,6,2,Refill Valve;" + "4,M,f,11,1,Bulkhead;" + "5,m,f,5,3,Life Support;" + "6,M,f,2,40,Cycle Doors;" + "7,m,f,8,50,Spare Canister;" + "8,M,f,12,1,Emergency Air;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[62] = "airlock";
    level.bwpt_aug_p[63] = "1,m,f,3,5,Long Stride;" + "2,M,f,2,30,Lunar Leap;" + "3,m,f,2,20,Soft Landing;" + "4,M,f,10,1,Gravity Kick;" + "5,m,f,4,4,Moon Boots;" + "6,M,f,4,6,Star Gazer;" + "7,m,f,5,3,Light Steps;" + "8,M,f,4,8,Orbit Run;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[63] = "moon_walker";
    level.bwpt_aug_p[64] = "1,m,f,4,5,Shadow Round;" + "2,M,b,b,25,Eclipse;" + "3,m,f,4,4,Far Side;" + "4,M,f,4,8,Lunar Fury;" + "5,m,b,b,20,Night Sight;" + "6,M,f,4,6,Black Sky;" + "7,m,f,2,20,Cold Light;" + "8,M,f,10,1,Total Dark;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[64] = "dark_side";
    level.bwpt_aug_p[65] = "1,m,f,2,20,Wool Lining;" + "2,M,f,2,30,Mud Caked;" + "3,m,f,5,3,Field Dressing;" + "4,M,f,11,1,Over The Top;" + "5,m,f,2,25,Brass Buttons;" + "6,M,f,2,40,Trench Line;" + "7,m,f,9,5,Gas Mask;" + "8,M,f,4,8,Dug In;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[65] = "trench_coat";
    level.bwpt_aug_p[66] = "1,m,f,3,5,Duckboards;" + "2,M,f,2,30,Runner Corps;" + "3,m,f,8,50,Light Pack;" + "4,M,f,10,1,Dispatch;" + "5,m,f,5,3,Clean Boots;" + "6,M,f,12,1,Messenger;" + "7,m,f,4,4,Hobnails;" + "8,M,f,4,8,No Man's Land;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[66] = "mud_runner";
    level.bwpt_aug_p[67] = "1,m,f,4,4,Holy Sight;" + "2,M,b,b,25,Templar Aim;" + "3,m,f,1,10,Tithe;" + "4,M,f,4,6,Relic Hunter;" + "5,m,f,2,20,Chainmail;" + "6,M,f,4,8,Crusade;" + "7,m,f,2,25,Steel Faith;" + "8,M,f,12,1,Last Rite;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[67] = "crusader";
    level.bwpt_aug_p[68] = "1,m,f,8,50,Trowel;" + "2,M,b,b,25,Buried Hoard;" + "3,m,f,1,10,Find Fee;" + "4,M,f,10,1,Excavation;" + "5,m,f,4,4,Shovel Edge;" + "6,M,f,4,6,Lost Tomb;" + "7,m,f,6,2,Sifting Pan;" + "8,M,f,9,10,Old Bones;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[68] = "dig_site";
    level.bwpt_aug_p[69] = "1,m,f,2,20,Earplugs;" + "2,M,f,10,1,Shell Burst;" + "3,m,f,2,25,Blast Wall;" + "4,M,f,11,1,Steel Helmet;" + "5,m,f,5,3,Sandbags;" + "6,M,b,b,25,Barrage;" + "7,m,f,6,2,Ammo Crate;" + "8,M,f,12,1,Survivor;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[69] = "shellshock";
    level.bwpt_aug_p[70] = "1,m,f,2,20,Nailed Boards;" + "2,M,f,2,40,Hold The Line;" + "3,m,f,4,4,Hammer Swing;" + "4,M,f,11,1,Window Watch;" + "5,m,f,1,10,Repair Pay;" + "6,M,f,10,1,Plank Spike;" + "7,m,f,2,25,Thick Walls;" + "8,M,f,12,1,Last Board;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[70] = "barricade";
    level.bwpt_aug_p[71] = "1,m,f,4,5,Fresh Blood;" + "2,M,b,b,25,Night One;" + "3,m,f,3,5,Fear Rush;" + "4,M,f,4,8,Survive Dawn;" + "5,m,b,b,20,First Kill;" + "6,M,f,4,6,Moonless;" + "7,m,f,4,4,Steady Grip;" + "8,M,f,10,1,Old Rifle;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[71] = "first_night";
    level.bwpt_aug_p[72] = "1,m,f,1,10,Hidden Stash;" + "2,M,f,2,30,Rat Run;" + "3,m,f,8,50,Scrounger;" + "4,M,f,4,8,Tunnel Rat;" + "5,m,f,9,5,Canned Food;" + "6,M,f,11,1,Burrow;" + "7,m,f,6,2,Hoarder;" + "8,M,b,b,25,Gnawing;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[72] = "bunker_rat";
    level.bwpt_aug_p[73] = "1,m,f,6,2,Final Clip;" + "2,M,b,b,25,Chamber Check;" + "3,m,f,8,50,Spent Brass;" + "4,M,f,4,8,Last Stand;" + "5,m,f,4,4,Steady Hold;" + "6,M,f,9,10,Bayonet;" + "7,m,b,b,20,Iron Sights;" + "8,M,f,12,1,Dead Man's Shot;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[73] = "last_round";
    level.bwpt_aug_p[74] = "1,m,f,5,3,First Light;" + "2,M,f,10,1,Sunrise;" + "3,m,f,1,10,Morning Pay;" + "4,M,f,2,40,New Day;" + "5,m,f,2,25,Warm Coffee;" + "6,M,f,11,1,Daybreak;" + "7,m,f,3,5,Rooster Call;" + "8,M,f,4,6,Bright Rounds;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[74] = "dawn";
    level.bwpt_aug_p[75] = "1,m,f,2,20,Smoke Screen;" + "2,M,f,2,30,Vanishing Act;" + "3,m,f,3,5,Sleight;" + "4,M,f,11,1,Mirror Maze;" + "5,m,f,1,10,Card Trick;" + "6,M,f,2,40,False Bottom;" + "7,m,f,8,50,Stage Magic;" + "8,M,f,12,1,Grand Illusion;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[75] = "smoke_and_mirrors";
    level.bwpt_aug_p[76] = "1,m,f,1,10,Tip Jar;" + "2,M,b,b,25,Night Owl;" + "3,m,f,3,5,Meter Running;" + "4,M,f,2,30,Fare Dodger;" + "5,m,f,8,50,Late Shift;" + "6,M,f,4,6,Last Tram;" + "7,m,f,5,3,Neon Glow;" + "8,M,f,10,1,Cash Only;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[76] = "night_fare";
    level.bwpt_aug_p[77] = "1,m,f,4,4,Brass Knuckles;" + "2,M,f,4,6,Ambush;" + "3,m,f,4,5,Switchblade;" + "4,M,f,11,1,Dark Corner;" + "5,m,f,1,10,Pickpocket;" + "6,M,f,4,8,Gutter Fight;" + "7,m,f,3,5,Alley Cat;" + "8,M,f,4,7,Shiv Stun;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[77] = "back_alley";
    level.bwpt_aug_p[78] = "1,m,f,1,10,Protection Fee;" + "2,M,b,b,25,Big Score;" + "3,m,f,8,50,Cut Of The Take;" + "4,M,f,4,6,The Boss;" + "5,m,f,6,2,Drum Magazine;" + "6,M,f,12,1,Made Man;" + "7,m,f,2,20,Pinstripe;" + "8,M,f,10,1,Hit Job;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[78] = "racketeer";
    level.bwpt_aug_p[79] = "1,m,f,3,5,Fast Shoes;" + "2,M,f,2,30,Rooftop Dash;" + "3,m,f,5,3,Getaway;" + "4,M,f,4,8,Chase Scene;" + "5,m,f,1,10,Delivery Boy;" + "6,M,f,11,1,Shortcut;" + "7,m,f,8,50,Sidewalk;" + "8,M,f,10,1,Wrong Turn;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[79] = "street_runner";
    level.bwpt_aug_p[80] = "1,m,f,2,20,Hardened Scale;" + "2,M,f,10,1,Dragon Breath;" + "3,m,f,2,25,Ember Skin;" + "4,M,f,11,1,Wyrm Guard;" + "5,m,f,5,3,Ash Hide;" + "6,M,f,4,6,Hoard Keeper;" + "7,m,f,9,5,Smoke Lung;" + "8,M,f,12,1,Old Flame;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[80] = "dragon_scale";
    level.bwpt_aug_p[81] = "1,m,f,2,20,Tower Watch;" + "2,M,f,2,40,Gatehouse;" + "3,m,f,4,4,Pike Drill;" + "4,M,f,11,1,Shield Wall;" + "5,m,f,1,10,Sentry Pay;" + "6,M,f,2,30,Iron Gate;" + "7,m,f,2,25,Castle Ale;" + "8,M,f,4,8,Keep Defender;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[81] = "castle_guard";
    level.bwpt_aug_p[82] = "1,m,f,4,4,Fletcher;" + "2,M,b,b,25,Storm Arrow;" + "3,m,f,6,2,Quiver;" + "4,M,f,4,6,Rune Tip;" + "5,m,b,b,20,Steady Draw;" + "6,M,f,10,1,Volley;" + "7,m,f,4,5,Bowstring;" + "8,M,f,4,8,Wolf Arrow;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[82] = "bow_hand";
    level.bwpt_aug_p[83] = "1,m,f,3,5,Stone Steps;" + "2,M,f,10,1,Drop Strike;" + "3,m,f,2,20,Battlement;" + "4,M,f,2,30,Wall Walk;" + "5,m,f,4,4,Murder Hole;" + "6,M,b,b,25,High Ground;" + "7,m,f,2,25,Mortar Joint;" + "8,M,f,12,1,Ledge Grab;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[83] = "rampart";
    level.bwpt_aug_p[84] = "1,m,f,1,10,Gate Toll;" + "2,M,b,b,25,Oath Sworn;" + "3,m,f,8,50,Silver Coin;" + "4,M,f,4,6,Royal Bounty;" + "5,m,f,4,4,Sword Arm;" + "6,M,f,9,10,Squire's Due;" + "7,m,f,2,20,Plate Mail;" + "8,M,f,10,1,Banner Charge;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[84] = "knights_toll";
    level.bwpt_aug_p[85] = "1,m,f,2,20,Thick Bark;" + "2,M,f,2,30,Vine Snare;" + "3,m,f,5,3,Leaf Cover;" + "4,M,f,11,1,Overgrowth;" + "5,m,f,2,25,Root Armor;" + "6,M,f,2,40,Canopy;" + "7,m,f,3,5,Mud Paint;" + "8,M,f,9,10,Wild Growth;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[85] = "jungle_skin";
    level.bwpt_aug_p[86] = "1,m,f,9,5,Mushroom Snack;" + "2,M,f,10,1,Spore Cloud;" + "3,m,f,2,25,Fungal Fiber;" + "4,M,f,9,10,Rot Feast;" + "5,m,f,5,3,Puffball;" + "6,M,f,11,1,Mycelium;" + "7,m,f,8,50,Cap Picker;" + "8,M,f,4,6,Toxic Bloom;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[86] = "spore_eater";
    level.bwpt_aug_p[87] = "1,m,f,3,5,Wet Feet;" + "2,M,f,2,30,Wave Break;" + "3,m,f,5,3,Tide Pull;" + "4,M,f,10,1,Undertow;" + "5,m,f,8,50,Swim Fins;" + "6,M,f,11,1,Flood Gate;" + "7,m,f,2,20,Reed Hide;" + "8,M,f,4,8,Riptide;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[87] = "water_runner";
    level.bwpt_aug_p[88] = "1,m,f,4,5,High Voltage;" + "2,M,f,10,1,Arc Lamp;" + "3,m,f,2,20,Coil Spark;" + "4,M,f,4,7,Fly Trap;" + "5,m,f,1,10,Glow Bulb;" + "6,M,f,4,6,Overload;" + "7,m,f,2,25,Insulation;" + "8,M,f,11,1,Short Circuit;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[88] = "bug_zapper";
    level.bwpt_aug_p[89] = "1,m,f,2,25,Test Subject;" + "2,M,b,b,25,Experiment 115;" + "3,m,f,1,10,Grant Money;" + "4,M,f,4,8,Side Effects;" + "5,m,f,8,50,Petri Dish;" + "6,M,f,12,1,Control Group;" + "7,m,f,4,4,Lab Notes;" + "8,M,f,10,1,Mutation;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[89] = "lab_rat";
    level.bwpt_aug_p[90] = "1,m,f,2,20,Steel Plates;" + "2,M,f,11,1,Shrapnel Ward;" + "3,m,f,2,25,Padded Collar;" + "4,M,f,10,1,Blast Back;" + "5,m,f,5,3,Medic Kit;" + "6,M,f,2,40,Bunker Down;" + "7,m,f,8,50,Grenade Belt;" + "8,M,f,12,1,Hard Lesson;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[90] = "flak_vest";
    level.bwpt_aug_p[91] = "1,m,f,2,20,Fur Hood;" + "2,M,f,2,30,Frost Wall;" + "3,m,f,5,3,Hot Tea;" + "4,M,f,11,1,Snow Drift;" + "5,m,f,3,5,Felt Boots;" + "6,M,f,4,8,Deep Winter;" + "7,m,f,2,25,Thick Mittens;" + "8,M,f,10,1,Blizzard;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[91] = "winter_coat";
    level.bwpt_aug_p[92] = "1,m,f,4,4,Scope Glint;" + "2,M,b,b,25,One Shot;" + "3,m,f,1,10,Spotter Pay;" + "4,M,f,4,6,Dragon Hunter;" + "5,m,b,b,20,Still Breath;" + "6,M,f,4,8,Overwatch;" + "7,m,f,2,20,Camouflage;" + "8,M,f,11,1,Hide Site;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[92] = "sniper_nest";
    level.bwpt_aug_p[93] = "1,m,f,6,2,Ammo Belt;" + "2,M,f,10,1,Convoy;" + "3,m,f,8,50,Quartermaster;" + "4,M,f,2,40,Depot Guard;" + "5,m,f,9,5,Ration Pack;" + "6,M,b,b,25,Air Drop;" + "7,m,f,1,10,Requisition;" + "8,M,f,9,10,Field Kitchen;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[93] = "supply_line";
    level.bwpt_aug_p[94] = "1,m,f,4,5,Comrade Grit;" + "2,M,b,b,25,Hammer Blow;" + "3,m,f,2,20,Iron Will;" + "4,M,f,4,8,Mother Land;" + "5,m,f,4,4,Bayonet Charge;" + "6,M,f,4,6,Siege Breaker;" + "7,m,f,2,25,Great Coat;" + "8,M,f,12,1,No Retreat;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[94] = "red_army";
    level.bwpt_aug_p[95] = "1,m,f,3,5,Rift Step;" + "2,M,f,2,30,Portal Hop;" + "3,m,f,5,3,Far Shore;" + "4,M,f,11,1,Realm Shift;" + "5,m,f,8,50,Map Reader;" + "6,M,f,10,1,Wanderlust;" + "7,m,f,1,10,Traveller Pay;" + "8,M,f,4,8,Lost Path;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[95] = "world_walker";
    level.bwpt_aug_p[96] = "1,m,f,2,20,Void Hide;" + "2,M,f,2,30,Slip Through;" + "3,m,f,2,25,Phase Coat;" + "4,M,f,11,1,Shroud;" + "5,m,f,5,3,Echo Mend;" + "6,M,f,2,40,Tear Seal;" + "7,m,f,4,4,Rift Sense;" + "8,M,f,12,1,Unmade;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[96] = "rift_skin";
    level.bwpt_aug_p[97] = "1,m,f,4,5,Crystal Edge;" + "2,M,b,b,25,Resonance;" + "3,m,f,8,50,Shard Dust;" + "4,M,f,10,1,Prism Burst;" + "5,m,b,b,20,Bright Facet;" + "6,M,f,4,6,Apothicon Bane;" + "7,m,f,2,25,Glass Heart;" + "8,M,f,4,8,Fracture;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[97] = "shard_power";
    level.bwpt_aug_p[98] = "1,m,f,5,3,Keeper Blessing;" + "2,M,f,11,1,Guardian Spirit;" + "3,m,f,1,10,Offering;" + "4,M,f,2,40,Ancient Ward;" + "5,m,f,6,2,Spare Clip;" + "6,M,f,9,10,Old Kindness;" + "7,m,f,2,25,Robe Thread;" + "8,M,f,12,1,Second Gift;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[98] = "keepers_gift";
    level.bwpt_aug_p[99] = "1,m,f,4,4,Cold Palm;" + "2,M,f,4,7,Void Lash;" + "3,m,f,9,5,Null Grip;" + "4,M,f,4,6,Dark Hold;" + "5,m,f,4,8,Empty Hand;" + "6,M,f,10,1,Abyss Strike;" + "7,m,f,3,5,Hollow Step;" + "8,M,f,4,10,Grip Of Night;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[99] = "void_touch";
    level.bwpt_aug_p[100] = "1,m,f,2,20,Padded Armor;" + "2,M,f,10,1,Shockwave;" + "3,m,f,2,25,Bunker Plates;" + "4,M,f,11,1,Blast Shield;" + "5,m,f,5,3,Ear Plugs;" + "6,M,f,2,40,Recoil Plate;" + "7,m,f,3,5,Flak Lining;" + "8,M,b,b,25,Counterblast;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[100] = "blast_dampener";
    level.bwpt_aug_p[101] = "1,m,f,2,20,Eyes Behind;" + "2,M,f,2,40,Rear Shield;" + "3,m,f,5,3,Watchful;" + "4,M,f,4,10,Covering Fire;" + "5,m,f,2,25,Backpack Plate;" + "6,M,f,2,30,Retreat;" + "7,m,f,4,4,Over the Shoulder;" + "8,M,f,11,1,Last Man Out;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[101] = "rear_guard";
    level.bwpt_aug_p[102] = "1,m,f,2,25,Strong in the Force;" + "2,M,f,9,10,Force Heal;" + "3,m,f,5,3,Meditation;" + "4,M,f,11,1,Jedi Calm;" + "5,m,f,4,4,Jedi Focus;" + "6,M,f,12,1,Force Renewal;" + "7,m,f,2,20,Calm Mind;" + "8,M,f,2,30,One with the Force;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[102] = "midi_chlorian_tonic";
    level.bwpt_aug_p[103] = "1,m,f,4,5,Hatred;" + "2,M,f,10,1,Dark Surge;" + "3,m,f,4,4,Saber Fury;" + "4,M,f,4,8,Fury of the Sith;" + "5,m,f,3,5,Anger;" + "6,M,f,9,10,Sith Bloodlust;" + "7,m,b,b,20,Cruelty;" + "8,M,b,b,25,Saber Throw;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[103] = "sith_rage";
    level.bwpt_aug_p[104] = "1,m,f,4,4,Honed Edge;" + "2,M,f,10,1,Vibro Sweep;" + "3,m,f,4,5,Vibro Hum;" + "4,M,f,4,6,Headsman;" + "5,m,f,9,5,Keen Grip;" + "6,M,b,b,25,Vibro Frenzy;" + "7,m,f,3,5,Light Blade;" + "8,M,f,4,8,Cleave;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[104] = "vibro_edge";
    level.bwpt_aug_p[105] = "1,m,f,3,7,Lightspeed;" + "2,M,f,2,30,Jump to Hyperspace;" + "3,m,f,2,20,Slip Space;" + "4,M,f,4,8,Kessel Sprint;" + "5,m,f,1,10,Nav Computer;" + "6,M,f,10,1,Hyperspace Ram;" + "7,m,f,5,3,Coolant Shot;" + "8,M,f,11,1,Hyperdrive Jump;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[105] = "hyperdrive_cola";
    level.bwpt_aug_p[106] = "1,m,f,1,10,Lined Pockets;" + "2,M,f,12,1,Credit Line;" + "3,m,f,6,2,Spare Mags;" + "4,M,f,2,40,Hutt's Favor;" + "5,m,f,8,50,Coin Purse;" + "6,M,b,b,25,Sabacc Pot;" + "7,m,f,2,20,Padded Coat;" + "8,M,f,11,1,Smuggler's Vault;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[106] = "deep_pockets";
    level.bwpt_aug_p[107] = "1,m,f,6,2,Doggy Bag;" + "2,M,b,b,25,Bottomless Mug;" + "3,m,f,1,10,Cold Cuts;" + "4,M,f,9,10,Second Supper;" + "5,m,f,8,50,Pantry Raid;" + "6,M,f,4,8,Midnight Snack;" + "7,m,f,5,3,Fridge Raid;" + "8,M,f,10,1,Potluck;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[107] = "leftovers_lager";
    level.bwpt_aug_p[108] = "1,m,f,2,25,Ragged Breath;" + "2,M,f,11,1,Last Breath;" + "3,m,f,2,20,Grit;" + "4,M,f,4,8,Death Defiant;" + "5,m,f,5,3,Second Lung;" + "6,M,f,12,1,Hold Fast;" + "7,m,f,4,5,Iron Will;" + "8,M,f,10,1,Final Stand;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[108] = "last_gasp";
    level.bwpt_aug_p[109] = "1,m,f,4,5,Conduit;" + "2,M,f,4,7,Surge;" + "3,m,f,5,3,Power Tap;" + "4,M,f,10,1,Reactor Core;" + "5,m,f,6,2,Spare Battery;" + "6,M,f,11,1,Feedback Loop;" + "7,m,f,1,10,Power Grid;" + "8,M,f,4,6,Overdrive;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[109] = "power_synergy";
    level.bwpt_aug_p[110] = "1,m,f,4,4,Scent;" + "2,M,f,9,10,Feeding Frenzy;" + "3,m,f,1,10,Scavenger;" + "4,M,b,b,20,Predator;" + "5,m,f,8,50,Bone Picker;" + "6,M,f,10,1,Circling Vulture;" + "7,m,f,3,5,Blood Trail;" + "8,M,f,4,6,Gorge;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[110] = "carrion_sense";
    level.bwpt_aug_p[111] = "1,m,f,2,25,Thick Plating;" + "2,M,f,2,40,Fortress;" + "3,m,f,2,20,Brace;" + "4,M,f,2,30,Immovable;" + "5,m,b,b,20,Planted Feet;" + "6,M,f,11,1,Durasteel Wall;" + "7,m,f,4,4,Shield Bash;" + "8,M,f,4,8,Siege Line;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[111] = "bulwark";
    level.bwpt_aug_p[112] = "1,m,f,3,5,Second Helping;" + "2,M,f,10,1,Rolling Feast;" + "3,m,f,1,10,Gravy Boat;" + "4,M,f,11,1,Full Plate;" + "5,m,f,5,3,Warm Biscuit;" + "6,M,f,2,30,Drumstick Dash;" + "7,m,f,4,4,Butter Knife;" + "8,M,f,12,1,Last Slice;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[112] = "gravy_train";
    level.bwpt_aug_p[113] = "1,m,f,2,20,Thick Crust;" + "2,M,f,2,40,Second Serving;" + "3,m,f,2,25,Padded Belly;" + "4,M,f,11,1,Food Coma;" + "5,m,f,5,3,Gravy Lining;" + "6,M,f,2,30,Bread Wall;" + "7,m,f,9,5,Sage Rub;" + "8,M,f,12,1,Stuffed Bird;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[113] = "stuffing_stout";
    level.bwpt_aug_p[114] = "1,m,f,6,2,Drill;" + "2,M,f,4,10,Discipline;" + "3,m,f,2,20,Standing Orders;" + "4,M,f,2,40,Imperial Armor;" + "5,m,f,3,5,Parade Step;" + "6,M,b,b,25,Imperial Barrage;" + "7,m,f,4,4,Inspection;" + "8,M,f,4,8,Officer's Command;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[114] = "imperial_readiness";
    level.bwpt_aug_p[115] = "1,m,f,8,50,Scrap Eye;" + "2,M,f,2,30,Jawa Luck;" + "3,m,f,1,10,Tinkerer;" + "4,M,f,10,1,Junk Bomb;" + "5,m,f,6,2,Spare Parts;" + "6,M,b,b,25,Jawa Haul;" + "7,m,f,2,20,Scrap Plating;" + "8,M,f,11,1,Scrap Golem;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[115] = "salvage_instinct";
    level.bwpt_aug_p[116] = "1,m,f,6,2,Pickpocket;" + "2,M,f,2,30,Scavenger's Luck;" + "3,m,f,8,50,Salvager;" + "4,M,f,9,10,Recycler;" + "5,m,f,1,10,Loot Sense;" + "6,M,f,10,1,Strip Down;" + "7,m,f,2,20,Patched Gear;" + "8,M,f,12,1,Full Sweep;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[116] = "scavenger_protocol";
    level.bwpt_aug_p[117] = "1,m,f,1,10,Bounty;" + "2,M,f,4,6,Dead or Alive;" + "3,m,f,4,6,Tracking Fob;" + "4,M,f,4,8,No Disintegrations;" + "5,m,f,4,4,Puck Chaser;" + "6,M,f,11,1,Mandalorian Creed;" + "7,m,f,3,5,Fast Collect;" + "8,M,b,b,25,Bounty Board;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[117] = "bounty_hunter";
    level.bwpt_aug_p[118] = "1,m,f,2,20,Spore Cloud;" + "2,M,f,10,1,Spore Storm;" + "3,m,f,5,3,Fungal Mend;" + "4,M,f,9,10,Infestation;" + "5,m,f,1,10,Mycelium;" + "6,M,f,4,7,Bloom Burst;" + "7,m,f,8,50,Rot Feeder;" + "8,M,f,2,30,Overgrowth;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[118] = "spore_burst";
    level.bwpt_aug_p[119] = "1,m,f,4,4,Focus;" + "2,M,f,2,30,Precognition;" + "3,m,f,4,5,Battle Sense;" + "4,M,f,2,40,Saber Deflect;" + "5,m,f,3,5,Jedi Footwork;" + "6,M,f,10,1,Saber Riposte;" + "7,m,f,2,20,Danger Sense;" + "8,M,b,b,25,Force Flow;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[119] = "jedi_reflex";
}

bwpt_gen_perks_2()
{
    level.bwpt_aug_p[120] = "1,m,f,1,10,Extra Dash;" + "2,M,f,4,6,Double Dip;" + "3,m,f,8,50,Family Recipe;" + "4,M,f,12,1,Chef's Pick;" + "5,m,f,4,5,Hot Drop;" + "6,M,f,10,1,Kitchen Sink;" + "7,m,f,2,25,Spoonful;" + "8,M,f,11,1,Last Batch;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[120] = "secret_sauce";
    level.bwpt_aug_p[121] = "1,m,f,4,6,Tart Chill;" + "2,M,f,10,1,Cold Snap;" + "3,m,f,2,20,Ice Bucket;" + "4,M,f,4,8,Jelly Mold;" + "5,m,f,1,10,Sauce Pot;" + "6,M,f,4,7,Deep Freeze;" + "7,m,f,3,5,Berry Bog;" + "8,M,f,4,6,Frozen Feast;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[121] = "cranberry_cooler";
    level.bwpt_aug_p[122] = "1,m,f,6,2,Quick Charge;" + "2,M,b,b,25,Supercharge;" + "3,m,f,4,5,Cool Cells;" + "4,M,f,10,1,Ion Burst;" + "5,m,f,4,4,Tibanna Boost;" + "6,M,f,4,6,Blaster Barrage;" + "7,m,f,3,5,Fresh Cell;" + "8,M,f,4,8,Overheat Rush;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[122] = "blaster_overcharge";
    level.bwpt_aug_p[123] = "1,m,f,2,25,Ration Pack;" + "2,M,f,9,10,Alliance Aid;" + "3,m,f,8,50,Supply Runner;" + "4,M,f,4,10,Rogue Squadron;" + "5,m,f,6,2,Spare Cells;" + "6,M,f,11,1,Rebel Airdrop;" + "7,m,f,1,10,Care Package;" + "8,M,f,10,1,Supply Barrage;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[123] = "rebel_supply_drop";
    level.bwpt_aug_p[124] = "1,m,f,4,4,Drone Spotter;" + "2,M,f,10,1,Drone Strike;" + "3,m,f,5,3,Drone Repair;" + "4,M,f,2,30,Guardian Wisp;" + "5,m,f,1,10,Droid Uplink;" + "6,M,f,4,7,Twin Wisps;" + "7,m,f,4,5,Spark Plug;" + "8,M,f,11,1,Wisp Shield;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[124] = "wisp_drone";
    level.bwpt_aug_p[125] = "1,m,f,4,4,Live Wire;" + "2,M,f,10,1,Thunderclap;" + "3,m,f,4,5,Spark;" + "4,M,f,4,7,Overload;" + "5,m,f,4,6,Charged Knuckles;" + "6,M,f,2,30,Static Field;" + "7,m,f,1,10,Jolt;" + "8,M,f,4,8,Storm Fist;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[125] = "shock_strike";
    level.bwpt_aug_p[126] = "1,m,f,4,5,Nutmeg Pinch;" + "2,M,f,4,7,Quick Brew;" + "3,m,f,1,10,Hot Cider;" + "4,M,f,10,1,Jack o Blast;" + "5,m,f,4,4,Cinnamon Stick;" + "6,M,f,4,6,Harvest Moon;" + "7,m,f,2,20,Pie Crust;" + "8,M,f,4,10,Great Gourd;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[126] = "pumpkin_spice_brew";
    level.bwpt_aug_p[127] = "1,m,f,4,6,Frost Rounds;" + "2,M,f,10,1,Cryo Blast;" + "3,m,f,4,5,Cold Snap;" + "4,M,f,4,7,Shatter;" + "5,m,f,2,20,Carbonite Coat;" + "6,M,f,4,6,Deep Freeze;" + "7,m,f,5,3,Ice Skin;" + "8,M,f,11,1,Cryo Cocoon;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[127] = "cryo_shock";
    level.bwpt_aug_p[128] = "1,m,f,4,6,Sticky Mesh;" + "2,M,f,2,30,Stasis Field;" + "3,m,f,1,10,Web Weaver;" + "4,M,f,2,40,Frozen Moment;" + "5,m,f,2,20,Tangle Line;" + "6,M,f,10,1,Carbonite Snare;" + "7,m,f,4,4,Slow Silk;" + "8,M,f,11,1,Time Lock;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[128] = "stasis_web";
    level.bwpt_aug_p[129] = "1,m,f,2,20,Reinforced Field;" + "2,M,f,2,30,Deflection Field;" + "3,m,f,1,10,Kinetic Absorb;" + "4,M,f,11,1,Last Barrier;" + "5,m,f,5,3,Field Mend;" + "6,M,f,10,1,Force Rebound;" + "7,m,f,2,25,Steady Field;" + "8,M,f,2,40,Barrier Burst;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[129] = "force_barrier";
    level.bwpt_aug_p[130] = "1,m,f,3,7,Slick Boots;" + "2,M,f,11,1,Charging Slide;" + "3,m,f,4,4,Momentum;" + "4,M,f,4,8,Rolling Thunder;" + "5,m,f,2,20,Knee Pads;" + "6,M,f,10,1,Bowling Strike;" + "7,m,f,6,2,Slide Reload;" + "8,M,f,4,7,Skid Mark;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[130] = "slide_charge";
    level.bwpt_aug_p[131] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[131] = "phd_slider";
    level.bwpt_aug_src[131] = "fallback";
    level.bwpt_aug_p[132] = "1,m,f,4,4,Razor Edge;" + "2,M,f,9,10,Spirit Slash;" + "3,m,f,4,5,Ghost Blade;" + "4,M,f,10,1,Ethereal Storm;" + "5,m,f,3,5,Phantom Grip;" + "6,M,f,4,6,Soul Reap;" + "7,m,f,2,20,Thin Veil;" + "8,M,f,4,7,Spectral Cleave;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[132] = "ethereal_razor";
    level.bwpt_aug_p[133] = "1,m,f,4,5,Crackle;" + "2,M,f,10,1,Unlimited Power;" + "3,m,f,5,3,Dark Energy;" + "4,M,f,4,7,Lightning Storm;" + "5,m,f,4,4,Arc Fingers;" + "6,M,f,4,6,Chain Shock;" + "7,m,f,2,20,Ozone;" + "8,M,f,4,8,Dark Rapture;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[133] = "sith_lightning";
    level.bwpt_aug_p[134] = "1,m,f,2,25,Emergency Stim;" + "2,M,f,4,8,Final Order;" + "3,m,f,2,20,Hold the Line;" + "4,M,f,12,1,Not Today;" + "5,m,f,6,2,Sidearm Drill;" + "6,M,f,11,1,Rally Point;" + "7,m,f,5,3,Stim Shot;" + "8,M,f,10,1,Last Volley;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[134] = "last_stand_protocol";
    level.bwpt_aug_p[135] = "1,m,f,4,5,Echo;" + "2,M,f,2,30,Phantom;" + "3,m,f,3,7,Mirror Step;" + "4,M,f,11,1,Clone Swap;" + "5,m,f,4,4,Shadow Twin;" + "6,M,f,12,1,Clone Rally;" + "7,m,f,2,20,Afterimage;" + "8,M,f,4,7,Mirror Strike;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[135] = "second_self";
    level.bwpt_aug_p[136] = "1,m,f,1,10,Lucky Pull;" + "2,M,f,12,1,Long End;" + "3,m,f,8,50,Short End;" + "4,M,f,11,1,Make a Wish;" + "5,m,f,9,5,Fair Share;" + "6,M,f,2,40,Clean Break;" + "7,m,f,2,25,Fork Over;" + "8,M,f,4,6,Golden Bone;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[136] = "wishbone_tonic";
    level.bwpt_aug_p[137] = "1,m,f,2,20,Stubborn;" + "2,M,f,12,1,Dying Breath;" + "3,m,f,5,3,Wishful;" + "4,M,f,4,8,Vengeance;" + "5,m,f,2,25,Last Words;" + "6,M,f,10,1,Berserk Howl;" + "7,m,f,4,4,Clenched Teeth;" + "8,M,f,11,1,Undying Wish;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[137] = "dying_wish";
    level.bwpt_aug_p[138] = "1,m,f,4,5,Lucky Element;" + "2,M,f,4,7,Wild Element;" + "3,m,f,1,10,Spin;" + "4,M,f,10,1,Elemental Burst;" + "5,m,f,4,4,Hot Streak;" + "6,M,f,4,6,Triple Spin;" + "7,m,f,6,2,Second Spin;" + "8,M,f,11,1,House Element;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[138] = "element_roulette";
    level.bwpt_aug_p[139] = "1,m,f,4,4,Still Aim;" + "2,M,f,4,10,Stronghold;" + "3,m,f,2,20,Rock Steady;" + "4,M,f,2,40,Unbreakable;" + "5,m,f,2,25,Bedrock;" + "6,M,f,11,1,Granite Wall;" + "7,m,b,b,20,Patient Hunter;" + "8,M,f,10,1,Landslide;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[139] = "stone_cold";
    level.bwpt_aug_p[140] = "1,m,f,4,5,Hot Cells;" + "2,M,f,10,1,Overheat Burst;" + "3,m,f,2,20,Heat Sink;" + "4,M,f,4,7,Critical Mass;" + "5,m,f,6,2,Charge Bank;" + "6,M,f,4,8,Redline;" + "7,m,f,5,3,Coolant Line;" + "8,M,f,4,6,Power Spike;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[140] = "overcharge";
    level.bwpt_aug_p[141] = "1,m,f,3,7,Shadow;" + "2,M,f,11,1,Vanish;" + "3,m,f,4,6,Ambush;" + "4,M,f,4,7,Sneak Attack;" + "5,m,f,2,20,Dampened Steps;" + "6,M,f,2,30,Ghost Protocol;" + "7,m,f,1,10,Silent Kill;" + "8,M,f,4,6,Backstab;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[141] = "cloaking_device";
    level.bwpt_aug_p[142] = "1,m,f,2,20,Push Back;" + "2,M,f,10,1,Force Wave;" + "3,m,f,4,4,Telekinesis;" + "4,M,f,11,1,Repulse;" + "5,m,f,1,10,Shove;" + "6,M,f,4,6,Force Crush;" + "7,m,f,5,3,Open Palm;" + "8,M,f,4,7,Force Storm;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[142] = "force_push";
    level.bwpt_aug_p[143] = "1,m,f,2,20,Light Landing;" + "2,M,f,10,1,Force Slam;" + "3,m,f,4,4,Leap Strike;" + "4,M,f,2,30,Ataru;" + "5,m,f,4,4,High Ground;" + "6,M,f,11,1,Jedi Somersault;" + "7,m,f,3,5,Spring Step;" + "8,M,b,b,25,Aerial Strike;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[143] = "force_leap";
    level.bwpt_aug_p[144] = "1,m,f,2,20,Chill;" + "2,M,f,4,6,Cold Calculation;" + "3,m,f,4,4,Ice Veins;" + "4,M,f,10,1,Frostbite;" + "5,m,f,5,3,Steady Pulse;" + "6,M,f,11,1,Carbonite Calm;" + "7,m,f,3,5,Low Profile;" + "8,M,f,4,7,Ice Cold Kill;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[144] = "cold_blood";
    level.bwpt_aug_p[145] = "1,m,f,8,50,Recorder;" + "2,M,f,12,1,Flight Recorder;" + "3,m,f,5,3,Backup Memory;" + "4,M,f,4,6,Data Spike;" + "5,m,f,1,10,Encrypted Log;" + "6,M,f,11,1,Holocron Backup;" + "7,m,f,2,20,Hard Case;" + "8,M,f,2,30,Crash Proof;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[145] = "black_box";
    level.bwpt_aug_p[146] = "1,m,f,6,2,Extra Pouches;" + "2,M,b,b,25,Bandolier Burst;" + "3,m,f,1,10,Bandit's Take;" + "4,M,f,4,8,Outlaw;" + "5,m,f,3,5,Quick Pouch;" + "6,M,f,4,6,Highwayman;" + "7,m,f,4,5,Bullet Belt;" + "8,M,f,11,1,Stick Up;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[146] = "bandolier_bandit";
    level.bwpt_aug_p[147] = "1,m,f,4,5,Capacitor;" + "2,M,f,10,1,Chain Arc;" + "3,m,f,2,20,Grounding;" + "4,M,f,11,1,Static Shell;" + "5,m,f,4,4,Live Coil;" + "6,M,f,4,7,Storm Battery;" + "7,m,f,1,10,Spark Gap;" + "8,M,f,4,6,Ion Overload;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[147] = "arc_discharge";
    level.bwpt_aug_p[148] = "1,m,f,4,4,Focused Crystal;" + "2,M,b,b,25,Kyber Burst;" + "3,m,f,4,5,Steady Hands;" + "4,M,f,4,6,Crystal Heart;" + "5,m,b,b,20,Kyber Lens;" + "6,M,f,10,1,Kyber Resonance;" + "7,m,f,1,10,Clear Sight;" + "8,M,f,4,8,Perfect Cut;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[148] = "kyber_precision";
    level.bwpt_aug_p[149] = "1,m,f,1,10,Comms Relay;" + "2,M,f,11,1,Squad Shield;" + "3,m,f,5,3,Shared Bacta;" + "4,M,f,4,10,Fireteam;" + "5,m,f,2,20,Buddy System;" + "6,M,f,2,30,Clone Formation;" + "7,m,f,4,4,Call Out;" + "8,M,f,4,8,Covering Squad;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[149] = "squad_link";
    level.bwpt_aug_p[150] = "1,m,f,5,3,Bacta Drip;" + "2,M,f,9,10,Bacta Tank;" + "3,m,f,2,25,Medpac;" + "4,M,f,12,1,Second Chance;" + "5,m,f,2,20,Bacta Spray;" + "6,M,f,11,1,Bacta Bloom;" + "7,m,f,3,5,Clean Wound;" + "8,M,f,2,30,Full Recovery;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[150] = "bacta_surge";
    level.bwpt_aug_p[151] = "1,m,f,3,7,Quick Step;" + "2,M,f,2,30,Time Skip;" + "3,m,b,b,20,Patience;" + "4,M,f,11,1,Frozen Second;" + "5,m,f,5,3,Borrowed Time;" + "6,M,f,12,1,Rewind;" + "7,m,f,2,20,Slow Tick;" + "8,M,f,10,1,Time Bomb;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[151] = "time_dilation";
    level.bwpt_aug_p[152] = "1,m,f,5,3,Grogu's Snack;" + "2,M,f,2,30,Grogu Watches;" + "3,m,f,1,10,Little Helper;" + "4,M,f,10,1,Grogu Push;" + "5,m,f,9,5,Frog Snack;" + "6,M,f,11,1,Force Nap;" + "7,m,f,2,20,Little Shield;" + "8,M,f,4,7,Grogu Grip;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[152] = "droid_companion";
    level.bwpt_aug_p[153] = "1,m,f,3,7,Fire Walk;" + "2,M,f,2,30,Phase Shift;" + "3,m,f,4,5,Ember;" + "4,M,f,10,1,Blaze Trail;" + "5,m,f,2,20,Ash Cloak;" + "6,M,f,4,7,Inferno Dash;" + "7,m,f,4,4,Hot Coals;" + "8,M,f,11,1,Phoenix Step;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[153] = "blaze_phase";
    level.bwpt_aug_p[154] = "1,m,f,4,4,Wolf's Bite;" + "2,M,f,9,10,Blood Frenzy;" + "3,m,f,1,10,Pack Hunter;" + "4,M,f,4,6,Alpha;" + "5,m,f,2,20,Wolf Pelt;" + "6,M,f,10,1,Howl;" + "7,m,f,3,5,Swift Paws;" + "8,M,f,4,8,Lone Wolf;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[154] = "blood_wolf";
    level.bwpt_aug_p[155] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[155] = "death_perception";
    level.bwpt_aug_src[155] = "fallback";
    level.bwpt_aug_p[156] = "1,m,f,2,20,Chill Wind;" + "2,M,f,10,1,Winter Howl;" + "3,m,f,4,5,Frost Bite;" + "4,M,f,11,1,Ice Shell;" + "5,m,f,5,3,Hoarfrost;" + "6,M,f,4,7,Blizzard;" + "7,m,f,3,5,Snow Boots;" + "8,M,f,2,30,Permafrost;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[156] = "winters_wail";
    level.bwpt_aug_p[157] = "1,m,f,6,2,Shell Casing;" + "2,M,f,10,1,Shell Burst;" + "3,m,f,2,20,Rot Ward;" + "4,M,f,12,1,Undying;" + "5,m,f,2,25,Husk;" + "6,M,f,2,30,Necrotic Field;" + "7,m,f,1,10,Grave Dust;" + "8,M,f,4,7,Rot Bloom;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[157] = "zombshell";
    level.bwpt_aug_p[158] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[158] = "widows_wine";
    level.bwpt_aug_src[158] = "fallback";
    level.bwpt_aug_p[159] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[159] = "tombstone";
    level.bwpt_aug_src[159] = "fallback";
    level.bwpt_aug_p[160] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[160] = "vulture_aid";
    level.bwpt_aug_src[160] = "fallback";
    level.bwpt_aug_p[161] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[161] = "wisp_tea";
    level.bwpt_aug_src[161] = "fallback";
    level.bwpt_aug_p[162] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[162] = "melee_macchiato";
    level.bwpt_aug_src[162] = "fallback";
    level.bwpt_aug_p[163] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[163] = "elemental_pop";
    level.bwpt_aug_src[163] = "fallback";
    level.bwpt_aug_p[164] = "1,M,b,b,50,Overcharge;" + "2,m,b,b,20,Potency;" + "3,m,f,1,5,Tip Jar;" + "4,M,f,1,15,Bounty;" + "5,m,f,2,10,Vigor;" + "6,m,f,3,2,Quick Step;" + "7,M,f,2,40,Bulwark;" + "8,m,f,4,3,Keen Edge;" + "9,m,f,5,1,Mending";
    level.bwpt_pid[164] = "phd_flopper";
    level.bwpt_aug_src[164] = "fallback";
    level.bwpt_aug_p[165] = "1,m,f,4,5,Live Current;" + "2,M,f,10,1,Overload;" + "3,m,f,1,10,Spark Plug;" + "4,M,f,11,1,Jolt Back;" + "5,m,f,6,2,Copper Coil;" + "6,M,f,4,7,Chain Arc;" + "7,m,f,2,20,Short Circuit;" + "8,M,f,4,6,High Voltage;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[165] = "electric_cherry";
    level.bwpt_aug_p[166] = "1,m,f,1,10,Lucky Chit;" + "2,M,f,4,7,Jackpot;" + "3,m,f,8,50,Black Market;" + "4,M,f,12,1,Sabacc Bluff;" + "5,m,f,4,5,Loaded Dice;" + "6,M,f,4,8,High Roller;" + "7,m,f,2,25,Ration Voucher;" + "8,M,f,2,30,House Edge;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[166] = "requisition_lottery";
    level.bwpt_aug_p[167] = "1,m,b,b,20,Wide Scan;" + "2,M,f,4,6,Weak Point;" + "3,m,f,4,4,Target Lock;" + "4,M,b,b,25,Ping;" + "5,m,f,2,20,Motion Tracker;" + "6,M,f,10,1,Droid Spotter;" + "7,m,f,1,10,Heat Map;" + "8,M,f,2,40,Early Warning;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[167] = "sensor_sweep";
    level.bwpt_aug_p[168] = "1,m,f,3,5,Quick Tick;" + "2,M,f,12,1,Time Skip;" + "3,m,f,1,10,Borrowed Time;" + "4,M,f,11,1,Rewind;" + "5,m,f,5,3,Second Hand;" + "6,M,b,b,25,Clockwork;" + "7,m,f,8,50,Spare Minute;" + "8,M,f,4,10,Overtime;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[168] = "timeslip";
    level.bwpt_aug_p[169] = "1,m,f,2,20,Hard Shell;" + "2,M,f,10,1,Shell Spin;" + "3,m,f,2,25,Slow and Steady;" + "4,M,f,11,1,Turtle Up;" + "5,m,f,5,3,Moss Back;" + "6,M,f,2,40,Patient Win;" + "7,m,f,4,4,Snap Jaw;" + "8,M,f,2,30,Old Timer;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[169] = "victorious_tortoise";
    level.bwpt_aug_p[170] = "1,m,f,4,6,Carbonite Tips;" + "2,M,f,4,7,Deep Chill;" + "3,m,f,6,2,Cold Hands;" + "4,M,f,10,1,Ice Shatter;" + "5,m,f,4,5,Frost Bite;" + "6,M,f,4,6,Lava Quench;" + "7,m,f,4,4,Cool Head;" + "8,M,f,2,30,Glacier Wall;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[170] = "frostbite_rounds";
    level.bwpt_aug_p[171] = "1,m,f,2,20,Cold Lining;" + "2,M,f,10,1,Flash Freeze;" + "3,m,f,2,25,Spare Flask;" + "4,M,f,11,1,Coolant Burst;" + "5,m,f,5,3,Frost Sip;" + "6,M,f,2,30,Heat Sink;" + "7,m,f,4,4,Durasteel Cap;" + "8,M,f,12,1,Cryo Reserve;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[171] = "coolant_flask";
    level.bwpt_aug_p[172] = "1,m,f,4,5,Dark Pulse;" + "2,M,f,4,8,Burning Hate;" + "3,m,f,9,5,Sith Hunger;" + "4,M,f,10,1,Force Choke;" + "5,m,f,1,10,Blood Price;" + "6,M,f,12,1,Second Rage;" + "7,m,f,3,5,Fury Step;" + "8,M,f,4,6,Sith Lord;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[172] = "sith_blood";
    level.bwpt_aug_p[173] = "1,m,f,2,20,Slag Plate;" + "2,M,f,10,1,Fire Walker;" + "3,m,f,2,25,Beskar Lining;" + "4,M,f,11,1,Heat Born;" + "5,m,f,5,3,Ash Mend;" + "6,M,f,2,30,Lava Skin;" + "7,m,f,3,5,Ember Step;" + "8,M,f,12,1,Molten Core;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[173] = "magma_ward";
    level.bwpt_aug_p[174] = "1,m,f,2,20,Thermal Plate;" + "2,M,f,11,1,Blast Door;" + "3,m,f,6,2,Tibanna Vent;" + "4,M,b,b,25,Cool Blaster;" + "5,m,f,2,25,Heat Sinker;" + "6,M,f,10,1,Reflect Heat;" + "7,m,f,3,5,Quick Cooler;" + "8,M,f,2,30,Imperial Plating;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[174] = "heat_shield";
    level.bwpt_aug_p[175] = "1,m,f,4,4,Glass Edge;" + "2,M,f,2,40,Stone Heart;" + "3,m,f,2,20,Rock Hide;" + "4,M,f,4,8,Bedrock;" + "5,m,f,2,25,Volcanic Glass;" + "6,M,f,12,1,Keep Hard;" + "7,m,f,5,3,Crust Mend;" + "8,M,f,2,30,Black Mountain;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[175] = "obsidian_skin";
    level.bwpt_aug_p[176] = "1,m,f,4,5,Hot Load;" + "2,M,f,10,1,Wild Fire;" + "3,m,f,1,10,Kindling;" + "4,M,f,4,7,Slow Burn;" + "5,m,f,8,50,Ash Harvest;" + "6,M,f,4,6,Inferno;" + "7,m,f,4,4,Bright Spark;" + "8,M,f,4,8,Firestorm;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[176] = "ember_rounds";
    level.bwpt_aug_p[177] = "1,m,f,3,5,Catwalk Sprint;" + "2,M,f,2,30,Rush Hour;" + "3,m,f,8,50,Ore Runner;" + "4,M,f,10,1,Pipe Slide;" + "5,m,f,5,3,Hot Feet;" + "6,M,f,4,8,Kessel Run;" + "7,m,f,4,4,Steel Toes;" + "8,M,f,11,1,Overpressure;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[177] = "refinery_rush";
    level.bwpt_aug_p[178] = "1,m,f,8,50,Keen Eye;" + "2,M,f,4,6,Mother Lode;" + "3,m,f,1,10,Ore Nose;" + "4,M,f,10,1,Rich Vein;" + "5,m,f,6,2,Sorter;" + "6,M,b,b,25,Hutt Ledger;" + "7,m,f,2,25,Field Kit;" + "8,M,f,9,10,Treasure Map;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[178] = "collectors_instinct";
    level.bwpt_aug_p[179] = "1,m,f,1,10,Wide Spill;" + "2,M,f,4,7,Cascade;" + "3,m,f,4,3,Thick Flow;" + "4,M,f,4,7,Overpressure;" + "5,m,f,1,10,Spill Pay;" + "6,M,f,4,7,Lava Tide;" + "7,m,f,9,5,Cooling Off;" + "8,M,f,10,1,Molten Core;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[179] = "molten_overflow";
}

bwpt_gen_perks_3()
{
    level.bwpt_aug_p[180] = "1,m,f,1,10,Long Shift;" + "2,M,f,4,5,Production Run;" + "3,m,f,4,3,Overtime;" + "4,M,b,b,25,Foreman's Bonus;" + "5,m,f,1,10,Shift Pay;" + "6,M,f,3,5,Overdrive;" + "7,m,f,1,10,Slow Belt;" + "8,M,f,10,1,Factory Reset;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[180] = "assembly_line";
    level.bwpt_aug_p[181] = "1,m,f,1,10,Long Take;" + "2,M,b,b,25,Double Feature;" + "3,m,f,1,15,Snappy Edit;" + "4,M,f,4,5,Jump Cut;" + "5,m,f,4,3,Close-Up;" + "6,M,b,b,30,Montage;" + "7,m,f,1,20,Ticket Stub;" + "8,M,f,4,7,Director's Cut;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[181] = "quick_cut";
    level.bwpt_aug_p[182] = "1,m,f,1,10,Bottom of the Glass;" + "2,M,b,b,25,Double Last Call;" + "3,m,f,1,10,Tip;" + "4,M,f,6,2,House Round;" + "5,m,f,4,3,Neat;" + "6,M,f,10,1,Speakeasy;" + "7,m,f,9,5,Chaser;" + "8,M,b,b,25,Night Cap;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[182] = "last_call";
    level.bwpt_aug_p[183] = "1,m,f,4,3,Rooftop;" + "2,M,b,b,25,Vantage;" + "3,m,f,2,10,Ledge;" + "4,M,f,10,1,Skyline;" + "5,m,f,1,10,Penthouse Pay;" + "6,M,f,4,5,Dead Drop;" + "7,m,f,1,15,Low Bar;" + "8,M,b,b,30,Tower Guard;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[183] = "top_floor";
    level.bwpt_aug_p[184] = "1,m,f,4,3,Savings;" + "2,M,f,4,5,Rate Hike;" + "3,m,f,1,10,Big Vault;" + "4,M,f,1,25,Vault Round;" + "5,m,f,1,10,Flat Fee;" + "6,M,f,1,25,Dividend;" + "7,m,f,1,10,Night Deposit;" + "8,M,f,1,25,Gold Card;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[184] = "compound_interest";
    level.bwpt_aug_p[185] = "1,m,b,b,20,Snack Pack;" + "2,M,b,b,25,Feed Bag;" + "3,m,f,1,10,Pack Rat;" + "4,M,f,11,1,Stubborn Streak;" + "5,m,f,3,5,Sugar Rush;" + "6,M,f,4,8,Kick Back;" + "7,m,f,2,25,Saddle Bags;" + "8,M,f,12,1,Second Breakfast;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[185] = "mule_munchies";
    level.bwpt_aug_p[186] = "1,m,f,2,25,Salt Rim;" + "2,M,f,10,1,Flaming Shot;" + "3,m,f,5,3,Lime Wedge;" + "4,M,f,2,40,Fire Eater;" + "5,m,f,3,5,Chaser;" + "6,M,b,b,20,Top Shelf;" + "7,m,f,1,10,Bar Tab;" + "8,M,f,12,1,One More Round;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[186] = "tactiquila";
    level.bwpt_aug_p[187] = "1,m,f,5,3,Corner Man;" + "2,M,f,12,1,Second Round;" + "3,m,f,1,10,Prize Purse;" + "4,M,f,4,8,Haymaker;" + "5,m,f,3,5,Ring Footwork;" + "6,M,f,2,40,Iron Chin;" + "7,m,f,9,5,Cut Man;" + "8,M,f,11,1,On the Ropes;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[187] = "fighters_fizz";
    level.bwpt_aug_p[188] = "1,m,b,b,20,First Blood;" + "2,M,b,b,25,Feeding Frenzy;" + "3,m,f,2,25,Thick Blood;" + "4,M,f,4,8,Blood Rage;" + "5,m,f,3,5,Red Mist;" + "6,M,f,9,10,Transfusion;" + "7,m,f,1,10,Blood Money;" + "8,M,f,11,1,Undying Hunger;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[188] = "bloodthirst";
    level.bwpt_aug_p[189] = "1,m,b,b,20,Steady Drop;" + "2,M,b,b,25,Bullseye;" + "3,m,f,1,10,Bounty Eye;" + "4,M,f,4,8,Clear Sight;" + "5,m,f,3,5,Quick Draw;" + "6,M,f,12,1,Cold Focus;" + "7,m,f,6,2,Spent Brass;" + "8,M,f,2,40,Calm Nerves;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[189] = "deadeye_dewdrop";
    level.bwpt_aug_p[190] = "1,m,f,3,5,Sugar Rush;" + "2,M,f,10,1,Sticky Fingers;" + "3,m,f,9,5,Sweet Tooth;" + "4,M,f,4,8,Jawbreaker;" + "5,m,f,1,10,Wrapper;" + "6,M,f,11,1,Taffy Pull;" + "7,m,f,2,25,Chewy Center;" + "8,M,f,2,40,Hard Candy;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[190] = "slappy_taffy";
    level.bwpt_aug_p[191] = "1,m,f,3,5,Light Pack;" + "2,M,f,10,1,Scorched Path;" + "3,m,f,5,3,Trail Mix;" + "4,M,b,b,25,Pathfinder;" + "5,m,f,1,10,Waypoint;" + "6,M,f,12,1,Second Stride;" + "7,m,f,2,25,Worn Boots;" + "8,M,f,2,30,Slipstream;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[191] = "trailblazer";
    level.bwpt_aug_p[192] = "1,m,f,4,5,Loud Noises;" + "2,M,b,b,25,Double Bang;" + "3,m,b,b,20,Powder Keg;" + "4,M,f,10,1,Ricochet;" + "5,m,f,6,2,Brass Catcher;" + "6,M,f,4,8,Big Iron;" + "7,m,f,1,10,Showman's Fee;" + "8,M,f,11,1,Final Bang;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[192] = "bang_bangs";
    level.bwpt_aug_p[193] = "1,m,f,1,10,Loose Change;" + "2,M,b,b,25,Number Cruncher;" + "3,m,f,8,50,Abacus;" + "4,M,f,4,6,Audit;" + "5,m,f,6,2,Ledger;" + "6,M,f,11,1,Tax Break;" + "7,m,f,2,25,Rounding Up;" + "8,M,b,b,20,Big Payout;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[193] = "point_cruncher";
    level.bwpt_aug_p[194] = "1,m,f,1,10,Loose Change;" + "2,M,b,b,25,Double Refund;" + "3,m,b,b,20,Coupon;" + "4,M,f,4,8,Cold Hard Cash;" + "5,m,f,8,50,Rebate;" + "6,M,f,2,40,Gold Reserve;" + "7,m,f,9,5,Tip Jar;" + "8,M,f,12,1,Insurance Policy;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[194] = "cashback_cooler";
    level.bwpt_aug_p[195] = "1,m,f,2,25,Oath;" + "2,M,f,10,1,Smite;" + "3,m,f,5,3,Squire;" + "4,M,f,11,1,Holy Shield;" + "5,m,f,1,10,Tithe;" + "6,M,f,4,8,Crusade;" + "7,m,f,2,20,Chainmail;" + "8,M,f,9,10,Lay on Hands;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[195] = "paladin_porter";
    level.bwpt_aug_p[196] = "1,m,f,5,3,Bandage;" + "2,M,f,12,1,Field Surgery;" + "3,m,f,2,25,Tourniquet;" + "4,M,f,4,8,Adrenaline Shot;" + "5,m,f,2,20,Splint;" + "6,M,b,b,20,Stabilized;" + "7,m,f,3,5,Painkiller;" + "8,M,f,9,10,Blood Bank;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[196] = "triage_tonic";
    level.bwpt_aug_p[197] = "1,m,f,4,4,Steady Sip;" + "2,M,b,b,25,Bullseye;" + "3,m,f,1,10,Sour Note;" + "4,M,f,4,6,Trophy Shot;" + "5,m,f,6,2,Citrus Twist;" + "6,M,b,b,20,Clean Kill;" + "7,m,f,3,5,Squint;" + "8,M,f,2,30,One Breath;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[197] = "sharpshot_sour";
    level.bwpt_aug_p[198] = "1,m,f,4,5,First Pour;" + "2,M,b,b,25,Second Pour;" + "3,m,f,2,25,Foam Head;" + "4,M,f,4,10,Bottoms Up;" + "5,m,f,1,10,Bar Tab;" + "6,M,f,2,40,Strong Brew;" + "7,m,f,3,5,Quick Sip;" + "8,M,f,11,1,Last Orders;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[198] = "double_draught";
    level.bwpt_aug_p[199] = "1,m,f,4,5,Short Fuse;" + "2,M,f,10,1,Chain Reaction;" + "3,m,f,2,25,Blast Mat;" + "4,M,f,4,6,Demolition;" + "5,m,f,5,3,Flint;" + "6,M,f,2,40,Fireproof;" + "7,m,f,1,10,Black Powder;" + "8,M,f,11,1,Dud;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[199] = "powder_keg_punch";
    level.bwpt_aug_p[200] = "1,m,b,b,20,Fresh Squeezed;" + "2,M,b,b,25,Marathon;" + "3,m,f,3,5,Light Step;" + "4,M,f,4,8,Sour Punch;" + "5,m,f,5,3,Zest;" + "6,M,f,2,40,Pulp Shield;" + "7,m,f,1,10,Lemon Drop;" + "8,M,f,12,1,Second Stride;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[200] = "long_stride_lemonade";
    level.bwpt_aug_p[201] = "1,m,b,b,20,Ferment;" + "2,M,b,b,25,Recoil;" + "3,m,f,5,3,Culture;" + "4,M,f,10,1,Fizz Blast;" + "5,m,f,6,2,Loose Leaf;" + "6,M,f,4,8,Strong Batch;" + "7,m,f,1,10,Refund;" + "8,M,f,2,40,Gut Health;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[201] = "kickback_kombucha";
    level.bwpt_aug_p[202] = "1,m,f,1,10,Penny Toss;" + "2,M,b,b,25,Wishing Well;" + "3,m,b,b,20,Bubbles;" + "4,M,f,10,1,Geyser;" + "5,m,f,8,50,Soda Jerk;" + "6,M,f,2,40,Deep Well;" + "7,m,f,5,3,Cool Mist;" + "8,M,f,4,8,Overflow;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[202] = "fountain_fizz";
    level.bwpt_aug_p[203] = "1,m,f,2,20,Ice Cube;" + "2,M,f,10,1,Cold Snap;" + "3,m,f,4,5,Frost Nip;" + "4,M,f,11,1,Deep Freeze;" + "5,m,f,5,3,Cream Top;" + "6,M,f,4,8,Brain Freeze;" + "7,m,f,1,10,Chilled Glass;" + "8,M,f,2,40,Permafrost;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[203] = "frostline_float";
    level.bwpt_aug_p[204] = "1,m,b,b,20,Glow;" + "2,M,b,b,25,Radiance;" + "3,m,f,2,25,Guardian;" + "4,M,f,11,1,Divine Guard;" + "5,m,f,5,3,Grace;" + "6,M,f,4,8,Blessed Rounds;" + "7,m,f,1,10,Offering;" + "8,M,f,12,1,Ascension;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[204] = "halo_highball";
    level.bwpt_aug_p[205] = "1,m,f,2,25,Protein;" + "2,M,f,10,1,Power Slam;" + "3,m,f,4,5,Bulk Up;" + "4,M,f,2,40,Heavy Lifter;" + "5,m,f,3,5,Pump;" + "6,M,f,4,10,Knockout;" + "7,m,f,1,10,Gym Dues;" + "8,M,f,11,1,No Pain;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[205] = "brawn_shake";
    level.bwpt_aug_p[206] = "1,m,b,b,20,Red Label;" + "2,M,b,b,25,Blood Clip;" + "3,m,f,6,2,Spare Round;" + "4,M,f,4,8,Crimson Tide;" + "5,m,f,3,5,Cola Rush;" + "6,M,f,2,40,Deep Mag;" + "7,m,f,1,10,Bottle Deposit;" + "8,M,f,12,1,Last Drop;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[206] = "crimson_clip_cola";
    level.bwpt_aug_p[207] = "1,m,f,4,4,Cold Scoop;" + "2,M,f,10,1,Brain Freeze;" + "3,m,f,3,5,Swirl;" + "4,M,b,b,25,Double Scoop;" + "5,m,f,1,10,Sprinkles;" + "6,M,f,4,8,Flavor Shift;" + "7,m,f,2,25,Waffle Cone;" + "8,M,f,2,30,Melt Away;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[207] = "shifting_sherbet";
    level.bwpt_aug_p[208] = "1,m,b,b,20,Lucky Teddy;" + "2,M,b,b,25,Box Spirit;" + "3,m,f,1,10,Spin Fee;" + "4,M,f,4,8,Jackpot;" + "5,m,f,2,20,Lid Slam;" + "6,M,f,10,1,Teddy's Wrath;" + "7,m,f,8,50,Bonus Roll;" + "8,M,f,2,40,Fire Sale;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[208] = "box_buddy_brew";
    level.bwpt_aug_p[209] = "1,m,b,b,20,Head Start;" + "2,M,b,b,25,Full Throttle;" + "3,m,f,3,5,Tailwind;" + "4,M,f,4,8,Ram;" + "5,m,f,5,3,Tonic Water;" + "6,M,f,2,40,Crash Padding;" + "7,m,f,1,10,Speed Bonus;" + "8,M,f,12,1,Burnout;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[209] = "full_tilt_tonic";
    level.bwpt_aug_p[210] = "1,m,b,b,20,Soft Landing;" + "2,M,f,10,1,Crater;" + "3,m,f,2,25,Thick Soles;" + "4,M,f,4,8,Aftershock;" + "5,m,f,3,5,Steady Keel;" + "6,M,b,b,25,Bedrock;" + "7,m,f,9,5,Grog Ration;" + "8,M,f,11,1,Unbreakable;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[210] = "ground_pound_grog";
    level.bwpt_aug_p[211] = "1,m,f,3,5,Greased Soles;" + "2,M,f,10,1,Oil Fire;" + "3,m,f,1,10,Tire Track;" + "4,M,f,2,30,Banana Peel;" + "5,m,f,2,25,Traction;" + "6,M,f,4,6,Wipeout;" + "7,m,f,5,3,Wet Floor;" + "8,M,f,11,1,Black Ice;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[211] = "slip_trail";
    level.bwpt_aug_p[212] = "1,m,b,b,20,Spare Parts;" + "2,M,b,b,25,Hidden Compartment;" + "3,m,f,1,10,Scomp Link;" + "4,M,f,10,1,Arc Welder;" + "5,m,f,3,5,Booster Jets;" + "6,M,f,2,40,Durasteel Plating;" + "7,m,f,6,2,Power Cell;" + "8,M,f,4,8,Restraining Bolt Off;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[212] = "astromechs_cache";
    level.bwpt_aug_p[213] = "1,m,b,b,20,Warm Blood;" + "2,M,b,b,25,Molten Core;" + "3,m,f,2,20,Cinder Skin;" + "4,M,f,10,1,Eruption;" + "5,m,f,5,3,Heat Vent;" + "6,M,f,4,8,Magma Fist;" + "7,m,f,1,10,Obsidian Coin;" + "8,M,f,11,1,Heart of Mustafar;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[213] = "lavaheart";
    level.bwpt_aug_p[214] = "1,m,b,b,20,Seconds;" + "2,M,b,b,25,Horn of Plenty;" + "3,m,f,2,25,Harvest Basket;" + "4,M,f,9,10,Feast;" + "5,m,f,5,3,Bread Roll;" + "6,M,f,4,8,Carving Knife;" + "7,m,f,8,50,Market Day;" + "8,M,f,12,1,Thanks Given;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_pid[214] = "cornucopia";
}

bwpt_gen_items()
{
    level.bwpt_aug_a[1] = "1,m,s,exec_threshold,18,Sharp Nail;" + "2,M,s,exec_threshold,25,Coffin Lid;" + "3,m,s,exec_points,10,Nail Pay;" + "4,M,s,exec_splash,10,Nail Spray;" + "5,m,s,exec_ammo,1,Neat Finish;" + "6,M,s,exec_refill_every,10,Grave Count;" + "7,m,s,exec_threshold_head,25,Headshot Nail;" + "8,M,s,boss_low_damage,20,Boss Nail;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_a_nm[1] = "Final Nail";
    level.bwpt_aug_a_src[1] = "data";
    level.bwpt_aug_a[2] = "1,m,g,radius,25,Wide Fall;" + "2,M,s,crowd_splash,20,Avalanche;" + "3,m,g,damage,17,Heavy Stone;" + "4,M,s,crowd_double,8,Scree Slide;" + "5,m,s,crowd_kill_points,10,Rubble Pay;" + "6,M,s,crowd_head_bonus,3,Temple Stone;" + "7,m,s,crowd_cap_bonus,10,Quarry Cap;" + "8,M,s,crowd_kill_guard,2,Rock Shield;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_a_nm[2] = "Rockfall Rounds";
    level.bwpt_aug_a_src[2] = "data";
    level.bwpt_aug_a[3] = "1,m,g,chance,25,Deep Brand;" + "2,M,s,brand_chain,150,Rune Chain;" + "3,m,g,damage,25,Bright Rune;" + "4,M,g,damage,50,Brand Mastery;" + "5,m,s,brand_kill_points,10,Brand Pay;" + "6,M,s,boss_damage,15,Keeper Rune;" + "7,m,s,brand_on_headshot,1,Sure Mark;" + "8,M,s,brand_after_kill,1,Wolf Rune;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_a_nm[3] = "Rune Brand";
    level.bwpt_aug_a_src[3] = "data";
    level.bwpt_aug_a[4] = "1,m,s,rot_duration,5,Deep Rot;" + "2,M,g,damage,66,Black Rot;" + "3,m,s,rot_knife_points,15,Rot Pay;" + "4,M,s,rot_burst,20,Fungal Bloom;" + "5,m,s,rot_spread,10,Spread Rot;" + "6,M,s,rot_guard,20,Rotten Core;" + "7,m,s,rot_gun_damage,10,Soft Flesh;" + "8,M,s,rot_knife_ammo,3,Spore Mat;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_a_nm[4] = "Rot Rounds";
    level.bwpt_aug_a_src[4] = "data";
    level.bwpt_aug_a[5] = "1,m,g,radius,15,Long Reach;" + "2,M,s,close_hold,3,Blunder;" + "3,m,g,damage,20,Packed Cell;" + "4,M,s,close_kill_ammo,1,Cell Search;" + "5,m,s,close_kill_points,10,Shiv Pay;" + "6,M,s,close_kill_heal,5,Cell Block;" + "7,m,s,mid_damage,10,Close Call;" + "8,M,s,close_boss_damage,30,Riot Breaker;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_a_nm[5] = "Riot Rounds";
    level.bwpt_aug_a_src[5] = "data";
    level.bwpt_aug_a[6] = "1,m,g,damage,12,Sharp Open;" + "2,M,g,damage,100,Triple Open;" + "3,m,s,open_kill_points,10,Opener Pay;" + "4,M,s,open_boss,50,Boss Opener;" + "5,m,s,second_hit_damage,25,Next Card;" + "6,M,s,open_kill_splash,20,Splash Open;" + "7,m,s,open_head_damage,25,First Look;" + "8,M,s,open_domino,2,Domino;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_a_nm[6] = "Opening Hand";
    level.bwpt_aug_a_src[6] = "data";
    level.bwpt_aug_a[7] = "1,M,g,damage,30,Overload;" + "2,m,g,chance,15,Hair Trigger;" + "3,m,g,damage,10,Hot Load;" + "4,M,g,radius,40,Wide Burst;" + "5,m,g,radius,15,Spread;" + "6,m,g,cooldown,10,Quick Reset;" + "7,M,g,cooldown,30,Rapid Cycle;" + "8,m,g,heal,20,Field Medic;" + "9,m,g,chance,10,Lucky Shot";
    level.bwpt_aug_a_nm[7] = "Light Mend";
    level.bwpt_aug_a_src[7] = "fallback";
    level.bwpt_aug_a[8] = "1,M,g,damage,30,Overload;" + "2,m,g,chance,15,Hair Trigger;" + "3,m,g,damage,10,Hot Load;" + "4,M,g,radius,40,Wide Burst;" + "5,m,g,radius,15,Spread;" + "6,m,g,cooldown,10,Quick Reset;" + "7,M,g,cooldown,30,Rapid Cycle;" + "8,m,g,heal,20,Field Medic;" + "9,m,g,chance,10,Lucky Shot";
    level.bwpt_aug_a_nm[8] = "Shadow Rift";
    level.bwpt_aug_a_src[8] = "fallback";
    level.bwpt_aug_a[9] = "1,M,g,damage,30,Overload;" + "2,m,g,chance,15,Hair Trigger;" + "3,m,g,damage,10,Hot Load;" + "4,M,g,radius,40,Wide Burst;" + "5,m,g,radius,15,Spread;" + "6,m,g,cooldown,10,Quick Reset;" + "7,M,g,cooldown,30,Rapid Cycle;" + "8,m,g,heal,20,Field Medic;" + "9,m,g,chance,10,Lucky Shot";
    level.bwpt_aug_a_nm[9] = "Shatter Charge";
    level.bwpt_aug_a_src[9] = "fallback";
    level.bwpt_aug_a[10] = "1,M,g,damage,30,Overload;" + "2,m,g,chance,15,Hair Trigger;" + "3,m,g,damage,10,Hot Load;" + "4,M,g,radius,40,Wide Burst;" + "5,m,g,radius,15,Spread;" + "6,m,g,cooldown,10,Quick Reset;" + "7,M,g,cooldown,30,Rapid Cycle;" + "8,m,g,heal,20,Field Medic;" + "9,m,g,chance,10,Lucky Shot";
    level.bwpt_aug_a_nm[10] = "Bacta Rounds";
    level.bwpt_aug_a_src[10] = "fallback";
    level.bwpt_aug_f[1] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[1] = "Energy Mine";
    level.bwpt_aug_f_src[1] = "fallback";
    level.bwpt_aug_f[2] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[2] = "Healing Aura";
    level.bwpt_aug_f_src[2] = "fallback";
    level.bwpt_aug_f[3] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[3] = "Frenzied Guard";
    level.bwpt_aug_f_src[3] = "fallback";
    level.bwpt_aug_f[4] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[4] = "Aether Shroud";
    level.bwpt_aug_f_src[4] = "fallback";
    level.bwpt_aug_f[5] = "1,m,g,power,25,Charged;" + "2,M,s,pulse_burst,20,Overload Pulse;" + "3,m,g,radius,40,Ion Ring;" + "4,M,s,pulse_thorns,15,Thunder Wall;" + "5,m,s,pulse_points,5,Static;" + "6,M,s,pulse_echo,2,Pulse Echo;" + "7,m,g,cooldown,25,Spare Spark;" + "8,M,s,pulse_shell,8,Storm Shell;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[5] = "Shock Pulse";
    level.bwpt_aug_f_src[5] = "data";
    level.bwpt_aug_f[6] = "1,m,g,radius,40,Wide Field;" + "2,M,s,lock_guard,50,Containment;" + "3,m,g,duration,50,Long Hold;" + "4,M,s,lock_boss_damage,50,Hard Lock;" + "5,m,g,cooldown,20,Quick Lock;" + "6,M,s,lock_net,1,Stasis Net;" + "7,m,s,lock_heal,5,Tight Field;" + "8,M,s,lock_brittle,25,Brittle Field;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[6] = "Lockdown Field";
    level.bwpt_aug_f_src[6] = "data";
    level.bwpt_aug_f[7] = "1,m,g,radius,30,Tall Post;" + "2,M,s,crow_bonfire,5,Bonfire;" + "3,m,g,duration,25,Stuffed Straw;" + "4,M,s,crow_twin,2,Two Scarecrows;" + "5,m,g,cooldown,11,Light Frame;" + "6,M,s,crow_guard,25,Harvest Guard;" + "7,m,g,power,25,Hard Burst;" + "8,M,s,crow_tick,20,Pitchfork Bristles;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[7] = "Scarecrow";
    level.bwpt_aug_f_src[7] = "data";
    level.bwpt_aug_f[8] = "1,m,g,radius,30,Wide Orbit;" + "2,M,s,disc_twin,2,Twin Suns;" + "3,m,g,power,20,Sharp Rim;" + "4,M,s,disc_burst,50,Sun Burst;" + "5,m,g,duration,25,Slow Sunset;" + "6,M,s,disc_guard,15,Halo;" + "7,m,g,cooldown,11,Quick Rise;" + "8,M,s,use_kill_ammo,1,Spoils;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[8] = "Sun Disc";
    level.bwpt_aug_f_src[8] = "data";
    level.bwpt_aug_f[9] = "1,m,g,power,20,Sharp Fangs;" + "2,M,s,wolf_twin,2,Pack of Two;" + "3,m,g,cooldown,10,Quick Howl;" + "4,M,s,wolf_hold,1.5,Crushing Jaws;" + "5,m,g,radius,30,Long Hunt;" + "6,M,s,wolf_guard,5,Guard Wolf;" + "7,m,s,wolf_bites,7,Hungry Wolf;" + "8,M,s,use_kill_heal,5,Spirit Return;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[9] = "Wolf Howl";
    level.bwpt_aug_f_src[9] = "data";
    level.bwpt_aug_f[10] = "1,m,g,duration,25,Full Tank;" + "2,M,s,drone_rocket,25,Rocket Pod;" + "3,m,g,power,33,Hot Barrel;" + "4,M,s,drone_twin,2,Twin Drone;" + "5,m,g,cooldown,9,Quick Launch;" + "6,M,s,drone_guard,1,Guardian Drone;" + "7,m,g,radius,25,Long Sight;" + "8,M,s,drone_heal,10,Medic Drone;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[10] = "Valkyrie Drone";
    level.bwpt_aug_f_src[10] = "data";
    level.bwpt_aug_f[11] = "1,m,g,duration,33,Long Pad;" + "2,M,s,pad_twin,2,Twin Pads;" + "3,m,g,power,33,Hard Spring;" + "4,M,s,pad_safe,2,Safe Flight;" + "5,m,g,cooldown,11,Quick Pad;" + "6,M,s,pad_pulse,2,Jumping Jack;" + "7,m,g,radius,50,Wide Pad;" + "8,M,s,pad_landing,30,Air Mail;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[11] = "Spring Pad";
    level.bwpt_aug_f_src[11] = "data";
    level.bwpt_aug_f[12] = "1,m,g,duration,25,Long Heist;" + "2,M,g,power,50,Fat Take;" + "3,m,g,cooldown,13,Getaway Car;" + "4,M,s,heist_escape,3,Clean Escape;" + "5,m,s,heist_head_points,20,Loot Bag;" + "6,M,s,heist_team,600,Split the Take;" + "7,m,s,heist_knife_points,50,Crowbar;" + "8,M,s,heist_first_refill,1,Vault Cutter;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[12] = "Bank Heist";
    level.bwpt_aug_f_src[12] = "data";
    level.bwpt_aug_f[13] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[13] = "Thorn Patch";
    level.bwpt_aug_f_src[13] = "fallback";
    level.bwpt_aug_f[14] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[14] = "Tesla Storm";
    level.bwpt_aug_f_src[14] = "fallback";
    level.bwpt_aug_f[15] = "1,m,g,radius,36,Blast Pattern;" + "2,M,s,smine_blasts,4,Four Count;" + "3,m,g,cooldown,17,Det Cord;" + "4,M,g,power,50,Full Charge;" + "5,m,g,duration,67,Long Shelf;" + "6,M,s,smine_kill_points,25,Shrapnel Pay;" + "7,m,s,smine_wait,3,Patient Fuse;" + "8,M,s,smine_boss,25,Sapper;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[15] = "Smart Mine";
    level.bwpt_aug_f_src[15] = "data";
    level.bwpt_aug_f[16] = "1,m,g,duration,33,Long Brawl;" + "2,M,s,brawl_shove,30,Wild Swing;" + "3,m,g,cooldown,11,Second Breath;" + "4,M,s,brawl_counter,25,Counterpunch;" + "5,m,g,radius,40,Long Arms;" + "6,M,s,brawl_rally,3,Rallying Cry;" + "7,m,s,brawl_kill_heal,50,Field Repair;" + "8,M,s,brawl_melee,50,Bruiser;" + "9,m,x,x,1,Extra Slot";
    level.bwpt_aug_f_nm[16] = "Brawler Aura";
    level.bwpt_aug_f_src[16] = "data";
    level.bwpt_aug_f[17] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[17] = "Dark Flare";
    level.bwpt_aug_f_src[17] = "fallback";
    level.bwpt_aug_f[18] = "1,M,g,cooldown,30,Overclock;" + "2,m,g,cooldown,10,Quick Charge;" + "3,m,g,power,15,Boost;" + "4,M,g,power,40,Amplify;" + "5,m,g,duration,15,Linger;" + "6,m,g,radius,20,Reach;" + "7,M,g,duration,40,Extended;" + "8,m,g,cooldown,5,Tune-Up;" + "9,m,g,power,10,Charge";
    level.bwpt_aug_f_nm[18] = "Frost Blast";
    level.bwpt_aug_f_src[18] = "fallback";
}

bwpt_gen_data()
{
    level.bwpt_aug_p = [];
    level.bwpt_pid = [];
    level.bwpt_aug_src = [];
    level.bwpt_aug_a = [];
    level.bwpt_aug_a_nm = [];
    level.bwpt_aug_a_src = [];
    level.bwpt_aug_f = [];
    level.bwpt_aug_f_nm = [];
    level.bwpt_aug_f_src = [];
    bwpt_gen_perks_0();
    bwpt_gen_perks_1();
    bwpt_gen_perks_2();
    bwpt_gen_perks_3();
    bwpt_gen_items();
    level.bwpt_gen_n = 215;
}
// ===== END GENERATED =====
