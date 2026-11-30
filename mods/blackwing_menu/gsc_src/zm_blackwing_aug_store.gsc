#using scripts\common\utility;

// Blackwing Station (11-29, Augments agent): the Augments-page picks reach the match.
// Lua cannot CREATE a dvar (12:15 log: "dvar write check bw_aug_perks: wrote '24:1' read 'nil'"), so this script:
//   1. at match start creates every Augments dvar (setdvar) - filled from the Kronos store file
//      kronos\blackwing_augments\loadout.json when the dvar is still empty - so the Lua (blackwing_augments_post.lua,
//      which keeps the picks in memory) can write its values into them a second later;
//   2. every 2 s saves any changed value back to the store file, so the picks survive a game restart and are in the
//      dvars (and the Augments page) after the next match start.
// zm_blackwing_perks.gsc (loadout + augments + BO7 perk levels) and zm_blackwing_fieldup.gsc read the dvars as before.
// Kronos rules: no literal 0 (int("0")), state on level.* fields, level vars set from a thread after a wait.

autoexec bw_as_init()
{
    level thread bw_as_main();
}

bw_as_main()
{
    waitframe();
    level.bw_as_keys = [];
    level.bw_as_keys[level.bw_as_keys.size] = "bw_aug_perks";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_aug_bo7";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_aug_fx";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_aug_eq_p";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_aug_eq_a";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_aug_eq_f";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_am_pick";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_fu_pick";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_am_aug";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_am_fx";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_fu_aug";
    level.bw_as_keys[level.bw_as_keys.size] = "bw_fu_fx";
    level.bw_as_last = [];
    level.bw_as_loaded = nengine_store_load("blackwing_augments", "loadout");
    level.bw_as_filled = int("0");
    for (level.bw_as_i = int("0"); level.bw_as_i < level.bw_as_keys.size; level.bw_as_i++)
    {
        level.bw_as_k = level.bw_as_keys[level.bw_as_i];
        level.bw_as_v = getdvar(level.bw_as_k);
        if (!isdefined(level.bw_as_v))
        {
            level.bw_as_v = "";
        }
        if (level.bw_as_v == "" && level.bw_as_loaded)
        {
            level.bw_as_s = nengine_store_get("blackwing_augments", level.bw_as_k);
            if (isdefined(level.bw_as_s))
            {
                level.bw_as_v = "" + level.bw_as_s;
                if (level.bw_as_v != "")
                {
                    level.bw_as_filled = level.bw_as_filled + 1;
                }
            }
        }
        // creates the dvar (also when empty) so the Lua can write it
        setdvar(level.bw_as_k, level.bw_as_v);
        level.bw_as_last[level.bw_as_k] = level.bw_as_v;
    }
    setdvar("bw_as_gsc", "loaded store=" + (level.bw_as_loaded ? "yes" : "no") + " filled=" + level.bw_as_filled);
    for (;;)
    {
        wait 2;
        level.bw_as_dirty = int("0");
        for (level.bw_as_i = int("0"); level.bw_as_i < level.bw_as_keys.size; level.bw_as_i++)
        {
            level.bw_as_k = level.bw_as_keys[level.bw_as_i];
            level.bw_as_v = getdvar(level.bw_as_k);
            if (!isdefined(level.bw_as_v))
            {
                level.bw_as_v = "";
            }
            if (!isdefined(level.bw_as_last[level.bw_as_k]) || level.bw_as_last[level.bw_as_k] != level.bw_as_v)
            {
                level.bw_as_last[level.bw_as_k] = level.bw_as_v;
                nengine_store_set("blackwing_augments", level.bw_as_k, level.bw_as_v);
                level.bw_as_dirty = 1;
            }
        }
        if (level.bw_as_dirty >= 1)
        {
            nengine_store_set("blackwing_augments", "status", "ok");
            nengine_store_save("blackwing_augments", "loadout");
            setdvar("bw_as_gsc", "saved " + gettime());
        }
    }
}
