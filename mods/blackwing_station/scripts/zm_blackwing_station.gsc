#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;

// Blackwing Station: Outbreak — Survival Map Controller (BO7 Kronos)
// Activates when launched from the "Blackwing Station: Outbreak" Survival tile (bw_station_active = 1).

autoexec bw_station_init()
{
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81("on_round_start", &bw_station_round_start);
    level thread bw_station_main();
}

bw_station_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;

    if (!getdvarint("bw_station_active", 0))
    {
        return;
    }

    level.bw_station_best = 0;
    if (nengine_store_load("blackwing_station", "session"))
    {
        if (isdefined(nengine_store_get("blackwing_station", "best_round")) && nengine_store_get("blackwing_station", "best_round") > 0)
        {
            level.bw_station_best = nengine_store_get("blackwing_station", "best_round");
        }
    }

    nengine_store_set("blackwing_station", "status", "active");
    nengine_store_set("blackwing_station", "map", "zm_sat_firefly");
    nengine_store_set("blackwing_station", "best_round", level.bw_station_best);
    nengine_store_save("blackwing_station", "session");
}

bw_station_round_start(params)
{
    if (!getdvarint("bw_station_active", 0))
    {
        return;
    }
    r = namespace_7942a9cf653f89::function_c00961f92fc28240();
    if (!isdefined(r))
    {
        return;
    }
    if (!isdefined(level.bw_station_best))
    {
        level.bw_station_best = 0;
    }
    if (r > level.bw_station_best)
    {
        level.bw_station_best = r;
    }
    nengine_store_set("blackwing_station", "last_round", r);
    nengine_store_set("blackwing_station", "best_round", level.bw_station_best);
    nengine_store_save("blackwing_station", "session");
}
