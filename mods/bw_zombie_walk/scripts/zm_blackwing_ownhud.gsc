#using scripts\common\utility;
#using scripts\mp\callouts;

// Blackwing OWN MAP SCREEN (12-23, owner's Station video of 02:38). Our own code. Only on our own maps (level.bw_own).
// 1. COMPASS: "JANUS TOWERS PLAZA" stood under the compass. BO7 looks up the area name by the place on ITS map, which lies far below ours.
//    Every area gets the number of "none" here, so its lookup goes on and finds nothing. bw_ownhud_area "0" = off (before the match).
// 2. WHITE START: about 3.5 seconds of white when the match begins. BO7 has one kind of white cover (white_screen_overlay: nuke, quests), on the player
//    or on the level); in the first 20 s of a match it is made clear again. NOT proven that this is the cover of the video: the log line
//    "k1 ownhud: white" says so, no line = it was another thing. bw_ownhud_white "0" = off.
// 3. MAIN QUEST: our map script asks the Forge tool for "Disable Objectives" (hides BO7's quest text). That also SKIPS the main quest of the BO7 map
//    to just before its boss, seen in the video as "main quest moved up to just before the boss" during the white. Here the skip is marked as
//    already done before it starts, the text stays hidden. Likely the cause of the white start, NOT proven. bw_ownhud_quest "0" = off.
// Kronos rules kept: no literal 0, state on level fields, no local across a wait.

autoexec bwh_init()
{
    level thread bwh_main();
}

bwh_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    waitframe();
    if (!utility::iszm())
    {
        return;
    }
    level.bwh_z = int("0");
    level.bwh_none = int("-1");
    level.bwh_w = level.bwh_z;
    level thread bwh_white();
    level thread bwh_quest();
    while (!isdefined(level.bw_own) || !isdefined(level.players) || level.players.size < 1)
    {
        wait 0.5;
    }
    if (getdvar(@"bw_ownhud_area", "") == "0")
    {
        return;
    }
    if (!isdefined(level.calloutglobals) || !isdefined(level.calloutglobals.areaidmap))
    {
        bwh_log("no area names in this match");
        return;
    }
    level.bwh_k = getarraykeys(level.calloutglobals.areaidmap);
    for (level.bwh_i = level.bwh_z; level.bwh_i < level.bwh_k.size; level.bwh_i++)
    {
        level.calloutglobals.areaidmap[level.bwh_k[level.bwh_i]] = level.bwh_none;
    }
    bwh_log("area names of BO7's map off: " + level.bwh_k.size);
    while (true)
    {
        foreach (p in level.players)
        {
            if (isdefined(p) && isdefined(p.calloutarea) && p.calloutarea != "none")
            {
                p callouts::setplayercalloutarea("none");     // sends the "no area" number to the screen
            }
        }
        wait 1;
    }
}

bwh_quest()
{
    level endon(#"game_ended");
    while (!isdefined(level.bw_own))
    {
        waitframe();
    }
    if (getdvar(@"bw_ownhud_quest", "") == "0")
    {
        return;
    }
    if (isdefined(level.ztd_mqdone))
    {
        bwh_log("the main quest was already moved before our map began");
        return;
    }
    level.ztd_mqdone = 1;     // modtools_zm_reward: ztd_mqskip() leaves at once
    bwh_log("BO7's main quest is not skipped to its boss");
}

bwh_white()
{
    level endon(#"game_ended");
    while (!isdefined(level.bw_own) || !isdefined(level.players) || level.players.size < 1)
    {
        wait 0.1;
    }
    if (getdvar(@"bw_ownhud_white", "") == "0")
    {
        return;
    }
    level.bwh_t = gettime() + 20000;
    level.bwh_t0 = gettime();
    while (gettime() < level.bwh_t)
    {
        if (isdefined(level.white_screen_overlay))
        {
            bwh_clear(level.white_screen_overlay, "level");
        }
        foreach (p in level.players)
        {
            if (isdefined(p) && isdefined(p.white_screen_overlay))
            {
                bwh_clear(p.white_screen_overlay, "player");
            }
        }
        waitframe();
    }
}

bwh_clear(h, who)
{
    if (level.bwh_w < 1)
    {
        level.bwh_w = 1;
        bwh_log("white cover on the " + who + " taken away, " + (gettime() - level.bwh_t0) + " ms after the start of our map");
    }
    h fadeovertime(0.05);
    h.alpha = level.bwh_z;
}

bwh_log(msg)
{
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    setdvar("bw_bots_msg_" + (level.bw_bots_message_seq % 32), "" + level.bw_bots_message_seq + "|k1 ownhud: " + msg);
    setdvar("bw_bots_msg_seq", "" + level.bw_bots_message_seq);
}
