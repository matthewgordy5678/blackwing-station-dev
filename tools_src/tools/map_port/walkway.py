"""walkway.py: One-Click makes the walk net of a map, so that BO7's own zombie brain finds its ways on it. Files only, into the map's work folder.
When a net does not come out well, the zombies walk as before (moved by our script) and the report says why: nothing here can stop a map.

The work is in tools/zombie_walk (walknet.py, netpack.py, script_walk.py). walk_<time>/bw_net_<short> is a small pack with only the net, loaded with the level
of its own. Never played in BO7 (12-24)."""
import json
import os
import re
import sys

from . import env as V
from . import gate, zones as Z

MOVED = {'zm_bw_nacht': (-8192.0, 0.0, 0.0)}             # a level of its own that has the map in another place than the script's part says


def _tool(E):
    d = os.path.join(E.tools, 'zombie_walk')
    if d not in sys.path:
        sys.path.insert(0, d)
    import bo7_nav_write
    import script_walk
    import walknet
    return walknet, bo7_nav_write, script_walk


def script(E, text, log=print):
    """the script of all maps with the new walk in it; when it does not fit: the same script, and why. The new walk sleeps until a map has a net"""
    try:
        new, why = _tool(E)[2].change(text)
    except Exception as e:  # noqa: BLE001 - the old walk stays
        new, why = text, '%s: %s' % (type(e).__name__, e)
    if why:
        log('   note: the zombies keep the old walk: ' + why)
    return new


def _known_bad(E, P, floor_pack, name):
    """where a net that did not come out well is remembered (12-26: Shi No Numa took 16 minutes each time to say so). Another floor, other walk
    points or a change of the tools that make the net = another name. '' when that can not be told"""
    import hashlib
    try:
        h = hashlib.sha256(json.dumps([name, V.sha(floor_pack), P], sort_keys=True, default=lambda q: q.tolist() if hasattr(q, 'tolist') else str(q)).encode())
        for f in ('zombie_walk/walknet.py', 'bw_port/navmesh.py', 'bw_port/solid.py', 'map_port/floor.py'):
            h.update(V.sha(os.path.join(E.tools, *f.split('/'))).encode())
        return os.path.join(E.project, 'data', 'walk_net_no', h.hexdigest()[:32] + '.json')
    except (OSError, TypeError, ValueError):
        return ''


def add(E, name, text, floor_pack, own, work, log=print):
    """-> report; ok False with a reason when this map keeps the old walk"""
    r = {'ok': False, 'map': name, 'reason': None}
    try:
        import numpy as np
        K, W, S = _tool(E)
        if not own:
            raise ValueError('it has no level of its own, and on a BO7 map the net of that map is in the way')
        P = K.plan(E, text, name)
        said = []
        old = _known_bad(E, P, floor_pack, name)
        if old and V.jread(old):
            r.update(V.jread(old))
            log('   the same floor gave no good net before (%s); not tried again' % r['reason'])
            return r
        L, n = K.nets(floor_pack, P['points'], P['links'], log=lambda *a: said.append(' '.join(map(str, a))))
        r.update(K.judge(K.Walk(L[0]), P), jumps=len(n.leaps))
        if not r['ok']:
            r['reason'] = r['why']
            if old:
                os.makedirs(os.path.dirname(old), exist_ok=True)
                V.jwrite(old, r)
            raise ValueError(r['why'])
        pack = 'bw_net_' + re.sub('[^a-z0-9]+', '_', Z.short(name).lower())
        move = np.array(MOVED.get(own, (0, 0, 0)), np.float32)
        blob = W.asset({k: [q + move for q in v] for k, v in L.items()}, 'kmod_%s_nav' % pack)
        bad = W.report(blob)[1]
        if bad:
            raise ValueError('the written net has faults: %s' % bad[:3])
        import netpack
        folder = os.path.join(work, 'one_click', 'walk_' + V.stamp())
        os.makedirs(folder)
        r['pack'] = netpack.make(os.path.dirname(floor_pack), blob, os.path.join(folder, pack), pack, [own])
        r.update(ok=True, folder=os.path.join(folder, pack), switch=pack, script_ready=S.has(text), said=said[-6:])
        V.jwrite(os.path.join(folder, 'walk.json'), r)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - a map without a net is still a map
        r.update(ok=False, reason='%s: %s' % (type(e).__name__, e) if not isinstance(e, (ValueError, SystemExit)) else str(e))
    return r


def rows(r):
    """the lines for the report; none of them can stop the map"""
    out = []
    gate.row(out, 'zombie walk', r['ok'], "BO7's own zombies can walk here: %d of %d walk points are on its net, not played yet" % (r['reached'], r['points']) if r['ok'] else
             'the zombies are moved by the script as before: %s' % r.get('reason'), must=False)
    if r['ok'] and not r['script_ready']:
        gate.row(out, 'zombie walk', False, 'the script in Kronos does not know the net yet', must=False)
    return out


