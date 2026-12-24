"""Group sith. 13 figures of Dark Forces II / Mysteries of the Sith: the body is made again from the games' files (body_make_sith.py), all pieces joined.
B1 droid, Grievous and Ewok (2005) the same way from Battlefront II's own files: the first fit had squeezed their necks and chests.
BX droid and Vader (2017) from the Frosty export: the first fit took their bent arms for straight ones."""
import numpy as np
import body_tools as T
SRC = T.DATA + '/sith/'


def again(parts, h, book):
    """the whole body from the prepared file, with its own picture"""
    d, m = np.load(SRC + '%d.npz' % h['idx']), parts[0][1][0]['m']
    if 'fm' in d:                                                               # one picture per part (Vader)
        ms = [T.keep(T.mesh('%s_%d' % (m, k), d['vp'], d['vn'], d['u0'], d['f'], d['wb'], d['wv']), d['f'][d['fm'] == k]) for k in range(d['fm'].max() + 1)]
        return [(parts[0][0], ms, T.painted(book, {x['m']: SRC + '%d_%d.png' % (h['idx'], k) for k, x in enumerate(ms)}))]
    return [(parts[0][0], [T.mesh(m, d['vp'], d['vn'], d['u0'], d['f'], d['wb'], d['wv'])], T.painted(book, {m: SRC + '%d.png' % h['idx']}))]


FIX = {i: again for i in (103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 293, 294, 295, 85, 83, 243, 70, 64)}
