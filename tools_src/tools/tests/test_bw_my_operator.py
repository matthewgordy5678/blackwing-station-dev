"""My operator on a stand-in game folder: setup, bring, undo, and what happens when a step fails. Never touches the real game."""
import hashlib, json, os, sys, tempfile, unittest
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, '..', '..', 'tools'), os.path.dirname(HERE), HERE):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)
import bw_my_operator as M
import bw_put_script as P
import kronos_merge_core as K
import bw_operator_scripts as S

KEEP = os.environ.get('BW_TEST_KEEP') or 'F:/Blackwing_Backups/holding/claude2_test_my_operator'                # test folders stay (nothing is deleted)
SRC = os.environ.get('BW_KRONOS_SRC') or 'C:/BO7 Kronos/cod25/kronos/mods/blackwing_menu'
OLD_MENU = os.environ.get('BW_OLD_MENU') or SRC + '/lua/blackwing_operators_post.lua'
OLD_GSC = os.environ.get('BW_OLD_GSC') or os.path.join(HERE, 'data', 'zm_blackwing_heroes_1222.gsc')          # the script of 12-22, before the tool wrote its parts: the one in the game has them already
HEROES = json.load(open(os.environ.get('BW_TEST_HEROES') or 'C:/BO7 Kronos/blackwing_bo7_prototype/data/characters/characters.json', encoding='utf-8'))
HEROES['heroes'] = HEROES['heroes'][:745]; HEROES = json.dumps(HEROES)
quiet = lambda *_a: None


def rd(p):
    with open(p, 'rb') as f:
        return f.read()


def wr(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(b if isinstance(b, bytes) else b.encode('utf-8'))


def tree(root):
    return {os.path.relpath(os.path.join(d, n), root): hashlib.sha256(rd(os.path.join(d, n))).hexdigest() for d, _s, f in os.walk(root) for n in f}


def chars(k):
    base = int(k) * 10
    return [{'idx': base + j, 'name': 'HERO %d' % (base + j), 'model': 'bw_ch_h%d' % (base + j), 'verts': 1000} for j in range(3)]


class T(unittest.TestCase):
    def setUp(s):
        os.makedirs(KEEP, exist_ok=True)
        s.root = tempfile.mkdtemp(prefix='t_', dir=KEEP)
        s.mods, s.k = s.root + '/cod25/kronos/mods', s.root + '/cod25/kronos'
        s.run = ''
        s.g = K.Game(s.root, s.root + '/backups', running=lambda: s.run)
        wr(s.mods + '/blackwing_menu/lua/blackwing_operators_post.lua', rd(OLD_MENU))
        wr(s.mods + '/blackwing_menu/gsc_src/zm_blackwing_heroes.gsc', rd(OLD_GSC))
        wr(s.mods + '/blackwing_menu/mod.json', '{"name":"menu"}'); wr(s.mods + '/stock_mod_zones/mod.json', '{"name":"smz"}')
        en = {'blackwing_menu': True, 'stock_mod_zones': True, 'bw_own_chars_loose01': False}
        s.store, packs = s.root + '/store', {}
        for n in range(1, 10):
            d = 'bw_own_chars_%02d' % n
            for root, ver in ((s.mods, 'old'), (s.store, 'new')):
                c = chars(n) + ([{'idx': 484, 'name': 'BOSSK', 'model': 'bw_ch_bossk', 'verts': 1000}] if n == 9 and ver == 'new' else [])
                files = {'mod.ff': '%s zone %d' % (ver, n) * 50, 'characters.json': json.dumps({'format': 'blackwing_own_characters/1', 'characters': c}),
                         'bw_models.json': json.dumps({'models': [{'model': x['model'], 'verts': x['verts']} for x in c]}), 'README.md': ver}
                if ver == 'old':
                    files['mod.json'] = json.dumps({'name': d, 'requires': ['stock_mod_zones'], 'zone_load': 'per_map', 'zone_maps': M.MAPS})
                else:
                    files[M.STAMP] = json.dumps({'format': 'blackwing_character_pack/2', 'bytes': len(files['mod.ff']), 'mod_ff': hashlib.sha256(files['mod.ff'].encode()).hexdigest()})
                    packs[d] = {f: hashlib.sha256(b.encode()).hexdigest() for f, b in files.items()}
                for f, b in files.items():
                    wr('%s/%s/%s' % (root, d, f), b)
            en[d] = n == 1
        wr(s.store + '/packs.json', json.dumps({'format': 'blackwing_character_packs/2', 'packs': packs}))
        os.link(s.mods + '/bw_own_chars_01/mod.ff', s.root + '/cod25/kmod_bw_own_chars_01.ff')
        wr(s.mods + '/bw_own_chars_loose01/characters.json', json.dumps({'format': 'blackwing_own_characters/1', 'characters': chars(5)}))
        s.en = en
        s.switches()
        s.pick(51)
        s.put = mock.patch.object(P, 'put', s.fake_put); s.put.start(); s.addCleanup(s.put.stop)
        q = mock.patch.object(M, 'store', lambda: s.store); q.start(); s.addCleanup(q.stop)
        import bw_characters as C, bw_new_characters as N
        wr(s.root + '/proto/data/characters/characters.json', HEROES)
        for obj, k, v in ((N, 'room', lambda: s.root + '/room'), (C, 'HEROES', s.root + '/proto/data/characters/characters.json')):
            q = mock.patch.object(obj, k, v); q.start(); s.addCleanup(q.stop)
        import bw_hero_voices as V
        q = mock.patch.object(V, 'store', lambda: s.root + '/voices'); q.start(); s.addCleanup(q.stop)              # there is none, unless a test makes one
        s.gsc_ok, s.dies, s.death = True, '', KeyboardInterrupt
        s.bundle(rd(OLD_GSC).decode())

    def switches(s):
        wr(s.k + '/mods.json', json.dumps({'enabled': s.en}, indent=4).replace('\n', '\r\n'))

    def pick(s, i, body=None):
        wr(s.k + '/bo6/picks.json', json.dumps({'values': {'picks': 'bwhud=1;bwhero=%d.2.-.%s.0.-.-.-.-.-.-;x=1;' % (i, body or 'bw_ch_h%d' % i)}}))

    def fake_put(s, f, name, tag, log=None, kronos=None, backups=None):
        if not s.gsc_ok:
            return False, 'The scripts could not be packed'
        wr(kronos + '/mods/blackwing_menu/gsc_src/' + name, rd(f))
        if s.dies == 'before the bundle':
            raise s.death('')
        s.bundle(rd(f).decode())
        return True, 'ok'

    def bundle(s, text):
        wr(s.mods + '/blackwing_menu/scripts/zm_bwb_core.gsc', '// GENERATED\n#using scripts\\a;\n\n// ======== source: zm_a.gsc ========\n#namespace zm_a;\nx()\n{\n}\n\n// ======== source: zm_blackwing_heroes.gsc ========\n'
           '#namespace zm_blackwing_heroes;\n\n' + text + '\n\n// ======== source: zm_b.gsc ========\n#namespace zm_b;\n')

    def map_packs(s, n, pts=1000):
        for i in range(n):
            d = 'bw_own_map_%02d' % i
            wr('%s/%s/mod.ff' % (s.mods, d), 'z'); wr('%s/%s/bw_models.json' % (s.mods, d), json.dumps({'models': [{'model': 'm%d' % i, 'verts': pts}]}))
            wr('%s/%s/mod.json' % (s.mods, d), json.dumps({'name': d, 'zone_load': 'per_map', 'zone_maps': ['zm_sat_firefly']}))
            s.en[d] = True
        s.switches()

    def game(s):
        return tree(s.root + '/cod25')

    def setup_(s):
        return M.setup(s.g, quiet, s.store)

    # ---------------------------------------------------------------- once
    def test_more_packs_and_a_hero_who_moved(s):
        """12-23: twelve packs in the store, nine in the game, and hero 51 is no longer in pack 05 but in 11"""
        def pack(n, c):
            d = 'bw_own_chars_%02d' % n
            f = {'mod.ff': 'new2 zone %d' % n * 50, 'characters.json': json.dumps({'format': 'blackwing_own_characters/1', 'characters': c}), 'README.md': 'new',
                 'bw_models.json': json.dumps({'models': [{'model': x['model'], 'verts': x['verts']} for x in c]})}
            f[M.STAMP] = json.dumps({'format': 'blackwing_character_pack/2', 'bytes': len(f['mod.ff']), 'mod_ff': hashlib.sha256(f['mod.ff'].encode()).hexdigest()})
            for k, b in f.items():
                wr('%s/%s/%s' % (s.store, d, k), b)
            j = json.loads(rd(s.store + '/packs.json')); j['packs'][d] = {k: hashlib.sha256(b.encode()).hexdigest() for k, b in f.items()}; wr(s.store + '/packs.json', json.dumps(j))
        five = chars(5); pack(5, [c for c in five if c['idx'] != 51]); pack(10, chars(10)); pack(11, chars(11) + [c for c in five if c['idx'] == 51]); pack(12, chars(12))
        before, folders = s.game(), sorted(os.listdir(s.mods)); s.assertIn('9 of 12 character packs', ' '.join(M.set_up(s.g))); s.setup_()
        os.replace(s.mods + '/bw_own_chars_12', s.root + '/twelve'); s.assertEqual(M.set_up(s.g)[0], '11 of 12 character packs are in the mods folder'); os.replace(s.root + '/twelve', s.mods + '/bw_own_chars_12')
        s.assertEqual(M.set_up(s.g), []); s.assertEqual(len(M.status(s.g)['all']), 37)
        sw = json.loads(rd(s.k + '/mods.json'))['enabled']; s.assertEqual([sw['bw_own_chars_%d' % n] for n in (10, 11, 12)], [False] * 3)
        M.bring(s.g, M.plan(s.g), quiet)
        sw = json.loads(rd(s.k + '/mods.json'))['enabled']; s.assertTrue(sw['bw_own_chars_11']); s.assertFalse(sw['bw_own_chars_05']); s.assertTrue(M.status(s.g)['in'])
        M.undo(s.g, quiet); M.undo(s.g, quiet)
        s.assertEqual(s.game(), before); s.assertEqual(sorted(os.listdir(s.mods)), folders)

    def test_setup_and_undo(s):
        before = s.game()
        with s.assertRaisesRegex(K.Stop, 'First'):
            M.plan(s.g)
        s.assertEqual(len(M.set_up(s.g)), 2)
        s.setup_()
        s.assertEqual(M.set_up(s.g), [])
        st = M.status(s.g)
        s.assertEqual((len(st['all']), len(st['ready']), st['in']), (28, 3, False))
        s.assertEqual(rd(s.root + '/cod25/kmod_bw_own_chars_01.ff'), rd(s.store + '/bw_own_chars_01/mod.ff'))       # both names of the file
        s.assertTrue(os.path.samefile(s.root + '/cod25/kmod_bw_own_chars_01.ff', s.mods + '/bw_own_chars_01/mod.ff'))
        s.assertIn('["bw_own_chars_09"] = "90-92 484"', rd(s.mods + '/blackwing_menu/lua/' + S.INDEX).decode())
        s.assertEqual(json.loads(rd(s.k + '/mods.json'))['enabled'], s.en)
        with s.assertRaisesRegex(K.Stop, 'ready already'):
            s.setup_()
        M.undo(s.g, quiet)
        s.assertEqual({k: v for k, v in s.game().items()}, before)
        s.assertTrue(os.path.samefile(s.root + '/cod25/kmod_bw_own_chars_01.ff', s.mods + '/bw_own_chars_01/mod.ff'))
        with s.assertRaisesRegex(K.Stop, 'nothing to undo'):
            M.undo(s.g, quiet)

    def test_a_friend_wears_his_body_on_every_map(s):
        """The old script knew the own bodies only on four maps of BO7, so on a map of our own (zm_bw_nacht) a friend stayed a BO7 operator (d902dbdf, 12-23)"""
        old = """    level.bwh_custom_models = [];
    level.bwh_map_code = getdvar(@"mapname", "");
    if (level.bwh_map_code == "zm_sat_firefly" || level.bwh_map_code == "zm_sat_ruby")
    {
        level.bwh_custom_models[811] = "bw_ch_darth_vader_cloaked_lego";
    }
"""
        out = M.S.heroes(old + M.S.FRIEND_OLD + M.S.LOOK_OLD + M.S.APPLY_OLD + M.S.CAM_OLD + M.S.WATCH_OLD + M.S.BACK_OLD)
        live = SRC + '/gsc_src/' + M.GSC
        for text in [out] + ([M.S.heroes(rd(live).decode('utf-8-sig'))] if os.path.isfile(live) else []):
            s.assertNotIn('bwh_map_code', text); s.assertNotIn('"zm_sat_', text)      # no map is asked for: zm_bw_nacht gets the same script
            s.assertIn('modelexists(level.bwh_custom_models[self.bwh_hn])', text)
            s.assertEqual(M.S.heroes(text), text)
        s.assertNotIn('mapname', M.S.menu(rd(OLD_MENU).decode('utf-8-sig')).split('O.hostHelp', 1)[1][:2500])      # nor does the host's answer

    def test_portrait_script_newest_or_left_alone(s):
        import bw_hero_face_lua as F
        s.newest(F, s.mods + '/bw_hero_face/lua/bw_hero_face_post.lua')

    def test_operators_page_newest_or_left_alone(s):
        import bw_operator_grid_lua as F
        s.assertEqual(s.root and M.S.grid(''), None)                # no such file: none is made
        s.newest(F, s.mods + '/blackwing_menu/lua/blackwing_operators_grid_post.lua')

    def newest(s, F, p):
        with mock.patch.object(F, 'OLD', {hashlib.sha256(b'old\n').hexdigest()}):
            wr(p, 'old\r\n'); before = s.game()
            s.setup_(); s.assertEqual(rd(p).decode(), F.TEXT); s.assertEqual(M.set_up(s.g), [])
            M.undo(s.g, quiet); s.assertEqual(s.game(), before)
            wr(p, 'my own'); s.setup_(); s.assertEqual(rd(p), b'my own'); s.assertEqual(M.set_up(s.g), [])

    def test_leftover_home_script_goes_out_and_comes_back(s):
        p = s.mods + '/bw_own_chars_01/lua/blackwing_home_operator_post.lua'
        wr(p, 'old'); before = s.game()
        s.setup_(); s.assertFalse(os.path.exists(p))
        M.undo(s.g, quiet); s.assertEqual(s.game(), before)

    def test_every_failure_puts_everything_back(s):
        before, real, n = s.game(), M.write, [0]

        def count(to, src=None, data=None):
            n[0] += 1
            return real(to, src, data)
        with mock.patch.object(M, 'write', count):
            s.setup_()                                                             # how many writes are there now? The last ones have to be tried too
        last = n[0]
        M.undo(s.g, quiet)
        s.assertEqual(s.game(), before)
        for at in sorted({1, 2, 9, 25, 40, last - 1, last}):
            n[0] = 0

            def bad(to, src=None, data=None):
                n[0] += 1
                if n[0] == at:
                    real(to, None, b'half')
                    raise OSError('disk')
                return real(to, src, data)
            with mock.patch.object(M, 'write', bad):
                try:
                    s.setup_()
                    s.fail('no failure at %d (%d writes)' % (at, n[0]))
                except K.Stop as e:
                    s.assertIn('Everything is back', str(e), at)
            s.assertEqual(s.game(), before, at)

    def test_script_that_cannot_be_packed(s):
        before = s.game(); s.gsc_ok = False
        with s.assertRaisesRegex(K.Stop, 'could not be packed.*Everything is back'):
            s.setup_()
        s.assertEqual(s.game(), before)

    def test_changed_script_stops_first(s):
        p = s.mods + '/blackwing_menu/lua/blackwing_operators_post.lua'
        wr(p, rd(p).replace(b'pcall(sendHero)', b'pcall(sendHero2)')); before = s.game()
        with s.assertRaisesRegex(K.Stop, 'not the ones this tool knows'):
            s.setup_()
        s.assertEqual(s.game(), before)

    def test_damaged_store_and_open_game(s):
        before = s.game()
        s.run = 'BO7'
        with s.assertRaisesRegex(K.Stop, 'Close BO7'):
            s.setup_()
        s.run = ''
        wr(s.store + '/bw_own_chars_04/mod.ff', 'x')
        with s.assertRaisesRegex(K.Stop, 'damaged'):
            s.setup_()
        s.assertEqual(s.game(), before)

    # ---------------------------------------------------------------- a hero
    def test_full_map_his_pack_takes_the_place(s):
        s.map_packs(13); s.setup_(); before = s.game()
        p = M.plan(s.g)
        s.assertEqual((p['pack'], p['on'], p['off'], p['zombies'], p['change']), ('bw_own_chars_05', {'bw_own_chars_05': True, 'bw_own_chars_01': ['zm_sat_ruby', 'zm_sat_mantis', 'zm_sat_scarab', 'zm_sat_locust']}, [], True, True))
        s.assertEqual(p['gaps'], ['zm_sat_firefly']); s.assertIn('BO7 bodies on Ashes as long', p['notes'][0]); s.assertEqual(p['maps']['zm_sat_firefly'][1], 14)
        M.bring(s.g, p, quiet)
        st = M.status(s.g); s.assertTrue(st['in']); s.assertFalse(M.plan(s.g)['change'])
        s.assertNotIn('zone_maps', json.loads(rd(s.mods + '/bw_own_chars_05/mod.json')))
        s.assertIn('M["bw_own_chars_05"] = true', rd(s.mods + '/bw_own_chars_05/lua/bw_own_chars_05_list_post.lua').decode())
        with s.assertRaisesRegex(K.Stop, 'already'):
            M.bring(s.g, M.plan(s.g), quiet)
        M.undo(s.g, quiet); s.assertEqual(s.game(), before)

    def test_room_for_the_zombies(s):
        s.map_packs(5); s.setup_()
        p = M.plan(s.g); M.bring(s.g, p, quiet)
        s.assertEqual(p['on'], {'bw_own_chars_05': True, 'bw_own_chars_01': M.MAPS}); s.assertEqual(p['gaps'], [])
        s.assertEqual(json.loads(rd(s.mods + '/bw_own_chars_01/mod.json'))['zone_maps'], M.MAPS)
        s.assertIn('M["bw_own_chars_01"] = nil', rd(s.mods + '/bw_own_chars_01/lua/bw_own_chars_01_list_post.lua').decode())
        s.pick(11); p = M.plan(s.g); s.assertEqual((p['on'], p['off']), ({'bw_own_chars_01': True}, ['bw_own_chars_05']))
        M.bring(s.g, p, quiet); s.assertTrue(M.status(s.g)['in'])
        p = M.plan(s.g, 484, also=['bw_own_chars_03']); s.assertEqual(p['name'], 'Bossk'); s.assertEqual(sorted(p['on']), ['bw_own_chars_01', 'bw_own_chars_03', 'bw_own_chars_09'])

    def test_all_maps_in(s):
        """12-23, all seven own maps on five BO7 maps: two are full, and Totenreich counts more than Rex Infernus"""
        n = dict(zm_sat_firefly=13, zm_sat_ruby=13, zm_sat_mantis=11, zm_sat_locust=11, zm_sat_hornet=6)
        for m, k in n.items():
            for i in range(k):
                d = 'own_%s_%d' % (m, i); wr('%s/%s/mod.json' % (s.mods, d), json.dumps({'zone_load': 'per_map', 'zone_maps': [m]})); wr('%s/%s/mod.ff' % (s.mods, d), 'x')
        s.setup_(); p = M.plan(s.g)
        s.assertEqual(p['on'], {'bw_own_chars_05': True, 'bw_own_chars_01': ['zm_sat_mantis', 'zm_sat_scarab', 'zm_sat_locust', 'zm_sat_hornet']})
        s.assertEqual(p['gaps'], ['zm_sat_firefly', 'zm_sat_ruby']); s.assertIn('on Ashes and Astra Malorum as long', p['notes'][0]); s.assertLessEqual(max(z for _p, z in p['maps'].values()), K.ZONES)
        M.bring(s.g, p, quiet); s.assertTrue(M.status(s.g)['in']); s.assertFalse(M.plan(s.g)['change'])
        s.pick(11); p = M.plan(s.g); s.assertEqual((p['on'], p['gaps'], p['notes']), ({'bw_own_chars_01': True}, [], []))      # his hero is in the zombies' pack: everything everywhere

    def test_too_many_points(s):
        s.map_packs(2, 4_049_000); s.setup_()
        was = K.load_after([], s.g)['maps']['zm_sat_firefly'][0]; p = M.plan(s.g); s.assertLessEqual(p['maps']['zm_sat_firefly'][0], max(was, K.POINTS)); s.assertEqual('zm_sat_firefly' in p['gaps'], 'zm_sat_firefly' not in p['on']['bw_own_chars_01'])
        s.map_packs(3, 4_049_000)
        s.en['bw_own_chars_01'] = False; s.switches()
        with s.assertRaisesRegex(K.Stop, 'does not fit'):
            M.plan(s.g)

    def test_outfit_and_nobody(s):
        s.setup_(); s.pick(51, 'bw_ch_h72')
        p = M.plan(s.g); s.assertEqual((p['pack'], p['name']), ('bw_own_chars_07', 'Hero 72'))
        s.pick(51, 'body_c_x'); s.assertEqual(M.plan(s.g)['pack'], 'bw_own_chars_05')
        s.pick(735, '-')
        with s.assertRaisesRegex(K.Stop, 'no own body'):
            M.plan(s.g)
        wr(s.k + '/bo6/picks.json', '{}'); s.assertEqual(M.picked(s.g), (0, ''))
        with s.assertRaisesRegex(K.Stop, 'No hero is picked'):
            M.plan(s.g)

    def test_the_pick_is_saved_too(s):
        s.setup_(); s.pick(11); f = s.k + '/bo6/picks.json'
        wr(f, rd(f).replace(b'.0.-.-.-.-.-.-', b'.0.-.623.-.7.-.-'))
        M.bring(s.g, M.plan(s.g, 72), quiet, grp=4)
        s.assertEqual(M.picked(s.g), (72, 'bw_ch_h72'))
        s.assertEqual(json.loads(rd(f))['values']['picks'], 'bwhud=1;bwhero=72.4.-.bw_ch_h72.0.-.623.-.7.-.-;x=1;')
        M.bring(s.g, M.plan(s.g, 71), quiet, grp=4); s.assertEqual(M.picked(s.g)[0], 71)          # same pack, only the pick
        with s.assertRaisesRegex(K.Stop, 'already'):
            M.bring(s.g, M.plan(s.g, 71), quiet, grp=4)
        s.assertEqual(M.last(s.g)['title'], 'Hero 71 picked'); M.undo(s.g, quiet); s.assertEqual(M.picked(s.g)[0], 72); s.assertTrue(M.status(s.g)['in'])
        M.undo(s.g, quiet); s.assertEqual(json.loads(rd(f))['values']['picks'], 'bwhud=1;bwhero=11.2.-.bw_ch_h11.0.-.623.-.7.-.-;x=1;')
        M.bring(s.g, M.plan(s.g, 72), quiet, grp=4); s.pick(33); M.undo(s.g, quiet); s.assertEqual(M.picked(s.g)[0], 33)    # picked in the game since: stays
        os.remove(f); s.assertFalse(M.set_entry(s.g, 'bwhero=1.1.-.bw_ch_a.0')); s.assertFalse(os.path.exists(f))
        said = []; M.bring(s.g, M.plan(s.g, 72), said.append, grp=4); s.assertIn('Pick Hero 72 on the OPERATORS page', ' '.join(said)); s.assertFalse(os.path.exists(f))

    # ---------------------------------------------------------------- the PC stops in the middle
    def dead(s, at, job):
        """the program ends at the write number `at`: nothing after it runs, no roll-back either"""
        real, n = M.write, [0]

        def cut(to, src=None, data=None):
            n[0] += 1
            if n[0] == at:
                if os.path.isfile(to):
                    with open(to, 'r+b') as f:                                        # one with two names is written in place; every other one is replaced whole, a power cut leaves zeros
                        f.write(b'half') if os.stat(to).st_nlink > 1 else f.write(bytes(os.path.getsize(to)))
                raise SystemError('power')
            return real(to, src, data)
        with mock.patch.object(M, 'write', cut), mock.patch.object(M.Job, 'failed', lambda _s, e: (_ for _ in ()).throw(e)):
            with s.assertRaises(SystemError):
                job()

    def test_power_loss_in_setup(s):
        before = s.game()
        for at in (1, 3, 20, 45):
            s.dead(at, s.setup_)
            s.assertTrue(M.status(s.g)['cut'], at); s.assertIn('not finished', M.set_up(s.g)[0])
            M.undo(s.g, quiet); s.assertEqual(s.game(), before, at); s.assertEqual(M.status(s.g)['cut'], '')
        s.dead(3, s.setup_); s.setup_(); s.assertEqual(M.set_up(s.g), []); M.undo(s.g, quiet); s.assertEqual(s.game(), before)

    def test_power_loss_while_packing(s):
        before = s.game(); s.dies = 'before the bundle'
        with mock.patch.object(M.Job, 'failed', lambda _s, e: (_ for _ in ()).throw(e)):
            with s.assertRaises(KeyboardInterrupt):
                s.setup_()
        s.dies = ''
        s.assertIn('1 script files', ' '.join(M.set_up(s.g)))
        s.setup_(); s.assertEqual(M.set_up(s.g), []); M.undo(s.g, quiet); s.assertEqual(s.game(), before)

    def test_ctrl_c_and_full_disk_while_packing(s):
        before = s.game(); s.dies = 'before the bundle'
        for s.death in (KeyboardInterrupt, OSError):
            with s.assertRaisesRegex(K.Stop, r'^(KeyboardInterrupt|OSError). Everything is back'):
                s.setup_()
            s.assertEqual(s.game(), before)

    def test_power_loss_in_bring(s):
        s.map_packs(5); s.setup_(); before = s.game()
        s.dead(2, lambda: M.bring(s.g, M.plan(s.g), quiet)); s.assertFalse(M.status(s.g)['setup'] == [])
        with s.assertRaisesRegex(K.Stop, 'First'):
            M.plan(s.g)
        s.setup_(); s.assertEqual(s.game(), before); M.bring(s.g, M.plan(s.g), quiet); s.assertTrue(M.status(s.g)['in'])

    def test_power_loss_in_undo(s):
        before = s.game(); s.setup_(); real = M.write
        with mock.patch.object(M, 'write', side_effect=SystemError('power')):
            with s.assertRaises(SystemError):
                M.undo(s.g, quiet)
        s.assertEqual(M.last(s.g)['state'], 'undoing'); M.undo(s.g, quiet); s.assertEqual(s.game(), before); s.assertIsNone(M.last(s.g))
        s.assertIs(M.write, real)

    def test_somebody_elses_newer_file_stays(s):
        """cut off after the menu file and the hero script; both were written by another tool since"""
        menu, src = s.mods + '/blackwing_menu/lua/blackwing_operators_post.lua', s.mods + '/blackwing_menu/gsc_src/' + M.GSC
        s.dies = 'before the bundle'
        with mock.patch.object(M.Job, 'failed', lambda _s, e: (_ for _ in ()).throw(e)):
            with s.assertRaises(KeyboardInterrupt):
                s.setup_()
        s.dies = ''; wr(menu, 'newer menu'); wr(src, 'newer script'); said = []
        s.assertTrue(M.recover(s.g, said.append)); s.assertEqual((rd(menu), rd(src)), (b'newer menu', b'newer script'))
        s.assertEqual(sum('stays as it is' in x for x in said), 1 + (M.S.menu(rd(OLD_MENU).decode('utf-8')) != rd(OLD_MENU).decode('utf-8'))); s.assertTrue(M.in_bundle(s.g, 'newer script')); s.assertIsNone(M.cut_off(s.g))

    def test_our_own_torn_script_comes_back(s):
        before, src = s.game(), s.mods + '/blackwing_menu/gsc_src/' + M.GSC
        s.dies = 'before the bundle'
        with mock.patch.object(M.Job, 'failed', lambda _s, e: (_ for _ in ()).throw(e)):
            with s.assertRaises(KeyboardInterrupt):
                s.setup_()
        s.dies = ''; wr(src, rd(src)[:700]); M.recover(s.g, quiet); s.assertEqual(s.game(), before)

    def test_bo7_opens_while_files_are_written(s):
        before, real, n = s.game(), M.write, [0]

        def opened(to, src=None, data=None):
            n[0] += 1
            if n[0] == 7:
                s.run = 'BO7'
            return real(to, src, data)
        with mock.patch.object(M, 'write', opened):
            with s.assertRaisesRegex(M.Opened, 'BO7 was opened in the middle'):
                s.setup_()
        s.assertEqual(n[0], 7); mid = s.game()
        with s.assertRaisesRegex(K.Stop, 'Close BO7'):
            s.setup_()
        s.assertEqual(s.game(), mid); s.run = ''; M.undo(s.g, quiet); s.assertEqual(s.game(), before)

    def test_a_newer_build_in_the_store(s):
        s.setup_(); s.assertEqual(M.set_up(s.g), [])
        d, new = s.store + '/bw_own_chars_05/', b'newest zone'
        wr(d + 'mod.ff', new); st = json.loads(rd(d + M.STAMP)); st.update(bytes=len(new), mod_ff=hashlib.sha256(new).hexdigest()); wr(d + M.STAMP, json.dumps(st))
        j = json.loads(rd(s.store + '/packs.json')); j['packs']['bw_own_chars_05'].update({f: hashlib.sha256(rd(d + f)).hexdigest() for f in ('mod.ff', M.STAMP)}); wr(s.store + '/packs.json', json.dumps(j))
        s.assertIn('1 packs', M.set_up(s.g)[0]); s.setup_(); s.assertEqual(M.set_up(s.g), []); s.assertEqual(rd(s.mods + '/bw_own_chars_05/mod.ff'), new)
        with mock.patch.object(M, 'store', lambda: s.root + '/nowhere'):
            s.assertEqual(M.set_up(s.g), [])

    def test_the_home_screen_asks_before_it_shows(s):
        s.assertIn('RequestModels', S.home()); s.assertRegex(S.home(), r'version = ([4-9]|\d\d)')

    def test_is_bo7_open_the_fast_way(s):
        s.assertIn(M.open_now(), ('', 'BO7', 'the Kronos launcher')); s.assertIn(K.game_open().split(' (could')[0], (M.open_now(), 'BO7'))                 # tasklist gives up on a busy PC and says so

    def test_what_the_home_screen_said(s):
        f, own = s.root + '/log.txt', "x blackwing home operator: loaded\n"
        line = lambda *a: wr(f, own + ''.join('k1 blackwing home operator: %s\n' % x for x in a)) or M.last_seen(f)[0]
        s.assertEqual(line('figure 0: the game has bw_ch_a = true'), 'good'); s.assertEqual(line('figure 0: the game has bw_ch_a = false'), 'bad')
        now = 'figure 0 is now bw_ch_a as hash 1'
        s.assertEqual(line('figure 0 after 200 ms the game says: loaded hash=true', now), 'info')
        s.assertEqual(line(now, "figure 0 after 500 ms the game says: hash=true text=false loaded=true streamed=false BO7's own=false"), 'good')
        s.assertEqual(line(now, "figure 0 after 500 ms the game says: hash=false text=false loaded=true streamed=true BO7's own=true"), 'info')
        s.assertEqual(line(now, "figure 0: bw_ch_a is not taken by the game, BO7's own operator stays (miss 1)"), 'bad')

    def test_one_window_at_a_time(s):
        s.setup_()
        with M.alone(s.g):
            for job in (s.setup_, lambda: M.undo(s.g, quiet), lambda: M.bring(s.g, M.plan(s.g), quiet)):
                with s.assertRaisesRegex(K.Stop, 'Another window'):
                    job()
        p = M.plan(s.g); s.map_packs(13)
        with s.assertRaisesRegex(K.Stop, 'changed since'):
            M.bring(s.g, p, quiet)
        M.bring(s.g, M.plan(s.g), quiet)

    def test_damaged_pack_in_the_game(s):
        wr(s.mods + '/bw_own_chars_04/characters.json', ''); s.setup_(); s.assertEqual(M.set_up(s.g), []); s.assertEqual(len(M.status(s.g)['all']), 28)

    def test_a_needed_mod_is_off(s):
        s.setup_(); s.en['stock_mod_zones'] = False; s.switches()
        with s.assertRaisesRegex(K.Stop, 'stock_mod_zones is switched off'):
            M.plan(s.g)

    def test_outfit_that_is_another_hero(s):
        """saved: hero 51 in the outfit OTHER, a BO7 body because pack 07 is off. Hero 72 is the one called OTHER (2005)"""
        import bw_characters as C
        s.setup_()
        wr(s.mods + '/blackwing_menu/lua/blackwing_hero_extras_data_post.lua', 'local SIG = {\n    [51] = { "dark", "x" },\n}\nlocal OUTFITS = {\n    [51] = { "DEFAULT", "OTHER", "NOBODY" }, -- A\n}\n')
        with mock.patch.object(C, '_heroes', lambda: {51: {'row': {'name': 'A'}}, 72: {'row': {'name': 'OTHER (2005)'}}}):
            for fit, pack in ((1, '07'), (2, '05'), (9, '05'), (0, '05')):
                wr(s.k + '/bo6/picks.json', json.dumps({'values': {'picks': 'bwhero=51.2.sk.c_x.%d.-.-.-.-.-.-;' % fit}}))
                s.assertEqual(M.plan(s.g)['pack'], 'bw_own_chars_' + pack, fit)
            wr(s.k + '/bo6/picks.json', json.dumps({'values': {'picks': 'bwhero=51.2.sk.-.1.-.-.-.-.-.-;'}})); s.assertEqual(M.status(s.g)['name'], 'Hero 72')

    def test_hero_in_two_packs(s):
        f = s.mods + '/bw_own_chars_05/characters.json'; j = json.loads(rd(f)); j['characters'].append(chars(1)[0]); wr(f, json.dumps(j))
        s.assertEqual(M.pack_of(M.packs(s.g), 10), 'bw_own_chars_01'); s.setup_(); s.assertEqual(M.set_up(s.g), [])

    def test_names(s):
        s.assertEqual([M.nice(x) for x in ("DARTH MAUL (BATTLEFRONT II 2017)", "AT-AT DRIVER (2005)", "TIE FIGHTER PILOT", "THE CHILD", "QUI-GON JINN", "BO-KATAN'S GUARD")],
                      ["Darth Maul (Battlefront II 2017)", "AT-AT Driver (2005)", "TIE Fighter Pilot", "The Child", "Qui-Gon Jinn", "Bo-Katan's Guard"])

    def test_repeats_go_off(s):
        s.en['bw_own_chars_loose01'] = True; s.switches(); s.setup_()
        s.assertIn('bw_own_chars_loose01', M.plan(s.g)['off'])

    def test_undo_refuses_a_changed_file(s):
        s.setup_(); M.bring(s.g, M.plan(s.g), quiet)
        wr(s.mods + '/bw_own_chars_05/mod.json', '{}'); before = s.game()
        with s.assertRaisesRegex(K.Stop, 'changed since'):
            M.undo(s.g, quiet)
        s.assertEqual(s.game(), before)

    def test_switch_that_fails(s):
        s.setup_(); before = s.game(); real = K.write_atomic

        def bad(p, d):
            if p.endswith('mods.json') and b'"bw_own_chars_05": true' in d:
                raise OSError('locked')
            return real(p, d)
        with mock.patch.object(K, 'write_atomic', bad):
            with s.assertRaisesRegex(K.Stop, 'Everything is back'):
                M.bring(s.g, M.plan(s.g), quiet)
        s.assertEqual(s.game(), before)

    def test_what_the_log_says(s):
        p = s.root + '/log.txt'
        say = lambda *r: wr(p, ''.join('[1] blackwing home operator: %s\n' % x for x in r))
        s.assertIsNone(M.last_seen(p))
        say('loaded', 'ready (3 heroes)', 'figure 0 is now bw_ch_a', 'figure 0: the game has bw_ch_a = true'); s.assertEqual(M.last_seen(p)[0], 'good')
        say('figure 0: the game has bw_ch_a = true', 'loaded', 'figure 0: the game has bw_ch_b = false'); s.assertEqual(M.last_seen(p)[0], 'bad')
        say('loaded'); s.assertEqual(M.last_seen(p)[0], 'info')

    def test_half_files_go_away(s):
        """a write that was cut off, or whose file was in use, just when the finished file gets its name"""
        s.setup_(); s.pick(51); before, real = s.game(), os.replace
        for name in ('mod.json', 'bw_own_chars_05_list_post.lua', 'mods.json', 'picks.json'):
            for kind in (SystemExit, PermissionError(13, 'in use')):
                n = [0]

                def cut(a, b):
                    if os.path.basename(b) == name and '/cod25' in str(b).replace(os.sep, '/') and not n[0]:
                        n[0] = 1
                        raise kind
                    return real(a, b)
                with mock.patch.object(os, 'replace', cut):
                    try:
                        M.bring(s.g, M.plan(s.g, 51 if name != 'picks.json' else 52), quiet, grp=2)
                    except (K.Stop, SystemExit):
                        pass
                s.assertEqual(n, [1], name)
                if M.last(s.g)['state'] == 'in' and M.last(s.g)['title'].endswith(')'):
                    M.undo(s.g, quiet)                                                                   # a pick that could not be saved never stops the rest
                M.recover(s.g, quiet); s.assertEqual([k for k in s.game() if '.tmp' in k], [], name)
                s.assertEqual({k: v for k, v in s.game().items() if 'picks' not in k}, {k: v for k, v in before.items() if 'picks' not in k}, name); s.assertEqual(M.picked(s.g)[0], 51)

    def test_only_folders_it_made_go_away(s):
        os.makedirs(s.mods + '/empty_one'); os.replace(s.mods + '/bw_own_chars_09', s.root + '/nine'); os.makedirs(s.mods + '/bw_own_chars_09'); before = sorted(os.listdir(s.mods)); s.setup_(); s.assertTrue(os.path.isdir(s.mods + '/bw_own_chars_09/lua'))
        M.undo(s.g, quiet); s.assertEqual(sorted(os.listdir(s.mods)), before); s.assertEqual(os.listdir(s.mods + '/bw_own_chars_09'), [])
        os.rmdir(s.mods + '/bw_own_chars_09'); s.setup_(); f = M.keep_of(s.g) + '/%s/receipt.json' % M.last(s.g)['id']; r = json.loads(rd(f)); s.assertIn('mods/bw_own_chars_09', r.pop('dirs')); wr(f, json.dumps(r))
        M.undo(s.g, quiet); s.assertFalse(os.path.exists(s.mods + '/bw_own_chars_09'))                      # a receipt of the version before this one

    def test_the_pick_comes_back_or_the_undo_is_not_over(s):
        s.setup_(); M.bring(s.g, M.plan(s.g, 72), quiet, grp=4)
        with mock.patch.object(M, 'set_entry', side_effect=PermissionError(13, 'in use')), s.assertRaisesRegex(K.Stop, r'could not be put back: bo6/picks.json'):
            M.undo(s.g, quiet)
        s.assertEqual((M.picked(s.g)[0], M.last(s.g)['state']), (72, 'broken')); M.undo(s.g, quiet); s.assertEqual(M.picked(s.g)[0], 51)

    def test_writes_need_a_person(s):
        with mock.patch.object(K, 'Game', lambda **_k: s.g), mock.patch('sys.stdin') as i:
            i.isatty.return_value = False; before = s.game()
            s.assertEqual([M.main([w]) for w in ('setup', 'bring', 'undo')], [2, 2, 2]); s.assertEqual(s.game(), before)


if __name__ == '__main__':
    unittest.main()
