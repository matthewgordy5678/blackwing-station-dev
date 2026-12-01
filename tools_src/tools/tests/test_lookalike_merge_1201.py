"""12-01 Muse merges in lookalike.py / prop_match.py: 32x32 silhouettes, look-closer weights gate, coverage tables,
theme bans kept (Harvest unchanged), giant MAP_THEMES. Offline, synthetic meshes only.

Run:  py -3.12 tools\tests\test_lookalike_merge_1201.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import prop_match as PM  # noqa: E402
import lookalike as LA  # noqa: E402

PASS = []


def check(name, cond, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def box(x0, y0, z0, x1, y1, z1, split=1):
    """a box as triangles; split>1 cuts every face into split x split quads (same shape, more triangles)"""
    pos, tris = [], []

    def quad(a, b, c, d):
        for i in range(split):
            for j in range(split):
                def at(u, v):
                    return [a[k] + (b[k] - a[k]) * u + (d[k] - a[k]) * v for k in range(3)]
                u0, u1, v0, v1 = i / split, (i + 1) / split, j / split, (j + 1) / split
                n = len(pos)
                pos.extend([at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)])
                tris.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
    P = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]]
    for a, b, c, d in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (3, 2, 6, 7), (0, 3, 7, 4), (1, 2, 6, 5)):
        quad(P[a], P[b], P[c], P[d])
    return {"pos": pos, "tris": tris, "tex": None, "mat": "metal", "alpha": "opaque", "vflip": False, "uv": []}


def stepped(split):
    return [box(0, 0, 0, 40, 20, 30, split), box(0, 20, 0, 40, 40, 60, split)]


def main():
    a, b = PM.describe(stepped(1)), PM.describe(stepped(4))
    check("describe() adds sil32 (hex, 3 views)", a.get("sil32") and len(a["sil32"]["top"]) == 256, a.get("sil32"))
    s8 = PM.sil_score(a["sil"], b["sil"], False)
    s32 = PM.sil32_score(a["sil32"], b["sil32"], False)
    check("32x32 coverage is stable to triangulation (>0.95)", s32 > 0.95, (s8, s32))
    check("32x32 is steadier than the 8x8 centroid", s32 >= s8, (s8, s32))
    flat = PM.describe([box(0, 0, 0, 40, 40, 10)])
    check("a full slab scores below the stepped console vs itself (L-shaped front view)",
          PM.sil32_score(a["sil32"], flat["sil32"], False) < 0.95 < PM.sil32_score(a["sil32"], b["sil32"], False))
    check("swap is its own inverse on a symmetric box",
          abs(PM.sil32_score(flat["sil32"], flat["sil32"], True) - 1.0) < 1e-9)
    old = dict(a, sil32=None)
    check("old catalogues keep W exactly", PM.weights_for(old, b) is PM.W and PM.weights_for(a, b) is PM.W2)
    check("W2 sums to 1", abs(sum(PM.W2.values()) - 1.0) < 1e-9)
    check("sil_best falls back to 8x8 without sil32", PM.sil_best(old, b, False) == s8)
    check("giant theme entry in prop_match.MAP_THEMES", "giant" in PM.MAP_THEMES)
    check("Harvest theme ban kept (military / ammo / punji banned)",
          all(LA.THEME_BAN["harvest"].search(n) for n in ("military_crate_large_stackable_02", "sat_zm_large_ammo_crate",
                                                           "cp_rave_punji_barrier")))
    check("Mustafar + Blackwing bans added", "mustafar" in LA.THEME_BAN and "blackwing" in LA.THEME_BAN)
    check("Mustafar + Blackwing landmarks + picks merged",
          len(LA.LANDMARKS.get("mustafar", [])) >= 9 and len(LA.PROP_PICKS.get("blackwing", [])) >= 12)
    check("no new hand pick is banned by its own map", not any(
        LA.THEME_BAN[m].search(n) for m in ("mustafar", "blackwing") for _rx, ns in LA.PROP_PICKS[m] for n in ns))
    check("map_maker APIs still there", all(callable(getattr(LA, f, None)) for f in ("score", "score_all", "preview3d", "plan")))
    bad = [n for n, ok in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
