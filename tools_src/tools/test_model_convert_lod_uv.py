"""Regression test (11-30): model_convert's LOD simplifier must not flatten UVs.

Before the fix, cluster() merged vertices by position + normal octant only and averaged their UVs, so lower LODs had
triangles with real 3D area but zero UV area (4,394 across LOD1-3 of the Harvest export). This builds a tiled grid
with a UV seam down the middle (two islands that share positions but not UVs) plus fine UV detail, simplifies it at
the default LOD ratios, and checks that no UV-flattened triangle appears and both islands keep their own UVs.

    py -3.12 tools\\test_model_convert_lod_uv.py          exit 0 = pass
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model_convert as mc  # noqa: E402


def seam_grid(n=40, size=256.0):
    """n x n quad grid in XY (Z bumpy); left half uses UV island A (u 0..0.5), right half island B (u 2..2.5).
    Vertices on the seam column exist twice (same position, different UV)."""
    pos, uv, idx = [], [], []
    vid = {}

    def v(i, j, side):
        k = (i, j, side)
        if k not in vid:
            x, y = size * i / n, size * j / n
            z = 6.0 * np.sin(i * 0.7) * np.cos(j * 0.5)
            pos.append((x, y, z))
            u = (i / n) * 0.5 + (0.0 if side == 0 else 2.0)
            uv.append((u, j / n))
            vid[k] = len(pos) - 1
        return vid[k]

    for i in range(n):
        for j in range(n):
            side = 0 if i < n // 2 else 1
            a, b, c, d = v(i, j, side), v(i + 1, j, side), v(i + 1, j + 1, side), v(i, j + 1, side)
            idx.append((a, b, c))
            idx.append((a, c, d))
    pos = np.array(pos, dtype=np.float64)
    uv = np.array(uv, dtype=np.float64)
    idx = np.array(idx, dtype=np.int64)
    nrm = mc.fix_normals(pos, np.zeros_like(pos), idx)
    return pos, uv, nrm, idx


def main():
    pos, uv, nrm, idx = seam_grid()
    assert mc.flat_uv_count(pos, uv, idx) == 0, "source grid must start clean"
    isl = mc.uv_islands(pos, uv, idx)
    n_isl = len(np.unique(isl))
    assert n_isl == 2, f"expected 2 UV islands, got {n_isl}"
    fails = []
    for ratio in mc.DEFAULT_LODS[1:]:
        p2, u2, n2, i2, cell = mc.simplify(pos, uv, nrm, idx, ratio)
        flat = mc.flat_uv_count(p2, u2, i2)
        # no averaged UV may land in the gap between the islands (u 0.5 .. 2.0 is empty in the source)
        gap = int(((u2[:, 0] > 0.5 + 1e-6) & (u2[:, 0] < 2.0 - 1e-6)).sum())
        print(f"ratio {ratio}: tris {len(idx)} -> {len(i2)}, cell {cell:.2f}, uv_flattened {flat}, uv in seam gap {gap}")
        if flat:
            fails.append(f"ratio {ratio}: {flat} UV-flattened triangles")
        if gap:
            fails.append(f"ratio {ratio}: {gap} vertices averaged across the UV seam")
        if len(i2) >= len(idx):
            fails.append(f"ratio {ratio}: no reduction")
    if fails:
        print("FAIL:\n  " + "\n  ".join(fails))
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
