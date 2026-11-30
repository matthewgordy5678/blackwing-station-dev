#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;

// Blackwing Station: Outbreak - BO3 PLAY row TURNED on BO7 (PARITY 2 helper, 11-29). Our own code, rebuilt from the
// BO3 idea (player_infection.gsc: hits build infection, a full meter turns you). BO7 has no player zombie body, so a
// TURNED player stays himself but plays as the horde's own for the rest of the round:
//   - every zombie hit (health lost with a zombie within 150) adds infection (8, FAST 16); no hit for 8 s = -1 a second
//   - getting revived drops it to 40 at most; a Max Ammo grab halves everyone's (the BO3 Bacta Suppressant)
//   - 100 = TURNED: zombies ignore you (ignoreme), your guns do nothing to them, your melee hits x4; health full.
//     The next round start cures you (back to 0).
//   bw_p2_turned 0 off | 1 ON | 2 FAST
// HUD (lua): bw_p2_hud_turn = the host's "INFECTION n%" / "TURNED" or "".
// Kronos rules: no literal 0 (level.bw_tz = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2t_gsc = "loaded", bw_p2t_dbg = last step.

autoexec bw_t_init()
{
    level thread bw_t_main();
}

bw_t_main()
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
    level.bw_tz = int("0");
    level.bw_t_round = level.bw_tz;
    level.bw_t_turns = level.bw_tz;
    level.bw_t_last_hud = "";
    setdvar("bw_p2_hud_turn", "");
    setdvar("bw_p2t_gsc", "loaded");
    setdvar("bw_p2t_dbg", "main");
    level zombie_utils::register_zombie_agent_damage_callback(&bw_t_on_damage);
    level callback::add(#"player_powerup", &bw_t_on_powerup);
    level callback::add(#"player_spawned", &bw_t_spawned);
    level thread bw_t_loop();
    setdvar("bw_p2t_dbg", "hooked");
}

bw_t_mode()
{
    if (getdvarint("bw_enabled", 1) < 1)
    {
        return level.bw_tz;
    }
    return getdvarint("bw_p2_turned", level.bw_tz);
}

bw_t_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_t_running))
    {
        return;
    }
    self.bw_t_running = 1;
    self thread bw_t_player();
}

bw_t_loop()
{
    for (;;)
    {
        wait 0.5;
        if (isdefined(level.players))
        {
            for (level.bw_t_pi = level.bw_tz; level.bw_t_pi < level.players.size; level.bw_t_pi++)
            {
                level.bw_t_pp = level.players[level.bw_t_pi];
                if (isdefined(level.bw_t_pp) && isplayer(level.bw_t_pp) && !isdefined(level.bw_t_pp.bw_t_running))
                {
                    level.bw_t_pp.bw_t_running = 1;
                    level.bw_t_pp thread bw_t_player();
                }
            }
        }
        // the next round cures every turned player
        level.bw_t_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_t_rn) && level.bw_t_rn != level.bw_t_round)
        {
            level.bw_t_round = level.bw_t_rn;
            for (level.bw_t_ci = level.bw_tz; level.bw_t_ci < level.players.size; level.bw_t_ci++)
            {
                level.bw_t_cp = level.players[level.bw_t_ci];
                if (isdefined(level.bw_t_cp) && isdefined(level.bw_t_cp.bw_t_turned))
                {
                    level.bw_t_cp bw_t_cure();
                }
            }
        }
        // the host's meter for the HUD
        level.bw_t_hud = "";
        if (bw_t_mode() >= 1 && isdefined(level.players) && level.players.size >= 1 && isdefined(level.players[level.bw_tz]))
        {
            level.bw_t_hp = level.players[level.bw_tz];
            if (isdefined(level.bw_t_hp.bw_t_turned))
            {
                level.bw_t_hud = "TURNED: only your melee hurts zombies until the next round";
            }
            else if (isdefined(level.bw_t_hp.bw_t_inf) && level.bw_t_hp.bw_t_inf >= 1)
            {
                level.bw_t_hud = "INFECTION " + int(level.bw_t_hp.bw_t_inf) + "%";
            }
        }
        if (level.bw_t_hud != level.bw_t_last_hud)
        {
            level.bw_t_last_hud = level.bw_t_hud;
            setdvar("bw_p2_hud_turn", level.bw_t_hud);
        }
    }
}

// self = player, every 0.1 s
bw_t_player()
{
    self endon(#"disconnect");
    self.bw_t_inf = level.bw_tz;
    self.bw_t_lasthp = undefined;
    self.bw_t_hit_at = level.bw_tz;
    self.bw_t_decay_at = level.bw_tz;
    for (;;)
    {
        wait 0.1;
        self.bw_t_m = bw_t_mode();
        if (self.bw_t_m < 1)
        {
            if (isdefined(self.bw_t_turned))
            {
                self bw_t_cure();
            }
            self.bw_t_inf = level.bw_tz;
            self.bw_t_lasthp = undefined;
            continue;
        }
        if (!isalive(self) || !isdefined(self.health))
        {
            self.bw_t_lasthp = undefined;
            continue;
        }
        if (istrue(self.inlaststand))
        {
            self.bw_t_was_down = 1;
            self.bw_t_lasthp = undefined;
            continue;
        }
        if (isdefined(self.bw_t_was_down))
        {
            self.bw_t_was_down = undefined;
            if (self.bw_t_inf > 40)
            {
                self.bw_t_inf = 40;
            }
        }
        if (isdefined(self.bw_t_turned))
        {
            self.ignoreme = 1;
            self.bw_t_lasthp = self.health;
            continue;
        }
        // a zombie hit: health went down with a zombie close by
        if (isdefined(self.bw_t_lasthp) && self.health < self.bw_t_lasthp && bw_t_zombie_near(self.origin, 150))
        {
            self.bw_t_gain = 8;
            if (self.bw_t_m == 2)
            {
                self.bw_t_gain = 16;
            }
            self.bw_t_inf = self.bw_t_inf + self.bw_t_gain;
            self.bw_t_hit_at = gettime();
            if (self.bw_t_inf >= 100)
            {
                self bw_t_turn();
            }
        }
        else if (self.bw_t_inf >= 1 && gettime() - self.bw_t_hit_at > 8000 && gettime() - self.bw_t_decay_at > 1000)
        {
            self.bw_t_decay_at = gettime();
            self.bw_t_inf = self.bw_t_inf - 1;
        }
        self.bw_t_lasthp = self.health;
    }
}

bw_t_zombie_near(org, r)
{
    level.bw_t_zorg = org;
    level.bw_t_zr = r;
    level.bw_t_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_t_zl))
    {
        return level.bw_tz;
    }
    for (level.bw_t_zi = level.bw_tz; level.bw_t_zi < level.bw_t_zl.size; level.bw_t_zi++)
    {
        if (isdefined(level.bw_t_zl[level.bw_t_zi]) && isalive(level.bw_t_zl[level.bw_t_zi]) && distance(level.bw_t_zl[level.bw_t_zi].origin, level.bw_t_zorg) < level.bw_t_zr)
        {
            return 1;
        }
    }
    return level.bw_tz;
}

// self = player
bw_t_turn()
{
    self.bw_t_turned = 1;
    self.bw_t_inf = 100;
    self.ignoreme = 1;
    if (isdefined(self.maxhealth) && self.maxhealth >= 1)
    {
        self.health = self.maxhealth;
    }
    level.bw_t_turns = level.bw_t_turns + 1;
    self iprintlnbold("^1YOU HAVE TURNED! ^7zombies ignore you; only your melee hurts them (x4) until the next round");
    if (isdefined(level.players))
    {
        for (level.bw_t_ti = level.bw_tz; level.bw_t_ti < level.players.size; level.bw_t_ti++)
        {
            if (isdefined(level.players[level.bw_t_ti]) && level.players[level.bw_t_ti] != self)
            {
                level.players[level.bw_t_ti] iprintln("A teammate has TURNED");
            }
        }
    }
    setdvar("bw_p2t_dbg", "turned " + level.bw_t_turns);
}

bw_t_cure()
{
    self.bw_t_turned = undefined;
    self.bw_t_inf = level.bw_tz;
    self.ignoreme = level.bw_tz;
    self iprintlnbold("^2CURED: ^7you are human again");
}

// a Max Ammo halves everyone's infection
bw_t_on_powerup(params)
{
    if (bw_t_mode() < 1 || !isdefined(params) || !isdefined(params.powerup) || !isdefined(level.players))
    {
        return;
    }
    if (!(params.powerup.str_powerup === "full_ammo" || params.powerup.str_powerup === "max_ammo"))
    {
        return;
    }
    for (level.bw_t_mi = level.bw_tz; level.bw_t_mi < level.players.size; level.bw_t_mi++)
    {
        level.bw_t_mp = level.players[level.bw_t_mi];
        if (isdefined(level.bw_t_mp) && isdefined(level.bw_t_mp.bw_t_inf) && !isdefined(level.bw_t_mp.bw_t_turned) && level.bw_t_mp.bw_t_inf >= 2)
        {
            level.bw_t_mp.bw_t_inf = int(level.bw_t_mp.bw_t_inf / 2);
            level.bw_t_mp iprintln("MAX AMMO: infection halved");
        }
    }
}

// self = zombie: a turned player's guns do nothing, his melee x4
bw_t_on_damage(dmg_struct)
{
    if (level.bw_t_turns < 1)
    {
        return -1;
    }
    self.bw_t_ds = dmg_struct;
    if (!isdefined(self.bw_t_ds) || !isdefined(self.bw_t_ds.idamage) || !isdefined(self.bw_t_ds.eattacker))
    {
        return -1;
    }
    if (!isplayer(self.bw_t_ds.eattacker) || !isdefined(self.bw_t_ds.eattacker.bw_t_turned))
    {
        return -1;
    }
    if (self.bw_t_ds.smeansofdeath === "MOD_MELEE")
    {
        return int(self.bw_t_ds.idamage * 4);
    }
    return level.bw_tz;
}
