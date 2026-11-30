#using scripts\common\utility;
#using scripts\mp\common\field_upgrades\field_upgrades_healing_aura;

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
    level thread bwbm_end();
}

// match end: how much walking ran (also every 25 goals while playing)
bwbm_end()
{
    level waittill(#"game_ended");
    if (!isdefined(level.bwbm_n))
    {
        return;
    }
    bwbm_say("Bot move: match end - setgoalpos ran " + level.bwbm_n + " times");
    setdvar("bw_bb_move_gsc", "match end: " + level.bwbm_n + " goals");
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
    bwbm_say("Bot move: bundle loaded and running (switch values.move / dvar bw_bb_move).");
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
        // auto revive of downed real bots: ALWAYS (the brain only asks when its pbot_rev_s is on)
        level bwbm_revives();
        if (!level.bwbm_run)
        {
            continue;
        }
        if (!isdefined(level.bwbm_said_on))
        {
            level.bwbm_said_on = 1;
            bwbm_say("Bot move: switched ON");
        }
        level bwbm_players();
        if (!isdefined(level.gb_spawned))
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

// 11-29 real player bots (kind = player): every 0.5 s a player bot with a goal from the brain gets
// botsetscriptgoal (walk to the host), botlookatpoint (the nearest zombie's head) and botpressbutton "attack".
// Builtins found in the BO7 MP scripts (training course, autotests); the button / goal-type names there are
// encrypted, "attack" / "critical" are the BO3-era names (a wrong one stops only that bot's thread).
bwbm_players()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bwbm_pi = 1; level.bwbm_pi < level.players.size; level.bwbm_pi++)
    {
        level.bwbm_p = level.players[level.bwbm_pi];
        if (!isdefined(level.bwbm_p) || !isdefined(level.bwbm_p.bw_pbot) || !isalive(level.bwbm_p) || !isdefined(level.bwbm_p.bwbb_pgoal))
        {
            continue;
        }
        level.bwbm_p thread bwbm_drive();
    }
}

// a real bot the brain marked .bwbb_want_rev (its reviver) gets the game's own revive call - the Healing Aura field
// upgrade's revive_player (BO7 MP common script; not used by any working mod yet, so it lives in this isolated bundle)
bwbm_revives()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bwbm_ri = 1; level.bwbm_ri < level.players.size; level.bwbm_ri++)
    {
        level.bwbm_rp = level.players[level.bwbm_ri];
        if (!isdefined(level.bwbm_rp) || !isdefined(level.bwbm_rp.bwbb_want_rev) || isdefined(level.bwbm_rp.bwbb_rev_done))
        {
            continue;
        }
        level.bwbm_rp.bwbb_rev_done = 1;
        bwbm_say("STEP Bot move: about to call field_upgrades_healing_aura::revive_player on bot ent " + level.bwbm_rp getentitynumber());
        level.bwbm_rp thread bwbm_revive_one();
    }
}

bwbm_revive_one()
{
    self field_upgrades_healing_aura::revive_player(self.bwbb_want_rev, level.bwbm_z);
    bwbm_say("Bot move: revive_player returned for bot ent " + self getentitynumber());
}

bwbm_drive()
{
    if (!isdefined(self.bwbm_logged))
    {
        self.bwbm_logged = 1;
        // one-time stance test (botsetstance exists in the BO7 MP bot scripts; "stand" is the BO3-era name)
        bwbm_say("STEP Bot move: about to botsetstance stand on player bot ent " + self getentitynumber());
        self botsetstance("stand");
        setdvar("bw_bb_move_gsc", "about to drive player bot ent " + self getentitynumber() + " (botsetscriptgoal / botlookatpoint / botpressbutton)");
        bwbm_say("STEP Bot move: about to drive player bot ent " + self getentitynumber());
    }
    if (distancesquared(self.origin, self.bwbb_pgoal) > 40000)
    {
        self botsetscriptgoal(self.bwbb_pgoal, 120, "critical");
    }
    // EE helper jobs: aim at a "shoot" spot, hold "use" on an "interact" spot
    if (isdefined(self.bwbb_ee_shoot))
    {
        if (!isdefined(self.bwbm_eesaid))
        {
            self.bwbm_eesaid = 1;
            bwbm_say("STEP Bot move: about to aim + attack at the EE shoot spot (player bot ent " + self getentitynumber() + ")");
        }
        self botlookatpoint(self.bwbb_ee_shoot);
        self botpressbutton("attack", 0.3);
        return;
    }
    if (isdefined(self.bwbb_ee_use) && self.bwbb_ee_use && distancesquared(self.origin, self.bwbb_pgoal) < 10000)
    {
        if (!isdefined(self.bwbm_eesaid))
        {
            self.bwbm_eesaid = 1;
            bwbm_say("STEP Bot move: about to hold use on the EE interact spot (player bot ent " + self getentitynumber() + ")");
        }
        self botpressbutton("use", 1);
        return;
    }
    self.bwbm_eesaid = undefined;
    if (isdefined(self.bwbb_previve))
    {
        // the host is down and the bot is next to him: hold use (revive)
        if (distancesquared(self.origin, self.bwbb_pgoal) < 22500)
        {
            if (!isdefined(self.bwbm_revsaid))
            {
                self.bwbm_revsaid = 1;
                bwbm_say("STEP Bot move: about to botpressbutton use (revive) on player bot ent " + self getentitynumber());
            }
            self botpressbutton("use", 1);
            return;
        }
    }
    else
    {
        self.bwbm_revsaid = undefined;
    }
    if (isdefined(self.bwbb_paim) && isalive(self.bwbb_paim))
    {
        self botlookatpoint(self.bwbb_paim.origin + (level.bwbm_z, level.bwbm_z, 50));
        self botpressbutton("attack", 0.3);
    }
    setdvar("bw_bb_move_gsc", "player bot driven " + gettime());
}

bwbm_go()
{
    self.bwbm_at = getclosestpointonnavmesh(self.bwbb_goal);
    if (!isdefined(self.bwbm_at))
    {
        return;
    }
    if (!isdefined(level.bwbm_first))
    {
        level.bwbm_first = 1;
        setdvar("bw_bb_move_gsc", "about to setgoalpos (first goal) on ent " + self getentitynumber());
        bwbm_say("STEP Bot move: about to setgoalpos (first goal) on ent " + self getentitynumber());
    }
    self setgoalpos(self.bwbm_at, 48);
    level.bwbm_n = level.bwbm_n + 1;
    self.bwbm_kind = "goal";
    if (isdefined(self.bwbb_goal_kind))
    {
        self.bwbm_kind = self.bwbb_goal_kind;
    }
    setdvar("bw_bb_move_gsc", "on " + level.bwbm_n + " goals (last: " + self.bwbm_kind + ")");
    if (level.bwbm_n == 1 || (level.bwbm_n % 25) < 1)
    {
        bwbm_say("Bot move: setgoalpos ran " + level.bwbm_n + " times (last: " + self.bwbm_kind + ")");
    }
}

// own copy of the bw_bots_msg ring writer (the status log only lists some dvars; the ring always reaches poi_reg.log)
bwbm_say(message)
{
    level.bwbm_msg = message;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    level.bwbm_seq = level.bw_bots_message_seq;
    setdvar("bw_bots_msg_" + (level.bwbm_seq % 32), "" + level.bwbm_seq + "|" + level.bwbm_msg);
    setdvar("bw_bots_msg_seq", "" + level.bwbm_seq);
    setdvar("bw_bots_msg", "" + level.bwbm_seq + "|" + level.bwbm_msg);
}
