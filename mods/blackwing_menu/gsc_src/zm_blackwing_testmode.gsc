#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\mp\zm\zm_utility;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;

// Blackwing Station: TEST MODE (BO7 Kronos), 11-29. Owner: "lots of points and God mode on by default" while we test.
// MUST BE OFF FOR A RELEASE: py -3 blackwing_bo7_prototype\tools\testmode_switch.py off (release_check.py warns).
//
// When test mode is on, every real player (not bots / computer teammates):
//   - has god mode: dvar bw_godmode 1 (the same switch the self-test uses; zm_blackwing_menu.gsc applies it every
//     0.25 s) and this script also sets it on the player itself (takedamage 0 + full health), re-checked every 1 s,
//     so spawns, respawns and revives are covered;
//   - gets bw_test_points Essence (default 500000) the first time he is seen playing, and is topped back up to that
//     whenever he drops below a fifth of it (100000 by default).
// SWITCH (first that applies):
//   dvar bw_testmode "1" = on, "0" = off (BO7 Settings > BLACKWING STATION: TEST MODE), anything else / unset =
//   file cod25\kronos\blackwing_testmode\settings.json with values.run = 1 (tools\testmode_switch.py on|off|status;
//   values.points there is used while dvar bw_test_points is unset). The file is read once per match.
// Off again (dvar 0 in a match): god mode is put back off (only if this script turned it on); points are kept.
// Paused while the self-test tour runs (it switches god mode itself and checks prices / health).
// Tells the Lua (lua\blackwing_testmode_post.lua): dvar bw_tm_active 1|0 (red TEST MODE tag on screen) and log lines
// in the ring buffer bw_tm_msg_seq + bw_tm_msg_<seq % 16> = "seq|text" -> poi_reg.log "k1 mod: blackwing testmode: ...".
// KRONOS RULES: no literal 0 (zero = level.bwtm_z = int("0")), no array literals, state on level / player fields only,
// index loops, calls nothing in another mod file (reads the self-test's level.bwst_ran / bwst_secs fields only).

autoexec bwtm_init()
{
    level thread bwtm_main();
}

bwtm_main()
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
    level.bwtm_z = int("0");
    level.bwtm_seq = level.bwtm_z;
    level.bwtm_on = level.bwtm_z;
    level.bwtm_file_on = level.bwtm_z;
    level.bwtm_file_pts = level.bwtm_z;
    level.bwtm_godset = level.bwtm_z;
    level.bwtm_busy = level.bwtm_z;
    level.bwtm_dfl = 500000;
    level.bwtm_amt = level.bwtm_dfl;
    level.bwtm_low = 100000;
    level.bwtm_src = "-";
    setdvar("bw_tm_msg_seq", "0");
    setdvar("bw_tm_active", "0");
    setdvar("bw_testmode_gsc", "loaded");
    level.bwtm_fs = nengine_store_load("blackwing_testmode", "settings");
    if (isdefined(level.bwtm_fs) && level.bwtm_fs)
    {
        level.bwtm_fv = nengine_store_get("blackwing_testmode", "run");
        if (isdefined(level.bwtm_fv) && ("" + level.bwtm_fv) == "1")
        {
            level.bwtm_file_on = 1;
        }
        level.bwtm_fp = nengine_store_get("blackwing_testmode", "points");
        if (isdefined(level.bwtm_fp))
        {
            level.bwtm_file_pts = int("" + level.bwtm_fp);
        }
    }
    level.bwtm_dv = getdvar("bw_testmode");
    if (!isdefined(level.bwtm_dv))
    {
        level.bwtm_dv = "";
    }
    bwtm_say("loaded: switch file " + (level.bwtm_file_on >= 1 ? "ON" : "off") + ", dvar bw_testmode '" + level.bwtm_dv + "'");
    // dvars live for the whole game session: god mode this script turned on in an earlier match goes back off when
    // test mode is not wanted any more (switch file removed between matches)
    if (getdvar("bw_tm_godset") == "1" && bwtm_wanted() < 1)
    {
        setdvar("bw_tm_godset", "0");
        if (getdvar("bw_godmode") == "1")
        {
            setdvar("bw_godmode", "0");
            bwtm_say("test mode off: god mode from an earlier test-mode match put back off");
        }
    }
    level callback::add(#"player_spawned", &bwtm_player_spawned);
    for (;;)
    {
        bwtm_tick();
        wait 1;
    }
}

// one log line for the Lua (ring buffer of 16)
bwtm_say(text)
{
    level.bwtm_st = text;
    level.bwtm_seq = level.bwtm_seq + 1;
    setdvar("bw_tm_msg_" + (level.bwtm_seq % 16), "" + level.bwtm_seq + "|" + level.bwtm_st);
    setdvar("bw_tm_msg_seq", "" + level.bwtm_seq);
}

// which switch says what: dvar 1 / 0 wins, else the store file
bwtm_wanted()
{
    level.bwtm_dv = getdvar("bw_testmode");
    if (!isdefined(level.bwtm_dv))
    {
        level.bwtm_dv = "";
    }
    if (level.bwtm_dv == "1")
    {
        level.bwtm_src = "dvar bw_testmode 1";
        return 1;
    }
    if (level.bwtm_dv == "0")
    {
        level.bwtm_src = "dvar bw_testmode 0";
        return level.bwtm_z;
    }
    if (level.bwtm_file_on >= 1)
    {
        level.bwtm_src = "switch file kronos/blackwing_testmode/settings.json";
        return 1;
    }
    level.bwtm_src = "no switch";
    return level.bwtm_z;
}

bwtm_read_amount()
{
    level.bwtm_dflt = level.bwtm_dfl;
    if (level.bwtm_file_pts >= 1)
    {
        level.bwtm_dflt = level.bwtm_file_pts;
    }
    level.bwtm_amt = getdvarint("bw_test_points", level.bwtm_dflt);
    if (!isdefined(level.bwtm_amt) || level.bwtm_amt < 1)
    {
        level.bwtm_amt = level.bwtm_dflt;
    }
    level.bwtm_low = int(level.bwtm_amt / 5);
}

// self = the entity to check
bwtm_is_real()
{
    if (!isdefined(self) || !isplayer(self) || isbot(self) || isdefined(self.bw_is_bot))
    {
        return level.bwtm_z;
    }
    return 1;
}

bwtm_tick()
{
    level.bwtm_want = bwtm_wanted();
    if (level.bwtm_want >= 1 && level.bwtm_on < 1)
    {
        level.bwtm_on = 1;
        bwtm_read_amount();
        setdvar("bw_tm_active", "1");
        bwtm_say("ON (" + level.bwtm_src + "): god mode + " + level.bwtm_amt + " points, top up below " + level.bwtm_low);
        iprintlnbold("^1TEST MODE^7 on: god mode + " + level.bwtm_amt + " points (turn OFF before a release)");
    }
    else if (level.bwtm_want < 1 && level.bwtm_on >= 1)
    {
        level.bwtm_on = level.bwtm_z;
        setdvar("bw_tm_active", "0");
        bwtm_god_off();
        bwtm_say("OFF (" + level.bwtm_src + "): god mode back off, points kept");
    }
    if (level.bwtm_on < 1)
    {
        return;
    }
    bwtm_read_amount();
    // the self-test tour switches god mode itself and checks prices / health: hands off while it runs
    level.bwtm_was_busy = level.bwtm_busy;
    level.bwtm_busy = level.bwtm_z;
    if (isdefined(level.bwst_ran) && level.bwst_ran >= 1 && !isdefined(level.bwst_secs))
    {
        level.bwtm_busy = 1;
    }
    // 11-29 PERK FIXES: also hands off while the PERK SWEEP (zm_blackwing_perktest.gsc) runs. Its health tests switch
    // god mode off for a moment and set health low; the 1 s full heal here + bw_godmode 1 made every heal / regen /
    // Second Wind / Dying Wish reading "healed to full" (11-29 sweep: Mainframe Surge 149 at every level), and the
    // 100000 top-up undid the sweep's 5000-Essence interest test.
    level.bwtm_pts_st = getdvar("bw_perktest_state");
    if (isdefined(level.bwtm_pts_st) && (level.bwtm_pts_st == "running" || level.bwtm_pts_st == "restoring"))
    {
        level.bwtm_busy = 2;
    }
    if (level.bwtm_busy != level.bwtm_was_busy)
    {
        if (level.bwtm_busy >= 2)
        {
            bwtm_say("paused: the perk sweep is running");
        }
        else if (level.bwtm_busy >= 1)
        {
            bwtm_say("paused: the self-test tour is running");
        }
        else
        {
            bwtm_say("resumed: self-test tour / perk sweep done");
        }
    }
    if (level.bwtm_busy >= 1)
    {
        return;
    }
    if (getdvar("bw_godmode") != "1")
    {
        setdvar("bw_godmode", "1");
        setdvar("bw_tm_godset", "1");
        level.bwtm_godset = 1;
        bwtm_say("god mode: bw_godmode set to 1");
    }
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bwtm_i = level.bwtm_z; level.bwtm_i < level.players.size; level.bwtm_i++)
    {
        level.bwtm_p = level.players[level.bwtm_i];
        if (isdefined(level.bwtm_p) && level.bwtm_p bwtm_is_real() >= 1)
        {
            level.bwtm_p bwtm_apply();
        }
    }
    level.bwtm_p = undefined;
}

// self = a real player: god mode on him + the points
bwtm_apply()
{
    if (!isdefined(self) || !isalive(self))
    {
        return;
    }
    if (isdefined(self.sessionstate) && self.sessionstate != "playing")
    {
        return;
    }
    if (isdefined(level.var_c998633bab11f3f8) && level.var_c998633bab11f3f8)
    {
        self.takedamage = int("0");
        self.bwtm_god = 1;
    }
    if ((!isdefined(self.inlaststand) || !self.inlaststand) && isdefined(self.maxhealth))
    {
        if (!isdefined(self.health) || self.health < self.maxhealth)
        {
            self.health = self.maxhealth;
        }
    }
    self.bwtm_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.bwtm_pts))
    {
        return;
    }
    self.bwtm_name = "?";
    if (isdefined(self.name))
    {
        self.bwtm_name = "" + self.name;
    }
    if (!isdefined(self.bwtm_given))
    {
        self.bwtm_given = 1;
        if (self.bwtm_pts < level.bwtm_amt)
        {
            self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwtm_amt);
            bwtm_say("points: gave " + self.bwtm_name + " " + level.bwtm_amt + " (had " + self.bwtm_pts + ")");
        }
        else
        {
            bwtm_say("points: " + self.bwtm_name + " already has " + self.bwtm_pts);
        }
        return;
    }
    if (self.bwtm_pts < level.bwtm_low)
    {
        self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(level.bwtm_amt);
        bwtm_say("points: topped " + self.bwtm_name + " up " + self.bwtm_pts + " -> " + level.bwtm_amt);
    }
}

// spawn / respawn: apply at once instead of waiting up to 1 s
bwtm_player_spawned(params)
{
    if (!isdefined(level.bwtm_z) || level.bwtm_on < 1 || level.bwtm_busy >= 1)
    {
        return;
    }
    if (self bwtm_is_real() < 1)
    {
        return;
    }
    self bwtm_apply();
}

bwtm_god_off()
{
    if (level.bwtm_godset >= 1)
    {
        level.bwtm_godset = level.bwtm_z;
        setdvar("bw_godmode", "0");
        setdvar("bw_tm_godset", "0");
    }
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bwtm_i = level.bwtm_z; level.bwtm_i < level.players.size; level.bwtm_i++)
    {
        level.bwtm_p = level.players[level.bwtm_i];
        if (isdefined(level.bwtm_p) && isdefined(level.bwtm_p.bwtm_god))
        {
            level.bwtm_p.bwtm_god = undefined;
            if (isdefined(level.var_c998633bab11f3f8) && level.var_c998633bab11f3f8)
            {
                level.bwtm_p.takedamage = 1;
            }
        }
    }
    level.bwtm_p = undefined;
}
