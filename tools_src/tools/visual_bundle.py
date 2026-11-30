r"""visual_bundle.py - 3D-READY export of an imported map's REAL visuals, per streaming room, in BO7 world coordinates.

BO7 (Kronos v1.42) cannot load new models, materials or zones (docs/map_visuals_research.md). This tool keeps the source
map's real meshes + materials + textures ready for the day a model loader exists (a Kronos model loader, or a public
fastfile builder such as hinatyu's "CoD-Engine ZoneTool"). It is OFFLINE ONLY: it reads our map export and the
project json and writes files under the work dir. It never touches the game, Kronos or kronos\mods.

  visual_bundle.py export <project.json> [--source OBJ] [--out DIR] [--no-textures] [--keep-outside]
  visual_bundle.py info   <project.json>                      (prints the planned frame + room transforms only)

Output (default <map_export>\<source map>\visual_bundle\<project map>\, e.g. D:\zm_bo7_map_export\harvest\visual_bundle\
imp_harvest_lf\):
  manifest.json            format blackwing_visual_bundle v1 (see docs/3d_models_plan.md section 3)
  rooms\<room>\<room>.obj  triangles of that room, BO7 world inches, Z up (after level offsets + level fit + anchor/yaw)
  rooms\<room>\<room>.mtl  the source materials, map_Kd / map_Bump pointing at ..\..\textures\
  textures\*.png           every texture the rooms use (copied once)

Frames:
  source frame  = the map export / mesh file (BO3 Radiant world for our maps; units in, Z up)
  project frame = source + the importer's per-level offset (import.levels[i].offset) + the level-fit move
                  (import.level_fit.levels "moved dx dy dz")
  BO7 world     = anchor_bo7 + Rz(yaw) * (project - anchor_bo3)
At run time the import pack may still lift / lower a room a little (ground snap to the host navmesh); the manifest
says so per room (snap_note). Each source triangle goes to the room whose box (in the source frame) holds its middle
and whose floor is the highest one at or below it; triangles in no room go to "_outside" (only with --keep-outside
when they are outside the importer's play area too).
"""
import argparse
import collections
import json
import math
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths  # noqa: E402

PROTO = os.path.dirname(HERE)
INCH = {"m": 39.3701, "cm": 0.393701, "in": 1.0}
GRID = 256.0


# ------------------------------------------------------------------------------------------------ project frame
def source_mesh(proj, override=None):
    if override:
        return override
    imp = proj.get("import") or {}
    src = imp.get("source") or ""
    if src.lower().endswith((".obj", ".glb", ".gltf")):
        return src if os.path.isabs(src) else os.path.join(PROTO, src)
    # BO3-room path (data/maps/<map>.json): the map export's whole map
    key = imp.get("from_project") or re.sub(r"^imp_|_lf$|_start.*$", "", proj["map"])
    return os.path.join(bw_paths.map_export(), key, "whole_map", key + ".obj")


def level_offsets(proj):
    """level -> (dx, dy, dz) from the source frame to the project frame"""
    imp = proj.get("import") or {}
    off = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    for li, L in enumerate(imp.get("levels") or []):
        o = L.get("offset") or [0, 0, 0]
        off[li] = [float(o[0]), float(o[1]), float(o[2])]
    for row in (imp.get("level_fit") or {}).get("levels") or []:
        li, what = row[0], str(row[-1])
        m = re.match(r"moved (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)", what)
        if m:
            o = off[li]
            off[li] = [o[0] + float(m.group(1)), o[1] + float(m.group(2)), o[2] + float(m.group(3))]
    return off


def to_bo7_fn(proj, off):
    a3, a7 = proj["anchor_bo3"], proj["anchor_bo7"]
    yaw = math.radians(float(proj.get("yaw", 0) or 0))
    c, s = math.cos(yaw), math.sin(yaw)

    def f(p):
        x, y, z = p[0] + off[0] - a3[0], p[1] + off[1] - a3[1], p[2] + off[2] - a3[2]
        return (a7[0] + x * c - y * s, a7[1] + x * s + y * c, a7[2] + z)

    def fn(n):
        return (n[0] * c - n[1] * s, n[0] * s + n[1] * c, n[2])
    return f, fn


def room_boxes(proj, offs):
    """rooms in the SOURCE frame -> list of dicts + a grid index"""
    boxes = []
    for r in proj["rooms"]:
        b, o = r["bounds"], offs[r.get("level", 0)]
        boxes.append({"id": r["id"], "level": r.get("level", 0), "x0": b["x0"] - o[0], "x1": b["x1"] - o[0],
                      "y0": b["y0"] - o[1], "y1": b["y1"] - o[1], "floor": b["floor_z"] - o[2],
                      "ceil": b.get("ceiling_z", b["floor_z"] + 256) - o[2]})
    idx = collections.defaultdict(list)
    for i, b in enumerate(boxes):
        for gx in range(int(math.floor((b["x0"] - 16) / GRID)), int(math.floor((b["x1"] + 16) / GRID)) + 1):
            for gy in range(int(math.floor((b["y0"] - 16) / GRID)), int(math.floor((b["y1"] + 16) / GRID)) + 1):
                idx[(gx, gy)].append(i)
    return boxes, idx


def assign(boxes, idx, c):
    cand = [boxes[i] for i in idx.get((int(math.floor(c[0] / GRID)), int(math.floor(c[1] / GRID))), ())
            if boxes[i]["x0"] - 16 <= c[0] <= boxes[i]["x1"] + 16 and boxes[i]["y0"] - 16 <= c[1] <= boxes[i]["y1"] + 16]
    if not cand:
        return None
    below = [b for b in cand if b["floor"] <= c[2] + 48]
    if below:
        return max(below, key=lambda b: (b["floor"], -abs((b["x0"] + b["x1"]) / 2 - c[0]) - abs((b["y0"] + b["y1"]) / 2 - c[1])))
    return min(cand, key=lambda b: abs(b["floor"] - c[2]))


# ------------------------------------------------------------------------------------------------ OBJ in / out
def read_mtl(path):
    mats, cur = collections.OrderedDict(), None
    if not os.path.isfile(path):
        return mats
    for line in open(path, encoding="utf-8", errors="replace"):
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            if cur is not None:
                mats[cur]["notes"].append(s[1:].strip())
            continue
        k, _, v = s.partition(" ")
        if k == "newmtl":
            cur = v.strip()
            mats[cur] = {"name": cur, "lines": [], "maps": {}, "notes": []}
        elif cur is not None:
            mats[cur]["lines"].append(s)
            if k.lower() in ("map_kd", "map_bump", "bump", "norm", "map_ks", "map_ns", "map_d", "map_ao", "map_ke"):
                mats[cur]["maps"][k.lower()] = v.strip().split()[-1]
    return mats


def read_obj(path, units="in", up="z", log=print):
    """-> (verts, uvs, normals, faces) faces = [(obj_name, mtl, [(vi, ti, ni) x3])], mtllibs"""
    s = INCH.get(units, 1.0)
    if up == "y":
        conv = lambda x, y, z: (x * s, -z * s, y * s)  # noqa: E731
        nconv = lambda x, y, z: (x, -z, y)  # noqa: E731
    else:
        conv = lambda x, y, z: (x * s, y * s, z * s)  # noqa: E731
        nconv = lambda x, y, z: (x, y, z)  # noqa: E731
    V, T, N, F, libs = [], [], [], [], []
    obj, mtl = "world", ""
    t0 = time.time()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if len(line) < 2:
                continue
            c0 = line[0]
            if c0 == "v":
                c1 = line[1]
                if c1 == " ":
                    p = line.split()
                    V.append(conv(float(p[1]), float(p[2]), float(p[3])))
                elif c1 == "t":
                    p = line.split()
                    T.append((float(p[1]), float(p[2]) if len(p) > 2 else 0.0))
                elif c1 == "n":
                    p = line.split()
                    N.append(nconv(float(p[1]), float(p[2]), float(p[3])))
            elif c0 == "f":
                idx = []
                for tok in line.split()[1:]:
                    a = tok.split("/")
                    vi = int(a[0]); vi = vi - 1 if vi > 0 else len(V) + vi
                    ti = (int(a[1]) - 1 if int(a[1]) > 0 else len(T) + int(a[1])) if len(a) > 1 and a[1] else -1
                    ni = (int(a[2]) - 1 if int(a[2]) > 0 else len(N) + int(a[2])) if len(a) > 2 and a[2] else -1
                    idx.append((vi, ti, ni))
                for k in range(1, len(idx) - 1):
                    F.append((obj, mtl, (idx[0], idx[k], idx[k + 1])))
            elif line.startswith("usemtl"):
                mtl = line[6:].strip()
            elif c0 == "o" or c0 == "g":
                obj = line[2:].strip() or obj
            elif line.startswith("mtllib"):
                libs.append(line[6:].strip())
    log("read %s: %d verts, %d uvs, %d normals, %d triangles (%.1f s)" % (path, len(V), len(T), len(N), len(F),
                                                                           time.time() - t0))
    return V, T, N, F, libs


def write_room(dirp, rid, faces, V, T, N, P, PN, mats_used, mtl_db):
    os.makedirs(dirp, exist_ok=True)
    vmap, tmap, nmap = {}, {}, {}
    vo, to, no, fo = [], [], [], []
    lo, hi = [1e30] * 3, [-1e30] * 3
    objects = collections.Counter()
    cur_o, cur_m = None, None
    for obj, mtl, tri in faces:
        if obj != cur_o:
            fo.append("o %s" % obj)
            cur_o, cur_m = obj, None
        if mtl != cur_m:
            fo.append("usemtl %s" % (mtl or "default"))
            cur_m = mtl
        objects[obj] += 1
        out = []
        for vi, ti, ni in tri:
            if vi not in vmap:
                p = P(V[vi])
                vmap[vi] = len(vmap) + 1
                vo.append("v %.3f %.3f %.3f" % p)
                for k in range(3):
                    lo[k] = min(lo[k], p[k]); hi[k] = max(hi[k], p[k])
            a = str(vmap[vi])
            if ti >= 0:
                if ti not in tmap:
                    tmap[ti] = len(tmap) + 1
                    to.append("vt %.5f %.5f" % T[ti])
                a += "/" + str(tmap[ti])
            if ni >= 0:
                if ni not in nmap:
                    nmap[ni] = len(nmap) + 1
                    no.append("vn %.4f %.4f %.4f" % PN(N[ni]))
                a += ("/" if ti >= 0 else "//") + str(nmap[ni])
            out.append(a)
        fo.append("f " + " ".join(out))
    with open(os.path.join(dirp, rid + ".obj"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# blackwing visual_bundle room %s - BO7 world inches, Z up\nmtllib %s.mtl\n" % (rid, rid))
        f.write("\n".join(vo)); f.write("\n")
        f.write("\n".join(to)); f.write("\n")
        f.write("\n".join(no)); f.write("\n")
        f.write("\n".join(fo)); f.write("\n")
    with open(os.path.join(dirp, rid + ".mtl"), "w", encoding="utf-8", newline="\n") as f:
        for m in sorted(mats_used):
            d = mtl_db.get(m)
            f.write("newmtl %s\n" % (m or "default"))
            if not d:
                f.write("Kd 0.6 0.6 0.6\n# material not in the source .mtl\n\n")
                continue
            for ln in d["lines"]:
                k, _, v = ln.partition(" ")
                if k.lower() in ("map_kd", "map_bump", "bump", "norm", "map_ks", "map_ns", "map_d", "map_ao", "map_ke"):
                    ln = "%s ../../textures/%s" % (k, os.path.basename(v.strip().split()[-1]))
                f.write(ln + "\n")
            for n in d["notes"]:
                f.write("# %s\n" % n)
            f.write("\n")
    return {"verts": len(vo), "uvs": len(to), "normals": len(no), "triangles": len(faces),
            "bounds_bo7": {"lo": [round(v, 1) for v in lo], "hi": [round(v, 1) for v in hi]} if vo else None,
            "objects": len(objects), "top_objects": objects.most_common(12)}


# ------------------------------------------------------------------------------------------------ export
def default_out(proj, src):
    root = os.path.dirname(os.path.dirname(os.path.abspath(src)))        # <export>\<map>\whole_map\x.obj -> <export>\<map>
    if os.path.basename(os.path.dirname(os.path.abspath(src))).lower() not in ("whole_map", "whole_map_import"):
        root = os.path.dirname(os.path.abspath(src))
    return os.path.join(root, "visual_bundle", proj["map"])


def export(proj_path, source=None, out=None, textures=True, keep_outside=False, log=print):
    proj = json.load(open(proj_path, encoding="utf-8"))
    src = source_mesh(proj, source)
    if not os.path.isfile(src):
        raise SystemExit("source mesh not found: %s" % src)
    imp = proj.get("import") or {}
    units = imp.get("units", "in") if src.lower().endswith(".obj") and imp.get("source", "").lower().endswith(".obj") else "in"
    up = imp.get("up", "z") if imp.get("source", "").lower().endswith(".obj") else "z"
    if units == "auto":
        units = "in"
    out = out or default_out(proj, src)
    offs = level_offsets(proj)
    boxes, idx = room_boxes(proj, offs)
    V, T, N, F, libs = read_obj(src, units, up, log)
    mtl_db = {}
    for lib in libs:
        mtl_db.update(read_mtl(os.path.join(os.path.dirname(src), lib)))
    area = imp.get("area")
    by_room = collections.defaultdict(list)
    dropped = 0
    for face in F:
        tri = face[2]
        a, b, c = V[tri[0][0]], V[tri[1][0]], V[tri[2][0]]
        m = ((a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0, (a[2] + b[2] + c[2]) / 3.0)
        r = assign(boxes, idx, m)
        if r is None:
            inside = not area or (area[0] <= m[0] <= area[2] and area[1] <= m[1] <= area[3])
            if inside or keep_outside:
                by_room["_outside"].append(face)
            else:
                dropped += 1
            continue
        by_room[r["id"]].append(face)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "rooms"))
    rooms_meta = {r["id"]: r for r in proj["rooms"]}
    man_rooms, tex_used = [], set()
    for rid in sorted(by_room, key=lambda k: (k == "_outside", k)):
        faces = by_room[rid]
        lvl = rooms_meta[rid].get("level", 0) if rid in rooms_meta else 0
        off = offs[lvl]
        P, PN = to_bo7_fn(proj, off)
        mats = sorted({f[1] for f in faces})
        st = write_room(os.path.join(out, "rooms", rid), rid, faces, V, T, N, P, PN, mats, mtl_db)
        mlist = []
        for m in mats:
            d = mtl_db.get(m) or {"maps": {}, "notes": ["not in the source .mtl"]}
            tx = {k: os.path.basename(v) for k, v in d["maps"].items()}
            tex_used |= {v for v in d["maps"].values()}
            mlist.append({"name": m, "textures": tx, "colour_map": tx.get("map_kd"),
                          "normal_map": tx.get("map_bump") or tx.get("bump") or tx.get("norm"),
                          "notes": d["notes"][:2]})
        a3, a7 = proj["anchor_bo3"], proj["anchor_bo7"]
        man_rooms.append({
            "room": rid, "name": rooms_meta.get(rid, {}).get("name", "outside the rooms"), "level": lvl,
            "zone": rooms_meta.get(rid, {}).get("zone", ""),
            "transform": {"from": "source frame", "level_offset": [round(v, 2) for v in off],
                          "anchor_bo3": a3, "anchor_bo7": a7, "yaw": float(proj.get("yaw", 0) or 0),
                          "bo7_translate": [round(a7[i] - a3[i] + off[i], 2) for i in range(3)],
                          "baked": True, "snap_note": "the import pack may lift/lower this room at run time "
                                                      "(ground snap to the host navmesh, dvar geo_imp_<key>_snap)"},
            "room_bounds_project": rooms_meta.get(rid, {}).get("bounds"),
            "mesh": {"format": "obj", "file": "rooms/%s/%s.obj" % (rid, rid), "mtl": "rooms/%s/%s.mtl" % (rid, rid)},
            "lods": [], "materials": mlist, **st})
        log("  %-22s %7d tris %6d verts %3d materials" % (rid, st["triangles"], st["verts"], len(mats)))
    copied, missing = [], []
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    for t in sorted(tex_used):
        sp = t if os.path.isabs(t) else os.path.join(os.path.dirname(src), t)
        if os.path.isfile(sp):
            if textures:
                shutil.copy2(sp, os.path.join(out, "textures", os.path.basename(sp)))
            copied.append(os.path.basename(sp))
        else:
            missing.append(t)
    man = {"format": "blackwing_visual_bundle", "version": 1, "made": time.strftime("%Y-%m-%d %H:%M"),
           "project": proj["map"], "title": proj.get("title", ""), "host": proj.get("bo7map", ""),
           "source_mesh": src, "source_units": units, "source_up": up,
           "frame": {"space": "BO7 world", "units": "inches", "up": "z", "handedness": "right",
                     "uv": "OBJ convention (v = 0 at the bottom)",
                     "formula": "bo7 = anchor_bo7 + Rz(yaw) * (source + level_offset - anchor_bo3)"},
           "anchor_bo3": proj["anchor_bo3"], "anchor_bo7": proj["anchor_bo7"], "yaw": proj.get("yaw", 0),
           "level_offsets": {str(k): v for k, v in sorted(offs.items())},
           "runtime": "reference_only_not_loaded_by_bo7",
           "source_asset_manifest": (imp.get("source_asset_manifest") or {}).get("summary"),
           "totals": {"rooms": len(man_rooms), "triangles": sum(r["triangles"] for r in man_rooms),
                      "verts": sum(r["verts"] for r in man_rooms), "dropped_outside_area": dropped,
                      "textures": len(copied), "textures_missing": len(missing)},
           "textures": copied, "textures_missing": missing, "rooms": man_rooms}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1)
    size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _d, fs in os.walk(out) for fn in fs)
    log("visual bundle %s: %d rooms, %d triangles, %d textures (%d missing), %d dropped outside the play area, %.1f MB"
        % (out, len(man_rooms), man["totals"]["triangles"], len(copied), len(missing), dropped, size / 1048576.0))
    return out, man


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["export", "info"])
    ap.add_argument("project")
    ap.add_argument("--source")
    ap.add_argument("--out")
    ap.add_argument("--no-textures", action="store_true")
    ap.add_argument("--keep-outside", action="store_true")
    a = ap.parse_args()
    if a.cmd == "info":
        proj = json.load(open(a.project, encoding="utf-8"))
        print("source", source_mesh(proj, a.source))
        for k, v in sorted(level_offsets(proj).items()):
            print("level %s offset %s" % (k, v))
        return 0
    export(a.project, a.source, a.out, not a.no_textures, a.keep_outside)
    return 0


if __name__ == "__main__":
    sys.exit(main())
