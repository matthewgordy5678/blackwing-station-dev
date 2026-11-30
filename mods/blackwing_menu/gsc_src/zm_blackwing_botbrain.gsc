#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\doorbuy;
#using scripts\common\weapon;
#using script_1ade2fa7cae9593d;
#using script_2dc447b1dd033a26;
#using scripts\mp\pack_a_punch;
#using scripts\mp\loot\common_item_weapon;
#using scripts\mp\armor;
#using scripts\mp\zm\systems\zm_armor;
#using scripts\common\values;
#using scripts\mp\common\utility\perk;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using script_692b19b8e5f8f9e8;
#using script_3b64eb40368c1450;
#using script_25a8fa2ac8997425;

// Blackwing Station: Outbreak - BOT BRAIN (main pc helper BOT BRAIN, 11-29). Our own code, made with
// blackwing_bo7_prototype\tools\bot_brain_maker.pyw (data\bots\brain.json -> Kronos store kronos\blackwing_botbrain\brain.json).
// The "smart like BO3" layer for the computer teammates (the friendly AI zm_blackwing_computers.gsc keeps in
// level.gb_spawned with a .bwc_slot, up to 100 since 11-29; was 71). zm_blackwing_computers.gsc is NOT edited: this file drives it only through
// the dvars it already reads (bw_comp_far, bw_comp_leash, bw_comp_revive_ms, bw_comp_focus) and fields on the computers.
// OFF BY DEFAULT: runs only with the switch store kronos\blackwing_botbrain_cfg\settings.json values.run = 1, or dvar
// bw_botbrain 1 (dvar bw_botbrain 0 always wins; it is polled every 2 s, so it can be turned on / off in a match).
// What each part does (REAL = only proven calls; SIM = our own numbers, no game call behind it):
//   profiles      Rookie / Veteran / Elite / Custom per computer: all | random mix | by hero era | by squad role | per slot
//   follow        REAL: per-computer catch-up teleport when further than its follow distance for 4 s (forceteleport)
//   revive        REAL via computers.gsc: revive time from the priority (+ humanness look-around); max distance is
//                 published as bw_comp_revive_max (computers.gsc does not read it yet)
//   target        PARTIAL: closest / most dangerous / protect host -> .favoriteenemy after a reaction delay (own thread)
//   hit strength  REAL: zombie damage callback scales a computer's hits; misses = grazes for 1 damage (humanness)
//   buying        doors REAL (doorbuy::doorbuy_used, wallet / host / free); perks, wall guns, Pack-a-Punch, box = SIM
//                 buffs (health / damage / regen / revive time) paid from a per-computer wallet earned by kills
//   retreat, kite REAL: jump back behind the leader when hurt / when a train forms around it (forceteleport)
//   power-ups     PARTIAL: a power-up near a computer is carried to the nearest player (origin move)
//   EE help       REAL: while an Easter egg step runs, computers keep ee_r away from the players
//   chat          REAL: text lines on events (bw_bots_msg ring + iprintln), per-hero lines, optional Sound Maker slot
//   unstuck       REAL: hardly moved for N s while away from the leader -> teleport next to it
//   watchdog      REAL: this brain's loop is restarted when it stops beating (the BO3 16-min bot_combat stall lesson);
//                 a stalled zm_blackwing_computers.gsc loop is reported in bw_bb_warn
//   hero looks    (bottom of this file, own switch bw_bb_looks / values.looks) every computer wears its hero
//   71 computers  staggered thinking: max_tick thinks per 0.25 s tick, near / far intervals, full brain for slots up to
//                 full_cap, the rest a lite brain (follow + unstuck + stats)
// Out: dvars bw_bb_gsc, bw_bb_dbg, bw_bb_warn, bw_bb_hud ("slot,prof,spent,stuck,deaths,revives;" for the HUD cards),
//      bw_bb_pn (profile initials) and the Kronos store kronos\blackwing_botbrain_out\results.json (the Maker's Results tab).
// Kronos rules: no literal 0 (level.bwbb_z = int("0")), values on level / self fields (locals are lost after script
// calls), index loops, no calls into our other files, only builtins used by a working mod.

autoexec bwbb_init()
{
    level thread bwbb_main();
    level thread bwbb_mark();
}

// 11-29 (17:20 crash follow-up): ALWAYS ON, field writes only. Every Forge spawn in level.gb_spawned (our computers are
// Forge friendlies) is marked .bw_is_computer = 1 within 0.05 s, and .bw_swz = "-" so the Star Wars zombies dresser
// (zm_blackwing_enemies bw_swz loop, which skips any AI whose .bw_swz is defined or that has a .bwc_slot) never
// setmodels a fresh computer while Forge is still turning it and the looks code dresses it.
bwbb_mark()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    level.bwbb_mz = int("0");
    for (;;)
    {
        wait 0.05;
        if (!isdefined(level.gb_spawned))
        {
            continue;
        }
        for (level.bwbb_mi = level.bwbb_mz; level.bwbb_mi < level.gb_spawned.size; level.bwbb_mi++)
        {
            level.bwbb_me = level.gb_spawned[level.bwbb_mi];
            if (!isdefined(level.bwbb_me) || isdefined(level.bwbb_me.bw_is_computer))
            {
                continue;
            }
            level.bwbb_me.bw_is_computer = 1;
            // which ask made it (Forge answers one request at a time): the zombie fill's hostile spawn, or our
            // computer spawner's friendly one. zm_blackwing_computers.gsc never registers a .bwbb_zfill one, and the
            // spawner only ever dismisses its own (.bwbb_mine) - other computers (F7 +1 Computer, turned zombies) stay.
            if (isdefined(level.bwbb_zf_ask_t) && gettime() - level.bwbb_zf_ask_t < 1500 && !(isdefined(level.bwbb_sp_ask_t) && level.bwbb_sp_ask_t > level.bwbb_zf_ask_t))
            {
                level.bwbb_me.bwbb_zfill = 1;
            }
            else if (isdefined(level.bwbb_sp_ask_t) && gettime() - level.bwbb_sp_ask_t < 4000)
            {
                level.bwbb_me.bwbb_mine = 1;
            }
            level.bwbb_me.b_ignore_cleanup = 1;   // zm_cleanup_mgr: never delete / respawn a computer as a far zombie
            level.bwbb_me.bw_is_computer_t = gettime();
            if (!isdefined(level.bwbb_me.bw_swz))
            {
                level.bwbb_me.bw_swz = "-";
            }
        }
    }
}

bwbb_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.5;
    if (!utility::iszm())
    {
        return;
    }
    level.bwbb_z = int("0");
    level.bwbb_neg = int("-1");
    level.bwbb_on = level.bwbb_z;
    level.bwbb_cfg_on = level.bwbb_z;
    level.bwbb_was_on = level.bwbb_z;
    level.bwbb_beat = gettime();
    level.bwbb_pus = [];
    setdvar("bw_bb_gsc", "loaded");
    if (getdvar("bw_zomb_team") == "")
    {
        setdvar("bw_zomb_team", "");
    }
    if (getdvar("bw_bb_smart") == "")
    {
        setdvar("bw_bb_smart", "");
    }
    setdvar("bw_bb_hud", "");
    setdvar("bw_bb_warn", "");
    if (getdvar("bw_botbrain") == "")
    {
        setdvar("bw_botbrain", "");
    }
    level.bwbb_cfg = nengine_store_load("blackwing_botbrain_cfg", "settings");
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "run");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) == "1")
        {
            level.bwbb_cfg_on = 1;
        }
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "debug");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) == "1")
        {
            setdvar("bw_bb_debug", "1");
        }
    }
    // the store (~100 KB with the hero table) is read only when the brain is first switched on
    level.bwbb_tick_s = 0.25;
    level.bwbb_stall_ms = 10000;
    level.bwbb_pbot_rev_s = 6;
    level.bwbb_ee_default = level.bwbb_z;
    level.bwbb_max_perks = 4;
    level callback::add(#"on_ai_killed", &bwbb_on_kill);
    level zombie_utils::register_zombie_agent_damage_callback(&bwbb_on_damage);
    level thread bwbb_pu_watch();
    level thread bwbb_watchdog();
    level thread bwbb_loop();
    level thread bwbb_spawner();
    level thread bwbb_zcap();
    level thread bwbb_allperks();
    level thread bwbb_pwatch_auto();
}

// 11-29 release: real bots that join from the lobby get kit / hero / follow / revive without any test switch
// (bw_bb_smart 0 = off). Starts after the first round begins, like the test paths.
bwbb_pwatch_auto()
{
    level endon(#"game_ended");
    for (;;)
    {
        wait 1;
        if (isdefined(level.round_number) && level.round_number >= 1)
        {
            break;
        }
    }
    wait 2;
    if (getdvar("bw_bb_smart") == "0")
    {
        bwbb_say("Bot brain: Smart Computers OFF - real bots are left to BO7's own bot AI");
        return;
    }
    if (!isdefined(level.bwbb_pb_n))
    {
        level.bwbb_pb_n = level.bwbb_z;
    }
    if (!isdefined(level.bwbb_F))
    {
        bwbb_load();   // hero / perk data for the bot set-up (the brain loop would load it a moment later anyway)
    }
    level thread bwbb_pwatch();
}

// ---------------------------------------------------------------- ALL PERKS MAXED TEST (11-29 owner: "test with all perks
// maxed out, and the computers having all perks maxed out too, so getting perks won't crash the game"). OFF by default.
// Switch values.allperks = 1 (one perk at a time, a STEP line names each) | 2 (fast: all at once), or dvar bw_bb_allperks.
// Starts when round 1 runs, the computers are spawned and 5 s more. Only the existing perk paths:
//   our 215 perks: zm_blackwing_perks.gsc's own command dvar bw_perk_cmd "buy|<idx>" (every player, +1 level each) six
//     times with bw_perk_free 1 + bw_perk_limit 0 (both put back after), the way zm_blackwing_perktest.gsc does it
//   BO7 perks: the game's give / eternal perk calls (as zm_blackwing_perks.gsc bw_give_all_bo7_perks) + BO7 perk level 6
//     in the perk script's own fields (self.bw_stock_lv / bw_aug_bo7lv) - research augments are not touched
//   zombie computers: every Bot Brain perk buff, all wall-gun tiers, Pack-a-Punch
// Re-given after a player is revived or respawns. Logs "allperks: host N perks max", "allperks: bot Pk N perks".
bwbb_allperks()
{
    level endon(#"game_ended");
    level.bwbb_ap = level.bwbb_z;
    // 11-29 release: test values in the switch file count only while the test switch is on (values.run = 1)
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg && level.bwbb_cfg_on)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "allperks");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) != "")
        {
            level.bwbb_ap = int("" + level.bwbb_v);
        }
    }
    if (getdvar("bw_bb_allperks") != "")
    {
        level.bwbb_ap = getdvarint("bw_bb_allperks", level.bwbb_z);
    }
    if (level.bwbb_ap < 1)
    {
        return;
    }
    for (;;)
    {
        wait 1;
        if (isdefined(level.round_number) && level.round_number >= 1 && isdefined(level.players) && level.players.size >= 1 && isalive(level.players[level.bwbb_z]))
        {
            break;
        }
    }
    wait 5;
    for (level.bwbb_apw = level.bwbb_z; level.bwbb_apw < 600 && isdefined(level.bwbb_sp_busy); level.bwbb_apw++)
    {
        wait 1;   // the computers are still joining
    }
    wait 5;
    bwbb_say("allperks: START (mode " + level.bwbb_ap + ", " + level.players.size + " players, " + level.bwbb_list.size + " zombie computers)");
    level.bwbb_ap_free = getdvar("bw_perk_free");
    level.bwbb_ap_lim = getdvar("bw_perk_limit");
    setdvar("bw_perk_free", "1");
    setdvar("bw_perk_limit", "0");
    level.bwbb_ap_n = level.bwbb_z;
    if (isdefined(level.bw_p_count))
    {
        if (level.bwbb_ap >= 2)
        {
            for (level.bwbb_api = level.bwbb_z; level.bwbb_api < 6; level.bwbb_api++)
            {
                bwbb_pstep("allperks: about to give ALL our perks +1 level (round " + (level.bwbb_api + 1) + "/6, every player)");
                bwbb_ap_cmd("all_bw");
                wait 1;
            }
        }
        else
        {
            for (level.bwbb_api = level.bwbb_z; level.bwbb_api < level.bw_p_count; level.bwbb_api++)
            {
                level.bwbb_apnm = "perk " + level.bwbb_api;
                if (isdefined(level.bw_p_name) && isdefined(level.bw_p_name[level.bwbb_api]))
                {
                    level.bwbb_apnm = level.bw_p_name[level.bwbb_api];
                }
                level.bwbb_step = "allperks: about to give perk " + level.bwbb_api + " " + level.bwbb_apnm + " Lv1-6 to every player";
                setdvar("bw_bb_spawn_gsc", level.bwbb_step);
                if ((level.bwbb_api % 10) < 1)
                {
                    bwbb_say("STEP " + level.bwbb_step);   // every 10th on the ring (the dvar line names every one)
                }
                for (level.bwbb_apl = level.bwbb_z; level.bwbb_apl < 6; level.bwbb_apl++)
                {
                    bwbb_ap_cmd("buy|" + level.bwbb_api);
                }
            }
        }
    }
    else
    {
        bwbb_say("allperks: zm_blackwing_perks.gsc not running (no level.bw_p_count) - our perks skipped");
    }
    // BO7 perks + their level 6, per player
    for (level.bwbb_apj = level.bwbb_z; level.bwbb_apj < level.players.size; level.bwbb_apj++)
    {
        level.bwbb_app = level.players[level.bwbb_apj];
        if (isdefined(level.bwbb_app) && isalive(level.bwbb_app))
        {
            level.bwbb_app bwbb_ap_bo7();
            level.bwbb_app bwbb_ap_report();
        }
    }
    setdvar("bw_perk_free", level.bwbb_ap_free);
    setdvar("bw_perk_limit", level.bwbb_ap_lim);
    // zombie computers: every simulated buff at max
    for (level.bwbb_apj = level.bwbb_z; level.bwbb_apj < level.bwbb_list.size; level.bwbb_apj++)
    {
        level.bwbb_list[level.bwbb_apj] bwbb_ap_comp();
    }
    bwbb_say("allperks: zombie computers " + level.bwbb_list.size + " got every brain perk, all wall-gun tiers and Pack-a-Punch");
    level.bwbb_ap_done = 1;
    // re-give after a revive / respawn (and to computers that join later)
    for (;;)
    {
        wait 5;
        for (level.bwbb_apj = level.bwbb_z; level.bwbb_apj < level.players.size; level.bwbb_apj++)
        {
            level.bwbb_app = level.players[level.bwbb_apj];
            if (!isdefined(level.bwbb_app))
            {
                continue;
            }
            level.bwbb_apup = isalive(level.bwbb_app) && !(isdefined(level.bwbb_app.inlaststand) && level.bwbb_app.inlaststand);
            if (!level.bwbb_apup)
            {
                level.bwbb_app.bwbb_ap_was_down = 1;
                continue;
            }
            if (isdefined(level.bwbb_app.bwbb_ap_was_down) || !isdefined(level.bwbb_app.bwbb_ap_given))
            {
                level.bwbb_app.bwbb_ap_was_down = undefined;
                bwbb_pstep("allperks: re-giving everything to " + bwbb_ap_who(level.bwbb_app) + " (revived / respawned / new)");
                setdvar("bw_perk_free", "1");
                setdvar("bw_perk_limit", "0");
                for (level.bwbb_api = level.bwbb_z; level.bwbb_api < 6; level.bwbb_api++)
                {
                    bwbb_ap_cmd("all_bw");
                }
                setdvar("bw_perk_free", level.bwbb_ap_free);
                setdvar("bw_perk_limit", level.bwbb_ap_lim);
                level.bwbb_app bwbb_ap_bo7();
                level.bwbb_app bwbb_ap_report();
            }
        }
        for (level.bwbb_apj = level.bwbb_z; level.bwbb_apj < level.bwbb_list.size; level.bwbb_apj++)
        {
            if (!isdefined(level.bwbb_list[level.bwbb_apj].bwbb_ap_given))
            {
                level.bwbb_list[level.bwbb_apj] bwbb_ap_comp();
            }
        }
    }
}

// zm_blackwing_perks.gsc command (it acks in level.bw_perk_last_cmd, polled every 0.2 s), 3 s timeout
bwbb_ap_cmd(text)
{
    level.bwbb_apc_n = level.bwbb_ap_n + 1;
    level.bwbb_ap_n = level.bwbb_apc_n;
    level.bwbb_apc = text + "|ap" + level.bwbb_apc_n;
    setdvar("bw_perk_cmd", level.bwbb_apc);
    for (level.bwbb_apcw = gettime() + 3000; gettime() < level.bwbb_apcw; level.bwbb_apct = gettime())
    {
        waitframe();
        if (isdefined(level.bw_perk_last_cmd) && level.bw_perk_last_cmd == level.bwbb_apc)
        {
            waitframe();
            return 1;
        }
    }
    return level.bwbb_z;
}

bwbb_ap_who(p)
{
    level.bwbb_apw_p = p;
    if (isdefined(level.bwbb_apw_p.bw_pbot_slot))
    {
        return "bot P" + level.bwbb_apw_p.bw_pbot_slot;
    }
    if (level.bwbb_apw_p == level.players[level.bwbb_z])
    {
        return "host";
    }
    return "player " + level.bwbb_apw_p getentitynumber();
}

// self = a player: every BO7 perk (eternal) at level 6
bwbb_ap_bo7()
{
    if (!isdefined(level.var_35cae1d5b8f6f7c2))
    {
        return;
    }
    self.bwbb_apk = getarraykeys(level.var_35cae1d5b8f6f7c2);
    if (!isdefined(self.bw_stock_lv))
    {
        self.bw_stock_lv = [];
    }
    if (!isdefined(self.bw_aug_bo7lv))
    {
        self.bw_aug_bo7lv = [];
    }
    for (self.bwbb_api = level.bwbb_z; self.bwbb_api < self.bwbb_apk.size; self.bwbb_api++)
    {
        self.bwbb_apkk = self.bwbb_apk[self.bwbb_api];
        if (!isstring(self.bwbb_apkk) || issubstr(self.bwbb_apkk, "choice"))
        {
            continue;
        }
        if (!self namespace_377106c4017f7cda::function_e183e1e4f906ec3b(self.bwbb_apkk))
        {
            bwbb_pstep("allperks: about to give BO7 perk " + self.bwbb_apkk + " to " + bwbb_ap_who(self));
            self namespace_377106c4017f7cda::function_a969ec70f9242aa4(self.bwbb_apkk, level.bwbb_z);
            waitframe();
        }
        if (!self namespace_377106c4017f7cda::function_b8960d650787a048(self.bwbb_apkk))
        {
            self namespace_377106c4017f7cda::function_3c5c75cec72d90aa(self.bwbb_apkk);
            waitframe();
        }
        self.bw_stock_lv[self.bwbb_apkk] = 6;
        self.bw_aug_bo7lv[self.bwbb_apkk] = 6;
    }
    self.bwbb_ap_given = 1;
}

// self = a player: "allperks: host N perks max" (ours at Lv.6 + BO7 owned)
bwbb_ap_report()
{
    self.bwbb_apr_n = level.bwbb_z;
    self.bwbb_apr_t = level.bwbb_z;
    if (isdefined(level.bw_p_count) && isdefined(self.bw_p_lv))
    {
        for (self.bwbb_apr_i = level.bwbb_z; self.bwbb_apr_i < level.bw_p_count; self.bwbb_apr_i++)
        {
            if (isdefined(self.bw_p_lv[self.bwbb_apr_i]) && self.bw_p_lv[self.bwbb_apr_i] >= 6)
            {
                self.bwbb_apr_n = self.bwbb_apr_n + 1;
            }
        }
        self.bwbb_apr_t = level.bw_p_count;
    }
    self.bwbb_apr_b = level.bwbb_z;
    if (isdefined(self.bwbb_apk))
    {
        for (self.bwbb_apr_i = level.bwbb_z; self.bwbb_apr_i < self.bwbb_apk.size; self.bwbb_apr_i++)
        {
            if (isstring(self.bwbb_apk[self.bwbb_apr_i]) && self namespace_377106c4017f7cda::function_e183e1e4f906ec3b(self.bwbb_apk[self.bwbb_apr_i]))
            {
                self.bwbb_apr_b = self.bwbb_apr_b + 1;
            }
        }
    }
    if (self == level.players[level.bwbb_z])
    {
        bwbb_say("allperks: host " + (self.bwbb_apr_n + self.bwbb_apr_b) + " perks max (" + self.bwbb_apr_n + "/" + self.bwbb_apr_t + " Blackwing perks at Lv.6, " + self.bwbb_apr_b + " BO7 perks eternal at Lv.6)");
    }
    else
    {
        bwbb_say("allperks: " + bwbb_ap_who(self) + " " + (self.bwbb_apr_n + self.bwbb_apr_b) + " perks (" + self.bwbb_apr_n + " Blackwing Lv.6, " + self.bwbb_apr_b + " BO7)");
    }
}

// self = a zombie computer: every Bot Brain perk buff, all wall-gun tiers, Pack-a-Punch
bwbb_ap_comp()
{
    if (!isdefined(self.bwbb_s) || !isdefined(level.bwbb_perk))
    {
        return;
    }
    self.bwbb_ap_given = 1;
    self.bwbb_apck = getarraykeys(level.bwbb_perk);
    for (self.bwbb_apci = level.bwbb_z; self.bwbb_apci < self.bwbb_apck.size; self.bwbb_apci++)
    {
        if (!issubstr(level.bwbb_owned[self.bwbb_s], "|" + self.bwbb_apck[self.bwbb_apci] + "|"))
        {
            self bwbb_give_perk(self.bwbb_apck[self.bwbb_apci]);
        }
    }
    for (self.bwbb_apci = level.bwbb_wtier[self.bwbb_s]; self.bwbb_apci < level.bwbb_nwall; self.bwbb_apci++)
    {
        level.bwbb_dmgb[self.bwbb_s] = level.bwbb_dmgb[self.bwbb_s] + int(level.bwbb_wall[self.bwbb_apci + 1][2]);
    }
    level.bwbb_wtier[self.bwbb_s] = level.bwbb_nwall;
    level.bwbb_pap[self.bwbb_s] = 1;
}

// ---------------------------------------------------------------- MAX ZOMBIES TEST (11-29)
// Switch values.zcap = N (or dvar bw_bb_zcap N): our cap of 56 is zm_blackwing_enemies.gsc level.bw_en_cap (its own
// special spawns stop at 56 alive); this sets that field to N. BO7's own round spawner has its own max active zombies
// (zm_round_spawning, from the round script bundles - not a script field we can set). values.zfill = 1 (dvar
// bw_bb_zfill 1) also tops the map up to N alive with Forge hostile spawns (scr_gb_spawn "<kind>", the kind the
// computers spawner found, else sat_spawner_zombie_base_zm), one every 0.5 s, never while computers are spawning.
// Log every 10 s: "zombie cap N, alive A (+F asked by the fill)". Zombie computers are not counted (other team).
bwbb_zcap()
{
    level endon(#"game_ended");
    level.bwbb_zc = level.bwbb_z;
    level.bwbb_zf = level.bwbb_z;
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg && level.bwbb_cfg_on)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "zcap");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) != "")
        {
            level.bwbb_zc = int("" + level.bwbb_v);
        }
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "zfill");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) == "1")
        {
            level.bwbb_zf = 1;
        }
    }
    level.bwbb_zasked = level.bwbb_z;
    level.bwbb_zlog = level.bwbb_z;
    level.bwbb_zcapfail = level.bwbb_z;
    level.bwbb_zrep_last = "";
    level.bwbb_zok = [];
    // per-map kinds, as the computer spawner: dvar bw_computer_kind, base zombie, the map's own base zombie, armored
    level.bwbb_zks = [];
    if (getdvar("bw_computer_kind") != "")
    {
        level.bwbb_zks[level.bwbb_zks.size] = getdvar("bw_computer_kind");
    }
    level.bwbb_zks[level.bwbb_zks.size] = "sat_spawner_zombie_base_zm";
    level.bwbb_zmap = "";
    if (isdefined(level.script))
    {
        level.bwbb_zmap = "" + level.script;
    }
    if (issubstr(level.bwbb_zmap, "zm_sat_"))
    {
        level.bwbb_zshort = getsubstr(level.bwbb_zmap, 7, level.bwbb_zmap.size);
        if (level.bwbb_zshort == "ztron4")
        {
            level.bwbb_zshort = "ztron";   // Forge: sat_spawner_zombie_base_zm_ztron (map zm_sat_ztron4)
        }
        level.bwbb_zks[level.bwbb_zks.size] = "sat_spawner_zombie_base_zm_" + level.bwbb_zshort;
    }
    level.bwbb_zks[level.bwbb_zks.size] = "sat_spawner_zombie_base_armored_light_zm";
    level.bwbb_zks[level.bwbb_zks.size] = "sat_spawner_zombie_base_armored_heavy_zm";
    level.bwbb_zki = level.bwbb_z;
    for (;;)
    {
        wait 0.5;
        if (getdvarint("bw_bb_zcap", level.bwbb_z) >= 1)
        {
            level.bwbb_zc = getdvarint("bw_bb_zcap", level.bwbb_z);
        }
        if (getdvar("bw_bb_zfill") == "1")
        {
            level.bwbb_zf = 1;
        }
        if (getdvar("bw_bb_zfill") == "0")
        {
            level.bwbb_zf = level.bwbb_z;
        }
        if (level.bwbb_zc < 1)
        {
            continue;
        }
        if (!isdefined(level.bw_en_cap) || level.bw_en_cap != level.bwbb_zc)
        {
            level.bw_en_cap = level.bwbb_zc;
        }
        level.bwbb_zall = getaiarray(zm_utility::get_zombie_team());
        level.bwbb_zal = level.bwbb_z;
        if (isdefined(level.bwbb_zall))
        {
            level.bwbb_zal = level.bwbb_zall.size;
        }
        if (gettime() >= level.bwbb_zlog)
        {
            level.bwbb_zlog = gettime() + 10000;
            bwbb_say("zombie cap " + level.bwbb_zc + ", alive " + level.bwbb_zal + (level.bwbb_zf ? " (+" + level.bwbb_zasked + " asked by the fill)" : ""));
        }
        if (!level.bwbb_zf || level.bwbb_zal >= level.bwbb_zc || (isdefined(level.bwbb_sp_busy) && gettime() - level.bwbb_sp_busy < 1200000))
        {
            continue;
        }
        if (getdvar("scr_gb_spawn") != "" && getdvar("scr_gb_spawn") != "none")
        {
            continue;   // Forge has not read the last ask yet
        }
        // the reply to the last ask (Forge reads scr_gb_spawn every 0.25 s; this loop is 0.5 s)
        if (isdefined(level.bwbb_zlast))
        {
            level.bwbb_zrep = getdvar("scr_gb_spawn_info");
            if (!isdefined(level.bwbb_zrep))
            {
                level.bwbb_zrep = "";
            }
            level.bwbb_zfail = issubstr(level.bwbb_zrep, "failed") || issubstr(level.bwbb_zrep, "not loaded");
            if (!level.bwbb_zfail && issubstr(level.bwbb_zrep, "spawned"))
            {
                level.bwbb_zok[level.bwbb_zlast] = 1;
                level.bwbb_zcapfail = level.bwbb_z;
            }
            if (level.bwbb_zfail)
            {
                if (!isdefined(level.bwbb_zok[level.bwbb_zlast]))
                {
                    // never worked here: this kind is not loaded on this map -> next kind
                    level.bwbb_zki = level.bwbb_zki + 1;
                    if (level.bwbb_zki >= level.bwbb_zks.size)
                    {
                        level.bwbb_zki = level.bwbb_z;
                    }
                    bwbb_say("zombie fill: kind " + level.bwbb_zlast + " failed (" + level.bwbb_zrep + "), next " + level.bwbb_zks[level.bwbb_zki]);
                }
                else
                {
                    // it spawned before and fails now: Forge's agent spawn returns nothing = no free AI agent (engine cap)
                    level.bwbb_zcapfail = level.bwbb_zcapfail + 1;
                    if (level.bwbb_zcapfail == 1 || (level.bwbb_zcapfail % 20) < 1)
                    {
                        bwbb_say("zombie fill: " + level.bwbb_zlast + " worked before but fails now at alive " + level.bwbb_zal + " (" + level.bwbb_zcapfail + "x) - likely the engine's AI agent limit");
                    }
                    wait 2;   // back off at the cap
                }
            }
            if (level.bwbb_zasked <= 5 || (level.bwbb_zasked % 25) < 1 || level.bwbb_zrep != level.bwbb_zrep_last)
            {
                level.bwbb_zrep_last = level.bwbb_zrep;
                bwbb_say("zombie fill ask " + level.bwbb_zasked + " kind " + level.bwbb_zlast + ": Forge says " + level.bwbb_zrep + " (alive " + level.bwbb_zal + ")");
            }
        }
        level.bwbb_zk = level.bwbb_zks[level.bwbb_zki];
        setdvar("scr_gb_spawn_info", "");
        level.bwbb_zf_ask_t = gettime();
        setdvar("scr_gb_spawn", level.bwbb_zk);
        level.bwbb_zlast = level.bwbb_zk;
        level.bwbb_zasked = level.bwbb_zasked + 1;
    }
}

// ---------------------------------------------------------------- test spawner (11-29, for in-game tests without menus)
// Switch file values.spawn = N (or dvar bw_bb_spawn N, which wins): once the first round runs, asks Forge Tools for
// computers until N are in the match, the same way zm_blackwing_selftest.gsc bwst_computers() does (scr_gb_spawn
// "<kind> friendly", 1.6 s apart; per-map kind list, next kind on a Forge failure, see below). Needs Forge Tools loaded (its
// scr_gb_spawn_beat dvar). Runs once per match. Debug: bw_bb_spawn_gsc.
bwbb_spawner()
{
    level endon(#"game_ended");
    level.bwbb_sp_want = level.bwbb_z;
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "spawn");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) != "")
        {
            level.bwbb_sp_want = int("" + level.bwbb_v);
        }
    }
    level.bwbb_v = getdvar("bw_bb_spawn");
    if (isdefined(level.bwbb_v) && level.bwbb_v != "")
    {
        level.bwbb_sp_want = int(level.bwbb_v);
    }

    if (level.bwbb_sp_want > 250)
    {
        level.bwbb_sp_want = 250;
    }
    setdvar("bw_bb_spawn_gsc", "waiting for round 1 (want " + level.bwbb_sp_want + ")");
    // the first round has started and the host is up
    for (;;)
    {
        wait 1;
        if (isdefined(level.round_number) && level.round_number >= 1 && isdefined(level.players) && level.players.size >= 1 && isdefined(level.players[level.bwbb_z]) && isalive(level.players[level.bwbb_z]))
        {
            break;
        }
    }
    wait 3;
    // 11-29: the lobby TEAM SIZE (dvar bw_team_size, set by zm_blackwing_realbots.gsc from the count file and by the
    // lobby +/- buttons) is the total when it is set; else the switch-file spawn
    if (getdvarint("bw_team_size", level.bwbb_z) >= 1)
    {
        level.bwbb_sp_want = getdvarint("bw_team_size", level.bwbb_z);
        if (level.bwbb_sp_want > 250)
        {
            level.bwbb_sp_want = 250;
        }
        bwbb_say("Bot brain spawn: team size " + level.bwbb_sp_want + " (bw_team_size)");
    }
    level.bwbb_sp_busy = gettime();
    // 11-29 owner: "why are the computer bots zombies and not players?" values.kind = player tries REAL player bots
    // (OFF by default; the zombie-friendly computers below stay the fallback)
    level.bwbb_kind = "";
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "kind");
        if (isdefined(level.bwbb_v))
        {
            level.bwbb_kind = "" + level.bwbb_v;
        }
    }
    if (getdvar("bw_bb_kind") != "")
    {
        level.bwbb_kind = getdvar("bw_bb_kind");
    }
    if ((level.bwbb_kind == "player" || level.bwbb_kind == "player_tc") && getdvar("bw_bb_player_risky") != "1" && !("" + nengine_store_get("blackwing_botbrain_cfg", "player_risky") == "1"))
    {
        // DEAD END 11-29: bots_spawn AND addtestclient both crash BO7 Zombies (0xC0000094 integer divide by zero at
        // cod25-cod.exe 0x14A60FD33, squad match with 32 slots). Locked unless player_risky is 1.
        bwbb_say("Bot brain: kind " + level.bwbb_kind + " is LOCKED (real player bots crash BO7 Zombies: 0xC0000094, 11-29) - set player_risky 1 to try anyway. Using zombie computers.");
        level.bwbb_kind = "zombie";
    }
    // 11-29 PLAYER BOTS RESEARCH: kind = player_lobby calls NO add function. It only waits for bots that are already in
    // the match (Kronos players\progression.cfg "test_bots N" = "zombies bots added to your lobby (0-3)") and gives
    // them kit / hero / follow through bwbb_pwatch. No bot after 60 s = falls back to zombie computers.
    if (level.bwbb_kind == "player_lobby")
    {
        bwbb_plobby();
        // 11-29 owner: "max computers 71" - spawn N is the TOTAL: real lobby bots count first, zombie computers fill
        // the rest (zm_blackwing_computers.gsc card slots 1..250; owner 11-29: 71 -> 100 -> 250)
        level.bwbb_sp_total = level.bwbb_sp_want;
        level.bwbb_sp_want = level.bwbb_sp_total - level.bwbb_pb_n;
        if (level.bwbb_sp_want > 250)
        {
            level.bwbb_sp_want = 250;
        }
        bwbb_say("Bot brain: " + level.bwbb_pb_n + " real player bot(s) + " + level.bwbb_sp_want + " zombie computer(s) = " + (level.bwbb_pb_n + level.bwbb_sp_want) + " of " + level.bwbb_sp_total + " wanted.");
        if (level.bwbb_sp_want < 1)
        {
            return;
        }
    }
    if (level.bwbb_kind == "player" || level.bwbb_kind == "player_tc")
    {
        bwbb_say("Bot brain: WARNING kind " + level.bwbb_kind + " with player_risky 1 - this crashed BO7 Zombies every time on 11-29.");
        bwbb_pspawn();
        if (level.bwbb_pb_n >= 1)
        {
            return;
        }
        bwbb_say("Bot brain: no player bot joined - falling back to zombie-friendly computers.");
    }
    // 11-29 owner: "24 players is the team max" + ZOMBIE TEAMMATES option: zombie computers are ONLY the menu option
    // (OFF / 4 / 8 / 16 / 24 / 48, on top of the real bots); spawn N / bw_team_size stay for the real bots
    level.bwbb_sp_want = bwbb_zwant();
    bwbb_say("Bot brain: zombie teammates " + level.bwbb_sp_want + " (ZOMBIE TEAMMATES option; real bots are managed separately)");
    // Forge Tools answers scr_gb_spawn only when it runs (up to 60 s for its beat)
    for (level.bwbb_sp_t = level.bwbb_z; level.bwbb_sp_t < 60; level.bwbb_sp_t++)
    {
        level.bwbb_sp_fb = getdvar("scr_gb_spawn_beat");
        if (isdefined(level.bwbb_sp_fb) && level.bwbb_sp_fb != "")
        {
            break;
        }
        wait 1;
    }
    if (!isdefined(level.bwbb_sp_fb) || level.bwbb_sp_fb == "")
    {
        setdvar("bw_bb_spawn_gsc", "no Forge Tools beat (scr_gb_spawn_beat) - cannot spawn computers");
        bwbb_say("Bot brain spawn: Forge Tools is not running, no computers spawned.");
        return;
    }
    // 11-29 (17:15 test: "oscar" = sat_spawner_zombie_galileo_zm is not loaded on Ashes / zm_sat_firefly): a list of
    // candidate kinds, tried in order; Forge answers in scr_gb_spawn_info ("spawned <type>" / "failed <type> - not
    // loaded on this map"), a failure moves on to the next kind, the first one that spawns is kept for the rest.
    // Order: dvar bw_computer_kind, switch-file values.kinds ("a,b,c"), the base zombie every ZM map loads, the map's
    // own base zombie (sat_spawner_zombie_base_zm_<map>), armored light / heavy, then Forge's oscar.
    level.bwbb_sp_k = [];
    level.bwbb_v = getdvar("bw_computer_kind");
    if (isdefined(level.bwbb_v) && level.bwbb_v != "")
    {
        level.bwbb_sp_k[level.bwbb_sp_k.size] = level.bwbb_v;
    }
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "kinds");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) != "")
        {
            level.bwbb_sp_t2 = strtok("" + level.bwbb_v, ",");
            for (level.bwbb_sp_j = level.bwbb_z; level.bwbb_sp_j < level.bwbb_sp_t2.size; level.bwbb_sp_j++)
            {
                level.bwbb_sp_k[level.bwbb_sp_k.size] = level.bwbb_sp_t2[level.bwbb_sp_j];
            }
        }
    }
    level.bwbb_sp_k[level.bwbb_sp_k.size] = "sat_spawner_zombie_base_zm";
    level.bwbb_sp_map = "";
    if (isdefined(level.script))
    {
        level.bwbb_sp_map = "" + level.script;
    }
    if (issubstr(level.bwbb_sp_map, "zm_sat_"))
    {
        level.bwbb_sp_short = getsubstr(level.bwbb_sp_map, 7, level.bwbb_sp_map.size);
        if (level.bwbb_sp_short == "ztron4")
        {
            level.bwbb_sp_short = "ztron";   // Forge: sat_spawner_zombie_base_zm_ztron (map zm_sat_ztron4)
        }
        level.bwbb_sp_k[level.bwbb_sp_k.size] = "sat_spawner_zombie_base_zm_" + level.bwbb_sp_short;
    }
    level.bwbb_sp_k[level.bwbb_sp_k.size] = "sat_spawner_zombie_base_armored_light_zm";
    level.bwbb_sp_k[level.bwbb_sp_k.size] = "sat_spawner_zombie_base_armored_heavy_zm";
    level.bwbb_sp_k[level.bwbb_sp_k.size] = "oscar";
    level.bwbb_sp_ki = level.bwbb_z;
    level.bwbb_sp_kind = level.bwbb_sp_k[level.bwbb_z];
    level.bwbb_sp_tried = "";
    level.bwbb_sp_asked = level.bwbb_z;
    level.bwbb_sp_fail = level.bwbb_z;
    bwbb_say("Bot brain spawn: map " + level.bwbb_sp_map + ", " + level.bwbb_sp_k.size + " kinds to try, first " + level.bwbb_sp_kind + ".");
    for (level.bwbb_sp_i = level.bwbb_z; level.bwbb_sp_i < level.bwbb_sp_want + level.bwbb_sp_k.size + 4; level.bwbb_sp_i++)
    {
        level.bwbb_sp_have = level.bwbb_z;
        if (isdefined(level.bwc_list))
        {
            level.bwbb_sp_have = level.bwc_list.size;
        }
        if (level.bwbb_sp_have >= level.bwbb_sp_want || level.bwbb_sp_ki >= level.bwbb_sp_k.size)
        {
            break;
        }
        level.bwbb_sp_kind = level.bwbb_sp_k[level.bwbb_sp_ki];
        // 11-29 crash fix: never ask while the last computer is still being turned / registered / dressed
        for (level.bwbb_sp_w = level.bwbb_z; level.bwbb_sp_w < 20; level.bwbb_sp_w++)
        {
            if ((!isdefined(level.bwbl_busy) || gettime() >= level.bwbl_busy) && (!isdefined(level.bwbb_sp_last) || gettime() - level.bwbb_sp_last >= 4000))
            {
                break;
            }
            wait 0.5;
        }
        level.bwbb_sp_last = gettime();
        level.bwbb_step = "about to ask Forge for a computer (kind " + level.bwbb_sp_kind + ", have " + level.bwbb_sp_have + ")";
        setdvar("bw_bb_spawn_gsc", level.bwbb_step);
        setdvar("scr_gb_spawn_info", "");
        level.bwbb_sp_ask_t = gettime();
        setdvar("scr_gb_spawn", level.bwbb_sp_kind + " friendly");
        level.bwbb_sp_asked = level.bwbb_sp_asked + 1;
        wait 2.5;
        level.bwbb_sp_info = getdvar("scr_gb_spawn_info");
        if (!isdefined(level.bwbb_sp_info))
        {
            level.bwbb_sp_info = "";
        }
        if (issubstr(level.bwbb_sp_info, "failed") || issubstr(level.bwbb_sp_info, "not loaded"))
        {
            // this kind is not on this map: next candidate
            level.bwbb_sp_fail = level.bwbb_sp_fail + 1;
            level.bwbb_sp_tried = level.bwbb_sp_tried + level.bwbb_sp_kind + " (" + level.bwbb_sp_info + "); ";
            bwbb_say("Bot brain spawn: kind " + level.bwbb_sp_kind + " failed (" + level.bwbb_sp_info + "), trying the next one.");
            level.bwbb_sp_ki = level.bwbb_sp_ki + 1;
        }
        else if (!isdefined(level.bwbb_sp_good))
        {
            level.bwbb_sp_good = level.bwbb_sp_kind;
            bwbb_say("Bot brain spawn: kind " + level.bwbb_sp_kind + " works on " + level.bwbb_sp_map + " (" + level.bwbb_sp_info + ").");
        }
        setdvar("bw_bb_spawn_gsc", "asked " + level.bwbb_sp_asked + " (kind " + level.bwbb_sp_kind + "), have " + level.bwbb_sp_have + " of " + level.bwbb_sp_want + ", forge " + level.bwbb_sp_info);
    }
    wait 3;
    level.bwbb_sp_have = level.bwbb_z;
    if (isdefined(level.bwc_list))
    {
        level.bwbb_sp_have = level.bwc_list.size;
    }
    if (level.bwbb_sp_fail >= 1)
    {
        bwbb_say("Bot brain spawn: kinds that failed on " + level.bwbb_sp_map + ": " + level.bwbb_sp_tried);
    }
    setdvar("bw_bb_spawn_gsc", "done: " + level.bwbb_sp_have + " of " + level.bwbb_sp_want + " computers after " + level.bwbb_sp_asked + " asks (kind " + level.bwbb_sp_kind + ", map " + level.bwbb_sp_map + ", failed kinds " + level.bwbb_sp_fail + ", forge " + getdvar("scr_gb_spawn_info") + ")");
    bwbb_say("Bot brain spawn: " + level.bwbb_sp_have + " of " + level.bwbb_sp_want + " computers in the match (" + level.bwbb_sp_kind + ").");
    level.bwbb_sp_busy = undefined;
    // keep the zombie teammates at the option's number: died -> replaced, option raised -> more, lowered -> dismissed
    level.bwbb_sp_kind = level.bwbb_sp_k[level.bwbb_z];
    if (isdefined(level.bwbb_sp_good))
    {
        level.bwbb_sp_kind = level.bwbb_sp_good;
    }
    level.bwbb_sp_lastw = level.bwbb_sp_want;
    for (;;)
    {
        wait 5;
        level.bwbb_sp_want = bwbb_zwant();
        if (level.bwbb_sp_want != level.bwbb_sp_lastw)
        {
            level.bwbb_sp_lastw = level.bwbb_sp_want;
            bwbb_say("Bot brain: ZOMBIE TEAMMATES now " + level.bwbb_sp_want);
        }
        level.bwbb_sp_have = level.bwbb_z;
        if (isdefined(level.bwc_list))
        {
            level.bwbb_sp_have = level.bwc_list.size;
        }
        // the option owns only the computers this spawner made (.bwbb_mine): count + dismiss those, once each
        level.bwbb_sp_mine = level.bwbb_z;
        if (isdefined(level.bwc_list))
        {
            for (level.bwbb_sp_j = level.bwbb_z; level.bwbb_sp_j < level.bwc_list.size; level.bwbb_sp_j++)
            {
                if (isdefined(level.bwc_list[level.bwbb_sp_j]) && isalive(level.bwc_list[level.bwbb_sp_j]) && isdefined(level.bwc_list[level.bwbb_sp_j].bwbb_mine))
                {
                    level.bwbb_sp_mine = level.bwbb_sp_mine + 1;
                }
            }
        }
        level.bwbb_sp_have = level.bwbb_sp_mine;
        if (level.bwbb_sp_have > level.bwbb_sp_want && isdefined(level.bwc_list))
        {
            // dismiss our highest card slot that was not dismissed yet
            level.bwbb_sp_hi = undefined;
            for (level.bwbb_sp_j = level.bwbb_z; level.bwbb_sp_j < level.bwc_list.size; level.bwbb_sp_j++)
            {
                level.bwbb_sp_c = level.bwc_list[level.bwbb_sp_j];
                if (isdefined(level.bwbb_sp_c) && isalive(level.bwbb_sp_c) && isdefined(level.bwbb_sp_c.bwbb_mine) && !isdefined(level.bwbb_sp_c.bwbb_dismissed) && isdefined(level.bwbb_sp_c.bwc_slot) && (!isdefined(level.bwbb_sp_hi) || level.bwbb_sp_c.bwc_slot > level.bwbb_sp_hi.bwc_slot))
                {
                    level.bwbb_sp_hi = level.bwbb_sp_c;
                }
            }
            if (isdefined(level.bwbb_sp_hi))
            {
                level.bwbb_sp_hi.bwbb_dismissed = 1;
                bwbb_say("Bot brain: dismissing zombie computer " + level.bwbb_sp_hi.bwc_slot + " (option " + level.bwbb_sp_want + ", had " + level.bwbb_sp_have + ")");
                level.bwbb_sp_hi kill();
            }
            continue;
        }
        if (level.bwbb_sp_have >= level.bwbb_sp_want || (isdefined(level.bwbl_busy) && gettime() < level.bwbl_busy))
        {
            continue;
        }
        level.bwbb_step = "about to ask Forge for a replacement computer (kind " + level.bwbb_sp_kind + ", have " + level.bwbb_sp_have + " of " + level.bwbb_sp_want + ")";
        setdvar("bw_bb_spawn_gsc", level.bwbb_step);
        bwbb_say("Bot brain spawn: " + level.bwbb_sp_have + " of " + level.bwbb_sp_want + " computers left, asking for one more.");
        setdvar("scr_gb_spawn_info", "");
        level.bwbb_sp_ask_t = gettime();
        setdvar("scr_gb_spawn", level.bwbb_sp_kind + " friendly");
        level.bwbb_sp_asked = level.bwbb_sp_asked + 1;
        wait 2.5;
        level.bwbb_sp_info = getdvar("scr_gb_spawn_info");
        if (isdefined(level.bwbb_sp_info) && (issubstr(level.bwbb_sp_info, "failed") || issubstr(level.bwbb_sp_info, "not loaded")) && !isdefined(level.bwbb_sp_good))
        {
            level.bwbb_sp_ki = level.bwbb_sp_ki + 1;
            if (level.bwbb_sp_ki >= level.bwbb_sp_k.size)
            {
                level.bwbb_sp_ki = level.bwbb_z;
            }
            bwbb_say("Bot brain spawn: kind " + level.bwbb_sp_kind + " failed, next " + level.bwbb_sp_k[level.bwbb_sp_ki]);
            level.bwbb_sp_kind = level.bwbb_sp_k[level.bwbb_sp_ki];
        }
        else if (!isdefined(level.bwbb_sp_good))
        {
            level.bwbb_sp_good = level.bwbb_sp_kind;
        }
    }
}

// zombie teammates wanted: console dvar bw_bb_spawn (tests) > menu option bw_zomb_team (ZOMBIE TEAMMATES) > switch
// value zomb_team > 0 (OFF: the default - real bots only)
bwbb_zwant()
{
    level.bwbb_zw = level.bwbb_z;
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "zomb_team");
        if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) != "")
        {
            level.bwbb_zw = int("" + level.bwbb_v);
        }
    }
    if (getdvar("bw_zomb_team") != "")
    {
        level.bwbb_zw = getdvarint("bw_zomb_team", level.bwbb_z);
    }
    if (getdvar("bw_bb_spawn") != "")
    {
        level.bwbb_zw = getdvarint("bw_bb_spawn", level.bwbb_z);
    }
    if (level.bwbb_zw > 250)
    {
        level.bwbb_zw = 250;
    }
    if (level.bwbb_zw < 1)
    {
        level.bwbb_zw = level.bwbb_z;
    }
    return level.bwbb_zw;
}

// ---------------------------------------------------------------- REAL PLAYER BOTS (kind = player, experimental)
// What BO7 has (11-29 research, BO7 GSC dump E:\zm_bo7_voices\gsc_dec + our logs):
//   - level.bot_funcs["bots_spawn"] is the MP bot spawner (Forge Tools uses it in MP). The bot scripts that fill
//     level.bot_funcs are NOT in the Zombies script set; the 11-28 test found it missing in a ZM match.
//   - addtestclient() is a linked builtin (zm_blackwing_computers.gsc links with it) but on 11-28 it CLOSED BO7
//     Zombies; party_maxplayers stayed 1 in the match. So it only runs with values.player_risky = 1.
//   - zm.gsc already treats bots (isbot) specially on spawn: it calls a level.bot_funcs entry for them, which is
//     undefined in ZM - a likely reason a bot client breaks the match.
// This tries, with a STEP line before every call: (1) bots_spawn if it exists, (2) addtestclient only when risky
// is allowed. A player bot that does join gets: the host's weapon + max ammo, the hero's real operator skin (the same
// operator call zm_blackwing_heroes.gsc uses for the host), follow by setorigin, and walk/aim/shoot goals for the
// isolated zm_bwb_botmove bundle (botsetscriptgoal / botlookatpoint / botpressbutton - unproven, own bundle).
bwbb_pstep(t)
{
    level.bwbb_pst = t;
    level.bwbb_step = level.bwbb_pst;
    setdvar("bw_bb_spawn_gsc", level.bwbb_pst);
    bwbb_say("STEP player bots: " + level.bwbb_pst);
}

bwbb_pspawn()
{
    level.bwbb_pb_n = level.bwbb_z;
    level.bwbb_pb_risky = level.bwbb_z;
    level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "player_risky");
    if (isdefined(level.bwbb_v) && ("" + level.bwbb_v) == "1")
    {
        level.bwbb_pb_risky = 1;
    }
    level.bwbb_pb_host = level.players[level.bwbb_z];
    level.bwbb_pb_team = "allies";
    if (isdefined(level.bwbb_pb_host.team))
    {
        level.bwbb_pb_team = level.bwbb_pb_host.team;
    }
    level.bwbb_pb_has = isdefined(level.bot_funcs) && isdefined(level.bot_funcs["bots_spawn"]);
    level.bwbb_pb_keys = level.bwbb_z;
    if (isdefined(level.bot_funcs))
    {
        level.bwbb_pb_keys = getarraykeys(level.bot_funcs).size;
    }
    level.bwbb_pb_sf = utility::issharedfuncdefined(#"bots", #"botsetstance");
    // 11-29 squad test (Astra Malorum, 32 slots): bots_spawn with a free slot crashed the engine (0xC0000094 integer
    // divide by zero in cod25-cod.exe, ~1 s after the call). kind = player_tc skips it and tries addtestclient only.
    if (level.bwbb_kind == "player_tc")
    {
        if (level.bwbb_pb_has)
        {
            bwbb_pstep("kind player_tc: bots_spawn exists but is SKIPPED (it crashed the engine with a free slot on 11-29)");
        }
        level.bwbb_pb_has = level.bwbb_z;
    }
    else if (level.bwbb_pb_has)
    {
        bwbb_pstep("kind player: WARNING bots_spawn crashed the engine on 11-29 (squad lobby, 32 slots) - use kind player_tc to skip it");
    }
    level.bwbb_pb_mc = "undefined";
    if (isdefined(level.maxclients))
    {
        level.bwbb_pb_mc = "" + level.maxclients;
    }
    bwbb_pstep("probe: players=" + level.players.size + " level.maxclients=" + level.bwbb_pb_mc + " sv_maxclients=" + getdvar("sv_maxclients") + " com_maxclients=" + getdvar("com_maxclients") + " party_maxplayers=" + getdvarint(@"party_maxplayers", 1) + " bot_funcs=" + isdefined(level.bot_funcs) + " keys=" + level.bwbb_pb_keys + " bots_spawn=" + level.bwbb_pb_has + " shared bots.botsetstance=" + level.bwbb_pb_sf + " risky=" + level.bwbb_pb_risky + " team=" + level.bwbb_pb_team);
    // 11-29 PLAYER BOTS RESEARCH: engine dvars set BEFORE the client add (values.prep / dvar bw_bb_prep)
    bwbb_pprep();
    level thread bwbb_pwatch();
    level.bwbb_pb_need = level.players.size + level.bwbb_sp_want;
    if (getdvarint(@"party_maxplayers", 1) < level.bwbb_pb_need)
    {
        bwbb_pstep("about to set party_maxplayers " + level.bwbb_pb_need);
        setdvar(@"party_maxplayers", level.bwbb_pb_need);
        bwbb_pstep("party_maxplayers now " + getdvarint(@"party_maxplayers", 1));
    }
    for (level.bwbb_pb_i = level.bwbb_z; level.bwbb_pb_i < level.bwbb_sp_want; level.bwbb_pb_i++)
    {
        level.bwbb_pb_before = level.players.size;
        level.bwbb_pb_tried = level.bwbb_z;
        if (level.bwbb_pb_has)
        {
            bwbb_pstep("about to call level.bot_funcs[bots_spawn](1, " + level.bwbb_pb_team + ") for bot " + (level.bwbb_pb_i + 1));
            level thread [[ level.bot_funcs["bots_spawn"] ]](1, level.bwbb_pb_team, &bwbb_pjoined);
            level.bwbb_pb_tried = 1;
            for (level.bwbb_pb_w = level.bwbb_z; level.bwbb_pb_w < 10 && level.players.size <= level.bwbb_pb_before; level.bwbb_pb_w++)
            {
                wait 1;
            }
            bwbb_pstep("bots_spawn result for bot " + (level.bwbb_pb_i + 1) + ": players " + level.bwbb_pb_before + " -> " + level.players.size + (level.players.size <= level.bwbb_pb_before ? " (no bot joined - most likely no free player slot)" : ""));
        }
        if (level.players.size > level.bwbb_pb_before)
        {
            bwbb_pstep("bot " + (level.bwbb_pb_i + 1) + " joined through bots_spawn");
        }
        else if (!level.bwbb_pb_risky)
        {
            bwbb_pstep("addtestclient SKIPPED for bot " + (level.bwbb_pb_i + 1) + " (values.player_risky is 0)");
            if (level.bwbb_pb_tried)
            {
                return;
            }
        }
        else
        {
            bwbb_pstep("about to call addtestclient() for bot " + (level.bwbb_pb_i + 1) + " (closed BO7 Zombies on 11-28)");
            level.bwbb_pb_tc = addtestclient();
            bwbb_pstep("addtestclient RAN for bot " + (level.bwbb_pb_i + 1) + ", returned a client: " + isdefined(level.bwbb_pb_tc));
            if (isdefined(level.bwbb_pb_tc))
            {
                level.bwbb_pb_tc.bw_pbot = 1;
            }
        }
        if (!level.bwbb_pb_has && !level.bwbb_pb_risky)
        {
            bwbb_pstep("no bot spawner in this Zombies match (bot_funcs bots_spawn missing) and addtestclient is off (values.player_risky 0)");
            return;
        }
        for (level.bwbb_pb_w = level.bwbb_z; level.bwbb_pb_w < 15 && level.players.size <= level.bwbb_pb_before; level.bwbb_pb_w++)
        {
            wait 1;
        }
        bwbb_pstep("after bot " + (level.bwbb_pb_i + 1) + ": players " + level.bwbb_pb_before + " -> " + level.players.size);
        wait 2;
    }
}

// callback from bots_spawn (self = the bot)
bwbb_pjoined()
{
    if (isdefined(self))
    {
        self.bw_pbot = 1;
    }
}

// ---------------------------------------------------------------- PLAYER BOTS RESEARCH (main pc helper, 11-29 ~18:40)
// The 0xC0000094 crash is a native integer divide (or modulo) by zero when a bot client is added in Zombies. Each prep
// sets engine dvars (names from the Kronos dvar table in XINPUT9_1_0.dll) that may pick a path without that divisor.
// values.prep (switch file) or dvar bw_bb_prep (wins): comma list of
//   names  bot name pick: Kronos's table says bot names come from mp/namesTable.csv (likely not loaded in ZM -> random % 0)
//   noai   bot_disableallai / attack / movement / notarget = 1 (dev.gsc sets bot_disableallai before its bots_spawn)
//   slice  bot (mind) time slicing + multithread think = 0 (per-bot time budget = budget / count)
//   diff   bot_DifficultyDefault regular, bot_LoadGametypeSettings 0, ally / enemy bot caps, bot_spawncontrolledbydvar 0
//   squad  party_forceUseSquads 0, party_maxSquadSize 4, party_teamCount 1, party_gamesize 4, lobby_maxPrivateMatchBots 3
//   all    every one above
// One STEP line lists every value read back after the set ("?" = that dvar does not exist in this match).
bwbb_pprep()
{
    level.bwbb_pp = "";
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "prep");
        if (isdefined(level.bwbb_v))
        {
            level.bwbb_pp = "" + level.bwbb_v;
        }
    }
    if (getdvar("bw_bb_prep") != "")
    {
        level.bwbb_pp = getdvar("bw_bb_prep");
    }
    if (level.bwbb_pp == "" || level.bwbb_pp == "none")
    {
        bwbb_pstep("prep: none (values.prep / bw_bb_prep empty)");
        return;
    }
    level.bwbb_pp_l = strtok(level.bwbb_pp, ",");
    for (level.bwbb_pp_i = level.bwbb_z; level.bwbb_pp_i < level.bwbb_pp_l.size; level.bwbb_pp_i++)
    {
        level.bwbb_pp_n = level.bwbb_pp_l[level.bwbb_pp_i];
        level.bwbb_pp_all = level.bwbb_pp_n == "all";
        level.bwbb_pp_log = "";
        if (level.bwbb_pp_all || level.bwbb_pp_n == "names")
        {
            bwbb_pdv(@"bot_use_vanilla_name", 1, "bot_use_vanilla_name");
            bwbb_pdv(@"bot_UseOnlineNames", level.bwbb_z, "bot_UseOnlineNames");
            bwbb_pdv(@"bot_replacenamefromdw", level.bwbb_z, "bot_replacenamefromdw");
            bwbb_pdv(@"bot_usestudionameconvention", level.bwbb_z, "bot_usestudionameconvention");
            bwbb_pdv(@"cl_anonymization_useSimpleNames", 1, "cl_anonymization_useSimpleNames");
        }
        if (level.bwbb_pp_all || level.bwbb_pp_n == "noai")
        {
            bwbb_pdv(@"bot_disableallai", 1, "bot_disableallai");
            bwbb_pdv(@"bot_disableattack", 1, "bot_disableattack");
            bwbb_pdv(@"bot_disablemovement", 1, "bot_disablemovement");
            bwbb_pdv(@"bot_notarget", 1, "bot_notarget");
        }
        if (level.bwbb_pp_all || level.bwbb_pp_n == "slice")
        {
            bwbb_pdv(@"bot_TimeSlicing_Enable", level.bwbb_z, "bot_TimeSlicing_Enable");
            bwbb_pdv(@"bot_MindTimeSlicing_Enable", level.bwbb_z, "bot_MindTimeSlicing_Enable");
            bwbb_pdv(@"bot_MindTimeSlicing_DynamicTimeBudget_Enable", level.bwbb_z, "bot_MindTimeSlicing_DynamicTimeBudget_Enable");
            bwbb_pdv(@"bot_multithread_enable", level.bwbb_z, "bot_multithread_enable");
            bwbb_pdv(@"bot_multithreadthink_enable", level.bwbb_z, "bot_multithreadthink_enable");
        }
        if (level.bwbb_pp_all || level.bwbb_pp_n == "diff")
        {
            bwbb_pdv(@"bot_DifficultyDefault", "regular", "bot_DifficultyDefault");
            bwbb_pdv(@"bot_LoadGametypeSettings", level.bwbb_z, "bot_LoadGametypeSettings");
            bwbb_pdv(@"bot_maxnumallybots", 3, "bot_maxnumallybots");
            bwbb_pdv(@"bot_maxnumenemybots", level.bwbb_z, "bot_maxnumenemybots");
            bwbb_pdv(@"bot_spawncontrolledbydvar", level.bwbb_z, "bot_spawncontrolledbydvar");
            bwbb_pdv(@"bot_BotsExist", 1, "bot_BotsExist");
        }
        if (level.bwbb_pp_all || level.bwbb_pp_n == "squad")
        {
            bwbb_pdv(@"party_forceUseSquads", level.bwbb_z, "party_forceUseSquads");
            bwbb_pdv(@"party_maxSquadSize", 4, "party_maxSquadSize");
            bwbb_pdv(@"party_teamCount", 1, "party_teamCount");
            bwbb_pdv(@"party_gamesize", 4, "party_gamesize");
            bwbb_pdv(@"party_maxPrivatePartyPlayers", 4, "party_maxPrivatePartyPlayers");
            bwbb_pdv(@"lobby_maxPrivateMatchBots", 3, "lobby_maxPrivateMatchBots");
        }
        if (level.bwbb_pp_log == "")
        {
            level.bwbb_pp_log = " unknown prep name (names|noai|slice|diff|squad|all)";
        }
        bwbb_pstep("prep " + level.bwbb_pp_n + ":" + level.bwbb_pp_log);
    }
    wait 1;
}

// set one engine dvar, read it back into the prep STEP line
bwbb_pdv(h, v, label)
{
    level.bwbb_pd_h = h;
    level.bwbb_pd_v = v;
    level.bwbb_pd_l = label;
    setdvar(level.bwbb_pd_h, level.bwbb_pd_v);
    level.bwbb_pp_log = level.bwbb_pp_log + " " + level.bwbb_pd_l + "=" + getdvar(level.bwbb_pd_h, "?");
}

// kind = player_lobby: bots that came in with the lobby (Kronos test_bots); no add call from here
bwbb_plobby()
{
    level.bwbb_pb_n = level.bwbb_z;
    level.bwbb_pb_mc = "undefined";
    if (isdefined(level.maxclients))
    {
        level.bwbb_pb_mc = "" + level.maxclients;
    }
    bwbb_pprep();
    level thread bwbb_pwatch();
    for (level.bwbb_pl_t = level.bwbb_z; level.bwbb_pl_t < 60; level.bwbb_pl_t++)
    {
        if (level.bwbb_pl_t % 10 == level.bwbb_z)
        {
            level.bwbb_pl_b = level.bwbb_z;
            for (level.bwbb_pl_i = level.bwbb_z; level.bwbb_pl_i < level.players.size; level.bwbb_pl_i++)
            {
                if (isdefined(level.players[level.bwbb_pl_i]) && isbot(level.players[level.bwbb_pl_i]))
                {
                    level.bwbb_pl_b = level.bwbb_pl_b + 1;
                }
            }
            bwbb_pstep("lobby probe: players=" + level.players.size + " isbot=" + level.bwbb_pl_b + " set up=" + level.bwbb_pb_n + " level.maxclients=" + level.bwbb_pb_mc + " party_maxplayers=" + getdvarint(@"party_maxplayers", 1) + " zm_test_bots=" + getdvar(@"zm_test_bots", "?"));
        }
        if (level.bwbb_pb_n >= 1)
        {
            break;
        }
        wait 1;
    }
    bwbb_pstep("lobby result: " + level.bwbb_pb_n + " lobby bot(s) set up");
}

// every second: any player bot (isbot / ours) not set up yet gets its kit + hero + follow
bwbb_pwatch()
{
    level endon(#"game_ended");
    if (isdefined(level.bwbb_pwatch_on))
    {
        return;   // one watcher (main starts it; the lobby / player paths may call it again)
    }
    level.bwbb_pwatch_on = 1;
    for (;;)
    {
        wait 1;
        for (level.bwbb_pw_i = 1; level.bwbb_pw_i < level.players.size; level.bwbb_pw_i++)
        {
            level.bwbb_pw = level.players[level.bwbb_pw_i];
            if (!isdefined(level.bwbb_pw) || isdefined(level.bwbb_pw.bw_pbot_done))
            {
                continue;
            }
            if (!isdefined(level.bwbb_pw.bw_pbot) && !isbot(level.bwbb_pw))
            {
                continue;
            }
            if (!isalive(level.bwbb_pw))
            {
                continue;
            }
            level.bwbb_pw.bw_pbot = 1;
            level.bwbb_pw.bw_pbot_done = 1;
            level.bwbb_pb_n = level.bwbb_pb_n + 1;
            level.bwbb_pw.bw_pbot_slot = level.bwbb_pb_n;
            level.bwbb_pw thread bwbb_psetup();
        }
    }
}

// self = a player bot that is alive: weapon, hero skin, follow loop
bwbb_psetup()
{
    self endon(#"disconnect");
    wait 1;
    level.bwbb_ps_host = level.players[level.bwbb_z];
    bwbb_pstep("bot " + self.bw_pbot_slot + " joined: ent " + self getentitynumber() + " isbot=" + isbot(self) + " team=" + self.team);
    // kit: the host's current weapon + max ammo
    self.bw_pb_w = level.bwbb_ps_host getcurrentweapon();
    if (isdefined(self.bw_pb_w))
    {
        bwbb_pstep("about to giveweapon (host weapon) to bot " + self.bw_pbot_slot);
        self giveweapon(self.bw_pb_w);
        self switchtoweaponimmediate(self.bw_pb_w);
        self givemaxammo(self.bw_pb_w);
        bwbb_pstep("bot " + self.bw_pbot_slot + " has the host weapon");
    }
    self bwbb_pbot_kit("join");
    // hero: its pick (bw_comp_pick_N / hp_N), else a random hero with a skin
    self.bw_pb_hero = getdvarint("bw_comp_pick_" + self.bw_pbot_slot, level.bwbb_z);
    if (self.bw_pb_hero < 1)
    {
        self.bw_pb_hero = bwbb_i("hp_" + self.bw_pbot_slot, level.bwbb_z);
    }
    if (self.bw_pb_hero < 1)
    {
        self.bw_pb_pool = strtok(bwbb_s("looks_rand", ""), ",");
        if (self.bw_pb_pool.size >= 1)
        {
            self.bw_pb_hero = int(self.bw_pb_pool[randomint(self.bw_pb_pool.size)]);
        }
    }
    self.bw_pb_f = strtok(bwbb_s("hb_" + self.bw_pb_hero, ""), "|");
    self.bw_pb_name = "HERO " + self.bw_pb_hero;
    self.bw_pb_skin = "";
    if (self.bw_pb_f.size >= 1)
    {
        self.bw_pb_name = self.bw_pb_f[level.bwbb_z];
    }
    if (self.bw_pb_f.size >= 4 && self.bw_pb_f[3] != "-")
    {
        self.bw_pb_skin = self.bw_pb_f[3];
    }
    self.bw_pb_ok = undefined;
    if (self.bw_pb_skin != "" && isdefined(self.operatorcustomization))
    {
        bwbb_pstep("about to set operator skin " + self.bw_pb_skin + " on bot " + self.bw_pbot_slot);
        self thread bwbb_pskin();
        wait 0.75;
    }
    if (isdefined(self.bw_pb_ok))
    {
        bwbb_say("bot " + self.bw_pbot_slot + ": hero " + self.bw_pb_hero + " " + self.bw_pb_name + " skin " + self.bw_pb_skin + " applied");
    }
    else
    {
        bwbb_say("bot " + self.bw_pbot_slot + ": hero " + self.bw_pb_hero + " " + self.bw_pb_name + " skin " + self.bw_pb_skin + " fallback (stock operator)");
    }
    self.bw_pb_sqtxt = "?";
    if (isdefined(self.bwbb_sq))
    {
        self.bw_pb_sqtxt = "" + self.bwbb_sq;
    }
    level.bwbb_rbset = "real bot P" + self.bw_pbot_slot + " set up: kit, hero " + self.bw_pb_name + ", perks, follow squad " + self.bw_pb_sqtxt;
    bwbb_say(level.bwbb_rbset);
    setdvar("bw_bb_spawn_gsc", level.bwbb_rbset);
    // hero voice (same table as the computers), the name is only ours: no linked builtin renames a client
    self.bwbl_hero = self.bw_pb_hero;
    self.bwbl_name = self.bw_pb_name;
    self.bwbl_slot = "P" + self.bw_pbot_slot;
    self bwbl_voice();
    self.bwbb_hname = self.bw_pb_name;
    // the real-bot brain: follow (teleport only when really far or stuck), revive watch, real perks, position log
    self.bw_pb_far = level.bwbb_z;
    self.bw_pb_tpok = level.bwbb_z;
    self.bw_pb_tpfail = level.bwbb_z;
    self.bw_pb_last = self.origin;
    self.bw_pb_still = level.bwbb_z;
    self.bw_pb_t0 = gettime();
    self.bw_pb_logt = level.bwbb_z;
    self.bw_pb_perkt = gettime() + 20000;
    self.bw_pb_kitt = gettime() + 10000;
    self.bw_pb_nperk = level.bwbb_z;
    for (;;)
    {
        wait 1;
        if (!isdefined(self) || !isdefined(level.players[level.bwbb_z]))
        {
            continue;
        }
        self.bw_pb_ld = level.players[level.bwbb_z];
        self.bw_pb_alive = isalive(self);
        self.bw_pb_down = self.bw_pb_alive && isdefined(self.inlaststand) && self.inlaststand;
        self.bw_pb_d = distance(self.origin, self.bw_pb_ld.origin);
        self.bw_pb_mv = distance(self.origin, self.bw_pb_last);
        self.bw_pb_last = self.origin;
        // position log: every 5 s the first 3 minutes, then every 30 s (does BO7's own bot AI move / fight?)
        self.bw_pb_age = int((gettime() - self.bw_pb_t0) / 1000);
        if (gettime() >= self.bw_pb_logt)
        {
            self.bw_pb_logt = gettime() + 5000;
            if (self.bw_pb_age > 180)
            {
                self.bw_pb_logt = gettime() + 30000;
            }
            self.bw_pb_wn = "none";
            self.bw_pb_cw = self getcurrentweapon();
            if (isdefined(self.bw_pb_cw) && isdefined(self.bw_pb_cw.name))
            {
                self.bw_pb_wn = "" + self.bw_pb_cw.name;
            }
            self.bw_pb_k = "?";
            if (isdefined(self.kills))
            {
                self.bw_pb_k = "" + self.kills;
            }
            self.bw_pb_hp = "?";
            if (isdefined(self.health))
            {
                self.bw_pb_hp = "" + self.health;
            }
            bwbb_say("bot P" + self.bw_pbot_slot + " t=" + self.bw_pb_age + "s pos " + int(self.origin[level.bwbb_z]) + " " + int(self.origin[1]) + " " + int(self.origin[2]) + " host " + int(self.bw_pb_d) + " moved " + int(self.bw_pb_mv) + "/s alive " + self.bw_pb_alive + " down " + self.bw_pb_down + " health " + self.bw_pb_hp + " weapon " + self.bw_pb_wn + " kills " + self.bw_pb_k);
        }
        if (self.bw_pb_down)
        {
            if (!isdefined(self.bw_pb_dt))
            {
                self.bw_pb_dt = gettime();
                bwbb_say("bot P" + self.bw_pbot_slot + " (" + self.bw_pb_name + ") is DOWN " + int(self.bw_pb_d) + " from the host");
            }
            // auto revive after pbot_rev_s seconds (0 = off): the Healing Aura field upgrade's own revive call, run by
            // the isolated move bundle (zm_bwb_botmove) so an unlinked call can never take this brain down
            if (level.bwbb_pbot_rev_s >= 1 && gettime() - self.bw_pb_dt >= level.bwbb_pbot_rev_s * 1000 && !isdefined(self.bwbb_want_rev))
            {
                self.bwbb_want_rev = self.bw_pb_ld;
                bwbb_pstep("auto revive requested for bot P" + self.bw_pbot_slot + " after " + level.bwbb_pbot_rev_s + " s down");
            }
            continue;
        }
        if (isdefined(self.bw_pb_dt))
        {
            bwbb_say("bot P" + self.bw_pbot_slot + " is UP again after " + int((gettime() - self.bw_pb_dt) / 1000) + " s" + (isdefined(self.bwbb_rev_done) ? " (auto revive)" : ""));
            self.bw_pb_dt = undefined;
            self.bwbb_want_rev = undefined;
            self.bwbb_rev_done = undefined;
        }
        if (!self.bw_pb_alive)
        {
            continue;
        }
        self.bwbb_pgoal = self.bw_pb_ld.origin;
        if (isdefined(self.bwbb_ee_goal))
        {
            self.bwbb_pgoal = self.bwbb_ee_goal;
            self.bw_pb_far = level.bwbb_z;   // no follow teleport back to the host while on an EE job
        }
        self.bwbb_pgoal_t = gettime();
        self.bwbb_paim = bwbb_nearest_enemy_of(self.origin, 1000);
        // host down: go to him (revive is native for players; the move bundle holds "use" there) and report the outcome
        self.bw_pb_hd = isalive(self.bw_pb_ld) && isdefined(self.bw_pb_ld.inlaststand) && self.bw_pb_ld.inlaststand;
        if (self.bw_pb_hd && !isdefined(self.bw_pb_rev_t))
        {
            self.bw_pb_rev_t = gettime();
            bwbb_say("bot P" + self.bw_pbot_slot + ": host is DOWN, bot is " + int(self.bw_pb_d) + " away - going to revive");
        }
        if (self.bw_pb_hd)
        {
            self.bwbb_previve = 1;
            if (self.bw_pb_d > 140 && gettime() >= self.bw_pb_tpok && gettime() - self.bw_pb_rev_t > 4000)
            {
                self.bw_pb_tpok = gettime() + 6000;
                bwbb_pstep("about to setorigin bot P" + self.bw_pbot_slot + " next to the DOWNED host (" + int(self.bw_pb_d) + " away after 4 s)");
                self setorigin(self.bw_pb_ld.origin + anglestoright((level.bwbb_z, self.bw_pb_ld.angles[1], level.bwbb_z)) * 50);
            }
        }
        else if (isdefined(self.bw_pb_rev_t))
        {
            bwbb_say("bot P" + self.bw_pbot_slot + ": host is UP again after " + int((gettime() - self.bw_pb_rev_t) / 1000) + " s (bot " + int(self.bw_pb_d) + " away)");
            self.bw_pb_rev_t = undefined;
            self.bwbb_previve = undefined;
        }
        // 11-29 polish: follow its SQUAD leader (bw_bb_squads; squad 1 = the host), standing at its own member spot so
        // a squad spreads out instead of stacking
        self.bw_pb_fl = self.bw_pb_ld;
        if (isdefined(self.bwbb_sq_lead) && isalive(self.bwbb_sq_lead) && self.bwbb_sq_lead != self)
        {
            self.bw_pb_fl = self.bwbb_sq_lead;
        }
        self.bw_pb_side = level.bwbb_z;
        if (isdefined(self.bwbb_sq_m))
        {
            self.bw_pb_side = (self.bwbb_sq_m % 4) * 90 - 135;
        }
        self.bw_pb_spot = self.bw_pb_fl.origin - anglestoforward((level.bwbb_z, self.bw_pb_fl.angles[1], level.bwbb_z)) * 110 + anglestoright((level.bwbb_z, self.bw_pb_fl.angles[1], level.bwbb_z)) * self.bw_pb_side;
        if (!isdefined(self.bwbb_ee_goal) && !self.bw_pb_hd)
        {
            self.bwbb_pgoal = self.bw_pb_spot;
        }
        self.bw_pb_d = distance(self.origin, self.bw_pb_fl.origin);
        // hazard: lost more than a quarter of its health in 2 s with no zombie close = fire / trap -> step out
        self bwbb_hazard_check(self.bw_pb_fl);
        // gun upgrades as rounds go up (rarity + Pack-a-Punch with its own Essence), every 20 s
        if (!isdefined(self.bw_pb_gunt))
        {
            self.bw_pb_gunt = gettime() + 30000;
        }
        if (gettime() >= self.bw_pb_gunt)
        {
            self.bw_pb_gunt = gettime() + 20000;
            self bwbb_pbot_gun();
        }
        // follow: only when more than 800 away for 3 s in a row, or stuck (hardly moved 6 s while more than 400 away)
        if (self.bw_pb_d > 800)
        {
            self.bw_pb_far = self.bw_pb_far + 1;
        }
        else
        {
            self.bw_pb_far = level.bwbb_z;
        }
        if (self.bw_pb_mv < 30 && self.bw_pb_d > 400)
        {
            self.bw_pb_still = self.bw_pb_still + 1;
        }
        else
        {
            self.bw_pb_still = level.bwbb_z;
        }
        if ((self.bw_pb_far >= 3 || self.bw_pb_still >= 6) && gettime() >= self.bw_pb_tpok && self.bw_pb_tpfail < 3)
        {
            self.bw_pb_to = getclosestpointonnavmesh(self.bw_pb_spot);
            if (isdefined(self.bw_pb_to))
            {
                self.bw_pb_tpok = gettime() + 8000;
                self.bw_pb_why = "far";
                if (self.bw_pb_still >= 6)
                {
                    self.bw_pb_why = "stuck";
                }
                bwbb_pstep("about to setorigin bot P" + self.bw_pbot_slot + " next to the host (" + self.bw_pb_why + ", " + int(self.bw_pb_d) + " away)");
                self setorigin(self.bw_pb_to + (level.bwbb_z, level.bwbb_z, 8));
                wait 0.2;
                self.bw_pb_d2 = distance(self.origin, self.bw_pb_fl.origin);
                bwbb_say("bot P" + self.bw_pbot_slot + ": after setorigin " + int(self.bw_pb_d2) + " from its leader");
                if (self.bw_pb_d2 > 600)
                {
                    self.bw_pb_tpfail = self.bw_pb_tpfail + 1;
                    if (self.bw_pb_tpfail >= 3)
                    {
                        bwbb_say("bot P" + self.bw_pbot_slot + ": setorigin does not move this bot - follow teleport off");
                    }
                }
                self.bw_pb_far = level.bwbb_z;
                self.bw_pb_still = level.bwbb_z;
            }
        }
        // kit check every 10 s: no primary weapon (the 21:45 log said "weapon none") -> the host's weapon again; ammo
        if (gettime() >= self.bw_pb_kitt)
        {
            self.bw_pb_kitt = gettime() + 10000;
            self bwbb_pbot_kit("check");
        }
        // real perks: the player perk calls Phantom Menu uses (give_perk / has_perk), paid with the bot's own Essence
        if (gettime() >= self.bw_pb_perkt && self.bw_pb_nperk < level.bwbb_max_perks)
        {
            self.bw_pb_perkt = gettime() + 15000;
            self bwbb_pbot_perk();
        }
    }
}

// self = a real player bot: the next perk of profile 1's order that the game has, paid from its Essence (cost from
// the Maker's perk rows; free when it has no Essence system). Ids tried: specialty_<id>, specialty_<id without _>.
bwbb_pbot_perk()
{
    if (!isdefined(level.var_35cae1d5b8f6f7c2) || !isdefined(level.bwbb_PP) || !isdefined(level.bwbb_PP[1]))
    {
        return;
    }
    self.bw_pp_order = level.bwbb_PP[1];
    for (self.bw_pp_i = level.bwbb_z; self.bw_pp_i < self.bw_pp_order.size; self.bw_pp_i++)
    {
        self.bw_pp_id = self.bw_pp_order[self.bw_pp_i];
        self.bw_pp_k = "specialty_" + self.bw_pp_id;
        if (!isdefined(level.var_35cae1d5b8f6f7c2[self.bw_pp_k]))
        {
            self.bw_pp_k = "specialty_" + bwbb_nounder(self.bw_pp_id);
        }
        if (!isdefined(level.var_35cae1d5b8f6f7c2[self.bw_pp_k]))
        {
            continue;
        }
        if (self namespace_377106c4017f7cda::function_e183e1e4f906ec3b(self.bw_pp_k))
        {
            continue;
        }
        self.bw_pp_cost = 2000;
        if (isdefined(level.bwbb_perk[self.bw_pp_id]))
        {
            self.bw_pp_cost = int(level.bwbb_perk[self.bw_pp_id][2]);
        }
        self.bw_pp_have = self currency::get_currency_amount(#"essence");
        if (isdefined(self.bw_pp_have) && self.bw_pp_have < self.bw_pp_cost)
        {
            return;   // saves up, like BO3
        }
        bwbb_pstep("about to give perk " + self.bw_pp_k + " to bot P" + self.bw_pbot_slot + " (" + self.bw_pp_cost + " of " + self.bw_pp_have + " Essence)");
        if (isdefined(self.bw_pp_have))
        {
            self currency::sub_currency_amount(#"essence", self.bw_pp_cost);
        }
        self namespace_377106c4017f7cda::function_a969ec70f9242aa4(self.bw_pp_k, level.bwbb_z);
        self.bw_pb_nperk = self.bw_pb_nperk + 1;
        bwbb_decide("bot P" + self.bw_pbot_slot + " (" + self.bw_pb_name + ") bought " + self.bw_pp_k);
        return;
    }
}

// self = a real player bot: a primary weapon (the host's current one) with full ammo, and full armor (the calls
// Forge Tools' "armor" reward uses: zm_armor::give_armor + armor::setarmorhealth + 3 plates)
bwbb_pbot_kit(why)
{
    self.bw_pk_why = why;
    self.bw_pk_list = self getweaponslistprimaries();
    if (!isdefined(self.bw_pk_list) || self.bw_pk_list.size < 1)
    {
        self.bw_pk_w = level.players[level.bwbb_z] getcurrentweapon();
        if (isdefined(self.bw_pk_w))
        {
            bwbb_pstep("about to give the host weapon again to bot P" + self.bw_pbot_slot + " (" + self.bw_pk_why + ": it holds no primary)");
            self giveweapon(self.bw_pk_w);
            self switchtoweaponimmediate(self.bw_pk_w);
        }
        self.bw_pk_list = self getweaponslistprimaries();
    }
    if (isdefined(self.bw_pk_list))
    {
        for (self.bw_pk_i = level.bwbb_z; self.bw_pk_i < self.bw_pk_list.size; self.bw_pk_i++)
        {
            self givemaxammo(self.bw_pk_list[self.bw_pk_i]);
        }
    }
    if (self.bw_pk_why == "join" || (isdefined(self.armorhealth) && isdefined(self.maxarmorhealth) && self.armorhealth < self.maxarmorhealth / 3))
    {
        bwbb_pstep("about to give armor to bot P" + self.bw_pbot_slot + " (" + self.bw_pk_why + ")");
        self zm_armor::give_armor(1);
        if (isdefined(self.maxarmorhealth))
        {
            self armor::setarmorhealth(self.maxarmorhealth);
        }
        self armor::external_setarmorplates(3);
    }
    if (self.bw_pk_why == "join")
    {
        self.bw_pk_n = level.bwbb_z;
        if (isdefined(self.bw_pk_list))
        {
            self.bw_pk_n = self.bw_pk_list.size;
        }
        bwbb_say("bot P" + self.bw_pbot_slot + " kit: " + self.bw_pk_n + " primary weapon(s), max ammo, armor");
    }
}

bwbb_nounder(t)
{
    level.bwbb_nu_p = strtok(t, "_");
    level.bwbb_nu_s = "";
    for (level.bwbb_nu_i = level.bwbb_z; level.bwbb_nu_i < level.bwbb_nu_p.size; level.bwbb_nu_i++)
    {
        level.bwbb_nu_s = level.bwbb_nu_s + level.bwbb_nu_p[level.bwbb_nu_i];
    }
    return level.bwbb_nu_s;
}

bwbb_pskin()
{
    if (self function_41d9b8754a37a071(self.bw_pb_skin))
    {
        self operator::function_8a20b5520866f917(bwbl_op_of(self.bw_pb_skin), self.bw_pb_skin);
        self.bw_pb_ok = 1;
    }
}

// nearest living zombie to org within r (for the move bundle's aim)
bwbb_nearest_enemy_of(org, r)
{
    level.bwbb_ne_o = org;
    level.bwbb_ne_b = undefined;
    level.bwbb_ne_d = undefined;
    level.bwbb_ne_a = getaiarrayinradius(level.bwbb_ne_o, r);
    for (level.bwbb_ne_i = level.bwbb_z; level.bwbb_ne_i < level.bwbb_ne_a.size; level.bwbb_ne_i++)
    {
        level.bwbb_ne_e = level.bwbb_ne_a[level.bwbb_ne_i];
        if (!isdefined(level.bwbb_ne_e) || !isalive(level.bwbb_ne_e) || isdefined(level.bwbb_ne_e.bwc_slot) || (isdefined(level.bwbb_ne_e.team) && isdefined(level.players[level.bwbb_z].team) && level.bwbb_ne_e.team == level.players[level.bwbb_z].team))
        {
            continue;
        }
        level.bwbb_ne_x = distancesquared(level.bwbb_ne_e.origin, level.bwbb_ne_o);
        if (!isdefined(level.bwbb_ne_d) || level.bwbb_ne_x < level.bwbb_ne_d)
        {
            level.bwbb_ne_d = level.bwbb_ne_x;
            level.bwbb_ne_b = level.bwbb_ne_e;
        }
    }
    return level.bwbb_ne_b;
}

// ---------------------------------------------------------------- EE HELPER (11-29 owner: "make all computers help
// with getting the Easter egg steps and parts"). OFF unless switch values.ee_help = 1 or dvar bw_bb_ee_help 1.
// Reads zm_blackwing_ee_runner.gsc's current step (level.bwe_s: trig, w = world spot, r = radius, n, item, name).
// The runner counts PLAYERS only, so:
//   kill     REAL  the EE squad holds the spot and fights; its zombie computers get .owner = host for the step, which
//                  the runner's kill callback credits to the owner (bwe_on_killed: attacker.owner is a player)
//   collect  REAL with a real bot (it is a player: walking there, teleported onto the spot after 6 s, completes it);
//                  zombie computers only escort
//   survive  REAL with a real bot standing inside the radius (zombie computers only guard)
//   interact PARTIAL a real bot goes there and the move bundle holds "use" (BO3-era button name, unproven)
//   shoot    PARTIAL a real bot goes in range and the move bundle aims at the spot + "attack" (unproven)
//   boss     REAL  the EE squad fights at the boss spot
//   auto / round: nothing to do
// BO7's own quest parts / crafting pickups are NOT handled: no working mod or dump call to pick one up for a player
// was found yet. EE squad = squad 2 (squad 1 stays with the host); with one squad only, squad 1 helps.
bwbb_ee_help()
{
    // ON when: dvar bw_bb_ee_help 1, or switch values.ee_help 1, or (neither says 0) the Maker's ee_help_default 1
    level.bwbb_eh_on = getdvar("bw_bb_ee_help") == "1";
    level.bwbb_eh_sw = "";
    if (isdefined(level.bwbb_cfg) && level.bwbb_cfg)
    {
        level.bwbb_v = nengine_store_get("blackwing_botbrain_cfg", "ee_help");
        if (isdefined(level.bwbb_v))
        {
            level.bwbb_eh_sw = "" + level.bwbb_v;
        }
    }
    if (!level.bwbb_eh_on && getdvar("bw_bb_ee_help") != "0")
    {
        level.bwbb_eh_on = level.bwbb_eh_sw == "1" || (level.bwbb_eh_sw != "0" && level.bwbb_ee_default >= 1);
    }
    level.bwbb_eh_active = level.bwbb_eh_on && isdefined(level.bwe_s) && isdefined(level.bwe_s.trig) && isdefined(level.bwe_s.w) && issubstr(getdvar("bw_ee_state"), "step");
    if (!level.bwbb_eh_active)
    {
        if (isdefined(level.bwbb_eh_key))
        {
            level.bwbb_eh_key = undefined;
            level bwbb_ee_release();
        }
        return;
    }
    level.bwbb_eh_tr = level.bwe_s.trig;
    level.bwbb_eh_pos = level.bwe_s.w;
    level.bwbb_eh_r = level.bwe_s.r;
    level.bwbb_eh_k = "" + level.bwe_i + "|" + level.bwbb_eh_tr;
    // which squad helps
    level.bwbb_eh_sq = 2;
    if (!isdefined(level.bwbb_sqlead))
    {
        level.bwbb_eh_sq = 1;
    }
    if (!isdefined(level.bwbb_eh_key) || level.bwbb_eh_key != level.bwbb_eh_k)
    {
        // the step changed: report what the last collect did, release, and take the new job
        if (isdefined(level.bwbb_eh_key) && isdefined(level.bwbb_eh_last_tr) && level.bwbb_eh_last_tr == "collect" && isdefined(level.bwbb_eh_bot))
        {
            bwbb_say("EE helper: " + level.bwbb_eh_last_item + " picked up by bot P" + level.bwbb_eh_bot.bw_pbot_slot + " (" + level.bwbb_eh_bot.bw_pb_name + ")");
        }
        level bwbb_ee_release();
        level.bwbb_eh_key = level.bwbb_eh_k;
        level.bwbb_eh_last_tr = level.bwbb_eh_tr;
        level.bwbb_eh_last_item = "the item";
        if (isdefined(level.bwe_s.item) && level.bwe_s.item != "")
        {
            level.bwbb_eh_last_item = level.bwe_s.item;
        }
        level.bwbb_eh_t0 = gettime();
        level.bwbb_eh_anchor = spawnstruct();
        level.bwbb_eh_anchor.origin = level.bwbb_eh_pos;
        level.bwbb_eh_anchor.angles = (level.bwbb_z, randomint(360), level.bwbb_z);
        level.bwbb_eh_bot = undefined;
        if (level.bwbb_eh_tr == "auto" || level.bwbb_eh_tr == "round")
        {
            bwbb_say("EE helper: step " + (level.bwe_i + 1) + " (" + level.bwbb_eh_tr + ") needs no help");
            return;
        }
        bwbb_say("EE helper: squad " + level.bwbb_eh_sq + " -> step " + (level.bwe_i + 1) + " (" + level.bwbb_eh_tr + ") at " + int(level.bwbb_eh_pos[level.bwbb_z]) + " " + int(level.bwbb_eh_pos[1]) + " " + int(level.bwbb_eh_pos[2]));
    }
    if (level.bwbb_eh_tr == "auto" || level.bwbb_eh_tr == "round")
    {
        return;
    }
    // zombie computers of the EE squad hold the spot (kill steps: their kills count for the host)
    for (level.bwbb_ehi = level.bwbb_z; level.bwbb_ehi < level.bwbb_list.size; level.bwbb_ehi++)
    {
        level.bwbb_eha = level.bwbb_list[level.bwbb_ehi];
        if (isdefined(level.bwbb_eha.bwbb_sq) && level.bwbb_eha.bwbb_sq == level.bwbb_eh_sq)
        {
            level.bwbb_eha.bwbb_ee_anchor = level.bwbb_eh_anchor;
            if (level.bwbb_eh_tr == "kill" && !isdefined(level.bwbb_eha.bwbb_ee_owner))
            {
                level.bwbb_eha.bwbb_ee_owner = 1;
                level.bwbb_eha.owner = level.bwbb_host;
            }
        }
    }
    // a real bot for the player-only steps
    if (level.bwbb_eh_tr == "collect" || level.bwbb_eh_tr == "survive" || level.bwbb_eh_tr == "interact" || level.bwbb_eh_tr == "shoot")
    {
        if (!isdefined(level.bwbb_eh_bot) || !isalive(level.bwbb_eh_bot))
        {
            level.bwbb_eh_bot = undefined;
            for (level.bwbb_ehi = 1; level.bwbb_ehi < level.players.size; level.bwbb_ehi++)
            {
                level.bwbb_ehp = level.players[level.bwbb_ehi];
                if (isdefined(level.bwbb_ehp) && isalive(level.bwbb_ehp) && isdefined(level.bwbb_ehp.bw_pbot_slot) && !(isdefined(level.bwbb_ehp.inlaststand) && level.bwbb_ehp.inlaststand))
                {
                    level.bwbb_eh_bot = level.bwbb_ehp;
                    break;
                }
            }
            if (isdefined(level.bwbb_eh_bot))
            {
                bwbb_say("EE helper: real bot P" + level.bwbb_eh_bot.bw_pbot_slot + " (" + level.bwbb_eh_bot.bw_pb_name + ") takes step " + (level.bwe_i + 1) + " (" + level.bwbb_eh_tr + ")");
            }
            else if (!isdefined(level.bwbb_eh_nobot))
            {
                level.bwbb_eh_nobot = 1;
                bwbb_say("EE helper: step " + (level.bwe_i + 1) + " (" + level.bwbb_eh_tr + ") needs a PLAYER - no real bot in the match, the squad only escorts");
            }
        }
        if (isdefined(level.bwbb_eh_bot))
        {
            level.bwbb_eh_b = level.bwbb_eh_bot;
            level.bwbb_eh_b.bwbb_ee_goal = level.bwbb_eh_pos;
            level.bwbb_eh_b.bwbb_ee_use = level.bwbb_eh_tr == "interact";
            level.bwbb_eh_b.bwbb_ee_shoot = undefined;
            if (level.bwbb_eh_tr == "shoot")
            {
                level.bwbb_eh_b.bwbb_ee_shoot = level.bwbb_eh_pos;
            }
            // stand ON the spot for collect / interact / survive, within 400 for shoot; teleport after 6 s walking
            level.bwbb_eh_need = 40;
            if (level.bwbb_eh_tr == "shoot")
            {
                level.bwbb_eh_need = 400;
            }
            else if (level.bwbb_eh_r >= 8 && level.bwbb_eh_tr == "survive")
            {
                level.bwbb_eh_need = int(level.bwbb_eh_r / 2);
            }
            if (distance(level.bwbb_eh_b.origin, level.bwbb_eh_pos) > level.bwbb_eh_need && gettime() - level.bwbb_eh_t0 > 6000 && (!isdefined(level.bwbb_eh_b.bwbb_ee_tp) || gettime() > level.bwbb_eh_b.bwbb_ee_tp))
            {
                level.bwbb_eh_b.bwbb_ee_tp = gettime() + 5000;
                level.bwbb_eh_to = getclosestpointonnavmesh(level.bwbb_eh_pos);
                if (!isdefined(level.bwbb_eh_to))
                {
                    level.bwbb_eh_to = level.bwbb_eh_pos;
                }
                bwbb_pstep("EE helper: about to setorigin bot P" + level.bwbb_eh_b.bw_pbot_slot + " onto step " + (level.bwe_i + 1) + " (" + level.bwbb_eh_tr + ")");
                level.bwbb_eh_b setorigin(level.bwbb_eh_to + (level.bwbb_z, level.bwbb_z, 8));
            }
        }
    }
}

// the EE job is over: squad back to its leader, owner credit off, real bot back to following
bwbb_ee_release()
{
    for (level.bwbb_ehi = level.bwbb_z; level.bwbb_ehi < level.bwbb_list.size; level.bwbb_ehi++)
    {
        level.bwbb_eha = level.bwbb_list[level.bwbb_ehi];
        level.bwbb_eha.bwbb_ee_anchor = undefined;
        if (isdefined(level.bwbb_eha.bwbb_ee_owner))
        {
            level.bwbb_eha.bwbb_ee_owner = undefined;
            level.bwbb_eha.owner = undefined;
        }
    }
    for (level.bwbb_ehi = 1; level.bwbb_ehi < level.players.size; level.bwbb_ehi++)
    {
        level.bwbb_ehp = level.players[level.bwbb_ehi];
        if (isdefined(level.bwbb_ehp))
        {
            level.bwbb_ehp.bwbb_ee_goal = undefined;
            level.bwbb_ehp.bwbb_ee_use = undefined;
            level.bwbb_ehp.bwbb_ee_shoot = undefined;
        }
    }
    level.bwbb_eh_nobot = undefined;
}

// a decision for bw_bb_dbg ("decided: ..."), and on the message ring at most every 3 s
bwbb_decide(t)
{
    level.bwbb_dec = t;
    if (!isdefined(level.bwbb_dec_t) || gettime() >= level.bwbb_dec_t)
    {
        level.bwbb_dec_t = gettime() + 3000;
        bwbb_say("Bot brain decided: " + level.bwbb_dec);
    }
}

// self = a computer or a real bot: a big health loss in 2 s with no zombie within 150 = standing in fire / a trap.
// Steps out towards ld (its leader). Returns 1 when it moved. Every 2 s, 6 s cooldown.
bwbb_hazard_check(ld)
{
    self.bwbb_hz_ld = ld;
    if (!isdefined(self.health) || !isdefined(self.maxhealth) || self.maxhealth < 1 || !isdefined(self.bwbb_hz_ld))
    {
        return level.bwbb_z;
    }
    if (!isdefined(self.bwbb_hz_t) || gettime() >= self.bwbb_hz_t)
    {
        self.bwbb_hz_t = gettime() + 2000;
        self.bwbb_hz_drop = level.bwbb_z;
        if (isdefined(self.bwbb_hz_hp))
        {
            self.bwbb_hz_drop = self.bwbb_hz_hp - self.health;
        }
        self.bwbb_hz_hp = self.health;
        if (self.bwbb_hz_drop * 4 > self.maxhealth && (!isdefined(self.bwbb_hz_ok) || gettime() >= self.bwbb_hz_ok))
        {
            self.bwbb_hz_z = bwbb_nearest_enemy_of(self.origin, 150);
            if (!isdefined(self.bwbb_hz_z))
            {
                self.bwbb_hz_ok = gettime() + 6000;
                self.bwbb_hz_to = getclosestpointonnavmesh(self.origin + vectornormalize(self.bwbb_hz_ld.origin - self.origin) * 260);
                if (isdefined(self.bwbb_hz_to))
                {
                    bwbb_decide("step out of a hazard (" + self.bwbb_hz_drop + " health in 2 s, no zombie near) - " + bwbb_who_any(self));
                    if (isplayer(self))
                    {
                        self setorigin(self.bwbb_hz_to + (level.bwbb_z, level.bwbb_z, 8));
                    }
                    else
                    {
                        self forceteleport(self.bwbb_hz_to + (level.bwbb_z, level.bwbb_z, 8), self.angles);
                    }
                    return 1;
                }
            }
        }
    }
    return level.bwbb_z;
}

bwbb_who_any(e)
{
    level.bwbb_wa = e;
    if (isdefined(level.bwbb_wa.bw_pbot_slot))
    {
        return "bot P" + level.bwbb_wa.bw_pbot_slot;
    }
    if (isdefined(level.bwbb_wa.bwc_slot))
    {
        return "computer " + level.bwbb_wa.bwc_slot;
    }
    return "?";
}

// self = a real player bot: better gun as rounds go up, paid with its own Essence. The calls Forge Tools' upgrade
// rewards use: rarity (item_weapon get / set + re-give) and Pack-a-Punch (pack_a_punch can_pap / pap_weapon).
// Rounds and prices (store values pb_rar_rounds / pb_rar_cost / pb_pap_rounds / pb_pap_cost, comma lists):
//   rarity 1..4 from rounds 3, 8, 13, 18 for 1000, 2500, 5000, 10000; Pack-a-Punch 1..3 from rounds 10, 20, 30 for
//   5000, 15000, 30000. One step per call.
bwbb_pbot_gun()
{
    self.bw_pg_w = self getcurrentweapon();
    if (!isdefined(self.bw_pg_w) || isnullweapon(self.bw_pg_w))
    {
        return;
    }
    self.bw_pg_rnd = 1;
    if (isdefined(level.round_number))
    {
        self.bw_pg_rnd = level.round_number;
    }
    self.bw_pg_have = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_pg_have))
    {
        self.bw_pg_have = level.bwbb_z;
    }
    // Pack-a-Punch first when due
    self.bw_pg_pr = strtok(bwbb_s("pb_pap_rounds", "10,20,30"), ",");
    self.bw_pg_pc = strtok(bwbb_s("pb_pap_cost", "5000,15000,30000"), ",");
    self.bw_pg_lv = self pack_a_punch::get_pap_level(self.bw_pg_w);
    if (isdefined(self.bw_pg_lv) && self.bw_pg_lv < 3 && self.bw_pg_lv < self.bw_pg_pr.size && self.bw_pg_rnd >= int(self.bw_pg_pr[self.bw_pg_lv]) && self.bw_pg_have >= int(self.bw_pg_pc[self.bw_pg_lv]))
    {
        if (self pack_a_punch::can_pap(self.bw_pg_w))
        {
            self.bw_pg_cost = int(self.bw_pg_pc[self.bw_pg_lv]);
            bwbb_pstep("about to Pack-a-Punch bot P" + self.bw_pbot_slot + "'s gun to " + (self.bw_pg_lv + 1) + " (" + self.bw_pg_cost + " Essence)");
            self currency::sub_currency_amount(#"essence", self.bw_pg_cost);
            self.bw_pg_w = self pack_a_punch::pap_weapon(self.bw_pg_w, self.bw_pg_lv);
            bwbb_decide("bot P" + self.bw_pbot_slot + " Pack-a-Punched its gun (round " + self.bw_pg_rnd + ")");
            return;
        }
    }
    // rarity
    self.bw_pg_rr = strtok(bwbb_s("pb_rar_rounds", "3,8,13,18"), ",");
    self.bw_pg_rc = strtok(bwbb_s("pb_rar_cost", "1000,2500,5000,10000"), ",");
    self.bw_pg_r = self item_weapon::function_fb81bd2fe070faa6(self.bw_pg_w);
    if (!isdefined(self.bw_pg_r))
    {
        return;
    }
    if (self.bw_pg_r < 4 && self.bw_pg_r < self.bw_pg_rr.size && self.bw_pg_rnd >= int(self.bw_pg_rr[self.bw_pg_r]) && self.bw_pg_have >= int(self.bw_pg_rc[self.bw_pg_r]))
    {
        self.bw_pg_cost = int(self.bw_pg_rc[self.bw_pg_r]);
        bwbb_pstep("about to raise bot P" + self.bw_pbot_slot + "'s gun rarity to " + (self.bw_pg_r + 1) + " (" + self.bw_pg_cost + " Essence)");
        self currency::sub_currency_amount(#"essence", self.bw_pg_cost);
        self item_weapon::function_40e1cbd0e1f47d1a(self.bw_pg_w, self.bw_pg_r + 1);
        self takeweapon(self.bw_pg_w);
        self giveweapon(self.bw_pg_w);
        self switchtoweapon(self.bw_pg_w);
        self givemaxammo(self.bw_pg_w);
        bwbb_decide("bot P" + self.bw_pbot_slot + " raised its gun rarity to " + (self.bw_pg_r + 1) + " (round " + self.bw_pg_rnd + ")");
    }
}

// ---------------------------------------------------------------- switch
bwbb_is_on()
{
    level.bwbb_dv = getdvar("bw_botbrain");
    if (isdefined(level.bwbb_dv) && level.bwbb_dv == "0")
    {
        return level.bwbb_z;
    }
    if (isdefined(level.bwbb_dv) && level.bwbb_dv == "1")
    {
        return 1;
    }
    if (level.bwbb_cfg_on)
    {
        return 1;
    }
    // 11-29 release: with no test switch the brain runs BY ITSELF whenever there is someone to drive - a real bot
    // player or a zombie computer in the match, or ZOMBIE TEAMMATES > 0 - unless the menu's Smart Computers is OFF
    // (dvar bw_bb_smart 0; "" / 1 = ON). Checked every 2 s.
    if (getdvar("bw_bb_smart") == "0")
    {
        return level.bwbb_z;
    }
    if (!isdefined(level.bwbb_auto_t) || gettime() >= level.bwbb_auto_t)
    {
        level.bwbb_auto_t = gettime() + 2000;
        level.bwbb_auto = getdvarint("bw_zomb_team", level.bwbb_z) >= 1 || (isdefined(level.bwc_list) && level.bwc_list.size >= 1);
        if (!level.bwbb_auto && isdefined(level.players))
        {
            for (level.bwbb_aui = 1; level.bwbb_aui < level.players.size; level.bwbb_aui++)
            {
                if (isdefined(level.players[level.bwbb_aui]) && (isbot(level.players[level.bwbb_aui]) || isdefined(level.players[level.bwbb_aui].bw_pbot)))
                {
                    level.bwbb_auto = 1;
                    break;
                }
            }
        }
        if (!isdefined(level.bwbb_auto_last) || level.bwbb_auto_last != level.bwbb_auto)
        {
            level.bwbb_auto_last = level.bwbb_auto;
            bwbb_say("Bot brain: auto " + (level.bwbb_auto ? "ON (real bots or zombie teammates in the match)" : "idle (nobody to drive)"));
        }
    }
    return level.bwbb_auto;
}

// ---------------------------------------------------------------- data (Kronos store, else built-in Veteran)
bwbb_s(k, d)
{
    level.bwbb_gk = k;
    level.bwbb_gd = d;
    if (!isdefined(level.bwbb_loaded) || !level.bwbb_loaded)
    {
        return level.bwbb_gd;
    }
    level.bwbb_gv = nengine_store_get("blackwing_botbrain", level.bwbb_gk);
    if (!isdefined(level.bwbb_gv))
    {
        return level.bwbb_gd;
    }
    return "" + level.bwbb_gv;
}

bwbb_i(k, d)
{
    level.bwbb_ik = k;
    level.bwbb_id = d;
    level.bwbb_is = bwbb_s(level.bwbb_ik, "" + level.bwbb_id);
    if (level.bwbb_is == "")
    {
        return level.bwbb_id;
    }
    return int(level.bwbb_is);
}

bwbb_load()
{
    level.bwbb_loaded = nengine_store_load("blackwing_botbrain", "brain");
    if (!isdefined(level.bwbb_loaded))
    {
        level.bwbb_loaded = level.bwbb_z;
    }
    // numeric profile fields and the built-in (Veteran) values used when the store has none
    level.bwbb_F = [];
    level.bwbb_D = [];
    bwbb_fd("fol_on", 1);
    bwbb_fd("fol_d", 350);
    bwbb_fd("rev_on", 1);
    bwbb_fd("rev_pri", 2);
    bwbb_fd("rev_max", 3000);
    bwbb_fd("tgt", 1);
    bwbb_fd("dmg", 100);
    bwbb_fd("react", 500);
    bwbb_fd("sight", 800);
    bwbb_fd("miss", 10);
    bwbb_fd("hum", 50);
    bwbb_fd("buy_on", 1);
    bwbb_fd("b_door", 1);
    bwbb_fd("b_wall", 1);
    bwbb_fd("b_perk", 1);
    bwbb_fd("b_pap", 1);
    bwbb_fd("b_box", level.bwbb_z);
    bwbb_fd("lim", 4000);
    bwbb_fd("keep", 1000);
    bwbb_fd("ret_on", 1);
    bwbb_fd("ret_hp", 35);
    bwbb_fd("ret_n", 3);
    bwbb_fd("kite_on", 1);
    bwbb_fd("kite_n", 6);
    bwbb_fd("kite_r", 260);
    bwbb_fd("pu_on", 1);
    bwbb_fd("pu_r", 250);
    bwbb_fd("ee_on", 1);
    bwbb_fd("ee_r", 150);
    bwbb_fd("chat_on", 1);
    bwbb_fd("chat_pct", 50);
    bwbb_fd("uns_on", 1);
    bwbb_fd("uns_s", 5);
    bwbb_fd("exp_on", 1);
    bwbb_fd("exp_pct", 20);
    bwbb_fd("strafe", 1);
    level.bwbb_np = bwbb_i("np", 1);
    if (level.bwbb_np < 1)
    {
        level.bwbb_np = 1;
    }
    level.bwbb_N = [];
    level.bwbb_PN = [];
    level.bwbb_PP = [];
    level.bwbb_PS = [];
    level.bwbb_init_s = "";
    for (level.bwbb_li = 1; level.bwbb_li <= level.bwbb_np; level.bwbb_li++)
    {
        level.bwbb_N[level.bwbb_li] = [];
        for (level.bwbb_lf = level.bwbb_z; level.bwbb_lf < level.bwbb_F.size; level.bwbb_lf++)
        {
            level.bwbb_fn = level.bwbb_F[level.bwbb_lf];
            level.bwbb_N[level.bwbb_li][level.bwbb_fn] = bwbb_i("p" + level.bwbb_li + "_" + level.bwbb_fn, level.bwbb_D[level.bwbb_fn]);
        }
        level.bwbb_PN[level.bwbb_li] = bwbb_s("p" + level.bwbb_li, "Veteran");
        level.bwbb_PP[level.bwbb_li] = strtok(bwbb_s("p" + level.bwbb_li + "_perks", "juggernog,quick_revive,double_tap,stamin_up"), ",");
        level.bwbb_PS[level.bwbb_li] = bwbb_s("p" + level.bwbb_li + "_pers", "deal");
        if (level.bwbb_init_s != "")
        {
            level.bwbb_init_s = level.bwbb_init_s + ",";
        }
        level.bwbb_init_s = level.bwbb_init_s + getsubstr(level.bwbb_PN[level.bwbb_li], level.bwbb_z, 1);
    }
    setdvar("bw_bb_pn", level.bwbb_init_s);
    // globals
    level.bwbb_tick_ms = bwbb_i("tick_ms", 250);
    level.bwbb_near_ms = bwbb_i("near_ms", 1000);
    level.bwbb_far_ms = bwbb_i("far_ms", 3000);
    level.bwbb_far_u = bwbb_i("far_u", 2000);
    level.bwbb_full_cap = bwbb_i("full_cap", 24);
    level.bwbb_max_tick = bwbb_i("max_tick", 16);
    level.bwbb_kill_pts = bwbb_i("kill_pts", 60);
    level.bwbb_round_pts = bwbb_i("round_pts", 200);
    level.bwbb_start_pts = bwbb_i("start_pts", 500);
    level.bwbb_door_from = bwbb_i("door_from", 2);
    level.bwbb_door_pay = bwbb_s("door_pay", "wallet");
    level.bwbb_chat_cd = bwbb_i("chat_cd", 20) * 1000;
    level.bwbb_chat_gcd = bwbb_i("chat_gcd", 5) * 1000;
    level.bwbb_chat_screen = bwbb_i("chat_screen", 1);
    level.bwbb_stall_ms = bwbb_i("stall_s", 10) * 1000;
    level.bwbb_out_ms = bwbb_i("out_s", 5) * 1000;
    level.bwbb_max_perks = bwbb_i("max_perks", 4);
    level.bwbb_comp_hp = bwbb_i("comp_hp", level.bwbb_z);
    level.bwbb_pbot_rev_s = bwbb_i("pbot_rev_s", 6);
    level.bwbb_ee_default = bwbb_i("ee_help_default", level.bwbb_z);
    level.bwbb_comp_regen = bwbb_i("comp_regen", level.bwbb_z);
    level.bwbb_pap_cost = bwbb_i("pap_cost", 5000);
    level.bwbb_pap_mult = bwbb_i("pap_mult", 200);
    level.bwbb_pap_from = bwbb_i("pap_from", 6);
    level.bwbb_box_cost = bwbb_i("box_cost", 950);
    level.bwbb_box_rich = bwbb_i("box_rich", 3000);
    level.bwbb_assign = bwbb_s("assign", "all");
    level.bwbb_as_all = bwbb_i("as_all", 2);
    level.bwbb_mix = strtok(bwbb_s("mix", "1,2,2,3"), ",");
    level.bwbb_pers_order = strtok(bwbb_s("pers", "chatty,hothead,careful,quiet"), ",");
    level.bwbb_pers_next = randomint(4);
    if (level.bwbb_tick_ms < 100)
    {
        level.bwbb_tick_ms = 100;
    }
    level.bwbb_tick_s = level.bwbb_tick_ms / 1000;
    // perks / wall guns (SIM buffs): "id|name|cost|effect|value", "name|cost|dmg|from"
    level.bwbb_perk = [];
    level.bwbb_nperk = bwbb_i("nperk", level.bwbb_z);
    for (level.bwbb_li = 1; level.bwbb_li <= level.bwbb_nperk; level.bwbb_li++)
    {
        level.bwbb_pf = strtok(bwbb_s("perk" + level.bwbb_li, ""), "|");
        if (level.bwbb_pf.size >= 5)
        {
            level.bwbb_perk[level.bwbb_pf[level.bwbb_z]] = level.bwbb_pf;
        }
    }
    level.bwbb_wall = [];
    level.bwbb_nwall = bwbb_i("nwall", level.bwbb_z);
    for (level.bwbb_li = 1; level.bwbb_li <= level.bwbb_nwall; level.bwbb_li++)
    {
        level.bwbb_wall[level.bwbb_li] = strtok(bwbb_s("wall" + level.bwbb_li, "Gun|500|10|1"), "|");
    }
    // chat
    level.bwbb_EV = [];
    level.bwbb_EV[level.bwbb_EV.size] = "joined";
    level.bwbb_EV[level.bwbb_EV.size] = "round_start";
    level.bwbb_EV[level.bwbb_EV.size] = "player_down";
    level.bwbb_EV[level.bwbb_EV.size] = "player_revived";
    level.bwbb_EV[level.bwbb_EV.size] = "perk_bought";
    level.bwbb_EV[level.bwbb_EV.size] = "computer_down";
    level.bwbb_EV[level.bwbb_EV.size] = "powerup";
    level.bwbb_EV[level.bwbb_EV.size] = "pap";
    level.bwbb_EV[level.bwbb_EV.size] = "door";
    level.bwbb_EV[level.bwbb_EV.size] = "retreat";
    level.bwbb_CH = [];
    level.bwbb_CS = [];
    for (level.bwbb_li = level.bwbb_z; level.bwbb_li < level.bwbb_EV.size; level.bwbb_li++)
    {
        level.bwbb_ev = level.bwbb_EV[level.bwbb_li];
        level.bwbb_CH[level.bwbb_ev] = strtok(bwbb_s("ch_" + level.bwbb_ev, "On it."), "~");
        level.bwbb_CS[level.bwbb_ev] = bwbb_s("cs_" + level.bwbb_ev, "");
    }
    // per-slot state (kept by card slot, so a computer that comes back in the same slot keeps its wallet and stats)
    level.bwbb_wal = [];
    level.bwbb_spent = [];
    level.bwbb_spent_r = [];
    level.bwbb_rev = [];
    level.bwbb_stuck = [];
    level.bwbb_dead = [];
    level.bwbb_owned = [];
    level.bwbb_nown = [];
    level.bwbb_dmgb = [];
    level.bwbb_regen = [];
    level.bwbb_pap = [];
    level.bwbb_wtier = [];
    level.bwbb_prof = [];
    level.bwbb_pers = [];
    level.bwbb_revb = level.bwbb_z;
    level.bwbb_n_tp = level.bwbb_z;
    level.bwbb_n_stuck = level.bwbb_z;
    level.bwbb_n_ret = level.bwbb_z;
    level.bwbb_n_kite = level.bwbb_z;
    level.bwbb_n_door = level.bwbb_z;
    level.bwbb_n_perk = level.bwbb_z;
    level.bwbb_n_wall = level.bwbb_z;
    level.bwbb_n_pap = level.bwbb_z;
    level.bwbb_n_box = level.bwbb_z;
    level.bwbb_n_pu = level.bwbb_z;
    level.bwbb_n_chat = level.bwbb_z;
    level.bwbb_n_stall = level.bwbb_z;
    level.bwbb_n_think = level.bwbb_z;
    level.bwbb_n_dead = level.bwbb_z;
    level.bwbb_n_rev = level.bwbb_z;
    level.bwbb_n_spent = level.bwbb_z;
    level.bwbb_n_tgt = level.bwbb_z;
    level.bwbb_n_miss = level.bwbb_z;
    level.bwbb_n_ee = level.bwbb_z;
    level.bwbb_n_exp = level.bwbb_z;
    level.bwbb_tickn = level.bwbb_z;
    level.bwbb_round = level.bwbb_neg;
    level.bwbb_chat_next = level.bwbb_z;
    level.bwbb_out_next = gettime() + level.bwbb_out_ms;
    level.bwbb_list = [];
    level.bwbb_k_ent = [];
    level.bwbb_k_born = [];
    level.bwbb_k_hp = [];
    level.bwbb_k_kill = [];
    level.bwbb_k_where = [];
    level.bwbb_last_g = "";
    level.bwbb_cpt_last = level.bwbb_neg;
    level.bwbb_cpt_t = gettime();
    nengine_store_clear("blackwing_botbrain_out");
    setdvar("bw_bb_gsc", "loaded store=" + (level.bwbb_loaded ? "yes" : "no") + " profiles=" + level.bwbb_np + " perks=" + level.bwbb_nperk);
}

bwbb_fd(f, d)
{
    level.bwbb_F[level.bwbb_F.size] = f;
    level.bwbb_D[f] = d;
}

// ---------------------------------------------------------------- loop + watchdog
bwbb_loop()
{
    level endon(#"bwbb_restart");
    level endon(#"game_ended");
    for (;;)
    {
        wait level.bwbb_tick_s;
        level.bwbb_beat = gettime();
        if (!bwbb_is_on())
        {
            if (level.bwbb_was_on)
            {
                level.bwbb_was_on = level.bwbb_z;
                bwbb_hand_back();
            }
            continue;
        }
        if (!level.bwbb_was_on)
        {
            if (!isdefined(level.bwbb_F))
            {
                bwbb_load();
            }
            level.bwbb_was_on = 1;
            level.bwbb_how = "auto";
            if (getdvar("bw_botbrain") == "1")
            {
                level.bwbb_how = "dvar bw_botbrain 1";
            }
            else if (level.bwbb_cfg_on)
            {
                level.bwbb_how = "test switch run 1";
            }
            setdvar("bw_bb_gsc", "on (" + level.bwbb_how + ", profiles " + level.bwbb_np + ")");
            bwbb_say("Bot brain: ON (" + level.bwbb_how + ")");
            level.bwbb_last_g = "";
        }
        level bwbb_tick();
    }
}

// the brain was turned off in the match: computers.gsc gets its own defaults back
bwbb_hand_back()
{
    setdvar("bw_comp_focus", "1");
    setdvar("bw_computers_follow", "1");
    setdvar("bw_bb_squads", "");
    setdvar("bw_bb_pbots", "");
    setdvar("bw_comp_leash", "420");
    setdvar("bw_comp_far", "700");
    setdvar("bw_comp_revive_ms", "3000");
    setdvar("bw_bb_hud", "");
    setdvar("bw_bb_gsc", "off (switch)");
}

bwbb_watchdog()
{
    level endon(#"game_ended");
    for (;;)
    {
        wait 2;
        if (!bwbb_is_on())
        {
            level.bwbb_beat = gettime();
            continue;
        }
        if (gettime() - level.bwbb_beat > level.bwbb_stall_ms)
        {
            level.bwbb_n_stall = level.bwbb_n_stall + 1;
            level notify(#"bwbb_restart");
            level.bwbb_beat = gettime();
            level thread bwbb_loop();
            bwbb_say("Bot brain: loop stalled, restarted (" + level.bwbb_n_stall + ").");
        }
        // zm_blackwing_computers.gsc writes level.bwc_beat every tick (0.5 s): old while computers exist = stalled.
        // (11-29: the old check sampled bwc_pick_t, which cycles 0..3 in exactly 2 s = the sample time -> false alarms)
        if (isdefined(level.bwc_beat) && isdefined(level.bwc_list) && level.bwc_list.size >= 1)
        {
            if (gettime() - level.bwc_beat > level.bwbb_stall_ms)
            {
                level.bwbb_cw = "zm_blackwing_computers loop has not stepped for " + int((gettime() - level.bwc_beat) / 1000) + " s";
                if (getdvar("bw_bb_warn") != level.bwbb_cw)
                {
                    setdvar("bw_bb_warn", level.bwbb_cw);
                }
            }
            else if (getdvar("bw_bb_warn") != "")
            {
                setdvar("bw_bb_warn", "");
            }
        }
    }
}

// ---------------------------------------------------------------- one tick (0.25 s)
bwbb_tick()
{
    level.bwbb_tickn = level.bwbb_tickn + 1;
    level.bwbb_host = undefined;
    if (isdefined(level.players) && level.players.size >= 1)
    {
        level.bwbb_host = level.players[level.bwbb_z];
    }
    if (!isdefined(level.bwbb_host) || !isdefined(level.bwbb_host.origin))
    {
        return;
    }
    level bwbb_leavers();
    // the computers alive now
    level.bwbb_list = [];
    if (isdefined(level.gb_spawned))
    {
        level.bwbb_ck = getarraykeys(level.gb_spawned);
        for (level.bwbb_ci = level.bwbb_z; level.bwbb_ci < level.bwbb_ck.size; level.bwbb_ci++)
        {
            level.bwbb_c = level.gb_spawned[level.bwbb_ck[level.bwbb_ci]];
            if (isdefined(level.bwbb_c) && isalive(level.bwbb_c) && isdefined(level.bwbb_c.bwc_slot) && level.bwbb_c.bwc_slot < 251 && isdefined(level.bwbb_c.bwc_born))
            {
                level.bwbb_list[level.bwbb_list.size] = level.bwbb_c;
            }
        }
    }
    for (level.bwbb_ci = level.bwbb_z; level.bwbb_ci < level.bwbb_list.size; level.bwbb_ci++)
    {
        level.bwbb_c = level.bwbb_list[level.bwbb_ci];
        if (!isdefined(level.bwbb_c.bwbb_p))
        {
            level.bwbb_c bwbb_register();
        }
    }
    // 11-29 owner "keep adding till the game crashes": a line every 10 computers, so the last one before a crash
    // shows the count
    level.bwbb_tot = level.bwbb_list.size;
    if (isdefined(level.bwbb_rb_n))
    {
        level.bwbb_tot = level.bwbb_tot + level.bwbb_rb_n;
    }
    level.bwbb_tot10 = int(level.bwbb_tot / 10);
    if (!isdefined(level.bwbb_last10))
    {
        level.bwbb_last10 = level.bwbb_z;
    }
    if (level.bwbb_tot10 > level.bwbb_last10)
    {
        level.bwbb_last10 = level.bwbb_tot10;
        level.bwbb_rbt = level.bwbb_z;
        if (isdefined(level.bwbb_rb_n))
        {
            level.bwbb_rbt = level.bwbb_rb_n;
        }
        bwbb_say("Bot brain: total " + level.bwbb_tot + " (" + level.bwbb_rbt + " real + " + level.bwbb_list.size + " zombie)");
    }
    else if (level.bwbb_tot10 < level.bwbb_last10)
    {
        level.bwbb_last10 = level.bwbb_tot10;
    }
    level bwbb_events();
    if ((level.bwbb_tickn % 8) < 1)
    {
        level bwbb_globals();
        level bwbb_squads();
    }
    if ((level.bwbb_tickn % 4) < 1)
    {
        level bwbb_ee_help();
    }
    // staggered thinking: at most max_tick computers per tick, each on its own clock
    level.bwbb_done = level.bwbb_z;
    level.bwbb_now = gettime();
    for (level.bwbb_ci = level.bwbb_z; level.bwbb_ci < level.bwbb_list.size && level.bwbb_done < level.bwbb_max_tick; level.bwbb_ci++)
    {
        level.bwbb_c = level.bwbb_list[level.bwbb_ci];
        if (level.bwbb_now < level.bwbb_c.bwbb_next)
        {
            continue;
        }
        level.bwbb_done = level.bwbb_done + 1;
        level.bwbb_n_think = level.bwbb_n_think + 1;
        level.bwbb_c bwbb_think();
    }
    level thread bwbb_apply_targets();   // own thread: a refused .favoriteenemy stops only that
    if ((level.bwbb_tickn % 4) < 1)
    {
        level bwbb_publish();
    }
    if (gettime() >= level.bwbb_out_next)
    {
        level.bwbb_out_next = gettime() + level.bwbb_out_ms;
        level bwbb_results();
    }
}

// self = a computer seen for the first time: profile, personality, stats, its own think clock
bwbb_register()
{
    self.bwbb_s = self.bwc_slot;
    self.bwbb_born = gettime();
    level.bwbb_k_ent[self.bwbb_s] = self;
    level.bwbb_k_born[self.bwbb_s] = gettime();
    level.bwbb_k_hp[self.bwbb_s] = "?";
    level.bwbb_k_kill[self.bwbb_s] = "";
    level.bwbb_k_where[self.bwbb_s] = "";
    if (level.bwbb_comp_hp >= 1)
    {
        self thread bwbb_set_hp();   // own thread: a refused maxhealth write stops only this
    }
    self.bwbb_p = bwbb_pick_profile(self);
    if (self.bwbb_p < 1 || self.bwbb_p > level.bwbb_np)
    {
        self.bwbb_p = 1;
    }
    level.bwbb_prof[self.bwbb_s] = self.bwbb_p;
    // personality (BO3 give_personality): dealt round robin unless the profile names one
    self.bwbb_pers = level.bwbb_PS[self.bwbb_p];
    if (self.bwbb_pers == "deal" || self.bwbb_pers == "")
    {
        self.bwbb_pers = level.bwbb_pers_order[level.bwbb_pers_next % level.bwbb_pers_order.size];
        level.bwbb_pers_next = level.bwbb_pers_next + 1;
    }
    level.bwbb_pers[self.bwbb_s] = self.bwbb_pers;
    if (!isdefined(level.bwbb_wal[self.bwbb_s]))
    {
        level.bwbb_wal[self.bwbb_s] = level.bwbb_start_pts;
        level.bwbb_spent[self.bwbb_s] = level.bwbb_z;
        level.bwbb_spent_r[self.bwbb_s] = level.bwbb_z;
        level.bwbb_rev[self.bwbb_s] = level.bwbb_z;
        level.bwbb_stuck[self.bwbb_s] = level.bwbb_z;
        level.bwbb_dead[self.bwbb_s] = level.bwbb_z;
        level.bwbb_owned[self.bwbb_s] = "|";
        level.bwbb_nown[self.bwbb_s] = level.bwbb_z;
        level.bwbb_dmgb[self.bwbb_s] = level.bwbb_z;
        level.bwbb_regen[self.bwbb_s] = level.bwbb_z;
        level.bwbb_pap[self.bwbb_s] = level.bwbb_z;
        level.bwbb_wtier[self.bwbb_s] = level.bwbb_z;
    }
    // humanness: each computer gets its own looseness and reaction spread
    self.bwbb_hum = level.bwbb_N[self.bwbb_p]["hum"];
    self.bwbb_loose = randomint(self.bwbb_hum * 2 + 1);
    self.bwbb_full = self.bwbb_s <= level.bwbb_full_cap;
    self.bwbb_next = gettime() + ((self.bwbb_s * 53) % level.bwbb_near_ms);
    self.bwbb_last = self.origin;
    self.bwbb_still = level.bwbb_z;
    self.bwbb_away = level.bwbb_z;
    self.bwbb_tp_ok = gettime() + 2000;
    self.bwbb_rv_seen = self.bwc_revives;
    self.bwbb_chat_next = level.bwbb_z;
    self.bwbb_idle_until = level.bwbb_z;
    self.bwbb_thinks = level.bwbb_z;
    self bwbb_chat("joined");
    if (getdvar("bw_bb_debug") == "1")
    {
        bwbb_say("Bot brain: computer " + self.bwbb_s + " = " + level.bwbb_PN[self.bwbb_p] + " (" + self.bwbb_pers + ", humanness " + self.bwbb_hum + (self.bwbb_full ? "" : ", lite") + ").");
    }
}

// profile index for computer ai: per-slot override, then all | random | era | role
bwbb_pick_profile(ai)
{
    level.bwbb_pp_ai = ai;
    level.bwbb_pp_s = level.bwbb_pp_ai.bwc_slot;
    level.bwbb_pp = bwbb_i("as_slot_" + level.bwbb_pp_s, level.bwbb_z);
    if (level.bwbb_pp >= 1)
    {
        return level.bwbb_pp;
    }
    if (level.bwbb_assign == "random" && level.bwbb_mix.size >= 1)
    {
        return int(level.bwbb_mix[randomint(level.bwbb_mix.size)]);
    }
    if (level.bwbb_assign == "role")
    {
        return bwbb_i("as_role_" + ((level.bwbb_pp_s - 1) % 4 + 1), level.bwbb_as_all);
    }
    if (level.bwbb_assign == "era")
    {
        if (!isdefined(level.bwbb_hera))
        {
            level.bwbb_hera = strtok(bwbb_s("hero_era", ""), ",");
        }
        level.bwbb_pp_e = "0";
        if (isdefined(level.bwbb_pp_ai.bwc_hero) && level.bwbb_pp_ai.bwc_hero < level.bwbb_hera.size)
        {
            level.bwbb_pp_e = level.bwbb_hera[level.bwbb_pp_ai.bwc_hero];
        }
        return bwbb_i("as_era_" + level.bwbb_pp_e, level.bwbb_as_all);
    }
    return level.bwbb_as_all;
}

// ---------------------------------------------------------------- events: round start, downs, revives
bwbb_events()
{
    if (isdefined(level.round_number) && level.round_number != level.bwbb_round)
    {
        level.bwbb_first = level.bwbb_round < level.bwbb_z;
        level.bwbb_round = level.round_number;
        for (level.bwbb_ei = level.bwbb_z; level.bwbb_ei < level.bwbb_list.size; level.bwbb_ei++)
        {
            level.bwbb_e = level.bwbb_list[level.bwbb_ei];
            level.bwbb_spent_r[level.bwbb_e.bwbb_s] = level.bwbb_z;
            if (!level.bwbb_first)
            {
                level.bwbb_wal[level.bwbb_e.bwbb_s] = level.bwbb_wal[level.bwbb_e.bwbb_s] + level.bwbb_round_pts;
            }
            // humanness: a short look-around / pause at the round start (no new targets for a moment)
            level.bwbb_e.bwbb_idle_until = gettime() + randomint(level.bwbb_e.bwbb_hum * 60 + 1);
        }
        if (level.bwbb_list.size >= 1)
        {
            level.bwbb_list[randomint(level.bwbb_list.size)] bwbb_chat("round_start");
        }
    }
    // a player goes down: the nearest computer calls it
    for (level.bwbb_ei = level.bwbb_z; level.bwbb_ei < level.players.size; level.bwbb_ei++)
    {
        level.bwbb_pl = level.players[level.bwbb_ei];
        if (!isdefined(level.bwbb_pl) || !isdefined(level.bwbb_pl.origin))
        {
            continue;
        }
        level.bwbb_isdown = isalive(level.bwbb_pl) && isdefined(level.bwbb_pl.inlaststand) && level.bwbb_pl.inlaststand;
        if (level.bwbb_isdown && !isdefined(level.bwbb_pl.bwbb_down))
        {
            level.bwbb_pl.bwbb_down = 1;
            level.bwbb_nc = bwbb_nearest_comp(level.bwbb_pl.origin);
            if (isdefined(level.bwbb_nc))
            {
                level.bwbb_nc bwbb_chat("player_down");
            }
        }
        else if (!level.bwbb_isdown)
        {
            level.bwbb_pl.bwbb_down = undefined;
        }
    }
    // revives done by computers.gsc (its .bwc_revives counter)
    for (level.bwbb_ei = level.bwbb_z; level.bwbb_ei < level.bwbb_list.size; level.bwbb_ei++)
    {
        level.bwbb_e = level.bwbb_list[level.bwbb_ei];
        if (isdefined(level.bwbb_e.bwc_revives) && isdefined(level.bwbb_e.bwbb_rv_seen) && level.bwbb_e.bwc_revives > level.bwbb_e.bwbb_rv_seen)
        {
            level.bwbb_rev[level.bwbb_e.bwbb_s] = level.bwbb_rev[level.bwbb_e.bwbb_s] + (level.bwbb_e.bwc_revives - level.bwbb_e.bwbb_rv_seen);
            level.bwbb_n_rev = level.bwbb_n_rev + (level.bwbb_e.bwc_revives - level.bwbb_e.bwbb_rv_seen);
            level.bwbb_e.bwbb_rv_seen = level.bwbb_e.bwc_revives;
            level.bwbb_e bwbb_chat("player_revived");
        }
    }
}

bwbb_nearest_comp(org)
{
    level.bwbb_no = org;
    level.bwbb_nb = undefined;
    level.bwbb_nd = undefined;
    for (level.bwbb_ni = level.bwbb_z; level.bwbb_ni < level.bwbb_list.size; level.bwbb_ni++)
    {
        level.bwbb_nx = distancesquared(level.bwbb_list[level.bwbb_ni].origin, level.bwbb_no);
        if (!isdefined(level.bwbb_nd) || level.bwbb_nx < level.bwbb_nd)
        {
            level.bwbb_nd = level.bwbb_nx;
            level.bwbb_nb = level.bwbb_list[level.bwbb_ni];
        }
    }
    return level.bwbb_nb;
}

// ---------------------------------------------------------------- squad-wide dvars computers.gsc reads
bwbb_globals()
{
    level.bwbb_g_fol = level.bwbb_z;
    level.bwbb_g_rms = 600000;
    level.bwbb_g_rmax = level.bwbb_z;
    level.bwbb_g_any = level.bwbb_z;
    for (level.bwbb_gi = level.bwbb_z; level.bwbb_gi < level.bwbb_list.size; level.bwbb_gi++)
    {
        level.bwbb_g = level.bwbb_list[level.bwbb_gi];
        level.bwbb_gp = level.bwbb_g.bwbb_p;
        level.bwbb_g_any = 1;
        level.bwbb_gx = level.bwbb_N[level.bwbb_gp]["fol_d"] + level.bwbb_g.bwbb_loose;
        if (level.bwbb_gx > level.bwbb_g_fol)
        {
            level.bwbb_g_fol = level.bwbb_gx;
        }
        if (level.bwbb_N[level.bwbb_gp]["rev_on"] >= 1)
        {
            // priority 3 high 1500 ms, 2 normal 3000, 1 low 5000; humanness adds a look-around (up to +1 s)
            level.bwbb_gx = 5000;
            if (level.bwbb_N[level.bwbb_gp]["rev_pri"] >= 3)
            {
                level.bwbb_gx = 1500;
            }
            else if (level.bwbb_N[level.bwbb_gp]["rev_pri"] == 2)
            {
                level.bwbb_gx = 3000;
            }
            level.bwbb_gx = level.bwbb_gx + level.bwbb_g.bwbb_hum * 10 - level.bwbb_revb;
            if (level.bwbb_gx < 800)
            {
                level.bwbb_gx = 800;
            }
            if (level.bwbb_gx < level.bwbb_g_rms)
            {
                level.bwbb_g_rms = level.bwbb_gx;
            }
            if (level.bwbb_N[level.bwbb_gp]["rev_max"] > level.bwbb_g_rmax)
            {
                level.bwbb_g_rmax = level.bwbb_N[level.bwbb_gp]["rev_max"];
            }
        }
    }
    if (!level.bwbb_g_any)
    {
        return;
    }
    if (level.bwbb_g_fol < 200)
    {
        level.bwbb_g_fol = 200;
    }
    level.bwbb_g_far = level.bwbb_g_fol + 300;
    if (level.bwbb_g_far < 520)
    {
        level.bwbb_g_far = 520;
    }
    level.bwbb_g_key = "" + level.bwbb_g_fol + "|" + level.bwbb_g_far + "|" + level.bwbb_g_rms + "|" + level.bwbb_g_rmax;
    if (level.bwbb_g_key == level.bwbb_last_g)
    {
        return;
    }
    level.bwbb_last_g = level.bwbb_g_key;
    setdvar("bw_comp_leash", "" + level.bwbb_g_fol);
    setdvar("bw_comp_far", "" + level.bwbb_g_far);
    setdvar("bw_comp_revive_ms", "" + level.bwbb_g_rms);
    setdvar("bw_comp_revive_max", "" + level.bwbb_g_rmax);
    setdvar("bw_comp_focus", "0");   // the brain chooses the targets now
}

// 11-29 owner: SQUADS. Squad 1 = the host + 3 computers, squads 2+ = 4 computers each. Order: real player bots first,
// then zombie computers by card slot. Squad 1 follows the host; in squads 2+ the first member leads (it keeps its
// own spot in a ring around the host) and the other 3 follow it. Fields: .bwbb_sq (1..), .bwbb_sq_m (0..3),
// .bwbb_sq_lead (the entity it follows). bw_bb_squads = "1:C1,P1,C2;2:C3,C4,C5,C6;..." for the HUD cards,
// bw_bb_pbots = "n,hero,kills,revives,secs,hp,maxhp;" for real-bot cards. zm_blackwing_computers.gsc's own follow is
// switched off while the brain runs (bw_computers_follow 0), its revives keep running.
bwbb_squads()
{
    if (getdvar("bw_computers_follow") != "0")
    {
        setdvar("bw_computers_follow", "0");
    }
    level.bwbb_sqm = [];
    level.bwbb_pbh = "";
    for (level.bwbb_qi = 1; level.bwbb_qi < level.players.size; level.bwbb_qi++)
    {
        level.bwbb_qp = level.players[level.bwbb_qi];
        if (isdefined(level.bwbb_qp) && isdefined(level.bwbb_qp.bw_pbot_slot) && isalive(level.bwbb_qp))
        {
            level.bwbb_sqm[level.bwbb_sqm.size] = level.bwbb_qp;
            level.bwbb_qk = "?";
            if (isdefined(level.bwbb_qp.kills))
            {
                level.bwbb_qk = "" + level.bwbb_qp.kills;
            }
            level.bwbb_qh = 1;
            if (isdefined(level.bwbb_qp.bw_pb_hero))
            {
                level.bwbb_qh = level.bwbb_qp.bw_pb_hero;
            }
            level.bwbb_qt = level.bwbb_z;
            if (isdefined(level.bwbb_qp.bw_pb_t0))
            {
                level.bwbb_qt = int((gettime() - level.bwbb_qp.bw_pb_t0) / 1000);
            }
            level.bwbb_pbh = level.bwbb_pbh + level.bwbb_qp.bw_pbot_slot + "," + level.bwbb_qh + "," + level.bwbb_qk + ",0," + level.bwbb_qt + "," + level.bwbb_qp.health + "," + level.bwbb_qp.maxhealth + ";";
        }
    }
    level.bwbb_rb_n = level.bwbb_sqm.size;
    level.bwbb_bys = [];
    for (level.bwbb_qi = level.bwbb_z; level.bwbb_qi < level.bwbb_list.size; level.bwbb_qi++)
    {
        level.bwbb_bys[level.bwbb_list[level.bwbb_qi].bwc_slot] = level.bwbb_list[level.bwbb_qi];
    }
    for (level.bwbb_qi = 1; level.bwbb_qi < 251; level.bwbb_qi++)
    {
        if (isdefined(level.bwbb_bys[level.bwbb_qi]))
        {
            level.bwbb_sqm[level.bwbb_sqm.size] = level.bwbb_bys[level.bwbb_qi];
        }
    }
    level.bwbb_sqs = "";
    level.bwbb_sqlead = undefined;
    for (level.bwbb_qi = level.bwbb_z; level.bwbb_qi < level.bwbb_sqm.size; level.bwbb_qi++)
    {
        level.bwbb_qe = level.bwbb_sqm[level.bwbb_qi];
        if (level.bwbb_qi < 3)
        {
            level.bwbb_qs = 1;
            level.bwbb_qm = level.bwbb_qi + 1;
        }
        else
        {
            level.bwbb_qs = 2 + int((level.bwbb_qi - 3) / 4);
            level.bwbb_qm = (level.bwbb_qi - 3) % 4;
        }
        if (level.bwbb_qs == 1 || level.bwbb_qm < 1)
        {
            level.bwbb_qe.bwbb_sq_lead = level.bwbb_host;
            if (level.bwbb_qs >= 2)
            {
                level.bwbb_sqlead = level.bwbb_qe;
            }
        }
        else
        {
            level.bwbb_qe.bwbb_sq_lead = level.bwbb_sqlead;
        }
        level.bwbb_qe.bwbb_sq = level.bwbb_qs;
        level.bwbb_qe.bwbb_sq_m = level.bwbb_qm;
        if (level.bwbb_qi == level.bwbb_z || level.bwbb_qm < 1 || (level.bwbb_qs == 1 && level.bwbb_qi == level.bwbb_z))
        {
            if (level.bwbb_sqs != "")
            {
                level.bwbb_sqs = level.bwbb_sqs + ";";
            }
            level.bwbb_sqs = level.bwbb_sqs + level.bwbb_qs + ":";
        }
        else
        {
            level.bwbb_sqs = level.bwbb_sqs + ",";
        }
        if (isdefined(level.bwbb_qe.bw_pbot_slot))
        {
            level.bwbb_sqs = level.bwbb_sqs + "P" + level.bwbb_qe.bw_pbot_slot;
        }
        else
        {
            level.bwbb_sqs = level.bwbb_sqs + "C" + level.bwbb_qe.bwc_slot;
        }
    }
    if (!isdefined(level.bwbb_last_sqs) || level.bwbb_last_sqs != level.bwbb_sqs)
    {
        level.bwbb_last_sqs = level.bwbb_sqs;
        setdvar("bw_bb_squads", level.bwbb_sqs);
    }
    if (!isdefined(level.bwbb_last_pbh) || level.bwbb_last_pbh != level.bwbb_pbh)
    {
        level.bwbb_last_pbh = level.bwbb_pbh;
        setdvar("bw_bb_pbots", level.bwbb_pbh);
    }
}

// ---------------------------------------------------------------- think (self = a computer)
bwbb_think()
{
    self.bwbb_pp = self.bwbb_p;
    self.bwbb_thinks = self.bwbb_thinks + 1;
    self.bwbb_ld = self.bwbb_sq_lead;
    if (!isdefined(self.bwbb_ld) || !isalive(self.bwbb_ld) || !isdefined(self.bwbb_ld.origin))
    {
        self.bwbb_ld = level.bwbb_host;
    }
    if (isdefined(self.bwbb_ee_anchor))
    {
        self.bwbb_ld = self.bwbb_ee_anchor;   // EE helper: this squad holds the step's spot
    }
    // a squad 2+ leader stands its squad's ring spot around the host: further out, left / right in turn
    self.bwbb_sqx = level.bwbb_z;
    self.bwbb_sqy = level.bwbb_z;
    if (!isdefined(self.bwbb_ee_anchor) && isdefined(self.bwbb_sq) && self.bwbb_sq >= 2 && isdefined(self.bwbb_sq_m) && self.bwbb_sq_m < 1)
    {
        self.bwbb_sqx = 150 + 60 * self.bwbb_sq;
        self.bwbb_sqy = 220 + 40 * self.bwbb_sq;
        if ((self.bwbb_sq % 2) < 1)
        {
            self.bwbb_sqy = level.bwbb_z - self.bwbb_sqy;
        }
    }
    self.bwbb_d2 = distancesquared(self.origin, self.bwbb_ld.origin);
    // next think: far computers think less often
    self.bwbb_iv = level.bwbb_near_ms;
    if (self.bwbb_d2 > level.bwbb_far_u * level.bwbb_far_u)
    {
        self.bwbb_iv = level.bwbb_far_ms;
    }
    if (!self.bwbb_full)
    {
        self.bwbb_iv = self.bwbb_iv * 2;
    }
    self.bwbb_next = gettime() + self.bwbb_iv + randomint(120);
    // moving at all since last think (stuck check)
    if (distancesquared(self.origin, self.bwbb_last) < 400)
    {
        self.bwbb_still = self.bwbb_still + self.bwbb_iv;
    }
    else
    {
        self.bwbb_still = level.bwbb_z;
    }
    self.bwbb_last = self.origin;
    if (isdefined(self.health) && isdefined(self.maxhealth))
    {
        self.bwbb_dw_hp = self.health;
        self.bwbb_dw_mx = self.maxhealth;
        level.bwbb_k_hp[self.bwbb_s] = "" + self.health + "/" + self.maxhealth;
        level.bwbb_k_where[self.bwbb_s] = "" + int(sqrt(self.bwbb_d2)) + " from its leader";
    }
    if (isdefined(self.bwc_rev_for))
    {
        return;   // computers.gsc is reviving with it
    }
    // regen (SIM perk) every think
    self.bwbb_rg = level.bwbb_regen[self.bwbb_s] + level.bwbb_comp_regen;
    if (self.bwbb_rg >= 1 && isdefined(self.health) && isdefined(self.maxhealth) && self.health < self.maxhealth)
    {
        self.health = self.health + int(self.bwbb_rg * self.bwbb_iv / 1000) + 1;
        if (self.health > self.maxhealth)
        {
            self.health = self.maxhealth;
        }
    }
    // one radius query: counts and picks for this think
    self.bwbb_sight = level.bwbb_N[self.bwbb_pp]["sight"];
    if (self.bwbb_pers == "hothead")
    {
        self.bwbb_sight = int(self.bwbb_sight * 1.2);
    }
    self bwbb_scan();
    // 1. unstuck: hardly moved for N s while away from its leader and not fighting
    if (level.bwbb_N[self.bwbb_pp]["uns_on"] >= 1 && self.bwbb_still >= level.bwbb_N[self.bwbb_pp]["uns_s"] * 1000 && self.bwbb_d2 > 62500 && self.bwbb_n2 < 1)
    {
        if (self bwbb_jump(170, randomint(161) - 80))
        {
            level.bwbb_stuck[self.bwbb_s] = level.bwbb_stuck[self.bwbb_s] + 1;
            level.bwbb_n_stuck = level.bwbb_n_stuck + 1;
            return;
        }
    }
    // 2. follow loosely: further than its own follow distance (+ humanness looseness) for 4 s, not fighting
    self.bwbb_fd = level.bwbb_N[self.bwbb_pp]["fol_d"] + self.bwbb_loose + 100;
    self.bwbb_fd = self.bwbb_fd + self.bwbb_sqx;
    if (level.bwbb_N[self.bwbb_pp]["fol_on"] >= 1 && self.bwbb_d2 > self.bwbb_fd * self.bwbb_fd && self.bwbb_n2 < 1)
    {
        self.bwbb_away = self.bwbb_away + self.bwbb_iv;
        // like a player: walk back first (move bundle, when switched on); the jump below is the backup after 4 s
        self.bwbb_goal = self.bwbb_ld.origin - anglestoforward((level.bwbb_z, self.bwbb_ld.angles[1], level.bwbb_z)) * (100 + self.bwbb_loose) + anglestoright((level.bwbb_z, self.bwbb_ld.angles[1], level.bwbb_z)) * (randomint(161) - 80);
        self.bwbb_goal_t = gettime();
        self.bwbb_goal_kind = "follow";
        if (self.bwbb_away >= 4000)
        {
            self.bwbb_away = level.bwbb_z;
            if (self bwbb_jump(150 + randomint(80) + self.bwbb_sqx, randomint(201) - 100 + self.bwbb_sqy))
            {
                return;
            }
        }
    }
    else
    {
        self.bwbb_away = level.bwbb_z;
    }
    if (self bwbb_hazard_check(self.bwbb_ld))
    {
        return;
    }
    if (!self.bwbb_full)
    {
        return;   // lite brain stops here
    }
    // 3. retreat when hurt with zombies close (careful ones earlier, BO3 hurt_fraction)
    self.bwbb_rhp = level.bwbb_N[self.bwbb_pp]["ret_hp"];
    if (self.bwbb_pers == "careful")
    {
        self.bwbb_rhp = self.bwbb_rhp + 15;
    }
    if (level.bwbb_N[self.bwbb_pp]["ret_on"] >= 1 && isdefined(self.health) && isdefined(self.maxhealth) && self.maxhealth >= 1 && self.health * 100 < self.maxhealth * self.bwbb_rhp && self.bwbb_n3 >= level.bwbb_N[self.bwbb_pp]["ret_n"])
    {
        if (!isdefined(self.bwbb_ret_ok) || gettime() >= self.bwbb_ret_ok)
        {
            if (self bwbb_jump(120, randomint(121) - 60))
            {
                self.bwbb_ret_ok = gettime() + 6000;
                level.bwbb_n_ret = level.bwbb_n_ret + 1;
                self bwbb_chat("retreat");
                return;
            }
        }
    }
    // 4. avoid trains: a crowd around it -> out to the leader's side (hotheads stand more)
    self.bwbb_kn = level.bwbb_N[self.bwbb_pp]["kite_n"];
    if (self.bwbb_pers == "hothead")
    {
        self.bwbb_kn = self.bwbb_kn + 2;
    }
    if (level.bwbb_N[self.bwbb_pp]["kite_on"] >= 1 && self.bwbb_nk >= self.bwbb_kn)
    {
        if (!isdefined(self.bwbb_kite_ok) || gettime() >= self.bwbb_kite_ok)
        {
            self.bwbb_side = 160;
            if (randomint(2) < 1)
            {
                self.bwbb_side = int("-160");
            }
            if (self bwbb_jump(60, self.bwbb_side))
            {
                self.bwbb_kite_ok = gettime() + 8000;
                level.bwbb_n_kite = level.bwbb_n_kite + 1;
                return;
            }
        }
    }
    // 5. Easter egg step running: keep out of the players' way
    if (level.bwbb_N[self.bwbb_pp]["ee_on"] >= 1 && issubstr(getdvar("bw_ee_state"), "step") && self.bwbb_d2 < level.bwbb_N[self.bwbb_pp]["ee_r"] * level.bwbb_N[self.bwbb_pp]["ee_r"])
    {
        if (self bwbb_jump(level.bwbb_N[self.bwbb_pp]["ee_r"] + 60, randomint(121) - 60))
        {
            level.bwbb_n_ee = level.bwbb_n_ee + 1;
        }
    }
    // 6. target choice after a (humanised) reaction delay; none during the round-start pause
    if (gettime() >= self.bwbb_idle_until && isdefined(self.bwbb_pick) && (!isdefined(self.favoriteenemy) || self.favoriteenemy != self.bwbb_pick))
    {
        if (!isdefined(self.bwbb_tw) || self.bwbb_tw != self.bwbb_pick)
        {
            self.bwbb_rx = level.bwbb_N[self.bwbb_pp]["react"];
            self.bwbb_tw = self.bwbb_pick;
            self.bwbb_tw_at = gettime() + self.bwbb_rx + randomint(int(self.bwbb_rx * self.bwbb_hum / 100) + 1);
        }
    }
    // 7. power-ups near it go to the nearest player
    if (level.bwbb_N[self.bwbb_pp]["pu_on"] >= 1 && level.bwbb_pus.size >= 1)
    {
        self bwbb_powerups();
    }
    // 8. explore a little when calm (humanness), only a goal for the optional move file
    if (level.bwbb_N[self.bwbb_pp]["exp_on"] >= 1 && self.bwbb_n2 < 1 && randomint(100) < level.bwbb_N[self.bwbb_pp]["exp_pct"] * self.bwbb_hum / 100)
    {
        self.bwbb_goal = self.bwbb_ld.origin + (randomint(601) - 300, randomint(601) - 300, level.bwbb_z);
        self.bwbb_goal_t = gettime();
        self.bwbb_goal_kind = "explore";
        level.bwbb_n_exp = level.bwbb_n_exp + 1;
    }
    else if (level.bwbb_N[self.bwbb_pp]["strafe"] >= 1 && isdefined(self.bwbb_pick) && isdefined(self.bwbb_pick.origin))
    {
        // strafe goal beside its target (move file only)
        self.bwbb_goal = self.origin + anglestoright((level.bwbb_z, self.angles[1], level.bwbb_z)) * (randomint(161) - 80);
        self.bwbb_goal_t = gettime();
        self.bwbb_goal_kind = "strafe";
    }
    // 9. buying, every 2nd think
    if (level.bwbb_N[self.bwbb_pp]["buy_on"] >= 1 && (self.bwbb_thinks % 2) < 1)
    {
        self bwbb_buy();
    }
}

// self = computer: nearest / most dangerous / nearest-to-host enemy, and crowd counts (n2 within 200, n3 within 300,
// nk within kite_r)
bwbb_scan()
{
    self.bwbb_pick = undefined;
    self.bwbb_pbest = undefined;
    self.bwbb_n2 = level.bwbb_z;
    self.bwbb_n3 = level.bwbb_z;
    self.bwbb_nk = level.bwbb_z;
    self.bwbb_kr2 = level.bwbb_N[self.bwbb_pp]["kite_r"] * level.bwbb_N[self.bwbb_pp]["kite_r"];
    self.bwbb_tg = level.bwbb_N[self.bwbb_pp]["tgt"];
    self.bwbb_r = self.bwbb_sight;
    if (self.bwbb_r < 320)
    {
        self.bwbb_r = 320;
    }
    self.bwbb_arr = getaiarrayinradius(self.origin, self.bwbb_r);
    for (self.bwbb_ai = level.bwbb_z; self.bwbb_ai < self.bwbb_arr.size; self.bwbb_ai++)
    {
        self.bwbb_en = self.bwbb_arr[self.bwbb_ai];
        if (!isdefined(self.bwbb_en) || !isalive(self.bwbb_en) || isdefined(self.bwbb_en.bwc_slot) || !isdefined(self.bwbb_en.origin))
        {
            continue;
        }
        if (isdefined(self.team) && isdefined(self.bwbb_en.team) && self.bwbb_en.team == self.team)
        {
            continue;
        }
        self.bwbb_ed = distancesquared(self.origin, self.bwbb_en.origin);
        if (self.bwbb_ed < 40000)
        {
            self.bwbb_n2 = self.bwbb_n2 + 1;
        }
        if (self.bwbb_ed < 90000)
        {
            self.bwbb_n3 = self.bwbb_n3 + 1;
        }
        if (self.bwbb_ed < self.bwbb_kr2)
        {
            self.bwbb_nk = self.bwbb_nk + 1;
        }
        if (self.bwbb_ed > self.bwbb_sight * self.bwbb_sight)
        {
            continue;
        }
        // score: lower is better
        self.bwbb_sc = self.bwbb_ed;
        if (self.bwbb_tg == 2 && isdefined(self.bwbb_en.maxhealth))
        {
            self.bwbb_sc = level.bwbb_z - self.bwbb_en.maxhealth * 1000 + self.bwbb_ed / 1000;
        }
        else if (self.bwbb_tg == 3)
        {
            self.bwbb_sc = distancesquared(self.bwbb_en.origin, self.bwbb_ld.origin);
        }
        if (!isdefined(self.bwbb_pbest) || self.bwbb_sc < self.bwbb_pbest)
        {
            self.bwbb_pbest = self.bwbb_sc;
            self.bwbb_pick = self.bwbb_en;
        }
    }
}

// self = computer: teleport onto the navmesh near its leader (back units behind, side units to the right)
bwbb_jump(back, side)
{
    self.bwbb_jb = back;
    self.bwbb_js = side;
    if (isdefined(self.bwbb_tp_ok) && gettime() < self.bwbb_tp_ok)
    {
        return level.bwbb_z;
    }
    self.bwbb_jf = anglestoforward((level.bwbb_z, self.bwbb_ld.angles[1], level.bwbb_z));
    self.bwbb_jr = anglestoright((level.bwbb_z, self.bwbb_ld.angles[1], level.bwbb_z));
    self.bwbb_jw = self.bwbb_ld.origin - self.bwbb_jf * self.bwbb_jb + self.bwbb_jr * self.bwbb_js;
    self.bwbb_jv = getclosestpointonnavmesh(self.bwbb_jw);
    if (!isdefined(self.bwbb_jv) || abs(self.bwbb_jv[2] - self.bwbb_ld.origin[2]) > 140 || distancesquared(self.bwbb_jv, self.bwbb_jw) > 40000)
    {
        self.bwbb_jv = getclosestpointonnavmesh(self.bwbb_ld.origin);
    }
    if (!isdefined(self.bwbb_jv))
    {
        return level.bwbb_z;
    }
    self.bwbb_jv = self.bwbb_jv + (level.bwbb_z, level.bwbb_z, 8);
    self.bwbb_tp_ok = gettime() + 1500;
    self.bwc_tp_ok = gettime() + 1500;   // computers.gsc: no second catch-up right after ours
    self forceteleport(self.bwbb_jv, (level.bwbb_z, self.bwbb_ld.angles[1], level.bwbb_z));
    self.bwc_last_pos = self.bwbb_jv;
    self.bwbb_last = self.bwbb_jv;
    self.bwbb_still = level.bwbb_z;
    level.bwbb_n_tp = level.bwbb_n_tp + 1;
    return 1;
}

// pending targets -> .favoriteenemy (own thread, like computers.gsc bw_comp_focus)
bwbb_apply_targets()
{
    for (level.bwbb_ti = level.bwbb_z; level.bwbb_ti < level.bwbb_list.size; level.bwbb_ti++)
    {
        level.bwbb_t = level.bwbb_list[level.bwbb_ti];
        if (!isdefined(level.bwbb_t) || !isalive(level.bwbb_t) || !isdefined(level.bwbb_t.bwbb_tw))
        {
            continue;
        }
        if (gettime() < level.bwbb_t.bwbb_tw_at)
        {
            continue;
        }
        if (isalive(level.bwbb_t.bwbb_tw) && !isdefined(level.bwbb_t.bwc_rev_for))
        {
            level.bwbb_t.favoriteenemy = level.bwbb_t.bwbb_tw;
            level.bwbb_n_tgt = level.bwbb_n_tgt + 1;
        }
        level.bwbb_t.bwbb_tw = undefined;
    }
}

// ---------------------------------------------------------------- power-ups
bwbb_pu_watch()
{
    level endon(#"game_ended");
    for (;;)
    {
        level waittill(#"powerup_dropped", e_powerup);
        if (isdefined(e_powerup))
        {
            level.bwbb_pus[level.bwbb_pus.size] = e_powerup;
        }
    }
}

// self = computer: a power-up within pu_r is carried to the nearest player (who then picks it up)
bwbb_powerups()
{
    self.bwbb_keep = [];
    self.bwbb_pr2 = level.bwbb_N[self.bwbb_pp]["pu_r"] * level.bwbb_N[self.bwbb_pp]["pu_r"];
    for (self.bwbb_ui = level.bwbb_z; self.bwbb_ui < level.bwbb_pus.size; self.bwbb_ui++)
    {
        self.bwbb_u = level.bwbb_pus[self.bwbb_ui];
        if (!isdefined(self.bwbb_u) || !isdefined(self.bwbb_u.origin))
        {
            continue;
        }
        if (distancesquared(self.bwbb_u.origin, self.origin) > self.bwbb_pr2 || isdefined(self.bwbb_u.bwbb_taken))
        {
            self.bwbb_keep[self.bwbb_keep.size] = self.bwbb_u;
            continue;
        }
        self.bwbb_u.bwbb_taken = 1;
        self.bwbb_goal = self.bwbb_u.origin;
        self.bwbb_goal_t = gettime();
        self.bwbb_goal_kind = "powerup";
        self.bwbb_to = undefined;
        self.bwbb_tod = undefined;
        for (self.bwbb_uj = level.bwbb_z; self.bwbb_uj < level.players.size; self.bwbb_uj++)
        {
            self.bwbb_up = level.players[self.bwbb_uj];
            if (isdefined(self.bwbb_up) && isalive(self.bwbb_up) && isdefined(self.bwbb_up.origin))
            {
                self.bwbb_ux = distancesquared(self.bwbb_up.origin, self.origin);
                if (!isdefined(self.bwbb_tod) || self.bwbb_ux < self.bwbb_tod)
                {
                    self.bwbb_tod = self.bwbb_ux;
                    self.bwbb_to = self.bwbb_up;
                }
            }
        }
        if (isdefined(self.bwbb_to))
        {
            self.bwbb_u.origin = self.bwbb_to.origin + (level.bwbb_z, level.bwbb_z, 20);
            level.bwbb_n_pu = level.bwbb_n_pu + 1;
            self bwbb_chat("powerup");
        }
    }
    level.bwbb_pus = self.bwbb_keep;
}

// ---------------------------------------------------------------- buying (self = computer)
bwbb_buy()
{
    self.bwbb_bs = self.bwbb_s;
    self.bwbb_room = level.bwbb_wal[self.bwbb_bs] - level.bwbb_N[self.bwbb_pp]["keep"];
    self.bwbb_lim = level.bwbb_N[self.bwbb_pp]["lim"] - level.bwbb_spent_r[self.bwbb_bs];
    if (self.bwbb_lim < self.bwbb_room)
    {
        self.bwbb_room = self.bwbb_lim;
    }
    self.bwbb_rnd = 1;
    if (isdefined(level.round_number))
    {
        self.bwbb_rnd = level.round_number;
    }
    // doors (REAL), every 4th think
    if (level.bwbb_N[self.bwbb_pp]["b_door"] >= 1 && self.bwbb_rnd >= level.bwbb_door_from && (self.bwbb_thinks % 4) < 1)
    {
        if (self bwbb_door(self.bwbb_room))
        {
            return;
        }
    }
    if (self.bwbb_room < 1)
    {
        return;
    }
    // perks in the profile's order (SIM buffs)
    if (level.bwbb_N[self.bwbb_pp]["b_perk"] >= 1 && level.bwbb_nown[self.bwbb_bs] < level.bwbb_max_perks)
    {
        self.bwbb_order = level.bwbb_PP[self.bwbb_pp];
        for (self.bwbb_oi = level.bwbb_z; self.bwbb_oi < self.bwbb_order.size; self.bwbb_oi++)
        {
            self.bwbb_pid = self.bwbb_order[self.bwbb_oi];
            if (!isdefined(level.bwbb_perk[self.bwbb_pid]) || issubstr(level.bwbb_owned[self.bwbb_bs], "|" + self.bwbb_pid + "|"))
            {
                continue;
            }
            self.bwbb_cost = int(level.bwbb_perk[self.bwbb_pid][2]);
            if (self.bwbb_cost > self.bwbb_room)
            {
                return;   // saves up for the next one in its order, like BO3 ordered_perk_errand
            }
            self bwbb_pay(self.bwbb_cost);
            self bwbb_give_perk(self.bwbb_pid);
            level.bwbb_n_perk = level.bwbb_n_perk + 1;
            self bwbb_chat("perk_bought");
            return;
        }
    }
    // wall gun tiers (SIM damage), as rounds go up
    if (level.bwbb_N[self.bwbb_pp]["b_wall"] >= 1 && level.bwbb_wtier[self.bwbb_bs] < level.bwbb_nwall)
    {
        self.bwbb_wt = level.bwbb_wall[level.bwbb_wtier[self.bwbb_bs] + 1];
        if (self.bwbb_rnd >= int(self.bwbb_wt[3]) && int(self.bwbb_wt[1]) <= self.bwbb_room)
        {
            self bwbb_pay(int(self.bwbb_wt[1]));
            level.bwbb_wtier[self.bwbb_bs] = level.bwbb_wtier[self.bwbb_bs] + 1;
            level.bwbb_dmgb[self.bwbb_bs] = level.bwbb_dmgb[self.bwbb_bs] + int(self.bwbb_wt[2]);
            level.bwbb_n_wall = level.bwbb_n_wall + 1;
            return;
        }
    }
    // Pack-a-Punch (SIM x pap_mult %)
    if (level.bwbb_N[self.bwbb_pp]["b_pap"] >= 1 && level.bwbb_pap[self.bwbb_bs] < 1 && self.bwbb_rnd >= level.bwbb_pap_from && level.bwbb_pap_cost <= self.bwbb_room)
    {
        self bwbb_pay(level.bwbb_pap_cost);
        level.bwbb_pap[self.bwbb_bs] = 1;
        level.bwbb_n_pap = level.bwbb_n_pap + 1;
        self bwbb_chat("pap");
        return;
    }
    // box: only when rich (SIM: a free perk it lacks, else +5 % damage)
    if (level.bwbb_N[self.bwbb_pp]["b_box"] >= 1 && level.bwbb_box_cost <= self.bwbb_room && level.bwbb_wal[self.bwbb_bs] >= level.bwbb_box_rich)
    {
        self bwbb_pay(level.bwbb_box_cost);
        level.bwbb_n_box = level.bwbb_n_box + 1;
        level.bwbb_dmgb[self.bwbb_bs] = level.bwbb_dmgb[self.bwbb_bs] + 5;
    }
}

bwbb_pay(cost)
{
    self.bwbb_pc = cost;
    level.bwbb_wal[self.bwbb_s] = level.bwbb_wal[self.bwbb_s] - self.bwbb_pc;
    level.bwbb_spent[self.bwbb_s] = level.bwbb_spent[self.bwbb_s] + self.bwbb_pc;
    level.bwbb_spent_r[self.bwbb_s] = level.bwbb_spent_r[self.bwbb_s] + self.bwbb_pc;
    level.bwbb_n_spent = level.bwbb_n_spent + self.bwbb_pc;
}

// SIM perk effects: health (% more max health), damage (% harder hits), regen (health a second), revive (ms faster squad revives)
bwbb_give_perk(pid)
{
    self.bwbb_gp = pid;
    level.bwbb_owned[self.bwbb_s] = level.bwbb_owned[self.bwbb_s] + self.bwbb_gp + "|";
    level.bwbb_nown[self.bwbb_s] = level.bwbb_nown[self.bwbb_s] + 1;
    self.bwbb_fx = level.bwbb_perk[self.bwbb_gp][3];
    self.bwbb_fv = int(level.bwbb_perk[self.bwbb_gp][4]);
    if (self.bwbb_fx == "damage")
    {
        level.bwbb_dmgb[self.bwbb_s] = level.bwbb_dmgb[self.bwbb_s] + self.bwbb_fv;
    }
    else if (self.bwbb_fx == "regen")
    {
        level.bwbb_regen[self.bwbb_s] = level.bwbb_regen[self.bwbb_s] + self.bwbb_fv;
    }
    else if (self.bwbb_fx == "revive")
    {
        level.bwbb_revb = level.bwbb_revb + self.bwbb_fv;
    }
    else if (self.bwbb_fx == "health")
    {
        self.bwbb_hv = self.bwbb_fv;
        self thread bwbb_more_health();   // own thread: a refused maxhealth write stops only this
    }
}

bwbb_more_health()
{
    if (!isdefined(self.maxhealth) || self.maxhealth < 1)
    {
        return;
    }
    self.maxhealth = int(self.maxhealth * (100 + self.bwbb_hv) / 100);
    self.health = self.maxhealth;
}

// self = computer: the closed door nearest it (within 160) opens; wallet | host | free pays. 1 = opened
bwbb_door(room)
{
    self.bwbb_droom = room;
    if (!isdefined(level.a_s_doorbuys))
    {
        return level.bwbb_z;
    }
    self.bwbb_db = undefined;
    self.bwbb_dbd = 25600;
    self.bwbb_dk = getarraykeys(level.a_s_doorbuys);
    for (self.bwbb_di = level.bwbb_z; self.bwbb_di < self.bwbb_dk.size; self.bwbb_di++)
    {
        self.bwbb_ds = level.a_s_doorbuys[self.bwbb_dk[self.bwbb_di]];
        if (!isdefined(self.bwbb_ds) || !isdefined(self.bwbb_ds.interact) || istrue(self.bwbb_ds.interact.b_doorbuy_opened))
        {
            continue;
        }
        self.bwbb_dp = self.bwbb_ds.origin;
        if (isdefined(self.bwbb_ds.interact.origin))
        {
            self.bwbb_dp = self.bwbb_ds.interact.origin;
        }
        self.bwbb_dx = distancesquared(self.bwbb_dp, self.origin);
        if (self.bwbb_dx < self.bwbb_dbd)
        {
            self.bwbb_dbd = self.bwbb_dx;
            self.bwbb_db = self.bwbb_ds;
        }
    }
    if (!isdefined(self.bwbb_db) || (isdefined(self.bwbb_db.bwbb_next) && gettime() < self.bwbb_db.bwbb_next))
    {
        return level.bwbb_z;
    }
    self.bwbb_db.bwbb_next = gettime() + 4000;
    self.bwbb_dc = level.bwbb_z;
    if (isdefined(self.bwbb_db.script_cost))
    {
        self.bwbb_dc = int(self.bwbb_db.script_cost);
    }
    if (level.bwbb_door_pay == "wallet" && self.bwbb_dc >= 1)
    {
        if (self.bwbb_dc > self.bwbb_droom)
        {
            return level.bwbb_z;
        }
        self bwbb_pay(self.bwbb_dc);
    }
    else if (level.bwbb_door_pay == "host" && self.bwbb_dc >= 1)
    {
        self.bwbb_have = level.bwbb_host currency::get_currency_amount(#"essence");
        if (!isdefined(self.bwbb_have) || self.bwbb_have < self.bwbb_dc)
        {
            return level.bwbb_z;
        }
        level.bwbb_host currency::sub_currency_amount(#"essence", self.bwbb_dc);
    }
    self.bwbb_db.script_cost = level.bwbb_z;
    self.bwbb_db.interact thread doorbuy::doorbuy_used(level.bwbb_host);
    level.bwbb_n_door = level.bwbb_n_door + 1;
    self bwbb_chat("door");
    return 1;
}

// ---------------------------------------------------------------- damage + kills
// self = the zombie hit: a computer's hit is scaled by its profile, its buffs and Pack-a-Punch; humanness misses graze
bwbb_on_damage(dmg_struct)
{
    if (!isdefined(level.bwbb_was_on) || !level.bwbb_was_on)
    {
        return level.bwbb_neg;
    }
    self.bwbb_ds = dmg_struct;
    if (!isdefined(self.bwbb_ds) || !isdefined(self.bwbb_ds.idamage) || !isdefined(self.bwbb_ds.eattacker))
    {
        return level.bwbb_neg;
    }
    self.bwbb_da = self.bwbb_ds.eattacker;
    if (!isdefined(self.bwbb_da.bwbb_p) || isplayer(self.bwbb_da))
    {
        return level.bwbb_neg;
    }
    self.bwbb_dpp = self.bwbb_da.bwbb_p;
    self.bwbb_miss = level.bwbb_N[self.bwbb_dpp]["miss"] * self.bwbb_da.bwbb_hum / 50;
    if (randomint(100) < self.bwbb_miss)
    {
        level.bwbb_n_miss = level.bwbb_n_miss + 1;
        return 1;
    }
    self.bwbb_pct = level.bwbb_N[self.bwbb_dpp]["dmg"] + level.bwbb_dmgb[self.bwbb_da.bwbb_s];
    if (level.bwbb_pap[self.bwbb_da.bwbb_s] >= 1)
    {
        self.bwbb_pct = int(self.bwbb_pct * level.bwbb_pap_mult / 100);
    }
    if (self.bwbb_pct == 100)
    {
        return level.bwbb_neg;
    }
    self.bwbb_out = int(self.bwbb_ds.idamage * self.bwbb_pct / 100);
    if (self.bwbb_out < 1)
    {
        self.bwbb_out = 1;
    }
    return self.bwbb_out;
}

// every tick: a computer we knew that is gone (undefined) or dead is reported once, from the per-slot records
bwbb_leavers()
{
    if (!isdefined(level.bwbb_k_ent))
    {
        return;
    }
    level.bwbb_lk = getarraykeys(level.bwbb_k_ent);
    for (level.bwbb_li2 = level.bwbb_z; level.bwbb_li2 < level.bwbb_lk.size; level.bwbb_li2++)
    {
        level.bwbb_ls = level.bwbb_lk[level.bwbb_li2];
        level.bwbb_le = level.bwbb_k_ent[level.bwbb_ls];
        if (isdefined(level.bwbb_le) && isalive(level.bwbb_le))
        {
            continue;
        }
        level.bwbb_lt = "Bot brain: computer " + level.bwbb_ls + " left the match after " + int((gettime() - level.bwbb_k_born[level.bwbb_ls]) / 1000) + " s (last think: health " + level.bwbb_k_hp[level.bwbb_ls] + ", " + level.bwbb_k_where[level.bwbb_ls] + ")";
        if (level.bwbb_k_kill[level.bwbb_ls] != "")
        {
            level.bwbb_lt = level.bwbb_lt + ", " + level.bwbb_k_kill[level.bwbb_ls];
        }
        else if (isdefined(level.bwbb_le))
        {
            level.bwbb_lt = level.bwbb_lt + ", dead without a kill event";
        }
        else
        {
            level.bwbb_lt = level.bwbb_lt + ", entity REMOVED (deleted, no kill event: cleanup / despawn?)";
        }
        bwbb_say(level.bwbb_lt);
        level.bwbb_k_ent[level.bwbb_ls] = undefined;
    }
}

bwbb_set_hp()
{
    wait 0.5;
    if (!isdefined(self) || !isalive(self) || !isdefined(self.maxhealth))
    {
        return;
    }
    level.bwbb_step = "about to set health " + level.bwbb_comp_hp + " on computer " + self.bwbb_s + " (was " + self.maxhealth + ")";
    bwbb_say("STEP " + level.bwbb_step);
    self.maxhealth = level.bwbb_comp_hp;
    self.health = level.bwbb_comp_hp;
    level.bwbb_step = "health set on computer " + self.bwbb_s;
}

// self = the AI that died
bwbb_on_kill(params)
{
    if (!isdefined(level.bwbb_was_on) || !level.bwbb_was_on)
    {
        return;
    }
    if (isdefined(self.bwbb_p) && isdefined(self.bwbb_s))
    {
        self.bwbb_kill_by = "?";
        self.bwbb_kill_mod = "";
        if (isdefined(params) && isdefined(params.eattacker) && isdefined(params.eattacker.classname))
        {
            self.bwbb_kill_by = "" + params.eattacker.classname;
        }
        if (isdefined(params) && isdefined(params.smeansofdeath))
        {
            self.bwbb_kill_mod = "" + params.smeansofdeath;
        }
        level.bwbb_k_kill[self.bwbb_s] = "killed by " + self.bwbb_kill_by + " " + self.bwbb_kill_mod;
        level.bwbb_dead[self.bwbb_s] = level.bwbb_dead[self.bwbb_s] + 1;
        level.bwbb_n_dead = level.bwbb_n_dead + 1;
        self bwbb_chat("computer_down");
        return;
    }
    if (!isdefined(params) || !isdefined(params.eattacker) || !isdefined(params.eattacker.bwbb_s))
    {
        return;
    }
    level.bwbb_wal[params.eattacker.bwbb_s] = level.bwbb_wal[params.eattacker.bwbb_s] + level.bwbb_kill_pts;
}

// ---------------------------------------------------------------- chat (self = computer)
bwbb_chat(ev)
{
    self.bwbb_cev = ev;
    if (!isdefined(self.bwbb_p) || level.bwbb_N[self.bwbb_p]["chat_on"] < 1)
    {
        return;
    }
    if (gettime() < level.bwbb_chat_next || (isdefined(self.bwbb_chat_next) && gettime() < self.bwbb_chat_next))
    {
        return;
    }
    self.bwbb_cpct = level.bwbb_N[self.bwbb_p]["chat_pct"];
    if (self.bwbb_pers == "chatty")
    {
        self.bwbb_cpct = self.bwbb_cpct * 2;
    }
    else if (self.bwbb_pers == "quiet")
    {
        self.bwbb_cpct = int(self.bwbb_cpct / 2);
    }
    if (self.bwbb_cev != "joined" && randomint(100) >= self.bwbb_cpct)
    {
        return;
    }
    level.bwbb_chat_next = gettime() + level.bwbb_chat_gcd;
    self.bwbb_chat_next = gettime() + level.bwbb_chat_cd;
    // the hero's own line (Voice Maker data) first, else the profile-wide lines
    self.bwbb_line = "";
    if (isdefined(self.bwc_hero))
    {
        self.bwbb_hl = bwbb_s("hv_" + self.bwc_hero + "_" + self.bwbb_cev, "");
        if (self.bwbb_hl != "")
        {
            self.bwbb_ha = strtok(self.bwbb_hl, "~");
            self.bwbb_line = self.bwbb_ha[randomint(self.bwbb_ha.size)];
        }
    }
    if (self.bwbb_line == "")
    {
        self.bwbb_ha = level.bwbb_CH[self.bwbb_cev];
        if (!isdefined(self.bwbb_ha) || self.bwbb_ha.size < 1)
        {
            return;
        }
        self.bwbb_who = "Computer " + self.bwbb_s;
        if (isdefined(self.bwc_name) && self.bwc_name != "")
        {
            self.bwbb_who = self.bwc_name;
        }
        else if (isdefined(self.bwbb_hname) && self.bwbb_hname != "")
        {
            self.bwbb_who = self.bwbb_hname;
        }
        self.bwbb_line = self.bwbb_who + ": " + self.bwbb_ha[randomint(self.bwbb_ha.size)];
    }
    level.bwbb_n_chat = level.bwbb_n_chat + 1;
    bwbb_say(self.bwbb_line);
    if (level.bwbb_chat_screen >= 1)
    {
        for (self.bwbb_ci = level.bwbb_z; self.bwbb_ci < level.players.size; self.bwbb_ci++)
        {
            if (isdefined(level.players[self.bwbb_ci]) && isplayer(level.players[self.bwbb_ci]))
            {
                level.players[self.bwbb_ci] iprintln("^5" + self.bwbb_line);
            }
        }
    }
    self.bwbb_snd = level.bwbb_CS[self.bwbb_cev];
    if (isdefined(self.bwbb_snd) && self.bwbb_snd != "")
    {
        level notify(#"bw_snd_play", self.bwbb_snd);   // Sound Maker hooks play the slot (when its switch is on)
    }
}

// own copy of the menu's ring buffer writer (bw_bots_msg_seq + bw_bots_msg_<seq % 32>), no cross-file call
bwbb_say(message)
{
    level.bwbb_msg = message;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    level.bwbb_seq = level.bw_bots_message_seq;
    setdvar("bw_bots_msg_" + (level.bwbb_seq % 32), "" + level.bwbb_seq + "|" + level.bwbb_msg);
    setdvar("bw_bots_msg_seq", "" + level.bwbb_seq);
    setdvar("bw_bots_msg", "" + level.bwbb_seq + "|" + level.bwbb_msg);
}

// ---------------------------------------------------------------- HUD cards + results file
bwbb_publish()
{
    level.bwbb_hud = "";
    for (level.bwbb_hi = level.bwbb_z; level.bwbb_hi < level.bwbb_list.size; level.bwbb_hi++)
    {
        level.bwbb_h = level.bwbb_list[level.bwbb_hi];
        if (!isdefined(level.bwbb_h.bwbb_s))
        {
            continue;
        }
        level.bwbb_hs = level.bwbb_h.bwbb_s;
        level.bwbb_hud = level.bwbb_hud + level.bwbb_hs + "," + level.bwbb_h.bwbb_p + "," + level.bwbb_spent[level.bwbb_hs] + "," + level.bwbb_stuck[level.bwbb_hs] + "," + level.bwbb_dead[level.bwbb_hs] + "," + level.bwbb_rev[level.bwbb_hs] + ";";
    }
    if (!isdefined(level.bwbb_last_hud) || level.bwbb_last_hud != level.bwbb_hud)
    {
        level.bwbb_last_hud = level.bwbb_hud;
        setdvar("bw_bb_hud", level.bwbb_hud);
    }
    level.bwbb_dbg = "n=" + level.bwbb_list.size + " think=" + level.bwbb_n_think + " tp=" + level.bwbb_n_tp + " stuck=" + level.bwbb_n_stuck + " ret=" + level.bwbb_n_ret + " kite=" + level.bwbb_n_kite + " tgt=" + level.bwbb_n_tgt + " door=" + level.bwbb_n_door + " perk=" + level.bwbb_n_perk + " pu=" + level.bwbb_n_pu + " stall=" + level.bwbb_n_stall;
    if (isdefined(level.bwbb_step))
    {
        level.bwbb_dbg = level.bwbb_dbg + " | last step: " + level.bwbb_step;
    }
    if (isdefined(level.bwbb_dec))
    {
        level.bwbb_dbg = level.bwbb_dbg + " | decided: " + level.bwbb_dec;
    }
    setdvar("bw_bb_dbg", level.bwbb_dbg);
}

bwbb_results()
{
    level.bwbb_rs = "";
    level.bwbb_rk = getarraykeys(level.bwbb_wal);
    for (level.bwbb_ri = level.bwbb_z; level.bwbb_ri < level.bwbb_rk.size; level.bwbb_ri++)
    {
        level.bwbb_rsl = level.bwbb_rk[level.bwbb_ri];
        level.bwbb_rp = 1;
        if (isdefined(level.bwbb_prof[level.bwbb_rsl]))
        {
            level.bwbb_rp = level.bwbb_prof[level.bwbb_rsl];
        }
        level.bwbb_rs = level.bwbb_rs + level.bwbb_rsl + "," + level.bwbb_rp + "," + level.bwbb_rev[level.bwbb_rsl] + "," + level.bwbb_spent[level.bwbb_rsl] + "," + level.bwbb_stuck[level.bwbb_rsl] + "," + level.bwbb_dead[level.bwbb_rsl] + "," + level.bwbb_wal[level.bwbb_rsl] + "," + level.bwbb_nown[level.bwbb_rsl] + "," + level.bwbb_pap[level.bwbb_rsl] + "," + level.bwbb_pers[level.bwbb_rsl] + ";";
    }
    nengine_store_set("blackwing_botbrain_out", "time", "" + gettime());
    nengine_store_set("blackwing_botbrain_out", "round", "" + level.bwbb_round);
    nengine_store_set("blackwing_botbrain_out", "computers", "" + level.bwbb_list.size);
    nengine_store_set("blackwing_botbrain_out", "revives", "" + level.bwbb_n_rev);
    nengine_store_set("blackwing_botbrain_out", "spent", "" + level.bwbb_n_spent);
    nengine_store_set("blackwing_botbrain_out", "deaths", "" + level.bwbb_n_dead);
    nengine_store_set("blackwing_botbrain_out", "stuck", "" + level.bwbb_n_stuck);
    nengine_store_set("blackwing_botbrain_out", "teleports", "" + level.bwbb_n_tp);
    nengine_store_set("blackwing_botbrain_out", "retreats", "" + level.bwbb_n_ret);
    nengine_store_set("blackwing_botbrain_out", "kites", "" + level.bwbb_n_kite);
    nengine_store_set("blackwing_botbrain_out", "targets", "" + level.bwbb_n_tgt);
    nengine_store_set("blackwing_botbrain_out", "misses", "" + level.bwbb_n_miss);
    nengine_store_set("blackwing_botbrain_out", "doors", "" + level.bwbb_n_door);
    nengine_store_set("blackwing_botbrain_out", "perks", "" + level.bwbb_n_perk);
    nengine_store_set("blackwing_botbrain_out", "walls", "" + level.bwbb_n_wall);
    nengine_store_set("blackwing_botbrain_out", "pap", "" + level.bwbb_n_pap);
    nengine_store_set("blackwing_botbrain_out", "box", "" + level.bwbb_n_box);
    nengine_store_set("blackwing_botbrain_out", "powerups", "" + level.bwbb_n_pu);
    nengine_store_set("blackwing_botbrain_out", "ee_steps_aside", "" + level.bwbb_n_ee);
    nengine_store_set("blackwing_botbrain_out", "explore_goals", "" + level.bwbb_n_exp);
    nengine_store_set("blackwing_botbrain_out", "chat", "" + level.bwbb_n_chat);
    nengine_store_set("blackwing_botbrain_out", "stalls", "" + level.bwbb_n_stall);
    nengine_store_set("blackwing_botbrain_out", "thinks", "" + level.bwbb_n_think);
    nengine_store_set("blackwing_botbrain_out", "warn", getdvar("bw_bb_warn"));
    nengine_store_set("blackwing_botbrain_out", "slots", level.bwbb_rs);
    nengine_store_save("blackwing_botbrain_out", "results");
}

// ================================================================ BOT LOOKS (merged in 11-29: Kronos links only 66 GSC files)
// Every computer teammate (up to 71) wears a
// hero instead of BO7's default operator: its Operators-grid pick (bw_comp_pick_<slot>, any slot), else the Bot Brain
// Maker's per-slot pick (store hp_<slot>), else the hero zm_blackwing_computers.gsc rolled (bwc_hero), else a random
// hero from the store's looks pool. Every character on every map (owner 11-16 / 11-22), so no map filter.
// Look, same order as zm_blackwing_heroes.gsc: route A the hero's real BO7 operator skin (only when the AI carries
// operatorcustomization AND dvar bw_bb_looks_skin 1 - unproven on AI), route B setmodel(hero body) - only a body the map loads (hb_ maps field), keeping the zombie head (no detachall).
// It also sets .bwc_hero (the HUD card shows that hero), .bwbb_hname / .bwc_name (chat + cards) and tries .name.
// Hero data: Kronos store kronos\blackwing_botbrain\brain.json, hb_<idx> = "NAME|era|body|skin", looks_rand = pool.
// OFF BY DEFAULT (setmodel on a Forge friendly is unproven in BO7): switch store kronos\blackwing_botbrain_cfg\settings.json
// values.looks = 1, or dvar bw_bb_looks 1 (dvar 0 wins). One log line per computer through the bw_bots_msg ring:
//   "bot N: hero X NAME skin Y applied" | "bot N: hero X NAME fallback body Z" | "... fallback none".
// Kronos rules: no literal 0, values on level / self fields, no calls into our other files, apply in its own thread.

autoexec bwbl_init()
{
    level thread bwbl_main();
}

bwbl_main()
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
    level.bwbl_z = int("0");
    level.bwbl_cfg_on = level.bwbl_z;
    level.bwbl_n = level.bwbl_z;
    level.bwbl_rig = "";
    level.bwbl_rig_body = "host";
    level.bwbl_risky = level.bwbl_z;
    setdvar("bw_bb_looks_gsc", "loaded");
    level.bwbl_cfg = nengine_store_load("blackwing_botbrain_cfg", "settings");
    if (isdefined(level.bwbl_cfg) && level.bwbl_cfg)
    {
        level.bwbl_v = nengine_store_get("blackwing_botbrain_cfg", "looks");
        if (isdefined(level.bwbl_v) && ("" + level.bwbl_v) == "1")
        {
            level.bwbl_cfg_on = 1;
        }
        level.bwbl_v = nengine_store_get("blackwing_botbrain_cfg", "looks_rig");
        if (isdefined(level.bwbl_v))
        {
            level.bwbl_rig = "" + level.bwbl_v;
        }
        level.bwbl_v = nengine_store_get("blackwing_botbrain_cfg", "player_risky");
        if (isdefined(level.bwbl_v) && ("" + level.bwbl_v) == "1")
        {
            level.bwbl_risky = 1;
        }
        level.bwbl_v = nengine_store_get("blackwing_botbrain_cfg", "rig_body");
        if (isdefined(level.bwbl_v))
        {
            level.bwbl_rig_body = "" + level.bwbl_v;
        }
    }
    level.bwbl_pool = [];
    level.bwbl_stand = [];
    level.bwbl_map = "";
    if (isdefined(level.script))
    {
        level.bwbl_map = "" + level.script;
    }
    for (;;)
    {
        wait 1;
        if (!bwbl_is_on())
        {
            continue;
        }
        if (!isdefined(level.bwbl_loaded))
        {
            // the store is read only once this is switched on
            level.bwbl_loaded = nengine_store_load("blackwing_botbrain", "brain");
            if (isdefined(level.bwbl_loaded) && level.bwbl_loaded)
            {
                level.bwbl_v = nengine_store_get("blackwing_botbrain", "looks_rand");
                if (isdefined(level.bwbl_v))
                {
                    level.bwbl_pool = strtok("" + level.bwbl_v, ",");
                }
                // hero bodies this map loads (stand-ins for a hero whose own body is not on this map)
                level.bwbl_v = nengine_store_get("blackwing_botbrain", "lbody_" + level.bwbl_map);
                if (!isdefined(level.bwbl_v))
                {
                    level.bwbl_v = nengine_store_get("blackwing_botbrain", "lbody_any");
                }
                if (isdefined(level.bwbl_v))
                {
                    level.bwbl_stand = strtok("" + level.bwbl_v, ",");
                }
            }
            else
            {
                level.bwbl_loaded = level.bwbl_z;
            }
            setdvar("bw_bb_looks_gsc", "on, store=" + level.bwbl_loaded + " pool=" + level.bwbl_pool.size + " stand-ins on " + level.bwbl_map + "=" + level.bwbl_stand.size);
        }
        level bwbl_tick();
    }
}

bwbl_is_on()
{
    level.bwbl_dv = getdvar("bw_bb_looks");
    if (isdefined(level.bwbl_dv) && level.bwbl_dv == "0")
    {
        return level.bwbl_z;
    }
    if (isdefined(level.bwbl_dv) && level.bwbl_dv == "1")
    {
        return 1;
    }
    return level.bwbl_cfg_on;
}

bwbl_get(k)
{
    level.bwbl_gk = k;
    if (!isdefined(level.bwbl_loaded) || !level.bwbl_loaded)
    {
        return "";
    }
    level.bwbl_gv = nengine_store_get("blackwing_botbrain", level.bwbl_gk);
    if (!isdefined(level.bwbl_gv))
    {
        return "";
    }
    return "" + level.bwbl_gv;
}

bwbl_tick()
{
    if (!isdefined(level.gb_spawned))
    {
        return;
    }
    // 11-29 CRASH FIX (17:20 Ashes crash, null read right after a setmodel): one computer at a time, never while a
    // dress is still running, and only a computer that has been registered by zm_blackwing_computers.gsc (.bwc_born),
    // is on the host's team and has been friendly for at least 2.5 s
    if (isdefined(level.bwbl_busy) && gettime() < level.bwbl_busy)
    {
        return;
    }
    level.bwbl_host = undefined;
    if (isdefined(level.players) && level.players.size >= 1)
    {
        level.bwbl_host = level.players[level.bwbl_z];
    }
    if (!isdefined(level.bwbl_host))
    {
        return;
    }
    level.bwbl_k = getarraykeys(level.gb_spawned);
    for (level.bwbl_i = level.bwbl_z; level.bwbl_i < level.bwbl_k.size; level.bwbl_i++)
    {
        level.bwbl_c = level.gb_spawned[level.bwbl_k[level.bwbl_i]];
        if (!isdefined(level.bwbl_c) || !isalive(level.bwbl_c) || !isdefined(level.bwbl_c.bwc_slot) || level.bwbl_c.bwc_slot > 250 || !isdefined(level.bwbl_c.bwc_born))
        {
            continue;
        }
        if (!isdefined(level.bwbl_c.bw_is_computer) || gettime() - level.bwbl_c.bwc_born < 2500 || !isdefined(level.bwbl_c.team) || !isdefined(level.bwbl_host.team) || level.bwbl_c.team != level.bwbl_host.team)
        {
            continue;
        }
        if (isdefined(level.bwbl_c.bwbl_done))
        {
            // a later Operators-grid pick for this slot: dress it again
            level.bwbl_pk = getdvarint("bw_comp_pick_" + level.bwbl_c.bwc_slot, level.bwbl_z);
            if (level.bwbl_pk < 1 || level.bwbl_pk == level.bwbl_c.bwbl_done)
            {
                continue;
            }
        }
        level.bwbl_busy = gettime() + 3000;
        level.bwbl_c bwbl_choose();
        return;   // one per tick
    }
}

// a debug step: the last one before a crash names it (bw_bb_looks_gsc, bw_bb_dbg "last step", the bw_bots_msg ring)
bwbl_step(t)
{
    level.bwbl_st = t;
    setdvar("bw_bb_looks_gsc", level.bwbl_st);
    level.bwbb_step = level.bwbl_st;
    bwbl_say("STEP " + level.bwbl_st);
}

// self = computer: which hero, then the look in its own thread
bwbl_choose()
{
    self.bwbl_slot = self.bwc_slot;
    self.bwbl_hero = getdvarint("bw_comp_pick_" + self.bwbl_slot, level.bwbl_z);
    if (self.bwbl_hero < 1)
    {
        self.bwbl_hs = bwbl_get("hp_" + self.bwbl_slot);
        if (self.bwbl_hs != "" && int(self.bwbl_hs) >= 1)
        {
            self.bwbl_hero = int(self.bwbl_hs);
        }
    }
    if (self.bwbl_hero < 1 && isdefined(self.bwc_hero) && self.bwc_hero >= 2 && bwbl_get("hb_" + self.bwc_hero) != "")
    {
        self.bwbl_hero = self.bwc_hero;
    }
    if (self.bwbl_hero < 1 && level.bwbl_pool.size >= 1)
    {
        self.bwbl_hero = int(level.bwbl_pool[randomint(level.bwbl_pool.size)]);
    }
    if (self.bwbl_hero < 1)
    {
        self.bwbl_done = 1;
        return;
    }
    self.bwbl_done = self.bwbl_hero;
    self.bwc_hero = self.bwbl_hero;
    // hb_<idx> = NAME|era|body|skin|maps the body loads on ("any" = every Zombies map; body "-" = cosmetic / unknown)
    self.bwbl_f = strtok(bwbl_get("hb_" + self.bwbl_hero), "|");
    self.bwbl_name = "HERO " + self.bwbl_hero;
    self.bwbl_body = "";
    self.bwbl_skin = "";
    self.bwbl_maps = "";
    if (self.bwbl_f.size >= 1)
    {
        self.bwbl_name = self.bwbl_f[level.bwbl_z];
    }
    if (self.bwbl_f.size >= 3 && self.bwbl_f[2] != "-")
    {
        self.bwbl_body = self.bwbl_f[2];
    }
    if (self.bwbl_f.size >= 4 && self.bwbl_f[3] != "-")
    {
        self.bwbl_skin = self.bwbl_f[3];
    }
    if (self.bwbl_f.size >= 5)
    {
        self.bwbl_maps = self.bwbl_f[4];
    }
    // the 17:20 crash: Luke's body (c_sat_zmb_hornet_*) is only loaded on Hornet; a setmodel to a model the map does
    // not load reads a null model. Only bodies this map loads; else a stand-in hero body this map loads; else none.
    self.bwbl_why = "own body";
    self.bwbl_att = "";
    self.bwbl_cls = "rebel";
    if (self.bwbl_f.size >= 6 && self.bwbl_f[5] != "")
    {
        self.bwbl_cls = self.bwbl_f[5];
    }
    if (self.bwbl_body != "" && self.bwbl_cls != "robed" && self.bwbl_cls != "rebel" && self.bwbl_cls != "creature" && (bwbl_get("swb_" + level.bwbl_map + "_" + self.bwbl_cls) != "" || bwbl_get("swb_any_" + self.bwbl_cls) != ""))
    {
        // officer / trooper / droid / pilot / snow: the typed Star Wars zombie body looks more like the hero
        self.bwbl_why = "typed hero (" + self.bwbl_cls + ") prefers its class body over own " + self.bwbl_body;
        self.bwbl_body = "";
    }
    else if (self.bwbl_body == "")
    {
        self.bwbl_why = "no safe own body";
    }
    else if (self.bwbl_maps != "any" && !issubstr("," + self.bwbl_maps + ",", "," + level.bwbl_map + ","))
    {
        self.bwbl_why = "own body " + self.bwbl_body + " not loaded on " + level.bwbl_map;
        self.bwbl_body = "";
    }
    // 11-29 (17:47 retest: "fallback none"): no own body here -> the Star Wars zombie body of the hero's type that
    // the swz dresser APPLIES safely on this map (data\enemies\enemies.json star_wars_zombies: clone / trooper ->
    // armored + helmet, Jedi -> hoodie up, officer -> guard ...), else any hero body this map loads
    if (self.bwbl_body == "")
    {
        self.bwbl_sw = bwbl_get("swb_" + level.bwbl_map + "_" + self.bwbl_cls);
        if (self.bwbl_sw == "")
        {
            self.bwbl_sw = bwbl_get("swb_any_" + self.bwbl_cls);
        }
        if (self.bwbl_sw != "")
        {
            self.bwbl_swl = strtok(self.bwbl_sw, ",");
            self.bwbl_swp = strtok(self.bwbl_swl[randomint(self.bwbl_swl.size)], ":");
            self.bwbl_body = self.bwbl_swp[level.bwbl_z];
            if (self.bwbl_swp.size >= 2)
            {
                self.bwbl_att = self.bwbl_swp[1];
            }
            self.bwbl_why = self.bwbl_why + ", Star Wars zombie body (" + self.bwbl_cls + ")";
        }
        else if (level.bwbl_stand.size >= 1)
        {
            self.bwbl_body = level.bwbl_stand[randomint(level.bwbl_stand.size)];
            self.bwbl_why = self.bwbl_why + ", stand-in hero body";
        }
    }
    // 11-29 owner: "let a computer wear a BO7 playable operator" (diagnostics). looks_rig = player | player_skin, ONE
    // computer only: the host's own body model (loaded for sure; rig_body = a model name instead) + the host's head.
    self.bwbl_rigged = undefined;
    if (getdvar("bw_bb_looks_rig") != "")
    {
        level.bwbl_rig = getdvar("bw_bb_looks_rig");
    }
    // 11-29 hero OPERATOR looks (looks_rig = hero | hero_try): hb_ field 7 = "body;head;body state;head state" of the
    // hero's BO7 operator skin (state "any" | maps | "cos"). Its own operator body + head when this map loads them (or
    // the host wears them); else the stock operator every mode loads (jack / jill base, field 8 = gender m / f).
    // hero_try: the FIRST computer also tries its cosmetic operator body (crash risk, tells us whether BO7 streams it).
    if (level.bwbl_rig == "hero" || level.bwbl_rig == "hero_try")
    {
        self bwbl_operator_look();
    }
    if ((level.bwbl_rig == "player" || level.bwbl_rig == "player_skin") && !isdefined(level.bwbl_rig_done))
    {
        level.bwbl_rig_done = 1;
        self.bwbl_rigged = 1;
        self.bwbl_att = "";
        if (level.bwbl_rig_body == "host" || level.bwbl_rig_body == "")
        {
            self.bwbl_body = "";
            if (isdefined(level.players[level.bwbl_z].model))
            {
                self.bwbl_body = "" + level.players[level.bwbl_z].model;
            }
            if (isdefined(level.players[level.bwbl_z].headmodel))
            {
                self.bwbl_att = "" + level.players[level.bwbl_z].headmodel;
            }
        }
        else
        {
            self.bwbl_body = level.bwbl_rig_body;
        }
        self.bwbl_why = "PLAYER RIG TEST (" + level.bwbl_rig + ", body from " + level.bwbl_rig_body + ", head " + self.bwbl_att + ")";
        bwbl_step("rig test chosen for bot " + self.bwbl_slot + ": body " + self.bwbl_body + " head " + self.bwbl_att);
    }
    self.bwbb_hname = self.bwbl_name;
    if (!isdefined(self.bwc_name) || self.bwc_name == "")
    {
        self.bwc_name = self.bwbl_name;
    }
    self thread bwbl_apply();
}

bwbl_apply()
{
    self endon(#"death");
    wait 1;
    if (!isdefined(self) || !isalive(self) || !isdefined(self.bwc_born))
    {
        return;
    }
    self.bwbl_skin_ok = undefined;
    if (self.bwbl_skin != "" && getdvarint("bw_bb_looks_skin", level.bwbl_z) >= 1 && isdefined(self.operatorcustomization))
    {
        bwbl_step("about to try skin " + self.bwbl_skin + " on bot " + self.bwbl_slot + " ent " + self getentitynumber());
        self thread bwbl_try_skin();   // own thread: a player-only call refused on an AI stops only that
        wait 0.5;
    }
    if (isdefined(self.bwbl_skin_ok))
    {
        bwbl_say("bot " + self.bwbl_slot + ": hero " + self.bwbl_hero + " " + self.bwbl_name + " skin " + self.bwbl_skin + " applied");
    }
    else if (self.bwbl_body != "")
    {
        // as the Star Wars zombies (zm_blackwing_enemies bw_swz_dress, APPLIED every match): a c_sat_zmb_* body keeps
        // the zombie's own head - setmodel only, no detachall
        self.bwbl_was = "none";
        if (isdefined(self.model))
        {
            self.bwbl_was = "" + self.model;
        }
        if (self.bwbl_was != self.bwbl_body)
        {
            bwbl_step("about to setmodel bot " + self.bwbl_slot + " ent " + self getentitynumber() + " " + self.bwbl_body + " (was " + self.bwbl_was + ")");
            self setmodel(self.bwbl_body);
            if (self.bwbl_att != "")
            {
                bwbl_step("about to attach " + self.bwbl_att + " on bot " + self.bwbl_slot + " ent " + self getentitynumber());
                self attach(self.bwbl_att);   // the helmet swz attaches the same way
            }
        }
        level.bwbl_n = level.bwbl_n + 1;
        bwbl_step("dressed " + level.bwbl_n + " (bot " + self.bwbl_slot + ")");
        bwbl_say("bot " + self.bwbl_slot + ": hero " + self.bwbl_hero + " " + self.bwbl_name + " skin " + self.bwbl_skin + " fallback body " + self.bwbl_body + (self.bwbl_att != "" ? " + " + self.bwbl_att : "") + " (" + self.bwbl_why + ")");
    }
    else
    {
        bwbl_say("bot " + self.bwbl_slot + ": hero " + self.bwbl_hero + " " + self.bwbl_name + " fallback none (" + self.bwbl_why + ", keeps its zombie body)");
    }
    if (isdefined(self.bwbl_rigged) && level.bwbl_rig == "player_skin" && self.bwbl_skin != "")
    {
        wait 3;
        if (isdefined(self) && isalive(self))
        {
            bwbl_step("about to call the operator skin calls on AI bot " + self.bwbl_slot + " ent " + self getentitynumber() + ": " + self.bwbl_skin + " (operatorcustomization defined: " + isdefined(self.operatorcustomization) + ")");
            self thread bwbl_try_skin();
            wait 1;
            bwbl_step("operator skin on AI bot " + self.bwbl_slot + ": " + (isdefined(self.bwbl_skin_ok) ? "applied" : "refused / no change"));
        }
    }
    self bwbl_voice();
    level.bwbl_busy = gettime() + 1500;
}

// self = computer: one of its hero's own voice lines (Voice Maker packs: the BO7 operator alias that now holds the
// hero's line), played at the computer; table from bwbb_vo_table() (generated)
bwbl_voice()
{
    if (!isdefined(level.bwbb_vo))
    {
        bwbb_vo_table();
    }
    if (!isdefined(self.bwbl_hero) || !isdefined(level.bwbb_vo[self.bwbl_hero]))
    {
        return;
    }
    bwbl_step("about to playsound the hero voice of " + self.bwbl_name + " on bot " + self.bwbl_slot);
    self playsound(level.bwbb_vo[self.bwbl_hero]);
}

// self = computer (bwbl_choose): sets bwbl_body / bwbl_att / bwbl_why to its hero's operator look
bwbl_operator_look()
{
    self.bwbl_op = "-";
    if (self.bwbl_f.size >= 7)
    {
        self.bwbl_op = self.bwbl_f[6];
    }
    self.bwbl_gen = "m";
    if (self.bwbl_f.size >= 8)
    {
        self.bwbl_gen = self.bwbl_f[7];
    }
    self.bwbl_hm = "";
    self.bwbl_hh = "";
    if (isdefined(level.players[level.bwbl_z].model))
    {
        self.bwbl_hm = "" + level.players[level.bwbl_z].model;
    }
    if (isdefined(level.players[level.bwbl_z].headmodel))
    {
        self.bwbl_hh = "" + level.players[level.bwbl_z].headmodel;
    }
    if (self.bwbl_op != "-")
    {
        self.bwbl_opf = strtok(self.bwbl_op, ";");
        if (self.bwbl_opf.size >= 4)
        {
            self.bwbl_ob = self.bwbl_opf[level.bwbl_z];
            self.bwbl_oh = self.bwbl_opf[1];
            self.bwbl_okb = self.bwbl_opf[2] == "any" || issubstr("," + self.bwbl_opf[2] + ",", "," + level.bwbl_map + ",") || self.bwbl_ob == self.bwbl_hm;
            self.bwbl_okh = self.bwbl_oh != "-" && (self.bwbl_opf[3] == "any" || issubstr("," + self.bwbl_opf[3] + ",", "," + level.bwbl_map + ","));
            if (self.bwbl_okb)
            {
                self.bwbl_body = self.bwbl_ob;
                self.bwbl_att = "";
                if (self.bwbl_okh)
                {
                    self.bwbl_att = self.bwbl_oh;
                }
                self.bwbl_why = "hero OPERATOR look " + self.bwbl_ob + " (loaded here)";
                return;
            }
            if (level.bwbl_rig == "hero_try" && !isdefined(level.bwbl_try_done) && !level.bwbl_risky)
            {
                level.bwbl_try_done = 1;
                bwbl_step("hero_try LOCKED: a cosmetic operator body crashed BO7 at cod25-cod.exe+abd7e00 on 11-29 19:12 (set player_risky 1 to try anyway)");
            }
            if (level.bwbl_rig == "hero_try" && !isdefined(level.bwbl_try_done))
            {
                level.bwbl_try_done = 1;
                self.bwbl_body = self.bwbl_ob;
                self.bwbl_att = "";
                if (self.bwbl_oh != "-")
                {
                    self.bwbl_att = self.bwbl_oh;
                }
                self.bwbl_why = "HERO_TRY cosmetic operator " + self.bwbl_ob + " + " + self.bwbl_att + " (CRASH RISK: Forge lists it cosmetic-only)";
                bwbl_step("hero_try on bot " + self.bwbl_slot + ": cosmetic operator body " + self.bwbl_ob + " head " + self.bwbl_att);
                return;
            }
        }
    }
    // a stock BO7 operator this map loads: store opool_<map> = "body:head:g,..." (player-rig operator bodies whose own
    // head is loaded on the same map, plus jack / jill base from every mode); same gender first, picked by hero number
    // so a hero always gets the same one
    self.bwbl_body = "body_c_sat_usa_pl_jack_base";
    self.bwbl_att = "head_c_sat_usa_pl_jack_base";
    if (self.bwbl_gen == "f")
    {
        self.bwbl_body = "body_c_sat_usa_pl_jill_base";
        self.bwbl_att = "head_c_sat_usa_pl_jill_base";
    }
    self.bwbl_pl = strtok(bwbl_get("opool_" + level.bwbl_map), ",");
    self.bwbl_pg = [];
    for (self.bwbl_pi = level.bwbl_z; self.bwbl_pi < self.bwbl_pl.size; self.bwbl_pi++)
    {
        self.bwbl_pe = strtok(self.bwbl_pl[self.bwbl_pi], ":");
        if (self.bwbl_pe.size >= 3 && self.bwbl_pe[2] == self.bwbl_gen)
        {
            self.bwbl_pg[self.bwbl_pg.size] = self.bwbl_pe;
        }
    }
    if (self.bwbl_pg.size >= 1)
    {
        self.bwbl_pe = self.bwbl_pg[self.bwbl_hero % self.bwbl_pg.size];
        self.bwbl_body = self.bwbl_pe[level.bwbl_z];
        self.bwbl_att = self.bwbl_pe[1];
    }
    self.bwbl_why = "stock BO7 operator of " + level.bwbl_map + " (" + self.bwbl_pg.size + " to pick from; the hero's own operator " + self.bwbl_op + " is cosmetic-only)";
}

bwbl_try_skin()
{
    if (self function_41d9b8754a37a071(self.bwbl_skin))
    {
        self.bwbl_op = bwbl_op_of(self.bwbl_skin);
        self operator::function_8a20b5520866f917(self.bwbl_op, self.bwbl_skin);
        self.bwbl_skin_ok = 1;
    }
}

// operator ref of a skin ref: up to the part after "pl" (as zm_blackwing_heroes.gsc bwh_op_of)
bwbl_op_of(r)
{
    level.bwbl_oo_t = strtok(r, "_");
    level.bwbl_oo_s = "";
    for (level.bwbl_oo_i = level.bwbl_z; level.bwbl_oo_i < level.bwbl_oo_t.size; level.bwbl_oo_i++)
    {
        if (level.bwbl_oo_s != "")
        {
            level.bwbl_oo_s = level.bwbl_oo_s + "_";
        }
        level.bwbl_oo_s = level.bwbl_oo_s + level.bwbl_oo_t[level.bwbl_oo_i];
        if (level.bwbl_oo_i >= 1 && level.bwbl_oo_t[level.bwbl_oo_i - 1] == "pl")
        {
            return level.bwbl_oo_s;
        }
    }
    return level.bwbl_oo_s;
}

bwbl_say(message)
{
    level.bwbl_msg = message;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    level.bwbl_seq = level.bw_bots_message_seq;
    setdvar("bw_bots_msg_" + (level.bwbl_seq % 32), "" + level.bwbl_seq + "|" + level.bwbl_msg);
    setdvar("bw_bots_msg_seq", "" + level.bwbl_seq);
    setdvar("bw_bots_msg", "" + level.bwbl_seq + "|" + level.bwbl_msg);
}

// ---------------------------------------------------------------- GENERATED by tools\bot_brain_core.py (vo_table), do not edit
// BEGIN BWBB VO TABLE
bwbb_vo_table()
{
    level.bwbb_vo = [];
    level.bwbb_vo[1] = #"hash_00105a815482c26d";
    level.bwbb_vo[2] = #"hash_026e4a3cbca5f2ed";
    level.bwbb_vo[3] = #"hash_01c7ca2624d4ea2b";
    level.bwbb_vo[4] = #"hash_18a20b0120181e94";
    level.bwbb_vo[10] = #"hash_0221e4695f12946c";
    level.bwbb_vo[11] = #"hash_01d1e9ad7a3c6ac6";
}
// END BWBB VO TABLE
