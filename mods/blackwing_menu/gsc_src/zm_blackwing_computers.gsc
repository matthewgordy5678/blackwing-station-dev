#using scripts\common\utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using scripts\common\weapon;
#using scripts\common\callbacks;
#using scripts\common\status_effects\effect_charm;
#using scripts\mp\zm\systems\zm_armor;
#using scripts\mp\zm\systems\agent_manager;
#using script_3b64eb40368c1450;
#using script_4e3b2b1d9542e66b;
#using script_4fca32f463c5e4fa;
#using script_25a8fa2ac8997425;
#using script_3a9d7a7cfee99885;
#using script_aa3bac81ad4fc8e;
#using script_427ce33ec0c820cf;
#using script_4f24ca7a470a5fa8;
#using script_724b8f06df0c96b1;
#using script_734dce84c468439b;
#using script_1f6b7243f8d72fef;
#using script_53d9b43dfecd95ed;
#using script_681a06cc8e9fcb34;
#using script_7b92812967b04687;
#using script_6c2f6a14fa53759e;
#using script_6b0663a111030b30;
#using script_c1369b1abe9a0d1;
#using script_8c8e132af264960;
#using script_1ade2fa7cae9593d;

autoexec bw_computers_init()
{
    level.bw_zm_computer_join = &bw_computer_join;
    level thread bw_computers_register_late();
    level thread bw_computers_follow();
}

// 11-28: computer teammates are friendly AI spawned by Forge Tools (+1 Computer sets scr_gb_spawn "<kind> friendly";
// Forge keeps them in level.gb_spawned, a level field, no cross-file call). Forge turns them with Brain Rot, so the
// game's own turned-zombie AI does the walking and the hitting; this file is the "squad brain" on top, every 0.5 s.
// 11-29 (smart like BO3):
//   - squads of 4: card slot 1-4 = squad 1, 5-8 = squad 2, ... With several players each squad follows a different
//     player (squad 1 -> player 1, squad 2 -> player 2, ...); with one player all squads follow the host.
//   - formation: each squad has its own spot behind / beside its leader (behind, back-left, back-right, left, right,
//     then a wider ring), the 4 members stand side by side in it, snapped onto the navmesh -> they spread out.
//   - catch-up: a computer is teleported to its formation spot when it is far (bw_comp_far, 700 = ~18 m), when it
//     has been more than bw_comp_leash (420) away for 6 s while not fighting, when it is stuck (hardly moved for 3 s
//     while away), or when it is on another floor for 3 s. 1.5 s cooldown per computer, so no teleport spam.
//   - doorways: a computer standing on top of a player (inside ~52 units) for 1.5 s steps aside (pushed away from the
//     player onto the navmesh, else to its formation spot).
//   - fight near the player: zombies within 650 of a leader become the favourite enemy of that leader's squad
//     (bw_comp_focus 1, own thread so it can't stop the brain); if the leader is pressed (zombie inside 250) and a
//     squad member is busy far away, it is pulled back to the leader (5 s cooldown).
//   - revive: every downed player (not only the host) gets the nearest free computer moved next to them; 3 s after
//     it is there, the player gets a self revive (the call phantom_menu's "Self revives" uses). One per down.
//   - bw_comp_cmd "regroup|N" puts every computer on its formation spot; "dismiss|N" kills them all.
//   - kills from on_ai_killed; publishes bw_comp_hud / bw_comp_count (HUD cards) and bw_comp_dbg (counters).
// KRONOS RULES: only builtins that appear in linked scripts (no physicstrace / playerphysicstrace / vectortoangles /
// getdvarstring), no new cross-file calls, no literal 0 anywhere (it comes out undefined in this build: zero is
// level.bwc_z = int("0"), negatives come from int("-N")), no true/false.
bw_computers_follow()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    bw_comp_consts();
    level callback::add(#"on_ai_killed", &bw_comp_on_kill);
    for (;;)
    {
        wait 0.5;
        bw_comp_tick();
    }
}

// formation tables (zero / negatives without literals)
bw_comp_consts()
{
    level.bwc_z = int("0");
    // squad spots around the leader, degrees from his facing: behind, back-left, back-right, left, right
    level.bwc_ang = [];
    level.bwc_ang[level.bwc_ang.size] = 180;
    level.bwc_ang[level.bwc_ang.size] = 140;
    level.bwc_ang[level.bwc_ang.size] = 220;
    level.bwc_ang[level.bwc_ang.size] = 100;
    level.bwc_ang[level.bwc_ang.size] = 260;
    // the 4 members of a squad: side by side, the outer two a step further back
    level.bwc_lat = [];
    level.bwc_lat[level.bwc_lat.size] = int("-40");
    level.bwc_lat[level.bwc_lat.size] = 40;
    level.bwc_lat[level.bwc_lat.size] = int("-110");
    level.bwc_lat[level.bwc_lat.size] = 110;
    level.bwc_dep = [];
    level.bwc_dep[level.bwc_dep.size] = 1;
    level.bwc_dep[level.bwc_dep.size] = 1;
    level.bwc_dep[level.bwc_dep.size] = 40;
    level.bwc_dep[level.bwc_dep.size] = 40;
    level.bwc_n_tp = int("0");
    level.bwc_n_stuck = int("0");
    level.bwc_n_block = int("0");
    level.bwc_n_pull = int("0");
    level.bwc_n_rev = int("0");
    level.bwc_pick_t = int("0");
}

bw_comp_on_kill(params)
{
    if (!isdefined(params) || !isdefined(params.eattacker))
    {
        return;
    }
    if (isdefined(params.eattacker.bwc_slot) && isdefined(params.eattacker.bwc_kills))
    {
        params.eattacker.bwc_kills = params.eattacker.bwc_kills + 1;
    }
}

bw_comp_tick()
{
    level.bwc_beat = gettime();   // 11-29: heartbeat for the Bot Brain watchdog
    if (!isdefined(level.bwc_z))
    {
        bw_comp_consts();
    }
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return;
    }
    host = level.players[level.players.size - level.players.size];
    if (!isdefined(host) || !isdefined(host.origin))
    {
        return;
    }
    // friendlies alive right now
    level.bwc_list = [];
    if (isdefined(level.gb_spawned))
    {
        foreach (ai in level.gb_spawned)
        {
            if (!isdefined(ai) || !isalive(ai) || !isdefined(ai.origin))
            {
                continue;
            }
            if (isdefined(host.team) && isdefined(ai.team) && ai.team != host.team)
            {
                continue;   // only our friendlies, never Forge's hostile spawns
            }
            if (isdefined(ai.bwbb_zfill))
            {
                continue;   // 11-29: a Bot Brain max-zombies fill spawn, even if a Brain Rot turned it friendly
            }
            level.bwc_list[level.bwc_list.size] = ai;
        }
    }
    // 11-29 LOCALS AUDIT: the loops in this function whose body calls a script function walk getarraykeys() with
    // an index on level.bwc_tk_* fields (was foreach; Kronos: foreach + script call in the body is unreliable)
    level.bwc_tk_arr = level.bwc_list;
    level.bwc_tk_keys = getarraykeys(level.bwc_tk_arr);
    for (level.bwc_tk_i = int("0"); level.bwc_tk_i < level.bwc_tk_keys.size; level.bwc_tk_i++)
    {
        level.bwc_tk_ai = level.bwc_tk_arr[level.bwc_tk_keys[level.bwc_tk_i]];
        if (!isdefined(level.bwc_tk_ai.bwc_slot))
        {
            level.bwc_tk_ai bw_comp_register();
        }
    }
    // leaders = players who are up (squads follow them); threat = nearest zombie to each leader
    level.bwc_leaders = [];
    level.bwc_tk_arr = level.players;
    level.bwc_tk_keys = getarraykeys(level.bwc_tk_arr);
    for (level.bwc_tk_i = int("0"); level.bwc_tk_i < level.bwc_tk_keys.size; level.bwc_tk_i++)
    {
        level.bwc_tk_p = level.bwc_tk_arr[level.bwc_tk_keys[level.bwc_tk_i]];
        if (isdefined(level.bwc_tk_p) && isalive(level.bwc_tk_p) && isdefined(level.bwc_tk_p.origin) && !(isdefined(level.bwc_tk_p.inlaststand) && level.bwc_tk_p.inlaststand))
        {
            level.bwc_leaders[level.bwc_leaders.size] = level.bwc_tk_p;
            level.bwc_tk_p.bwc_threat = bw_comp_nearest_hostile(level.bwc_tk_p.origin, 650, level.bwc_tk_p.team);
        }
    }
    level.bwc_tk_arr = level.bwc_list;
    level.bwc_tk_keys = getarraykeys(level.bwc_tk_arr);
    for (level.bwc_tk_i = int("0"); level.bwc_tk_i < level.bwc_tk_keys.size; level.bwc_tk_i++)
    {
        level.bwc_tk_ai = level.bwc_tk_arr[level.bwc_tk_keys[level.bwc_tk_i]];
        if (isdefined(level.bwc_tk_ai) && isalive(level.bwc_tk_ai) && isdefined(level.bwc_tk_ai.bwc_slot) && level.bwc_tk_ai.bwc_slot < 251)
        {
            level.bwc_tk_ai.bwc_leader = bw_comp_leader_for(level.bwc_tk_ai);
        }
    }
    bw_comp_command(host);
    // 11-29: Operators grid picks made after a computer joined (every 2 s)
    level.bwc_pick_t = level.bwc_pick_t + 1;
    if (level.bwc_pick_t >= 4)
    {
        level.bwc_pick_t = int("0");
        bw_comp_pick_refresh();
    }
    bw_comp_revive_all();
    if (getdvarint("bw_computers_follow", 1) && level.bwc_leaders.size >= 1)
    {
        level.bwc_tk_arr = level.bwc_list;
        level.bwc_tk_keys = getarraykeys(level.bwc_tk_arr);
        for (level.bwc_tk_i = int("0"); level.bwc_tk_i < level.bwc_tk_keys.size; level.bwc_tk_i++)
        {
            level.bwc_tk_ai = level.bwc_tk_arr[level.bwc_tk_keys[level.bwc_tk_i]];
            if (isdefined(level.bwc_tk_ai) && isalive(level.bwc_tk_ai) && isdefined(level.bwc_tk_ai.bwc_slot) && level.bwc_tk_ai.bwc_slot < 251 && isdefined(level.bwc_tk_ai.bwc_leader) && !isdefined(level.bwc_tk_ai.bwc_rev_for))
            {
                level.bwc_tk_ai bw_comp_think(level.bwc_tk_ai.bwc_leader);
            }
        }
        if (getdvarint("bw_comp_focus", 1))
        {
            level thread bw_comp_focus();   // own thread: if the game refuses the field, only this part stops
        }
    }
    bw_comp_publish();
    level.bwc_dbg = "tp=" + level.bwc_n_tp + " stuck=" + level.bwc_n_stuck + " block=" + level.bwc_n_block + " pull=" + level.bwc_n_pull + " rev=" + level.bwc_n_rev + " leaders=" + level.bwc_leaders.size + " n=" + level.bwc_list.size;
    if (!isdefined(level.bwc_last_dbg) || level.bwc_last_dbg != level.bwc_dbg)
    {
        level.bwc_last_dbg = level.bwc_dbg;
        setdvar("bw_comp_dbg", level.bwc_dbg);
    }
}

// squad k (slots 4k+1..4k+4) follows leader k % leaders; one player = everyone follows the host
bw_comp_leader_for(ai)
{
    if (level.bwc_leaders.size < 1)
    {
        return undefined;
    }
    ai.bwc_q = int((ai.bwc_slot - 1) / 4);
    return level.bwc_leaders[ai.bwc_q % level.bwc_leaders.size];
}

// nearest living enemy AI (not one of ours, not the given team) within r of org, or undefined
bw_comp_nearest_hostile(org, r, team)
{
    level.bwc_nh = undefined;
    level.bwc_nhd = undefined;
    foreach (e in getaiarrayinradius(org, r))
    {
        if (!isdefined(e) || !isalive(e) || isdefined(e.bwc_slot) || !isdefined(e.origin))
        {
            continue;
        }
        if (isdefined(team) && isdefined(e.team) && e.team == team)
        {
            continue;
        }
        level.bwc_nhe = distancesquared(e.origin, org);
        if (!isdefined(level.bwc_nhd) || level.bwc_nhe < level.bwc_nhd)
        {
            level.bwc_nh = e;
            level.bwc_nhd = level.bwc_nhe;
        }
    }
    return level.bwc_nh;
}

// self = computer: where its squad stands around the leader, on the navmesh
bw_comp_slot_pos(leader)
{
    self.bwc_q = int((self.bwc_slot - 1) / 4);
    self.bwc_m = (self.bwc_slot - 1) % 4;
    self.bwc_ring = int(self.bwc_q / 5);
    self.bwc_yaw = leader.angles[1] + level.bwc_ang[self.bwc_q % 5];
    self.bwc_dir = anglestoforward((level.bwc_z, self.bwc_yaw, level.bwc_z));
    self.bwc_rgt = anglestoright((level.bwc_z, self.bwc_yaw, level.bwc_z));
    self.bwc_want = leader.origin + self.bwc_dir * (150 + self.bwc_ring * 120 + level.bwc_dep[self.bwc_m]) + self.bwc_rgt * level.bwc_lat[self.bwc_m];
    return bw_comp_nav(self.bwc_want, leader);
}

// a navmesh point near want on the leader's floor; falls back closer to the leader
bw_comp_nav(want, leader)
{
    level.bwc_nv = getclosestpointonnavmesh(want);
    if (isdefined(level.bwc_nv) && distancesquared(level.bwc_nv, want) < 25600 && abs(level.bwc_nv[2] - leader.origin[2]) < 140)
    {
        return level.bwc_nv + (level.bwc_z, level.bwc_z, 8);
    }
    level.bwc_nw = leader.origin + (want - leader.origin) * 0.4;
    level.bwc_nv = getclosestpointonnavmesh(level.bwc_nw);
    if (isdefined(level.bwc_nv) && distancesquared(level.bwc_nv, level.bwc_nw) < 14400 && abs(level.bwc_nv[2] - leader.origin[2]) < 140)
    {
        return level.bwc_nv + (level.bwc_z, level.bwc_z, 8);
    }
    level.bwc_nv = getclosestpointonnavmesh(leader.origin);
    if (isdefined(level.bwc_nv))
    {
        return level.bwc_nv + (want - leader.origin) * 0.15 + (level.bwc_z, level.bwc_z, 8);
    }
    return leader.origin + (want - leader.origin) * 0.25;
}

// self = computer: teleport with a per-computer cooldown (force skips it, for revives / regroup)
bw_comp_tp(pos, leader, force)
{
    if (!isdefined(force) && isdefined(self.bwc_tp_ok) && gettime() < self.bwc_tp_ok)
    {
        return undefined;
    }
    self.bwc_tp_ok = gettime() + 1500;
    self.bwc_yaw = leader.angles[1];
    self forceteleport(pos, (level.bwc_z, self.bwc_yaw, level.bwc_z));
    self.bwc_last_pos = pos;
    self.bwc_still = int("0");
    self.bwc_far_t = int("0");
    self.bwc_high_t = int("0");
    self.bwc_block_t = int("0");
    level.bwc_n_tp = level.bwc_n_tp + 1;
    return 1;
}

// self = computer, following leader
bw_comp_think(leader)
{
    if (!isdefined(self.bwc_still))
    {
        self.bwc_still = int("0");
        self.bwc_far_t = int("0");
        self.bwc_high_t = int("0");
        self.bwc_block_t = int("0");
    }
    // movement since last tick (stuck check)
    if (isdefined(self.bwc_last_pos) && distancesquared(self.origin, self.bwc_last_pos) < 400)
    {
        self.bwc_still = self.bwc_still + 1;
    }
    else
    {
        self.bwc_still = int("0");
    }
    self.bwc_last_pos = self.origin;
    self.bwc_d2 = distancesquared(self.origin, leader.origin);
    self.bwc_far = getdvarint("bw_comp_far", 700);
    self.bwc_leash = getdvarint("bw_comp_leash", 420);
    self.bwc_fight = bw_comp_nearest_hostile(self.origin, 260, leader.team);
    self.bwc_dz = abs(self.origin[2] - leader.origin[2]);

    // 1. far away: catch up at once
    if (self.bwc_d2 > self.bwc_far * self.bwc_far)
    {
        self bw_comp_tp(self bw_comp_slot_pos(leader), leader);
        return;
    }
    // 2. the leader is pressed by a zombie and this one is busy (or idle) away from him: come back and help
    if (isdefined(leader.bwc_threat) && isalive(leader.bwc_threat) && distancesquared(leader.bwc_threat.origin, leader.origin) < 62500 && self.bwc_d2 > 202500)
    {
        if (!isdefined(self.bwc_pull_ok) || gettime() >= self.bwc_pull_ok)
        {
            if (isdefined(self bw_comp_tp(self bw_comp_slot_pos(leader), leader)))
            {
                self.bwc_pull_ok = gettime() + 5000;
                level.bwc_n_pull = level.bwc_n_pull + 1;
                return;
            }
        }
    }
    // 3. other floor (stairs / ladder / drop it can't path), not fighting: 3 s
    if (self.bwc_dz > 180 && !isdefined(self.bwc_fight))
    {
        self.bwc_high_t = self.bwc_high_t + 1;
        if (self.bwc_high_t >= 6)
        {
            self bw_comp_tp(self bw_comp_slot_pos(leader), leader);
            return;
        }
    }
    else
    {
        self.bwc_high_t = int("0");
    }
    // 4. out of the leash while not fighting: stuck 3 s, or away 6 s
    if (self.bwc_d2 > self.bwc_leash * self.bwc_leash && !isdefined(self.bwc_fight))
    {
        self.bwc_far_t = self.bwc_far_t + 1;
        if (self.bwc_still >= 6 || self.bwc_far_t >= 12)
        {
            if (self.bwc_still >= 6)
            {
                level.bwc_n_stuck = level.bwc_n_stuck + 1;
            }
            self bw_comp_tp(self bw_comp_slot_pos(leader), leader);
            return;
        }
    }
    else
    {
        self.bwc_far_t = int("0");
    }
    // 5. doorways: standing on top of any player for 1.5 s -> step aside
    self.bwc_blocking = undefined;
    foreach (p in level.players)
    {
        if (isdefined(p) && isalive(p) && isdefined(p.origin) && distance2dsquared(self.origin, p.origin) < 2704 && abs(self.origin[2] - p.origin[2]) < 64)
        {
            self.bwc_blocking = p;
        }
    }
    if (!isdefined(self.bwc_blocking))
    {
        self.bwc_block_t = int("0");
        return;
    }
    self.bwc_block_t = self.bwc_block_t + 1;
    if (self.bwc_block_t < 3)
    {
        return;
    }
    self bw_comp_step_aside(self.bwc_blocking, leader);
}

// self = computer standing in player p's way: push it away from p onto the navmesh, else to its formation spot
bw_comp_step_aside(p, leader)
{
    self.bwc_away = self.origin - p.origin;
    self.bwc_away = (self.bwc_away[level.bwc_z], self.bwc_away[1], level.bwc_z);
    if (length(self.bwc_away) < 4)
    {
        // right on top of him: use the side of his facing
        self.bwc_away = anglestoright((level.bwc_z, p.angles[1], level.bwc_z));
    }
    self.bwc_away = vectornormalize(self.bwc_away);
    self.bwc_aside = getclosestpointonnavmesh(p.origin + self.bwc_away * 120);
    if (isdefined(self.bwc_aside) && distance2dsquared(self.bwc_aside, p.origin) > 6400 && abs(self.bwc_aside[2] - p.origin[2]) < 64)
    {
        self.bwc_aside = self.bwc_aside + (level.bwc_z, level.bwc_z, 8);
    }
    else
    {
        self.bwc_aside = self bw_comp_slot_pos(leader);
    }
    if (isdefined(self bw_comp_tp(self.bwc_aside, leader)))
    {
        level.bwc_n_block = level.bwc_n_block + 1;
    }
}

// zombies near each leader become the favourite enemy of that leader's squad (the turned-zombie AI picks it up)
bw_comp_focus()
{
    foreach (ai in level.bwc_list)
    {
        if (!isdefined(ai) || !isalive(ai) || !isdefined(ai.bwc_leader) || isdefined(ai.bwc_rev_for))
        {
            continue;
        }
        level.bwc_ft = ai.bwc_leader.bwc_threat;
        if (!isdefined(level.bwc_ft) || !isalive(level.bwc_ft))
        {
            continue;
        }
        if (isdefined(ai.favoriteenemy) && isalive(ai.favoriteenemy) && isdefined(ai.favoriteenemy.origin) && distancesquared(ai.favoriteenemy.origin, ai.bwc_leader.origin) < 422500)
        {
            continue;   // already on a zombie near its leader
        }
        ai.favoriteenemy = level.bwc_ft;
    }
}

// every downed player gets the nearest free computer; 3 s after it is next to them they get a self revive
bw_comp_revive_all()
{
    // release computers whose patient is up again / gone
    foreach (ai in level.bwc_list)
    {
        if (isdefined(ai) && isdefined(ai.bwc_rev_for))
        {
            if (!isdefined(ai.bwc_rev_for) || !isalive(ai.bwc_rev_for) || !(isdefined(ai.bwc_rev_for.inlaststand) && ai.bwc_rev_for.inlaststand) || isdefined(ai.bwc_rev_for.bwc_revive_given))
            {
                ai.bwc_rev_for = undefined;
            }
        }
    }
    // 11-29 LOCALS AUDIT: index loop on level.bwc_ra_* fields (p was used after script calls; was foreach)
    level.bwc_ra_arr = level.players;
    level.bwc_ra_keys = getarraykeys(level.bwc_ra_arr);
    for (level.bwc_ra_i = int("0"); level.bwc_ra_i < level.bwc_ra_keys.size; level.bwc_ra_i++)
    {
        level.bwc_ra_p = level.bwc_ra_arr[level.bwc_ra_keys[level.bwc_ra_i]];
        if (!isdefined(level.bwc_ra_p) || !isdefined(level.bwc_ra_p.origin))
        {
            continue;
        }
        if (!isalive(level.bwc_ra_p) || !(isdefined(level.bwc_ra_p.inlaststand) && level.bwc_ra_p.inlaststand))
        {
            level.bwc_ra_p.bwc_down_since = undefined;
            level.bwc_ra_p.bwc_revive_given = undefined;
            level.bwc_ra_p.bwc_reviver = undefined;
            level.bwc_ra_p.bwc_rev_start = undefined;
            continue;
        }
        if (!isdefined(level.bwc_ra_p.bwc_down_since))
        {
            level.bwc_ra_p.bwc_down_since = gettime();
        }
        if (isdefined(level.bwc_ra_p.bwc_revive_given))
        {
            continue;
        }
        // keep the reviver it has, else take the nearest free one
        if (!isdefined(level.bwc_ra_p.bwc_reviver) || !isalive(level.bwc_ra_p.bwc_reviver))
        {
            level.bwc_ra_p.bwc_reviver = undefined;
            level.bwc_ra_p.bwc_rev_start = undefined;
            level.bwc_rd = undefined;
            foreach (ai in level.bwc_list)
            {
                if (!isdefined(ai) || !isalive(ai) || !isdefined(ai.bwc_slot) || ai.bwc_slot > 250 || isdefined(ai.bwc_rev_for))
                {
                    continue;
                }
                level.bwc_re = distancesquared(ai.origin, level.bwc_ra_p.origin);
                if (!isdefined(level.bwc_rd) || level.bwc_re < level.bwc_rd)
                {
                    level.bwc_ra_p.bwc_reviver = ai;
                    level.bwc_rd = level.bwc_re;
                }
            }
            if (!isdefined(level.bwc_ra_p.bwc_reviver))
            {
                continue;
            }
            level.bwc_ra_p.bwc_reviver.bwc_rev_for = level.bwc_ra_p;
        }
        level.bwc_rv = level.bwc_ra_p.bwc_reviver;
        // stand next to them (on their floor), put back if it wanders more than ~150 units off
        if (distancesquared(level.bwc_rv.origin, level.bwc_ra_p.origin) > 22500)
        {
            level.bwc_rv.bwc_rpos = bw_comp_nav(level.bwc_ra_p.origin + anglestoforward((level.bwc_z, level.bwc_ra_p.angles[1], level.bwc_z)) * 50, level.bwc_ra_p);
            level.bwc_rv bw_comp_tp(level.bwc_rv.bwc_rpos, level.bwc_ra_p, 1);
            level.bwc_rv.bwc_tp_ok = gettime() + 1500;
        }
        if (!isdefined(level.bwc_ra_p.bwc_rev_start))
        {
            level.bwc_ra_p.bwc_rev_start = gettime();
            bw_cp_say("Computer " + level.bwc_rv.bwc_slot + " is coming to revive you.");
        }
        if (gettime() - level.bwc_ra_p.bwc_rev_start < getdvarint("bw_comp_revive_ms", 3000))
        {
            continue;
        }
        level.bwc_ra_p.bwc_revive_given = 1;
        level.bwc_rv.bwc_rev_for = undefined;
        // phantom_menu's self revive gate: some modes block self revives
        if (isdefined(level.var_d387a7914df3c24a) && isdefined(level.var_d387a7914df3c24a.var_75911fb102b4859d) && level.var_d387a7914df3c24a.var_75911fb102b4859d)
        {
            bw_cp_say("Computer " + level.bwc_rv.bwc_slot + " can't revive you: self revives are blocked in this mode.");
            continue;
        }
        // the call phantom_menu (zm_zz_devmenu_world.gsc, "revives") uses to hand out self revives
        level.bwc_ra_p namespace_b80f99000c537b86::function_a2e03a85015b1897(1, 1);
        if (!isdefined(level.bwc_ra_p.game_extrainfo))
        {
            level.bwc_ra_p.game_extrainfo = int("0");
        }
        level.bwc_ra_p.game_extrainfo = level.bwc_ra_p.game_extrainfo | 2048;
        level.bwc_rv.bwc_revives = level.bwc_rv.bwc_revives + 1;
        level.bwc_n_rev = level.bwc_n_rev + 1;
        bw_cp_say("Computer " + level.bwc_rv.bwc_slot + " is reviving you (self revive given - use it to get up).");
    }
}

// self = a new friendly AI: give it a free card slot (1..250) and a hero
bw_comp_register()
{
    slot = undefined;
    for (s = 1; s < 251; s++)   // 11-28 (owner: "set it to 71"): the max test spawned 71 friendlies with no failure; 11-29 owner: "if it doesn't crash at 71 go to 100", then "keep adding till the game crashes": 250
    {
        used = undefined;
        foreach (other in level.bwc_list)
        {
            if (isdefined(other) && other != self && isdefined(other.bwc_slot) && other.bwc_slot == s)
            {
                used = 1;
            }
        }
        if (!isdefined(used))
        {
            slot = s;
            break;
        }
    }
    if (!isdefined(slot))
    {
        self.bwc_slot = 999;   // marked so it isn't registered again while it dies
        bw_cp_say("Computers: 250 is the limit, dismissed the extra one.");
        self kill();
        return;
    }
    // 11-29: a hero picked for this computer on the Operators grid (FOR: COMPUTER N) wins over the random roll.
    // Locals do not survive a script call in Kronos, so the slot is kept on a field around it.
    self.bwc_r_slot = slot;
    self bw_comp_pick_read(self.bwc_r_slot);
    slot = self.bwc_r_slot;
    n = getdvarint("bw_comp_hero_n", 1);
    mine = getdvarint("bw_hero", 1);
    hero = 1;
    if (isdefined(self.bwc_pick_hero))
    {
        n = 1;   // skips the roll below
        hero = self.bwc_pick_hero;
    }
    if (n > 2)
    {
        for (t = 1; t < 30; t++)
        {
            hero = randomint(n - 1) + 1;
            clash = undefined;
            if (hero == mine)
            {
                clash = 1;
            }
            foreach (other in level.bwc_list)
            {
                if (isdefined(other) && other != self && isdefined(other.bwc_hero) && other.bwc_hero == hero)
                {
                    clash = 1;
                }
            }
            if (!isdefined(clash))
            {
                break;
            }
        }
    }
    self.bwc_slot = slot;
    self.bwc_hero = hero;
    self.bwc_kills = int("0");
    self.bwc_revives = int("0");
    self.bwc_born = gettime();
    self.bwc_tp_ok = gettime() + 1500;   // let Forge's turn finish before the first catch-up
    bw_cp_say("Computer " + self.bwc_slot + " joined squad " + (int((self.bwc_slot - 1) / 4) + 1) + " (hero " + self.bwc_hero + self.bwc_pick_txt + ").");
    self bw_comp_pick_apply();
}

// 11-29 (Operators grid FOR: COMPUTER N): self = computer. bw_comp_pick_<slot> = hero idx (unset / "" / < 1 = random),
// bw_comp_pick_name_<slot> = the name the HUD card shows. Optional, written by lua\blackwing_heroassault_post.lua from the
// hero data: bw_comp_pick_grp_<slot> (perk group 1..4), bw_comp_pick_kit_<slot> (Hero Assault kit 1..6),
// bw_comp_pick_body_<slot> (the BO7 look-alike body). Sets self.bwc_pick_hero (or undefined) and the bwc_name /
// bwc_grp / bwc_kit / bwc_body fields; self.bwc_pick_txt = " NAME" for the join line ("" for a random hero).
bw_comp_pick_read(slot)
{
    self.bwc_pick_hero = undefined;
    self.bwc_pick_txt = "";
    self.bwc_pr_slot = slot;
    if (!isdefined(self.bwc_pr_slot) || self.bwc_pr_slot > 5)
    {
        return;
    }
    self.bwc_pk = getdvar("bw_comp_pick_" + self.bwc_pr_slot);
    if (!isdefined(self.bwc_pk) || self.bwc_pk == "" || int(self.bwc_pk) < 1)
    {
        return;
    }
    self.bwc_pick_hero = int(self.bwc_pk);
    self.bwc_name = getdvar("bw_comp_pick_name_" + self.bwc_pr_slot);
    if (!isdefined(self.bwc_name))
    {
        self.bwc_name = "";
    }
    if (self.bwc_name != "")
    {
        self.bwc_pick_txt = " " + self.bwc_name;
    }
    self.bwc_grp = getdvarint("bw_comp_pick_grp_" + self.bwc_pr_slot, int("0"));
    self.bwc_kit = getdvarint("bw_comp_pick_kit_" + self.bwc_pr_slot, int("0"));
    self.bwc_body = getdvar("bw_comp_pick_body_" + self.bwc_pr_slot);
    if (!isdefined(self.bwc_body))
    {
        self.bwc_body = "";
    }
}

// self = computer: the picked hero's body, only with bw_comp_pick_body 1 (setmodel on a Forge friendly is unproven in
// BO7, so it is off by default), in its own thread so a refused model stops only that thread
bw_comp_pick_apply()
{
    if (!isdefined(self.bwc_pick_hero) || !isdefined(self.bwc_body) || self.bwc_body == "")
    {
        return;
    }
    if (getdvarint("bw_comp_pick_body", int("0")) < 1)
    {
        return;
    }
    self thread bw_comp_pick_body_run();
}

bw_comp_pick_body_run()
{
    wait 1.5;   // after Forge's turn
    if (!isdefined(self) || !isalive(self) || !isdefined(self.bwc_body) || self.bwc_body == "")
    {
        return;
    }
    self detachall();
    self setmodel(self.bwc_body);
    bw_cp_say("Computer " + self.bwc_slot + " now wears " + self.bwc_body + ".");
}

// a pick made (or changed) while the computer is already in the match: take it, so the HUD card and the brain agree
// (every 2 s from bw_comp_tick; slots 1..5 only, the grid's FOR: COMPUTER 1-5)
bw_comp_pick_refresh()
{
    // index on a level field: locals do not survive the calls inside the loop
    for (level.bwc_pi = int("0"); level.bwc_pi < level.bwc_list.size; level.bwc_pi++)
    {
        level.bwc_pa = level.bwc_list[level.bwc_pi];
        if (!isdefined(level.bwc_pa) || !isalive(level.bwc_pa) || !isdefined(level.bwc_pa.bwc_slot) || level.bwc_pa.bwc_slot > 5 || !isdefined(level.bwc_pa.bwc_born))
        {
            continue;
        }
        level.bwc_pa bw_comp_pick_read(level.bwc_pa.bwc_slot);
        if (isdefined(level.bwc_pa.bwc_pick_hero) && level.bwc_pa.bwc_pick_hero != level.bwc_pa.bwc_hero)
        {
            level.bwc_pa.bwc_hero = level.bwc_pa.bwc_pick_hero;
            bw_cp_say("Computer " + level.bwc_pa.bwc_slot + " is now hero " + level.bwc_pa.bwc_hero + level.bwc_pa.bwc_pick_txt + ".");
            level.bwc_pa bw_comp_pick_apply();
        }
    }
}

// BOTS tab actions: bw_comp_cmd = "regroup|N" or "dismiss|N"
bw_comp_command(host)
{
    cmd = getdvar("bw_comp_cmd");
    if (!isdefined(cmd) || cmd == "" || (isdefined(level.bwc_last_cmd) && level.bwc_last_cmd == cmd))
    {
        return;
    }
    first = !isdefined(level.bwc_last_cmd);
    level.bwc_last_cmd = cmd;
    if (first && level.bwc_list.size < 1)
    {
        return;   // left over from an earlier match
    }
    if (issubstr(cmd, "regroup"))
    {
        // 11-29 LOCALS AUDIT: index loop + count on level.bwc_rg_* fields (script calls in the body; was foreach)
        level.bwc_rg_c = int("0");
        level.bwc_rg_arr = level.bwc_list;
        level.bwc_rg_keys = getarraykeys(level.bwc_rg_arr);
        for (level.bwc_rg_i = int("0"); level.bwc_rg_i < level.bwc_rg_keys.size; level.bwc_rg_i++)
        {
            level.bwc_rg_ai = level.bwc_rg_arr[level.bwc_rg_keys[level.bwc_rg_i]];
            if (isdefined(level.bwc_rg_ai) && isalive(level.bwc_rg_ai) && isdefined(level.bwc_rg_ai.bwc_leader) && !isdefined(level.bwc_rg_ai.bwc_rev_for))
            {
                level.bwc_rg_ai bw_comp_tp(level.bwc_rg_ai bw_comp_slot_pos(level.bwc_rg_ai.bwc_leader), level.bwc_rg_ai.bwc_leader, 1);
                level.bwc_rg_c = level.bwc_rg_c + 1;
            }
        }
        bw_cp_say("Computers: regrouped in squads of 4 (" + level.bwc_rg_c + ").");
    }
    else if (issubstr(cmd, "dismiss"))
    {
        c = level.bwc_list.size;
        foreach (ai in level.bwc_list)
        {
            if (isdefined(ai) && isalive(ai))
            {
                ai kill();
            }
        }
        level.bwc_list = [];
        bw_cp_say("Computers: dismissed " + c + ".");
    }
}

bw_comp_publish()
{
    out = "";
    c = int("0");
    foreach (ai in level.bwc_list)
    {
        if (!isdefined(ai) || !isalive(ai) || !isdefined(ai.bwc_slot) || ai.bwc_slot > 250 || !isdefined(ai.bwc_born))
        {
            continue;
        }
        hp = 1;
        mx = 1;
        if (isdefined(ai.health))
        {
            hp = int(ai.health);
        }
        if (isdefined(ai.maxhealth) && ai.maxhealth > 1)
        {
            mx = int(ai.maxhealth);
        }
        secs = int((gettime() - ai.bwc_born) / 1000);
        out = out + ai.bwc_slot + "," + ai.bwc_hero + "," + ai.bwc_kills + "," + ai.bwc_revives + "," + secs + "," + hp + "," + mx + ";";
        c = c + 1;
    }
    if (!isdefined(level.bwc_last_hud) || level.bwc_last_hud != out)
    {
        level.bwc_last_hud = out;
        setdvar("bw_comp_hud", out);
        setdvar("bw_comp_count", "" + c);
    }
}

// 11-28: the match start wipes level vars set at script load ("helper not defined"), so set the helper again once
// the game mode is up (the same wait bw_menu_main uses) and keep it set. Same file only: Kronos won't link new
// cross-file calls.
bw_computers_register_late()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    for (;;)
    {
        if (!isdefined(level.bw_zm_computer_join))
        {
            level.bw_zm_computer_join = &bw_computer_join;
        }
        wait 1;
    }
}

// Diagnostic join only. Keep the unverified BO7 Zombies AI thread disabled
// until a single test client registers safely in the squad.
bw_computer_join()
{
    bw_cp_say("Bot test: bw_computer_join() entered.");
    level.bw_bot_addtestclient_called = 1;
    // 11-28: addtestclient() closes BO7 Zombies (owner's test right after this file first linked). Off unless the
    // dvar bw_bot_allow_join is 1 (console), so +1 Computer can't crash a normal match.
    // 11-28 (main pc): BO7's own bot spawner, the one Forge Tools uses in MP (modtools_mp.gsc gbb_add_run:
    // level thread [[ level.bot_funcs["bots_spawn"] ]](count, team, callback)). Forge refuses Zombies by choice;
    // use it here when Zombies has it.
    if (isdefined(level.bot_funcs) && isdefined(level.bot_funcs["bots_spawn"]))
    {
        team = "allies";
        if (isdefined(level.players) && level.players.size >= 1 && isdefined(level.players[level.players.size - level.players.size].team))
        {
            team = level.players[level.players.size - level.players.size].team;
        }
        // as Forge Tools gbb_add_run: make room in the party first, or the spawner has no free slot
        level.bw_bot_need = level.players.size + 1;
        if (getdvarint(@"party_maxplayers", 1) < level.bw_bot_need)
        {
            setdvar(@"party_maxplayers", level.bw_bot_need);
        }
        bw_cp_say("Bot test: party_maxplayers=" + getdvarint(@"party_maxplayers", 1) + "; BO7 bot spawner found, asking for 1 bot on team " + team + ".");
        level thread [[ level.bot_funcs["bots_spawn"] ]](1, team, &bw_cp_bot_joined);
        return 1;
    }
    bw_cp_say("Bot test: no BO7 bot spawner in this Zombies match (level.bot_funcs bots_spawn missing).");
    if (getdvarint("bw_bot_allow_join", int("0")) != 1)
    {
        bw_cp_say("Computer teammates are off for now: addtestclient closes BO7 Zombies.");
        return int("0");
    }
    bot = addtestclient();
    if (isdefined(bot))
    {
        bw_cp_say("Bot test: addtestclient() returned bot=" + bot getentitynumber() + " defined=1");
    }
    else
    {
        bw_cp_say("Bot test: addtestclient() returned no client. defined=0");
        return int("0");
    }
    level.bw_bot_addtestclient_returned = 1;
    bot.bw_is_bot = 1;
    bot.bw_bot_goal = undefined;
    bot.bw_bot_goal_time = int("0");
    bot.bw_bot_look_at = undefined;
    bot.bw_bot_last_revive = int("0");
    bot.bw_bot_last_perk_check = int("0");
    bw_cp_say("Bot test: bw_computer_join() returning 1, bot=" + bot getentitynumber());
    return 1;
}

// 11-28 (main pc): the old addtestclient AI brain (goal / look-at / navigate / revive / perk buy / follow / fight)
// was taken out of this file: it used physicstrace / playerphysicstrace / vectortoangles, which BO7 does not link
// ("zm_blackwing_computers.gsc unknown builtin ... not linked" in poi_reg.log), so the whole file never loaded and
// the menu always said "helper not defined". Kilo's full version is in D:\zm_bo7_backups\*_botmin\. The friendly-AI
// squad brain above replaces it with linked builtins only.

// own copy of the menu's bw_bots_say (same dvar, same "N|text" form) so this file calls nothing in another file
bw_cp_say(message)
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

// callback from BO7's bots_spawn for each bot that joins
bw_cp_bot_joined()
{
    if (isdefined(self))
    {
        self.bw_is_bot = 1;
        bw_cp_say("Bot test: a computer joined the match.");
    }
}
