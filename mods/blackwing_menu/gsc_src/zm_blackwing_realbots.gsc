#using scripts\common\utility;

// Blackwing Station: REAL BOTS count bridge (main pc helper PLAYER BOTS RESEARCH, 11-29 ~22:05).
// The front-end Lua (lua\blackwing_playerbots_post.lua) adds real bot players in the lobby, but it has no io library
// and Kronos clamps progression.cfg test_bots to 3, so it cannot read a bigger count. This file runs in every match
// (Zombies or not): it reads the Kronos store kronos\blackwing_playerbots\settings.json values.count
// (tools\player_bots_switch.py exp realbotsN writes it) and sets dvar bw_real_bots, which the front-end Lua reads
// after the match (dvars made by GSC stay for the game session). Nothing else: no gameplay change.
// Status dvar: bw_real_bots_gsc. Kronos rules: no literal 0, values on level fields.

autoexec bwrb_init()
{
    level thread bwrb_main();
}

bwrb_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 2;
    level.bwrb_ok = nengine_store_load("blackwing_playerbots", "settings");
    if (!isdefined(level.bwrb_ok) || !level.bwrb_ok)
    {
        setdvar("bw_real_bots_gsc", "no store kronos\\blackwing_playerbots\\settings.json");
        return;
    }
    // 11-29 ~23:55 TEAM SIZE: values.total -> dvar bw_team_size, only while it is unset, so the lobby's -10 / +10
    // (blackwing_playerbots_post.lua) stays for the session. The Bot Brain reads bw_team_size as its total.
    level.bwrb_t = nengine_store_get("blackwing_playerbots", "total");
    level.bwrb_ts = "";
    if (isdefined(level.bwrb_t) && getdvar("bw_team_size") == "")
    {
        setdvar("bw_team_size", "" + level.bwrb_t);
    }
    level.bwrb_ts = " bw_team_size " + getdvar("bw_team_size");
    level.bwrb_v = nengine_store_get("blackwing_playerbots", "count");
    if (!isdefined(level.bwrb_v))
    {
        setdvar("bw_real_bots_gsc", "store has no values.count;" + level.bwrb_ts);
        return;
    }
    level.bwrb_s = "" + level.bwrb_v;
    setdvar("bw_real_bots", level.bwrb_s);
    setdvar("bw_real_bots_gsc", "bw_real_bots set " + level.bwrb_s + " from the store (reads back " + getdvar("bw_real_bots") + ");" + level.bwrb_ts);
}
