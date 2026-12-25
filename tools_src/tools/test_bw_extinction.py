import copy, json, tempfile, unittest
from pathlib import Path
import bw_extinction as X, bw_host_registry as R
class T(unittest.TestCase):
    def setUp(s): s.c = X.load(*X.KEY); s.c['profile']['save'] = {'teeth_balance': 0, 'unlocked_upgrades': [], 'matches_completed': 0}
    def test_good(s): s.assertEqual(X.errors(s.c), []); s.assertEqual(X.bleed(), [])
    def test_other_modes_refused(s):
        for m in R.MODES:
            if m != X.KEY[2]:
                with s.assertRaises(X.Refused): X.load('iw6', 'mp_alien_town', m)
        with s.assertRaises(X.Refused): X.load('bo3', 'zm_factory', 'zombies')
    def test_bleed_is_seen(s):
        d = R.read(X.REG); mine = next(e for e in d['entries'] if R.key_of(e) == X.KEY); p = Path(tempfile.mkdtemp(dir='F:/Blackwing_Backups/holding')) / 'r.json'
        for e in d['entries']:
            if e['mode'] == 'extinction_to_zombies': e['extinction_configs'] = mine['extinction_configs']; break
        R.write(p, d); s.assertEqual(len(X.bleed(p)), 1)
        with s.assertRaises(X.Refused): X.load('iw6', 'mp_alien_town', 'extinction_to_zombies', reg=p)
    def test_file_of_another_mode_refused(s):
        d = Path(tempfile.mkdtemp(dir='F:/Blackwing_Backups/holding')); (d / 'data/extinction').mkdir(parents=True)
        for k, n in (('relics', 'relics'), ('profile', 'profile'), ('loadouts', 'loadouts')): (d / ('data/extinction/extinction_%s.json' % n)).write_text(json.dumps(dict(s.c[k], mode='zombies' if k == 'profile' else X.KEY[2])))
        with s.assertRaises(X.Refused): X.load(*X.KEY, root=d)
    def test_stack(s):
        r = X.rules(s.c, ['take_more_damage', 'mortal', 'two_is_company'], 'tank', 4); s.assertEqual((r['teeth_bonus_pct'], r['score_mult']), (65, 1.4438)); s.assertTrue(r['flags']['no_last_stand']); s.assertEqual((r['flags']['max_weapons'], r['flags']['max_health_add']), (2, 100))
        s.assertNotIn('max_health_add', X.rules(s.c, ['no_class'], 'tank', 4)['flags'])
        for bad in (['mortal', 'mortal'], ['x']):
            with s.assertRaises(ValueError): X.rules(s.c, bad)
        with s.assertRaises(ValueError): X.rules(s.c, [], 'tank', 5)
    def test_teeth(s):
        p = s.c['profile']; s.assertEqual(X.finish(s.c, ['mortal']), 13); s.assertEqual(p['save']['matches_completed'], 1)
        for bad in ('faster_revive', 'hypno_knife', 'nothing'):
            with s.assertRaises(ValueError): X.buy(p, bad)
        p['save']['teeth_balance'] = 215
        for u in ('faster_revive', 'longer_booster', 'hypno_knife', 'stronger_sentry', 'cryptid_slayer', 'double_class'): X.buy(p, u)
        s.assertEqual(p['save']['teeth_balance'], 0); s.assertEqual(X.errors(s.c), []); s.assertAlmostEqual(X.rules(s.c, [], 'medic', 1)['flags']['revive_time_mult'], .45)
        with s.assertRaises(ValueError): X.buy(p, 'double_class')
    def test_faults_are_seen(s):
        def f(k):
            c = copy.deepcopy(s.c); k(c); return X.errors(c)
        for k in (lambda c: c['relics']['relics'].pop(), lambda c: c['relics']['relics'][0]['icon_dds'].update(format='BC1'), lambda c: c['relics']['relics'][0].update(score_mult='1'), lambda c: c['profile']['armory'][0].update(requires=['double_class']), lambda c: c['profile']['armory'][1].update(cost_teeth=0), lambda c: c['profile']['save'].update(teeth_balance=-1),
                  lambda c: c['loadouts']['classes'][0]['levels'].pop(), lambda c: c['loadouts']['slots']['ammo_type'].pop(), lambda c: c['loadouts']['slots']['equalizer'][0].update(stub=False), lambda c: c['loadouts']['slots']['equalizer'][0].update(weapon_manifest_entry='no/such.json', stub=False), lambda c: c['loadouts']['presets'][0].update(equalizer='sword')): s.assertTrue(f(k))
if __name__ == '__main__': unittest.main()
