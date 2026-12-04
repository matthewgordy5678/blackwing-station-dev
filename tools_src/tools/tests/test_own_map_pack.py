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
        w(f / 'files.json', json.dumps({'title': 'T', 'version': '1', 'way': 'go', 'folders': ['bw_own_t_00', 'blackwing_own_maps', 'bw_map_list'], 'bytes': 10, 'files': rows}))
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
        self.assertEqual(self.on(), {'other': False, 'mine': True, 'bw_own_t_00': True, 'blackwing_own_maps': True, 'bw_map_list': True})
        self.assertEqual(self.run_().returncode, 0)                               # a second time is fine
        r = self.run_('-Remove'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.on(), {'other': False, 'mine': True})
        self.assertEqual([p.name for p in (self.k / 'mods').iterdir()], ['stock_mod_zones'])

    def test_with_our_menu(self):
        m = self.k / 'mods' / 'blackwing_menu' / 'lua' / K.P.LUA; w(m, 'old menu')
        for _ in (0, 1):
            self.assertEqual(self.run_().returncode, 0)
            self.assertEqual(m.read_text(), 'new menu'); self.assertFalse((self.k / 'mods' / 'bw_map_list').exists())
        self.run_('-Remove'); self.assertEqual(m.read_text(), 'old menu')

    def test_refuses(self):
        (self.f / 'mods' / 'bw_own_t_00' / 'mod.ff').write_text('broken')
        r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn('damaged', r.stdout)
        shutil.rmtree(self.k / 'mods' / 'stock_mod_zones')
        r = self.run_(); self.assertEqual(r.returncode, 1); self.assertIn('Stock Mod Zones', r.stdout)
        self.assertEqual(self.on(), {'other': False, 'mine': True})


class MapList(unittest.TestCase):
    @unittest.skipUnless(B.lua51, 'lupa')
    def test_only_the_map_groups(self):
        t = T.read_text(str(B.SRC)); b, e = T.block_span(t)
        go = {'zm_prototype': B.recipe('zm_prototype', 'Nacht der Untoten', 'WaW', image=None)}
        m = B.Menu(K.lite(t[:b] + T.make_block(go, T.give_slots(go, {})) + t[e:]), 'BLACKWING_OWN_MAPS = { zm_prototype = true }')
        names = [r['name'] for r in m.ours()]
        self.assertTrue(any('Nacht' in str(n) for n in names), names)
        self.assertFalse([n for n in names if re.search('Outbreak|Mustafar|Hybrid|Gauntlet|Blackwing Station', str(n))], names)
        row = [r['ID'] for r in m.ours() if 'Nacht' in str(r['name'])][0]
        m.start(row); self.assertEqual(m.handoff().get('bwown'), 'zm_prototype')


if __name__ == '__main__':
    unittest.main()
