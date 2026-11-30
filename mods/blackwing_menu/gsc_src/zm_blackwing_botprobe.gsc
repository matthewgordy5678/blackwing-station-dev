#using scripts\common\utility;

// Blackwing Station: Outbreak - AGENT LIMIT PROBE (main pc helper BOT BRAIN, 11-29). Its own bundle (zm_bwb_botprobe):
// getmaxagents() / getfreeagentcount() exist in the BO7 game scripts (mp/agents/agent_common.gsc, agent_init.gsc) but
// no working mod uses them yet; if Kronos refuses to link them only this file is lost.
// While the brain's max-zombies test runs (level.bwbb_zc >= 1 from zm_blackwing_botbrain.gsc, switch zcap N), it logs
// every 10 s through the bw_bots_msg ring: "agents: max M, free F, zombies alive A".
// Kronos rules: no literal 0, values on level fields, no calls into our other files.

autoexec bwap_init()
{
    level thread bwap_main();
}

bwap_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    level.bwap_z = int("0");
    for (;;)
    {
        wait 10;
        if (!isdefined(level.bwbb_zc) || level.bwbb_zc < 1)
        {
            continue;
        }
        if (!isdefined(level.bwap_said))
        {
            level.bwap_said = 1;
            bwap_say("STEP agent probe: about to call getmaxagents / getfreeagentcount");
        }
        level.bwap_m = getmaxagents();
        level.bwap_f = getfreeagentcount();
        level.bwap_a = "?";
        if (isdefined(level.bwbb_zal))
        {
            level.bwap_a = "" + level.bwbb_zal;
        }
        bwap_say("agents: max " + level.bwap_m + ", free " + level.bwap_f + ", zombies alive " + level.bwap_a);
    }
}

bwap_say(message)
{
    level.bwap_msg = message;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    level.bwap_seq = level.bw_bots_message_seq;
    setdvar("bw_bots_msg_" + (level.bwap_seq % 32), "" + level.bwap_seq + "|" + level.bwap_msg);
    setdvar("bw_bots_msg_seq", "" + level.bwap_seq);
    setdvar("bw_bots_msg", "" + level.bwap_seq + "|" + level.bwap_msg);
}
