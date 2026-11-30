#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\common\status_effects\effect_slow;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - BO3 MODES rows LUCKY DOORS, GAMBLE POWER-UP, WEAPON TRADING, TEAM ENDING + GOAL on BO7
// (PARITY 2 helper, 11-29). Our own code, rebuilt from the BO3 texts (outbreak_lucky_doors.gsc, outbreak_ending.gsc,
// outbreak_powerups_new.gsc); nothing copied. Rows (lua\blackwing_parity2_post.lua):
//   bw_p2_lucky   1 = LUCKY DOORS: every bought door rolls a result for the buyer (nearest player to the door):
//                 good ~3 in 4 (points, a free perk, a power-up at the door, Max Armor), bad (lose 10-20% of your points,
//                 slowed 5 s, the zombies near the door sprint 10 s). The more doors bought, the better the good results
//                 and the pricier the doors still shut (+10% of their price a door, at most +100%). Hook: "doorbuy_bought".
//   bw_p2_gamble  1 = GAMBLE: one power-up grab in four is a GAMBLE for the one who grabbed it (good 60% / bad 40%)
//   bw_p2_trade   one-shot (Settings button, back to 0): 1 GIVE my held gun to the nearest teammate (within 250) |
//                 2 SWAP held guns with them. Ammo goes with the gun.
//   bw_p2_goal    TEAM GOAL: 1 50,000 | 2 100,000 | 3 250,000 Essence earned by the squad | 4 round 20 | 5 round 30 |
//                 6 round 50. Met once a match: +5000 each and a ring of power-ups round the host.
//   bw_p2_ending  1 = TEAM ENDING: the match ends 15 s after the goal is met (level notify "end_game", as Forge Tools)
// HUD (lua): bw_p2_hud_goal = "TEAM GOAL a / b" or "".
// Kronos rules: no literal 0 (level.bw_lz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2l_gsc = "loaded", bw_p2l_dbg = last step.

autoexec bw_l_init()
{
    level thread bw_l_main();
}

bw_l_main()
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
    level.bw_lz = int("0");
    level.bw_l_bought = level.bw_lz;
    level.bw_l_rolls = level.bw_lz;
    level.bw_l_earned = level.bw_lz;
    level.bw_l_goal_done = level.bw_lz;
    level.bw_l_last_hud = "";
    level.bw_l_gambles = level.bw_lz;
    level.bw_l_pus = [];
    level.bw_l_pus[level.bw_l_pus.size] = "full_ammo";
    level.bw_l_pus[level.bw_l_pus.size] = "insta_kill";
    level.bw_l_pus[level.bw_l_pus.size] = "double_points";
    level.bw_l_pus[level.bw_l_pus.size] = "free_perk";
    level.bw_l_pus[level.bw_l_pus.size] = "nuke";
    level.bw_l_pus[level.bw_l_pus.size] = "full_armor";
    setdvar("bw_p2_hud_goal", "");
    setdvar("bw_p2l_gsc", "loaded");
    setdvar("bw_p2l_dbg", "main");
    level callback::add("doorbuy_bought", &bw_l_door_bought);
    level callback::add(#"player_powerup", &bw_l_on_powerup);
    level callback::add("currency_add", &bw_l_on_currency);
    level thread bw_l_loop();
    setdvar("bw_p2l_dbg", "hooked");
}

bw_l_on()
{
    return getdvarint("bw_enabled", 1) >= 1;
}

bw_l_say(txt)
{
    level.bw_l_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_l_si = level.bw_lz; level.bw_l_si < level.players.size; level.bw_l_si++)
    {
        if (isdefined(level.players[level.bw_l_si]) && isplayer(level.players[level.bw_l_si]))
        {
            level.players[level.bw_l_si] iprintlnbold(level.bw_l_say_t);
        }
    }
}

bw_l_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_l_hi = level.bw_lz; level.bw_l_hi < level.players.size; level.bw_l_hi++)
    {
        if (isdefined(level.players[level.bw_l_hi]) && isplayer(level.players[level.bw_l_hi]) && isalive(level.players[level.bw_l_hi]))
        {
            return level.players[level.bw_l_hi];
        }
    }
    return undefined;
}

bw_l_nearest_player(org, r)
{
    level.bw_l_norg = org;
    level.bw_l_nbest = undefined;
    level.bw_l_nd = r;
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_l_ni = level.bw_lz; level.bw_l_ni < level.players.size; level.bw_l_ni++)
    {
        level.bw_l_np = level.players[level.bw_l_ni];
        if (isdefined(level.bw_l_np) && isplayer(level.bw_l_np) && isalive(level.bw_l_np) && distance(level.bw_l_np.origin, level.bw_l_norg) < level.bw_l_nd)
        {
            level.bw_l_nd = distance(level.bw_l_np.origin, level.bw_l_norg);
            level.bw_l_nbest = level.bw_l_np;
        }
    }
    return level.bw_l_nbest;
}

// ---------------------------------------------------------------- the loop (0.5 s): trade button, team goal
bw_l_loop()
{
    for (;;)
    {
        wait 0.5;
        if (!bw_l_on())
        {
            continue;
        }
        level.bw_l_tv = getdvarint("bw_p2_trade", level.bw_lz);
        if (level.bw_l_tv >= 1)
        {
            setdvar("bw_p2_trade", "0");
            level.bw_l_tr_mode = level.bw_l_tv;
            level thread bw_l_trade();
        }
        level bw_l_goal_tick();
    }
}

// ---------------------------------------------------------------- LUCKY DOORS
bw_l_door_bought(params)
{
    if (getdvarint("bw_p2_lucky", level.bw_lz) < 1 || !bw_l_on())
    {
        return;
    }
    if (!isdefined(params) || !isdefined(params.doorbuy_origin))
    {
        return;
    }
    level.bw_l_dorg = params.doorbuy_origin;
    level.bw_l_buyer = bw_l_nearest_player(level.bw_l_dorg, 600);
    level.bw_l_bought = level.bw_l_bought + 1;
    level bw_l_reprice();
    if (!isdefined(level.bw_l_buyer))
    {
        return;
    }
    level.bw_l_rolls = level.bw_l_rolls + 1;
    level.bw_l_bad = 26 - level.bw_l_bought;
    if (level.bw_l_bad < 16)
    {
        level.bw_l_bad = 16;
    }
    level.bw_l_r = randomint(100);
    if (level.bw_l_r < level.bw_l_bad)
    {
        level bw_l_door_bad();
    }
    else
    {
        level bw_l_door_good();
    }
    setdvar("bw_p2l_dbg", "lucky door " + level.bw_l_rolls + " (depth " + level.bw_l_bought + ")");
}

bw_l_door_good()
{
    // deeper = perks and power-ups likelier
    level.bw_l_g = randomint(100) + level.bw_l_bought * 3;
    if (level.bw_l_g < 45)
    {
        level.bw_l_pts = 250 * randomintrange(1, 5) + 100 * level.bw_l_bought;
        level.bw_l_buyer currency::add_currency_amount(#"essence", level.bw_l_pts, #"bw_pm_bonus");
        level.bw_l_buyer iprintlnbold("^2LUCKY DOOR: ^7+" + level.bw_l_pts + " Essence");
    }
    else if (level.bw_l_g < 70)
    {
        level thread powerups::powerup_drop(level.bw_l_pus[randomint(level.bw_l_pus.size)], level.bw_l_dorg + (0, 0, 40));
        level.bw_l_buyer iprintlnbold("^2LUCKY DOOR: ^7a power-up at the door");
    }
    else if (level.bw_l_g < 85)
    {
        level thread powerups::powerup_drop("full_armor", level.bw_l_dorg + (0, 0, 40));
        level.bw_l_buyer iprintlnbold("^2LUCKY DOOR: ^7armor at the door");
    }
    else
    {
        level.bw_l_buyer zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        level.bw_l_buyer iprintlnbold("^2LUCKY DOOR: ^7a free perk");
    }
}

bw_l_door_bad()
{
    level.bw_l_b = randomint(3);
    if (level.bw_l_b < 1)
    {
        level.bw_l_have = level.bw_l_buyer currency::get_currency_amount(#"essence");
        level.bw_l_take = int(level.bw_l_have * randomintrange(10, 21) / 100);
        if (level.bw_l_take >= 1)
        {
            level.bw_l_buyer currency::sub_currency_amount(#"essence", level.bw_l_take);
        }
        level.bw_l_buyer iprintlnbold("^1UNLUCKY DOOR: ^7-" + level.bw_l_take + " Essence");
    }
    else if (level.bw_l_b == 1)
    {
        level.bw_l_buyer effect_slow::slow("bw_p2_lucky", 0.6, 5, level.bw_l_buyer, undefined, undefined, "cold");
        level.bw_l_buyer iprintlnbold("^1UNLUCKY DOOR: ^7slowed for 5 seconds");
    }
    else
    {
        level.bw_l_sorg = level.bw_l_dorg;
        level thread bw_l_rush(level.bw_l_sorg, 900, 10);
        level.bw_l_buyer iprintlnbold("^1UNLUCKY DOOR: ^7AMBUSH! the zombies near the door sprint");
    }
}

// doors still shut cost +10% of their own price for each door bought (at most +100%)
bw_l_reprice()
{
    if (!isdefined(level.a_s_doorbuys))
    {
        return;
    }
    level.bw_l_pct = level.bw_l_bought * 10;
    if (level.bw_l_pct > 100)
    {
        level.bw_l_pct = 100;
    }
    level.bw_l_dk = getarraykeys(level.a_s_doorbuys);
    for (level.bw_l_di = level.bw_lz; level.bw_l_di < level.bw_l_dk.size; level.bw_l_di++)
    {
        level.bw_l_s = level.a_s_doorbuys[level.bw_l_dk[level.bw_l_di]];
        if (!isdefined(level.bw_l_s) || !isdefined(level.bw_l_s.script_cost))
        {
            continue;
        }
        if (isdefined(level.bw_l_s.interact) && istrue(level.bw_l_s.interact.b_doorbuy_opened))
        {
            continue;
        }
        if (!isdefined(level.bw_l_s.bw_l_base))
        {
            level.bw_l_s.bw_l_base = int(level.bw_l_s.script_cost);
        }
        if (level.bw_l_s.bw_l_base >= 1)
        {
            level.bw_l_s.script_cost = int(level.bw_l_s.bw_l_base * (100 + level.bw_l_pct) / 100);
        }
    }
}

// the zombies within r of org sprint for s seconds (the zombie_utils speed stack, as zm_blackwing_parity_modes)
bw_l_rush(org, r, s)
{
    level.bw_l_rorg = org;
    level.bw_l_rr = r;
    level.bw_l_rs = s;
    level.bw_l_rl = getaiarray(zm_utility::get_zombie_team());
    level.bw_l_rushed = [];
    if (isdefined(level.bw_l_rl))
    {
        for (level.bw_l_ri = level.bw_lz; level.bw_l_ri < level.bw_l_rl.size; level.bw_l_ri++)
        {
            level.bw_l_rz = level.bw_l_rl[level.bw_l_ri];
            if (isdefined(level.bw_l_rz) && isalive(level.bw_l_rz) && level.bw_l_rz.aicategory === "normal" && distance(level.bw_l_rz.origin, level.bw_l_rorg) < level.bw_l_rr)
            {
                level.bw_l_rz zombie_utils::function_a8ce00e0448cb6f0("super_sprint", "bw_p2_rush", 190);
                level.bw_l_rushed[level.bw_l_rushed.size] = level.bw_l_rz;
            }
        }
    }
    wait level.bw_l_rs;
    for (level.bw_l_ri = level.bw_lz; level.bw_l_ri < level.bw_l_rushed.size; level.bw_l_ri++)
    {
        if (isdefined(level.bw_l_rushed[level.bw_l_ri]) && isalive(level.bw_l_rushed[level.bw_l_ri]))
        {
            level.bw_l_rushed[level.bw_l_ri] zombie_utils::function_a8ce00e0448cb6f0(undefined, "bw_p2_rush");
        }
    }
}

// ---------------------------------------------------------------- GAMBLE
bw_l_on_powerup(params)
{
    if (getdvarint("bw_p2_gamble", level.bw_lz) < 1 || !bw_l_on() || !isdefined(params) || !isdefined(params.player) || !isplayer(params.player))
    {
        return;
    }
    if (randomint(4) >= 1)
    {
        return;
    }
    level.bw_l_gp = params.player;
    level.bw_l_gambles = level.bw_l_gambles + 1;
    level.bw_l_gr = randomint(100);
    if (level.bw_l_gr < 20)
    {
        level thread powerups::powerup_drop(level.bw_l_pus[randomint(level.bw_l_pus.size)], level.bw_l_gp.origin + (40, 40, 40));
        level.bw_l_gp iprintlnbold("^3GAMBLE: ^2another power-up!");
    }
    else if (level.bw_l_gr < 45)
    {
        level.bw_l_gp currency::add_currency_amount(#"essence", 1000, #"bw_pm_bonus");
        level.bw_l_gp iprintlnbold("^3GAMBLE: ^2+1000 Essence");
    }
    else if (level.bw_l_gr < 60)
    {
        level.bw_l_gp zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        level.bw_l_gp iprintlnbold("^3GAMBLE: ^2a free perk");
    }
    else if (level.bw_l_gr < 75)
    {
        level.bw_l_have = level.bw_l_gp currency::get_currency_amount(#"essence");
        level.bw_l_take = 500;
        if (isdefined(level.bw_l_have) && level.bw_l_take > level.bw_l_have)
        {
            level.bw_l_take = level.bw_l_have;
        }
        if (level.bw_l_take >= 1)
        {
            level.bw_l_gp currency::sub_currency_amount(#"essence", level.bw_l_take);
        }
        level.bw_l_gp iprintlnbold("^3GAMBLE: ^1-" + level.bw_l_take + " Essence");
    }
    else if (level.bw_l_gr < 90)
    {
        level.bw_l_gorg = level.bw_l_gp.origin;
        level thread bw_l_rush(level.bw_l_gorg, 1200, 10);
        level.bw_l_gp iprintlnbold("^3GAMBLE: ^1the horde sprints for 10 seconds");
    }
    else
    {
        level.bw_l_gp effect_slow::slow("bw_p2_gamble", 0.6, 5, level.bw_l_gp, undefined, undefined, "cold");
        level.bw_l_gp iprintlnbold("^3GAMBLE: ^1slowed for 5 seconds");
    }
    setdvar("bw_p2l_dbg", "gamble " + level.bw_l_gambles + " roll " + level.bw_l_gr);
}

// ---------------------------------------------------------------- WEAPON TRADING (host button)
bw_l_trade()
{
    level.bw_l_ta = bw_l_host();
    if (!isdefined(level.bw_l_ta))
    {
        return;
    }
    level.bw_l_tb = undefined;
    level.bw_l_tbd = 250;
    for (level.bw_l_ti = level.bw_lz; level.bw_l_ti < level.players.size; level.bw_l_ti++)
    {
        level.bw_l_tp = level.players[level.bw_l_ti];
        if (isdefined(level.bw_l_tp) && isplayer(level.bw_l_tp) && level.bw_l_tp != level.bw_l_ta && isalive(level.bw_l_tp) && distance(level.bw_l_tp.origin, level.bw_l_ta.origin) < level.bw_l_tbd)
        {
            level.bw_l_tbd = distance(level.bw_l_tp.origin, level.bw_l_ta.origin);
            level.bw_l_tb = level.bw_l_tp;
        }
    }
    if (!isdefined(level.bw_l_tb))
    {
        level.bw_l_ta iprintlnbold("TRADE: stand next to a teammate (within 250)");
        return;
    }
    level.bw_l_wa = level.bw_l_ta getcurrentweapon();
    if (!bw_l_tradeable(level.bw_l_wa))
    {
        level.bw_l_ta iprintlnbold("TRADE: this gun can't be traded");
        return;
    }
    level.bw_l_ca = level.bw_l_ta getweaponammoclip(level.bw_l_wa);
    level.bw_l_sa = level.bw_l_ta getweaponammostock(level.bw_l_wa);
    level.bw_l_wb = undefined;
    if (level.bw_l_tr_mode == 2)
    {
        level.bw_l_wb = level.bw_l_tb getcurrentweapon();
        if (!bw_l_tradeable(level.bw_l_wb))
        {
            level.bw_l_ta iprintlnbold("TRADE: your teammate's gun can't be traded");
            return;
        }
        level.bw_l_cb = level.bw_l_tb getweaponammoclip(level.bw_l_wb);
        level.bw_l_sb = level.bw_l_tb getweaponammostock(level.bw_l_wb);
    }
    // stream both guns in for their new owners
    level.bw_l_la = [];
    level.bw_l_la[level.bw_l_la.size] = level.bw_l_wa;
    level.bw_l_tb loadweaponsforplayer(level.bw_l_la, 1);
    if (isdefined(level.bw_l_wb))
    {
        level.bw_l_lb = [];
        level.bw_l_lb[level.bw_l_lb.size] = level.bw_l_wb;
        level.bw_l_ta loadweaponsforplayer(level.bw_l_lb, 1);
    }
    for (level.bw_l_tw = level.bw_lz; level.bw_l_tw < 30; level.bw_l_tw++)
    {
        if (level.bw_l_tb hasloadedviewweapons(level.bw_l_la))
        {
            break;
        }
        wait 0.1;
    }
    if (!isalive(level.bw_l_ta) || !isalive(level.bw_l_tb) || !level.bw_l_ta hasweapon(level.bw_l_wa))
    {
        return;
    }
    level.bw_l_ta takeweapon(level.bw_l_wa);
    if (isdefined(level.bw_l_wb))
    {
        level.bw_l_tb takeweapon(level.bw_l_wb);
    }
    else
    {
        // GIVE: a teammate already at three guns hands in the one he holds
        level.bw_l_pb = level.bw_l_tb getweaponslistprimaries();
        if (isdefined(level.bw_l_pb) && level.bw_l_pb.size >= 3)
        {
            level.bw_l_old = level.bw_l_tb getcurrentweapon();
            if (bw_l_tradeable(level.bw_l_old))
            {
                level.bw_l_tb takeweapon(level.bw_l_old);
            }
        }
    }
    wait 0.1;
    level.bw_l_tz = level.bw_lz;
    level.bw_l_tb giveweapon(level.bw_l_wa, undefined, level.bw_l_tz, -1, level.bw_l_tz);
    level.bw_l_tb setweaponammoclip(level.bw_l_wa, level.bw_l_ca);
    level.bw_l_tb setweaponammostock(level.bw_l_wa, level.bw_l_sa);
    level.bw_l_tb switchtoweapon(level.bw_l_wa);
    if (isdefined(level.bw_l_wb))
    {
        level.bw_l_ta giveweapon(level.bw_l_wb, undefined, level.bw_l_tz, -1, level.bw_l_tz);
        level.bw_l_ta setweaponammoclip(level.bw_l_wb, level.bw_l_cb);
        level.bw_l_ta setweaponammostock(level.bw_l_wb, level.bw_l_sb);
        level.bw_l_ta switchtoweapon(level.bw_l_wb);
        bw_l_say("TRADE: guns swapped");
    }
    else
    {
        level.bw_l_pa = level.bw_l_ta getweaponslistprimaries();
        if (isdefined(level.bw_l_pa) && level.bw_l_pa.size >= 1)
        {
            level.bw_l_ta switchtoweapon(level.bw_l_pa[level.bw_lz]);
        }
        bw_l_say("TRADE: gun handed over");
    }
    setdvar("bw_p2l_dbg", "trade " + level.bw_l_tr_mode);
}

bw_l_tradeable(w)
{
    level.bw_l_tw2 = w;
    if (!isdefined(level.bw_l_tw2) || !isweapon(level.bw_l_tw2) || isnullweapon(level.bw_l_tw2) || !isdefined(level.bw_l_tw2.basename))
    {
        return level.bw_lz;
    }
    if (issubstr("" + level.bw_l_tw2.basename, "_me_") || issubstr("" + level.bw_l_tw2.basename, "fists"))
    {
        return level.bw_lz;
    }
    return 1;
}

// ---------------------------------------------------------------- TEAM GOAL + TEAM ENDING
bw_l_on_currency(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1)
    {
        return;
    }
    level.bw_l_earned = level.bw_l_earned + params.amount;
}

bw_l_goal_tick()
{
    level.bw_l_gv = getdvarint("bw_p2_goal", level.bw_lz);
    level.bw_l_hud = "";
    if (level.bw_l_gv >= 1 && level.bw_l_gv <= 6 && !level.bw_l_goal_done)
    {
        level.bw_l_need = 50000;
        if (level.bw_l_gv == 2)
        {
            level.bw_l_need = 100000;
        }
        if (level.bw_l_gv == 3)
        {
            level.bw_l_need = 250000;
        }
        if (level.bw_l_gv <= 3)
        {
            level.bw_l_have_g = level.bw_l_earned;
            level.bw_l_hud = "TEAM GOAL " + level.bw_l_have_g + " / " + level.bw_l_need;
        }
        else
        {
            level.bw_l_need = 20;
            if (level.bw_l_gv == 5)
            {
                level.bw_l_need = 30;
            }
            if (level.bw_l_gv == 6)
            {
                level.bw_l_need = 50;
            }
            level.bw_l_have_g = zm_utility::get_round_number();
            if (!isdefined(level.bw_l_have_g))
            {
                level.bw_l_have_g = level.bw_lz;
            }
            level.bw_l_hud = "TEAM GOAL ROUND " + level.bw_l_have_g + " / " + level.bw_l_need;
        }
        if (level.bw_l_have_g >= level.bw_l_need)
        {
            level.bw_l_goal_done = 1;
            level.bw_l_hud = "TEAM GOAL MET";
            level thread bw_l_goal_met();
        }
    }
    else if (level.bw_l_goal_done)
    {
        level.bw_l_hud = "TEAM GOAL MET";
    }
    if (level.bw_l_hud != level.bw_l_last_hud)
    {
        level.bw_l_last_hud = level.bw_l_hud;
        setdvar("bw_p2_hud_goal", level.bw_l_hud);
    }
}

bw_l_goal_met()
{
    bw_l_say("^3TEAM GOAL MET! ^7+5000 for everyone and a ring of power-ups");
    setdvar("bw_p2l_dbg", "team goal met");
    for (level.bw_l_mi = level.bw_lz; level.bw_l_mi < level.players.size; level.bw_l_mi++)
    {
        if (isdefined(level.players[level.bw_l_mi]) && isplayer(level.players[level.bw_l_mi]))
        {
            level.players[level.bw_l_mi] currency::add_currency_amount(#"essence", 5000, #"bw_pm_bonus");
        }
    }
    level.bw_l_mh = bw_l_host();
    if (isdefined(level.bw_l_mh))
    {
        level thread powerups::powerup_drop("full_ammo", level.bw_l_mh.origin + (90, 0, 40));
        level thread powerups::powerup_drop("double_points", level.bw_l_mh.origin + (-90, 0, 40));
        level thread powerups::powerup_drop("insta_kill", level.bw_l_mh.origin + (0, 90, 40));
        level thread powerups::powerup_drop("free_perk", level.bw_l_mh.origin + (0, -90, 40));
    }
    if (getdvarint("bw_p2_ending", level.bw_lz) < 1)
    {
        return;
    }
    for (level.bw_l_ec = 15; level.bw_l_ec >= 1; level.bw_l_ec = level.bw_l_ec - 5)
    {
        bw_l_say("TEAM ENDING: the match ends in " + level.bw_l_ec + " seconds");
        wait 5;
    }
    setdvar("bw_p2l_dbg", "team ending: end_game");
    level notify(#"end_game");
}
