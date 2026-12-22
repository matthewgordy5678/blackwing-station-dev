r"""giant_walk_verify.py (12-12): check the live walk test's expectations against the package that is actually installed.

The walk helper's expected floor heights were computed from the plan's boxes rebuilt in Python. The GAME gets the
tiles inside mod.ff. If those two ever disagree -- a builder flag, the apron, tile ordering, a stale installed copy --
the live test fails and blames the collision, which is the worst kind of wrong.

  py -3.12 tools\giant_walk_verify.py                     verify mods\bw_own_factory_coll against the helper's points
  py -3.12 tools\giant_walk_verify.py --ff <mod.ff> --points <walk_points.json>

Reads only. Exit 0 = every point in the helper stands at its expected height ON THE INSTALLED BYTES (within 20).
"""
import argparse
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, 're')]      # bo7_native_map lives in tools\re (bw_kino_coll3_build imports it the same way)
import bo7_collision_boxes as B
import bo7_map_inspect as I
import bo7_native_map as N

FF = r'C:/BO7 Kronos/cod25/kronos/mods/bw_own_factory_coll/mod.ff'
POINTS = os.path.join(os.path.dirname(HERE), 'data', 'collision', 'giant_walk_points.json')
HELPER = r'C:/BO7 Kronos/cod25/kronos/mods/bw_coll_probe_giant_walk/walk_points.json'
OODLE = r'C:/BO7 Kronos/cod25/oo2core_8_win64.dll'


def tiles_of(ff):
    """the collision tiles inside a built zone, decoded; a defining first tile carries 'base' after its header"""
    data = open(ff, 'rb').read()
    z = I.Zone(N.W.raw_of(data, N.W.parse(data), OODLE))
    out = []
    for a in z.assets:
        tb = z.b[a['offset']:a['offset'] + a['size']]
        if tb[0x80:0x85] == b'base' + bytes(1):        # bw_kino_coll3_build.plain()
            tb = tb[:0x20] + struct.pack('<Q', N.BASE_KEY) + tb[0x28:0x80] + tb[0x85:]
        out.append(B.decode(tb))
    return out


def top(tiles, x, y, z):
    """the height of the first box top under (x, y, z), the same ray the helper's points were measured with"""
    hs = [h[0] for h in (B.hit(v, (x, y, z + 64), (x, y, z - 96)) for v in tiles) if h is not None]
    return None if not hs else z + 64 - min(hs) * 160.0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--ff', default=FF)
    ap.add_argument('--points', default=HELPER if os.path.isfile(HELPER) else POINTS)
    ap.add_argument('--tol', type=float, default=20.0)
    a = ap.parse_args(argv)

    if not os.path.isfile(a.ff):
        raise SystemExit('no package at %s' % a.ff)
    if not os.path.isfile(a.points):
        raise SystemExit('no points at %s (run tools\\giant_coll_walk_gen.py first)' % a.points)
    doc = json.load(open(a.points, encoding='utf-8'))
    tiles = tiles_of(a.ff)
    print('package : %s (%d bytes, %d tiles)' % (a.ff, os.path.getsize(a.ff), len(tiles)))
    print('points  : %s (%d floor points + %d wall probes)'
          % (a.points, len(doc.get('points') or []), len(doc.get('walls') or [])))

    bad = 0
    for i, p in enumerate(doc.get('points') or []):
        want = float(p['floor'])
        got = top(tiles, p['x'], p['y'], want)
        ok = got is not None and abs(got - want) <= a.tol
        bad += 0 if ok else 1
        print('  p%-2d (%6.0f, %6.0f) want %6.1f  on the installed bytes %s  %s'
              % (i, p['x'], p['y'], want, 'none' if got is None else '%6.1f' % got, 'OK' if ok else 'MISMATCH'))
    # walls: the shove test starts `reach` units out along the wall's normal and runs at it. On the installed bytes the
    # same ray must reach that wall's near face cleanly (fraction 0.70-0.95 of the approach) - if something else is in
    # the way, the live test would report the shove stopped short and call it a pass for the wrong reason.
    walls = doc.get('walls') or []
    for i, w in enumerate(walls):
        sx, sy = w['wx'] + w['nx'] * w['reach'], w['wy'] + w['ny'] * w['reach']
        hs = [h[0] for h in (B.hit(v, (sx, sy, w['wz']), (w['wx'], w['wy'], w['wz'])) for v in tiles) if h is not None]
        f = min(hs) if hs else None
        ok = f is not None and 0.70 <= f <= 0.95
        bad += 0 if ok else 1
        print('  w%-2d (%6.0f, %6.0f) approach hits %s  %s'
              % (i, w['wx'], w['wy'], 'nothing' if f is None else '%.2f of the way' % f, 'OK' if ok else 'MISMATCH'))
    ctl = doc.get('control')
    if ctl:
        got = top(tiles, ctl['x'], ctl['y'], ctl['z'])
        print('  control (%.0f, %.0f) must have NOTHING under it: %s'
              % (ctl['x'], ctl['y'], 'clear (good)' if got is None else 'HITS at %.1f (bad)' % got))
        if got is not None:
            bad += 1
    print('\n%s: %d of %d checks disagree with the installed package'
          % ('PASS' if bad == 0 else 'FAIL', bad,
             len(doc.get('points') or []) + len(walls) + (1 if ctl else 0)))
    return 0 if bad == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
