#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\common\status_effects\effect_slow;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;

// Blackwing Station: Outbreak - BO3 seasonal events CHRISTMAS (YULE), NEW YEAR and NIGHTMARE (Halloween) on BO7
// (PARITY 2 helper, 11-29). Our own code, rebuilt from outbreak_any_yule.gsc / outbreak_any_newyear.gsc /
// outbreak_nightmare.gsc. No new effects or HUD materials (Kronos loads none): lines in the feed, power-ups, speed and
// slow effects only. No Star Wars words (the lines also play on Thanksgiving). Each row: 0 OFF | 1 ON | 2 IN SEASON
// (the season comes from lua\blackwing_parity2_post.lua: dvar bw_p2_season = yule / newyear / halloween by the PC date).
//   bw_p2_yule      YULE GIFTS (a grab says a gift line; every 5th round each player gets a gift power-up at his feet)
//                   + YULE ROUND CALLS (a festive line at every round start). Christmas season: 1 Dec - 6 Jan.
//   bw_p2_newyear   MIDNIGHT ROUND once a match (the first round from 5): a countdown, the zombies sprint all round, at its
//                   end +2000 each and a Max Ammo; CHEER DROPS (a grab says a cheer line). Season: 30 Dec - 1 Jan.
//   bw_p2_nightmare NIGHTMARE: a flashlight battery (100) drains 1 a second, +5 a kill; flat = you stumble (slowed) until
//                   a kill; more than 600 from every teammate costs 5 health a second (never below 10; not in solo).
// HUD (lua): bw_p2_hud_night = the host's "BATTERY n%" or "".
// Kronos rules: no literal 0 (level.bw_ez = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2e_gsc = "loaded", bw_p2e_dbg = last step.

autoexec bw_e_init()
{
    level thread bw_e_main();
}

bw_e_main()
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
    level.bw_ez = int("0");
    level.bw_e_round = level.bw_ez;
    level.bw_e_midnight_done = level.bw_ez;
    level.bw_e_midnight = level.bw_ez;
    level.bw_e_tick = level.bw_ez;
    level.bw_e_last_hud = "";
    level.bw_e_gift_lines = [];
    level.bw_e_gift_lines[level.bw_e_gift_lines.size] = "A GIFT! Someone was good this year";
    level.bw_e_gift_lines[level.bw_e_gift_lines.size] = "Unwrapped! Just what you wanted";
    level.bw_e_gift_lines[level.bw_e_gift_lines.size] = "Ho ho ho - a present for you";
    level.bw_e_gift_lines[level.bw_e_gift_lines.size] = "A stocking stuffer!";
    level.bw_e_gift_lines[level.bw_e_gift_lines.size] = "Tied with a bow, just for you";
    level.bw_e_gift_lines[level.bw_e_gift_lines.size] = "Not coal this time!";
    level.bw_e_round_lines = [];
    level.bw_e_round_lines[level.bw_e_round_lines.size] = "The snow keeps falling and so do the zombies";
    level.bw_e_round_lines[level.bw_e_round_lines.size] = "Deck the halls - with the horde";
    level.bw_e_round_lines[level.bw_e_round_lines.size] = "They're making a list. You're on it";
    level.bw_e_round_lines[level.bw_e_round_lines.size] = "Warm hands, cold hearts - here they come";
    level.bw_e_round_lines[level.bw_e_round_lines.size] = "Jingle all the way to the next round";
    level.bw_e_round_lines[level.bw_e_round_lines.size] = "Silent night? Not tonight";
    level.bw_e_cheer_lines = [];
    level.bw_e_cheer_lines[level.bw_e_cheer_lines.size] = "CHEERS!";
    level.bw_e_cheer_lines[level.bw_e_cheer_lines.size] = "Happy New Year!";
    level.bw_e_cheer_lines[level.bw_e_cheer_lines.size] = "Here's to another round!";
    level.bw_e_cheer_lines[level.bw_e_cheer_lines.size] = "Out with the old, in with the horde!";
    level.bw_e_pus = [];
    level.bw_e_pus[level.bw_e_pus.size] = "full_ammo";
    level.bw_e_pus[level.bw_e_pus.size] = "insta_kill";
    level.bw_e_pus[level.bw_e_pus.size] = "double_points";
    level.bw_e_pus[level.bw_e_pus.size] = "free_perk";
    level.bw_e_pus[level.bw_e_pus.size] = "full_armor";
    level.bw_e_pus[level.bw_e_pus.size] = "bonus_points_team";
    setdvar("bw_p2_hud_night", "");
    setdvar("bw_p2e_gsc", "loaded");
    setdvar("bw_p2e_dbg", "main");
    level callback::add(#"player_powerup", &bw_e_on_powerup);
    level callback::add(#"on_ai_killed", &bw_e_on_killed);
    level thread bw_e_loop();
    setdvar("bw_p2e_dbg", "hooked");
}

// 0 off | 1 on | 2 = on in its season (bw_p2_season from the Lua side)
bw_e_feature(dv, season)
{
    level.bw_e_fdv = dv;
    level.bw_e_fseason = season;
    if (getdvarint("bw_enabled", 1) < 1)
    {
        return level.bw_ez;
    }
    level.bw_e_fv = getdvarint(level.bw_e_fdv, level.bw_ez);
    if (level.bw_e_fv == 1)
    {
        return 1;
    }
    if (level.bw_e_fv == 2 && getdvar("bw_p2_season") == level.bw_e_fseason)
    {
        return 1;
    }
    return level.bw_ez;
}

bw_e_say(txt, bold)
{
    level.bw_e_say_t = txt;
    level.bw_e_say_b = bold;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_e_si = level.bw_ez; level.bw_e_si < level.players.size; level.bw_e_si++)
    {
        if (isdefined(level.players[level.bw_e_si]) && isplayer(level.players[level.bw_e_si]))
        {
            if (level.bw_e_say_b)
            {
                level.players[level.bw_e_si] iprintlnbold(level.bw_e_say_t);
            }
            else
            {
                level.players[level.bw_e_si] iprintln(level.bw_e_say_t);
            }
        }
    }
}

// ---------------------------------------------------------------- the loop (0.25 s)
bw_e_loop()
{
    for (;;)
    {
        wait 0.25;
        level.bw_e_tick = level.bw_e_tick + 1;
        level.bw_e_yule = bw_e_feature("bw_p2_yule", "yule");
        level.bw_e_ny = bw_e_feature("bw_p2_newyear", "newyear");
        level.bw_e_night = bw_e_feature("bw_p2_nightmare", "halloween");
        level.bw_e_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_e_rn) && level.bw_e_rn >= 1 && level.bw_e_rn != level.bw_e_round)
        {
            level.bw_e_prev = level.bw_e_round;
            level.bw_e_round = level.bw_e_rn;
            level bw_e_round_start();
        }
        // MIDNIGHT ROUND: every normal zombie sprints while it runs
        if (level.bw_e_midnight)
        {
            level.bw_e_zl = getaiarray(zm_utility::get_zombie_team());
            if (isdefined(level.bw_e_zl))
            {
                for (level.bw_e_zi = level.bw_ez; level.bw_e_zi < level.bw_e_zl.size; level.bw_e_zi++)
                {
                    level.bw_e_z = level.bw_e_zl[level.bw_e_zi];
                    if (isdefined(level.bw_e_z) && isalive(level.bw_e_z) && level.bw_e_z.aicategory === "normal" && !isdefined(level.bw_e_z.bw_e_fast))
                    {
                        level.bw_e_z.bw_e_fast = 1;
                        level.bw_e_z zombie_utils::function_a8ce00e0448cb6f0("super_sprint", "bw_p2_midnight", 180);
                    }
                }
            }
        }
        // NIGHTMARE: once a second
        if ((level.bw_e_tick % 4) < 1)
        {
            level bw_e_nightmare_tick();
        }
    }
}

bw_e_round_start()
{
    // the midnight round that just ended pays out
    if (level.bw_e_midnight)
    {
        level.bw_e_midnight = level.bw_ez;
        bw_e_say("^3HAPPY NEW YEAR! ^7the midnight round is over: +2000 each and a Max Ammo", 1);
        for (level.bw_e_pi = level.bw_ez; level.bw_e_pi < level.players.size; level.bw_e_pi++)
        {
            if (isdefined(level.players[level.bw_e_pi]) && isplayer(level.players[level.bw_e_pi]) && isalive(level.players[level.bw_e_pi]))
            {
                level.players[level.bw_e_pi] currency::add_currency_amount(#"essence", 2000, #"bw_pm_bonus");
            }
        }
        level.bw_e_h = bw_e_host();
        if (isdefined(level.bw_e_h))
        {
            level thread powerups::powerup_drop("full_ammo", level.bw_e_h.origin + (0, 0, 40));
        }
        setdvar("bw_p2e_dbg", "midnight round paid");
    }
    if (level.bw_e_yule)
    {
        bw_e_say("^1YULE: ^7" + level.bw_e_round_lines[randomint(level.bw_e_round_lines.size)], level.bw_ez);
        if (level.bw_e_round >= 5 && (level.bw_e_round % 5) < 1)
        {
            bw_e_say("^1YULE: ^2a gift for everyone!", 1);
            for (level.bw_e_gi = level.bw_ez; level.bw_e_gi < level.players.size; level.bw_e_gi++)
            {
                level.bw_e_gp = level.players[level.bw_e_gi];
                if (isdefined(level.bw_e_gp) && isplayer(level.bw_e_gp) && isalive(level.bw_e_gp))
                {
                    level thread powerups::powerup_drop(level.bw_e_pus[randomint(level.bw_e_pus.size)], level.bw_e_gp.origin + (40, 0, 40));
                }
            }
        }
    }
    if (level.bw_e_ny && !level.bw_e_midnight_done && level.bw_e_round >= 5)
    {
        level.bw_e_midnight_done = 1;
        level thread bw_e_countdown();
    }
}

bw_e_countdown()
{
    for (level.bw_e_cd = 10; level.bw_e_cd >= 1; level.bw_e_cd = level.bw_e_cd - 1)
    {
        if (level.bw_e_cd == 10 || level.bw_e_cd <= 5)
        {
            bw_e_say("^3MIDNIGHT IN " + level.bw_e_cd + "...", 1);
        }
        wait 1;
    }
    level.bw_e_midnight = 1;
    bw_e_say("^3MIDNIGHT ROUND! ^7the horde sprints - survive it for bonus points", 1);
    setdvar("bw_p2e_dbg", "midnight round, round " + level.bw_e_round);
}

bw_e_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_e_hi = level.bw_ez; level.bw_e_hi < level.players.size; level.bw_e_hi++)
    {
        if (isdefined(level.players[level.bw_e_hi]) && isplayer(level.players[level.bw_e_hi]) && isalive(level.players[level.bw_e_hi]))
        {
            return level.players[level.bw_e_hi];
        }
    }
    return undefined;
}

bw_e_on_powerup(params)
{
    if (!isdefined(params) || !isdefined(params.player) || !isplayer(params.player))
    {
        return;
    }
    level.bw_e_pp = params.player;
    if (level.bw_e_yule)
    {
        level.bw_e_pp iprintln("^1YULE GIFT: ^7" + level.bw_e_gift_lines[randomint(level.bw_e_gift_lines.size)]);
    }
    if (level.bw_e_ny)
    {
        level.bw_e_pp iprintln("^3" + level.bw_e_cheer_lines[randomint(level.bw_e_cheer_lines.size)]);
    }
}

// ---------------------------------------------------------------- NIGHTMARE
bw_e_on_killed(params)
{
    if (!level.bw_e_night || !isdefined(params) || !isdefined(params.eattacker) || !isplayer(params.eattacker))
    {
        return;
    }
    level.bw_e_ka = params.eattacker;
    if (!isdefined(level.bw_e_ka.bw_e_bat))
    {
        level.bw_e_ka.bw_e_bat = 100;
    }
    level.bw_e_ka.bw_e_bat = level.bw_e_ka.bw_e_bat + 5;
    if (level.bw_e_ka.bw_e_bat > 100)
    {
        level.bw_e_ka.bw_e_bat = 100;
    }
}

bw_e_nightmare_tick()
{
    level.bw_e_hud = "";
    if (!level.bw_e_night || !isdefined(level.players))
    {
        if (level.bw_e_last_hud != "")
        {
            level.bw_e_last_hud = "";
            setdvar("bw_p2_hud_night", "");
        }
        return;
    }
    for (level.bw_e_ni = level.bw_ez; level.bw_e_ni < level.players.size; level.bw_e_ni++)
    {
        level.bw_e_np = level.players[level.bw_e_ni];
        if (!isdefined(level.bw_e_np) || !isplayer(level.bw_e_np) || !isalive(level.bw_e_np) || istrue(level.bw_e_np.inlaststand))
        {
            continue;
        }
        if (!isdefined(level.bw_e_np.bw_e_bat))
        {
            level.bw_e_np.bw_e_bat = 100;
            level.bw_e_np iprintlnbold("^1NIGHTMARE: ^7kills charge your flashlight - keep it lit and stay near your team");
        }
        if (level.bw_e_round >= 1 && level.bw_e_np.bw_e_bat >= 1)
        {
            level.bw_e_np.bw_e_bat = level.bw_e_np.bw_e_bat - 1;
        }
        if (level.bw_e_np.bw_e_bat < 1)
        {
            if (!isdefined(level.bw_e_np.bw_e_dark))
            {
                level.bw_e_np.bw_e_dark = 1;
                level.bw_e_np iprintlnbold("^1YOUR FLASHLIGHT IS DEAD: ^7a kill recharges it");
            }
            level.bw_e_np effect_slow::slow("bw_p2_nightmare", 0.6, 1.2, level.bw_e_np, undefined, undefined, "cold");
        }
        else
        {
            level.bw_e_np.bw_e_dark = undefined;
        }
        // alone in the dark: health drain (never in solo, never below 10)
        if (level.players.size >= 2 && isdefined(level.bw_e_np.health) && level.bw_e_np.health > 10)
        {
            level.bw_e_alone = 1;
            for (level.bw_e_nj = level.bw_ez; level.bw_e_nj < level.players.size; level.bw_e_nj++)
            {
                level.bw_e_nq = level.players[level.bw_e_nj];
                if (isdefined(level.bw_e_nq) && level.bw_e_nq != level.bw_e_np && isalive(level.bw_e_nq) && distance(level.bw_e_nq.origin, level.bw_e_np.origin) < 600)
                {
                    level.bw_e_alone = level.bw_ez;
                    break;
                }
            }
            if (level.bw_e_alone)
            {
                level.bw_e_np.health = level.bw_e_np.health - 5;
                if (level.bw_e_np.health < 10)
                {
                    level.bw_e_np.health = 10;
                }
            }
        }
        if (level.bw_e_ni < 1)
        {
            level.bw_e_hud = "BATTERY " + level.bw_e_np.bw_e_bat + "%";
        }
    }
    if (level.bw_e_hud != level.bw_e_last_hud)
    {
        level.bw_e_last_hud = level.bw_e_hud;
        setdvar("bw_p2_hud_night", level.bw_e_hud);
    }
}
