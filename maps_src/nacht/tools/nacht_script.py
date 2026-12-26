"""nacht_script.py (Claude 2, 2026-12-22): the own-maps script also knows Nacht's own map zm_bw_nacht. Reads the installed script, writes a new file.

   py -3.12 -B nacht_script.py <new .gsc> [studio | ruby]

Nothing is taken away: started on Ashes, Nacht stands where it stood. Every place must be found exactly once, otherwise nothing is written."""
import os, sys
S = 'C:/BO7 Kronos/cod25/kronos/mods/blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc'
LEAF = 'door_wood_ornate_large_exterior_01_mp_wear'


PENS = {  # where a zombie is made before it is set to its place: offset from Nacht's origin (975, 2715, 5096); bw_kia_z is 0
    'studio': '(1162, level.bw_kia_z - 1745, level.bw_kia_z - 796 - level.bw_nt_dz)',              # b1 to b5: the plate at (2137, 970, 0)
    'ruby': '(level.bw_kia_z - 1181, level.bw_kia_z - 3771, level.bw_kia_z - 516 - level.bw_nt_dz)',  # c1: ruby's own respawn point (-206, -1056, 300)
}


HSP = {'studio': '(2137, 970, level.bw_kia_z)', 'ruby': '(level.bw_kia_z - 206, level.bw_kia_z - 1056, 300)'}      # the same places, in the world


def change(s, pen='studio'):
    def one(a, b):
        nonlocal s
        if s.count(a) != 1:
            raise SystemExit('found %d times: %s' % (s.count(a), a[:120]))
        s = s.replace(a, b)
    v3 = '''level.bw_own == "zm_prototype")
    {
        return "zm_sat_firefly";
    }
'''
    ownmap = '''// OWN MAP 1222 (claude_2): Nacht was started on the map of its own (no BO7 map under it)
bw_m_ownmap()
{
    return isdefined(level.bw_x_mn) && level.bw_x_mn == "zm_bw_nacht" && isdefined(level.bw_own) && level.bw_own == "zm_prototype";
}

'''
    if v3 in s:                                                   # package v3 (12-23) and later: every map names its own host
        one(v3, v3.replace('        return', '''        if (bw_m_ownmap())
        {
            return "zm_bw_nacht";
        }
        return'''))
        one('bw_m_host()' + chr(10) + '{', ownmap + 'bw_m_host()' + chr(10) + '{')
    else:
        one('''bw_m_host()
{
    return "zm_sat_firefly";
}
''', '''bw_m_host()
{
    if (bw_m_ownmap())
    {
        return "zm_bw_nacht";
    }
    return "zm_sat_firefly";
}

// OWN MAP 1222 (claude_2): Nacht was started on the map of its own (no BO7 map under it)
bw_m_ownmap()
{
    return isdefined(level.bw_x_mn) && level.bw_x_mn == "zm_bw_nacht" && isdefined(level.bw_own) && level.bw_own == "zm_prototype";
}
''')
    a = s.index('\nbw_m2_set()\n{'); b = s.index('\n}\n', a)
    host = 'level.bw_m_hsp = ' in s[a:b]                          # package v3: no way out to the host map, the zombies' first place is a world place
    if '    level.bw_m_exdn = 1;' not in s[a:b] and not host:
        raise SystemExit("Nacht's settings look different")
    s = s[:b] + '''
    if (bw_m_ownmap())
    {
        // OWN MAP 1222: its own place in zm_bw_nacht; zombies are made in the small room at height 0 and set to their place in the same frame
        level.bw_kib_o = (975, 2715, 796 + level.bw_nt_dz);
        PENLINE
        level.bw_m_tiles = "zm_bw_nacht";
        level.bw_m_tcut = strtok("0 0 8192 8192", " ");
    }''' + s[b:]
    if 'if (modelexists("%s"))' % LEAF not in s:            # package v3 asks this itself
        one('''        level.bw_kia_e setmodel("%s");
''' % LEAF, '''        if (modelexists("%s"))
        {
            level.bw_kia_e setmodel("%s");
        }
        else
        {
            level.bw_kia_e setmodel("tag_origin");   // OWN MAP 1222: this door leaf belongs to Ashes
        }
''' % (LEAF, LEAF))
    one('PENLINE', 'level.bw_m_hsp = %s;' % HSP[pen] if host else 'level.bw_m_exout = %s;' % PENS[pen])
    if pen == 'studio':
        # b6: the map has no start places of BO7. Without four of them BO7 asks its own code for one, and there is none to give (zm_rb get_player_spawn_point)
        one('''    bw_x_say("a_start", "script runs");
''', '''    bw_x_say("a_start", "script runs");
    level thread bw_x_ownstart();
''')
        one('''bw_kia_main()
{''', '''// OWN MAP 1223 (claude_2): start and return places on zm_bw_nacht, in the starting room of Nacht. Any other map: does nothing
bw_x_ownstart()
{
    level endon("game_ended");
    while (!isdefined(level.getspawnpoint))
    {
        waitframe();
    }
    waitframe();
    if (getdvar(@"mapname", "") != "zm_bw_nacht" && !(isdefined(level.mapname) && level.mapname == "zm_bw_nacht") && !(isdefined(level.script) && level.script == "zm_bw_nacht"))
    {
        return;
    }
    level.getspawnpoint = &bw_x_ownstart_pt;
    bw_x_say("a_start2", "own map: start places given");
}

bw_x_ownstart_pt()
{
    pt = spawnstruct();
    n = self getentitynumber();
    pt.origin = (557, 3030, 5111);
    if (n == 1)
    {
        pt.origin = (589, 3102, 5111);
    }
    if (n == 2)
    {
        pt.origin = (557, 2950, 5111);
    }
    if (n == 3)
    {
        pt.origin = (629, 2846, 5111);
    }
    pt.angles = (0, 0, 0);
    pt.index = n;
    bw_x_say("a_start3", "start place for player " + n);
    return pt;
}

bw_kia_main()
{''')
    return s


if __name__ == '__main__':
    new = sys.argv[1]
    if os.path.exists(new):
        raise SystemExit(new + ' exists')
    s = open(S, encoding='utf-8', newline='').read()
    t = change(s, *sys.argv[2:3])
    os.makedirs(os.path.dirname(os.path.abspath(new)), exist_ok=True)
    open(new, 'w', encoding='utf-8', newline='').write(t)
    print(len(s), '->', len(t))
