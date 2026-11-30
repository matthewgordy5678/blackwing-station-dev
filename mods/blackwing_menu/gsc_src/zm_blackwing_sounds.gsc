#using scripts\common\utility;
#using scripts\common\callbacks;

// Blackwing Station: MUSIC & SOUND MAKER hooks (made by blackwing_bo7_prototype\tools\sound_maker.pyw - do not edit,
// press 'Write hooks to the mod' there instead). Plays our sounds (Kronos Assets\Audio\bw_snd_*\<alias>.ogg) on events.
// OFF by default: does nothing unless the Kronos store kronos\blackwing_sounds\hooks.json has values.on = 1.
// Any script of ours can also play a slot: level notify(#"bw_snd_play", "<slot id>").
// Debug dvars: bw_snd_gsc (loaded / on), bw_snd_last (last slot played).
// Kronos rules: no literal 0 (int("0")), state on level / entity fields, no cross-file calls.
// Slots: none

autoexec bw_snd_init()
{
    level thread bw_snd_main();
}

bw_snd_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 2;
    level.bw_snd_z = int("0");
    level.bw_snd_on = level.bw_snd_z;
    if (nengine_store_load("blackwing_sounds", "hooks"))
    {
        level.bw_snd_v = nengine_store_get("blackwing_sounds", "on");
        if (isdefined(level.bw_snd_v) && int("" + level.bw_snd_v) >= 1)
        {
            level.bw_snd_on = 1;
        }
    }
    setdvar("bw_snd_gsc", "loaded on=" + level.bw_snd_on + " slots=0");
    if (level.bw_snd_on < 1 || !utility::iszm())
    {
        return;
    }
}

bw_snd_all(alias, id)
{
    level.bw_snd_a = alias;
    setdvar("bw_snd_last", id);
    if (!isdefined(level.players))
    {
        return;
    }
    foreach (p in level.players)
    {
        if (isdefined(p) && isplayer(p))
        {
            p playsoundtoplayer(level.bw_snd_a, p);
        }
    }
}

bw_snd_one(alias, id)
{
    setdvar("bw_snd_last", id);
    if (isdefined(self) && isplayer(self))
    {
        self playsoundtoplayer(alias, self);
    }
}
