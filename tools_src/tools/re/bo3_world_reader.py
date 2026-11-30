"""Read-only reader for our compiled BO3 worlds (share\\raw\\maps\\zm\\<map>.d3dbsp, IBSP version 0x5F).

Usage (paths as arguments, run with -I):
  py -3.15 -I bo3_world_reader.py info    <map.d3dbsp>
  py -3.15 -I bo3_world_reader.py export  <map.d3dbsp> <out dir>          # draw.obj, collision.obj, world.json
  py -3.15 -I bo3_world_reader.py compare <map.d3dbsp> <export whole_map .obj or rooms dir>

What the file holds (worked out from the bytes of zm_harvest_feast / zm_battlefront_*; the record sizes
fit every lump exactly, see docs\\real_geometry_roadmap.md section 11):
  header   'IBSP', u32 version 0x5F, u32 lump count, then (u32 id, u32 size) per lump; lump data
           follows the directory in that order, each padded to 4 bytes
  0x00 materials   72 B: name[64], u32 surface flags, u32 content flags
  0x04 planes      16 B: normal xyz, dist
  0x05 brush sides  8 B: (float axial distance | u32 plane index), u32 material. The first 6 sides of
                   every brush are axial in the order -x +x -y +y -z +z and hold min x, max x, ...
  0x06 / 0x07      u8 per side / u8 lists: side adjacency for collision edge walking (not needed)
  0x08 brushes      4 B: u16 side count, u16 material
  0x09 surfaces    28 B: u16 material @0, u32 first vertex @16, u16 vertex count @20, u16 index count
                   @22, u32 first index @24 (indices are relative to the first vertex)
  0x0A vertices    68 B: xyz, normal xyz, u32 colour, uv, lightmap uv, tangent xyz, binormal xyz
  0x0B indices      u16
  0x11 brush corner counts u8 per brush;  0x12 brush corners: float xyz (all brushes, in order)
  0x20 models      44 B: mins, maxs, u16 first surface, u16 surface count, u32, u32, u32 first brush,
                   u32 brush count (model 0 = the world; model N = the entity with "model" "*N")
  0x22 entities    the entity string
Unknown / not used here: 0x13 0x14 0x16 0x17 (cells, nodes, leafs), 0x18, 0x25, 0x37, 0x40, 0x44,
0x45, 0x49, 0x4d (lighting / probes / misc).

Reference: lump layout is the CoD4-family IBSP layout (public knowledge); C2M / Husky (GPL-3.0) give
the in-memory BO3 GfxWorld (float3 positions, 20-byte vertex data, 96-byte surfaces) and no BO3
collision; nothing is copied from them. All code here is ours. Files are only read.
"""
import argparse
import json
import math
import os
import re
import struct
import sys
from collections import Counter, defaultdict

CONTENTS_SOLID = 0x1
CONTENTS_PLAYERCLIP = 0x10000
CONTENTS_MONSTERCLIP = 0x20000
TOOL_NAMES = ("volume", "sun_volume", "volume_fpstool", "exposure_volume", "fog", "portal", "hint", "skip",
              "lightgrid_volume", "reflection_volume", "umbra_volume", "trigger")


class World:
    def __init__(self, path):
        with open(path, "rb") as fh:
            self.b = b = fh.read()
        if b[:4] != b"IBSP":
            raise ValueError("not an IBSP file")
        self.version, n = struct.unpack_from("<II", b, 4)
        pos, self.lumps = 12 + 8 * n, {}
        for i in range(n):
            lid, size = struct.unpack_from("<II", b, 12 + 8 * i)
            self.lumps[lid] = (pos, size)
            pos += (size + 3) & ~3
        if pos != len(b):
            raise ValueError("lump directory does not cover the file (0x%x of 0x%x)" % (pos, len(b)))
        self._read()

    def lump(self, lid):
        o, s = self.lumps.get(lid, (0, 0))
        return self.b[o:o + s]

    def _read(self):
        m = self.lump(0x00)
        self.materials = []
        for i in range(len(m) // 72):
            name = m[72 * i:72 * i + 64].split(b"\0")[0].decode("latin1")
            sf, cf = struct.unpack_from("<II", m, 72 * i + 64)
            self.materials.append(dict(name=name, surface_flags=sf, contents=cf))
        p = self.lump(0x04)
        self.planes = [struct.unpack_from("<4f", p, 16 * i) for i in range(len(p) // 16)]
        s = self.lump(0x05)
        self.sides_raw = [s[8 * i:8 * i + 8] for i in range(len(s) // 8)]
        br = self.lump(0x08)
        self.brushes = [struct.unpack_from("<HH", br, 4 * i) for i in range(len(br) // 4)]
        sf = self.lump(0x09)
        self.surfaces = []
        for i in range(len(sf) // 28):
            mat = struct.unpack_from("<H", sf, 28 * i)[0]
            fv, vc, ic, fi = struct.unpack_from("<IHHI", sf, 28 * i + 16)
            self.surfaces.append(dict(material=mat, first_vertex=fv, vertex_count=vc, index_count=ic, first_index=fi))
        v = self.lump(0x0A)
        self.verts = [struct.unpack_from("<3f3fI2f", v, 68 * i) for i in range(len(v) // 68)]
        ix = self.lump(0x0B)
        self.indices = struct.unpack_from("<%dH" % (len(ix) // 2), ix)
        cc = self.lump(0x11)
        self.corner_counts = list(cc)
        co = self.lump(0x12)
        self.corners = [struct.unpack_from("<3f", co, 12 * i) for i in range(len(co) // 12)]
        md = self.lump(0x20)
        self.models = []
        for i in range(len(md) // 44):
            f = struct.unpack_from("<6f", md, 44 * i)
            fs, ns = struct.unpack_from("<HH", md, 44 * i + 24)
            fb, nb = struct.unpack_from("<II", md, 44 * i + 36)
            self.models.append(dict(mins=f[:3], maxs=f[3:], first_surface=fs, surface_count=ns, first_brush=fb, brush_count=nb))
        self.entities = parse_entities(self.lump(0x22).decode("latin1"))

    # ---- draw geometry
    def draw_triangles(self, model=0):
        m = self.models[model]
        for si in range(m["first_surface"], m["first_surface"] + m["surface_count"]):
            s = self.surfaces[si]
            mat = self.materials[s["material"]]["name"]
            for t in range(s["index_count"] // 3):
                k = s["first_index"] + 3 * t
                tri = [self.verts[s["first_vertex"] + self.indices[k + j]] for j in range(3)]
                yield mat, tri

    # ---- collision
    def brush_planes(self, bi):
        """The brush's planes as (normal, dist, material), outward normals: n . p <= d inside."""
        first = self._side_starts()[bi]
        nsides = self.brushes[bi][0]
        out = []
        for k in range(nsides):
            raw = self.sides_raw[first + k]
            mat = struct.unpack_from("<I", raw, 4)[0]
            if k < 6:
                d = struct.unpack_from("<f", raw, 0)[0]
                axis, sign = k // 2, (-1.0 if k % 2 == 0 else 1.0)
                n = [0.0, 0.0, 0.0]
                n[axis] = sign
                out.append((tuple(n), sign * d, mat))
            else:
                pl = self.planes[struct.unpack_from("<I", raw, 0)[0]]
                out.append((pl[:3], pl[3], mat))
        return out

    def _side_starts(self):
        if not hasattr(self, "_starts"):
            acc, self._starts = 0, []
            for n, _ in self.brushes:
                self._starts.append(acc)
                acc += n
        return self._starts

    def brush_corner_list(self, bi):
        if not hasattr(self, "_cstarts"):
            acc, self._cstarts = 0, []
            for n in self.corner_counts:
                self._cstarts.append(acc)
                acc += n
        a = self._cstarts[bi]
        return self.corners[a:a + self.corner_counts[bi]]

    def brush_polygons(self, bi):
        """Each side's face polygon: a big quad on the plane clipped by every other plane (our code)."""
        planes = self.brush_planes(bi)
        polys = []
        for i, (n, d, mat) in enumerate(planes):
            poly = base_quad(n, d)
            for j, (n2, d2, _) in enumerate(planes):
                if j == i or not poly:
                    continue
                if dot(n, n2) > 1 - 1e-6 and abs(d - d2) < 1e-4:
                    if j < i:
                        poly = []
                    continue
                poly = clip(poly, n2, d2)
            if len(poly) >= 3:
                polys.append((mat, poly))
        return polys

    def brush_class(self, bi):
        mat = self.materials[self.brushes[bi][1]]
        name, c = mat["name"], mat["contents"]
        if name in TOOL_NAMES or name.startswith(("trigger", "volume")):
            return "tool"
        if name.startswith("sky"):
            return "sky"
        if name.startswith("clip"):
            return "clip"
        if c & CONTENTS_SOLID:
            return "solid"
        if c & (CONTENTS_PLAYERCLIP | CONTENTS_MONSTERCLIP):
            return "clip"
        return "other"

    def model_owner(self, model):
        if model == 0:
            return "world"
        for e in self.entities:
            if e.get("model") == "*%d" % model:
                return "%s %s" % (e.get("classname", "?"), e.get("targetname", e.get("script_noteworthy", "")))
        return "model %d" % model


def parse_entities(text):
    ents = []
    for block in re.findall(r"\{([^{}]*)\}", text):
        ents.append(dict(re.findall(r'"([^"]*)"\s+"([^"]*)"', block)))
    return ents


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def base_quad(n, d, size=65536.0):
    ax = max(range(3), key=lambda k: abs(n[k]))
    up = (0.0, 0.0, 1.0) if ax != 2 else (1.0, 0.0, 0.0)
    u = cross(up, n)
    lu = math.sqrt(dot(u, u))
    u = tuple(x / lu for x in u)
    v = cross(n, u)
    c = tuple(x * d for x in n)
    return [tuple(c[k] + size * (su * u[k] + sv * v[k]) for k in range(3)) for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def clip(poly, n, d, eps=1e-3):
    """Keep the part of a convex polygon with n . p <= d (Sutherland-Hodgman)."""
    out = []
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        da, db = dot(n, a) - d, dot(n, b) - d
        a_in, b_in = da <= eps, db <= eps
        if a_in:
            out.append(a)
        if a_in != b_in and abs(da - db) > 1e-12:
            t = da / (da - db)
            out.append(tuple(a[k] + t * (b[k] - a[k]) for k in range(3)))
    return out


def tri_area(a, b, c):
    x = cross(tuple(b[k] - a[k] for k in range(3)), tuple(c[k] - a[k] for k in range(3)))
    return 0.5 * math.sqrt(dot(x, x))


# ---- commands

def cmd_info(w):
    print("IBSP version 0x%x, %d lumps" % (w.version, len(w.lumps)))
    print("materials %d, surfaces %d, vertices %d, indices %d (%d triangles), brushes %d, sides %d, planes %d, corners %d, models %d, entities %d" % (
        len(w.materials), len(w.surfaces), len(w.verts), len(w.indices), len(w.indices) // 3, len(w.brushes),
        len(w.sides_raw), len(w.planes), len(w.corners), len(w.models), len(w.entities)))
    cls = Counter(w.brush_class(i) for i in range(len(w.brushes)))
    print("brush classes:", dict(cls))
    for i, m in enumerate(w.models):
        if i < 3 or m["brush_count"] or m["surface_count"]:
            print("  model %2d %-45s surfaces %4d brushes %4d" % (i, w.model_owner(i)[:45], m["surface_count"], m["brush_count"]))


def build(w):
    draw = defaultdict(list)          # material -> triangles (world model only)
    for mat, tri in w.draw_triangles(0):
        draw[mat].append([t[:3] for t in tri])
    coll = defaultdict(list)          # (owner, class) -> polygons
    check = dict(brushes=0, corners_matched=0, corners_total=0, worst=0.0, empty=0)
    for mi, m in enumerate(w.models):
        owner = w.model_owner(mi)
        for bi in range(m["first_brush"], m["first_brush"] + m["brush_count"]):
            polys = w.brush_polygons(bi)
            if not polys:
                check["empty"] += 1
                continue
            cls = w.brush_class(bi)
            coll[(owner, cls)].append((bi, polys))
            # independent check: our polygon corners vs the compiler's own corner list
            ours = {tuple(round(x, 1) for x in p) for _, poly in polys for p in poly}
            theirs = [tuple(round(x, 1) for x in c) for c in w.brush_corner_list(bi)]
            check["brushes"] += 1
            check["corners_total"] += len(theirs)
            for c in theirs:
                best = min(max(abs(c[k] - o[k]) for k in range(3)) for o in ours)
                check["worst"] = max(check["worst"], best)
                check["corners_matched"] += best <= 0.11
    return draw, coll, check


def write_obj(path, groups):
    with open(path, "w") as fh:
        vi = 1
        for name, faces in groups:
            fh.write("o %s\n" % re.sub(r"\s+", "_", name))
            for f in faces:
                for p in f:
                    fh.write("v %.4f %.4f %.4f\n" % p)
                fh.write("f %s\n" % " ".join(str(vi + k) for k in range(len(f))))
                vi += len(f)


def cmd_export(w, out):
    os.makedirs(out, exist_ok=True)
    draw, coll, check = build(w)
    write_obj(os.path.join(out, "draw.obj"), [("draw_" + m, tris) for m, tris in sorted(draw.items())])
    cgroups = []
    for (owner, cls), items in sorted(coll.items()):
        for bi, polys in items:
            cgroups.append(("%s_%s_b%d" % (cls, owner, bi), [p for _, p in polys]))
    write_obj(os.path.join(out, "collision.obj"), cgroups)
    summary = dict(
        version=w.version, lumps={"0x%02x" % k: v[1] for k, v in sorted(w.lumps.items())},
        draw_triangles={m: len(t) for m, t in sorted(draw.items())},
        draw_area={m: round(sum(tri_area(*t) for t in tris), 1) for m, tris in sorted(draw.items())},
        collision={"%s | %s" % k: dict(brushes=len(v), polygons=sum(len(p) for _, p in v)) for k, v in sorted(coll.items())},
        corner_check=check,
        bounds=dict(world_mins=w.models[0]["mins"], world_maxs=w.models[0]["maxs"]))
    with open(os.path.join(out, "world.json"), "w") as fh:
        json.dump(summary, fh, indent=1)
    print("draw: %d triangles in %d materials -> draw.obj" % (sum(len(t) for t in draw.values()), len(draw)))
    print("collision: %d brushes -> collision.obj  (%s)" % (sum(len(v) for v in coll.values()),
          ", ".join("%s %s: %d" % (k[0][:20], k[1], len(v)) for k, v in sorted(coll.items()) if k[0] == "world")))
    print("corner check: %d of %d compiler corners within 0.1 of ours (worst %.3f), %d brushes empty" % (
        check["corners_matched"], check["corners_total"], check["worst"], check["empty"]))


def read_obj_world(path):
    """Faces of the exporter's 'world' objects (brush faces from the .map) in an OBJ, as triangles."""
    files = []
    if os.path.isdir(path):
        for d, _, fs in os.walk(path):
            files += [os.path.join(d, f) for f in fs if f.endswith(".obj")]
    else:
        files = [path]
    tris = []
    for f in files:
        verts, take = [], False
        with open(f) as fh:
            for line in fh:
                if line.startswith("v "):
                    verts.append(tuple(float(x) for x in line.split()[1:4]))
                elif line.startswith("o "):
                    take = line.split()[1] == "world"
                elif line.startswith("f ") and take:
                    ids = [int(x.split("/")[0]) for x in line.split()[1:]]
                    ids = [i - 1 if i > 0 else len(verts) + i for i in ids]
                    for k in range(1, len(ids) - 1):
                        tris.append((verts[ids[0]], verts[ids[k]], verts[ids[k + 1]]))
    return tris


def point_in_tri(p, a, b, c, tol):
    n = cross(tuple(b[k] - a[k] for k in range(3)), tuple(c[k] - a[k] for k in range(3)))
    ln = math.sqrt(dot(n, n))
    if ln < 1e-9:
        return False
    n = tuple(x / ln for x in n)
    if abs(dot(n, tuple(p[k] - a[k] for k in range(3)))) > tol:
        return False
    for u, v in ((a, b), (b, c), (c, a)):
        e = cross(tuple(v[k] - u[k] for k in range(3)), tuple(p[k] - u[k] for k in range(3)))
        if dot(e, n) < -tol * math.sqrt(dot(tuple(v[k] - u[k] for k in range(3)), tuple(v[k] - u[k] for k in range(3)))):
            return False
    return True


def cmd_compare(w, ref):
    draw, coll, check = build(w)
    ref_tris = read_obj_world(ref)
    grid = defaultdict(list)
    cell = 256.0
    for t in ref_tris:
        lo = [min(p[k] for p in t) for k in range(3)]
        hi = [max(p[k] for p in t) for k in range(3)]
        for x in range(int(math.floor(lo[0] / cell)), int(math.floor(hi[0] / cell)) + 1):
            for y in range(int(math.floor(lo[1] / cell)), int(math.floor(hi[1] / cell)) + 1):
                grid[(x, y)].append(t)
    total = hit = 0
    miss_by_mat = Counter()
    area_total = area_hit = 0.0
    for mat, tris in draw.items():
        for t in tris:
            c = tuple(sum(p[k] for p in t) / 3 for k in range(3))
            cand = grid.get((int(math.floor(c[0] / cell)), int(math.floor(c[1] / cell))), [])
            ok = any(point_in_tri(c, *r, tol=0.5) for r in cand)
            a = tri_area(*t)
            total += 1
            area_total += a
            if ok:
                hit += 1
                area_hit += a
            else:
                miss_by_mat[mat] += 1
    ref_area = sum(tri_area(*t) for t in ref_tris)
    lo = [min(p[k] for t in ref_tris for p in t) for k in range(3)] if ref_tris else []
    hi = [max(p[k] for t in ref_tris for p in t) for k in range(3)] if ref_tris else []
    dlo = [min(p[k] for ts in draw.values() for t in ts for p in t) for k in range(3)]
    dhi = [max(p[k] for ts in draw.values() for t in ts for p in t) for k in range(3)]
    print("reference: %d world triangles from the exporter (.map brushes), area %.0f, bounds %s .. %s" % (len(ref_tris), ref_area, lo, hi))
    print("d3dbsp draw: %d triangles, area %.0f, bounds %s .. %s" % (total, area_total, dlo, dhi))
    print("d3dbsp triangles lying on an exporter brush face: %d of %d (%.1f%%), by area %.1f%%" % (
        hit, total, 100.0 * hit / max(total, 1), 100.0 * area_hit / max(area_total, 1e-9)))
    if miss_by_mat:
        print("  off-face by material:", dict(miss_by_mat.most_common(8)))
    print("corner check: %d of %d compiler corners within 0.1 of our clipped brush polygons (worst %.3f)" % (
        check["corners_matched"], check["corners_total"], check["worst"]))
    # reverse: every exporter brush face should lie on a collision polygon of a solid brush
    cgrid = defaultdict(list)
    for (owner, cls), items in coll.items():
        if cls != "solid":
            continue
        for _, polys in items:
            for _, poly in polys:
                for k in range(1, len(poly) - 1):
                    t = (poly[0], poly[k], poly[k + 1])
                    lo = [min(p[j] for p in t) for j in range(2)]
                    hi = [max(p[j] for p in t) for j in range(2)]
                    for x in range(int(math.floor(lo[0] / cell)), int(math.floor(hi[0] / cell)) + 1):
                        for y in range(int(math.floor(lo[1] / cell)), int(math.floor(hi[1] / cell)) + 1):
                            cgrid[(x, y)].append(t)
    on = 0
    for t in ref_tris:
        c = tuple(sum(p[k] for p in t) / 3 for k in range(3))
        cand = cgrid.get((int(math.floor(c[0] / cell)), int(math.floor(c[1] / cell))), [])
        on += any(point_in_tri(c, *r, tol=0.5) for r in cand)
    print("exporter brush faces lying on a solid collision polygon: %d of %d (%.1f%%)" % (on, len(ref_tris), 100.0 * on / max(len(ref_tris), 1)))
    clip_brushes = sum(len(v) for k, v in coll.items() if k[1] == "clip")
    print("collision only in the d3dbsp (not drawn, not in the exporter): %d clip brushes, %d sky brushes" % (
        clip_brushes, sum(len(v) for k, v in coll.items() if k[1] == "sky")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["info", "export", "compare"])
    ap.add_argument("bsp")
    ap.add_argument("arg", nargs="?")
    a = ap.parse_args()
    w = World(a.bsp)
    if a.cmd == "info":
        cmd_info(w)
    elif a.cmd == "export":
        cmd_export(w, a.arg)
    else:
        cmd_compare(w, a.arg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
