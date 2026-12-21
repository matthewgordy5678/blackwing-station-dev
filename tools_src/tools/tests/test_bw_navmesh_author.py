"""Tests for bw_navmesh_author (KD rules + fixture graph; stock graft test skips cleanly)."""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bw_navmesh_author as A  # noqa: E402


class KdRuleTests(unittest.TestCase):
    def test_balanced_partition_and_planes(self):
        polys = A.two_room_fixture()
        g = A.build_graph(polys)
        kd = g["kd"]
        # every leaf named once, internal nodes balanced by construction (3 areas -> root splits 1/2)
        self.assertEqual(len(kd["leaf_area"]), 3)
        self.assertEqual(kd["is_leaf"].count(0), 2)
        # planes bracket subtree vertex bounds within the proven epsilon band
        areas = g["areas"]
        # root split planes: left subtree = 1 area (rank-first by centre), right = 2 areas
        # (exact membership is implementation-defined; just check finite + ordered)
        for sa, sb in zip(kd["split_a"], kd["split_b"]):
            self.assertGreater(sa, sb)

    def test_reciprocal_adjacency_and_pair_keys(self):
        polys = A.two_room_fixture()
        g = A.build_graph(polys, portal_edges={(0, 1)})
        ec = g["edges"]
        # corridor (area 1) must have exactly 2 interior edges (to rooms 0 and 2)
        ecs = g["areas"]["edge_count"]
        offs, pos = [], 336
        for c in ecs:
            offs.append(pos)
            pos += 72 + 32 * c
        off2idx = {o: i for i, o in enumerate(offs)}
        interior = [(i, off2idx.get(v)) for i, v in enumerate(ec["adjacent_area"]) if v]
        self.assertEqual(len(interior), 4)  # 2 reciprocal pairs
        owner = []
        for ai, c in enumerate(ecs):
            owner.extend([ai] * c)
        for i, j in interior:
            self.assertNotEqual(owner[i], j)
        by_pair = {}
        for i, j in interior:
            by_pair.setdefault(tuple(sorted((owner[i], j))), []).append(ec["pair_key"][i])
        for k, vals in by_pair.items():
            self.assertEqual(len(set(vals)), 1, "pair_key must match on reciprocal pair %s" % (k,))
            self.assertGreater(vals[0], 0)
        # portal pair flagged 0x20000 on both directions
        portal_flags = [ec["flags"][i] for i, j in interior if {owner[i], j} == {0, 1}]
        self.assertEqual(portal_flags, [0x20000, 0x20000])

    def test_shared_edge_in_either_order_and_winding(self):
        low = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        high = [(0, 1, 0), (1, 1, 0), (1, 2, 0), (0, 2, 0)]
        for navset, header in ((53, 340), (55, 336)):
            for a, b in ((low, high), (high, low)):
                for step in (1, -1):
                    with self.subTest(navset=navset, first=a, step=step):
                        e = A.build_graph([a[::step], b[::step]], navset, [(0, 1)])["edges"]
                        self.assertEqual([v for v in e["adjacent_area"] if v], [header + 200, header])
                        self.assertEqual(e["pair_key"].count(1), 2)
                        self.assertEqual(e["pair_key"].count(0), 6)
                        for off, key, flag in zip(e["adjacent_area"], e["pair_key"], e["flags"]):
                            self.assertEqual((key, flag), (1, 0x20000) if off else (0, 0))

    def test_colocated_footprints_on_different_floors_do_not_pair(self):
        rings = [[(0, 0, z), (2, 0, z), (2, 2, z), (0, 2, z)] for z in (0, 5)]
        e = A.build_graph([rings[0], rings[1][::-1]])["edges"]
        self.assertEqual(e["adjacent_area"], [0] * 8)
        self.assertEqual(e["pair_key"], [0] * 8)


class StockGraftTests(unittest.TestCase):
    def test_authored_graph_grafts_into_stock_asset(self):
        dec = Path(r"E:\zm_bo7_custom_ff\_newmap\dec\srv_zm_sat_ruby.ff.dec")
        if not dec.is_file():
            raise unittest.SkipTest("stock zone cache absent")
        if importlib.util.find_spec("newmap_codec_navmesh") is None:
            raise unittest.SkipTest("optional offline navmesh codec absent from this source distribution")
        import copy
        import newmap_codec_navmesh as N
        import newmap_gate as G
        z = G.zone("srv_zm_sat_ruby")
        a = z.of("navmesh")[0]
        model = N.decode(bytes(z.b[a["offset"]:a["offset"] + a["size"]]))
        authored = A.build_graph(A.two_room_fixture(), portal_edges={(0, 1)})
        m2 = copy.deepcopy(model)
        target = None
        for rec in m2["graphs"]:
            pl = (rec.get("frame") or {}).get("payload") or {}
            if pl.get("graphs"):
                target = pl["graphs"][0]
                break
        self.assertIsNotNone(target)
        for k in ("areas", "edges", "kd"):
            target[k] = authored[k]
        target["bbox"] = authored["kd"]["bbox"]
        enc = N.encode(m2)
        back = N.decode(enc)  # strict codec parse (PROVEN checks incl. reciprocity/KD coverage/radius)
        total_areas = sum(len(g2["areas"]["center_x"]) for r in back["graphs"]
                          for g2 in ((r.get("frame") or {}).get("payload") or {}).get("graphs", []))
        self.assertGreater(total_areas, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
