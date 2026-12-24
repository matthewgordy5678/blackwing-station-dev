"""GEN-OVERLAY-HOOK-082: plain regen + data/own_map_overlays == staged 2ad (282180b9); fail-closed on base mismatch.
Needs the zone folder E:\zm_bo7_custom_ff (read only) and data/own_map_overlays + _own data."""
import os, sys, json, types, hashlib, shutil, tempfile, unittest
ROOT = os.environ.get('BW_ROOT', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import bo3_own_map_script as X
import bo3_own_map as B
import own_map_overlay as OV
ZONES = os.environ.get('BW_ZONES', r'E:\zm_bo7_custom_ff')
OWN = os.environ.get('BW_OWN', os.path.join(ZONES, '_own'))
NAMES = ['zm_factory', 'zm_harvest_feast', 'zm_prototype', 'zm_theater']
# 12-07 (Claude 4, overlay g4 fix): GEN-DRIFT-142 v3.1 + extras_112 + 142a engine = 1f0c9ac5 (= Claude 2 / Claude 4 scratch regen).
# History: 45e18cf8 (G4-REGEN-086), 282180b9 before the 083 prices. Update WANT with every generator/overlay change.
# 12-22: power doors carry their price and power flag now (were 0); overlays refitted, backup D:/zm_bo7_backups/overlay_rebase_1222.
# 12-22 round 5: the way search starts at the nearest open point (engine.gsc bw_a_bfs), nothing else differs
# 12-24 (claude_2): even zombie mover + quick path search in engine.gsc. The value before (3135e12a) was out of date already: the unchanged tools gave bb928867
# 12-24 (claude_2), after the review: no old ways after a jump to another part, no straight line over a gap (bw_a_str); before: 413b6346
WANT = '2bcdf006bfce566158986a38f14ca30c7ff272f1ea0ba446dcf972fefe1ace26'


def maps():
    """map data made FRESH from each map's recipe + solid.json (read only), as the overlays' base_sha were made.
    12-07: the saved E:/_own/<map>/data.gsc files are older snapshots (12-04..12-06: old wall-buy prices, old perk machines),
    so an engine built from them no longer matches any overlay base (zm_factory 6d247477 vs 636a9fbc, Harvest 5970a021 vs
    ba5d5840, Kino 2be19651 vs c2776600). Regenerating those files is REGEN-DRIFT-111's call, not this test's."""
    out = []
    for i, m in enumerate(NAMES):
        o = types.SimpleNamespace(out=ZONES, map=m)
        r = B.load(o)
        with open(B.folder(o, 'solid.json'), encoding='utf-8') as f:
            plan = json.load(f)
        out.append((m, X.data(0, r, plan, B.looks_of(o, r), B.center(r)).replace('bw_m0_', 'bw_m%d_' % i)))
    return out


class T(unittest.TestCase):
    def test_regen_plus_fields_overlays_is_g4(self):
        t = X.engine(maps(), zones=ZONES, recipes=OWN)
        self.assertEqual(hashlib.sha256(t.encode()).hexdigest(), WANT)

    def test_no_overlay_dir_is_plain(self):
        t = X.engine(maps(), zones=ZONES, overlays=None, recipes=OWN)
        self.assertNotEqual(hashlib.sha256(t.encode()).hexdigest(), WANT)

    def test_base_mismatch_fails_closed(self):
        d = tempfile.mkdtemp()
        try:
            for n in NAMES:
                shutil.copy(os.path.join(X.OVERLAYS, n + '.json'), d)
            p = os.path.join(d, 'zm_prototype.json')
            ov = json.load(open(p, encoding='utf-8'))
            ov['base_sha'] = '0' * 64
            json.dump(ov, open(p, 'w', encoding='utf-8'))
            with self.assertRaises(OV.OverlayError):
                X.engine(maps(), zones=ZONES, overlays=d, recipes=OWN)
        finally:
            shutil.move(d, d + '_done')   # no deletions (project rule); temp dir left for OS cleanup


if __name__ == '__main__':
    unittest.main()
