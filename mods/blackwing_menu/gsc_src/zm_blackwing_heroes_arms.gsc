#using scripts\common\utility;

// Blackwing Station: Outbreak - HERO PACKAGE first-person arms + optional head (BO7 Kronos), 11-29. EXPERIMENT, own file.
// setviewmodel and attach are not used by any working BO7 script on this PC, so they may not be BO7 builtins. An unknown builtin
// stops the WHOLE file from linking (11-29 getdvarstring lesson), so it lives here and not in zm_blackwing_heroes.gsc:
// if poi_reg.log says "zm_blackwing_heroes_arms.gsc not linked", only this experiment is gone.
// Only needed for route-B heroes (setmodel bodies); route-A heroes wear a real BO7 skin, which brings its own arms.
// Dvars read : bw_hero_arms (manual override, any vm_* model name), bw_hero_arms_want + bw_hero_arms_seq (written by
//              zm_blackwing_heroes.gsc after every route-B apply), bw_hero_arms_try (1 = on, default; 0 = off).
//              bw_hero_head_want + bw_hero_detach_seq (head model to attach after a real detachall + setmodel).
// Dvar set   : bw_hero_arms_status ("linked" as soon as the file runs).
// Each want/seq pair is tried ONCE (marked done before the call) so a failing call is never repeated every second.

autoexec bwha_init()
{
    level thread bwha_main();
}

bwha_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 2;
    level.bwha_z = int("0");
    level.bwha_done = "";
    level.bwha_hdone = getdvar(@"bw_hero_detach_seq", "none");
    setdvar("bw_hero_arms_status", "linked");
    for (;;)
    {
        wait 1;
        level bwha_tick();
    }
}

bwha_host()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return undefined;
    }
    for (level.bwha_i = level.bwha_z; level.bwha_i < level.players.size; level.bwha_i++)
    {
        level.bwha_c = level.players[level.bwha_i];
        if (isdefined(level.bwha_c) && !isbot(level.bwha_c) && level.bwha_c function_b36623eefe0028c8())
        {
            return level.bwha_c;
        }
    }
    return level.players[level.bwha_z];
}

bwha_tick()
{
    if (getdvarint("bw_hero_arms_try", 1) < 1)
    {
        setdvar("bw_hero_arms_status", "linked, off (bw_hero_arms_try 0)");
        return;
    }
    level bwha_head();
    level.bwha_want = getdvar(@"bw_hero_arms", "");
    if (!isdefined(level.bwha_want) || level.bwha_want == "")
    {
        level.bwha_want = getdvar(@"bw_hero_arms_want", "");
    }
    if (!isdefined(level.bwha_want) || level.bwha_want == "")
    {
        return;
    }
    level.bwha_key = level.bwha_want + "#" + getdvar(@"bw_hero_arms_seq", "none");
    if (level.bwha_key == level.bwha_done)
    {
        return;
    }
    level.bwha_p = bwha_host();
    if (!isdefined(level.bwha_p) || !isalive(level.bwha_p) || (isdefined(level.bwha_p.inlaststand) && level.bwha_p.inlaststand))
    {
        return;
    }
    level.bwha_done = level.bwha_key;
    setdvar("bw_hero_arms_status", "calling setviewmodel " + level.bwha_want);
    level.bwha_p setviewmodel(level.bwha_want);
    setdvar("bw_hero_arms_status", "setviewmodel " + level.bwha_want + " returned (look at your arms)");
}

// optional head (bw_hero_head 1 in zm_blackwing_heroes.gsc): once per real detachall + setmodel
bwha_head()
{
    level.bwha_hseq = getdvar(@"bw_hero_detach_seq", "none");
    if (level.bwha_hseq == level.bwha_hdone)
    {
        return;
    }
    level.bwha_head = getdvar(@"bw_hero_head_want", "");
    if (!isdefined(level.bwha_head) || level.bwha_head == "")
    {
        level.bwha_hdone = level.bwha_hseq;
        return;
    }
    level.bwha_p = bwha_host();
    if (!isdefined(level.bwha_p) || !isalive(level.bwha_p))
    {
        return;
    }
    level.bwha_hdone = level.bwha_hseq;
    setdvar("bw_hero_arms_status", "calling attach " + level.bwha_head);
    level.bwha_p attach(level.bwha_head);
    setdvar("bw_hero_arms_status", "attach " + level.bwha_head + " returned");
}
