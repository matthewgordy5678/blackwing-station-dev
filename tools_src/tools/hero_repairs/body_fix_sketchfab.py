"""Heroes 1 to 18 (the owner's Sketchfab downloads). The BO3 bodies came from a guessed rig (cloth beside the arms went with the arms, hands with the
hips). body_make_sketchfab.py put the original files on BO3's skeleton again; here those bodies replace the old ones."""
import os
import numpy as np
import body_tools as T
SRC = T.DATA + '/sketchfab/'
KEY = {1: 'luke', 2: 'obi', 4: 'ahsoka', 5: 'cal', 6: 'kanan', 7: 'leia', 8: 'ezra', 10: 'anakin', 12: 'din', 13: 'sabine', 14: 'hera', 15: 'han', 16: 'orgus', 18: 'padme'}
FACE = SRC + 'anakin_face3.png'      # his own face picture (a copy of face3.png of the download), never used by the project


def bone(bones, name):
    """number of a bone; BO3's player calls the right shoulder just "shoulder" """
    at = {b[0]: i for i, b in enumerate(bones)}
    return at[name] if name in at else at['shoulder']


def refit(parts, h, book):
    """the original body, fitted anew, instead of the meshes of the BO3 project"""
    d = np.load(SRC + KEY[h['idx']] + '.npz'); bones, meshes, mat = parts[0]; nr = np.array([bone(bones, str(n)) for n in d['bones']]); i, out = 0, []
    while 'm%d' % i in d:
        m = T.mesh(str(d['m%d' % i]), d['vp%d' % i], d['vn%d' % i], d['uv%d' % i], d['f%d' % i], nr[d['wb%d' % i]], d['wv%d' % i]); i += 1
        a = T.alpha(book, m['m'])
        if a is not None and (a < 128).mean() > .02:
            T.cut(m, a)
        out.append(m)
    if h['idx'] == 4:                                                          # her pictures were mixed up; the armour sheet itself (ashoka) was right
        mat = T.painted(book, {m['m']: SRC + 'ahsoka_' + m['m'][24:] + '.png' for m in out if os.path.isfile(SRC + 'ahsoka_' + m['m'][24:] + '.png')})
    if h['idx'] == 10:                                                         # his face wore the skin picture of the hands
        mat = T.painted(book, {m['m']: FACE for m in out if m['m'].endswith(('material_003', 'material_005'))})
    return [(bones, [m for m in out if len(m['f'])], mat)]


def mace(parts, h, book):
    """his pictures stood on their heads (v upside down): hands on the skirt, the scalp picture on the face"""
    for m in parts[0][1]:
        m['u0'] = m['u0'] * np.array([1, -1], 'f4') + np.array([0, 1], 'f4')
    return parts


FIX = {i: refit for i in KEY} | {3: mace}
