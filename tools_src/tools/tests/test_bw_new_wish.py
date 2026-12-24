"""Who wears the new characters: one click for you and the zombies, on the stand-in game folder of test_bw_new_characters.py. Nothing of the real game or of the
real zombie settings is touched, acts.exe is never started. The window tests stand outside the screen."""
import hashlib, importlib.machinery, importlib.util, json, os, sys, threading, time, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_bw_new_characters as T
import bw_new_wish as W

N, M, O, C, B, K, rd, wr, quiet = T.N, T.M, T.O, T.C, T.B, T.K, T.rd, T.wr, T.quiet
P = T.Button.P
Button_look = T.Button.One.at_look
LOAD, SAVE, DATA = B.load, B.save, B.DATA_JSON
SCRIPT = lambda d: 'script ' + ' '.join(sorted(b['body'] for b in B.sw_section(d)['bodies'] if b.get('map') == 'own'))      # what the settings make


class Power(BaseException):
    """the PC goes off: nothing may catch it"""


class Room(unittest.TestCase):
    for _n in ('switches', 'pick', 'fake_put', 'bundle', 'map_packs', 'game', 'setup_', 'fake_pack', 'fake_build', 'click', 'child', 'socket', 'zone', 'skin', 'file', 'add', 'table', 'heroes', 'good'):
        locals()[_n] = getattr(T.New, _n)

    def setUp(s):
        T.New.setUp(s)
        s.data = s.root + '/proto/data/enemies/enemies.json'
        with open(DATA, encoding='utf-8') as f:
            wr(s.data, f.read())
        s.builds = 0
        live = lambda: rd(B.MOD_GSC).decode() if os.path.isfile(B.MOD_GSC) else None
        for obj, k, v in ((B, 'DATA_JSON', s.data), (B, 'load', LOAD), (B, 'gen_gsc', SCRIPT), (C.S, 'kronos_dir', lambda: s.k), (O, '_build', s.build), (C, 'written', lambda: live() == SCRIPT(LOAD()) == s.loads)):
            q = mock.patch.object(obj, k, v); q.start(); s.addCleanup(q.stop)
        C.S._PACKS.clear()
        s.assertTrue(os.path.abspath(B.DATA_JSON).startswith(os.path.abspath(s.root)))

    def build(s, args, line):
        """enemy_build.py: writes what the settings make now"""
        if args[0] != 'build':
            return T.Button.One.fake_build(s, args, line)
        if not s.build_ok:
            return False, 'GSC compiles'
        s.builds += 1
        d, new = '%s/w%d_%d' % (B.BACKUP_ROOT, s.builds, time.time_ns()), SCRIPT(LOAD())
        wr(d + '/x', new); wr(d + '/' + B.GSC_NAME, rd(B.MOD_GSC)); P.record(d, B.GSC_NAME, 't', d + '/x'); wr(B.MOD_GSC, new); s.fake_pack(line)
        return True, ''

    def ask(s):
        return W.ask(s.g, N.waiting(s.g, False))

    def worn(s):
        return C.S.own_listed(C.B.sw_section(C.B.load()))

    def wants(s):
        return [(r['name'], r['you'], r['zombies'], r.get('idx')) for r in W.wishes(s.g)]

    def on(s):
        return sorted(p for p, r in M.packs(s.g).items() if r['on'])

    # ---------------------------------------------------------------- the one click
    def test_one_click_for_you_and_the_zombies_and_one_undo(s):
        before, data = s.game(), rd(s.data)
        s.file('darth talon.glb'); s.assertTrue(s.ask()); s.assertFalse(s.ask()); s.assertEqual(s.wants(), [('Darth Talon', True, True, None)])
        n = O.look(s.g); s.assertEqual((n['todo'], n['then'], n['you'], n['wear'], n['stop']), (['new', 'ready', 'hero', 'zombies'], [], 'Darth Talon', ['Darth Talon'], '')); s.assertEqual(rd(s.data), data)
        d = s.click(); s.assertEqual((d['done'], d['name'], d['notes']), (['new', 'ready', 'hero', 'zombies'], 'Darth Talon', []))
        s.assertEqual(M.picked(s.g), (745, 'bw_ch_darth_talon')); s.assertTrue(M.status(s.g)['in']); s.assertEqual(M.entry(s.g).split('.')[1], '4')
        s.assertIn('bw_ch_darth_talon', s.worn()); s.assertIn(b'bw_ch_darth_talon', rd(B.MOD_GSC)); s.assertEqual(s.builds, 1)                                # the script is written once, with him in it
        s.assertEqual(s.on(), ['bw_own_chars_01', 'bw_own_chars_13']); s.assertEqual(s.wants(), []); s.assertEqual(json.loads(rd(W._file()))['rows'], [])
        n = O.look(s.g); s.assertEqual((n['todo'], n['notes'], n['you'], n['wear']), ([], [], '', [])); s.assertEqual(s.click()['done'], [])
        O.undo(s.g, quiet); same = lambda g: {k: v for k, v in g.items() if 'blackwing_sw_zombies' not in k and not k.endswith('picks.json')}
        s.assertEqual(same(s.game()), same(before)); s.assertEqual(rd(s.data), data); s.assertEqual(M.picked(s.g)[0], 51); s.assertIsNone(O.last(s.g)); s.assertFalse(B.sw_state()[0])
        s.assertEqual(s.wants(), [('Darth Talon', True, True, 745)])                                                                                          # and the wish is open again
        n = O.look(s.g); s.assertEqual((n['todo'], n['name']), (['ready', 'hero', 'zombies'], 'Darth Talon'))
        s.assertEqual(s.click()['done'], ['ready', 'hero', 'zombies']); s.assertEqual((M.picked(s.g)[0], s.wants(), len(s.zones)), (745, [], 1)); s.assertIn('bw_ch_darth_talon', s.worn())

    def test_everything_was_in_already(s):
        """the second new character: only one small click more. look() says what will come up behind it"""
        s.click(); s.file('kira.glb'); s.ask(); n = O.look(s.g); s.assertEqual((n['todo'], n['then'], n['name'], n['you']), (['new'], ['ready', 'hero', 'zombies'], 'Hero 51', 'Kira'))
        s.assertEqual(s.click()['done'], ['new', 'ready', 'hero', 'zombies']); s.assertEqual(M.picked(s.g)[0], 745); O.undo(s.g, quiet); s.assertEqual((M.picked(s.g)[0], M.status(s.g)['in']), (51, True))

    def test_the_four_answers(s):
        s.click()
        for name, you, z in (('both', 1, 1), ('me', 1, 0), ('them', 0, 1), ('none', 0, 0)):
            s.file(name + '.glb', 100 + len(name) + you); s.ask(); W.choose('file:%s.glb' % name, name, you=you, zombies=z)
            was = M.picked(s.g)[0]; d = s.click(); i = s.heroes()[-1]['idx']; s.assertEqual(s.heroes()[-1]['row']['name'], name.upper())
            s.assertEqual(d['done'], ['new', 'ready'] + ['hero'] * you + ['zombies'] * z, name); s.assertEqual(M.picked(s.g)[0], i if you else was, name); s.assertEqual('bw_ch_' + name in s.worn(), bool(z), name); s.assertEqual(s.wants(), [], name)

    def test_several_at_once(s):
        s.file('rex.glb', 11); s.file('ahsoka.glb', 12); s.file('cody.glb', 13); s.ask(); s.assertEqual([(a, b, c) for a, b, c, _i in s.wants()], [('Ahsoka', True, True), ('Cody', False, True), ('Rex', False, True)])
        W.choose('file:rex.glb', 'Rex', you=True); s.assertEqual([r['name'] for r in W.wishes(s.g) if r['you']], ['Rex']); s.assertEqual(W.line(s.g, N.waiting(s.g, False)), 'Ahsoka for the zombies, Cody for the zombies and Rex for you and the zombies')
        s.click(); s.assertEqual(M.want_of(s.g, M.packs(s.g))[3][2], 'REX'); s.assertLessEqual({'bw_ch_rex', 'bw_ch_cody', 'bw_ch_ahsoka'}, s.worn()); s.assertEqual((s.builds, len(s.zones)), (1, 1))

    def test_a_folder_with_two_of_them(s):
        wr(s.box + '/pack/ahsoka.glb', T.model(11)); wr(s.box + '/pack/rex.glb', T.model(12)); s.ask(); s.assertEqual(s.wants(), [('Pack', True, True, None)])
        s.click(); s.assertEqual(M.want_of(s.g, M.packs(s.g))[3][2], 'AHSOKA'); s.assertLessEqual({'bw_ch_rex', 'bw_ch_ahsoka'}, s.worn()); s.assertEqual(s.wants(), [])

    def test_one_of_a_folder_is_refused(s):
        wr(s.box + '/pack/ahsoka.glb', T.model(11)); wr(s.box + '/pack/rex.glb', T.model(12, bad='it has no skeleton.')); s.ask(); d = s.click()
        s.assertIn('Rex did not come in', ' '.join(d['notes'])); s.assertEqual(M.want_of(s.g, M.packs(s.g))[3][2], 'AHSOKA'); s.assertEqual(s.wants(), [])

    def test_a_refused_one_loses_its_wish(s):
        s.file('bad.glb', bad='it has no skeleton.'); s.ask(); d = s.click(); s.assertEqual(d['done'], ['new', 'ready', 'hero', 'zombies']); s.assertIn('Bad did not come in', d['notes'][0]); s.assertEqual((s.wants(), M.picked(s.g)[0]), ([], 51))
        s.assertFalse(s.ask()); s.file('bad.glb', 99); s.assertTrue(s.ask()); s.assertEqual(s.wants(), [('Bad', True, True, None)])                                 # a better file: asked again

    def test_the_same_file_again(s):
        """he is there already: the wish is for him, not for nobody"""
        s.file('kira.glb'); s.click(); s.assertEqual(M.picked(s.g)[0], 51); s.file('kira.glb'); s.ask(); d = s.click(); s.assertIn('there already', ' '.join(d['notes'])); s.assertEqual(M.picked(s.g)[0], 745); s.assertIn('bw_ch_kira', s.worn()); s.assertEqual(s.wants(), [])
        s.file('kira.glb', 5001); s.ask(); s.click(); s.assertEqual((s.wants(), M.picked(s.g)[0]), ([], 745))                                                      # another one with his name is refused

    def test_an_old_file_had_the_same_name(s):
        s.file('scene one.glb', 5); s.click(); s.file('scene one.glb', 6); s.ask(); r = json.loads(rd(W._file()))['rows'][0]; s.assertEqual(len(r['before']), 1); os.replace(s.box + '/scene one.glb', s.root + '/away'); s.assertEqual(s.wants(), [])

    # ---------------------------------------------------------------- cut off
    def test_cut_off_at_every_write_1(s):
        s.cut_off(1)

    def test_file_in_use_is_tried_again(s):
        """another program has his file open: that is not the file's fault, his wish stays and the next click brings him in"""
        s.file('kira.glb'); s.ask()

        def busy(path, *_a, **_k):
            raise PermissionError(13, 'The process cannot access the file', path)
        with mock.patch.object(T.FAKE_IN, 'convert', busy):
            d = s.click()
        s.assertIn('another program has kira.glb open', ' '.join(d['notes'])); s.assertTrue(s.wants())
        s.assertIn('new', s.click()['done']); s.assertEqual(M.picked(s.g)[0], 745)

    def test_refused_file_does_not_hide_the_good_one(s):
        """a folder with a good and a bad character, cut off in the pack build: the good one still waits and comes in"""
        wr(s.box + '/pack/ahsoka.glb', T.model(11)); wr(s.box + '/pack/rex.glb', T.model(12, bad='it has no skeleton.')); s.ask()

        def die(*a):
            raise Power()
        with mock.patch.object(N, 'build', die), s.assertRaises(Power):
            s.click()
        s.assertIn(('Ahsoka', 'made', ''), [(i['name'], i['kind'], i['why_not']) for i in N.waiting(s.g, False)])
        s.assertIn('new', O.look(s.g)['todo']); s.assertIn('new', s.click()['done']); s.assertEqual(M.want_of(s.g, M.packs(s.g))[3][2], 'AHSOKA')

    def test_cut_off_at_every_write_2(s):
        s.cut_off(2)

    def test_cut_off_at_every_write_3(s):
        s.cut_off(3)

    def cut_off(s, start):
        """the PC goes off at the n-th write of the click: the next click ends it, nothing of the wish is lost, and undo brings the old settings"""
        data, n, seen = rd(s.data), start - 3, set()
        real = K.write_atomic, SAVE, N._rename, M.write
        while True:
            n += 3; left = [n]; name = 'x%03d' % n; s.file(name + '.glb', 100 + n); s.ask(); jobs = len(O.clicks(s.g))

            def dies(f):
                def g(*a, **k):
                    left[0] -= 1
                    if left[0] <= 0:
                        raise Power()
                    return f(*a, **k)
                return g
            with mock.patch.object(K, 'write_atomic', dies(real[0])), mock.patch.object(B, 'save', dies(real[1])), mock.patch.object(N, '_rename', dies(real[2])), mock.patch.object(M, 'write', dies(real[3])):
                try:
                    s.click(); done = True
                except (Power, K.Stop):                                  # no write works any more, not even the way back
                    done = False
            if not done:
                seen.add(tuple(O.look(s.g)['todo'])); s.click()
            at = '%d %s' % (n, name); i = next((h['idx'] for h in s.heroes() if h['row']['name'] == name.upper()), None); s.assertIsNotNone(i, (at, N.waiting(s.g, False), O.look(s.g)['notes']))
            s.assertEqual(M.picked(s.g)[0], i, at); s.assertIn('bw_ch_' + name, s.worn(), at); s.assertIn(('bw_ch_' + name).encode(), rd(B.MOD_GSC), at); s.assertEqual(O.look(s.g)['todo'], [], at); s.assertEqual(s.wants(), [], at); s.assertTrue(M.status(s.g)['in'])
            if done or n >= 200:
                break
        print('cut off at the writes %d, %d ... %d; %d kinds of what was left to do' % (start, start + 3, n - 3, len(seen))); s.assertGreater(n, 25); s.assertTrue(done)
        while O.last(s.g):
            O.undo(s.g, quiet)
        s.assertEqual(rd(s.data), data); s.assertEqual(M.picked(s.g)[0], 51); s.assertEqual(rd(B.MOD_GSC), b'old')

    def test_the_undo_is_cut_off_too(s):
        data = rd(s.data); s.file('kira.glb'); s.ask(); s.click(); n = 0
        while O.last(s.g):
            n += 1; left = [n]; f = K.write_atomic

            def dies(*a, **k):
                left[0] -= 1
                if left[0] <= 0:
                    raise Power()
                return f(*a, **k)
            with mock.patch.object(K, 'write_atomic', dies):
                try:
                    O.undo(s.g, quiet)
                except (Power, K.Stop):                                  # no write works any more, not even the way back
                    pass
        s.assertEqual(rd(s.data), data); s.assertEqual((M.picked(s.g)[0], rd(B.MOD_GSC)), (51, b'old')); s.assertEqual(s.wants(), [('Kira', True, True, 745)]); s.assertGreater(n, 1)

    def test_stopped_and_bo7_in_the_middle(s):
        s.file('kira.glb'); s.ask(); stop = threading.Event(); s.child_do = lambda kind, j: stop.set() if kind == 'pack' else None
        with s.assertRaises(O.Cancelled):
            s.click(stop=stop)
        s.assertEqual(s.wants(), [('Kira', True, True, None)]); real, n, said = O.wait_closed, [0], []

        def opens(kind, j):
            n[0] += 1; s.open = 'BO7' if n[0] == 1 else s.open
        s.child_do = opens
        with mock.patch.object(O, 'wait_closed', lambda *a: T.Button.One.shut(s, real, *a)):
            s.click(waiting=said.append)
        s.assertIn('BO7', said); s.assertEqual((M.picked(s.g)[0], s.wants()), (745, [])); s.assertIn('bw_ch_kira', s.worn())

    def test_the_new_part_fails_and_the_wish_waits(s):
        s.file('kira.glb'); s.ask(); s.disk = {'C': 3., 'E': 50.}; d = s.click(); s.assertEqual(d['name'], 'Hero 51'); s.assertIn('drive C:', d['notes'][0]); s.assertEqual(s.wants(), [('Kira', True, True, None)])
        s.disk = {'C': 50., 'E': 50.}; s.assertEqual(s.click()['name'], 'Kira')

    # ---------------------------------------------------------------- what else can happen
    def test_the_zombies_fail_and_the_way_back(s):
        data = rd(s.data); s.file('kira.glb'); s.ask(); s.build_ok = False
        with s.assertRaisesRegex(K.Stop, 'did not go in: GSC compiles'):
            s.click()
        s.assertIn('bw_ch_kira', s.worn()); s.assertEqual(O.look(s.g)['todo'], ['zombies']); O.undo(s.g, quiet); s.assertEqual((rd(s.data), M.picked(s.g)[0]), (data, 51)); s.assertEqual(s.wants(), [('Kira', True, True, 745)])

    def test_the_settings_were_changed_since(s):
        """somebody put Yoda on the zombies after the click: undo takes only the new one off"""
        s.file('kira.glb'); s.ask(); s.click(); d = B.load(); sec = d['star_wars_zombies'] = B.sw_section(d); sec['classes']['robed']['pct'] = 7; B.save(d)
        O.undo(s.g, quiet); s.assertNotIn('bw_ch_kira', s.worn()); s.assertEqual(B.sw_section(B.load())['classes']['robed']['pct'], 7)

    def test_a_settings_file_that_cannot_be_written(s):
        s.file('kira.glb'); s.ask()
        with mock.patch.object(B, 'save', side_effect=OSError(13, 'no')):
            d = s.click()
        s.assertIn('not on the zombies yet', ' '.join(d['notes'])); s.assertEqual(M.picked(s.g)[0], 745); s.assertEqual(s.wants(), [('Kira', False, True, 745)]); s.assertEqual(O.look(s.g)['todo'], ['zombies'])                  # his pack is on already
        s.click(); s.assertIn('bw_ch_kira', s.worn()); s.assertEqual(O.look(s.g)['todo'], [])

    def test_another_hero_is_clicked_while_one_waits(s):
        s.file('kira.glb'); s.ask(); d = s.click(72, 4); s.assertEqual((d['name'], M.picked(s.g)[0]), ('Hero 72', 72)); s.assertIn('bw_ch_kira', s.worn()); s.assertEqual(s.wants(), []); s.assertEqual(O.look(s.g)['todo'], [])

    def test_he_was_the_operator_already(s):
        """cut off right after he became the operator, then another hero was picked in the game: the old wish does not take that back"""
        s.file('kira.glb'); s.ask(); W.choose('file:kira.glb', 'Kira', zombies=False); real = W.done
        with mock.patch.object(W, 'done', side_effect=Power()), s.assertRaises(Power):
            s.click()
        s.assertEqual(M.picked(s.g)[0], 745); s.pick(72); s.assertEqual(s.wants(), []); s.click(); s.assertEqual(M.picked(s.g)[0], 72); s.assertIs(W.done, real)

    def test_no_room_for_the_new_one(s):
        """he does not fit: that is said, and the operator from before stays in"""
        s.click(); s.file('kira.glb', 570_000); s.ask(); real = M.plan

        def plan(game, hero=None, also=(), zombies=True):
            if hero == 745:
                raise K.Stop('KIRA does not fit: no room. Switch another map or gun pack off first.')
            return real(game, hero, also, zombies)
        with mock.patch.object(M, 'plan', plan):
            d = s.click(); s.assertEqual((d['name'], M.picked(s.g)[0]), ('Hero 51', 51)); s.assertIn('KIRA does not fit', ' '.join(d['notes'])); s.assertEqual(s.wants(), [('Kira', True, False, 745)]); s.assertIn('bw_ch_kira', s.worn())
        s.assertEqual(s.click()['name'], 'Kira'); s.assertEqual(s.wants(), [])

    def maps(s, n, pts=10):
        """map packs that are on everywhere"""
        for i in range(n):
            d = 'bw_own_map_%02d' % i; wr('%s/%s/mod.ff' % (s.mods, d), 'z'); wr('%s/%s/bw_models.json' % (s.mods, d), json.dumps({'models': [{'model': 'm%d' % i, 'verts': pts}]}))
            wr('%s/%s/mod.json' % (s.mods, d), json.dumps({'name': d, 'zone_load': 'per_map', 'zone_maps': list(M.ALL_MAPS)})); s.en[d] = True
        s.en.update({k: v for k, v in json.loads(rd(s.k + '/mods.json'))['enabled'].items() if k not in s.en or 'chars' in k}); s.switches()

    def test_no_room_for_his_pack_the_wish_stays_open(s):
        """all maps full: no zombie can wear him, so the wish is not fulfilled, and it is said with his name"""
        s.maps(K.ZONES - 1); s.file('kira.glb'); s.ask(); W.choose('file:kira.glb', 'Kira', you=False); log = []; s.steps = []; d = O.run(s.g, None, None, log.append, lambda *a: s.steps.append(a[:2]))
        s.assertNotIn('The zombies wear Kira.', log); s.assertNotIn('bw_ch_kira', s.worn()); s.assertNotIn('bw_own_chars_13', s.on()); s.assertEqual(s.wants(), [('Kira', False, True, 745)])
        why = 'The zombies cannot wear Kira yet: Ashes would get 15 model packs, the most is 14. Switch a map or gun pack off, then press the button again.'
        s.assertIn(why, d['notes']); s.assertFalse([n for n in d['notes'] if n.startswith('Pack 13')]); n = O.look(s.g); s.assertEqual((n['todo'], n['wear'], n['blocked']), ([], [], {W.wishes(s.g)[0]['place']: why})); s.assertEqual(O.open_points(n['notes']), ['The zombies cannot wear Kira yet'])
        s.en.update({k: False for k in s.en if k in ('bw_own_map_00', 'bw_own_map_01')}); s.switches(); s.assertEqual(O.look(s.g)['todo'], ['hero', 'zombies']); s.click()
        s.assertIn('bw_ch_kira', s.worn()); s.assertIn('bw_own_chars_13', s.on()); s.assertEqual((s.wants(), O.look(s.g)['blocked']), ([], {}))

    def test_he_does_not_fit_and_that_is_said(s):
        s.click(); s.maps(2, (K.POINTS - 5000) // 2); s.file('kira.glb', 300_000); s.ask(); s.click(); n = O.look(s.g); s.assertEqual((n['todo'], n['name'], s.wants()), ([], 'Hero 51', [('Kira', True, True, 745)]))
        s.assertEqual(O.open_points(n['notes']), ['KIRA does not fit', 'The zombies cannot wear Kira yet']); why = n['blocked'][W.wishes(s.g)[0]['place']]; s.assertIn('KIRA does not fit', why); s.assertIn('zombies cannot wear Kira yet', why); s.assertEqual(M.picked(s.g)[0], 51)

    def test_the_operators_cannot_go_in(s):
        s.file('kira.glb'); s.ask(); s.add(); W.settle(s.g)
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            n = O.look(s.g); s.assertEqual(n['todo'], ['zombies']); s.assertIn('not on this PC', list(n['blocked'].values())[0]); s.click(); s.assertNotIn('bw_ch_kira', s.worn())
        s.assertEqual(s.wants(), [('Kira', True, True, 745)])

    def test_the_one_for_you_is_refused(s):
        s.file('ahsoka.glb', bad='it has no skeleton.'); s.file('rex.glb', 5); s.ask(); d = s.click(); s.assertEqual((d['name'], M.picked(s.g)[0]), ('Hero 51', 51)); s.assertIn('Ahsoka was meant to be your operator, so your operator did not change.', d['notes'])
        s.file('cody.glb', 6); s.ask(); s.assertNotIn('meant to be', ' '.join(s.click()['notes']))

    def test_the_same_zip_again(s):
        import zipfile

        def find(p):
            if p.lower().endswith('.zip'):
                d = OC.OUT + '/_model_in/u%d' % time.time_ns(); s.assertTrue(d.startswith(N.room())); os.makedirs(d); zipfile.ZipFile(p).extractall(d); return T.fake_find(d)
            return T.fake_find(p)

        def z():
            with zipfile.ZipFile(s.box + '/kira.zip', 'w') as f:
                f.writestr('kira/kira.glb', T.model(50))
        OC = T.OC; out = OC.OUT
        with mock.patch.object(T.FAKE_IN, 'find', find):
            z(); s.ask(); W.choose('file:kira.zip', 'Kira', you=False, zombies=False); s.click(); s.assertEqual((M.picked(s.g)[0], 'bw_ch_kira' in s.worn()), (51, False))
            OC.OUT = 'before'; z(); s.ask(); s.assertEqual(W._models(s.box + '/kira.zip'), [N.read()['heroes'][0]['key']]); s.assertEqual(OC.OUT, 'before'); OC.OUT = out
            d = s.click(); s.assertIn('there already', ' '.join(d['notes'])); s.assertEqual(M.picked(s.g)[0], 745); s.assertIn('bw_ch_kira', s.worn()); s.assertEqual(s.wants(), [])
        wr(s.box + '/broken.zip', 'no zip'); s.ask(); W.mark(); s.click()                                 # one that cannot be opened stops nothing

    def test_a_wish_file_of_another_version(s):
        s.file('kira.glb'); s.ask(); row = {'place': 'file:kira.glb'}
        for rows in ([row], 5, None, ['x', {}, dict(row, you='yes', before=5, keys=None)], {'a': 1}):
            wr(W._file(), json.dumps({'format': W.FORMAT, 'rows': rows})); s.assertIn('new', O.look(s.g)['todo']); W.people(s.g); s.ask(); W.settle(s.g); W.done([]); W.back([])
        s.assertEqual(s.click()['name'], 'Kira')

    def test_the_undo_is_stopped_and_the_big_button_is_pressed(s):
        """BO7 opened at every look of the undo: the big button ends the undo, and the click after it brings the new one in again"""
        s.click(); data = rd(s.data); n, at, first = 1, Button_look, True
        while True:
            n += 1
            if first:
                s.file('kira.glb'); s.ask(); first = False
            s.click(); s.assertEqual(M.picked(s.g)[0], 745, n); _said, opened = at(s, n, lambda: O.undo(s.g, quiet))
            if O.half_undone(s.g):
                s.assertEqual(s.click()['done'], ['repair'])
            elif opened:
                O.undo(s.g, quiet)
            s.assertEqual((rd(s.data), M.picked(s.g)[0], s.wants()), (data, 51, [('Kira', True, True, 745)]), n)
            if not opened:
                break
        print('BO7 opened at the looks 2 ... %d' % (n - 1)); s.assertGreater(n, 8)

    def test_nobody_is_picked_yet(s):
        wr(s.k + '/bo6/picks.json', '{}'); s.file('kira.glb'); s.ask(); W.choose('file:kira.glb', 'Kira', you=False); d = s.click(); s.assertEqual(d['done'], ['new', 'ready', 'zombies']); s.assertIn('No operator is picked yet', ' '.join(d['notes']))
        s.assertIn('The pack with Kira goes in together with an operator', ' '.join(d['notes'])); s.assertEqual(s.wants(), [('Kira', False, True, 745)]); s.assertNotIn('bw_ch_kira', s.worn()); s.assertEqual(O.look(s.g)['todo'], [])
        s.file('talon.glb'); s.ask(); d = s.click(); s.assertIn('bw_ch_kira', s.worn()); s.assertEqual(d['name'], 'Talon'); s.assertIn('pick Talon there', ' '.join(d['notes'])); s.assertIn('bw_own_chars_13', s.on()); s.assertEqual(s.wants(), [])      # no match was played yet: the game has no list of picks

    def test_the_scripts_were_changed_by_hand(s):
        wr(s.mods + '/blackwing_menu/lua/blackwing_operators_post.lua', 'somebody elses'); s.file('kira.glb'); s.ask(); n = O.look(s.g); s.assertEqual((n['todo'], n['then']), (['new', 'zombies'], [])); s.click(); s.assertEqual(s.wants(), [('Kira', True, True, 745)])

    def test_damaged_lists(s):
        s.file('kira.glb'); s.ask(); wr(W._file(), 'xx'); s.assertEqual(s.wants(), []); s.assertTrue(s.ask()); wr(N._list(), 'xx'); n = O.look(s.g); s.assertIn('cannot be read', ' '.join(n['notes'])); s.assertEqual(s.click()['name'], 'Hero 51')

    def test_his_number_changes(s):
        s.file('kira.glb'); s.ask(); s.build_ok = True; s.add(); W.settle(s.g); s.assertEqual(s.wants(), [('Kira', True, True, 745)])
        j = json.loads(rd(C.HEROES)); other = json.loads(json.dumps(j['heroes'][744])); other['idx'] = other['row']['idx'] = 745; other['row']['name'] = 'SOMEBODY ELSE'; j['heroes'][745] = other; wr(C.HEROES, json.dumps(j))
        lua = s.mods + T.LUA + T.HERO_LUA[0]; t = rd(lua).decode()
        s.add(); s.assertEqual(s.wants(), [('Kira', True, True, 746)]); s.assertTrue(t)

    def test_made_and_waits_for_a_look(s):
        s.file('kira.glb', look=['His arms look short.']); s.ask(); d = s.click(); s.assertEqual(O.open_points(d['notes']), ['Kira is made and not in yet']); p = W.people(s.g); s.assertEqual([(r['name'], r['state']) for r in p], [('Kira', 'look')])
        s.assertEqual(s.wants(), [('Kira', True, True, None)]); N.fine(p[0]['place']); s.assertEqual(s.click()['name'], 'Kira')

    def test_what_the_page_shows(s):
        s.file('kira.glb', 5); s.file('bad.glb', bad='it has no skeleton.'); s.add(); s.file('talon.glb'); wr(s.box + '/a.rar', 'x'); s.ask(); r = {x['name']: x for x in W.people(s.g)}
        s.assertEqual({k: v['state'] for k, v in r.items()}, {'Kira': 'made', 'Bad': 'out', 'Talon': 'waits', 'A': 'out'}); s.assertTrue(os.path.isfile(r['Kira']['picture'])); s.assertIn('no skeleton', r['Bad']['why_not']); s.assertEqual((W.words(r['Talon']), W.words(r['Kira'])), ('you + the zombies', 'nobody yet'))
        W.take_out(r['Bad']['place']); s.assertNotIn('Bad', [x['name'] for x in W.people(s.g)]); s.assertEqual(len(os.listdir(N.room() + '/taken_out')), 1)
        for bad in ('file:../x', 'file:none.glb', 'made:x'):
            with s.assertRaises(K.Stop):
                W.take_out(bad)


def studio():
    f = next(f for f in (os.path.join(T.PATCHED, 'bw_character_studio.pyw'), os.path.join(T.TOOLS, 'bw_character_studio.pyw')) if os.path.isfile(f))
    ld = importlib.machinery.SourceFileLoader('bw_character_studio_t', f); m = importlib.util.module_from_spec(importlib.util.spec_from_loader('bw_character_studio_t', ld)); ld.exec_module(m)
    return m


def cards(a):
    return {c['name']: (x['title'], c) for x in a.box.sections for c in x['cards']}


class Window(unittest.TestCase):
    """the real window. BW_TEST_SHOTS = a folder for pictures of it (then the test puts itself on a desktop of its own, BW_TEST_DESKTOP = hidden_desktop.py)"""
    for _n in [n for n in vars(Room) if not n.startswith(('test_', '__')) and callable(vars(Room)[n])]:
        locals()[_n] = vars(Room)[_n]

    def test_the_whole_way(s):
        import tkinter as tk
        import bw_ui as U
        U.install('Character Studio'); S = studio(); s.said, real, errs = [], U.dialog, []
        s.answer = lambda text, buttons: buttons[0][0]
        U.dialog = lambda _r, _t, text, buttons=(('ok', 'OK', 'primary'),), **k: (s.said.append((text, k.get('detail') or '')), s.answer(text, buttons))[1]; s.addCleanup(setattr, U, 'dialog', real)
        q = mock.patch.object(tk.Tk, 'report_callback_exception', lambda _s, t, v, b: errs.append('%s: %s' % (t.__name__, v))); q.start(); s.addCleanup(q.stop)
        for k, v in (('checks', lambda: []), ('last_match', lambda: {'map': '', 'lines': []}), ('my_operator', lambda: None)):          # the lower half of the first page: other tests
            q = mock.patch.object(C, k, v); q.start(); s.addCleanup(q.stop)
        root = tk.Tk(); root.geometry('+-5000+-5000'); a = S.App(root); a.game = lambda: (M, s.g); shots = os.environ.get('BW_TEST_SHOTS')
        if not shots:
            root.geometry('1400x860+-5000+-5000')

        def pump(t, until=None):
            end = time.time() + t
            while time.time() < end and not (until and until()):
                root.update(); time.sleep(.01)
            return until() if until else True

        def shot(name):
            pump(.6)
            if shots:
                DESK.grab(DESK.u.GetAncestor(root.winfo_id(), 2), os.path.join(shots, name + '.png'), 2)
        card = lambda name: next(c for x in a.box.sections for c in x['cards'] if c['name'] == name)
        press = lambda name, b: a.box.on_action(card(name)['key'], b)
        try:
            pump(1); a.shell.show('new'); pump(.6); s.assertEqual(sum(len(x['cards']) for x in a.box.sections), 0); shot('1_empty')
            src = s.root + '/Downloads'; [wr('%s/%s' % (src, n), T.model(v, **k)) for n, v, k in (('darth talon.glb', 9000, {}), ('captain_rex.glb', 8000, {}), ('statue.glb', 5, {'bad': 'no skeleton was found in it.'}))]; wr(src + '/skin.rar', 'x')
            a.put([src + '/' + n for n in ('darth talon.glb', 'captain_rex.glb', 'statue.glb', 'skin.rar')]); s.assertTrue(a.adding); a.go(); s.assertIn('being copied', s.said[-1][0])
            s.assertTrue(pump(20, lambda: not a.adding)); shot('2_added')
            s.assertEqual({c['name']: [b['text'] for b in c['buttons']] for c in a.box.sections[0]['cards']}, {'Captain Rex': ['You: yes', 'Zombies: yes'], 'Darth Talon': ['You: no', 'Zombies: yes'], 'Statue': ['You: no', 'Zombies: yes']}); s.assertIn('Unpack', card('Skin')['sub'])
            press('Darth Talon', 'you'); press('Statue', 'z'); pump(.3); s.assertEqual([b['text'] for n in ('Captain Rex', 'Darth Talon', 'Statue') for b in card(n)['buttons']], ['You: no', 'Zombies: yes', 'You: yes', 'Zombies: yes', 'You: no', 'Zombies: no']); shot('3_chosen')
            print('BUTTON', a.words4); s.assertIn('Darth Talon for you and the zombies', a.words4[1]); s.assertNotIn('minutes', a.words4[1]); s.assertEqual(a.new_b.sub, a.hero.sub)
            s.answer = lambda text, buttons: 'no' if text.startswith('Put ') else buttons[0][0]; a.go(); s.assertFalse(a.busy); print('QUESTION', *s.said[-1], sep='\n'); s.assertIn('Darth Talon becomes your operator', s.said[-1][1]); s.assertIn('now Captain Rex and Darth Talon too', s.said[-1][1])
            s.answer = lambda text, buttons: buttons[0][0]; a.go(); s.assertTrue(a.busy); s.assertEqual(a.shell.key, 'start'); pump(.4); shot('4_working'); s.assertTrue(pump(240, lambda: not a.busy)); pump(1)
            s.assertEqual([x for x in s.said if 'stopped' in x[0]], []); s.assertEqual(M.want_of(s.g, M.packs(s.g))[3][2], 'DARTH TALON'); s.assertLessEqual({'bw_ch_darth_talon', 'bw_ch_captain_rex'}, s.worn()); s.assertEqual({k for k, v in a.track.state.items() if v[0] == 'ok'}, {k for k, _w in S.STEPS + S.ZSTEPS}); shot('5_done'); print('DONE', a.words4, a.shell.console.text)
            a.shell.show('new'); pump(1); s.assertEqual([c['name'] for c in a.box.sections[3]['cards']], ['Darth Talon', 'Captain Rex']); s.assertIn('no skeleton', card('Statue')['sub']); shot('6_after')
            press('Statue', 'out'); pump(.3); s.assertNotIn('Statue', [c['name'] for x in a.box.sections for c in x['cards']])
            a.undo(); s.assertTrue(pump(120, lambda: not a.busy)); s.assertEqual(M.picked(s.g)[0], 51); a.shell.show('new'); pump(1); s.assertEqual([b['text'] for b in card('Darth Talon')['buttons']], ['Look', 'You: yes', 'Zombies: yes']); shot('7_undone'); print('AFTER UNDO', a.words4)
            s.said.clear(); wr(src + '/none/readme.txt', 'x'); a.put([src + '/gone.glb']); s.assertTrue(pump(20, lambda: not a.adding)); s.assertIn('not there any more', s.said[-1][1])
            U.dialog = real; root.after(900, lambda: (shots and shot_top(shots + '/8_look.png'), [w.destroy() for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()])); press('Darth Talon', 'see')
            s.assertEqual(errs, [])
        finally:
            U.dialog = lambda *a, **k: 'end'
            if not a.busy:
                a.close()

    def test_what_is_not_in_is_said(s):
        """full maps, many refused files, one that needs a look, an undo that was stopped: button, cards and question"""
        import tkinter as tk
        import bw_ui as U
        U.install('Character Studio'); S = studio(); real, errs, shots = U.dialog, [], os.environ.get('BW_TEST_SHOTS')
        for o, k, v in ((tk.Tk, 'report_callback_exception', lambda _s, t, v, b: errs.append('%s: %s' % (t.__name__, v))), (C, 'checks', lambda: []), (C, 'last_match', lambda: {'map': '', 'lines': []}), (C, 'my_operator', lambda: None)):
            q = mock.patch.object(o, k, v); q.start(); s.addCleanup(q.stop)
        s.addCleanup(setattr, U, 'dialog', real); s.click(); s.maps(2, (K.POINTS - 5000) // 2); s.file('kira.glb', 300_000); s.ask(); s.click(); s.file('ahsoka.glb', 14, look=['His arms look short.']); s.ask(); s.add()
        root = tk.Tk(); root.geometry('1180x720' + ('+0+0' if shots else '+-5000+-5000')); a = S.App(root); a.game = lambda: (M, s.g)

        def pump(t, until=None):
            end = time.time() + t
            while time.time() < end and not (until and until()):
                root.update(); time.sleep(.01)

        def shot(name):
            pump(.6)
            if shots:
                DESK.grab(DESK.u.GetAncestor(root.winfo_id(), 2), os.path.join(shots, name + '.png'), 2)

        def box(name, act):
            """the real question box: its size and its words"""
            got = []

            def snap():
                w = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable())
                got.append((w.winfo_height(), ' '.join(str(x.cget('text')) for f in w.winfo_children() for x in f.winfo_children() if isinstance(x, tk.Label))))
                shots and shot_top(os.path.join(shots, name + '.png')); w.destroy()
            root.after(700, snap); act(); return got[0]
        try:
            pump(1); a.shell.show('new'); pump(.6); shot('n1_not_everything'); print('BUTTON', a.words4)
            s.assertEqual(a.words4[0], 'Not everything is in the game'); s.assertTrue(a.words4[2]); s.assertIn('Hero 51 is in. KIRA does not fit, 2 more', a.words4[1])
            t, c = cards(a)['Kira']; s.assertEqual(t, 'Made'); s.assertIn('Not in yet. KIRA does not fit', c['sub']); s.assertEqual(c['pill'][1], 'warn')
            t, c = cards(a)['Ahsoka']; s.assertEqual((t, c['sub'], [b['text'] for b in c['buttons']]), ('Look at the picture first', 'His arms look short.', ['Look', 'Looks right', 'Take it out']))
            h, text = box('n2_question', a.go); s.assertTrue(text.startswith('Not everything is in the game.')); s.assertIn('Switch another map or gun pack off first', text); print('BOX', h, text)
            h, text = box('n3_card', lambda: a.new_click(cards(a)['Kira'][1]['key'], '')); s.assertIn('zombies cannot wear Kira yet', text)
            for i in range(34):
                s.file('bad statue number %d.glb' % i, i + 1, bad='no skeleton was found in it. The points are not joined to any bones, so it cannot move.')
            s.add(); s.file('rex.glb', 98); s.ask(); n = O.look(s.g); s.assertEqual((n['you'], n['wear'], n['name']), ('', ['Rex'], 'Hero 51')); a.read_new(); a.face(); pump(.4); shot('n4_many'); h, text = box('n5_many', a.go); print('BOX with 34 refused', h); s.assertLess(h, 640); s.assertIn('more characters are not in', text); s.assertIn('now Rex too', text); s.assertNotIn('Kira becomes', text); s.assertNotIn('Ahsoka', text)
            s.click(); s.assertEqual(M.picked(s.g)[0], 51); W.choose('file:rex.glb', 'Rex', you=True); d = s.click(72, 4); s.assertEqual(M.picked(s.g)[0], 72)
            Button_look(s, 6, lambda: O.undo(s.g, quiet)); s.assertTrue(O.half_undone(s.g)); a.face(); shot('n6_half'); print('BUTTON', a.words4); s.assertEqual(a.words4[0], 'Finish the undo')
            U.dialog = lambda _r, _t, text, buttons=(('ok', 'OK', 'primary'),), **k: buttons[0][0]; a.go(); s.assertTrue(a.busy); pump(60, lambda: not a.busy); s.assertFalse(O.half_undone(s.g)); s.assertEqual(M.picked(s.g)[0], 51); s.assertEqual(errs, []); shot('n7_finished')
        finally:
            U.dialog = lambda *a, **k: 'end'
            if not a.busy:
                a.close()


def shot_top(path):
    h = next((h for h, t, c in DESK.windows() if c == 'TkTopLevel' and t == 'Blackwing Character Studio' and DESK.u.GetWindow(h, 4)), None)
    if h:
        DESK.grab(h, path, 2)


if __name__ == '__main__':
    if os.environ.get('BW_TEST_SHOTS'):
        import ctypes
        spec = importlib.util.spec_from_file_location('hidden_desktop', os.environ['BW_TEST_DESKTOP']); DESK = importlib.util.module_from_spec(spec); spec.loader.exec_module(DESK); DESK.use()
        DESK.u.GetWindow.restype, DESK.u.GetWindow.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
        os.makedirs(os.environ['BW_TEST_SHOTS'], exist_ok=True)
    unittest.main()
