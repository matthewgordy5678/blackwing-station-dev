"""The net of a map with several floor squares gets the same pack as the net of a small one (12-26). Needs floor packs on this PC, else it is skipped."""
import glob
import os
import shutil
import sys
import tempfile
import unittest

H = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(H, "..", "zombie_walk"), os.path.join(H, "..")]


class Squares(unittest.TestCase):
    def test_one_square_and_many_make_the_same_pack(self):
        import netpack as K
        from map_port import env as V
        E, small, big, net = V.Env(), None, [], None
        for p in sorted(glob.glob(os.path.join(E.mods, "bw_own_*_coll"))) + [r"I:\Blackwing_Work\exact_town_1226\v1\collision"]:
            f = os.path.join(p, "mod.ff")
            if os.path.isfile(f):
                b = open(f, "rb").read()
                raw = K.W.raw_of(b, K.W.parse(b), K.E.OODLE)
                n = len(K.BK.block_walk(raw)["zone"].assets)
                if n == 1 and not small:
                    small = p
                elif n > 1:
                    big.append(p)
        for p in sorted(glob.glob(os.path.join(E.mods, "bw_net_*", "mod.ff")), key=os.path.getsize)[:1]:
            b = open(p, "rb").read()
            raw = K.W.raw_of(b, K.W.parse(b), K.E.OODLE)
            a = K.BK.block_walk(raw)["zone"].assets[-1]
            net = raw[a["offset"]:a["offset"] + a["size"]]
        if not (small and big and net):
            self.skipTest("no floor packs of both kinds here")
        d = tempfile.mkdtemp()
        try:
            def data(k, p):
                K.make(p, net, os.path.join(d, k), "bw_net_test", ["zm_bw_test"])
                b = open(os.path.join(d, k, "mod.ff"), "rb").read()
                return K.W.raw_of(b, K.W.parse(b), K.E.OODLE), b[:0xE0]
            want = data("small", small)
            for i, p in enumerate(big):
                self.assertEqual(data("big%d" % i, p), want, p)
        finally:
            shutil.rmtree(d)


if __name__ == "__main__":
    unittest.main()
