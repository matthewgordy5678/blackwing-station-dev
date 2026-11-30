#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - BO3 PLAY rows SIDE TASKS + TASK CRATES on BO7 (PARITY 2 helper, 11-29). Our own code,
// rebuilt from outbreak_any_tasks.gsc (the idea of BO6's S.A.M. tasks). BO7 has no free task terminal prop to use, so a
// task starts from the Settings button or by itself every 2nd round; its spot is where the host stands (a map marker
// is drawn there by zm_blackwing_parity2_marker.gsc from level.bw_p2_mark_pos). One task at a time, 90 s:
//   CULL kill N in the marked area | MELEE N melee kills | HEADS N headshot kills | HOLD a player at the marker 25 s |
//   CROUCH N kills crouched or prone | POINT-BLANK N kills with the zombie within 120 | SURVIVE someone inside 40 s
//   (N grows by half for each extra player; computer teammates' kills count: the tasks are the team's)
//   bw_p2_tasks      1 = SIDE TASKS on (a task every 2nd round start when none runs)
//   bw_p2_task_go    one-shot: start a task now
//   bw_p2_crates     0 = a done task pays at once (1500 each + a power-up) | 1 = TASK CRATES: each done task lifts the
//                    team crate one tier (COMMON, RARE, EPIC, LEGENDARY); claim it with bw_p2_task_claim
//   bw_p2_task_claim one-shot: claim the crate (everyone gets the tier's reward, the crate goes back to empty)
// HUD (lua): bw_p2_hud_task = "TASK ..." / "CRATE ..." or "".
// Kronos rules: no literal 0 (level.bw_sz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2s_gsc = "loaded", bw_p2s_dbg = last step.

autoexec bw_s_init()
{
    level thread bw_s_main();
}

bw_s_main()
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
    level.bw_sz = int("0");
    level.bw_s_round = level.bw_sz;
    level.bw_s_active = level.bw_sz;
    level.bw_s_kind = level.bw_sz;
    level.bw_s_count = level.bw_sz;
    level.bw_s_need = level.bw_sz;
    level.bw_s_ends = level.bw_sz;
    level.bw_s_pos = undefined;
    level.bw_s_tier = level.bw_sz;
    level.bw_s_done = level.bw_sz;
    level.bw_s_failed = level.bw_sz;
    level.bw_s_last_hud = "";
    level.bw_p2_mark_pos = undefined;
    level.bw_s_names = [];
    level.bw_s_names[level.bw_s_names.size] = "CULL";
    level.bw_s_names[level.bw_s_names.size] = "MELEE";
    level.bw_s_names[level.bw_s_names.size] = "HEADS";
    level.bw_s_names[level.bw_s_names.size] = "HOLD";
    level.bw_s_names[level.bw_s_names.size] = "CROUCH";
    level.bw_s_names[level.bw_s_names.size] = "POINT-BLANK";
    level.bw_s_names[level.bw_s_names.size] = "SURVIVE";
    level.bw_s_tiers = [];
    level.bw_s_tiers[level.bw_s_tiers.size] = "EMPTY";
    level.bw_s_tiers[level.bw_s_tiers.size] = "COMMON";
    level.bw_s_tiers[level.bw_s_tiers.size] = "RARE";
    level.bw_s_tiers[level.bw_s_tiers.size] = "EPIC";
    level.bw_s_tiers[level.bw_s_tiers.size] = "LEGENDARY";
    level.bw_s_pus = [];
    level.bw_s_pus[level.bw_s_pus.size] = "full_ammo";
    level.bw_s_pus[level.bw_s_pus.size] = "insta_kill";
    level.bw_s_pus[level.bw_s_pus.size] = "double_points";
    level.bw_s_pus[level.bw_s_pus.size] = "free_perk";
    level.bw_s_pus[level.bw_s_pus.size] = "full_armor";
    setdvar("bw_p2_hud_task", "");
    setdvar("bw_p2s_gsc", "loaded");
    setdvar("bw_p2s_dbg", "main");
    level callback::add(#"on_ai_killed", &bw_s_on_killed);
    level thread bw_s_loop();
    setdvar("bw_p2s_dbg", "hooked");
}

bw_s_say(txt)
{
    level.bw_s_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_s_si = level.bw_sz; level.bw_s_si < level.players.size; level.bw_s_si++)
    {
        if (isdefined(level.players[level.bw_s_si]) && isplayer(level.players[level.bw_s_si]))
        {
            level.players[level.bw_s_si] iprintlnbold(level.bw_s_say_t);
        }
    }
}

bw_s_host()
{
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_s_hi = level.bw_sz; level.bw_s_hi < level.players.size; level.bw_s_hi++)
    {
        if (isdefined(level.players[level.bw_s_hi]) && isplayer(level.players[level.bw_s_hi]) && isalive(level.players[level.bw_s_hi]))
        {
            return level.players[level.bw_s_hi];
        }
    }
    return undefined;
}

// ---------------------------------------------------------------- the loop (0.5 s)
bw_s_loop()
{
    for (;;)
    {
        wait 0.5;
        if (getdvarint("bw_enabled", 1) < 1)
        {
            continue;
        }
        level.bw_s_go = getdvarint("bw_p2_task_go", level.bw_sz) >= 1;
        if (level.bw_s_go)
        {
            setdvar("bw_p2_task_go", "0");
        }
        level.bw_s_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_s_rn) && level.bw_s_rn >= 1 && level.bw_s_rn != level.bw_s_round)
        {
            level.bw_s_round = level.bw_s_rn;
            if (getdvarint("bw_p2_tasks", level.bw_sz) >= 1 && level.bw_s_round >= 2 && (level.bw_s_round % 2) < 1)
            {
                level.bw_s_go = 1;
            }
        }
        if (level.bw_s_go && !level.bw_s_active)
        {
            level bw_s_start();
        }
        if (level.bw_s_active)
        {
            level bw_s_tick();
        }
        if (getdvarint("bw_p2_task_claim", level.bw_sz) >= 1)
        {
            setdvar("bw_p2_task_claim", "0");
            level bw_s_claim();
        }
        // HUD line
        level.bw_s_hud = "";
        if (level.bw_s_active)
        {
            level.bw_s_left = int((level.bw_s_ends - gettime()) / 1000);
            if (level.bw_s_left < 1)
            {
                level.bw_s_left = level.bw_sz;
            }
            level.bw_s_hud = "TASK " + level.bw_s_names[level.bw_s_kind] + " " + int(level.bw_s_count) + "/" + level.bw_s_need + "  " + level.bw_s_left + " S";
        }
        else if (getdvarint("bw_p2_crates", level.bw_sz) >= 1 && level.bw_s_tier >= 1)
        {
            level.bw_s_hud = "CRATE " + level.bw_s_tiers[level.bw_s_tier] + " (CLAIM IN SETTINGS)";
        }
        if (level.bw_s_hud != level.bw_s_last_hud)
        {
            level.bw_s_last_hud = level.bw_s_hud;
            setdvar("bw_p2_hud_task", level.bw_s_hud);
        }
    }
}

bw_s_start()
{
    level.bw_s_h = bw_s_host();
    if (!isdefined(level.bw_s_h))
    {
        return;
    }
    level.bw_s_kind = randomint(level.bw_s_names.size);
    level.bw_s_pos = level.bw_s_h.origin;
    level.bw_s_count = level.bw_sz;
    level.bw_s_ends = gettime() + 90000;
    level.bw_s_extra = level.players.size - 1;
    if (level.bw_s_extra < 1)
    {
        level.bw_s_extra = level.bw_sz;
    }
    level.bw_s_base = 15;
    if (level.bw_s_kind == 1)
    {
        level.bw_s_base = 8;
    }
    else if (level.bw_s_kind == 2)
    {
        level.bw_s_base = 12;
    }
    else if (level.bw_s_kind == 3)
    {
        level.bw_s_base = 25;
    }
    else if (level.bw_s_kind == 4 || level.bw_s_kind == 5)
    {
        level.bw_s_base = 10;
    }
    else if (level.bw_s_kind == 6)
    {
        level.bw_s_base = 40;
    }
    level.bw_s_need = level.bw_s_base;
    if (level.bw_s_kind != 3 && level.bw_s_kind != 6)
    {
        level.bw_s_need = int(level.bw_s_base + level.bw_s_base * level.bw_s_extra / 2);
    }
    level.bw_s_active = 1;
    level.bw_p2_mark_pos = level.bw_s_pos;
    if (level.bw_s_kind < 1)
    {
        bw_s_say("^3SIDE TASK: CULL ^7- kill " + level.bw_s_need + " zombies inside the marked area (90 s)");
    }
    else if (level.bw_s_kind == 1)
    {
        bw_s_say("^3SIDE TASK: MELEE ^7- " + level.bw_s_need + " melee kills (90 s)");
    }
    else if (level.bw_s_kind == 2)
    {
        bw_s_say("^3SIDE TASK: HEADS ^7- " + level.bw_s_need + " headshot kills (90 s)");
    }
    else if (level.bw_s_kind == 3)
    {
        bw_s_say("^3SIDE TASK: HOLD ^7- keep someone at the marker for 25 s (90 s)");
    }
    else if (level.bw_s_kind == 4)
    {
        bw_s_say("^3SIDE TASK: CROUCH ^7- " + level.bw_s_need + " kills crouched or prone (90 s)");
    }
    else if (level.bw_s_kind == 5)
    {
        bw_s_say("^3SIDE TASK: POINT-BLANK ^7- " + level.bw_s_need + " kills up close (90 s)");
    }
    else
    {
        bw_s_say("^3SIDE TASK: SURVIVE ^7- keep someone inside the marked area for 40 s (90 s)");
    }
    setdvar("bw_p2s_dbg", "task " + level.bw_s_names[level.bw_s_kind] + " need " + level.bw_s_need);
}

bw_s_tick()
{
    // HOLD (200) and SURVIVE (600): half a second for each tick with someone inside
    if (level.bw_s_kind == 3 || level.bw_s_kind == 6)
    {
        level.bw_s_r = 200;
        if (level.bw_s_kind == 6)
        {
            level.bw_s_r = 600;
        }
        for (level.bw_s_pi = level.bw_sz; level.bw_s_pi < level.players.size; level.bw_s_pi++)
        {
            level.bw_s_p = level.players[level.bw_s_pi];
            if (isdefined(level.bw_s_p) && isalive(level.bw_s_p) && !istrue(level.bw_s_p.inlaststand) && distance(level.bw_s_p.origin, level.bw_s_pos) < level.bw_s_r)
            {
                level.bw_s_count = level.bw_s_count + 0.5;
                break;
            }
        }
    }
    if (level.bw_s_count >= level.bw_s_need)
    {
        level bw_s_finish(1);
    }
    else if (gettime() >= level.bw_s_ends)
    {
        level bw_s_finish(level.bw_sz);
    }
}

bw_s_finish(ok)
{
    level.bw_s_ok = ok;
    level.bw_s_active = level.bw_sz;
    level.bw_p2_mark_pos = undefined;
    if (!level.bw_s_ok)
    {
        level.bw_s_failed = level.bw_s_failed + 1;
        bw_s_say("^1SIDE TASK FAILED");
        setdvar("bw_p2s_dbg", "task failed (" + level.bw_s_failed + ")");
        return;
    }
    level.bw_s_done = level.bw_s_done + 1;
    setdvar("bw_p2s_dbg", "task done (" + level.bw_s_done + ")");
    if (getdvarint("bw_p2_crates", level.bw_sz) >= 1)
    {
        if (level.bw_s_tier < 4)
        {
            level.bw_s_tier = level.bw_s_tier + 1;
        }
        bw_s_say("^2SIDE TASK DONE! ^7the team crate is " + level.bw_s_tiers[level.bw_s_tier] + " - claim it in Settings or do another task");
        return;
    }
    bw_s_say("^2SIDE TASK DONE! ^7+1500 for everyone and a power-up at the marker");
    for (level.bw_s_ri = level.bw_sz; level.bw_s_ri < level.players.size; level.bw_s_ri++)
    {
        if (isdefined(level.players[level.bw_s_ri]) && isplayer(level.players[level.bw_s_ri]))
        {
            level.players[level.bw_s_ri] currency::add_currency_amount(#"essence", 1500, #"bw_pm_bonus");
        }
    }
    level thread powerups::powerup_drop(level.bw_s_pus[randomint(level.bw_s_pus.size)], level.bw_s_pos + (0, 0, 40));
}

bw_s_claim()
{
    if (level.bw_s_tier < 1)
    {
        bw_s_say("TASK CRATE: empty - finish a side task first");
        return;
    }
    level.bw_s_ct = level.bw_s_tier;
    level.bw_s_tier = level.bw_sz;
    level.bw_s_pay = 1000;
    if (level.bw_s_ct == 2)
    {
        level.bw_s_pay = 2500;
    }
    if (level.bw_s_ct == 3)
    {
        level.bw_s_pay = 4000;
    }
    if (level.bw_s_ct >= 4)
    {
        level.bw_s_pay = 6000;
    }
    for (level.bw_s_ci = level.bw_sz; level.bw_s_ci < level.players.size; level.bw_s_ci++)
    {
        level.bw_s_cp = level.players[level.bw_s_ci];
        if (!isdefined(level.bw_s_cp) || !isplayer(level.bw_s_cp))
        {
            continue;
        }
        level.bw_s_cp currency::add_currency_amount(#"essence", level.bw_s_pay, #"bw_pm_bonus");
        if (level.bw_s_ct >= 3 && isalive(level.bw_s_cp))
        {
            level.bw_s_cp zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        }
    }
    level.bw_s_h = bw_s_host();
    if (isdefined(level.bw_s_h) && level.bw_s_ct >= 2)
    {
        level thread powerups::powerup_drop(level.bw_s_pus[randomint(level.bw_s_pus.size)], level.bw_s_h.origin + (60, 0, 40));
    }
    if (isdefined(level.bw_s_h) && level.bw_s_ct >= 4)
    {
        level thread powerups::powerup_drop("full_ammo", level.bw_s_h.origin + (-60, 0, 40));
        level thread powerups::powerup_drop("insta_kill", level.bw_s_h.origin + (0, 60, 40));
        level thread powerups::powerup_drop("double_points", level.bw_s_h.origin + (0, -60, 40));
    }
    bw_s_say("^2TASK CRATE " + level.bw_s_tiers[level.bw_s_ct] + ": ^7+" + level.bw_s_pay + " each");
    setdvar("bw_p2s_dbg", "crate claimed tier " + level.bw_s_ct);
}

// ---------------------------------------------------------------- kills (self = the zombie)
bw_s_on_killed(params)
{
    if (!level.bw_s_active || !isdefined(self) || !isdefined(params))
    {
        return;
    }
    if (level.bw_s_kind == 3 || level.bw_s_kind == 6)
    {
        return;
    }
    level.bw_s_ka = params.eattacker;
    if (isdefined(level.bw_s_ka) && !isplayer(level.bw_s_ka) && isdefined(level.bw_s_ka.owner) && isplayer(level.bw_s_ka.owner))
    {
        level.bw_s_ka = level.bw_s_ka.owner;
    }
    if (!isdefined(level.bw_s_ka) || !(isplayer(level.bw_s_ka) || isdefined(level.bw_s_ka.bwc_slot)))
    {
        return;
    }
    level.bw_s_kpos = self.origin;
    level.bw_s_mod = params.smeansofdeath;
    level.bw_s_loc = params.shitloc;
    level.bw_s_add = level.bw_sz;
    if (level.bw_s_kind < 1)
    {
        level.bw_s_add = distance(level.bw_s_kpos, level.bw_s_pos) < 600;
    }
    else if (level.bw_s_kind == 1)
    {
        level.bw_s_add = level.bw_s_mod === "MOD_MELEE";
    }
    else if (level.bw_s_kind == 2)
    {
        level.bw_s_add = (level.bw_s_loc === "head" || level.bw_s_loc === "helmet" || level.bw_s_loc === "neck" || level.bw_s_mod === "MOD_HEAD_SHOT");
    }
    else if (level.bw_s_kind == 4)
    {
        level.bw_s_add = isplayer(level.bw_s_ka) && (level.bw_s_ka getstance() == "crouch" || level.bw_s_ka getstance() == "prone");
    }
    else if (level.bw_s_kind == 5)
    {
        level.bw_s_add = distance(level.bw_s_kpos, level.bw_s_ka.origin) < 120;
    }
    if (level.bw_s_add)
    {
        level.bw_s_count = level.bw_s_count + 1;
    }
}
