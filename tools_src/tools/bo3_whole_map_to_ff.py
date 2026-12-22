r"""bo3_whole_map_to_ff.py (12-04): a WHOLE original BO3 map of any size -> several model zones for BO7 (bo3_map_room_to_ff.py does each piece).

  py -3.12 tools\bo3_whole_map_to_ff.py <maps\zm_x.glb> --folder bw_x                     only the plan (fast, builds nothing)
  py -3.12 tools\bo3_whole_map_to_ff.py <maps\zm_x.glb> --folder bw_x --build [1 2 ...]    builds these pieces (no number = all that are missing)

How it fits any map: only places near something the players use count (spawns, doors, perks from <map>.map_ents), the skyline far away is left
out. Then the map is cut in two, again and again, until each piece is under the budget. All pieces keep ONE origin, so together they are the map
again. A script shows only the pieces near a player. Look only: no collision, no navmesh, no light. Builds only into --out, never installs."""
import argparse, hashlib, json, os, re, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo3_map_room_to_ff as R
EXTRAS_SEEN = set()   # vertex attributes beyond POSITION/NORMAL/UV that the source carries
CELL = 128
ZONE_MB = 389                                                                # zone memory of one linker zone (Stock Mod Zones README)
USED = re.compile(r'spawn|door|debris|perk|vending|chest|weapon_upgrade|player_volume|zbarrier|elec_switch|respawn|exterior_goal', re.I)


def entities(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8', errors='replace') as f:
        return [dict(re.findall(r'"([^"]+)"\s+"([^"]*)"', b)) for b in re.findall(r'\{[^{}]*\}', f.read())]


def used_points(ents):
    """places the players or zombies use"""
    out = []
    for e in ents:
        if 'origin' in e and any(USED.search(e.get(k, '')) for k in ('targetname', 'classname', 'script_noteworthy')):
            try:
                p = [float(x) for x in e['origin'].split()]
            except ValueError:
                continue
            if len(p) == 3 and any(p):
                out.append(p)
    return np.array(out, float).reshape(-1, 3)


def triangles(mp, skip=(), detail=0):
    """how many triangles are in each CELL cube -> (cells int (n, 3), counts)"""
    C, N, cache = [], [], {}
    for nd in mp.j['nodes']:
        if 'mesh' not in nd:
            continue
        me, M = mp.j['meshes'][nd['mesh']], R.matrix(nd)
        prop = not nd.get('name', '').startswith(('world', 'terrain', 'brushmodel'))
        for q in me['primitives']:
            name = mp.j['materials'][q['material']]['name']
            if 'decal' in name or any(s in name or s in me['name'] for s in skip) or (mp.mats.get(name) or {}).get('alpha') == 'blend':
                continue
            a, n = mp.j['accessors'][q['attributes']['POSITION']], mp.j['accessors'][q['indices']]['count'] // 3
            lo, hi = np.array(a['min'], float), np.array(a['max'], float)
            small = np.linalg.norm((hi - lo) * np.linalg.norm(M[:3, :3], axis=0)) < 4 * CELL
            # UCE-1213: prim() refuses to silently drop extra vertex attributes (u1../c0../vt). Ask for them
            # explicitly and keep the geometry; the extras are counted so the loss is reported, not hidden.
            if prop and detail:
                _r = R.prim(mp, q, detail, M, cache, with_extras=True)
                v, _n, _u, t = _r[0], _r[1], _r[2], _r[3]
                if len(_r) > 4 and _r[4]:
                    EXTRAS_SEEN.update(_r[4].keys())
            else:
                v, _n, _u, t = None, None, None, None
            if small:                                                        # a prop: its middle is enough
                n = len(t) if t is not None else n
                C.append(np.floor((M[:3, :3] @ ((lo + hi) / 2) + M[:3, 3]) / CELL)[None]); N.append(np.array([n]))
                continue
            if t is None:
                v, t = mp.acc(q['attributes']['POSITION']), mp.acc(q['indices']).reshape(-1, 3).astype(np.int64)
            if len(t):
                v = v.astype(float) @ M[:3, :3].T + M[:3, 3]
                c, k = np.unique(np.floor(v[t].mean(1) / CELL), axis=0, return_counts=True)
                C.append(c); N.append(k)
    if not C:
        return np.zeros((0, 3), int), np.zeros(0, int)
    c, inv = np.unique(np.concatenate(C).astype(int), axis=0, return_inverse=True)
    return c, np.bincount(np.asarray(inv).reshape(-1), np.concatenate(N)).astype(int)


def near(cells, pts, reach):
    """cells not farther than reach from a used place"""
    if not len(pts):
        return np.ones(len(cells), bool)
    mid, ok = (cells + 0.5) * CELL, np.zeros(len(cells), bool)
    for p in np.unique(np.floor(pts / CELL), axis=0):
        ok |= (np.abs(mid - (p + 0.5) * CELL).max(1) <= reach)
    return ok


def split(cells, n, limit, side):
    """cut through the middle of the triangles along the longest side until every piece is under the limit and not longer than side"""
    if not len(cells):
        return []
    lo, hi = cells.min(0), cells.max(0) + 1
    size = (hi - lo) * CELL
    if n.sum() <= limit and size.max() <= side or (hi - lo).max() <= 1:
        return [(cells, n)]
    ax = int(np.argmax(size * np.array([1, 1, 0.5])))                         # floors rather stay together
    if hi[ax] - lo[ax] <= 1:
        ax = int(np.argmax(size))
    per = np.bincount(cells[:, ax] - lo[ax], n)
    cut = lo[ax] + int(np.clip(np.searchsorted(np.cumsum(per), per.sum() / 2) + 1, 1, len(per) - 1))
    a = cells[:, ax] < cut
    return split(cells[a], n[a], limit, side) + split(cells[~a], n[~a], limit, side)


DETAILS = (0, 1, 2, 3, 4, 6, 8)                                              # inches, 0 = as in BO3


def plan(glb, folder, tris=380000, reach=1400, side=8192, skip=(), most=8, log=print):
    """the finest detail with which the map fits into `most` pieces"""
    mp = R.Map(glb)
    pts = used_points(entities(os.path.splitext(glb)[0] + '.map_ents'))
    if not len(pts):
        log('NOTE: no map_ents beside the .glb: the whole map is taken, the skyline too')
    for detail in DETAILS:
        c, n = triangles(mp, skip, detail)
        k = near(c, pts, reach)
        log('detail %d inch: %d triangles in the map, %d near the %d places that are used' % (detail, n.sum(), n[k].sum(), len(pts)))
        c, n = c[k], n[k]
        if not n.sum():
            raise R.C.BadInput('nothing of the map is left')
        if n.sum() <= most * tris * 1.15:
            break
    parts = split(c, n, tris * 1.5, side)                                     # a bit over is fine: the room tool leaves out the finest props
    if len(parts) > 99:
        raise R.C.BadInput('%d pieces: take a bigger --tris or a smaller --reach' % len(parts))
    lo, hi = c.min(0) * CELL, (c.max(0) + 1) * CELL
    origin = [float(round((a + b) / 2)) for a, b in zip(lo[:2], hi[:2])] + [float(np.median(pts[:, 2]).round() if len(pts) else lo[2])]
    rows = []
    for i, (cc, nn) in enumerate(parts):
        a, b = cc.min(0) * CELL, (cc.max(0) + 1) * CELL
        rows.append({'id': i + 1, 'folder': '%s_%02d' % (folder, i + 1), 'box': [int(x) for x in (*a, *b)], 'tris_in_map': int(nn.sum()),
                     'tris_built_at_most': int(min(nn.sum(), tris)), 'used_places': int(((pts >= a) & (pts < b)).all(1).sum()) if len(pts) else 0})
    return {'format': 'blackwing_whole_map/1', 'map': os.path.splitext(os.path.basename(glb))[0], 'source': glb, 'folder': folder, 'origin': origin,
            'detail_inch': detail, 'tris_per_piece': tris, 'reach': reach, 'pieces': rows, 'zone_memory_mb_about': ZONE_MB * len(rows),
            'limits': 'Look only: no collision, no navmesh, no light. Live tested so far: 2 such zones at the same time, not more.'}


def stamp(glb, p, r):
    s = os.stat(glb)
    return hashlib.sha256(json.dumps([s.st_size, int(s.st_mtime), p['origin'], r['box'], p['tris_per_piece'], p['detail_inch'], p.get('build_opts')]).encode()).hexdigest()


def script(p, models, show=3500):
    """GSC: all pieces at level.bw_wm_o (the map's origin in BO7), only pieces near a player are shown. No literal 0: Kronos rule."""
    z, o = 'level.bw_wm_z', p['origin']
    num = lambda v: '%s - %d' % (z, -v) if v < 0 else z if v == 0 else '%d' % v
    L = ['// GENERATED by bo3_whole_map_to_ff.py: %s. Set level.bw_wm_o to the place, then thread bw_wm_show().' % p['map'], '', 'bw_wm_show()', '{',
         '    level endon("game_ended");', '    level endon("bw_wm_stop");', '    level.bw_wm_z = int("0");', '    level.bw_wm_m = [];']
    for r in p['pieces']:
        mid = [round((r['box'][k] + r['box'][k + 3]) / 2 - o[k]) for k in range(3)]
        far = round(max(r['box'][k + 3] - r['box'][k] for k in range(2)) / 2 + show)
        for m in models.get(r['folder'], []):
            L.append('    bw_wm_add("%s", (%s, %s, %s), %d);' % (m, *map(num, mid), far))
    L += ['    while (isdefined(level.bw_wm_o))', '    {', '        foreach (bw_wm_e in level.bw_wm_m)', '        {', '            bw_wm_near = undefined;',
          '            foreach (bw_wm_p in level.players)', '            {',
          '                if (distance2d(bw_wm_p.origin, bw_wm_e.bw_wm_mid) < bw_wm_e.bw_wm_far)', '                {', '                    bw_wm_near = 1;', '                }', '            }',
          '            if (isdefined(bw_wm_near))', '            {', '                bw_wm_e show();', '            }', '            else', '            {', '                bw_wm_e hide();', '            }', '        }',
          '        wait 1;', '    }', '}', '', 'bw_wm_add(bw_wm_name, bw_wm_at, bw_wm_dist)', '{', '    if (!modelexists(bw_wm_name))', '    {', '        return;', '    }',
          '    bw_wm_e = spawn("script_model", level.bw_wm_o);', '    bw_wm_e setmodel(bw_wm_name);', '    bw_wm_e notsolid();',
          '    bw_wm_e.bw_wm_mid = level.bw_wm_o + bw_wm_at;', '    bw_wm_e.bw_wm_far = bw_wm_dist;', '    level.bw_wm_m[level.bw_wm_m.size] = bw_wm_e;', '}', '']
    return '\n'.join(L)


def build(glb, p, out, only=None, tex=512, nmat=260, skip=(), maps=(), log=print):
    """missing or changed pieces are built, finished ones stay. One bad piece does not stop the others."""
    p['build_opts'] = [tex, nmat, sorted(skip), sorted(maps)]
    base = os.path.join(out, '_map_' + p['folder'])
    os.makedirs(base, exist_ok=True)
    have, bad = {}, []
    for r in p['pieces']:
        d = os.path.join(out, r['folder'])
        mark, st = os.path.join(base, r['folder'] + '.done'), stamp(glb, p, r)
        ready = os.path.isfile(os.path.join(d, 'mod.ff')) and os.path.isfile(mark) and open(mark).read() == st
        if not ready and (only is None or r['id'] in only):
            log('--- piece %d of %d' % (r['id'], len(p['pieces'])))
            try:
                R.build(glb, r['folder'], r['box'][:3], r['box'][3:], p['origin'], out, p['tris_per_piece'], nmat, tex, skip=skip,
                        shown='%s %d' % (p['map'], r['id']), maps=maps, detail=p['detail_inch'], log=log)
                open(mark, 'w').write(st)
                ready = True
            except (R.C.BadInput, RuntimeError, OSError, ValueError) as e:
                log('piece %d FAILED: %s' % (r['id'], e)); bad.append(r['id'])
        r['built'] = bool(ready)
        if ready:
            j = json.load(open(os.path.join(d, 'bw_models.json'), encoding='utf-8'))
            have[r['folder']] = [m['name'] for m in j['models']]
            r['mod_ff_mb'] = round(os.path.getsize(os.path.join(d, 'mod.ff')) / 1e6)
    with open(os.path.join(base, 'map_pieces.gsc'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(script(p, have))
    p['models'] = sum(map(len, have.values()))
    save(p, base)
    return bad


def save(p, base):
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, 'plan.json'), 'w', encoding='utf-8') as f:
        json.dump(p, f, indent=1)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('glb'); a.add_argument('--folder', required=True); a.add_argument('--out', default=r'E:\zm_bo7_custom_ff')
    a.add_argument('--tris', type=int, default=380000, help='triangles that one piece may have in BO7')
    a.add_argument('--reach', type=int, default=1400, help='how far from a used place the map is kept')
    a.add_argument('--side', type=int, default=8192, help='longest side of a piece'); a.add_argument('--tex', type=int, default=512)
    a.add_argument('--mats', type=int, default=260); a.add_argument('--skip', nargs='*', default=[]); a.add_argument('--maps', nargs='*', default=[])
    a.add_argument('--pieces', type=int, default=8, help='about how many pieces you want, props get simpler until it fits')
    a.add_argument('--build', type=int, nargs='*', help='piece numbers, none = all that are missing')
    o = a.parse_args(argv)
    R.C.check_folder_name(o.folder + '_01')
    p = plan(o.glb, o.folder, o.tris, o.reach, o.side, o.skip, o.pieces)
    for r in p['pieces']:
        print('piece %2d  box %s  %8d triangles in the map, %7d built  %3d used places' % (r['id'], r['box'], r['tris_in_map'], r['tris_built_at_most'], r['used_places']))
    print('%d pieces, props with %d inch detail, about %d MB zone memory if all are loaded. %s' % (len(p['pieces']), p['detail_inch'], p['zone_memory_mb_about'], p['limits']))
    if o.build is None:
        save(p, os.path.join(o.out, '_map_' + o.folder))
        return 0
    bad = build(o.glb, p, o.out, set(o.build) or None, o.tex, o.mats, o.skip, o.maps)
    print('built %d of %d pieces%s' % (sum(r['built'] for r in p['pieces']), len(p['pieces']), ', failed: %s' % bad if bad else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
