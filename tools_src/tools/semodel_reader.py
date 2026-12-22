"""semodel_reader.py - read-only SEModel (v1) reader: skeleton (hierarchy + bind pose) and meshes (Claude 2, 2026-12-06).

SEModel is the open model export format (DTZxPorter SE formats) that the installed GrayWolf writes with
`disk-export ... --type model --model-format semodel`. Used with tools/seanim_reader.py to rebuild an original
BO3 viewmodel (hands + gun) for offline/standalone playback (GLB). Reads only; writes nothing into game folders.

Quaternions are (x, y, z, w). Units are the exporter's (CoD inches); no scale is applied here (Gauty's 32x map
scale is a separate, untouched pipeline step).
"""
from __future__ import annotations

import struct

P_BONE, P_MESH, P_MAT = 1, 2, 4
B_WORLD, B_LOCAL, B_SCALE = 1, 2, 4
M_UV, M_NORMAL, M_COLOR, M_WEIGHT = 1, 2, 4, 8


class SEModelError(ValueError):
    pass


def _cstr(b, o):
    e = b.find(b"\0", o)
    if e < 0:
        raise SEModelError("unterminated string at %d" % o)
    return b[o:e].decode("utf-8", "replace"), e + 1


def _w(n):
    return "B" if n <= 0xFF else ("H" if n <= 0xFFFF else "I")


def read(path: str, meshes: bool = True) -> dict:
    with open(path, "rb") as fh:
        b = fh.read()
    if b[:7] != b"SEModel":
        raise SEModelError("not an SEModel file: %s" % path)
    try:
        ver, _hs = struct.unpack_from("<HH", b, 7)
        present, bflags, mflags = b[11], b[12], b[13]
        nbones, nmesh, nmat = struct.unpack_from("<III", b, 14)
        o = 26 + 3  # 3 reserved bytes
        if ver != 1:
            raise SEModelError("unsupported SEModel version %d" % ver)
        names = []
        if present & P_BONE:
            for _ in range(nbones):
                n, o = _cstr(b, o)
                names.append(n)
        bones = []
        if present & P_BONE:
            for i in range(nbones):
                o += 1  # bone flags
                parent, = struct.unpack_from("<i", b, o)
                o += 4
                bone = {"name": names[i], "parent": parent}
                if bflags & B_WORLD:
                    bone["world_pos"] = struct.unpack_from("<3f", b, o); o += 12
                    bone["world_rot"] = struct.unpack_from("<4f", b, o); o += 16
                if bflags & B_LOCAL:
                    bone["local_pos"] = struct.unpack_from("<3f", b, o); o += 12
                    bone["local_rot"] = struct.unpack_from("<4f", b, o); o += 16
                if bflags & B_SCALE:
                    bone["scale"] = struct.unpack_from("<3f", b, o); o += 12
                if not (-1 <= parent < nbones) or parent == i:
                    raise SEModelError("bone %s has invalid parent %d" % (names[i], parent))
                bones.append(bone)
        out_meshes = []
        if present & P_MESH:
            bw = _w(nbones)
            bws = struct.calcsize(bw)
            for _ in range(nmesh):
                o += 1  # mesh flags
                layers, infl = b[o], b[o + 1]
                o += 2
                nv, nf = struct.unpack_from("<II", b, o)
                o += 8
                m = {"verts": nv, "faces": nf, "uv_layers": layers, "max_influence": infl}
                pos_off = o
                o += nv * 12
                uv_off = o
                if mflags & M_UV:
                    o += nv * 8 * layers
                nrm_off = o
                if mflags & M_NORMAL:
                    o += nv * 12
                if mflags & M_COLOR:
                    o += nv * 4
                w_off = o
                if mflags & M_WEIGHT:
                    o += nv * infl * (bws + 4)
                fw = _w(nv)
                f_off = o
                o += nf * 3 * struct.calcsize(fw)
                m["materials"] = list(struct.unpack_from("<%di" % layers, b, o)) if layers else []
                o += 4 * layers
                if meshes:
                    m["positions"] = [struct.unpack_from("<3f", b, pos_off + 12 * k) for k in range(nv)]
                    m["normals"] = ([struct.unpack_from("<3f", b, nrm_off + 12 * k) for k in range(nv)]
                                    if mflags & M_NORMAL else None)
                    m["uvs"] = ([struct.unpack_from("<2f", b, uv_off + 8 * k) for k in range(nv)]
                                if (mflags & M_UV) and layers else None)
                    if mflags & M_WEIGHT:
                        ws, q = [], w_off
                        for _k in range(nv):
                            vw = []
                            for _j in range(infl):
                                bi, = struct.unpack_from("<" + bw, b, q)
                                wt, = struct.unpack_from("<f", b, q + bws)
                                q += bws + 4
                                vw.append((bi, wt))
                            ws.append(vw)
                        m["weights"] = ws
                    else:
                        m["weights"] = None
                    fs = struct.calcsize(fw)
                    m["indices"] = list(struct.unpack_from("<%d%s" % (nf * 3, fw), b, f_off)) if nf else []
                    if m["indices"] and max(m["indices"]) >= nv:
                        raise SEModelError("face index out of range")
                out_meshes.append(m)
        mats, files = [], []
        if present & P_MAT:
            for _ in range(nmat):
                n, o = _cstr(b, o)
                mats.append(n)
                if o < len(b) and b[o] == 1:  # "simple" material: diffuse, normal and specular picture names follow
                    pics, o = [], o + 1
                    for _k in range(3):
                        t, o = _cstr(b, o)
                        pics.append(t)
                    files.append(dict(zip(("diffuse", "normal", "specular"), pics)))
                else:
                    break  # another kind of block: its size is not known
    except struct.error as e:
        raise SEModelError("truncated or malformed: %s" % e) from e
    return {"version": ver, "bones": bones, "meshes": out_meshes, "materials": mats, "material_files": files,
            "bone_flags": bflags, "mesh_flags": mflags, "file_bytes": len(b)}
