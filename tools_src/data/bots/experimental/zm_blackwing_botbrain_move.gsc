#using scripts\common\utility;

// Blackwing Station: Outbreak - BOT BRAIN MOVE PROBE (main pc helper BOT BRAIN, 11-29). EXPERIMENTAL, OFF BY DEFAULT.
// The human-like walking the Bot Brain cannot do with proven calls: strafing beside a target, exploring near the
// leader, walking to a power-up. zm_blackwing_botbrain.gsc only writes a goal on the computer (.bwbb_goal, .bwbb_goal_t);
// this file hands it to the AI with setgoalpos, a builtin that exists in the BO7 game scripts (ai_spawn_director.gsc ...)
// but NO working mod uses yet. It is kept in its own file on purpose: if Kronos refuses to link setgoalpos
// (poi_reg.log "unknown builtin ... not linked", as physicstrace did), only this file is lost; the brain keeps running.
// Switch: store kronos\blackwing_botbrain_cfg\settings.json values.move = 1, or dvar bw_bb_move 1 (0 wins).
// Debug: bw_bb_move_gsc ("loaded" / "on N goals").
// Kronos rules: no literal 0, values on level / self fields, no calls into our other files, the call in its own thread.

autoexec bwbm_init()
{
    level thread bwbm_main();
}

bwbm_main()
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
    level.bwbm_z = int("0");
    level.bwbm_on = level.bwbm_z;
    level.bwbm_n = level.bwbm_z;
    setdvar("bw_bb_move_gsc", "loaded");
    if (nengine_store_load("blackwing_botbrain_cfg", "settings"))
    {
        level.bwbm_v = nengine_store_get("blackwing_botbrain_cfg", "move");
        if (isdefined(level.bwbm_v) && ("" + level.bwbm_v) == "1")
        {
            level.bwbm_on = 1;
        }
    }
    for (;;)
    {
        wait 0.5;
        level.bwbm_dv = getdvar("bw_bb_move");
        level.bwbm_run = level.bwbm_on;
        if (isdefined(level.bwbm_dv) && level.bwbm_dv == "1")
        {
            level.bwbm_run = 1;
        }
        if (isdefined(level.bwbm_dv) && level.bwbm_dv == "0")
        {
            level.bwbm_run = level.bwbm_z;
        }
        if (!level.bwbm_run || !isdefined(level.gb_spawned))
        {
            continue;
        }
        level.bwbm_k = getarraykeys(level.gb_spawned);
        for (level.bwbm_i = level.bwbm_z; level.bwbm_i < level.bwbm_k.size; level.bwbm_i++)
        {
            level.bwbm_c = level.gb_spawned[level.bwbm_k[level.bwbm_i]];
            if (!isdefined(level.bwbm_c) || !isalive(level.bwbm_c) || !isdefined(level.bwbm_c.bwbb_goal) || !isdefined(level.bwbm_c.bwbb_goal_t))
            {
                continue;
            }
            if (isdefined(level.bwbm_c.bwbm_seen) && level.bwbm_c.bwbm_seen == level.bwbm_c.bwbb_goal_t)
            {
                continue;
            }
            if (isdefined(level.bwbm_c.bwc_rev_for))
            {
                continue;
            }
            level.bwbm_c.bwbm_seen = level.bwbm_c.bwbb_goal_t;
            level.bwbm_c thread bwbm_go();
        }
    }
}

bwbm_go()
{
    self.bwbm_at = getclosestpointonnavmesh(self.bwbb_goal);
    if (!isdefined(self.bwbm_at))
    {
        return;
    }
    self setgoalpos(self.bwbm_at, 48);
    level.bwbm_n = level.bwbm_n + 1;
    setdvar("bw_bb_move_gsc", "on " + level.bwbm_n + " goals");
}
