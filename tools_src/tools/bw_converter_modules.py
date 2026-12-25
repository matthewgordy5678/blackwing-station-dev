"""bw_converter_modules -- the Giant's verified repairs, as map-independent functions.

Each function here is a repair that was worked out on The Giant, checked against that map's own source, and now lives
somewhere a future conversion can call it instead of re-deriving it. The self-test at the bottom proves they reproduce
the Giant's own numbers from the Giant's own recipe - if these drift, the test fails.

    py -3.12 tools\\bw_converter_modules.py            # run the self-test
"""
from __future__ import annotations

import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
RECIPES = r'E:\zm_bo7_custom_ff\_own'


# ------------------------------------------------------------------ frame ----
def frame_offset(pairs):
    """(dx, dy, dz) from (source_xyz, script_xyz) anchor pairs.

    The Giant's frame is a pure translation -- three independent door pairs agreed with no rotation. Give this function
    any anchors you can prove (a door whose script position you already have, the map start) and it returns the
    offset, plus the spread so you can see whether the anchors really agree.
    """
    if not pairs:
        raise ValueError('need at least one anchor pair')
    ds = [[p[1][i] - p[0][i] for i in range(3)] for p in pairs]
    out, spread = [], []
    for i in range(3):
        vals = [d[i] for d in ds]
        out.append(sum(vals) / len(vals))
        spread.append(max(vals) - min(vals))
    return tuple(out), tuple(spread)


# ------------------------------------------------------------------- doors ----
def door_crossings(points, cx, cy, plane, width, along_pad=80, across_max=180):
    """Waypoint ids on each side of a door, derived from geometry rather than guessed.

    plane 0: the door spans y and its normal is x. plane 1: it spans x and the normal is y.
    Returns {'lt': (idx, distance), 'ge': (idx, distance)} or None for a side with nothing near.
    """
    half = width / 2.0 + along_pad
    best = {-1: None, 1: None}   # side -> (index, (across, along))
    for k, p in enumerate(points):
        dx, dy = p[0] - cx, p[1] - cy
        along, across = (dy, dx) if plane == 0 else (dx, dy)
        if abs(along) > half or abs(across) > across_max:
            continue
        side = -1 if across < 0 else 1
        cur = best[side]
        # rank by distance across the doorway, then by distance along it: two points can sit the same distance to
        # one side while only one of them is actually in the opening (the Giant's west door: 152 and 153 tie at 76).
        key = (abs(across), abs(along))
        if cur is None or key < cur[1]:
            best[side] = (k, key)
    return {'lt': best[-1], 'ge': best[1]}


def crossing_argument(points, cx, cy, plane, width, **kw):
    """The string a bw_kib_door() call wants in its last argument, or '' when no pair is convincing."""
    c = door_crossings(points, cx, cy, plane, width, **kw)
    if not c['lt'] or not c['ge']:
        return ''
    # ascending index: deterministic, and it matches the order already written into the Giant script
    return '%d %d' % tuple(sorted([c['lt'][0], c['ge'][0]]))


# ----------------------------------------------------------------- windows ----
def window_score(points, repair_xy, floor_z):
    """The emitter's own window score: 2D distance + 4 x |waypoint z - floor z|.

    Returns (best_index, distance_2d, score). The emitter skips a window when score > 220.
    """
    best = None
    for k, p in enumerate(points):
        d2 = math.hypot(p[0] - repair_xy[0], p[1] - repair_xy[1])
        score = d2 + 4 * abs(p[2] - floor_z)
        if best is None or score < best[2]:
            best = (k, d2, score)
    return best


def window_support_links(points, repair_xy, floor_z, max_links=3):
    """Which existing waypoints a new support point should link to, by distance.

    Reciprocal links are the caller's job: measure the graph first. The Giant's graph had 1,881 link references and
    exactly 3 asymmetric ones (its jump-downs), so symmetry is the convention and a one-way support link would be an
    outlier.
    """
    cand = sorted(((math.hypot(p[0] - repair_xy[0], p[1] - repair_xy[1]) + abs(p[2] - floor_z) * 0.01, k)
                   for k, p in enumerate(points)))[:max_links]
    return [k for _d, k in cand]


# ---------------------------------------------------------------- weapons ----
FRAG_WEAPON = 'sat_frag_grenade_zm'
FRAG_PRICE = 250


def frag_rows(props, offset):
    """Six-argument frag wall buys for every frag_grenade prop.

    `bw_kib_wallfrag(wn, x, y, z, a, cost)` -- the four-argument form the field rule used to emit passed the x
    coordinate as the weapon name, so weaponexists() failed and the row sold nothing.
    """
    out = []
    for p in props:
        if p.get('kind') != 'wallbuy' or 'frag' not in str(p.get('what')):
            continue
        x, y, z = p['pos']
        out.append('    bw_kib_wallfrag("%s", %s, %s, %s, %s, %d);'
                   % (FRAG_WEAPON, _n(x + offset[0]), _n(y + offset[1]), _n(z + offset[2]),
                      _n(p.get('yaw', 0)), FRAG_PRICE))
    return out


def gum_rows(props, offset, dz=None):
    """Five-argument GobbleGum registrations.

    `bw_kib_machine(kind, x, y, z, name)`. If the map already places the vending model props, pass dz=None and the
    machine lands exactly on each prop - which is what the Giant needed, because a machine 8 units off its own model
    is an interaction point in the wrong place.
    """
    out = []
    for p in props:
        if p.get('kind') != 'gum':
            continue
        x, y, z = p['pos']
        zz = z if dz is None else (p.get('floor', z) + dz)
        out.append('    bw_kib_machine("gum", %s, %s, %s, "GobbleGum");'
                   % (_n(x + offset[0]), _n(y + offset[1]), _n(zz + offset[2])))
    return out


WALL_STRICT_GATE = '''    if (m.bw_kia_kind == "wall" && isdefined(m.bw_kib_rk) && !bw_kib_rhas(m.bw_kib_rk) && getdvarint(@"bw_wall_strict", 1) == 1)
    {
        level.bw_kia_rs = m.bw_kib_nm + ": BO3 weapon not loaded";
        return;
    }'''


# ------------------------------------------------------------------ spawn ----
def spawn_block(starts, yaw, offset, floor_z):
    """level.bw_m_starts + level.bw_m_syaw from the source's own start list.

    Without these the engine takes its single-spot branch: everyone spawns on one point 40 units apart and no facing
    is set. z comes from the source floor, not from each spot's z, because the source spots sit on one floor.
    """
    lines = ['    level.bw_m_starts = [];']
    for s in starts:
        lines.append('    level.bw_m_starts[level.bw_m_starts.size] = (%s, %s, %s);'
                     % (_n(s[0] + offset[0]), _n(s[1] + offset[1]), _n(floor_z)))
    if yaw is not None:
        lines.append('    level.bw_m_syaw = %s;' % _n(yaw))
    return lines


def _n(v):
    v = round(float(v), 1)
    return ('%d' % v) if v == int(v) else ('%g' % v)


# -------------------------------------------------------------- self-test ----
def _selftest():
    rec = json.load(open(os.path.join(RECIPES, 'zm_factory', 'recipe.json'), encoding='utf-8'))
    script = open(os.path.join(HERE, '..', 'staged', 'final_v6_1213',
                               'zm_blackwing_own_maps.v6.gsc'), encoding='utf-8').read()
    m = re.search(r'(?m)^bw_m0_pts0\(\)$', script)
    i = script.find('{', m.end())
    d, j = 0, i
    while j < len(script):
        d += (script[j] == '{') - (script[j] == '}')
        if d == 0:
            break
        j += 1
    pts = []
    for line in script[i + 1:j].split('\n'):
        s = line.strip()
        if not s.startswith('bw_a_pt("'):
            continue
        for e in s[s.index('("') + 2:s.rindex('")')].split('|'):
            f = e.split(',')
            pts.append((int(f[0]), int(f[1]), int(f[2])))

    fails = []

    def check(name, got, want):
        ok = got == want
        print('  %-46s %-34s %s' % (name, got, 'ok' if ok else 'FAIL (want %s)' % (want,)))
        if not ok:
            fails.append(name)

    print('frame')
    doors = {dd['id']: dd for dd in rec['doors']}
    pairs = []
    for did, scr in (('south_courtyard_door', (491, -1040, 88)), ('outside_east_door', (496, 1256, -64))):
        pairs.append((doors[did]['at'][0], scr))
    off, spread = frame_offset(pairs)
    check('x offset (mean of two door pairs)', round(off[0]), 140)
    check('y offset within 1 of 943', abs(off[1] - 943) <= 1, True)
    check('spread in y <= 2 (per-door tweaks)', spread[1] <= 2, True)

    print('door crossings')
    check('west door', crossing_argument(pts, -308, 846, 0, 64), '153 183')
    # the script stores this pair as "557 522"; order in the argument is not meaningful, the ids are
    check('inside-stair door (ids)',
          sorted(crossing_argument(pts, 1207, -80, 0, 24, along_pad=140, across_max=260).split()), ['522', '557'])

    print('window score')
    idx, d2, score = window_score(pts[:610], (-487, 973), -32)   # before the support point existed
    check('nearest waypoint to the 28th window', idx, 154)
    check('2D distance', round(d2, 1), 107.0)
    check('emitter score (threshold 220)', round(score, 1), 235.0)

    print('emission')
    frag = frag_rows(rec['props'], (140, 943, -134))
    check('frag rows', len(frag), 3)
    check('first frag row', frag[0], '    bw_kib_wallfrag("sat_frag_grenade_zm", 1734.4, 1916.3, 96, 90, 250);')
    gum = gum_rows(rec['props'], (140, 943, -134), dz=None)
    check('gum rows', len(gum), 5)
    check('first gum row', gum[0], '    bw_kib_machine("gum", -476, 601, -64, "GobbleGum");')

    print('spawn')
    sp = spawn_block(rec['starts'], rec['start_yaw'], (140, 943), 14)
    check('spawn lines (decl + 5 spots + yaw)', len(sp), 7)
    check('first spot', sp[1].split('= ')[1], '(156, 1065, 14);')
    check('yaw', sp[-1].split('= ')[1], '135;')

    print()
    if fails:
        print('FAIL: %d' % len(fails))
        return 1
    print('PASS: the modules reproduce the Giant\'s own numbers from its own recipe')
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(_selftest())
