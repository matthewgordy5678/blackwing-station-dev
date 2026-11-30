#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\doorbuy;
#using scripts\mp\electric_power_switch;
#using scripts\mp\zm\bgbs\bgb;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - BO3 MODES tab rows that BO7 had no answer for (BO3->BO7 PARITY helper, 11-29).
// Our own code, rebuilt from the BO3 menu texts (outbreak_menu_data.lua MODES / PLAY rows, sheets/mutators.json,
// outbreak_roundmods.gsc, outbreak_feast.gsc). Settings rows: lua/blackwing_parity_post.lua (BLACKWING_PARITY.rows).
// Every feature reads an INT dvar, 0 = off (unset = off):
//   bw_par_mutators  0 none | 1 CHAOS | 2 FASTER EVERY KILL | 3 both | 9 RANDOM (one of the three, picked once a match)
//   bw_par_chaos_s   seconds between CHAOS events (10..300, default 30)
//   bw_par_roundmods 0 off | 1 good only | 2 mixed | 3 bad only: one ROUND MODIFIER each round, put back at the next
//   bw_par_event     0 off | 1 FEAST (Thanksgiving): shared kill meter, feast = 1500 Essence + full health + Max Ammo
//   bw_par_gumgame   0 | 1   GUM GAME: a free random GobbleGum into an empty slot at every round start
//   bw_par_pu_round  0 none | 1..10 a power-up dropped at the host's feet at every round start (tester)
//   bw_par_doors     1 = open every door now (set back to 0)       bw_par_power 1 = turn the power on now (set back to 0)
// Written for the HUD (lua): bw_par_feast "<meter>/<goal>" or "", bw_par_mod "<round modifier>" or "",
//   bw_par_mut "<mutators running>" or "". Debug: bw_pm_gsc = "loaded", bw_pm_dbg = last step.
// Kronos rules: no literal 0 (level.bw_mz = int("0")), all state on level / entity fields, no cross-file calls.

autoexec bw_pm_init()
{
    level thread bw_pm_main();
}

bw_pm_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;
    if (!utility::iszm())
    {
        return;
    }
    level.bw_mz = int("0");
    level.bw_pm_round = level.bw_mz;
    level.bw_pm_mut_raw = -1;
    level.bw_pm_mut = level.bw_mz;
    level.bw_pm_chaos_next = gettime() + 30000;
    level.bw_pm_fk = level.bw_mz;
    level.bw_pm_fk_tier = level.bw_mz;
    level.bw_pm_hz_until = level.bw_mz;
    level.bw_pm_hz_kind = undefined;
    level.bw_pm_inv_until = level.bw_mz;
    level.bw_pm_mod = "";
    level.bw_pm_mod_id = "";
    level.bw_pm_drop_ch = level.bw_mz;
    level.bw_pm_ma_next = level.bw_mz;
    level.bw_pm_on = 1;
    level.bw_pm_chaos = level.bw_mz;
    level.bw_pm_faster = level.bw_mz;
    level.bw_pm_feast = level.bw_mz;
    level.bw_pm_feast_goal = 75;
    level.bw_pm_last_feast = "";
    level.bw_pm_last_mut = "";
    level.bw_pm_gums = undefined;
    level.bw_pm_pus = [];
    level.bw_pm_pus[level.bw_pm_pus.size] = "full_ammo";
    level.bw_pm_pus[level.bw_pm_pus.size] = "full_armor";
    level.bw_pm_pus[level.bw_pm_pus.size] = "full_power";
    level.bw_pm_pus[level.bw_pm_pus.size] = "free_perk";
    level.bw_pm_pus[level.bw_pm_pus.size] = "insta_kill";
    level.bw_pm_pus[level.bw_pm_pus.size] = "double_points";
    level.bw_pm_pus[level.bw_pm_pus.size] = "nuke";
    level.bw_pm_pus[level.bw_pm_pus.size] = "fire_sale";
    level.bw_pm_pus[level.bw_pm_pus.size] = "bonus_points_team";
    level.bw_pm_pus[level.bw_pm_pus.size] = "carpenter";
    // round modifiers: id, name, good (1) / bad (2)
    level.bw_pm_rm_id = [];
    level.bw_pm_rm_nm = [];
    level.bw_pm_rm_gd = [];
    bw_pm_rm_add("drops2", "DOUBLE POWER-UP DROPS", 1);
    bw_pm_rm_add("drops3", "TRIPLE POWER-UP DROPS", 1);
    bw_pm_rm_add("free_perk", "A FREE PERK FOR EVERYONE", 1);
    bw_pm_rm_add("firesale", "FIRE SALE", 1);
    bw_pm_rm_add("insta", "INSTA-KILL ALL ROUND", 1);
    bw_pm_rm_add("points3", "TRIPLE POINTS", 1);
    bw_pm_rm_add("ammo", "INFINITE AMMO", 1);
    bw_pm_rm_add("invincible", "INVINCIBLE", 1);
    bw_pm_rm_add("maxammo", "MAX AMMO EVERY 30 SECONDS", 1);
    bw_pm_rm_add("health2", "ZOMBIE HEALTH DOUBLED", 2);
    bw_pm_rm_add("sprint", "SPRINTERS ALL ROUND", 2);
    bw_pm_rm_add("lose_half", "LOSE HALF YOUR POINTS", 2);
    bw_pm_rm_add("no_points", "NO POINTS THIS ROUND", 2);
    bw_pm_rm_add("heads", "HEADSHOTS ONLY", 2);
    bw_pm_rm_add("no_melee", "MELEE DOES NOTHING", 2);
    setdvar("bw_par_feast", "");
    setdvar("bw_par_mod", "");
    setdvar("bw_par_mut", "");
    setdvar("bw_pm_gsc", "loaded");
    setdvar("bw_pm_dbg", "main");

    level zombie_utils::register_zombie_agent_damage_callback(&bw_pm_on_damage);
    level callback::add(#"on_ai_killed", &bw_pm_on_killed);
    level callback::add("currency_add", &bw_pm_on_currency);
    level callback::add(#"player_spawned", &bw_pm_player_spawned);
    level thread bw_pm_level_loop();
    setdvar("bw_pm_dbg", "hooked");
}

bw_pm_rm_add(id, nm, gd)
{
    level.bw_pm_rm_id[level.bw_pm_rm_id.size] = id;
    level.bw_pm_rm_nm[level.bw_pm_rm_nm.size] = nm;
    level.bw_pm_rm_gd[level.bw_pm_rm_gd.size] = gd;
}

bw_pm_live()
{
    return getdvarint("bw_enabled", 1) >= 1;
}

// every player gets the line in the middle of the screen
bw_pm_say(txt)
{
    level.bw_pm_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_pm_si = level.bw_mz; level.bw_pm_si < level.players.size; level.bw_pm_si++)
    {
        if (isdefined(level.players[level.bw_pm_si]) && isplayer(level.players[level.bw_pm_si]))
        {
            level.players[level.bw_pm_si] iprintlnbold(level.bw_pm_say_t);
        }
    }
}

bw_pm_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_pm_hi = level.bw_mz; level.bw_pm_hi < level.players.size; level.bw_pm_hi++)
    {
        if (isdefined(level.players[level.bw_pm_hi]) && isplayer(level.players[level.bw_pm_hi]) && isalive(level.players[level.bw_pm_hi]))
        {
            return level.players[level.bw_pm_hi];
        }
    }
    return undefined;
}

// ---------------------------------------------------------------- the level loop (0.25 s)
bw_pm_level_loop()
{
    for (;;)
    {
        wait 0.25;
        level.bw_pm_on = bw_pm_live();
        // players
        if (isdefined(level.players))
        {
            for (level.bw_pm_pi = level.bw_mz; level.bw_pm_pi < level.players.size; level.bw_pm_pi++)
            {
                level.bw_pm_pp = level.players[level.bw_pm_pi];
                if (isdefined(level.bw_pm_pp) && isplayer(level.bw_pm_pp) && !isdefined(level.bw_pm_pp.bw_pm_running))
                {
                    level.bw_pm_pp.bw_pm_running = 1;
                    level.bw_pm_pp thread bw_pm_player_loop();
                }
            }
        }
        // the mutators pick (RANDOM is rolled once each time the row changes)
        level.bw_pm_raw = getdvarint("bw_par_mutators", level.bw_mz);
        if (!level.bw_pm_on)
        {
            level.bw_pm_raw = level.bw_mz;
        }
        if (level.bw_pm_raw != level.bw_pm_mut_raw)
        {
            level.bw_pm_mut_raw = level.bw_pm_raw;
            level.bw_pm_mut = level.bw_pm_raw;
            if (level.bw_pm_raw == 9)
            {
                level.bw_pm_mut = randomintrange(1, 4);
            }
            if (level.bw_pm_mut < 1 || level.bw_pm_mut > 3)
            {
                level.bw_pm_mut = level.bw_mz;
            }
            level.bw_pm_chaos_next = gettime() + bw_pm_chaos_ms();
            setdvar("bw_pm_dbg", "mutators " + level.bw_pm_raw + " -> " + level.bw_pm_mut);
        }
        level.bw_pm_chaos = (level.bw_pm_mut == 1 || level.bw_pm_mut == 3);
        level.bw_pm_faster = (level.bw_pm_mut == 2 || level.bw_pm_mut == 3);
        level.bw_pm_mt = "";
        if (level.bw_pm_chaos)
        {
            level.bw_pm_mt = "CHAOS";
        }
        if (level.bw_pm_faster)
        {
            if (level.bw_pm_mt != "")
            {
                level.bw_pm_mt = level.bw_pm_mt + " + ";
            }
            level.bw_pm_mt = level.bw_pm_mt + "FASTER EVERY KILL";
            if (level.bw_pm_fk_tier >= 1)
            {
                level.bw_pm_mt = level.bw_pm_mt + " " + level.bw_pm_fk_tier + "/3";
            }
        }
        if (level.bw_pm_mt != level.bw_pm_last_mut)
        {
            level.bw_pm_last_mut = level.bw_pm_mt;
            setdvar("bw_par_mut", level.bw_pm_mt);
        }
        // rounds
        level.bw_pm_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_pm_rn) && level.bw_pm_rn >= 1 && level.bw_pm_rn != level.bw_pm_round)
        {
            level.bw_pm_round = level.bw_pm_rn;
            level bw_pm_round_start();
        }
        // CHAOS
        if (level.bw_pm_chaos && gettime() >= level.bw_pm_chaos_next && level.bw_pm_round >= 1)
        {
            level.bw_pm_chaos_next = gettime() + bw_pm_chaos_ms();
            level bw_pm_chaos_roll();
        }
        // host tools
        if (getdvarint("bw_par_doors", level.bw_mz) >= 1)
        {
            setdvar("bw_par_doors", "0");
            doorbuy::open_all_doorbuys();
            bw_pm_say("EVERY DOOR IS OPEN");
            setdvar("bw_pm_dbg", "doors opened");
        }
        if (getdvarint("bw_par_power", level.bw_mz) >= 1)
        {
            setdvar("bw_par_power", "0");
            electric_power_switch::force_turn_power(1);
            bw_pm_say("THE POWER IS ON");
            setdvar("bw_pm_dbg", "power on");
        }
        // round modifier: MAX AMMO EVERY 30 SECONDS
        if (level.bw_pm_mod_id == "maxammo" && gettime() >= level.bw_pm_ma_next)
        {
            level.bw_pm_ma_next = gettime() + 30000;
            level bw_pm_all_ammo();
        }
        level bw_pm_speed();
        // FEAST meter for the HUD
        level.bw_pm_ft = "";
        if (level.bw_pm_on && getdvarint("bw_par_event", level.bw_mz) == 1)
        {
            level.bw_pm_ft = "" + level.bw_pm_feast + "/" + level.bw_pm_feast_goal;
        }
        if (level.bw_pm_ft != level.bw_pm_last_feast)
        {
            level.bw_pm_last_feast = level.bw_pm_ft;
            setdvar("bw_par_feast", level.bw_pm_ft);
        }
    }
}

bw_pm_chaos_ms()
{
    level.bw_pm_cs = getdvarint("bw_par_chaos_s", 30);
    if (!isdefined(level.bw_pm_cs) || level.bw_pm_cs < 10)
    {
        level.bw_pm_cs = 30;
    }
    if (level.bw_pm_cs > 300)
    {
        level.bw_pm_cs = 300;
    }
    return level.bw_pm_cs * 1000;
}

// zombie speed: a CHAOS sprint / slow window, FASTER EVERY KILL tiers, the SPRINTERS round modifier
bw_pm_speed()
{
    level.bw_pm_want = undefined;
    if (level.bw_pm_faster && level.bw_pm_fk_tier >= 1)
    {
        level.bw_pm_want = "run";
        if (level.bw_pm_fk_tier >= 2)
        {
            level.bw_pm_want = "sprint";
        }
        if (level.bw_pm_fk_tier >= 3)
        {
            level.bw_pm_want = "super_sprint";
        }
    }
    if (level.bw_pm_mod_id == "sprint")
    {
        level.bw_pm_want = "super_sprint";
    }
    if (gettime() < level.bw_pm_hz_until && isdefined(level.bw_pm_hz_kind))
    {
        level.bw_pm_want = level.bw_pm_hz_kind;
    }
    level.bw_pm_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_pm_zl))
    {
        return;
    }
    for (level.bw_pm_zi = level.bw_mz; level.bw_pm_zi < level.bw_pm_zl.size; level.bw_pm_zi++)
    {
        level.bw_pm_z = level.bw_pm_zl[level.bw_pm_zi];
        if (!isdefined(level.bw_pm_z) || !isalive(level.bw_pm_z) || !(level.bw_pm_z.aicategory === "normal"))
        {
            continue;
        }
        if (isdefined(level.bw_pm_want))
        {
            if (isdefined(level.bw_pm_z.bw_pm_spd) && level.bw_pm_z.bw_pm_spd == level.bw_pm_want)
            {
                continue;
            }
            level.bw_pm_z.bw_pm_spd = level.bw_pm_want;
            level.bw_pm_z zombie_utils::function_a8ce00e0448cb6f0(level.bw_pm_want, "bw_pm_speed", 185);
        }
        else if (isdefined(level.bw_pm_z.bw_pm_spd))
        {
            level.bw_pm_z.bw_pm_spd = undefined;
            level.bw_pm_z zombie_utils::function_a8ce00e0448cb6f0(undefined, "bw_pm_speed");
        }
    }
}

// ---------------------------------------------------------------- each new round
bw_pm_round_start()
{
    setdvar("bw_pm_dbg", "round " + level.bw_pm_round);
    level.bw_pm_fk = level.bw_mz;
    level.bw_pm_fk_tier = level.bw_mz;
    // FEAST: the top killer of the round that ended gets 1000
    if (level.bw_pm_on && getdvarint("bw_par_event", level.bw_mz) == 1 && isdefined(level.players))
    {
        level.bw_pm_top = undefined;
        level.bw_pm_topk = level.bw_mz;
        for (level.bw_pm_ti = level.bw_mz; level.bw_pm_ti < level.players.size; level.bw_pm_ti++)
        {
            level.bw_pm_tp = level.players[level.bw_pm_ti];
            if (isdefined(level.bw_pm_tp) && isplayer(level.bw_pm_tp) && isdefined(level.bw_pm_tp.bw_pm_rk))
            {
                if (level.bw_pm_tp.bw_pm_rk > level.bw_pm_topk)
                {
                    level.bw_pm_topk = level.bw_pm_tp.bw_pm_rk;
                    level.bw_pm_top = level.bw_pm_tp;
                }
                level.bw_pm_tp.bw_pm_rk = level.bw_mz;
            }
        }
        if (isdefined(level.bw_pm_top) && level.players.size >= 2)
        {
            level.bw_pm_top currency::add_currency_amount(#"essence", 1000, #"bw_pm_bonus");
            bw_pm_say("FEAST: top killer of the round +1000 (" + level.bw_pm_topk + " kills)");
        }
        if (level.bw_pm_round >= 5 && (level.bw_pm_round % 5) < 1)
        {
            bw_pm_say("GOBBLE ROUND: the FEAST meter fills twice as fast!");
        }
        else if (level.bw_pm_round == 1)
        {
            bw_pm_say("FEAST: every kill fills the FEAST meter. Fill it together for a feast!");
        }
    }
    // the last round modifier ends, a new one may start
    level bw_pm_rm_end();
    level.bw_pm_rmv = getdvarint("bw_par_roundmods", level.bw_mz);
    if (level.bw_pm_on && level.bw_pm_rmv >= 1 && level.bw_pm_rmv <= 3)
    {
        level bw_pm_rm_start(level.bw_pm_rmv);
    }
    // GUM GAME
    if (level.bw_pm_on && getdvarint("bw_par_gumgame", level.bw_mz) >= 1 && isdefined(level.players))
    {
        for (level.bw_pm_gi = level.bw_mz; level.bw_pm_gi < level.players.size; level.bw_pm_gi++)
        {
            level.bw_pm_gp = level.players[level.bw_pm_gi];
            if (isdefined(level.bw_pm_gp) && isplayer(level.bw_pm_gp) && isalive(level.bw_pm_gp))
            {
                level.bw_pm_gp bw_pm_give_gum();
            }
        }
    }
    // tester: a power-up at the host's feet every round
    level.bw_pm_pur = getdvarint("bw_par_pu_round", level.bw_mz);
    if (level.bw_pm_on && level.bw_pm_pur >= 1 && level.bw_pm_pur <= level.bw_pm_pus.size)
    {
        level.bw_pm_h = bw_pm_host();
        if (isdefined(level.bw_pm_h))
        {
            level thread powerups::powerup_drop(level.bw_pm_pus[level.bw_pm_pur - 1], level.bw_pm_h.origin + (0, 0, 40));
        }
    }
}

// ---------------------------------------------------------------- ROUND MODIFIERS
bw_pm_rm_start(mix)
{
    level.bw_pm_mix = mix;
    level.bw_pm_pool = [];
    for (level.bw_pm_ri = level.bw_mz; level.bw_pm_ri < level.bw_pm_rm_id.size; level.bw_pm_ri++)
    {
        if (level.bw_pm_mix == 2 || level.bw_pm_rm_gd[level.bw_pm_ri] == level.bw_pm_mix || (level.bw_pm_mix == 3 && level.bw_pm_rm_gd[level.bw_pm_ri] == 2))
        {
            level.bw_pm_pool[level.bw_pm_pool.size] = level.bw_pm_ri;
        }
    }
    if (level.bw_pm_pool.size < 1)
    {
        return;
    }
    level.bw_pm_pick = level.bw_pm_pool[randomint(level.bw_pm_pool.size)];
    level.bw_pm_mod_id = level.bw_pm_rm_id[level.bw_pm_pick];
    level.bw_pm_mod = level.bw_pm_rm_nm[level.bw_pm_pick];
    setdvar("bw_par_mod", level.bw_pm_mod);
    setdvar("bw_pm_dbg", "round modifier: " + level.bw_pm_mod_id);
    if (level.bw_pm_rm_gd[level.bw_pm_pick] == 1)
    {
        bw_pm_say("^2ROUND MODIFIER: ^7" + level.bw_pm_mod);
    }
    else
    {
        bw_pm_say("^1ROUND MODIFIER: ^7" + level.bw_pm_mod);
    }
    level.bw_pm_drop_ch = level.bw_mz;
    if (level.bw_pm_mod_id == "drops2")
    {
        level.bw_pm_drop_ch = 4;
    }
    if (level.bw_pm_mod_id == "drops3")
    {
        level.bw_pm_drop_ch = 8;
    }
    if (level.bw_pm_mod_id == "maxammo")
    {
        level.bw_pm_ma_next = gettime() + 30000;
    }
    if (level.bw_pm_mod_id == "firesale")
    {
        level.bw_pm_h = bw_pm_host();
        if (isdefined(level.bw_pm_h))
        {
            level thread powerups::powerup_drop("fire_sale", level.bw_pm_h.origin + (0, 0, 40));
        }
    }
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_pm_mi = level.bw_mz; level.bw_pm_mi < level.players.size; level.bw_pm_mi++)
    {
        level.bw_pm_mp = level.players[level.bw_pm_mi];
        if (!isdefined(level.bw_pm_mp) || !isplayer(level.bw_pm_mp))
        {
            continue;
        }
        level.bw_pm_mp.bw_pm_owed = level.bw_mz;
        if (level.bw_pm_mod_id == "free_perk" && isalive(level.bw_pm_mp))
        {
            level.bw_pm_mp zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        }
        if (level.bw_pm_mod_id == "lose_half")
        {
            level.bw_pm_mp.bw_pm_have = level.bw_pm_mp currency::get_currency_amount(#"essence");
            if (isdefined(level.bw_pm_mp.bw_pm_have) && level.bw_pm_mp.bw_pm_have >= 2)
            {
                level.bw_pm_mp currency::sub_currency_amount(#"essence", int(level.bw_pm_mp.bw_pm_have / 2));
            }
        }
    }
}

bw_pm_rm_end()
{
    if (level.bw_pm_mod_id == "")
    {
        return;
    }
    // NO POINTS THIS ROUND: what was earned is taken back now
    if (level.bw_pm_mod_id == "no_points" && isdefined(level.players))
    {
        for (level.bw_pm_ei = level.bw_mz; level.bw_pm_ei < level.players.size; level.bw_pm_ei++)
        {
            level.bw_pm_ep = level.players[level.bw_pm_ei];
            if (isdefined(level.bw_pm_ep) && isplayer(level.bw_pm_ep) && isdefined(level.bw_pm_ep.bw_pm_owed) && level.bw_pm_ep.bw_pm_owed >= 1)
            {
                level.bw_pm_ep.bw_pm_have = level.bw_pm_ep currency::get_currency_amount(#"essence");
                level.bw_pm_ep.bw_pm_take = int(level.bw_pm_ep.bw_pm_owed);
                if (isdefined(level.bw_pm_ep.bw_pm_have) && level.bw_pm_ep.bw_pm_take > level.bw_pm_ep.bw_pm_have)
                {
                    level.bw_pm_ep.bw_pm_take = level.bw_pm_ep.bw_pm_have;
                }
                if (level.bw_pm_ep.bw_pm_take >= 1)
                {
                    level.bw_pm_ep currency::sub_currency_amount(#"essence", level.bw_pm_ep.bw_pm_take);
                }
                level.bw_pm_ep.bw_pm_owed = level.bw_mz;
            }
        }
    }
    setdvar("bw_pm_dbg", "round modifier ended: " + level.bw_pm_mod_id);
    level.bw_pm_mod_id = "";
    level.bw_pm_mod = "";
    level.bw_pm_drop_ch = level.bw_mz;
    setdvar("bw_par_mod", "");
}

// ---------------------------------------------------------------- CHAOS: one event every bw_par_chaos_s seconds
bw_pm_chaos_roll()
{
    // weights after sheets/mutators.json (BO3): powerup 3, gum 2, sprint 2, slow 2, points 2, ammo 2, kill near 2,
    // every powerup 1, socialism 1, capitalism 1, broke 1, invincible 2, change places 1
    level.bw_pm_cr = randomint(22);
    if (level.bw_pm_cr < 3)
    {
        level.bw_pm_h = bw_pm_random_player();
        if (isdefined(level.bw_pm_h))
        {
            level thread powerups::powerup_drop(level.bw_pm_pus[randomint(level.bw_pm_pus.size)], level.bw_pm_h.origin + (0, 0, 40));
        }
        bw_pm_say("^3CHAOS: ^7a power-up falls at someone's feet");
    }
    else if (level.bw_pm_cr < 5)
    {
        for (level.bw_pm_ci = level.bw_mz; level.bw_pm_ci < level.players.size; level.bw_pm_ci++)
        {
            if (isdefined(level.players[level.bw_pm_ci]) && isalive(level.players[level.bw_pm_ci]))
            {
                level.players[level.bw_pm_ci] bw_pm_give_gum();
            }
        }
        bw_pm_say("^3CHAOS: ^7everyone gets a random gum");
    }
    else if (level.bw_pm_cr < 7)
    {
        level.bw_pm_hz_kind = "super_sprint";
        level.bw_pm_hz_until = gettime() + 10000;
        bw_pm_say("^3CHAOS: ^7the horde sprints for 10 seconds");
    }
    else if (level.bw_pm_cr < 9)
    {
        level.bw_pm_hz_kind = "walk";
        level.bw_pm_hz_until = gettime() + 10000;
        bw_pm_say("^3CHAOS: ^7the horde slows down for 10 seconds");
    }
    else if (level.bw_pm_cr < 11)
    {
        for (level.bw_pm_ci = level.bw_mz; level.bw_pm_ci < level.players.size; level.bw_pm_ci++)
        {
            if (isdefined(level.players[level.bw_pm_ci]))
            {
                level.players[level.bw_pm_ci] currency::add_currency_amount(#"essence", 500, #"bw_pm_bonus");
            }
        }
        bw_pm_say("^3CHAOS: ^7500 Essence for everyone");
    }
    else if (level.bw_pm_cr < 13)
    {
        level bw_pm_all_ammo();
        bw_pm_say("^3CHAOS: ^7everyone's guns refilled");
    }
    else if (level.bw_pm_cr < 15)
    {
        level.bw_pm_killed = level.bw_mz;
        level.bw_pm_kl = getaiarray(zm_utility::get_zombie_team());
        if (isdefined(level.bw_pm_kl))
        {
            for (level.bw_pm_ki = level.bw_mz; level.bw_pm_ki < level.bw_pm_kl.size; level.bw_pm_ki++)
            {
                level.bw_pm_kz = level.bw_pm_kl[level.bw_pm_ki];
                if (!isdefined(level.bw_pm_kz) || !isalive(level.bw_pm_kz) || !(level.bw_pm_kz.aicategory === "normal"))
                {
                    continue;
                }
                for (level.bw_pm_kj = level.bw_mz; level.bw_pm_kj < level.players.size; level.bw_pm_kj++)
                {
                    if (isdefined(level.players[level.bw_pm_kj]) && isalive(level.players[level.bw_pm_kj]) && distance(level.players[level.bw_pm_kj].origin, level.bw_pm_kz.origin) < 700)
                    {
                        level.bw_pm_kz kill();
                        level.bw_pm_killed = level.bw_pm_killed + 1;
                        break;
                    }
                }
            }
        }
        bw_pm_say("^3CHAOS: ^7every zombie near you dies (" + level.bw_pm_killed + ")");
    }
    else if (level.bw_pm_cr < 16)
    {
        level.bw_pm_h = bw_pm_host();
        if (isdefined(level.bw_pm_h))
        {
            for (level.bw_pm_ci = level.bw_mz; level.bw_pm_ci < level.bw_pm_pus.size; level.bw_pm_ci++)
            {
                level thread powerups::powerup_drop(level.bw_pm_pus[level.bw_pm_ci], level.bw_pm_h.origin + (randomintrange(-120, 120), randomintrange(-120, 120), 40));
            }
        }
        bw_pm_say("^3CHAOS: ^7SPAWN EVERY POWER-UP!");
    }
    else if (level.bw_pm_cr < 17)
    {
        // socialism: everyone's Essence shared out evenly
        level.bw_pm_sum = level.bw_mz;
        level.bw_pm_n = level.bw_mz;
        for (level.bw_pm_ci = level.bw_mz; level.bw_pm_ci < level.players.size; level.bw_pm_ci++)
        {
            if (isdefined(level.players[level.bw_pm_ci]))
            {
                level.bw_pm_one = level.players[level.bw_pm_ci] currency::get_currency_amount(#"essence");
                if (isdefined(level.bw_pm_one))
                {
                    level.bw_pm_sum = level.bw_pm_sum + level.bw_pm_one;
                    level.bw_pm_n = level.bw_pm_n + 1;
                }
            }
        }
        if (level.bw_pm_n >= 1)
        {
            level.bw_pm_avg = int(level.bw_pm_sum / level.bw_pm_n);
            for (level.bw_pm_ci = level.bw_mz; level.bw_pm_ci < level.players.size; level.bw_pm_ci++)
            {
                if (isdefined(level.players[level.bw_pm_ci]))
                {
                    level.players[level.bw_pm_ci] currency::set_currency_amount(#"essence", level.bw_pm_avg);
                }
            }
        }
        bw_pm_say("^3CHAOS: ^7SOCIALISM! everyone's Essence shared out evenly");
    }
    else if (level.bw_pm_cr < 18)
    {
        for (level.bw_pm_ci = level.bw_mz; level.bw_pm_ci < level.players.size; level.bw_pm_ci++)
        {
            level.bw_pm_cp = level.players[level.bw_pm_ci];
            if (isdefined(level.bw_pm_cp))
            {
                level.bw_pm_cp.bw_pm_have = level.bw_pm_cp currency::get_currency_amount(#"essence");
                if (level.bw_pm_cp.bw_pm_have > 5000)
                {
                    level.bw_pm_cp.bw_pm_have = 5000;
                }
                if (level.bw_pm_cp.bw_pm_have >= 1)
                {
                    level.bw_pm_cp currency::add_currency_amount(#"essence", level.bw_pm_cp.bw_pm_have, #"bw_pm_bonus");
                }
            }
        }
        bw_pm_say("^3CHAOS: ^7CAPITALISM! everyone's Essence doubled (up to 5000 more)");
    }
    else if (level.bw_pm_cr < 19)
    {
        level.bw_pm_cp = bw_pm_random_player();
        if (isdefined(level.bw_pm_cp))
        {
            level.bw_pm_cp.bw_pm_have = level.bw_pm_cp currency::get_currency_amount(#"essence");
            if (level.bw_pm_cp.bw_pm_have >= 4)
            {
                level.bw_pm_cp currency::sub_currency_amount(#"essence", int(level.bw_pm_cp.bw_pm_have / 4));
            }
            level.bw_pm_cp iprintlnbold("^1CHAOS: ^7I'M BROKE! you lose a quarter of your Essence");
        }
    }
    else if (level.bw_pm_cr < 21)
    {
        level.bw_pm_inv_until = gettime() + 10000;
        bw_pm_say("^3CHAOS: ^7INVINCIBILITY! nobody is hurt for 10 seconds");
    }
    else
    {
        // change places: two players swap spots (solo: a power-up instead)
        if (level.players.size >= 2)
        {
            level.bw_pm_a = level.players[randomint(level.players.size)];
            level.bw_pm_b = level.players[randomint(level.players.size)];
            if (isdefined(level.bw_pm_a) && isdefined(level.bw_pm_b) && level.bw_pm_a != level.bw_pm_b && isalive(level.bw_pm_a) && isalive(level.bw_pm_b))
            {
                level.bw_pm_apos = level.bw_pm_a.origin;
                level.bw_pm_a setorigin(level.bw_pm_b.origin);
                level.bw_pm_b setorigin(level.bw_pm_apos);
                bw_pm_say("^3CHAOS: ^7CHANGE PLACES!");
                return;
            }
        }
        level.bw_pm_h = bw_pm_host();
        if (isdefined(level.bw_pm_h))
        {
            level thread powerups::powerup_drop("full_ammo", level.bw_pm_h.origin + (0, 0, 40));
        }
        bw_pm_say("^3CHAOS: ^7a Max Ammo");
    }
}

bw_pm_random_player()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return undefined;
    }
    level.bw_pm_rp = level.players[randomint(level.players.size)];
    if (isdefined(level.bw_pm_rp) && isalive(level.bw_pm_rp))
    {
        return level.bw_pm_rp;
    }
    return bw_pm_host();
}

bw_pm_all_ammo()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_pm_ai = level.bw_mz; level.bw_pm_ai < level.players.size; level.bw_pm_ai++)
    {
        level.bw_pm_ap = level.players[level.bw_pm_ai];
        if (!isdefined(level.bw_pm_ap) || !isalive(level.bw_pm_ap))
        {
            continue;
        }
        level.bw_pm_ap.bw_pm_wl = level.bw_pm_ap getweaponslistprimaries();
        if (!isdefined(level.bw_pm_ap.bw_pm_wl))
        {
            continue;
        }
        for (level.bw_pm_aj = level.bw_mz; level.bw_pm_aj < level.bw_pm_ap.bw_pm_wl.size; level.bw_pm_aj++)
        {
            level.bw_pm_ap givemaxammo(level.bw_pm_ap.bw_pm_wl[level.bw_pm_aj]);
        }
    }
}

// ---------------------------------------------------------------- GobbleGums (Forge Tools' own way: level.bgb + set_action_slot)
bw_pm_gum_pool()
{
    if (isdefined(level.bw_pm_gums))
    {
        return;
    }
    level.bw_pm_gums = [];
    if (!isdefined(level.bgb) || !isdefined(level.gobblegums))
    {
        return;
    }
    level.bw_pm_gk = getarraykeys(level.bgb);
    for (level.bw_pm_gj = level.bw_mz; level.bw_pm_gj < level.bw_pm_gk.size; level.bw_pm_gj++)
    {
        level.bw_pm_gn = level.bw_pm_gk[level.bw_pm_gj];
        if (level.bw_pm_gn == "none" || level.bw_pm_gn == "empty" || level.bw_pm_gn == "weapon_null" || level.bw_pm_gn == "mr_peeks")
        {
            continue;
        }
        if (!isdefined(level.bgb[level.bw_pm_gn]) || !isdefined(level.bgb[level.bw_pm_gn].name) || istrue(level.bgb[level.bw_pm_gn].banned))
        {
            continue;
        }
        level.bw_pm_gh = getxhash(level.bw_pm_gn);
        if (isdefined(level.gobblegums[level.bw_pm_gh]) && isdefined(level.gobblegums[level.bw_pm_gh].index))
        {
            level.bw_pm_gums[level.bw_pm_gums.size] = level.bw_pm_gn;
        }
    }
    setdvar("bw_pm_dbg", "gum pool " + level.bw_pm_gums.size);
}

// self = player: one random gum into the first empty slot (full slots: nothing)
bw_pm_give_gum()
{
    level bw_pm_gum_pool();
    if (level.bw_pm_gums.size < 1 || !isdefined(self.var_b02f6e7abbbc8a84))
    {
        return;
    }
    self.bw_pm_slot = undefined;
    for (self.bw_pm_gs = 1; self.bw_pm_gs <= 3; self.bw_pm_gs++)
    {
        // empty = no gum name in Forge Tools' slot table (var_b02f... = the names, var_f1dc... = a slot in use)
        if (isdefined(self.var_f1dccd054c74a27e) && istrue(self.var_f1dccd054c74a27e[self.bw_pm_gs]))
        {
            continue;
        }
        if (!isdefined(self.var_b02f6e7abbbc8a84[self.bw_pm_gs]) || self.var_b02f6e7abbbc8a84[self.bw_pm_gs] == "none" || self.var_b02f6e7abbbc8a84[self.bw_pm_gs] == #"none")
        {
            self.bw_pm_slot = self.bw_pm_gs;
            break;
        }
    }
    if (!isdefined(self.bw_pm_slot))
    {
        return;
    }
    self.bw_pm_gname = level.bw_pm_gums[randomint(level.bw_pm_gums.size)];
    self bgb::set_action_slot(self.bw_pm_slot, self.bw_pm_gname, 1, level.bw_mz);
    if (isdefined(self.var_b02f6e7abbbc8a84[self.bw_pm_slot]))
    {
        self setclientomnvar("ui_gobblegum_slot_acquired_notify", self.bw_pm_slot);
    }
}

// ---------------------------------------------------------------- damage to zombies (self = zombie)
bw_pm_on_damage(dmg_struct)
{
    self.bw_pm_ds = dmg_struct;
    if (!isdefined(self.bw_pm_ds) || !isdefined(self.bw_pm_ds.idamage))
    {
        return -1;
    }
    if (level.bw_pm_mod_id == "")
    {
        return self.bw_pm_ds.idamage;
    }
    self.bw_pm_atk = self.bw_pm_ds.eattacker;
    if (isdefined(self.bw_pm_atk) && !isplayer(self.bw_pm_atk) && isdefined(self.bw_pm_atk.owner) && isplayer(self.bw_pm_atk.owner))
    {
        self.bw_pm_atk = self.bw_pm_atk.owner;
    }
    if (!isdefined(self.bw_pm_atk) || !isplayer(self.bw_pm_atk))
    {
        return self.bw_pm_ds.idamage;
    }
    self.bw_pm_mod = self.bw_pm_ds.smeansofdeath;
    if (!isdefined(self.bw_pm_mod))
    {
        self.bw_pm_mod = "MOD_UNKNOWN";
    }
    if (level.bw_pm_mod_id == "insta" && self.aicategory === "normal" && isdefined(self.health))
    {
        return self.health + 100;
    }
    if (level.bw_pm_mod_id == "health2")
    {
        self.bw_pm_out = int(self.bw_pm_ds.idamage * 0.5);
        if (self.bw_pm_out < 1)
        {
            self.bw_pm_out = 1;
        }
        return self.bw_pm_out;
    }
    if (level.bw_pm_mod_id == "no_melee" && self.bw_pm_mod == "MOD_MELEE")
    {
        return level.bw_mz;
    }
    if (level.bw_pm_mod_id == "heads" && self.bw_pm_mod != "MOD_MELEE" && utility::isbulletdamage(self.bw_pm_mod))
    {
        self.bw_pm_loc = self.bw_pm_ds.shitloc;
        if (!isdefined(self.bw_pm_loc) || !(self.bw_pm_loc == "head" || self.bw_pm_loc == "helmet" || self.bw_pm_loc == "neck"))
        {
            return level.bw_mz;
        }
    }
    return self.bw_pm_ds.idamage;
}

// ---------------------------------------------------------------- kills (self = the AI)
bw_pm_on_killed(params)
{
    level.bw_pm_kp = params;
    if (!isdefined(self) || !isdefined(level.bw_pm_kp) || !level.bw_pm_on)
    {
        return;
    }
    level.bw_pm_kpos = self.origin;
    level.bw_pm_katk = level.bw_pm_kp.eattacker;
    if (isdefined(level.bw_pm_katk) && !isplayer(level.bw_pm_katk) && isdefined(level.bw_pm_katk.owner) && isplayer(level.bw_pm_katk.owner))
    {
        level.bw_pm_katk = level.bw_pm_katk.owner;
    }
    // FASTER EVERY KILL: 10 kills = runners, 25 = sprinters, 45 = super sprinters (back to normal each round)
    if (level.bw_pm_faster)
    {
        level.bw_pm_fk = level.bw_pm_fk + 1;
        level.bw_pm_ft2 = level.bw_mz;
        if (level.bw_pm_fk >= 10)
        {
            level.bw_pm_ft2 = 1;
        }
        if (level.bw_pm_fk >= 25)
        {
            level.bw_pm_ft2 = 2;
        }
        if (level.bw_pm_fk >= 45)
        {
            level.bw_pm_ft2 = 3;
        }
        if (level.bw_pm_ft2 != level.bw_pm_fk_tier)
        {
            level.bw_pm_fk_tier = level.bw_pm_ft2;
            bw_pm_say("^3FASTER EVERY KILL: ^7the horde speeds up (" + level.bw_pm_fk_tier + "/3)");
        }
    }
    // round modifier extra drops
    if (level.bw_pm_drop_ch >= 1 && isdefined(level.bw_pm_kpos) && randomint(100) < level.bw_pm_drop_ch)
    {
        level thread powerups::powerup_drop(level.bw_pm_pus[randomint(level.bw_pm_pus.size)], level.bw_pm_kpos + (0, 0, 40));
    }
    // FEAST meter
    if (getdvarint("bw_par_event", level.bw_mz) == 1 && isdefined(level.bw_pm_katk) && isplayer(level.bw_pm_katk))
    {
        if (!isdefined(level.bw_pm_katk.bw_pm_rk))
        {
            level.bw_pm_katk.bw_pm_rk = level.bw_mz;
        }
        level.bw_pm_katk.bw_pm_rk = level.bw_pm_katk.bw_pm_rk + 1;
        level.bw_pm_add = 1;
        if (level.bw_pm_kp.smeansofdeath === "MOD_MELEE")
        {
            level.bw_pm_add = 3;
        }
        if (level.bw_pm_round >= 5 && (level.bw_pm_round % 5) < 1)
        {
            level.bw_pm_add = level.bw_pm_add * 2;
        }
        level.bw_pm_feast = level.bw_pm_feast + level.bw_pm_add;
        if (level.bw_pm_feast >= level.bw_pm_feast_goal)
        {
            level.bw_pm_feast = level.bw_mz;
            level thread bw_pm_feast_time();
        }
    }
}

bw_pm_feast_time()
{
    bw_pm_say("^3FEAST TIME! ^7+1500 Essence, full health and a Max Ammo for everyone");
    for (level.bw_pm_fi = level.bw_mz; level.bw_pm_fi < level.players.size; level.bw_pm_fi++)
    {
        level.bw_pm_fp = level.players[level.bw_pm_fi];
        if (!isdefined(level.bw_pm_fp) || !isplayer(level.bw_pm_fp))
        {
            continue;
        }
        level.bw_pm_fp currency::add_currency_amount(#"essence", 1500, #"bw_pm_bonus");
        if (isalive(level.bw_pm_fp) && isdefined(level.bw_pm_fp.maxhealth) && level.bw_pm_fp.maxhealth >= 1)
        {
            level.bw_pm_fp.health = level.bw_pm_fp.maxhealth;
        }
    }
    level.bw_pm_h = bw_pm_random_player();
    if (isdefined(level.bw_pm_h))
    {
        level thread powerups::powerup_drop("full_ammo", level.bw_pm_h.origin + (0, 0, 40));
    }
}

// ---------------------------------------------------------------- Essence earned (self = player)
bw_pm_on_currency(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1)
    {
        return;
    }
    if (isdefined(params.reason) && (params.reason == #"bw_pm_bonus" || params.reason == #"bw_ph_bonus"))
    {
        return;
    }
    if (level.bw_pm_mod_id == "points3")
    {
        self currency::add_currency_amount(#"essence", params.amount * 2, #"bw_pm_bonus");
    }
    else if (level.bw_pm_mod_id == "no_points")
    {
        if (!isdefined(self.bw_pm_owed))
        {
            self.bw_pm_owed = level.bw_mz;
        }
        self.bw_pm_owed = self.bw_pm_owed + params.amount;
    }
}

// ---------------------------------------------------------------- players: invincible windows, infinite ammo, FEAST revives
bw_pm_player_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_pm_running))
    {
        return;
    }
    self.bw_pm_running = 1;
    self thread bw_pm_player_loop();
}

bw_pm_player_loop()
{
    self endon(#"disconnect");
    self.bw_pm_was_down = undefined;
    for (;;)
    {
        wait 0.1;
        if (!isalive(self) || !isdefined(self.health))
        {
            continue;
        }
        // FEAST: back up from a down = +500 for you and the nearest teammate (the reviver, as near as we can tell)
        if (istrue(self.inlaststand))
        {
            self.bw_pm_was_down = 1;
            continue;
        }
        if (isdefined(self.bw_pm_was_down))
        {
            self.bw_pm_was_down = undefined;
            if (level.bw_pm_on && getdvarint("bw_par_event", level.bw_mz) == 1)
            {
                self currency::add_currency_amount(#"essence", 500, #"bw_pm_bonus");
                self.bw_pm_near = undefined;
                self.bw_pm_nd = 99999;
                for (self.bw_pm_ni = level.bw_mz; self.bw_pm_ni < level.players.size; self.bw_pm_ni++)
                {
                    self.bw_pm_np = level.players[self.bw_pm_ni];
                    if (isdefined(self.bw_pm_np) && self.bw_pm_np != self && isalive(self.bw_pm_np) && distance(self.bw_pm_np.origin, self.origin) < self.bw_pm_nd)
                    {
                        self.bw_pm_nd = distance(self.bw_pm_np.origin, self.origin);
                        self.bw_pm_near = self.bw_pm_np;
                    }
                }
                if (isdefined(self.bw_pm_near) && self.bw_pm_nd < 200)
                {
                    self.bw_pm_near currency::add_currency_amount(#"essence", 500, #"bw_pm_bonus");
                }
                self iprintln("FEAST: back up! +500");
            }
        }
        // CHAOS invincibility / INVINCIBLE round: health topped up every 0.1 s
        if ((gettime() < level.bw_pm_inv_until || level.bw_pm_mod_id == "invincible") && isdefined(self.maxhealth) && self.maxhealth >= 1)
        {
            self.health = self.maxhealth;
        }
        // INFINITE AMMO round: the held gun's magazine stays full
        if (level.bw_pm_mod_id == "ammo")
        {
            self.bw_pm_w = self getcurrentweapon();
            if (isdefined(self.bw_pm_w))
            {
                self.bw_pm_cs = weaponclipsize(self.bw_pm_w);
                if (isdefined(self.bw_pm_cs) && self.bw_pm_cs >= 1)
                {
                    self setweaponammoclip(self.bw_pm_w, self.bw_pm_cs);
                }
            }
        }
    }
}
