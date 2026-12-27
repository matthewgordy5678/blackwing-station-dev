"""From a BO3 map to files BO7 can load. Drives the tools that already do the work (bw_uce.py, bo3_own_map.py); no own converter here."""
import glob
import math
import os
import re
import subprocess
import sys
from types import SimpleNamespace

from . import env as V
from . import zones as Z
from .env import NOWIN, Stop

OTHER = r'F:\bw_p0_run\one_click'             # second work place (named in the owner's approval) for when the first drive is full
BUILT_BEFORE = r'E:\zm_bo7_custom_ff'         # zones made before this tool
SECOND_GAME = r'F:\BO7 Kronos\cod25\kronos\mods'   # the owner's second game copy: newer zones than BUILT_BEFORE
ROOMS_GB = 20                                 # one zone build keeps up to ~17 GB of linker files
OFFLINE_GB = 8
ROOMS = ('look', 'things', 'sky', 'merge', 'pictures', 'script')
TITLES = {'zm_prototype': 'Nacht der Untoten', 'zm_asylum': 'Verruckt', 'zm_sumpf': 'Shi No Numa', 'zm_theater': 'Kino der Toten',
          'zm_cosmodrome': 'Ascension', 'zm_temple': 'Shangri-La', 'zm_moon': 'Moon', 'zm_tomb': 'Origins', 'zm_factory': 'The Giant',
          'zm_zod': 'Shadows of Evil', 'zm_castle': 'Der Eisendrache', 'zm_island': 'Zetsubou No Shima', 'zm_stalingrad': 'Gorod Krovi',
          'zm_genesis': 'Revelations', 'zm_harvest_feast': 'Harvest Feast', 'zm_battlefront_mustafar': 'Mustafar',
          'zm_battlefront_outbreak': 'Blackwing Station', 'zm_combine': 'Combine', 'zm_sector': 'Combine (second copy)', 'zm_town': 'Point of Contact', 'zm_armory': 'Nightfall', 'zm_beacon': 'Mayday', 'zm_dlc3': 'Awakening', 'zm_last': 'Exodus'}


def _path(E):
    if E.tools not in sys.path:
        sys.path.insert(0, E.tools)


def exports(E):
    """{map: its .glb} of the BO3 maps that are out of BO3 already"""
    out = {}
    for g in glob.glob(os.path.join(E.exports, 'bo3_*map*', 'bo3', 'maps', 'zm_*.glb')):
        n = os.path.splitext(os.path.basename(g))[0]
        if re.match(r'^zm_[a-z0-9_]+$', n) and os.path.isfile(g[:-4] + '.map_ents'):
            out[n] = g
    return out


def works(E):
    return [E.work] + ([OTHER] if E.work.lower() == r'd:\zm_bo7_work\uce_live' else [])


def work_of(E, name):
    """where this map is (or will be) made: a place where it was begun, else the one with the most room"""
    ws = [os.path.join(w, name) for w in works(E)]
    for w in ws:
        if os.path.isfile(own(w, name, 'recipe.json')):
            return w
    return max(ws, key=lambda w: V.free_gb(w))


def own(work, name, *p):
    return os.path.join(work, 'out', '_own', name, *p)


def child(E, args, log, work, task=None):
    """one of the older tools as a child process, its lines go to the log; -> exit code. task = under the shared acts lock"""
    cmd = [sys.executable, '-B', os.path.join(E.tools, args[0])] + list(args[1:])
    if task:
        cmd = [sys.executable, '-B', os.path.join(E.tools, 'bw_acts_lock.py'), 'run', '--task', task, '--'] + cmd
    log('$ ' + ' '.join(os.path.basename(c) if os.sep in c else c for c in cmd[2:]))
    e = E.child_env()
    e['BW_UCE_ROOT'] = os.path.dirname(work)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', env=e, cwd=E.project, creationflags=NOWIN)
    for line in p.stdout:
        if line.strip():
            log('  ' + line.rstrip()[:400])
    return p.wait()


# ---- 1: out of BO3 ---------------------------------------------------------------------------------------------------
def source(E, name, log=print):
    from . import others
    if others.is_one(E, name):                # converted from another game by the launcher
        return others.bring(E, name, log)
    if name in exports(E):
        return exports(E)[name]
    raise Stop('%s has not been taken out of BO3 yet. The exporter (GrayWolf) is on hold until you approve its network block, so this '
               'tool does not start it. The %d maps that are out already can be used.' % (name, len(exports(E))))


# ---- 1b: a multiplayer map becomes a Zombies map first ----------------------------------------------------------------
MP_GB = 3                                     # pictures and shapes of one multiplayer map
MODES = ('preserve', 'zombies')               # Ghosts Extinction maps only: keep hives, drill and Cryptid places, or replace them by a normal Zombies setup


def multiplayer(E):
    """{mp_x: 'export' | 'mod tools' | 'Ghosts export'}: multiplayer maps this PC has the files of"""
    if not E.mod_tools or not ('mp_to_zm' in sys.modules or os.path.isfile(os.path.join(E.tools, 'mp_to_zm.py'))):
        return {}                                 # without the Zombies part no multiplayer map is offered
    from . import mp_source
    return {**{m: 'Ghosts export' for m in ghosts(E)}, **mp_source.available(E.exports, None if E.mod_tools == 'auto' else E.mod_tools)}


def ghosts(E):
    """{mp_x: its Husky .obj} of the Call of Duty Ghosts maps that were exported with their entity list"""
    if not E.ghosts or not os.path.isdir(E.ghosts):
        return {}
    _path(E)
    import import_sources as IS
    try:
        return IS.ghosts_maps(E.ghosts) if hasattr(IS, 'ghosts_maps') else {}
    except (IS.SourceError, OSError):             # a half-written export must not hide the BO3 maps
        return {}


def from_multiplayer(E, name, log, rebuild=False, mode='preserve'):
    """mp_x -> zm_x: mp_source reads and cleans it, mp_to_zm puts zones, doors, spawners and machines in and tests the way through it.
    The result is a source folder like the one of an exported Zombies map, so every later step stays the same. -> the zm_ name"""
    _path(E)
    from . import mp_source
    if mode not in MODES:
        raise Stop('The way for Extinction maps is "preserve" or "zombies", not %r.' % mode)
    have = multiplayer(E)
    if name not in have:
        raise Stop('No files of the multiplayer map %s were found. This PC has: %s' % (name, ', '.join(sorted(have)) or 'none'))
    made = {}
    for p in glob.glob(os.path.join(E.exports, 'bo3_map_zm_*', 'from_multiplayer.json')):
        q = V.jread(p, {}) or {}
        made[q.get('map_from')] = q
    old = made.get(name)
    if old and not rebuild and old.get('mode') == mode and old.get('map_to') in exports(E):
        log('   %s was made from %s before' % (old['map_to'], name))
        return old['map_to']
    if V.free_gb(E.exports) < MP_GB:
        raise Stop('Only %.1f GB are free on %s, %d are needed for a multiplayer map.' % (V.free_gb(E.exports), E.exports[:2], MP_GB))
    try:
        import mp_to_zm
    except ImportError as e:
        raise Stop('The Zombies part (tools\\mp_to_zm.py) is missing: %s' % e) from None
    if have[name] == 'Ghosts export':
        import import_sources as IS
        try:
            glb = IS.ghosts_import(name, ghosts(E)[name], os.path.join(E.exports, '_mp_source', 'ghosts_' + name, 'maps'), log=log)
        except IS.SourceError as e:
            raise Stop('The Ghosts export of %s can not be used: %s' % (name, e)) from None
    else:
        glb = mp_source.make(name, E.exports, os.path.join(E.exports, '_mp_source'), None if E.mod_tools == 'auto' else E.mod_tools, old and old.get('map_to'), log=log)
    zm = os.path.splitext(os.path.basename(glb))[0]
    out = os.path.join(E.exports, '_mp_zombies', zm + '_' + V.stamp())
    try:
        res = mp_to_zm.scaffold_folder(os.path.dirname(glb), zm, out, log=log, **({'mode': mode} if name.startswith('mp_alien_') else {}))[2]
    except mp_to_zm.PlanError as e:
        raise Stop('%s can not become a Zombies map: %s' % (name, e)) from None
    rep = res.get('report') or {}
    if rep.get('result') != 'PASS':
        bad = ['%s: %s' % (r.get('check'), r.get('found')) for r in rep.get('rows', []) if r.get('ok') is False]
        raise Stop('%s was turned into %s, but the test walk through it failed, so it is not used. %s. Report: %s' % (name, zm, '; '.join(bad[:4]) or 'No result was given', os.path.join(out, 'tour_report.md')))
    new, to = os.path.join(out, 'gw', 'bo3_map_' + zm), os.path.join(E.exports, 'bo3_map_' + zm)
    if not os.path.isfile(os.path.join(new, 'bo3', 'maps', zm + '.glb')):
        raise Stop('The Zombies part ended without a map file for %s.' % zm)
    V.jwrite(os.path.join(new, 'from_multiplayer.json'), {'schema': 'blackwing_from_multiplayer/1', 'map_from': name, 'map_to': zm, 'mode': mode, 'at': V.now(),
                                                           'report': out, 'handoff': str(res.get('handoff') or ''), 'played': 'no: offline files only'})
    if os.path.isdir(to):
        if not os.path.isfile(os.path.join(to, 'from_multiplayer.json')):
            raise Stop('%s is there already and was not made from a multiplayer map; it is not replaced.' % to)
        os.rename(to, os.path.join(E.exports, '_mp_zombies', os.path.basename(to) + '.old_' + V.stamp()))
    os.rename(new, to)
    log('   %s -> %s: zones, doors, spawners and machines are in; report in %s' % (name, zm, out))
    return zm


# ---- 2: rooms, walk points, collision, script data: offline, without the BO7 linker ----------------------------------
def offline_missing(E, name, work):
    return [os.path.basename(p) for p in (own(work, name, 'recipe.json'), own(work, name, 'solid.json'), own(work, name, 'data.gsc'),
                                          os.path.join(work, 'collision', 'mod.ff'), os.path.join(work, 'collision', 'build_report.json')) if not os.path.isfile(p)]


RECORDS = {'dependencies.json': 'deps', 'dependency_resolution.json': 'resolve', 'materials.json': 'materials'}


def records(E, name, work, log):
    """the converter's lists of pictures and models; maps made before 12-13 have none"""
    for f, stage in RECORDS.items():
        if not os.path.isfile(os.path.join(work, f)) and child(E, ['bw_uce.py', 'run', name, '--only', stage], log, work):
            raise Stop('The step "%s" of %s failed; the log says why.' % (stage, name))


def offline(E, name, work, log, stop=lambda: False):
    E.wait_linker(log, stop=stop)
    if V.free_gb(work) < OFFLINE_GB:
        raise Stop('Only %.1f GB are free on %s, %d are needed for this step.' % (V.free_gb(work), work[:2], OFFLINE_GB))
    said, seen = [], lambda s: (said.append(s.strip()), log(s))
    from . import others
    other = others.is_one(E, name)
    for _try in range(6):                     # the converter refuses while a linker runs; one may start between two of its steps
        del said[:]
        bad = 0
        if other:                             # a map of another game: its title and game go into the recipe before anything is made from it
            bad = child(E, ['bw_uce.py', 'run', name, '--through', 'source'], seen, work)
            others.recipe(E, name, work, log)
        bad = bad or child(E, ['bw_uce.py', 'run', name, '--through', 'script'], seen, work) or child(E, ['bw_uce.py', 'run', name, '--only', 'repairs'], seen, work)
        if not bad or not any('BLOCKED: running: acts' in q for q in said):
            break
        E.wait_linker(log, stop=stop)
    if bad:
        rep = V.jread(os.path.join(work, 'conversion_report.json'), {}) or {}
        why = [q for q in said if 'BLOCKED' in q or 'FAILED' in q][:3] or ['%s: %s' % (k, v.get('why') or 'see the log') for k, v in (rep.get('stages') or {}).items() if v.get('state') in ('failed', 'blocked')]
        raise Stop('The conversion stopped. ' + ' | '.join(why))
    miss = offline_missing(E, name, work)
    if miss:
        raise Stop('The conversion ended without these files: ' + ', '.join(miss))


# ---- 2b: the floor file: no gap a player falls through, and the name Kronos asks for ---------------------------------
def finish_floor(E, name, work, log):
    """The floor is made of slabs. Where a whole player fits between them, the floor is made again with one more flat piece under each of
    these cells, and measured again (12-22). The builder calls every floor "kmod_collision"; Kronos serves it only under kmod_<its folder>.
    The file from before stays beside the new one. -> what was done, as text ('' = nothing)"""
    _path(E)
    from . import floor as F
    d, did = os.path.join(work, 'collision'), []
    ff, s = os.path.join(d, 'mod.ff'), V.jread(own(work, name, 'solid.json'), {}) or {}
    at, rec = (V.jread(own(work, name, 'collision.json'), {}) or {}).get('at'), os.path.join(work, 'recipes', name + '.json')
    cells = F.cells_of(s, V.jread(own(work, name, 'recipe.json'), {})) if at else []
    bad = F.falls(cells, F.boxes(ff), at) if cells else {}
    if bad and os.path.isfile(rec):
        old = (V.jread(os.path.join(work, 'collision_patches.json'), {}) or {}).get('patches') or []
        more = [{'middle': [cells[i][0] + at[0], cells[i][1] + at[1], cells[i][2] + at[2] - 12], 'size': [32, 32, 16], 'turn': [0.0, 0.0, 0.0], 'what': 'floor under a gap'}
                for i in sorted(bad)]
        p, new = os.path.join(work, 'collision_patches_floor.json'), os.path.join(work, 'collision_closed_' + V.stamp())
        V.jwrite(p, {'map': name, 'at': at, 'gaps_closed': len(more), 'patches': old + more})
        log('   the floor has gaps in %d places a player falls through; it is made again without them' % len(bad))
        if child(E, ['bo3_own_map.py', name, '--step', 'collision', '--out', os.path.join(work, 'out'), '--mods', os.path.join(work, 'mods'), '--collision-recipe', rec,
                     '--collision-out', new, '--collision-patches', p], log, work) or not os.path.isfile(os.path.join(new, 'mod.ff')):
            raise Stop('The floor could not be made again without its gaps; the log says why.')
        left = F.falls(cells, F.boxes(os.path.join(new, 'mod.ff')), at)
        if left:
            raise Stop('The floor still has gaps in %d places after the repair. This map is not used.' % len(left))
        os.rename(d, d + '.before_' + V.stamp())
        os.rename(new, d)
        did.append('%d gaps in the floor closed' % len(bad))
    if floor_name(E, name, d):
        did.append('the floor has the name Kronos asks for')
    return ', '.join(did)


def floor_name(E, name, d):
    """-> True when the name inside the floor file was put right"""
    import bw_zone_gate as Q
    ff, folder = os.path.join(d, 'mod.ff'), Z.coll_folder(name)
    was = Q.check(ff, folder)
    if was['ok'] or was['internal'] is None or was['internal'] == was['zone']:
        return False                          # right already, or damaged: then the checks say so
    import custom_ff_core as CF
    if not Q.check(ff, was['internal'][len('kmod_'):])['ok']:
        return False                          # not even right under its own name
    with open(ff, 'rb') as f:
        z = CF.Zone(f.read())
    z.rename(was['zone'])
    tmp = os.path.join(d, 'renamed.tmp')
    with open(tmp, 'wb') as f:
        f.write(z.d)
    if not Q.check(tmp, folder)['ok']:
        raise Stop('The floor file could not get its name.')
    p, m = os.path.join(d, 'build_report.json'), os.path.join(d, 'mod.json')
    rep, mj = V.jread(p, {}) or {}, V.jread(m, {}) or {}
    if rep.get('sha256') != V.sha(ff):
        os.remove(tmp)
        raise Stop('The floor file is not the one its builder wrote. Make the map new.')
    rep.update(built_sha256=rep['sha256'], built_zone=was['internal'], zone=was['zone'], sha256=V.sha(tmp))
    mj.update(name='%s floor' % TITLES.get(name, name), description='Floor and walls of %s. They take the place of a part of Ashes while this mod is on, so it is on only '
              'together with its map. Made by the one-click map tool, not played yet.' % TITLES.get(name, name))
    os.replace(tmp, ff)
    V.jwrite(p, rep)
    V.jwrite(m, mj)
    return True


# ---- 3: the zone files (needs the BO7 linker and the owner's approval) -----------------------------------------------
def rooms_missing(E, name, work):
    """the steps bo3_own_map.py itself says are not done"""
    _path(E)
    import bo3_own_map as M
    o = SimpleNamespace(map=name, out=os.path.join(work, 'out'), mods=os.path.join(work, 'mods'), collision_out=None, again=None, step=None)
    if not os.path.isfile(own(work, name, 'recipe.json')):
        return list(ROOMS)
    todo = [s for s in ROOMS[:-1] if not M.done(o, s)]
    data = own(work, name, 'data.gsc')
    if todo or not os.path.isfile(data) or 'bw_a_look(' not in V.read(data):
        todo.append('script')
    return todo


def places(name, work, repair=False):
    """Where the rooms stand. When the map was cut into other pieces later, bo3_own_map.py still took the old place.json for done, and
    a room came to the wrong place (found on Shangri-La 12-22). The place follows from the piece's box, so it can be checked.
    -> [(piece, 'repaired' | 'wrong' | 'build again')]"""
    import numpy as np
    r = V.jread(own(work, name, 'recipe.json'), {}) or {}
    if not r.get('pieces') or not r.get('floor_box'):
        return []
    f, out, bad = r['floor_box'], os.path.join(work, 'out'), []
    mid = np.array([round((f[0] + f[3]) / 2), round((f[1] + f[4]) / 2), round(r['start_floor'])], float)      # = bo3_own_map.center
    for p in r['pieces']:
        fo = p.get('folder')
        if not fo:
            continue
        q = os.path.join(out, fo, 'place.json')
        rows = V.jread(q)
        if rows is None:
            continue
        b = p['box']
        at = np.round((np.array(b[:3], float) + np.array(b[3:], float)) / 2)
        want = [float(at[0] - mid[0]), float(at[1] - mid[1]), 0.0]
        zone_ = (r.get('merged') or {}).get(fo, fo)
        real = [m for m in (V.jread(os.path.join(out, zone_, 'bw_models.json'), {}) or {}).get('models') or [] if m['name'].rsplit('_', 1)[0] == fo]
        if any('at' in m for m in real) or len({tuple(x[1]) for x in rows}) > 1:
            continue                          # cut into small blocks (--chunk): every model has a place of its own
        right = all(abs(x - y) <= 1 for row in rows for x, y in zip(row[1], want))
        if right and (not real or {m['name'] for m in real} == {x[0] for x in rows}):
            continue
        if not real:
            bad.append((fo, 'build again'))
        elif repair:
            V.write(q + '.before_' + V.stamp(), V.read(q))
            V.jwrite(q, [[m['name'], want, m.get('radius') or 1500] for m in real], None)
            bad.append((fo, 'repaired'))
        else:
            bad.append((fo, 'wrong'))
    return bad


def full_size(work, fo, got, heap):
    """True = the triangles the models were really made of are spread wider than the whole shrunk map could be. One long piece can have a radius
    that is its distance from the zero point by chance (Point of Contact, piece 7, 12-23: 5212 and 5233). The room step keeps the middle of every
    triangle in out/_light; the file counts only when it has exactly the triangles of the finished models. No such file, nothing proven."""
    import numpy as np
    try:
        with np.load(os.path.join(work, 'out', '_light', fo + '.npz')) as z:
            at = z['at']
    except (OSError, ValueError, KeyError, EOFError):
        return False
    if at.ndim != 2 or len(at) != sum(q.get('tris') or 0 for q in got) or not np.isfinite(at).all():
        return False
    return float(np.linalg.norm(at.max(0) - at.min(0))) > 2 * heap


def room_faults(name, work):
    """Signs of broken rooms in finished files. Between 12-13 and 12-22 the room step kept GrayWolf's metre scale: the whole map shrank to a
    heap around its zero point, and pieces in which it then found nothing were dropped without a word. The size written in bw_models.json
    can not show that (it is measured from the middle of the piece). The rules come from the audit of 12-22: they stop the broken
    Shangri-La and pass all 28 pieces of the four maps that were played. -> [text]"""
    r, s = (V.jread(own(work, name, q), {}) or {} for q in ('recipe.json', 'solid.json'))
    P, pts, out = r.get('pieces') or [], s.get('points') or [], []
    if not P:
        return out
    boxes = [p['box'] for p in P]
    if pts:
        n = sum(any(all(b[i] <= q[i] <= b[i + 3] for i in range(3)) for b in boxes) for q in pts)
        if n < .98 * len(pts):
            out.append('%d of %d walk points are in no room: pieces of the map are missing' % (len(pts) - n, len(pts)))
    m = r.get('box') or [min(b[i] for b in boxes) for i in range(3)] + [max(b[i + 3] for b in boxes) for i in range(3)]
    heap = .0254 * math.dist(m[:3], m[3:]) / 2 + 64
    for p in P:
        fo = p.get('folder')
        if not fo:
            continue
        zone_ = str((r.get('merged') or {}).get(fo, fo))
        got = [q for q in (V.jread(os.path.join(work, 'out', zone_, 'bw_models.json'), {}) or {}).get('models') or [] if q['name'].rsplit('_', 1)[0] == fo]
        if not got:
            continue
        want, have = min(p.get('tris') or 0, p.get('in_map') or 0), sum(q.get('tris') or 0 for q in got)
        # a small strip round the map (ring) is mostly plants, and those are a piece of their own since 12-26 (bw_map_plants.py): Shi No Numa's palms
        if have < .4 * want and not (p.get('ring') and want < 5000 and any(q.get('plants') for q in P)):
            out.append('%s has %d triangles, its piece of the map has %d' % (fo, have, want))
        far = math.dist([(p['box'][i] + p['box'][i + 3]) / 2 for i in range(3)], (0, 0, 0))
        if all(q.get('radius') and abs(q['radius'] - far) <= heap for q in got) and far > 2 * heap and not full_size(work, fo, got, heap):
            out.append('%s is shrunk to a heap at the zero point of the map' % fo)
    return out


def builder_fault(E):
    """the room builder with the metre fault? (fixed copy: staged/blackwing_station_1222/own_map/fix_look_frame)"""
    p = os.path.join(E.tools, 'bo3_map_room_to_ff.py')
    return not os.path.isfile(p) or 'GT.world_matrix(mp.j, ni, parents)' in V.read(p)


def set_aside(E, name, work, why, log):
    """a broken build is not used and not deleted: its folder gets another name and the map is made new. -> the new work folder"""
    old = work + '.broken_' + V.stamp()
    try:
        os.rename(work, old)
    except OSError as e:
        raise Stop('The files made before are broken (%s) and could not be set aside: %s' % (why[0], e)) from None
    log('   the files made before are broken: %s. They are kept as %s; the map is made new.' % ('; '.join(why[:3]), old))
    return work_of(E, name)


def rooms(E, name, work, log, steps=None):
    steps = steps if steps is not None else rooms_missing(E, name, work)
    linker = [s for s in steps if s in ('look', 'things', 'sky', 'merge')]
    if 'look' in steps and builder_fault(E):
        raise Stop('The room builder on this PC (tools\\bo3_map_room_to_ff.py) has the fault of 12-13: rooms come out 39 times too small. Its repair has to be installed first.')
    if linker:
        ok, why = E.approval(name)
        if not ok:
            from . import permit
            raise Stop(permit.stop_text(E, name, TITLES.get(name, name)))
        if V.free_gb(work) < ROOMS_GB:
            raise Stop('Only %.1f GB are free on %s. Making the zone files needs %d GB for a while.' % (V.free_gb(work), work[:2], ROOMS_GB))
    for s in steps:
        b = E.busy() if s not in linker else E.game_open()       # a linker of somebody else is waited for by the lock
        if b:
            raise Stop('Not now: %s is running.' % ' and '.join(b))
        a = ['bo3_own_map.py', name, '--step', s, '--out', os.path.join(work, 'out'), '--mods', os.path.join(work, 'mods'), '--jobs', '1']
        if child(E, a, log, work, 'one-click map %s: %s' % (name, s) if s in linker else None):
            raise Stop('The step "%s" of %s failed; the log says why.' % (s, name))


# ---- what the finished map is made of --------------------------------------------------------------------------------
def result(E, name, work):
    """{recipe, data, zones: [folders with their path], collision, cells, images}"""
    r = V.jread(own(work, name, 'recipe.json'))
    if not r:
        raise Stop('%s has no recipe in %s' % (name, work))
    rep = V.jread(os.path.join(work, 'collision', 'build_report.json'), {}) or {}
    return {'map': name, 'work': work, 'recipe': r, 'title': TITLES.get(name, name) if r.get('title') in (None, '', name) else r['title'], 'data': own(work, name, 'data.gsc'),
            'zones': [os.path.join(work, 'out', z) for z in r.get('zones') or []], 'collision': os.path.join(work, 'collision'),
            'coll_folder': Z.coll_folder(name), 'cells': [t['cell'] for t in rep.get('tiles') or []],
            'at': (V.jread(own(work, name, 'collision.json'), {}) or {}).get('at'), 'images': own(work, name, 'images')}


def find_packs(E, need):
    """packs that hold these models: installed ones first, then ones that were built but never installed.
    -> ({folder: path}, models nobody has)"""
    places = [E.mods] + ([SECOND_GAME, BUILT_BEFORE] if E._busy is None or os.environ.get('BW_TEST_BUILT') else []) + \
             [p for w in works(E) for p in glob.glob(os.path.join(w, '*', 'out'))]
    left, out = set(need), {}
    for root in places:
        for f in sorted(os.listdir(root)) if os.path.isdir(root) else []:
            if not left:
                break
            if f in out or not os.path.isfile(os.path.join(root, f, 'mod.ff')):
                continue
            p = Z.pack(os.path.join(root, f))
            if p and left & set(p['models']):
                out[f] = os.path.join(root, f)
                left -= set(p['models'])
    # a merged pack holds what single packs hold too (Nacht: "out" = 04, 05, 06, 07 and sky): each model once, fewest packs
    has = {f: set((Z.pack(p) or {}).get('models') or ()) & set(need) for f, p in out.items()}
    for f in sorted(out, key=lambda q: (len(has[q]), q)):
        if has[f] <= set().union(*(has[g] for g in out if g != f)):
            del out[f], has[f]
    return out, sorted(left)
