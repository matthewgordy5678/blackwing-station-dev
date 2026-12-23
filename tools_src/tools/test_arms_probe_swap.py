"""in -> out on COPIES of the live probe + mods.json (temp folder); the real game and project files are only read."""
import importlib.util
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location('aps', os.path.join(HERE, 'arms_probe_swap.py'))
A = importlib.util.module_from_spec(sp)
sp.loader.exec_module(A)
REAL_PROJ, REAL_COD = A.PROJ, A.COD
PROBE = '/kronos/mods/zz_blackwing_anim_probe/scripts/'


def tree(d):
    return {os.path.relpath(os.path.join(a, f), d): A.sha(os.path.join(a, f)) for a, _, fs in os.walk(d) for f in fs}


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix='aps_').replace('\\', '/')
        A.PROJ, A.COD, A.BACKUP = d + '/proj', d + '/cod25', d + '/bk'
        for n in ('arms_probe_h13', 'hero_probe_403'):
            shutil.copytree(REAL_PROJ + '/staged/' + n, A.PROJ + '/staged/' + n)
        os.makedirs(A.COD + PROBE + 'compiled')
        for rel in ('/kronos/mods.json', PROBE + 'zm_blackwing_anim_probe.gsc', PROBE + 'compiled/zm_blackwing_anim_probe.gscc'):
            shutil.copy2(REAL_COD + rel, A.COD + rel)
        A.game_running = lambda: False

    def test_in_then_out_leaves_the_game_folder_as_it_was(self):
        before = tree(A.COD)
        A.swap_in()
        p = A.paths()
        self.assertTrue(A.enabled(A.read(p['mods_json']))[A.KEY])
        self.assertTrue(A.sha(p['probe'] + 'compiled/zm_blackwing_anim_probe.gscc').startswith('1ed77635'))
        self.assertTrue(os.path.isfile(p['zone'] + '/mod.ff'))
        self.assertTrue(os.path.isfile(p['tester']))
        with self.assertRaises(A.Stop):
            A.swap_in()
        shutil.copy2(p['zone'] + '/mod.ff', p['kmod'])                    # what the loader leaves beside the exe
        A.swap_out()
        self.assertEqual(tree(A.COD), before)
        self.assertFalse(os.path.exists(p['tester']))

    def test_refuses_with_the_game_running(self):
        A.game_running = lambda: True
        before = tree(A.COD)
        with self.assertRaises(A.Stop):
            A.swap_in()
        self.assertEqual(tree(A.COD), before)

    def test_refuses_an_unexpected_installed_probe(self):
        with open(A.paths()['probe'] + 'zm_blackwing_anim_probe.gsc', 'ab') as f:
            f.write(b'x')
        before = tree(A.COD)
        with self.assertRaises(A.Stop):
            A.swap_in()
        self.assertEqual(tree(A.COD), before)

    def test_other_mods_json_change_is_kept(self):
        A.swap_in()
        p = A.paths()
        b = A.read(p['mods_json'])
        head, sep, rest = b.partition(b'"enabled": {')                # any list of mods will do, not one certain old mod
        self.assertTrue(sep)
        changed = head + sep + b'\n"bw_other_mod":  true,' + rest
        A.write(p['mods_json'], changed)
        self.assertIn('by hand', A.swap_out())
        self.assertEqual(A.read(p['mods_json']), changed)


if __name__ == '__main__':
    unittest.main()
