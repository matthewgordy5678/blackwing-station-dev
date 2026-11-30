//==============================================================================
// zm_blackwing_proto.gsc
// Blackwing Station BO7 Geometry Prototype — GSC stub
//
// Triggers the Lua prototype loader on Zombies map start. The actual prop
// spawning is handled by lua/zm_blackwing_proto_post.lua reading the JSON
// manifest produced by tools/map_to_proto.py.
//
// Safety: standalone stub. Does not edit live mods, BO3 source, or base-game
// assets. Does not reference BO3 .ff/.xpak files.
//==============================================================================

#using scripts\common\utility;

function zm_blackwing_proto_init()
    level thread zm_blackwing_proto_monitor();
end

function zm_blackwing_proto_monitor()
    level waittill("connected");

    // Wait until we're in a Zombies match (not frontend)
    for (;;)
    {
        wait 0.5;

        if (level.zombiemode && !isdefined(level.blackwing_proto_started))
        {
            level.blackwing_proto_started = true;

            // Signal the Lua loader via dvar
            setdvar("bw_proto_check_t", "1");

            // Try to call the Lua-exposed spawn function if available
            if (isdefined(level.clua_call))
            {
                level.clua_call("BlackwingProtoSpawn");
            }

            // Log status
            if (isdefined(level.thread_print))
            {
                level thread level.thread_print("[BlackwingProto] GSC stub: prototype signaled");
            }

            break;
        }
    }
}

// Auto-exec on map load
autoexec zm_blackwing_proto_init();
