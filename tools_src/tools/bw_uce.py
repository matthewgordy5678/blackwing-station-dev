"""bw_uce -- the Universal Automatic Conversion Engine: one map in, one validated conversion out.

This is the single driver that connects the stages that already exist in this project, in the order a
conversion actually needs them, with a checkpoint after each one and a fail-closed report at the end:

    preflight  the source export, the host zone and the machine are really there
    source     the map's own entities -> recipe (doors, perks, box, PaP, windows, start)   [bo3_own_map read]
    deps       every picture / model / host / script dependency, resolved or listed        [bw_uce_deps]
    materials  do the geometry's materials still carry their BO3 picture?                  [bw_uce_deps]
    solid      floors, walls and the navigation graph out of the geometry                  [bo3_own_map solid]
    nav        the graph is connected, doors are crossed, windows have a support point     [here + bw_converter_modules]
    place      where the map stands on the host, and the collision recipe that says so     [re/bw_map_recipe]
    collision  the map's own collision tile package                                        [bo3_own_map collision]
    script     the map's GSC data block (nav graph, doors, spawn, floor guard)             [bo3_own_map script]
    verify     an independent re-measurement of all of the above                           [bw_uce_verify]

Two tiers, because they carry different risks:
  OFFLINE tier  = preflight..script: reads the owner's BO3 export, writes only inside this engine's own
                  work folder, never runs the linker and never launches or installs anything.
  LIVE tier     = the zone build + the mod (look / things / sky / merge / pictures / mod). It runs the acts
                  linker and can cost hours of GPU, so it stays behind the project's session hold and the
                  owner's authorization and is NOT run here. `plan` prints the exact command for it.

    py -3.12 tools\\bw_uce.py status [map|all]
    py -3.12 tools\\bw_uce.py plan   <map>
    py -3.12 tools\\bw_uce.py run    <map> [--only S] [--through S] [--force] [--dry]
    py -3.12 tools\\bw_uce.py verify <map>
    py -3.12 tools\\bw_uce.py report <map>

Work folder: staged\\uce_v1_1213\\<map>\\  (checkpoint.json, out\\_own\\<map>\\*, recipes\\, collision\\, reports)
It never writes cod25, kronos\\mods, mods.json, the live _own recipes, data\\recipes, or another department's
staged work.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bw_uce_deps as DEPS                                 # noqa: E402

# UCE-1213: the work root can be moved to a drive with room for a heavy build. The project rule is "no heavy job
# below 15 GB free"; C: lives under that rule, D: does not. Set BW_UCE_ROOT (e.g. D:\zm_bo7_work\uce_v1_1213) and
# every stage writes there instead -- the engine still refuses a root inside cod25 or the live recipe tree.
ROOT = os.environ.get('BW_UCE_ROOT') or os.path.join(PROJECT, 'staged', 'uce_v1_1213')
HOST = 'zm_sat_firefly'
HOST_FF = r'C:/BO7 Kronos/cod25/zm_sat_firefly.ff'
OODLE = r'C:/BO7 Kronos/cod25/oo2core_8_win64.dll'
LIVE_OWN = r'E:\zm_bo7_custom_ff\_own'
FREE_GB_MIN = 8.0

STAGES = ('preflight', 'source', 'deps', 'resolve', 'materials', 'solid', 'nav', 'place', 'collision', 'script', 'native', 'repairs', 'verify')
LIVE_TIER = ('look', 'things', 'sky', 'merge', 'pictures', 'mod', 'perf')


# --------------------------------------------------------------------- util
def say(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    return h.hexdigest()


def jload(p, default=None):
    try:
        with open(p, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def jput(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1)
    # UCE-1213: Windows can hold a file open for a moment (indexer, antivirus, another lane reading it), and
    # os.replace then raises PermissionError. Retry briefly instead of failing a whole conversion for it.
    last = None
    for attempt in range(6):
        try:
            os.replace(tmp, p)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(0.15 * (attempt + 1))
    raise last


def work_of(map_name):
    return os.path.join(ROOT, map_name)


def own_of(work, map_name):
    return os.path.join(work, 'out', '_own', map_name)


def checkpoint(map_name):
    p = os.path.join(work_of(map_name), 'checkpoint.json')
    cp = jload(p)
    if not isinstance(cp, dict):
        cp = {}
    cp.setdefault('map', map_name)
    cp.setdefault('schema', 'blackwing.uce.checkpoint/1')
    cp.setdefault('stages', {})
    return cp


def save_checkpoint(map_name, cp):
    cp['updated'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    jput(os.path.join(work_of(map_name), 'checkpoint.json'), cp)


# ------------------------------------------------------------------- guards
def busy_processes():
    try:
        out = subprocess.run(['tasklist'], capture_output=True, text=True).stdout.lower()
    except Exception:
        return ['tasklist failed (treating the machine as busy)']
    return [n for n in ('cod25', 'kronoslauncher', 'acts.exe') if n in out]


def free_gb(path):
    try:
        drive = os.path.splitdrive(os.path.abspath(path))[0] + '\\'
        return shutil.disk_usage(drive).free / 2 ** 30
    except OSError:
        return 0.0


def guard(map_name):
    """reasons NOT to run a heavy stage (empty = allowed)."""
    why = []
    b = busy_processes()
    if b:
        why.append('running: ' + ', '.join(b) + ' (never build while BO7 or the linker is up)')
    g = free_gb(work_of(map_name))
    if g < FREE_GB_MIN:
        why.append('only %.1f GB free on the work drive (need %.0f)' % (g, FREE_GB_MIN))
    w = os.path.normcase(os.path.abspath(work_of(map_name)))
    if not w.startswith(os.path.normcase(os.path.abspath(ROOT))):
        why.append('work folder is outside the isolated staging root')
    game = os.path.normcase(os.path.abspath(r'C:\BO7 Kronos\cod25'))
    if w.startswith(game) or w.startswith(os.path.normcase(os.path.abspath(LIVE_OWN))):
        why.append('work folder points into the game or the live recipe tree')
    return why


# ------------------------------------------------------------------- stages
def _run_own_map(map_name, step, work, extra=()):
    """run one stage of the existing converter into THIS engine's isolated out folder."""
    cmd = [sys.executable, os.path.join(HERE, 'bo3_own_map.py'), map_name,
           '--step', step, '--out', os.path.join(work, 'out'), '--mods', os.path.join(work, 'mods')] + list(extra)
    say('$', ' '.join(cmd))
    t = time.time()
    # the converter must not touch the live recipe tree; --out does that, and the guard above proves the path
    p = subprocess.run(cmd, capture_output=True, text=True)
    tail = (p.stdout or '')[-3000:]
    if p.returncode:
        tail += (p.stderr or '')[-3000:]
    return {'argv': cmd, 'exit': p.returncode, 'seconds': round(time.time() - t, 1), 'output_tail': tail}


def stage_preflight(map_name, work, cp):
    sp = DEPS.source_paths(map_name)
    ev = {'export_dir': sp['export_dir'], 'glb': sp['glb'], 'ents': sp['ents'],
          'host_ff': HOST_FF, 'host_present': os.path.isfile(HOST_FF),
          'oodle': os.path.isfile(OODLE), 'free_gb': round(free_gb(work), 1),
          'busy': busy_processes()}
    ok = bool(sp['glb'] and os.path.isfile(sp['glb']) and sp['ents'] and os.path.isfile(sp['ents'])
              and ev['host_present'] and ev['oodle'])
    ev['ok'] = ok
    if not ok:
        ev['why'] = ('the map is not exported from BO3 yet (py -3.12 tools\\bo3_all_maps.py export %s)' % map_name
                     if not (sp['glb'] and os.path.isfile(sp['glb'])) else 'a required input is missing')
    return ev, ok


def stage_source(map_name, work, cp, force=False):
    rec_p = os.path.join(own_of(work, map_name), 'recipe.json')
    ev = {'recipe': rec_p}
    if os.path.isfile(rec_p) and not force:
        r = jload(rec_p, {})
        ev.update(reused=True, doors=len(r.get('doors') or []), props=len(r.get('props') or []),
                  start=r.get('start'), start_floor=r.get('start_floor'), title=r.get('title'))
        ev['sha256'] = _sha(rec_p)
        return ev, True
    live = os.path.join(LIVE_OWN, map_name, 'recipe.json')
    run = _run_own_map(map_name, 'read', work)
    ev['step'] = run
    if run['exit'] == 0 and os.path.isfile(rec_p):
        r = jload(rec_p, {})
        ev.update(source='re-derived from the BO3 export', doors=len(r.get('doors') or []),
                  props=len(r.get('props') or []), start=r.get('start'), start_floor=r.get('start_floor'),
                  title=r.get('title'), sha256=_sha(rec_p))
        return ev, True
    if os.path.isfile(live):
        # honest fallback: seed from the project's existing recipe, and say that is what happened
        os.makedirs(os.path.dirname(rec_p), exist_ok=True)
        shutil.copy2(live, rec_p)
        r = jload(rec_p, {})
        ev.update(source='seeded from the existing live recipe (the read step failed in this run)',
                  live_recipe=live, live_sha256=_sha(live), doors=len(r.get('doors') or []),
                  props=len(r.get('props') or []), sha256=_sha(rec_p))
        return ev, True
    ev['why'] = 'the read step failed and there is no existing recipe to seed from'
    return ev, False


def stage_deps(map_name, work, cp):
    rec = jload(os.path.join(own_of(work, map_name), 'recipe.json'), {})
    res = jload(os.path.join(work, 'dependency_resolution.json'))
    led = DEPS.dependency_ledger(map_name, rec, resolution=res, work=work)
    jput(os.path.join(work, 'dependencies.json'), led)
    ev = {'ledger': os.path.join(work, 'dependencies.json'), 'pictures': led.get('pictures'),
          'models': led.get('models'), 'unresolved_count': led['unresolved_count'],
          'resolved_count': led.get('resolved_count', 0),
          'resolution_used': bool(res),
          'unresolved_by_kind': dict(_count(led['unresolved'], 'kind'))}
    return ev, True


def _count(rows, key):
    out = {}
    for r in rows:
        out[r.get(key)] = out.get(r.get(key), 0) + 1
    return out


def stage_resolve(map_name, work, cp):
    """Decide every unresolved dependency this map has, and record the decision (bw_uce_resolve).

    A missing colour picture becomes a REAL picture of the same map, recorded in the substitution table the build
    already reads. A model GrayWolf did not export becomes either a BO7 model (recorded for the things step) or
    'covered by a registration the script makes anyway'. What cannot be decided stays visible as no_candidate.
    """
    import bw_uce_resolve as R
    rep = R.resolve(map_name, dry=False)
    jput(os.path.join(work, 'dependency_resolution.json'), rep)
    # the ledger must now show the decisions, so re-derive it with the resolution in hand
    rec = jload(os.path.join(own_of(work, map_name), 'recipe.json'), {})
    led = DEPS.dependency_ledger(map_name, rec, resolution=rep, work=work)
    jput(os.path.join(work, 'dependencies.json'), led)
    ev = {'counts': rep['counts'], 'applied': rep['applied'],
          'unresolved_after': led['unresolved_count'], 'resolved_after': led.get('resolved_count', 0),
          'no_candidate': [r['bo3_model'] for r in rep['models'] if r['state'] == 'no_candidate']
                         + [r['material'] for r in rep['pictures'] if r['state'] == 'no_candidate'],
          'report': os.path.join(work, 'dependency_resolution.json')}
    return ev, True


def stage_materials(map_name, work, cp):
    ma = DEPS.material_audit(map_name)
    jput(os.path.join(work, 'materials.json'), ma)
    ev = {k: ma.get(k) for k in ('materials_used', 'pictures', 'preserved_pct', 'usable_pct',
                                 'alpha_modes', 'techset_families', 'unresolved_count')}
    ev['ok'] = bool(ma.get('ok')) and ma.get('preserved_pct', 0) >= 60.0
    return ev, bool(ma.get('ok'))


def stage_solid(map_name, work, cp, force=False):
    solid_p = os.path.join(own_of(work, map_name), 'solid.json')
    ev = {'solid': solid_p}
    if os.path.isfile(solid_p) and not force:
        s = jload(solid_p, {})
        ev.update(reused=True, points=len(s.get('points') or []), floors=len(s.get('floors') or []),
                  walls=len(s.get('walls') or []), guard=len(s.get('guard') or []))
        return ev, True
    run = _run_own_map(map_name, 'solid', work)
    ev['step'] = run
    if run['exit'] != 0 or not os.path.isfile(solid_p):
        ev['why'] = 'the solid step failed; see step.output_tail'
        return ev, False
    s = jload(solid_p, {})
    ev.update(points=len(s.get('points') or []), links=len(s.get('links') or []),
              floors=len(s.get('floors') or []), walls=len(s.get('walls') or []),
              guard=len(s.get('guard') or []), schema=s.get('schema'), sha256=_sha(solid_p))
    return ev, True


def _add_door_support(P, links, x, y, z, al, reach=420, keep=2):
    """Add one waypoint standing IN a doorway that no existing link crosses, and link both sides to it.

    A door only stops a zombie when it shuts at least one waypoint (`level.bw_a_sh`): the engine marks the node and
    the path search will not expand through it. When no waypoint sits in the opening and no link crosses the plane,
    the door is decoration with a price. Placing a node in the opening gives the emitter's own catch something to
    find, so the door blocks without touching the emitter.

    `al` True: the opening runs along x, so the door's normal is y.
    Returns the new point index, or None when the two sides cannot both be found.
    """
    nx, ny = (0.0, 1.0) if al else (1.0, 0.0)
    zs = [p[2] for p in P if abs(p[0] - x) < reach and abs(p[1] - y) < reach and abs(p[2] - z) < 200]
    zz = round(sum(zs) / len(zs)) if zs else int(round(z))
    idx = len(P)
    P.append((int(round(x)), int(round(y)), zz))
    links.append([])
    for side in (-1, 1):
        cand = sorted(
            (( (p[0] - x) * nx + (p[1] - y) * ny ) * side, k)
            for k, p in enumerate(P[:-1])
            if ((p[0] - x) * nx + (p[1] - y) * ny) * side > 0
            and abs(p[2] - zz) < 160
            and math.hypot(p[0] - x, p[1] - y) < reach)
        near = [k for d, k in cand if d > 0][:keep]
        if not near:
            P.pop()
            links.pop()
            return None
        for k in near:
            if idx not in links[k]:
                links[k].append(idx)
            if k not in links[idx]:
                links[idx].append(k)
    return idx


def _floorless(P, solid, tol=60.0):
    """Waypoints the plan puts where no floor box stands under them.

    The collision builder's own walk test says "N of M points standing"; when N < M the surplus points are
    navigation nodes with nothing to stand on. They come from the solids grid, not from a repair, and a zombie
    pathing onto one is a zombie standing in air -- so they are found here first, by the same geometry.
    """
    rows = (solid.get('floors') or [])
    if not rows:
        return []
    tiles = solid.get('tiles') or {}
    out = []
    for i, (x, y, z) in enumerate(P):
        ok = False
        for r in rows:
            if not isinstance(r, list) or len(r) < 4:
                continue
            # a solid row is (kind, x, y, z, yaw, pitch, roll); the BOX SIZE comes from `tiles[kind]`,
            # which is what the collision builder uses. The row's 5th-7th values are angles, not sizes.
            kind, bx, by, bz = r[0], r[1], r[2], r[3]
            size = tiles.get(kind) or (32, 32, 8)
            sx, sy, sz = (list(size) + [8, 8, 8])[:3]
            if abs(x - bx) <= sx / 2 + 8 and abs(y - by) <= sy / 2 + 8 and abs(z - bz) <= max(tol, sz):
                ok = True
                break
        if not ok:
            out.append(i)
    return out


def _drop_points(P, links, drop):
    """Remove waypoints and re-index every link. Returns (P, links, kept_map)."""
    drop = set(drop)
    keep = [i for i in range(len(P)) if i not in drop]
    remap = {old: new for new, old in enumerate(keep)}
    P2 = [P[i] for i in keep]
    L2 = []
    for i in keep:
        L2.append(sorted({remap[j] for j in links[i] if j in remap and j != i}))
    return P2, L2, remap


def nav_unreachable(points, links, start, reach=None):
    """(start_index, distance, reachable, sorted unreachable indices) for a waypoint graph.

    Reusable on purpose: Giant, Kino, Nacht, Origins and Mustafar must all be judged the same way, and
    "unreachable" must always mean the same thing -- not reachable from where the player starts. It is
    NOT "not in the largest component": a map can have two large components and a spawn in the smaller
    one, and that failure would be invisible if the test were component size.
    """
    import bw_uce_verify as V
    k, d = V._near_point(points, start)
    reach = reach or V._reach
    r0 = reach(len(points), links, k)
    return k, d, r0, sorted(set(range(len(points))) - r0)


#: A step or a ramp is far below this; a storey is above it. Used only to CLASSIFY a gap, never to bridge it.
STOREY_GAP_MIN_DZ = 60.0
#: "The same place, one floor apart": how close in x/y two waypoints must be to count as stacked.
STOREY_GAP_XY_TOL = 40.0


def nav_storey_gaps(points, links, start, xy_tol=STOREY_GAP_XY_TOL, min_dz=STOREY_GAP_MIN_DZ):
    """Unreachable waypoints that sit directly above a reachable one: a missing floor transition.

    This is a REPORT, not a repair, and the difference is the whole point. The only link a tool could
    add here is vertical, and a vertical link of ~170 units is a fall, not a step: adding it would let
    zombies path straight through a floor. What it does instead is turn "N unreachable nodes" into
    "these two storeys do not connect, and here are the pairs".

    Returns (gaps, unpaired) where gaps is a list of dicts and unpaired lists unreachable indices that
    have no reachable waypoint above or below them -- those are genuinely detached, not a storey issue.
    """
    import math
    _k, _d, _r0, unreachable = nav_unreachable(points, links, start)
    reachable = [i for i in range(len(points)) if i not in set(unreachable)]
    gaps, unpaired = [], []
    for u in unreachable:
        ux, uy, uz = points[u]
        best, best_xy = None, None
        for r in reachable:
            rx, ry, _rz = points[r]
            xy = math.hypot(ux - rx, uy - ry)
            if best_xy is None or xy < best_xy:
                best, best_xy = r, xy
        if best is None or best_xy > xy_tol:
            unpaired.append(u)
            continue
        dz = uz - points[best][2]
        if abs(dz) < min_dz:
            unpaired.append(u)          # same place, same height, yet unreachable: a linking fault, not a storey
            continue
        gaps.append({
            'unreachable': u, 'reachable': best,
            'x': ux, 'y': uy,
            'z_upper': max(uz, points[best][2]), 'z_lower': min(uz, points[best][2]),
            'dz': round(abs(dz), 1), 'xy_offset': round(best_xy, 1),
        })
    gaps.sort(key=lambda g: (-g['dz'], g['unreachable']))
    return gaps, unpaired


def stage_nav(map_name, work, cp, repair=True):
    """the graph the solid step produced, measured -- and repaired where a door would otherwise stop nothing.

    The emitter, not this stage, decides a door's shut points; the repair only adds the waypoint the emitter's own
    catch needs. Everything is re-measured after the repair and both states are recorded.
    """
    own = own_of(work, map_name)
    rec_p = os.path.join(own, 'recipe.json')
    solid_p = os.path.join(own, 'solid.json')
    rec = jload(rec_p, {})
    solid = jload(solid_p, {})
    pts = [(int(p[0]), int(p[1]), int(p[2])) for p in (solid.get('points') or []) if len(p) >= 3]
    links = [list(l) for l in (solid.get('links') or [])]
    n = len(pts)
    ev = {'points': n}
    if not n:
        ev['why'] = 'no navigation points in the plan'
        return ev, False
    import bw_uce_verify as V
    import bo3_own_map_script as X
    start = rec.get('start') or [0, 0, 0]

    def measure(P, L):
        k, d, r0, unreachable = nav_unreachable(P, L, start)
        storey_gaps, unpaired = nav_storey_gaps(P, L, start)
        doors, empty = [], []
        for door in rec.get('doors') or []:
            got = None
            for oi, o in enumerate(door.get('openings') or []):
                x, y = o['pos']
                z = o['z'] if o.get('z') is not None else door['at'][0][2] - 30
                wide = o.get('hold') or o['width']     # as the emitter: the whole opening the closed door holds
                ins = X.door_cross_for(rec, P, L, x, y, z, wide, o.get('along') == 'x')
                if ins:
                    got = {'opening': oi, 'pts': sorted(ins)}
            (doors if got else empty).append(dict(door_id=door.get('id'), **(got or {})))
        comps = []
        left = set(range(len(P)))
        while left:                                   # an unconnected graph must say HOW it is split
            s0 = min(left)
            c = V._reach(len(P), L, s0)
            comps.append(len(c))
            left -= c
        # Which waypoints are NOT reachable from the spawn. The counts above say a map is split; only the
        # indices say WHERE, and a count nobody can act on is how "9 unreachable nodes" stays unfixed for
        # weeks. Recorded against the spawn, not against an arbitrary component seed, because "unreachable"
        # means unreachable from where the player starts.
        return {'nearest_point': k, 'spawn_distance': round(d, 1), 'reachable': len(r0),
                'components': sorted(comps, reverse=True)[:12], 'component_count': len(comps),
                'connected': len(r0) == len(P), 'isolated': sum(1 for l in L if not l),
                'unreachable_count': len(unreachable),
                'unreachable': unreachable[:512],
                'unreachable_truncated': len(unreachable) > 512,
                'storey_gap_count': len(storey_gaps),
                'storey_gaps': storey_gaps[:64],
                'unpaired_unreachable': unpaired[:64],
                'doors_crossed': len(doors), 'doors_without_crossing': [d0['door_id'] for d0 in empty],
                'door_pts': {d0['door_id']: d0.get('pts') for d0 in doors}}, empty

    before, empty = measure(pts, links)
    ev.update({'before': before})
    # waypoints with no floor under them: find them, and drop them only when the graph survives the loss
    # Waypoints with no floor under them. The COLLISION BUILDER owns this measurement (it walks the real box
    # set, including aprons and stair steps); a second implementation here disagreed with it by two orders of
    # magnitude, so this lane reports the builder's number and does not touch the graph on a guess. A map whose
    # builder report says N < M keeps its plan and FAILS the "every plan waypoint has floor under it" check.
    br = jload(os.path.join(work, 'collision', 'build_report.json'), {}) or {}
    ev['walk_points_standing'] = br.get('kino_walk_points_standing')
    ev['floorless_measurement'] = 'owned by the collision builder (bw_coll_build.stands_on); see build_report.json'
    repaired = []
    if repair and empty:
        for door in rec.get('doors') or []:
            if door.get('id') not in [d0['door_id'] for d0 in empty]:
                continue
            for o in door.get('openings') or []:
                x, y = o['pos']
                z = o['z'] if o.get('z') is not None else door['at'][0][2] - 30
                idx = _add_door_support(pts, links, x, y, z, o.get('along') == 'x')
                if idx is not None:
                    repaired.append({'door': door.get('id'), 'point': idx, 'at': list(pts[idx])})
                    break
        if repaired:
            solid['points'] = [list(p) for p in pts]
            solid['links'] = links
            solid.setdefault('repairs', []).append({'schema': 'blackwing.uce.nav_repair/1',
                                                    'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
                                                    'why': 'doors whose opening no waypoint link crossed',
                                                    'added': repaired})
            jput(solid_p, solid)
    after, empty2 = measure(pts, links)
    ev.update({'after': after, 'repaired': repaired,
               'still_without_crossing': [d0['door_id'] for d0 in empty2],
               'connected': after['connected'], 'isolated': after['isolated'],
               'spawn_distance': after['spawn_distance'], 'points': len(pts),
               'doors_crossed': after['doors_crossed']})
    # A BO3 map may legitimately have a nav island that only a scripted transport reaches (Ascension's lander pads,
    # Kino's small upper island). That is not a broken graph: the SPAWN component must be the map's main component,
    # every island is named with its size, and the verifier reports islands as a warning instead of a failure.
    comps = after.get('components') or []
    main = comps[0] if comps else 0
    ev['islands'] = comps[1:]
    ev['island_nodes'] = sum(comps[1:])
    ev['spawn_on_main_component'] = bool(comps) and after.get('reachable') == main
    ev['ok'] = ev['spawn_on_main_component'] and after['isolated'] == 0
    if ev['islands']:
        ev['note'] = ('%d nav island(s) of %d node(s) are not reachable on foot; BO3 reaches them by a scripted '
                      'transport (lander/teleporter) that this pipeline does not translate'
                      % (len(ev['islands']), ev['island_nodes']))
    ev['note'] = ('a door that shuts no waypoint is only a defect when a link crosses its opening; when nothing '
                  'crosses it, there is no path through for a zombie to use, and it is recorded rather than failed')
    jput(os.path.join(work, 'nav.json'), ev)
    return ev, bool(ev['ok'])


def _floor_fix(map_name, work, at):
    """Put every waypoint that stands on nothing onto the floor it is over, or drop it if it cannot stand.

    The collision builder's own ray test is the authority (bw_coll_build.stands_on over the boxes the builder
    builds). Reusing it means the plan and the package cannot disagree about what "standing" means. A point is
    snapped to the box top under it when that is within a sane drop; otherwise it is removed -- but only if the
    graph survives the loss. Everything is recorded under solid.json -> repairs.
    """
    solid_p = os.path.join(own_of(work, map_name), 'solid.json')
    solid = jload(solid_p, {})
    pts = [list(p) for p in (solid.get('points') or [])]
    links = [list(l) for l in (solid.get('links') or [])]
    if not pts or not at:
        return {'fixed': 0, 'why': 'no plan or no frame'}
    import sys as _s
    _s.path.insert(0, os.path.join(HERE, 're'))
    try:
        import own_map_collision_tiles as T
        import bw_coll_build as B
    except Exception as exc:
        return {'fixed': 0, 'why': 'the builder geometry could not be imported: %s' % exc}
    boxes = T.boxes_of(solid, tuple(at))
    bad = [i for i, p in enumerate(pts)
           if not B.stands_on(boxes, p[0] + at[0], p[1] + at[1], p[2] + at[2])]
    snapped, dropped = [], []
    for i in bad:
        x, y, z = pts[i][:3]
        g = B.ground_under(boxes, x + at[0], y + at[1], z + at[2])
        if g is not None and abs(g - z) <= 96:
            pts[i][2] = round(g, 1)
            if B.stands_on(boxes, x + at[0], y + at[1], pts[i][2] + at[2]):
                snapped.append({'point': i, 'from_z': z, 'to_z': pts[i][2]})
                continue
            pts[i][2] = z
    still = [i for i in bad if not B.stands_on(boxes, pts[i][0] + at[0], pts[i][1] + at[1], pts[i][2] + at[2])]
    if still:
        import bw_uce_verify as V
        # A point may only be dropped when its own neighbours stay connected to each other without it; otherwise
        # removing it would cut a route. This is a per-point test, so a map that legitimately has a transport
        # island does not lose the drop just because the island exists.
        drop = set()
        for i in still:
            nbrs = [j for j in links[i] if j != i]
            if len(nbrs) <= 1:
                drop.add(i)
                continue
            sub = {n: [m for m in links[n] if m in nbrs] for n in nbrs}
            seen = {nbrs[0]}
            stack = [nbrs[0]]
            while stack:
                v = stack.pop()
                for w in sub.get(v, []):
                    if w not in seen:
                        seen.add(w)
                        stack.append(w)
            if len(seen) == len(nbrs):
                drop.add(i)
        if drop:
            keep = [i for i in range(len(pts)) if i not in drop]
            remap = {o: n for n, o in enumerate(keep)}
            pts = [[pts[i][0], pts[i][1], pts[i][2]] for i in keep]
            links = [sorted({remap[j] for j in links[i] if j in remap and j != i}) for i in keep]
            dropped = sorted(drop)
    if snapped or dropped:
        solid['points'] = pts
        solid['links'] = links
        solid.setdefault('repairs', []).append({'schema': 'blackwing.uce.nav_repair/1',
                                                'at': time.strftime('%Y-%m-%dT%H:%M:%S'),
                                                'why': 'waypoints the collision ray test found standing on nothing',
                                                'snapped': snapped, 'dropped': dropped})
        jput(solid_p, solid)
    return {'found': len(bad), 'snapped': len(snapped), 'dropped': len(dropped),
            'left': len(bad) - len(snapped) - len(dropped), 'indices': bad[:20]}


def stage_place(map_name, work, cp):
    """where this map stands on the host -- derived, never guessed, and recorded with its source."""
    rec_p = os.path.join(own_of(work, map_name), 'recipe.json')
    rec = jload(rec_p, {})
    solid_p = os.path.join(own_of(work, map_name), 'solid.json')
    f = rec.get('floor_box')
    if not f or not os.path.isfile(solid_p):
        return {'why': 'solid/floor_box missing; the frame cannot be derived before the map has a footprint'}, False
    c = [round((f[0] + f[3]) / 2), round((f[1] + f[4]) / 2), round(float(rec.get('start_floor') or 0))]
    host = rec.get('host') or HOST

    existing = os.path.join(PROJECT, 'data', 'recipes', map_name + '.json')
    ev = {'centre': c, 'host': host}
    if os.path.isfile(existing):
        r = jload(existing, {})
        if isinstance(r.get('at'), list) and len(r['at']) == 3:
            os.makedirs(os.path.join(work, 'recipes'), exist_ok=True)
            out = os.path.join(work, 'recipes', map_name + '.json')
            jput(out, r)
            ev.update(source='existing verified recipe %s' % existing, at=r['at'], recipe=out,
                      slots=r.get('slots'), sha256=_sha(out))
            return ev, True

    # the emitter's own rule (tools/bo3_own_map_script.py stage()): ground placement when the map has a
    # measured spot on the host's ground, otherwise the floating stage.
    import bo3_own_map_script as X
    ground = (X.ground({'host': host, 'map': map_name}) or None)
    if ground:
        stage = (ground['x'], ground['y'], ground['ground_z'] + 2 - (f[2] - c[2]))
        ev['frame_source'] = 'ground placement %s' % os.path.join(PROJECT, 'data', 'own_map_ground.json')
    else:
        base = X.BASE[host]
        big = max(f[3] - f[0], f[4] - f[1]) > 4500
        stage = (base[0], base[1], base[2] + (X.HIGH if big else 0))
        ev['frame_source'] = 'floating stage BASE[%s] (no measured ground spot for this map)' % host
    at = [round(stage[i] - c[i], 1) for i in range(3)]
    ev.update(stage=list(stage), at=at)

    import sys as _s
    _s.path.insert(0, os.path.join(HERE, 're'))
    import bw_map_recipe as MR

    # A host only has a col_map slot for some cells. Harvest Feast covers 465/497/498 and zm_sat_firefly has no
    # slot for 465 or 498, so the first placement is refused -- correctly. Search nearby anchors instead of
    # failing: the smallest displacement whose covered cells ALL have a host slot, preferring cells no other
    # map's recipe already claims. The search is recorded, so the chosen anchor is reproducible.
    try:
        _pairs, host_cells = MR.host_cell_list(HOST_FF, OODLE)
    except SystemExit as exc:
        return {'why': 'the host col_map could not be read: %s' % exc}, False
    claimed = set()
    for d in (os.path.join(PROJECT, 'data', 'recipes'), os.path.join(work, 'recipes')):
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.endswith('.json') or fn.startswith('_') or fn.casefold() == (map_name + '.json').casefold():
                continue
            r = jload(os.path.join(d, fn), {}) or {}
            claimed |= {int(k) for k in (r.get('slots') or {}) if str(k).isdigit()}
    steps = [0, 512, -512, 1024, -1024, 2048, -2048, 4096, -4096, 8192, -8192]
    chosen, tried = None, []
    for dx in steps:
        for dy in steps:
            s2 = (stage[0] + dx, stage[1] + dy, stage[2])
            at2 = [round(s2[i] - c[i], 1) for i in range(3)]
            cells = MR.cells_covered(jload(solid_p, {}), at2)
            if not cells:
                continue
            ok = set(cells) <= set(host_cells)
            tried.append({'dx': dx, 'dy': dy, 'cells': sorted(cells), 'supported': ok})
            if ok:
                free = not (set(cells) & claimed)
                if chosen is None or (free and not chosen[3]):
                    chosen = (s2, at2, cells, free)
                if free or (dx == 0 and dy == 0):
                    pass
        if chosen and chosen[3]:
            break
    if chosen is None:
        return {'why': 'no anchor within 8192 units puts this map in cells the host has a slot for',
                'stage': list(stage), 'tried': tried[:12]}, False
    stage, at, cells, free = chosen
    ev.update(stage=list(stage), at=at, cells=sorted(cells), shares_cells_with_another_map=not free,
              anchor_search={'default_supported': bool(tried and tried[0].get('supported')),
                             'moved': {'dx': stage[0] - X.BASE[host][0], 'dy': stage[1] - X.BASE[host][1]},
                             'attempts': len(tried)})
    if not free:
        ev['note'] = ('this map shares host collision cells with another map; only one own map can be active at a '
                      'time on this host (Stock Mod Zones loads every zone naming it)')

    # the plan's waypoints must stand on the collision that is about to be built from this same frame
    ev['floor_fix'] = _floor_fix(map_name, work, at)
    built = MR.build(solid_p, HOST_FF, [float(v) for v in stage], map_name, OODLE, centre=[float(v) for v in c])
    out = os.path.join(work, 'recipes', map_name + '.json')
    built['_uce'] = {'frame_source': ev['frame_source'], 'centre': c, 'stage': list(stage),
                     'provisional': True,
                     'note': ('this frame was derived offline from the map footprint and the staging rule; '
                              'it becomes authoritative once the visible zones are built at the same stage, '
                              'and bo3_own_map.py step collision re-checks it against the installed script')}
    jput(out, built)
    ev.update(recipe=out, slots=built.get('slots'), cells=built.get('_derived', {}).get('cells_covered'),
              sha256=_sha(out), provisional=True)
    return ev, True


def collision_contract_for(recipe_path, out_dir):
    """Judge a built collision package against the shared contract.

    Kept out of the stage so it can be tested without building a whole map. Returns the contract's
    dict with two extra keys:
      host_source  -- whether the host came from the recipe, or the package was judged self-hosted
      host_tile_pairing_checked -- always False: the recipe carries no replaces_host_tile_hash, so the
                      host-tile / collision_tiles_off pairing rule cannot be exercised from here. It is
                      recorded so a pass is never read as covering it.
    Raises ImportError if the shared module is missing; the caller turns that into a refusal.
    """
    import bw_native_collision_contract as CC
    d = jload(recipe_path, {}) or {}
    host = os.path.splitext(os.path.basename(d.get('host_zone') or ''))[0]
    tiles = [{'cell_id': int(c), 'order_in_map': s} for c, s in (d.get('slots') or {}).items()]
    off = (jload(os.path.join(out_dir, 'mod.json'), {}) or {}).get('collision_tiles_off') or []
    check = CC.validate_collision_tiles_contract(host or CC.SELF_HOSTED, tiles, off)
    check['host_tile_pairing_checked'] = False
    check['host_source'] = 'recipe host_zone' if host else 'no host_zone: validated as self-hosted'
    return check


def stage_collision(map_name, work, cp):
    rec = os.path.join(work, 'recipes', map_name + '.json')
    if not os.path.isfile(rec):
        return {'why': 'no collision recipe from the place stage'}, False
    out = os.path.join(work, 'collision')
    # The Giant's verified repair, generated from THIS map's own plan: treads where a walk edge rises further than a
    # player can step. Nothing is copied from another map -- the boxes come from this plan, in this map's frame, and
    # the builder refuses any patch that lands in a cell the map does not occupy.
    extra = []
    ev = {}
    try:
        import bw_collision_auto as CA
        auto = CA.build(map_name, work, write=True)
        ev['collision_auto'] = {k: auto.get(k) for k in ('ok', 'edges', 'unclimbable', 'treads',
                                                         'refused_long_links', 'standing_before', 'guard_problems')}
        if auto.get('patches_file') and auto.get('treads'):
            extra = ['--collision-patches', auto['patches_file']]
    except Exception as exc:
        ev['collision_auto'] = {'ok': False, 'why': '%s: %s' % (type(exc).__name__, exc)}
    run = _run_own_map(map_name, 'collision', work, ['--collision-recipe', rec, '--collision-out', out] + extra)
    ev.update({'recipe': rec, 'out': out, 'step': run})
    ff = os.path.join(out, 'mod.ff')
    for _wait in range(20):                       # the builder can flush just after it returns; do not call that a failure
        if os.path.isfile(ff) or run['exit'] != 0:
            break
        time.sleep(0.15)
    if run['exit'] != 0 or not os.path.isfile(ff):
        ev['why'] = 'the collision step failed; see step.output_tail'
        return ev, False
    ev.update(package=ff, bytes=os.path.getsize(ff), sha256=_sha(ff),
              at=(jload(rec, {}).get('at')), slots=(jload(rec, {}).get('slots')))

    # The shared native collision contract (tools\bw_native_collision_contract.py). Every lane runs the
    # same rules, so a package is judged here exactly as the native builder will judge it later. A map
    # with no host_zone is a native, self-hosted map -- the direction the Extinction work needs -- and
    # is validated under that profile rather than being rejected for lacking a stock host.
    try:
        check = collision_contract_for(rec, out)
    except ImportError as exc:
        ev['collision_contract'] = {'ok': False, 'why': 'module missing: %s' % exc}
        ev['why'] = ('tools\\bw_native_collision_contract.py is missing; refusing to ship a collision '
                     'package that no shared contract can judge')
        return ev, False
    ev['collision_contract'] = check
    if not check['ok']:
        ev['why'] = 'the collision contract refused this package: ' + '; '.join(check['errors'])
        return ev, False
    return ev, True


def stage_script(map_name, work, cp):
    gsc = os.path.join(own_of(work, map_name), 'data.gsc')
    run = _run_own_map(map_name, 'script', work)
    ev = {'step': run, 'script': gsc}
    if run['exit'] != 0 or not os.path.isfile(gsc):
        ev['why'] = 'the script step failed; see step.output_tail'
        return ev, False
    t = open(gsc, encoding='utf-8', errors='replace').read()
    ev.update(bytes=os.path.getsize(gsc), sha256=_sha(gsc), point_rows=t.count('bw_a_pt('),
              has_start='level.bw_m_start' in t, has_guard=('bw_f_row(' in t or 'bw_m_guard' in t),
              doors=t.count('bw_kib_door('))
    return ev, True


def stage_native(map_name, work, cp):
    """Registration: the map's own zone set, renamed so it loads by its OWN name instead of the shared host.

    The hybrid route puts every converted map above one stock map (`zm_sat_firefly`) and then chooses between them by
    editing mods.json -- one map at a time. This stage removes that: it renames a stock template's complete zone set
    (`<map>.ff`, `srv_`, `techsets_`, `ww_`, `eng_`, `ens_`) so every world asset and the level script are named for
    the map itself, and writes the `own_map` mod.json that makes Stock Mod Zones add the map to its game mode's map
    table. Two maps registered this way coexist in one install and one menu, with no switching.

    What this does NOT do yet, and says so in its evidence: the zones still hold the template's WORLD. Our own content
    has to be packed into those zones (or loaded as that map's own `zone_maps`) before the map looks like the map.
    """
    import sys as _sys
    _re = os.path.join(os.path.dirname(os.path.abspath(__file__)), 're')
    if _re not in _sys.path:
        _sys.path.insert(0, _re)
    import bo7_native_map as NM
    cfg = jload(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             'data', 'native_names.json'), {}) or {}
    ent = cfg.get(map_name) or {}
    name = ent.get('name') or ('zm_' + (map_name[3:] if map_name.startswith('zm_') else map_name))
    template = ent.get('template') or 'zm_sat_ruby'
    display = ent.get('display') or map_name
    cod25 = os.path.dirname(HOST_FF.replace('/', os.sep))       # the cod25 root that holds the stock zones
    out = os.path.join(work, 'native')
    if os.path.isdir(os.path.join(out, 'map')) and os.listdir(os.path.join(out, 'map')):
        os.replace(out, out + '.previous_' + time.strftime('%Y%m%d_%H%M%S'))
    os.makedirs(out, exist_ok=True)
    try:
        rep = NM.build(template, name, cod25, out, display=display, log=lambda *a: None)
    except Exception as exc:                                    # noqa: BLE001
        return {'why': '%s: %s' % (type(exc).__name__, exc), 'name': name, 'template': template}, False
    zones = rep.get('zones') or []
    bad = [z['zone'] for z in zones if not z.get('checks_ok')]
    ev = {'name': name, 'display': display, 'template': template, 'out': out,
          'zones': [z['zone'] for z in zones], 'zone_count': len(zones),
          'bytes': sum(z.get('bytes') or 0 for z in zones),
          'assets_renamed': sum(sum(v for v in (z.get('renamed') or {}).values() if isinstance(v, int)) for z in zones),
          'checks_failed': bad,
          'mod_json': os.path.join(out, 'mod.json'),
          'report': os.path.join(out, 'build_report.json'),
          'left_for_content': 'the zones carry the TEMPLATE world; our geometry is not packed into them yet',
          'menu': 'needs a menu entry for the new map name (BO7 lists playlist rows only)'}
    return ev, bool(zones) and not bad


def stage_verify(map_name, work, cp):
    import bw_uce_verify as V
    r = V.verify(work, map_name, DEPS.source_paths(map_name))
    jput(os.path.join(work, 'validation.json'), r)
    return r, r['verdict'] != 'FAIL'


def stage_repairs(map_name, work, cp):
    """The Giant's verified repairs, applied to this map automatically instead of by hand.

    Three repairs were worked out on The Giant and are data-driven, so every later conversion gets them:
      * multi-spawn: the map's own start spots + facing, instead of one spot for everyone
        (bw_converter_modules.spawn_block; z comes from the source floor, not each spot's own z);
      * GobbleGum machines: a gum prop with no BO3 vending model used to emit nothing at all
        (bw_converter_modules.gum_rows);
      * frag wall-buys: the row used to be missing or carry the wrong arity
        (bw_converter_modules.frag_rows, and the arity is read from the engine that will assemble the mod).

    Nothing is written into the live recipe tree: the fields go into this run's recipe, and a ready-to-apply
    patch for the live recipe is written beside the report.
    """
    own = own_of(work, map_name)
    rec_p = os.path.join(own, 'recipe.json')
    solid_p = os.path.join(own, 'solid.json')
    rec = jload(rec_p, {})
    solid = jload(solid_p, {})
    if not rec or not solid:
        return {'why': 'recipe/solid missing'}, False
    f = rec.get('floor_box')
    if not f:
        return {'why': 'no floor_box: the frame is unknown before the solid step'}, False
    c = [round((f[0] + f[3]) / 2), round((f[1] + f[4]) / 2), round(float(rec.get('start_floor') or 0))]
    ev = {'centre': c, 'applied': [], 'no_op': []}
    import bw_converter_modules as CM

    # which wallfrag form the assembling engine declares (a guessed arity sells nothing)
    engine_src = os.path.join(HERE, 'own_map', 'engine.gsc')
    arity = 4
    if os.path.isfile(engine_src):
        m = None
        for line in open(engine_src, encoding='utf-8', errors='replace'):
            if line.startswith('bw_kib_wallfrag('):
                m = line[line.index('(') + 1:line.rindex(')')]
                break
        if m is not None:
            arity = len([x for x in m.split(',') if x.strip()])
    ev['wallfrag_arity'] = arity
    ev['wallfrag_engine'] = engine_src

    fields = {}
    # ---- multi-spawn --------------------------------------------------------
    starts = [s for s in (rec.get('starts') or []) if isinstance(s, (list, tuple)) and len(s) >= 3][:8]
    if len(starts) > 1:
        fields['starts'] = [[round(s[0] - c[0], 1), round(s[1] - c[1], 1), round(rec['start_floor'] - c[2], 1)] for s in starts]
        if rec.get('start_yaw') is not None:
            fields['start_yaw'] = round(float(rec['start_yaw']), 1)
        fields['starts_comment'] = ('UCE-REPAIRS-1213: %d source start spots (bw_converter_modules.spawn_block)' % len(starts))
        ev['applied'].append({'repair': 'multi-spawn', 'spots': len(starts), 'yaw': fields.get('start_yaw')})
    else:
        ev['no_op'].append({'repair': 'multi-spawn', 'why': 'the source has %d start spot(s)' % len(starts)})

    # ---- GobbleGum machines -------------------------------------------------
    props = rec.get('props') or []
    gum = [p for p in props if p.get('kind') == 'gum' and p.get('floor') is not None]
    if gum:
        fields['gum_rows'] = [{'pos': [round(p['pos'][0] - c[0], 1), round(p['pos'][1] - c[1], 1), round(p['floor'] - c[2], 1)]} for p in gum]
        ev['applied'].append({'repair': 'gobblegum machines', 'machines': len(gum)})
    else:
        ev['no_op'].append({'repair': 'gobblegum machines', 'why': 'no gum prop with a floor in the source'})

    # ---- frag wall-buys -----------------------------------------------------
    frag = [p for p in props if p.get('kind') == 'wallbuy' and 'frag' in str(p.get('what')) and p.get('floor') is not None]
    if frag:
        fields['wallfrag_rows'] = [{'pos': [round(p['pos'][0] - c[0], 1), round(p['pos'][1] - c[1], 1), round(p['floor'] - c[2], 1)],
                                    'yaw': p.get('yaw') or p.get('front') or 0, 'cost': CM.FRAG_PRICE,
                                    'weapon': CM.FRAG_WEAPON} for p in frag]
        fields['wallfrag_arity'] = arity
        ev['applied'].append({'repair': 'frag wall-buys', 'slots': len(frag), 'arity': arity})
    else:
        ev['no_op'].append({'repair': 'frag wall-buys', 'why': 'no frag wall-buy prop with a floor in the source'})

    # ---- prove the fields produce exactly the rows the source asks for ------
    data_p = os.path.join(own, 'data.gsc')
    ev['bw_script'] = fields
    if os.path.isfile(data_p):
        try:
            import own_map_fields as F
            before = open(data_p, encoding='utf-8', errors='replace').read()
            after = F.apply(before, 0, fields)
            added = [l for l in after.split('\n') if l not in before.split('\n')]
            ev['injection'] = {'added_lines': len(added),
                               'gum_rows': sum('bw_kib_machine("gum"' in l for l in added),
                               'wallfrag_rows': sum('bw_kib_wallfrag(' in l for l in added),
                               'spawn_rows': sum('bw_m_starts' in l for l in added),
                               'sample': added[:6]}
            want = (len(fields.get('gum_rows') or []), len(fields.get('wallfrag_rows') or []), len(fields.get('starts') or []))
            got = (ev['injection']['gum_rows'], ev['injection']['wallfrag_rows'],
                   sum('bw_m_starts[level.bw_m_starts.size]' in l for l in added))
            ev['injection']['matches_source'] = got == want
            ev['injection']['want'] = want
            ev['injection']['got'] = got
        except Exception as exc:
            ev['injection'] = {'error': str(exc)}

    # ---- the same fields, as a patch for the LIVE recipe --------------------
    patch = os.path.join(work, 'repairs', 'bw_script.%s.json' % map_name)
    jput(patch, {'map': map_name, 'schema': 'blackwing.uce.recipe_patch/1',
                 'target': os.path.join(LIVE_OWN, map_name, 'recipe.json'),
                 'set': {'bw_script': fields},
                 'why': ('the per-map build reads recipe.json bw_script fields; applying this patch is a write into the '
                         'live recipe tree and is left to the owner / the integrating agent'),
                 'apply': 'merge "bw_script" into %s' % os.path.join(LIVE_OWN, map_name, 'recipe.json')})
    ev['patch'] = patch

    # the work-tree recipe carries the fields, so a build made from this run already has the repairs
    before = dict(rec.get('bw_script') or {})
    rec['bw_script'] = dict(before, **fields)
    # write only when something actually changed: the recipe is an input to the stages before this one, and a
    # needless rewrite would invalidate their cache keys on every run.
    if rec['bw_script'] != before or not os.path.isfile(rec_p):
        jput(rec_p, rec)
    ev['work_recipe_updated'] = rec_p
    ev['recipe_rewritten'] = rec['bw_script'] != before
    ok = bool(ev['applied']) and ev.get('injection', {}).get('matches_source', True)
    return ev, ok


STAGE_FN = {'preflight': stage_preflight, 'source': stage_source, 'deps': stage_deps,
            'resolve': stage_resolve, 'materials': stage_materials, 'solid': stage_solid, 'nav': stage_nav,
            'place': stage_place, 'collision': stage_collision, 'script': stage_script,
            'native': stage_native, 'repairs': stage_repairs, 'verify': stage_verify}


# ---------------------------------------------------------------------- run
_RESOLUTION_INPUTS = ('glb', 'materials_sidecar', 'ents', 'recipe', 'texture_subs',
                      'model_subs', 'sub_decisions', 'model_index', 'live_recipe')
STAGE_INPUTS = {
    'source': ('glb', 'ents'),
    'deps': _RESOLUTION_INPUTS + ('resolution',),
    'resolve': _RESOLUTION_INPUTS,
    'materials': ('glb', 'materials_sidecar', 'texture_subs'),
    'solid': ('glb', 'recipe'),
    'nav': ('solid',),
    'place': ('solid', 'recipe', 'placement_input', 'ground', 'host_ff', 'oodle'),
    'collision': ('solid', 'recipe', 'collision_recipe', 'host_ff', 'oodle'),
    'script': ('solid', 'recipe'),
    'native': ('recipe', 'solid'),
    'repairs': ('recipe', 'script'),
    'verify': _RESOLUTION_INPUTS + ('collision_recipe', 'solid', 'script', 'collision', 'deps', 'resolution', 'materials'),
}
STAGE_OUTPUTS = {
    'source': ('recipe',), 'deps': ('deps',), 'resolve': ('resolution', 'deps'), 'materials': ('materials',),
    'solid': ('solid',), 'nav': ('solid',), 'place': ('collision_recipe',), 'collision': ('collision',),
    'script': ('script',), 'native': ('native',), 'repairs': ('recipe',), 'verify': ('validation',),
}


def _artifact_paths(map_name, work, kinds):
    own = own_of(work, map_name)
    src = DEPS.source_paths(map_name)
    table = {
        'glb': src.get('glb'), 'ents': src.get('ents'), 'materials_sidecar': src.get('materials'),
        'recipe': os.path.join(own, 'recipe.json'), 'solid': os.path.join(own, 'solid.json'),
        'script': os.path.join(own, 'data.gsc'), 'deps': os.path.join(work, 'dependencies.json'),
        'resolution': os.path.join(work, 'dependency_resolution.json'),
        'materials': os.path.join(work, 'materials.json'),
        'texture_subs': os.path.join(PROJECT, 'data', 'own_map_texture_subs.json'),
        'model_subs': os.path.join(PROJECT, 'data', 'own_map_model_subs.json'),
        'sub_decisions': os.path.join(PROJECT, 'data', 'own_map_substitution_decisions.json'),
        'model_index': os.path.join(PROJECT, 'data', 'asset_hub_bo7_index.json'),
        'live_recipe': os.path.join(LIVE_OWN, map_name, 'recipe.json'),
        'host_ff': HOST_FF, 'oodle': OODLE,
        'placement_input': os.path.join(PROJECT, 'data', 'recipes', map_name + '.json'),
        'ground': os.path.join(PROJECT, 'data', 'own_map_ground.json'),
        'collision_recipe': os.path.join(work, 'recipes', map_name + '.json'),
        'native': os.path.join(work, 'native'),
        'collision': os.path.join(work, 'collision', 'mod.ff'),
        'validation': os.path.join(work, 'validation.json'),
    }
    return [table.get(k) for k in kinds]


def _stage_key(map_name, work, stage, cp):
    """The shared cache key: (stage, input hashes, identity-with-tool-hashes)."""
    parts = []
    paths = _artifact_paths(map_name, work, STAGE_INPUTS.get(stage, ()))
    if stage == 'native':
        config = os.path.join(PROJECT, 'data', 'native_names.json')
        template = ((jload(config, {}) or {}).get(map_name) or {}).get('template') or 'zm_sat_ruby'
        paths.extend([config, os.path.join(HERE, 're', 'bo7_native_map.py'),
                      os.path.join(HERE, 're', 'native_map_lua', 'bw_native_test_post.lua')])
        if os.path.basename(template) != template or ':' in template:
            raise ValueError('Invalid native template name')
        paths.extend(os.path.join(os.path.dirname(HOST_FF), prefix + template + '.ff')
                     for prefix in ('', 'srv_', 'techsets_', 'ww_', 'eng_', 'ens_'))
    for p in paths:
        if p in (HOST_FF, OODLE):
            parts.append(os.path.normcase(os.path.abspath(p)))
        parts.append('%s:%s' % (os.path.basename(p), _sha(p)) if (p and os.path.isfile(p)) else
                     '%s:-' % (os.path.basename(p) if p else '-'))
    inputs = hashlib.sha256('|'.join(parts).encode('utf-8')).hexdigest()
    return hashlib.sha256(json.dumps({'stage': stage, 'inputs': inputs, 'identity': cp.get('identity') or {}},
                                     sort_keys=True).encode('utf-8')).hexdigest()


def _native_complete(root):
    report = jload(os.path.join(root, 'build_report.json'))
    mod = jload(os.path.join(root, 'mod.json'))
    if not isinstance(report, dict) or not isinstance(mod, dict) or report.get('mod_json') != mod:
        return False
    try:
        name = mod['own_map']['name']
        rows = report['zones']
        names = [r['zone'] for r in rows]
        if names != mod['own_map']['zones'] or len(set(names)) != len(names):
            return False
        if not {name, 'srv_' + name} <= set(names):
            return False
        for row in rows:
            zone = row['zone']
            if not zone or not zone.replace('_', '').isalnum() or row['checks_ok'] is not True:
                return False
            path = os.path.join(root, 'map', zone + '.ff')
            if row['bytes'] <= 0 or os.path.getsize(path) != row['bytes'] or _sha(path) != row['sha256']:
                return False
        return True
    except (KeyError, TypeError, AttributeError, OSError, ValueError):
        return False


def _outputs_present(map_name, work, stage):
    if stage in ('preflight', 'verify'):
        return False  # Check the current environment and validate the current artifacts on each run.
    if stage == 'native':
        return _native_complete(os.path.join(work, 'native'))
    return all(p and os.path.isfile(p) for p in _artifact_paths(map_name, work, STAGE_OUTPUTS.get(stage, ())))


def _refresh_identity(cp, map_name):
    import bw_convert_spine as SP
    cp['identity'] = SP.identity_for('map', map_name, 'map:%s' % map_name, {})


def run_map(map_name, only=None, through=None, force=False, dry=False):
    work = work_of(map_name)
    os.makedirs(work, exist_ok=True)
    cp = checkpoint(map_name)
    cp['map'] = map_name
    _refresh_identity(cp, map_name)
    import bw_conversion_job as J
    plan = list(STAGES)
    if only:
        plan = [only]
    elif through:
        plan = STAGES[:STAGES.index(through) + 1]

    g = guard(map_name)
    if dry:
        say('guard:', g or 'clear')
        for s in plan:
            say('  would run', s)
        return 0

    failed = None
    cp['validation_current'] = False
    save_checkpoint(map_name, cp)
    write_report(map_name, cp)
    for s in plan:
        if failed:
            cp['stages'][s] = {'state': 'blocked', 'why': 'stage %s failed' % failed}
            save_checkpoint(map_name, cp)
            continue
        if s == 'native' and g:
            cp['stages'][s] = {'state': 'blocked', 'why': g, 'guard': True}
            save_checkpoint(map_name, cp)
            failed = s
            continue
        prev = cp['stages'].get(s) or {}
        if prev.get('status') == 'running':          # the process died mid-stage: a recovery act, not a retry
            J.record_recovery(cp, s, 'interrupted before it recorded a result', 'rerun from the start of the stage')
            say('%-10s was interrupted last time; rerunning' % s)
            prev = {}
        key = _stage_key(map_name, work, s, cp)
        if (not force and prev.get('state') == 'done' and prev.get('status') == 'executed'
                and J.checkpoint_can_resume(cp, s, key) and _outputs_present(map_name, work, s)
                and (s != 'collision' or prev.get('output_sha256') == _sha(os.path.join(work, 'collision', 'mod.ff')))):
            say('%-10s cached (inputs and tools unchanged)' % s)
            prev['cached_at'] = time.strftime('%Y-%m-%dT%H:%M:%S')
            save_checkpoint(map_name, cp)
            continue
        if s in ('solid', 'collision', 'script') and g:
            say('%-10s BLOCKED: %s' % (s, '; '.join(g)))
            cp['stages'][s] = {'state': 'blocked', 'why': g, 'guard': True}
            save_checkpoint(map_name, cp)
            failed = s
            continue
        t = time.time()
        say('=====', s)
        started = time.strftime('%Y-%m-%dT%H:%M:%S')
        cp['stages'][s] = {'status': 'running', 'key': key, 'started': started}
        save_checkpoint(map_name, cp)
        try:
            # A valid cache hit already continued above. Never relabel an old file on a miss.
            ev, ok = STAGE_FN[s](map_name, work, cp, force=True) if s in ('source', 'solid') else STAGE_FN[s](map_name, work, cp)
            if s == 'collision' and ok:
                output_sha = _sha(os.path.join(work, 'collision', 'mod.ff'))
        except Exception as exc:
            import traceback
            ev, ok = {'error': str(exc), 'traceback': traceback.format_exc()}, False
        cp['stages'][s] = {'state': 'done' if ok else 'failed', 'status': 'executed' if ok else 'failed',
                           'started': started, 'finished': time.strftime('%Y-%m-%dT%H:%M:%S'),
                           'seconds': round(time.time() - t, 1), 'key': key, 'evidence': ev}
        if s == 'collision' and ok:
            cp['stages'][s]['output_sha256'] = output_sha
        if s == 'verify':
            cp['validation_current'] = isinstance(ev, dict) and 'verdict' in ev
        save_checkpoint(map_name, cp)
        say('=====', s, cp['stages'][s]['state'], 'in %ss' % cp['stages'][s]['seconds'])
        if not ok:
            failed = s
    write_report(map_name, cp)
    return 0 if not failed else 1


def write_report(map_name, cp=None):
    cp = cp or checkpoint(map_name)
    work = work_of(map_name)
    val = None
    verify = cp['stages'].get('verify') or {}
    if cp.get('validation_current') and verify.get('key') == _stage_key(map_name, work, 'verify', cp):
        candidate = jload(os.path.join(work, 'validation.json'))
        if isinstance(candidate, dict) and candidate == verify.get('evidence'):
            val = candidate
    rep = {'schema': 'blackwing.uce.report/1', 'map': map_name, 'work': work,
           'generated': time.strftime('%Y-%m-%dT%H:%M:%S'),
           'stages': {k: {'state': v.get('state'), 'seconds': v.get('seconds'),
                          'why': v.get('why') or (v.get('evidence') or {}).get('why'),
                          'guard': v.get('guard', False)} for k, v in (cp.get('stages') or {}).items()},
           'verdict': (val or {}).get('verdict'),
           'failed_checks': (val or {}).get('failed'),
           'live_tier': {'stages': list(LIVE_TIER), 'state': 'not run: needs the session hold lifted and the owner\'s authorization',
                         'command': 'py -3.12 tools\\bo3_own_map.py %s --out <staged out> --mods <staged mods>' % map_name}}
    jput(os.path.join(work, 'conversion_report.json'), rep)
    return rep


def status(map_name=None):
    names = [map_name] if map_name else sorted(n for n in os.listdir(ROOT) if os.path.isdir(os.path.join(ROOT, n))) if os.path.isdir(ROOT) else []
    if not names:
        print('no conversions yet in %s' % ROOT)
        return 0
    for m in names:
        cp = checkpoint(m)
        st = cp.get('stages') or {}
        rep = jload(os.path.join(work_of(m), 'conversion_report.json'), {})
        print('%-14s %s' % (m, ', '.join('%s=%s' % (s, (st.get(s) or {}).get('state', '-')) for s in STAGES if s in st) or 'not started'))
        if cp.get('validation_current') and rep.get('verdict'):
            print('%-14s verification: %s' % ('', rep['verdict']))
    return 0


def plan_packages(map_names, output, copy_assets=False):
    """Build a package plan from existing UCE ledgers; plan-only is the default."""
    from pathlib import Path
    import bw_asset_package_plan as P
    out = Path(output).resolve()
    staged_root = Path(os.path.join(PROJECT, 'staged')).resolve()
    if os.path.commonpath((str(staged_root), str(out))) != str(staged_root):
        raise ValueError('Package output must remain under the project staged/ directory')
    manifests = {}
    for name in map_names:
        if not name or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in name):
            raise ValueError('Invalid map name: %r' % name)
        manifest = Path(work_of(name)) / 'dependencies.json'
        if not manifest.is_file():
            raise FileNotFoundError('Run UCE dependency stage first: %s' % manifest)
        manifests[name] = manifest
    return P.prepare_asset_packages(manifests, out, copy_assets=copy_assets)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['status', 'plan', 'run', 'verify', 'report', 'packages'])
    ap.add_argument('map', nargs='?')
    ap.add_argument('--only', choices=STAGES)
    ap.add_argument('--through', choices=STAGES)
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--dry', action='store_true')
    ap.add_argument('--json', action='store_true', help='print one JSON result object (the ucc spine calls this)')
    ap.add_argument('--package-map', action='append', default=[], help='map name to include in package planning; repeatable')
    ap.add_argument('--out', help='new output directory under staged/ for package plan')
    ap.add_argument('--copy-assets', action='store_true', help='copy exact source files into the isolated package')
    a = ap.parse_args(argv)
    if a.cmd == 'packages':
        if not a.package_map or not a.out:
            ap.error('packages requires --package-map NAME (repeatable) and --out STAGED_PATH')
        result = plan_packages(a.package_map, a.out, a.copy_assets)
        print(json.dumps({k: result[k] for k in ('schema', 'plan_only', 'map_count', 'unique_asset_count',
            'duplicate_asset_count', 'estimated_disk_bytes_saved', 'runtime_capabilities')}, indent=2))
        return 0
    if a.cmd == 'status':
        return status(a.map)
    if not a.map:
        ap.error('a map name is required')
    if a.cmd == 'plan':
        cp = checkpoint(a.map)
        print(json.dumps({'map': a.map, 'work': work_of(a.map), 'guard': guard(a.map),
                          'offline_stages': list(STAGES), 'live_stages': list(LIVE_TIER),
                          'store': {s: (cp.get('stages', {}).get(s) or {}).get('state') for s in STAGES}},
                         indent=1))
        return 0
    if a.cmd == 'run':
        rc = run_map(a.map, a.only, a.through, a.force, a.dry)
        if a.json:
            print(json.dumps(jload(os.path.join(work_of(a.map), 'conversion_report.json'), {'ok': False}), indent=1))
        return rc
    if a.cmd == 'verify':
        cp = checkpoint(a.map)
        _refresh_identity(cp, a.map)
        work = work_of(a.map)
        cp['validation_current'] = False
        save_checkpoint(a.map, cp)
        write_report(a.map, cp)
        key = _stage_key(a.map, work, 'verify', cp)
        ev, ok = stage_verify(a.map, work, cp)
        cp['stages']['verify'] = {'state': 'done' if ok else 'failed', 'key': key,
                                  'status': 'executed' if ok else 'failed', 'evidence': ev}
        cp['validation_current'] = True
        save_checkpoint(a.map, cp)
        write_report(a.map, cp)
        for c in ev['checks']:
            print('  %-4s %-11s %-46s %s' % ('ok' if c['ok'] else 'FAIL', c['severity'], c['check'], c['detail']))
        print('%s: %s' % (a.map, ev['verdict']))
        return 0 if ok else 1
    if a.cmd == 'report':
        print(json.dumps(write_report(a.map), indent=1))
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
