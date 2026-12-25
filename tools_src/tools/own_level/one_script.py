"""one_script.py: the ONE small script of a level of our own. compiled(name, folder, tools) -> path of the .gscc; name and text belong together (the inner name is the map's)"""
import os, re
TEXT = r'''// %(m)s.gsc: level script of our own map. It starts BO7's own level set up, names the two sides, and takes the empty studio's triggers out.
#using scripts\common\callbacks;
#using scripts\mp\load;
%(use)s
#namespace %(m)s;

function main()
{
    level.bw_own_level = 1;
    load::main();
%(call)s    game["attackers"] = "allies";
    game["defenders"] = "axis";
    game["allies_outfit"] = "urban";
    game["axis_outfit"] = "woodland";
    level.ttlos_suppressasserts = 1;
    bw_studio_out();
}

function bw_studio_out()
{
    level.bw_sl = getentarray();
    if (!isdefined(level.bw_sl))
    {
        return;
    }
    for (level.bw_si = level.bw_sl.size; level.bw_si >= 1; level.bw_si = level.bw_si - 1)
    {
        level.bw_se = level.bw_sl[level.bw_si - 1];
        if (isdefined(level.bw_se) && bw_is_studio(level.bw_se))
        {
            level.bw_se delete();
        }
    }
    level.bw_sl = undefined;
    level.bw_se = undefined;
}

function bw_is_studio(e)
{
    if (isdefined(e.classname) && (e.classname == "script_brushmodel" || e.classname == "trigger_hurt"))
    {
        return true;
    }
    if (isdefined(e.targetname))
    {
        if (issubstr(e.targetname, "outofbounds") || issubstr(e.targetname, "oob") || issubstr(e.targetname, "callout"))
        {
            return true;
        }
    }
    return int("0");
}
'''


def compiled(name, folder, tools, minimap=None):
    """minimap = the name of the map's picture, only for a level that has its corners in map_ents (a real map world); None = as before"""
    if minimap is not None and not re.fullmatch('[a-z][a-z0-9_]{2,63}', minimap): raise SystemExit('the picture of the small map needs a plain small name')
    from map_port import gsc
    d = folder + '/scripts/mp/zm/maps/' + name; os.makedirs(d); p = d + '/' + name + '.gsc'
    with open(p, 'w', encoding='utf-8', newline='\n') as f: f.write(TEXT % dict(m=name, use='#using scripts\\mp\\compass;\n' if minimap else '', call='    compass::setupminimap("%s");\n' % minimap if minimap else ''))
    for again in (1, 2, 3):                                 # the compiler is shared: when another program keeps it too long, ask again
        r = gsc.compile_script(p, folder + '/work%d' % again, tools)
        if r['ok'] is True: return str(r['gscc']).replace(os.sep, '/')
        if r.get('detail') != 'no answer': break
    raise SystemExit("the level's script did not compile: %s" % r.get('detail'))
