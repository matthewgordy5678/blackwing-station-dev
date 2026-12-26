"""The owner's put-in / take-out program on a stand-in game folder. Offline; says nothing about what BO7 does. py -3.12 -B test_nacht_map.py"""
import contextlib, io, json, os, shutil, sys, time, unittest
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H + '/live')
import nacht_map as T
REAL = 'C:/BO7 Kronos/cod25/kronos/'; ROOT = 'F:/bw_p0_run/own_map_empty_1222/standin'
OLD = 'F:/Blackwing_Backups/station_1541_before_install_1222/'
INFO = json.load(open(H + '/live/files.json'))
STATION = ['bw_own_battlefront_outbreak_' + x for x in ('00', '01', 'coll', 'sky', 'things')]


def tree(d):
    return {os.path.relpath(os.path.join(a, f), d).replace(os.sep, '/'): (T.sha(os.path.join(a, f)), os.stat(os.path.join(a, f)).st_mtime_ns) for a, _s, fs in os.walk(d) for f in fs
            if not os.path.relpath(a, d).replace(os.sep, '/').startswith('home')}


class Base:
    old = None

    def setUp(s):
        s.g = os.path.join(ROOT, time.strftime('%H%M%S_') + s._testMethodName + s.__class__.__name__); k = s.k = s.g + '/cod25/kronos/'
        os.makedirs(k + 'Assets/Audio/bw_guns'); os.makedirs(k + 'Logs'); open(k + 'Assets/Audio/bw_guns/a.wav', 'wb').write(b'x')
        src = s.old or REAL
        shutil.copy2(src + 'mods.json', k)
        for n in (T.SCRIPT, T.COMP):
            os.makedirs(os.path.dirname(k + n), exist_ok=True); shutil.copy2(s.old + n[5:] if s.old else REAL + n, k + n)
        for m in INFO['packs'] + STATION:
            os.makedirs(k + 'mods/' + m); shutil.copy2(REAL + 'mods/%s/mod.json' % m, k + 'mods/' + m); open(k + 'mods/%s/mod.ff' % m, 'wb').write(b'zone')
        s.start = tree(s.g)

    def run_(s, what):
        with contextlib.redirect_stdout(io.StringIO()) as o: r = T.main(what, s.g)
        return r, o.getvalue()

    def on(s): return json.load(open(s.k + 'mods.json', encoding='utf-8-sig'))['enabled']

    def test_in_and_out(s):
        was = s.on(); r, o = s.run_('in'); s.assertEqual(r, 0, o); now = s.on()
        s.assertEqual({m for m in now if now[m] and not was.get(m)} | {m for m in INFO['packs'] if now[m]}, set(INFO['packs']) | {T.MOD, T.PARTS})
        s.assertEqual([m for m in was if was[m] and not now[m]], [])                                  # nothing the owner has on goes off
        for m in INFO['packs']: s.assertEqual(json.load(open(s.k + 'mods/%s/mod.json' % m))['zone_maps'], ['zm_bw_nacht'])
        for m in STATION: s.assertEqual(json.load(open(s.k + 'mods/%s/mod.json' % m))['zone_maps'], ['zm_sat_firefly'])
        c = open(s.k + T.COMP, 'rb').read(16); s.assertEqual(c[8:16].hex(), '3540fcc5bd1ca430')
        s.assertGreaterEqual(os.stat(s.k + T.COMP).st_mtime_ns, os.stat(s.k + T.SCRIPT).st_mtime_ns)    # else Kronos would compile again
        s.assertFalse(os.path.exists(s.k + 'Assets/Audio'))
        mid = tree(s.g); s.assertEqual(s.run_('in')[0], 1); s.assertEqual(tree(s.g), mid)
        open(s.k + 'Logs/stock_mod_zones.log', 'w').write('run'); os.utime(s.k + 'Logs/stock_mod_zones.log', (time.time() + 5,) * 2)
        r, o = s.run_('out'); s.assertEqual(r, 0, o); s.assertIn('1 log files', o)
        os.replace(s.k + 'Logs/stock_mod_zones.log', s.g + '/home/l.log'); s.assertEqual(tree(s.g), s.start); s.assertEqual(s.run_('out')[0], 0)

    def steps(s): return ['mod', T.SCRIPT, 'mods/bw_nacht_tex/mod.json', 'mods/bw_own_prototype_things/mod.json', T.COMP, 'mods.json', 'audio']

    def test_fault_at_every_step(s):
        P = T.Place(s.g, s.g + '/home')
        for n in s.steps():
            s.assertIn('Everything is back', T.put_in(P, INFO, stop=n), n); s.assertEqual(tree(s.g), s.start, n)

    def test_killed_half_way(s):
        P = T.Place(s.g, s.g + '/home'); old = T.back
        for n in s.steps():
            T.back = lambda *a: ['dead']
            try: T.put_in(P, INFO, stop=n)
            finally: T.back = old
            r, o = s.run_('out'); s.assertEqual(r, 0, o); s.assertEqual(tree(s.g), s.start, n)

    def refused(s):
        t = tree(s.g); r, o = s.run_('in'); s.assertEqual(r, 1, o); s.assertEqual(tree(s.g), t); return o

    def test_strange_places(s):
        p = s.k + T.COMP; b = open(p, 'rb').read(); open(p, 'wb').write(b + b'x'); s.assertIn('script was changed', s.refused()); open(p, 'wb').write(b)
        p = s.k + 'mods/bw_own_prototype_03/mod.ff'; os.replace(p, s.g + '/home_ff'); s.assertIn('bw_own_prototype_03 is missing', s.refused()); os.replace(s.g + '/home_ff', p)
        p = s.k + 'mods.json'; b = open(p, 'rb').read(); d = json.loads(b.decode('utf-8-sig')); d['enabled']['stock_mod_zones'] = False
        open(p, 'w').write(json.dumps(d)); s.assertIn('stock_mod_zones', s.refused()); open(p, 'wb').write(b)
        p = s.g + '/cod25/zm_bw_nacht.ff'; open(p, 'wb').write(b'old'); s.assertIn('older file', s.refused())


class WithStation(Base, unittest.TestCase): pass


class BeforeStation(Base, unittest.TestCase):
    '''the script from before the Station: this package has no pair for it, so nothing may change'''
    old = OLD
    def test_in_and_out(s): s.assertIn('script was changed', s.refused())
    test_fault_at_every_step = test_killed_half_way = test_strange_places = None


class WithSevenMaps(Base, unittest.TestCase):
    '''package v3 is in: its script pair, Nacht on zm_sat_firefly with the floor pack bw_host_prototype_floor'''
    def setUp(s):
        super().setUp()
        for n in (T.SCRIPT, T.COMP): shutil.copy2('F:/Blackwing_Builds_OwnHosts_1222/v3/' + n, s.k + n)
        s.start = tree(s.g)
    test_fault_at_every_step = test_killed_half_way = test_strange_places = None


if __name__ == '__main__':
    unittest.main(verbosity=2)
