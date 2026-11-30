"""Read-only reader for Havok 2014 binary tagfiles (magic CAB00D1E D011FACE, 'hk_2014.2.0-r1'):
our BO3 navmeshes (share\\raw\\maps\\zm\\<map>_navmesh.hkt).

Usage:
  py -3.15 -I hkt_tagfile_reader.py classes <file.hkt>            # the class definitions it carries
  py -3.15 -I hkt_tagfile_reader.py dump    <file.hkt> [--depth N]  # every object (short arrays)
  py -3.15 -I hkt_tagfile_reader.py navmesh <file.hkt> [--obj out.obj] [--json out.json]

Format (worked out on our files; the reader must end exactly on the end tag at the end of the file,
which it checks):
  varint  first byte: bit 0 sign, bits 1-6 value, bit 7 more; next bytes 7 bits each (zig-zag style)
  string  varint n: n > 0 -> n bytes (remembered); n <= 0 -> the remembered string -n
          (string 0 = "", 1 = none)
  tags    1 file info (varint version, string SDK, then a u32 in version 5), 2 class, 3 object,
          4 object (remembered), 5 back reference, 6 null object, 7 end
  class   string name, varint version, varint parent class index, varint member count, then per
          member: string name, type; a type is varint t: t & 0xF basic (0 void, 1 byte, 2 int, 3 real,
          4 vec4, 5 vec8, 6 vec12, 7 vec16, 8 object, 9 struct, 10 cstring), 0x10 array, 0x20 tuple
          (+ varint count); object / struct are followed by the class name (string)
  object  varint class index, then a bitmap of which members (parents' first) are present, then
          each present member's value; arrays are varint count + elements; arrays of structs are
          stored column by column (one bitmap for the struct, then each present member for all
          elements); int arrays carry a varint width code first
Reference: none of the eight cloned sources reads this format (HavokLib: "doesn't support loading
tagfiles"; GrayWolf's HavokTagfile reads the newer TAG0). This is our own reader.
"""
import argparse
import json
import struct
import sys

T_VOID, T_BYTE, T_INT, T_REAL, T_VEC4, T_VEC8, T_VEC12, T_VEC16, T_OBJECT, T_STRUCT, T_CSTRING = range(11)
T_ARRAY, T_TUPLE = 0x10, 0x20
VEC_FLOATS = {T_VEC4: 4, T_VEC8: 8, T_VEC12: 12, T_VEC16: 16}


MAGIC = bytes.fromhex("1e0db0cacefa11d0")


class Reader:
    def __init__(self, b, start=0):
        if b[start:start + 8] != MAGIC:
            raise ValueError("not a Havok binary tagfile at 0x%x" % start)
        self.b, self.p, self.start = b, start + 8, start
        self.strings = ["", None]
        self.classes = [None]
        self.objects = []          # (class name, fields) in file order
        self.remembered = [None]   # object table for references
        self.version = self.sdk = None

    # -- primitives
    def byte(self):
        v = self.b[self.p]
        self.p += 1
        return v

    def varint(self):
        c = self.byte()
        neg, v, shift = c & 1, (c >> 1) & 0x3F, 6
        while c & 0x80:
            c = self.byte()
            v |= (c & 0x7F) << shift
            shift += 7
        return -v if neg else v

    def string(self):
        n = self.varint()
        if n > 0:
            s = self.b[self.p:self.p + n].decode("latin1")
            self.p += n
            self.strings.append(s)
            return s
        return self.strings[-n]

    def floats(self, k):
        v = struct.unpack_from("<%df" % k, self.b, self.p)
        self.p += 4 * k
        return v

    # -- types
    def read_type(self):
        t = self.varint()
        typ = dict(base=t & 0xF, array=bool(t & T_ARRAY), tuple=0, cls=None)
        if t & T_TUPLE:
            typ["tuple"] = self.varint()
        if typ["base"] in (T_OBJECT, T_STRUCT):
            typ["cls"] = self.string()
        return typ

    def read_class(self):
        name = self.string()
        version = self.varint()
        parent = self.varint()
        n = self.varint()
        members = [(self.string(), self.read_type()) for _ in range(n)]
        self.classes.append(dict(name=name, version=version, parent=parent, members=members))

    def all_members(self, ci):
        c = self.classes[ci]
        out = self.all_members(c["parent"]) if c["parent"] else []
        return out + c["members"]

    def class_index(self, name):
        for i, c in enumerate(self.classes):
            if c and c["name"] == name:
                return i
        raise KeyError(name)

    def bitmap(self, n):
        nb = (n + 7) // 8
        bits = self.b[self.p:self.p + nb]
        self.p += nb
        return [bool(bits[i >> 3] & (1 << (i & 7))) for i in range(n)]

    # -- values
    def value(self, typ):
        if typ["tuple"]:
            return self.items(typ, typ["tuple"])
        if typ["array"]:
            n = self.varint()
            return self.items(typ, n)
        b = typ["base"]
        if b == T_BYTE:
            return self.byte()
        if b == T_INT:
            return self.varint()
        if b == T_REAL:
            return self.floats(1)[0]
        if b in VEC_FLOATS:
            return self.floats(VEC_FLOATS[b])
        if b == T_OBJECT:
            return ("ref", self.varint())
        if b == T_STRUCT:
            return self.struct(self.class_index(typ["cls"]))
        if b == T_CSTRING:
            return self.string()
        if b == T_VOID:
            return None
        raise ValueError("type %r at 0x%x" % (typ, self.p))

    def items(self, typ, n):
        b = typ["base"]
        if n == 0:
            return []
        if b == T_BYTE:
            v = list(self.b[self.p:self.p + n])
            self.p += n
            return v
        if b == T_INT:
            self.varint()   # every int run (an array, or a struct array's column) has a width code first
            return [self.varint() for _ in range(n)]
        if b == T_REAL:
            return list(self.floats(n))
        if b in VEC_FLOATS:
            # arrays of vectors: a varint with the floats stored per element first (vec4: often 3)
            k = self.varint()
            f = self.floats(k * n)
            pad = (0.0,) * (VEC_FLOATS[b] - k)
            return [tuple(f[i * k:(i + 1) * k]) + pad for i in range(n)]
        if b == T_OBJECT:
            return [("ref", self.varint()) for _ in range(n)]
        if b == T_CSTRING:
            return [self.string() for _ in range(n)]
        if b == T_STRUCT:
            ci = self.class_index(typ["cls"])
            mem = self.all_members(ci)
            present = self.bitmap(len(mem))
            rows = [dict() for _ in range(n)]
            for (mname, mtyp), here in zip(mem, present):
                if not here:
                    continue
                col = self.items(dict(mtyp, array=mtyp["array"]), n) if not mtyp["array"] and not mtyp["tuple"] else [self.value(mtyp) for _ in range(n)]
                for r, v in zip(rows, col):
                    r[mname] = v
            return rows
        raise ValueError("array of type %r at 0x%x" % (typ, self.p))

    def struct(self, ci):
        mem = self.all_members(ci)
        present = self.bitmap(len(mem))
        out = {}
        for (mname, mtyp), here in zip(mem, present):
            if here:
                out[mname] = self.value(mtyp)
        return out

    # -- the file
    def read(self):
        while self.p < len(self.b):
            tag = self.varint()
            if tag == 1:
                self.version = self.varint()
                self.sdk = self.string()
                if self.version >= 5:
                    self.p += 4
            elif tag == 2:
                self.read_class()
            elif tag in (3, 4):
                ci = self.varint()
                fields = self.struct(ci)
                self.objects.append((self.classes[ci]["name"], fields))
                if tag == 4:
                    self.remembered.append(len(self.objects) - 1)
            elif tag == 5:
                self.varint()
            elif tag == 6:
                pass
            elif tag == 7:
                return True
            else:
                raise ValueError("unknown tag %d at 0x%x" % (tag, self.p))
        return False


def read_all(b):
    """BO3's .hkt holds several tagfiles back to back; each must end on its end tag, the next one's
    magic right after it, the last one at the end of the file."""
    parts, p = [], 0
    while p < len(b):
        r = Reader(b, p)
        if not r.read():
            raise ValueError("tagfile at 0x%x has no end tag" % p)
        parts.append(r)
        p = r.p
        if p < len(b) and b[p:p + 8] != MAGIC:
            raise ValueError("bytes after the tagfile at 0x%x are not another tagfile" % p)
    return parts


def type_str(t):
    names = ["void", "byte", "int", "real", "vec4", "vec8", "vec12", "vec16", "object", "struct", "cstring"]
    s = names[t["base"]] + ("<%s>" % t["cls"] if t["cls"] else "")
    if t["tuple"]:
        s += "[%d]" % t["tuple"]
    if t["array"]:
        s += "[]"
    return s


def short(v, depth):
    if isinstance(v, list):
        if len(v) > 4:
            return "[%d items: %s ...]" % (len(v), ", ".join(short(x, depth - 1) for x in v[:2]))
        return "[%s]" % ", ".join(short(x, depth - 1) for x in v)
    if isinstance(v, dict):
        if depth <= 0:
            return "{...}"
        return "{%s}" % ", ".join("%s: %s" % (k, short(x, depth - 1)) for k, x in v.items())
    if isinstance(v, float):
        return "%g" % v
    if isinstance(v, tuple) and v and isinstance(v[0], float):
        return "(%s)" % ", ".join("%g" % x for x in v)
    return repr(v)


def navmesh(r):
    nm = [f for n, f in r.objects if n == "hkaiNavMesh"]
    if not nm:
        raise ValueError("no hkaiNavMesh object")
    m = nm[0]
    verts = [tuple(v[:3]) for v in m.get("vertices", [])]
    edges, faces = m.get("edges", []), m.get("faces", [])
    polys = []
    for f in faces:
        s, n = f.get("startEdgeIndex", 0), f.get("numEdges", 0)
        polys.append([edges[s + k].get("a", 0) for k in range(n)])
    return m, verts, edges, faces, polys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["classes", "dump", "navmesh"])
    ap.add_argument("hkt")
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--obj")
    ap.add_argument("--json")
    ap.add_argument("--scale", type=float, default=1 / 0.0254, help="navmesh metres -> BO3 inches")
    ap.add_argument("--bsp", help="the map's .d3dbsp: check the walkable faces against its brushes")
    a = ap.parse_args()
    with open(a.hkt, "rb") as fh:
        data = fh.read()
    parts = read_all(data)
    ok = parts[-1].p == len(data)
    for r in parts:
        print("tagfile @0x%05x..0x%05x version %s, sdk %s, %d classes, objects: %s" % (
            r.start, r.p, r.version, r.sdk, len(r.classes) - 1, ", ".join(n for n, _ in r.objects)))
    print("read to the end of the file: %s (0x%x of 0x%x)" % (ok, parts[-1].p, len(data)))
    if a.cmd == "classes":
        for r in parts:
            for i, c in enumerate(r.classes[1:], 1):
                print("%3d %s v%d parent %d" % (i, c["name"], c["version"], c["parent"]))
                for mn, mt in c["members"]:
                    print("        %-32s %s" % (mn, type_str(mt)))
    elif a.cmd == "dump":
        for r in parts:
            for n, f in r.objects:
                print("== %s" % n)
                for k, v in f.items():
                    print("   %-30s %s" % (k, short(v, a.depth)))
    else:
        r = next(p for p in parts if any(n == "hkaiNavMesh" for n, _ in p.objects))
        m, verts, edges, faces, polys = navmesh(r)
        verts = [tuple(x * a.scale for x in v) for v in verts]
        lo = [min(v[k] for v in verts) for k in range(3)]
        hi = [max(v[k] for v in verts) for k in range(3)]
        sizes = {}
        for p in polys:
            sizes[len(p)] = sizes.get(len(p), 0) + 1
        bad = sum(1 for p in polys if any(i < 0 or i >= len(verts) for i in p))
        linked = sum(1 for e in edges if e.get("oppositeFace", -1) not in (-1, 0xFFFFFFFF) and e.get("oppositeFace", -1) >= 0)
        print("navmesh: %d vertices, %d edges (%d with a neighbour face), %d faces, polygon sizes %s, bad indices %d" % (
            len(verts), len(edges), linked, len(faces), dict(sorted(sizes.items())), bad))
        print("bounds %s .. %s" % ([round(x, 1) for x in lo], [round(x, 1) for x in hi]))
        if a.obj:
            with open(a.obj, "w") as fh:
                for v in verts:
                    fh.write("v %.3f %.3f %.3f\n" % v)
                for p in polys:
                    fh.write("f %s\n" % " ".join(str(i + 1) for i in p))
        area = 0.0
        for p in polys:
            for k in range(1, len(p) - 1):
                a0, b0, c0 = verts[p[0]], verts[p[k]], verts[p[k + 1]]
                area += 0.5 * abs((b0[0] - a0[0]) * (c0[1] - a0[1]) - (c0[0] - a0[0]) * (b0[1] - a0[1]))
        print("walkable area %.0f sq units (%.0f sq ft)" % (area, area / 144.0))
        if a.bsp:
            check_against_bsp(a.bsp, verts, polys)
        if a.json:
            with open(a.json, "w") as fh:
                json.dump(dict(units="BO3 inches (navmesh metres x %.4f)" % a.scale, vertices=verts, faces=polys,
                               face_data=m.get("faceData", []), face_data_striding=m.get("faceDataStriding"),
                               bounds=[lo, hi]), fh)
    return 0 if ok else 1


def check_against_bsp(bsp, verts, polys):
    """Each walkable face's centroid: outside every solid / clip brush of the compiled world, and
    standing on something (a brush top or a draw triangle within 24 units below)."""
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bo3_world_reader as bw
    w = bw.World(bsp)
    boxes = []
    for bi in range(w.models[0]["first_brush"], w.models[0]["first_brush"] + w.models[0]["brush_count"]):
        if w.brush_class(bi) in ("solid", "clip"):
            boxes.append(w.brush_planes(bi))
    tops = []
    for planes in boxes:
        # top z of an (axial-sided) brush, and its xy extent
        tops.append((-planes[0][1], planes[1][1], -planes[2][1], planes[3][1], -planes[4][1], planes[5][1], planes))
    inside = standing = 0
    for p in polys:
        c = tuple(sum(verts[i][k] for i in p) / len(p) for k in range(3))
        q = (c[0], c[1], c[2] + 8.0)
        if any(all(bw.dot(n, q) <= d - 0.5 for n, d, _ in planes) for *_, planes in tops):
            inside += 1
        if any(x0 <= c[0] <= x1 and y0 <= c[1] <= y1 and -24 <= c[2] - z1 <= 4 for x0, x1, y0, y1, z0, z1, _ in tops):
            standing += 1
    print("vs %s: %d of %d walkable faces have their centroid inside a solid/clip brush; %d stand on a brush top" % (
        os.path.basename(bsp), inside, len(polys), standing))


if __name__ == "__main__":
    sys.exit(main())
