"""Reusable, source-preserving BO3 Radiant map package builder.

Builds offline Blackwing intermediate packages from editable IWMap 4 sources.
It never writes to the BO3 source tree or creates a BO7-loadable asset package.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import port_bo3_map_oldcod as radiant  # existing lossless IWMap 4 entity/brush parser
from bo7_native.geometry_reconciliation import reconcile_world_brushes

SCHEMA = "blackwing.map_intermediate"
VERSION = 1
ASSET_SUFFIXES = {".xmodel_export", ".semodel", ".obj", ".glb", ".gltf", ".png", ".tga", ".dds", ".iwi",
                  ".tif", ".tiff", ".gdt", ".gsc", ".csc", ".atr", ".xanim_export", ".nav", ".navmesh", ".aabb", ".colmap",
                  ".ff", ".xpak", ".zone", ".szc", ".map"}
MODEL_RE = re.compile(r'^(?:xmodel|model)\s+["\']?([^\s"\']+)', re.I | re.M)
TEXTURE_RE = re.compile(r'^(?:material|image|colorMap|normalMap|specularMap|glossMap)\s+["\']?([^\s"\']+)', re.I | re.M)
POINT_RE = re.compile(r"\(\s*([-+\d.eE]+)\s+([-+\d.eE]+)\s+([-+\d.eE]+)\s*\)")
_DEPENDENCY_INDEX_CACHE = {}


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _plane(face):
    points = [tuple(map(float, p)) for p in POINT_RE.findall(face)[:3]]
    if len(points) != 3:
        return None
    n = _cross(_sub(points[1], points[0]), _sub(points[2], points[0]))
    length = (_dot(n, n)) ** 0.5
    if length < 1e-8:
        return None
    n = tuple(v / length for v in n)
    return n, _dot(n, points[0])


def _intersect(p1, p2, p3):
    n1, d1 = p1; n2, d2 = p2; n3, d3 = p3
    c23, c31, c12 = _cross(n2, n3), _cross(n3, n1), _cross(n1, n2)
    det = _dot(n1, c23)
    if abs(det) < 1e-9:
        return None
    return tuple((d1 * c23[i] + d2 * c31[i] + d3 * c12[i]) / det for i in range(3))


def reconstruct_brush(faces, tolerance=0.08):
    """Reconstruct a convex brush polyhedron by intersecting Radiant face planes."""
    planes = [p for p in (_plane(f) for f in faces) if p]
    if len(planes) < 4:
        return {"vertices": [], "faces": [], "closed": False, "reason": "fewer than four valid planes"}
    # Any point strictly inside a convex brush orients all half-spaces consistently.
    seed = []
    for i in range(len(planes) - 2):
        for j in range(i + 1, len(planes) - 1):
            for k in range(j + 1, len(planes)):
                point = _intersect(planes[i], planes[j], planes[k])
                if point:
                    seed.append(point)
    if not seed:
        return {"vertices": [], "faces": [], "closed": False, "reason": "planes do not form finite vertices"}
    center = tuple(sum(p[i] for p in seed) / len(seed) for i in range(3))
    oriented = []
    for n, d in planes:
        if _dot(n, center) > d:
            n, d = tuple(-v for v in n), -d
        oriented.append((n, d))
    vertices = []
    for i in range(len(oriented) - 2):
        for j in range(i + 1, len(oriented) - 1):
            for k in range(j + 1, len(oriented)):
                p = _intersect(oriented[i], oriented[j], oriented[k])
                if p and all(_dot(n, p) <= d + tolerance for n, d in oriented):
                    if not any(sum((p[q] - v[q]) ** 2 for q in range(3)) <= tolerance * tolerance for v in vertices):
                        vertices.append(p)
    poly_faces = []
    for fi, (n, d) in enumerate(oriented):
        on = [p for p in vertices if abs(_dot(n, p) - d) <= tolerance]
        if len(on) < 3:
            continue
        c = tuple(sum(p[q] for p in on) / len(on) for q in range(3))
        axis = (1.0, 0.0, 0.0) if abs(n[0]) < 0.8 else (0.0, 1.0, 0.0)
        u = _cross(n, axis); ul = (_dot(u, u)) ** 0.5; u = tuple(v / ul for v in u)
        v = _cross(n, u)
        on.sort(key=lambda p: __import__("math").atan2(_dot(_sub(p, c), v), _dot(_sub(p, c), u)))
        poly_faces.append({"plane": fi, "vertices": [list(p) for p in on]})
    expected_edges = sum(len(f["vertices"]) for f in poly_faces)
    closed = bool(vertices and len(poly_faces) >= 4 and expected_edges % 2 == 0)
    return {"vertices": [list(p) for p in vertices], "faces": poly_faces, "closed": closed,
            "reason": None if closed else "face planes do not form a closed convex polyhedron"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _ent_dict(ent):
    out = {}
    for key, value in ent.get("keys", []):
        out[key] = value
    return out


def _parse_prefab_dependencies(path):
    """Read only prefab references, materials and placements from an IWMap.

    Prefab dependency discovery does not need reconstructed brush polyhedra.
    Using `parse_map()` here rebuilt every child brush and retained large geometry
    documents while traversing nested prefabs. This lightweight scan preserves
    the source hierarchy and exact entity-local placement fields for packaging.
    """
    path = Path(path).resolve(strict=True)
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if not raw.lstrip().startswith("iwmap"):
        raise ValueError(f"Not an editable IWMap source: {path}")
    parsed = radiant.parse(raw)
    materials, models = set(), []
    for ei, ent in enumerate(parsed):
        keys = _ent_dict(ent)
        model = keys.get("model")
        if model:
            models.append({
                "entity": f"e{ei}", "model": model,
                "origin": list(radiant.vec(keys["origin"])) if keys.get("origin") else None,
                "angles": keys.get("angles"),
                "scale": keys.get("modelscale_vec") or keys.get("modelscale") or keys.get("scale"),
            })
        for faces in ent.get("brushes", []):
            for face in faces:
                match = radiant.FACE_RE.match(face) if hasattr(radiant, "FACE_RE") else None
                if match:
                    materials.add(match.group(2))
    return {"source": str(path), "materials": sorted(materials), "model_refs": models}


def parse_map(path):
    path = Path(path).resolve(strict=True)
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if not raw.lstrip().startswith("iwmap"):
        raise ValueError(f"Not an editable IWMap source: {path}")
    parsed = radiant.parse(raw)
    entities, brushes, materials, lights, collision, origins, models = [], [], set(), [], [], [], []
    for ei, ent in enumerate(parsed):
        keys = _ent_dict(ent)
        entities.append({"id": f"e{ei}", "keys": keys, "brush_count": len(ent.get("brushes", [])),
                         "patch_count": ent.get("patches", 0)})
        cls = keys.get("classname", "")
        if "origin" in keys:
            pos = radiant.vec(keys["origin"])
            origins.append({"entity": f"e{ei}", "classname": cls, "origin": list(pos),
                            "angles": keys.get("angles")})
        if cls == "light" or cls.lower().startswith("light"):
            lights.append({"entity": f"e{ei}", "origin": list(radiant.vec(keys.get("origin", ""))),
                           "color": keys.get("_color"), "intensity": keys.get("intensity"),
                           "radius": keys.get("radius"), "keys": keys})
        model = keys.get("model")
        if model:
            models.append({"entity": f"e{ei}", "model": model,
                           "origin": list(radiant.vec(keys["origin"])) if keys.get("origin") else None,
                           "angles": keys.get("angles"),
                           "scale": keys.get("modelscale_vec") or keys.get("modelscale") or keys.get("scale")})
        for bi, faces in enumerate(ent.get("brushes", [])):
            box = radiant.brush_box(faces)
            face_materials = []
            uv_faces = []
            for face in faces:
                m = radiant.FACE_RE.match(face) if hasattr(radiant, "FACE_RE") else None
                if m:
                    face_materials.append(m.group(2))
                    params = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", m.group(3))[:6]]
                    uv_faces.append({"material": m.group(2), "radiant_parameters": params,
                                     "mapping_preserved_verbatim": True,
                                     "uv_status": "parameters preserved; generated projection awaiting exact BO3 axis validation"})
            materials.update(face_materials)
            poly = reconstruct_brush(faces)
            row = {"id": f"e{ei}_b{bi}", "entity": f"e{ei}", "classname": cls,
                   "faces_iwmap": faces, "materials": sorted(set(face_materials)), "bounds": list(box) if box else None,
                   "face_uv": uv_faces, "polyhedron": poly}
            brushes.append(row)
            if box and (cls.startswith("trigger_") or "clip" in face_materials or "collision" in face_materials):
                collision.append({"brush": row["id"], "bounds": list(box), "basis": "editable source brush bounds",
                                  "game_collision_compiled": False})
    return {"source": str(path), "source_sha256": sha256(path), "format": "iwmap 4", "entities": entities,
            "brushes": brushes, "materials": sorted(materials), "lights": lights, "entity_origins": origins,
            "model_refs": models, "collision_brushes": collision,
            "brush_bounds": [b["bounds"] for b in brushes if b["bounds"]],
            "patches_unconverted": sum(e.get("patch_count", 0) for e in parsed)}


def lighting_environment(parsed):
    """Create an explicit offline index of source lighting/environment entities.

    The entity records retain their exact Radiant key/value strings. This summary
    deliberately does not infer missing light intensities, sun direction, bake
    outputs, or BO7 equivalents.
    """
    entities = list(parsed.get("entities", []))
    def select(class_names):
        wanted = {x.casefold() for x in class_names}
        return [row for row in entities if str((row.get("keys") or {}).get("classname", "")).casefold() in wanted]
    worldspawn = select(("worldspawn",))
    sun = select(("volume_sun", "light_environment", "sun"))
    fog = select(("volume_worldfog", "worldfog", "fog"))
    probes = select(("reflection_probe",))
    ambient = select(("ambient", "ambient_light", "light_ambient"))
    lights = list(parsed.get("lights", []))
    def field_names(rows):
        return sorted({str(k) for row in rows for k in (row.get("keys") or {})})
    refs = []
    for row in worldspawn + sun + fog:
        keys = row.get("keys") or {}
        for name, value in keys.items():
            folded = str(name).casefold()
            if folded in {"skyboxmodel", "lutmaterial", "ssi", "wsi", "fsi"} or re.fullmatch(r"(?:ssi|wsi|fsi)_?\d+", folded):
                refs.append({"entity": row.get("id"), "key": name, "value": value})
    lightmap_refs = set()
    for brush in parsed.get("brushes", []):
        for face in brush.get("faces_iwmap", []):
            lightmap_refs.update(re.findall(r"(?i)\b(lightmap_[a-z0-9_]+)\b", face))
    return {
        "schema": "blackwing.lighting_source/1",
        "source_only": True,
        "compiled_for_bo7": False,
        "counts": {"point_lights": len(lights), "worldspawn": len(worldspawn),
                   "sun_volumes": len(sun), "fog_volumes": len(fog),
                   "reflection_probes": len(probes), "ambient_entities": len(ambient)},
        "point_lights": lights,
        "worldspawn": worldspawn,
        "sun_entities": sun,
        "fog_entities": fog,
        "reflection_probes": probes,
        "ambient_entities": ambient,
        "environment_asset_references": refs,
        "radiant_lightmap_material_references": sorted(lightmap_refs),
        "baked_lightmap_asset_status": "not_assessed_by_radiant_parser",
        "source_field_inventory": {
            "point_lights": sorted({str(k) for light in lights for k in (light.get("keys") or {})}),
            "sun": field_names(sun), "fog": field_names(fog),
            "reflection_probe": field_names(probes), "worldspawn": field_names(worldspawn),
        },
        "limitations": [
            "Original key/value records are preserved; intensity is not synthesized when absent.",
            "Sun direction/intensity, baked lightmaps, probe captures, and engine runtime bindings are not inferred.",
            "Radiant face material references are not treated as proof of baked lightmap assets.",
            "This metadata is not a BO7 lighting package and has not been tested in-game.",
        ],
    }


def _candidate_roots(source_map, source_root=None):
    if source_root:
        given = source_root if isinstance(source_root, (list, tuple, set)) else [source_root]
        roots = [Path(r).resolve() for r in given]
    else:
        roots = [source_map.parent]
    # A shared BO3 project folder may contain the map's exported models and custom textures.
    for parent in [source_map.parent, *source_map.parents]:
        for name in ("model_export", "texture_assets", "source_data", "art_src", "scripts", "zone_source", "map_source"):
            p = parent / name
            if p.is_dir() and p not in roots:
                roots.append(p)
    return roots


_SCAN_CACHE_SCHEMA = "blackwing.dependency_text_scan/1"


def _scan_cache_path():
    base = os.environ.get("BW_DEP_INDEX_CACHE_DIR")
    folder = Path(base) if base else Path(__file__).resolve().parent.parent / "data" / "cache"
    return folder / "dependency_text_scan.json"


def _load_scan_cache():
    """Per-file scan results keyed by path; an unreadable or foreign cache is simply ignored."""
    try:
        doc = json.loads(_scan_cache_path().read_text(encoding="utf-8"))
        if doc.get("schema") == _SCAN_CACHE_SCHEMA and isinstance(doc.get("files"), dict):
            return doc["files"]
    except (OSError, ValueError, AttributeError):
        pass
    return {}


def _save_scan_cache(files):
    """Atomic write; entries for files that no longer exist are dropped so the cache cannot grow forever."""
    path = _scan_cache_path()
    try:
        keep = {k: v for k, v in files.items() if os.path.isfile(k)}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".%d.tmp" % os.getpid())
        tmp.write_text(json.dumps({"schema": _SCAN_CACHE_SCHEMA, "files": keep}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # a cache that cannot be written only costs time on the next run


def _scan_text_file(p):
    """(model_refs, texture_refs, gdt_headers) for one script/zone/GDT file, or None if unreadable."""
    try: text = p.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError: return None
    low = text.lower()
    is_gdt = p.suffix.lower() == ".gdt"
    model_hits = MODEL_RE.findall(text) if (not is_gdt and ("xmodel" in low or "model" in low)) else ()
    texture_hits = TEXTURE_RE.findall(text) if (not is_gdt and any(k in low for k in ("material", "image", "colormap", "normalmap", "specularmap", "glossmap"))) else ()
    headers = []
    if is_gdt:
        try:
            import bo3_gdt_textures
            for line in text.splitlines():
                if ".gdf" not in line: continue
                head = bo3_gdt_textures.HEADER.fullmatch(line.strip())
                if head: headers.append([head.group(1).casefold(), head.group(2).casefold()])
        except Exception:
            headers = []
    return ([Path(m).stem.casefold() for m in model_hits], [Path(m).stem.casefold() for m in texture_hits], headers)


def build_dependency_index(source_maps, source_roots=None):
    """Build one shared asset/text index for batch scans; absolute source files remain read-only."""
    maps=[Path(p).resolve(strict=True) for p in source_maps]
    roots=[]
    for mp in maps:
        for root in _candidate_roots(mp, source_roots):
            if root not in roots: roots.append(root)
    key=tuple(str(r).casefold() for r in roots)
    cached=_DEPENDENCY_INDEX_CACHE.get(key)
    if cached:
        live={}
        for _root,p in cached["all_files"]:
            try: live[str(p)]=(p.stat().st_mtime_ns,p.stat().st_size)
            except OSError: live[str(p)]=None
        live_dirs={str(d):(d.stat().st_mtime_ns) for root in roots if root.exists() for d in [root,*root.rglob("*")] if d.is_dir()}
        if live==cached["file_signature"] and live_dirs==cached["directory_signature"]:
            return cached
    all_files=[]; seen=set()
    for root in roots:
        if not root.exists(): continue
        for p in root.rglob("*"):
            if p.is_file() and p.suffix.lower() in ASSET_SUFFIXES:
                full=p.resolve()
                if full not in seen:
                    seen.add(full); all_files.append((root,full))
    by_stem={}
    for root,p in all_files: by_stem.setdefault(p.stem.casefold(),[]).append((root,p))
    text_refs={}; gdt_definitions={}
    scan_cache = _load_scan_cache(); scan_dirty = False
    for _root,p in all_files:
        if p.suffix.lower() not in {".gsc",".csc",".gdt",".zone",".szc"}: continue
        key = str(p)
        try:
            st = p.stat(); sig = [st.st_mtime_ns, st.st_size]
        except OSError:
            continue
        entry = scan_cache.get(key)
        if entry and entry.get("sig") == sig:
            scanned = (entry["m"], entry["t"], entry["g"])
        else:
            scanned = _scan_text_file(p)
            if scanned is None: continue
            scan_cache[key] = {"sig": sig, "m": scanned[0], "t": scanned[1], "g": scanned[2]}; scan_dirty = True
        text_refs[key]=(tuple(scanned[0]), tuple(scanned[1]))
        for name, kind in scanned[2]:
            gdt_definitions.setdefault(name,[]).append((p,kind))
    # Also save when a cached file has since been deleted, so stale entries do not linger until some
    # unrelated change happens to force a write. Pruning is by "file is gone", never by "not in this
    # index": the cache is shared by every project and must not evict their entries.
    if scan_dirty or any(not os.path.isfile(k) for k in scan_cache): _save_scan_cache(scan_cache)
    gdt_asset_slots={}; gdt_slot_report={"resolved":{},"skipped":{},"field_status":{}}
    materials=set()
    for mp in maps:
        try: materials.update(parse_map(mp)["materials"])
        except Exception: pass
    try:
        import bo3_gdt_textures
        for root in roots:
            if not any((root/name).is_dir() for name in ("source_data","texture_assets","art_assets")): continue
            colors=bo3_gdt_textures.resolve_colours(root,sorted(materials))
            slots,slot_report=bo3_gdt_textures.resolve_slots(root,sorted(materials))
            for mat,path in colors.items(): gdt_asset_slots.setdefault(mat,{"normal":None,"specular":None,"emissive":None})["colour"]=path
            for mat,values in slots.items(): gdt_asset_slots.setdefault(mat,{}).update(values)
            if slot_report.get("resolved"): gdt_slot_report=slot_report
    except Exception: pass
    signature={str(p):(p.stat().st_mtime_ns,p.stat().st_size) for _r,p in all_files if p.exists()}
    dir_signature={str(d):d.stat().st_mtime_ns for root in roots if root.exists() for d in [root,*root.rglob("*")] if d.is_dir()}
    result={"roots":roots,"all_files":all_files,"by_stem":by_stem,"text_refs":text_refs,
            "gdt_definitions":gdt_definitions,"gdt_asset_slots":gdt_asset_slots,"gdt_slot_report":gdt_slot_report,
            "file_signature":signature,"directory_signature":dir_signature}
    _DEPENDENCY_INDEX_CACHE[key]=result
    return result


def _prefab_candidates(reference, current_map, by_stem, all_files, map_files=None):
    raw = reference.replace("\\", "/").strip()
    wanted = raw.casefold().lstrip("/")
    if not Path(wanted).suffix:
        wanted += ".map"
    # Build this once per dependency traversal. Rebuilding the map list for
    # every prefab instance multiplied work by the number of map references.
    maps = map_files if map_files is not None else [
        p for _root, p in all_files if p.suffix.casefold() == ".map"
    ]
    maps = [p for p in maps if p.resolve() != current_map.resolve()]
    exact = [p for p in maps if p.as_posix().casefold().endswith("/" + wanted) or p.as_posix().casefold() == wanted]
    if exact:
        return sorted(set(exact), key=lambda p: str(p).casefold())
    return sorted({p for _root, p in by_stem.get(Path(wanted).stem.casefold(), [])
                   if p.suffix.casefold() == ".map" and p.resolve() != current_map.resolve()},
                  key=lambda p: str(p).casefold())


def _expand_prefabs(source_map, parsed, by_stem, all_files, max_depth=16):
    """Resolve nested editable prefab maps and collect their source dependencies.

    No prefab geometry is flattened: each prefab path and the entity-local origin,
    angles and scale are retained so the original hierarchy remains recoverable.
    """
    resolved, missing, asset_refs = [], [], []
    source_path = Path(source_map).resolve()
    map_files = [p for _root, p in all_files if p.suffix.casefold() == ".map"]
    queue = [(source_path, parsed, 0, (source_path,))]
    # Keep every prefab instance edge and its entity-local transform, while
    # parsing each prefab definition once. Source prefab files are packaged,
    # so nested placements remain represented by their original hierarchy.
    expanded = {source_path}
    while queue:
        parent_path, parent_doc, depth, ancestry = queue.pop(0)
        for row in parent_doc.get("model_refs", []):
            ref = str(row.get("model", ""))
            normalized = ref.replace("\\", "/")
            is_prefab = normalized.casefold().endswith(".map") or "_prefabs/" in normalized.casefold()
            if not is_prefab:
                asset_refs.append(("model", Path(normalized).stem.casefold()))
                continue
            if depth >= max_depth:
                missing.append({"kind": "prefab_map", "reference": ref, "source_map": str(parent_path),
                                "entity": row.get("entity"), "reason": "maximum prefab depth reached"})
                continue
            candidates = _prefab_candidates(ref, parent_path, by_stem, all_files, map_files)
            if len(candidates) != 1:
                missing.append({"kind": "prefab_map", "reference": ref, "source_map": str(parent_path),
                                "entity": row.get("entity"),
                                "reason": "not found" if not candidates else "ambiguous prefab path",
                                "candidates": [str(p) for p in candidates]})
                continue
            target = candidates[0].resolve()
            placement = {key: row.get(key) for key in ("origin", "angles", "scale")}
            resolved.append({"reference": ref, "source_map": str(parent_path), "resolved_path": str(target),
                             "entity": row.get("entity"), "placement": placement, "depth": depth + 1})
            if target in ancestry:
                resolved[-1]["cycle"] = True
                continue
            if target in expanded:
                continue
            try:
                child = _parse_prefab_dependencies(target)
            except (OSError, ValueError) as exc:
                missing.append({"kind": "prefab_map", "reference": ref, "source_map": str(parent_path),
                                "resolved_path": str(target), "reason": f"could not parse prefab: {exc}"})
                continue
            asset_refs.extend(("radiant_material", material.casefold()) for material in child["materials"])
            expanded.add(target)
            queue.append((target, child, depth + 1, ancestry + (target,)))
    return resolved, missing, asset_refs


# Radiant editor-only utility materials: they mark volumes/clips/triggers in the editor and are
# never real texture or material assets, so a missing file is expected, not a broken reference.
# Names are matched exactly (case-insensitive); anything else stays unresolved.
TOOL_MATERIALS = frozenset({
    "clip", "clip_player", "clip_player_nostairs", "clip_ai", "clip_ai_cover", "clip_missile", "clip_vehicle",
    "clip_water", "clip_all", "clip_foliage", "clip_nosight", "clip_metal", "clip_full",
    "trigger", "trigger_hurt", "trigger_use", "trigger_damage", "trigger_multiple", "trigger_radius",
    "volume", "volume_fpstool", "exposure_volume", "sun_volume", "umbra_volume", "fog_volume", "light_volume",
    "caulk", "caulk_sky", "sky", "origin", "hint", "skip", "portal", "nodraw", "nodrop", "lightgrid_volume",
    "reflection_probe_volume", "bounce_volume", "no_dynamic_lighting", "nolightmap",
})
# Stock game assets (BO3 zones ship these); the project never carries them, so they cannot be resolved
# from source folders. They are reported separately and are NOT counted as resolved.
STOCK_PREFIXES = ("t7_",)


def classify_unresolved(missing):
    """Split unresolved rows into (really_missing, tool_materials, stock_references)."""
    really, tools, stock = [], [], []
    for row in missing:
        name = str(row.get("reference", "")).casefold()
        if row.get("kind") == "radiant_material" and name in TOOL_MATERIALS:
            tools.append(dict(row, classification="radiant_tool_material"))
        elif row.get("kind") == "radiant_material" and name.startswith(STOCK_PREFIXES):
            stock.append(dict(row, classification="stock_game_material_not_in_project"))
        else:
            really.append(row)
    return really, tools, stock


def dependency_scan(source_map, source_root=None, asset_index=None):
    source_map = Path(source_map).resolve(strict=True)
    if asset_index is None:
        roots = _candidate_roots(source_map, source_root)
        all_files = []
        for root in roots:
            if not root.exists(): continue
            for p in root.rglob("*"):
                if p.is_file() and p.suffix.lower() in ASSET_SUFFIXES: all_files.append((root,p))
        by_stem={}
        for root,p in all_files: by_stem.setdefault(p.stem.casefold(),[]).append((root,p))
    else:
        roots=asset_index["roots"]; all_files=asset_index["all_files"]; by_stem=asset_index["by_stem"]
    parsed = parse_map(source_map)
    refs = [("radiant_material", n.casefold()) for n in parsed["materials"]]
    for row in parsed["model_refs"]:
        model_path = row["model"].replace("\\", "/")
        name = Path(model_path).stem.casefold()
        refs.append(("prefab_map" if model_path.casefold().endswith(".map") or "_prefabs/" in model_path.casefold() else "model", name))
    prefab_rows, prefab_missing, prefab_asset_refs = _expand_prefabs(source_map, parsed, by_stem, all_files)
    refs.extend(prefab_asset_refs)
    # Read only map-associated scripts/zones. Scanning every project script or
    # GDT for every map incorrectly attached unrelated assets to each package.
    related_stems={source_map.stem.casefold()}
    related_stems.add(re.sub(r"_room_source$", "", source_map.stem, flags=re.I).casefold())
    text_files=[source_map]
    text_files += [p for _root,p in all_files if p.suffix.lower() in {".gsc",".csc",".zone",".szc"}
                   and p.stem.casefold() in related_stems]
    seen_text = set()
    for p in text_files:
        if str(p).casefold() in seen_text:
            continue
        seen_text.add(str(p).casefold())
        if asset_index is not None and p != source_map:
            mrefs,trefs=asset_index["text_refs"].get(str(p), ((),()))
        else:
            try: text=p.read_text(encoding="utf-8-sig",errors="ignore")
            except OSError: continue
            mrefs=tuple(Path(m).stem.casefold() for m in MODEL_RE.findall(text))
            trefs=tuple(Path(m).stem.casefold() for m in TEXTURE_RE.findall(text))
        refs.extend(("model",name) for name in mrefs)
        refs.extend(("texture_material",name) for name in trefs)
    refs = sorted(set(refs))
    resolved = [{"kind": "prefab_map", "reference": row["reference"],
                 "files": [Path(row["resolved_path"])],
                 "source_map": row["source_map"], "entity": row.get("entity"),
                 "placement": row.get("placement", {}), "depth": row.get("depth", 0)}
                for row in prefab_rows if not row.get("cycle")]
    missing = list(prefab_missing)
    for kind, name in refs:
        if kind == "prefab_map":
            continue
        candidates = by_stem.get(name, [])
        row = {"kind": kind, "reference": name}
        if candidates:
            row["files"] = [p for _root, p in candidates]
            resolved.append(row)
        else:
            missing.append(row)
    direct = []
    for root, p in all_files:
        # Include source scripts, zone/material definitions and only model/texture assets
        # resolved through map/script dependencies; unrelated project assets remain external.
        rel = p.relative_to(root).as_posix()
        if (p.suffix.lower() in {".gsc", ".csc", ".zone", ".szc", ".nav", ".navmesh", ".aabb", ".colmap", ".atr", ".xanim_export"}
                and p.stem.casefold() in related_stems):
            direct.append((root, p, rel))
    selected = {p for row in resolved for p in row.get("files", [])}
    selected.update(p for _root, p in all_files if p.suffix.lower() in {".gsc", ".csc", ".zone", ".szc", ".nav", ".navmesh", ".aabb", ".colmap", ".atr", ".xanim_export"}
                    and p.stem.casefold() in related_stems)
    for root, p in all_files:
        if p in selected:
            continue
        # GDT may refer to texture stems. Add exact filename matches for those references in next pass.
        if p.suffix.lower() in {".png", ".tga", ".dds", ".iwi", ".xmodel_export", ".semodel", ".obj", ".glb", ".gltf"}:
            continue
    # Expand dependencies named in GDT and model exports by matching referenced file stems.
    material_refs = {name for kind, name in refs if kind in ("texture_material", "radiant_material")}
    model_refs = {name for kind, name in refs if kind == "model"}
    selected.update(p for _root, p in all_files if p.stem.casefold() in material_refs | model_refs)
    texture_slots, texture_report = {}, {"resolved": {}, "skipped": {}, "field_status": {}}
    if asset_index is not None:
        for mat in parsed["materials"]:
            value=asset_index.get("gdt_asset_slots",{}).get(mat)
            if value: texture_slots[mat]=dict(value)
        texture_report=asset_index.get("gdt_slot_report",texture_report)
    else:
      try:
        import bo3_gdt_textures
        if any((Path(r) / "source_data").is_dir() or (Path(r) / "texture_assets").is_dir() for r in roots):
            # GDT slots only resolve when the helper has a field name confirmed from
            # the editable project. Unsupported channels remain explicit in its report.
            for candidate_root in roots:
                try:
                    colors = bo3_gdt_textures.resolve_colours(candidate_root, parsed["materials"])
                    if colors:
                        for mat, image in colors.items():
                            texture_slots[mat] = {"colour": image, "normal": None, "specular": None, "emissive": None}
                    slots, slot_report = bo3_gdt_textures.resolve_slots(candidate_root, parsed["materials"])
                    for mat, val in slots.items():
                        texture_slots.setdefault(mat, {}).update(val)
                    if slot_report.get("resolved"):
                        texture_report = slot_report
                except (OSError, ValueError):
                    continue
            for values in texture_slots.values():
                for image in values.values():
                    if image:
                        selected.add(Path(image))
      except ImportError:
        texture_report["error"] = "BO3 GDT resolver unavailable"
    for values in texture_slots.values():
        for image in values.values():
            if image: selected.add(Path(image))
    # Record GDT material definitions as resolved source dependencies only when
    # their material name is referenced by this map; never copy every project GDT.
    gdt_defs=asset_index.get("gdt_definitions",{}) if asset_index else {}
    for material in parsed["materials"]:
        if material.casefold() in gdt_defs:
            files=[str(path) for path,_kind in gdt_defs[material.casefold()]]
            # A GDT definition resolves the material reference. Without this the same name stayed in
            # the missing list and was reported as both resolved and unresolved.
            missing=[r for r in missing if not (r.get("kind")=="radiant_material" and r.get("reference")==material.casefold())]
            if not any(r.get("kind")=="radiant_material" and r.get("reference")==material.casefold() for r in resolved):
                resolved.append({"kind":"radiant_material","reference":material.casefold(),"files":[],
                                 "definition_sources":files,"definition_conflict":len(files)>1})
    texture_resolved={name.casefold():[Path(p) for p in slots.values() if p] for name,slots in texture_slots.items()}
    for material,files in texture_resolved.items():
        if files:
            missing=[r for r in missing if not (r.get("kind")=="radiant_material" and r.get("reference")==material)]
            if not any(r.get("kind")=="radiant_material" and r.get("reference")==material for r in resolved):
                resolved.append({"kind":"radiant_material","reference":material,"files":files})
    inventory = []
    for p in sorted(selected, key=lambda x: str(x).casefold()):
        try:
            stat = p.stat()
            inventory.append({"source_path": str(p), "name": p.name, "kind": p.suffix.lower().lstrip("."),
                              "bytes": stat.st_size, "sha256": sha256(p), "included": True})
        except OSError as exc:
            inventory.append({"source_path": str(p), "name": p.name, "included": False, "error": str(exc)})
    counts = {}
    for row in inventory:
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    return {"roots": [str(r) for r in roots], "dependencies": inventory, "resolved_references": [
        {"kind": r["kind"], "reference": r["reference"], "files": [str(p) for p in r.get("files",[])],
         **({"definition_sources":r["definition_sources"],"definition_conflict":r["definition_conflict"]} if "definition_sources" in r else {}),
         **({"source_map":r["source_map"],"entity":r.get("entity"),"placement":r.get("placement",{}),"depth":r.get("depth",0)} if r["kind"]=="prefab_map" else {})} for r in resolved],
        "unresolved_references": classify_unresolved(missing)[0],
        "tool_material_references": classify_unresolved(missing)[1],
        "stock_game_references": classify_unresolved(missing)[2], "counts": counts,
        "material_textures": texture_slots, "texture_slot_resolution": texture_report,
        "prefab_expansion": {"depth_limit": 16, "resolved": prefab_rows, "flattened_geometry": False}}


def _copy_into(root, path, dest):
    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = Path(path.name)
    target = dest / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    return target


def build_package(source_map, output, source_root=None, display_name=None, asset_roots=None, asset_index=None):
    source_map = Path(source_map).resolve(strict=True)
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing package: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    root = Path(source_root).resolve(strict=True) if source_root else source_map.parent
    parsed = parse_map(source_map)
    geometry_reconciliation = reconcile_world_brushes({
        "source_map": str(source_map),
        "source_sha256": parsed.get("source_sha256"),
        "brush_count": len(parsed.get("brushes") or []),
        "brushes": parsed.get("brushes") or [],
    })
    lighting = lighting_environment(parsed)
    lighting_index = {key: value for key, value in lighting.items()
                      if key not in {"point_lights", "worldspawn", "sun_entities", "fog_entities",
                                     "reflection_probes", "ambient_entities"}}
    search_roots = [root] + [Path(r).resolve(strict=True) for r in (asset_roots or [])]
    deps = dependency_scan(source_map, search_roots, asset_index=asset_index)
    name = display_name or source_map.stem
    temp = output.parent / (output.stem + ".package.tmp")
    if temp.exists():
        shutil.rmtree(temp)
    temp.mkdir()
    source_dir = temp / "source" / "map_source"
    source_dir.mkdir(parents=True)
    source_copy = source_dir / source_map.name
    shutil.copy2(source_map, source_copy)
    dependency_records = []
    for row in deps["dependencies"]:
        src = Path(row["source_path"])
        try:
            rel = src.relative_to(root)
        except ValueError:
            rel = Path("linked_assets") / src.name
        target = temp / "source" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        record = dict(row, package_path=target.relative_to(temp).as_posix())
        dependency_records.append(record)
    (temp / "geometry").mkdir()
    geometry = {"schema": f"{SCHEMA}/geometry/{VERSION}", "coordinate_system": "BO3 Radiant source units; unchanged",
                "preservation": "Original IWMap brush face definitions retained verbatim in faces_iwmap.",
                "brushes": parsed["brushes"], "patches_unconverted": parsed["patches_unconverted"]}
    (temp / "geometry" / "brush_geometry.json").write_text(json.dumps(geometry, indent=2), encoding="utf-8")
    (temp / "geometry" / "geometry_reconciliation.json").write_text(
        json.dumps(geometry_reconciliation, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest = {"schema": SCHEMA, "version": VERSION, "map": {"id": source_map.stem, "name": name,
                "source_game": "Call of Duty: Black Ops III", "source_format": "editable IWMap 4",
                "source_path": str(source_map), "source_sha256": parsed["source_sha256"]},
        "entities": parsed["entities"], "lights": parsed["lights"], "lighting_environment": lighting_index,
        "entity_origins": parsed["entity_origins"],
        "model_references": parsed["model_refs"], "material_references": parsed["materials"],
        "geometry_reconciliation": {
            "schema": geometry_reconciliation["schema"],
            "source_brush_count": geometry_reconciliation["source_brush_count"],
            "all_source_brushes_accounted": geometry_reconciliation["all_source_brushes_accounted"],
            "category_counts": geometry_reconciliation["category_counts"],
            "unsupported_geometry": geometry_reconciliation["role_counts"]["unsupported_geometry"],
            "details_path": "geometry/geometry_reconciliation.json",
        },
        "collision": {"source_brushes": parsed["collision_brushes"], "compiled_collision_present": False,
                      "navmesh_present": any(k in deps["counts"] for k in ("nav", "navmesh"))},
        "dependencies": dependency_records, "dependency_counts": deps["counts"],
        "resolved_references": deps["resolved_references"], "unresolved_references": deps["unresolved_references"],
        "tool_material_references": deps["tool_material_references"],
        "stock_game_references": deps["stock_game_references"],
        "material_textures": deps["material_textures"], "texture_slot_resolution": deps["texture_slot_resolution"],
        "original_assets_substituted": [], "offline_only": True,
        "native_bo7_loading_verified": False, "world_selector_playable_verified": False,
        "limitations": ["This package preserves editable BO3 source; it does not compile BO7 XModel/material/image or collision assets.",
                        "BO3 GSC/CSC is preserved as source and requires a port/rewrite for BO7; it is not executed in BO7.",
                        "Brush AABBs are preview/collision-analysis bounds, not replacement compiled collision.",
                        "Native Kronos custom geometry/material loading has not been verified."],
        "integration": {"map_maker": "map intermediate manifest can be imported as a source reference; no BO7 build implied",
                        "asset_hub": "dependency records are reusable inventory items keyed by SHA-256",
                        "cross_game_porter": "original IWMap face strings/material references retained for explicit target adapters",
                        "world_selector": {"registered": False, "reason": "registration is metadata only and is staged after selector bridge action"},
                        "galaxy_selector": {"registered": False, "reason": "registration is metadata only and is staged after selector bridge action"}}}
    (temp / "entities_lighting_collision.json").write_text(json.dumps({"entities": parsed["entities"], "lights": parsed["lights"],
        "origins": parsed["entity_origins"], "collision": parsed["collision_brushes"]}, indent=2), encoding="utf-8")
    (temp / "lighting_environment.json").write_text(json.dumps(lighting, indent=2), encoding="utf-8")
    (temp / "dependencies.json").write_text(json.dumps(deps, indent=2), encoding="utf-8")
    (temp / "map_intermediate.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (temp / "README.md").write_text(f"# {name} — Blackwing Map Intermediate\n\nEditable source-preserving offline package.\n\n"
        "This is not a BO7-loadable mod. Original BO3 source and dependencies are copied into `source/`; no source project is modified.\n"
        "Geometry uses original IWMap face definitions. Lighting entity key/value records are preserved in `lighting_environment.json`; no BO7 bake or runtime conversion is implied. Bounding boxes serve only the preview/analysis view. Source BO3 scripts are preserved, not translated or executed.\n"
        "See `map_intermediate.json` for dependency resolution, limitations and runtime verification status.\n", encoding="utf-8")
    try:
        with ZipFile(output, "x", ZIP_DEFLATED, compresslevel=6) as zf:
            for p in sorted(temp.rglob("*")):
                if p.is_file():
                    zf.write(p, p.relative_to(temp).as_posix())
        with ZipFile(output) as zf:
            if zf.testzip():
                raise ValueError("Intermediate package ZIP CRC check failed")
            check = json.loads(zf.read("map_intermediate.json"))
            if check["map"]["source_sha256"] != parsed["source_sha256"]:
                raise ValueError("Source map identity mismatch after packaging")
    except Exception:
        output.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return manifest


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("map", type=Path)
    ap.add_argument("--source-root", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--name")
    args = ap.parse_args(argv)
    result = build_package(args.map, args.out, args.source_root, args.name)
    print(json.dumps({"package": str(args.out), "map": result["map"], "dependencies": len(result["dependencies"]),
                      "unresolved": len(result["unresolved_references"]), "native_verified": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
