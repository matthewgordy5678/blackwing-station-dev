"""own_map_pack.py: the friend's INSTALL / REMOVE on a made-up game folder, and the map list alone on the mock of BO7's menu. Offline, proves nothing about BO7."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
TOOLS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOLS), str(TOOLS / 'tests')]
import own_map_pack as K
import own_map_rows as T
import test_own_map_rows as B


def w(p, t='x'):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(t, encoding='utf-8')


@unittest.skipUnless(os.name == 'nt', 'Windows only')
class Install(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.d, True)
        f = self.d / 'pack' / 'files'
        for n in ('bw_own_t_00/mod.ff', 'bw_own_t_00/mod.json', 'blackwing_own_maps/mod.json', 'bw_map_list/lua/' + K.P.LUA):
            w(f / 'mods' / n)
        w(f / 'for_blackwing_menu' / K.P.LUA, 'new menu')
        rows = [{'path': str(p.relative_to(f)), 'sha256': K.sha(p).upper()} for p in f.rglob('*') if p.is_file()]
        w(f / 'files.json', json.dumps({'title': 'T', 'version': '1', 'way': 'go', 'note': 'installed.json', 'audio': [], 'folders': ['bw_own_t_00', 'blackwing_own_maps', 'bw_map_list'], 'bytes': 10, 'files': rows}))
        w(f / 'install.ps1', re.sub(r'(?m)^if \(Get-Process.*$', '', K.INSTALL))   # BO7 may run on the PC that tests
        self.f, self.k = f, self.d / 'game' / 'cod25' / 'kronos'
        w(self.k / 'mods' / 'stock_mod_zones' / 'mod.json'); w(self.d / 'game' / 'cod25' / 'd3dcompiler_47.dll')
        w(self.k / 'mods.json', json.dumps({'enabled': {'other': False, 'mine': True}}))

    def run_(self, *a):
        return subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.f / 'install.ps1'), '-Game', str(self.d / 'game'), *a], capture_output=True, text=True)

    def on(self):
        return json.loads((self.k / 'mods.json').read_text(encoding='utf-8'))['enabled']

    def test_without_our_menu(self):
        r = self.run_(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on(), {'other': False, 'mine': True, 'bw_own_t_00': True, 'blackwing_own_maps': True, 'bw_map_list': True, 'stock_mod_zones': True})
        self.assertEqual(self.run_().returncode, 0)                               # a second time is fine
        r = self.run_('-Remove'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on(), {'other': False, 'mine': True, 'stock_mod_zones': True})
        self.assertEqual([p.name for p in (self.k / 'mods').iterdir()], ['stock_mod_zones'])

    def test_with_our_menu(self):
        m = self.k / 'mods' / 'blackwing_menu' / 'lua' / K.P.LUA; w(m, 'old menu')
        for _ in (0, 1):
            self.assertEqual(self.run_().returncode, 0)
            self.assertEqual(m.read_text(), 'new menu'); self.assertFalse((self.k / 'mods' / 'bw_map_list').exists())
        self.run_('-Remove'); self.assertEqual(m.read_text(), 'old menu')

    def test_other_mods_off_and_back(self):
        c = self.d / 'game' / 'cod25'
        for n in ('mine', 'other', 'third'):
            w(self.k / 'mods' / n / 'mod.json')
        w(c / 'pdh.dll', 'ztron loader'); w(c / 'ztron_share.dll', 'ztron')
        for _ in (0, 1):                                                          # a second INSTALL keeps the first note
            r = self.run_('-OthersOff'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual({k: self.on()[k] for k in ('mine', 'other', 'third', 'blackwing_own_maps')}, {'mine': False, 'other': False, 'third': False, 'blackwing_own_maps': True})
            self.assertFalse((c / 'pdh.dll').exists() or (c / 'ztron_share.dll').exists())
        r = self.run_('-Remove'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on(), {'other': False, 'mine': True, 'stock_mod_zones': True})
        self.assertEqual(((c / 'pdh.dll').read_text(), (c / 'ztron_share.dll').read_text()), ('ztron loader', 'ztron'))

    def test_refuses(self):
        smz = self.k / 'mods' / 'stock_mod_zones'; smz.rename(self.d / 'away')
        r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn('stock mod zones', r.stdout.lower())
        (self.d / 'away').rename(smz)
        (self.f / 'mods' / 'bw_own_t_00' / 'mod.ff').write_text('broken')
        r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn('damaged', r.stdout)
        self.assertEqual(self.on(), {'other': False, 'mine': True})

    def test_left_files_beside_the_exe_go(self):
        g = self.d / 'game' / 'cod25'                                            # 12-04 live: without the loader's list these kept friends in Ashes
        mine = ['kmod_bw_own_t_00.ff', 'ww_kmod_bw_own_t_00.ff', 'eng_kmod_bw_own_t_00.ff']; others = ['kmod_bw_own_other_00.ff', 'kmod_somebody.ff', 'zm_stock.ff']
        for again in ((), ('-Remove',)):
            for n in mine + others:
                w(g / n)
            self.assertEqual(self.run_(*again).returncode, 0)
            self.assertEqual([n for n in mine if (g / n).exists()], [])
            self.assertEqual([n for n in others if not (g / n).exists()], [])

    def test_inner_folders_are_fine_too(self):
        for q in ('cod25', 'cod25/kronos', 'cod25/kronos/mods'):                 # 12-04: a friend pasted the cod25 folder
            r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(self.f / 'install.ps1'), '-Game', str(self.d / 'game' / q)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue((self.k / 'mods' / 'bw_own_t_00' / 'mod.ff').is_file())

    def test_brings_the_loader(self):
        dll = self.d / 'game' / 'cod25' / 'd3dcompiler_47.dll'; dll.write_text('of Windows'); shutil.rmtree(self.k / 'mods' / 'stock_mod_zones')
        by = self.f / 'stock_mod_zones_by_its_maker'; w(by / 'd3dcompiler_47.dll', 'loader'); w(by / 'stock_mod_zones' / 'mod.json')
        for _ in (0, 1):
            r = self.run_(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(dll.read_text(), 'loader')
        self.run_('-Remove'); self.assertEqual(dll.read_text(), 'of Windows'); self.assertFalse((self.k / 'mods' / 'stock_mod_zones').exists())
        self.assertEqual(self.on(), {'other': False, 'mine': True})


    def test_a_sound_folder_of_the_same_name_steps_aside(self):
        g = self.d / 'guns' / 'files'                                             # 12-04 live: the class page's bw_guns sounds stopped the Kino INSTALL
        w(g / 'mods' / 'bw_guns_smgs' / 'mod.ff'); w(g / 'audio' / 'bw_guns' / 'a.ogg', 'ours')
        rows = [{'path': str(p.relative_to(g)), 'sha256': K.sha(p).upper()} for p in g.rglob('*') if p.is_file()]
        w(g / 'files.json', json.dumps({'title': 'G', 'version': '1', 'way': 'go', 'note': 'installed_guns.json', 'audio': ['bw_guns'], 'folders': ['bw_guns_smgs'], 'bytes': 10, 'files': rows}))
        shutil.copyfile(self.f / 'install.ps1', g / 'install.ps1'); self.f = g
        had = self.k / 'Assets' / 'Audio' / 'bw_guns' / 'b.ogg'; w(had, 'before')
        for _ in (0, 1):
            r = self.run_(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual((self.k / 'Assets' / 'Audio' / 'bw_guns' / 'a.ogg').read_text(), 'ours'); self.assertFalse(had.exists())
        r = self.run_('-Remove'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(had.read_text(), 'before'); self.assertFalse((self.k / 'Assets' / 'Audio' / 'bw_guns' / 'a.ogg').exists())

    def test_guns_beside_a_map(self):
        g = self.d / 'guns' / 'files'                                             # a second package: guns with sounds, loader brought by the map
        w(g / 'mods' / 'bw_guns_smgs' / 'mod.ff'); w(g / 'audio' / 'bw_guns' / 'a.ogg')
        rows = [{'path': str(p.relative_to(g)), 'sha256': K.sha(p).upper()} for p in g.rglob('*') if p.is_file()]
        w(g / 'files.json', json.dumps({'title': 'G', 'version': '1', 'way': 'go', 'note': 'installed_guns.json', 'audio': ['bw_guns'], 'folders': ['bw_guns_smgs'], 'bytes': 10, 'files': rows}))
        shutil.copyfile(self.f / 'install.ps1', g / 'install.ps1')
        dll = self.d / 'game' / 'cod25' / 'd3dcompiler_47.dll'; dll.unlink(); shutil.rmtree(self.k / 'mods' / 'stock_mod_zones')
        by = self.f / 'stock_mod_zones_by_its_maker'; w(by / 'd3dcompiler_47.dll', 'loader'); w(by / 'stock_mod_zones' / 'mod.json')
        self.assertEqual(self.run_().returncode, 0)
        mapf, self.f = self.f, g
        for _ in (0, 1):
            r = self.run_(); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.k / 'Assets' / 'Audio' / 'bw_guns' / 'a.ogg').is_file())
        self.f = mapf; r = self.run_('-Remove'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on(), {'other': False, 'mine': True, 'bw_guns_smgs': True, 'stock_mod_zones': True}); self.assertTrue(dll.exists())
        self.f = g; r = self.run_('-Remove'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on(), {'other': False, 'mine': True}); self.assertFalse(dll.exists()); self.assertFalse((self.k / 'Assets' / 'Audio' / 'bw_guns').exists())


class MapList(unittest.TestCase):
    @unittest.skipUnless(B.lua51, 'lupa')
    def test_only_the_map_groups(self):
        t = T.read_text(str(B.SRC)); b, e = T.block_span(t)
        go = {'zm_prototype': B.recipe('zm_prototype', 'Nacht der Untoten', 'WaW', image=None, desc='d')}
        m = B.Menu(K.lite(t[:b] + T.make_block(go, T.give_slots(go, {})) + t[e:]), 'BLACKWING_OWN_MAPS = { zm_prototype = true }')
        names = [r['name'] for r in m.ours()]
        self.assertTrue(any('Nacht' in str(n) for n in names), names)
        self.assertFalse([n for n in names if re.search('Outbreak|Mustafar|Hybrid|Gauntlet|Blackwing Station', str(n))], names)
        row = [r['ID'] for r in m.ours() if 'Nacht' in str(r['name'])][0]
        m.start(row); self.assertEqual(m.handoff().get('bwown'), 'zm_prototype')


if __name__ == '__main__':
    unittest.main()
