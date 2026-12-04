"""test_cast_static_rig.py - model_convert --cast-static-rig: bone, weights, winding, small surfaces; off = old file. Offline."""
import os
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import model_convert as M  # noqa: E402

TYPES = {b"b\0": (np.uint8, 1), b"h\0": (np.uint16, 1), b"i\0": (np.uint32, 1), b"l\0": (np.uint64, 1),
         b"f\0": (np.float32, 1), b"2v": (np.float32, 2), b"3v": (np.float32, 3), b"4v": (np.float32, 4)}


def node(d, p):
    nid, size, nhash, nprops, nkids = struct.unpack_from("<IIQII", d, p)
    q, props, kids = p + 24, {}, []
    for _ in range(nprops):
        tid, nlen, count = struct.unpack_from("<2sHI", d, q)
        q += 8
        name = d[q:q + nlen].decode()
        q += nlen
        if tid[:1] == b"s":
            z = d.index(b"\0", q)
            props[name], q = d[q:z].decode(), z + 1
        else:
            dt, comp = TYPES[tid]
            a = np.frombuffer(d, dt, count * comp, q)
            props[name], q = (a.reshape(-1, comp) if comp > 1 else a), q + a.nbytes
    for _ in range(nkids):
        k, q = node(d, q)
        kids.append(k)
    assert q == p + size, "node size"
    return {"id": nid, "props": props, "kids": kids}, q


def grid(n):
    """flat n x n grid, all faces wound against the normal"""
    y, x = np.mgrid[0:n, 0:n]
    pos = np.column_stack([x.ravel(), y.ravel(), np.zeros(n * n)]).astype(np.float32)
    a = (y[:-1, :-1] * n + x[:-1, :-1]).ravel()
    idx = np.vstack([np.column_stack([a, a + n, a + 1]), np.column_stack([a + 1, a + n, a + n + 1])])
    nrm = np.tile(np.float32([0, 0, 1]), (n * n, 1))
    return pos, pos[:, :2] / n, nrm, np.tile(np.float32([1, 0, 0, 1]), (n * n, 1)), idx, "m"


class StaticRig(unittest.TestCase):
    def cast(self, rig):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.cast")
            M.write_cast(p, "a", [grid(120)], [{"name": "m"}], rig)
            data = open(p, "rb").read()
        root, end = node(data, 16)
        self.assertEqual(end, len(data))
        return root["kids"][0]["kids"]

    def test_rig(self):
        kids = self.cast(True)
        self.assertEqual(kids[0]["id"], M.CAST["skeleton"])
        self.assertEqual(kids[0]["kids"][0]["props"]["n"], "tag_origin")
        meshes = [k["props"] for k in kids if k["id"] == M.CAST["mesh"]]
        self.assertGreater(len(meshes), 1)
        faces = 0
        for m in meshes:
            f = m["f"].astype(int).reshape(-1, 3)
            faces += len(f)
            self.assertLessEqual(len(m["vp"]), M.RIG_MAX_VERTS)
            self.assertLessEqual(len(f), M.RIG_MAX_TRIS)
            self.assertEqual((len(m["wb"]), len(m["wv"])), (len(m["vp"]), len(m["vp"])))
            self.assertTrue((m["wv"] == 1).all() and (m["wb"] == 0).all())
            v = m["vp"][f]
            self.assertTrue((np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])[:, 2] > 0).all())
        self.assertEqual(faces, 2 * 119 * 119)

    def test_off_is_the_plain_mesh(self):
        kids = self.cast(None)
        self.assertEqual([k["id"] for k in kids], [M.CAST["mesh"], M.CAST["material"]])
        self.assertNotIn("wb", kids[0]["props"])


if __name__ == "__main__":
    unittest.main()
