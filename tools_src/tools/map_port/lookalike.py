"""The other way: maps rebuilt from BO7's own props (Map Maker projects such as Naboo and Tantive).

The Map Maker's own "Make it ready" chain (map_ready.py) does the work on a copy of the project. This module starts it, judges the
result, and uses the same package, install and undo as the real BO3 maps (install.py). A look-alike map is two script mods (walls that
stop you, and what you see) plus three small switch files; it has no zone files."""
import glob
import os
import re

from . import convert as C
from . import env as V
from . import gate, gsc, install as I, menu
from .env import Stop

# the newest build of each map the owner named; every other Map Maker project works too when it is named in full
BEST = (('imp_naboo_temple_v2', 'Naboo Jedi Temple'), ('imp_tantive_lf_v2', 'Tantive IV'), ('imp_giant_kowa_v2', 'The Giant (props)'),
        ('imp_harvest_lf_v2', 'Harvest Feast (props)'), ('imp_mustafar_m_lf_v2', 'Mustafar (props)'),
        ('imp_blackwing_ashes_v2', 'Blackwing Station (props)'))
HOSTS = {'zm_sat_firefly': 'Ashes of the Damned', 'zm_sat_ruby': 'Astra Malorum', 'zm_sat_hornet': 'Kowakujo',
         'zm_sat_mantis': 'Paradox Junction', 'zm_sat_locust': 'Totenreich'}
SHARED, LOOK = 'geo_imp_cfg/settings.json', 'geo_look_cfg/settings.json'
# a wrong line of the Map Maker's own checks stops the map when a player could not play it; the others are worth knowing
STOPS = ('rooms you can', 'doorways:', 'spawns:', 'entity budget', 'entities:', 'player spawn')


# what the walls of earlier self-tests did in the game (logs in geo_port_dbg, 11-30 and 12-01): the size of BO7's wall pieces differs per host map
HELD = {'zm_sat_mantis': 'the wall pieces of Paradox Junction stopped a player in only 1 of 4 tests in the game (11-30): play the first match with the self-test on',
        'zm_sat_hornet': 'the wall pieces of Kowakujo stopped a player in only 1 of 4 tests in the game (12-01): play the first match with the self-test on'}


def folder(E):
    return os.path.join(E.project, 'data', 'maps')


def ready_key(name):
    """the name map_ready.py gives its copy (= map_ready.ready_key)"""
    return name if name.endswith('_rd') else name[:37] + '_rd'


def work_of(E, name):
    return os.path.join(E.work, '_lookalike', name)


def catalog(E, more=''):
    """more = one project that is wanted although it is not in the short list (Map Maker's button)"""
    out, names = [], list(BEST)
    if more and more not in dict(BEST) and re.match('^[a-z0-9_]+$', more):
        names.insert(0, (more, (V.jread(os.path.join(folder(E), more + '.json'), {}) or {}).get('title') or more))
    for n, title in names:
        if not os.path.isfile(os.path.join(folder(E), n + '.json')):
            continue
        r = V.jread(os.path.join(work_of(E, n), 'one_click', 'report.json'), {}) or {}
        state = 'in Kronos (put in by this tool)' if I.last(E, n) else 'package ready' if r.get('state') == 'package ready' else 'Map Maker project'
        out.append({'map': n, 'title': title, 'way': 'lookalike', 'state': state, 'packs': []})
    return out


def rules(lines):
    """the Map Maker's check lines as rows of the gate"""
    rows = []
    for level, text in lines:
        if level == 'info':
            continue
        bad = level == 'bad'
        gate.row(rows, 'map', not bad and level != 'warn', text, must=bad and text.lower().startswith(STOPS))
    return rows


def dead_rooms(proj, lines):
    """rooms that should give zombies but have no floor they can walk on"""
    off = next((t.split('there): ', 1)[1] for lv, t in lines if 'mostly NO navmesh' in t and 'there): ' in t), '')
    off = {q.strip() for q in off.split(';')[0].split(',') if q.strip()}
    rooms = {z.get('room') for z in proj.get('zombie_spawns') or [] if isinstance(z, dict)}
    return sorted(off & rooms), sorted(off)


def walls(text):
    """does the script place its walls? The build says OK also when the script skips every wall piece (12-06 to 12-22: a size test that
    none of the pieces in use passes). -> (ok, words)"""
    code = '\n'.join(q.split('//')[0] for q in text.split('\n'))
    sizes = sorted({tuple(int(v) for v in m) for m in re.findall(r'(?<![0-9a-zA-Z_])([0-9]+)x([0-9]+)x([0-9]+)(?![0-9a-zA-Z_])', code)})
    if not sizes:
        return False, 'no wall pieces in the script'
    if 'clonebrushmodeltoscriptmodel(' not in code:
        return False, 'the script never copies a wall piece'
    limit = {}
    if '_valid == ' in code:                  # the script tests the size of a piece (half sizes) and skips what does not fit
        for k in ('thin', 'long', 'ht'):
            lo = [float(v) for v in re.findall(r'_%s < ([0-9.]+)' % k, code)]
            hi = [float(v) for v in re.findall(r'_%s > ([0-9.]+)' % k, code)]
            limit[k] = (min(lo, default=0), max(hi, default=1e9))
    out = []
    for x, y, z in sizes:
        have = {'thin': min(x, y) / 2, 'long': max(x, y) / 2, 'ht': z / 2}
        if any(not lo <= have[k] <= hi for k, (lo, hi) in limit.items()):
            out.append('%dx%dx%d' % (x, y, z))
    if out:
        return False, 'the script would skip %d of %d kinds of wall piece (%s): everybody walks through those walls' % (len(out), len(sizes), ', '.join(out[:4]))
    return True, 'the script places all %d kinds of wall piece' % len(sizes)


def on_its_own(E, mod):
    """a look pack of the Starting Rooms: it switches itself on only in its own room, so it may stay"""
    return any('bw_startroom_key' in V.read(p) for p in glob.glob(os.path.join(E.mods, mod, 'scripts', '*.gsc')))


def others(E, mine):
    """mods of other look-alike maps: two of them at once would build two maps in one place"""
    return [f for f in sorted(os.listdir(E.mods)) if f.startswith(('blackwing_import_', 'blackwing_lookalike_', 'blackwing_visual_')) and f not in mine and not on_its_own(E, f)]


def stores(E, key, look=None, tour=False):
    """the switch files: this map on, every other look-alike map off. -> {file: {name: value}}"""
    want = {SHARED: {key + '_run': 1, key + '_selftest': int(tour)}, 'geo_%s_cfg/settings.json' % key: {'run': 1, 'selftest': int(tour)}}
    have = (V.jread(os.path.join(E.kronos, *SHARED.split('/')), {}) or {}).get('values') or {}
    want[SHARED].update({k: 0 for k, v in have.items() if k.startswith('imp_') and k.endswith('_run') and str(v) == '1' and k != key + '_run'})
    for p in glob.glob(os.path.join(E.kronos, 'geo_imp_*_cfg', 'settings.json')):
        rel = '%s/settings.json' % os.path.basename(os.path.dirname(p))
        if rel not in want and str(((V.jread(p, {}) or {}).get('values') or {}).get('run')) == '1':
            want[rel] = {'run': 0}
    if look:
        have = (V.jread(os.path.join(E.kronos, *LOOK.split('/')), {}) or {}).get('values') or {}
        want[LOOK] = {k: 0 for k, v in have.items() if k.endswith('_run') and str(v) == '1' and not on_its_own(E, 'blackwing_lookalike_' + k[:-4])}
        want[LOOK].update({'run': 1, look + '_run': 1})
    return want


def run(E, name, log=print, confirm=None, step=None, runner=None):
    """Map Maker project -> checked package -> (with confirm) Kronos. -> report"""
    from . import pipeline as P
    if not re.match('^[a-z0-9_]+$', name):
        raise Stop('%r is no Map Maker project name (like imp_naboo_temple_v2).' % name)
    R = runner or P.Run(E, name, log, step)
    R.work = work_of(E, name)
    R.facts['way'], S = 'lookalike', {}
    V.full_speed()

    def pc():
        for p, what in ((E.mods_json, 'mods.json'), (E.mods, 'the mods folder')):
            if not os.path.exists(p):
                raise Stop('%s is not in %s.' % (what, E.kronos))
        b = E.game_open()
        if b:
            raise Stop('Not now: %s is running. Close it first; nothing was changed.' % ' and '.join(b))
        return 'ready'

    def source():
        p = os.path.join(folder(E), name + '.json')
        proj = V.jread(p)
        if not proj or proj.get('format') != 'blackwing_map_maker':
            raise Stop('%s is no Map Maker project on this PC.' % name)
        S['project'], R.facts['title'] = p, dict(BEST).get(name) or proj.get('title') or name
        R.facts['host'] = HOSTS.get(proj.get('bo7map'), proj.get('bo7map'))
        S['sha'] = V.sha(p)
        return '%s, plays on %s' % (os.path.basename(p), R.facts['host'])

    def conv():
        out = os.path.join(R.work, 'one_click', 'ready.json')
        if os.path.isfile(out):
            os.replace(out, out + '.old')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        job = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lookalike_job.py')
        C.child(E, [job, S['project'], out, E.tools], log, os.path.join(E.work, name), 'one-click map %s: look-alike build' % name)
        S['ready'] = d = V.jread(out)
        if not d:
            raise Stop('The Map Maker chain gave no answer; the log says why.')
        if not d['ok']:
            bad = [t for _n, s, t in d['steps'] if s == 'error']
            raise Stop('The Map Maker chain stopped. ' + ' | '.join(bad))
        if V.sha(S['project']) != S['sha']:
            raise Stop('The project was changed while it was made ready. Press the button again.')
        return '%d steps, %d visible pieces, wall cover %s (whether it looks like the original is not measured)' % (
            len(d['steps']), d['look']['pieces'], next((t for n, _s, t in d['steps'] if n == 'Look score'), '?'))

    def tour():
        d = S['ready']
        rows = rules(d['lines'])
        for what, state, text in d['steps']:
            if state == 'warn' and what != 'Validate':
                gate.row(rows, 'map', False, '%s: %s' % (what, text), must=False)
        dead, off = dead_rooms(d['project'], d['lines'])
        gate.row(rows, 'tour', not dead, 'every room with zombies has floor they can walk on' if not dead else
                 'zombies will stand still in these rooms (no BO7 walk floor under them): %s' % ', '.join(dead), must=False)
        p = d.get('spots') or {}
        if 'peak' in p:
            gate.row(rows, 'room', not p['over'], 'the busiest spot needs %d things, rooms are built up to %d' % (p['peak'], p['limit']) if not p['over'] else
                     'at %d of %d spots the map needs more things than the script builds (up to %d, limit %d): some rooms stay without walls there: %s' % (
                         p['over'], p['all'], p['peak'], p['limit'], ', '.join(p['rooms'][:8])), must=False)
        else:
            gate.row(rows, 'room', False, 'the things per spot could not be counted: %s' % p.get('error', 'no answer'), must=False)
        k = d['look']
        if k['landmarks']:
            gate.row(rows, 'look', k['landmarks_made'] == k['landmarks'], '%d of %d landmarks of the original have a stand-in' % (k['landmarks_made'], k['landmarks']), must=False)
        gate.row(rows, 'sound', False, 'no sounds of its own: you hear the host map', must=False)
        R.add(rows)
        R.facts['tour'] = {'dead_spawn_rooms': dead, 'rooms_without_navmesh': off}
        fit = next((t for _l, t in d['lines'] if t.startswith('Navmesh fit')), '')
        return fit.split('.')[0] or 'checked'

    def script():
        d = S['ready']
        S['gsc'] = d['gsc']
        text, zeros = gsc.no_zero(V.read(d['gsc']))
        S['mod'], S['text'], S['host'] = os.path.basename(d['mod']), text, d['host']
        S['look'], S['look_file'] = os.path.basename(d['look']['mod']), os.path.basename(d['look']['gsc'])
        S['look_text'], more = gsc.no_zero(V.read(d['look']['gsc']))
        ok, words = walls(text)
        rows = []
        gate.row(rows, 'walls', ok, words)
        gate.row(rows, 'walls', False, HELD.get(S['host'], 'whether these walls stop a player on %s is only known from a match' % R.facts['host']), must=False)
        if not R.add(rows):
            raise Stop('This map would have no working walls: ' + words)
        if not re.match('^blackwing_import_[a-z0-9_]+$', S['mod']) or not re.match('^blackwing_lookalike_[a-z0-9_]+$', S['look']):
            raise Stop('The chain made mods with strange names: %s, %s' % (S['mod'], S['look']))
        zeros = len(zeros) + len(more)
        return '%s (walls, %d bytes) and %s (what you see, %d bytes)%s' % (
            S['mod'], len(text), S['look'], len(S['look_text']), ', %d lines with a written 0 repaired' % zeros if zeros else '')

    def comp():
        S['sizes'], R.facts['compile'], said = {}, {}, []
        for what, mod, file, text in (('walls', S['mod'], os.path.basename(S['gsc']), S['text']), ('look', S['look'], S['look_file'], S['look_text'])):
            w = os.path.join(R.work, 'one_click', 'compile_' + what)
            p = os.path.join(w, 'in', file)
            V.write(p, text)
            res = gsc.compile_script(p, w, E.tools)
            R.facts['compile'][what] = {k: v for k, v in res.items() if k != 'gscc'}
            if not R.add(gate.compiled(res)):
                raise Stop('The script %s did not pass: %s' % (file, res.get('detail')))
            S['sizes'][(mod, file)] = os.path.getsize(res['gscc'])
            said.append('%s: %s' % (what, res['detail']))
        return ' | '.join(said)

    def checks():
        en = menu.switches(V.read(E.mods_json))['enabled']
        S['switches'] = {f: False for f in others(E, (S['mod'], S['look'])) if en.get(f, True)}
        S['switches'].update({S['mod']: True, S['look']: True})
        rows, R.facts['memory'], S['switches'] = fit(E, S['switches'], S['sizes'], en, S['host'])
        gate.row(rows, 'room', S['host'] != V.HOST or en.get('blackwing_own_maps') is not True,
                 'its host map %s is not shared with the real BO3 maps' % R.facts['host'] if S['host'] != V.HOST else
                 'it builds on every start of %s, the host of the real BO3 maps too: take it out before you play one of those' % R.facts['host'], must=False)
        R.add(rows)
        bad = [r['text'] for r in R.rows if r['must'] and not r['ok']]
        if bad:
            raise Stop('%d checks say no, so nothing goes into Kronos: %s' % (len(bad), ' | '.join(bad[:6])))
        return '%d checks passed, %d notes' % (sum(r['ok'] for r in R.rows), sum(not r['ok'] for r in R.rows))

    def package():
        texts = {'%s/scripts/%s' % (S['mod'], os.path.basename(S['gsc'])): S['text'], '%s/mod.json' % S['mod']: V.read(os.path.join(S['ready']['mod'], 'mod.json')),
                 '%s/scripts/%s' % (S['look'], S['look_file']): S['look_text'], '%s/mod.json' % S['look']: V.read(os.path.join(S['ready']['look']['mod'], 'mod.json'))}
        dst = os.path.join(R.work, 'one_click', 'package_' + V.stamp())
        h = I.make(E, name, R.facts['title'], dst, texts, {}, {}, S['switches'], R.rows, host=S['host'], stores=stores(E, S['ready']['key'], S['ready']['look']['key'], R.self_tour), sizes=S['sizes'])
        I.verify(dst)
        R.facts['package'] = dst
        if R.self_tour:
            R.facts['after_the_match'] = 'py -3.12 tools\\tour_report.py %s --no-md' % S['ready']['key']
            log('   the map tests itself in the next match (it moves you through the rooms); afterwards: ' + R.facts['after_the_match'])
        return '%d files, checksums right: %s' % (len(h['files']), dst)

    def inst():
        rec = I.install(E, R.facts['package'], confirm, log)
        R.facts['installed'], R.facts['receipt'] = True, rec and rec['id']
        return 'in Kronos: start a solo match on %s' % R.facts['host']
    try:
        for key, fn in (('pc', pc), ('source', source), ('convert', conv), ('tour', tour), ('zones', lambda: 'not needed: it uses BO7\'s own props'),
                        ('script', script), ('compile', comp), ('checks', checks), ('package', package)) + ((('install', inst),) if confirm else ()):
            R.stage(key, fn)
    except Stop as e:
        R.report('stopped', str(e))
        raise
    except Exception as e:
        R.report('failed', '%s: %s' % (type(e).__name__, e))
        raise
    return R.report('installed' if R.facts.get('installed') else 'package ready')


def fit(E, switches, sizes, on, host):
    """-> rows, numbers, switches. Script memory of Kronos: a big map does not fit beside the script of the real BO3 maps. Those play on
    another host map, so their script may rest while this map is in; undo switches it on again."""
    rows, m = gate.memory(E, switches, sizes)
    if gate.passed(rows) or host == V.HOST or on.get(I.OWN_MOD) is not True:
        return rows, m, switches
    alone = dict(switches, **{I.OWN_MOD: False})
    again, n = gate.memory(E, alone, sizes)
    if not gate.passed(again):
        return rows, m, switches
    gate.row(again, 'room', False, 'its scripts do not fit beside those of your real BO3 maps (%s), so that mod is switched off while this map is in. '
             'Undo of this map switches it on again' % I.OWN_MOD, must=False)
    return again, n, alone


def cli(E, name, confirm, tour=False):
    if not name:
        for m in catalog(E):
            print('%-26s %-28s %s' % (m['map'], m['title'], m['state']))
        print('Any other project in %s works too: give its name.' % folder(E))
        return 0
    from . import pipeline as P
    r = P.Run(E, name)
    r.self_tour = tour
    d = run(E, name, confirm=confirm, runner=r)
    print('\n%s: %s' % (d['title'], d['state']))
    print('Package: %s' % d['facts']['package'])
    print('Not played yet: only a match in BO7 shows that the map works.')
    return 0
