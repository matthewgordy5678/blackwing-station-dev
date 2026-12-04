"""own_map_play.py against a made-up Kronos folder: in, again, another map, out. Never touches the real game."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import own_map_play as P


def put(p, t='x'):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(t)


def world(case):
    root = tempfile.mkdtemp()
    case.addCleanup(shutil.rmtree, root, True)
    g, z, s, k = (os.path.join(root, x) for x in ('game', 'zones', 'staged', 'keep'))
    mods = os.path.join(g, 'cod25', 'kronos', 'mods')
    put(os.path.join(mods, 'stock_mod_zones', 'mod.json'))
    put(os.path.join(mods, 'other', 'mod.json'))
    put(os.path.join(mods, 'blackwing_menu', 'lua', P.LUA), 'OLD MENU')
    put(os.path.join(g, 'cod25', 'kronos', 'mods.json'), json.dumps({'enabled': {'other': False}}))
    for m, t in (('zm_prototype', 'Nacht der Untoten'), ('zm_factory', 'The Giant')):
        n = m[3:]
        put(os.path.join(z, '_own', m, 'recipe.json'), json.dumps({'format': 'blackwing_own_map/1', 'map': m, 'title': t, 'game': 'WaW', 'host': 'zm_sat_firefly',
                                                                  'pieces': [{'folder': 'bw_own_%s_00' % n}], 'sky': {'folder': 'bw_own_%s_sky' % n}}))
        for f in ('00', 'sky'):
            put(os.path.join(z, 'bw_own_%s_%s' % (n, f), 'mod.ff'), m + f)
            put(os.path.join(z, 'bw_own_%s_%s' % (n, f), 'mod.json'), '{}')
    put(os.path.join(s, P.SCRIPTS, 'scripts', 'zm_blackwing_own_maps.gsc'), '"zm_prototype" "zm_factory"')
    import gsc_bundle as G
    for what, name, val in ((G, 'slot_report', lambda k: {'count': 10}), (P, 'FREE', 0)):
        m = mock.patch.object(what, name, val)
        m.start()
        case.addCleanup(m.stop)
    return dict(game=g, zones=z, staged=s, keep=k, up=lambda: False, log=lambda *a: None), mods


def on(mods):
    with open(os.path.join(os.path.dirname(mods), 'mods.json'), encoding='utf-8') as f:
        return json.load(f)['enabled']


def menu(mods):
    with open(os.path.join(mods, 'blackwing_menu', 'lua', P.LUA), encoding='utf-8') as f:
        return f.read()


class Play(unittest.TestCase):
    def test_in_other_out(self):
        kw, mods = world(self)
        P.put_in(['zm_prototype'], **kw)
        assert on(mods) == {'other': False, 'blackwing_own_maps': True, 'bw_own_prototype_00': True, 'bw_own_prototype_sky': True}
        assert 'Nacht der Untoten' in menu(mods)
        assert P.put_in(['zm_prototype'], dry=True, **kw) == {'copy': [], 'out': []}           # the second time nothing is copied
        P.put_in(['zm_factory'], **kw)
        assert not os.path.exists(os.path.join(mods, 'bw_own_prototype_00')) and 'bw_own_prototype_00' not in on(mods)
        assert 'own = "zm_factory"' in menu(mods) and 'own = "zm_prototype"' not in menu(mods)
        assert P.status(kw['game'], kw['zones'], kw['keep']) == [('zm_factory', 'The Giant', 'in BO7'), ('zm_prototype', 'Nacht der Untoten', 'ready')]
        P.take_out(kw['game'], kw['keep'], kw['log'], kw['up'])
        assert on(mods) == {'other': False} and menu(mods) == 'OLD MENU'
        assert sorted(os.listdir(mods)) == ['blackwing_menu', 'other', 'stock_mod_zones']

    def test_refuses(self):
        kw, mods = world(self)
        with self.assertRaisesRegex(P.Stop, 'running'):
            P.put_in(['zm_prototype'], **dict(kw, up=lambda: True))
        with self.assertRaisesRegex(P.Stop, 'not copied'):
            P.put_in(['zm_moon'], **kw)
        os.remove(os.path.join(kw['zones'], 'bw_own_prototype_00', 'mod.ff'))
        with self.assertRaisesRegex(P.Stop, 'not finished'):
            P.put_in(['zm_prototype'], **kw)
        assert on(mods) == {'other': False} and menu(mods) == 'OLD MENU'

    def test_no_slot(self):
        kw, mods = world(self)
        import gsc_bundle as G
        with mock.patch.object(G, 'slot_report', lambda k: {'count': G.SLOT_CAP}), self.assertRaisesRegex(P.Stop, 'no room'):
            P.put_in(['zm_prototype'], **kw)
        assert menu(mods) == 'OLD MENU'


if __name__ == '__main__':
    unittest.main()
