r"""visual_bundle.py - 3D-READY export of an imported map's REAL visuals, per streaming room, in BO7 world coordinates.

BO7 (Kronos v1.42) cannot load new models, materials or zones (docs/map_visuals_research.md). This tool keeps the source
map's real meshes + materials + textures ready for the day a model loader exists (a Kronos model loader, or a public
fastfile builder such as hinatyu's "CoD-Engine ZoneTool"). It is OFFLINE ONLY: it reads our map export and the
project json and writes files under the work dir. It never touches the game, Kronos or kronos\mods.

  visual_bundle.py export <project.json> [--source OBJ/GLB/glTF] [--out DIR] [--no-textures] [--keep-outside]
  visual_bundle.py info   <project.json>                      (prints the planned frame + room transforms only)

Output (default <map_export>\<source map>\visual_bundle\<project map>\, e.g. D:\zm_bo7_map_export\harvest\visual_bundle\
imp_harvest_lf\):
  manifest.json            format blackwing_visual_bundle v1 (see docs/3d_models_plan.md section 3)
  rooms\<room>\<room>.obj  triangles of that room, BO7 world inches, Z up (after level offsets + level fit + anchor/yaw)
  rooms\<room>\<room>.mtl  the source materials, map_Kd / map_Bump pointing at ..\..\textures\
  textures\*              source textures the rooms use (copied once, including BO3 TIFFs)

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
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bw_paths  # noqa: E402

# map_build_timing (Muse 12-01, merge d2): per-stage build timing (stage <name>: <s>s + build_report.json).
# The build works exactly as before when the module is absent.
try:
    from map_build_timing import timed, write_build_report, reset_timings
except ImportError:  # noqa: BLE001 - timing is optional, never break a build
    class timed(object):  # noqa: N801 - matches map_build_timing.timed
        """No-op stand-in: usable as both decorator and context manager."""

        def __init__(self, _stage, _report=None, log=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __call__(self, fn):
            return fn

    def write_build_report(_path, _stages=None, _counts=None):
        return None

    def reset_timings():
        return None

PROTO = os.path.dirname(HERE)
INCH = {"m": 39.3701, "cm": 0.393701, "mm": 0.0393701, "in": 1.0}
GRID = 256.0


# ------------------------------------------------------------------------------------------------ project frame
def unpacked_handoff(proj, project_path):
    if not project_path:
        return None
    project_dir, filename = os.path.split(os.path.abspath(project_path))
    if os.path.basename(project_dir).lower() != "project":
        return None
    root = os.path.dirname(project_dir)
    path = os.path.join(root, "bundle_manifest.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as stream:
        manifest = json.load(stream)
    if (not isinstance(manifest, dict) or manifest.get("format") != "blackwing_map_handoff"
            or manifest.get("project") != proj.get("map")
            or not isinstance(manifest.get("payload_files"), list)):
        return None
    if any(entry.get("kind") == "map_project" and entry.get("path") == "project/" + filename
           for entry in manifest.get("payload_files", []) if isinstance(entry, dict)):
        return root, manifest
    return None


def handoff_member(root, member):
    if not isinstance(member, str) or "\\" in member or ":" in member:
        raise ValueError("Invalid path in handoff manifest: %r" % member)
    parts = member.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Invalid path in handoff manifest: %r" % member)
    path = os.path.join(root, *parts)
    real_root = os.path.normcase(os.path.realpath(root))
    real_path = os.path.normcase(os.path.realpath(path))
    try:
        inside = os.path.commonpath((real_root, real_path)) == real_root
    except ValueError:
        inside = False
    if not inside:
        raise ValueError("Handoff path resolves outside the bundle: %s" % member)
    return path


def handoff_file(proj, project_path, kind):
    handoff = unpacked_handoff(proj, project_path)
    if handoff is None:
        return None
    root, manifest = handoff
    for entry in manifest["payload_files"]:
        if isinstance(entry, dict) and entry.get("kind") == kind:
            return handoff_member(root, entry.get("path"))
    return None


def source_mesh(proj, override=None, project_path=None):
    if override:
        return override
    bundled = handoff_file(proj, project_path, "source_mesh")
    if bundled:
        return bundled
    imp = proj.get("import") or {}
    src = imp.get("source") or ""
    if src.lower().endswith((".obj", ".glb", ".gltf")):
        return src if os.path.isabs(src) else os.path.join(PROTO, src)
    # BO3-room path (data/maps/<map>.json): the map export's whole map
    key = imp.get("from_project") or re.sub(r"^imp_|_lf$|_start.*$", "", proj["map"])
    return os.path.join(bw_paths.map_export(), key, "whole_map", key + ".obj")


def visual_scene_for_layout(proj, layout, project_path=None):
    """Find the original scene for a layout OBJ normalized to game units."""
    imp = proj.get("import") or {}
    if not layout.lower().endswith(".obj") or imp.get("units", "in") != "in" or imp.get("up", "z") != "z":
        return None
    sidecar = os.path.splitext(layout)[0] + "_source.json"
    scene = None
    handoff = unpacked_handoff(proj, project_path)
    if handoff:
        root, manifest = handoff
        if manifest.get("visual_scene") and isinstance(manifest["visual_scene"], dict):
            scene = dict(manifest["visual_scene"])
            scene["path"] = handoff_member(root, scene.get("path"))
            scene["layout_obj"] = layout
            sidecar = os.path.join(root, "bundle_manifest.json")
    elif os.path.isfile(sidecar):
        with open(sidecar, encoding="utf-8") as stream:
            record = json.load(stream)
        scene = record.get("visual_scene") if isinstance(record, dict) else None
    if scene is None:
        return None
    if not isinstance(scene, dict):
        raise ValueError("Invalid visual scene metadata: %s" % sidecar)
    path = scene.get("path")
    layout_ref = scene.get("layout_obj")
    units = scene.get("units")
    scale = scene.get("scale")
    if (not isinstance(path, str) or not path.lower().endswith((".glb", ".gltf"))
            or not isinstance(layout_ref, str)
            or os.path.normcase(os.path.abspath(layout_ref)) != os.path.normcase(os.path.abspath(layout))
            or not isinstance(units, str) or units not in INCH or scene.get("up") not in ("y", "z", "ue")
            or type(scene.get("mirror_y")) is not bool or type(scene.get("keep_sky")) is not bool
            or type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0):
        raise ValueError("Invalid visual scene metadata: %s" % sidecar)
    return scene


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
MAP_OPTIONS = {"-blendu": 1, "-blendv": 1, "-boost": 1, "-cc": 1, "-clamp": 1, "-texres": 1,
               "-bm": 1, "-imfchan": 1, "-type": 1, "-colorspace": 1, "-mm": 2}


def wavefront_words(value):
    lexer = shlex.shlex(value, posix=True)
    lexer.escape = ""  # Backslashes in references are often Windows path separators.
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return [value.strip()]


def wavefront_path(owner, reference):
    return os.path.abspath(os.path.join(os.path.dirname(owner), reference.replace("\\", os.sep)))


def material_references(obj, declarations=None):
    if declarations is None:
        with open(obj, encoding="utf-8-sig", errors="replace") as stream:
            declarations = [line.lstrip()[6:].strip() for line in stream
                            if re.match(r"^\s*mtllib\s+", line)]
    for value in declarations:
        words = wavefront_words(value)
        single = " ".join(words)
        # Some writers omit the quotes on a single material path containing spaces.
        if len(words) > 1 and os.path.isfile(wavefront_path(obj, single)):
            words = [single]
        yield from words


def is_texture_map(key):
    return key.startswith("map_") or key in ("bump", "norm", "disp", "decal", "refl")


def map_reference(value):
    """Return texture map options plus the filename, including unquoted spaces."""
    words = wavefront_words(value)
    i = 0
    while i < len(words):
        flag = words[i].lower()
        if flag in MAP_OPTIONS:
            i += MAP_OPTIONS[flag] + 1
        elif flag in ("-o", "-s", "-t"):
            i += 1
            for _ in range(3):
                if i >= len(words):
                    break
                try:
                    float(words[i])
                except ValueError:
                    break
                i += 1
        else:
            break
    return words[:i], " ".join(words[i:])


def read_mtl(path):
    mats, cur = collections.OrderedDict(), None
    if not os.path.isfile(path):
        return mats
    with open(path, encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            s = line.strip()
            if not s:
                continue
            if s.startswith("#"):
                if cur is not None:
                    mats[cur]["notes"].append(s[1:].strip())
                continue
            parts = s.split(None, 1)
            k = parts[0].lower()
            v = parts[1] if len(parts) > 1 else ""
            if k == "newmtl":
                cur = v.strip()
                mats[cur] = {"name": cur, "lines": [], "maps": {}, "map_refs": {}, "notes": []}
            elif cur is not None:
                mats[cur]["lines"].append(s)
                if is_texture_map(k):
                    options, reference = map_reference(v)
                    if reference:
                        mats[cur]["maps"][k] = wavefront_path(path, reference)
                        mats[cur]["map_refs"][k] = (options, reference)
    return mats


def mtl_scalars(lines):
    """One material's MTL scalar lines (Kd/Ka/Ks/Ns/d/Tr/illum/map_d) -> dict.

    material_scalars patch: visual_bundle already kept these lines in the
    room .mtl; this records them in the manifest so model_convert.py can
    use them. Guarded: {} when material_scalars.py is not installed yet.
    """
    try:
        import material_scalars as _MS
        return _MS.mtl_scalars(lines or [])
    except Exception:
        return {}


def texture_aliases(paths):
    aliases, used = {}, set()
    for path in sorted(paths, key=lambda item: (item.casefold(), item)):
        stem, ext = os.path.splitext(os.path.basename(path))
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip(".") or "texture"
        name, index = stem + ext, 2
        while name.casefold() in used:
            name = "%s_%d%s" % (stem, index, ext)
            index += 1
        aliases[path] = name
        used.add(name.casefold())
    return aliases


def read_obj(path, units="in", up="z", log=print, *, scale=1.0, mirror_y=False):
    """-> (verts, uvs, normals, faces) faces = [(obj_name, mtl, [(vi, ti, ni) x3])], mtllibs"""
    s = INCH.get(units, 1.0) * scale
    handedness = -1 if mirror_y else 1
    flip_winding = mirror_y != (up == "ue")

    def orient(x, y, z):
        if up == "y":
            return (x, -z * handedness, y)
        return (x, y * handedness * (-1 if up == "ue" else 1), z)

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
                    x, y, z = orient(float(p[1]), float(p[2]), float(p[3]))
                    V.append((x * s, y * s, z * s))
                elif c1 == "t":
                    p = line.split()
                    T.append((float(p[1]), float(p[2]) if len(p) > 2 else 0.0))
                elif c1 == "n":
                    p = line.split()
                    N.append(orient(float(p[1]), float(p[2]), float(p[3])))
            elif c0 == "f":
                idx = []
                for tok in line.split()[1:]:
                    a = tok.split("/")
                    vi = int(a[0]); vi = vi - 1 if vi > 0 else len(V) + vi
                    ti = (int(a[1]) - 1 if int(a[1]) > 0 else len(T) + int(a[1])) if len(a) > 1 and a[1] else -1
                    ni = (int(a[2]) - 1 if int(a[2]) > 0 else len(N) + int(a[2])) if len(a) > 2 and a[2] else -1
                    idx.append((vi, ti, ni))
                for k in range(1, len(idx) - 1):
                    tri = (idx[0], idx[k + 1], idx[k]) if flip_winding else (idx[0], idx[k], idx[k + 1])
                    F.append((obj, mtl, tri))
            elif line.startswith("usemtl"):
                mtl = line[6:].strip()
            elif c0 == "o" or c0 == "g":
                obj = line[2:].strip() or obj
            elif line.startswith("mtllib"):
                libs.append(line[6:].strip())
    log("read %s: %d verts, %d uvs, %d normals, %d triangles (%.1f s)" % (path, len(V), len(T), len(N), len(F),
                                                                           time.time() - t0))
    return V, T, N, F, libs


def write_room(dirp, rid, faces, V, T, N, P, PN, mats_used, mtl_db, aliases):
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
                key = ln.split(None, 1)[0]
                if key.lower() in d["maps"]:
                    path = d["maps"][key.lower()]
                    options, _ = d["map_refs"][key.lower()]
                    ln = " ".join([key, *options, "../../textures/" + aliases[path]])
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


def stage_gltf_as_obj(src, work, log, keep_sky=True):
    from import_sources import find_blender

    blender = find_blender()
    if not blender:
        raise SystemExit("GLB/glTF 3D export requires Blender. Install Blender or set BLENDER to its executable.")
    dst = os.path.join(work, "scene.obj")
    script = os.path.join(HERE, "blender_gltf_to_obj.py")
    log("Reading GLB/glTF geometry and materials with Blender: %s" % src)
    result = subprocess.run(
        [blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
         "--python", script, "--", os.path.abspath(src), dst, "keep" if keep_sky else "skip"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode or not os.path.isfile(dst):
        details = (result.stderr or result.stdout).strip()[-1600:]
        raise SystemExit("Blender could not export the source scene (exit %d).\n%s" % (result.returncode, details))
    return dst


def export(proj_path, source=None, out=None, textures=True, keep_outside=False, log=print):
    proj = json.load(open(proj_path, encoding="utf-8"))
    src = source_mesh(proj, source, project_path=proj_path)
    imp = proj.get("import") or {}
    out = out or default_out(proj, src)
    recorded_source = (imp.get("source") or "").lower()
    visual_scene = visual_scene_for_layout(proj, src, project_path=proj_path) if source is None else None
    if visual_scene:
        src = visual_scene["path"]
    if not os.path.isfile(src):
        raise SystemExit("source mesh not found: %s" % src)
    if src.lower().endswith((".glb", ".gltf")):
        units, up = "m", "y"
        if recorded_source.endswith((".glb", ".gltf")):
            units = imp.get("units", units)
            up = imp.get("up", up)
        units = "m" if units == "auto" else units
        up = "y" if up == "auto" else up
        if visual_scene:
            units, up = visual_scene["units"], visual_scene["up"]
        work_parent = os.path.dirname(os.path.abspath(out))
        os.makedirs(work_parent, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bw_gltf_", dir=work_parent) as work:
            scene = visual_scene or {}
            obj = stage_gltf_as_obj(src, work, log, keep_sky=scene.get("keep_sky", True))
            return export_obj(proj, src, obj, units, up, out, textures, keep_outside, log,
                              scale=scene.get("scale", 1.0), mirror_y=scene.get("mirror_y", False))
    units = imp.get("units", "in") if src.lower().endswith(".obj") and recorded_source.endswith(".obj") else "in"
    up = imp.get("up", "z") if recorded_source.endswith(".obj") else "z"
    units = "in" if units == "auto" else units
    return export_obj(proj, src, src, units, up, out, textures, keep_outside, log)


@timed("visual_bundle.export")
def export_obj(proj, src, obj, units, up, out, textures, keep_outside, log, *, scale=1.0, mirror_y=False):
    imp = proj.get("import") or {}
    offs = level_offsets(proj)
    boxes, idx = room_boxes(proj, offs)
    V, T, N, F, libs = read_obj(obj, units, up, log, scale=scale, mirror_y=mirror_y)
    if not F:
        raise SystemExit("No triangle geometry available for 3D export: %s" % src)
    mtl_db, missing_materials = {}, []
    for lib in material_references(obj, libs):
        library = wavefront_path(obj, lib)
        if os.path.isfile(library):
            mtl_db.update(read_mtl(library))
        else:
            missing_materials.append(lib)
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
    materials_used = {face[1] for faces in by_room.values() for face in faces}
    gdt_root = bw_paths.bo3_tools_root()
    # For native-frame OBJ sources, fill undeclared slots only; preserve authored map_Kd references.
    unresolved = {name for name in materials_used if name and not mtl_db.get(name, {}).get("maps", {}).get("map_kd")}
    # --- GDT slot recovery (gdt_slots, tools_audit_3d.md item 9) --------------
    # Resolves colour + normal / specular / emissive from the GDT, but ONLY
    # for slots whose field names are confirmed. With no field-map file the
    # resolver falls back to colour only (repo behaviour, unchanged).
    # Field map: gdt_field_map.json next to the bundle output directory,
    # e.g. {"normal": "normalMap"} -- write it ONLY from probe output on
    # a real GDT file (see gdt_slots README); never guess a field name.
    # Unverified slots stay unresolved and are reported, not guessed.
    recovered = {}
    recovered_slots = {}
    gdt_report = {}
    if textures and unresolved and gdt_root and os.path.isdir(gdt_root) and units == "in" and up == "z" and src.lower().endswith(".obj"):
        from bo3_gdt_textures import load_field_map, resolve_slots
        field_map = None
        field_map_path = os.path.join(os.path.dirname(os.path.abspath(out)), "gdt_field_map.json")
        if os.path.isfile(field_map_path):
            field_map = load_field_map(field_map_path)
            log("  GDT field map: %s" % field_map_path)
        recovered, gdt_report = resolve_slots(gdt_root, unresolved, field_map)
        mtl_line = {"colour": "map_Kd", "normal": "map_Bump",
                    "emissive": "map_Ke", "specular": "map_Ks"}
        mtl_key = {"colour": "map_kd", "normal": "map_bump",
                   "emissive": "map_ke", "specular": "map_ks"}
        for name, slots in recovered.items():
            mat = mtl_db.setdefault(name, {"lines": ["Kd 1.0 1.0 1.0"], "maps": {}, "map_refs": {}, "notes": []})
            for slot, path in slots.items():
                mat["lines"].append(mtl_line[slot] + " " + path)
                mat["maps"][mtl_key[slot]] = path
                mat["map_refs"][mtl_key[slot]] = ([], path)
            mat["notes"] = [note for note in mat["notes"] if not note.startswith("no colour texture source")]
        recovered_slots = {name: sorted(slots) for name, slots in recovered.items()}
        n_colour = sum(1 for s in recovered.values() if "colour" in s)
        log("  BO3 GDT base colors: %d recovered; %d materials still lack a base-color reference" %
            (n_colour, len(unresolved) - n_colour))
        log("  BO3 GDT slots recovered: %s" % {s: sum(1 for v in recovered.values() if s in v)
                                               for s in ("colour", "normal", "specular", "emissive")})
    rooms_meta = {r["id"]: r for r in proj["rooms"]}
    aliases = texture_aliases({path for mat in materials_used if mat in mtl_db for path in mtl_db[mat]["maps"].values()})
    # map_build_cache (Muse 12-01, merge d2): the old code deleted the whole bundle on every export, so unchanged
    # textures were re-copied and model_convert's bw_models (inside the bundle) was lost. Now the bundle is kept,
    # but everything the old wipe would have removed is still removed: room folders of rooms no longer exported,
    # files in a kept room folder other than its .obj / .mtl, and textures no longer named. A texture is copied
    # only when the destination is not byte-identical (sha256). Room OBJ / MTL are rewritten every export.
    # Missing map_build_cache.py or BW_BUILD_CACHE=0 -> the old wipe-and-recopy.
    try:
        import map_build_cache as _MBC
        if not _MBC.cache_enabled():
            _MBC = None
    except ImportError:
        _MBC = None
    if _MBC is None:
        if os.path.isdir(out):
            shutil.rmtree(out)
        os.makedirs(os.path.join(out, "rooms"))
    else:
        os.makedirs(os.path.join(out, "rooms"), exist_ok=True)
        for _old in os.listdir(os.path.join(out, "rooms")):
            _oldp = os.path.join(out, "rooms", _old)
            if os.path.isdir(_oldp) and _old not in by_room:
                shutil.rmtree(_oldp)
            elif os.path.isdir(_oldp):
                for _fn in os.listdir(_oldp):
                    if _fn not in (_old + ".obj", _old + ".mtl"):
                        _fp = os.path.join(_oldp, _fn)
                        shutil.rmtree(_fp) if os.path.isdir(_fp) else os.remove(_fp)
            else:
                os.remove(_oldp)
        _keep_tex = set(aliases.values())
        _tdir = os.path.join(out, "textures")
        if os.path.isdir(_tdir):
            for _fn in os.listdir(_tdir):
                if _fn not in _keep_tex:
                    _fp = os.path.join(_tdir, _fn)
                    shutil.rmtree(_fp) if os.path.isdir(_fp) else os.remove(_fp)
    man_rooms = []
    for rid in sorted(by_room, key=lambda k: (k == "_outside", k)):
        faces = by_room[rid]
        lvl = rooms_meta[rid].get("level", 0) if rid in rooms_meta else 0
        off = offs[lvl]
        P, PN = to_bo7_fn(proj, off)
        mats = sorted({f[1] for f in faces})
        st = write_room(os.path.join(out, "rooms", rid), rid, faces, V, T, N, P, PN, mats, mtl_db, aliases)
        mlist = []
        for m in mats:
            d = mtl_db.get(m) or {"maps": {}, "notes": ["not in the source .mtl"]}
            tx = {k: aliases[v] for k, v in d["maps"].items()}
            mlist.append({"name": m, "textures": tx, "colour_map": tx.get("map_kd"),
                          "normal_map": tx.get("map_bump") or tx.get("bump") or tx.get("norm"),
                          "emissive_map": tx.get("map_ke"),
                          "specular_map": tx.get("map_ks"),
                          "gdt_slots": recovered_slots.get(m, []),
                          "scalars": mtl_scalars(d.get("lines") or []),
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
    skipped_tex = 0
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    for path, alias in aliases.items():
        if os.path.isfile(path):
            if textures:
                if _MBC is not None:
                    if _MBC.copy_texture_if_changed(path, os.path.join(out, "textures", alias)) == "skipped":
                        skipped_tex += 1
                else:
                    shutil.copy2(path, os.path.join(out, "textures", alias))
            copied.append(alias)
        else:
            missing.append(path)
    if _MBC is not None and textures:
        log("  textures: %d copied, %d skipped (byte-identical already)" % (len(copied) - skipped_tex, skipped_tex))
    elif _MBC is not None:   # --no-textures: the old wipe left no textures behind either
        for _fn in os.listdir(os.path.join(out, "textures")):
            _fp = os.path.join(out, "textures", _fn)
            if os.path.isfile(_fp):
                os.remove(_fp)
    man = {"format": "blackwing_visual_bundle", "version": 1, "made": time.strftime("%Y-%m-%d %H:%M"),
           "project": proj["map"], "title": proj.get("title", ""), "host": proj.get("bo7map", ""),
           "source_mesh": src, "source_units": units, "source_up": up,
           "source_scale": scale, "source_mirror_y": mirror_y,
           "frame": {"space": "BO7 world", "units": "inches", "up": "z", "handedness": "right",
                     "uv": "OBJ convention (v = 0 at the bottom)",
                     "formula": "bo7 = anchor_bo7 + Rz(yaw) * (source + level_offset - anchor_bo3)"},
           "anchor_bo3": proj["anchor_bo3"], "anchor_bo7": proj["anchor_bo7"], "yaw": proj.get("yaw", 0),
           "level_offsets": {str(k): v for k, v in sorted(offs.items())},
           "runtime": "reference_only_not_loaded_by_bo7",
           "source_asset_manifest": (imp.get("source_asset_manifest") or {}).get("summary"),
            "material_libraries_missing": missing_materials,
            "gdt_base_colours": {name: aliases[slots["colour"]] for name, slots in sorted(recovered.items()) if "colour" in slots},
            "gdt_slots": {name: {slot: aliases[path] for slot, path in slots.items()} for name, slots in sorted(recovered.items())},
            "gdt_slot_status": gdt_report.get("slot_status", {}),
           "totals": {"rooms": len(man_rooms), "triangles": sum(r["triangles"] for r in man_rooms),
                      "verts": sum(r["verts"] for r in man_rooms), "dropped_outside_area": dropped,
                      "textures": len(copied), "textures_missing": len(missing)},
           "textures": copied, "textures_missing": missing, "rooms": man_rooms}
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, indent=1)
    size = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _d, fs in os.walk(out) for fn in fs)
    log("visual bundle %s: %d rooms, %d triangles, %d textures (%d missing), %d dropped outside the play area, %.1f MB"
        % (out, len(man_rooms), man["totals"]["triangles"], len(copied), len(missing), dropped, size / 1048576.0))
    if textures:
        log_base_colour_check(out, man, log)
    try:  # timing must never break a build
        write_build_report(os.path.join(out, "build_report.json"),
                           counts={"rooms": man["totals"]["rooms"], "triangles": man["totals"]["triangles"],
                                   "textures": man["totals"]["textures"],
                                   "textures_missing": man["totals"]["textures_missing"]})
    except Exception:  # noqa: BLE001
        pass
    reset_timings()
    return out, man


def log_base_colour_check(out, manifest, log=print):
    """Warn about unlinked and missing base-colour files without stopping the export (AbacusAI patch, 11-30)."""
    root = os.path.realpath(os.path.join(out, "textures"))
    missing = []
    for room in manifest["rooms"]:
        for m in room["materials"]:
            ref = m.get("colour_map")
            path = os.path.realpath(os.path.join(root, ref)) if ref else None
            if not path or os.path.dirname(path) != root or not os.path.isfile(path):
                missing.append((room["room"], m["name"], ref))
    log("base-colour check: %d missing room-material bindings" % len(missing))
    for room, material, ref in missing:
        log("WARNING base-colour: %s / %s: %s" % (room, material, ref or "no reference"))
    return missing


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
        print("source", source_mesh(proj, a.source, project_path=a.project))
        for k, v in sorted(level_offsets(proj).items()):
            print("level %s offset %s" % (k, v))
        return 0
    out, _ = export(a.project, a.source, a.out, not a.no_textures, a.keep_outside)
    print("visual bundle manifest: " + os.path.abspath(os.path.join(out, "manifest.json")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
