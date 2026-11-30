#using scripts\common\utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;

// Blackwing Station: Outbreak — Mod Menu Backend v1.1 (BO7 Kronos)
// Works with mods/blackwing_menu/lua/blackwing_menu_post.lua (press F7 to open).
// Kronos GSC note: never rely on local variables across wait; store state on level / self.

autoexec bw_menu_init()
{
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81(#"player_spawned", &bw_menu_player_spawned);
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81("on_round_start", &bw_menu_round_start);
    level thread bw_menu_main();
}

bw_menu_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;

    // 11-29 MENU FIX: a literal 0 comes out undefined in this Kronos build (GetZero), so zeros are int("0") and
    // "> 0" tests are ">= 1" / "<= -1" (career counters were undefined + 1, XP multiplier never applied).
    level.bw_total_rounds = int("0");
    level.bw_best_round = int("0");
    level.bw_matches = int("0");
    level.bw_last_cmd = "";

    if (nengine_store_load("blackwing", "career"))
    {
        if (isdefined(nengine_store_get("blackwing", "best_round")) && nengine_store_get("blackwing", "best_round") >= 1)
        {
            level.bw_best_round = nengine_store_get("blackwing", "best_round");
        }
        if (isdefined(nengine_store_get("blackwing", "total_rounds")) && nengine_store_get("blackwing", "total_rounds") >= 1)
        {
            level.bw_total_rounds = nengine_store_get("blackwing", "total_rounds");
        }
        if (isdefined(nengine_store_get("blackwing", "matches")) && nengine_store_get("blackwing", "matches") >= 1)
        {
            level.bw_matches = nengine_store_get("blackwing", "matches");
        }
    }

    if (getdvarint("bw_enabled", -1) <= -1)
    {
        setdvar("bw_enabled", "1");
    }
    if (getdvarint("bw_xp_mult", -1) < 1)
    {
        setdvar("bw_xp_mult", "2");
    }
    if (getdvarint("bw_godmode", -1) <= -1)
    {
        setdvar("bw_godmode", "0");
    }
    if (getdvarint("bw_ignoreme", -1) <= -1)
    {
        setdvar("bw_ignoreme", "0");
    }
    if (getdvarint("bw_inf_ammo", -1) <= -1)
    {
        setdvar("bw_inf_ammo", "0");
    }
    if (getdvar("bw_speed") == "")
    {
        setdvar("bw_speed", "1.0");
    }
    if (getdvarint("bw_force_jump", -1) <= -1)
    {
        setdvar("bw_force_jump", "0");
    }
    if (getdvarint("bw_melee_wonder", -1) <= -1)
    {
        setdvar("bw_melee_wonder", "1");
    }
    if (getdvarint("bw_knife_only", -1) <= -1)
    {
        setdvar("bw_knife_only", "0");
    }
    setdvar("bw_cmd", "");
    setdvar("bw_bots_msg", "");
    setdvar("bw_bots_pending", "0");
    setdvar("bw_bots_slots", "");

    level.bw_matches = level.bw_matches + 1;
    setdvar("bw_best_round", "" + level.bw_best_round);
    setdvar("bw_total_rounds", "" + level.bw_total_rounds);
    setdvar("bw_matches", "" + level.bw_matches);
    setdvar("bw_current_round", "1");

    nengine_store_set("blackwing", "status", "loaded");
    nengine_store_set("blackwing", "matches", level.bw_matches);
    nengine_store_set("blackwing", "best_round", level.bw_best_round);
    nengine_store_set("blackwing", "total_rounds", level.bw_total_rounds);
    nengine_store_save("blackwing", "career");

    level thread bw_menu_watch_loop();
}

bw_menu_watch_loop()
{
    for (;;)
    {
        wait 0.25;
        if (!getdvarint("bw_enabled", 1))
        {
            continue;
        }

        if (isdefined(level.gamemodebundle))
        {
            if (getdvarint("bw_melee_wonder", 1))
            {
                level.gamemodebundle.var_c3ee258e4ff9837a = 1;
            }
        }
        if (isdefined(level.players) && utility::iszm())
        {
            slots = "" + level.players.size + "/" + bw_bots_capacity();
            if (getdvar("bw_bots_slots") != slots)
            {
                setdvar("bw_bots_slots", slots);
            }
        }

        if (getdvarint("bw_force_jump", int("0")))
        {
            if (!isdefined(level.bw_grav_on) || !level.bw_grav_on)
            {
                level.bw_grav_on = 1;
                setdvar("bg_gravity", "360");
            }
        }
        else if (isdefined(level.bw_grav_on) && level.bw_grav_on)
        {
            level.bw_grav_on = int("0");
            setdvar("bg_gravity", "800");
        }

        level.bw_cmd_now = getdvar("bw_cmd");
        if (isdefined(level.bw_cmd_now) && level.bw_cmd_now != "" && level.bw_cmd_now != level.bw_last_cmd)
        {
            level.bw_last_cmd = level.bw_cmd_now;
            level bw_menu_handle_cmd(level.bw_cmd_now);
        }
    }
}

bw_menu_handle_cmd(raw)
{
    parts = strtok(raw, "|");
    if (!isdefined(parts) || parts.size < 1)
    {
        return;
    }
    action = parts[int("0")];
    // 11-29 LOCALS AUDIT: every "for each player" loop below whose body calls a SCRIPT function (ours, ns::fn,
    // [[ ptr ]]) walks getarraykeys() with an index on level.bwmc_* fields instead of foreach (Kronos: a foreach
    // with a script call in its body is unreliable, see bw_sync_perks_hud / bw_stock_owned). Same players, same order.
    if (action == "refill")
    {
        level.bwmc_arr = level.players;
        level.bwmc_keys = getarraykeys(level.bwmc_arr);
        for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
        {
            level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
            if (isdefined(level.bwmc_p))
            {
                level.bwmc_p bw_refill_ammo();
            }
        }
    }
    else if (action == "points50k")
    {
        level.bwmc_arr = level.players;
        level.bwmc_keys = getarraykeys(level.bwmc_arr);
        for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
        {
            level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
            if (isdefined(level.bwmc_p))
            {
                level.bwmc_p namespace_c40c7bec6c50de09::function_95df551cd7179ba3(50000);
            }
        }
    }
    else if (action == "raygun")
    {
        if (isdefined(level.zm_dm_give_named_fn))
        {
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && !isbot(level.bwmc_p))
                {
                    level.bwmc_p [[ level.zm_dm_give_named_fn ]]("sat_ww_raygun_mp");
                }
            }
        }
    }
    else if (action == "mark2")
    {
        if (isdefined(level.zm_dm_give_named_fn))
        {
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && !isbot(level.bwmc_p))
                {
                    level.bwmc_p [[ level.zm_dm_give_named_fn ]]("sat_ww_raygunmark2_mp");
                }
            }
        }
    }
    else if (action == "pu" && parts.size >= 2)
    {
        if (utility::issharedfuncdefined(#"powerups", #"dropPowerup"))
        {
            level.bwmc_arg = parts[1];
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && isdefined(level.bwmc_p.origin))
                {
                    utility::callsharedfunc(#"powerups", #"dropPowerup", level.bwmc_arg, level.bwmc_p.origin, undefined, undefined, undefined, int("0"));
                }
            }
        }
    }
    else if (action == "nextround")
    {
        if (isdefined(level.zm_dm_round_jump_fn) && isdefined(level.zm_dm_round_now_fn))
        {
            cur = [[ level.zm_dm_round_now_fn ]]();
            if (isdefined(cur))
            {
                level thread [[ level.zm_dm_round_jump_fn ]](cur + 1);
            }
        }
    }
    else if (action == "addbot")
    {
        n = 1;
        if (parts.size >= 2)
        {
            n = int(parts[1]);
        }
        if (n < 1) { n = 1; }
        if (n > 17) { n = 17; }
        level thread bw_spawn_bots(n);
    }
    else if (action == "fill18")
    {
        cur_p = isdefined(level.players) ? level.players.size : 1;
        need_b = bw_bots_capacity() - cur_p;
        if (need_b >= 1)
        {
            level thread bw_spawn_bots(need_b);
        }
        else
        {
            bw_bots_say("The squad is already full.");
        }
    }
    else if (action == "kickbots")
    {
        foreach (p in level.players)
        {
            if (isdefined(p) && (isbot(p) || isdefined(p.bw_is_bot)))
            {
                kick(p getentitynumber());
            }
        }
    }
    else if (action == "give" && parts.size >= 2)
    {
        if (isdefined(level.zm_dm_give_named_fn))
        {
            level.bwmc_arg = parts[1];
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && !isbot(level.bwmc_p))
                {
                    level.bwmc_p [[ level.zm_dm_give_named_fn ]](level.bwmc_arg);
                }
            }
        }
    }
    else if (action == "fullheal")
    {
        level.bwmc_arr = level.players;
        level.bwmc_keys = getarraykeys(level.bwmc_arr);
        for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
        {
            level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
            if (isdefined(level.bwmc_p))
            {
                if (isdefined(level.bwmc_p.maxhealth) && level.bwmc_p.maxhealth >= 1)
                {
                    level.bwmc_p.health = level.bwmc_p.maxhealth;
                }
                level.bwmc_p bw_refill_ammo();
            }
        }
    }
    else if (action == "points100k")
    {
        level.bwmc_arr = level.players;
        level.bwmc_keys = getarraykeys(level.bwmc_arr);
        for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
        {
            level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
            if (isdefined(level.bwmc_p))
            {
                level.bwmc_p namespace_c40c7bec6c50de09::function_95df551cd7179ba3(100000);
            }
        }
    }
    else if (action == "skip5")
    {
        if (isdefined(level.zm_dm_round_jump_fn) && isdefined(level.zm_dm_round_now_fn))
        {
            cur = [[ level.zm_dm_round_now_fn ]]();
            if (isdefined(cur))
            {
                level thread [[ level.zm_dm_round_jump_fn ]](cur + 5);
            }
        }
    }
    else if (action == "sam_trial")
    {
        if (!isdefined(level.bw_sam_active) || !level.bw_sam_active)
        {
            level thread bw_run_sam_trial();
        }
    }
    else if (action == "horde_rush")
    {
        if (!isdefined(level.bw_rush_active) || !level.bw_rush_active)
        {
            level thread bw_run_horde_rush();
        }
    }
    else if (action == "points250k")
    {
        level.bwmc_arr = level.players;
        level.bwmc_keys = getarraykeys(level.bwmc_arr);
        for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
        {
            level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
            if (isdefined(level.bwmc_p))
            {
                level.bwmc_p namespace_c40c7bec6c50de09::function_95df551cd7179ba3(250000);
            }
        }
    }
    else if (action == "roundjump" && parts.size >= 2)
    {
        if (isdefined(level.zm_dm_round_jump_fn))
        {
            target_r = int(parts[1]);
            if (target_r >= 1)
            {
                level thread [[ level.zm_dm_round_jump_fn ]](target_r);
            }
        }
    }
    else if (action == "thirdperson" && parts.size >= 2)
    {
        setdvar("cg_thirdPerson", parts[1]);
    }
    else if (action == "devdo" && parts.size >= 2)
    {
        nengine_store_load("devmenu", "settings");
        nengine_store_set("devmenu", "run", "do " + parts[1]);
        nengine_store_save("devmenu", "settings");
    }
    else if (action == "spawn" && parts.size >= 2)
    {
        nengine_store_load("spawnmenu", "settings");
        nengine_store_set("spawnmenu", "run", "spawn " + parts[1] + " 1 320");
        nengine_store_save("spawnmenu", "settings");
    }
    else if (action == "clearspawn")
    {
        nengine_store_load("spawnmenu", "settings");
        nengine_store_set("spawnmenu", "run", "clear");
        nengine_store_save("spawnmenu", "settings");
    }
    else if (action == "op" && parts.size >= 2)
    {
        if (isdefined(level.zm_dmo_run))
        {
            op_v = "1";
            if (parts.size >= 3)
            {
                op_v = parts[2];
            }
            level.bwmc_arg = parts[1];
            level.bwmc_arg2 = op_v;
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && !isbot(level.bwmc_p))
                {
                    level.bwmc_p [[ level.zm_dmo_run ]](level.bwmc_arg, level.bwmc_arg2);
                    break;
                }
            }
        }
    }
    else if (action == "armor" && parts.size >= 2)
    {
        level.bwmc_arg = parts[1];
        level.bwmc_arr = level.players;
        level.bwmc_keys = getarraykeys(level.bwmc_arr);
        for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
        {
            level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
            if (isdefined(level.bwmc_p) && !isbot(level.bwmc_p))
            {
                if (level.bwmc_arg == "golden" && isdefined(level.zm_dmx_golden))
                {
                    level.bwmc_p [[ level.zm_dmx_golden ]]();
                }
                else if (isdefined(level.zm_dmx_armor))
                {
                    level.bwmc_p [[ level.zm_dmx_armor ]](3);
                }
            }
        }
    }
    else if (action == "rapid")
    {
        if (isdefined(level.zm_dmx_rapid))
        {
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && !isbot(level.bwmc_p))
                {
                    level.bwmc_p [[ level.zm_dmx_rapid ]]();
                }
            }
        }
    }
    else if (action == "tpbots")
    {
        host_p = undefined;
        foreach (p in level.players)
        {
            if (isdefined(p) && !isbot(p) && !isdefined(p.bw_is_bot))
            {
                host_p = p;
                break;
            }
        }
        if (isdefined(host_p) && isdefined(host_p.origin))
        {
            bot_off = 44;
            foreach (p in level.players)
            {
                if (isdefined(p) && (isbot(p) || isdefined(p.bw_is_bot)) && isalive(p))
                {
                    p setorigin(host_p.origin + (bot_off, int("0"), 8));
                    bot_off = bot_off + 36;
                }
            }
        }
    }
    else if (action == "botmark2")
    {
        if (isdefined(level.zm_dm_give_named_fn))
        {
            level.bwmc_arr = level.players;
            level.bwmc_keys = getarraykeys(level.bwmc_arr);
            for (level.bwmc_i = int("0"); level.bwmc_i < level.bwmc_keys.size; level.bwmc_i++)
            {
                level.bwmc_p = level.bwmc_arr[level.bwmc_keys[level.bwmc_i]];
                if (isdefined(level.bwmc_p) && (isbot(level.bwmc_p) || isdefined(level.bwmc_p.bw_is_bot)) && isalive(level.bwmc_p))
                {
                    level.bwmc_p [[ level.zm_dm_give_named_fn ]]("sat_ww_raygunmark2_mp");
                }
            }
        }
    }
}

bw_run_horde_rush()
{
    level.bw_rush_active = 1;
    wait 60;
    // 11-29 LOCALS AUDIT: index loop on level.bwmh_* fields (script calls in the body; was foreach)
    level.bwmh_arr = level.players;
    level.bwmh_keys = getarraykeys(level.bwmh_arr);
    for (level.bwmh_i = int("0"); level.bwmh_i < level.bwmh_keys.size; level.bwmh_i++)
    {
        level.bwmh_p = level.bwmh_arr[level.bwmh_keys[level.bwmh_i]];
        if (isdefined(level.bwmh_p))
        {
            level.bwmh_p namespace_c40c7bec6c50de09::function_95df551cd7179ba3(25000);
            level.bwmh_p bw_refill_ammo();
        }
    }
    level.bw_rush_active = int("0");
}

bw_run_sam_trial()
{
    level.bw_sam_active = 1;
    wait 45;
    // 11-29 LOCALS AUDIT: index loop on level.bwms_* fields (script calls in the body; was foreach)
    level.bwms_arr = level.players;
    level.bwms_keys = getarraykeys(level.bwms_arr);
    for (level.bwms_i = int("0"); level.bwms_i < level.bwms_keys.size; level.bwms_i++)
    {
        level.bwms_p = level.bwms_arr[level.bwms_keys[level.bwms_i]];
        if (isdefined(level.bwms_p))
        {
            level.bwms_p namespace_c40c7bec6c50de09::function_95df551cd7179ba3(15000);
            level.bwms_p bw_refill_ammo();
        }
    }
    level.bw_sam_active = int("0");
}

bw_bots_say(message)
{
    // 11-28: writes the ring buffer the menu Lua drains (bw_bots_msg_seq + bw_bots_msg_<seq % 32> = "seq|text"),
    // so several checkpoints in one frame all reach poi_reg.log. A literal 0 comes out undefined in this Kronos
    // build, so the counter starts from int("0").
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    seq = level.bw_bots_message_seq;
    setdvar("bw_bots_msg_" + (seq % 32), "" + seq + "|" + message);
    setdvar("bw_bots_msg_seq", "" + seq);
    setdvar("bw_bots_msg", "" + seq + "|" + message);
}

bw_bots_capacity()
{
    requested = getdvarint("bw_max_players", 18);
    if (requested < 4 || requested > 32)
    {
        requested = 18;
    }
    actual = getdvarint("sv_maxclients", int("0"));
    if (isdefined(level.maxclients) && level.maxclients >= 1)
    {
        actual = level.maxclients;
    }
    return actual >= 1 && actual < requested ? actual : requested;
}

bw_spawn_bots(count)
{
    bw_bots_say("Bot test: addbot command received, requested count=" + count);
    if (!utility::iszm())
    {
        bw_bots_say("Bot test: not Zombies mode (iszm=false), aborting.");
        return;
    }
    bw_bots_say("Bot test: confirmed Zombies mode (iszm=true).");
    if (!isdefined(level.bw_zm_computer_join))
    {
        bw_bots_say("Bot test: bw_zm_computer_join helper not defined, aborting.");
        return;
    }
    bw_bots_say("Bot test: bw_zm_computer_join helper is defined.");
    if (isdefined(level.bw_bot_add_pending) && level.bw_bot_add_pending)
    {
        bw_bots_say("Bot test: a computer teammate request is already running.");
        return;
    }

    if (!isdefined(level.players))
    {
        bw_bots_say("Bot test: level.players not defined, aborting.");
        return;
    }
    level.bw_bot_capacity = bw_bots_capacity();
    free_slots = level.bw_bot_capacity - level.players.size;
    bw_bots_say("Bot test: squad size=" + level.players.size + ", capacity=" + level.bw_bot_capacity + ", free_slots=" + free_slots);
    if (free_slots < 1)
    {
        bw_bots_say("Bot test: squad is full (" + level.players.size + "/" + level.bw_bot_capacity + "), aborting.");
        return;
    }
    if (count > free_slots)
    {
        count = free_slots;
    }
    if (count > 17)
    {
        count = 17;
    }
    if (count < 1)
    {
        bw_bots_say("Bot test: choose at least one open computer slot.");
        return;
    }

    // Keep the first BO7 Zombies test to one client. Bulk spawning has not
    // been verified and can destabilize the match.
    count = 1;

    level.bw_bot_add_pending = 1;
    level.bw_bot_add_requested = count;
    level.bw_bot_add_spawned = int("0");
    level.bw_bot_add_before = level.players.size;
    bw_bots_say("Bot test: requesting one test client. Starting squad: " + level.bw_bot_add_before + ".");
    level.bw_bot_add_result = [[ level.bw_zm_computer_join ]]();
    bw_bots_say("Bot test: addtestclient returned result=" + (isdefined(level.bw_bot_add_result) ? "defined" : "undefined"));
    if (!isdefined(level.bw_bot_add_result) || !level.bw_bot_add_result)
    {
        level.bw_bot_add_pending = int("0");
        bw_bots_say("Bot test failed: addtestclient returned no client. No AI was started.");
        return;
    }

    // addtestclient can return before Zombies registers a player. Verify that
    // the player list grows before reporting success or starting any AI.
    for (level.bw_bot_wait = int("0"); level.bw_bot_wait < 150; level.bw_bot_wait++)
    {
        wait 0.1;
        if (isdefined(level.players) && level.players.size > level.bw_bot_add_before)
        {
            level.bw_bot_add_spawned = 1;
            break;
        }
    }
    level.bw_bot_add_pending = int("0");
    bw_bots_say("Bot test: wait loop done. players.size=" + (isdefined(level.players) ? level.players.size : "undefined") + ", before=" + level.bw_bot_add_before + ", spawned=" + level.bw_bot_add_spawned);
    if (level.bw_bot_add_spawned >= 1)
    {
        current_players = isdefined(level.players) ? level.players.size : int("0");
        bw_bots_say("Test client registered. Squad: " + current_players + "/" + level.bw_bot_capacity + ". AI is still disabled.");
    }
    else
    {
        bw_bots_say("Bot test: addtestclient returned, but Zombies did not register a player within 15 seconds.");
    }
}

bw_refill_ammo()
{
    w = self getcurrentweapon();
    if (isdefined(w))
    {
        self givemaxammo(w);
        self setweaponammoclip(w, 999);
    }
}

bw_menu_round_start(params)
{
    if (!getdvarint("bw_enabled", 1))
    {
        return;
    }
    r = namespace_7942a9cf653f89::function_c00961f92fc28240();
    if (!isdefined(r))
    {
        return;
    }
    if (!isdefined(level.bw_total_rounds))
    {
        level.bw_total_rounds = int("0");
    }
    if (!isdefined(level.bw_best_round))
    {
        level.bw_best_round = int("0");
    }
    level.bw_total_rounds = level.bw_total_rounds + 1;
    if (r > level.bw_best_round)
    {
        level.bw_best_round = r;
    }
    setdvar("bw_current_round", "" + r);
    setdvar("bw_best_round", "" + level.bw_best_round);
    setdvar("bw_total_rounds", "" + level.bw_total_rounds);

    nengine_store_set("blackwing", "last_round", r);
    nengine_store_set("blackwing", "best_round", level.bw_best_round);
    nengine_store_set("blackwing", "total_rounds", level.bw_total_rounds);
    nengine_store_save("blackwing", "career");
}

bw_menu_player_spawned(params)
{
    if (isdefined(self.bw_menu_running) || !self function_b36623eefe0028c8())
    {
        return;
    }
    self.bw_menu_running = 1;
    self.bw_last_xp = -1;
    self.bw_god_applied = int("0");
    self.bw_ignore_applied = int("0");
    self.bw_speed_applied = 1;
    self thread bw_player_loop();
}

bw_player_loop()
{
    while (isdefined(self))
    {
        wait 0.25;
        if (!getdvarint("bw_enabled", 1))
        {
            continue;
        }

        // God mode
        if (getdvarint("bw_godmode", int("0")))
        {
            self.bw_god_applied = 1;
            if (isdefined(level.var_c998633bab11f3f8) && level.var_c998633bab11f3f8)
            {
                self.takedamage = int("0");
            }
            if ((!isdefined(self.inlaststand) || !self.inlaststand) && isdefined(self.maxhealth))
            {
                if (!isdefined(self.health) || self.health < self.maxhealth)
                {
                    self.health = self.maxhealth;
                }
            }
        }
        else if (self.bw_god_applied)
        {
            self.bw_god_applied = int("0");
            if (isdefined(level.var_c998633bab11f3f8) && level.var_c998633bab11f3f8)
            {
                self.takedamage = 1;
            }
        }

        // Invisible to zombies. 11-29: only clear the ignoreme WE set (bw_ignore_applied), so a perk's cloak
        // (zm_blackwing_perks.gsc) or any other script's ignoreme is not undone every 0.25 s.
        if (getdvarint("bw_ignoreme", int("0")))
        {
            self.ignoreme = 1;
            self.bw_ignore_applied = 1;
        }
        else if (isdefined(self.bw_ignore_applied) && self.bw_ignore_applied)
        {
            self.bw_ignore_applied = int("0");
            self.ignoreme = int("0");
        }

        // Knife Only challenge: take non-melee firearms while enabled
        if (getdvarint("bw_knife_only", int("0")) && isdefined(self.primaryinventory))
        {
            for (self.bw_ki = int("0"); self.bw_ki < self.primaryinventory.size; self.bw_ki++)
            {
                self.bw_kw = self.primaryinventory[self.bw_ki];
                if (isdefined(self.bw_kw) && !isnullweapon(self.bw_kw) && isdefined(self.bw_kw.basename) && !issubstr(self.bw_kw.basename, "_me_"))
                {
                    self takeweapon(self.bw_kw);
                }
            }
        }

        // Infinite ammo
        if (getdvarint("bw_inf_ammo", int("0")))
        {
            self.bw_cur_w = self getcurrentweapon();
            if (isdefined(self.bw_cur_w))
            {
                self givemaxammo(self.bw_cur_w);
            }
        }

        // Movement speed
        self.bw_spd_req = getdvarfloat("bw_speed", 1.0);
        if (self.bw_spd_req < 0.5 || self.bw_spd_req > 3.0)
        {
            self.bw_spd_req = 1.0;
        }
        if (self.bw_spd_req != self.bw_speed_applied)
        {
            self.bw_speed_applied = self.bw_spd_req;
            self setmovespeedscale(self.bw_spd_req);
        }

        // Rank XP multiplier
        self.bw_mult = getdvarint("bw_xp_mult", 2);
        if (self.bw_mult > 1 && isdefined(self.var_8b69ecbd466a79fa))
        {
            if (self.bw_mult > 10)
            {
                self.bw_mult = 10;
            }
            self.bw_cur_xp = self.var_8b69ecbd466a79fa["rankxp"];
            if (isdefined(self.bw_cur_xp))
            {
                if (self.bw_last_xp <= -1)
                {
                    self.bw_last_xp = self.bw_cur_xp;
                }
                else
                {
                    self.bw_delta = self.bw_cur_xp - self.bw_last_xp;
                    if (self.bw_delta >= 1 && self.bw_delta < 50000)
                    {
                        self.bw_new_xp = self.bw_cur_xp + (self.bw_delta * (self.bw_mult - 1));
                        self.var_8b69ecbd466a79fa["rankxp"] = self.bw_new_xp;
                        self.bw_last_xp = self.bw_new_xp;
                    }
                    else
                    {
                        self.bw_last_xp = self.bw_cur_xp;
                    }
                }
            }
        }
    }
}
