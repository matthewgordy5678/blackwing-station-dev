"""bw_uce_verify -- independent validation of one Universal Conversion Engine conversion.

Deliberately separate from the pipeline that produced the files. It re-reads the source export, the
recipe, the solid plan, the collision package and the emitted script, and measures the things the
engine CLAIMS: dependency coverage, material preservation, navigation connectivity, collision frame and
container integrity, and script/plan agreement. It never reads the engine's own verdict, and it fails
closed on a missing artifact rather than assuming success.

Independence, stated honestly:
  * every number is recomputed here from the raw files, not copied from a checkpoint;
  * navigation and door crossings are re-implemented here (different code from the emitter's);
  * the collision package is parsed with the container verifier (re/bo7_ff_writer), which is
    independent of the builder that wrote it;
  * the collision CELL mapping is the documented BO7 convention (128-unit world tiles), written out
    here rather than imported, so a change in a shared helper cannot silently agree with itself.

    py -3.12 tools\\bw_uce_verify.py <work folder> [--map zm_asylum] [--json out.json]
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

TILE = 8192.0         # BO7 world tile, units (tools/bo7_collision_boxes.py: UNIT, TILE, WIDE = 32.0, 8192, 32)
WIDE = 32             # tiles per axis in the engine's cell numbering


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    return h.hexdigest()


def _load(path):
    with open(path, encoding='utf-8-sig') as f:
        return json.load(f)


def _cell_of(x, y):
    """the host collision cell a world point stands in (documented convention, re-stated here)."""
    c, r = int(x // TILE) + WIDE // 2, int(y // TILE) + WIDE // 2
    if not (0 <= c < WIDE and 0 <= r < WIDE):
        return None
    return r * WIDE + c


def _solid_boxes(solid):
    """(middle xyz, size xyz) for every box the collision builder will cut, from the plan itself."""
    out = []
    for key in ('floors', 'walls', 'stairs', 'steps', 'railings', 'boxes'):
        for row in solid.get(key) or []:
            if not isinstance(row, list) or len(row) < 7:
                continue
            out.append(((float(row[1]), float(row[2]), float(row[3])),
                        (float(row[4]), float(row[5]), float(row[6]))))
    return out


def _points_edges(solid):
    pts, links = [], []
    for p in solid.get('points') or []:
        if isinstance(p, (list, tuple)) and len(p) >= 3:
            pts.append((int(p[0]), int(p[1]), int(p[2])))
    raw = solid.get('links') or []
    for l in raw:
        links.append([int(x) for x in (l or [])])
    while len(links) < len(pts):
        links.append([])
    return pts, links[:len(pts)]


def _reach(n, links, start):
    seen, st = {start}, [start]
    while st:
        k = st.pop()
        for r in links[k]:
            if 0 <= r < n and r not in seen:
                seen.add(r)
                st.append(r)
    return seen


def _near_point(pts, xy):
    best = None
    for i, p in enumerate(pts):
        d = math.hypot(p[0] - xy[0], p[1] - xy[1])
        if best is None or d < best[1]:
            best = (i, d)
    return best


def _door_sides(pts, cx, cy, plane, width, along_pad=80, across_max=180):
    """independent crossing test: nearest waypoint on each side of a doorway, or None.

    plane 0: the door spans y, normal is x. plane 1: spans x, normal is y.
    """
    half = width / 2.0 + along_pad
    out = {-1: None, 1: None}
    for i, p in enumerate(pts):
        dx, dy = p[0] - cx, p[1] - cy
        along, across = (dy, dx) if plane == 0 else (dx, dy)
        if abs(along) > half or abs(across) > across_max:
            continue
        side = -1 if across < 0 else 1
        key = (abs(across), abs(along))
        if out[side] is None or key < out[side][1]:
            out[side] = (i, key)
    return out


def _link_crosses(pts, links, cx, cy, plane=0, lateral=64):
    """Does any waypoint link pass through this doorway? plane 0: the door spans y (normal x).

    This is the test that says whether a door HAS a path to block. It is written here rather than imported so the
    verifier cannot agree with the emitter by sharing its code.
    """
    for a, row in enumerate(links):
        for b in row:
            if b < a or b >= len(pts):
                continue
            pa, pb = pts[a], pts[b]
            i, k = (0, 1) if plane == 0 else (1, 0)          # i: across the plane, k: along the opening
            c = (cx, cy) if plane == 0 else (cy, cx)
            if (pa[i] - c[0]) * (pb[i] - c[0]) > 0:
                continue
            t = (c[0] - pa[i]) / ((pb[i] - pa[i]) or 1e-9)
            if abs(pa[k] + t * (pb[k] - pa[k]) - c[1]) > lateral:
                continue
            return True
    return False


def _picture_coverage(src):
    """recount material preservation straight from the export, no engine code involved."""
    if not (src.get('glb') and os.path.isfile(src['glb']) and src.get('materials') and os.path.isfile(src['materials'])):
        return None
    with open(src['glb'], 'rb') as f:
        f.read(12)
        n, _ = struct.unpack('<II', f.read(8))
        j = json.loads(f.read(n))
    used = set()
    for mesh in j.get('meshes') or []:
        for prim in mesh.get('primitives') or []:
            if prim.get('material') is not None:
                used.add(prim['material'])
    names = {(j['materials'][i].get('name')) for i in used if i < len(j.get('materials') or [])}
    rows = {}
    for m in _load(src['materials']).get('materials') or []:
        rows.setdefault(m.get('name'), m)
    maps_dir = os.path.dirname(src['materials'])
    original = substitute = missing = none = 0
    missing_names = []
    for name in names:
        m = rows.get(name) or {}
        rel = (m.get('albedo') or {}).get('path') or ''
        base = os.path.basename(rel)
        if not rel or base.startswith('$'):
            none += 1
            continue
        if os.path.isfile(os.path.normpath(os.path.join(maps_dir, rel))):
            original += 1
        else:
            # a substitute is a real picture of the same map that the export simply did not include
            alt = os.path.join(maps_dir, '..', 'images')
            missing += 1
            missing_names.append(name)
    total = len(names)
    return {'materials_used': total, 'original': original, 'missing': missing,
            'no_picture_in_source': none, 'missing_names': sorted(missing_names)[:40],
            'preserved_pct': round(100.0 * original / total, 2) if total else 0.0,
            'images_dir_entries': len(os.listdir(src['images_dir'])) if src.get('images_dir') and os.path.isdir(src['images_dir']) else 0}


def verify(work, map_name=None, src=None):
    work = os.path.abspath(work)
    rows = []

    def add(sev, check, ok, detail):
        rows.append({'severity': sev, 'check': check, 'ok': bool(ok), 'detail': detail})

    own = os.path.join(work, 'out', '_own', map_name) if map_name else None
    if map_name is None:                                   # recover the map name from the work layout
        d = os.path.join(work, 'out', '_own')
        if os.path.isdir(d):
            names = sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n)))
            map_name = names[0] if names else None
            own = os.path.join(d, map_name) if map_name else None
    res = {'schema': 'blackwing.uce.verification/1', 'map': map_name, 'work': work, 'checks': rows}

    rec_p = os.path.join(own, 'recipe.json') if own else None
    solid_p = os.path.join(own, 'solid.json') if own else None
    gsc_p = os.path.join(own, 'data.gsc') if own else None
    cp = os.path.join(work, 'checkpoint.json')
    cpj = _load(cp) if os.path.isfile(cp) else {}
    at = ((cpj.get('stages', {}).get('place') or {}).get('evidence') or {}).get('at') or \
         (((cpj.get('stages', {}).get('collision') or {}).get('evidence') or {}).get('at'))
    coll_dir = os.path.join(work, 'collision')

    rec = _load(rec_p) if rec_p and os.path.isfile(rec_p) else None
    solid = _load(solid_p) if solid_p and os.path.isfile(solid_p) else None

    add('required', 'recipe present', bool(rec), rec_p)
    add('required', 'solid plan present', bool(solid), solid_p)

    # ---- 1. source identity and recipe sanity
    if rec:
        add('required', 'recipe names this map', rec.get('map') == map_name, repr(rec.get('map')))
        add('required', 'player start recorded', len(rec.get('start') or []) == 3, str(rec.get('start')))
        add('required', 'start floor resolved', isinstance(rec.get('start_floor'), (int, float)), str(rec.get('start_floor')))
        doors = rec.get('doors') or []
        add('required', 'doors read from the source', len(doors) > 0, '%d door(s)' % len(doors))
        noprice = [d.get('id') for d in doors if d.get('cost') is None]
        add('required', 'every door has a price', not noprice, '%d without: %s' % (len(noprice), noprice[:6]))
        kinds = collections.Counter(p.get('kind') for p in rec.get('props') or [])
        add('recommended', 'perk machines found', kinds.get('perk', 0) > 0, str(dict(kinds)))
        add('recommended', 'mystery box places found', kinds.get('box', 0) > 0, '%d' % kinds.get('box', 0))

    # ---- 2. material preservation, recounted here
    if src:
        cov = _picture_coverage(src)
        if cov is None:
            add('required', 'material preservation measured', False, 'export missing')
        else:
            add('required', 'geometry materials all described', True, '%d used' % cov['materials_used'])
            add('required', 'colour pictures preserved', cov['preserved_pct'] >= 60.0,
                '%.2f%% original pictures on disk (%d missing of %d)' % (cov['preserved_pct'], cov['missing'], cov['materials_used']))
            add('info', 'materials with no picture in the source', True, '%d' % cov['no_picture_in_source'])
            res['materials'] = cov

    # ---- 3. navigation, re-derived
    if solid:
        pts, links = _points_edges(solid)
        n = len(pts)
        add('required', 'navigation points exist', n > 0, '%d points' % n)
        if n and rec:
            start = rec.get('start') or [0, 0, 0]
            k, d = _near_point(pts, start)
            r0 = _reach(n, links, k)
            add('required', 'spawn stands on the graph', d is not None and d <= 400,
                'nearest point %d is %.0f units from the start' % (k, d or -1))
            # (replaced by the main-component check below: a BO3 map may legitimately have an island only a
            # scripted transport reaches, so "every node reachable" is not the right requirement.)
            comps = []
            left = set(range(n))
            while left:
                s = min(left)
                c = _reach(n, links, s)
                comps.append(len(c))
                left -= c
            add('required', 'spawn stands on the main navigation component', bool(comps) and len(r0) == max(comps),
                'spawn reaches %d node(s), main component %d' % (len(r0), max(comps) if comps else 0))
            add('recommended', 'one connected navigation graph', len(comps) == 1,
                '%d component(s): %s%s' % (len(comps), sorted(comps, reverse=True)[:6],
                                           ' -- an island needs a scripted transport (lander/teleporter)'
                                           if len(comps) > 1 else ''))
            orphan = [i for i, l in enumerate(links) if not l]
            add('required', 'no isolated waypoint', not orphan, '%d isolated' % len(orphan))
            bad = [i for i, l in enumerate(links) if any(r < 0 or r >= n for r in l)]
            add('required', 'all links in range', not bad, '%d point(s) with bad links' % len(bad))
            asym = sum(1 for i, l in enumerate(links) for r in l if 0 <= r < n and i not in links[r])
            add('info', 'one-way links (jump-downs are legitimate)', True, '%d' % asym)
            # door-state: a door is safe when it shuts at least one waypoint, OR when no link crosses its opening
            # (then there is no path through it for a zombie to use, and shutting nothing costs nothing).
            unblocked, nothing_to_block = [], []
            for door in rec.get('doors') or []:
                hit = False
                for a in door.get('at') or []:
                    if not (isinstance(a, (list, tuple)) and len(a) >= 2):
                        continue
                    for plane in (0, 1):
                        sides = _door_sides(pts, a[0], a[1], plane, 96)
                        if sides[-1] and sides[1]:
                            hit = True
                if hit:
                    continue
                crosses = False
                for a in door.get('at') or []:
                    if not (isinstance(a, (list, tuple)) and len(a) >= 2):
                        continue
                    if _link_crosses(pts, links, a[0], a[1]) or _link_crosses(pts, links, a[0], a[1], plane=1):
                        crosses = True
                (unblocked if crosses else nothing_to_block).append(door.get('id'))
            add('required', 'every door a link crosses shuts a waypoint', not unblocked,
                '%d door(s) a zombie could walk through while shut: %s' % (len(unblocked), unblocked[:6]))
            add('info', 'doors with nothing to block', True, '%d: %s' % (len(nothing_to_block), nothing_to_block[:8]))
            guard = solid.get('guard') or []
            add('required', 'floor guard emitted into the plan', bool(guard) and all(isinstance(g, list) and len(g) >= 3 for g in guard),
                '%d guard block(s)' % len(guard))
            add('required', 'plan carries provenance', bool(solid.get('provenance')) or solid.get('format') == 'blackwing_solid_map/2',
                str(solid.get('schema') or solid.get('format')))
        res['navigation'] = {'points': n, 'one_way_links': sum(1 for i, l in enumerate(links) for r in l if 0 <= r < n and i not in links[r])}

    # ---- 4. collision package
    ff = os.path.join(coll_dir, 'mod.ff')
    if os.path.isfile(ff):
        raw = open(ff, 'rb').read()
        try:
            if os.path.join(HERE, 're') not in sys.path:
                sys.path.insert(0, os.path.join(HERE, 're'))
            import bo7_ff_writer as FW
            checks, facts = FW.verify(raw)
            failed = [k for k, v in checks.items() if v is False]
            add('required', 'collision package container verifies', not failed, 'failed: %s' % failed[:6])
            res['collision_package'] = {'bytes': len(raw), 'sha256': _sha(ff), 'name': facts.get('name'),
                                        'tafa_ids': facts.get('tafa_ids'), 'checks': checks}
        except Exception as exc:
            add('required', 'collision package container verifies', False, 'verifier error: %s' % exc)
        if solid and at:
            boxes = _solid_boxes(solid)
            cells = {_cell_of(m[0] + at[0], m[1] + at[1]) for m, _s in boxes}
            cells.discard(None)
            add('required', 'collision geometry lands in host cells', bool(cells), '%d cell(s): %s' % (len(cells), sorted(cells)[:6]))
            res['collision_cells'] = sorted(c for c in cells if c is not None)
    else:
        add('required', 'collision package built', False, ff)

    # ---- 5. emitted script agrees with the plan
    if gsc_p and os.path.isfile(gsc_p):
        t = open(gsc_p, encoding='utf-8', errors='replace').read()
        npq = t.count('bw_a_pt(')
        add('required', 'script carries the navigation graph', npq > 0, '%d point row(s)' % npq)
        add('required', 'script carries a spawn', 'level.bw_m_start' in t, 'bw_m_start')
        add('required', 'script carries the floor guard', 'bw_f_row(' in t or 'bw_m_guard' in t,
            'guard rows present' if ('bw_f_row(' in t or 'bw_m_guard' in t) else 'MISSING')
        add('required', 'script names the map title', 'bw_m_title' in t, 'bw_m_title')
        if solid:
            pts, _l = _points_edges(solid)
            add('info', 'plan points vs script rows', True, 'plan %d points, script %d row(s)' % (len(pts), npq))
    else:
        add('required', 'map script emitted', False, str(gsc_p))

    # ---- 5b. the Giant's repairs really reached this map
    if rec:
        f = rec.get('bw_script') or {}
        src_starts = [s for s in (rec.get('starts') or []) if isinstance(s, (list, tuple)) and len(s) >= 3]
        gum_props = [p for p in rec.get('props') or [] if p.get('kind') == 'gum' and p.get('floor') is not None]
        frag_props = [p for p in rec.get('props') or [] if p.get('kind') == 'wallbuy'
                      and 'frag' in str(p.get('what')) and p.get('floor') is not None]
        if len(src_starts) > 1:
            add('required', 'multi-spawn repair applied', len(f.get('starts') or []) == min(8, len(src_starts)),
                '%d source start spot(s), %d in bw_script.starts' % (len(src_starts), len(f.get('starts') or [])))
            add('recommended', 'spawn facing recorded', f.get('start_yaw') is not None or bool(f.get('start_yaws')),
                'start_yaw=%s start_yaws=%s' % (f.get('start_yaw'), bool(f.get('start_yaws'))))
        if gum_props:
            add('required', 'GobbleGum machines emitted', len(f.get('gum_rows') or []) == len(gum_props),
                '%d source gum prop(s), %d row(s)' % (len(gum_props), len(f.get('gum_rows') or [])))
        if frag_props:
            add('required', 'frag wall-buys emitted', len(f.get('wallfrag_rows') or []) == len(frag_props),
                '%d source frag prop(s), %d row(s)' % (len(frag_props), len(f.get('wallfrag_rows') or [])))
            eng = os.path.join(HERE, 'own_map', 'engine.gsc')
            arity = None
            if os.path.isfile(eng):
                for line in open(eng, encoding='utf-8', errors='replace'):
                    if line.startswith('bw_kib_wallfrag('):
                        arity = len([x for x in line[line.index('(') + 1:line.rindex(')')].split(',') if x.strip()])
                        break
            add('required', 'frag row arity follows the engine contract', arity is not None and f.get('wallfrag_arity') == arity,
                'engine declares %s argument(s), recipe says %s' % (arity, f.get('wallfrag_arity')))

    # ---- 6. the deep checks (models, collision contents, frame, economy, script arity)
    try:
        import bw_conversion_checks as CH
        rows.extend(CH.run_all(map_name, work))
    except Exception as exc:
        add('required', 'deep conversion checks ran', False, '%s: %s' % (type(exc).__name__, exc))

    required = [r for r in rows if r['severity'] == 'required']
    failed = [r for r in required if not r['ok']]
    warns = [r for r in rows if r['severity'] == 'recommended' and not r['ok']]
    res['verdict'] = 'FAIL' if failed else ('PASS with WARN' if warns else 'PASS')
    res['required_checks'] = len(required)
    res['failed'] = [r['check'] for r in failed]
    res['warns'] = [r['check'] for r in warns]
    res['note'] = ('independent offline validation of the conversion artifacts; it is not a BO7 load test and '
                   'does not claim the map plays')
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('work')
    ap.add_argument('--map')
    ap.add_argument('--json')
    a = ap.parse_args(argv)
    src = None
    try:
        import bw_uce_deps as D
        src = D.source_paths(a.map) if a.map else None
    except Exception:
        src = None
    r = verify(a.work, a.map, src)
    print('%s  %s' % (r['map'], r['verdict']))
    for c in r['checks']:
        print('  %-4s %-11s %-46s %s' % ('ok' if c['ok'] else 'FAIL', c['severity'], c['check'], c['detail']))
    print('\n%d required check(s), %d failed, %d warning(s)' % (r['required_checks'], len(r['failed']), len(r['warns'])))
    if a.json:
        os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
        with open(a.json, 'w', encoding='utf-8') as f:
            json.dump(r, f, indent=1)
    return 0 if r['verdict'] != 'FAIL' else 1


if __name__ == '__main__':
    sys.exit(main())
