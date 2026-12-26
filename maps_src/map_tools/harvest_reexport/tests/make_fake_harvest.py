#!/usr/bin/env python3
"""make_fake_harvest.py - build synthetic Harvest-like visual bundles.

Writes a visual bundle in exactly the layout model_convert.py reads
(manifest.json + rooms/<room>/<room>.obj/.mtl + textures/), with
hand-built geometry whose tri counts and defects are KNOWN, so the
harvest_reexport helper can be tested end to end without any real
Harvest model (the real models live only on Matthew's PC) and without
any game art.

Rooms in the main bundle (make_fake_harvest(out_dir)):
  harvest_hall  iron floor 10x10 grid = 200 healthy tris, plus 4 known
                defect tris on the same surface: 1 exact duplicate,
                1 reversed duplicate, 1 degenerate (repeated vertex),
                1 degenerate (three collinear verts) -> LOD0 in 204,
                patched converter drops exactly 4 (2 degenerate,
                1 duplicate, 1 reversed). Wood wall quad: 2 clean tris.
  harvest_barn  iron floor 4x3 grid = 24 tris with exactly ONE tri
                flipped (winding disagrees with its +Z normals) ->
                winding verdict MIXED, 1/24 = 4.17% disagree (a warning,
                not bad: the >5% bar is not crossed). Wood wall: 2 clean.
  harvest_silo  clean control: iron floor quad 2 tris + wood wall quad
                2 tris, 0 dropped, winding consistent.

make_inverted_bundle(out_dir) builds a second bundle with one room:
  harvest_inverted  iron floor 2x2 grid = 8 tris, ALL flipped ->
                winding verdict INVERTED (100% disagree). Used to prove
                the helper FAILS (exit 1) on an inverted surface.

Textures are solid-colour PNGs written with zlib/struct (no Pillow):
iron.png is 100x70 (not a power of two, so --pow2 nearest sizes it to
128x64 while --pow2 floor would give 64x64); wood.png is 64x64.

  python3 make_fake_harvest.py <out_dir> [--inverted <out_dir2>]
"""

import json
import os
import shutil
import struct
import sys
import zlib


def write_png(path, rgb, size):
    """Solid-colour PNG, no Pillow needed. size = (w, h)."""
    w, h = size

    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


class ObjWriter:
    """Minimal OBJ writer: shared verts, one vt + one vn per corner."""

    def __init__(self):
        self.v, self.vt, self.vn = [], [], []
        self.faces = []  # (material, [(vi, ti, ni) x3])
        self._vkey, self._tkey, self._nkey = {}, {}, {}

    def vert(self, p):
        if p not in self._vkey:
            self._vkey[p] = len(self.v) + 1
            self.v.append(p)
        return self._vkey[p]

    def tex(self, uv):
        if uv not in self._tkey:
            self._tkey[uv] = len(self.vt) + 1
            self.vt.append(uv)
        return self._tkey[uv]

    def norm(self, n):
        if n not in self._nkey:
            self._nkey[n] = len(self.vn) + 1
            self.vn.append(n)
        return self._nkey[n]

    def tri(self, material, corners, normal, uvs=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))):
        """corners: 3 (x, y, z). Winding is used exactly as given."""
        ni = self.norm(normal)
        face = []
        for p, uv in zip(corners, uvs):
            face.append((self.vert(p), self.tex(uv), ni))
        self.faces.append((material, tuple(face)))

    def quad(self, material, corners, normal, uvs=None):
        """2 tris from 4 corners, wound so the face normal agrees with
        `normal`. uvs: one (u, v) per corner, in corner order -- the
        corner->UV mapping is preserved whichever way the winding goes,
        so a wall's texture is not mirrored as seen from its normal side
        (the deep checker flags mirrored UVs as flipped)."""
        uvs = uvs or [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        a, b, c, d = corners
        e1 = tuple(b[i] - a[i] for i in range(3))
        e2 = tuple(c[i] - a[i] for i in range(3))
        fn = (e1[1] * e2[2] - e1[2] * e2[1],
              e1[2] * e2[0] - e1[0] * e2[2],
              e1[0] * e2[1] - e1[1] * e2[0])
        dot = sum(fn[i] * normal[i] for i in range(3))
        if dot >= 0:
            tris = [(a, b, c), (a, c, d)]
            uvsets = [(uvs[0], uvs[1], uvs[2]), (uvs[0], uvs[2], uvs[3])]
        else:
            tris = [(a, c, b), (a, d, c)]
            uvsets = [(uvs[0], uvs[2], uvs[1]), (uvs[0], uvs[3], uvs[2])]
        for t, u in zip(tris, uvsets):
            self.tri(material, t, normal, u)

    def grid_floor(self, material, x0, y0, nx, ny, step=10.0, z=0.0,
                   flip_one=None):
        """nx*ny quads (2 tris each) on z, normals +Z. flip_one = (ix, iy)
        of the one quad whose FIRST tri is wound backwards."""
        nrm = (0.0, 0.0, 1.0)
        for iy in range(ny):
            for ix in range(nx):
                a = (x0 + ix * step, y0 + iy * step, z)
                b = (x0 + (ix + 1) * step, y0 + iy * step, z)
                c = (x0 + (ix + 1) * step, y0 + (iy + 1) * step, z)
                d = (x0 + ix * step, y0 + (iy + 1) * step, z)
                if flip_one == (ix, iy):
                    # same quad, ONLY the first tri reversed: exactly one
                    # tri whose winding disagrees with its +Z normals.
                    self.tri(material, (a, c, b), nrm)
                    self.tri(material, (a, c, d), nrm,
                             ((0.0, 0.0), (1.0, 1.0), (0.0, 1.0)))
                else:
                    self.quad(material, (a, b, c, d), nrm)

    def wall(self, material, x0, y0, w=10.0, h=10.0):
        """Vertical quad at y=y0, facing +Y, normals (0,1,0).

        UVs are unmirrored as seen from the +Y side: u DECREASES with
        +X (a viewer north of the wall looking south sees +X on their
        left, so u must run the other way or the texture reads
        mirrored -- the deep checker flags that as flipped UVs).
        """
        self.quad(material,
                  [(x0, y0, 0.0), (x0 + w, y0, 0.0),
                   (x0 + w, y0, h), (x0, y0, h)],
                  (0.0, 1.0, 0.0),
                  uvs=[(1.0, 0.0), (0.0, 0.0), (0.0, 1.0), (1.0, 1.0)])

    def text(self):
        lines = []
        for p in self.v:
            lines.append("v %.3f %.3f %.3f" % p)
        for t in self.vt:
            lines.append("vt %.5f %.5f" % t)
        for n in self.vn:
            lines.append("vn %.3f %.3f %.3f" % n)
        cur = None
        for material, face in self.faces:
            if material != cur:
                lines.append("usemtl %s" % material)
                cur = material
            lines.append("f " + " ".join("%d/%d/%d" % c for c in face))
        return "\n".join(lines) + "\n"


def _write_room(bundle, rid, writer, materials):
    rdir = os.path.join(bundle, "rooms", rid)
    os.makedirs(rdir, exist_ok=True)
    with open(os.path.join(rdir, "%s.obj" % rid), "w", encoding="utf-8") as f:
        f.write(writer.text())
    with open(os.path.join(rdir, "%s.mtl" % rid), "w", encoding="utf-8") as f:
        for m in materials:
            f.write("newmtl %s\nKd 0.8 0.8 0.8\nmap_Kd %s.png\n" % (m, m))
    return {"room": rid, "name": rid, "level": 0, "zone": "",
            # convert_room() reads room["transform"] (stored verbatim as
            # mesh.json "source_transform"); visual_bundle.py writes the
            # full anchor/offset dict -- identity here, synthetic data.
            "transform": {"from": "source frame", "level_offset": [0, 0, 0],
                          "anchor_bo3": [0, 0, 0], "anchor_bo7": [0, 0, 0],
                          "yaw": 0.0, "bo7_translate": [0, 0, 0],
                          "baked": True},
            "mesh": {"format": "obj", "file": "rooms/%s/%s.obj" % (rid, rid),
                     "mtl": "rooms/%s/%s.mtl" % (rid, rid)},
            "lods": [],
            "materials": [{"name": m, "textures": {"map_kd": "%s.png" % m},
                           "colour_map": "%s.png" % m, "normal_map": None,
                           "notes": ["synthetic test material"]}
                          for m in materials]}


def _write_bundle(out_dir, rooms_meta):
    """Write textures + manifest. Caller creates out_dir and the rooms first."""
    os.makedirs(os.path.join(out_dir, "textures"), exist_ok=True)
    write_png(os.path.join(out_dir, "textures", "iron.png"), (150, 150, 160), (100, 70))
    write_png(os.path.join(out_dir, "textures", "wood.png"), (150, 110, 70), (64, 64))
    man = {"format": "bw_visual_bundle", "version": 1, "project": "fake_harvest",
           "host": "synthetic", "rooms": rooms_meta}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    return out_dir


def make_fake_harvest(out_dir):
    """Main fake bundle: hall (4 defect tris) + barn (1 flipped tri) + silo (clean)."""
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    rooms = []

    # --- harvest_hall: 200 healthy + 4 defect tris on iron ---
    w = ObjWriter()
    w.grid_floor("iron", 0.0, 0.0, 10, 10)
    w.wall("wood", 0.0, 100.0)
    # defect 1: exact duplicate of the first iron tri
    first = [f for m, f in w.faces if m == "iron"][0]
    w.faces.append(("iron", first))
    # defect 2: reversed duplicate of the first iron tri
    w.faces.append(("iron", tuple(reversed(first))))
    # defect 3: degenerate, repeated vertex (a, a, b)
    a, b = first[0], first[1]
    w.faces.append(("iron", (a, a, b)))
    # defect 4: degenerate, three collinear distinct verts on the floor edge
    v1 = w.vert((200.0, 0.0, 0.0))
    v2 = w.vert((210.0, 0.0, 0.0))
    v3 = w.vert((220.0, 0.0, 0.0))
    t1 = w.tex((0.0, 0.0))
    n1 = w.norm((0.0, 0.0, 1.0))
    w.faces.append(("iron", ((v1, t1, n1), (v2, t1, n1), (v3, t1, n1))))
    rooms.append(_write_room(out_dir, "harvest_hall", w, ["iron", "wood"]))

    # --- harvest_barn: 24 iron tris, exactly one flipped ---
    w = ObjWriter()
    w.grid_floor("iron", 0.0, 0.0, 4, 3, flip_one=(1, 1))
    w.wall("wood", 0.0, 30.0)
    rooms.append(_write_room(out_dir, "harvest_barn", w, ["iron", "wood"]))

    # --- harvest_silo: clean control ---
    w = ObjWriter()
    w.quad("iron", [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0),
                    (10.0, 10.0, 0.0), (0.0, 10.0, 0.0)], (0.0, 0.0, 1.0))
    w.wall("wood", 0.0, 10.0)
    rooms.append(_write_room(out_dir, "harvest_silo", w, ["iron", "wood"]))

    return _write_bundle(out_dir, rooms)


def make_inverted_bundle(out_dir):
    """One room, every tri flipped: winding verdict INVERTED."""
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    w = ObjWriter()
    # 2x2 grid, all first-tris reversed by flipping every quad's winding
    nrm = (0.0, 0.0, 1.0)
    for iy in range(2):
        for ix in range(2):
            a = (ix * 10.0, iy * 10.0, 0.0)
            b = ((ix + 1) * 10.0, iy * 10.0, 0.0)
            c = ((ix + 1) * 10.0, (iy + 1) * 10.0, 0.0)
            d = (ix * 10.0, (iy + 1) * 10.0, 0.0)
            w.tri("iron", (a, c, b), nrm)
            w.tri("iron", (a, d, c), nrm,
                  ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0)))
    rooms = [_write_room(out_dir, "harvest_inverted", w, ["iron"])]
    return _write_bundle(out_dir, rooms)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--inverted", default=None)
    a = ap.parse_args()
    print("wrote %s" % make_fake_harvest(a.out))
    if a.inverted:
        print("wrote inverted %s" % make_inverted_bundle(a.inverted))
