"""The heroes' own voices on the stand-in game folder of test_bw_my_operator.py: store, one click, undo, foreign files, script memory, the page.
Nothing of the real game is touched, no recording is played, acts.exe is never started. BW_TEST_SHOTS = a folder for pictures of the page."""
import contextlib, importlib.machinery, importlib.util, json, os, shutil, sys, time, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
STAGED = os.path.isdir(os.path.join(HERE, 'new_characters'))
for p in (os.path.join(HERE, '..', '..', 'tools'), os.path.dirname(HERE)) + ((os.path.join(HERE, 'new_characters'), os.path.join(HERE, 'new')) if STAGED else ()) + (HERE,):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, os.path.abspath(p))
import bw_characters                                                               # first: the parts below put their own folders in front, and tools/ may still have an older one
assert os.path.dirname(os.path.abspath(bw_characters.__file__)) == (os.path.join(HERE, 'new') if STAGED else os.path.dirname(HERE))
import test_bw_one_button as Button
import bw_hero_voices as V
import gsc_pool_check as G
M, O, K, C, B, rd, wr, quiet = Button.M, Button.O, Button.K, Button.O.C, Button.B, Button.rd, Button.wr, Button.quiet
sha = M._sha
OGG = lambda n: b'OggS' + bytes(24) + b'OpusHead' + n.encode()
A = lambda n: '%016x' % n
LINE = lambda n, text: {'alias': A(n), 'text': text, 'ms': 900}
TABLE = {'note': '', 'operators': [{'id': i, 'name': n, 'active': a, 'speaker': s, 'match': m, 'borrowed_until_now': None} for i, n, a, s, m in (
    (51, 'HERO 51', True, 'luke', 'own'), (72, 'HERO 72', True, 'rex', 'kind'), (32, 'HERO 32', True, None, 'silent'), (33, 'HERO 33', False, None, 'silent'))],
    'speakers': {'luke': {'name': 'Luke Skywalker', 'folder': 'bw_vo_luke', 'lines': {'round': [LINE(1, 'Luke Skywalker: Ready.')], 'hello': [LINE(1, 'Luke Skywalker: Ready.'), LINE(2, 'Luke Skywalker: Hello there.')]}},
                 'rex': {'name': 'Rex', 'folder': 'bw_vo_rex', 'lines': {'kill': [LINE(3, 'Rex: Nice shot.')], 'hello': [LINE(4, 'Rex: In the game already.')]}}},
    'files': {'bw_vo_luke/hash_%s.ogg' % A(1): 'to add', 'bw_vo_luke/hash_%s.ogg' % A(2): 'to add', 'bw_vo_rex/hash_%s.ogg' % A(3): 'to add', 'bw_vo_rex/hash_%s.ogg' % A(4): 'in the game'}}
ONE, TWO, THREE = [V.AUDIO + n for n in list(TABLE['files'])[:3]]


class Room(unittest.TestCase):
    for _n in ('switches', 'pick', 'fake_put', 'bundle', 'map_packs', 'game', 'setup_', 'dead', 'fake_pack', 'fake_build', 'click'):
        locals()[_n] = getattr(Button.One, _n)

    def setUp(s):
        Button.One.setUp(s)
        s.v, s.cache = s.root + '/voices', s.k + '/mods/bw_hero_voices/scripts/compiled/zm_bw_hero_voices.gscc'
        wr(s.k + '/%sbw_vo_rex/hash_%s.ogg' % (V.AUDIO, A(4)), OGG('4'))

    def voices(s, compiled=True, script='// voices 1', **more):
        """a finished store"""
        files = {V.SCRIPT: script.encode(), 'mods/bw_hero_voices/mod.json': b'{"name": "voices"}', ONE: OGG('1'), TWO: OGG('2'), THREE: OGG('3')}
        for r, b in files.items():
            wr(s.v + '/' + r, b)
        wr(s.v + '/voices.json', json.dumps(TABLE)); wr(s.v + '/voice_store.json', json.dumps(dict({'format': V.FORMAT, 'compiled': compiled, 'files': {r: sha(b) for r, b in files.items()}}, **more)))
        return files

    def without(s, g):
        return {k: v for k, v in g.items() if 'sw_zombies' not in k and not k.endswith('picks.json')}

    def inside(s, files):
        return [r for r, b in files.items() if os.path.isfile(s.k + '/' + r) and rd(s.k + '/' + r) == b]

    def mod_on(s):
        return json.loads(rd(s.k + '/mods.json'))['enabled'].get(V.MOD)


class Voices(Room):
    def test_no_store_and_not_compiled_is_silent(s):
        s.assertIn('not on this PC', V.state(s.g)['say']); s.assertIsNone(V.table())
        d = s.click(); s.assertEqual(d['notes'], [])
        for odd in (False, 'true', 1, None):
            s.voices(compiled=odd); n = O.look(s.g); s.assertEqual((n['todo'], n['notes'], n['voices']), ([], [], '')); s.assertIn('compile check', V.state(s.g)['say'])
        s.assertFalse(os.path.exists(s.mods + '/bw_hero_voices'))

    def test_in_with_the_one_click_and_out_with_one_undo(s):
        before, files = s.game(), s.voices(); n = O.look(s.g); s.assertEqual((n['todo'], n['voices']), (['ready', 'hero', 'zombies'], 'too'))
        d = s.click(); s.assertEqual((d['done'], d['notes']), (['ready', 'hero', 'zombies'], [])); s.assertEqual(s.inside(files), list(files)); s.assertIs(s.mod_on(), True)
        s.assertEqual(M.set_up(s.g), []); s.assertEqual(O.look(s.g)['todo'], []); s.assertEqual(V.state(s.g)['say'], 'The voices are in the game.')
        wr(s.cache, b'GSC\0\0\0\0\0' + b'name' * 2); O.undo(s.g, quiet)                                               # BO7 ran in between: its own compiled copy goes too
        s.assertEqual(s.without(s.game()), s.without(before)); s.assertFalse(os.path.exists(s.mods + '/bw_hero_voices')); s.assertEqual(sorted(os.listdir(s.k + '/Assets/Audio')), ['bw_vo_rex']); s.assertIsNone(s.mod_on())
        s.click(); s.assertEqual(s.inside(files), list(files)); O.undo(s.g, quiet)

    def test_only_the_voices_are_missing(s):
        s.click(); mid = s.game(); files = s.voices(); n = O.look(s.g); s.assertEqual((n['todo'], n['voices']), (['ready', 'hero'], 'only'))
        s.assertEqual(s.click()['done'], ['ready']); s.assertEqual(s.inside(files), list(files)); O.undo(s.g, quiet); s.assertEqual(s.without(s.game()), s.without(mid))

    def test_a_line_that_is_too_long_never_goes_in(s):
        page = lambda n: b'OggS' + bytes(2) + n.to_bytes(8, 'little') + bytes(12) + bytes([1, 3]) + b'abc'
        for n, ok in ((V.LONGEST, True), (V.LONGEST + 1, False), (462147, False)):
            wr(s.root + '/x.ogg', page(0) + page(n)); s.assertEqual(V.samples(s.root + '/x.ogg'), n)
            s.voices(); b = page(0) + page(n); wr(s.v + '/' + TWO, b); m = json.loads(rd(s.v + '/voice_store.json')); m['files'][TWO] = sha(b); wr(s.v + '/voice_store.json', json.dumps(m))
            st = V.state(s.g); s.assertEqual(bool(st['files']), ok); s.assertEqual('5.9 seconds' in st['note'], not ok)

    def test_the_table_goes_in_before_the_script_and_out_again(s):
        def with_table(text, script):
            files = s.voices(script=script); files[V.LINES] = text; wr(s.v + '/' + V.LINES, text); m = json.loads(rd(s.v + '/voice_store.json')); m['files'][V.LINES] = sha(text); wr(s.v + '/voice_store.json', json.dumps(m)); return files
        before, files = s.game(), with_table(b'{"values": {"h_51": "luke"}}', '// voices 1'); at = [r for r, _f, _h in V.state(s.g)['files']]; s.assertLess(at.index(V.LINES), at.index(V.SCRIPT))
        s.click(); s.assertEqual(sorted(s.inside(files)), sorted(files)); O.undo(s.g, quiet); s.assertEqual(s.without(s.game()), s.without(before)); s.click()
        files = with_table(b'{"values": {"h_51": "rex"}}', '// voices 2'); s.click(); s.assertEqual(sorted(s.inside(files)), sorted(files))             # a newer one replaces ours
        wr(s.k + '/' + V.LINES, b'mine'); with_table(b'{"values": {}}', '// voices 3'); n = V.state(s.g); s.assertEqual(n['files'], []); s.assertIn('changed by something else', n['say']); s.assertEqual(rd(s.k + '/' + V.LINES), b'mine')

    def test_somebody_elses_recording_stays(s):
        wr(s.k + '/' + ONE, 'another recording'); wr(s.k + '/' + THREE, OGG('3')); before = s.game(); s.voices(); d = s.click(); s.assertEqual(d['notes'], [])
        s.assertEqual(rd(s.k + '/' + ONE), b'another recording'); st = V.state(s.g); s.assertEqual((st['files'], st['kept']), ([], [ONE])); s.assertIn('Recordings with the same name that were there already stay: 1.', st['say'])
        s.assertEqual(O.look(s.g)['todo'], []); O.undo(s.g, quiet); s.assertEqual(s.without(s.game()), s.without(before))                    # the same file that was there already stays too

    def test_somebody_elses_mod_stays(s):
        s.voices(); wr(s.k + '/' + V.SCRIPT, 'put in by hand'); before = s.game(); st = V.state(s.g); s.assertEqual(st['files'], []); s.assertIn('did not put in', st['say'])
        s.click(); O.undo(s.g, quiet); s.assertEqual(s.without(s.game()), s.without(before))

    def test_a_newer_script_replaces_ours_and_its_compiled_copy(s):
        old = s.voices(); s.click(); wr(s.cache, b'GSC\0\0\0\0\0' + b'name' * 2); mid = s.game(); s.voices(script='// voices 2'); s.assertEqual(O.look(s.g)['voices'], 'only')
        s.assertEqual(s.click()['done'], ['ready']); s.assertEqual(rd(s.k + '/' + V.SCRIPT), b'// voices 2'); s.assertFalse(os.path.exists(s.cache))      # else BO7 may go on with the old one
        O.undo(s.g, quiet); s.assertEqual(s.without(s.game()), {k: v for k, v in s.without(mid).items() if not k.endswith('.gscc')}); s.assertEqual(s.inside(old), list(old))

    def test_switched_off_by_hand_stays_off(s):
        s.voices(); s.click(); s.en.update(json.loads(rd(s.k + '/mods.json'))['enabled']); s.en[V.MOD] = False; s.switches()
        s.assertEqual(O.look(s.g)['todo'], []); s.assertIn('switched off', V.state(s.g)['say'])
        s.voices(script='// voices 2'); s.click(); s.assertIs(s.mod_on(), False); s.assertEqual(rd(s.k + '/' + V.SCRIPT), b'// voices 2')

    def fill(s, free):
        """a mod that leaves so many bytes for scripts"""
        f = s.mods + '/big/scripts/a.gscc'; wr(f, b'GSC\0\0\0\0\0' + b'name' * 2); used = G.predict(s.k)['used']; wr(f, rd(f) + bytes((G.POOL - used - free) // 8 * 8))
        s.assertLess(abs(G.predict(s.k)['free'] - free), 64)

    def test_no_room_for_the_script(s):
        s.click(); s.fill(V.SPARE + 20000); s.voices(script_bytes=24304); n = O.look(s.g)
        s.assertEqual((n['todo'], n['voices'], len(n['notes'])), ([], '', 1)); print(n['notes'][0])
        s.assertRegex(n['notes'][0], r'^The voices stay out: their script needs about 24,304 bytes, and the game has (19,9|20,0)\d\d left for it \(65,536 of its 4,194,304 stay free\)\.$'); s.assertEqual(O.open_points(n['notes']), ['The voices stay out'])
        d = s.click(72, 4); s.assertEqual((d['done'], d['notes']), (['hero'], n['notes'])); s.assertFalse(os.path.exists(s.mods + '/bw_hero_voices'))                                           # everything else goes on
        s.voices(script_bytes=19000); s.assertEqual(O.look(s.g)['voices'], 'only'); s.assertEqual(s.click()['notes'], []); s.assertEqual(G.predict(s.k)['refused'], [])
        s.fill(100); s.assertEqual(O.look(s.g)['todo'], [])                                                          # in already: a mod that came later does not take them out

    def test_switched_off_needs_no_room(s):
        s.voices(); s.click(); s.en.update(json.loads(rd(s.k + '/mods.json'))['enabled']); s.en[V.MOD] = False; s.switches(); s.fill(100); s.voices(script='// voices 2', script_bytes=24304)
        s.assertEqual((O.look(s.g)['notes'], O.look(s.g)['voices']), ([], 'only')); s.click(); s.assertEqual(rd(s.k + '/' + V.SCRIPT), b'// voices 2'); s.assertIs(s.mod_on(), False)

    def test_an_older_script_in_the_game_is_said(s):
        s.voices(); s.click(); older = 'The voice script from before is still in the game'; s.voices(compiled=False, script='// voices 2')
        def look():
            st = V.state(s.g); s.assertEqual((st['in'], st['on'], st['files']), (True, True, [])); s.assertIn(older, st['say']); return st['say']
        s.assertIn('compile check', look()); wr(s.v + '/voice_store.json', '{'); s.assertIn('damaged', look()); os.replace(s.v, s.root + '/gone'); s.assertIn('not on this PC', look())
        s.voices(script='// voices 2'); st = V.state(s.g); s.assertTrue(st['in'] and st['files']); s.assertNotIn(older, st['say']); s.click(); s.assertEqual(V.state(s.g)['say'], 'The voices are in the game.')

    def test_the_page_promises_only_what_the_click_does(s):
        s.click(); s.voices(); s.assertIn('next click', V.standing(s.g)['say'])
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            st = V.standing(s.g); s.assertEqual(st['files'], []); s.assertRegex(st['say'], 'together with the operators, and those cannot go in now: .*not on this PC')
        wr(s.mods + '/blackwing_menu/lua/blackwing_operators_post.lua', 'somebody elses'); st = V.standing(s.g); s.assertEqual(st['files'], []); s.assertIn('not the ones this tool knows', st['say'])

    def test_a_recording_that_arrives_during_the_click(s):
        """somebody puts one there while the packs are copied, or while ours go in"""
        s.voices(); real, write = V.put, M.write

        def put(job, st, log=print):
            wr(s.k + '/' + ONE, 'made by the Voice Maker'); return real(job, st, log)

        def slow(to, src=None, data=None):
            if to.endswith(ONE.split('/')[-1].replace(A(1), A(2))) and not os.path.isfile(s.k + '/' + THREE):
                wr(s.k + '/' + THREE, 'this one too')
            return write(to, src, data)
        with mock.patch.object(V, 'put', put), mock.patch.object(M, 'write', slow):
            s.click()
        s.assertEqual((rd(s.k + '/' + ONE), rd(s.k + '/' + THREE), rd(s.k + '/' + TWO)), (b'made by the Voice Maker', b'this one too', OGG('2'))); s.assertEqual(sorted(V.state(s.g)['kept']), [ONE, THREE])
        O.undo(s.g, quiet); s.assertEqual((rd(s.k + '/' + ONE), rd(s.k + '/' + THREE)), (b'made by the Voice Maker', b'this one too')); s.assertFalse(os.path.exists(s.k + '/' + TWO))

    def test_a_file_that_cannot_be_read_stops_nothing(s):
        wr(s.k + '/' + ONE, 'somebody elses'); s.voices(); real, shut = M.sha, [ONE]

        def sha_(p):
            if any(os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(s.k + '/' + r)) for r in shut):
                raise PermissionError(13, 'in use', p)
            return real(p)
        with mock.patch.object(M, 'sha', sha_):
            st = V.state(s.g); s.assertEqual((st['kept'], len(st['files'])), ([ONE], 4)); s.assertEqual(s.click()['done'], ['ready', 'hero', 'zombies'])
        s.assertEqual(rd(s.k + '/' + ONE), b'somebody elses'); s.voices(script='// voices 2'); shut[:] = [V.SCRIPT]; V._SUM.clear()
        with mock.patch.object(M, 'sha', sha_):
            st = V.state(s.g); s.assertEqual(st['files'], []); s.assertIn('cannot be read now', st['note'])

    def test_a_list_that_is_only_brackets(s):
        s.voices(); wr(s.v + '/voice_store.json', '[' * 100000); s.assertIn('damaged', V.state(s.g)['say']); s.assertEqual(s.click()['done'], ['ready', 'hero', 'zombies'])

    def test_our_mod_json_was_changed(s):
        s.voices(); s.click(); f = s.k + '/mods/bw_hero_voices/mod.json'; wr(f, '{"name": "voices", "fav": 1}'); st = V.state(s.g); s.assertEqual((st['in'], st['say'], st['kept']), (True, 'The voices are in the game.', []))
        s.voices(script='// voices 2'); s.assertEqual(s.click()['done'], ['ready']); s.assertEqual((rd(s.k + '/' + V.SCRIPT), rd(f)), (b'// voices 2', b'{"name": "voices", "fav": 1}'))
        O.undo(s.g, quiet); os.replace(s.k + '/' + V.SCRIPT, s.root + '/x'); s.assertIn('did not put in', V.state(s.g)['say'])                          # only the foreign mod.json is there

    def test_folders(s):
        """a cut-off in the first recording of a new folder leaves none behind; an empty one that was there before stays"""
        s.click(); dirs = lambda: sorted(d for d, _s, _f in os.walk(s.k)); before = dirs(); files = s.voices(); real = K._copy

        def cut(a, b):
            if b.endswith('hash_%s.ogg.bw_new' % A(1)):
                wr(b, rd(a)[:20]); raise SystemError('power')
            return real(a, b)
        with mock.patch.object(K, '_copy', cut), mock.patch.object(M, 'put_back', side_effect=SystemError('dead')), contextlib.suppress(SystemError):
            s.setup_()
        s.assertTrue(M.cut_off(s.g)); M.recover(s.g, quiet); s.assertEqual(dirs(), before)
        os.makedirs(s.k + '/Assets/Audio/bw_vo_luke'); before = dirs(); s.click(); s.assertEqual(s.inside(files), list(files)); O.undo(s.g, quiet); s.assertEqual(dirs(), before)

    def test_64_scripts_and_a_measure_that_fails(s):
        s.click(); s.voices(); n = len(G.load_order(s.k))
        for i in range(G.SLOT_CAP - n):
            wr(s.mods + '/many/scripts/a%02d.gscc' % i, b'GSC\0\0\0\0\0' + b'name' * 2)
        s.assertIn('takes 64 scripts and the mods that are on have 64', O.look(s.g)['notes'][0])
        with mock.patch.object(G, 'load_order', side_effect=ValueError('x')):
            s.assertIn('could not be measured', O.look(s.g)['notes'][0]); s.assertEqual(O.look(s.g)['todo'], [])

    def test_a_damaged_store_never_stops_the_operators(s):
        s.voices(); wr(s.v + '/' + TWO, 'half'); d = s.click(); s.assertEqual(d['done'], ['ready', 'hero', 'zombies']); s.assertIn('hash_%s.ogg is damaged or missing' % A(2), d['notes'][0]); s.assertFalse(os.path.exists(s.k + '/' + ONE))
        whole = lambda **f: json.dumps({'format': V.FORMAT, 'compiled': True, 'files': dict({V.SCRIPT: 'a' * 64}, **f)})
        for text in ('{', '[]', json.dumps({'format': V.FORMAT, 'compiled': True, 'files': {V.SCRIPT: 'x'}}), whole(**{'mods/bw_hero_voices/../../mods.json': 'a' * 64}), whole(**{V.AUDIO + 'other/x.dll': 'a' * 64})):
            wr(s.v + '/voice_store.json', text); st = V.state(s.g); s.assertEqual(st['files'], []); s.assertIn('damaged', st['say']); s.assertEqual(O.look(s.g)['todo'], [])

    def test_no_packs_no_voices(s):
        s.voices()
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            s.assertEqual(s.click()['done'], ['zombies']); s.assertFalse(os.path.exists(s.mods + '/bw_hero_voices'))
        s.click()
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            s.voices(script='// voices 2'); s.assertEqual((M.set_up(s.g), O.look(s.g)['todo']), ([], []))                 # the operators go on without the pack folder

    def test_cut_off_at_every_file_and_in_the_undo(s):
        s.click(); before = s.game(); files = s.voices()
        for at in range(1, len(files) + 1):
            s.dead(at, s.setup_); s.assertTrue(M.cut_off(s.g), at); M.recover(s.g, quiet); s.assertEqual(s.game(), before, at); s.assertEqual(os.listdir(s.k + '/Assets/Audio'), ['bw_vo_rex'], at)
        s.dead(2, s.setup_); wr(s.k + '/' + THREE + '.bw_new', 'half'); s.assertEqual(s.click()['done'], ['repair', 'ready']); s.assertEqual(s.inside(files), list(files)); s.assertFalse(os.path.exists(s.k + '/' + THREE + '.bw_new'))
        for n in range(1, 6):                                                                                       # the undo moves files away: it stops at the n-th
            real, c = shutil.move, [0]

            def cut(a, b):
                c[0] += 1
                if c[0] == n:
                    raise SystemError('power')
                return real(a, b)
            with mock.patch.object(shutil, 'move', cut), contextlib.suppress(SystemError):
                M.undo(s.g, quiet)
            s.assertTrue(M.cut_off(s.g), n); M.recover(s.g, quiet); s.assertEqual(s.game(), before, n); s.setup_()

    def test_a_full_disk_puts_everything_back(s):
        s.click(); before = s.game(); s.voices(); real, c = M.write, [0]

        def bad(to, src=None, data=None):
            c[0] += 1
            if c[0] == 3:
                real(to, None, b'half')
                raise OSError('disk')
            return real(to, src, data)
        with mock.patch.object(M, 'write', bad), s.assertRaisesRegex(K.Stop, 'Everything is back'):
            s.setup_()
        s.assertEqual(s.game(), before)

    def test_bo7_opens_while_the_recordings_go_in(s):
        s.click(); before = s.game(); s.voices(); real, c = M.write, [0]

        def opened(to, src=None, data=None):
            c[0] += 1
            if c[0] == 2:
                s.open = 'BO7'
            return real(to, src, data)
        with mock.patch.object(M, 'write', opened), s.assertRaisesRegex(M.Opened, 'BO7 was opened'):
            s.setup_()
        s.assertEqual(c[0], 2); s.open = ''; M.recover(s.g, quiet); s.assertEqual(s.game(), before)

    def test_changed_since_stops_the_undo(s):
        s.voices(); s.click(); wr(s.k + '/' + ONE, 'newer'); mid = s.game()
        with s.assertRaisesRegex(K.Stop, 'changed since'):
            O.undo(s.g, quiet)
        s.assertEqual(s.game(), mid)

    def test_what_the_page_knows(s):
        s.voices(); t = V.table(); p = V.people(t); s.assertEqual([(r['idx'], r['how'], r['by'], r['lines']) for r in p], [(51, 'own', 'Luke Skywalker', 2), (72, 'kind', 'Rex', 2), (32, 'silent', '', 0), (33, 'silent', '', 0)])
        s.assertEqual(V.count(p), ('1 of 4 heroes have their own voice', '1 more have a voice of the same kind. No recordings: 2 stay silent'))
        old = V.people(dict(t, script_sha256=V.OLD_RULE[0])); s.assertEqual([r['how'] for r in old], ['own', 'kind', 'silent', 'bo7']); s.assertTrue(V.count(old)[1].endswith('1 stay silent, 1 keep the BO7 voice'))
        s.assertEqual([(x['text'], x['when']) for x in V.lines(t, 'luke')], [('Ready.', ['at the start', 'when a round begins']), ('Hello there.', ['at the start'])])
        s.assertTrue(V.where(s.g, s.v, ONE).startswith(s.v)); s.assertEqual(V.where(s.g, s.v, V.AUDIO + 'x.ogg'), '')
        for f in (lambda t: t['operators'][0].pop('name'), lambda t: t['speakers']['luke'].pop('name'), lambda t: t['operators'][2].update(speaker='nobody')):
            t = json.loads(json.dumps(TABLE)); f(t); wr(s.v + '/voices.json', json.dumps(t))
            with s.assertRaisesRegex(K.Stop, 'table of the voices is damaged'):
                V.table()
        for bad in ({}, {'operators': [{'id': 1, 'match': 'own', 'speaker': 'x'}], 'speakers': {}}, dict(TABLE, speakers={'luke': {'name': 'L', 'folder': '../..', 'lines': {'a': [LINE(1, 'x')]}}}, operators=[])):
            wr(s.v + '/voices.json', json.dumps(bad))
            with s.assertRaisesRegex(K.Stop, 'table of the voices is damaged'):
                V.table()


@unittest.skipUnless(STAGED, 'the store is made in the staged folder only')
class Store(Room):
    def source(s):
        src = s.root + '/src'; t = dict(TABLE, script_sha256=sha(b'// voices 1'))
        for r, b in {V.SCRIPT: b'// voices 1', 'mods/bw_hero_voices/mod.json': b'{}', 'voices.json': json.dumps(t).encode()}.items():
            wr(src + '/' + r, b)
        for i, r in enumerate((ONE, TWO, THREE), 1):
            wr(src + '/audio/' + r[len(V.AUDIO):], OGG(str(i)))
        return src

    def test_make_and_use(s):
        import make_voice_store as Q
        src, said = s.source(), []; s.assertIsNone(Q.make(src, s.v, log=said.append)); s.assertFalse(os.path.exists(s.v)); s.assertIn('5 files, 5 to copy, 1 more', said[0])
        Q.make(src, s.v, yes=True, log=quiet); s.assertEqual(V.state(s.g)['files'], []); s.assertEqual(len(V.people(V.table())), 4)
        for k, why in ((dict(compiled='ab' * 32), 'another script'), (dict(gscc=s.v + '/voices.json'), 'needs --compiled')):
            with s.assertRaisesRegex(K.Stop, why):
                Q.make(src, s.v, yes=True, log=quiet, **k)
        wr(s.root + '/x.gscc', bytes(24304)); m = Q.make(src, s.v, sha(b'// voices 1'), s.root + '/x.gscc', True, quiet); s.assertEqual((m['compiled'], m['script_bytes'], m['only_in_the_game']), (True, 24304, ['bw_vo_rex/hash_%s.ogg' % A(4)]))
        s.click(); s.assertEqual(V.state(s.g)['say'], 'The voices are in the game.')
        wr(src + '/audio/' + ONE[len(V.AUDIO):], OGG('new'))
        with mock.patch.object(M, 'write', side_effect=SystemError('power')), s.assertRaises(SystemError):            # cut off = not compiled, so nothing half goes in
            Q.make(src, s.v, sha(b'// voices 1'), '', True, quiet)
        s.assertIs(json.loads(rd(s.v + '/voice_store.json'))['compiled'], False)

    def test_what_it_refuses(s):
        import make_voice_store as Q
        src = s.source()
        home, git = os.path.expanduser('~'), s.root + '/repo'; os.makedirs(git + '/.git')
        for to in (Q.PROJECT, os.path.dirname(Q.PROJECT) + '/blackwing_conversion_toolkit_2026-12-13/voices', Q.PROJECT + '/data/voices', 'G:/My Drive/x', 'G:/x', 'C:/blackwing-station-dev/x', 'D:/GitHub/blackwing/voices', home + '/Desktop/Blackwing Tools/voices', home + '/Desktop',
                   'D:/zm_bo7_publish/voices', 'C:/BO7 Kronos/cod25/kronos/mods', git + '/deep/voices', '//server/x'):
            with s.assertRaisesRegex(K.Stop, 'do not go into', msg=to):
                Q.make(src, to, yes=True, log=quiet)
        wr(s.root + '/other/notes.txt', 'x')
        with s.assertRaisesRegex(K.Stop, 'other things in it'):
            Q.make(src, s.root + '/other', yes=True, log=quiet)
        Q.outside('F:/Blackwing_Projects/HeroVoices'); Q.outside(s.v)
        wr(src + '/audio/' + ONE[len(V.AUDIO):], 'RIFF')
        with s.assertRaisesRegex(K.Stop, 'no Ogg Opus'):
            Q.gather(src)
        os.replace(src + '/audio/' + ONE[len(V.AUDIO):], s.root + '/away')
        with s.assertRaisesRegex(K.Stop, 'is missing'):
            Q.gather(src)
        wr(src + '/' + V.SCRIPT, 'other')
        with s.assertRaisesRegex(K.Stop, 'not from the same run'):
            Q.gather(src)

    def test_the_real_ones(s):
        """the staged voices as they are: only read"""
        import make_voice_store as Q
        src = os.path.join(Q.PROJECT, 'staged', 'operator_voices_1223')
        if not os.path.isfile(src + '/voices.json'):
            s.skipTest('not there')
        files, _only = Q.gather(src); s.assertGreater(len(files), 200); p = V.people(V.table(src)); s.assertGreater(len(p), 700); print(*V.count(p), sep='. ')


class Window(Room):
    fill = Voices.fill

    def test_the_page(s):
        import tkinter as tk
        import bw_ui as U
        real_data = os.environ.get('BW_TEST_VOICES')                              # a store made from the staged voices: the page with everybody on it
        if real_data:
            q = mock.patch.object(V, 'store', lambda: real_data); q.start(); s.addCleanup(q.stop)
        else:
            s.voices(compiled=False)
            from PIL import Image
            face = '%s/blackwing_menu/images/%s.png' % (s.mods, C._heroes()[51]['row']['img']); os.makedirs(os.path.dirname(face), exist_ok=True); Image.new('RGBA', (90, 120), (200, 90, 40, 255)).save(face)
        U.install('Character Studio'); f = next(f for f in (os.path.join(HERE, 'new', 'bw_character_studio.pyw'), os.path.join(HERE, '..', 'bw_character_studio.pyw')) if os.path.isfile(f))
        ld = importlib.machinery.SourceFileLoader('bw_character_studio_v', f); S = importlib.util.module_from_spec(importlib.util.spec_from_loader('bw_character_studio_v', ld)); ld.exec_module(S)
        said, played, errs, real = [], [], [], U.dialog
        U.dialog = lambda _r, _t, text, buttons=(('ok', 'OK', 'primary'),), **k: (said.append((text, k.get('detail') or '')), buttons[0][0])[1]; s.addCleanup(setattr, U, 'dialog', real)
        for obj, k, v in ((tk.Tk, 'report_callback_exception', lambda _s, t, v, b: errs.append('%s: %s' % (t.__name__, v))), (C, 'checks', lambda: []), (C, 'last_match', lambda: {'map': '', 'lines': []}), (C, 'my_operator', lambda: None), (V, 'play', played.append)):
            q = mock.patch.object(obj, k, v); q.start(); s.addCleanup(q.stop)
        root = tk.Tk(); root.geometry('+-5000+-5000'); a = S.App(root); a.game = lambda: (M, s.g); shots = os.environ.get('BW_TEST_SHOTS')
        if not shots:
            root.geometry('1400x860+-5000+-5000')

        def pump(t, until=None):
            end = time.time() + t
            while time.time() < end and not (until and until()):
                root.update(); time.sleep(.01)
            return until() if until else True

        def shot(name):
            pump(.8)
            if shots:
                DESK.grab(DESK.u.GetAncestor(root.winfo_id(), 2), os.path.join(shots, name + '.png'), 2)
        cards = lambda: {c['name']: c for x in a.choir.sections for c in x['cards']}
        try:
            pump(1); a.shell.show('voices'); s.assertTrue(pump(20, lambda: a.voices is not None and a.choir.sections)); pump(3); shot('voices_1')
            s.assertTrue(real_data or a.photos.get('v51'))
            c = a.choir.sections[0]['cards']; s.assertRegex(c[0]['name'], r'^\d+ of \d+ heroes have their own voice$'); s.assertIn('compile check', c[1]['name']); s.assertEqual(c[1]['pill'][0], 'Not in the game'); s.assertNotIn('voices', a.words4[1])
            a.voice_click('count', ''); a.voice_click('state', ''); s.assertEqual(len(said), 2)
            if real_data:
                for n, how in [(n, h) for n, h in (('b', 'kind'), ('c', 'silent'), ('d', 'bo7')) if any(r['how'] == h for r in a.voices['people'])]:
                    at = a.choir.pos['v%d' % next(r['idx'] for r in a.voices['people'] if r['how'] == how)][0]; a.choir.cv.yview_moveto((at - 60) / float(a.choir.cv.cget('scrollregion').split()[3])); shot('voices_1' + n)
            a.voice_click('v1' if real_data else 'v51', 'open'); shot('voices_2_hero'); s.assertEqual(len(a.choir.sections[0]['cards']) - 1, 23 if real_data else 2)
            x = next(x for x in cards().values() if x['buttons'] and x['key'] != 'back'); a.voice_click(x['key'], 'play'); s.assertTrue(pump(5, lambda: played)); s.assertTrue(os.path.isfile(played[0]))
            a.voice_click('back', 'back'); a.typed5('rex'); shot('voices_3_search'); s.assertTrue(cards()); s.assertTrue(all('rex' in (k + c['sub']).lower() for k, c in cards().items())); a.typed5('zzzz'); pump(.3); s.assertEqual(a.choir.sections, []); a.typed5('')
            if not real_data:
                s.click(); s.fill(V.SPARE + 20000); s.voices(script_bytes=24304); a.face(); a.came('voices'); pump(.5); print('BUTTON', a.words4); s.assertEqual(a.words4, ('Not everything is in the game', 'Hero 51 is in. The voices stay out. Click to read why', True))
                c = a.choir.sections[0]['cards'][1]; s.assertEqual(c['name'], 'The voices stay out'); s.assertRegex(c['sub'], '^Their script needs about 24,304 bytes, and the game has .* stay free'); shot('voices_5_no_room'); n = len(said); a.go(); s.assertIn('Their script'.lower(), said[n][1].lower()); s.assertEqual(said[n][0], 'Not everything is in the game.')
                os.replace(s.mods + '/big', s.root + '/big_away'); O.undo(s.g, quiet)
                s.voices(); a.came('voices'); pump(.5); s.assertEqual(a.choir.sections[0]['cards'][1]['pill'][0], 'Next click'); a.face(); print('BUTTON', a.words4)
                n = len(said); a.go(); print('QUESTION', *said[n], sep='\n'); s.assertIn("The heroes' own voices", said[n][1]); s.assertTrue(pump(120, lambda: not a.busy)); pump(1); a.shell.show('voices'); pump(.6)
                s.assertEqual(a.choir.sections[0]['cards'][1]['pill'][0], 'In the game', a.shell.console.text); shot('voices_4_in')
                s.voices(script='// voices 2'); a.face(); print('BUTTON', a.words4); s.assertIn("One click: the heroes' own voices", a.words4[1]); s.assertNotIn('minutes', a.words4[1])
                a.busy = True; n = len(played); a.voice_click(x['key'], 'play'); pump(.3); a.busy = False; s.assertEqual(len(played), n); s.assertIn('Please wait', said[-1][0])
            s.assertEqual(errs, [])
        finally:
            if not a.busy:
                a.close()


if __name__ == '__main__':
    if os.environ.get('BW_TEST_SHOTS'):
        spec = importlib.util.spec_from_file_location('hidden_desktop', os.environ['BW_TEST_DESKTOP']); DESK = importlib.util.module_from_spec(spec); spec.loader.exec_module(DESK); DESK.use()
        os.makedirs(os.environ['BW_TEST_SHOTS'], exist_ok=True)
    unittest.main()
