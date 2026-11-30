#using scripts\common\utility;
#using scripts\common\weapon;
#using scripts\common\callbacks;
#using scripts\mp\zm\zm_utility;
#using script_1ade2fa7cae9593d;
#using script_2dc447b1dd033a26;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;

// Blackwing Station: Outbreak — Ported BO3 Modes, Relics, Challenges & QoL (BO7 Kronos)
// Ported from BO3 zm_outbreak_menu:
//   - outbreak_any_gungame.gsc    -> Gun Gauntlet (Standard 10 kills / Reverse 5 kills, 19-gun BO7 ladder, +10,000 finish bonus)
//   - outbreak_any_relics.gsc     -> Blackwing Relics (Start Broke, Glass Cannon 75 HP, Heavy Boots) with stacked XP bonus
//   - outbreak_any_challenges.gsc -> Persistent Blackwing Kill / Round / Gauntlet milestone challenges
//   - outbreak_any_qol.gsc        -> Starting Points bonus, Round Ammo Refill, Fast Health Regen
// Also (11-29): Force Jump for the presets (bw_force_jump 1 = setjumpheightscale 2.0 + setgravityscale 0.75, the builtins
// custom_perks' Roo Brew uses; zm_blackwing_menu.gsc's bg_gravity dvar is not proven in BO7).
// Dvars read: bw_enabled, bw_gungame, bw_start_points, bw_round_ammo, bw_fast_regen, bw_force_jump, bw_speed,
//   bw_relic_broke / _lowhp / _slow, bw_hero / bw_hero_grp / bw_hero_bond / bw_hero_skin, bw_max_players.
//   (bw_xp_mult, bw_godmode, bw_inf_ammo, bw_speed itself are applied by zm_blackwing_menu.gsc.)
// Kronos rules (11-29 fix): NO literal 0 (it comes out undefined; the old file compiled 74 of them, so counters, flags and
//   the gun ladder index started undefined) -> zero = level.bw_mz (int("0")), "== 0" -> "!x" / "< 1"; every value on
//   level / self fields, never locals; no calls into our other files (phantom_menu's level.zm_dm_give_named_fn is not
//   loaded when Phantom Menu is off, so Gun Gauntlet gives its guns itself, the phantom_menu way);
//   kills come from callback::add(#"on_ai_killed") (self.kills is not kept up in BO7 zombies).
// Debug dvar bw_modes_dbg shows the last step; bw_gg_tier shows the Gun Gauntlet tier / weapon.

autoexec bw_modes_init()
{
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81(#"player_spawned", &bw_modes_player_spawned);
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81("on_round_start", &bw_modes_round_start);
    level thread bw_modes_main();
}

bw_modes_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.25;
    level.bw_mz = int("0");
    setdvar("bw_modes_dbg", "main");

    // Default dvars if unset
    if (getdvarint("bw_gungame", -1) <= -1)
    {
        setdvar("bw_gungame", "0");
    }
    if (getdvarint("bw_start_points", -1) <= -1)
    {
        setdvar("bw_start_points", "0");
    }
    if (getdvarint("bw_round_ammo", -1) <= -1)
    {
        setdvar("bw_round_ammo", "0");
    }
    if (getdvarint("bw_fast_regen", -1) <= -1)
    {
        setdvar("bw_fast_regen", "0");
    }
    if (getdvarint("bw_relic_broke", -1) <= -1)
    {
        setdvar("bw_relic_broke", "0");
    }
    if (getdvarint("bw_relic_lowhp", -1) <= -1)
    {
        setdvar("bw_relic_lowhp", "0");
    }
    if (getdvarint("bw_relic_slow", -1) <= -1)
    {
        setdvar("bw_relic_slow", "0");
    }
    if (getdvarint("bw_max_players", -1) < 4)
    {
        setdvar("bw_max_players", "18");
    }

    // Match the squad bookkeeping to the available in-game player slots.
    level.bw_mp_cap = bw_modes_player_cap();
    if (level.bw_mp_cap > 4)
    {
        level.var_82de75c52eea0ccf = level.bw_mp_cap;
        level.var_b781dca6a607a0d = level.bw_mp_cap;
    }

    // BO7 Gun Gauntlet weapon ladder (pistols -> shotguns -> SMGs -> ARs -> LMGs -> snipers -> launchers -> Wonder Weapons)
    level.bw_gg_ladder = [];
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_pi_alcor";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_pi_orion";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_pi_atlas";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sh_akita";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sh_husky";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sm_bear";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sm_cobra";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sm_hyena";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sm_puma";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_ar_albatross";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_ar_eagle";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_ar_falcon";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_ar_kiwi";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_lm_hades";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_lm_zeus";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_sn_aden";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_la_fang";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_ww_raygun";
    level.bw_gg_ladder[level.bw_gg_ladder.size] = "sat_ww_raygunmark2";

    // Persistent Blackwing Challenges & Career counters
    level.bw_ch_kills = level.bw_mz;
    level.bw_ch_gg_finishes = level.bw_mz;
    level.bw_ch_done_count = level.bw_mz;
    level.bw_ch_m50 = level.bw_mz;
    level.bw_ch_m150 = level.bw_mz;
    level.bw_ch_m500 = level.bw_mz;
    level.bw_ch_r10 = level.bw_mz;
    level.bw_ch_r20 = level.bw_mz;
    level.bw_ch_gg1 = level.bw_mz;
    level.bw_ch_since_sync = level.bw_mz;

    if (nengine_store_load("blackwing_challenges", "career"))
    {
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "kills");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_kills = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "gg_finishes");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_gg_finishes = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "m50");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_m50 = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "m150");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_m150 = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "m500");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_m500 = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "r10");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_r10 = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "r20");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_r20 = int(level.bw_ch_v);
        }
        level.bw_ch_v = nengine_store_get("blackwing_challenges", "gg1");
        if (isdefined(level.bw_ch_v))
        {
            level.bw_ch_gg1 = int(level.bw_ch_v);
        }
    }
    level bw_ch_sync_dvars();

    level.bw_rs_m_last = level.bw_mz;
    level callback::add(#"on_ai_killed", &bw_modes_on_ai_killed);
    level thread bw_modes_poll_loop();
    level thread bw_modes_round_watch();
    level.bw_modes_ready = 1;
    setdvar("bw_modes_dbg", "ready");
}

bw_ch_sync_dvars()
{
    level.bw_ch_done_count = level.bw_ch_m50 + level.bw_ch_m150 + level.bw_ch_m500 + level.bw_ch_r10 + level.bw_ch_r20 + level.bw_ch_gg1;
    setdvar("bw_total_kills", "" + level.bw_ch_kills);
    setdvar("bw_gg_finishes", "" + level.bw_ch_gg_finishes);
    setdvar("bw_ch_done", "" + level.bw_ch_done_count + "/6");

    nengine_store_set("blackwing_challenges", "kills", level.bw_ch_kills);
    nengine_store_set("blackwing_challenges", "gg_finishes", level.bw_ch_gg_finishes);
    nengine_store_set("blackwing_challenges", "done", level.bw_ch_done_count);
    nengine_store_set("blackwing_challenges", "m50", level.bw_ch_m50);
    nengine_store_set("blackwing_challenges", "m150", level.bw_ch_m150);
    nengine_store_set("blackwing_challenges", "m500", level.bw_ch_m500);
    nengine_store_set("blackwing_challenges", "r10", level.bw_ch_r10);
    nengine_store_set("blackwing_challenges", "r20", level.bw_ch_r20);
    nengine_store_set("blackwing_challenges", "gg1", level.bw_ch_gg1);
    nengine_store_save("blackwing_challenges", "career");
}

// 1 s poll: starts the player loop for players whose player_spawned came before we were ready.
bw_modes_poll_loop()
{
    for (;;)
    {
        wait 1;
        if (!isdefined(level.players))
        {
            continue;
        }
        for (level.bw_m_pi = level.bw_mz; level.bw_m_pi < level.players.size; level.bw_m_pi++)
        {
            level.bw_m_pp = level.players[level.bw_m_pi];
            if (isdefined(level.bw_m_pp) && isplayer(level.bw_m_pp) && !isdefined(level.bw_m_pp.bw_modes_started))
            {
                level.bw_m_pp bw_modes_start_player();
            }
        }
    }
}

// Kills (self = the AI that died): queued on the player, the 0.5 s player loop pays them out.
bw_modes_on_ai_killed(params)
{
    level.bw_m_kparams = params;
    if (!isdefined(level.bw_m_kparams) || !isdefined(level.bw_m_kparams.eattacker))
    {
        return;
    }
    level.bw_m_killcb_seen = 1;
    level.bw_m_kp = undefined;
    if (isplayer(level.bw_m_kparams.eattacker))
    {
        level.bw_m_kp = level.bw_m_kparams.eattacker;
    }
    else if (isdefined(level.bw_m_kparams.eattacker.owner) && isplayer(level.bw_m_kparams.eattacker.owner))
    {
        level.bw_m_kp = level.bw_m_kparams.eattacker.owner;
    }
    if (!isdefined(level.bw_m_kp) || !isdefined(level.bw_m_kp.bw_modes_started))
    {
        return;
    }
    if (!isdefined(level.bw_m_kp.bw_m_kill_q))
    {
        level.bw_m_kp.bw_m_kill_q = level.bw_mz;
    }
    level.bw_m_kp.bw_m_kill_q = level.bw_m_kp.bw_m_kill_q + 1;
}

// Round start: "on_round_start" callback, plus the round-end notifies custom_perks waits on, in case the callback name
// is not sent in this mode (bw_modes_round_start runs once per round number).
bw_modes_round_watch()
{
    level endon(#"game_ended");
    for (;;)
    {
        level utility::waittill_any("between_round_over", "round_end_finished", "on_round_end");
        level bw_modes_round_start(undefined);
        wait 1;
    }
}

bw_modes_round_start(params)
{
    if (!isdefined(level.bw_modes_ready))
    {
        return;
    }
    if (getdvarint("bw_enabled", 1) < 1)
    {
        return;
    }
    // once per round number: the round start callback and the round-end notifies never both pay one round
    level.bw_m_round = zm_utility::get_round_number();
    if (!isdefined(level.bw_m_round) || level.bw_m_round == level.bw_rs_m_last)
    {
        return;
    }
    level.bw_rs_m_last = level.bw_m_round;

    // Round milestone challenges
    level.bw_m_changed = level.bw_mz;
    if (!level.bw_ch_r10 && level.bw_m_round >= 10)
    {
        level.bw_ch_r10 = 1;
        level.bw_m_changed = 1;
        level bw_reward_all(5000);
    }
    if (!level.bw_ch_r20 && level.bw_m_round >= 20)
    {
        level.bw_ch_r20 = 1;
        level.bw_m_changed = 1;
        level bw_reward_all(15000);
    }
    if (level.bw_m_changed)
    {
        level bw_ch_sync_dvars();
    }

    // QoL: Round Ammo Refill (or always active during Gun Gauntlet)
    if (getdvarint("bw_round_ammo", level.bw_mz) >= 1 || getdvarint("bw_gungame", level.bw_mz) >= 1)
    {
        for (level.bw_m_ri = level.bw_mz; level.bw_m_ri < level.players.size; level.bw_m_ri++)
        {
            level.bw_m_rp = level.players[level.bw_m_ri];
            if (isdefined(level.bw_m_rp) && isplayer(level.bw_m_rp))
            {
                level.bw_m_rw = level.bw_m_rp getcurrentweapon();
                if (isdefined(level.bw_m_rw) && !isnullweapon(level.bw_m_rw))
                {
                    level.bw_m_rp givemaxammo(level.bw_m_rw);
                }
            }
        }
    }
}

bw_reward_all(pts)
{
    level.bw_m_reward = pts;
    for (level.bw_m_wi = level.bw_mz; level.bw_m_wi < level.players.size; level.bw_m_wi++)
    {
        level.bw_m_wp = level.players[level.bw_m_wi];
        if (isdefined(level.bw_m_wp) && isplayer(level.bw_m_wp))
        {
            level.bw_m_wp namespace_c40c7bec6c50de09::function_95df551cd7179ba3(level.bw_m_reward);
        }
    }
}

bw_modes_player_cap()
{
    level.bw_m_slots = getdvarint("bw_max_players", 18);
    if (level.bw_m_slots < 4 || level.bw_m_slots > 32)
    {
        level.bw_m_slots = 18;
    }
    if (isdefined(level.maxclients) && level.maxclients >= 1 && level.maxclients < level.bw_m_slots)
    {
        return level.maxclients;
    }
    return level.bw_m_slots;
}

bw_modes_player_spawned(params)
{
    if (!isplayer(self))
    {
        return;
    }
    if (self function_b36623eefe0028c8())
    {
        // The operator model can reset on respawn even though the player entity persists.
        self.bw_applied_hero = -999;
        self.bw_applied_arch = -999;
        self.bw_applied_skin = undefined;
        // Keep over-capacity squad indices out of the four-position HUD.
        level.bw_m_cap = bw_modes_player_cap();
        if (level.bw_m_cap > 4)
        {
            level.var_82de75c52eea0ccf = level.bw_m_cap;
            level.var_b781dca6a607a0d = level.bw_m_cap;
            if (!isdefined(self.var_220cbca2b381678a) || self.var_220cbca2b381678a <= -1)
            {
                self.var_220cbca2b381678a = (self getentitynumber()) % 4;
            }
        }
    }
    // jump / gravity scales can reset on respawn: make the loop apply them again
    self.bw_fj_applied = undefined;
    if (!isdefined(level.bw_modes_ready))
    {
        return; // the 1 s poll starts it once bw_modes_main is done
    }
    self bw_modes_start_player();
}

// self = player; idempotent
bw_modes_start_player()
{
    if (isdefined(self.bw_modes_started) || isbot(self))
    {
        return;
    }
    self.bw_modes_started = 1;
    self.bw_m_kill_q = level.bw_mz;
    self.bw_last_kills = level.bw_mz;
    if (isdefined(self.kills))
    {
        self.bw_last_kills = self.kills;
    }
    self.bw_gg_mode_applied = level.bw_mz;
    self.bw_gg_idx = level.bw_mz;
    self.bw_gg_kills_in_tier = level.bw_mz;
    self.bw_gg_busy = undefined;
    self.bw_gg_cur_w = undefined;
    self.bw_start_applied = level.bw_mz;
    self.bw_lowhp_applied = level.bw_mz;
    self.bw_slow_applied = level.bw_mz;
    self.bw_slow_val = 1.0;
    self.bw_fj_applied = undefined;
    self thread bw_modes_player_loop();
}

// ---------------------------------------------------------------- Gun Gauntlet weapons (no phantom_menu needed)
// name -> the weapon name that exists on this map (plain, _zm or _mp), or undefined
bw_gg_resolve(n)
{
    self.bw_gg_rn = n;
    if (isdefined(level.weaponmapdata) && isdefined(level.weaponmapdata[self.bw_gg_rn]))
    {
        return self.bw_gg_rn;
    }
    if (weaponexists(self.bw_gg_rn))
    {
        return self.bw_gg_rn;
    }
    if (isdefined(level.weaponmapdata) && isdefined(level.weaponmapdata[self.bw_gg_rn + "_zm"]))
    {
        return self.bw_gg_rn + "_zm";
    }
    if (weaponexists(self.bw_gg_rn + "_zm"))
    {
        return self.bw_gg_rn + "_zm";
    }
    if (isdefined(level.weaponmapdata) && isdefined(level.weaponmapdata[self.bw_gg_rn + "_mp"]))
    {
        return self.bw_gg_rn + "_mp";
    }
    if (weaponexists(self.bw_gg_rn + "_mp"))
    {
        return self.bw_gg_rn + "_mp";
    }
    return undefined;
}

bw_give_gg_weapon()
{
    if (!isdefined(level.bw_gg_ladder) || level.bw_gg_ladder.size < 1)
    {
        return;
    }
    self.bw_gg_mode = getdvarint("bw_gungame", level.bw_mz);
    self.bw_gg_sz = level.bw_gg_ladder.size;
    self.bw_gg_li = self.bw_gg_idx;
    if (self.bw_gg_mode == 2)
    {
        self.bw_gg_li = (self.bw_gg_sz - 1) - self.bw_gg_idx;
    }
    if (self.bw_gg_li < 1)
    {
        self.bw_gg_li = level.bw_mz;
    }
    if (self.bw_gg_li >= self.bw_gg_sz)
    {
        self.bw_gg_li = self.bw_gg_sz - 1;
    }
    self.bw_gg_want = level.bw_gg_ladder[self.bw_gg_li];
    setdvar("bw_gg_tier", "" + (self.bw_gg_idx + 1) + "/" + self.bw_gg_sz + " " + self.bw_gg_want);
    if (isdefined(self.bw_gg_busy))
    {
        self.bw_gg_again = 1; // the running worker gives the newest tier when it is done
        return;
    }
    self thread bw_gg_give_worker();
}

bw_gg_build_worker()
{
    self.bw_gg_built = weapon::buildweapon(self.bw_gg_wname, getweapondefaultattachments(self.bw_gg_wname));
}

// self = player. Same steps as phantom_menu zm_dm_give_worker: build, stream in (up to 3 s), take the old
// Gauntlet gun (or the gun in hand), give, primary slot, switch, fill ammo.
bw_gg_give_worker()
{
    self endon(#"disconnect");
    self.bw_gg_busy = 1;
    self.bw_gg_again = undefined;
    self.bw_gg_wname = self bw_gg_resolve(self.bw_gg_want);
    if (!isdefined(self.bw_gg_wname))
    {
        setdvar("bw_modes_dbg", "gauntlet: no weapon " + self.bw_gg_want + " on this map");
        self.bw_gg_busy = undefined;
        return;
    }
    self.bw_gg_built = undefined;
    self thread bw_gg_build_worker();
    waitframe();
    waitframe();
    if (!isdefined(self.bw_gg_built) || isnullweapon(self.bw_gg_built) || (isdefined(level.weaponnone) && self.bw_gg_built == level.weaponnone))
    {
        setdvar("bw_modes_dbg", "gauntlet: could not build " + self.bw_gg_wname);
        self.bw_gg_busy = undefined;
        return;
    }
    // weapon list built by append: an array literal [w] compiles its index as a literal 0 (undefined here)
    self.bw_gg_wl = [];
    self.bw_gg_wl[self.bw_gg_wl.size] = self.bw_gg_built;
    self loadweaponsforplayer(self.bw_gg_wl, 1);
    for (self.bw_gg_try = level.bw_mz; self.bw_gg_try < 30; self.bw_gg_try++)
    {
        if (self hasloadedviewweapons(self.bw_gg_wl))
        {
            break;
        }
        wait 0.1;
    }
    self.bw_gg_old = self.bw_gg_cur_w;
    if (!isdefined(self.bw_gg_old) || !self hasweapon(self.bw_gg_old))
    {
        self.bw_gg_old = self getcurrentweapon();
    }
    if (isdefined(self.bw_gg_old) && !isnullweapon(self.bw_gg_old) && self.bw_gg_old != self.bw_gg_built
        && isdefined(self.bw_gg_old.basename) && !issubstr(self.bw_gg_old.basename, "_me_"))
    {
        self takeweapon(self.bw_gg_old);
        wait 0.1;
    }
    self.bw_gg_zero = level.bw_mz;
    self giveweapon(self.bw_gg_built, undefined, self.bw_gg_zero, -1, self.bw_gg_zero);
    self assignweaponprimaryslot(self.bw_gg_built);
    self switchtoweapon(self.bw_gg_built);
    self givemaxammo(self.bw_gg_built);
    self.bw_gg_cur_w = self.bw_gg_built;
    wait 0.25;
    if (self hasweapon(self.bw_gg_built))
    {
        setdvar("bw_modes_dbg", "gauntlet: gave " + self.bw_gg_wname);
    }
    else
    {
        setdvar("bw_modes_dbg", "gauntlet: weapon not taken " + self.bw_gg_wname);
    }
    self.bw_gg_busy = undefined;
    if (isdefined(self.bw_gg_again))
    {
        self.bw_gg_again = undefined;
        self bw_give_gg_weapon();
    }
}

// ---------------------------------------------------------------- hero body
bw_op_from_skin(r)
{
    self.bw_ofs_t = strtok(r, "_");
    self.bw_ofs_s = "";
    for (self.bw_ofs_i = level.bw_mz; self.bw_ofs_i < self.bw_ofs_t.size; self.bw_ofs_i++)
    {
        if (self.bw_ofs_s != "")
        {
            self.bw_ofs_s = self.bw_ofs_s + "_";
        }
        self.bw_ofs_s = self.bw_ofs_s + self.bw_ofs_t[self.bw_ofs_i];
        if (self.bw_ofs_i >= 1 && self.bw_ofs_t[self.bw_ofs_i - 1] == "pl")
        {
            return self.bw_ofs_s;
        }
    }
    return self.bw_ofs_s;
}

// Applies the BO7 operator skin named by the hero data (bw_hero_skin). An empty ref restores the player's own operator.
// Heroes without a verified BO7 body match never reach this with a ref, so they are never given a guessed skin.
bw_apply_hero_3d_body(skin_ref)
{
    self.bw_ahb_ref = skin_ref;
    if (!isdefined(self.operatorcustomization) || !isdefined(self.operatorcustomization.skinref))
    {
        return level.bw_mz;
    }
    if (!isdefined(self.bw_orig_skin_id))
    {
        self.bw_orig_skin_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
    }
    if (self.bw_ahb_ref == "")
    {
        if (isdefined(self.bw_orig_skin_id) && self.bw_orig_skin_id >= 1)
        {
            self.bw_ahb_r0 = namespace_952965bfef60cff8::function_f54ecb89dfab8e8c(self.bw_orig_skin_id);
            if (isstring(self.bw_ahb_r0) && self.bw_ahb_r0 != "" && self function_41d9b8754a37a071(self.bw_ahb_r0))
            {
                self.bw_ahb_op = self bw_op_from_skin(self.bw_ahb_r0);
                self operator::function_8a20b5520866f917(self.bw_ahb_op, self.bw_ahb_r0);
                return 1;
            }
        }
        return level.bw_mz;
    }
    if (self function_41d9b8754a37a071(self.bw_ahb_ref))
    {
        self.bw_ahb_op = self bw_op_from_skin(self.bw_ahb_ref);
        self operator::function_8a20b5520866f917(self.bw_ahb_op, self.bw_ahb_ref);
        return 1;
    }
    return level.bw_mz;
}

// ---------------------------------------------------------------- per player, every 0.5 s
bw_modes_player_loop()
{
    self endon(#"disconnect");
    wait 2;
    while (isdefined(self))
    {
        wait 0.5;
        if (getdvarint("bw_enabled", 1) < 1)
        {
            continue;
        }

        // 1. One-time match start adjustments (Start Broke Relic OR Starting Points QoL)
        if (!self.bw_start_applied)
        {
            self.bw_start_applied = 1;
            if (getdvarint("bw_relic_broke", level.bw_mz) >= 1)
            {
                self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bw_mz);
            }
            else
            {
                self.bw_sp = getdvarint("bw_start_points", level.bw_mz);
                if (isdefined(self.bw_sp) && self.bw_sp >= 1)
                {
                    self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(self.bw_sp);
                    setdvar("bw_modes_dbg", "start points +" + self.bw_sp);
                }
            }
        }

        // 2. Relics: Glass Cannon (75 max HP); the real max health comes back when it is turned off
        if (getdvarint("bw_relic_lowhp", level.bw_mz) >= 1)
        {
            if (!self.bw_lowhp_applied)
            {
                self.bw_lowhp_applied = 1;
                self.bw_lowhp_orig = self.maxhealth;
            }
            if (isdefined(self.maxhealth) && self.maxhealth > 75)
            {
                self.maxhealth = 75;
            }
            if (isdefined(self.health) && self.health > 75)
            {
                self.health = 75;
            }
        }
        else if (self.bw_lowhp_applied)
        {
            self.bw_lowhp_applied = level.bw_mz;
            if (isdefined(self.bw_lowhp_orig) && self.bw_lowhp_orig > 75)
            {
                self.maxhealth = self.bw_lowhp_orig;
            }
            else
            {
                self.maxhealth = 150;
            }
        }

        // 3. Relics: Heavy Boots (0.85x of the menu speed; zm_blackwing_perks.gsc uses the same x0.85 for speed perks)
        if (getdvarint("bw_relic_slow", level.bw_mz) >= 1)
        {
            self.bw_slow_base = getdvarfloat("bw_speed", 1.0);
            if (self.bw_slow_base < 0.5 || self.bw_slow_base > 3.0)
            {
                self.bw_slow_base = 1.0;
            }
            self.bw_slow_want = self.bw_slow_base * 0.85;
            if (!self.bw_slow_applied || self.bw_slow_val != self.bw_slow_want)
            {
                self.bw_slow_applied = 1;
                self.bw_slow_val = self.bw_slow_want;
                self setmovespeedscale(self.bw_slow_val);
            }
        }
        else if (self.bw_slow_applied)
        {
            self.bw_slow_applied = level.bw_mz;
            self.bw_slow_val = 1.0;
            self setmovespeedscale(getdvarfloat("bw_speed", 1.0));
        }

        // 4. Force Jump (presets Sith Overdrive / Force Sandbox): higher jumps + lower gravity, back to 1 when off
        self.bw_fj_want = getdvarint("bw_force_jump", level.bw_mz) >= 1;
        if (!isdefined(self.bw_fj_applied) || self.bw_fj_applied != self.bw_fj_want)
        {
            if (self.bw_fj_want)
            {
                self setjumpheightscale(2.0);
                self setgravityscale(0.75);
            }
            else if (isdefined(self.bw_fj_applied))
            {
                self setjumpheightscale(1.0);
                self setgravityscale(1.0);
            }
            self.bw_fj_applied = self.bw_fj_want;
        }

        // 5. QoL: Fast Regen (+12 health every 0.5 s; HARDCORE / VAMPIRE rules still win)
        if (getdvarint("bw_fast_regen", level.bw_mz) >= 1 && !istrue(self.inlaststand))
        {
            if (isdefined(self.health) && isdefined(self.maxhealth) && self.health >= 1 && self.health < self.maxhealth)
            {
                self.health = self.health + 12;
                if (self.health > self.maxhealth)
                {
                    self.health = self.maxhealth;
                }
            }
        }

        // 6. Kills since the last check: on_ai_killed queue; self.kills only when that callback never fired
        self.bw_kdelta = level.bw_mz;
        if (isdefined(self.bw_m_kill_q) && self.bw_m_kill_q >= 1)
        {
            self.bw_kdelta = self.bw_m_kill_q;
            self.bw_m_kill_q = level.bw_mz;
        }
        else if (!isdefined(level.bw_m_killcb_seen) && isdefined(self.kills))
        {
            self.bw_know = self.kills;
            if (self.bw_know > self.bw_last_kills && self.bw_know - self.bw_last_kills < 200)
            {
                self.bw_kdelta = self.bw_know - self.bw_last_kills;
            }
            self.bw_last_kills = self.bw_know;
        }
        if (self.bw_kdelta >= 1)
        {
            // Challenges
            level.bw_ch_kills = level.bw_ch_kills + self.bw_kdelta;
            level.bw_ch_since_sync = level.bw_ch_since_sync + self.bw_kdelta;
            self.bw_ch_dirty = level.bw_mz;
            if (!level.bw_ch_m50 && level.bw_ch_kills >= 50)
            {
                level.bw_ch_m50 = 1;
                self.bw_ch_dirty = 1;
                self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(2500);
            }
            if (!level.bw_ch_m150 && level.bw_ch_kills >= 150)
            {
                level.bw_ch_m150 = 1;
                self.bw_ch_dirty = 1;
                self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(5000);
            }
            if (!level.bw_ch_m500 && level.bw_ch_kills >= 500)
            {
                level.bw_ch_m500 = 1;
                self.bw_ch_dirty = 1;
                self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(15000);
            }
            if (self.bw_ch_dirty || level.bw_ch_since_sync >= 10)
            {
                level.bw_ch_since_sync = level.bw_mz;
                level bw_ch_sync_dvars();
            }

            // Star Wars Hero Signature Perk on-kill effects (all 314 BO3 heroes via bw_hero_grp 1..4, or bw_hero 1..24)
            self.bw_hgrp = getdvarint("bw_hero_grp", level.bw_mz);
            self.bw_hero_id = getdvarint("bw_hero", level.bw_mz);
            if (self.bw_hgrp < 1 && self.bw_hero_id >= 1)
            {
                self.bw_hgrp = int((self.bw_hero_id - 1) / 6) + 1;
            }
            if (self.bw_hgrp >= 1)
            {
                self.bw_bond = getdvarint("bw_hero_bond", level.bw_mz) >= 1;
                // Group 1: Force Heal & Defense
                if (self.bw_hgrp == 1)
                {
                    self.bw_heal_amt = 15 * self.bw_kdelta;
                    if (self.bw_bond)
                    {
                        self.bw_heal_amt = 24 * self.bw_kdelta;
                    }
                    if (isdefined(self.health) && isdefined(self.maxhealth) && self.health >= 1)
                    {
                        self.health = self.health + self.bw_heal_amt;
                        if (self.health > self.maxhealth)
                        {
                            self.health = self.maxhealth;
                        }
                    }
                }
                // Group 2: Bounty Essence Payout
                else if (self.bw_hgrp == 2)
                {
                    self.bw_bounty = 35 * self.bw_kdelta;
                    if (self.bw_bond)
                    {
                        self.bw_bounty = 55 * self.bw_kdelta;
                    }
                    self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(self.bw_bounty);
                }
                // Group 3: Munitions & Force Siphon
                else if (self.bw_hgrp == 3)
                {
                    self.bw_hw = self getcurrentweapon();
                    if (isdefined(self.bw_hw) && !isnullweapon(self.bw_hw))
                    {
                        self givemaxammo(self.bw_hw);
                    }
                    if (isdefined(self.health) && isdefined(self.maxhealth) && self.health >= 1 && self.health < self.maxhealth)
                    {
                        self.bw_heal_amt = 10;
                        if (self.bw_bond)
                        {
                            self.bw_heal_amt = 15;
                        }
                        self.health = self.health + self.bw_heal_amt;
                        if (self.health > self.maxhealth)
                        {
                            self.health = self.maxhealth;
                        }
                    }
                }
                // Group 4: Duelist Rush (+Pts & Heal)
                else
                {
                    self.bw_bounty = 20 * self.bw_kdelta;
                    if (self.bw_bond)
                    {
                        self.bw_bounty = 30 * self.bw_kdelta;
                    }
                    self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(self.bw_bounty);
                    if (isdefined(self.health) && isdefined(self.maxhealth) && self.health >= 1 && self.health < self.maxhealth)
                    {
                        self.health = self.health + 10;
                        if (self.health > self.maxhealth)
                        {
                            self.health = self.maxhealth;
                        }
                    }
                }
            }

            // Gun Gauntlet progression
            self.bw_gg_m = getdvarint("bw_gungame", level.bw_mz);
            if (self.bw_gg_m >= 1 && isdefined(level.bw_gg_ladder))
            {
                self.bw_gg_req = 10;
                if (self.bw_gg_m == 2)
                {
                    self.bw_gg_req = 5;
                }
                self.bw_gg_kills_in_tier = self.bw_gg_kills_in_tier + self.bw_kdelta;
                if (self.bw_gg_kills_in_tier >= self.bw_gg_req)
                {
                    self.bw_gg_kills_in_tier = level.bw_mz;
                    self.bw_gg_idx = self.bw_gg_idx + 1;
                    if (self.bw_gg_idx >= level.bw_gg_ladder.size)
                    {
                        self.bw_gg_idx = level.bw_mz;
                        self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(10000);
                        level.bw_ch_gg_finishes = level.bw_ch_gg_finishes + 1;
                        level.bw_ch_gg1 = 1;
                        level bw_ch_sync_dvars();
                    }
                    self bw_give_gg_weapon();
                }
            }
        }

        // 7. Start Gun Gauntlet when it is turned on (match start or mid-match)
        self.bw_gg_now = getdvarint("bw_gungame", level.bw_mz);
        if (self.bw_gg_now >= 1 && self.bw_gg_mode_applied != self.bw_gg_now)
        {
            self.bw_gg_mode_applied = self.bw_gg_now;
            self.bw_gg_idx = level.bw_mz;
            self.bw_gg_kills_in_tier = level.bw_mz;
            self bw_give_gg_weapon();
        }
        else if (self.bw_gg_now < 1 && self.bw_gg_mode_applied >= 1)
        {
            self.bw_gg_mode_applied = level.bw_mz;
            self.bw_gg_cur_w = undefined;
            self.bw_gg_down = undefined;
            self.bw_gg_regive = undefined;
            setdvar("bw_gg_tier", "OFF");
        }
        // 7b. STEP-DOWN (bw_gg_stepdown 1, same as the Star Wars ladder in zm_blackwing_weapons.gsc): going down drops
        //     one rung (never below the first), that rung's gun is given on revive
        if (self.bw_gg_now >= 1 && self.bw_gg_mode_applied >= 1)
        {
            if (istrue(self.inlaststand))
            {
                if (!isdefined(self.bw_gg_down))
                {
                    self.bw_gg_down = 1;
                    if (getdvarint(@"bw_gg_stepdown", 1) == 1 && self.bw_gg_idx >= 1)
                    {
                        self.bw_gg_idx = self.bw_gg_idx - 1;
                        self.bw_gg_kills_in_tier = level.bw_mz;
                        self.bw_gg_regive = 1;
                    }
                }
            }
            else if (isdefined(self.bw_gg_down))
            {
                self.bw_gg_down = undefined;
                if (isdefined(self.bw_gg_regive))
                {
                    self.bw_gg_regive = undefined;
                    self bw_give_gg_weapon();
                }
            }
        }

        // 8. BO7 body for the chosen hero (host only: bw_hero_skin is the local player's pick): only when its data
        //    entry has a verified bo7_skin (bw_hero_skin); otherwise stock operator
        if (self function_b36623eefe0028c8())
        {
            self.bw_want_skin = getdvar(@"bw_hero_skin", "");
            if (!isdefined(self.bw_applied_skin))
            {
                self.bw_applied_skin = "";
                self.bw_failed_skin = "";
            }
            if (self.bw_want_skin != self.bw_applied_skin && self.bw_want_skin != self.bw_failed_skin)
            {
                if (self bw_apply_hero_3d_body(self.bw_want_skin))
                {
                    self.bw_applied_skin = self.bw_want_skin;
                }
                else if (self.bw_want_skin != "")
                {
                    self.bw_failed_skin = self.bw_want_skin;
                }
            }
        }
    }
}
