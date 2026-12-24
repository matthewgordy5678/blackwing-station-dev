"""The permanent form in tools/ makes the same bodies as the checked ones (needs the owner's BO3 project and the prepared data; not on other PCs).
   BW_FINAL = folder with the checked bodies (default F:/Blackwing_Projects/HeroBodies/checked.json: sha-256 per hero)"""
import hashlib, json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.environ.get('BW_TOOLS'), HERE, os.path.dirname(HERE)):
    if p and os.path.isfile(os.path.join(p, 'own_character.py')) and p not in sys.path:
        sys.path.insert(0, p); break
KEEP = os.environ.get('BW_TEST_KEEP') or 'F:/Blackwing_Backups/holding/claude2_test_hero_bodies'; os.makedirs(KEEP, exist_ok=True)
os.environ['BW_OWN_CHARACTERS'] = tempfile.mkdtemp(prefix='b_', dir=KEEP)
import own_character as O
import hero_bodies as H
import numpy as np
CHECKED = os.path.join(os.environ.get('BW_HERO_DATA') or 'F:/Blackwing_Projects/HeroBodies', 'checked.json')
SOME = [int(x) for x in os.environ.get('BW_HEROES', '1 4 6 18 64 103 121 152 194 235 266 367 422 485 646 95').split()]


def body(folder, model):
    """what counts of a body: every mesh and every picture. The last letters of a picture's name depend on the folder the tools stand in, so each is counted
    by its place in the model"""
    h, no = hashlib.sha256(), {}
    for m in O.X.read(os.path.join(folder, model + '.cast'))[1]:
        h.update(b'#%d' % no.setdefault(m['m'], len(no)))
        for k in ('vp', 'vn', 'u0', 'f', 'wb', 'wv'):
            h.update(np.asarray(m[k]).tobytes())

    def name(f):
        return next((f.replace(m, '#%d' % k) for m, k in no.items() if f.startswith(m)), f)
    for n, f in sorted((name(f), f) for f in os.listdir(os.path.join(folder, 'textures'))):
        with O.Image.open(os.path.join(folder, 'textures', f)) as im:
            h.update(n.encode() + b'%dx%d' % im.size + im.convert('RGBA').tobytes())
    return h.hexdigest()


class T(unittest.TestCase):
    def test_stand_keeps_the_neck(s):
        """chest, neck and head move nearly together; hands and knees end on BO7's own joints"""
        skel = O.skeleton(); at = {b['name']: np.array(b['wp'], float) for b in skel}
        if not os.path.isfile(CHECKED):
            s.skipTest('not the owner\'s PC')
        bones = O.load(next(h for h in O.heroes() if h['idx'] == 19), O.Book())[0][0]; O.bo7_names(bones)
        rt = {b[0]: r for b, r in zip(bones, O.retarget(bones, skel))}; p = {b[0]: b[2] for b in bones}
        go = lambda n, q: rt[n][1] @ q + rt[n][2]
        for a, b in (('j_spine4', 'j_neck'), ('j_neck', 'j_head')):
            s.assertLess(np.linalg.norm(go(a, p[b]) - go(b, p[b])), 1.3)
        for n in ('j_elbow_le', 'j_wrist_ri', 'j_knee_le'):
            s.assertLess(np.linalg.norm(go(n, p[n]) - at[n]), .3)
        s.assertAlmostEqual(go('j_ball_le', np.array([3, 12.7, 0.]))[2], 0, 3)

    def test_same_as_checked(s):
        if not os.path.isfile(CHECKED):
            s.skipTest('not the owner\'s PC')
        with open(CHECKED, encoding='utf-8') as f:
            want = json.load(f)
        book, hs = O.Book(), {h['idx']: h for h in O.heroes()}
        for i in SOME:
            with s.subTest(hero=i):
                c = O.convert(hs[i], book, log=lambda *_: None)
                s.assertEqual(body(O.home(hs[i]), c['model']), want[str(i)])

    def test_missing_data_is_refused(s):
        """never the old broken body in silence"""
        import importlib
        H.repairs(); m = importlib.import_module('body_fix_kotor'); old = m.SRC; m.SRC = old.replace('kotor', 'not_there')
        try:
            if not os.path.isfile(CHECKED):
                s.skipTest('not the owner\'s PC')
            with s.assertRaises(Exception):
                O.convert(next(h for h in O.heroes() if h['idx'] == 121), O.Book(), log=lambda *_: None)
        finally:
            m.SRC = old


if __name__ == '__main__':
    unittest.main(verbosity=1)
