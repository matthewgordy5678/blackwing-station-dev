"""ownlevel.py: One-Click gives every map a level of its own (no BO7 map under it), when that is possible. Files only, into the map's work folder.
When it is not, the map plays on its BO7 map as before and the report says why: nothing here can stop a map.

The work is in tools/bw_own_level.py (make). Here: which name the map has in the list of maps, where a player starts, which floor goes in.
level_<time>/row.json is the line the page "Own maps" and level_script.change() need: {map: {level, short, title, pen}}. Never loaded in BO7 (12-24)."""
import os
import re
import sys

from . import env as V
from . import gate, zones as Z


def _tool(E):
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    import bw_own_level as T
    import _place
    import bw_host_registry as R
    return T, _place, R


def name_of(R, path, name, title, game):
    """the own name of the map: from the list of maps, else a new line in it. A name that is there is never changed"""
    data = R.read(path)
    same = (name, re.sub('^zm_', '', name), Z.short(name))
    for e in data['entries']:
        if e.get('mode') == 'zombies' and e.get('source_map') in same:
            return e['host_map_id'], False
    s = re.sub('[^a-z0-9]+', '_', re.sub('^zm_', '', name)).strip('_')
    ids = {'host_map_id': 'zm_bw_' + s, 'zone_prefix': 'zone_bw_%s_' % s, 'worldspawn_id': 'ws_bw_' + s}
    ok, why, ids = R.check_before_build(path, game, name, 'zombies', auto_resolve=True, **ids)
    if not ok:
        raise ValueError(why)
    data['entries'].append({'source_game': game, 'source_map': name, 'display_name': title, **ids, 'mode': 'zombies',
                            'output_folder': 'exports/maps/' + ids['host_map_id'], 'host_stripped': True, 'last_built': None})
    bad = R.row_errors(data['entries'])
    if bad:
        raise ValueError(bad[0])
    R.write(path, data)
    return ids['host_map_id'], True


def starts(part):
    """the start places of the map in the world, out of its script text"""
    o = gate.vec(part, 'bw_kib_o')
    if not o:
        return []
    names = {k: v for k, v in re.findall(r'(?m)^[ 	]*level[.]([a-z0-9_]+) = (-?[0-9.]+|level[.][a-z0-9_]+);', part)}
    L = [[gate._number(q, names) for q in v.split(',')] for v in re.findall(r'bw_m_starts\.size\] = \(([^;]*)\);', part)]
    L = [v for v in L if len(v) == 3 and None not in v]
    L = L or [v for v in [gate.vec(part, 'bw_m_start')] if v]
    return [tuple(a + b for a, b in zip(o, v)) for v in L]


def add(E, name, title, part, floor_pack, work, game='bo3', registry=None, make=None):
    """-> report of bw_own_level.make + row; ok False with a reason when this map stays on its BO7 map"""
    r = {'ok': False, 'map': name, 'reason': None, 'warnings': []}
    try:
        T, place, R = _tool(E)
        if registry:
            place.REGISTRY = registry
        if not place.REGISTRY:
            raise ValueError('the list of maps (host_map_registry.json) is not there')
        own, new = name_of(R, place.REGISTRY, name, title, game)
        folder = os.path.join(work, 'one_click', 'level_' + V.stamp())
        r = dict((make or T.make)(name, own, title, floor_pack, starts(part), folder))
        r['new_name'] = new
        if r['ok']:
            r['folder'] = folder
            r['row'] = {name: {'level': own, 'short': Z.short(name), 'title': title, 'pen': [round(r['plate'][0]), round(r['plate'][1]), round(r['plate'][2]) + 32]}}
            V.jwrite(os.path.join(folder, 'row.json'), r['row'])
    except (Exception, SystemExit) as e:  # noqa: BLE001 - a map without an own level is still a map
        r.update(ok=False, reason='%s: %s' % (type(e).__name__, e) if not isinstance(e, (ValueError, SystemExit)) else str(e))
    return r


def rows(r):
    """the lines for the report of One-Click; none of them can stop the map"""
    out = []
    gate.row(out, 'own level', r['ok'], 'it has a level of its own, %s, not played yet' % r.get('own_name') if r['ok'] else
             'no level of its own, it plays on its BO7 map: %s' % r.get('reason'), must=False)
    for w in r.get('warnings') or []:
        gate.row(out, 'own level', False, w, must=False)
    return out
