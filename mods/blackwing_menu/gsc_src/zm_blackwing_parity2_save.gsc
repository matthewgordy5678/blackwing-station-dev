#using scripts\common\utility;
#using scripts\common\weapon;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\doorbuy;
#using scripts\mp\electric_power_switch;
#using scripts\mp\pack_a_punch;
#using scripts\mp\zm\systems\zm_round_logic;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - BO3 PLAY CONTINUE + Esc SAVE AND QUIT on BO7 (PARITY 2 helper, 11-29). Our own code,
// rebuilt from the BO3 idea (outbreak_savegame.gsc). Saved with the Kronos store the battle pass uses
// (nengine_store_*): cod25\kronos\bw_p2_save\match.json. Strings carry a letter in front (M, P, G, W, D) so the store
// never turns them into numbers (the battle pass "C" trick).
// A save = the map, the round, the power, the doors opened (their place in level.a_s_doorbuys) and, for each player
// slot, Essence, perks, guns (base name : Pack-a-Punch level : clip : reserve) and the gun in hand.
//   bw_p2_autosave 1 = save at the start of every round from round 2
//   bw_p2_save_now one-shot (Settings button): save now ("SAVE AND QUIT": then leave from the pause menu)
//   bw_p2_continue 1 = CONTINUE: the next match on the SAME map loads the save once the first round runs (then the
//                  row goes back to 0, so a later match starts fresh)
// Published: bw_p2_save_info = "ROUND n ON <map>" (or "NO SAVED MATCH") for the Settings description / log.
// Kronos rules: no literal 0 (level.bw_vz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2v_gsc = "loaded", bw_p2v_dbg = last step.

autoexec bw_v_init()
{
    level thread bw_v_main();
}

bw_v_main()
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
    level.bw_vz = int("0");
    level.bw_v_round = level.bw_vz;
    level.bw_v_loaded = level.bw_vz;
    level.bw_v_saves = level.bw_vz;
    level.bw_v_cont_done = level.bw_vz;
    level.bw_v_map = "unknown";
    if (isdefined(level.mapname))
    {
        level.bw_v_map = "" + level.mapname;
    }
    setdvar("bw_p2v_gsc", "loaded");
    setdvar("bw_p2_save_info", "NO SAVED MATCH");
    if (nengine_store_load("bw_p2_save", "match"))
    {
        level.bw_v_loaded = 1;
        level.bw_v_smap = bw_v_get_str("map");
        level.bw_v_sround = bw_v_get_int("round");
        if (level.bw_v_smap != "" && level.bw_v_sround >= 1)
        {
            setdvar("bw_p2_save_info", "ROUND " + level.bw_v_sround + " ON " + level.bw_v_smap);
        }
    }
    setdvar("bw_p2v_dbg", "store loaded=" + level.bw_v_loaded);
    level thread bw_v_loop();
}

// a saved string without its letter ("" when missing)
bw_v_get_str(key)
{
    level.bw_v_gv = nengine_store_get("bw_p2_save", key);
    if (!isdefined(level.bw_v_gv) || !isstring(level.bw_v_gv) || level.bw_v_gv.size < 1)
    {
        return "";
    }
    return getsubstr(level.bw_v_gv, 1, level.bw_v_gv.size);
}

bw_v_get_int(key)
{
    level.bw_v_gv = nengine_store_get("bw_p2_save", key);
    if (!isdefined(level.bw_v_gv))
    {
        return level.bw_vz;
    }
    return int(level.bw_v_gv);
}

bw_v_loop()
{
    for (;;)
    {
        wait 0.5;
        if (getdvarint("bw_enabled", 1) < 1)
        {
            continue;
        }
        level.bw_v_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_v_rn) && level.bw_v_rn >= 1 && level.bw_v_rn != level.bw_v_round)
        {
            level.bw_v_round = level.bw_v_rn;
            if (!level.bw_v_cont_done)
            {
                level.bw_v_cont_done = 1;
                if (getdvarint("bw_p2_continue", level.bw_vz) >= 1)
                {
                    setdvar("bw_p2_continue", "0");
                    level thread bw_v_continue();
                    continue;
                }
            }
            if (getdvarint("bw_p2_autosave", level.bw_vz) >= 1 && level.bw_v_round >= 2)
            {
                level bw_v_save("auto");
            }
        }
        if (getdvarint("bw_p2_save_now", level.bw_vz) >= 1)
        {
            setdvar("bw_p2_save_now", "0");
            level bw_v_save("now");
            bw_v_say("MATCH SAVED (round " + level.bw_v_round + "). Leave from the pause menu; next time set CONTINUE to ON.");
        }
    }
}

bw_v_say(txt)
{
    level.bw_v_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_v_si = level.bw_vz; level.bw_v_si < level.players.size; level.bw_v_si++)
    {
        if (isdefined(level.players[level.bw_v_si]) && isplayer(level.players[level.bw_v_si]))
        {
            level.players[level.bw_v_si] iprintlnbold(level.bw_v_say_t);
        }
    }
}

// ---------------------------------------------------------------- SAVE
bw_v_save(why)
{
    level.bw_v_why = why;
    if (!isdefined(level.players) || level.bw_v_round < 1)
    {
        return;
    }
    nengine_store_set("bw_p2_save", "map", "M" + level.bw_v_map);
    nengine_store_set("bw_p2_save", "round", level.bw_v_round);
    level.bw_v_pw = level.bw_vz;
    if (utility::flag_exist("power_on") && utility::flag("power_on"))
    {
        level.bw_v_pw = 1;
    }
    nengine_store_set("bw_p2_save", "power", level.bw_v_pw);
    // doors opened: their place in the door list
    level.bw_v_ds = "D";
    if (isdefined(level.a_s_doorbuys))
    {
        level.bw_v_dk = getarraykeys(level.a_s_doorbuys);
        for (level.bw_v_di = level.bw_vz; level.bw_v_di < level.bw_v_dk.size; level.bw_v_di++)
        {
            level.bw_v_d = level.a_s_doorbuys[level.bw_v_dk[level.bw_v_di]];
            if (isdefined(level.bw_v_d) && isdefined(level.bw_v_d.interact) && istrue(level.bw_v_d.interact.b_doorbuy_opened))
            {
                if (level.bw_v_ds != "D")
                {
                    level.bw_v_ds = level.bw_v_ds + ",";
                }
                level.bw_v_ds = level.bw_v_ds + level.bw_v_di;
            }
        }
    }
    nengine_store_set("bw_p2_save", "doors", level.bw_v_ds);
    level.bw_v_n = level.bw_vz;
    for (level.bw_v_pi = level.bw_vz; level.bw_v_pi < level.players.size; level.bw_v_pi++)
    {
        level.bw_v_p = level.players[level.bw_v_pi];
        if (!isdefined(level.bw_v_p) || !isplayer(level.bw_v_p))
        {
            continue;
        }
        level.bw_v_p bw_v_save_player("p" + level.bw_v_n + "_");
        level.bw_v_n = level.bw_v_n + 1;
    }
    nengine_store_set("bw_p2_save", "n", level.bw_v_n);
    nengine_store_set("bw_p2_save", "status", "ok " + level.bw_v_why);
    nengine_store_save("bw_p2_save", "match");
    level.bw_v_saves = level.bw_v_saves + 1;
    setdvar("bw_p2_save_info", "ROUND " + level.bw_v_round + " ON " + level.bw_v_map);
    setdvar("bw_p2v_dbg", "saved (" + level.bw_v_why + ") round " + level.bw_v_round + ", " + level.bw_v_n + " players");
}

// self = player; pre = "p<n>_"
bw_v_save_player(pre)
{
    self.bw_v_pre = pre;
    self.bw_v_pts = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_v_pts))
    {
        self.bw_v_pts = level.bw_vz;
    }
    nengine_store_set("bw_p2_save", self.bw_v_pre + "pts", self.bw_v_pts);
    self.bw_v_ps = "P";
    self.bw_v_pl = self zombie_perks::get_active_perks_str_array();
    if (isdefined(self.bw_v_pl))
    {
        for (self.bw_v_ki = level.bw_vz; self.bw_v_ki < self.bw_v_pl.size; self.bw_v_ki++)
        {
            if (self.bw_v_ps != "P")
            {
                self.bw_v_ps = self.bw_v_ps + ",";
            }
            self.bw_v_ps = self.bw_v_ps + self.bw_v_pl[self.bw_v_ki];
        }
    }
    nengine_store_set("bw_p2_save", self.bw_v_pre + "perks", self.bw_v_ps);
    self.bw_v_gs = "G";
    self.bw_v_wl = self getweaponslistprimaries();
    if (isdefined(self.bw_v_wl))
    {
        for (self.bw_v_wi = level.bw_vz; self.bw_v_wi < self.bw_v_wl.size; self.bw_v_wi++)
        {
            self.bw_v_w = self.bw_v_wl[self.bw_v_wi];
            if (!isdefined(self.bw_v_w) || isnullweapon(self.bw_v_w) || !isdefined(self.bw_v_w.basename))
            {
                continue;
            }
            self.bw_v_bn = "" + self.bw_v_w.basename;
            if (issubstr(self.bw_v_bn, "_me_"))
            {
                continue;
            }
            self.bw_v_lv = self pack_a_punch::get_pap_level(self.bw_v_w);
            if (!isdefined(self.bw_v_lv))
            {
                self.bw_v_lv = level.bw_vz;
            }
            if (self.bw_v_gs != "G")
            {
                self.bw_v_gs = self.bw_v_gs + ";";
            }
            self.bw_v_gs = self.bw_v_gs + self.bw_v_bn + ":" + self.bw_v_lv + ":" + self getweaponammoclip(self.bw_v_w) + ":" + self getweaponammostock(self.bw_v_w);
        }
    }
    nengine_store_set("bw_p2_save", self.bw_v_pre + "guns", self.bw_v_gs);
    self.bw_v_cw = self getcurrentweapon();
    self.bw_v_cs = "W";
    if (isdefined(self.bw_v_cw) && !isnullweapon(self.bw_v_cw) && isdefined(self.bw_v_cw.basename))
    {
        self.bw_v_cs = "W" + self.bw_v_cw.basename;
    }
    nengine_store_set("bw_p2_save", self.bw_v_pre + "cur", self.bw_v_cs);
}

// ---------------------------------------------------------------- CONTINUE
bw_v_continue()
{
    if (!nengine_store_load("bw_p2_save", "match"))
    {
        bw_v_say("CONTINUE: there is no saved match yet");
        setdvar("bw_p2v_dbg", "continue: no save");
        return;
    }
    level.bw_v_smap = bw_v_get_str("map");
    level.bw_v_sround = bw_v_get_int("round");
    if (level.bw_v_smap != level.bw_v_map || level.bw_v_sround < 1)
    {
        bw_v_say("CONTINUE: the saved match is round " + level.bw_v_sround + " on " + level.bw_v_smap + " - start that map to continue it");
        setdvar("bw_p2v_dbg", "continue: other map " + level.bw_v_smap);
        return;
    }
    wait 3;
    // the round
    if (level.bw_v_sround > 1)
    {
        zm_utility::util_kill_all_zombies();
        level notify(#"restart_round");
        zm_round_logic::function_68bdb49c82c0f892(level.bw_v_sround);
    }
    // the power, the doors
    if (bw_v_get_int("power") >= 1)
    {
        electric_power_switch::force_turn_power(1);
    }
    level.bw_v_dl = bw_v_get_str("doors");
    level.bw_v_opened = level.bw_vz;
    if (level.bw_v_dl != "" && isdefined(level.a_s_doorbuys) && isdefined(level.players) && level.players.size >= 1)
    {
        level.bw_v_dt = strtok(level.bw_v_dl, ",");
        level.bw_v_dk = getarraykeys(level.a_s_doorbuys);
        for (level.bw_v_di = level.bw_vz; level.bw_v_di < level.bw_v_dt.size; level.bw_v_di++)
        {
            level.bw_v_dn = int(level.bw_v_dt[level.bw_v_di]);
            if (level.bw_v_dn >= level.bw_v_dk.size)
            {
                continue;
            }
            level.bw_v_d = level.a_s_doorbuys[level.bw_v_dk[level.bw_v_dn]];
            if (isdefined(level.bw_v_d) && isdefined(level.bw_v_d.interact) && !istrue(level.bw_v_d.interact.b_doorbuy_opened))
            {
                level.bw_v_d.script_cost = level.bw_vz;
                level.bw_v_d.interact thread doorbuy::doorbuy_used(level.players[level.bw_vz]);
                level.bw_v_opened = level.bw_v_opened + 1;
            }
        }
    }
    // the players, by slot
    level.bw_v_sn = bw_v_get_int("n");
    level.bw_v_k = level.bw_vz;
    for (level.bw_v_pi = level.bw_vz; level.bw_v_pi < level.players.size; level.bw_v_pi++)
    {
        level.bw_v_p = level.players[level.bw_v_pi];
        if (!isdefined(level.bw_v_p) || !isplayer(level.bw_v_p))
        {
            continue;
        }
        if (level.bw_v_k < level.bw_v_sn)
        {
            level.bw_v_p.bw_v_rpre = "p" + level.bw_v_k + "_";
            level.bw_v_p thread bw_v_restore_player();
        }
        level.bw_v_k = level.bw_v_k + 1;
    }
    bw_v_say("^2CONTINUE: ^7round " + level.bw_v_sround + ", " + level.bw_v_opened + " doors open");
    setdvar("bw_p2v_dbg", "continued round " + level.bw_v_sround + " doors " + level.bw_v_opened);
}

// self = player
bw_v_restore_player()
{
    self endon(#"disconnect");
    self.bw_v_rp = nengine_store_get("bw_p2_save", self.bw_v_rpre + "pts");
    if (isdefined(self.bw_v_rp))
    {
        self currency::set_currency_amount(#"essence", int(self.bw_v_rp));
    }
    self.bw_v_rk = bw_v_get_str(self.bw_v_rpre + "perks");
    if (self.bw_v_rk != "")
    {
        self.bw_v_rkl = strtok(self.bw_v_rk, ",");
        for (self.bw_v_ki = level.bw_vz; self.bw_v_ki < self.bw_v_rkl.size; self.bw_v_ki++)
        {
            if (!self zombie_perks::has_perk(self.bw_v_rkl[self.bw_v_ki]))
            {
                self zombie_perks::give_perk(self.bw_v_rkl[self.bw_v_ki], 1, level.bw_vz);
            }
        }
    }
    self.bw_v_rg = bw_v_get_str(self.bw_v_rpre + "guns");
    self.bw_v_rcur = bw_v_get_str(self.bw_v_rpre + "cur");
    if (self.bw_v_rg == "")
    {
        return;
    }
    self.bw_v_rgl = strtok(self.bw_v_rg, ";");
    self.bw_v_first = 1;
    for (self.bw_v_gi = level.bw_vz; self.bw_v_gi < self.bw_v_rgl.size; self.bw_v_gi++)
    {
        self.bw_v_parts = strtok(self.bw_v_rgl[self.bw_v_gi], ":");
        if (self.bw_v_parts.size < 4)
        {
            continue;
        }
        self.bw_v_name = self.bw_v_parts[level.bw_vz];
        self.bw_v_built = undefined;
        self thread bw_v_build();
        waitframe();
        waitframe();
        if (!isdefined(self.bw_v_built) || !isweapon(self.bw_v_built) || isnullweapon(self.bw_v_built))
        {
            setdvar("bw_p2v_dbg", "continue: could not build " + self.bw_v_name);
            continue;
        }
        self.bw_v_bl = [];
        self.bw_v_bl[self.bw_v_bl.size] = self.bw_v_built;
        self loadweaponsforplayer(self.bw_v_bl, 1);
        for (self.bw_v_lt = level.bw_vz; self.bw_v_lt < 30; self.bw_v_lt++)
        {
            if (self hasloadedviewweapons(self.bw_v_bl))
            {
                break;
            }
            wait 0.1;
        }
        if (!isalive(self))
        {
            return;
        }
        // the first saved gun replaces the start pistol / whatever is held
        if (self.bw_v_first)
        {
            self.bw_v_first = level.bw_vz;
            self.bw_v_now = self getweaponslistprimaries();
            if (isdefined(self.bw_v_now))
            {
                for (self.bw_v_ni = level.bw_vz; self.bw_v_ni < self.bw_v_now.size; self.bw_v_ni++)
                {
                    self.bw_v_nw = self.bw_v_now[self.bw_v_ni];
                    if (isdefined(self.bw_v_nw) && !isnullweapon(self.bw_v_nw) && isdefined(self.bw_v_nw.basename) && !issubstr("" + self.bw_v_nw.basename, "_me_"))
                    {
                        self takeweapon(self.bw_v_nw);
                    }
                }
            }
            wait 0.1;
        }
        self giveweapon(self.bw_v_built, undefined, level.bw_vz, -1, level.bw_vz);
        self.bw_v_lv = int(self.bw_v_parts[1]);
        if (self.bw_v_lv >= 1)
        {
            self pack_a_punch::set_pap_level(self.bw_v_built, self.bw_v_lv, 1);
        }
        self setweaponammoclip(self.bw_v_built, int(self.bw_v_parts[2]));
        self setweaponammostock(self.bw_v_built, int(self.bw_v_parts[3]));
        if (self.bw_v_name == self.bw_v_rcur || self.bw_v_gi < 1)
        {
            self switchtoweapon(self.bw_v_built);
        }
    }
}

// own thread: an unknown gun name only ends this thread
bw_v_build()
{
    self.bw_v_built = weapon::buildweapon(self.bw_v_name, getweapondefaultattachments(self.bw_v_name));
}
