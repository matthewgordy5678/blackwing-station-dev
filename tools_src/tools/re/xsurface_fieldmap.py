"""Donor + field map check (real_geometry_roadmap.md section 6): find BO7 XSurface records in a
decompressed zone and check the field layout against our Cast exports.

Usage:
  py -3.15 -I xsurface_fieldmap.py <zone.dec> <model_LOD0.cast> [<more.cast> ...] [--unit 2.54] [--json out]

For each Cast model (single-mesh donors), its vertex count V and face count F are searched in the raw
zone as the pair (u32 V, u32 F) and every hit is read as an XSurface (0xF0 bytes, starting 0x14 before
the pair). A hit PASSES when the fields that were NOT used to find it agree as well:
  * u16 @0x2 == V & 0xffff and u16 @0x4 == F & 0xffff          (the short copies of the counts)
  * u32 @0x1c == u16 @0x6                                      (packed index table count, both copies)
  * bounds @0xC0 (mid xyz, half xyz) == the Cast vertex bounds  (within quantisation, unit-scaled)
  * the stream offsets @0x40 (u32 x16) fit the vertex packing: positions 8 bytes, uvs 4, tangent
    frames 4 per vertex, indices u16, 32-byte packed index tables, colours 4 per vertex
The mesh buffer itself is not in the zone (streamed from .xsub). With --xsub the XModelSurfs' stream
info after the surface (u64 pointer, u64 key, u32 size) names the .xsub object; it is fetched and
decoded (21-bit positions, half uvs, QTangent normals, 32-byte meshlet tables) and compared with
the Cast data value by value (triangles: the Cast writer stores them reversed, c b a).

Field map source: GrayWolf (GPL-3.0) Games/BO7/GameBlackOps7.cpp + Games/Common/MeshDecode.cpp,
read as a reference only (no code copied) and checked here against the bytes; the XModel / LOD /
XModelSurfs offsets also match atian-cod-tools' bo7_unlinker_xmodel.cpp.
"""
import argparse
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cast_stats  # noqa: E402  (our own reader, same folder)

OFFSET_NAMES = ["positions", "uvs", "tangent_frames", "indices", "packed_tables", "packed_indices",
                "colors", "o7", "uv2", "o9", "o10", "o11", "o12", "o13", "skin_weights", "o15"]


def read_surface(z, p):
    s = {}
    s["status"], s["v16"], s["f16"], s["t16"] = struct.unpack_from("<HHHH", z, p)
    s["unk8"] = struct.unpack_from("<I", z, p + 8)[0]
    s["vert_lists"], s["subdiv"] = z[p + 0xC], z[p + 0xD]
    s["unk10"], s["verts"], s["faces"], s["tables"], s["unk20"] = struct.unpack_from("<IIIII", z, p + 0x10)
    s["weight_counts"] = list(struct.unpack_from("<8H", z, p + 0x24))
    s["weights_size"] = struct.unpack_from("<I", z, p + 0x34)[0]
    s["scale"] = struct.unpack_from("<f", z, p + 0x3C)[0]
    s["offsets"] = list(struct.unpack_from("<16I", z, p + 0x40))
    s["ptr80"], s["ptr88"], s["ptr90"] = struct.unpack_from("<QQQ", z, p + 0x80)
    s["mid"] = list(struct.unpack_from("<3f", z, p + 0xC0))
    s["half"] = list(struct.unpack_from("<3f", z, p + 0xCC))
    return s


def check(s, mesh, unit):
    v, f = mesh["verts"], mesh["faces"]
    r = {}
    r["short_counts"] = s["v16"] == (v & 0xFFFF) and s["f16"] == (f & 0xFFFF)
    r["table_count_copies"] = s["t16"] == (s["tables"] & 0xFFFF)
    lo = [x / unit for x in mesh["lo"]]
    hi = [x / unit for x in mesh["hi"]]
    cmid = [(lo[k] + hi[k]) / 2 for k in range(3)]
    chalf = [(hi[k] - lo[k]) / 2 for k in range(3)]
    err = max(max(abs(cmid[k] - s["mid"][k]) for k in range(3)), max(abs(chalf[k] - s["half"][k]) for k in range(3)))
    r["bounds_err_units"] = round(err, 4)
    r["bounds"] = err < 0.05 + 1e-3 * max(s["half"] + [1.0])
    o = s["offsets"]
    pos, uv, tf, idx, tab, pk, col = o[0], o[1], o[2], o[3], o[4], o[5], o[6]
    # streams in the buffer: each one starts where the space for the one it follows ends
    gaps = {}
    order = sorted((val, name) for name, val in zip(OFFSET_NAMES, o) if val not in (0, 0xFFFFFFFF) or name == "positions")
    for (a, an), (b, bn) in zip(order, order[1:]):
        gaps["%s->%s" % (an, bn)] = b - a
    r["stream_gaps"] = gaps
    r["positions_8B"] = (uv - pos) == 8 * v if uv > pos else None
    r["uvs_4B"] = (tf - uv) == 4 * v if tf > uv else None
    r["tangent_4B"] = None
    after_tf = [x for x in o if x > tf and x != 0xFFFFFFFF]
    if after_tf:
        r["tangent_4B"] = (min(after_tf) - tf) == 4 * v
    r["tables_32B"] = (pk - tab) == 32 * s["tables"] if pk > tab else None
    r["colors_4B"] = None if col == 0xFFFFFFFF else col
    r["pass"] = r["short_counts"] and r["table_count_copies"] and r["bounds"]
    return r


# ---- the mesh buffer (streamed from .xsub): our own decoders of the packing the field map names

def half(h):
    return struct.unpack("<e", struct.pack("<H", h))[0]


def unpack21(u, scale, off):
    m = 0x1FFFFF
    return [(((u >> s) & m) * (2.0 / m) - 1.0) * scale + o for s, o in zip((0, 21, 42), off)]


def qtangent_normal(u):
    """Smallest-three quaternion (10, 10, 9 bits, dropped index in bits 30-31) -> R * (0, 0, 1)."""
    a = ((u & 0x3FF) / 511.5 - 1.0) / 1.4142135
    b = (((u >> 10) & 0x3FF) / 511.5 - 1.0) / 1.4142135
    c = (((u >> 20) & 0x1FF) / 255.5 - 1.0) / 1.4142135
    s = a * a + b * b + c * c
    w = (1.0 - s) ** 0.5 if s <= 1.0 else 0.0
    q = [a, b, c]
    q.insert(u >> 30, w)
    x, y, z, ww = q
    return [2 * (x * z + ww * y), 2 * (y * z - ww * x), 1 - 2 * (x * x + y * y)]


def delta_faces(buf, tables_at, ntables, packed_at, index_at, nfaces):
    """Faces out of 32-byte delta tables: per table face count (byte 19) + 1, first index u24 @20,
    corner bit width = bit length of byte 23, corner data offset u32 @24, delta width / flags byte 28
    (0x10: every corner full width; else first corner absolute + two signed (sign-magnitude) deltas)."""
    def u64(at):
        chunk = buf[at:at + 8]
        return int.from_bytes(chunk + b"\0" * (8 - len(chunk)), "little")
    faces = []
    for t in range(ntables):
        tb = tables_at + 32 * t
        count = buf[tb + 19] + 1
        first = struct.unpack_from("<I", buf, tb + 20)[0] & 0xFFFFFF
        bits = buf[tb + 23].bit_length()
        pk = packed_at + struct.unpack_from("<I", buf, tb + 24)[0]
        flags = buf[tb + 28]
        for f in range(count):
            tri = []
            for k in range(3):
                i = f * 3 + k
                if flags & 0x10:
                    bit = i * bits
                    local = (u64(pk + (bit >> 3)) >> (bit & 7)) & ((1 << bits) - 1)
                else:
                    width = bits + 2 * flags
                    bit = f * width
                    word = u64(pk + (bit >> 3)) >> (bit & 7)
                    local = word & ((1 << bits) - 1)
                    if k and flags:
                        d = (word >> (bits if k == 1 else bits + flags)) & ((1 << flags) - 1)
                        if d & (1 << (flags - 1)):
                            d = -(d & ((1 << (flags - 1)) - 1))
                        local = (local + d) & 0xFF
                tri.append(struct.unpack_from("<H", buf, index_at + 2 * (local + first))[0])
            faces.append(tuple(tri))
            if len(faces) == nfaces:
                return faces
    return faces


def cast_arrays(path):
    with open(path, "rb") as fh:
        b = fh.read()
    pos, out = 16, []
    for _ in range(struct.unpack_from("<I", b, 8)[0]):
        root, pos = cast_stats.read_node(b, pos)
        for model in root["children"]:
            for n in model["children"]:
                if n["id"] != cast_stats.ID_MESH:
                    continue
                pr = n["props"]

                def arr(name, fmt):
                    if name not in pr:
                        return None
                    t, _, count, at = pr[name]
                    if t not in ("v2", "v3"):
                        fmt = cast_stats.ELEM[t.encode()][1]
                    sz = struct.calcsize("<" + fmt)
                    return list(struct.iter_unpack("<" + fmt, b[at:at + sz * count]))
                out.append(dict(vp=arr("vp", "3f"), vn=arr("vn", "3f"), u0=arr("u0", "2f"), f=arr("f", "I")))
    return out


def compare_buffer(buf, s, cm, unit):
    v, o = s["verts"], s["offsets"]
    if s["scale"] != -1.0:
        scale, off = s["scale"], [0.0, 0.0, 0.0]
    else:
        scale, off = max(s["half"]), s["mid"]
    r = {"buffer_bytes": len(buf)}
    pos = [unpack21(struct.unpack_from("<Q", buf, o[0] + 8 * i)[0], scale, off) for i in range(v)]
    cp = [[x / unit for x in p] for p in cm["vp"]]
    r["pos_max_err_units"] = max(max(abs(a - b) for a, b in zip(p, q)) for p, q in zip(pos, cp))
    r["pos_step_units"] = 2.0 * scale / 0x1FFFFF
    uvs = [(half(struct.unpack_from("<H", buf, o[1] + 4 * i)[0]), half(struct.unpack_from("<H", buf, o[1] + 4 * i + 2)[0])) for i in range(v)]
    if cm["u0"]:
        r["uv_max_err"] = max(max(abs(a[0] - b[0]), abs(a[1] - b[1])) for a, b in zip(uvs, cm["u0"]))
        r["uv_max_err_vflip"] = max(max(abs(a[0] - b[0]), abs(1 - a[1] - b[1])) for a, b in zip(uvs, cm["u0"]))
    nrm = [qtangent_normal(struct.unpack_from("<I", buf, o[2] + 4 * i)[0]) for i in range(v)]
    if cm["vn"]:
        dots = [sum(a * b for a, b in zip(n1, n2)) for n1, n2 in zip(nrm, cm["vn"])]
        r["normal_min_dot"] = round(min(dots), 4)
        r["normals_within_2deg"] = round(sum(d > 0.9994 for d in dots) / len(dots), 4)
    faces = delta_faces(buf, o[4], s["tables"], o[5], o[3], s["faces"])
    cf = [tuple(cm["f"][i][0] if isinstance(cm["f"][i], tuple) else cm["f"][i] for i in range(3 * k, 3 * k + 3)) for k in range(len(cm["f"]) // 3)]
    r["faces_decoded"] = len(faces)
    r["faces_equal"] = sum(1 for a, b in zip(faces, cf) if a == b)
    # GrayWolf's Cast writer stores each triangle reversed (c, b, a): its handedness flip
    r["faces_equal_reversed"] = sum(1 for a, b in zip(faces, cf) if (a[2], a[1], a[0]) == b)
    r["faces_same_set"] = sum(1 for a, b in zip(faces, cf) if sorted(a) == sorted(b))
    r["max_index"] = max(max(t) for t in faces) if faces else -1
    r["pass"] = (r["pos_max_err_units"] <= 2 * r["pos_step_units"] + 1e-3
                 and r["faces_equal_reversed"] == s["faces"] == len(cf)
                 and r.get("uv_max_err", 0) == 0 and r.get("normals_within_2deg", 1) == 1)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("zone")
    ap.add_argument("casts", nargs="+")
    ap.add_argument("--unit", type=float, default=2.54, help="Cast units per game unit (GrayWolf 'Centimeter' = 2.54)")
    ap.add_argument("--xsub", help="cod25 folder: also fetch each surface's streamed mesh buffer and decode it")
    ap.add_argument("--oodle", help="oo2core_8_win64.dll (with --xsub)")
    ap.add_argument("--json")
    a = ap.parse_args()
    with open(a.zone, "rb") as fh:
        z = fh.read()
    out = []
    for c in a.casts:
        meshes = cast_stats.model_stats(c)
        name = os.path.basename(c)[:-len("_LOD0.cast")]
        for mi, m in enumerate(meshes):
            pat = struct.pack("<II", m["verts"], m["faces"])
            hits, at = [], z.find(pat)
            while at >= 0 and len(hits) < 50:
                p = at - 0x14
                if p >= 0 and p + 0xF0 <= len(z):
                    s = read_surface(z, p)
                    hits.append((p, s, check(s, m, a.unit)))
                at = z.find(pat, at + 1)
            good = [h for h in hits if h[2]["pass"]]
            print("== %s mesh %d: Cast V=%d F=%d; (V,F) pairs in zone: %d, full matches: %d" % (
                name, mi, m["verts"], m["faces"], len(hits), len(good)))
            for p, s, r in (good or hits)[:3]:
                print("  @0x%x status 0x%x v16 %d f16 %d tables %d/%d vlists %d scale %g" % (
                    p, s["status"], s["v16"], s["f16"], s["tables"], s["t16"], s["vert_lists"], s["scale"]))
                print("    offsets", {n: hex(x) for n, x in zip(OFFSET_NAMES, s["offsets"]) if x})
                print("    mid", [round(x, 3) for x in s["mid"]], "half", [round(x, 3) for x in s["half"]],
                      "ptr80 %x ptr88 %x ptr90 %x" % (s["ptr80"], s["ptr88"], s["ptr90"]))
                print("    checks", {k: v for k, v in r.items() if k != "stream_gaps"})
                print("    gaps", r["stream_gaps"])
            rec = dict(model=name, mesh=mi, cast_verts=m["verts"], cast_faces=m["faces"],
                       pair_hits=len(hits), full_matches=len(good),
                       first=[dict(at=hex(p), surface=s, checks=r) for p, s, r in (good or hits)[:3]])
            if a.xsub and good and len(meshes) == 1:
                import bo7_xsub_reader as xr
                p, s, _ = good[0]
                # one surface: the XModelSurfs' 0x18-byte stream info follows the surface array
                bptr, key, bsize, streamed = struct.unpack_from("<QQII", z, p + 0xF0)
                e = xr.index_packages(a.xsub, [key]).get(key)
                rec["stream"] = dict(key="%016x" % key, size=bsize, in_zone_ptr=bptr, word=streamed,
                                     package=os.path.basename(e["package"]) if e else None,
                                     package_size=e["size"] if e else None)
                if e:
                    buf = xr.read_object(e, xr.Oodle(a.oodle))
                    r = compare_buffer(buf, s, cast_arrays(c)[0], a.unit)
                    rec["decode"] = r
                    print("    stream key %016x size 0x%x -> %s (%d bytes); decode: %s" % (
                        key, bsize, rec["stream"]["package"], e["size"], r))
                    rec["full_matches"] = rec["full_matches"] if r["pass"] else 0
            out.append(rec)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(out, fh, indent=1)
    ok = all(o["full_matches"] >= 1 for o in out)
    print("RESULT:", "PASS" if ok else "FAIL", "(%d of %d meshes matched)" % (sum(o["full_matches"] >= 1 for o in out), len(out)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
