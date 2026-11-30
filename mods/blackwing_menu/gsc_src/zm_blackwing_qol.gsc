#using scripts\common\utility;
#using scripts\common\weapon;
#using scripts\common\callbacks;
#using scripts\common\status_effects\effect_charm;
#using scripts\mp\zm\systems\zm_armor;
#using scripts\mp\zm\systems\agent_manager;
#using scripts\mp\zm\zm_utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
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

// Blackwing Station: Outbreak - QoL: ZOMBIE COUNTER + POINT SHARING (BO7 Kronos), 11-29.
// Owner: "zombie counter and point dropping/sharing". Rebuilt for BO7 (the BO3 mod had a top-right counter in
// outbreak_hud.gsc and computers-only sharing in outbreak_computers.gsc; nothing copied).
// UI: mods/blackwing_menu/lua/blackwing_qol_post.lua (draws the counter in every HUD theme, the hint and the toasts).
//
// 1. ZOMBIE COUNTER: every 0.5 s bw_zleft = every zombie-team AI alive (getaiarray) + the round's zombies not
//    spawned yet (level.var_a009ab14ee0d3223 total - spawned) + its respawn queue (level.var_f4f8c9a351eaab32).
//    11-29 self-test fix (firefly round 2: bw_zleft 3 with 38 alive): the round's own "counted alive" list
//    (zm_round_spawning::get_round_enemies) held only a few of the live zombies, so alive comes from getaiarray now
//    and the count is never below the zombies alive. Parts in bw_zleft_parts ("spawn A queue B counted C alive D").
//    Without the round logic (other modes) it is the zombies alive. "" = hidden (bw_zcount 0 / bw_enabled 0).
// 2. POINT SHARING: CROUCH + HOLD USE (F / X / Square) for 1 s:
//      - looking at a teammate within ~8 m -> gives him bw_pointshare_amt Essence straight away;
//      - otherwise -> drops bw_pointshare_amt as a glowing Essence pickup in front of you. Any teammate who walks over
//        it gets it; you can take your own back once you have walked away from it; after 90 s it goes back to you.
//        At most 12 on the ground.
//    Not while down, not within 160 units of a downed teammate (revive wins), cancelled when your points drop during
//    the hold (you bought something with the same press). Release and hold again for the next one.
//    Messages: the host gets BO7-style toasts (Lua), other players a line in their feed (iprintln).
// Dvars read:  bw_zcount 1|0, bw_pointshare 1|0, bw_pointshare_amt (100..100000, default 1000),
//              bw_pointshare_model 1|0 (the orange Essence canister under the glow), bw_enabled.
// Self-test hook: bw_qol_test = "drop|<amt>" (the host drops <amt> in front of him) or "give|<amt>" (the host gives
//              <amt> to the nearest teammate, else the nearest friendly computer). Cleared after acting; the result
//              goes to bw_qol_test_result ("ok ..." / "fail ...") and bw_qol_dbg (log: "gsc: test ...").
// Dvars written: bw_qol_hits / bw_qol_turned / bw_qol_team "players|computers" (BO3 counter rows, see bw_qol_host_lines), bw_zleft, bw_qol_hint ("give|pct|amt|name" / "drop|pct|amt|" / ""), host toasts in the ring
//              buffer bw_qol_msg_seq + bw_qol_msg_<seq % 16> = "seq|text", bw_qol_gsc, bw_qol_dbg (checkpoints).
// KRONOS RULES: no literal 0 (zero = level.bwq_z = int("0")), state on level / player fields only (locals are not
// kept across calls), no cross-file calls, only builtins other linked scripts use, everything set after
// level.gamemodebundle (earlier level vars are wiped).

autoexec bw_qol_init()
{
    level thread bw_qol_main();
}

bw_qol_main()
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
    level.bwq_z = int("0");
    level.bwq_seq = level.bwq_z;
    level.bwq_drops = [];
    level.bwq_hint_last = "-";
    level.bwq_zleft_last = "-";
    level.bwq_zsrc_last = "-";
    level bw_qol_default("bw_zcount", "1");
    level bw_qol_default("bw_pointshare", "1");
    level bw_qol_default("bw_pointshare_amt", "1000");
    level bw_qol_default("bw_pointshare_model", "1");
    setdvar("bw_zleft", "");
    setdvar("bw_qol_hits", "");
    setdvar("bw_qol_turned", "");
    setdvar("bw_qol_team", "");
    setdvar("bw_qol_hint", "");
    setdvar("bw_qol_msg_seq", "0");
    setdvar("bw_qol_test", "");
    setdvar("bw_qol_test_result", "");
    setdvar("bw_qol_gsc", "loaded");
    setdvar("bw_qol_dbg", "main");
    level thread bw_qol_count_loop();
    level thread bw_qol_poll_loop();
    level thread bw_qol_drops_loop();
    level thread bw_qol_test_loop();
    level thread bw_qol_store_loop();
    setdvar("bw_qol_dbg", "threads started");
}

bw_qol_default(name, value)
{
    level.bwq_dn = name;
    level.bwq_dv = value;
    level.bwq_ds = getdvar(level.bwq_dn);
    if (!isdefined(level.bwq_ds) || level.bwq_ds == "")
    {
        setdvar(level.bwq_dn, level.bwq_dv);
    }
}

// ---------------------------------------------------------------- 1. zombie counter
bw_qol_count_loop()
{
    for (;;)
    {
        wait 0.5;
        level.bwq_ctxt = "";
        if (getdvarint("bw_zcount", 1) >= 1 && getdvarint("bw_enabled", 1) >= 1)
        {
            level.bwq_cl = level bw_qol_zombies_left();
            if (isdefined(level.bwq_cl))
            {
                level.bwq_ctxt = "" + level.bwq_cl;
            }
        }
        if (level.bwq_ctxt != level.bwq_zleft_last)
        {
            level.bwq_zleft_last = level.bwq_ctxt;
            setdvar("bw_zleft", level.bwq_ctxt);
        }
        level bw_qol_host_lines();
        if (isdefined(level.bwq_zsrc) && level.bwq_zsrc != level.bwq_zsrc_last)
        {
            level.bwq_zsrc_last = level.bwq_zsrc;
            setdvar("bw_qol_dbg", "counter source " + level.bwq_zsrc);
        }
    }
}

// BO3 counter rows 2 + 3 for the host's Lua (the outbreak_hud.gsc idea, rebuilt):
//   bw_qol_hits   = "taken / total" zombie hits (bw_qol_hitdmg, default 45 damage a hit, the BO3 bite row):
//                   total = hits from max health to down, left = hits from health now; "DOWN" in last stand,
//                   "TURNED" when zm_blackwing_parity2_turned.gsc turned him (its entity field bw_t_turned); "" = off
//   bw_qol_turned = "x / y" players turned / players, only while bw_p2_turned >= 1 (TURNED on), else ""
bw_qol_host_lines()
{
    level.bwq_hh = undefined;
    level.bwq_htn = level.bwq_z;
    level.bwq_hpn = level.bwq_z;
    if (isdefined(level.players))
    {
        for (level.bwq_hi = level.bwq_z; level.bwq_hi < level.players.size; level.bwq_hi++)
        {
            level.bwq_hp = level.players[level.bwq_hi];
            if (!isdefined(level.bwq_hp) || !isplayer(level.bwq_hp))
            {
                continue;
            }
            level.bwq_hpn = level.bwq_hpn + 1;
            if (isdefined(level.bwq_hp.bw_t_turned))
            {
                level.bwq_htn = level.bwq_htn + 1;
            }
            if (!isdefined(level.bwq_hh) && level.bwq_hp ishost())
            {
                level.bwq_hh = level.bwq_hp;
            }
        }
        level.bwq_hp = undefined;
    }
    level.bwq_hits = "";
    if (getdvarint("bw_zcount", 1) >= 1 && getdvarint("bw_enabled", 1) >= 1 && isdefined(level.bwq_hh))
    {
        if (isdefined(level.bwq_hh.bw_t_turned))
        {
            level.bwq_hits = "TURNED";
        }
        else if (istrue(level.bwq_hh.inlaststand))
        {
            level.bwq_hits = "DOWN";
        }
        else if (isalive(level.bwq_hh) && isdefined(level.bwq_hh.health) && isdefined(level.bwq_hh.maxhealth) && level.bwq_hh.maxhealth >= 1)
        {
            level.bwq_hdmg = getdvarint("bw_qol_hitdmg", 45);
            if (!isdefined(level.bwq_hdmg) || level.bwq_hdmg < 1)
            {
                level.bwq_hdmg = 45;
            }
            // whole hits, rounded up: (x + hit - 1) / hit
            level.bwq_htot = int((int(level.bwq_hh.maxhealth) + level.bwq_hdmg - 1) / level.bwq_hdmg);
            level.bwq_hleft = int((int(level.bwq_hh.health) + level.bwq_hdmg - 1) / level.bwq_hdmg);
            level.bwq_htaken = level.bwq_htot - level.bwq_hleft;
            if (level.bwq_htaken < 1)
            {
                level.bwq_htaken = level.bwq_z;
            }
            if (level.bwq_htaken > level.bwq_htot)
            {
                level.bwq_htaken = level.bwq_htot;
            }
            level.bwq_hits = "" + level.bwq_htaken + " / " + level.bwq_htot;
        }
    }
    if (!isdefined(level.bwq_hits_last) || level.bwq_hits != level.bwq_hits_last)
    {
        level.bwq_hits_last = level.bwq_hits;
        setdvar("bw_qol_hits", level.bwq_hits);
    }
    level.bwq_turn = "";
    if (getdvarint("bw_p2_turned", level.bwq_z) >= 1 && getdvarint("bw_enabled", 1) >= 1 && level.bwq_hpn >= 1)
    {
        level.bwq_turn = "" + level.bwq_htn + " / " + level.bwq_hpn;
    }
    if (!isdefined(level.bwq_turn_last) || level.bwq_turn != level.bwq_turn_last)
    {
        level.bwq_turn_last = level.bwq_turn;
        setdvar("bw_qol_turned", level.bwq_turn);
    }
    // team line (owner 11-29): "players|computers" = level.players (real players + real bots) | zombie-friendly
    // computers (bw_comp_count from zm_blackwing_computers.gsc); "" while the counter is off
    level.bwq_team = "";
    if (getdvarint("bw_zcount", 1) >= 1 && getdvarint("bw_enabled", 1) >= 1)
    {
        level.bwq_tcomp = getdvarint("bw_comp_count", level.bwq_z);
        if (!isdefined(level.bwq_tcomp) || level.bwq_tcomp < 1)
        {
            level.bwq_tcomp = level.bwq_z;
        }
        level.bwq_team = "" + level.bwq_hpn + "|" + level.bwq_tcomp;
    }
    if (!isdefined(level.bwq_team_last) || level.bwq_team != level.bwq_team_last)
    {
        level.bwq_team_last = level.bwq_team;
        setdvar("bw_qol_team", level.bwq_team);
    }
    level.bwq_hh = undefined;
}

// zombies of this round still to kill (never fewer than the zombie-team AI alive); undefined when nothing can be read
bw_qol_zombies_left()
{
    level.bwq_zalive = level.bwq_z;
    level.bwq_za = getaiarray(zm_utility::get_zombie_team());
    if (isdefined(level.bwq_za))
    {
        level.bwq_zalive = level.bwq_za.size;
    }
    level.bwq_za = undefined;
    level.bwq_zspawn = level.bwq_z;
    level.bwq_zqueue = level.bwq_z;
    level.bwq_zcounted = level.bwq_z;
    level.bwq_rl = level.var_a009ab14ee0d3223;
    if (isdefined(level.bwq_rl) && isdefined(level.bwq_rl.var_5c8829ccd69f3862) && isdefined(level.bwq_rl.var_939db9ccafac43a7))
    {
        // round total minus the ones already spawned = still to come
        level.bwq_zspawn = level.bwq_rl.var_5c8829ccd69f3862 - level.bwq_rl.var_939db9ccafac43a7.size;
        if (level.bwq_zspawn < 1)
        {
            level.bwq_zspawn = level.bwq_z;
        }
        // the respawn queue (killed off-screen / cleaned up, they come back)
        level.bwq_rq = level.var_f4f8c9a351eaab32;
        if (isdefined(level.bwq_rq) && isdefined(level.bwq_rq.var_e722b24f3444e929))
        {
            level.bwq_zqueue = level.bwq_rq.var_e722b24f3444e929.size;
        }
        level.bwq_rq = undefined;
        // the round's own counted-alive list: diagnostics only (it missed most live zombies on firefly)
        level.bwq_za = namespace_ea0d69869863f098::function_45bd2c072cb4631a();
        if (isdefined(level.bwq_za))
        {
            level.bwq_zcounted = level.bwq_za.size;
        }
        level.bwq_za = undefined;
        level.bwq_zsrc = "zombies alive + round logic (to spawn + queue)";
    }
    else
    {
        level.bwq_zsrc = "zombies alive";
    }
    level.bwq_rl = undefined;
    level.bwq_zparts = "spawn " + level.bwq_zspawn + " queue " + level.bwq_zqueue + " counted " + level.bwq_zcounted + " alive " + level.bwq_zalive;
    if (!isdefined(level.bwq_zparts_last) || level.bwq_zparts != level.bwq_zparts_last)
    {
        level.bwq_zparts_last = level.bwq_zparts;
        setdvar("bw_zleft_parts", level.bwq_zparts);
        // into the log at most every 10 s
        if (!isdefined(level.bwq_zparts_t) || gettime() - level.bwq_zparts_t >= 10000)
        {
            level.bwq_zparts_t = gettime();
            setdvar("bw_qol_dbg", "counter parts " + level.bwq_zparts);
        }
    }
    return level.bwq_zalive + level.bwq_zspawn + level.bwq_zqueue;
}

// ---------------------------------------------------------------- 1b. saved settings (11-29 PERK ICON SIZE)
// Lua cannot create a dvar, so this creates bw_perk_scale (perk row icon size in percent: 70 / 85 / 100 / 125 / 150,
// read by blackwing_menu_post.lua refreshPerksHud) at match start - filled from the Kronos store file
// kronos/blackwing_qol/settings.json when the dvar is still empty, else "100" - and saves any change back every 1 s,
// so the Settings-page pick survives a game restart. More keys can be added to level.bwq_sk.
bw_qol_store_loop()
{
    level.bwq_sk = [];
    level.bwq_sk[level.bwq_sk.size] = "bw_perk_scale";
    level.bwq_sd = [];
    level.bwq_sd["bw_perk_scale"] = "100";
    level.bwq_slast = [];
    level.bwq_sloaded = nengine_store_load("blackwing_qol", "settings");
    for (level.bwq_si = int("0"); level.bwq_si < level.bwq_sk.size; level.bwq_si++)
    {
        level.bwq_sn = level.bwq_sk[level.bwq_si];
        level.bwq_sv = getdvar(level.bwq_sn);
        if (!isdefined(level.bwq_sv))
        {
            level.bwq_sv = "";
        }
        if (level.bwq_sv == "" && isdefined(level.bwq_sloaded) && level.bwq_sloaded)
        {
            level.bwq_ss = nengine_store_get("blackwing_qol", level.bwq_sn);
            if (isdefined(level.bwq_ss))
            {
                level.bwq_sv = "" + level.bwq_ss;
            }
        }
        if (level.bwq_sv == "")
        {
            level.bwq_sv = level.bwq_sd[level.bwq_sn];
        }
        setdvar(level.bwq_sn, level.bwq_sv);
        level.bwq_slast[level.bwq_sn] = level.bwq_sv;
    }
    setdvar("bw_qol_store", "loaded store=" + ((isdefined(level.bwq_sloaded) && level.bwq_sloaded) ? "yes" : "no") + " bw_perk_scale=" + getdvar("bw_perk_scale"));
    for (;;)
    {
        wait 1;
        level.bwq_sdirty = int("0");
        for (level.bwq_si = int("0"); level.bwq_si < level.bwq_sk.size; level.bwq_si++)
        {
            level.bwq_sn = level.bwq_sk[level.bwq_si];
            level.bwq_sv = getdvar(level.bwq_sn);
            if (!isdefined(level.bwq_sv))
            {
                level.bwq_sv = "";
            }
            if (level.bwq_sv != "" && level.bwq_slast[level.bwq_sn] != level.bwq_sv)
            {
                level.bwq_slast[level.bwq_sn] = level.bwq_sv;
                nengine_store_set("blackwing_qol", level.bwq_sn, level.bwq_sv);
                level.bwq_sdirty = 1;
            }
        }
        if (level.bwq_sdirty >= 1)
        {
            nengine_store_set("blackwing_qol", "status", "ok");
            nengine_store_save("blackwing_qol", "settings");
            setdvar("bw_qol_store", "saved bw_perk_scale=" + getdvar("bw_perk_scale") + " at " + gettime());
        }
    }
}

// ---------------------------------------------------------------- 2. point sharing: players
bw_qol_poll_loop()
{
    for (;;)
    {
        wait 1;
        if (!isdefined(level.players))
        {
            continue;
        }
        for (level.bwq_pi = level.bwq_z; level.bwq_pi < level.players.size; level.bwq_pi++)
        {
            level.bwq_pp = level.players[level.bwq_pi];
            if (isdefined(level.bwq_pp) && isplayer(level.bwq_pp) && !isdefined(level.bwq_pp.bwq_running))
            {
                level.bwq_pp.bwq_running = 1;
                level.bwq_pp thread bw_qol_player_loop();
            }
        }
    }
}

// self = player
bw_qol_player_loop()
{
    self endon(#"disconnect");
    self.bwq_hold = level.bwq_z;
    self.bwq_lock = level.bwq_z;
    self.bwq_hold_pts = level.bwq_z;
    for (;;)
    {
        wait 0.1;
        self bw_qol_player_tick();
    }
}

bw_qol_player_tick()
{
    self.bwq_cr = level.bwq_z;
    self.bwq_tgt = undefined;
    if (getdvarint("bw_pointshare", 1) >= 1 && getdvarint("bw_enabled", 1) >= 1 && isalive(self) && !istrue(self.inlaststand) && !isbot(self) && !isdefined(self.bw_is_bot))
    {
        if (self getstance() == "crouch")
        {
            self.bwq_cr = 1;
        }
    }
    if (self.bwq_cr)
    {
        self bw_qol_find_target();
        if (self bw_qol_near_downed())
        {
            self.bwq_cr = level.bwq_z;
            self.bwq_tgt = undefined;
        }
    }
    self.bwq_use = level.bwq_z;
    if (self.bwq_cr && self usebuttonpressed())
    {
        self.bwq_use = 1;
    }
    if (!self.bwq_use)
    {
        self.bwq_hold = level.bwq_z;
        self.bwq_lock = level.bwq_z;
        self bw_qol_amount();
        if (isdefined(self.bwq_tgt))
        {
            self.bwq_tgt_name = self.bwq_tgt bw_qol_name();
            self bw_qol_hint("give|0|" + self.bwq_amt + "|" + self.bwq_tgt_name);
        }
        else
        {
            self bw_qol_hint("");
        }
        return;
    }
    if (self.bwq_lock)
    {
        self bw_qol_hint("");
        return;
    }
    self.bwq_now_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.bwq_now_pts))
    {
        self.bwq_now_pts = level.bwq_z;
    }
    if (self.bwq_hold < 1)
    {
        self.bwq_hold_pts = self.bwq_now_pts;
    }
    else if (self.bwq_now_pts < self.bwq_hold_pts)
    {
        // the same press bought something (wall buy, door, box): no share this time
        self.bwq_hold = level.bwq_z;
        self.bwq_lock = 1;
        self bw_qol_hint("");
        return;
    }
    self.bwq_hold = self.bwq_hold + 1;
    if (self.bwq_hold < 10)
    {
        self bw_qol_amount();
        self.bwq_pct = self.bwq_hold * 10;
        if (isdefined(self.bwq_tgt))
        {
            self.bwq_tgt_name = self.bwq_tgt bw_qol_name();
            self bw_qol_hint("give|" + self.bwq_pct + "|" + self.bwq_amt + "|" + self.bwq_tgt_name);
        }
        else
        {
            self bw_qol_hint("drop|" + self.bwq_pct + "|" + self.bwq_amt + "|");
        }
        return;
    }
    self.bwq_hold = level.bwq_z;
    self.bwq_lock = 1;
    self bw_qol_hint("");
    self bw_qol_share();
}

// self = player: the teammate in the middle of the screen within 320 units (self.bwq_tgt)
bw_qol_find_target()
{
    self.bwq_tgt = undefined;
    if (!isdefined(level.players) || level.players.size < 2)
    {
        return;
    }
    self.bwq_eye = self geteye();
    self.bwq_fwd = anglestoforward(self getplayerangles());
    self.bwq_best = 0.96;
    for (self.bwq_ti = level.bwq_z; self.bwq_ti < level.players.size; self.bwq_ti++)
    {
        self.bwq_tp = level.players[self.bwq_ti];
        if (!isdefined(self.bwq_tp) || self.bwq_tp == self || !isalive(self.bwq_tp) || istrue(self.bwq_tp.inlaststand))
        {
            continue;
        }
        self.bwq_aim = (self.bwq_tp.origin + self.bwq_tp geteye()) * 0.5;
        if (distancesquared(self.bwq_eye, self.bwq_aim) > 102400)
        {
            continue;
        }
        self.bwq_dot = vectordot(self.bwq_fwd, vectornormalize(self.bwq_aim - self.bwq_eye));
        if (self.bwq_dot > self.bwq_best)
        {
            self.bwq_best = self.bwq_dot;
            self.bwq_tgt = self.bwq_tp;
        }
    }
    self.bwq_tp = undefined;
}

// self = player: 1 when a downed teammate is within 160 units (holding Use there is a revive)
bw_qol_near_downed()
{
    if (!isdefined(level.players))
    {
        return level.bwq_z;
    }
    for (self.bwq_ni = level.bwq_z; self.bwq_ni < level.players.size; self.bwq_ni++)
    {
        self.bwq_np = level.players[self.bwq_ni];
        if (isdefined(self.bwq_np) && self.bwq_np != self && istrue(self.bwq_np.inlaststand) && distancesquared(self.bwq_np.origin, self.origin) < 25600)
        {
            self.bwq_np = undefined;
            return 1;
        }
    }
    self.bwq_np = undefined;
    return level.bwq_z;
}

// self = player: self.bwq_amt from bw_pointshare_amt
bw_qol_amount()
{
    self.bwq_amt = getdvarint("bw_pointshare_amt", 1000);
    if (!isdefined(self.bwq_amt) || self.bwq_amt < 100)
    {
        self.bwq_amt = 1000;
    }
    if (self.bwq_amt > 100000)
    {
        self.bwq_amt = 100000;
    }
}

// self = player
bw_qol_name()
{
    if (isdefined(self.name) && isstring(self.name) && self.name != "")
    {
        return self.name;
    }
    return "Teammate";
}

// self = player: the host's prompt (only the host's Lua reads dvars the script writes)
bw_qol_hint(text)
{
    self.bwq_hint_txt = text;
    if (!self ishost())
    {
        return;
    }
    if (self.bwq_hint_txt != level.bwq_hint_last)
    {
        level.bwq_hint_last = self.bwq_hint_txt;
        setdvar("bw_qol_hint", level.bwq_hint_last);
    }
}

// self = player: a message for this player (host: Lua toast, others: their feed)
bw_qol_tell(text)
{
    self.bwq_tell_txt = text;
    if (self ishost())
    {
        level.bwq_seq = level.bwq_seq + 1;
        setdvar("bw_qol_msg_" + (level.bwq_seq % 16), "" + level.bwq_seq + "|" + self.bwq_tell_txt);
        setdvar("bw_qol_msg_seq", "" + level.bwq_seq);
        return;
    }
    self iprintln(self.bwq_tell_txt);
}

// self = player: hold finished -> give to self.bwq_tgt, or drop
bw_qol_share()
{
    self bw_qol_amount();
    self.bwq_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.bwq_pts) || self.bwq_pts < self.bwq_amt)
    {
        self playsoundtoplayer(#"ui_zm_core_purchase_deny", self);
        self bw_qol_tell("Not enough Essence to share " + self.bwq_amt);
        return;
    }
    self.bwq_my_name = self bw_qol_name();
    if (isdefined(self.bwq_tgt) && isplayer(self.bwq_tgt) && isalive(self.bwq_tgt))
    {
        self.bwq_to = self.bwq_tgt;
        self.bwq_to_name = self.bwq_to bw_qol_name();
        self.bwq_to_pts = self.bwq_to namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
        if (!isdefined(self.bwq_to_pts))
        {
            self.bwq_to_pts = level.bwq_z;
        }
        self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.bwq_pts - self.bwq_amt);
        self.bwq_to namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.bwq_to_pts + self.bwq_amt);
        self playsoundtoplayer(#"ui_zm_core_purchase_success", self);
        self.bwq_to playsoundtoplayer(#"ui_zm_core_purchase_success", self.bwq_to);
        self.bwq_to bw_qol_tell("+" + self.bwq_amt + " from " + self.bwq_my_name);
        self bw_qol_tell("Gave " + self.bwq_amt + " to " + self.bwq_to_name);
        setdvar("bw_qol_dbg", "gave " + self.bwq_amt + " " + self.bwq_my_name + " -> " + self.bwq_to_name);
        self.bwq_to = undefined;
        return;
    }
    if (level.bwq_drops.size >= 12)
    {
        self playsoundtoplayer(#"ui_zm_core_purchase_deny", self);
        self bw_qol_tell("Too many Essence drops on the ground (12)");
        return;
    }
    self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.bwq_pts - self.bwq_amt);
    self bw_qol_drop_make();
    self playsoundtoplayer(#"ui_zm_core_purchase_success", self);
    self bw_qol_tell("Dropped " + self.bwq_amt + " Essence for your team");
    setdvar("bw_qol_dbg", "dropped " + self.bwq_amt + " by " + self.bwq_my_name + ", on the ground " + level.bwq_drops.size);
}

// ---------------------------------------------------------------- self-test hook (zm_blackwing_selftest.gsc)
bw_qol_test_loop()
{
    for (;;)
    {
        wait 0.25;
        level.bwq_tcmd = getdvar("bw_qol_test");
        if (!isdefined(level.bwq_tcmd) || level.bwq_tcmd == "")
        {
            continue;
        }
        setdvar("bw_qol_test", "");
        level.bwq_tres = level bw_qol_test_run();
        setdvar("bw_qol_test_result", level.bwq_tres);
        setdvar("bw_qol_dbg", "test " + level.bwq_tcmd + ": " + level.bwq_tres);
    }
}

// level.bwq_tcmd = "drop|<amt>" / "give|<amt>"; returns "ok ..." / "fail ..."
bw_qol_test_run()
{
    level.bwq_tk = strtok(level.bwq_tcmd, "|");
    if (!isdefined(level.bwq_tk) || level.bwq_tk.size < 2)
    {
        return "fail bad command (drop|<amt> or give|<amt>)";
    }
    level.bwq_tmode = level.bwq_tk[level.bwq_z];
    level.bwq_tamt = int(level.bwq_tk[1]);
    if (!isdefined(level.bwq_tamt) || level.bwq_tamt < 1)
    {
        return "fail bad amount";
    }
    // the host (first player as a fallback)
    level.bwq_th = undefined;
    if (isdefined(level.players))
    {
        for (level.bwq_ti = level.bwq_z; level.bwq_ti < level.players.size; level.bwq_ti++)
        {
            if (isdefined(level.players[level.bwq_ti]) && level.players[level.bwq_ti] ishost())
            {
                level.bwq_th = level.players[level.bwq_ti];
                break;
            }
        }
        if (!isdefined(level.bwq_th) && level.players.size >= 1)
        {
            level.bwq_th = level.players[level.bwq_z];
        }
    }
    if (!isdefined(level.bwq_th) || !isalive(level.bwq_th))
    {
        return "fail no host alive";
    }
    level.bwq_th.bwq_amt = level.bwq_tamt;
    level.bwq_th.bwq_my_name = level.bwq_th bw_qol_name();
    level.bwq_tpts = level.bwq_th namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(level.bwq_tpts))
    {
        return "fail cannot read host points";
    }
    if (level.bwq_tpts < level.bwq_tamt)
    {
        return "fail host has " + level.bwq_tpts + ", needs " + level.bwq_tamt;
    }
    if (level.bwq_tmode == "drop")
    {
        if (level.bwq_drops.size >= 12)
        {
            return "fail 12 drops already on the ground";
        }
        level.bwq_th namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwq_tpts - level.bwq_tamt);
        level.bwq_th bw_qol_drop_make();
        return "ok dropped " + level.bwq_tamt + " (host " + level.bwq_tpts + " -> " + (level.bwq_tpts - level.bwq_tamt) + "), on the ground " + level.bwq_drops.size;
    }
    if (level.bwq_tmode != "give")
    {
        return "fail unknown mode " + level.bwq_tmode;
    }
    // nearest teammate (any distance)
    level.bwq_tto = undefined;
    level.bwq_tbest = undefined;
    for (level.bwq_ti = level.bwq_z; level.bwq_ti < level.players.size; level.bwq_ti++)
    {
        level.bwq_tp = level.players[level.bwq_ti];
        if (!isdefined(level.bwq_tp) || level.bwq_tp == level.bwq_th || !isalive(level.bwq_tp))
        {
            continue;
        }
        level.bwq_td = distancesquared(level.bwq_tp.origin, level.bwq_th.origin);
        if (!isdefined(level.bwq_tbest) || level.bwq_td < level.bwq_tbest)
        {
            level.bwq_tbest = level.bwq_td;
            level.bwq_tto = level.bwq_tp;
        }
    }
    level.bwq_tp = undefined;
    if (isdefined(level.bwq_tto))
    {
        level.bwq_tto_pts = level.bwq_tto namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
        if (!isdefined(level.bwq_tto_pts))
        {
            level.bwq_tto_pts = level.bwq_z;
        }
        level.bwq_tto_name = level.bwq_tto bw_qol_name();
        level.bwq_th namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwq_tpts - level.bwq_tamt);
        level.bwq_tto namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwq_tto_pts + level.bwq_tamt);
        level.bwq_tto bw_qol_tell("+" + level.bwq_tamt + " from " + level.bwq_th.bwq_my_name);
        level.bwq_th bw_qol_tell("Gave " + level.bwq_tamt + " to " + level.bwq_tto_name);
        level.bwq_tto_now = level.bwq_tto namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
        return "ok gave " + level.bwq_tamt + " to player " + level.bwq_tto_name + " (" + level.bwq_tto_pts + " -> " + level.bwq_tto_now + ")";
    }
    // no teammate: the nearest friendly computer (Forge's level.gb_spawned on the host's team). Computers have no
    // score, so the Essence is kept on the computer (ai.bwq_essence) and taken from the host.
    if (isdefined(level.gb_spawned))
    {
        // foreach as zm_blackwing_computers.gsc walks it (Forge's list can have gaps); only builtins in the body
        foreach (bwq_ai in level.gb_spawned)
        {
            level.bwq_tp = bwq_ai;
            if (!isdefined(level.bwq_tp) || !isalive(level.bwq_tp) || !isdefined(level.bwq_tp.origin))
            {
                continue;
            }
            if (isdefined(level.bwq_th.team) && isdefined(level.bwq_tp.team) && level.bwq_tp.team != level.bwq_th.team)
            {
                continue;
            }
            level.bwq_td = distancesquared(level.bwq_tp.origin, level.bwq_th.origin);
            if (!isdefined(level.bwq_tbest) || level.bwq_td < level.bwq_tbest)
            {
                level.bwq_tbest = level.bwq_td;
                level.bwq_tto = level.bwq_tp;
            }
        }
        level.bwq_tp = undefined;
    }
    if (!isdefined(level.bwq_tto))
    {
        return "fail no teammate or computer to give to";
    }
    if (!isdefined(level.bwq_tto.bwq_essence))
    {
        level.bwq_tto.bwq_essence = level.bwq_z;
    }
    level.bwq_tto.bwq_essence = level.bwq_tto.bwq_essence + level.bwq_tamt;
    level.bwq_th namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwq_tpts - level.bwq_tamt);
    level.bwq_th bw_qol_tell("Gave " + level.bwq_tamt + " to a computer teammate");
    level.bwq_tslot = "?";
    if (isdefined(level.bwq_tto.bwc_slot))
    {
        level.bwq_tslot = "" + level.bwq_tto.bwc_slot;
    }
    return "ok gave " + level.bwq_tamt + " to computer slot " + level.bwq_tslot + " (holds " + level.bwq_tto.bwq_essence + ", host " + level.bwq_tpts + " -> " + (level.bwq_tpts - level.bwq_tamt) + ")";
}

// ---------------------------------------------------------------- 2. point sharing: the pickups
// self = the dropper (self.bwq_amt, self.bwq_my_name set by bw_qol_share)
bw_qol_drop_make()
{
    level.bwq_dp = self.origin + anglestoforward(self.angles) * 40;
    level.bwq_d = spawnstruct();
    level.bwq_d.origin = level.bwq_dp;
    level.bwq_d.amt = self.bwq_amt;
    level.bwq_d.owner = self;
    level.bwq_d.ownername = self.bwq_my_name;
    level.bwq_d.t = gettime();
    level.bwq_d.away = level.bwq_z;
    level.bwq_d.fxm = spawn("script_model", level.bwq_dp + (0, 0, 18));
    if (isdefined(level.bwq_d.fxm))
    {
        level.bwq_d.fxm setmodel("tag_origin");
        if (isdefined(level.bwq_fx))
        {
            playfxontag(level.bwq_fx, level.bwq_d.fxm, "tag_origin");
        }
    }
    level.bwq_drops[level.bwq_drops.size] = level.bwq_d;
    if (getdvarint("bw_pointshare_model", 1) >= 1)
    {
        // own thread: a model this map has not loaded only ends that thread
        level thread bw_qol_drop_model(level.bwq_d);
    }
    level.bwq_d = undefined;
}

bw_qol_drop_model(drop)
{
    level.bwq_dm = drop;
    level.bwq_dm.mdl = spawn("script_model", level.bwq_dm.origin + (0, 0, 4));
    if (isdefined(level.bwq_dm.mdl))
    {
        level.bwq_dm.mdl setmodel("t10_zm_essence_container_orange");
    }
    level.bwq_dm = undefined;
}

bw_qol_drops_loop()
{
    level.bwq_fx = loadfxasset("vfx_sat_gameplay_zm_powerup_glow_yellow_hidewbone");
    for (;;)
    {
        wait 0.1;
        if (level.bwq_drops.size < 1 || !isdefined(level.players))
        {
            continue;
        }
        level.bwq_keep = [];
        for (level.bwq_di = level.bwq_z; level.bwq_di < level.bwq_drops.size; level.bwq_di++)
        {
            level.bwq_dd = level.bwq_drops[level.bwq_di];
            if (!isdefined(level.bwq_dd))
            {
                continue;
            }
            level.bwq_took = undefined;
            for (level.bwq_dj = level.bwq_z; level.bwq_dj < level.players.size; level.bwq_dj++)
            {
                level.bwq_dpp = level.players[level.bwq_dj];
                if (!isdefined(level.bwq_dpp) || !isalive(level.bwq_dpp) || istrue(level.bwq_dpp.inlaststand))
                {
                    continue;
                }
                level.bwq_dnear = distancesquared(level.bwq_dpp.origin, level.bwq_dd.origin) <= 3600;
                if (isdefined(level.bwq_dd.owner) && level.bwq_dpp == level.bwq_dd.owner && !level.bwq_dd.away)
                {
                    // the dropper takes it back only after walking away from it first
                    if (!level.bwq_dnear)
                    {
                        level.bwq_dd.away = 1;
                    }
                    continue;
                }
                if (!level.bwq_dnear)
                {
                    continue;
                }
                level.bwq_took = level.bwq_dpp;
                break;
            }
            if (isdefined(level.bwq_took))
            {
                level bw_qol_drop_take();
                continue;
            }
            if (gettime() - level.bwq_dd.t > 90000)
            {
                level bw_qol_drop_expire();
                continue;
            }
            level.bwq_keep[level.bwq_keep.size] = level.bwq_dd;
        }
        level.bwq_drops = level.bwq_keep;
        level.bwq_keep = undefined;
        level.bwq_dd = undefined;
        level.bwq_took = undefined;
        level.bwq_dpp = undefined;
    }
}

// level.bwq_dd picked up by level.bwq_took
bw_qol_drop_take()
{
    level.bwq_tk_pts = level.bwq_took namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(level.bwq_tk_pts))
    {
        level.bwq_tk_pts = level.bwq_z;
    }
    level.bwq_took namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwq_tk_pts + level.bwq_dd.amt);
    level.bwq_took playsoundtoplayer(#"ui_zm_core_purchase_success", level.bwq_took);
    if (isdefined(level.bwq_dd.owner) && level.bwq_took == level.bwq_dd.owner)
    {
        level.bwq_took bw_qol_tell("Picked your " + level.bwq_dd.amt + " back up");
    }
    else
    {
        level.bwq_took bw_qol_tell("+" + level.bwq_dd.amt + " from " + level.bwq_dd.ownername);
        if (isdefined(level.bwq_dd.owner) && isplayer(level.bwq_dd.owner))
        {
            level.bwq_tk_name = level.bwq_took bw_qol_name();
            level.bwq_dd.owner bw_qol_tell(level.bwq_tk_name + " picked up your " + level.bwq_dd.amt);
        }
    }
    setdvar("bw_qol_dbg", "picked up " + level.bwq_dd.amt + " from " + level.bwq_dd.ownername);
    level bw_qol_drop_free();
}

// level.bwq_dd timed out: back to its owner
bw_qol_drop_expire()
{
    if (isdefined(level.bwq_dd.owner) && isplayer(level.bwq_dd.owner))
    {
        level.bwq_ex_pts = level.bwq_dd.owner namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
        if (!isdefined(level.bwq_ex_pts))
        {
            level.bwq_ex_pts = level.bwq_z;
        }
        level.bwq_dd.owner namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwq_ex_pts + level.bwq_dd.amt);
        level.bwq_dd.owner bw_qol_tell("Nobody took your " + level.bwq_dd.amt + ": it came back to you");
    }
    setdvar("bw_qol_dbg", "expired " + level.bwq_dd.amt + " from " + level.bwq_dd.ownername);
    level bw_qol_drop_free();
}

bw_qol_drop_free()
{
    if (isdefined(level.bwq_dd.fxm))
    {
        level.bwq_dd.fxm delete();
    }
    if (isdefined(level.bwq_dd.mdl))
    {
        level.bwq_dd.mdl delete();
    }
    level.bwq_dd.fxm = undefined;
    level.bwq_dd.mdl = undefined;
}
