"""level_script.py: the own-maps script also knows our levels of maps.json. Text in, text out; every place must be found exactly once or nothing is made.

   py -3.12 -B level_script.py <new .gsc> <own map id> [<own map id> ...] [--base <.gsc>] [--nacht]

A map that is started on its BO7 host map plays exactly as before. On its own level three things differ: the name of the host, the floor (it is in the level itself), and the place where a
zombie is made (the plate, "pen" in maps.json). The start places are known before the first player comes. --nacht: Nacht's own map too (nacht_script.py of d902dbdf)."""
import json, os, re, sys
H = os.path.dirname(os.path.abspath(__file__))
Z = lambda v: 'level.bw_kia_z - %g' % -v if v < 0 else '%g' % v if v else 'level.bw_kia_z'      # BO7's script compiler: no plain 0, no minus sign in front of a number


def starts(s, own):
    """origin, start places and direction of a map, read out of the same text"""
    a = s.index('\nbw_m_set()\n'); n = re.search(r'level\.bw_own == "%s"\)\s*\{\s*(bw_m\d+)_set\(\);' % own, s[a:]).group(1)
    a = s.index('\n%s_set()\n' % n); t = s[a:s.index('\n}\n', a)]; dz = re.search(r'level\.bw_(?:nt|kn)_dz = (\d+);', t); dz = dz.group(1) if dz else '0'
    if 'level.bw_kib_o = (' not in t: raise SystemExit('%s is left out of this script (its settings are empty), so it can not get a level of its own with it' % own)
    ev = lambda q: tuple(eval(re.sub(r'level\.bw_(nt|kn)_dz', dz, q.replace('level.bw_kia_z', '0'))))
    o = ev(re.search(r'level\.bw_kib_o = (\([^;]*\));', t).group(1)); L = [ev(q) for q in re.findall(r'bw_m_starts\.size\] = (\([^;]*\));', t)] or [ev(re.search(r'bw_m_start = (\([^;]*\));', t).group(1))]
    yaw = [float(v) for v in re.findall(r'bw_m_syaws\.size\] = ([-\d.]+);', t)] or [float(v) for v in re.findall(r'level\.bw_m_syaw = ([-\d.]+);', t)[:1]] or [0.]
    return [tuple(p + q for p, q in zip(o, v)) for v in L], yaw


def change(s, maps, table):
    nl = '\r\n' if '\r\n' in s else '\n'; s = s.replace('\r\n', '\n')

    def one(a, b):
        nonlocal s
        if s.count(a) != 1: raise SystemExit('found %d times: %s' % (s.count(a), a[:120]))
        s = s.replace(a, b)
    if 'bw_lvl_on(' in s: raise SystemExit('the script knows levels already')
    f = '\n// OWN LEVELS 1224 (claude_2): the map was started on a level of its own, no BO7 map under it (staged/own_levels_1224)\nbw_lvl_name(own)\n{\n'
    for m in maps: f += '    if (own == "%s")\n    {\n        return "%s";\n    }\n' % (m, table[m]['level'])
    f += '    return "-";\n}\n\nbw_lvl_on()\n{\n    return isdefined(level.bw_own) && isdefined(level.bw_x_mn) && level.bw_x_mn != "" && level.bw_x_mn == bw_lvl_name(level.bw_own);\n}\n\n'
    f += '// after the settings of the map: its floor stands in the file of the level, and here is the plate where BO7 makes a zombie before it is set to its place\nbw_lvl_set()\n{\n    if (!bw_lvl_on())\n    {\n        return;\n    }\n    level.bw_m_tiles = level.bw_x_mn;\n'
    for m in maps: f += '    if (level.bw_own == "%s")\n    {\n        level.bw_m_hsp = (%s, %s, %s);\n    }\n' % (m, *map(Z, table[m]['pen']))
    f += '    bw_x_say("b_level", "own level " + level.bw_x_mn);\n}\n\n'
    f += '// a level of our own has no start places of BO7: they are given before the first player comes\nbw_lvl_start()\n{\n    level endon("game_ended");\n    while (!isdefined(level.getspawnpoint))\n    {\n        waitframe();\n    }\n    waitframe();\n'
    f += '    level.bw_lvl_mn = getdvar(@"mapname", "");\n    if (level.bw_lvl_mn == "" && isdefined(level.mapname))\n    {\n        level.bw_lvl_mn = level.mapname;\n    }\n    if (level.bw_lvl_mn == "" && isdefined(level.script))\n    {\n        level.bw_lvl_mn = level.script;\n    }\n    level.bw_lvl_p = [];\n    level.bw_lvl_a = [];\n'
    for m in maps:
        P, Y = starts(s, m); f += '    if (level.bw_lvl_mn == "%s")\n    {\n' % table[m]['level']
        for i, p in enumerate(P[:8]): f += '        level.bw_lvl_p[level.bw_lvl_p.size] = (%s, %s, %s);\n        level.bw_lvl_a[level.bw_lvl_a.size] = (level.bw_kia_z, %s, level.bw_kia_z);\n' % (*(Z(v) for v in (round(q) + (2 if k == 2 else 0) for k, q in enumerate(p))), Z(Y[i % len(Y)]))
        f += '    }\n'
    f += '    if (level.bw_lvl_p.size == level.bw_kia_z)\n    {\n        return;\n    }\n    level.getspawnpoint = &bw_lvl_pt;\n    bw_x_say("a_level", "own level: " + level.bw_lvl_p.size + " start places given");\n}\n\n'
    f += 'bw_lvl_pt()\n{\n    pt = spawnstruct();\n    n = self getentitynumber();\n    while (n >= level.bw_lvl_p.size)\n    {\n        n = n - level.bw_lvl_p.size;\n    }\n    pt.origin = level.bw_lvl_p[n];\n    pt.angles = level.bw_lvl_a[n];\n    pt.index = self getentitynumber();\n    bw_x_say("a_level2", "start place " + n);\n    return pt;\n}\n'
    if re.search(r'(?<![\w.])(0(?![\w.])|-\s*[\d.])', re.sub(r'//.*|"[^"]*"|- \d', '', f)): raise SystemExit('a plain 0 or a minus number stands in the new text')      # BO7's compiler
    one('\nbw_m_host()\n{\n', f + '\nbw_m_host()\n{\n    if (bw_lvl_on())\n    {\n        return level.bw_x_mn;\n    }\n')
    a = s.index('\nbw_m_set()\n{\n'); b = s.index('\n}\n', a); s = s[:b] + '\n    bw_lvl_set();' + s[b:]
    one('    bw_x_say("a_start", "script runs");\n', '    bw_x_say("a_start", "script runs");\n    level.bw_kia_z = int("0");   // before the start places: they are made with it\n    level thread bw_lvl_start();\n')
    return s.replace('\n', nl)


if __name__ == '__main__':
    a = sys.argv[1:]; base = 'C:/BO7 Kronos/cod25/kronos/mods/blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc'
    if '--base' in a: i = a.index('--base'); base = a[i + 1]; del a[i:i + 2]
    nacht = '--nacht' in a; a = [x for x in a if x != '--nacht']
    if len(a) < 2: sys.exit(__doc__)
    if os.path.exists(a[0]): sys.exit('exists: ' + a[0])
    s = open(base, encoding='utf-8', newline='').read()
    if nacht: import nacht_script; s = nacht_script.change(s)
    t = change(s, a[1:], json.load(open(H + '/maps.json', encoding='utf-8'))); os.makedirs(os.path.dirname(os.path.abspath(a[0])), exist_ok=True)
    open(a[0], 'w', encoding='utf-8', newline='').write(t); print(len(s), '->', len(t))
