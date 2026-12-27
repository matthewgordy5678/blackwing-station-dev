"""Every check between "made" and "may be installed". Read-only, and closed when in doubt: a check that can not run has failed.

A row is (group, ok, must, text). must = False: worth knowing, does not stop the map. Passing says the files are right; it does
not say the map was played. Only the game can say that."""
import math
import os
import re
from collections import deque

from . import env as V
from . import gsc, zones as Z
from .env import HOST

REACH, HIGH = 160, 110                        # a machine counts as reachable when a walk point is this near


def row(rows, group, ok, text, must=True):
    rows.append({'group': group, 'ok': bool(ok), 'must': bool(must), 'text': text})
    return ok


def passed(rows):
    return bool(rows) and all(r['ok'] or not r['must'] for r in rows)


# ---- the tour: can a player walk the map? ----------------------------------------------------------------------------
def tour(recipe, solid):
    """walks the map's own walk points from the start through every door. -> rows + numbers"""
    rows = []
    P, L = solid.get('points') or [], solid.get('links') or []
    if not row(rows, 'tour', P and len(P) == len(L), '%d walk points' % len(P)):
        return rows, {}
    start = [recipe['start'][0], recipe['start'][1], recipe.get('start_floor', recipe['start'][2])]
    flat = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])

    def nearest(q, ok=None):
        c = [(flat(P[i], q) + 3 * max(0, abs(P[i][2] - q[2]) - 24), i) for i in (ok if ok is not None else range(len(P)))]
        return min(c) if c else (1e9, None)
    d, s = nearest(start)
    row(rows, 'tour', d < 200, 'the start spot is %d units from a walk point' % d)
    seen, todo = {s}, deque([s])
    while todo:
        for j in L[todo.popleft()]:
            if 0 <= j < len(P) and j not in seen:
                seen.add(j)
                todo.append(j)
    cover = len(seen) / len(P)
    row(rows, 'tour', len(seen) == len(P), '%d of %d walk points can be reached from the start (%.0f%%)' % (len(seen), len(P), 100 * len(seen) // len(P)))
    far = []
    for p in recipe.get('props') or []:
        if p.get('kind') not in ('window', 'perk', 'pap', 'wallbuy', 'box', 'gum'):
            continue
        q = list(p['pos'][:2]) + [p['floor'] if p.get('floor') is not None else p['pos'][2]]
        near = [i for i in seen if flat(P[i], q) <= REACH and abs(P[i][2] - q[2]) <= HIGH]
        if p.get('floor') is None or not near:
            far.append('%s at %d %d %d%s' % (p.get('what') or p['kind'], *p['pos'][:3], '' if p.get('floor') is not None else ' (no floor found)'))
    windows = [f for f in far if f.startswith('window')]
    row(rows, 'tour', not windows, 'every zombie window has floor and a way to it' if not windows else
        '%d zombie windows without a way to them (dead spawns): %s' % (len(windows), '; '.join(windows[:4])), must=False)
    rest = [f for f in far if not f.startswith('window')]
    row(rows, 'tour', not rest, 'every machine and wall gun can be reached' if not rest else
        '%d machines or wall guns out of reach: %s' % (len(rest), '; '.join(rest[:4])), must=False)
    blind = []
    for door in recipe.get('doors') or []:
        for o in door.get('openings') or []:
            q = [o['pos'][0], o['pos'][1], o['z'] if o.get('z') is not None else door['at'][0][2] - 30]
            k = 0 if o['along'] == 'x' else 1
            near = [i for i in seen if flat(P[i], q) <= 220 and abs(P[i][2] - q[2]) <= HIGH]
            side = {(P[i][1 - k] > q[1 - k]) for i in near}
            if len(side) < 2:
                blind.append(door['id'])
    row(rows, 'tour', not blind, 'every door has a walkable side in front and behind' if not blind else
        'doors with a walkway on one side only: %s' % ', '.join(dict.fromkeys(blind)), must=False)
    return rows, {'points': len(P), 'reached': len(seen), 'cover': round(cover, 3), 'out_of_reach': far, 'one_sided_doors': sorted(set(blind))}


# ---- the converter's own files, measured again by the separate verifier ----------------------------------------------
def converted(E, name, work):
    rows = []
    import sys
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    try:
        import bw_uce_deps as D
        import bw_uce_verify as U
        r = U.verify(work, name, D.source_paths(name))
        for c in r['checks']:
            row(rows, 'conversion', c['ok'], '%s: %s' % (c['check'], c['detail']), c['severity'] == 'required')
    except Exception as e:  # noqa: BLE001
        row(rows, 'conversion', False, 'the verifier could not run: %s: %s' % (type(e).__name__, e))
    return rows


def places(name, work):
    from . import convert as C
    rows, bad = [], C.places(name, work)
    wrong = C.room_faults(name, work)
    row(rows, 'zones', not wrong, 'the rooms cover the whole walk plan and have the size and detail of their piece' if not wrong else 'broken rooms: %s' % '; '.join(wrong[:4]))
    row(rows, 'zones', not bad, 'every room stands where its piece of the map is' if not bad else 'rooms in a wrong place: %s' % ', '.join(f for f, _w in bad))
    return rows


# ---- zone files ------------------------------------------------------------------------------------------------------
def zone_files(folders, collision, coll_name):
    rows, packs = [], []
    for f in folders:
        p, n = Z.pack(f), os.path.basename(f)
        if not row(rows, 'zones', p, '%s is there' % n if p else '%s is missing' % n):
            continue
        packs.append(p)
        rec = V.jread(os.path.join(f, 'custom_ff_maker.json'), {}) or {}
        want = rec.get('mod_ff_sha256')
        same = bool(want) and V.sha(os.path.join(f, 'mod.ff')) == want
        row(rows, 'zones', same, '%s is the file the maker wrote%s' % (n, '' if same else ': NO, it changed or has no record'))
        chk = rec.get('zone_checks') or {}
        row(rows, 'zones', chk and all(chk.values()), '%s: signature, name and stream checks' % n)
        row(rows, 'zones', p['zone'] == 'kmod_' + n and Z.FOLDER.match(n), '%s has the name Kronos asks for' % n)
        row(rows, 'zones', HOST in p['maps'] and p['load'] == 'per_map' and 'stock_mod_zones' in p['needs'], '%s is loaded with %s only' % (n, HOST))
    c = Z.pack(collision)
    rep = V.jread(os.path.join(collision, 'build_report.json'), {}) or {}
    if row(rows, 'collision', c and rep, 'the collision package is there'):
        row(rows, 'collision', rep.get('sha256') == V.sha(os.path.join(collision, 'mod.ff')), 'it is the file the builder wrote')
        k = rep.get('checks') or {}
        row(rows, 'collision', k and all(k.values()), 'its container checks')
        row(rows, 'collision', sorted(c['tiles_off']) == sorted(t['replaces_host_tile'] for t in rep.get('tiles') or []) != [], 'it switches off exactly the tiles it replaces (%d)' % len(c['tiles_off']))
        row(rows, 'collision', HOST in c['maps'], 'it is loaded with %s' % HOST)
        c['folder'] = coll_name
        packs.append(c)
    return rows, packs


def frame(map_text, at):
    """the collision has to stand where the script draws the rooms: at = origin - middle"""
    rows = []
    o, c = vec(map_text, 'bw_kib_o'), vec(map_text, 'bw_m_c')
    if not (o and c and at):
        row(rows, 'collision', False, 'the place of rooms and collision could not be compared')
        return rows
    want = [a - b for a, b in zip(o, c)]
    row(rows, 'collision', all(abs(a - b) <= 1 for a, b in zip(want, at)), 'rooms stand at %s, collision at %s' % (want, list(at)))
    return rows


def vec(map_text, key):
    """a place of the map's script as three numbers, also when it is written with a name (level.bw_nt_dz) the same script sets"""
    m = re.search(r'(?m)^[ \t]*level[.]%s = [(]([^;]*)[)];' % key, map_text)
    names = {k: v for k, v in re.findall(r'(?m)^[ \t]*level[.]([a-z0-9_]+) = (-?[0-9.]+|level[.][a-z0-9_]+);', map_text)}
    q = [_number(v, names) for v in m.group(1).split(',')] if m else []
    return q if len(q) == 3 and None not in q else None


def _number(s, names=None):
    """a number the way the generator writes it: 12, level.bw_kia_z (= zero) or level.bw_kia_z - 12"""
    for _again in range(3):
        s = re.sub(r'level[.]([a-z0-9_]+)', lambda m: '0' if m.group(1) == 'bw_kia_z' else (names or {}).get(m.group(1), m.group(0)), s)
    s = s.replace(' ', '')
    if not re.match(r'^[-+]?[0-9.]+(?:[-+][0-9.]+)*$', s):
        return None
    return sum(float(v) for v in re.findall(r'[-+]?[0-9.]+', s))


# ---- the map as the script has it: walk points, doors, floor ----------------------------------------------------------
def _index(map_text):
    return int(re.search(r'(?m)^bw_m([0-9]+)_set[(]', map_text).group(1))


def _points(E, map_text):
    """[(place, links)]: these are what BO7 uses, not the plan files (The Giant: 611 here, 607 in its old plan)"""
    import sys
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    import bw_gsc_pts as Q
    # the links count through all tables in the order the script loads them; in Kino's file the second table comes first
    return [(p['off'], p['links']) for p in sorted(Q.tables(map_text, _index(map_text)), key=lambda p: p['block'])]


DOOR = re.compile(r'(?m)^[ \t]*bw_kib_door[(]"([^"]+)", ([^,"]+), ([^,"]+), ([^,"]+), ([^,"]+), ([^,"]+), ([0-9.]+), "([0-9 ]*)"[)];((?:[^\n]*\n[ \t]*level[.]bw_kib_e[.][^\n]*)*)')


def _doors(map_text):
    doors = {}
    for i, cost, pl, x, y, z, w, cells, after in DOOR.findall(map_text):
        d = doors.setdefault(i, {'cost': _number(cost) or 0, 'at': [], 'line': [], 'cells': set(), 'power': False})
        d['at'].append([_number(q) or 0 for q in (x, y, z)])
        d['line'].append((_number(pl) or 0, max(0.0, float(w) / 2 - 64)))      # a wide door is bought anywhere along it, not only at its middle
        d['cells'] |= {int(c) for c in cells.split()}
        d['power'] |= 'bw_kib_el = 1' in after or 'bw_kib_epw = 1' in after
    return doors


def _flood(P, s, wall):
    seen, todo = {s}, deque([s])
    while todo:
        for j in P[todo.popleft()][1]:
            if 0 <= j < len(P) and j not in seen and j not in wall:
                seen.add(j)
                todo.append(j)
    return seen


def _at(P, q):
    return min(range(len(P)), key=lambda i: math.hypot(P[i][0][0] - q[0], P[i][0][1] - q[1]) + 3 * abs(P[i][0][2] - q[2]))


START = re.compile(r'(?m)^[ \t]*level[.]bw_m_starts\[level[.]bw_m_starts[.]size[]] = [(]([^;\n]*)[)];[^\n]*\n')
SPOT = re.compile(r'(level[.]bw_m_(?:start|tele|starts\[level[.]bw_m_starts[.]size\]) = [(])([^;]*)([)];)')


def open_starts(E, map_text):
    """The start spots of the other players must lie on the first player's side of every shut door. -> (text without the others, how many went)"""
    P, st, gone = _points(E, map_text), vec(map_text, 'bw_m_start'), []
    if not P or not st:
        return map_text, 0
    seen = _flood(P, _at(P, st), set().union(*(d['cells'] for d in _doors(map_text).values())))

    def one(m):
        q = [_number(v) or 0 for v in m.group(1).split(',')]
        if len(q) != 3 or _at(P, q) in seen:
            return m.group(0)
        gone.append(q)
        return ''
    return START.sub(one, map_text), len(gone)


def _spots(map_text):
    """every start place of the script once, as three numbers"""
    names, spots = {k: v for k, v in re.findall(r'(?m)^[ 	]*level[.]([a-z0-9_]+) = (-?[0-9.]+|level[.][a-z0-9_]+);', map_text)}, []
    for m in SPOT.finditer(map_text):
        q = [_number(v, names) for v in m.group(2).split(',')]
        if len(q) == 3 and None not in q and tuple(q) not in spots:
            spots.append(tuple(q))
    return names, spots


def _floors(ff, points, o):
    """The floor under each point in the numbers of the map, or None. A floor up to 40 lower or 24 higher is the wrong height, no hole; further off it is
    another floor or the top of something. -> None when nothing can be measured"""
    import bw_coll_standings as S
    r = S.measure(ff, points, o, diagnose_failures=False)
    if r.get('cannot_assess'):
        return None
    return [q['floor'] - o[2] if q['floor'] is not None and -40 <= q['floor'] - q['world'][2] <= 24 else None for q in r['rows']]


def starts(E, map_text, ff, must=True, measure=None):
    """every start place stands on the finished floor: a player begins there, so one over a hole is one too many"""
    rows, o, (_n, spots) = [], vec(map_text, 'bw_kib_o'), _spots(map_text)
    try:
        high = (measure(spots) if measure else _floors(ff, spots, o)) if o and spots else None
    except Exception as e:  # noqa: BLE001
        high = None
    if high is None:
        row(rows, 'collision', False, 'whether the start places stand on the floor could not be measured', must)
        return rows
    bad = [q for q, h in zip(spots, high) if h is None or not -8 <= q[2] - h <= 24]
    row(rows, 'collision', not bad, '%d of %d start places stand on the floor%s' % (len(spots) - len(bad), len(spots), ': not ' + ', '.join('(%d, %d, %d)' % q for q in bad[:4]) if bad else ''), must)
    return rows


def firm_starts(E, map_text, ff, measure=None):
    """Every start spot has to stand on the finished floor. One that hangs over a hole goes to the nearest walk point that stands (on the first
    player's side of the doors, 40 away from the other spots); one a little under or over its floor gets the right height. -> (text, what was moved)"""
    P, o, st = _points(E, map_text), vec(map_text, 'bw_kib_o'), vec(map_text, 'bw_m_start')
    if not P or not o or not st:
        return map_text, []
    if measure is None:
        def measure(points):
            return _floors(ff, points, o)
    names, spots = _spots(map_text)
    high = measure(spots)
    if high is None:
        return map_text, []
    seen = _flood(P, _at(P, st), set().union(*(d['cells'] for d in _doors(map_text).values())))
    new, moved, good = {}, [], None
    for q, h in zip(spots, high):             # the good ones keep their place first
        if h is not None:
            new[q] = q if -8 <= q[2] - h <= 24 and q[2] >= h else (q[0], q[1], round(h) + 14)
    for q, h in zip(spots, high):
        if h is None:
            if good is None:
                can = [tuple(p) for i, (p, _l) in enumerate(P) if i in seen]      # the 200 nearest to EACH place over a hole, and to the first player
                near = list(dict.fromkeys(p for c in [b for b, f in zip(spots, high) if f is None] + [st]
                                          for p in sorted(can, key=lambda p: math.dist(p, c))[:200]))
                good = [(p[0], p[1], round(f) + 14) for p, f in zip(near, measure(near) or []) if f is not None]
            free = [p for p in good if all(math.hypot(p[0] - u[0], p[1] - u[1]) >= 40 for u in new.values())]
            if not free:
                continue                      # nothing better near: starts() says no to the map
            new[q] = min(free, key=lambda p: math.dist(p, q))
    moved = [(q, p) for q, p in new.items() if q != p]

    def say(v):
        v = round(v)
        return 'level.bw_kia_z' if not v else '%d' % v if v > 0 else 'level.bw_kia_z - %d' % -v

    def one(m):
        q = tuple(_number(v, names) for v in m.group(2).split(','))
        return m.group(0) if new.get(q, q) == q else m.group(1) + ', '.join(say(v) for v in new[q]) + m.group(3)
    return SPOT.sub(one, map_text), moved


def walk(E, map_text, wide=False):
    """Buys the doors one after the other, like a player: from the start with every door shut, always the cheapest door that can be
    reached; power doors last. wide: the script offers a wide door along its whole width (gsc.has_wide). A map where all doors stand open can hide a door nobody ever gets to. -> (rows, numbers)"""
    rows, P = [], _points(E, map_text)
    st = vec(map_text, 'bw_m_start')
    if not row(rows, 'walk', P and st, '%d walk points in the script' % len(P) if P else 'the script has no walk points'):
        return rows, {}
    doors = _doors(map_text)
    s = _at(P, st)

    def to(p, q, line):
        dx, dy, along_x, half = abs(p[0] - q[0]), abs(p[1] - q[1]), line[0], line[1] if wide else 0
        return math.hypot(max(0, dx - half) if along_x else dx, dy if along_x else max(0, dy - half))
    shut, order, seen = dict(doors), [], set()
    while True:
        wall = set().union(*(d['cells'] for d in shut.values())) if shut else set()
        seen = _flood(P, s, wall)
        can = [(d['power'], d['cost'], i) for i, d in shut.items()
               if any(to(P[k][0], q, n) <= 220 and abs(P[k][0][2] - q[2]) <= HIGH for q, n in zip(d['at'], d['line']) for k in seen)]
        if not can:
            break
        _p, _c, i = min(can)
        order.append(i)
        del shut[i]
    cover = len(seen) / len(P)
    row(rows, 'walk', len(seen) == len(P), '%d of %d walk points can be reached when the doors are bought one by one (%.0f%%)' % (len(seen), len(P), 100 * len(seen) // len(P)))
    row(rows, 'walk', not shut, 'all %d doors can be bought, one after the other' % len(doors) if not shut else 'doors nobody can ever get to: %s' % ', '.join(sorted(shut)), must=False)
    free = [i for i, d in doors.items() if not d['cost'] and not d['power']]
    row(rows, 'walk', not free, 'every door has a price or needs the power' if not free else 'doors without a price (free for everybody): %s' % ', '.join(free), must=False)
    return rows, {'doors': len(doors), 'bought': order, 'never': sorted(shut), 'reached': len(seen), 'points': len(P)}


def stands(E, map_text, ff, need, must=True):
    """drops every walk point of the script on the finished collision file. The only check that sees "right file, wrong place"."""
    rows, P, o = [], _points(E, map_text), vec(map_text, 'bw_kib_o')
    try:
        import bw_coll_standings as S
        r = S.measure(ff, [p for p, _l in P], o, diagnose_failures=False) if P and o else {'cannot_assess': True, 'why': 'no walk points or no place in the script'}
    except Exception as e:  # noqa: BLE001
        r = {'cannot_assess': True, 'why': '%s: %s' % (type(e).__name__, e)}
    if r.get('cannot_assess'):
        row(rows, 'collision', False, 'whether a player stands on the floor could not be measured: %s' % r.get('why'), must)
        return rows, {}
    row(rows, 'collision', r['standing'] >= need * r['points'], '%d of %d walk points stand on the floor of %s' % (r['standing'], r['points'], os.path.basename(os.path.dirname(ff))), must)
    return rows, {'standing': r['standing'], 'points': r['points']}


def falls(E, ff, solid, at, recipe=None, must=True):
    """a player of real size on every floor cell of the plan: the gaps between two walk points"""
    import sys
    rows = []
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    try:
        from . import floor
        r = floor.measure(ff, solid, at, recipe) if solid and at else {'cells': 0}
    except Exception as e:  # noqa: BLE001
        row(rows, 'collision', False, 'whether the floor has gaps could not be measured: %s: %s' % (type(e).__name__, e), must)
        return rows, {}
    n, g = r['cells'], r.get('groups') or []
    if not n:
        row(rows, 'collision', False, 'whether the floor has gaps could not be measured: no floor plan', must)
        return rows, {}
    row(rows, 'collision', not g, 'no gap in the floor a player falls through (%d floor cells)' % n if not g else
        '%d places where a player falls through the floor, the biggest near %s' % (len(g), '; '.join('%d %d %d' % q[1:] for q in g[:3])), must)
    return rows, dict(r, groups=g[:20], places=len(g))


def names(E, folders):
    """each zone file carries the name Kronos asks for, seen by the gate every other installer uses"""
    import sys
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    import bw_zone_gate as Q
    rows = []
    for f, p in folders.items():
        r = Q.check(os.path.join(p, 'mod.ff'), f)
        row(rows, 'zones', r['ok'], '%s: name and signature inside the file' % f if r['ok'] else '%s would not be served by BO7: %s' % (f, ', '.join(r['failed'])))
    return rows


def _title(E, mod):
    """the name of a look-alike map as the owner knows it"""
    name = str((V.jread(os.path.join(E.mods, mod, 'mod.json'), {}) or {}).get('name') or mod)
    return name.split(': ', 1)[-1].split(' (')[0].strip()


def no_room(E, have, sizes, ours, out):
    """what the owner reads when the scripts do not fit, and what he can do about it. have, sizes = the installed scripts and their sizes"""
    import gsc_pool_check as Q
    new, taken, names = [(m, f, f) for m, f in ours], set(), []
    fits = lambda: all(q['result'] == 'placed' for q in Q.simulate(
        [q for q in have if q[0] not in taken] + new, [s for q, s in zip(have, sizes) if q[0] not in taken] + sizes[len(have):])[0])
    size = {}
    for q, s in zip(have, sizes):
        k = next((q[0][len(p):] for p in ('blackwing_import_', 'blackwing_lookalike_') if q[0].startswith(p)), None)
        if k:
            size.setdefault(k, [0, set()])
            size[k][0] += s[0]
            size[k][1].add(q[0])
    for k, (_n, mods) in sorted(size.items(), key=lambda x: -x[1][0]):          # the biggest first: the fewest maps to take out
        if fits():
            break
        taken |= mods
        names.append(_title(E, sorted(mods)[0]))
    free = Q.POOL - sum(s[0] for q, s in zip(have, sizes) if q[0] not in taken)
    need = sum(ours.values())
    text = 'There is no room in the game for this map yet. Nothing is broken and nothing was changed. '
    if fits() and names:
        text += 'What you can do: pick %s in the list, press "Take it out", then press the button for this map again.' % ' and then '.join(names)
    elif len(have) + len(ours) <= Q.SLOT_CAP:                                   # also when only the gaps between the scripts are missing
        text += 'It is about %d KB too big%s. You can not fix this yourself: it needs an update of this tool.' % (
            max(1, -(-(need - free + 16 * len(have)) // 1024)), ', also with %s taken out' % ' and '.join(names) if names else '')
    else:
        text += 'The game takes %d scripts and there are more%s. You can not fix this yourself: it needs an update of this tool.' % (
            Q.SLOT_CAP, ', also with %s taken out' % ' and '.join(names) if names else '')
    return text + ' (For the makers: %s left out, %s bytes needed, %s free)' % (
        ', '.join(out), f'{need:,}', f'{max(0, Q.POOL - sum(s[0] for s in sizes[:len(have)])):,}')


def measure(E, paths):
    """compile scripts that have no compiled copy to know their size; the compiler runs one at a time on this PC"""
    import subprocess
    import sys
    job = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'size_job.py')
    subprocess.run([sys.executable, '-B', os.path.join(E.tools, 'bw_acts_lock.py'), 'run', '--task', 'one-click map: script sizes', '--',
                    sys.executable, '-B', job, E.tools] + paths, capture_output=True, text=True, errors='replace', timeout=3600,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def memory(E, switches, ours):
    """Kronos has 4,194,304 bytes and 64 places for all scripts together; what does not fit is left out without a word.
    ours = {(mod, script file): bytes compiled} of the new scripts; the rest is what is installed"""
    import sys
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)
    import gsc_pool_check as Q
    rows, en = [], Q._mods_enabled(E.kronos)
    on = [os.path.join(E.mods, f) for f, v in switches.items() if v and en.get(f, True) is False and os.path.isdir(os.path.join(E.mods, f))]
    stem = lambda f: os.path.splitext(f)[0].lower()
    mine = {(m, stem(f)) for m, f in ours}
    have = [q for q in Q.load_order(E.kronos, on, [f for f, v in switches.items() if not v]) if (q[0], stem(q[1])) not in mine]
    sizes = [Q.compiled_size(q[2]) for q in have] + [(n, 'new') for n in ours.values()]
    res, used = Q.simulate(have + [(m, f, f) for m, f in ours], sizes)
    soft = [q[2] for q, s in zip(have, sizes) if s[1] == 'estimate']
    best = Q.simulate(have + [(m, f, f) for m, f in ours], [(0 if h == 'estimate' else n, h) for n, h in sizes])[0]
    if soft and any(q['result'] != 'placed' for q in res) and all(q['result'] == 'placed' for q in best):                     # never say no because of a guess (12-25: "15 KB too big" was 44 KB free)
        measure(E, soft)
        sizes = [Q.compiled_size(q[2]) for q in have] + [(n, 'new') for n in ours.values()]
        res, used = Q.simulate(have + [(m, f, f) for m, f in ours], sizes)
    out = [q['file'] for q in res if q['result'] != 'placed']
    row(rows, 'room', not out, '%d of %d script places and %s of %s bytes script memory used' % (len(res), Q.SLOT_CAP, f'{used:,}', f'{Q.POOL:,}') if not out else
        no_room(E, have, sizes, ours, out))
    guess = sum(h == 'estimate' for _b, h in sizes)
    if guess:
        row(rows, 'room', False, 'the size of %d installed scripts is only estimated' % guess, must=False)
    return rows, {'bytes': used, 'free': Q.POOL - used, 'scripts': len(res)}


PROBES = ('bw_perf_probe', 'bw_zlog')          # they only measure for the makers: a map goes before them


def make_room(E, switches, ours):
    """memory(), and when it says no: the same with our measuring scripts off, one after the other. -> rows, facts, switches to add"""
    rows, m = memory(E, switches, ours)
    import gsc_pool_check as Q
    en, off = Q._mods_enabled(E.kronos), {}
    for f in PROBES:
        if passed(rows):
            break
        if not os.path.isdir(os.path.join(E.mods, f)) or en.get(f, True) is False or switches.get(f) is False:
            continue
        off[f] = False
        rows, m = memory(E, dict(switches, **off), ours)
    if off and passed(rows):
        row(rows, 'room', False, 'to make room the measuring scripts %s are switched off; you do not notice them, undo brings them back' % ', '.join(off), must=False)
        return rows, m, off
    return (rows, m, {}) if not off else memory(E, switches, ours) + ({},)


# ---- the script ------------------------------------------------------------------------------------------------------
def script(new, old, map_text, packs):
    bad, rows = gsc.lint(new, old), []
    row(rows, 'script', not bad, 'no missing function, no wrong call' if not bad else '; '.join(bad[:5]))
    rows += lines(old, map_text)
    have = {m for p in packs for m in p['models']}
    miss = [m for m in gsc.models(map_text) if m not in have]
    row(rows, 'script', not miss, 'every model the script asks for is in a zone' if not miss else 'models in no zone: %s' % ', '.join(miss[:6]))
    row(rows, 'script', 'bw_a_look(' in map_text, 'the script draws the rooms')
    return rows


def lines(old, map_text):
    """the generated lines of one map against the installed engine"""
    rows, bad = [], gsc.exact_arity(map_text, old)
    row(rows, 'script', not bad, 'every line of the map fits the installed engine' if not bad else '; '.join(bad[:5]))
    try:
        import bw_emission_guards as Q                # the converter's own list of lines that went wrong before
        bad = [q.split('\n')[0] for q in Q.check(map_text, 'map data')]
    except Exception as e:  # noqa: BLE001
        bad = ['the check of the generated lines could not run: %s' % e]
    row(rows, 'script', not bad, 'none of the generator\'s known wrong lines' if not bad else '; '.join(bad[:5]))
    n, bad, none = gsc.spots(map_text)
    row(rows, 'script', n and not bad, '%d walk points, doors and windows name only these' % n if not bad else '; '.join(bad[:5]))
    row(rows, 'script', not none, 'every door closes the walk points behind it' if not none else
        'zombies may gather behind these closed doors, they close no walk point: %s' % ', '.join(dict.fromkeys(none)), must=False)
    return rows


def compiled(res):
    rows = []
    row(rows, 'script', res.get('ok'), 'compiles like Kronos does it, no written zero (%s); BO7 knows every call (%s)' % (res.get('detail'), res.get('link'))
        if res.get('ok') else 'the script does not pass: %s' % res.get('detail'))
    return rows


def room(packs):
    rows, r = [], Z.room(packs)
    for b in r['bad']:
        row(rows, 'room', False, b)
    for w in r['warn']:
        row(rows, 'room', False, w, must=False)
    if not r['bad']:
        row(rows, 'room', True, '%d zone packs, %s model points, %.0f MB: fits' % (r['packs'], f"{r['points']:,}", r['mb']))
    return rows, r
