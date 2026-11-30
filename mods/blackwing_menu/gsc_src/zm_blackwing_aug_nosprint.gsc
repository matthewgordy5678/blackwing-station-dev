#using scripts\common\utility;

// Blackwing Station (11-29, Augments agent, parity row "holocron dvars"): holocron HOTH publishes bw_ph_nosprint 1
// (zm_blackwing_parity_holocrons.gsc) = no sprinting. Kept in its OWN file on purpose: allowsprint is a known name to
// acts but no other BO7 script of ours calls it yet, so if it does not exist at runtime only this tiny file fails, not
// the perks script. Checked once a second; only changes a player when the dvar changed.
// Kronos rules: no literal 0 (int("0")), state on level.* / self.* fields.

autoexec bw_ns_init()
{
    level thread bw_ns_main();
}

bw_ns_main()
{
    wait 5;
    level.bw_ns_zero = int("0");
    setdvar("bw_ns_gsc", "loaded");
    for (;;)
    {
        wait 1;
        level.bw_ns_v = getdvarint("bw_ph_nosprint", level.bw_ns_zero);
        if (!isdefined(level.players))
        {
            continue;
        }
        foreach (p in level.players)
        {
            if (!isdefined(p) || !isplayer(p))
            {
                continue;
            }
            if (!isdefined(p.bw_ns_last) || p.bw_ns_last != level.bw_ns_v)
            {
                p.bw_ns_last = level.bw_ns_v;
                if (level.bw_ns_v >= 1)
                {
                    p allowsprint(level.bw_ns_zero);
                    p iprintln("HOLOCRON: no sprinting");
                }
                else
                {
                    p allowsprint(1);
                }
            }
        }
    }
}
