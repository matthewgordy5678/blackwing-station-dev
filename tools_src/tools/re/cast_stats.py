"""Read-only Cast (.cast) model statistics: per mesh vertex / face counts, bounds, material.

Usage:
  py -3.15 -I cast_stats.py <models dir or .cast file> [--top N] [--single] [--csv out.csv] [--json out.json]

Walks every *_LOD0.cast under the folder (GrayWolf exports: <model>\\<model>_LOD0.cast), parses the
node tree (Root > Model > Mesh / Material / Skeleton) and prints one row per model, ranked by the
largest bounding-box edge. --single keeps models with exactly one mesh (one material).

The Cast format (magic 'cast', nodes {u32 id, u32 size, u64 hash, u32 props, u32 children}, then
properties {u16 type, u16 name length, u32 count, name, data}) is from the public Cast README by
dtzxporter (MIT, see THIRD_PARTY.md); this parser is our own code.
"""
import argparse
import csv
import json
import os
import struct
import sys

ID_ROOT, ID_MODEL, ID_MESH, ID_MATERIAL = 0x746F6F72, 0x6C646F6D, 0x6873656D, 0x6C74616D
ELEM = {b"b": (1, "B"), b"h": (2, "H"), b"i": (4, "I"), b"l": (8, "Q"), b"f": (4, "f"),
        b"d": (8, "d"), b"v2": (8, "2f"), b"v3": (12, "3f"), b"v4": (16, "4f")}


def read_node(b, pos):
    nid, size, nhash, nprops, nchild = struct.unpack_from("<IIQII", b, pos)
    end = pos + size
    p = pos + 24
    props = {}
    for _ in range(nprops):
        ptype, nlen, count = struct.unpack_from("<HHI", b, p)
        p += 8
        name = b[p:p + nlen].decode("utf-8", "replace")
        p += nlen
        # one-letter types are 'b' 0x0062; two-letter ones are stored as ('v' << 8 | '3')
        tcode = struct.pack(">H", ptype).lstrip(b"\0") if ptype > 0xFF else bytes([ptype])
        if tcode == b"s":
            z = b.index(b"\0", p)
            props[name] = ("s", b[p:z].decode("utf-8", "replace"), 1, p)
            p = z + 1
            continue
        esize, _ = ELEM[tcode]
        props[name] = (tcode.decode(), None, count, p)
        p += esize * count
    children = []
    for _ in range(nchild):
        c, p = read_node(b, p)
        children.append(c)
    return dict(id=nid, hash=nhash, props=props, children=children), end


def vec3s(b, prop):
    _, _, count, at = prop
    return struct.iter_unpack("<3f", b[at:at + 12 * count])


def model_stats(path):
    with open(path, "rb") as fh:
        b = fh.read()
    if b[:4] != b"cast":
        raise ValueError("not a cast file")
    roots = struct.unpack_from("<I", b, 8)[0]
    pos, meshes, materials = 16, [], {}
    for _ in range(roots):
        root, pos = read_node(b, pos)
        for model in root["children"]:
            if model["id"] != ID_MODEL:
                continue
            for n in model["children"]:
                if n["id"] == ID_MATERIAL:
                    nm = n["props"].get("n")
                    materials[n["hash"]] = nm[1] if nm else "%x" % n["hash"]
            for n in model["children"]:
                if n["id"] != ID_MESH:
                    continue
                vp, f = n["props"].get("vp"), n["props"].get("f")
                lo, hi = [1e30] * 3, [-1e30] * 3
                for v in vec3s(b, vp):
                    for k in range(3):
                        lo[k] = min(lo[k], v[k])
                        hi[k] = max(hi[k], v[k])
                mat = n["props"].get("m")
                mhash = struct.unpack_from("<Q", b, mat[3])[0] if mat else 0
                meshes.append(dict(name=n["props"]["n"][1] if "n" in n["props"] else "",
                                   verts=vp[2], faces=f[2] // 3, face_type=f[0],
                                   lo=lo, hi=hi, material=materials.get(mhash, "%x" % mhash)))
    return meshes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--single", action="store_true")
    ap.add_argument("--csv")
    ap.add_argument("--json")
    a = ap.parse_args()
    files = []
    if os.path.isfile(a.src):
        files = [a.src]
    else:
        for d, _, fs in os.walk(a.src):
            files += [os.path.join(d, f) for f in fs if f.endswith("_LOD0.cast")]
    rows = []
    for f in files:
        try:
            ms = model_stats(f)
        except Exception as e:  # noqa: BLE001 - report and go on
            print("skip %s: %s" % (f, e), file=sys.stderr)
            continue
        if not ms:
            continue
        lo = [min(m["lo"][k] for m in ms) for k in range(3)]
        hi = [max(m["hi"][k] for m in ms) for k in range(3)]
        size = [hi[k] - lo[k] for k in range(3)]
        rows.append(dict(model=os.path.basename(f)[:-len("_LOD0.cast")], meshes=len(ms),
                         verts=sum(m["verts"] for m in ms), faces=sum(m["faces"] for m in ms),
                         size=[round(s, 2) for s in size], lo=[round(x, 3) for x in lo],
                         hi=[round(x, 3) for x in hi], max_edge=round(max(size), 2),
                         per_mesh=[(m["verts"], m["faces"], m["material"]) for m in ms], path=f))
    if a.single:
        rows = [r for r in rows if r["meshes"] == 1]
    rows.sort(key=lambda r: -r["max_edge"])
    for r in rows[:a.top]:
        print("%-60s meshes %d  verts %6d  faces %6d  size %s" % (r["model"], r["meshes"], r["verts"], r["faces"], r["size"]))
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["model", "meshes", "verts", "faces", "sx", "sy", "sz", "per_mesh"])
            for r in rows:
                w.writerow([r["model"], r["meshes"], r["verts"], r["faces"], *r["size"],
                            " ".join("%d/%d" % (v, f) for v, f, _ in r["per_mesh"])])
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(rows, fh, indent=1)
    print("%d models" % len(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
