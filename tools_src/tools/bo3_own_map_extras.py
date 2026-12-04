"""bo3_own_map_extras.py (12-04): what makes a BO3 map more than rooms, read out of the map's own entities and the same for every map:
traps, song pieces, hellhound rounds, the places behind the windows, Kino's teleporter (link, projector room, film rooms, back)."""
import re
import numpy as np


def vec(s):
    return [float(v) for v in s.split()[:3]]


def read(ents):
    by = {}
    for e in ents:
        if 'origin' in e:
            by.setdefault(e.get('targetname', ''), []).append(e)
    at = lambda n: [vec(e['origin']) for e in by.get(n, [])]
    x = {'traps': [], 'songs': at('songstructs')[:3], 'dogs': any(e.get('script_noteworthy') == 'dog_location' for e in ents), 'outside': at('exterior_goal'), 'tele': None}
    for t in by.get('zombie_trap', []):
        q = by.get(t.get('target', '-'), [])
        sw = [vec(e['origin']) for e in q if e.get('classname', '').startswith('trigger_use')]
        pts = np.array([vec(e['origin']) for e in q if e.get('classname') == 'script_struct'] or [vec(t['origin'])])
        c = np.array(vec(t['origin']))
        pts = pts[np.linalg.norm((pts - c)[:, :2], axis=1) < 400] if len(pts) else pts
        h = np.abs(pts - c)[:, :2].max(0) + 45 if len(pts) else np.array((80, 80))
        if sw:
            x['traps'].append({'kind': t.get('script_noteworthy', 'electric'), 'at': c.tolist(), 'half': [float(v) for v in h.clip(60, 400)], 'low': float(min(pts[:, 2].min() if len(pts) else c[2], c[2] - 40)), 'switches': sw})
    pad, to = at('trigger_teleport_pad_0'), at('projroom_teleport_player0') or at('projroom_teleport_player1')
    if pad and to:
        e = by['trigger_teleport_pad_0'][0]
        x['tele'] = {'pad': pad[0], 'core': (at(e.get('target', '-')) or [None])[0], 'to': to[0], 'films': [p for i in range(4) for p in at('ee_teleport_player%d' % i)], 'back': (at('theater_teleport_player0') or [None])[0]}
    return x


def solid(r, plan, c):
    """the film rooms stand outside the part one can walk to: a floor and four walls for each -> rows like plan['floors']"""
    t = (r.get('extras') or {}).get('tele')
    if not t or not plan['floors']:
        return []
    P = np.array(plan['points'], float)
    F = [q for q in plan['floors'] if q[0] == 'C' and not any(round(float(v)) % 360 for v in q[4:7])][:400]
    if not F:
        return []
    off = np.median([q[3] - P[np.linalg.norm(P[:, :2] - (q[1], q[2]), axis=1).argmin()][2] for q in F])
    out = []
    for x, y, z in films(r, c):
        z -= 14
        out += [('C', x + i * 120, y + j * 120, z + off, 0, 0, 0) for i in (-1, 0, 1) for j in (-1, 0, 1)]
        out += [('C', x + i * 245 if i else x + j * 120, y + i2 * 245 if i2 else y + j * 120, z + off + 130, 0, 0, 0) for i, i2 in ((1, 0), (-1, 0), (0, 1), (0, -1)) for j in (-1, 0, 1)]
    return out


def films(r, c):
    f = r['floor_box']
    return [p for p in r['extras']['tele']['films'] if p[2] > f[2] - 160]            # deeper ones count as fallen out of the map


def lines(r, P, R, num):
    """GSC lines for bw_m<i>_build"""
    x, L, c = r.get('extras') or {}, [], None
    use = lambda p, kind, cost, pk, nm: '    bw_kib_mach2("tag_origin", %s, %s, "%s", %s, "%s", "%s");' % (R(*p), num(0), kind, num(cost), pk, nm)
    for i, t in enumerate(x.get('traps', [])):
        for s in t['switches']:
            L.append(use(s, 'trap', 1000, 'trap%d' % i, 'Fire trap' if t['kind'] == 'fire' else 'Electric trap'))
            L.append('    bw_x_tset(%s, %d, %d);' % (R(t['at'][0], t['at'][1], t['low']), *t['half']))
    for s in x.get('songs', []):
        L.append(use(s, 'meteor', 0, '', 'Strange object'))
    if x.get('dogs'):
        L.append('    level.bw_x_dogs = 1;')
    t = x.get('tele')
    if t:
        L.append(use((t['pad'][0], t['pad'][1], t['pad'][2] - 75), 'tele', 0, '', 'Teleporter'))
        L.append('    level.bw_x_to = (%s);' % R(*t['to']))
        if t['back']:
            L.append('    level.bw_x_back = (%s);' % R(*t['back']))
        if t['core']:
            L.append(use((t['core'][0], t['core'][1], t['core'][2] - 60), 'link', 0, '', 'Teleporter link'))
            L.append('    level.bw_x_need = 1;')
        L.append('    level.bw_x_f = [];')
        L += ['    level.bw_x_f[level.bw_x_f.size] = (%s);' % R(*p) for p in films(r, None)]
    return L


def window(r, e, P, R):
    """the line after a window's boards: where zombies stand outside, the way point inside"""
    out = (r.get('extras') or {}).get('outside') or []
    p = np.array(e['pos'], float)
    if not len(out) or not len(P):
        return []
    Q = np.array(out, float)
    d = np.linalg.norm(Q[:, :2] - p[:2], axis=1) + 2 * np.abs(Q[:, 2] - p[2]).clip(60) - 120
    k = int(d.argmin())
    if d[k] > 160:
        return []
    n = np.array(p[:2] - Q[k][:2])
    n = n / (np.linalg.norm(n) or 1)
    W = np.array(P, float)
    g = p[:2] + n * 60
    f = e['floor']
    dd = np.linalg.norm(W[:, :2] - g, axis=1) + 4 * np.abs(W[:, 2] - f)
    j = int(dd.argmin())
    if dd[j] > 220:
        return []
    return ['    bw_x_win((%s), %d, (%s));' % (R(*Q[k]), j, R(g[0], g[1], f + 4))]
