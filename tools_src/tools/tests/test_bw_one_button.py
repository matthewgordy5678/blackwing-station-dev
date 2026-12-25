"""The one button of the Character Studio on a stand-in game folder: everything in one click, waiting for BO7, one undo. Never touches the real game."""
import contextlib, json, os, sys, threading, time, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, '..', '..', 'tools'), os.path.dirname(HERE), os.path.join(HERE, 'new'), HERE):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)
import test_bw_my_operator as Base
import bw_one_button as O
import bw_put_script as P

M, K, B, quiet, rd, wr = O.M, O.K, O.C.B, Base.quiet, Base.rd, Base.wr
Room = Base.T
del Base.T                                                                         # its own tests run in its own file


class One(unittest.TestCase):
    for _n in ('switches', 'pick', 'fake_put', 'bundle', 'map_packs', 'game', 'setup_', 'dead'):
        locals()[_n] = getattr(Room, _n)

    def setUp(s):
        Room.setUp(s)
        gsc = s.mods + '/blackwing_menu/gsc_src/' + B.GSC_NAME
        wr(gsc, 'old')
        for k, v in dict(KRONOS=s.k, MOD_GSC=gsc, SW_STORE_DIR=s.k + '/blackwing_sw_zombies', SW_STORE=s.k + '/blackwing_sw_zombies/settings.json', BACKUP_ROOT=s.root + '/enemy_backups').items():
            q = mock.patch.object(B, k, v); q.start(); s.addCleanup(q.stop)
        os.makedirs(s.root + '/lock', exist_ok=True); s.packs = 0; s.loads = 'old'                          # the queue of the heavy programs, and what the "game" loads
        for k, v in dict(LOCK=s.root + '/lock/acts.lock', blocker=lambda: None, pid_alive=lambda p: p != 1).items():
            q = mock.patch.object(O.L, k, v); q.start(); s.addCleanup(q.stop)
        s.build_ok, s.calls, s.open = True, [], ''
        s.g.running = lambda: s.open
        for obj, k, v in ((O.C, 'written', lambda: os.path.isfile(gsc) and rd(gsc) == b'new' == s.loads.encode()), (O, '_build', s.fake_build), (O, 'QUIET', .2), (O, 'REPAIRS', s.root + '/9.cmd'), (B, 'TEMPLATE', s.root + '/t.gsc'), (B, 'MOD_SRC_DIR', s.mods + '/blackwing_menu/gsc_src'), (O, '_bundled', lambda: s.loads == (rd(gsc).decode() if os.path.isfile(gsc) else None)), (O, '_pack', s.fake_pack), (B, 'load', dict), (B, 'gen_gsc', lambda _d: 'new'), (M, 'store', lambda: s.store)):
            q = mock.patch.object(obj, k, v); q.start(); s.addCleanup(q.stop)

    def fake_pack(s, _line):
        s.packs += 1; s.loads = rd(B.MOD_GSC).decode() if os.path.isfile(B.MOD_GSC) else None
        return True, ''

    def fake_build(s, args, line):
        s.calls.append(args)
        if args[0] == 'swz':
            line(B.sw_switch(True, *B.sw_args(args)), 'swz')
            return True, ''
        if args[0] == 'restore':
            d, why = P.last_write(B.MOD_GSC, B.GSC_NAME, B.BACKUP_ROOT)
            if not d or not s.build_ok:
                return False, why or 'could not be packed'
            if os.path.isfile(d + '/' + B.GSC_NAME):
                wr(B.MOD_GSC, rd(d + '/' + B.GSC_NAME))
            else:
                os.replace(B.MOD_GSC, d + '/taken_out')
            s.fake_pack(line); P.undone(d)
            return True, ''
        if not s.build_ok:
            return False, 'GSC compiles'
        d = '%s/w%d' % (B.BACKUP_ROOT, len(s.calls))
        if os.path.isfile(B.MOD_GSC) and rd(B.MOD_GSC) == b'new':
            s.fake_pack(line)
            return True, ''
        wr(d + '/x', 'new')
        if os.path.isfile(B.MOD_GSC):
            wr(d + '/' + B.GSC_NAME, rd(B.MOD_GSC))
        P.record(d, B.GSC_NAME, 't', d + '/x'); wr(B.MOD_GSC, 'new'); s.fake_pack(line)
        return True, ''

    def click(s, hero=None, grp=None, **k):
        s.steps = []
        return O.run(s.g, hero, grp, quiet, lambda *a: s.steps.append(a[:2]), **k)

    def test_one_click_does_everything_and_one_undo_takes_it_back(s):
        before = s.game()
        n = O.look(s.g); s.assertEqual((n['todo'], n['name'], n['stop']), (['ready', 'hero', 'zombies'], 'Hero 51', ''))
        d = s.click()
        s.assertEqual((d['done'], d['name'], d['notes']), (['ready', 'hero', 'zombies'], 'Hero 51', []))
        s.assertEqual([k for k, st in s.steps if st == 'ok'], ['ready', 'hero', 'zombies'])
        s.assertTrue(M.status(s.g)['in']); s.assertEqual((rd(B.MOD_GSC), B.sw_state()), (b'new', (True, '100')))
        s.assertEqual(O.look(s.g)['todo'], [])
        s.assertEqual(s.click()['done'], []); s.assertEqual(len(O.clicks(s.g)), 1)                       # nothing to do = nothing written
        s.assertEqual(O.last(s.g)[0], 'click')
        s.assertIn('Your operator', O.undo(s.g, quiet))
        B_state = s.k + '/blackwing_sw_zombies/settings.json'
        s.assertEqual({k: v for k, v in s.game().items() if 'blackwing_sw_zombies' not in k}, before)
        s.assertFalse(B.sw_state()[0]); s.assertFalse(os.path.exists(B_state))                          # there was none before
        with s.assertRaisesRegex(K.Stop, 'nothing to undo'):
            O.undo(s.g, quiet)

    def test_another_hero_is_one_click_too(s):
        s.click(); mid = s.game()
        d = s.click(72, 4); s.assertEqual((d['done'], d['name'], M.picked(s.g)), (['hero'], 'Hero 72', (72, 'bw_ch_h72')))
        O.undo(s.g, quiet); same = lambda g: {k: v for k, v in g.items() if not k.endswith('picks.json')}                 # the pick is the same, its file is written anew
        s.assertEqual(same(s.game()), same(mid)); s.assertEqual(M.picked(s.g), (51, 'bw_ch_h51'))
        s.click(72, 4); O.undo(s.g, quiet); O.undo(s.g, quiet); s.assertEqual(rd(B.MOD_GSC), b'old')

    def test_first_click_on_a_tile(s):
        d = s.click(72, 4); s.assertEqual((d['name'], M.picked(s.g)[0], M.status(s.g)['in']), ('Hero 72', 72, True))
        O.undo(s.g, quiet); s.assertEqual(M.picked(s.g)[0], 51)

    def test_it_waits_for_bo7(s):
        before, said = s.game(), []
        s.open = 'BO7'
        t = threading.Timer(.5, lambda: setattr(s, 'open', 'the Kronos launcher')); u = threading.Timer(1.2, lambda: setattr(s, 'open', ''))
        real = O.wait_closed
        with mock.patch.object(O, 'wait_closed', lambda *a: real(*a, every=.1)):
            t.start(); u.start(); s.assertEqual(len(s.click(waiting=said.append)['done']), 3)
            s.assertEqual(said, ['BO7', '']); O.undo(s.g, quiet)
            stop = threading.Event(); s.open = 'BO7'; threading.Timer(.3, stop.set).start(); mid = s.game()
            with s.assertRaisesRegex(O.Cancelled, 'Stopped waiting'):
                s.click(stop=stop)
            s.assertEqual(s.game(), mid)
        with s.assertRaisesRegex(K.Stop, 'Close BO7'):
            O.undo(s.g, quiet)

    def shut(s, real, *a):
        """BO7 is closed a moment after the button began to wait for it, however slow this PC is"""
        if s.open:
            threading.Timer(.4, lambda: setattr(s, 'open', '')).start()
        return real(*a, every=.1)

    def test_bo7_opens_between_two_parts(s):
        real, said = O.wait_closed, []

        def put(*a, **k):
            s.open = 'BO7'
            return s.fake_put(*a, **k)
        with mock.patch.object(P, 'put', put), mock.patch.object(O, 'wait_closed', lambda *a: s.shut(real, *a)):
            s.assertEqual(len(s.click(waiting=said.append)['done']), 3)
        s.assertEqual(said, ['BO7', ''])

    def test_the_zombies_fail_the_operator_stays(s):
        s.build_ok = False
        with s.assertRaisesRegex(K.Stop, r'did not go in: GSC compiles\nIn already: all operators ready, your operator'):
            s.click()
        s.assertEqual(s.steps[-1], ('zombies', 'bad')); s.assertTrue(M.status(s.g)['in']); s.assertEqual(rd(B.MOD_GSC), b'old')
        s.build_ok = True
        s.assertEqual(s.click()['done'], ['zombies'])                                                    # goes on where it stopped
        O.undo(s.g, quiet); s.assertTrue(M.status(s.g)['in']); s.assertEqual(rd(B.MOD_GSC), b'old')
        O.undo(s.g, quiet); s.assertFalse(M.status(s.g)['in']); s.assertIsNone(O.last(s.g))

    def test_a_failed_setup_puts_all_back(s):
        before = s.game(); s.gsc_ok = False
        with s.assertRaisesRegex(K.Stop, 'Everything is back as it was'):
            s.click()
        s.assertEqual(s.game(), before); s.assertIsNone(O.last(s.g)); s.assertEqual(s.calls, [])

    def test_a_cut_off_change_first(s):
        s.dead(20, s.setup_)
        n = O.look(s.g); s.assertEqual(n['todo'][0], 'repair'); s.assertIn('ready', n['todo'])
        s.assertEqual(O.last(s.g)[0], 'job')
        s.assertEqual(s.click()['done'], ['repair', 'ready', 'hero', 'zombies']); s.assertTrue(M.status(s.g)['in'])

    def test_no_operator_picked_only_the_zombies(s):
        wr(s.k + '/bo6/picks.json', '{}')
        d = s.click(); s.assertEqual(d['done'], ['ready', 'zombies']); s.assertIn('No operator is picked', d['notes'][0])
        d = s.click(32, 1); s.assertEqual(d['done'], ['hero'])

    def test_no_packs_on_this_pc(s):
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            n = O.look(s.g); s.assertEqual(n['todo'], ['zombies']); s.assertIn('not on this PC', n['notes'][0]); s.assertTrue(n['missing'].endswith('nowhere'))
            s.assertEqual(s.click()['done'], ['zombies'])

    def test_a_script_changed_by_hand_stays(s):
        f = s.mods + '/blackwing_menu/lua/blackwing_operators_post.lua'; wr(f, 'somebody elses'); before = rd(f)
        n = O.look(s.g); s.assertEqual(n['todo'], ['zombies']); s.assertIn('operators stay as they are', n['notes'][0])
        s.click(); s.assertEqual(rd(f), before)

    def test_what_stops_it(s):
        s.en['stock_mod_zones'] = False; s.switches(); before = s.game()
        with s.assertRaisesRegex(K.Stop, 'stock_mod_zones is switched off'):
            s.click()
        s.en['stock_mod_zones'] = True; s.switches()
        wr(s.mods + '/bad/scripts/compiled/c.gscc', b'GSC\0\0\0\0\0' + bytes(16))
        with s.assertRaisesRegex(K.Stop, 'has no name inside'):
            s.click()
        s.assertEqual(s.calls, [])

    def test_no_room_for_the_zombies_is_said(s):
        s.map_packs(13); d = s.click()
        s.assertEqual(d['done'], ['ready', 'hero', 'zombies']); s.assertIn('zombies wear BO7 bodies', d['notes'][0])

    def test_zombies_switched_off_by_hand(s):
        s.click(); B.sw_switch(None, own=False); s.assertEqual(O.look(s.g)['todo'], ['zombies'])
        s.assertEqual(s.click()['done'], ['zombies']); s.assertEqual(s.calls[-1][0], 'swz'); s.assertEqual(rd(B.MOD_GSC), b'new')
        O.undo(s.g, quiet); s.assertEqual(B.sw_values()['own'], '0'); s.assertEqual(rd(B.MOD_GSC), b'new')

    def test_the_zombie_script_was_changed_since(s):
        s.click(); wr(B.MOD_GSC, 'other'); mid = s.game()
        with s.assertRaisesRegex(K.Stop, 'changed since'):
            O.undo(s.g, quiet)
        s.assertEqual(s.game(), mid); wr(B.MOD_GSC, 'new'); O.undo(s.g, quiet); s.assertIsNone(O.last(s.g))

    def test_power_loss_in_the_zombies(s):
        real = s.fake_build

        def cut(args, line):
            real(args, line)
            raise SystemError('power')
        with mock.patch.object(O, '_build', cut):
            with s.assertRaises(SystemError):
                s.click()
        s.assertEqual(rd(B.MOD_GSC), b'new'); O.undo(s.g, quiet); s.assertEqual(rd(B.MOD_GSC), b'old'); s.assertFalse(M.status(s.g)['in'])

    def test_undo_when_the_old_zombie_script_is_back_already(s):
        """A: the undo was cut off after the source came back, before the packing. B: the Enemy Maker's own undo. C: there was no script before"""
        s.click(); wr(B.MOD_GSC, 'old'); O.undo(s.g, quiet)
        s.assertEqual((s.packs, s.loads, B.sw_state()[0], M.status(s.g)['in']), (2, 'old', False, False))
        s.click(); s.fake_build(['restore'], quiet); n = s.packs; O.undo(s.g, quiet); s.assertEqual((s.packs, B.sw_state()[0], M.status(s.g)['in']), (n, False, False))
        os.replace(B.MOD_GSC, s.root + '/away'); s.loads = None
        s.click(); O.undo(s.g, quiet); s.assertFalse(os.path.exists(B.MOD_GSC)); s.assertIsNone(O.last(s.g))
        s.click(); os.replace(B.MOD_GSC, s.root + '/away2'); O.undo(s.g, quiet); s.assertEqual((s.loads, O.last(s.g)), (None, None))

    def test_undo_of_a_failed_click_leaves_newer_work_alone(s):
        s.build_ok = False
        with s.assertRaisesRegex(K.Stop, 'did not go in'):
            s.click()
        s.build_ok = True; wr(B.MOD_GSC, 'newer'); s.loads = 'newer'; B.sw_switch(True, pct=60, own=True)
        O.undo(s.g, quiet); s.assertEqual((rd(B.MOD_GSC), B.sw_values()['pct'], B.sw_state()[0]), (b'newer', '60', True)); s.assertFalse(M.status(s.g)['in'])

    def test_a_failed_click_does_not_hide_the_good_one(s):
        s.click(); good = O.last(s.g)[1]['id']; wr(B.MOD_GSC, 'other'); s.build_ok = False
        with s.assertRaisesRegex(K.Stop, 'did not go in'):
            s.click()
        s.assertEqual(O.last(s.g)[1]['id'], good)

    def test_undo_looks_before_it_takes_anything(s):
        s.click(); s.en.update(json.loads(rd(s.k + '/mods.json'))['enabled']); s.en['bw_own_chars_01'] = False; s.switches(); mid = s.game()
        with s.assertRaisesRegex(K.Stop, r'bw_own_chars_01 was switched off since. Switch it on again'):
            O.undo(s.g, quiet)
        s.assertEqual(s.game(), mid); s.en['bw_own_chars_01'] = True; s.switches(); O.undo(s.g, quiet); s.assertIsNone(O.last(s.g))

    def test_the_players_newer_choice_stays(s):
        s.click(); B.sw_switch(True, pct=30, own=True); O.undo(s.g, quiet); s.assertEqual((B.sw_values()['pct'], B.sw_state()[0]), ('30', True))

    def test_the_station_repairs_go_first(s):
        wr(B.TEMPLATE, 'if (istrue(level.bw_cursed))'); before = s.game(); s.assertEqual(O.look(s.g)['stop'], '')            # no such button on this PC
        wr(O.REPAIRS, 'x')
        with s.assertRaisesRegex(K.Stop, 'STATION REPAIRS IN'):
            s.click()
        s.assertEqual(s.game(), before); wr(B.MOD_SRC_DIR + '/zm_blackwing_modes.gsc', 'level.bw_cursed = 1;')
        s.assertEqual(O.look(s.g)['stop'], ''); s.assertEqual(len(s.click()['done']), 3)

    def test_two_windows(s):
        got = []

        def zombies(args, line):
            if args[0] == 'build':
                for job in (lambda: O.undo(s.g, quiet), lambda: O.run(s.g, None, None, quiet)):
                    try:
                        job()
                    except K.Stop as e:
                        got.append(str(e))
            return s.fake_build(args, line)
        with mock.patch.object(O, '_build', zombies):
            s.click()
        s.assertEqual(got, [O.BUSY] * 2); O.undo(s.g, quiet); s.assertIsNone(O.last(s.g))

    def test_bo7_opens_in_the_middle_of_each_part(s):
        real_wait, real_write, real_closed = O.wait_closed, M.write, M.still_closed
        n = [0]

        def count(to, src=None, data=None):
            n[0] += 1
            return real_write(to, src, data)
        with mock.patch.object(M, 'write', count):
            s.click()                                                              # how many writes are there now?
        last = n[0]
        while O.last(s.g):
            O.undo(s.g, quiet)
        for at, quick in ((3, False), (30, False), (last - 2, False), (last - 1, False), (last, False), (30, True)):              # quick: closed again before the button sees why its part stopped
            n, before = [0], {k: v for k, v in s.game().items() if 'blackwing_sw_zombies' not in k}

            def opened(to, src=None, data=None):
                n[0] += 1
                if n[0] == at:
                    s.open = 'BO7'
                return real_write(to, src, data)

            def closed(game):
                try:
                    real_closed(game)
                except M.Opened:
                    s.open = '' if quick else s.open
                    raise
            with mock.patch.object(M, 'write', opened), mock.patch.object(M, 'still_closed', closed), mock.patch.object(O, 'wait_closed', lambda *a: s.shut(real_wait, *a)):
                s.assertEqual(s.click()['done'], ['ready', 'hero', 'zombies'], at)
            s.assertGreaterEqual(n[0], at); s.assertTrue(M.status(s.g)['in']); s.assertIsNone(M.cut_off(s.g))
            while O.last(s.g):
                O.undo(s.g, quiet)
            s.assertEqual({k: v for k, v in s.game().items() if 'blackwing_sw_zombies' not in k}, before, at)

    def test_another_pick_while_it_waits(s):
        real = O.wait_closed; s.open = 'BO7'

        def play():
            s.pick(72); s.open = ''
        with mock.patch.object(O, 'wait_closed', lambda *a: real(*a, every=.1)):
            threading.Timer(.4, play).start(); d = s.click()
        s.assertEqual((d['name'], M.status(s.g)['hero'], M.status(s.g)['in']), ('Hero 72', 72, True))

    def test_it_waits_for_another_build(s):
        said = []; wr(O.L.LOCK, json.dumps({'pid': 2, 'task': 'x', 'time': ''})); lock = s.root + '/lock/acts.lock'
        threading.Timer(1.5, lambda: os.replace(lock, s.root + '/lock/gone')).start()
        s.assertEqual(len(s.click(waiting=said.append)['done']), 3); s.assertEqual((said[0], said[-1]), (O.BUILD, ''))
        s.assertFalse(os.path.exists(lock)); s.assertNotIn(O.L.HELD_ENV, os.environ)
        wr(lock, json.dumps({'pid': 2, 'task': 'x', 'time': ''})); stop = threading.Event(); threading.Timer(.5, stop.set).start(); O_mid = s.game(); B.sw_switch(None, own=False)
        with s.assertRaises(O.Cancelled):
            s.click(stop=stop)
        s.assertEqual([n for n in os.listdir(s.root + '/lock/acts.queue') if n.endswith('.json')], [])
        s.assertEqual({k: v for k, v in s.game().items() if 'sw_zombies' not in k}, {k: v for k, v in O_mid.items() if 'sw_zombies' not in k})

    def test_started_by_the_one_who_has_the_turn(s):
        """12-23: a test under bw_acts_lock.py run waited 15 minutes for itself"""
        mine = json.dumps({'pid': os.getppid(), 'task': 'the parent', 'time': ''}); wr(O.L.LOCK, mine)
        with mock.patch.dict(os.environ, {O.L.HELD_ENV: O.L.LOCK}):
            stop = threading.Event(); t = threading.Timer(60, stop.set); t.start()
            try:
                s.assertEqual(s.click(stop=stop)['done'], ['ready', 'hero', 'zombies'])
            finally:
                t.cancel()
            s.assertEqual(os.environ[O.L.HELD_ENV], O.L.LOCK)
        s.assertEqual(rd(O.L.LOCK).decode(), mine)                                                       # the parent's lock is left alone

    def test_no_queue_folder_on_a_friends_pc(s):
        wr(s.root + '/file', 'x')
        with mock.patch.object(O.L, 'LOCK', s.root + '/file/no/acts.lock'):
            s.assertEqual(len(s.click()['done']), 3)

    def test_the_game_has_no_saved_picks(s):
        s.click(); wr(s.k + '/bo6/picks.json', '{}'); d = s.click(72, 4)
        s.assertEqual(M.picked(s.g)[0], 0); s.assertIn('pick Hero 72 there', ' '.join(d['notes']))

    def test_the_switch_file_comes_back_byte_for_byte(s):
        for old in (json.dumps({'dvars': {}, 'values': {'on': '1', 'own': '0', 'pct': '40'}, 'version': 1}, indent=4).replace('\n', '\r\n').encode(), b'{"values": {"on": "0"}}\n', None):
            wr(B.SW_STORE, old) if old else os.replace(B.SW_STORE, s.root + '/sw_away'); s.click(); s.assertTrue(B.sw_state()[0]); O.undo(s.g, quiet)
            s.assertEqual(rd(B.SW_STORE) if os.path.isfile(B.SW_STORE) else None, old)

    def at_look(s, n, job):
        """BO7 is opened at the n-th look at the running programs. -> (what was said, was it opened?)"""
        polls = [0]

        def running():
            polls[0] += 1
            s.open = 'BO7' if polls[0] == n else s.open
            return s.open
        real = O.wait_closed

        def wait(game, log=print, stop=None, waiting=None, **k):                   # it waits for BO7: "Stop waiting" is pressed
            stop = stop or threading.Event()
            return real(game, log, stop, lambda name: name and stop.set(), **k)
        s.g.running = running
        try:
            with mock.patch.object(O, 'wait_closed', wait):
                job(); said = ''
        except (K.Stop, O.Cancelled) as e:
            said = str(e)
        s.g.running = lambda: s.open; was, s.open = bool(s.open), ''
        return said, was

    def test_bo7_opens_at_every_look_of_the_undo(s):
        """whichever button is pressed then: the undo is finished, nothing is put in on top of it"""
        rest = lambda: {k: v for k, v in s.game().items() if not k.endswith('picks.json')}
        s.setup_(); before, n, halves = rest(), 1, 0
        while True:
            n += 1; s.click(72, 4); s.assertEqual(M.picked(s.g)[0], 72); said, opened = s.at_look(n, lambda: O.undo(s.g, quiet))
            if not opened:
                break
            half = O.half_undone(s.g); s.assertNotIn('Do not start', said)
            if half:
                halves += 1; s.assertNotIn('Nothing was changed', said); s.assertIn('press Undo or the big button', said); s.assertEqual(O.look(s.g)['todo'], ['repair']); s.assertTrue(O.look(s.g)['undo'])
            if half and n % 2:
                d = s.click(); s.assertEqual(d['done'], ['repair']); s.assertIn('undo is finished', d['notes'][0])
            elif O.last(s.g)[0] == 'click':
                O.undo(s.g, quiet)
            s.assertEqual((rest(), M.picked(s.g)), (before, (51, 'bw_ch_h51')), n); s.assertFalse(O.half_undone(s.g))
        s.assertGreater(halves, 4); s.assertEqual(M.picked(s.g)[0], 51); print('BO7 opened at the looks 2 ... %d, %d times in the middle' % (n - 1, halves))

    def test_an_undo_that_cannot_be_finished_does_not_block_the_button(s):
        s.click()
        with mock.patch.object(M, 'undo', side_effect=SystemExit):                                       # the PC goes off
            with s.assertRaises(SystemExit):
                O.undo(s.g, quiet)
        s.assertTrue(O.half_undone(s.g)); f = s.mods + '/bw_own_chars_05/mod.json'; old = rd(f); wr(f, 'somebody'); mid = s.game()
        with s.assertRaisesRegex(K.Stop, 'changed since'):
            s.click()
        s.assertEqual(s.game(), mid); s.assertFalse(O.half_undone(s.g)); wr(f, old); s.assertIn('zombies', s.click()['done'])

    def test_what_the_button_says(s):
        notes = ['The zombies wear BO7 bodies on Ashes as long as this hero is in: Ashes would get 15 model packs, the most is 14.']; s.assertEqual(O.open_points(notes), [])
        bad = ['Statue %d did not come in: no skeleton was found in it. %s' % (i, 'x y ' * 200) for i in range(34)]; b = O.brief(notes + bad)
        s.assertEqual(len(b), 4); s.assertLess(max(map(len, b)), 260); s.assertEqual(b[-1], '32 more characters are not in. The page New characters says why for each.')
        s.assertEqual(O.open_points(notes + bad), ['Statue 0 did not come in', '33 more']); s.assertEqual(O.open_points(bad[:2]), ['Statue 0 did not come in', 'Statue 1 did not come in']); s.assertEqual(O.brief(bad[:1] + ['a'])[0], 'a')

    def test_power_loss_in_the_undo(s):
        s.click()
        with mock.patch.object(M, 'write', side_effect=SystemError('power')):
            with s.assertRaises(SystemError):
                O.undo(s.g, quiet)
        while O.last(s.g):
            O.undo(s.g, quiet)
        s.assertEqual(rd(B.MOD_GSC), b'old'); s.assertEqual(M.picked(s.g)[0], 51); s.assertEqual(len(M.set_up(s.g)), 2)


if __name__ == '__main__':
    unittest.main(verbosity=1)
