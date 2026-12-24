"""The five cures of 12-22 (Station review): door search, gum machine, own box, safe writes, picture sizes. Offline."""
import os, re, sys, tempfile, unittest
T = os.environ.get('BW_T') or os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, T)
import numpy as np
from PIL import Image
import bo3_own_map as B
import bo3_own_map_things as TH
import bo3_map_room_to_ff as R
from map_port import install as I

START = {'targetname': 'initial_spawn_points', 'origin': '0 0 0', 'classname': 'script_struct'}


def props(*ents):
    return B.read('zm_x', [START, *ents])['props']


class Recipe(unittest.TestCase):
    use = {'targetname': 'bgb_machine_use', 'classname': 'script_struct', 'origin': '-448 488 16', 'angles': '0 90 0'}
    box = {'targetname': 'treasure_chest_use', 'classname': 'script_struct', 'origin': '0 -484 0', 'script_noteworthy': 'start_chest'}

    def test_gum_from_what_is_drawn(self):
        q, = props(self.use, {'classname': 'zbarrier_zmcore_bgb_machine', 'origin': '-448 488 0'})
        self.assertEqual((q['pos'], q['yaw']), ([-448, 488, 0], 0))

    def test_gum_alone_or_far(self):
        for more in ([], [{'classname': 'zbarrier_zmcore_bgb_machine', 'origin': '900 488 0'}]):
            q, = props(self.use, *more)
            self.assertEqual((q['pos'], q['yaw']), ([-448, 488, 16], 90))

    def test_box(self):
        for m, want in (('custom_crate_sw', 'custom_crate_sw'), ('p6_anim_zm_magic_box_fake', None), (None, None)):
            z = {'classname': 'zbarrier_zmcore_MagicBox', 'origin': '0 -484 0', **({'zbarrierboardmodel1': m} if m else {})}
            q, = props(self.box, z)
            self.assertEqual(q.get('model'), want)

    def test_mesh_not_there(self):
        class M:
            j = {'meshes': [{'name': 'a/other', 'primitives': []}]}
        self.assertEqual(TH.mesh(M, 'custom_crate_sw'), [])


class Sizes(unittest.TestCase):
    def test_same_size(self):
        with tempfile.TemporaryDirectory() as d:
            ps = [os.path.join(d, '%d.png' % i) for i in range(4)]
            for p, s in zip(ps, ((8, 8), (512, 256), (512, 512), (8, 8))):
                Image.new('RGBA', s, (9, 90, 200, 255)).save(p)
            R.same_size(ps)
            for p in ps:
                with Image.open(p) as im:
                    self.assertEqual((im.size, im.getpixel((3, 3))), ((512, 512), (9, 90, 200, 255)))

    def test_material(self):
        """a tiny one-colour picture with a big pattern in the normal: the whole way through material()"""
        with tempfile.TemporaryDirectory() as d:
            c, n = os.path.join(d, 'c.png'), os.path.join(d, 'n.png')
            Image.new('RGBA', (8, 8), (200, 100, 50, 255)).save(c)
            a = np.random.default_rng(1).integers(0, 255, (256, 256, 4), 'u1'); a[..., 3] = 255
            Image.fromarray(a).save(n)

            class MP:
                mats = {'m': {'albedo': {'path': c}, 'normal': {'path': n}}}
                def img(self, p):
                    return p if os.path.isfile(p) else None
            row, _ref, _note = R.material(MP(), {'name': 'm'}, 'own', d, 512)
            size = set()
            for k in ('albedo', 'normal', 'roughness', 'occlusion'):
                with Image.open(row[k]['path']) as im:
                    size.add(im.size)
            self.assertEqual(size, {(256, 256)})


class Put(unittest.TestCase):
    def test_all_ways(self):
        with tempfile.TemporaryDirectory() as d:
            j = lambda *a: os.path.join(d, *a)
            rd = lambda p: open(p, 'rb').read()
            open(j('s'), 'wb').write(b'new')
            I._put(j('s'), j('a', 'x.gsc'))                                    # not there yet
            self.assertEqual(rd(j('a', 'x.gsc')), b'new')
            for name, second, same in (('t.gsc', False, False), ('mod.ff', False, True), ('mod2.ff', True, True), ('l.lua', True, True)):
                open(j(name), 'wb').write(b'older and longer')
                if second:
                    os.link(j(name), j('2_' + name))
                i = os.stat(j(name)).st_ino
                I._put(j('s'), j(name))
                self.assertEqual(rd(j(name)), b'new')
                self.assertEqual(os.stat(j(name)).st_ino == i, same, name)
                if second:
                    self.assertEqual(rd(j('2_' + name)), b'new')
            self.assertFalse([f for f in os.listdir(d) if f.endswith('.bw_new')])

    def test_broken_write_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            s, t = os.path.join(d, 's'), os.path.join(d, 't.lua')
            open(s, 'wb').write(b'new'); open(t, 'wb').write(b'old')
            real = I.V.copy_checked
            def half(a, b):
                open(b, 'wb').write(b'n')
                raise OSError('power')
            I.V.copy_checked = half
            try:
                self.assertRaises(OSError, I._put, s, t)
            finally:
                I.V.copy_checked = real
            self.assertEqual((open(t, 'rb').read(), sorted(os.listdir(d))), (b'old', ['s', 't.lua']))


class Search(unittest.TestCase):
    """the search of the engine, read out of the script and played with the same numbers"""
    def test_start_point(self):
        with open(os.path.join(T, 'own_map', 'engine.gsc'), encoding='utf-8') as f:
            t = f.read()
        b = t[t.index('\nbw_a_bfs()'):t.index('\nbw_a_pn()')]                     # 12-24: the search and its helpers bw_a_npd / npc / npt / npa
        self.assertIn("level.bw_a_dd < level.bw_a_bd && !isdefined(bw_a_acr(pl.origin, level.bw_a_p[u]))", b)
        self.assertIn("!isdefined(level.bw_a_sh[w]) && isdefined(bw_a_acr(pl.origin, level.bw_a_p[w]))", b)
        self.assertLess(b.index('level.bw_a_nd = [];'), b.index('bw_a_acr('))
        self.assertIn('level.bw_a_b0 = level.bw_a_b1;', b[b.index('\nbw_a_npa(pl)'):])
        self.assertEqual(b.count('{'), b.count('}'))
        self.assertNotRegex(b, r'= 0;')                                        # Kronos' scripts take no plain 0


    def test_across_a_shut_door(self):
        """the function of the script itself, turned into Python line by line"""
        with open(os.path.join(T, 'own_map', 'engine.gsc'), encoding='utf-8') as f:
            t = f.read()
        b = t[t.index('\nbw_a_acr(a, b)\n'):]
        b = b[b.index('{'):b.index('\n}\n') + 2]
        out = ['def f(a, b, doors):', '    v = {}']
        for q in b.replace('level.bw_kia_z', '0').splitlines()[1:-1]:
            n, q = (len(q) - len(q.lstrip())) // 4, re.sub(r'level\.bw_a_(\w\w)\b', r"v['\1']", q.strip())
            if q in ('{', '}'):
                continue
            q = q.replace("foreach (d in v['nd'])", 'for d in doors:').replace('undefined', 'None').rstrip(';')
            if q.startswith('if ('):
                q = 'if ' + q[4:-1] + ':'
            out.append('    ' * n + q)
        g = {}
        exec('\n'.join(out), g)

        class V(tuple):
            def __sub__(self, o):
                return V(x - y for x, y in zip(self, o))

        class D:
            def __init__(self, at, pl, wd):
                self.origin, self.bw_kib_pl, self.bw_kib_wd = V(at), pl, wd
        along_x, along_y = D((100, 50, 0), 1, 96), D((100, 50, 0), 0, 96)
        f = lambda a, b, *d: g['f'](V(a), V(b), d)
        self.assertEqual(f((100, 90, 0), (100, 10, 0), along_x), 1)            # straight through
        self.assertIsNone(f((100, 90, 0), (180, 60, 0), along_x))              # same side
        self.assertIsNone(f((200, 90, 0), (200, 10, 0), along_x))              # beside the door
        self.assertEqual(f((140, 50, 0), (60, 60, 0), along_y), 1)
        self.assertIsNone(f((100, 90, 0), (100, 10, 0), along_y))
        self.assertIsNone(f((100, 50, 0), (100, 50, 0), along_x))              # no division by nothing
        self.assertIsNone(f((0, 0, 0), (9, 9, 0)))

if __name__ == '__main__':
    unittest.main()
