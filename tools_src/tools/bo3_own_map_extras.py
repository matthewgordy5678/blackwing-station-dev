"""BO3 map-specific gameplay and authored surface additions for the existing own-map pipeline."""
import json
import math
import re
from pathlib import Path

import numpy as np

import bo3_solid_map as S

HERE = Path(__file__).resolve().parent
DATA_ROOT = HERE.parent / 'data' / 'own_maps'


def vec(s):
    return [float(v) for v in s.split()[:3]]


def surface_additions(r):
    """Load an optional, validated manual-surface sidecar for this map.

    The sidecar only supplies authored collision carrier rows. It does not
    certify their runtime behavior, and absent sidecars leave other maps
    unchanged.
    """
    map_name = str((r or {}).get('map') or '')
    if not re.fullmatch(r'zm_[a-z0-9_]+', map_name):
        return {}
    path = DATA_ROOT / (map_name + '_surface_additions.json')
    if not path.is_file():
        return {}
    with path.open(encoding='utf-8-sig') as source:
        payload = json.load(source)
    if not isinstance(payload, dict) or payload.get('format') != 'blackwing_solid_map':
        raise ValueError(f'{path.name}: expected blackwing_solid_map format')
    if payload.get('map') != map_name:
        raise ValueError(f'{path.name}: map identifier does not match recipe')
    rows = payload.get('floors')
    if not isinstance(rows, list):
        raise ValueError(f'{path.name}: floors must be an array')
    clean = []
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != 7 or row[0] not in S.TILES:
            raise ValueError(f'{path.name}: floors[{index}] must be a 7-field supported carrier row')
        values = np.asarray(row[1:], dtype=float)
        if not np.isfinite(values).all():
            raise ValueError(f'{path.name}: floors[{index}] contains a non-finite value')
        clean.append([row[0], *(float(v) for v in values)])
    result = dict(payload)
    result['floors'] = clean
    validate_surface_additions(result)
    return result


def validate_surface_additions(payload):
    """Reject a manual-surface package whose declared budget or anchors do not match.

    This is an offline geometry/package check only. It does not certify engine
    collision, player movement, weapon purchase behavior, or live gameplay.
    """
    rows = payload.get('floors') or []
    budget = payload.get('collision_carrier_budget')
    if budget is not None:
        if not isinstance(budget, dict):
            raise ValueError('collision_carrier_budget must be an object')
        try:
            declared_count = int(budget['count'])
            cap = int(budget['reported_safety_cap'])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError('collision carrier budget needs integer count and reported_safety_cap') from exc
        if declared_count != len(rows):
            raise ValueError(f'collision carrier budget declares {declared_count}, found {len(rows)} floor carriers')
        if cap < 1 or declared_count > cap:
            raise ValueError(f'collision carrier count {declared_count} exceeds reported safety cap {cap}')
        if 'headroom' in budget and int(budget['headroom']) != cap - declared_count:
            raise ValueError('collision carrier budget headroom does not match cap minus count')

    lift = float(payload.get('lift_used_by_walk_checker', 5.0))
    for index, anchor in enumerate(payload.get('required_surface_anchors') or []):
        if not isinstance(anchor, dict) or not isinstance(anchor.get('pos'), list) or len(anchor['pos']) != 3:
            raise ValueError(f'required_surface_anchors[{index}] needs a three-value pos')
        point = np.asarray(anchor['pos'], dtype=float)
        if not np.isfinite(point).all():
            raise ValueError(f'required_surface_anchors[{index}] contains a non-finite position')
        if not any(_surface_contains(row, point, lift) for row in rows):
            label = anchor.get('id', index)
            raise ValueError(f'required surface anchor {label!r} is not covered by a floor carrier')
    return True


def _surface_contains(row, point, lift=5.0, tolerance=12.0):
    """Whether a foot/placement point lies on a carrier's top face in BO3 units."""
    kind, cx, cy, cz, pitch, yaw, roll = row
    width, depth, height = S.TILES[kind]
    rotation = S.matrix(pitch, yaw, roll)
    local = rotation.T @ (np.asarray(point, dtype=float) - np.asarray((cx, cy, cz + lift), dtype=float))
    return (abs(local[0]) <= width / 2.0 and abs(local[1]) <= depth / 2.0
            and abs(local[2] - height / 2.0) <= tolerance)


def _cells_for_surfaces(rows, origin, lift=5.0):
    """Rasterize authored carrier top faces into the existing BO3 floor guard."""
    origin = np.asarray(origin[:3], dtype=float)
    if origin.shape != (3,) or not np.isfinite(origin).all():
        raise ValueError('manual surface guard needs a finite three-value guard origin')
    cells = set()
    for row in rows:
        kind, cx, cy, cz, pitch, yaw, roll = row
        width, depth, height = S.TILES[kind]
        rotation = S.matrix(pitch, yaw, roll)
        normal = rotation[:, 2]
        if normal[2] <= 0.2:
            raise ValueError('manual floor carrier must have an upward-facing top surface')
        center = np.asarray((cx, cy, cz + lift), dtype=float)
        hx, hy, hz = width / 2.0, depth / 2.0, height / 2.0
        ex = abs(rotation[0, 0]) * hx + abs(rotation[0, 1]) * hy + abs(normal[0]) * (hz + lift)
        ey = abs(rotation[1, 0]) * hx + abs(rotation[1, 1]) * hy + abs(normal[1]) * (hz + lift)
        ix0 = math.floor((center[0] - ex - origin[0]) / S.CELL)
        ix1 = math.floor((center[0] + ex - origin[0]) / S.CELL)
        iy0 = math.floor((center[1] - ey - origin[1]) / S.CELL)
        iy1 = math.floor((center[1] + ey - origin[1]) / S.CELL)
        for ix in range(ix0, ix1 + 1):
            wx = origin[0] + (ix + 0.5) * S.CELL
            for iy in range(iy0, iy1 + 1):
                wy = origin[1] + (iy + 0.5) * S.CELL
                dx, dy = wx - center[0], wy - center[1]
                wz = center[2] + (hz - normal[0] * dx - normal[1] * dy) / normal[2]
                local = rotation.T @ np.asarray((dx, dy, wz - center[2]), dtype=float)
                if abs(local[0]) <= hx and abs(local[1]) <= hy:
                    iz = math.floor((wz - origin[2]) / S.VZ)
                    cells.add((ix, iy, iz))
    return cells


def merge_guard_rows(base_rows, extra_rows):
    """Merge guard entries by block and local cell without dropping old heights."""
    grouped = {}
    for row_index, row in enumerate(list(base_rows or []) + list(extra_rows or [])):
        if not isinstance(row, list) or len(row) != 3 or not isinstance(row[2], list):
            raise ValueError(f'guard row {row_index} must be [block_x, block_y, entries]')
        key = (int(row[0]), int(row[1]))
        block = grouped.setdefault(key, {})
        for entry in row[2]:
            parts = [int(value) for value in str(entry).split(',')]
            if not parts or not 0 <= parts[0] < 16 or (len(parts) - 1) % 2:
                raise ValueError(f'guard row {row_index} contains malformed entry {entry!r}')
            pairs = block.setdefault(parts[0], set())
            pairs.update(zip(parts[1::2], parts[2::2]))
    merged = []
    for (bx, by), cells in sorted(grouped.items()):
        entries = []
        for local, pairs in sorted(cells.items()):
            values = [str(local)]
            for height, depth in sorted(pairs):
                values.extend((str(height), str(depth)))
            entries.append(','.join(values))
        merged.append([bx, by, entries])
    return merged


def guard_rows(r, plan):
    """Return source guard rows plus cells for any authored floor carriers."""
    payload = surface_additions(r)
    rows = payload.get('floors', [])
    if not rows:
        return plan.get('guard', [])
    origin = plan.get('guard_box')
    if not isinstance(origin, list) or len(origin) < 3:
        raise ValueError('manual surface additions require the source plan guard_box')
    cells = _cells_for_surfaces(rows, origin[:3], float(payload.get('lift_used_by_walk_checker', 5.0)))
    extra = [[int(bx), int(by), entries] for (bx, by), entries in S.guard(cells).items()]
    return merge_guard_rows(plan.get('guard', []), extra)


def wall_buy_rows(r):
    """Return validated map-scoped custom wall-buy records with derived facing.

    The caller must still use a supported engine wall-buy path. Facing is
    derived toward the nearest authored walk stop when the source has no yaw;
    this is a build-time placement estimate, not live-verified presentation.
    """
    payload = surface_additions(r)
    rows = payload.get('wall_buys') or []
    if not rows:
        return []
    stops = payload.get('walk_stops') or []
    if not stops:
        raise ValueError('manual wall buys require walk_stops to derive an approach-facing direction')
    clean = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f'wall_buys[{index}] must be an object')
        key = row.get('weapon')
        display = str(row.get('display') or key or '')
        cost = row.get('cost')
        pos = row.get('pos')
        if not isinstance(key, str) or not re.fullmatch(r'[a-z0-9_]+', key):
            raise ValueError(f'wall_buys[{index}] has an invalid weapon key')
        if not isinstance(pos, list) or len(pos) != 3 or not np.isfinite(np.asarray(pos, dtype=float)).all():
            raise ValueError(f'wall_buys[{index}] needs a finite three-value pos')
        if not isinstance(cost, int) or cost <= 0:
            raise ValueError(f'wall_buys[{index}] needs a positive integer cost')
        if len(display) > 80 or any(ch in display for ch in '"\r\n'):
            raise ValueError(f'wall_buys[{index}] has an unsafe display name')
        if row.get('yaw') is not None:
            yaw = float(row['yaw'])
            if not math.isfinite(yaw):
                raise ValueError(f'wall_buys[{index}] yaw must be finite')
        else:
            candidates = [np.asarray(point, dtype=float) for point in stops
                          if isinstance(point, list) and len(point) == 3
                          and np.isfinite(np.asarray(point, dtype=float)).all()
                          and np.linalg.norm(np.asarray(point[:2], dtype=float) - np.asarray(pos[:2], dtype=float)) > 1.0]
            if not candidates:
                raise ValueError(f'wall_buys[{index}] has no distinct approach stop for facing')
            target = min(candidates, key=lambda point: np.linalg.norm(point[:2] - np.asarray(pos[:2], dtype=float)))
            delta = target[:2] - np.asarray(pos[:2], dtype=float)
            yaw = math.degrees(math.atan2(delta[1], delta[0])) % 360.0
        clean.append({**row, 'weapon': key, 'display': display, 'cost': cost,
                      'pos': [float(value) for value in pos], 'yaw': yaw})
    return clean


def barricade_rows(r):
    """Return validated visual board placements, separate from collision budgets."""
    payload = surface_additions(r)
    config = payload.get('barricades')
    if not config:
        return []
    if not isinstance(config, dict):
        raise ValueError('barricades must be an object')
    model = config.get('visual_model')
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9_]+', model):
        raise ValueError('barricades.visual_model must be a safe stock-model name')
    try:
        requested = int(config['requested_count'])
        source_count = int(config['source_verified_count'])
        heights = [int(v) for v in config['board_heights']]
        scale = float(config['scale'])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('barricade count, board_heights, and scale are required') from exc
    if requested < 1 or source_count < 0 or source_count > requested:
        raise ValueError('barricade counts are inconsistent')
    if not heights or any(h < 0 or h > 256 for h in heights) or not math.isfinite(scale) or scale <= 0:
        raise ValueError('barricade board heights or scale are invalid')
    rows = config.get('rows')
    if not isinstance(rows, list) or len(rows) != requested:
        raise ValueError(f'barricades requests {requested} rows but contains {len(rows) if isinstance(rows, list) else 0}')
    if sum(row.get('provenance') == 'source-backed' for row in rows if isinstance(row, dict)) != source_count:
        raise ValueError('barricade source_verified_count does not match row provenance')
    clean = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get('pos'), list) or len(row['pos']) != 3:
            raise ValueError(f'barricades.rows[{index}] needs a three-value pos')
        if not isinstance(row.get('inward_step'), list) or len(row['inward_step']) != 3:
            raise ValueError(f'barricades.rows[{index}] needs a three-value inward_step')
        pos = np.asarray(row['pos'], dtype=float)
        step = np.asarray(row['inward_step'], dtype=float)
        yaw = float(row.get('yaw'))
        if not np.isfinite(pos).all() or not np.isfinite(step).all() or not math.isfinite(yaw):
            raise ValueError(f'barricades.rows[{index}] contains non-finite geometry')
        clean.append({**row, 'model': model, 'pos': pos.tolist(), 'inward_step': step.tolist(),
                      'yaw': yaw, 'board_heights': heights, 'scale': scale})
    return clean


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
    out = surface_additions(r).get('floors', [])
    t = (r.get('extras') or {}).get('tele')
    if not t or not plan['floors']:
        return out
    P = np.array(plan['points'], float)
    F = [q for q in plan['floors'] if q[0] == 'C' and not any(round(float(v)) % 360 for v in q[4:7])][:400]
    if not F:
        return out
    off = np.median([q[3] - P[np.linalg.norm(P[:, :2] - (q[1], q[2]), axis=1).argmin()][2] for q in F])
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
        # HARVEST-STAMPEDE-112: BO3 Harvest has no hellhounds; its special round is The Stampede (map3 enemies.json)
        L.append('    level.bw_x_stamp = 1;' if r.get('map') == 'zm_harvest_feast' else '    level.bw_x_dogs = 1;')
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
