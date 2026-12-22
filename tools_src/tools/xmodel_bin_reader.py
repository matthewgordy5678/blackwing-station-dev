r"""xmodel_bin_reader.py (Claude 2, 2026-12-06): read a BO3 Mod Tools .XMODEL_BIN (export2bin's binary XMODEL_EXPORT)
into the same dict as semodel_reader.read(), so tools/bo3_viewmodel_glb.py can use e.g. the original BO2 Blundergat
that ships in the Mod Tools (model_export/black_ops_2/t6_wpn_zmb_blundergat).

Format (from GrayWolf's GPL writer/reader, E:/re_src/Kenshin9977_GrayWolf src/Core/Core/XBin.h + XMBExport.cpp, read only):
"*LZ4*" + uint32 payload size + one raw LZ4 block. The payload is one record per XMODEL_EXPORT line: a 2-byte tag
(CRC-16/CCITT of the keyword seeded with its value type), for some types 2 zero bytes, then the values.
Strings are NUL-terminated and padded to a multiple of 4. Pure Python; no install. Read-only.

Units: XMODEL_EXPORT is in inches; GrayWolf's SE/Cast exports are cm. read(..., to_cm=True) multiplies positions by 2.54
so parts from both sources share one space. Unknown tags stop the parse (fail closed) instead of being skipped.
"""
from __future__ import annotations

import math
import struct

INCH_TO_CM = 2.54


class XModelBinError(ValueError):
    pass


def lz4_block_decompress(src, size):
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        tok = src[i]
        i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = src[i]
                i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]
        i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0 or off > len(out):
            raise XModelBinError("LZ4 bad offset %d at %d" % (off, i))
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]
                i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - off
        if off >= ml:
            out += out[start:start + ml]
        else:
            for k in range(ml):
                out.append(out[start + k])
    if len(out) != size:
        raise XModelBinError("LZ4 size %d != header %d" % (len(out), size))
    return bytes(out)


def payload(path):
    with open(path, "rb") as fh:
        b = fh.read()
    if b[:5] != b"*LZ4*":
        raise XModelBinError("%s: not an export2bin file (magic %r)" % (path, b[:5]))
    size, = struct.unpack_from("<I", b, 5)
    return lz4_block_decompress(b[9:], size)


def _str(p, o):
    e = p.index(b"\0", o)
    s = p[o:e].decode("utf-8", "replace")
    ln = e - o + 1
    return s, o + ((ln + 3) & ~3)


def _n16(v):
    return v / 32767.0


def records(p):
    """yield (keyword, values) for every record; raises on an unknown tag"""
    o, n = 0, len(p)
    u16 = lambda off: struct.unpack_from("<H", p, off)[0]  # noqa: E731
    while o < n:
        tag = u16(o)
        if tag == 0xC355:                        # // comment: gap + string
            s, o = _str(p, o + 4)
            yield "COMMENT", s
        elif tag == 0x46C8:                      # MODEL (marker + gap)
            o += 4
            yield "MODEL", None
        elif tag in (0x24D1, 0x76BA, 0xDD9A, 0x62AF, 0xA1B2, 0xEA46):  # int16 blocks
            v, = struct.unpack_from("<h", p, o + 2)
            o += 4
            yield {0x24D1: "VERSION", 0x76BA: "NUMBONES", 0xDD9A: "BONE_INDEX", 0x62AF: "NUMOBJECTS", 0xA1B2: "NUMMATERIALS",
                   0xEA46: "NUMWEIGHTS"}[tag], v
        elif tag == 0xF099:                      # BONE index parent "name"
            idx, par = struct.unpack_from("<ii", p, o + 4)
            s, o = _str(p, o + 12)
            yield "BONE", (idx, par, s)
        elif tag in (0x9383, 0x1C56):            # OFFSET / SCALE: gap + 3 floats
            v = struct.unpack_from("<3f", p, o + 4)
            o += 16
            yield ("OFFSET" if tag == 0x9383 else "SCALE"), v
        elif tag in (0xDCFD, 0xCCDC, 0xFCBF, 0x89EC):  # X / Y / Z / NORMAL: 3 x int16 normalised
            v = tuple(_n16(x) for x in struct.unpack_from("<3h", p, o + 2))
            o += 8
            yield {0xDCFD: "X", 0xCCDC: "Y", 0xFCBF: "Z", 0x89EC: "NORMAL"}[tag], v
        elif tag in (0x950D, 0x8F03):            # NUMVERTS / VERT (uint16)
            v = u16(o + 2)
            o += 4
            yield ("NUMVERTS" if tag == 0x950D else "VERT"), v
        elif tag in (0x2AEC, 0xB097, 0xBE92, 0x7836):  # NUMVERTS32 / VERT32 / NUMFACES / NUMCOSMETICBONES: gap + uint32
            v, = struct.unpack_from("<I", p, o + 4)
            o += 8
            # NUMCOSMETICBONES (BO3 character heads/helmets): those bones follow as ordinary BONE records with continuing indices
            yield {0x2AEC: "NUMVERTS", 0xB097: "VERT", 0xBE92: "NUMFACES", 0x7836: "NUMCOSMETICBONES"}[tag], v
        elif tag == 0xF1AB:                      # WEIGHT int16 bone + float
            b_, w = struct.unpack_from("<hf", p, o + 2)
            o += 8
            yield "WEIGHT", (b_, w)
        elif tag == 0x562F:                      # TRI mesh(u8) material(u8)
            yield "TRI", (p[o + 2], p[o + 3])
            o += 4
        elif tag == 0x6DD8:                      # COLOR gap + 4 x u8
            yield "COLOR", tuple(x / 255.0 for x in p[o + 4:o + 8])
            o += 8
        elif tag == 0x1AD4:                      # UV uint16 number of layers + 2 floats for each; the first layer is the one that is used
            layers = u16(o + 2)                  # 12-22: was read as a layer number, so props with two layers (p7_shelf_metal_lab_01) stopped the reader
            if not 1 <= layers <= 8:
                raise XModelBinError("UV with %d layers at payload offset %d" % (layers, o))
            uv = struct.unpack_from("<2f", p, o + 4)
            o += 4 + 8 * layers
            yield "UV", (layers, uv)
        elif tag == 0x1FC2 and o + 8 <= n:       # NUMSBONES: a second list of bones (fxanim props) after the complete mesh; not needed, not read
            return
        elif tag == 0x87D4:                      # OBJECT int16 index + name
            idx, = struct.unpack_from("<h", p, o + 2)
            s, o = _str(p, o + 4)
            yield "OBJECT", (idx, s)
        elif tag == 0xA700:                      # MATERIAL int16 index + name + type + image
            idx, = struct.unpack_from("<h", p, o + 2)
            a, o = _str(p, o + 4)
            t, o = _str(p, o)
            c, o = _str(p, o)
            yield "MATERIAL", (idx, a, t, c)
        elif tag in (0x6DAB, 0x37FF, 0x4265, 0x317C, 0xE593):  # vec4 material params: gap + 4 floats
            o += 20
        elif tag in (0xC835, 0xFE0C, 0x7E24, 0x7D76, 0x83C7):  # vec2 material params
            o += 12
        elif tag == 0x5CD2:                      # float material param
            o += 8
        else:
            raise XModelBinError("unknown record tag 0x%04X at payload offset %d" % (tag, o))


def _q_from_rows(x, y, z):
    """bone rotation from the X/Y/Z rows (rows = the bone's axes in model space) -> quaternion (x, y, z, w)"""
    m00, m01, m02 = x
    m10, m11, m12 = y
    m20, m21, m22 = z
    # rows are axes => the rotation matrix R has these as columns
    r00, r01, r02 = m00, m10, m20
    r10, r11, r12 = m01, m11, m21
    r20, r21, r22 = m02, m12, m22
    t = r00 + r11 + r22
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        q = ((r21 - r12) / s, (r02 - r20) / s, (r10 - r01) / s, 0.25 * s)
    elif r00 > r11 and r00 > r22:
        s = math.sqrt(1.0 + r00 - r11 - r22) * 2
        q = (0.25 * s, (r01 + r10) / s, (r02 + r20) / s, (r21 - r12) / s)
    elif r11 > r22:
        s = math.sqrt(1.0 + r11 - r00 - r22) * 2
        q = ((r01 + r10) / s, 0.25 * s, (r12 + r21) / s, (r02 - r20) / s)
    else:
        s = math.sqrt(1.0 + r22 - r00 - r11) * 2
        q = ((r02 + r20) / s, (r12 + r21) / s, 0.25 * s, (r10 - r01) / s)
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def _qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _qrot(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx, ty, tz = 2 * (y * vz - z * vy), 2 * (z * vx - x * vz), 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx))


def read(path, meshes=True, to_cm=True):
    s = INCH_TO_CM if to_cm else 1.0
    p = payload(path)
    bones, verts, faces, objects, mats, version = [], [], [], {}, {}, None
    cur_bone = cur_vert = None
    tri = None
    tri_corner = None
    for kw, v in records(p):
        if kw == "VERSION":
            version = v
        elif kw == "BONE":
            idx, par, name = v
            if idx != len(bones):
                raise XModelBinError("bone %s out of order" % name)
            bones.append({"name": name, "parent": par})
        elif kw == "BONE_INDEX":
            cur_bone, cur_vert, tri = bones[v], None, None
        elif kw == "NUMVERTS":
            cur_bone = None
        elif kw == "OFFSET":
            if cur_vert is not None:
                cur_vert["pos"] = tuple(c * s for c in v)
            elif cur_bone is not None:
                cur_bone["world_pos"] = tuple(c * s for c in v)
        elif kw == "SCALE" and cur_bone is not None:
            cur_bone["scale"] = v
        elif kw in ("X", "Y", "Z") and cur_bone is not None:
            cur_bone[kw] = v
        elif kw == "VERT":
            if tri is None:  # vertex table
                if v != len(verts):
                    raise XModelBinError("vertex %d out of order" % v)
                cur_vert = {"weights": []}
                verts.append(cur_vert)
            else:            # face corner
                tri_corner = {"v": v}
                tri["c"].append(tri_corner)
        elif kw == "WEIGHT":
            cur_vert["weights"].append(v)
        elif kw == "NUMFACES":
            cur_vert = None
        elif kw == "TRI":
            tri = {"mesh": v[0], "mat": v[1], "c": []}
            faces.append(tri)
        elif kw == "NORMAL" and tri_corner is not None:
            tri_corner["n"] = v
        elif kw == "UV" and tri_corner is not None:
            tri_corner["uv"] = v[1]
        elif kw == "OBJECT":
            objects[v[0]] = v[1]
        elif kw == "MATERIAL":
            mats[v[0]] = {"name": v[1], "type": v[2], "image": v[3]}
    for b in bones:
        if not all(k in b for k in ("world_pos", "X", "Y", "Z")):
            raise XModelBinError("bone %s has no pose" % b["name"])
        b["world_rot"] = _q_from_rows(b.pop("X"), b.pop("Y"), b.pop("Z"))
    for i, b in enumerate(bones):
        if b["parent"] < 0:
            b["local_pos"], b["local_rot"] = b["world_pos"], b["world_rot"]
        else:
            pb = bones[b["parent"]]
            iq = (-pb["world_rot"][0], -pb["world_rot"][1], -pb["world_rot"][2], pb["world_rot"][3])
            d = tuple(a - c for a, c in zip(b["world_pos"], pb["world_pos"]))
            b["local_pos"] = _qrot(iq, d)
            b["local_rot"] = _qmul(iq, b["world_rot"])
    # split into one mesh per (OBJECT, MATERIAL): one object may mix materials (BO3 hellhound: body, head, teeth and eyes in
    # one object; before 2026-12-06 the whole object got its first face's material). Single-material objects keep their name.
    # A face corner carries its own normal/uv, so corners become vertices.
    out = []
    groups = sorted({(f["mesh"], f["mat"]) for f in faces})
    per_obj = {}
    for mi, _mt in groups:
        per_obj[mi] = per_obj.get(mi, 0) + 1
    for mi, mt in groups:
        fl = [f for f in faces if f["mesh"] == mi and f["mat"] == mt]
        mname = mats.get(mt, {}).get("name")
        base = objects.get(mi, "mesh%d" % mi)
        m = {"verts": 0, "faces": len(fl), "uv_layers": 1, "max_influence": 0, "object": base,
             "name": base if per_obj[mi] == 1 else "%s__%s" % (base, mname or mt), "material": mname}
        if meshes:
            pos, nrm, uvs, wts, idx = [], [], [], [], []
            key = {}
            for f in fl:
                if len(f["c"]) != 3:
                    raise XModelBinError("face with %d corners" % len(f["c"]))
                tri_idx = []
                for c in f["c"]:
                    k = (c["v"], c.get("n"), c.get("uv"))
                    if k not in key:
                        key[k] = len(pos)
                        vv = verts[c["v"]]
                        pos.append(vv["pos"])
                        nrm.append(c.get("n") or (0.0, 0.0, 1.0))
                        u = c.get("uv") or (0.0, 0.0)
                        uvs.append((u[0], u[1]))
                        wts.append([(bi, w) for bi, w in vv["weights"]] or [(0, 1.0)])
                    tri_idx.append(key[k])
                # export order is corner 3,1,2 (XMBExport); keep the file's order: the GLB check decides winding
                idx += tri_idx
            m.update(verts=len(pos), positions=pos, normals=nrm, uvs=uvs, weights=wts, indices=idx,
                     max_influence=max((len(w) for w in wts), default=0))
        else:
            m["verts"] = len({c["v"] for f in fl for c in f["c"]})
        out.append(m)
    return {"bones": bones, "meshes": out, "materials": mats, "version": version, "source": "xmodel_bin",
            "unit": "cm" if to_cm else "inch", "vertex_table": len(verts)}
