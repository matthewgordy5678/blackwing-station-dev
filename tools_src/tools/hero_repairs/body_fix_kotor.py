"""KotOR / KotOR II heroes: their original game models, put on BO3's player again by body_make_kotor.py (parts hang on their own parent bone, capes hang
down, see-through fur and hair has real holes). The pictures stay those of the BO3 project."""
import numpy as np
import body_tools as T
SRC = T.DATA + '/kotor/%d.npz'


def fix(parts, h, book):
    d = np.load(SRC % h['idx']); bones, old, mat = parts[0]; names = [m['m'] for _b, ms, _f in parts for m in ms]; out = []
    for i, n in enumerate(d['names']):
        m = {x: d['%d_%s' % (i, x)] for x in ('vp', 'vn', 'u0', 'f', 'wb', 'wv', 'mi')}
        m['m'] = next(x for x in names if x.lower().endswith('_' + str(n))); m['f'] = m['f'].astype(np.int64)
        for x in ('vp', 'vn', 'wv'):
            m[x] = m[x].astype(float)
        out.append(m)
    return [(bones, out, mat)]


FIX = {i: fix for i in [*range(113, 131), *range(155, 174), *range(223, 243)]}
