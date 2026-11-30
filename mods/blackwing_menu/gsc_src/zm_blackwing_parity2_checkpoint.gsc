#using scripts\common\utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using scripts\common\weapon;
#using scripts\common\callbacks;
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
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\zm\systems\zm_round_logic;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - BO3 MODES rows CHECKPOINTS and TIME BOMB on BO7 (PARITY 2 helper, 11-29). Our own code,
// rebuilt from outbreak_checkpoints.gsc / outbreak_time_bomb.gsc (ideas: MystifiedTulip's Checkpoints, BO2 Buried's
// Time Bomb; nothing copied). The #using block is zm_blackwing_computers.gsc's own (it links): the self revive call
// (namespace_b80f99000c537b86::function_a2e03a85015b1897, phantom_menu "revives") lives in one of those scripts.
// A snapshot = the round, and for each player: guns (the weapon objects, clip + reserve), Essence, perks, place, view.
//   bw_p2_checkpoints 1 = CHECKPOINTS: a snapshot at every round start; when the LAST player standing goes down
//                     (callback player_laststand_pre_enter) every downed player gets a self revive; once all are up
//                     again the zombies alive are cleared, the round starts over and the snapshot comes back.
//   bw_p2_timebomb    1 = TIME BOMB: one bomb (a Max Ammo grab gives a new one after it was used).
//   bw_p2_bomb_act    one-shot (Settings button): 1 PLANT (snapshot now) | 2 DETONATE (everyone back to the planted
//                     moment: same round = the round starts over, another round = the counter is wound back; 2 s
//                     frozen as the rewind lands)
// HUD (lua): bw_p2_hud_bomb = "TIME BOMB ..." or "".
// Kronos rules: no literal 0 (level.bw_kz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2k_gsc = "loaded", bw_p2k_dbg = last step.

autoexec bw_k_init()
{
    level thread bw_k_main();
}

bw_k_main()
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
    level.bw_kz = int("0");
    level.bw_k_round = level.bw_kz;
    level.bw_k_cp_round = level.bw_kz;
    level.bw_k_pending = level.bw_kz;
    level.bw_k_pending_at = level.bw_kz;
    level.bw_k_uses = level.bw_kz;
    level.bw_k_bombs = 1;
    level.bw_k_bomb_round = level.bw_kz;
    level.bw_k_last_hud = "";
    setdvar("bw_p2_hud_bomb", "");
    setdvar("bw_p2k_gsc", "loaded");
    setdvar("bw_p2k_dbg", "main");
    level callback::add(#"player_laststand_pre_enter", &bw_k_on_down);
    level callback::add(#"player_powerup", &bw_k_on_powerup);
    level thread bw_k_loop();
    setdvar("bw_p2k_dbg", "hooked");
}

bw_k_on()
{
    return getdvarint("bw_enabled", 1) >= 1;
}

bw_k_say(txt)
{
    level.bw_k_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_k_si = level.bw_kz; level.bw_k_si < level.players.size; level.bw_k_si++)
    {
        if (isdefined(level.players[level.bw_k_si]) && isplayer(level.players[level.bw_k_si]))
        {
            level.players[level.bw_k_si] iprintlnbold(level.bw_k_say_t);
        }
    }
}

// ---------------------------------------------------------------- the loop (0.5 s)
bw_k_loop()
{
    for (;;)
    {
        wait 0.5;
        if (!bw_k_on())
        {
            continue;
        }
        level.bw_k_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_k_rn) && level.bw_k_rn >= 1 && level.bw_k_rn != level.bw_k_round)
        {
            level.bw_k_round = level.bw_k_rn;
            if (getdvarint("bw_p2_checkpoints", level.bw_kz) >= 1 && !level.bw_k_pending)
            {
                level.bw_k_slot = "cp";
                level bw_k_snapshot();
                level.bw_k_cp_round = level.bw_k_round;
                setdvar("bw_p2k_dbg", "checkpoint saved, round " + level.bw_k_round);
            }
        }
        // CHECKPOINT: everyone up again after the wipe -> back to the round start
        if (level.bw_k_pending)
        {
            if (bw_k_downed_count() < 1)
            {
                level.bw_k_pending = level.bw_kz;
                level.bw_k_slot = "cp";
                level.bw_k_target = level.bw_k_cp_round;
                level thread bw_k_restore("CHECKPOINT: back to round ");
            }
            else if (gettime() - level.bw_k_pending_at > 45000)
            {
                level.bw_k_pending = level.bw_kz;
                setdvar("bw_p2k_dbg", "checkpoint timed out");
            }
        }
        // TIME BOMB button
        level.bw_k_ba = getdvarint("bw_p2_bomb_act", level.bw_kz);
        if (level.bw_k_ba >= 1)
        {
            setdvar("bw_p2_bomb_act", "0");
            if (getdvarint("bw_p2_timebomb", level.bw_kz) < 1)
            {
                bw_k_say("TIME BOMB is OFF (Settings > CHECKPOINTS & TIME BOMB)");
            }
            else if (level.bw_k_ba == 1)
            {
                if (level.bw_k_bombs < 1)
                {
                    bw_k_say("TIME BOMB: none left - the next Max Ammo brings one");
                }
                else
                {
                    level.bw_k_slot = "tb";
                    level bw_k_snapshot();
                    level.bw_k_bomb_round = level.bw_k_round;
                    bw_k_say("^3TIME BOMB PLANTED: ^7round " + level.bw_k_round + " - DETONATE to come back to this moment");
                    setdvar("bw_p2k_dbg", "time bomb planted, round " + level.bw_k_round);
                }
            }
            else if (level.bw_k_ba == 2)
            {
                if (level.bw_k_bomb_round < 1)
                {
                    bw_k_say("TIME BOMB: plant it first");
                }
                else
                {
                    level.bw_k_bombs = level.bw_k_bombs - 1;
                    level.bw_k_slot = "tb";
                    level.bw_k_target = level.bw_k_bomb_round;
                    level.bw_k_bomb_round = level.bw_kz;
                    level thread bw_k_restore("^3TIME BOMB: ^7back to round ");
                }
            }
        }
        // HUD line
        level.bw_k_hud = "";
        if (getdvarint("bw_p2_timebomb", level.bw_kz) >= 1)
        {
            if (level.bw_k_bomb_round >= 1)
            {
                level.bw_k_hud = "TIME BOMB PLANTED (ROUND " + level.bw_k_bomb_round + ")";
            }
            else if (level.bw_k_bombs >= 1)
            {
                level.bw_k_hud = "TIME BOMB READY";
            }
            else
            {
                level.bw_k_hud = "TIME BOMB: NEXT MAX AMMO";
            }
        }
        if (level.bw_k_hud != level.bw_k_last_hud)
        {
            level.bw_k_last_hud = level.bw_k_hud;
            setdvar("bw_p2_hud_bomb", level.bw_k_hud);
        }
    }
}

bw_k_downed_count()
{
    level.bw_k_dc = level.bw_kz;
    for (level.bw_k_di = level.bw_kz; level.bw_k_di < level.players.size; level.bw_k_di++)
    {
        level.bw_k_dp = level.players[level.bw_k_di];
        if (isdefined(level.bw_k_dp) && isplayer(level.bw_k_dp) && (!isalive(level.bw_k_dp) || istrue(level.bw_k_dp.inlaststand)))
        {
            level.bw_k_dc = level.bw_k_dc + 1;
        }
    }
    return level.bw_k_dc;
}

// ---------------------------------------------------------------- snapshots (level.bw_k_slot = "cp" or "tb")
bw_k_snapshot()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_k_pi = level.bw_kz; level.bw_k_pi < level.players.size; level.bw_k_pi++)
    {
        level.bw_k_p = level.players[level.bw_k_pi];
        if (!isdefined(level.bw_k_p) || !isplayer(level.bw_k_p) || !isalive(level.bw_k_p))
        {
            continue;
        }
        level.bw_k_p bw_k_snap_player();
    }
}

// self = player
bw_k_snap_player()
{
    self.bw_k_sw = [];
    self.bw_k_sc = [];
    self.bw_k_ss = [];
    self.bw_k_wl = self getweaponslistprimaries();
    if (isdefined(self.bw_k_wl))
    {
        for (self.bw_k_wi = level.bw_kz; self.bw_k_wi < self.bw_k_wl.size; self.bw_k_wi++)
        {
            self.bw_k_w = self.bw_k_wl[self.bw_k_wi];
            if (!isdefined(self.bw_k_w) || isnullweapon(self.bw_k_w))
            {
                continue;
            }
            self.bw_k_sw[self.bw_k_sw.size] = self.bw_k_w;
            self.bw_k_sc[self.bw_k_sc.size] = self getweaponammoclip(self.bw_k_w);
            self.bw_k_ss[self.bw_k_ss.size] = self getweaponammostock(self.bw_k_w);
        }
    }
    self.bw_k_scur = self getcurrentweapon();
    self.bw_k_spts = self currency::get_currency_amount(#"essence");
    self.bw_k_sperks = self zombie_perks::get_active_perks_str_array();
    self.bw_k_sorg = self.origin;
    self.bw_k_sang = self getplayerangles();
    if (level.bw_k_slot == "cp")
    {
        self.bw_k_cp_w = self.bw_k_sw;
        self.bw_k_cp_c = self.bw_k_sc;
        self.bw_k_cp_s = self.bw_k_ss;
        self.bw_k_cp_cur = self.bw_k_scur;
        self.bw_k_cp_pts = self.bw_k_spts;
        self.bw_k_cp_perks = self.bw_k_sperks;
        self.bw_k_cp_org = self.bw_k_sorg;
        self.bw_k_cp_ang = self.bw_k_sang;
    }
    else
    {
        self.bw_k_tb_w = self.bw_k_sw;
        self.bw_k_tb_c = self.bw_k_sc;
        self.bw_k_tb_s = self.bw_k_ss;
        self.bw_k_tb_cur = self.bw_k_scur;
        self.bw_k_tb_pts = self.bw_k_spts;
        self.bw_k_tb_perks = self.bw_k_sperks;
        self.bw_k_tb_org = self.bw_k_sorg;
        self.bw_k_tb_ang = self.bw_k_sang;
    }
}

// level.bw_k_slot + level.bw_k_target set by the caller
bw_k_restore(msg)
{
    level.bw_k_msg = msg;
    level.bw_k_rslot = level.bw_k_slot;
    level.bw_k_uses = level.bw_k_uses + 1;
    if (level.bw_k_target < 1)
    {
        level.bw_k_target = 1;
    }
    // freeze everyone as the rewind lands
    for (level.bw_k_fi = level.bw_kz; level.bw_k_fi < level.players.size; level.bw_k_fi++)
    {
        if (isdefined(level.players[level.bw_k_fi]) && isalive(level.players[level.bw_k_fi]))
        {
            level.players[level.bw_k_fi] freezecontrols(1);
        }
    }
    zm_utility::util_kill_all_zombies();
    level notify(#"restart_round");
    zm_round_logic::function_68bdb49c82c0f892(level.bw_k_target);
    wait 0.5;
    for (level.bw_k_ri = level.bw_kz; level.bw_k_ri < level.players.size; level.bw_k_ri++)
    {
        level.bw_k_rp = level.players[level.bw_k_ri];
        if (isdefined(level.bw_k_rp) && isplayer(level.bw_k_rp) && isalive(level.bw_k_rp))
        {
            level.bw_k_rp thread bw_k_restore_player();
        }
    }
    wait 1.5;
    for (level.bw_k_fi = level.bw_kz; level.bw_k_fi < level.players.size; level.bw_k_fi++)
    {
        if (isdefined(level.players[level.bw_k_fi]))
        {
            level.players[level.bw_k_fi] freezecontrols(level.bw_kz);
        }
    }
    bw_k_say(level.bw_k_msg + level.bw_k_target);
    setdvar("bw_p2k_dbg", "restored " + level.bw_k_rslot + " round " + level.bw_k_target + " (" + level.bw_k_uses + ")");
}

// self = player: the snapshot of level.bw_k_rslot comes back
bw_k_restore_player()
{
    self endon(#"disconnect");
    if (level.bw_k_rslot == "cp")
    {
        self.bw_k_rw = self.bw_k_cp_w;
        self.bw_k_rc = self.bw_k_cp_c;
        self.bw_k_rs = self.bw_k_cp_s;
        self.bw_k_rcur = self.bw_k_cp_cur;
        self.bw_k_rpts = self.bw_k_cp_pts;
        self.bw_k_rperks = self.bw_k_cp_perks;
        self.bw_k_rorg = self.bw_k_cp_org;
        self.bw_k_rang = self.bw_k_cp_ang;
    }
    else
    {
        self.bw_k_rw = self.bw_k_tb_w;
        self.bw_k_rc = self.bw_k_tb_c;
        self.bw_k_rs = self.bw_k_tb_s;
        self.bw_k_rcur = self.bw_k_tb_cur;
        self.bw_k_rpts = self.bw_k_tb_pts;
        self.bw_k_rperks = self.bw_k_tb_perks;
        self.bw_k_rorg = self.bw_k_tb_org;
        self.bw_k_rang = self.bw_k_tb_ang;
    }
    if (!isdefined(self.bw_k_rw))
    {
        return;
    }
    if (isdefined(self.maxhealth) && self.maxhealth >= 1)
    {
        self.health = self.maxhealth;
    }
    if (isdefined(self.bw_k_rorg))
    {
        self setorigin(self.bw_k_rorg);
    }
    if (isdefined(self.bw_k_rang))
    {
        self setplayerangles(self.bw_k_rang);
    }
    if (isdefined(self.bw_k_rpts))
    {
        self currency::set_currency_amount(#"essence", self.bw_k_rpts);
    }
    // perks lost since the snapshot come back
    if (isdefined(self.bw_k_rperks))
    {
        for (self.bw_k_ki = level.bw_kz; self.bw_k_ki < self.bw_k_rperks.size; self.bw_k_ki++)
        {
            self.bw_k_kp = self.bw_k_rperks[self.bw_k_ki];
            if (isdefined(self.bw_k_kp) && !self zombie_perks::has_perk(self.bw_k_kp))
            {
                self zombie_perks::give_perk(self.bw_k_kp, 1, level.bw_kz);
            }
        }
    }
    // guns: the ones held now go, the snapshot's come back with their ammo
    if (self.bw_k_rw.size < 1)
    {
        return;
    }
    self loadweaponsforplayer(self.bw_k_rw, 1);
    for (self.bw_k_lt = level.bw_kz; self.bw_k_lt < 30; self.bw_k_lt++)
    {
        if (self hasloadedviewweapons(self.bw_k_rw))
        {
            break;
        }
        wait 0.1;
    }
    self.bw_k_now = self getweaponslistprimaries();
    if (isdefined(self.bw_k_now))
    {
        for (self.bw_k_ni = level.bw_kz; self.bw_k_ni < self.bw_k_now.size; self.bw_k_ni++)
        {
            self.bw_k_nw = self.bw_k_now[self.bw_k_ni];
            if (isdefined(self.bw_k_nw) && !isnullweapon(self.bw_k_nw) && isdefined(self.bw_k_nw.basename) && !issubstr("" + self.bw_k_nw.basename, "_me_"))
            {
                self takeweapon(self.bw_k_nw);
            }
        }
    }
    wait 0.1;
    for (self.bw_k_gi = level.bw_kz; self.bw_k_gi < self.bw_k_rw.size; self.bw_k_gi++)
    {
        self.bw_k_gw = self.bw_k_rw[self.bw_k_gi];
        if (!isdefined(self.bw_k_gw) || self hasweapon(self.bw_k_gw))
        {
            continue;
        }
        self giveweapon(self.bw_k_gw, undefined, level.bw_kz, -1, level.bw_kz);
        if (isdefined(self.bw_k_rc[self.bw_k_gi]))
        {
            self setweaponammoclip(self.bw_k_gw, self.bw_k_rc[self.bw_k_gi]);
        }
        if (isdefined(self.bw_k_rs[self.bw_k_gi]))
        {
            self setweaponammostock(self.bw_k_gw, self.bw_k_rs[self.bw_k_gi]);
        }
    }
    if (isdefined(self.bw_k_rcur) && self hasweapon(self.bw_k_rcur))
    {
        self switchtoweapon(self.bw_k_rcur);
    }
    else
    {
        self switchtoweapon(self.bw_k_rw[level.bw_kz]);
    }
}

// ---------------------------------------------------------------- the last player standing goes down (self = player)
bw_k_on_down(params)
{
    if (!isplayer(self) || getdvarint("bw_p2_checkpoints", level.bw_kz) < 1 || !bw_k_on() || level.bw_k_cp_round < 1)
    {
        return;
    }
    level.bw_k_up = level.bw_kz;
    for (level.bw_k_ui = level.bw_kz; level.bw_k_ui < level.players.size; level.bw_k_ui++)
    {
        level.bw_k_u = level.players[level.bw_k_ui];
        if (isdefined(level.bw_k_u) && isplayer(level.bw_k_u) && level.bw_k_u != self && isalive(level.bw_k_u) && !istrue(level.bw_k_u.inlaststand))
        {
            level.bw_k_up = level.bw_k_up + 1;
        }
    }
    if (level.bw_k_up >= 1)
    {
        return;
    }
    // a wipe: every downed player (this one included) gets a self revive
    level.bw_k_pending = 1;
    level.bw_k_pending_at = gettime();
    self namespace_b80f99000c537b86::function_a2e03a85015b1897(1, 1);
    for (level.bw_k_ui = level.bw_kz; level.bw_k_ui < level.players.size; level.bw_k_ui++)
    {
        level.bw_k_u = level.players[level.bw_k_ui];
        if (isdefined(level.bw_k_u) && isplayer(level.bw_k_u) && level.bw_k_u != self && istrue(level.bw_k_u.inlaststand))
        {
            level.bw_k_u namespace_b80f99000c537b86::function_a2e03a85015b1897(1, 1);
        }
    }
    bw_k_say("^3CHECKPOINT: ^7use your self revive - back to round " + level.bw_k_cp_round);
    setdvar("bw_p2k_dbg", "checkpoint wipe, round " + level.bw_k_cp_round);
}

// a Max Ammo brings a new Time Bomb once the last one is used
bw_k_on_powerup(params)
{
    if (getdvarint("bw_p2_timebomb", level.bw_kz) < 1 || level.bw_k_bombs >= 1 || !isdefined(params) || !isdefined(params.powerup))
    {
        return;
    }
    if (params.powerup.str_powerup === "full_ammo" || params.powerup.str_powerup === "max_ammo")
    {
        level.bw_k_bombs = 1;
        bw_k_say("TIME BOMB: a new bomb is ready");
    }
}
