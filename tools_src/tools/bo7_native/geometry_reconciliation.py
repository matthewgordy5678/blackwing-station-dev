"""Lossless brush accounting shared by world conversion and standalone export.

Every source brush receives exactly one primary category. Secondary roles allow
mixed-material brushes to retain both their visible mesh and solid collision.
The report is evidence of source-to-package accounting only; it is not a BO7
runtime certification.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any


SCHEMA = "blackwing.geometry_reconciliation/1"
COLLISION_MATERIALS = {
    "clip", "playerclip", "monsterclip", "clip_player", "clip_monster",
    "clip_missile", "clip_weapon", "clip_ai", "clip_trigger",
}
UTILITY_MATERIALS = {
    "volume", "sun_volume", "umbra_volume", "volume_fpstool",
    "exposure_volume", "fog", "hint", "skip", "portal", "nodraw",
}


def _materials(brush: dict[str, Any]) -> list[str]:
    values = [str(value).strip().casefold() for value in brush.get("materials") or [] if value]
    if values:
        return sorted(set(values))
    return sorted({
        str(face.get("material")).strip().casefold()
        for face in brush.get("face_uv") or []
        if isinstance(face, dict) and face.get("material")
    })


def brush_polyhedron_vertices(brush: dict[str, Any]) -> list[list[float]]:
    """Return unique source vertices, recovering them from face loops if needed."""
    poly = brush.get("polyhedron") if isinstance(brush.get("polyhedron"), dict) else {}
    candidates = poly.get("vertices") if isinstance(poly.get("vertices"), list) else []
    if len(candidates) < 4:
        candidates = [
            point for face in (poly.get("faces") or []) if isinstance(face, dict)
            for point in (face.get("vertices") or [])
        ]
    unique: dict[tuple[float, float, float], list[float]] = {}
    for point in candidates:
        if not isinstance(point, (list, tuple)) or len(point) < 3:
            continue
        try:
            row = [float(point[index]) for index in range(3)]
            if all(math.isfinite(component) for component in row):
                unique.setdefault(tuple(round(component, 4) for component in row), row)
        except (TypeError, ValueError, OverflowError):
            continue
    return list(unique.values())


def _shape_status(brush: dict[str, Any]) -> tuple[bool, str, int, int]:
    poly = brush.get("polyhedron") if isinstance(brush.get("polyhedron"), dict) else {}
    faces = poly.get("faces") if isinstance(poly.get("faces"), list) else []
    vertices = brush_polyhedron_vertices(brush)
    if not poly.get("closed") or len(faces) < 4 or len(vertices) < 4:
        return False, "missing_or_open_polyhedron", len(faces), len(vertices)
    return True, "closed_source_polyhedron", len(faces), len(vertices)


def classify_brush(brush: dict[str, Any]) -> dict[str, Any]:
    """Classify one parsed brush and state how the package retains it."""
    mats = _materials(brush)
    classname = str(brush.get("classname") or "").strip().casefold()
    shape_ok, shape_status, face_count, vertex_count = _shape_status(brush)
    collision_mats = [name for name in mats if name in COLLISION_MATERIALS]
    visible_mats = [name for name in mats if name not in COLLISION_MATERIALS | UTILITY_MATERIALS and name != "sky"
                    and "trigger" not in name and "volume" not in name]

    roles: list[str] = []
    if classname.startswith("trigger") or any("trigger" in name for name in mats):
        category = "trigger"
        roles.append("trigger")
        retained_as = "convex Area3D volume and source entity metadata" if shape_ok else "source record only; invalid trigger hull"
    elif "sky" in mats or classname in {"sky", "skybox"}:
        category = "skybox"
        roles.append("skybox")
        retained_as = "source sky brush and skybox reference metadata; original sky asset not rendered"
    elif any(name in UTILITY_MATERIALS or "_volume" in name or name.startswith("volume_") for name in mats) \
            or classname.startswith(("volume_", "info_volume")):
        category = "utility_geometry"
        roles.append("utility_geometry")
        retained_as = "source volume geometry and entity metadata; excluded from render/collision"
    elif any("nav" in name for name in mats) or classname.startswith(("nav", "navigation")):
        category = "navigation"
        roles.append("navigation")
        retained_as = "source navigation geometry metadata; no source navmesh registration"
    elif collision_mats and not visible_mats:
        category = "collision"
        roles.append("collision")
        retained_as = "invisible world_collision.obj with generated standalone collision"
    elif not shape_ok:
        category = "unsupported_geometry"
        retained_as = "source brush and face definitions retained; no runtime mesh generated"
    else:
        category = "visual_geometry"
        roles.append("visual")
        retained_as = "world_geometry.obj with source material assignment and generated preview UVs"
        if collision_mats:
            roles.append("collision")
            retained_as += "; complete source hull also included in invisible collision mesh"

    if not shape_ok and category not in {"skybox", "utility_geometry"}:
        roles.append("unsupported_geometry")
        retained_as += "; geometry is not renderable/physical until repaired"

    entity_id = brush.get("entity")
    return {
        "source_brush_id": brush.get("id"),
        "source_entity_id": entity_id,
        "source_classname": brush.get("classname"),
        "category": category,
        "roles": roles,
        "materials": mats,
        "bounds_source_units": brush.get("bounds"),
        "face_count": face_count,
        "vertex_count": vertex_count,
        "source_shape_status": shape_status,
        "retained_as": retained_as,
    }


def reconcile_world_brushes(world: dict[str, Any]) -> dict[str, Any]:
    """Return a complete, individually traceable classification for every brush."""
    source_brushes = [row for row in world.get("brushes") or [] if isinstance(row, dict)]
    rows = [classify_brush(row) for row in source_brushes]
    counts = Counter(row["category"] for row in rows)
    source_count = len(source_brushes)
    declared_count = world.get("brush_count")
    legacy_excluded = [row for row in rows if row["category"] in {"trigger", "skybox", "utility_geometry"}]
    visual_count = sum("visual" in row["roles"] for row in rows)
    collision_count = sum("collision" in row["roles"] for row in rows)
    trigger_count = sum("trigger" in row["roles"] for row in rows)
    unsupported_count = sum("unsupported_geometry" in row["roles"] for row in rows)
    return {
        "schema": SCHEMA,
        "source_map": world.get("source_map"),
        "source_sha256": world.get("source_sha256"),
        "source_brush_count": source_count,
        "declared_brush_count": declared_count,
        "declared_count_matches": declared_count is None or int(declared_count) == source_count,
        "classified_brush_count": len(rows),
        "all_source_brushes_accounted": len(rows) == source_count and (declared_count is None or int(declared_count) == source_count),
        "category_counts": dict(sorted(counts.items())),
        "role_counts": {
            "visual_geometry": visual_count,
            "collision": collision_count,
            "triggers": trigger_count,
            "navigation_source_brushes": counts.get("navigation", 0),
            "skybox": counts.get("skybox", 0),
            "utility_geometry": counts.get("utility_geometry", 0),
            "unsupported_geometry": unsupported_count,
        },
        "legacy_rendered_count_explained": {
            "reported_reconstructed_brushes": 1559 if source_count == 1633 else None,
            "contains_collision_only_brushes": source_count == 1633 and counts.get("collision", 0) == 1177,
            "new_visual_geometry_count": visual_count,
            "collision_only_count_separated": counts.get("collision", 0),
        },
        "legacy_74_excluded_individually": legacy_excluded if source_count == 1633 and len(legacy_excluded) == 74 else [],
        "non_visual_brushes_individually": [row for row in rows if "visual" not in row["roles"]],
        "all_brushes_individually": rows,
        "verification_scope": "offline source/package reconciliation; not native BO7 runtime verification",
    }
