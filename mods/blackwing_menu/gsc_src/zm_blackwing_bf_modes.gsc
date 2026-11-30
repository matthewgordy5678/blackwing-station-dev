#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;

// Blackwing Station: Outbreak - the BO3 MODE choices that need game code in BO7 (native modes helper, 11-29).
// Picked as Select Match modes (lua\blackwing_native_modes_post.lua v1.3: Lockdown / Capture the Holocron / Hunt rows set
// these dvars when the match starts, and put them back after it). Our own code, rebuilt from the BO3 scripts
// scripts\zm\outbreak_lockdown.gsc and companion_mod\...\outbreak_any_bfmodes.gsc (Battlefront games credited for the
// CTF / Hunt ideas). Every mode reads an INT dvar, 0 / unset = off:
//   bw_bf_lockdown 1  LOCKDOWN: no door can be bought all match (each doorbuy's price is raised out of reach, checked
//                     every 5 s); bw_bf_teams 0 = all together, 1 = one player a team, 2..18 = players a team: team 1
//                     stays at the start, team 2 is placed past the nearest door, team 3 past the next one, ...
//   bw_bf_holocron 1  CAPTURE THE HOLOCRON (Battlefront II 2005 one-flag CTF): a glowing holocron lies out on the map;
//                     walk over it to carry it, bring it back to BASE (where the squad started, a green glow). A capture
//                     pays everyone (750 + 50 a round, max 3000; the carrier double) and drops a power-up at base (every
//                     3rd capture a Max Ammo). The carrier going down drops it; 30 s untouched, or a zombie on it for
//                     3 s, sends it back; the next one lies out 20 s later.
//   bw_bf_hunt 1      HUNT: from round 5, every 5th round one HUNTER (a tough zombie with a red glow) chases one player
//                     for 90 s. Survive it: it leaves and everyone standing gets 1000 + 100 a round (max 5000). Kill it
//                     first: everyone gets double and a Max Ammo drops where it fell. bw_bf_hunt_scale 160 = also draw
//                     it 1.6x big (setscale on the zombie, untested in BO7, default off).
// Status for a HUD / debugging: bw_bf_hud (one line), bw_bfm_gsc = "loaded", bw_bfm_dbg = last step.
// Kronos rules: no literal 0 (level.bw_bz = int("0")), state on level / entity fields, loop counters on level fields
// in loops without waits, no cross-file calls. Not in the BO3 file: the Lockdown remote revive and the giant Hunter body.

autoexec bw_bfm_init()
{
    level thread bw_bfm_main();
}

bw_bfm_main()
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
    level.bw_bz = int("0");
    setdvar("bw_bfm_gsc", "loaded");
    setdvar("bw_bf_hud", "");
    level.bw_bfm_lock = level.bw_bz;
    level.bw_bfm_cth = level.bw_bz;
    level.bw_bfm_hunt = level.bw_bz;
    if (getdvarint("bw_enabled", 1) >= 1)
    {
        if (getdvarint("bw_bf_lockdown", level.bw_bz) >= 1)
        {
            level.bw_bfm_lock = 1;
        }
        if (getdvarint("bw_bf_holocron", level.bw_bz) >= 1)
        {
            level.bw_bfm_cth = 1;
        }
        if (getdvarint("bw_bf_hunt", level.bw_bz) >= 1)
        {
            level.bw_bfm_hunt = 1;
        }
    }
    if (level.bw_bfm_lock < 1 && level.bw_bfm_cth < 1 && level.bw_bfm_hunt < 1)
    {
        setdvar("bw_bfm_dbg", "no mode on");
        return;
    }
    // shared state
    level.bw_bfm_round = level.bw_bz;
    level.bw_bfm_fx_y = loadfxasset("vfx_sat_gameplay_zm_powerup_glow_yellow_hidewbone");
    level.bw_bfm_fx_g = loadfxasset("vfx_t10_gameplay_zm_powerup_glow_green");
    level.bw_bfm_pus = [];
    level.bw_bfm_pus[level.bw_bfm_pus.size] = "full_ammo";
    level.bw_bfm_pus[level.bw_bfm_pus.size] = "insta_kill";
    level.bw_bfm_pus[level.bw_bfm_pus.size] = "double_points";
    level.bw_bfm_pus[level.bw_bfm_pus.size] = "nuke";
    level.bw_bfm_pus[level.bw_bfm_pus.size] = "carpenter";
    level.bw_bfm_pus[level.bw_bfm_pus.size] = "bonus_points_team";
    // CAPTURE THE HOLOCRON: state 0 waiting, 1 lying out, 2 carried, 3 dropped
    level.bw_bfm_hs = level.bw_bz;
    level.bw_bfm_hnext = level.bw_bz;
    level.bw_bfm_hm = undefined;
    level.bw_bfm_hcar = undefined;
    level.bw_bfm_hdrop_t = level.bw_bz;
    level.bw_bfm_hz_t = level.bw_bz;
    level.bw_bfm_caps = level.bw_bz;
    level.bw_bfm_hint_t = level.bw_bz;
    // HUNT
    level.bw_bfm_hu = undefined;
    level.bw_bfm_hu_at = level.bw_bz;
    level.bw_bfm_hu_giveup = level.bw_bz;
    level.bw_bfm_hu_end = level.bw_bz;
    level.bw_bfm_hu_tgt = undefined;
    level.bw_bfm_hu_m = undefined;
    level.bw_bfm_hu_leaving = level.bw_bz;
    level.bw_bfm_hunts = level.bw_bz;
    level callback::add(#"on_ai_killed", &bw_bfm_on_killed);
    setdvar("bw_bfm_dbg", "waiting for players");
    while (!isdefined(level.players) || level.players.size < 1)
    {
        wait 0.5;
    }
    wait 6;
    level.bw_bfm_base = undefined;
    if (isdefined(level.players[level.bw_bz]) && isdefined(level.players[level.bw_bz].origin))
    {
        level.bw_bfm_base = level.players[level.bw_bz].origin;
    }
    if (!isdefined(level.bw_bfm_base))
    {
        setdvar("bw_bfm_dbg", "no host position");
        return;
    }
    if (level.bw_bfm_lock >= 1)
    {
        bw_bfm_lock_doors();
        bw_bfm_split();
        bw_bfm_say("^3LOCKDOWN: ^7no door can be bought. Hold out with what your room has.");
    }
    if (level.bw_bfm_cth >= 1)
    {
        level.bw_bfm_bm = spawn("script_model", level.bw_bfm_base + (0, 0, 8));
        if (isdefined(level.bw_bfm_bm))
        {
            level.bw_bfm_bm setmodel("tag_origin");
            if (isdefined(level.bw_bfm_fx_g))
            {
                playfxontag(level.bw_bfm_fx_g, level.bw_bfm_bm, "tag_origin");
            }
        }
        level.bw_bfm_hnext = gettime() + 6000;
        bw_bfm_say("^3CAPTURE THE HOLOCRON: ^7find the holocron and carry it back to base (the green glow).");
    }
    if (level.bw_bfm_hunt >= 1)
    {
        bw_bfm_say("^1HUNT: ^7from round 5, every 5th round a Hunter comes for one of you.");
    }
    setdvar("bw_bfm_dbg", "running");
    level thread bw_bfm_loop();
}

// ---------------------------------------------------------------- helpers
bw_bfm_say(txt)
{
    level.bw_bfm_st = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_bfm_si = level.bw_bz; level.bw_bfm_si < level.players.size; level.bw_bfm_si++)
    {
        if (isdefined(level.players[level.bw_bfm_si]) && isplayer(level.players[level.bw_bfm_si]))
        {
            level.players[level.bw_bfm_si] iprintlnbold(level.bw_bfm_st);
        }
    }
}

bw_bfm_up(p)
{
    return isdefined(p) && isplayer(p) && isalive(p) && !istrue(p.inlaststand);
}

bw_bfm_pay_all(amt, extra_p, extra_amt)
{
    level.bw_bfm_pa = amt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_bfm_pi = level.bw_bz; level.bw_bfm_pi < level.players.size; level.bw_bfm_pi++)
    {
        level.bw_bfm_pp = level.players[level.bw_bfm_pi];
        if (bw_bfm_up(level.bw_bfm_pp))
        {
            level.bw_bfm_pp currency::add_currency_amount(#"essence", level.bw_bfm_pa, #"bw_bfm_bonus");
            if (isdefined(extra_p) && level.bw_bfm_pp == extra_p && isdefined(extra_amt) && extra_amt >= 1)
            {
                level.bw_bfm_pp currency::add_currency_amount(#"essence", extra_amt, #"bw_bfm_bonus");
            }
        }
    }
}

bw_bfm_meters(a, b)
{
    return int(distance(a, b) / 39.37);
}

// ---------------------------------------------------------------- LOCKDOWN
bw_bfm_lock_doors()
{
    if (!isdefined(level.a_s_doorbuys))
    {
        return;
    }
    level.bw_bfm_dn = level.bw_bz;
    foreach (s in level.a_s_doorbuys)
    {
        if (!isdefined(s))
        {
            continue;
        }
        if (!isdefined(s.bw_bfm_cost) && isdefined(s.script_cost))
        {
            s.bw_bfm_cost = s.script_cost;
        }
        if (!isdefined(s.script_cost) || s.script_cost < 900000)
        {
            s.script_cost = 999999;
            level.bw_bfm_dn = level.bw_bfm_dn + 1;
        }
    }
    if (level.bw_bfm_dn >= 1)
    {
        setdvar("bw_bfm_dbg", "lockdown: locked " + level.bw_bfm_dn + " doors");
    }
}

bw_bfm_door_spot(s)
{
    if (isdefined(s.interact) && isdefined(s.interact.origin))
    {
        return s.interact.origin;
    }
    return s.origin;
}

// team 1 stays at the start; team t (t >= 2) goes past the (t-1)-th nearest door, away from the start
bw_bfm_split()
{
    level.bw_bfm_tsz = getdvarint("bw_bf_teams", level.bw_bz);
    if (level.bw_bfm_tsz < 1 || level.bw_bfm_tsz > 18 || level.players.size < 2 || !isdefined(level.a_s_doorbuys))
    {
        return;
    }
    // doors nearest first (selection by repeated nearest pick)
    level.bw_bfm_left = [];
    // 11-29 LOCALS AUDIT: index loop on level.bw_bfm_s* fields (s was passed to a script call; was foreach)
    level.bw_bfm_sarr = level.a_s_doorbuys;
    level.bw_bfm_skeys = getarraykeys(level.bw_bfm_sarr);
    for (level.bw_bfm_si = level.bw_bz; level.bw_bfm_si < level.bw_bfm_skeys.size; level.bw_bfm_si++)
    {
        level.bw_bfm_s = level.bw_bfm_sarr[level.bw_bfm_skeys[level.bw_bfm_si]];
        if (isdefined(level.bw_bfm_s) && isdefined(bw_bfm_door_spot(level.bw_bfm_s)))
        {
            level.bw_bfm_left[level.bw_bfm_left.size] = bw_bfm_door_spot(level.bw_bfm_s);
        }
    }
    level.bw_bfm_ord = [];
    while (level.bw_bfm_left.size >= 1)
    {
        level.bw_bfm_bi = level.bw_bz;
        for (level.bw_bfm_k = 1; level.bw_bfm_k < level.bw_bfm_left.size; level.bw_bfm_k++)
        {
            if (distancesquared(level.bw_bfm_left[level.bw_bfm_k], level.bw_bfm_base) < distancesquared(level.bw_bfm_left[level.bw_bfm_bi], level.bw_bfm_base))
            {
                level.bw_bfm_bi = level.bw_bfm_k;
            }
        }
        level.bw_bfm_ord[level.bw_bfm_ord.size] = level.bw_bfm_left[level.bw_bfm_bi];
        level.bw_bfm_rest = [];
        for (level.bw_bfm_k = level.bw_bz; level.bw_bfm_k < level.bw_bfm_left.size; level.bw_bfm_k++)
        {
            if (level.bw_bfm_k != level.bw_bfm_bi)
            {
                level.bw_bfm_rest[level.bw_bfm_rest.size] = level.bw_bfm_left[level.bw_bfm_k];
            }
        }
        level.bw_bfm_left = level.bw_bfm_rest;
    }
    level.bw_bfm_moved = level.bw_bz;
    for (level.bw_bfm_i = level.bw_bz; level.bw_bfm_i < level.players.size; level.bw_bfm_i++)
    {
        level.bw_bfm_p = level.players[level.bw_bfm_i];
        level.bw_bfm_t = int(level.bw_bfm_i / level.bw_bfm_tsz);
        if (!isdefined(level.bw_bfm_p) || !isplayer(level.bw_bfm_p))
        {
            continue;
        }
        if (level.bw_bfm_t < 1)
        {
            level.bw_bfm_p iprintlnbold("LOCKDOWN: your team (1) holds the start room.");
            continue;
        }
        if (level.bw_bfm_t - 1 >= level.bw_bfm_ord.size)
        {
            level.bw_bfm_p iprintlnbold("LOCKDOWN: no free room for your team: you stay at the start.");
            continue;
        }
        level.bw_bfm_ds = level.bw_bfm_ord[level.bw_bfm_t - 1];
        level.bw_bfm_dir = vectornormalize(level.bw_bfm_ds - level.bw_bfm_base);
        level.bw_bfm_dir = (level.bw_bfm_dir[level.bw_bz], level.bw_bfm_dir[1], level.bw_bz);
        level.bw_bfm_m = level.bw_bfm_i - level.bw_bfm_t * level.bw_bfm_tsz;
        level.bw_bfm_tg = getclosestpointonnavmesh(level.bw_bfm_ds + level.bw_bfm_dir * (150 + level.bw_bfm_m * 40));
        if (!isdefined(level.bw_bfm_tg) || distance(level.bw_bfm_tg, level.bw_bfm_ds) > 450)
        {
            level.bw_bfm_p iprintlnbold("LOCKDOWN: no spot past your door: you stay at the start.");
            continue;
        }
        level.bw_bfm_p setorigin(level.bw_bfm_tg + (0, 0, 4));
        level.bw_bfm_moved = level.bw_bfm_moved + 1;
        level.bw_bfm_p iprintlnbold("LOCKDOWN: your team (" + (level.bw_bfm_t + 1) + ") holds this room.");
    }
    setdvar("bw_bfm_dbg", "lockdown: " + level.bw_bfm_moved + " players moved, " + level.bw_bfm_ord.size + " doors, teams of " + level.bw_bfm_tsz);
}

// ---------------------------------------------------------------- main loop (no waits inside the work)
bw_bfm_loop()
{
    level.bw_bfm_lock_t = gettime() + 5000;
    for (;;)
    {
        wait 0.25;
        level.bw_bfm_now = gettime();
        level.bw_bfm_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_bfm_rn) && level.bw_bfm_rn >= 1 && level.bw_bfm_rn != level.bw_bfm_round)
        {
            level.bw_bfm_round = level.bw_bfm_rn;
            bw_bfm_round_start();
        }
        if (level.bw_bfm_lock >= 1 && level.bw_bfm_now >= level.bw_bfm_lock_t)
        {
            level.bw_bfm_lock_t = level.bw_bfm_now + 5000;
            bw_bfm_lock_doors();
        }
        if (level.bw_bfm_cth >= 1)
        {
            bw_bfm_cth_tick();
        }
        if (level.bw_bfm_hunt >= 1)
        {
            bw_bfm_hunt_tick();
        }
    }
}

bw_bfm_round_start()
{
    if (level.bw_bfm_hunt >= 1 && level.bw_bfm_round >= 5 && level.bw_bfm_round % 5 == level.bw_bz && !isdefined(level.bw_bfm_hu))
    {
        level.bw_bfm_hu_at = level.bw_bfm_now + 10000;
        level.bw_bfm_hu_giveup = level.bw_bfm_now + 40000;
        setdvar("bw_bfm_dbg", "hunt: round " + level.bw_bfm_round + ", the Hunter rises soon");
    }
}

// ---------------------------------------------------------------- CAPTURE THE HOLOCRON
bw_bfm_cth_spot()
{
    level.bw_bfm_cs = undefined;
    level.bw_bfm_cd = -1;
    level.bw_bfm_zl = getaiarray(zm_utility::get_zombie_team());
    if (isdefined(level.bw_bfm_zl))
    {
        for (level.bw_bfm_zi = level.bw_bz; level.bw_bfm_zi < level.bw_bfm_zl.size; level.bw_bfm_zi++)
        {
            level.bw_bfm_z = level.bw_bfm_zl[level.bw_bfm_zi];
            if (!isdefined(level.bw_bfm_z) || !isalive(level.bw_bfm_z) || !isdefined(level.bw_bfm_z.origin))
            {
                continue;
            }
            level.bw_bfm_c = getclosestpointonnavmesh(level.bw_bfm_z.origin);
            if (!isdefined(level.bw_bfm_c))
            {
                continue;
            }
            level.bw_bfm_cdd = distance(level.bw_bfm_c, level.bw_bfm_base) + randomint(400);
            if (level.bw_bfm_cdd > level.bw_bfm_cd && distance(level.bw_bfm_c, level.bw_bfm_base) < 6000)
            {
                level.bw_bfm_cd = level.bw_bfm_cdd;
                level.bw_bfm_cs = level.bw_bfm_c;
            }
        }
    }
    if (isdefined(level.bw_bfm_cs) && level.bw_bfm_cd >= 600)
    {
        return level.bw_bfm_cs;
    }
    // no zombie far enough: a random spot around the base
    for (level.bw_bfm_ct = level.bw_bz; level.bw_bfm_ct < 12; level.bw_bfm_ct++)
    {
        level.bw_bfm_c = getclosestpointonnavmesh(level.bw_bfm_base + (randomintrange(-1400, 1400), randomintrange(-1400, 1400), 8));
        if (isdefined(level.bw_bfm_c) && distance(level.bw_bfm_c, level.bw_bfm_base) >= 500)
        {
            return level.bw_bfm_c;
        }
    }
    return level.bw_bfm_cs;
}

bw_bfm_cth_clear()
{
    if (isdefined(level.bw_bfm_hm))
    {
        level.bw_bfm_hm delete();
    }
    if (isdefined(level.bw_bfm_hmm))
    {
        level.bw_bfm_hmm delete();
    }
    level.bw_bfm_hm = undefined;
    level.bw_bfm_hmm = undefined;
    level.bw_bfm_hcar = undefined;
    level.bw_bfm_hs = level.bw_bz;
    level.bw_bfm_hnext = level.bw_bfm_now + 20000;
    setdvar("bw_bf_hud", "");
}

bw_bfm_cth_place(pos)
{
    level.bw_bfm_hm = spawn("script_model", pos + (0, 0, 30));
    if (!isdefined(level.bw_bfm_hm))
    {
        return;
    }
    level.bw_bfm_hm setmodel("tag_origin");
    if (isdefined(level.bw_bfm_fx_y))
    {
        playfxontag(level.bw_bfm_fx_y, level.bw_bfm_hm, "tag_origin");
    }
    // the visible holocron stand-in: own thread, so a model this map has not loaded only ends that thread
    level thread bw_bfm_cth_model(pos);
}

bw_bfm_cth_model(pos)
{
    level.bw_bfm_hmm = spawn("script_model", pos + (0, 0, 22));
    if (isdefined(level.bw_bfm_hmm))
    {
        level.bw_bfm_hmm setmodel("t10_zm_essence_container_orange");
    }
}

bw_bfm_cth_tick()
{
    if (level.bw_bfm_hs == level.bw_bz)
    {
        if (level.bw_bfm_now < level.bw_bfm_hnext || level.bw_bfm_round < 1)
        {
            return;
        }
        level.bw_bfm_hp = bw_bfm_cth_spot();
        if (!isdefined(level.bw_bfm_hp))
        {
            level.bw_bfm_hnext = level.bw_bfm_now + 5000;
            return;
        }
        level.bw_bfm_hpos = level.bw_bfm_hp;
        bw_bfm_cth_place(level.bw_bfm_hpos);
        level.bw_bfm_hs = 1;
        level.bw_bfm_hint_t = level.bw_bz;
        bw_bfm_say("^3A HOLOCRON ^7is out on the map (" + bw_bfm_meters(level.bw_bfm_hpos, level.bw_bfm_base) + " m from base).");
        setdvar("bw_bfm_dbg", "holocron out at " + level.bw_bfm_hpos);
        return;
    }
    if (level.bw_bfm_hs == 1 || level.bw_bfm_hs == 3)
    {
        // pick up
        for (level.bw_bfm_i = level.bw_bz; level.bw_bfm_i < level.players.size; level.bw_bfm_i++)
        {
            level.bw_bfm_p = level.players[level.bw_bfm_i];
            if (bw_bfm_up(level.bw_bfm_p) && distancesquared(level.bw_bfm_p.origin, level.bw_bfm_hpos) < 5184)
            {
                level.bw_bfm_hcar = level.bw_bfm_p;
                level.bw_bfm_hs = 2;
                if (isdefined(level.bw_bfm_hmm))
                {
                    level.bw_bfm_hmm delete();
                    level.bw_bfm_hmm = undefined;
                }
                level.bw_bfm_hcar iprintlnbold("^3YOU HAVE THE HOLOCRON: ^7bring it back to base (" + bw_bfm_meters(level.bw_bfm_hcar.origin, level.bw_bfm_base) + " m).");
                setdvar("bw_bfm_dbg", "holocron picked up");
                return;
            }
        }
        if (level.bw_bfm_hs == 3)
        {
            // dropped: 30 s untouched, or a zombie on it for 3 s, sends it back
            level.bw_bfm_zon = level.bw_bz;
            level.bw_bfm_zl = getaiarray(zm_utility::get_zombie_team());
            if (isdefined(level.bw_bfm_zl))
            {
                for (level.bw_bfm_zi = level.bw_bz; level.bw_bfm_zi < level.bw_bfm_zl.size; level.bw_bfm_zi++)
                {
                    level.bw_bfm_z = level.bw_bfm_zl[level.bw_bfm_zi];
                    if (isdefined(level.bw_bfm_z) && isalive(level.bw_bfm_z) && distancesquared(level.bw_bfm_z.origin, level.bw_bfm_hpos) < 5184)
                    {
                        level.bw_bfm_zon = 1;
                    }
                }
            }
            if (level.bw_bfm_zon < 1)
            {
                level.bw_bfm_hz_t = level.bw_bfm_now;
            }
            if (level.bw_bfm_now - level.bw_bfm_hdrop_t >= 30000 || level.bw_bfm_now - level.bw_bfm_hz_t >= 3000)
            {
                bw_bfm_cth_clear();
                bw_bfm_say("^3THE HOLOCRON ^7went back. A new one comes out in 20 s.");
                setdvar("bw_bfm_dbg", "holocron returned");
                return;
            }
        }
        bw_bfm_cth_hints(level.bw_bfm_hpos, "HOLOCRON");
        return;
    }
    if (level.bw_bfm_hs == 2)
    {
        if (!bw_bfm_up(level.bw_bfm_hcar))
        {
            // the carrier went down: dropped where it fell
            if (isdefined(level.bw_bfm_hcar) && isdefined(level.bw_bfm_hcar.origin))
            {
                level.bw_bfm_hpos = level.bw_bfm_hcar.origin;
            }
            if (isdefined(level.bw_bfm_hm))
            {
                level.bw_bfm_hm.origin = level.bw_bfm_hpos + (0, 0, 30);
            }
            level.bw_bfm_hcar = undefined;
            level.bw_bfm_hs = 3;
            level.bw_bfm_hdrop_t = level.bw_bfm_now;
            level.bw_bfm_hz_t = level.bw_bfm_now;
            bw_bfm_say("^3THE HOLOCRON ^7was dropped! Pick it up before it goes back.");
            return;
        }
        level.bw_bfm_hpos = level.bw_bfm_hcar.origin;
        if (isdefined(level.bw_bfm_hm))
        {
            level.bw_bfm_hm.origin = level.bw_bfm_hpos + (0, 0, 72);
        }
        if (distancesquared(level.bw_bfm_hpos, level.bw_bfm_base) < 19600)
        {
            level.bw_bfm_caps = level.bw_bfm_caps + 1;
            level.bw_bfm_cp = 750 + 50 * level.bw_bfm_round;
            if (level.bw_bfm_cp > 3000)
            {
                level.bw_bfm_cp = 3000;
            }
            bw_bfm_pay_all(level.bw_bfm_cp, level.bw_bfm_hcar, level.bw_bfm_cp);
            if (level.bw_bfm_caps % 3 == level.bw_bz)
            {
                level thread powerups::powerup_drop("full_ammo", level.bw_bfm_base + (0, 0, 40));
            }
            else
            {
                level thread powerups::powerup_drop(level.bw_bfm_pus[randomint(level.bw_bfm_pus.size)], level.bw_bfm_base + (0, 0, 40));
            }
            bw_bfm_say("^2HOLOCRON CAPTURED ^7(" + level.bw_bfm_caps + "): +" + level.bw_bfm_cp + " for everyone, double for the carrier.");
            setdvar("bw_bfm_dbg", "holocron captured " + level.bw_bfm_caps);
            bw_bfm_cth_clear();
            return;
        }
        bw_bfm_cth_hints(level.bw_bfm_base, "BASE");
    }
}

// every 8 s each player gets how far the holocron (or, for the carrier, the base) is
bw_bfm_cth_hints(pos, what)
{
    if (level.bw_bfm_now < level.bw_bfm_hint_t)
    {
        return;
    }
    level.bw_bfm_hint_t = level.bw_bfm_now + 8000;
    for (level.bw_bfm_hi = level.bw_bz; level.bw_bfm_hi < level.players.size; level.bw_bfm_hi++)
    {
        level.bw_bfm_hp2 = level.players[level.bw_bfm_hi];
        if (!bw_bfm_up(level.bw_bfm_hp2))
        {
            continue;
        }
        if (isdefined(level.bw_bfm_hcar) && level.bw_bfm_hp2 == level.bw_bfm_hcar)
        {
            level.bw_bfm_hp2 iprintln("BASE: " + bw_bfm_meters(level.bw_bfm_hp2.origin, level.bw_bfm_base) + " m");
        }
        else
        {
            level.bw_bfm_hp2 iprintln(what + ": " + bw_bfm_meters(level.bw_bfm_hp2.origin, pos) + " m");
        }
    }
    setdvar("bw_bf_hud", what + " " + bw_bfm_meters(level.bw_bfm_base, pos) + " m from base");
}

// ---------------------------------------------------------------- HUNT
bw_bfm_hunt_target()
{
    level.bw_bfm_ht = undefined;
    level.bw_bfm_hc = [];
    for (level.bw_bfm_hi = level.bw_bz; level.bw_bfm_hi < level.players.size; level.bw_bfm_hi++)
    {
        if (bw_bfm_up(level.players[level.bw_bfm_hi]))
        {
            level.bw_bfm_hc[level.bw_bfm_hc.size] = level.players[level.bw_bfm_hi];
        }
    }
    if (level.bw_bfm_hc.size >= 1)
    {
        level.bw_bfm_ht = level.bw_bfm_hc[randomint(level.bw_bfm_hc.size)];
    }
    return level.bw_bfm_ht;
}

bw_bfm_hunt_name(p)
{
    if (isdefined(p) && isdefined(p.name) && isstring(p.name) && p.name != "")
    {
        return p.name;
    }
    return "A PLAYER";
}

bw_bfm_hunt_tick()
{
    // waiting to rise
    if (!isdefined(level.bw_bfm_hu) && level.bw_bfm_hu_at >= 1)
    {
        if (level.bw_bfm_now < level.bw_bfm_hu_at)
        {
            return;
        }
        if (level.bw_bfm_now >= level.bw_bfm_hu_giveup)
        {
            level.bw_bfm_hu_at = level.bw_bz;
            setdvar("bw_bfm_dbg", "hunt: no zombie to raise this round");
            return;
        }
        level.bw_bfm_zl = getaiarray(zm_utility::get_zombie_team());
        if (!isdefined(level.bw_bfm_zl))
        {
            return;
        }
        level.bw_bfm_pick = undefined;
        for (level.bw_bfm_zi = level.bw_bz; level.bw_bfm_zi < level.bw_bfm_zl.size; level.bw_bfm_zi++)
        {
            level.bw_bfm_z = level.bw_bfm_zl[level.bw_bfm_zi];
            if (isdefined(level.bw_bfm_z) && isalive(level.bw_bfm_z) && level.bw_bfm_z.aicategory === "normal")
            {
                level.bw_bfm_pick = level.bw_bfm_z;
                break;
            }
        }
        if (!isdefined(level.bw_bfm_pick))
        {
            return;
        }
        level.bw_bfm_hu_tgt = bw_bfm_hunt_target();
        if (!isdefined(level.bw_bfm_hu_tgt))
        {
            return;
        }
        level.bw_bfm_hu = level.bw_bfm_pick;
        level.bw_bfm_hu_at = level.bw_bz;
        level.bw_bfm_hu_leaving = level.bw_bz;
        level.bw_bfm_hunts = level.bw_bfm_hunts + 1;
        level.bw_bfm_hhp = 4000 + 700 * level.bw_bfm_round;
        level.bw_bfm_hhp = int(level.bw_bfm_hhp * (1 + 0.6 * (level.players.size - 1)));
        if (level.bw_bfm_hhp > 250000)
        {
            level.bw_bfm_hhp = 250000;
        }
        level.bw_bfm_hu.maxhealth = level.bw_bfm_hhp;
        level.bw_bfm_hu.health = level.bw_bfm_hhp;
        level.bw_bfm_hu.favoriteenemy = level.bw_bfm_hu_tgt;
        level.bw_bfm_hu.bw_bfm_hunter = 1;
        if (getdvarint("bw_bf_hunt_scale", level.bw_bz) >= 101)
        {
            level.bw_bfm_hu setscale(getdvarint("bw_bf_hunt_scale", level.bw_bz) / 100);
        }
        level.bw_bfm_hu_m = spawn("script_model", level.bw_bfm_hu.origin + (0, 0, 80));
        if (isdefined(level.bw_bfm_hu_m))
        {
            level.bw_bfm_hu_m setmodel("tag_origin");
            if (isdefined(level.bw_bfm_fx_y))
            {
                playfxontag(level.bw_bfm_fx_y, level.bw_bfm_hu_m, "tag_origin");
            }
        }
        level.bw_bfm_hu_end = level.bw_bfm_now + 90000;
        level.bw_bfm_hint_h = level.bw_bz;
        bw_bfm_say("^1THE HUNTER ^7is after " + bw_bfm_hunt_name(level.bw_bfm_hu_tgt) + "! Survive 90 s, or kill it for double.");
        level.bw_bfm_hu_tgt iprintlnbold("^1THE HUNTER IS AFTER YOU.");
        setdvar("bw_bfm_dbg", "hunt " + level.bw_bfm_hunts + ": " + level.bw_bfm_hhp + " health");
        return;
    }
    if (!isdefined(level.bw_bfm_hu))
    {
        return;
    }
    if (!isalive(level.bw_bfm_hu))
    {
        // killed (the kill callback paid) or gone
        bw_bfm_hunt_clear();
        return;
    }
    if (isdefined(level.bw_bfm_hu_m))
    {
        level.bw_bfm_hu_m.origin = level.bw_bfm_hu.origin + (0, 0, 80);
    }
    if (!bw_bfm_up(level.bw_bfm_hu_tgt))
    {
        level.bw_bfm_hu_tgt = bw_bfm_hunt_target();
        if (isdefined(level.bw_bfm_hu_tgt))
        {
            bw_bfm_say("^1THE HUNTER ^7now hunts " + bw_bfm_hunt_name(level.bw_bfm_hu_tgt) + ".");
            level.bw_bfm_hu_tgt iprintlnbold("^1THE HUNTER IS AFTER YOU.");
        }
    }
    if (isdefined(level.bw_bfm_hu_tgt))
    {
        level.bw_bfm_hu.favoriteenemy = level.bw_bfm_hu_tgt;
    }
    if (level.bw_bfm_now >= level.bw_bfm_hint_h)
    {
        level.bw_bfm_hint_h = level.bw_bfm_now + 15000;
        level.bw_bfm_left_s = int((level.bw_bfm_hu_end - level.bw_bfm_now) / 1000);
        setdvar("bw_bf_hud", "HUNTER " + level.bw_bfm_left_s + " s");
        if (isdefined(level.bw_bfm_hu_tgt))
        {
            level.bw_bfm_hu_tgt iprintln("HUNTER: " + bw_bfm_meters(level.bw_bfm_hu_tgt.origin, level.bw_bfm_hu.origin) + " m away, " + level.bw_bfm_left_s + " s left");
        }
    }
    if (level.bw_bfm_now >= level.bw_bfm_hu_end)
    {
        // survived: it leaves without paying
        level.bw_bfm_hu_leaving = 1;
        level.bw_bfm_sp = 1000 + 100 * level.bw_bfm_round;
        if (level.bw_bfm_sp > 5000)
        {
            level.bw_bfm_sp = 5000;
        }
        bw_bfm_pay_all(level.bw_bfm_sp, undefined, undefined);
        bw_bfm_say("^2YOU OUTLASTED THE HUNTER: ^7+" + level.bw_bfm_sp + " for everyone standing.");
        setdvar("bw_bfm_dbg", "hunt survived");
        level.bw_bfm_hu kill();
        bw_bfm_hunt_clear();
    }
}

bw_bfm_hunt_clear()
{
    if (isdefined(level.bw_bfm_hu_m))
    {
        level.bw_bfm_hu_m delete();
    }
    level.bw_bfm_hu_m = undefined;
    level.bw_bfm_hu = undefined;
    level.bw_bfm_hu_tgt = undefined;
    setdvar("bw_bf_hud", "");
}

// self = the AI that died
bw_bfm_on_killed(params)
{
    if (!isdefined(self) || !isdefined(self.bw_bfm_hunter))
    {
        return;
    }
    self.bw_bfm_hunter = undefined;
    if (isdefined(level.bw_bfm_hu_leaving) && level.bw_bfm_hu_leaving >= 1)
    {
        level.bw_bfm_hu_leaving = level.bw_bz;
        return;
    }
    level.bw_bfm_kp = 1000 + 100 * level.bw_bfm_round;
    if (level.bw_bfm_kp > 5000)
    {
        level.bw_bfm_kp = 5000;
    }
    level.bw_bfm_kp = level.bw_bfm_kp * 2;
    bw_bfm_pay_all(level.bw_bfm_kp, undefined, undefined);
    level thread powerups::powerup_drop("full_ammo", self.origin + (0, 0, 40));
    bw_bfm_say("^2THE HUNTER IS DOWN: ^7+" + level.bw_bfm_kp + " for everyone standing, and a Max Ammo.");
    setdvar("bw_bfm_dbg", "hunt killed");
}
