"""The ten heroes of cut_outs.py: see-through hair, lashes and torn cloth get real holes, the clear shell over the eyes goes."""
import body_tools as T
SHELL = ('tfu2_starkiller_m2', 'tfu2_dark_apprentice_m7', 'tfu2_kota_m4', 'tfu2_yoda_m1', 'tarko_baron_baroneyeshell', 'tfu2_yoda_m3')


def fix(parts, h, book):
    for _bones, meshes, _mat in parts:
        for m in meshes:
            a = T.alpha(book, m['m'])
            if m['m'].endswith(SHELL):
                m['f'] = m['f'][:0]
            elif a is not None and (a < 128).mean() > .02:
                T.cut(m, a)
        meshes[:] = [m for m in meshes if len(m['f'])]
    return parts


FIX = {i: fix for i in (152, 260, 261, 263, 264, 266, 267, 268, 273, 275)}
