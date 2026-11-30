#using scripts\common\utility;
#using scripts\mp\objidpoolmanager;

// Blackwing Station: Outbreak - the map marker for the PARITY 2 side tasks (PARITY 2 helper, 11-29). Our own code.
// Own file on purpose: it is the only one using the objective builtins (the same calls as custom_perks' Who's Who
// marker), so if they refuse to link here only the marker goes and the tasks still run.
// Reads level.bw_p2_mark_pos (a vector, or undefined = no marker), written by zm_blackwing_parity2_tasks.gsc.
// Debug: bw_p2m_gsc = "loaded", bw_p2m_dbg = last step.

autoexec bw_mk_init()
{
    level thread bw_mk_main();
}

bw_mk_main()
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
    level.bw_mkz = int("0");
    level.bw_mk_id = undefined;
    level.bw_mk_at = undefined;
    setdvar("bw_p2m_gsc", "loaded");
    for (;;)
    {
        wait 0.25;
        level.bw_mk_want = level.bw_p2_mark_pos;
        if (!isdefined(level.bw_mk_want))
        {
            if (isdefined(level.bw_mk_id))
            {
                objidpoolmanager::returnobjectiveid(level.bw_mk_id);
                level.bw_mk_id = undefined;
                level.bw_mk_at = undefined;
                setdvar("bw_p2m_dbg", "marker removed");
            }
            continue;
        }
        if (!isdefined(level.bw_mk_id))
        {
            level.bw_mk_id = objidpoolmanager::requestobjectiveid(1);
            if (!isdefined(level.bw_mk_id) || level.bw_mk_id == -1)
            {
                level.bw_mk_id = undefined;
                setdvar("bw_p2m_dbg", "no free objective id");
                wait 2;
                continue;
            }
            objective_position(level.bw_mk_id, level.bw_mk_want + (0, 0, 70));
            objective_state(level.bw_mk_id, "current");
            objective_icon(level.bw_mk_id, "ui_icon_zm_objective");
            objective_settint(level.bw_mk_id, 255, 200, 60);
            objective_setbackground(level.bw_mk_id, 1);
            objective_setshowdistance(level.bw_mk_id, 1);
            objective_setplayintro(level.bw_mk_id, level.bw_mkz);
            objective_setownerteam(level.bw_mk_id, undefined);
            objidpoolmanager::objective_set_is_zone(level.bw_mk_id, level.bw_mkz);
            objidpoolmanager::objective_playermask_showtoallplayers(level.bw_mk_id);
            level.bw_mk_at = level.bw_mk_want;
            setdvar("bw_p2m_dbg", "marker placed " + level.bw_mk_id);
        }
        else if (!isdefined(level.bw_mk_at) || distance(level.bw_mk_at, level.bw_mk_want) > 4)
        {
            objective_position(level.bw_mk_id, level.bw_mk_want + (0, 0, 70));
            level.bw_mk_at = level.bw_mk_want;
        }
    }
}
