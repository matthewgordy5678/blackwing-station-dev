"""Tests of the Kronos merge engine on a small fake game folder. Never touches the real one.   py -3.12 -B test_kronos_merge_core.py"""
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kronos_merge_core as K  # noqa: E402


def put(root, files):
    for n, d in files.items():
        p = os.path.join(root, n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(d if isinstance(d, bytes) else d.encode())


def js(**k):
    return json.dumps(dict({'name': 'N', 'author': 'A', 'version': '1'}, **k))


class Base(unittest.TestCase):
    def setUp(self):
        base = os.environ.get('BW_TEST_TMP') or None
        self.t = tempfile.mkdtemp(prefix='kmerge_', dir=base)
        self.busy = ''
        self.root = os.path.join(self.t, 'BO7')
        self.mods = os.path.join(self.root, 'cod25', 'kronos', 'mods')
        put(self.mods, {'old_mod/mod.json': js(name='Old', version='1.0'), 'old_mod/scripts/zm_old.gsc': 'a', 'old_mod/scripts/compiled/zm_old.gscc': 'C',
                        'old_mod/scripts/zm_gone.gsc': 'x', 'off_mod/mod.json': js(name='Off'), 'off_mod/lua/off.lua': 'l',
                        'stock_mod_zones/mod.json': js(name='SMZ')})
        self.json = os.path.join(self.root, 'cod25', 'kronos', 'mods.json')
        with open(self.json, 'wb') as f:
            f.write(b'{\r\n    "enabled": {\r\n        "old_mod": true,\r\n        "off_mod": false\r\n    }\r\n}\r\n')
        self.first = open(self.json, 'rb').read()
        self.g = K.Game(self.root, os.path.join(self.t, 'keep'), lambda: self.busy)
        g = mock.patch('bw_zone_gate.check', self.gate, create=True) if 'bw_zone_gate' in sys.modules else None
        if g is None:
            import types
            z = types.ModuleType('bw_zone_gate')
            z.check = self.gate
            g = mock.patch.dict(sys.modules, {'bw_zone_gate': z})
        g.start()
        self.addCleanup(g.stop)

    @staticmethod
    def gate(ff, folder):
        inner = open(ff, 'rb').read().decode().split('|')[0]
        return {'ok': inner == 'kmod_' + folder, 'zone': 'kmod_' + folder, 'internal': inner, 'failed': []}

    def tree(self):
        return {n: open(os.path.join(self.mods, n), 'rb').read() for n in K.files_of(self.mods)}

    def zip(self, files, name='sent.zip'):
        p = os.path.join(self.t, name)
        with zipfile.ZipFile(p, 'w') as z:
            for n, d in files.items():
                z.writestr(n, d)
        return p

    def check(self, src):
        return K.check(src, self.g, os.path.join(self.t, 'inbox'))

    def one(self, files, name='sent.zip'):
        r = self.check(self.zip(files, name))
        self.assertEqual(len(r['mods']), 1, r)
        return r['mods'][0]

    def add(self, mods, **k):
        return K.add(mods, self.g, 'sent.zip', lambda *_: None, **k)

    def undo(self, rid=None):
        return K.undo(self.g, rid, lambda *_: None)


class Adding(Base):
    def test_new_mod_goes_in_on_and_comes_out_again(self):
        before = self.tree()
        m = self.one({'pack/new_mod/mod.json': js(name='New'), 'pack/new_mod/scripts/zm_new.gsc': 'main(){}', 'pack/new_mod/scripts/compiled/zm_new.gscc': 'stale'})
        self.assertEqual((m['verdict'], m['folder']), ('ok', 'new_mod'), m)
        self.add([m])
        self.assertTrue(self.g.switches()['new_mod'])
        self.assertTrue(os.path.isfile(self.mods + '/new_mod/scripts/zm_new.gsc'))
        self.assertFalse(os.path.exists(self.mods + '/new_mod/scripts/compiled/zm_new.gscc'), 'the sent compiled copy is not used')
        self.assertNotIn(b'\n', open(self.json, 'rb').read().replace(b'\r\n', b''), 'CRLF kept')
        self.undo()
        self.assertEqual(self.tree(), before)
        self.assertEqual(open(self.json, 'rb').read(), self.first)
        with self.assertRaises(K.Stop):
            self.undo()

    def test_update_replaces_and_undo_brings_everything_back(self):
        before = self.tree()
        m = self.one({'old_mod/mod.json': js(name='Old', version='2.0'), 'old_mod/scripts/zm_old.gsc': 'b'})
        self.assertEqual(m['verdict'], 'ask')
        self.assertEqual(m['change'], {'changed': ['mod.json', 'scripts/zm_old.gsc'], 'gone': ['scripts/zm_gone.gsc'], 'new': []})
        r = self.add([m])
        self.assertEqual(open(self.mods + '/old_mod/scripts/zm_old.gsc').read(), 'b')
        self.assertFalse(os.path.exists(self.mods + '/old_mod/scripts/zm_gone.gsc'))
        self.assertFalse(os.path.exists(self.mods + '/old_mod/scripts/compiled/zm_old.gscc'), 'an old compiled copy would hide the new script')
        kept = os.path.join(self.g.keep, r['id'], 'before', 'old_mod')
        self.assertEqual(open(kept + '/scripts/compiled/zm_old.gscc').read(), 'C')
        self.undo()
        want = {k: v for k, v in before.items() if not k.endswith('.gscc')}
        self.assertEqual(self.tree(), want)
        self.assertEqual(open(self.json, 'rb').read(), self.first)

    def test_same_one_again(self):
        m = self.one({'old_mod/mod.json': js(name='Old', version='1.0'), 'old_mod/scripts/zm_old.gsc': 'a', 'old_mod/scripts/zm_gone.gsc': 'x'})
        self.assertEqual(m['verdict'], 'have')
        with self.assertRaises(K.Stop):
            self.add([m])

    def test_older_version_warns(self):
        m = self.one({'old_mod/mod.json': js(name='Old', version='0.9'), 'old_mod/scripts/zm_old.gsc': 'b'})
        self.assertIn('NEWER', ' '.join(m['ask']))

    def test_hard_linked_zone_stays_linked(self):
        put(self.mods, {'guns/mod.json': js(), 'guns/mod.ff': 'kmod_guns|old old old'})
        link = os.path.join(self.root, 'cod25', 'kmod_guns.ff')
        os.link(self.mods + '/guns/mod.ff', link)
        m = self.one({'guns/mod.json': js(version='2'), 'guns/mod.ff': 'kmod_guns|new'})
        self.add([m])
        self.assertTrue(os.path.samefile(link, self.mods + '/guns/mod.ff'))
        self.assertEqual(open(link).read(), 'kmod_guns|new')
        self.undo()
        self.assertTrue(os.path.samefile(link, self.mods + '/guns/mod.ff'))
        self.assertEqual(open(link).read(), 'kmod_guns|old old old')

    def test_running_game_writes_nothing(self):
        m = self.one({'new_mod/mod.json': js(), 'new_mod/lua/a.lua': '1'})
        before = self.tree()
        self.busy = 'BO7'
        for f in (lambda: self.add([m]), self.undo, lambda: self.g.switch({'old_mod': False})):
            with self.assertRaises(K.Stop) as e:
                f()
            self.assertIn('Close BO7', str(e.exception))
        self.assertEqual((self.tree(), open(self.json, 'rb').read()), (before, self.first))

    def test_a_failure_half_way_puts_everything_back(self):
        before = self.tree()
        a = self.check(self.zip({'p/new_mod/mod.json': js(), 'p/new_mod/lua/a.lua': '1', 'p/old_mod/mod.json': js(version='3'), 'p/old_mod/lua/b.lua': '2'}))['mods']
        real, n = K._copy, []

        def bad(x, y):
            if y.endswith('.bw_new'):
                n.append(y)
                if len(n) == 4:
                    raise OSError('disk went away')
            real(x, y)
        with mock.patch.object(K, '_copy', bad), self.assertRaises(K.Stop) as e:
            self.add(a)
        self.assertIn('back as it was', str(e.exception))
        self.assertEqual(self.tree(), {k: v for k, v in before.items() if not k.endswith('.gscc')})
        self.assertEqual(open(self.json, 'rb').read(), self.first)
        self.assertEqual(K.receipts(self.g)[0]['state'], 'put back')

    def test_other_tools_receipts_are_left_alone(self):
        r = self.add([self.one({'x/mod.json': js(), 'x/lua/a.lua': '1'})], by='weapon tool')
        self.assertEqual(K.receipts(self.g, False), [])
        with self.assertRaises(K.Stop):
            self.undo()
        self.undo(r['id'])

    def test_tidy_only_takes_its_own_folder(self):
        put(self.t, {'keep/a.txt': '1'})
        K.tidy(os.path.join(self.t, 'keep'))
        K.tidy('')
        self.assertTrue(os.path.isfile(os.path.join(self.t, 'keep/a.txt')))
        r = K.check(self.zip({'x/mod.json': js(), 'x/lua/a.lua': '1'}), self.g, os.path.join(self.t, 'bw_merge_inbox'))
        K.tidy(r['folder'])
        self.assertFalse(os.path.exists(r['folder']))

    def test_undo_order(self):
        a = self.add([self.one({'new_mod/mod.json': js(version='1'), 'new_mod/lua/a.lua': '1'})])
        b = self.add([self.one({'new_mod/mod.json': js(version='2'), 'new_mod/lua/a.lua': '2'})])
        with self.assertRaises(K.Stop):
            self.undo(a['id'])
        self.undo(b['id'])
        self.assertEqual(open(self.mods + '/new_mod/lua/a.lua').read(), '1')
        self.undo(a['id'])
        self.assertFalse(os.path.exists(self.mods + '/new_mod'))

    def test_a_needed_mod_gets_switched_on_and_off_again(self):
        m = self.one({'new_mod/mod.json': js(requires=['off_mod', 'stock_mod_zones']), 'new_mod/lua/a.lua': '1'})
        self.assertEqual((m['verdict'], m['turn_on']), ('ok', ['off_mod']))
        self.add([m])
        self.assertTrue(self.g.switches()['off_mod'])
        self.undo()
        self.assertEqual(open(self.json, 'rb').read(), self.first)


class Refusing(Base):
    def test_loader_and_programs(self):
        m = self.one({'stock_mod_zones/mod.json': js(), 'stock_mod_zones/lua/x.lua': '1'})
        self.assertEqual(m['verdict'], 'no')
        m = self.one({'bad/mod.json': js(), 'bad/lua/x.lua': '1', 'bad/helper.dll': 'MZ'})
        self.assertEqual(m['verdict'], 'no')
        r = self.check(self.zip({'good/mod.json': js(), 'good/lua/x.lua': '1', 'd3dcompiler_47.dll': 'MZ', 'install.ps1': 'x'}))
        self.assertEqual(r['mods'][0]['verdict'], 'ok')
        self.assertIn('d3dcompiler_47.dll', ' '.join(r['notes']))
        self.add(r['mods'])
        self.assertFalse(any(n.endswith(('.dll', '.ps1')) for n in self.tree()))

    def test_paths_that_leave_the_folder(self):
        for n in ('../evil.lua', '/abs.lua', 'C:/x.lua', 'a/../../b.lua', 'm/con.lua', 'm/x.lua:ads', 'm\\..\\..\\q.lua'):
            with self.assertRaises(K.Stop, msg=n):
                self.check(self.zip({n: '1'}))
            self.assertTrue(K.bad_member(n), n)
        self.assertIsNone(K.bad_member('mods/a b/c.d.lua'))
        self.assertFalse(os.path.exists(os.path.join(self.t, 'evil.lua')))

    def test_zip_link(self):
        p = os.path.join(self.t, 'l.zip')
        with zipfile.ZipFile(p, 'w') as z:
            i = zipfile.ZipInfo('m/link')
            i.external_attr = 0o120777 << 16
            z.writestr(i, '/etc')
        with self.assertRaises(K.Stop):
            self.check(p)

    def test_damaged_and_wrong_files(self):
        p = self.zip({'m/mod.json': js(), 'm/lua/a.lua': 'hello hello'})
        b = bytearray(open(p, 'rb').read())
        i = b.find(b'hello')
        b[i] ^= 1
        open(p, 'wb').write(b)
        with self.assertRaises(K.Stop) as e:
            self.check(p)
        self.assertIn('damaged', str(e.exception))
        q = os.path.join(self.t, 'pic.jpg')
        open(q, 'wb').write(b'x')
        with self.assertRaises(K.Stop):
            self.check(q)

    def test_pack_that_does_not_read_right_asks_first(self):
        files = {'pack_a/mod.json': js(zone_maps=['zm_sat_firefly']), 'pack_a/mod.ff': 'kmod_pack_a|x', 'pack_a/bw_models.json': json.dumps({'models': [{'verts': 5}]})}
        import bw_pack_check
        with mock.patch.object(bw_pack_check, 'words', lambda p: 'It stops in the middle.'):
            m = self.one(files)
        self.assertEqual((m['verdict'], m['no']), ('ask', []))
        self.assertIn('It stops in the middle.', m['ask'])
        self.assertNotIn('It stops in the middle.', self.one(files, 'b.zip')['ask'])

    def test_zone_made_for_another_name(self):
        m = self.one({'guns2/mod.json': js(), 'guns2/mod.ff': 'kmod_guns|x'})
        self.assertEqual(m['verdict'], 'no')
        self.assertIn('another folder name (guns)', ' '.join(m['no']))

    def test_only_text_and_missing_need(self):
        self.assertEqual(self.one({'d/mod.json': js(), 'd/README.md': 'x'})['verdict'], 'no')
        self.assertEqual(self.one({'d/mod.json': js(requires=['not_here']), 'd/lua/a.lua': 'x'})['verdict'], 'ask')
        self.assertEqual(self.one({'d/mod.json': '{', 'd/lua/a.lua': 'x'})['verdict'], 'no')

    def test_script_limit(self):
        m = self.one({'d/mod.json': js(), **{'d/scripts/s%d.gsc' % i: 'x' for i in range(63)}})
        self.assertEqual(m['verdict'], 'no')
        self.assertIn('Kronos takes 64', ' '.join(m['no']))
        m = self.one({'d/mod.json': js(), **{'d/scripts/s%d.gsc' % i: 'x' for i in range(62)}})
        self.assertEqual(m['verdict'], 'ok')

    def test_point_limit(self):
        put(self.mods, {'heavy/mod.json': js(zone_maps=['zm_a']), 'heavy/mod.ff': 'kmod_heavy', 'heavy/bw_models.json': '{"models":[{"verts":8000000}]}'})
        f = {'d/mod.json': js(zone_maps=['zm_a']), 'd/mod.ff': 'kmod_d', 'd/bw_models.json': '{"models":[{"verts":200000}]}'}
        self.assertEqual(self.one(f)['verdict'], 'no')
        self.assertEqual(self.one({**f, 'd/mod.json': js(zone_maps=['zm_b'])})['verdict'], 'ok')


class Looking(Base):
    def test_conflicts(self):
        m = self.one({'d/mod.json': js(), 'd/scripts/zm_old.gsc': 'x'})
        self.assertEqual(m['verdict'], 'ask')
        self.assertIn('same name (zm_old)', ' '.join(m['ask']))
        self.assertEqual(self.one({'d/mod.json': js(), 'd/lua/off.lua': 'x'})['verdict'], 'ok', 'a mod that is off is no conflict')
        r = self.check(self.zip({'a/mod.json': js(), 'a/scripts/zz.gsc': 'x', 'b/mod.json': js(), 'b/scripts/zz.gsc': 'x'}))
        self.assertEqual(sorted(m['verdict'] for m in r['mods']), ['ask', 'ok'])

    def test_compiled_only_asks(self):
        self.assertEqual(self.one({'d/mod.json': js(), 'd/scripts/compiled/q.gscc': 'x'})['verdict'], 'ask')

    def test_mod_at_the_top_of_the_zip_takes_the_zips_name(self):
        self.assertEqual(self.one({'mod.json': js(), 'lua/a.lua': 'x'}, 'My Mod v2.zip')['folder'], 'My_Mod_v2')

    def test_folder_and_other_things(self):
        put(self.t, {'sent/x/mod.json': js(), 'sent/x/lua/a.lua': '1', 'sent/gun.fbx': 'm', 'sent/s.wav': 'w'})
        r = self.check(os.path.join(self.t, 'sent'))
        self.assertEqual([m['verdict'] for m in r['mods']], ['ok'])
        self.assertEqual({k for k, _n, _t in r['elsewhere']}, {'model', 'sound'})
        self.assertTrue(os.path.isfile(os.path.join(self.t, 'sent/x/lua/a.lua')), 'what was sent stays')

    def test_tar_archive(self):
        import tarfile
        put(self.t, {'src/d/mod.json': js(), 'src/d/lua/a.lua': '1'})
        p = os.path.join(self.t, 's.tar')
        with tarfile.open(p, 'w') as t:
            t.add(os.path.join(self.t, 'src', 'd'), 'd')
        self.assertEqual(self.check(p)['mods'][0]['verdict'], 'ok')
        with tarfile.open(p, 'w') as t:
            i = tarfile.TarInfo('d/l')
            i.type, i.linkname = tarfile.SYMTYPE, 'C:/Windows'
            t.addfile(i)
        with self.assertRaises(K.Stop):
            self.check(p)

    def test_bad_switch_file_stops(self):
        open(self.json, 'wb').write(b'{oops')
        with self.assertRaises(K.Stop):
            self.g.switches()
        with self.assertRaises(K.Stop):
            self.g.switch({'a': True})
        self.assertEqual(open(self.json, 'rb').read(), b'{oops')


class Numbers(unittest.TestCase):
    """undo goes by the order of the receipt numbers, so they must rise even inside one second"""

    def test_numbers_rise_inside_one_second(self):
        keep = tempfile.mkdtemp(prefix='merge_ids_', dir=os.environ.get('BW_TEST_TMP') or None)
        made = []
        for _i in range(300):
            made.append(K.new_id(keep))
            os.makedirs(os.path.join(keep, made[-1]))
        self.assertEqual(made, sorted(made))
        self.assertEqual(len(set(made)), 300)
        self.assertTrue(all(K._ID.match(x) for x in made))

    def test_number_after_a_clock_set_back(self):
        keep = tempfile.mkdtemp(prefix='merge_ids_', dir=os.environ.get('BW_TEST_TMP') or None)
        os.makedirs(os.path.join(keep, '29991231_235959_0abc'))
        os.makedirs(os.path.join(keep, 'mods.json.29991231_235959_ffff'))      # not a receipt folder
        self.assertEqual(K.new_id(keep), '29991231_235959_0abd')
        self.assertTrue(K._ID.match(K.new_id(os.path.join(keep, 'not_there_yet'))))


if __name__ == '__main__':
    t = time.time()
    unittest.main(verbosity=1)
