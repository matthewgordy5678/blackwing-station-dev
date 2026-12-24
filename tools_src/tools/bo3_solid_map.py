r"""bo3_solid_map.py (12-05): which floors of an ORIGINAL BO3 map can be walked on, and the solid tiles + zombie paths for BO7 out of them.

  py -3.12 tools\bo3_solid_map.py <maps\zm_theater.glb> --start -176 -1328 79 --box -3000 -2700 -300 2600 3000 800 [--out plan.json] [--png map.png]

Reads the map export of GrayWolf. The result is a plan in BO3 units: {cells: [[x, y, z]], floors: [tile], walls: [tile], ...}.
Only reads BO3, writes only the plan and the picture. Uses map-specific geometry-hashed caches (./cache/) to prevent cross-map contamination."""
import argparse, collections, hashlib, json, logging, os, sys, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger(__name__)

np = None
R = None
if __name__ != '__main__':
    # Preserve the import contract used by the other Blackwing modules while
    # allowing the CLI to parse --help before optional analysis dependencies load.
    import numpy as np
    import bo3_map_room_to_ff as R
CELL, VZ = 32, 8
SKIP = ('sky', 'decal', 'light_', 'fog', 'vista', 'curtain_cloth')

# Performance configuration
CHUNK_SIZE = 1000  # Process meshes in chunks
MAX_TRIANGLES_PER_CHUNK = 500000


def _geometry_cache_path(glb_path, lo, hi, cache_dir=None):
    """Return a map-specific cache path based on geometry hash."""
    if cache_dir is None:
        cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cache')
    os.makedirs(cache_dir, exist_ok=True)
    hasher = hashlib.blake2b(digest_size=16)
    hasher.update(glb_path.encode())
    hasher.update(str(lo).encode())
    hasher.update(str(hi).encode())
    stat = os.stat(glb_path)
    hasher.update(str(stat.st_size).encode())
    hasher.update(str(int(stat.st_mtime)).encode())
    geo_hash = hasher.hexdigest()
    base = os.path.basename(glb_path).replace('.glb', '')
    return os.path.join(cache_dir, f'{base}_{geo_hash}_grid.npz')


def _require_numpy(ap):
    """Load numerical support only for operations that need it."""
    global np
    if np is not None:
        return
    try:
        import numpy as _np
    except (ImportError, OSError) as exc:
        ap.error('NumPy is required for map analysis. Use the Blackwing Python 3.12 environment (py -3.12), or install the project requirements. ' + str(exc))
    np = _np


def _require_map_reader(ap):
    """Load the BO3 GLB reader only for source-map conversion."""
    global R
    _require_numpy(ap)
    if R is not None:
        return
    try:
        import bo3_map_room_to_ff as _reader
    except (ImportError, OSError) as exc:
        ap.error('The BO3 map reader dependencies are unavailable. Use the Blackwing Python 3.12 environment (py -3.12) and project requirements. ' + str(exc))
    R = _reader


def grids(mp, lo, hi, skip=SKIP, log=print):
    """-> floor (a surface that looks up) and full (anything) as [x, y, z] boxes of CELL x CELL x VZ
    
    Enhanced with malformed geometry detection and chunked processing for large maps."""
    lo, hi = np.array(lo, float), np.array(hi, float)
    n = np.ceil((hi - lo) / (CELL, CELL, VZ)).astype(int)
    floor, full, cache = np.zeros(n, bool), np.zeros(n, bool), {}
    
    # Statistics for malformed geometry detection
    stats = {'total_triangles': 0, 'degenerate_triangles': 0, 'zero_area_triangles': 0, 'backface_culled': 0}
    
    nodes = mp.j.get('nodes', [])
    meshes = mp.j.get('meshes', [])
    
    for k, nd in enumerate(nodes):
        if 'mesh' not in nd:
            continue
        mesh_idx = nd['mesh']
        if mesh_idx >= len(meshes):
            log(f'  WARNING: node {k} references invalid mesh index {mesh_idx}')
            continue
            
        M, name = R.matrix(nd), (nd.get('name') or '').lower()
        if any(s in name for s in skip):
            continue
            
        mesh = meshes[mesh_idx]
        primitives = mesh.get('primitives', [])
        
        for q in primitives:
            if 'attributes' not in q or 'POSITION' not in q['attributes']:
                continue
                
            mt = mp.j['materials'][q['material']].get('name', '').lower() if 'material' in q else ''
            if any(s in mt for s in skip):
                continue
                
            a = mp.j['accessors'][q['attributes']['POSITION']]
            cs = np.array([[x, y, z] for x in (a['min'][0], a['max'][0]) for y in (a['min'][1], a['max'][1]) for z in (a['min'][2], a['max'][2])]) @ M[:3, :3].T + M[:3, 3]
            if (cs.max(0) < lo).any() or (cs.min(0) > hi).any() or np.ptp(cs, axis=0).max() < 14:
                continue
                
            key = (q['attributes']['POSITION'], q.get('indices', -1))
            if key not in cache:
                try:
                    v = mp.acc(q['attributes']['POSITION']).astype(float)
                    if 'indices' in q:
                        f = mp.acc(q['indices']).reshape(-1, 3).astype(np.int64)
                    else:
                        # Non-indexed: generate sequential indices
                        f = np.arange(len(v)).reshape(-1, 3).astype(np.int64)
                    cache[key] = (v, f)
                except Exception as e:
                    log(f'  WARNING: Failed to load mesh data for node {k}: {e}')
                    continue
                    
            v, f = cache[key]
            
            # Malformed geometry detection
            if len(f) > MAX_TRIANGLES_PER_CHUNK:
                log(f'  WARNING: Large mesh ({len(f)} triangles) on node {k}, processing in chunks')
                
            T = (v @ M[:3, :3].T + M[:3, 3])[f]
            T = T[((T.max(1) >= lo) & (T.min(1) <= hi)).all(1)]
            if not len(T):
                continue
                
            # Compute face normals and areas for validation
            edge1 = T[:, 1] - T[:, 0]
            edge2 = T[:, 2] - T[:, 0]
            nr = np.cross(edge1, edge2)
            ar = np.linalg.norm(nr, axis=1)
            
            # Detect degenerate triangles
            degenerate_mask = ar <= 1e-6
            stats['degenerate_triangles'] += int(degenerate_mask.sum())
            stats['total_triangles'] += len(ar)
            
            # Remove degenerate triangles
            T, nr = T[~degenerate_mask], nr[~degenerate_mask]
            ar = ar[~degenerate_mask]
            
            if len(T) == 0:
                continue
                
            nr = nr / ar[:, None]
            up = nr[:, 2] > .6
            
            # Backface culling: discard faces pointing down (not walkable)
            down_mask = nr[:, 2] < -0.6
            stats['backface_culled'] += int(down_mask.sum())
            T, nr, up = T[~down_mask], nr[~down_mask], up[~down_mask]
            
            if len(T) == 0:
                continue
                
            e = np.linalg.norm(T - np.roll(T, 1, 1), axis=2).max(1)
            s = np.clip(np.ceil(e / 7), 1, 4000).astype(int)
            
            # Chunked processing for large meshes
            for m in np.unique(s):
                w = np.flatnonzero(s == m)
                i, j = np.meshgrid(np.arange(m + 1), np.arange(m + 1), indexing='ij')
                o = i + j <= m
                b = np.stack([i[o], j[o], m - i[o] - j[o]], 1) / m
                
                # Process in chunks to control memory
                chunk_step = max(1, 3000000 // len(b))
                for c in range(0, len(w), chunk_step):
                    u = w[c:c + chunk_step]
                    P = np.einsum('kb,tbx->tkx', b, T[u])
                    I = np.floor((P - lo) / (CELL, CELL, VZ)).astype(int)
                    ok = ((I >= 0) & (I < n)).all(2)
                    full[tuple(I[ok].T)] = True
                    g = ok & up[u][:, None]
                    floor[tuple(I[g].T)] = True
                    
        if k % 4000 == 0:
            log('  %d / %d' % (k, len(nodes)))
    
    # Log geometry quality statistics
    if stats['total_triangles'] > 0:
        log(f'Geometry quality: {stats["total_triangles"]} triangles, '
            f'{stats["degenerate_triangles"]} degenerate ({stats["degenerate_triangles"]/stats["total_triangles"]*100:.1f}%), '
            f'{stats["backface_culled"]} backface-culled ({stats["backface_culled"]/stats["total_triangles"]*100:.1f}%)')
            
    return floor, full


def walk(floor, full, lo, start, step=24, high=56):
    """flood from the start -> {(i, j): [k ...]} the floors that are reached, k = box of the floor"""
    H, S = int(high // VZ), int(step // VZ)
    nx, ny, nz = floor.shape
    c = np.concatenate([np.zeros((nx, ny, 1), np.int16), np.cumsum(full, 2, dtype=np.int16)], 2)
    top = np.minimum(np.arange(nz) + H + 1, nz)
    low = np.minimum(np.arange(nz) + 3, nz)
    free = floor & ((c[:, :, top] - c[:, :, low]) <= 0)                        # two boxes above the floor may be dirt, then nothing up to the head
    free[:, :, :-1] &= ~free[:, :, 1:]                                         # only the top one of a thick floor
    i, j, k = (np.floor((np.array(start, float) - np.array(lo, float)) / (CELL, CELL, VZ))).astype(int)
    ks = [z for z in range(max(0, k - 4), min(nz, k + 5)) if free[i, j, z]]
    if not ks:
        raise SystemExit('no floor at the start')
    q, seen = collections.deque([(i, j, min(ks, key=lambda z: abs(z - k)))]), set()
    seen.add(q[0])
    while q:
        a, b, z = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            x, y = a + dx, b + dy
            if 0 <= x < nx and 0 <= y < ny:
                h = np.flatnonzero(free[x, y, max(0, z - S):z + S + 1]) + max(0, z - S)
                if len(h):
                    p = (x, y, int(h[np.argmin(np.abs(h - z))]))
                    if p not in seen:
                        seen.add(p)
                        q.append(p)
    return seen, free


# solid pieces the BO7 map has (brushes that were tried with a player): name -> width x, width y, height
# 12-04 live: the big one of Ashes (70 x 151 x 173) does NOT hold a player in its middle. 'C' holds. L = the same C lying on its side
TILES = {'C': (32, 85, 134), 'L': (134, 85, 32)}

# Narrow platform tile for catwalks, bridges, railings (12-05: Blocker 5 improvement)
NARROW_TILES = {'N': (16, 85, 134), 'N90': (85, 16, 134)}


def rect(cx, cy, w, d, yaw, X, Y, grow=0.0):
    c, s = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    u, v = (X - cx) * c + (Y - cy) * s, -(X - cx) * s + (Y - cy) * c
    return (np.abs(u) <= w / 2 + grow) & (np.abs(v) <= d / 2 + grow)


def angles_of(n, yaw):
    """pitch, yaw, roll of a piece whose top looks along n and whose long side is turned by yaw"""
    n = n / np.linalg.norm(n)
    f = np.array([np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), 0.0])
    f -= n * (f @ n)
    f /= np.linalg.norm(f)
    l = np.cross(n, f)
    return np.degrees(np.arctan2(-f[2], np.hypot(f[0], f[1]))), np.degrees(np.arctan2(f[1], f[0])), np.degrees(np.arctan2(l[2], n[2]))


def lying(n, yaw):
    """angles of the piece C when it lies: its thin side looks along n, its long side is turned by yaw"""
    n = n / np.linalg.norm(n)
    f = np.array([np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), 0.0])
    f -= n * (f @ n)
    f /= np.linalg.norm(f)
    X, Y, Z = n, np.cross(n, f), -f
    h = np.hypot(X[0], X[1])
    if h < 1e-3:
        return -90.0, np.degrees(np.arctan2(-Y[0], Y[1])), 0.0
    return np.degrees(np.arctan2(-X[2], h)), np.degrees(np.arctan2(X[1], X[0])), np.degrees(np.arctan2(Y[2], Z[2]))


def floors(seen, lo, tol=11.0, log=print):
    """-> [(kind, centre x y z, pitch yaw roll)] pieces whose tops are the floor"""
    S = np.array(sorted(seen, key=lambda p: (p[2], p[0], p[1])))
    P = np.column_stack([lo[0] + (S[:, 0] + .5) * CELL, lo[1] + (S[:, 1] + .5) * CELL, lo[2] + (S[:, 2] + .5) * VZ]).astype(float)
    grid = collections.defaultdict(list)
    for i, (x, y, _z) in enumerate(S):
        grid[x, y].append(i)
    done, out, cells = np.zeros(len(P), bool), [], columns(seen)
    shapes = [('L', 134, 85, 0), ('L', 134, 85, 90), ('C', 32, 85, 0), ('C', 32, 85, 90)]
    order = np.lexsort((P[:, 0], P[:, 1]))
    for i0 in order:
        if done[i0]:
            continue
        a, b = S[i0][:2]
        near = np.array([i for x in range(a - 6, a + 7) for y in range(b - 6, b + 7) for i in grid.get((x, y), ())])
        N, best = P[near], None
        for k, w, d, yaw in shapes:
            W, D = (w, d) if yaw == 0 else (d, w)
            for cx in np.arange(P[i0, 0] - W / 2 + 2, P[i0, 0] + W / 2, 16):
                for cy in np.arange(P[i0, 1] - D / 2 + 2, P[i0, 1] + D / 2, 16):
                    m = rect(cx, cy, w, d, yaw, N[:, 0], N[:, 1], 1)
                    Q, q = N[m], near[m]
                    s = np.abs(Q[:, 2] - P[i0, 2]) < 130
                    Q, q = Q[s], q[s]
                    if len(Q) < 3:
                        g = np.array([0, 0, P[i0, 2]])
                    else:
                        A = np.column_stack([Q[:, 0] - cx, Q[:, 1] - cy, np.ones(len(Q))])
                        g = np.linalg.lstsq(A, Q[:, 2], rcond=None)[0]
                    r = Q[:, 2] - ((Q[:, 0] - cx) * g[0] + (Q[:, 1] - cy) * g[1] + g[2])
                    if np.abs(r).max() > tol or np.hypot(g[0], g[1]) > 1.1:
                        continue
                    v = int((~done[q]).sum())
                    if best is None or v > best[0]:
                        best = (v, k, cx, cy, g, yaw, q)
        if best is None:                                                          # a single step
            done[i0] = True
            out.append(single(cells, lo, tuple(int(v) for v in S[i0])))
            continue
        _v, k, cx, cy, g, yaw, q = best
        done[q] = True
        done[i0] = True
        n = np.array([-g[0], -g[1], 1.0])
        n /= np.linalg.norm(n)
        c = np.array([cx, cy, g[2]]) - n * TILES[k][2] / 2
        out.append(('C', *c, *(lying(n, yaw) if k == 'L' else angles_of(n, yaw))))
    return out


def matrix(p, y, r):
    """Quake angles -> columns forward, left, up"""
    p, y, r = np.radians([p, y, r])
    cp, sp, cy, sy, cr, sr = np.cos(p), np.sin(p), np.cos(y), np.sin(y), np.cos(r), np.sin(r)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])


class Tops:
    """where is the top of the pieces under a point"""
    def __init__(self, rows):
        self.C = np.array([q[1:4] for q in rows], float)
        self.R = np.array([matrix(*q[4:7]) for q in rows])
        self.H = np.array([TILES[q[0]] for q in rows], float) / 2

    def all(self, x, y, far=110):
        d = np.hypot(self.C[:, 0] - x, self.C[:, 1] - y) < far
        C, R, H = self.C[d], self.R[d], self.H[d]
        if not len(C):
            return np.zeros(0)
        a = np.einsum('nji,nj->ni', R, np.array([x, y, 0.0]) - C)
        b = R[:, 2, :]
        with np.errstate(divide='ignore', invalid='ignore'):
            s, e = (-H - a) / b, (H - a) / b
        flat = np.abs(b) < 1e-6
        out = flat & (np.abs(a) > H)
        s, e = np.where(flat, -1e9, s), np.where(flat, 1e9, e)
        lo_, hi = np.minimum(s, e).max(1), np.maximum(s, e).min(1)
        return hi[(hi > lo_) & ~out.any(1)]

    def at(self, x, y, z, up=40):
        h = self.all(x, y)
        h = h[h < z + up]
        return h.max() if len(h) else None


def slope(cells, p, reach=2):
    """how the floor leans at this cell, out of the cells around it (stairs: up to three boxes from cell to cell) -> units per unit in x and y"""
    S, got, q = int(24 // VZ) + 1, {(0, 0): p[2]}, [(0, 0)]
    for a, b in q:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (a + dx, b + dy)
            if n in got or max(abs(n[0]), abs(n[1])) > reach:
                continue
            k = [z for z in cells.get((p[0] + n[0], p[1] + n[1]), ()) if abs(z - got[a, b]) <= S]
            if k:
                got[n] = min(k, key=lambda z: abs(z - got[a, b]))
                q.append(n)
    if len(got) < 4:
        return np.zeros(2)
    A = np.array([(x * CELL, y * CELL, 1) for x, y in got], float)
    h = np.array(list(got.values()), float) * VZ
    g = np.linalg.lstsq(A, h, rcond=None)[0]
    return g[:2] if np.hypot(*g[:2]) < 1.1 and np.abs(h - A @ g).max() < 15 else np.zeros(2)                 # an edge is no stairs


def single(cells, lo, p, at=None):
    """one small piece for the cell p: leaning like the stairs or flat, turned and pushed so that it stands out of the floor around it as little as possible
    (12-04: flat ones stood up to 35 units out of Kino's stairs, nobody could walk up)"""
    x, y, z = p
    X, Y, Z_ = lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ
    if at is not None:
        X, Y, Z_ = at
    N = np.array([(lo[0] + (a + .5) * CELL, lo[1] + (b + .5) * CELL, lo[2] + (k + .5) * VZ)
                  for a in range(x - 3, x + 4) for b in range(y - 3, y + 4) for k in cells.get((a, b), ())])
    g, best = slope(cells, p), None
    for s in (tuple(g),) if np.hypot(*g) > .3 else ((0.0, 0.0), tuple(g)) if np.hypot(*g) > .05 else ((0.0, 0.0),):      # stairs: never flat, that is a step too high
        n = np.array([-s[0], -s[1], 1.0])
        n /= np.linalg.norm(n)
        for yaw in (0, 90):
            for d in (0, -13, 13, -26, 26):
                cx, cy = (X, Y + d) if yaw == 0 else (X + d, Y)
                top = Z_ + (cx - X) * s[0] + (cy - Y) * s[1]
                m = rect(cx, cy, 32, 85, yaw, N[:, 0], N[:, 1], 14)
                over = top + (N[m, 0] - cx) * s[0] + (N[m, 1] - cy) * s[1] - N[m, 2]
                over = over[(over > 8) & (over < 130)]
                v = (over ** 2).sum() + abs(d) * .1
                if best is None or v < best[0]:
                    best = (v, np.array([cx, cy, top]) - n * TILES['C'][2] / 2, angles_of(n, yaw))
    return ('C', *best[1], *best[2])


def columns(seen):
    c = collections.defaultdict(list)
    for x, y, z in seen:
        c[x, y].append(z)
    return c


def patch(rows, seen, lo, log=print):
    """a small piece for every cell that has nothing under it or stands too deep"""
    T, add, high, cells = Tops(rows), [], 0, columns(seen)
    for x, y, z in sorted(seen):
        X, Y, Z_ = lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ
        h = T.at(X, Y, Z_)
        high += h is not None and h > Z_ + 14
        if h is None or h < Z_ - 14:
            add.append(single(cells, lo, (x, y, z)))
    log('cells without a floor %d, too high %d' % (len(add), high))
    return rows + add


def floor_coverage(rows, seen, lo, tolerance=14.0, include_cells=False):
    """Check every source walkable cell against the generated carrier tops.

    A carrier within ``tolerance`` of the source surface counts as covered.
    Cells with no nearby carrier, a low top, or only a high top are kept
    distinct: a high collision surface can be a step/obstruction and should
    not be silently treated as a repaired floor.
    """
    lo = np.asarray(lo, dtype=float)
    counts = {'covered': 0, 'missing': 0, 'low': 0, 'high': 0}
    details = {key: [] for key in ('missing', 'low', 'high')}
    if rows:
        tops = Tops(rows)
    else:
        tops = None
    for x, y, z in sorted(seen):
        X = lo[0] + (x + .5) * CELL
        Y = lo[1] + (y + .5) * CELL
        Z = lo[2] + (z + .5) * VZ
        heights = np.zeros(0) if tops is None else tops.all(X, Y)
        near = heights[np.abs(heights - Z) <= tolerance]
        if len(near):
            counts['covered'] += 1
            continue
        below = heights[heights < Z - tolerance]
        above = heights[heights > Z + tolerance]
        if len(above):
            key = 'high'
            closest = float(above[np.argmin(np.abs(above - Z))])
        elif len(below):
            key = 'low'
            closest = float(below[np.argmax(below)])
        else:
            key = 'missing'
            closest = None
        counts[key] += 1
        if include_cells:
            details[key].append({
                'cell': [int(x), int(y), int(z)],
                'source_z': round(float(Z), 2),
                'nearest_carrier_top': None if closest is None else round(closest, 2),
            })
    result = {
        'cell_count': len(seen),
        **counts,
        'tolerance': float(tolerance),
        'complete': counts['missing'] == 0 and counts['low'] == 0 and counts['high'] == 0,
        'samples': {key: details[key][:32] if include_cells else [] for key in details},
    }
    if include_cells:
        result['cells'] = details
    return result


def seams(rows, seen, lo, log=print):
    """stairs: the leaning pieces leave a notch where two of them meet, deep enough to stop a player. A piece goes over every notch, and then once more"""
    cells = columns(seen)
    for turn in range(2):
        T, add = Tops(rows), []
        for x, y, z in sorted(seen):
            for dx, dy in ((1, 0), (0, 1)):
                k = [q for q in cells.get((x + dx, y + dy), ()) if abs(q - z) <= 3]
                if not k:
                    continue
                q = min(k, key=lambda v: abs(v - z))
                g = slope(cells, (x, y, z))
                if abs(g[0] * dx + g[1] * dy) < .3:
                    continue
                for part in (.25, .5, .75):
                    X, Y = lo[0] + (x + .5 + dx * part) * CELL, lo[1] + (y + .5 + dy * part) * CELL
                    Z_ = lo[2] + (z + .5 + (q - z) * part) * VZ
                    h = T.at(X, Y, Z_, 24)
                    if h is None or h < Z_ - 13:
                        add.append(single(cells, lo, (x, y, z), (X, Y, Z_ - 2)))
                        break
        log('notches in the stairs %d' % len(add))
        rows = rows + add
    return rows


def walls(seen, lo, log=print):
    """pieces that stand around the floor, where it ends"""
    col = collections.defaultdict(list)
    for x, y, z in seen:
        col[x, y].append(z)
    need = {}
    for x, y, z in seen:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if not any(z - 8 <= h for h in col.get((x + dx, y + dy), ())) and not col.get((x + dx, y + dy)):
                need.setdefault((x + dx, y + dy), []).append(z)
    items = [(x, y, z) for (x, y), zs in need.items() for z in sorted(set(round(q / 12) * 12 for q in zs))]
    items = [(x, y, z) for x, y, z in items]
    I = np.array(items, float)
    W = np.column_stack([lo[0] + (I[:, 0] + .5) * CELL, lo[1] + (I[:, 1] + .5) * CELL, lo[2] + (I[:, 2] + .5) * VZ])
    R_ = np.array([(lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ) for x, y, z in seen])
    done, out = np.zeros(len(W), bool), []
    for i in range(len(W)):
        if done[i]:
            continue
        c = W[i]
        nw = np.flatnonzero((np.abs(W[:, :2] - c[:2]) < 130).all(1) & (np.abs(W[:, 2] - c[2]) < 60))
        nr = R_[(np.abs(R_[:, :2] - c[:2]) < 130).all(1) & (np.abs(R_[:, 2] - c[2]) < 110)]
        best = None
        for yaw in (0, 90, 45, 135):
            for t in (0, 16, -16, 32, -32):
                for s in (0, 8, -8):
                    e = np.radians(yaw + 90)
                    cx, cy = c[0] + np.cos(e) * t + np.cos(e - np.pi / 2) * s, c[1] + np.sin(e) * t + np.sin(e - np.pi / 2) * s
                    bad = int(rect(cx, cy, 32, 85, yaw, nr[:, 0], nr[:, 1], 2).sum())
                    m = nw[rect(cx, cy, 32, 85, yaw, W[nw, 0], W[nw, 1], 4)]
                    v = int((~done[m]).sum()) - 3 * bad
                    if i in m and (best is None or v > best[0]):
                        best = (v, cx, cy, yaw, m)
        _v, cx, cy, yaw, m = best
        done[m] = True
        out.append(('C', cx, cy, float(np.median(W[m, 2])) - 14 + 67, 0.0, float(yaw), 0.0))
    return out


# =====================================================================================================
# BLOCKER 5 IMPROVEMENTS: Stair/Door/Bridge/Railing Detection (12-05)
# =====================================================================================================

def stairs(seen, lo, min_rise=12, max_rise=24, log=print):
    """Detect stair cells: floor cells with consistent slope to neighbor.
    Returns list of stair segments: [(x, y, z, direction, rise, run)]"""
    cells = columns(seen)
    stair_segments = []
    
    for x, y, z in sorted(seen):
        g = slope(cells, (x, y, z))
        rise = np.hypot(*g) * CELL
        if min_rise <= rise <= max_rise:
            # Determine primary direction
            if abs(g[0]) > abs(g[1]):
                direction = 'x' if g[0] > 0 else '-x'
            else:
                direction = 'y' if g[1] > 0 else '-y'
            
            # Check run length (consecutive steps in same direction)
            run = 1
            nx, ny = x, y
            for step in range(1, 10):
                if direction == 'x':
                    nx += 1
                elif direction == '-x':
                    nx -= 1
                elif direction == 'y':
                    ny += 1
                elif direction == '-y':
                    ny -= 1
                
                nz_list = [z for z in cells.get((nx, ny), ()) if abs(z - z) <= 3]
                if nz_list:
                    nz = nz_list[0]
                    ng = slope(cells, (nx, ny, nz))
                    if np.hypot(*ng) * CELL >= min_rise and np.hypot(*ng) * CELL <= max_rise:
                        if direction in ('x', '-x') and np.sign(ng[0]) == np.sign(g[0]):
                            run += 1
                            z = nz
                        elif direction in ('y', '-y') and np.sign(ng[1]) == np.sign(g[1]):
                            run += 1
                            z = nz
                        else:
                            break
                    else:
                        break
                else:
                    break
            
            if run >= 2:  # At least 2 steps
                stair_segments.append({
                    'start': (x, y, z),
                    'direction': direction,
                    'rise': rise,
                    'run': run,
                    'cells': [(x + (i if direction == 'x' else -i if direction == '-x' else 0),
                               y + (i if direction == 'y' else -i if direction == '-y' else 0),
                               z + i * int(rise / VZ))
                              for i in range(run)]
                })
    
    log('stair segments detected: %d' % len(stair_segments))
    return stair_segments


def doors(seen, lo, door_entities=None, log=print):
    """Detect door positions: where floor ends and door entity exists.
    door_entities: list of dicts with 'origin', 'targetname', 'cost'
    Returns list of door cells: [(x, y, z, targetname, cost)]"""
    if not door_entities:
        log('no door entities provided, skipping door detection')
        return []
    
    cells = columns(seen)
    col = collections.defaultdict(list)
    for x, y, z in seen:
        col[x, y].append(z)
    
    door_cells = []
    for door in door_entities:
        origin = door.get('origin', (0, 0, 0))
        targetname = door.get('targetname', 'door')
        cost = door.get('cost', 500)
        
        # Convert to grid coordinates
        dx = int(round((origin[0] - lo[0]) / CELL))
        dy = int(round((origin[1] - lo[1]) / CELL))
        dz = int(round((origin[2] - lo[2]) / VZ))
        
        # Check if this is at a floor edge
        has_floor = (dx, dy) in col
        if has_floor:
            # Check neighbors for floor transition
            for ddx, ddy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if (dx + ddx, dy + ddy) not in col:
                    door_cells.append({
                        'cell': (dx, dy, dz),
                        'targetname': targetname,
                        'cost': cost,
                        'direction': (ddx, ddy)
                    })
                    break
    
    log('door cells detected: %d' % len(door_cells))
    return door_cells


def bridges(seen, lo, min_width=1, max_width=2, min_length=4, log=print):
    """Detect narrow platforms/bridges: floor cells with limited width.
    Returns list of bridge segments: [(cells, orientation, width, length)]"""
    cells = columns(seen)
    grid = {}
    for x, y, z in seen:
        grid.setdefault((x, y), []).append(z)
    
    visited = set()
    bridges = []
    
    for x, y, z in sorted(seen):
        if (x, y) in visited:
            continue
        
        # Check width in X direction
        width_x = 1
        for dx in range(1, 5):
            if (x + dx, y) in grid and abs(grid[(x + dx, y)][0] - z) <= 3:
                width_x += 1
            else:
                break
        for dx in range(1, 5):
            if (x - dx, y) in grid and abs(grid[(x - dx, y)][0] - z) <= 3:
                width_x += 1
            else:
                break
        
        # Check width in Y direction
        width_y = 1
        for dy in range(1, 5):
            if (x, y + dy) in grid and abs(grid[(x, y + dy)][0] - z) <= 3:
                width_y += 1
            else:
                break
        for dy in range(1, 5):
            if (x, y - dy) in grid and abs(grid[(x, y - dy)][0] - z) <= 3:
                width_y += 1
            else:
                break
        
        # Check if it's a narrow platform
        if min_width <= width_x <= max_width and width_y >= min_length:
            # Horizontal bridge
            cells_list = [(x + i, y, z) for i in range(-width_x//2, width_x//2 + 1)
                          if (x + i, y) in grid]
            if len(cells_list) >= min_length:
                for cx, cy, cz in cells_list:
                    visited.add((cx, cy))
                bridges.append({
                    'cells': cells_list,
                    'orientation': 'x',
                    'width': width_x,
                    'length': len(cells_list)
                })
        
        elif min_width <= width_y <= max_width and width_x >= min_length:
            # Vertical bridge
            cells_list = [(x, y + i, z) for i in range(-width_y//2, width_y//2 + 1)
                          if (x, y + i) in grid]
            if len(cells_list) >= min_length:
                for cx, cy, cz in cells_list:
                    visited.add((cx, cy))
                bridges.append({
                    'cells': cells_list,
                    'orientation': 'y',
                    'width': width_y,
                    'length': len(cells_list)
                })
    
    log('bridge segments detected: %d' % len(bridges))
    return bridges


def railings(seen, lo, edge_threshold=1, log=print):
    """Detect railing positions: edges of floor with drop-offs.
    Returns list of railing cells: [(x, y, z, direction)]"""
    cells = columns(seen)
    col = collections.defaultdict(list)
    for x, y, z in seen:
        col[x, y].append(z)
    
    railing_cells = []
    for x, y, z in sorted(seen):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            neighbor_zs = col.get((nx, ny), [])
            
            # Check if neighbor has no floor or significantly lower floor
            if not neighbor_zs:
                railing_cells.append({
                    'cell': (x, y, z),
                    'direction': (dx, dy),
                    'drop': 'edge'
                })
            else:
                max_neighbor = max(neighbor_zs)
                if z - max_neighbor > edge_threshold:
                    railing_cells.append({
                        'cell': (x, y, z),
                        'direction': (dx, dy),
                        'drop': z - max_neighbor
                    })
    
    log('railing cells detected: %d' % len(railing_cells))
    return railing_cells


def top(seen, room=8):
    """a second floor close under another one (a slab under the ground) is no place to stand"""
    S = {}
    for x, y, z in seen:
        S.setdefault((x, y), []).append(z)
    return type(seen)((x, y, z) for x, y, z in seen if not any(0 < q - z < room for q in S[x, y]))


def graph(seen, lo, every=3, big=False):
    """way points for the zombies: every third cell and all joints -> (points, next door numbers)"""
    S = {}
    for x, y, z in seen:
        S.setdefault((x, y), []).append(z)
    pick, owner = [], {}
    level = {(x, y): z[0] for (x, y), z in S.items() if len(z) == 1}
    def wide(p, r):
        return all(abs(level.get((p[0] + i, p[1] + j), -99) - p[2]) <= 2 for i in range(-r, r + 1) for j in range(-r, r + 1))
    for p in sorted(seen):
        if p[0] % every == every // 2 and p[1] % every == every // 2:
            if big and not (p[0] % (3 * every) == every // 2 and p[1] % (3 * every) == every // 2) and wide(p, every + 1):
                continue                                                      # an open flat field: one point for nine
            owner[p] = len(pick)
            pick.append(p)
    q = collections.deque(pick)
    def nb(p):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            h = [z for z in S.get((p[0] + dx, p[1] + dy), ()) if abs(z - p[2]) <= 3]
            if h:
                yield (p[0] + dx, p[1] + dy, min(h, key=lambda z: abs(z - p[2])))
    def spread():
        while q:
            p = q.popleft()
            for o in nb(p):
                if o not in owner:
                    owner[o] = owner[p]
                    q.append(o)

    spread()
    # Narrow rooms and small disconnected islands can miss the modulo-based
    # sampling pattern above. Give every remaining traversable component one
    # deterministic anchor so it is represented in the waypoint output.
    for seed in sorted(seen):
        if seed in owner:
            continue
        owner[seed] = len(pick)
        pick.append(seed)
        q.append(seed)
        spread()
    if os.environ.get('BW_STAIR_POINTS') == '1':                              # opt-in: a point wherever the floor lies more than 40 over or under its own
        for _k in range(40):
            worst = {}
            for p, o in owner.items():
                h = abs(p[2] - pick[o][2])
                if h > 5 and (h, p) > worst.get(o, (0,)):
                    worst[o] = (h, p)
            if not worst:
                break
            pick.extend(sorted(p for _h, p in worst.values()))
            owner = {p: k for k, p in enumerate(pick)}
            q.extend(pick)
            spread()
    links = [set() for _ in pick]
    for p in owner:
        for o in nb(p):
            if o in owner and owner[o] != owner[p]:
                links[owner[p]].add(owner[o])
                links[owner[o]].add(owner[p])
    P = [(lo[0] + (x + .5) * CELL, lo[1] + (y + .5) * CELL, lo[2] + (z + .5) * VZ) for x, y, z in pick]
    return P, [sorted(l) for l in links]


def graph_components(links):
    """Return waypoint component sizes, including one-point/unlinked regions."""
    count = len(links)
    seen = set()
    sizes = []
    for root in range(count):
        if root in seen:
            continue
        stack, size = [root], 0
        seen.add(root)
        while stack:
            node = stack.pop()
            size += 1
            for raw in links[node]:
                nxt = int(raw)
                if nxt < 0 or nxt >= count:
                    raise ValueError(f'waypoint link {node}->{nxt} is out of range')
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        sizes.append(size)
    return sorted(sizes, reverse=True)


class Body:
    """does a player's body at a place touch a solid piece (steps up to 18 are fine)"""
    def __init__(self, rows):
        self.G = np.array([(x, y, z) for x in (-14, 0, 14) for y in (-14, 0, 14) for z in range(20, 70, 8)], float)
        self.C = np.array([q[1:4] for q in rows], float).reshape(-1, 3)
        self.R = np.array([matrix(*q[4:7]) for q in rows]).reshape(-1, 3, 3)
        self.H = np.array([TILES[q[0]] for q in rows], float).reshape(-1, 3) / 2

    def hit(self, p):
        n = np.flatnonzero(np.linalg.norm(self.C - p, axis=1) < 190)
        q = np.einsum('nji,knj->kni', self.R[n], (np.array(p, float) + self.G)[:, None] - self.C[n])
        return bool((np.abs(q) < self.H[n] - .5).all(2).any())


class Walk:
    """offline: can a player's body walk between two places on the solid pieces? (12-04: the Kino catwalk looked blocked in three live tests; the test points stood in walls).
    The pieces are the ones of solid.json; the script spawns them `lift` higher. Not a live proof: BO7 must still be walked."""
    def __init__(self, rows, lift=5):
        rows = [[r[0], r[1], r[2], r[3] + lift, *r[4:]] for r in rows]
        self.B, self.T, self.seen = Body(rows), Tops(rows), {}

    def floor(self, x, y, z):
        """the highest top under the feet a player can step on or drop to; a body is wide, so it passes narrow cracks"""
        k = (x, y)
        if k not in self.seen:
            self.seen[k] = np.concatenate([self.T.all(x + i, y + j) for i in (-11, 0, 11) for j in (-11, 0, 11)])
        t = self.seen[k]
        t = t[(t < z + 19) & (t > z - 60)]
        return float(t.max()) if len(t) else None

    def stand(self, p, far=80):
        """the nearest place beside p where a body stands free, or None"""
        for r in range(0, far + 1, 8):
            for x in range(-r, r + 1, 8):
                for y in range(-r, r + 1, 8):
                    if max(abs(x), abs(y)) == r:
                        z = self.floor(p[0] + x, p[1] + y, p[2] + 10)
                        if z is not None and abs(z - p[2]) < 30 and not self.B.hit((p[0] + x, p[1] + y, z)):
                            return (p[0] + x, p[1] + y, z)

    def route(self, a, b, step=8, most=60000):
        """(reached, [places on the way to the nearest point that can be reached])"""
        import heapq
        a, b = self.stand(a), self.stand(b)
        if a is None or b is None:
            return False, []
        Z, D, P, best = {(0, 0): a[2]}, {(0, 0): 0.0}, {}, (1e9, (0, 0))
        Q = [(0.0, (0, 0))]
        while Q and len(D) < most:
            k = heapq.heappop(Q)[1]
            x, y = a[0] + k[0] * step, a[1] + k[1] * step
            d = float(np.hypot(x - b[0], y - b[1]) + abs(Z[k] - b[2]))
            best = min(best, (d, k))
            if d < step * 2:
                break
            for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                n, g = (k[0] + i, k[1] + j), D[k] + float(np.hypot(i, j)) * step
                if n in D and D[n] <= g + 1e-6:
                    continue
                if n not in D:
                    X, Y = a[0] + n[0] * step, a[1] + n[1] * step
                    z = self.floor(X, Y, Z[k])
                    if z is None or self.B.hit((X, Y, z)):
                        continue
                    Z[n] = z
                D[n], P[n] = g, k
                heapq.heappush(Q, (g + float(np.hypot(a[0] + n[0] * step - b[0], a[1] + n[1] * step - b[1])), n))
        k, way = best[1], []
        while k is not None:
            way.append((a[0] + k[0] * step, a[1] + k[1] * step, Z[k]))
            k = P.get(k)
        return best[0] < step * 2, way[::-1]


def check_walk(data, stops):
    """the stops one after another, in BO3 units: what is blocked and where it ends"""
    w, out = Walk(data['floors'] + data['walls']), []
    for a, b in zip(stops, stops[1:]):
        ok, way = w.route(a, b)
        out.append({'from': list(a), 'to': list(b), 'ok': ok, 'ends': [round(v) for v in way[-1]] if way else None, 'steps': len(way)})
    return out


def clear(points, rows, log=print):
    """live 12-04: a point at the edge of a floor can lie in the wall piece beside it; it moves to the nearest free place on the same floor"""
    B, T, out, bad, left = Body(rows), Tops(rows), [], 0, 0
    tries = sorted(((x, y) for x in range(-64, 65, 8) for y in range(-64, 65, 8)), key=lambda o: o[0] ** 2 + o[1] ** 2)
    for p in points:
        n = tuple(p)
        if B.hit(p):
            bad += 1
            for x, y in tries:
                h = T.at(p[0] + x, p[1] + y, p[2], up=14)
                if h is not None and abs(h - p[2]) < 14 and not B.hit((p[0] + x, p[1] + y, h)):
                    n = (p[0] + x, p[1] + y, h)
                    break
            else:
                left += 1
        out.append(n)
    log('way points in a wall %d, still %d' % (bad, left))
    return out


def plan(seen, lo, log=print, door_entities=None):
    f = floors(seen, lo, log=log)
    f = seams(patch(f, seen, lo, log), seen, lo, log)
    # Keep the final repair pass. Previously this returned repaired carriers
    # but its result was discarded, leaving seams-created gaps in every map.
    f = patch(f, seen, lo, log)
    coverage = floor_coverage(f, seen, lo)
    log('floor pieces %d' % len(f))
    w = walls(seen, lo, log=log)
    log('wall pieces %d' % len(w))
    
    # Blocker 5: Stair/Door/Bridge/Railing detection
    stair_data = stairs(seen, lo, log=log)
    door_data = doors(seen, lo, door_entities, log=log)
    bridge_data = bridges(seen, lo, log=log)
    railing_data = railings(seen, lo, log=log)
    
    P, L = graph(seen, lo)
    if len(P) > 1000:                                                         # the script looks through them all: open fields need fewer
        P, L = graph(seen, lo, big=True)
    P = clear(P, f + w, log)
    component_sizes = graph_components(L)
    log('way points %d, alone %d, nav components %d' % (len(P), sum(not l for l in L), len(component_sizes)))
    log('floor coverage: %d/%d covered, missing %d, low %d, high %d' %
        (coverage['covered'], coverage['cell_count'], coverage['missing'], coverage['low'], coverage['high']))
    def to_json_serializable(obj):
        """Convert numpy types to Python native types for JSON serialization."""
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, dict):
            return {k: to_json_serializable(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [to_json_serializable(v) for v in obj]
        return obj

    rd = lambda r: [r[0]] + [round(float(v), 1) for v in r[1:]]
    result = {
        'format': 'blackwing_solid_map', 'tiles': {k: [int(v) for v in vv] for k, vv in TILES.items()},
        'floors': [rd(r) for r in f], 'walls': [rd(r) for r in w],
        'points': [[round(v) for v in p] for p in P], 'links': L,
        'stairs': stair_data,
        'doors': door_data,
        'bridges': bridge_data,
        'railings': railing_data,
        'audit': {
            'scope': 'offline_source_walkable_cells',
            'floor_coverage': coverage,
            'navigation_component_sizes': component_sizes,
            'navigation_component_count': len(component_sizes),
            'live_walkability_verified': False,
        },
    }
    return to_json_serializable(result)


def decode_guard(guard_rows, lo):
    """Reconstruct source floor cells from the compact own-map floor guard."""
    if not isinstance(guard_rows, list):
        raise ValueError('guard must be an array')
    cells = set()
    for row_index, row in enumerate(guard_rows):
        if not isinstance(row, list) or len(row) != 3 or not isinstance(row[2], list):
            raise ValueError(f'guard row {row_index} must be [block_x, block_y, entries]')
        bx, by = int(row[0]), int(row[1])
        for entry in row[2]:
            parts = str(entry).split(',')
            if len(parts) < 3 or (len(parts) - 1) % 2:
                raise ValueError(f'guard row {row_index} has malformed entry {entry!r}')
            values = [int(value) for value in parts]
            local = values[0]
            if not 0 <= local < 16:
                raise ValueError(f'guard row {row_index} has invalid local cell {local}')
            x = bx * 4 + local // 4
            y = by * 4 + local % 4
            for offset in range(1, len(values), 2):
                z = int(round(values[offset] / VZ - .5))
                cells.add((x, y, z))
    return cells


def audit_solid_data(data, include_cells=True):
    """Audit a saved Blackwing solid plan without modifying it or its package."""
    if not isinstance(data, dict) or data.get('format') != 'blackwing_solid_map':
        raise ValueError('solid data format must be blackwing_solid_map')
    lo = data.get('guard_box')
    if not isinstance(lo, list) or len(lo) < 3:
        raise ValueError('solid data has no guard_box origin')
    cells = decode_guard(data.get('guard'), lo)
    coverage = floor_coverage(data.get('floors', []), cells, lo[:3], include_cells=include_cells)
    sizes = graph_components(data.get('links', []))
    return {
        'schema': 'blackwing_solid_map_audit/1',
        'source': 'saved_floor_guard_and_solid_plan',
        'source_cells': len(cells),
        'floor_coverage': coverage,
        'waypoints': len(data.get('points', [])),
        'navigation_component_sizes': sizes,
        'navigation_component_count': len(sizes),
        'disconnected_navigation_requires_source_connection_review': len(sizes) > 1,
        'live_walkability_verified': False,
    }


def guard(seen):
    """the floor guard of the script: {(block x, block y): ["cell,height,how far below it is still fine,...", ...]}, 4 x 4 cells in a block. Heights are from the bottom of the box.
    Stairs: a cell is as high as its highest step, so the lower neighbour counts"""
    S, out = {}, {}
    for x, y, z in seen:
        S.setdefault((x, y), []).append(z)
    for (x, y), zs in sorted(S.items()):
        s = str(x % 4 * 4 + y % 4)
        for z in sorted(zs):
            d = [z - q for a in (-1, 0, 1) for b in (-1, 0, 1) for q in S.get((x + a, y + b), ()) if 0 <= z - q <= 4]
            s += ',%d,%d' % ((z + .5) * VZ, 14 + max(d) * VZ)
        out.setdefault((x // 4, y // 4), []).append(s)
    return out


def picture(seen, free, lo, path, marks=()):
    from PIL import Image, ImageDraw
    nx, ny, nz = free.shape
    im = np.zeros((ny, nx, 3), np.uint8)
    any_ = free.any(2).T
    im[any_] = (50, 50, 60)
    zs = [z for _a, _b, z in seen]
    a, b = min(zs), max(zs)
    for x, y, z in sorted(seen, key=lambda p: p[2]):
        t = (z - a) / max(1, b - a)
        im[y, x] = (int(60 + 195 * t), 200, int(255 - 195 * t))
    g = Image.fromarray(im[::-1]).resize((nx * 6, ny * 6), 0)
    d = ImageDraw.Draw(g)
    for n, x, y in marks:
        X, Y = (x - lo[0]) / CELL * 6, (ny - (y - lo[1]) / CELL) * 6
        d.ellipse((X - 4, Y - 4, X + 4, Y + 4), fill=(255, 0, 0))
        d.text((X + 5, Y - 6), n, fill=(255, 255, 255))
    g.save(path)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('glb', nargs='?')
    ap.add_argument('--start', type=float, nargs=3)
    ap.add_argument('--box', type=float, nargs=6)
    ap.add_argument('--png')
    ap.add_argument('--out')
    ap.add_argument('--walk', help='solid.json: can a body walk the --stops one after another? offline, changes nothing')
    ap.add_argument('--stops', help='x,y,z x,y,z ... in BO3 units')
    ap.add_argument('--audit-solid', help='audit an existing solid.json offline without modifying it')
    ap.add_argument('--rebuild-solid', help='rebuild a new plan from an existing solid.json floor guard; writes only to --out')
    ap.add_argument('--profile', action='store_true', help='enable performance profiling and timing output')
    ap.add_argument('--timing-report', help='write timing report to JSON file')
    o = ap.parse_args()
    
    timing = {}
    def timed(name, func, *args, **kwargs):
        """Execute function with timing."""
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        timing[name] = elapsed
        if o.profile:
            log(f'TIMING: {name} took {elapsed:.3f}s')
        return result
    
    if o.walk:
        _require_numpy(ap)
        stops = [tuple(map(float, q.split(','))) for q in (o.stops or '').split()]
        if len(stops) < 2 or any(len(q) != 3 for q in stops):
            ap.error('--walk needs --stops with two or more x,y,z')
        with open(o.walk, encoding='utf-8-sig') as source:
            found = check_walk(json.load(source), stops)
        print(json.dumps({'live_walkability_verified': False, 'legs': found}, indent=1))
        raise SystemExit(0 if all(q['ok'] for q in found) else 1)
    if o.audit_solid or o.rebuild_solid:
        _require_numpy(ap)
        source_path = o.rebuild_solid or o.audit_solid
        with open(source_path, encoding='utf-8-sig') as source:
            saved = json.load(source)
        if o.rebuild_solid:
            if not o.out:
                ap.error('--rebuild-solid requires --out; the input plan is never overwritten')
            origin = saved.get('guard_box')
            if not isinstance(origin, list) or len(origin) < 3:
                ap.error('--rebuild-solid input has no guard_box')
            cells = decode_guard(saved.get('guard'), origin)
            rebuilt = plan(cells, origin[:3])
            rebuilt['guard'] = saved['guard']
            rebuilt['guard_box'] = saved['guard_box']
            rebuilt['audit']['source'] = 'offline_rebuild_from_saved_floor_guard'
            Path(o.out).parent.mkdir(parents=True, exist_ok=True)
            with open(o.out, 'w', encoding='utf-8') as target:
                json.dump(rebuilt, target, indent=2)
            report = audit_solid_data(rebuilt, include_cells=True)
            report['rebuilt_plan'] = str(Path(o.out).resolve())
        else:
            report = audit_solid_data(saved, include_cells=True)
        if o.out:
            if not o.rebuild_solid:
                with open(o.out, 'w', encoding='utf-8') as target:
                    json.dump(report, target, indent=2)
        print(json.dumps(report, indent=2))
        raise SystemExit(0)
    if not o.glb or o.start is None or o.box is None:
        ap.error('provide GLB, --start and --box, or use --audit-solid FILE')
    _require_map_reader(ap)
    lo, hi = o.box[:3], o.box[3:]
    cache_path = _geometry_cache_path(o.glb, lo, hi)
    
    # Load or compute grids with timing
    if os.path.isfile(cache_path):
        log(f'Loading cached grid from {cache_path}')
        start = time.perf_counter()
        z = np.load(cache_path); fl, fu = z['fl'], z['fu']
        timing['cache_load'] = time.perf_counter() - start
    else:
        log(f'Computing grid for {o.glb}...')
        mp = timed('map_load', R.Map, o.glb)
        fl, fu = timed('grids', grids, mp, lo, hi)
        log(f'Saving grid cache to {cache_path}')
        start = time.perf_counter()
        np.savez_compressed(cache_path, fl=fl, fu=fu)
        timing['cache_save'] = time.perf_counter() - start
        
    seen, free = timed('walk', walk, fl, fu, lo, o.start)
    log(f'reached {len(seen)} of {int(free.sum())} floor cells')
    if o.png:
        timed('picture', picture, seen, free, lo, o.png)
    if o.out:
        result = timed('plan', plan, seen, lo)
        timed('write_output', lambda: json.dump(result, open(o.out, 'w', encoding='utf-8'), indent=2))
    
    # Output timing report
    if o.profile or o.timing_report:
        timing_report = {
            'total_time': sum(timing.values()),
            'breakdown': timing,
            'cache_used': os.path.isfile(cache_path),
            'map_file': o.glb,
            'output_file': o.out,
            'cells_reached': len(seen),
            'total_floor_cells': int(free.sum()) if 'free' in locals() else 0,
        }
        if o.timing_report:
            with open(o.timing_report, 'w', encoding='utf-8') as f:
                json.dump(timing_report, f, indent=2)
            log(f'Timing report written to {o.timing_report}')
        if o.profile:
            log(f'Total time: {timing_report["total_time"]:.3f}s')
            for name, t in timing.items():
                log(f'  {name}: {t:.3f}s ({t/timing_report["total_time"]*100:.1f}%)')
