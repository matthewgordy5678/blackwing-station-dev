#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\doorbuy;

// Blackwing Station: Outbreak - BO3 BOTS tab rows for the computer teammates (PARITY 2 helper, 11-29). Our own code.
// zm_blackwing_computers.gsc (the squad brain) is NOT edited: this file talks to it only through the dvars it already
// reads (bw_comp_far, bw_comp_leash, bw_comp_revive_ms, bw_computers_follow, bw_comp_cmd) and reads the computers it
// keeps (level.gb_spawned entries with a .bwc_slot). Rows (lua\blackwing_parity2_post.lua):
//   bw_p2_cskill   0 ROOKIE | 1 VETERAN (default) | 2 JEDI MASTER | 9 RANDOM: catch-up distances + revive time written
//                  into the brain's dvars, computer damage x0.6 / x1 / x1.6, Jedi Masters heal 5 a second
//   bw_p2_order    one-shot (Settings button, put back to 0): 1 FOLLOW ME | 2 HOLD POSITION (here) | 3 REGROUP |
//                  4 OPEN THIS DOOR (the closed door nearest the host, within 300; the host pays its price)
//   bw_p2_cdoors   0 off | 1 ON: a computer next to a closed door (within 160) opens it, the host pays | 2 FREE
//   bw_p2_bottext  1 = what the computers say (bw_bots_msg ring the brain writes) also shows on screen
//   bw_p2_cgod     1 = TESTER: computers never die (health topped up every 0.25 s)
// Kronos rules: no literal 0 (level.bw_cz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2c_gsc = "loaded", bw_p2c_dbg = last step.

autoexec bw_c_init()
{
    level thread bw_c_main();
}

bw_c_main()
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
    level.bw_cz = int("0");
    level.bw_c_skill_raw = -1;
    level.bw_c_skill = 1;
    level.bw_c_dmg = 1;
    level.bw_c_hold = undefined;
    level.bw_c_list = [];
    level.bw_c_msg_seq = getdvarint("bw_bots_msg_seq", level.bw_cz);
    level.bw_c_doors = level.bw_cz;
    level.bw_c_ring = [];
    level.bw_c_ring[level.bw_c_ring.size] = (60, 60, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (-60, 60, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (60, -60, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (-60, -60, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (110, 0, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (-110, 0, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (0, 110, 0);
    level.bw_c_ring[level.bw_c_ring.size] = (0, -110, 0);
    setdvar("bw_p2c_gsc", "loaded");
    setdvar("bw_p2c_dbg", "main");
    level zombie_utils::register_zombie_agent_damage_callback(&bw_c_on_damage);
    level thread bw_c_loop();
    setdvar("bw_p2c_dbg", "hooked");
}

bw_c_say(txt)
{
    level.bw_c_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_c_si = level.bw_cz; level.bw_c_si < level.players.size; level.bw_c_si++)
    {
        if (isdefined(level.players[level.bw_c_si]) && isplayer(level.players[level.bw_c_si]))
        {
            level.players[level.bw_c_si] iprintln(level.bw_c_say_t);
        }
    }
}

bw_c_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_c_hi = level.bw_cz; level.bw_c_hi < level.players.size; level.bw_c_hi++)
    {
        if (isdefined(level.players[level.bw_c_hi]) && isplayer(level.players[level.bw_c_hi]))
        {
            return level.players[level.bw_c_hi];
        }
    }
    return undefined;
}

// the computers alive right now (the brain's own list: Forge friendlies it gave a card slot)
bw_c_collect()
{
    level.bw_c_list = [];
    if (!isdefined(level.gb_spawned))
    {
        return;
    }
    level.bw_c_keys = getarraykeys(level.gb_spawned);
    for (level.bw_c_ki = level.bw_cz; level.bw_c_ki < level.bw_c_keys.size; level.bw_c_ki++)
    {
        level.bw_c_ai = level.gb_spawned[level.bw_c_keys[level.bw_c_ki]];
        if (isdefined(level.bw_c_ai) && isalive(level.bw_c_ai) && isdefined(level.bw_c_ai.bwc_slot))
        {
            level.bw_c_list[level.bw_c_list.size] = level.bw_c_ai;
        }
    }
}

// ---------------------------------------------------------------- the loop (0.25 s)
bw_c_loop()
{
    level.bw_c_tick = level.bw_cz;
    for (;;)
    {
        wait 0.25;
        level.bw_c_tick = level.bw_c_tick + 1;
        if (getdvarint("bw_enabled", 1) < 1)
        {
            continue;
        }
        level bw_c_collect();
        level bw_c_apply_skill();
        level bw_c_orders();
        level bw_c_bot_text();
        // TESTER: computers never die; Jedi Masters heal 5 a second
        level.bw_c_god = getdvarint("bw_p2_cgod", level.bw_cz) >= 1;
        for (level.bw_c_gi = level.bw_cz; level.bw_c_gi < level.bw_c_list.size; level.bw_c_gi++)
        {
            level.bw_c_g = level.bw_c_list[level.bw_c_gi];
            if (!isdefined(level.bw_c_g.maxhealth) || level.bw_c_g.maxhealth < 1 || !isdefined(level.bw_c_g.health))
            {
                continue;
            }
            if (level.bw_c_god)
            {
                level.bw_c_g.health = level.bw_c_g.maxhealth;
            }
            else if (level.bw_c_skill == 2 && (level.bw_c_tick % 4) < 1 && level.bw_c_g.health < level.bw_c_g.maxhealth)
            {
                level.bw_c_g.health = level.bw_c_g.health + 5;
                if (level.bw_c_g.health > level.bw_c_g.maxhealth)
                {
                    level.bw_c_g.health = level.bw_c_g.maxhealth;
                }
            }
        }
        // HOLD POSITION: strays go back to their spot
        if (isdefined(level.bw_c_hold) && (level.bw_c_tick % 4) < 1)
        {
            level bw_c_hold_tick();
        }
        // COMPUTERS BUY DOORS (once a second)
        if (getdvarint("bw_p2_cdoors", level.bw_cz) >= 1 && (level.bw_c_tick % 4) < 1)
        {
            level bw_c_door_tick();
        }
    }
}

// ---------------------------------------------------------------- COMPUTER SKILL
bw_c_apply_skill()
{
    level.bw_c_sv = getdvarint("bw_p2_cskill", 1);
    if (level.bw_c_sv == level.bw_c_skill_raw)
    {
        return;
    }
    level.bw_c_skill_raw = level.bw_c_sv;
    level.bw_c_skill = level.bw_c_sv;
    if (level.bw_c_skill == 9)
    {
        level.bw_c_skill = randomint(3);
    }
    if (level.bw_c_skill < 1)
    {
        // ROOKIE: lets you get farther away, slower to come and revive, weaker hits
        level.bw_c_skill = level.bw_cz;
        setdvar("bw_comp_far", "950");
        setdvar("bw_comp_leash", "650");
        setdvar("bw_comp_revive_ms", "5000");
        level.bw_c_dmg = 0.6;
        level.bw_c_name = "ROOKIE";
    }
    else if (level.bw_c_skill == 2)
    {
        // JEDI MASTER: stays close, quick revives, hard hits, heals
        setdvar("bw_comp_far", "520");
        setdvar("bw_comp_leash", "300");
        setdvar("bw_comp_revive_ms", "1500");
        level.bw_c_dmg = 1.6;
        level.bw_c_name = "JEDI MASTER";
    }
    else
    {
        level.bw_c_skill = 1;
        setdvar("bw_comp_far", "700");
        setdvar("bw_comp_leash", "420");
        setdvar("bw_comp_revive_ms", "3000");
        level.bw_c_dmg = 1;
        level.bw_c_name = "VETERAN";
    }
    setdvar("bw_p2_cskill_pick", level.bw_c_name);
    setdvar("bw_p2c_dbg", "skill " + level.bw_c_sv + " -> " + level.bw_c_name);
}

// self = the zombie hit; a computer's hit is scaled by its skill
bw_c_on_damage(dmg_struct)
{
    if (level.bw_c_dmg == 1)
    {
        return -1;
    }
    self.bw_c_ds = dmg_struct;
    if (!isdefined(self.bw_c_ds) || !isdefined(self.bw_c_ds.idamage) || !isdefined(self.bw_c_ds.eattacker))
    {
        return -1;
    }
    if (!isdefined(self.bw_c_ds.eattacker.bwc_slot) || isplayer(self.bw_c_ds.eattacker))
    {
        return -1;
    }
    self.bw_c_out = int(self.bw_c_ds.idamage * level.bw_c_dmg);
    if (self.bw_c_out < 1)
    {
        self.bw_c_out = 1;
    }
    return self.bw_c_out;
}

// ---------------------------------------------------------------- ORDERS (Settings button, one-shot)
bw_c_orders()
{
    level.bw_c_ov = getdvarint("bw_p2_order", level.bw_cz);
    if (level.bw_c_ov < 1)
    {
        return;
    }
    setdvar("bw_p2_order", "0");
    level.bw_c_h = bw_c_host();
    if (!isdefined(level.bw_c_h))
    {
        return;
    }
    if (level.bw_c_ov == 1)
    {
        level.bw_c_hold = undefined;
        setdvar("bw_computers_follow", "1");
        bw_c_say("ORDER: computers, follow me (" + level.bw_c_list.size + ")");
    }
    else if (level.bw_c_ov == 2)
    {
        level.bw_c_hold = level.bw_c_h.origin;
        setdvar("bw_computers_follow", "0");
        bw_c_say("ORDER: computers, hold this position (" + level.bw_c_list.size + ")");
        level bw_c_hold_tick();
    }
    else if (level.bw_c_ov == 3)
    {
        level.bw_c_hold = undefined;
        setdvar("bw_computers_follow", "1");
        setdvar("bw_comp_cmd", "regroup|p2_" + gettime());
        bw_c_say("ORDER: computers, regroup on me");
    }
    else if (level.bw_c_ov == 4)
    {
        level.bw_c_d = bw_c_nearest_door(level.bw_c_h.origin, 300);
        if (!isdefined(level.bw_c_d))
        {
            level.bw_c_h iprintlnbold("ORDER: no closed door within reach");
        }
        else if (level.bw_c_list.size < 1)
        {
            level.bw_c_h iprintlnbold("ORDER: no computer teammate to open it");
        }
        else
        {
            level bw_c_open_door(level.bw_c_d, level.bw_c_h, 1);
        }
    }
    setdvar("bw_p2c_dbg", "order " + level.bw_c_ov);
}

bw_c_hold_tick()
{
    for (level.bw_c_oi = level.bw_cz; level.bw_c_oi < level.bw_c_list.size; level.bw_c_oi++)
    {
        level.bw_c_o = level.bw_c_list[level.bw_c_oi];
        if (isdefined(level.bw_c_o.bwc_rev_for))
        {
            continue;
        }
        level.bw_c_spot = level.bw_c_hold + level.bw_c_ring[level.bw_c_oi % level.bw_c_ring.size];
        if (distance(level.bw_c_o.origin, level.bw_c_spot) > 350)
        {
            level.bw_c_o forceteleport(level.bw_c_spot, level.bw_c_o.angles);
        }
    }
}

// the closed door nearest org within r (Forge Tools' door list: level.a_s_doorbuys, .interact, b_doorbuy_opened)
bw_c_nearest_door(org, r)
{
    level.bw_c_norg = org;
    level.bw_c_best = undefined;
    level.bw_c_bd = r;
    if (!isdefined(level.a_s_doorbuys))
    {
        return undefined;
    }
    level.bw_c_dk = getarraykeys(level.a_s_doorbuys);
    for (level.bw_c_di = level.bw_cz; level.bw_c_di < level.bw_c_dk.size; level.bw_c_di++)
    {
        level.bw_c_s = level.a_s_doorbuys[level.bw_c_dk[level.bw_c_di]];
        if (!isdefined(level.bw_c_s) || !isdefined(level.bw_c_s.interact) || istrue(level.bw_c_s.interact.b_doorbuy_opened))
        {
            continue;
        }
        level.bw_c_sp = level.bw_c_s.origin;
        if (isdefined(level.bw_c_s.interact.origin))
        {
            level.bw_c_sp = level.bw_c_s.interact.origin;
        }
        level.bw_c_dd = distance(level.bw_c_sp, level.bw_c_norg);
        if (level.bw_c_dd < level.bw_c_bd)
        {
            level.bw_c_bd = level.bw_c_dd;
            level.bw_c_best = level.bw_c_s;
        }
    }
    return level.bw_c_best;
}

// opens door s for the team; pay 1 = the host pays its price (refused when he can't)
bw_c_open_door(s, payer, pay)
{
    level.bw_c_os = s;
    level.bw_c_op = payer;
    level.bw_c_pay = pay;
    level.bw_c_cost = level.bw_cz;
    if (isdefined(level.bw_c_os.script_cost))
    {
        level.bw_c_cost = int(level.bw_c_os.script_cost);
    }
    if (level.bw_c_pay && level.bw_c_cost >= 1)
    {
        level.bw_c_have = level.bw_c_op currency::get_currency_amount(#"essence");
        if (!isdefined(level.bw_c_have) || level.bw_c_have < level.bw_c_cost)
        {
            if (!isdefined(level.bw_c_os.bw_c_told) || gettime() > level.bw_c_os.bw_c_told)
            {
                level.bw_c_os.bw_c_told = gettime() + 15000;
                level.bw_c_op iprintln("A computer wants to open a door: " + level.bw_c_cost + " needed");
            }
            return;
        }
        level.bw_c_op currency::sub_currency_amount(#"essence", level.bw_c_cost);
    }
    level.bw_c_os.script_cost = level.bw_cz;
    level.bw_c_os.interact thread doorbuy::doorbuy_used(level.bw_c_op);
    level.bw_c_doors = level.bw_c_doors + 1;
    if (level.bw_c_pay && level.bw_c_cost >= 1)
    {
        bw_c_say("A computer opened a door (" + level.bw_c_cost + " from the host)");
    }
    else
    {
        bw_c_say("A computer opened a door");
    }
    setdvar("bw_p2c_dbg", "doors opened " + level.bw_c_doors);
}

bw_c_door_tick()
{
    level.bw_c_h = bw_c_host();
    if (!isdefined(level.bw_c_h))
    {
        return;
    }
    level.bw_c_free = getdvarint("bw_p2_cdoors", level.bw_cz) == 2;
    for (level.bw_c_ti = level.bw_cz; level.bw_c_ti < level.bw_c_list.size; level.bw_c_ti++)
    {
        level.bw_c_t = level.bw_c_list[level.bw_c_ti];
        level.bw_c_td = bw_c_nearest_door(level.bw_c_t.origin, 160);
        if (!isdefined(level.bw_c_td))
        {
            continue;
        }
        if (isdefined(level.bw_c_td.bw_c_next) && gettime() < level.bw_c_td.bw_c_next)
        {
            continue;
        }
        level.bw_c_td.bw_c_next = gettime() + 4000;
        level bw_c_open_door(level.bw_c_td, level.bw_c_h, !level.bw_c_free);
        return;
    }
}

// ---------------------------------------------------------------- BOT TEXT: the brain's ring buffer on screen
bw_c_bot_text()
{
    level.bw_c_seq = getdvarint("bw_bots_msg_seq", level.bw_cz);
    if (level.bw_c_seq <= level.bw_c_msg_seq)
    {
        if (level.bw_c_seq < level.bw_c_msg_seq)
        {
            level.bw_c_msg_seq = level.bw_c_seq;
        }
        return;
    }
    if (getdvarint("bw_p2_bottext", level.bw_cz) < 1)
    {
        level.bw_c_msg_seq = level.bw_c_seq;
        return;
    }
    if (level.bw_c_seq - level.bw_c_msg_seq > 8)
    {
        level.bw_c_msg_seq = level.bw_c_seq - 8;
    }
    while (level.bw_c_msg_seq < level.bw_c_seq)
    {
        level.bw_c_msg_seq = level.bw_c_msg_seq + 1;
        level.bw_c_raw = getdvar("bw_bots_msg_" + (level.bw_c_msg_seq % 32));
        if (!isdefined(level.bw_c_raw) || level.bw_c_raw == "")
        {
            continue;
        }
        level.bw_c_parts = strtok(level.bw_c_raw, "|");
        if (level.bw_c_parts.size >= 2)
        {
            bw_c_say("^5" + level.bw_c_parts[1]);
        }
    }
}
