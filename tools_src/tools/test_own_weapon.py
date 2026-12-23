"""Tests of the own guns: hands, packs, a linker that says no. No game, no linker, no GrayWolf; everything in a new temp folder.   py -3.12 -B test_own_weapon.py"""
import contextlib
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_weapon as O  # noqa: E402

C, V, W, Z = O.C, O.V, O.W, O.Z
SQUARE = np.array([[0, 0, 0], [8, 0, 0], [8, 2, 0], [0, 2, 3]], np.float32), np.array([[0, 1, 2], [0, 2, 3]])


def sheet(n, long=20.0, wide=2.0, up=3.0):
    """a flat piece of n x 1 squares -> (places, normals, uv, faces)"""
    x = np.linspace(0, long, n + 1)
    p = np.concatenate([np.stack([x, 0 * x, 0 * x], 1), np.stack([x, 0 * x + wide, 0 * x + up], 1)]).astype(np.float32)
    a = np.arange(n)
    f = np.concatenate([np.stack([a, a + 1, a + n + 1], 1), np.stack([a + 1, a + n + 2, a + n + 1], 1)])
    return p, np.tile(np.float32([0, 0, 1]), (len(p), 1)), np.zeros((len(p), 2), np.float32), f


def cast(path, meshes):
    """[(name of the material, sheet)] -> a .cast"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    C.write_cast(path, 'm', [(*s, m) for m, s in meshes], {m: {} for m, _s in meshes})


def picture(path, colour, side=8):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new('RGBA', (side, side), colour).save(path)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix='own_weapon_', dir=os.environ.get('BW_TEST_TMP') or None)
        self.addCleanup(t.cleanup)
        self.t = t.name.replace(chr(92), '/')
        self.pl = O.Place(self.t + '/ff')
        self.said = []

    def log(self, *a):
        self.said.append(' '.join(map(str, a)))

    def patch(self, on, name, new):
        m = mock.patch.object(on, name, new)
        m.start()
        self.addCleanup(m.stop)


# ------------------------------------------------------------------------------------------------ packs
class Packs(Base):
    """a stand-in linker: `no` says for a list of guns what it answers"""

    def setUp(self):
        super().setUp()
        self.calls, self.no, self.seen = [], lambda guns, infos, side: None, {}

        def linker(lk, prof, zone, side, infos, build, log=print):
            os.makedirs(build)
            guns = list(dict.fromkeys(i['name'][5:] for i in infos))
            self.calls.append(guns)
            with open(side, encoding='utf-8') as f:
                self.seen = {'rows': json.load(f)['materials'], 'patch': C.MATERIAL_PATCH, 'infos': infos}
            e = self.no(guns, infos, side)
            with open(build + '/linker.log', 'w') as f:
                f.write('words of the linker: %s' % e)
            if e:
                raise e if isinstance(e, Exception) else RuntimeError(e)
            with open(build + '/z.ff', 'wb') as f:
                f.write(b'zone')
            return build + '/z.ff', 'p'

        def write_mod(out, folder, ff, zone, infos, opts, notes, log=print):
            mod = os.path.join(out, folder)
            C.shutil.rmtree(mod, ignore_errors=True)
            os.makedirs(mod)
            C.shutil.copyfile(ff, mod + '/mod.ff')
            O.save(mod + '/custom_ff_maker.json', {'zone': zone})
            return mod, None
        self.patch(C, 'linker_build', linker)
        self.patch(C, 'write_mod', write_mod)
        self.patch(C, 'linker_exe', lambda *a: 'no_linker')
        self.patch(C, 'linker_profile', lambda *a: 'no_profile')
        self.patch(O, 'linker_ready', lambda: None)

    def gun(self, k, hands=True, picked=True, made=O.MADE, colour=None, notes=()):
        d = self.pl.gun(k)
        picture(d + '/textures/a.png', colour or (len(k) * 9 % 255, ord(k[-1]), 40, 255))
        picture(d + '/textures/n.png', (128, 128, 255, 255))
        cast(d + '/gun.cast', [('bwog_metal', sheet(3))])
        O.save(d + '/materials.json', {'materials': [{'name': 'bwog_metal', 'albedo': {'path': 'textures/a.png'}, 'normal': {'path': 'textures/n.png'}}]})
        x = {'tris': 6, 'verts': 8, 'surfaces': 1, 'radius': 20.0}
        j = {'stamp': [k, self.t + '/x.ff', 1, made], 'weapon': k, 'from': 'a mod', 'source': 'mods', 'notes': list(notes), 'sounds': {}, 'facts': {'name': 'Gun ' + k, 'tab': 'ar', 'kind': 'a'},
             'model': {**x, 'bo3': 'wm_' + k, 'poses': [''], 'aim': [3.3, .2], 'view_muzzle': [25, -3, -4], 'view_tris': 6}}
        if hands:
            cast(d + '/view.cast', [('bwog_metal', sheet(3))])
            j['hold'] = {**x, 'view': '- - - 25 3 4 y 33 2'}
        O.save(d + '/gun.json', j)
        if picked:
            p = O.picks(self.pl)
            p['guns'][k] = {'weapon': k, 'from': 'a mod', 'name': 'Gun ' + k, 'notes': []}
            O.save(self.pl.picked, p)

    def build(self, k=None):
        return O.build_packs(k, self.pl, self.log)

    def zones(self):
        return {n: x['guns'] for n, x in O.picks(self.pl)['zones'].items()}

    def test_the_asked_gun_is_built_when_a_pack_is_full(self):
        for k in 'abcdefghijk':
            self.gun(k)
        self.no = lambda g, *_: 'p04_build failed (exit 1): [ZONE_SIZE_INVALID] Zone size is inconsistent or exceeds the limit.' if len(g) > 3 else None
        r = self.build('k')
        self.assertEqual(r['pack'], 'bw_own_guns_1')
        self.assertEqual(self.zones(), {'1': ['k', 'a', 'b']})
        self.assertEqual([len(c) for c in self.calls], [11, 8, 6, 4, 3])           # always smaller, never round and round
        self.assertEqual(r['left_out'], {})
        self.assertEqual(r['waiting'], list('cdefghij'))
        r = self.build()                                                           # and all of them end in a pack
        self.assertEqual((r['waiting'], sorted(sum(self.zones().values(), []))), ([], list('abcdefghijk')))

    def test_guns_with_the_same_picture_do_not_come_back(self):
        for k in 'abcdefg':
            self.gun(k, colour=(5, 5, 5, 255))                                     # all together as many million pixels as one alone: it always looks as if there was room
            for n in 'an':
                os.utime('%s/textures/%s.png' % (self.pl.gun(k), n), (1e9, 1e9))
        self.assertEqual(O.gun_mpx(self.pl.gun('a')), O.gun_mpx(self.pl.gun('g')))
        self.no = lambda g, *_: 'p04_build failed (exit 1): [ZONE_SIZE_INVALID]' if len(g) > 3 else None
        r = self.build('g')
        self.assertEqual([len(c) for c in self.calls], [7, 5, 3])
        self.assertEqual((self.zones(), r['waiting'], r['left_out']), ({'1': ['g', 'a', 'b']}, list('cdef'), {}))
        r = self.build()
        self.assertEqual([len(c) for c in self.calls[3:]], [4, 3, 1])
        self.assertEqual((self.zones(), r['waiting']), ({'1': ['g', 'a', 'b'], '2': ['c', 'd', 'e'], '3': ['f']}, []))

    def lost(self, *a):
        raise O.Bad('the file it came from is not there any more')

    def test_a_gun_with_broken_files_does_not_stop_the_others(self):
        for k, f in (('nopic', 'textures/a.png'), ('nomat', 'materials.json'), ('nocast', 'gun.cast'), ('nojson', 'gun.json')):
            self.gun(k)
            os.replace(self.pl.gun(k) + '/' + f, '%s/%s' % (self.t, k))
        self.gun('half')
        p = self.pl.gun('half') + '/textures/a.png'
        Image.effect_noise((64, 64), 50).save(p)
        with open(p, 'r+b') as f:
            f.truncate(900)
        self.gun('good')
        self.gun('nice')
        self.patch(O, 'renew', self.lost)
        r = self.build('good')
        self.assertEqual((r['pack'], self.zones()), ('bw_own_guns_1', {'1': ['good', 'nice']}))
        self.assertEqual(sorted(r['left_out']), ['half', 'nocast', 'nomat', 'nopic'])      # without gun.json it is not a converted gun
        self.assertRegex(r['left_out']['nopic'], 'files are not whole.*making it again did not work: the file it came from is not there')
        self.assertIn('gun.cast', r['left_out']['nocast'])
        n = len(self.calls)
        self.assertEqual(self.build()['built'], [])                                # all: they are not tried again for nothing
        self.assertEqual(len(self.calls), n)
        with self.assertRaisesRegex(O.Bad, 'Gun nopic is not built: its files are not whole'):
            self.build('nopic')
        os.replace(self.t + '/nopic', self.pl.gun('nopic') + '/textures/a.png')    # its picture is back
        self.assertEqual(self.build('nopic')['pack'], 'bw_own_guns_2')
        self.assertEqual(len(self.calls), n + 1)

    def test_a_gun_with_broken_files_is_made_again_when_its_file_is_there(self):
        self.gun('a')
        self.gun('b')
        os.replace(self.pl.gun('b') + '/materials.json', self.t + '/gone')
        got = []

        def renew(k, pl, log, again):
            got.append((k, again))
            if again:
                self.gun(k, picked=False)
            return O.load(pl.gun(k) + '/gun.json')
        self.patch(O, 'renew', renew)
        r = self.build('a')
        self.assertEqual((got, r['left_out'], self.zones()), ([('a', False), ('b', True)], {}, {'1': ['a', 'b']}))

    def test_only_the_hands_are_refused(self):
        for k in ('e11', 'icr'):
            self.gun(k)
        self.build('e11')
        self.assertEqual(self.zones(), {'1': ['e11', 'icr']})
        p = O.picks(self.pl)
        p['zones']['1']['stamp'] = 'old'
        O.save(self.pl.picked, p)

        def no(guns, infos, _side):
            n = next((i for i, x in enumerate(infos, 1) if x['name'] == 'bw_v_icr'), 0)
            return n and 'p02_model_%03d failed (exit 1): [CAST_LIMIT] CAST exceeds the complexity limit (100%% of it).' % n
        self.no = no
        r = self.build('e11')
        self.assertEqual((self.zones(), r['left_out']), ({'1': ['e11', 'icr']}, {}))
        self.assertEqual([i['name'] for i in self.seen['infos']], ['bw_g_e11', 'bw_v_e11', 'bw_g_icr'])
        self.assertEqual(list(r['no_hands']), ['icr'])
        self.assertIn('does not take its hands: CAST exceeds the complexity limit (100% of it)', r['no_hands']['icr'])
        self.assertIn('view', O.load(self.pl.gun('e11') + '/gun.json')['facts'])
        self.assertNotIn('view', O.load(self.pl.gun('icr') + '/gun.json')['facts'])
        self.assertNotIn('bad', O.picks(self.pl)['guns']['icr'])
        self.assertEqual(O.load(self.pl.ff + '/bw_own_guns_1/custom_ff_maker.json')['hands'], ['e11'])

    def test_a_material_of_the_hands_only(self):
        for k in 'ab':
            self.gun(k)
            d = self.pl.gun(k)
            picture(d + '/textures/s.png', (200, 150, 120, 255))
            j = O.load(d + '/materials.json')
            j['materials'].append({'name': 'bwog_skin', 'albedo': {'path': 'textures/s.png'}})
            O.save(d + '/materials.json', j)
            cast(d + '/view.cast', [('bwog_metal', sheet(3)), ('bwog_skin', sheet(3))])

        def no(guns, _i, side):
            with open(side, encoding='utf-8') as f:
                n = next((m['name'] for m in json.load(f)['materials'] if 'skin' in m['name']), None)
            return n and 'p01_materials failed (exit 1): [MATERIAL_INVALID] %s is no good' % n
        self.no = no
        r = self.build('a')
        self.assertEqual((self.zones(), r['left_out'], sorted(r['no_hands'])), ({'1': ['a', 'b']}, {}, ['a', 'b']))
        self.assertEqual([i['name'] for i in self.seen['infos']], ['bw_g_a', 'bw_g_b'])
        self.assertFalse(any('skin' in m['name'] for m in self.seen['rows']))

    def test_one_gun_too_big_with_hands_goes_in_without(self):
        self.gun('a')
        self.no = lambda g, infos, _s: 'p04_build failed (exit 1): [ZONE_SIZE_INVALID]' if len(infos) > 1 else None
        r = self.build('a')
        self.assertEqual((r['pack'], r['no_hands']), ('bw_own_guns_1', {'a': 'with hands it is too big for a pack'}))

    def test_guns_in_an_old_pack_are_not_waiting(self):
        for k in ('e11', 'krig', 'icr'):
            self.gun(k)
        self.build('e11')
        p = O.picks(self.pl)
        p['zones']['1']['stamp'] = 'from before the hands'
        O.save(self.pl.picked, p)
        self.gun('dl44')
        r = self.build('dl44')
        self.assertEqual((r['pack'], r['waiting'], r['old']), ('bw_own_guns_2', [], ['e11', 'krig', 'icr']))
        r = self.build('e11')                                                      # built again: nothing is old now
        self.assertEqual((r['built'], r['waiting'], r['old']), (['bw_own_guns_1'], [], []))

    def test_make_says_why_when_building_is_not_allowed(self):
        self.gun('a')
        self.patch(O, 'low_priority', lambda: None)
        self.patch(O, 'say', self.log)
        self.patch(O, 'FF', self.pl.ff)
        for e in (C.Refused('The permission ended.'), RuntimeError('Shared acts/linker lock busy'), OSError('disk')):
            def no(e=e):
                raise e
            self.patch(O, 'linker_ready', no)
            self.assertEqual(O.main(['make']), 1)
            self.assertEqual(self.said[-1], 'NOT DONE: Building stopped: %s' % e)
        self.assertEqual(self.calls, [])

    def test_a_bad_gun_is_named_left_out_and_the_others_go_on(self):
        for k in ('good1', 'bad', 'good2'):
            self.gun(k)

        def no(guns, infos, _side):
            n = next((i for i, x in enumerate(infos, 1) if x['name'] == 'bw_g_bad'), 0)
            return n and 'p02_model_%03d failed (exit 1): [BO7_UV_INVALID] UV exceeds float16 limits.' % n
        self.no = no
        r = self.build('good1')
        self.assertEqual(self.zones(), {'1': ['good1', 'good2']})
        self.assertEqual(list(r['left_out']), ['bad'])
        self.assertIn('UV exceeds float16 limits. (BO7_UV_INVALID)', r['left_out']['bad'])
        self.assertTrue(any('Gun bad is left out' in s for s in self.said))
        b = O.picks(self.pl)['guns']['bad']['bad']
        with open(b['log']) as f:
            self.assertIn('BO7_UV_INVALID', f.read())
        n = len(self.calls)                                                        # not tried again with the others, but when it is asked for
        self.build()
        self.assertEqual(len(self.calls), n)
        with self.assertRaisesRegex(O.Bad, 'Gun bad is not built: .*UV exceeds'):
            self.build('bad')
        self.assertEqual(self.calls[-1], ['bad'])
        self.assertEqual(self.zones(), {'1': ['good1', 'good2']})
        self.no = lambda *_: None                                                  # repaired: it goes in, the mark goes away
        self.assertEqual(self.build('bad')['pack'], 'bw_own_guns_2')
        self.assertNotIn('bad', O.picks(self.pl)['guns']['bad'])

    def test_a_bad_material_names_its_gun(self):
        self.gun('aa', colour=(1, 2, 3, 255))
        self.gun('bb', colour=(9, 9, 9, 255))

        def no(guns, _i, side):
            with open(side, encoding='utf-8') as f:
                l = [m['name'] for m in json.load(f)['materials']]
            return 'p01_materials failed (exit 1): [MATERIAL_INVALID] %s is no good' % l[-1] if len(l) > 1 else None
        self.no = no
        r = self.build('aa')
        self.assertEqual((self.zones(), list(r['left_out'])), ({'1': ['aa']}, ['bb']))

    def test_every_failed_try_keeps_its_words(self):
        for k in 'abcd':
            self.gun(k)
        self.no = lambda g, *_: 'p04_build failed (exit 1): [ZONE_SIZE_INVALID]' if len(g) > 1 else None
        self.build('a')
        self.assertEqual((len(self.calls), len(os.listdir(self.pl.root + '/failed_builds'))), (4, 3))

    def test_an_unknown_no_builds_the_asked_gun_alone(self):
        for k in 'abc':
            self.gun(k)
        self.no = lambda g, *_: 'p03_register failed (exit 1): something else' if len(g) > 1 else None
        r = self.build('b')
        self.assertEqual((self.zones(), r['left_out']), ({'1': ['b']}, {}))

    def test_a_build_that_is_not_allowed_is_nobodys_fault(self):
        self.gun('a')
        self.gun('b')
        for e in (C.Refused('no permission'), RuntimeError('Shared acts/linker lock busy: x'), 'p00_project failed (exit 1): odd', 'p04_build failed (exit 1): [IO_ERROR] disk full'):
            self.no = lambda *_: e
            with self.assertRaises(RuntimeError):
                self.build('a')
            self.assertNotIn('bad', O.picks(self.pl)['guns']['a'])
            self.assertEqual(self.zones(), {})

    def test_a_finished_pack_stays_closed_and_an_old_one_is_built_again_with_its_guns(self):
        self.gun('a')
        self.build('a')
        self.gun('b')
        n = len(self.calls)
        self.assertEqual(self.build('b')['pack'], 'bw_own_guns_2')
        self.assertEqual(self.zones(), {'1': ['a'], '2': ['b']})
        self.assertEqual(len(self.calls), n + 1)
        self.assertEqual(self.build('b')['built'], [])                             # up to date: the linker is not started
        p = O.picks(self.pl)
        p['zones']['1'].update(stamp='from before the hands', limit=16.78)
        p['zones']['1']['guns'] = ['a', 'b']
        del p['zones']['2']
        O.save(self.pl.picked, p)
        self.assertFalse(O.finished('1', O.picks(self.pl), self.pl))
        self.assertEqual(self.build('b')['pack'], 'bw_own_guns_1')
        self.assertEqual(self.zones(), {'1': ['b', 'a']})
        self.assertNotIn('limit', O.picks(self.pl)['zones']['1'])

    def test_a_new_pack_never_writes_over_a_folder_that_is_there(self):
        os.makedirs(self.pl.ff + '/bw_own_guns_4')
        self.gun('a')
        self.assertEqual(self.build('a')['pack'], 'bw_own_guns_5')

    def test_hands_and_light_are_in_the_pack(self):
        self.gun('a')
        self.gun('b', hands=False, notes=['no sound', 'no hands (its first-person move is not there)'])
        r = self.build('a')
        self.assertEqual([i['name'] for i in self.seen['infos']], ['bw_g_a', 'bw_v_a', 'bw_g_b'])
        self.assertEqual(r['no_hands'], {'b': 'its first-person move is not there'})
        self.assertTrue(all('emissive' in m for m in self.seen['rows']))
        self.assertIsNotNone(self.seen['patch'])
        self.assertIsNone(C.MATERIAL_PATCH)                                        # put back
        self.assertEqual(O.load(self.pl.gun('a') + '/gun.json')['facts']['view'], '- - - 25 3 4 y 33 2')
        self.assertNotIn('view', O.load(self.pl.gun('b') + '/gun.json')['facts'])
        j = O.load(self.pl.ff + '/bw_own_guns_1/custom_ff_maker.json')
        self.assertEqual((j['light'], j['hands']), (Z.LIGHT, ['a']))
        g = O.load(self.pl.ff + '/bw_own_guns_1/guns.json')
        self.assertIn('poses', g['a'])
        self.assertNotIn('poses', g['b'])

    def test_merge_gets_the_rows_without_light(self):
        self.gun('a')
        with contextlib.redirect_stdout(None):
            infos, rows, _work = Z.catch(lambda: O.build_zone('1', ['a'], self.pl, self.log, light=0))
        self.assertEqual([i['name'] for i in infos], ['bw_g_a', 'bw_v_a'])
        self.assertFalse(any('emissive' in m for m in rows))

    def test_no_view_line_before_the_pack_is_really_there(self):
        self.gun('a')
        self.no = lambda *_: 'p04_build failed (exit 1): [ZONE_SIZE_INVALID]'
        with self.assertRaisesRegex(O.Bad, 'too big for a pack'):
            self.build('a')
        self.assertNotIn('view', O.load(self.pl.gun('a') + '/gun.json')['facts'])

    def test_the_old_pack_of_the_owner_counts_as_old(self):
        self.gun('a')
        now = O.stamp_of(['a'], self.pl)
        with mock.patch.object(O, 'PACKED', 1):
            self.assertNotEqual(now, O.stamp_of(['a'], self.pl))

    def test_an_old_gun_is_made_again_first(self):
        self.gun('a', hands=False, made=4)

        def renew(k, pl, log, again):
            self.gun(k, picked=False)
            return O.load(pl.gun(k) + '/gun.json')
        with mock.patch.object(O, 'renew', renew):
            r = self.build('a')
        self.assertEqual(r['no_hands'], {})

        self.gun('b', hands=False, made=4)
        with mock.patch.object(O, 'renew', self.lost):
            r = self.build('b')
        self.assertEqual((r['pack'], r['no_hands']), ('bw_own_guns_2', {'b': 'it could not be made again with hands: the file it came from is not there any more'}))     # it still goes in
        self.assertTrue(any('stays as it was converted' in s for s in self.said))

    def test_what_is_not_there_says_so(self):
        with self.assertRaisesRegex(O.Bad, 'no converted gun'):
            self.build()
        with self.assertRaisesRegex(O.Bad, 'Convert it again'):
            self.build('nothing')


class Words(unittest.TestCase):
    def test_only_the_full_zone_is_too_big(self):
        for s in ('[ZONE_SIZE_INVALID] x', 'Zone size is inconsistent or exceeds the limit.'):
            self.assertTrue(O.too_big(s))
        for s in ('UV exceeds float16 limits.', 'Position exceeds quantization limits.', 'Normal exceeds XBIN limits.', 'CAST exceeds the complexity limit.', '[XBIN_SIZE_INVALID] XBIN exceeds the size limit.'):
            self.assertFalse(O.too_big(s), s)

    def test_sentence(self):
        self.assertEqual(O.words('p02 failed (exit 1): noise\n[CAST_INVALID] The model is broken.\n'), 'The model is broken. (CAST_INVALID)')
        self.assertEqual(O.words('a\nlast line\n'), 'last line')
        self.assertEqual(O.words(''), 'it gave no reason')


# ------------------------------------------------------------------------------------------------ numbers
class Reload(unittest.TestCase):
    def test_shell_by_shell(self):
        gun = {'reloadTime': '0.567', 'reloadAnim': 'am_t5_spas12_reload_loop', 'reloadStartAnim': 'am_t5_spas12_reload_in'}
        self.assertEqual(O.reload_of(gun, 8), 55)                                  # an old scan: 8 x .567 + about a second
        full = {**gun, 'segmentedReload': '1', 'reloadStartTime': '1.5', 'reloadEndTime': '1', 'reloadStartAdd': '1', 'reloadAmmoAdd': '1'}
        self.assertEqual(O.reload_of(full, 8), 60)                                 # 6.5 s, the script takes at most 6
        ksg = {'segmentedReload': '1', 'reloadTime': '0.7', 'reloadStartTime': '1', 'reloadEndTime': '.8', 'reloadStartAdd': '2', 'reloadAmmoAdd': '2', 'reloadAnim': 'x'}
        self.assertEqual(O.reload_of(ksg, 7), 39)                                  # 2 in the start, then 3 x 2

    def test_a_magazine_is_as_before(self):
        self.assertEqual(O.reload_of({'reloadTime': '2.8', 'reloadAnim': 'am_t5_galil_reload'}, 35), 28)
        self.assertEqual(O.reload_of({}, 30), 24)
        self.assertEqual(O.reload_of({'reloadTime': '.2'}, 30), 8)


# ------------------------------------------------------------------------------------------------ hands
def bone(name, parent, place, bones):
    M = np.eye(4)
    M[:3, 3] = place
    w = bones[parent][5] @ M if parent >= 0 else M
    return [name, parent, w[:3, 3].copy(), np.array(place, float), np.array([0, 0, 0, 1.0]), w]


def bones(*l):
    out = []
    for n, p, at in l:
        out.append(bone(n, p, at, out))
    return out


def mesh(s, b, mat='m'):
    p, n, u, f = s
    return {'vp': p * 2.54, 'vn': n, 'u0': u, 'f': f, 'wb': np.full(len(p), b, np.uint8), 'wv': np.ones(len(p), np.float32), 'm': mat}


def curve(x, y, z, how='absolute'):
    return {k: (np.zeros(1), np.array([float(v)]), how) for k, v in zip(('tx', 'ty', 'tz'), (x, y, z))}


class Hands(Base):
    def setUp(self):
        super().setUp()
        hb = bones(('tag_view', -1, (0, 0, 0)), ('tag_torso', 0, (0, 0, 0)), ('j_shoulder_ri', 1, (0, -20, -10)), ('j_elbow_ri', 2, (-27.3, 0, 0)), ('tag_weapon_right', 1, (35, -45, -44)))
        gb = bones(('tag_weapon', -1, (0, 0, 0)), ('tag_flash', 0, (25.4, 0, 5.08)), ('tag_sights', 0, (0, 0, 0)), ('tag_far', 0, (0, 0, 0)), ('tag_clip', 0, (10, 0, -5)))
        ab = bones(('tag_origin', -1, (0, 0, 0)))
        self.parts = {'hands': (hb, [mesh(sheet(4, 5), 4, 'skin')]), 'gun': (gb, [mesh(sheet(40, 10, .1, 2), 0, 'metal'), mesh(sheet(2, 2, .1, 6), 2, 'hidden'), mesh(sheet(2), 3, 'spare')]),
                      'mag': (ab, [mesh(sheet(2, 1), 0, 'mag')])}
        self.patch(V, 'lighter', lambda d, keep: self.parts[d])

    def move(self, how='absolute', **more):
        m = {'tag_weapon_right': curve(30, -7.62, -7.62, how), 'j_elbow_ri': curve(-30.7, 0, 0, how), 'tag_far': curve(0, 0, 200, how), **more}
        return m, 0

    def test_a_relative_move_of_a_mod_is_read_as_whole_places(self):
        a, b = O.as_placed(self.move(), 'hands')[0], O.as_placed(self.move('relative'), 'hands')[0]
        self.assertEqual(b['tag_weapon_right']['tx'][2], 'absolute')
        self.assertEqual(float(a['tag_weapon_right']['tx'][1][0]), float(b['tag_weapon_right']['tx'][1][0]))
        small = ({'j_elbow_ri': curve(.2, 0, 0, 'relative')}, 0)                   # a real small change stays one
        self.assertEqual(O.as_placed(small, 'hands')[0]['j_elbow_ri']['tx'][2], 'relative')

    def ads(self, first, last):
        return {'tag_torso': {k: (np.array([0., 9.]), np.array([a, b], float), 'relative') for k, a, b in zip(('tx', 'ty', 'tz'), first, last)}}, 9

    def hold(self, ads=None, att=(), how='relative'):
        return O.in_hands('gun', list(att), {'mag': 'mag', 'x_scope': 'mag'}, {'tag_sights'}, self.move(how), 'hands', ads)

    def test_place_muzzle_and_aim(self):
        ms, f = self.hold()
        self.assertEqual(sorted({m[4] for m in ms}), ['metal', 'skin'])            # neither the hidden part nor what BO3 keeps far away
        self.assertEqual(f['view_muzzle'], [round((30 + 25.4) / 2.54, 1), round(-3 * W.WIDE, 1), round(-1 * W.WIDE, 1)])
        self.assertEqual(f['aim'], [round(3 * W.WIDE, 1), round(1 * W.WIDE, 1)])   # the top of the gun (2 inches) to the middle of the screen
        top = min(m[0][:, 1].min() for m in ms if m[4] == 'metal')
        self.assertAlmostEqual(top, -3 * W.WIDE, 3)

    def test_the_aiming_move_gives_the_true_place(self):
        _ms, f = self.hold(self.ads((0, 0, -30), (-5, 7.62, -25)))
        self.assertEqual(f['view_muzzle'][2], round((-2.54 - 30) / 2.54 * W.WIDE, 1))
        self.assertEqual(f['aim'], [round(3 * W.WIDE, 1), round(5 / 2.54 * W.WIDE, 1)])
        _ms, f = self.hold(self.ads((0, 0, -30), (-5, 7.62, -25)), [('x_scope', 'tag_clip', [0] * 6)])
        self.assertGreater(f['aim'][1], 10)                                        # with a scope: over it, not into it
        self.assertEqual(O.at_hip(self.move(), ({'other': {}}, 1))[1], None)
        turned = self.ads((0, 0, 0), (0, 5, 5))
        turned[0]['tag_torso']['rq'] = np.array([0., 9.]), np.array([[0, 0, 0, 1], [.1, 0, 0, .995]]), 'absolute'
        self.assertEqual(self.hold(turned)[1]['aim'], self.hold()[1]['aim'])       # the script cannot turn the gun: the sight is looked for

    def test_the_magazine_sits_at_its_bone(self):
        ms, _f = self.hold(att=[('mag', 'tag_clip', [1, 0, 0, 0, 0, 0])])
        m = next(m for m in ms if m[4] == 'mag')
        self.assertAlmostEqual(float(m[0][:, 0].min()), (30 + 10) / 2.54 + 1, 3)
        ms, _f = self.hold(att=[('mag', 'tag_weapon', [1, 0, 0, 0, 0, 0])])
        m = next(m for m in ms if m[4] == 'mag')
        self.assertAlmostEqual(float(m[0][:, 0].min()), 30 / 2.54 + 1, 3)

    def test_a_spare_magazine_in_the_air_is_not_shown(self):
        def bit(y, bone, up=0.):
            return (np.float32([[0, y, up], [1, y, up], [0, y + 1, up]]), None, None, np.array([[0, 1, 2]])), {'wb': np.array([bone] * 3)}
        bones = [('tag_weapon',), ('tag_clip1',), ('tag_bullet_1',), ('tag_orb',)]

        def left(*bits, hand=()):
            return [len(x[3]) for x in O.no_spare([b[0] for b in bits], [b[1] for b in bits], bones, [b[0] for b in hand])]
        self.assertEqual(left(bit(0, 0), bit(9, 1), bit(9, 2, .5)), [1, 0, 0])      # its bullets stick out of it and go with it
        self.assertEqual(left(bit(0, 0), bit(9, 3)), [1, 1])                        # only magazines
        self.assertEqual(left(bit(0, 0), bit(9, 1), hand=[bit(7, 0)]), [1, 1])      # a hand holds it
        self.assertEqual(left(bit(0, 0), bit(2, 1), bit(5, 2)), [1, 1, 1])          # a bullet far down in a long magazine
        self.assertEqual(left(bit(9, 1), bit(0, 0)), [0, 1])

    def test_what_touches_the_eye_is_cut(self):
        self.parts['gun'][1].append(mesh((sheet(2, 1)[0] - np.float32([14, 0, 0]), *sheet(2, 1)[1:]), 0, 'behind'))
        self.assertNotIn('behind', {m[4] for m in self.hold()[0]})

    def test_text_for_the_script(self):
        x = {'view_muzzle': [24.6, -3.2, -4.4], 'aim': [3.3, -.2]}
        self.assertEqual(O.view_text('sw_e11', 'a', x), '- - - 25 3 4 y 33 -2')
        self.assertEqual(O.view_text('saber', 'm', x), '- - - 25 3 4 y 0 0')
        self.assertEqual(O.view_text('k', 'a', {}), '- - - 24 4 5 y 0 0')
        self.assertEqual(len(O.view_text('k', 'a', x).split()), 9)

    def test_simple_guns_are_not_made_simpler(self):
        self.assertEqual(O.part_keep(579, .7, 8000), 1)
        self.assertEqual(O.part_keep(100000, .7, 8000), .7)
        self.assertEqual(O.part_keep(10000, .7, 8000), .8)


# ------------------------------------------------------------------------------------------------ one gun
class OneGun(Base):
    def setUp(self):
        super().setUp()

        def material(d, side, mat, own, tex, loose=None):
            q = {k: {'path': '%s/%s_%s.png' % (tex, own, k)} for k in ('albedo', 'normal')}
            for v in q.values():
                picture(v['path'], (90, 90, 90, 255))
            return {'name': own, **q}, {k: v['path'] for k, v in q.items()}, None
        self.patch(O, 'material', material)
        self.have = {}
        for n, tris in (('wm_a', 50), ('vm_a', 55), ('vm_fine', 70), ('vm_mag', 2)):
            cast('%s/src/%s/%s_LOD0.cast' % (self.t, n, n), [('metal', tuple(x * 2.54 if i == 0 else x for i, x in enumerate(sheet(tris))))])
            self.have[n] = '%s/src/%s' % (self.t, n)
        self.row = {'key': 'a', 'weapon': 'a', 'path': self.t + '/src', 'folder': self.t + '/src', 'zone': 'folder', 'source': 'folder', 'group': 'g', 'title': 'a mod', 'shown': 'Gun A', 'shared': {},
                    'e': {'_gdf': 'bulletweapon.gdf', 'worldModel': 'wm_a', 'gunModel': 'vm_fine', 'clipSize': '30', 'maxAmmo': '90', 'fireTime': '.1', 'damage': '100'}}
        self.patch(O, 'folder_sounds', lambda *a: ({}, []))
        self.patch(O, 'hands_model', lambda pl: self.t + '/no_hands')

    def model(self, **e):
        os.makedirs(self.t + '/out', exist_ok=True)
        r = {**self.row, 'e': {**self.row['e'], **e}}
        return O.build_model(r, self.t + '/out', lambda n: {x: self.have.get(x) for x in n}, set(), None, self.log)

    def test_the_finer_first_person_model_is_used(self):
        self.assertEqual(self.model()[0]['which'], 'view')
        self.assertEqual(self.model(gunModel='vm_a')[0]['which'], 'world')         # hardly finer
        self.assertEqual(self.model(attachViewModel1='vm_mag')[0]['which'], 'view')
        self.assertEqual(self.model(attachViewModel1='vm_lost')[0]['which'], 'world')     # a part of it is missing

    def test_no_idle_move_is_said(self):
        m, notes = self.model()
        self.assertNotIn('hold', m)
        self.assertTrue(any(n.startswith('no hands (') for n in notes))

    def test_a_gun_that_fails_leaves_the_old_one(self):
        j = O.make_gun(self.row, None, self.pl, self.log)
        self.assertEqual((j['stamp'][-1], j['facts']['reload'], 'view' in j['facts']), (O.MADE, 24, False))
        self.assertTrue(os.path.isfile(self.pl.gun('a') + '/gun.cast'))
        broken = {**self.row, 'e': {**self.row['e'], 'worldModel': 'gone', 'gunModel': 'gone'}}
        with self.assertRaises(O.Bad):
            O.make_gun(broken, None, self.pl, self.log, again=True)
        self.assertEqual(O.load(self.pl.gun('a') + '/gun.json'), j)
        self.assertEqual(os.listdir(self.pl.guns), ['a'])

    def test_hands_come_with_the_gun(self):
        for n in ('a_idle', 'a_ads_up'):
            with open('%s/src/%s.cast' % (self.t, n), 'wb') as f:
                f.write(b'x')
        self.assertEqual([os.path.basename(p) for p in O.moves(self.row, self.pl)], ['a_idle.cast', 'a_ads_up.cast'])
        s = sheet(5)
        self.patch(V, 'curves', lambda p: ({}, 0))
        self.patch(O, 'in_hands', lambda *a: ([(*s, 'skin', self.have['wm_a'])], {'view_muzzle': [20, -3, -4], 'aim': [3, .5]}))
        j = O.make_gun(self.row, None, self.pl, self.log)
        self.assertEqual(j['hold']['view'], '- - - 20 3 4 y 30 5')
        self.assertNotIn('view', j['facts'])                                       # only when it is in a pack
        self.assertEqual((j['model']['poses'], j['hold']['tris']), ([''], 10))
        c = C.read_cast(self.pl.gun('a') + '/view.cast')
        self.assertEqual(c['model'], 'bw_v_a')
        names = {m['name'] for m in O.load(self.pl.gun('a') + '/materials.json')['materials']}
        self.assertTrue({m['m'] for m in c['meshes']} <= names)

    def test_the_view_line_stays_while_its_pack_is_there(self):
        O.make_gun(self.row, None, self.pl, self.log)
        p = self.pl.gun('a') + '/gun.json'
        j = O.load(p)
        j['facts']['view'] = '- - - 20 3 4 y 30 5'                                  # as build_zone writes it
        O.save(p, j)
        j = O.make_gun(self.row, None, self.pl, self.log, again=True)              # from the folder again, building: not now
        self.assertEqual((j['facts']['view'], O.load(p)['facts']['view']), ('- - - 20 3 4 y 30 5',) * 2)

    def test_why_the_move_could_not_be_read(self):
        def no(r, pl):
            raise O.Bad('GrayWolf was not found')
        self.patch(O, 'moves', no)
        self.assertIn('no hands (GrayWolf was not found)', O.make_gun(self.row, None, self.pl, self.log)['notes'])

    def test_moves_are_not_models(self):
        with open(self.t + '/src/a_idle.cast', 'wb') as f:
            f.write(b'x' * 99999)
        self.assertIn(O.folder_gun(self.t + '/src')['e']['worldModel'], self.have)

    def test_an_old_gun_is_found_in_its_file_again(self):
        O.save(self.pl.gun('mine') + '/gun.json', {'stamp': ['wpn_x', os.path.normcase(self.t + '/z.ff'), 1, 4], 'source': 'mods', 'facts': {'name': 'X'}})
        got = []
        self.patch(O, 'zones', lambda: [{'id': 'z', 'path': self.t + '/z.ff'}])
        self.patch(O, 'scan_zone', lambda z, pl, **k: got.append(k) or {})
        self.patch(O, 'stock_texts', lambda pl: {})
        self.patch(O, 'gun_rows', lambda s, t: ([{'weapon': 'other', 'key': 'o'}, {'weapon': 'wpn_x', 'key': 'new_name'}], {}))
        self.patch(O, 'make_gun', lambda r, lib, pl, log, again: r)
        self.assertEqual(O.renew('mine', self.pl, self.log), {'weapon': 'wpn_x', 'key': 'mine'})
        self.assertEqual(got, [{'whole': True}])
        self.patch(O, 'zones', lambda: [])
        with self.assertRaisesRegex(O.Bad, 'not there any more'):
            O.renew('mine', self.pl, self.log)

    def test_an_old_scan_is_good_for_the_list_only(self):
        ff = self.t + '/z.ff'
        with open(ff, 'wb') as f:
            f.write(b'1')
        s = os.stat(ff)
        z = {'id': 'z', 'path': ff}
        old = {'stamp': [os.path.normcase(ff), s.st_size, int(s.st_mtime), 3], 'weapons': {'w': {}}, 'texts': {}}
        O.save(self.pl.scan + '/z.json', old)
        self.assertEqual(O.scan_zone(z, self.pl), old)
        self.patch(O, 'graywolf', lambda *a: self.t + '/nothing')
        self.assertEqual(O.scan_zone(z, self.pl, whole=True)['stamp'][-1], O.SCAN)


# ------------------------------------------------------------------------------------------------ the packs of the 87
class Sword(Base):
    def test_a_gun_with_only_a_world_model_gets_hands(self):
        name = 'wpn_t7_zmb_zod_sword2_box_world'
        cast('%s/m/%s_LOD0.cast' % (self.t, name), [('steel', sheet(5))])
        src = types.SimpleNamespace(zones=lambda **k: {name: 'z'}, model=lambda n: self.t + '/m', move=lambda n: n)
        held = []

        def hold(hands, gun, mv, fr, mag, keep):
            held.append(gun)
            return [(*sheet(4), 'steel', self.t + '/m')], {}

        def best(side, mat, own, tex, cap):
            picture('%s/%s.png' % (tex, own), (9, 9, 9, 255))
            return {'name': own, 'albedo': {'path': '%s/%s.png' % (tex, own)}}, {}, None
        self.patch(V, 'curves', lambda p: ({}, 0))
        self.patch(V, 'hold', hold)
        self.patch(W.G, 'best_material', best)
        self.patch(C, 'linker_exe', lambda *a: '')
        self.patch(C, 'linker_profile', lambda *a: '')
        infos, _r, _w = Z.catch(lambda: W.build('wonder', self.t + '/ff', only=['zodsword'], src=src, log=self.log))
        self.assertEqual([i['name'] for i in infos], ['bw_g_zodsword', 'bw_v_zodsword'])
        self.assertEqual(held, [self.t + '/m'])


class Upgraded(Base):
    def test_the_upgraded_gun_is_in_the_hands_too(self):
        import bo3_gun_pap as U
        ff = self.t + '/ff'
        w = ff + '/_work_bw_guns_wonder'
        mats = ['bw_guns_wonder_metal', 'bw_guns_wonder_skin']
        for m in mats:
            picture('%s/textures/%s_c.png' % (w, m), (120, 60, 30, 255), 128)
        O.save(w + '/materials.json', {'materials': [{'name': m, 'albedo': {'path': 'x/%s_c.png' % m}} for m in mats]})
        cast(w + '/bw_g_raygun.cast', [(mats[0], sheet(6))])
        cast(w + '/bw_v_raygun.cast', [(mats[0], sheet(6)), (mats[1], sheet(6))])
        cast(w + '/bw_v_raygun_a.cast', [(mats[0], sheet(6))])
        with mock.patch.object(U, 'pattern', lambda: (np.ones((64, 64), np.float32), np.ones((64, 64), np.float32))):
            folder, _work, infos, rows = U.prepare('wonder', ff, None, self.log, hands={'skin'})
        self.assertEqual([i['name'] for i in infos], ['bw_g_raygun_up', 'bw_v_raygun_up'])
        self.assertIn('emissive', rows[folder + '_metal'])
        self.assertNotIn('emissive', rows[folder + '_skin'])

        def look(p):
            with Image.open(p) as im:
                return im.convert('RGB').getpixel((5, 5))
        self.assertEqual(look(rows[folder + '_skin']['albedo']['path']), (120, 60, 30))
        self.assertNotEqual(look(rows[folder + '_metal']['albedo']['path']), (120, 60, 30))


if __name__ == '__main__':
    unittest.main()
