"""Modular-room compatibility planning for Blackwing's existing Native Development Kit.

This module prepares a one-room, stock-host experiment. It does not install a BO7
mod, load a room, or declare stock collision/navigation workarounds successful.
Room coordinates are kept in the BO3 Radiant Z-up coordinate system until an
explicit host transform is applied.
"""
from __future__ import annotations

from dataclasses import dataclass
import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Iterable

HOST_CANDIDATES = (
    {"map": "zm_sat_firefly", "alias": "Ashes of the Damned", "priority": 0},
    {"map": "zm_sat_hornet", "alias": "Astra Malorum", "priority": 1},
    {"map": "zm_sat_ruby", "alias": "Zarya Cosmodrome", "priority": 2},
)
UNAVAILABLE_NATIVE_REQUIREMENTS = ("REQ-EXT-02", "REQ-EXT-03")
EXPERIMENTAL_WORKAROUNDS = ("REQ-EXT-04", "REQ-EXT-05")
COORDINATE_TRANSFORM_SCHEMA = "blackwing.map-coordinate-transform/1"
MAP_MAKER_ANCHOR_PROJECTS = {
    "blackwing": "imp_blackwing.json",
    "blackwing_station": "imp_blackwing.json",
    "imp_blackwing": "imp_blackwing.json",
    "mustafar": "imp_mustafar.json",
    "imp_mustafar": "imp_mustafar.json",
    "harvest": "imp_harvest_start.json",
    "harvest_feast": "imp_harvest_start.json",
    "imp_harvest_start": "imp_harvest_start.json",
}


def _finite_anchor(value, field_name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{field_name} must contain exactly three coordinates")
    try:
        point = [float(component) for component in value]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must contain numeric coordinates") from exc
    if not all(math.isfinite(component) for component in point):
        raise ValueError(f"{field_name} must contain finite coordinates")
    return point


def resolve_map_source_anchor(map_id: str, *, project_root: str | Path | None = None,
                              explicit: Iterable[float] | None = None,
                              fallback: Iterable[float] | None = None,
                              fallback_basis: str = "caller_fallback") -> tuple[list[float] | None, str]:
    """Resolve the canonical BO3 source anchor shared by map generators.

    Explicit per-conversion coordinates take precedence, then the saved Map
    Maker project's ``anchor_bo3``. The caller-supplied fallback is used only
    when no saved anchor exists and is labeled so its provenance is visible.
    This chooses source coordinates; it does not verify a host runtime anchor.
    """
    if explicit is not None:
        return _finite_anchor(explicit, "explicit source anchor"), "explicit_transform_config"

    key = str(map_id or "").strip().casefold().replace("-", "_").replace(" ", "_")
    candidates: list[str] = []
    mapped = MAP_MAKER_ANCHOR_PROJECTS.get(key)
    if mapped:
        candidates.append(mapped)
    if key.startswith("imp_"):
        candidates.append(key + ".json")
    elif key:
        candidates.append("imp_" + key + ".json")

    root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[2]
    seen = set()
    for filename in candidates:
        if filename in seen:
            continue
        seen.add(filename)
        path = root / "data" / "maps" / filename
        try:
            project = json.loads(path.read_text(encoding="utf-8-sig"))
            point = project.get("anchor_bo3") if isinstance(project, dict) else None
            if point is not None:
                return _finite_anchor(point, f"{path} anchor_bo3"), "map_project:" + filename
        except FileNotFoundError:
            continue
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            # A malformed stored anchor is not silently accepted. Continue to
            # the caller's explicitly labeled fallback so batch conversion can
            # finish while reporting that provenance.
            continue

    if fallback is not None:
        return _finite_anchor(fallback, "fallback source anchor"), str(fallback_basis)
    return None, "no_saved_map_anchor"


@dataclass(frozen=True)
class MapCoordinateTransform:
    """One explicit source-map -> runtime-anchor transform shared by every subsystem.

    Coordinates are translated relative to ``source_origin``, rotated around Z,
    uniformly scaled by ``unit_scale``, then placed at ``host_anchor`` plus
    ``position_offset``. A unit scale of 1 preserves the repository's common
    BO3 Radiant inches -> BO7 script-world-units convention; other conversions
    must be supplied explicitly. This is a data transform, not proof of runtime
    axis or unit equivalence.
    """
    source_origin: tuple[float, float, float]
    host_anchor: tuple[float, float, float]
    position_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw_degrees: float = 0.0
    unit_scale: float = 1.0
    source_unit: str = "in"
    target_unit: str = "game_unit"
    source_frame: str = "BO3_Radiant_Z_up"
    target_frame: str = "BO7_script_world_unverified"

    def __post_init__(self):
        for name in ("source_origin", "host_anchor", "position_offset"):
            value = tuple(float(x) for x in getattr(self, name))
            if len(value) != 3 or not all(math.isfinite(x) for x in value):
                raise ValueError(f"{name} must contain three finite values")
            object.__setattr__(self, name, value)
        if not math.isfinite(float(self.yaw_degrees)):
            raise ValueError("yaw_degrees must be finite")
        if not math.isfinite(float(self.unit_scale)) or float(self.unit_scale) <= 0:
            raise ValueError("unit_scale must be finite and greater than zero")
        if not str(self.source_unit).strip() or not str(self.target_unit).strip():
            raise ValueError("source_unit and target_unit must be explicit")

    @classmethod
    def from_dict(cls, value: dict) -> "MapCoordinateTransform":
        if not isinstance(value, dict):
            raise TypeError("coordinate transform must be an object")
        return cls(
            source_origin=tuple(value.get("source_origin", value.get("source_anchor", (0, 0, 0)))),
            host_anchor=tuple(value.get("host_anchor", value.get("host_origin", (0, 0, 0)))),
            position_offset=tuple(value.get("position_offset", value.get("offset", (0, 0, 0)))),
            yaw_degrees=float(value.get("yaw_degrees", value.get("yaw", 0.0))),
            unit_scale=float(value.get("unit_scale", 1.0)),
            source_unit=str(value.get("source_unit", "in")),
            target_unit=str(value.get("target_unit", "game_unit")),
            source_frame=str(value.get("source_frame", "BO3_Radiant_Z_up")),
            target_frame=str(value.get("target_frame", "BO7_script_world_unverified")),
        )

    def transform_vector(self, vector: Iterable[float], *, scale: bool = True) -> tuple[float, float, float]:
        xyz = tuple(float(x) for x in vector)
        if len(xyz) != 3 or not all(math.isfinite(x) for x in xyz):
            raise ValueError("vector must contain three finite values")
        yaw = math.radians(float(self.yaw_degrees))
        c, s = math.cos(yaw), math.sin(yaw)
        factor = float(self.unit_scale) if scale else 1.0
        return ((xyz[0] * c - xyz[1] * s) * factor,
                (xyz[0] * s + xyz[1] * c) * factor,
                xyz[2] * factor)

    def transform_runtime_relative(self, point: Iterable[float]) -> tuple[float, float, float]:
        """Convert a source point to a local runtime offset while deferring yaw.

        Script-driven import packs store offsets from a fixed host anchor and
        rotate those offsets with a runtime yaw setting. This method keeps
        those packs on the same source origin and unit scale as static previews
        without baking yaw twice. The host anchor/offset are applied by the
        runtime loader, and its configured yaw remains unverified until live
        acceptance testing.
        """
        p = tuple(float(x) for x in point)
        if len(p) != 3 or not all(math.isfinite(x) for x in p):
            raise ValueError("point must contain three finite values")
        return tuple((p[i] - self.source_origin[i]) * float(self.unit_scale) for i in range(3))

    def transform_point(self, point: Iterable[float]) -> tuple[float, float, float]:
        p = tuple(float(x) for x in point)
        if len(p) != 3 or not all(math.isfinite(x) for x in p):
            raise ValueError("point must contain three finite values")
        relative = tuple(p[i] - self.source_origin[i] for i in range(3))
        rotated = self.transform_vector(relative)
        return tuple(self.host_anchor[i] + self.position_offset[i] + rotated[i] for i in range(3))

    def inverse_point(self, point: Iterable[float]) -> tuple[float, float, float]:
        p = tuple(float(x) for x in point)
        if len(p) != 3 or not all(math.isfinite(x) for x in p):
            raise ValueError("point must contain three finite values")
        relative = tuple((p[i] - self.host_anchor[i] - self.position_offset[i]) / self.unit_scale
                        for i in range(3))
        yaw = math.radians(float(self.yaw_degrees))
        c, s = math.cos(yaw), math.sin(yaw)
        unrotated = (relative[0] * c + relative[1] * s,
                     -relative[0] * s + relative[1] * c, relative[2])
        return tuple(unrotated[i] + self.source_origin[i] for i in range(3))

    def transform_angles(self, angles) -> object:
        was_scalar = isinstance(angles, (int, float))
        values, was_string = _angle_values(angles)
        if values is None:
            return copy.deepcopy(angles)
        # Game angle tuples are pitch, yaw, roll. A scalar Map Maker yaw is also
        # supported. We only add the transform's Z rotation; pitch/roll stay put.
        if len(values) == 1:
            values[0] += float(self.yaw_degrees)
        elif len(values) >= 2:
            values[1] += float(self.yaw_degrees)
        values = [((v + 180.0) % 360.0) - 180.0 if i == (0 if len(values) == 1 else 1) else v
                  for i, v in enumerate(values)]
        if was_string:
            return " ".join(f"{v:g}" for v in values)
        return values[0] if was_scalar else values

    def transform_bounds(self, bounds: Iterable[float]) -> list[float]:
        b = tuple(float(x) for x in bounds)
        if len(b) != 6 or not all(math.isfinite(x) for x in b) or any(b[i] > b[i + 3] for i in range(3)):
            raise ValueError("bounds must be six finite min/max values")
        corners = [self.transform_point((x, y, z))
                   for x in (b[0], b[3]) for y in (b[1], b[4]) for z in (b[2], b[5])]
        return [min(p[i] for p in corners) for i in range(3)] + [max(p[i] for p in corners) for i in range(3)]

    def to_dict(self) -> dict:
        return {"schema": COORDINATE_TRANSFORM_SCHEMA,
                "source_origin": list(self.source_origin), "host_anchor": list(self.host_anchor),
                "position_offset": list(self.position_offset), "yaw_degrees": float(self.yaw_degrees),
                "unit_scale": float(self.unit_scale), "source_unit": self.source_unit,
                "target_unit": self.target_unit, "source_frame": self.source_frame,
                "target_frame": self.target_frame,
                "runtime_verified": False,
                "runtime_anchor_source": "must be supplied by the selected host adapter"}


def _angle_values(value):
    if isinstance(value, str):
        try:
            parts = [float(x) for x in value.replace(",", " ").split()]
        except ValueError:
            return None, True
        return (parts, True) if parts else (None, True)
    if isinstance(value, (list, tuple)) and value and all(isinstance(x, (int, float)) and math.isfinite(float(x)) for x in value):
        return [float(x) for x in value], False
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return [float(value)], False
    return None, False


def _vec3(value):
    if isinstance(value, str):
        try:
            parts = [float(x) for x in value.replace(",", " ").split()]
        except ValueError:
            return None, True
        return (parts, True) if len(parts) == 3 and all(math.isfinite(x) for x in parts) else (None, True)
    if isinstance(value, (list, tuple)) and len(value) == 3:
        try:
            parts = [float(x) for x in value]
        except (TypeError, ValueError):
            return None, False
        return (parts, False) if all(math.isfinite(x) for x in parts) else (None, False)
    return None, False


def _transform_bounds_record(bounds, transform: MapCoordinateTransform):
    if isinstance(bounds, (list, tuple)) and len(bounds) == 6:
        return transform.transform_bounds(bounds)
    if not isinstance(bounds, dict):
        return copy.deepcopy(bounds)
    result = copy.deepcopy(bounds)
    if "min" in bounds and "max" in bounds:
        lo, _ = _vec3(bounds["min"])
        hi, _ = _vec3(bounds["max"])
        if lo and hi:
            transformed = transform.transform_bounds([*lo, *hi])
            result["min"], result["max"] = transformed[:3], transformed[3:]
    elif all(key in bounds for key in ("x0", "y0", "x1", "y1")):
        z0 = bounds.get("z0", bounds.get("floor_z", 0.0))
        z1 = bounds.get("z1", bounds.get("ceiling_z", z0))
        transformed = transform.transform_bounds([bounds["x0"], bounds["y0"], z0,
                                                  bounds["x1"], bounds["y1"], z1])
        result.update({"x0": transformed[0], "y0": transformed[1],
                       "x1": transformed[3], "y1": transformed[4]})
        if "floor_z" in bounds:
            result["floor_z"] = transform.transform_point((transform.source_origin[0], transform.source_origin[1], float(bounds["floor_z"])))[2]
        if "ceiling_z" in bounds:
            result["ceiling_z"] = transform.transform_point((transform.source_origin[0], transform.source_origin[1], float(bounds["ceiling_z"])))[2]
        if "z0" in bounds:
            result["z0"], result["z1"] = transformed[2], transformed[5]
    return result


_POSITION_KEYS = {"origin", "pos", "position", "center", "centroid", "point", "host_origin", "host_anchor",
                  "a", "b", "start", "end", "from", "to"}
_ANGLE_KEYS = {"angles", "rotation", "yaw", "yaw_degrees", "facing"}
_VECTOR_KEYS = {"direction", "forward", "normal", "light_direction"}
_HEIGHT_KEYS = {"floor_z", "ceiling_z", "z0", "z1", "elevation_z", "world_z"}
_DISTANCE_KEYS = {"radius", "light_radius", "range", "attenuation_radius", "falloff_distance",
                  "shadow_radius", "collision_radius"}
_SCALE_KEYS = {"scale", "modelscale", "model_scale", "modelscale_vec", "model_scale_vec"}
_SIZE_VECTOR_KEYS = {"size", "dimensions", "room_size", "full_size", "room_dimensions"}
_SIZE_DISTANCE_KEYS = {"width", "depth", "height", "thickness", "clearance", "room_height"}


def transform_spatial_record(value, transform: MapCoordinateTransform, *, _key=""):
    """Copy a geometry/gameplay record while transforming known spatial fields.

    Unknown fields, IDs, dependencies, texture UVs and source metadata are
    preserved. This function deliberately does not infer coordinates from
    arbitrary numeric arrays.
    """
    if isinstance(value, list):
        if _key in {"vertices", "points", "path_points", "waypoints"}:
            out = []
            for row in value:
                xyz, was_string = _vec3(row)
                if xyz:
                    p = transform.transform_point(xyz)
                    out.append(" ".join(f"{x:g}" for x in p) if was_string else list(p))
                else:
                    out.append(transform_spatial_record(row, transform))
            return out
        return [transform_spatial_record(row, transform) for row in value]
    if isinstance(value, tuple):
        return tuple(transform_spatial_record(row, transform) for row in value)
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            folded = str(key).casefold()
            if folded in _POSITION_KEYS:
                xyz, was_string = _vec3(item)
                if xyz:
                    point = transform.transform_point(xyz)
                    result[key] = " ".join(f"{x:g}" for x in point) if was_string else list(point)
                else:
                    result[key] = transform_spatial_record(item, transform, _key=folded)
            elif folded in _ANGLE_KEYS:
                result[key] = transform.transform_angles(item)
            elif folded in {"bounds", "aabb", "world_bounds"}:
                result[key] = _transform_bounds_record(item, transform)
            elif folded in {"half", "halfsize", "half_size", "extents"}:
                vec, was_string = _vec3(item)
                if vec:
                    # Half-extents describe an oriented object's local shape.
                    # Rotate its center and add to its yaw, but do not rotate
                    # these dimensions a second time. Full AABBs are handled
                    # separately by transform_bounds().
                    ext = [transform.unit_scale * abs(value) for value in vec]
                    result[key] = " ".join(f"{x:g}" for x in ext) if was_string else ext
                else:
                    result[key] = copy.deepcopy(item)
            elif folded in _VECTOR_KEYS:
                vec, was_string = _vec3(item)
                if vec:
                    vector = transform.transform_vector(vec, scale=False)
                    result[key] = " ".join(f"{x:g}" for x in vector) if was_string else list(vector)
                else:
                    result[key] = copy.deepcopy(item)
            elif folded in _HEIGHT_KEYS and isinstance(item, (int, float)) and math.isfinite(float(item)):
                result[key] = transform.transform_point((transform.source_origin[0],
                                                          transform.source_origin[1], float(item)))[2]
            elif folded in _DISTANCE_KEYS and isinstance(item, (int, float, str)):
                try:
                    scaled = float(item) * transform.unit_scale
                    result[key] = f"{scaled:g}" if isinstance(item, str) else scaled
                except (TypeError, ValueError):
                    result[key] = copy.deepcopy(item)
            elif folded in {"polyhedron", "geometry", "collision", "navigation", "navmesh", "trigger", "entity", "light", "lighting"}:
                result[key] = transform_spatial_record(item, transform, _key=folded)
            elif folded == "keys" and isinstance(item, dict):
                # Radiant entity coordinates commonly live in this nested key
                # dictionary, including angles. Recurse so position and yaw use
                # the same transform instead of translating origin alone.
                result[key] = transform_spatial_record(item, transform)
            elif folded in _SCALE_KEYS:
                # Model/entity scale is a dimensionless source-authored ratio.
                # Convert mesh vertices/dimensions once; do not compound that
                # unit conversion into the instance multiplier.
                result[key] = copy.deepcopy(item)
            elif folded in _SIZE_VECTOR_KEYS and isinstance(item, (list, tuple)) and len(item) == 3:
                try:
                    scaled = [float(value) * transform.unit_scale for value in item]
                    result[key] = tuple(scaled) if isinstance(item, tuple) else scaled
                except (TypeError, ValueError):
                    result[key] = copy.deepcopy(item)
            elif folded in _SIZE_VECTOR_KEYS:
                vector, vector_is_string = _vec3(item)
                if vector:
                    scaled = [value * transform.unit_scale for value in vector]
                    result[key] = " ".join(f"{x:g}" for x in scaled) if vector_is_string else scaled
                else:
                    result[key] = transform_spatial_record(item, transform, _key=folded)
            elif folded in _SIZE_DISTANCE_KEYS and isinstance(item, (int, float, str)):
                try:
                    scaled = float(item) * transform.unit_scale
                    result[key] = f"{scaled:g}" if isinstance(item, str) else scaled
                except (TypeError, ValueError):
                    result[key] = copy.deepcopy(item)
            else:
                result[key] = transform_spatial_record(item, transform, _key=folded)
        return result
    if _key in {"vertices", "points", "path_points", "waypoints"}:
        xyz, was_string = _vec3(value)
        if xyz:
            point = transform.transform_point(xyz)
            return " ".join(f"{x:g}" for x in point) if was_string else list(point)
    return copy.deepcopy(value)


def transform_map_maker_project(project: dict, transform: MapCoordinateTransform) -> dict:
    """Create a non-destructive Map Maker preview copy in the target anchor frame."""
    if not isinstance(project, dict):
        raise TypeError("Map Maker project must be an object")
    result = copy.deepcopy(project)
    layers = ("rooms", "walls", "geometry_brushes", "brushes", "doors", "doorways", "pads", "buys",
              "wall_buys", "perks", "perk_machines", "zombie_spawns", "player_spawns", "spawn_points",
              "props", "model_references", "lights", "lighting", "lighting_environment", "triggers",
              "entities", "entity_origins", "floors", "ceilings", "collision_brushes", "collision_geometry",
              "collision_candidates", "collision", "power_switches", "easter_egg_triggers", "quest_triggers",
              "wonder_weapon_components", "navigation", "navmesh", "navigation_waypoints", "nav_waypoints",
              "zombie_relocation_points", "room_connections", "surface_carriers", "carriers", "mystery_boxes",
              "pack_a_punch", "effects", "environmental_effects")
    transformed = {}
    for name in layers:
        rows = project.get(name)
        if isinstance(rows, (list, dict)):
            result[name] = transform_spatial_record(rows, transform)
            transformed[name] = len(rows)
    result["coordinate_preview"] = {**transform.to_dict(), "preview_only": True,
                                    "source_project_modified": False, "transformed_layers": transformed}
    result["coordinate_preview"]["alignment_audit"] = audit_map_alignment(result)
    return result


def transform_world_components(world: dict, transform: MapCoordinateTransform) -> dict:
    """Return a copy of a World Compiler document in the selected host frame.

    Geometry, entities and gameplay records are transformed through this one
    function so visual/collision/navigation and placement consumers can share
    identical coordinates. Original input remains unchanged.
    """
    if not isinstance(world, dict):
        raise TypeError("World Compiler document must be an object")
    result = copy.deepcopy(world)
    component_keys = (
        "brushes", "geometry_brushes", "walls", "floors", "ceilings", "surfaces", "surface_carriers", "carriers",
        "collision_brushes", "collision_candidates", "collision",
        "navigation", "navmesh", "navigation_waypoints", "nav_waypoints", "waypoints",
        "model_references", "models", "entities", "entity_origins",
        "lights", "lighting", "lighting_environment", "triggers", "quest_triggers", "doors", "doorways", "room_connections",
        "player_spawns", "zombie_spawns", "zombie_relocation_points",
        "perks", "buys", "wall_buys", "mystery_boxes", "pack_a_punch", "power_switches",
        "easter_egg_triggers", "wonder_weapon_components", "effects", "environmental_effects",
        "rooms", "props", "gameplay", "gameplay_components", "gameplay_entities",
    )
    counts = {}
    for key in component_keys:
        rows = world.get(key)
        if isinstance(rows, (list, dict)):
            result[key] = transform_spatial_record(rows, transform)
            counts[key] = len(rows)
    if isinstance(world.get("bounds"), (list, tuple, dict)):
        result["source_bounds"] = copy.deepcopy(world["bounds"])
        result["bounds"] = _transform_bounds_record(world["bounds"], transform)
    result["coordinate_transform"] = transform.to_dict()
    result["coordinate_transform"]["transformed_component_counts"] = counts
    result["coordinate_transform"]["source_world_modified"] = False
    result["coordinate_transform"]["alignment_preview_status"] = "offline_transformed_data_only"
    return result


@dataclass(frozen=True)
class RoomCompatibility:
    compatible: bool
    score: int
    class_name: str
    issues: tuple[str, ...]
    facts: dict

    def to_dict(self) -> dict:
        return {"compatible": self.compatible, "score": self.score, "class": self.class_name,
                "issues": list(self.issues), "facts": self.facts,
                "runtime_verified": False}


def _bounds(row: dict) -> tuple[float, float, float, float, float, float] | None:
    b = row.get("bounds")
    if not isinstance(b, (list, tuple)) or len(b) != 6:
        return None
    try:
        vals = tuple(float(x) for x in b)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) for x in vals) or any(vals[i] > vals[i + 3] for i in range(3)):
        return None
    return vals


def _center(b: Iterable[float]) -> tuple[float, float, float]:
    b = tuple(b)
    return tuple((b[i] + b[i + 3]) * 0.5 for i in range(3))


def _record_rows(world: dict, *names) -> list[dict]:
    rows = []
    for name in names:
        value = world.get(name)
        if isinstance(value, list):
            rows.extend(row for row in value if isinstance(row, dict))
        elif isinstance(value, dict):
            rows.extend(row for row in value.values() if isinstance(row, dict))
    return rows


def _record_point(row: dict) -> tuple[float, float, float] | None:
    for key in ("origin", "pos", "position", "center", "point"):
        point, _ = _vec3(row.get(key))
        if point:
            return tuple(point)
    keys = row.get("keys")
    if isinstance(keys, dict):
        point, _ = _vec3(keys.get("origin"))
        if point:
            return tuple(point)
    return None


def _box_from_center_half(row: dict) -> tuple[float, float, float, float, float, float] | None:
    center, _ = _vec3(row.get("origin", row.get("center")))
    half, _ = _vec3(row.get("halfsize", row.get("half_size", row.get("half", row.get("extents")))))
    if not center or not half:
        return None
    return tuple(center[i] - abs(half[i]) for i in range(3)) + tuple(center[i] + abs(half[i]) for i in range(3))


def _boxes_intersect(a, b, tolerance=0.0) -> bool:
    return all(a[i] <= b[i + 3] + tolerance and b[i] <= a[i + 3] + tolerance for i in range(3))


def _wall_like(brush: dict, bounds: tuple) -> bool:
    if _is_tool_brush(brush):
        return False
    if str(brush.get("purpose", "")).casefold() in {"wall", "block", "fence", "door", "boundary"}:
        return True
    dims = [bounds[i + 3] - bounds[i] for i in range(3)]
    return dims[2] >= 32.0 and max(dims[:2]) >= 32.0 and min(dims[:2]) <= 24.0


def _room_bounds_xy(room: dict):
    bounds = room.get("bounds")
    if isinstance(bounds, dict):
        try:
            values = (float(bounds["x0"]), float(bounds["y0"]), float(bounds["x1"]),
                      float(bounds["y1"]), float(bounds.get("floor_z", room.get("floor_z", 0.0))))
        except (KeyError, TypeError, ValueError):
            low, _ = _vec3(bounds.get("min"))
            high, _ = _vec3(bounds.get("max"))
            if not low or not high:
                return None
            values = (low[0], low[1], high[0], high[1], low[2])
    else:
        box = _bounds(room)
        if not box:
            return None
        values = (box[0], box[1], box[3], box[4], box[2])
    return values if all(math.isfinite(v) for v in values) else None


def _room_containing_point(point, rooms: list[dict], *, tolerance: float = 2.0,
                           max_floor_delta: float = 256.0) -> tuple[str | None, str]:
    """Map an endpoint to one source room using its bounds, conservatively.

    Full 3D bounds are authoritative for this offline estimate. Room records
    that only expose XY extents and a floor use nearest-floor selection; ties,
    missing bounds, and distant endpoints stay unresolved instead of creating
    a guessed connectivity edge.
    """
    xyz, _ = _vec3(point)
    if not xyz:
        return None, "missing_endpoint_coordinates"
    exact, floor_candidates = [], []
    for room in rooms:
        room_id = room.get("id")
        if room_id is None:
            continue
        raw = room.get("bounds")
        box = _bounds(room)
        if not box and isinstance(raw, dict) and "min" in raw and "max" in raw:
            low, _ = _vec3(raw.get("min"))
            high, _ = _vec3(raw.get("max"))
            if low and high:
                box = tuple(low + high)
        if box:
            if all(box[i] - tolerance <= xyz[i] <= box[i + 3] + tolerance for i in range(3)):
                exact.append(str(room_id))
            continue
        xy = _room_bounds_xy(room)
        if not xy or not (xy[0] - tolerance <= xyz[0] <= xy[2] + tolerance and
                          xy[1] - tolerance <= xyz[1] <= xy[3] + tolerance):
            continue
        floor = xy[4]
        ceiling = None
        if isinstance(raw, dict):
            try:
                floor = float(raw.get("z0", raw.get("floor_z", floor)))
                value = raw.get("z1", raw.get("ceiling_z"))
                ceiling = float(value) if value is not None else None
            except (TypeError, ValueError):
                continue
        if ceiling is not None:
            if floor - tolerance <= xyz[2] <= ceiling + tolerance:
                exact.append(str(room_id))
        else:
            floor_candidates.append((abs(xyz[2] - floor), str(room_id)))
    if len(exact) == 1:
        return exact[0], "matched_room_bounds"
    if len(exact) > 1:
        return None, "ambiguous_overlapping_room_bounds"
    if floor_candidates:
        floor_candidates.sort()
        if floor_candidates[0][0] > max_floor_delta:
            return None, "endpoint_too_far_from_room_floor"
        if len(floor_candidates) > 1 and abs(floor_candidates[1][0] - floor_candidates[0][0]) <= tolerance:
            return None, "ambiguous_overlapping_room_floors"
        return floor_candidates[0][1], "matched_xy_and_nearest_floor_estimate"
    return None, "endpoint_outside_known_room_bounds"


def _transport_room_pair(link: dict, rooms: list[dict], *, tolerance: float) -> tuple[tuple[str, str] | None, dict]:
    """Resolve a pad/teleporter/bridge endpoint pair to known rooms."""
    known = {str(room.get("id")) for room in rooms if room.get("id") is not None}
    left_id = link.get("from_room", link.get("room_a", link.get("source_room", link.get("entry_room"))))
    right_id = link.get("to_room", link.get("room_b", link.get("target_room", link.get("exit_room"))))
    if left_id is not None and right_id is not None:
        left_id, right_id = str(left_id), str(right_id)
        if left_id in known and right_id in known and left_id != right_id:
            return (left_id, right_id), {"from_room": left_id, "to_room": right_id,
                                         "from_status": "explicit_room_reference",
                                         "to_status": "explicit_room_reference"}
        return None, {"from_room": left_id, "to_room": right_id,
                      "from_status": "unknown_or_same_room_reference",
                      "to_status": "unknown_or_same_room_reference"}

    def point(value):
        if isinstance(value, dict):
            return _record_point(value)
        xyz, _ = _vec3(value)
        return tuple(xyz) if xyz else None

    pairs = (("a", "b"), ("start", "end"), ("entry", "exit"),
             ("source", "target"), ("from", "to"), ("origin", "destination"),
             ("start_pos", "end_pos"), ("source_pos", "target_pos"))
    left_point = right_point = None
    selected = None
    for left_key, right_key in pairs:
        a, b = point(link.get(left_key)), point(link.get(right_key))
        if a and b:
            left_point, right_point, selected = a, b, (left_key, right_key)
            break
    if not left_point or not right_point:
        endpoints = link.get("endpoints")
        if isinstance(endpoints, list) and len(endpoints) >= 2:
            left_point, right_point = point(endpoints[0]), point(endpoints[1])
            selected = ("endpoints[0]", "endpoints[1]")
    if not left_point or not right_point:
        return None, {"from_status": "missing_endpoint_coordinates", "to_status": "missing_endpoint_coordinates"}
    left_room, left_status = _room_containing_point(left_point, rooms, tolerance=tolerance)
    right_room, right_status = _room_containing_point(right_point, rooms, tolerance=tolerance)
    detail = {"from_point": list(left_point), "to_point": list(right_point),
              "from_room": left_room, "to_room": right_room,
              "from_status": left_status, "to_status": right_status,
              "endpoint_fields": list(selected or ())}
    if left_room and right_room and left_room != right_room:
        return (left_room, right_room), detail
    detail["status"] = "same_room_transport_candidate" if left_room == right_room and left_room else "unresolved_transport_candidate"
    return None, detail


def audit_map_alignment(world: dict, *, collision_plan: dict | None = None,
                        navigation_plan: dict | None = None, doorways=None,
                        tolerance: float = 2.0) -> dict:
    """Create conservative offline alignment diagnostics for a room/map package.

    This is deliberately an evidence report, not a geometry or runtime pass.
    Bounds-based overlaps are labeled candidates because rotated/concave brush
    shapes, engine collision, and actual navigation cannot be proven here.
    Missing source layers are reported as unknown instead of passing.
    """
    if not isinstance(world, dict):
        raise TypeError("alignment audit input must be a world object")
    brushes = _record_rows(world, "brushes", "geometry_brushes", "surfaces", "walls")
    wall_rows = [(row, _bounds(row) or _box_from_center_half(row)) for row in brushes]
    wall_rows = [(row, box) for row, box in wall_rows if box and _wall_like(row, box)]
    collision_rows = _record_rows(world, "collision_brushes", "collision_geometry")
    if not collision_rows and isinstance(world.get("collision"), list):
        collision_rows = _record_rows(world, "collision")
    if not collision_rows and isinstance(collision_plan, dict):
        collision_rows = _record_rows(collision_plan, "placements")
    collision_boxes = [(row, _bounds(row) or _box_from_center_half(row)) for row in collision_rows]
    collision_boxes = [(row, box) for row, box in collision_boxes if box]
    collision_ids = set()
    for row, _ in collision_boxes:
        if row.get("brush_id") is not None:
            collision_ids.add(str(row["brush_id"]))
        source_ids = row.get("source_brush_ids")
        if isinstance(source_ids, list):
            collision_ids.update(str(value) for value in source_ids if value is not None)
    wall_ids = {str(row.get("id")) for row, _ in wall_rows if row.get("id") is not None}
    wall_without_candidate = sorted(wall_ids - collision_ids) if collision_ids else sorted(wall_ids)

    door_rows = list(doorways if doorways is not None else _record_rows(world, "doors", "doorways"))
    door_reports = []
    for index, door in enumerate(door_rows):
        door_box = _bounds(door) if isinstance(door, dict) else None
        if not door_box and isinstance(door, dict):
            trigger = door.get("trigger")
            door_box = (_bounds(trigger) or _box_from_center_half(trigger)) if isinstance(trigger, dict) else None
        hits = [str(row.get("brush_id", row.get("id", i))) for i, (row, box) in enumerate(collision_boxes)
                if door_box and _boxes_intersect(door_box, box, tolerance=0.0)]
        door_status = ("unknown_no_collision_source" if not collision_boxes else
                       "potentially_blocked_by_collision_candidate" if hits else
                       "no_candidate_overlap_detected_offline" if door_box else "unknown_missing_door_bounds")
        door_reports.append({"door_id": door.get("id", index) if isinstance(door, dict) else index,
                             "bounds_available": door_box is not None,
                             "intersecting_collision_candidate_ids": hits,
                             "status": door_status,
                             "runtime_verified": False})

    bounds_value = world.get("bounds")
    map_bounds = _bounds({"bounds": bounds_value}) if isinstance(bounds_value, (list, tuple)) else None
    if not map_bounds and isinstance(bounds_value, dict):
        lo, _ = _vec3(bounds_value.get("min"))
        hi, _ = _vec3(bounds_value.get("max"))
        if lo and hi:
            map_bounds = tuple(lo + hi)
    floors = _floor_levels({"brushes": brushes})
    for room in _record_rows(world, "rooms"):
        bounds = room.get("bounds")
        if isinstance(bounds, dict):
            value = bounds.get("floor_z", room.get("floor_z"))
        else:
            value = room.get("floor_z")
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value):
            floors.append(round(value, 2))
    floors = sorted(set(floors))
    ground_categories = {
        "player_spawns": _record_rows(world, "player_spawns"),
        "zombie_spawns": _record_rows(world, "zombie_spawns", "zombie_relocation_points"),
        "perks": _record_rows(world, "perks", "perk_machines"),
        "buys": _record_rows(world, "buys", "wall_buys", "mystery_boxes", "pack_a_punch", "power_switches"),
    }
    floating, spawn_wall_hits, outside = [], [], []
    for category, rows in ground_categories.items():
        for row in rows:
            point = _record_point(row)
            if point is None:
                continue
            ident = str(row.get("id", row.get("entity", len(floating))))
            if map_bounds and any(point[i] < map_bounds[i] - tolerance or point[i] > map_bounds[i + 3] + tolerance for i in range(3)):
                outside.append({"category": category, "id": ident, "position": list(point)})
            if floors:
                below = [floor for floor in floors if floor <= point[2] + tolerance]
                if below and min(point[2] - floor for floor in below) > 24.0:
                    floating.append({"category": category, "id": ident, "position": list(point),
                                     "nearest_floor_z": max(below), "height_above_floor": point[2] - max(below),
                                     "status": "possible_floating_entity_bounds_estimate"})
            if category in {"player_spawns", "zombie_spawns"}:
                overlaps = [str(wall.get("id", i)) for i, (wall, box) in enumerate(wall_rows)
                            if all(box[j] - tolerance <= point[j] <= box[j + 3] + tolerance for j in range(3))]
                if overlaps:
                    spawn_wall_hits.append({"category": category, "id": ident, "position": list(point),
                                            "possible_wall_ids": overlaps,
                                            "status": "possible_spawn_inside_wall_aabb"})

    nav_rows = _record_rows(world, "navigation_waypoints", "nav_waypoints", "waypoints")
    nav_outside, nav_wall_hits = [], []
    for index, row in enumerate(nav_rows):
        point = _record_point(row)
        if point is None:
            continue
        if map_bounds and any(point[i] < map_bounds[i] - tolerance or point[i] > map_bounds[i + 3] + tolerance for i in range(3)):
            nav_outside.append({"id": row.get("id", index), "position": list(point)})
        hits = [str(wall.get("id", i)) for i, (wall, box) in enumerate(wall_rows)
                if all(box[j] - tolerance <= point[j] <= box[j + 3] + tolerance for j in range(3))]
        if hits:
            nav_wall_hits.append({"id": row.get("id", index), "position": list(point), "possible_wall_ids": hits})

    rooms = _record_rows(world, "rooms")
    connections = _record_rows(world, "room_connections", "connections", "doors", "doorways")
    known_room_ids = {str(row.get("id")) for row in rooms if row.get("id") is not None}
    graph_edges = []
    explicit_graph_edges = []
    bidirectional_graph_pairs = set()
    for row in connections:
        left = row.get("from_room", row.get("room_a", row.get("source_room")))
        right = row.get("to_room", row.get("room_b", row.get("target_room")))
        if left is not None and right is not None:
            pair = (str(left), str(right))
            graph_edges.append(pair)
            bidirectional_graph_pairs.add(pair)
            explicit_graph_edges.append({"from": pair[0], "to": pair[1], "source": str(row.get("id", "room_connection"))})
        opened = row.get("opens")
        if isinstance(opened, list):
            room_ids = [str(value) for value in opened if str(value) in known_room_ids]
            for left_index, left_id in enumerate(room_ids):
                for right_id in room_ids[left_index + 1:]:
                    if left_id != right_id:
                        graph_edges.append((left_id, right_id))
                        bidirectional_graph_pairs.add((left_id, right_id))
                        explicit_graph_edges.append({"from": left_id, "to": right_id,
                                                     "source": str(row.get("id", "door_opens"))})
    transport_rows = _record_rows(world, "pads", "jump_pads", "teleporters", "bridges", "traversal_links")
    transport_edges = []
    directed_transport_pairs = set()
    unresolved_transport_links = []
    for index, row in enumerate(transport_rows):
        pair, detail = _transport_room_pair(row, rooms, tolerance=tolerance)
        record = {"id": str(row.get("id", index)),
                  "kind": str(row.get("kind", row.get("type", row.get("classname", "transport_link")))),
                  **detail}
        if pair:
            graph_edges.append(pair)
            one_way = (row.get("one_way") is True or row.get("directed") is True or
                       row.get("bidirectional") is False)
            if one_way:
                directed_transport_pairs.add(pair)
            else:
                bidirectional_graph_pairs.add(pair)
            transport_edges.append({"from": pair[0], "to": pair[1], "source": record["id"],
                                    "kind": record["kind"],
                                    "directionality": "one_way_source_flag" if one_way else "bidirectional_candidate",
                                    "resolution": detail})
        else:
            unresolved_transport_links.append(record)
    inferred_graph_edges = []
    for index, left in enumerate(rooms):
        a = _room_bounds_xy(left)
        if not a or left.get("id") is None:
            continue
        for right in rooms[index + 1:]:
            b = _room_bounds_xy(right)
            if not b or right.get("id") is None or abs(a[4] - b[4]) > max(64.0, tolerance):
                continue
            x_overlap = min(a[2], b[2]) - max(a[0], b[0])
            y_overlap = min(a[3], b[3]) - max(a[1], b[1])
            touches_x = min(abs(a[2] - b[0]), abs(a[0] - b[2])) <= 32.0 and y_overlap > 0.0
            touches_y = min(abs(a[3] - b[1]), abs(a[1] - b[3])) <= 32.0 and x_overlap > 0.0
            overlaps = x_overlap > 0.0 and y_overlap > 0.0
            if touches_x or touches_y or overlaps:
                pair = (str(left["id"]), str(right["id"]))
                graph_edges.append(pair)
                bidirectional_graph_pairs.add(pair)
                inferred_graph_edges.append({"from": pair[0], "to": pair[1],
                                             "source": "same_level_room_bounds_touch_estimate"})
    connections_supplied = any(key in world for key in ("room_connections", "connections", "doors", "doorways"))
    reached = set()
    if known_room_ids and transport_rows and not graph_edges and not connections_supplied:
        unreachable_rooms = []
        connectivity_status = "unknown_unresolved_transport_room_references"
    elif known_room_ids and (graph_edges or connections_supplied):
        adjacency = {room_id: set() for room_id in known_room_ids}
        for left, right in graph_edges:
            if left in adjacency and right in adjacency:
                adjacency[left].add(right)
                if ((left, right) not in directed_transport_pairs or
                        (left, right) in bidirectional_graph_pairs):
                    adjacency[right].add(left)
        starts = {str(row.get("room_id", row.get("room")))
                  for row in ground_categories["player_spawns"]
                  if row.get("room_id", row.get("room")) is not None
                  and str(row.get("room_id", row.get("room"))) in known_room_ids}
        if not starts:
            starts = {next(iter(sorted(known_room_ids)))}
        reached = set(starts)
        frontier = list(starts)
        while frontier:
            for neighbor in adjacency.get(frontier.pop(), ()):
                if neighbor not in reached:
                    reached.add(neighbor)
                    frontier.append(neighbor)
        unreachable_rooms = sorted(known_room_ids - reached)
        connectivity_status = ("offline_room_door_transport_graph_estimate" if inferred_graph_edges and explicit_graph_edges and transport_edges
                               else "offline_door_and_transport_graph_candidate" if explicit_graph_edges and transport_edges
                               else "offline_bounds_and_transport_graph_estimate" if inferred_graph_edges and transport_edges
                               else "offline_transport_graph_candidate" if transport_edges
                               else "offline_room_and_door_graph_estimate" if inferred_graph_edges and explicit_graph_edges
                               else "offline_door_graph_candidate" if explicit_graph_edges
                               else "offline_room_bounds_graph_estimate")
    elif len(rooms) <= 1:
        unreachable_rooms, connectivity_status = [], "not_applicable_or_single_room"
    else:
        unreachable_rooms, connectivity_status = [], "unknown_missing_room_connection_ids"

    room_locations_known = bool(known_room_ids and (graph_edges or connections_supplied))
    player_spawn_rooms = sorted({str(row.get("room_id", row.get("room")))
                                 for row in ground_categories["player_spawns"]
                                 if row.get("room_id", row.get("room")) is not None
                                 and str(row.get("room_id", row.get("room"))) in known_room_ids})
    zombie_spawn_rooms = sorted({str(row.get("room_id", row.get("room")))
                                 for row in ground_categories["zombie_spawns"]
                                 if row.get("room_id", row.get("room")) is not None
                                 and str(row.get("room_id", row.get("room"))) in known_room_ids})
    unreachable_items = []
    if room_locations_known:
        for category, names in (("perks", ("perks", "perk_machines")),
                                ("quests", ("quest_items", "quest_triggers", "easter_egg_triggers")),
                                ("buys", ("buys", "wall_buys", "mystery_boxes", "pack_a_punch"))):
            for row in _record_rows(world, *names):
                room_id = row.get("room_id", row.get("room"))
                if room_id is not None and str(room_id) in known_room_ids and str(room_id) not in reached:
                    unreachable_items.append({"category": category, "id": row.get("id"),
                                              "room_id": str(room_id),
                                              "status": "in_disconnected_room_graph_candidate"})

    return {
        "schema": "blackwing_map_alignment_audit/1",
        "status": "offline_estimates_only",
        "runtime_verified": False,
        "visual_walls_without_collision_candidate": {
            "wall_count": len(wall_rows), "candidate_collision_count": len(collision_boxes),
            "wall_ids_without_candidate": wall_without_candidate[:100],
            "wall_ids_truncated": len(wall_without_candidate) > 100,
            "status": "estimated_candidate_coverage" if collision_ids else "unknown_no_collision_source_or_candidate_ids",
            "engine_collision_verified_count": 0,
        },
        "collision_without_visible_wall": {
            "unmatched_collision_ids": sorted(collision_ids - wall_ids) if wall_ids else [],
            "status": "source_collision_ids_unavailable" if not collision_ids else "offline_id_comparison_only",
        },
        "doorways": {"count": len(door_reports), "checks": door_reports,
                     "status": "offline_candidate_overlap_only" if door_reports else "unknown_no_doorway_records"},
        "floor_heights": {"levels": floors, "floating_entity_candidates": floating,
                          "status": "offline_face_height_estimate" if floors else "unknown_no_floor_faces"},
        "player_spawn_safety": {"possible_wall_overlaps": [row for row in spawn_wall_hits if row["category"] == "player_spawns"],
                                "out_of_bounds": [row for row in outside if row["category"] == "player_spawns"],
                                "status": "offline_aabb_estimate" if ground_categories["player_spawns"] else "unknown_no_player_spawns"},
        "zombie_relocation": {"possible_wall_overlaps": [row for row in spawn_wall_hits if row["category"] == "zombie_spawns"],
                              "out_of_bounds": [row for row in outside if row["category"] == "zombie_spawns"],
                              "status": "offline_aabb_estimate" if ground_categories["zombie_spawns"] else "unknown_no_zombie_spawns"},
        "perks_and_buys": {"floating_candidates": [row for row in floating if row["category"] in {"perks", "buys"}],
                           "out_of_bounds": [row for row in outside if row["category"] in {"perks", "buys"}],
                           "unreachable_candidates": [row for row in unreachable_items if row["category"] in {"perks", "buys"}],
                           "status": "offline_estimate" if floors else "unknown_no_floor_faces"},
        "quest_reachability": {"unreachable_candidates": [row for row in unreachable_items if row["category"] == "quests"],
                               "status": "offline_room_graph_candidate" if room_locations_known else "unknown_missing_room_connectivity"},
        "navigation_coordinates": {"waypoint_count": len(nav_rows), "out_of_bounds": nav_outside,
                                   "possible_inside_wall": nav_wall_hits,
                                   "status": "offline_bounds_estimate" if nav_rows else
                                             "unknown_no_waypoints" if not navigation_plan else
                                             "unknown_navigation_plan_is_obstacles_only"},
        "room_reachability": {"room_count": len(rooms), "graph_edge_count": len(graph_edges),
                              "unreachable_room_ids": unreachable_rooms, "status": connectivity_status,
                              "reachable_room_ids": sorted(reached),
                              "explicit_door_edges": explicit_graph_edges,
                              "transport_edges": transport_edges,
                              "unresolved_transport_links": unresolved_transport_links,
                              "inferred_bounds_edges": inferred_graph_edges[:200],
                              "inferred_edges_truncated": len(inferred_graph_edges) > 200},
        "playable_region_coverage": {
            "reachable_room_ids": sorted(reached),
            "player_spawn_room_ids": player_spawn_rooms,
            "reachable_player_spawn_room_ids": sorted(set(player_spawn_rooms) & reached),
            "zombie_spawn_room_ids": zombie_spawn_rooms,
            "reachable_zombie_spawn_room_ids": sorted(set(zombie_spawn_rooms) & reached),
            "status": "offline_room_graph_estimate" if room_locations_known else "unknown_missing_room_connectivity",
        },
        "warnings": ["AABB intersection and floor-height checks are conservative source estimates.",
                     "No collision, navigation, door traversal, or gameplay result is verified until live testing."],
    }


def _normal(vertices: list) -> tuple[float, float, float] | None:
    if len(vertices) < 3:
        return None
    try:
        p0, p1, p2 = (tuple(float(v) for v in p[:3]) for p in vertices[:3])
    except (TypeError, ValueError):
        return None
    a = tuple(p1[i] - p0[i] for i in range(3))
    b = tuple(p2[i] - p0[i] for i in range(3))
    n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    length = math.sqrt(sum(v * v for v in n))
    return tuple(v / length for v in n) if length > 1e-9 else None


def _floor_levels(world: dict) -> list[float]:
    levels = []
    for brush in world.get("brushes", []):
        mats = " ".join(str(m) for m in brush.get("materials", [])).casefold()
        if any(k in mats for k in ("trigger", "clip", "nodraw", "hint", "portal", "volume")):
            continue
        for face in (brush.get("polyhedron") or {}).get("faces", []):
            verts = face.get("vertices") or []
            n = _normal(verts)
            if n and n[2] > 0.96 and verts:
                try:
                    z = sum(float(p[2]) for p in verts) / len(verts)
                except (TypeError, ValueError):
                    continue
                levels.append(round(z, 2))
    return sorted(set(levels))


def analyze_room_compatibility(world: dict, *, max_dynamic_entities: int = 240) -> RoomCompatibility:
    """Identify geometry that exceeds the proposed one-story, flat-room workaround.

    This is a source analysis only. Collision and navmesh workaround rows are
    deliberately left unverified until BO7 is tested with owner approval.
    """
    brushes = world.get("brushes") or []
    valid = [(b, _bounds(b)) for b in brushes]
    valid = [(b, box) for b, box in valid if box is not None]
    floors = _floor_levels(world)
    slopes, malformed = 0, 0
    model_refs = world.get("model_references") or []
    triggers = world.get("triggers") or []
    for brush, box in valid:
        poly = brush.get("polyhedron") or {}
        for face in poly.get("faces", []):
            n = _normal(face.get("vertices") or [])
            # A sloped upward-facing face is a ramp/stair candidate; wall faces are excluded.
            if n and 0.10 < abs(n[2]) < 0.96:
                slopes += 1
        if not poly.get("closed", False):
            malformed += 1
    floor_span = (floors[-1] - floors[0]) if len(floors) > 1 else 0.0
    classes = " ".join(str(b.get("classname", "")) for b in brushes).casefold()
    explicit_stairs = any(x in classes for x in ("stair", "ramp", "catwalk", "ladder"))
    stairs = explicit_stairs or (len(floors) >= 3 and any(0 < floors[i] - floors[i - 1] <= 24 for i in range(1, len(floors))))
    multilevel = floor_span > 48.0
    unsupported = []
    if slopes:
        unsupported.append("sloped faces detected; flat-plaza alignment cannot reproduce them with the proposed stock workaround")
    if stairs:
        unsupported.append("stairs/steps detected; require native collision and additive navigation for reliable traversal")
    if multilevel:
        unsupported.append("multiple floor elevations detected; one flat host navmesh is insufficient")
    if malformed:
        unsupported.append("open or malformed brush geometry detected")
    if len(model_refs) > max_dynamic_entities:
        unsupported.append("model placements exceed the conservative host dynamic-entity budget")
    if not world.get("brushes"):
        unsupported.append("no source brush geometry was supplied")
    score = max(0, 100 - 25 * bool(slopes) - 30 * bool(stairs) - 30 * multilevel - 25 * bool(malformed)
                - 10 * (len(model_refs) > max_dynamic_entities))
    flat = not (slopes or stairs or multilevel or malformed) and bool(brushes)
    return RoomCompatibility(flat, score, "flat_single_story" if flat else "complex_room", tuple(unsupported), {
        "brushes": len(brushes), "valid_brush_bounds": len(valid), "slope_face_count": slopes,
        "floor_elevations_z": floors, "floor_elevation_span": floor_span, "stairs_or_steps": stairs,
        "multilevel": multilevel, "malformed_brushes": malformed, "model_placements": len(model_refs),
        "trigger_count": len(triggers), "max_dynamic_entity_budget": max_dynamic_entities,
        "collision_workaround_status": "experimental_unverified_in_game",
        "navigation_workaround_status": "experimental_unverified_in_game",
        "mandatory_native_requirements": list(UNAVAILABLE_NATIVE_REQUIREMENTS),
    })


def select_flat_host(map_id: str | None = None, available_hosts: Iterable[str] | None = None) -> dict:
    """Choose a candidate flat host using the existing map routing where known.

    The selected host is a candidate, not proof that a free plaza exists or that
    room placement works in-game. An explicit available_hosts list can constrain it.
    """
    route = {"mustafar": "zm_sat_hornet", "blackwing_station": "zm_sat_ruby", "blackwing": "zm_sat_ruby"}
    known = {x["map"]: x for x in HOST_CANDIDATES}
    allowed = set(available_hosts) if available_hosts is not None else set(known)
    requested = route.get(str(map_id or "").casefold())
    candidates = [known[x] for x in allowed if x in known]
    candidates.sort(key=lambda r: (r["map"] != requested if requested else False, r["priority"]))
    if not candidates:
        raise ValueError("No supported flat-host candidates remain after filtering.")
    selected = candidates[0]
    return {**selected, "selection_reason": "existing configured host" if selected["map"] == requested else "default candidate order",
            "status": "candidate_unverified_in_game", "free_plaza_verified": False,
            "runtime_verified": False, "native_model_registration_available": False}


def room_transform(room_bounds: Iterable[float], host_origin: Iterable[float], yaw_degrees: float = 0.0,
                   source_anchor: Iterable[float] | None = None, position_offset=(0.0, 0.0, 0.0),
                   unit_scale: float = 1.0, source_unit: str = "in", target_unit: str = "game_unit") -> dict:
    """Return the shared map transform, defaulting the source anchor to bounds center."""
    b = tuple(float(x) for x in room_bounds)
    h = tuple(float(x) for x in host_origin)
    if len(b) != 6 or len(h) != 3 or not all(math.isfinite(x) for x in (*b, *h, yaw_degrees)):
        raise ValueError("Room bounds, host origin, and yaw must be finite 3D values.")
    anchor = tuple(float(x) for x in source_anchor) if source_anchor is not None else _center(b)
    transform = MapCoordinateTransform(anchor, h, tuple(position_offset), float(yaw_degrees), float(unit_scale),
                                       source_unit, target_unit)
    rotated_anchor = transform.transform_vector(anchor)
    translation = [h[i] + transform.position_offset[i] - rotated_anchor[i] for i in range(3)]
    return {**transform.to_dict(), "source_coordinate_system": transform.source_frame,
            "host_coordinate_system": transform.target_frame, "source_anchor": list(anchor),
            "host_origin": list(h), "translation": translation,
            "transform_verified_in_game": False}


def align_connected_rooms(room_a: dict, room_b: dict, doorway: dict, tolerance_inches: float = 0.01) -> dict:
    """Check a declared doorway seam; report gaps without applying any engine transform."""
    a, b = _bounds(room_a), _bounds(room_b)
    if not a or not b:
        raise ValueError("Both room records require finite bounds.")
    axis = str(doorway.get("axis", "X")).upper()
    index = {"X": 0, "Y": 1, "Z": 2}.get(axis)
    if index is None:
        raise ValueError("Doorway axis must be X, Y, or Z.")
    seam_a, seam_b = a[index + 3], b[index]
    gap = abs(seam_b - seam_a)
    ranges = doorway.get("opening_ranges") or {}
    overlap = {}
    remaining_axes = [i for i in range(3) if i != index]
    for idx in remaining_axes:
        key = "XYZ"[idx]
        lo, hi = max(a[idx], b[idx]), min(a[idx + 3], b[idx + 3])
        want = ranges.get(key)
        if want and len(want) == 2:
            lo, hi = max(lo, float(want[0])), min(hi, float(want[1]))
        overlap[key] = [lo, hi] if hi >= lo else None
    connected = gap <= tolerance_inches and all(v is not None for v in overlap.values())
    return {"axis": axis, "coordinate_a": seam_a, "coordinate_b": seam_b, "seam_gap_inches": gap,
            "tolerance_inches": tolerance_inches, "opening_overlap": overlap,
            "geometry_alignment_pass": connected, "runtime_navigation_pass": False,
            "door_collision_pass": False, "runtime_verified": False}


def _is_tool_brush(brush: dict) -> bool:
    mats = " ".join(str(m) for m in brush.get("materials", [])).casefold()
    cls = str(brush.get("classname", "")).casefold()
    return any(w in mats or w in cls for w in ("trigger", "playerclip", "monsterclip", "hint", "portal", "nodraw", "volume"))


def merge_adjacent_collision_candidates(candidates: Iterable[dict], *, tolerance: float = 1e-6) -> dict:
    """Merge only coplanar, axis-aligned collision AABBs whose intervals touch/overlap.

    The exact cross-section rule avoids filling holes or merging across a real gap.
    Source brush IDs are retained so coverage audits still account for every source
    face after the optimization. This is an offline shape-count optimization only.
    """
    tolerance = float(tolerance)
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("collision merge tolerance must be a finite non-negative value")
    rows = [dict(row) for row in candidates if isinstance(row, dict)]
    original_count = len(rows)

    def is_axis_aligned(row):
        angles, _ = _vec3(row.get("angles", (0, 0, 0)))
        return bool(angles) and all(abs(value) <= 1e-9 for value in angles)

    def source_ids(row, fallback_index):
        values = row.get("source_brush_ids")
        if isinstance(values, list) and values:
            return [str(value) for value in values if value is not None]
        value = row.get("brush_id")
        return [str(value)] if value is not None else [f"source_index_{fallback_index}"]

    changed = True
    while changed:
        changed = False
        for axis in range(3):
            groups = {}
            passthrough = []
            for index, row in enumerate(rows):
                box = _box_from_center_half(row)
                if not box or not is_axis_aligned(row):
                    passthrough.append(row)
                    continue
                cross = tuple(round(box[side], 6) for dim in range(3) if dim != axis
                              for side in (dim, dim + 3))
                semantic = (str(row.get("candidate_stock_collision_class", "")),
                            str(row.get("operation", "")), str(row.get("source_classname", "")),
                            str(row.get("source_purpose", "")))
                groups.setdefault((semantic, cross), []).append((box, row, index))

            next_rows = list(passthrough)
            for (_semantic, _cross), group in groups.items():
                group.sort(key=lambda entry: (entry[0][axis], entry[0][axis + 3]))
                current_box, current_row, current_index = group[0]
                current_box = list(current_box)
                current_ids = source_ids(current_row, current_index)
                merged_from = list(current_row.get("merged_from_brush_ids", current_ids))
                for next_box, next_row, next_index in group[1:]:
                    cross_axes = [dim for dim in range(3) if dim != axis]
                    same_cross_section = all(
                        abs(current_box[side] - next_box[side]) <= max(tolerance, 1e-9)
                        for dim in cross_axes for side in (dim, dim + 3)
                    )
                    touches = next_box[axis] <= current_box[axis + 3] + tolerance
                    if same_cross_section and touches:
                        current_box[axis + 3] = max(current_box[axis + 3], next_box[axis + 3])
                        for dim in cross_axes:
                            current_box[dim] = min(current_box[dim], next_box[dim])
                            current_box[dim + 3] = max(current_box[dim + 3], next_box[dim + 3])
                        ids = source_ids(next_row, next_index)
                        current_ids.extend(ids)
                        merged_from.extend(next_row.get("merged_from_brush_ids", ids))
                        changed = True
                    else:
                        current_row = dict(current_row)
                        current_row["origin"] = list(_center(current_box))
                        current_row["halfsize"] = [(current_box[i + 3] - current_box[i]) * 0.5 for i in range(3)]
                        current_row["source_brush_ids"] = list(dict.fromkeys(current_ids))
                        if len(current_row["source_brush_ids"]) > 1:
                            current_row["merged_from_brush_ids"] = list(dict.fromkeys(merged_from))
                        next_rows.append(current_row)
                        current_box, current_row, current_index = list(next_box), next_row, next_index
                        current_ids = source_ids(current_row, current_index)
                        merged_from = list(current_row.get("merged_from_brush_ids", current_ids))

                current_row = dict(current_row)
                current_row["origin"] = list(_center(current_box))
                current_row["halfsize"] = [(current_box[i + 3] - current_box[i]) * 0.5 for i in range(3)]
                current_row["source_brush_ids"] = list(dict.fromkeys(current_ids))
                if len(current_row["source_brush_ids"]) > 1:
                    current_row["merged_from_brush_ids"] = list(dict.fromkeys(merged_from))
                next_rows.append(current_row)
            rows = next_rows

    return {"placements": rows, "input_count": original_count, "output_count": len(rows),
            "merged_count": original_count - len(rows), "tolerance": tolerance,
            "coverage_preserved_by_source_ids": True, "runtime_verified": False}


def stock_collision_approximation(world: dict, dynamic_entity_budget: int = 240) -> dict:
    """Produce conservative wall-box candidates and merge exact adjacent slabs offline."""
    candidates = []
    brushes = world.get("brushes", [])
    for brush_index, brush in enumerate(brushes if isinstance(brushes, list) else []):
        b = _bounds(brush)
        if not b or _is_tool_brush(brush):
            continue
        dims = [b[i + 3] - b[i] for i in range(3)]
        thin = min(dims)
        if thin > 20.0 or max(dims) < 36.0:
            continue
        source_id = brush.get("id", f"source_index_{brush_index}")
        candidates.append({"brush_id": brush.get("id"), "source_brush_ids": [str(source_id)],
                           "source_classname": str(brush.get("classname", "")),
                           "source_purpose": str(brush.get("purpose", "")), "origin": list(_center(b)),
                           "halfsize": [max(0.5, d * 0.5) for d in dims], "angles": [0.0, 0.0, 0.0],
                           "candidate_stock_collision_class": "thin_axis_aligned_brush_candidate",
                           "operation": "clonebrushmodeltoscriptmodel",
                           "status": "experimental_unverified_in_game"})
    merged = merge_adjacent_collision_candidates(candidates)
    placements = merged["placements"]
    represented = {source_id for row in placements for source_id in row.get("source_brush_ids", [])}
    eligible = {str(brush.get("id", f"source_index_{index}"))
                for index, brush in enumerate(brushes if isinstance(brushes, list) else [])
                if isinstance(brush, dict) and not _is_tool_brush(brush)
                and (_bounds(brush) is not None)}
    budget = max(0, int(dynamic_entity_budget))
    return {"schema": "blackwing_stock_collision_approximation/1", "placements": placements,
            "count": len(placements), "raw_candidate_count": merged["input_count"],
            "merged_candidate_count": merged["merged_count"], "budget": budget,
            "budget_overage": max(0, len(placements) - budget),
            "within_conservative_budget": len(placements) <= budget,
            "unrepresented_collision_count": len(eligible - represented),
            "unrepresented_source_brush_ids": sorted(eligible - represented),
            "runtime_verified": False, "notes": [
                "Axis-aligned bounds are only a collision approximation; sloped, rotated, and detailed hulls are not preserved.",
                "Adjacent candidate boxes were merged only when they had matching axis-aligned cross-sections and touching/overlapping intervals; source brush IDs remain in the coverage record.",
                "The source report's thin stock brush classes require live push testing before use."]}


def negative_space_nav_obstacles(world: dict, doorways: Iterable[dict] = ()) -> dict:
    """Plan subtractive nav blockers from solid brush bounds and closed doorway boxes."""
    rows = []
    for brush in world.get("brushes", []):
        b = _bounds(brush)
        if not b or _is_tool_brush(brush):
            continue
        dims = [b[i + 3] - b[i] for i in range(3)]
        if max(dims) < 24 or min(dims) > 24:
            continue
        rows.append({"id": "wall_" + str(brush.get("id", len(rows))), "kind": "wall_negative_space",
                     "origin": list(_center(b)), "halfsize": [max(0.5, d * 0.5) for d in dims],
                     "angles": [0.0, 0.0, 0.0], "builtin": "createnavobstaclebybounds",
                     "active_when": "room_loaded", "status": "experimental_unverified_in_game"})
    for i, door in enumerate(doorways):
        b = _bounds(door)
        if not b:
            continue
        rows.append({"id": "doorway_%d" % i, "kind": "closed_door_navigation_blocker",
                     "origin": list(_center(b)), "halfsize": [max(0.5, (b[j + 3] - b[j]) * 0.5) for j in range(3)],
                     "angles": list(door.get("angles", [0.0, 0.0, 0.0])),
                     "builtin": "createnavobstaclebybounds", "active_when": "door_closed",
                     "destroy_on_open": True, "status": "experimental_unverified_in_game"})
    return {"schema": "blackwing_negative_space_nav_plan/1", "obstacles": rows, "count": len(rows),
            "source_navmesh_required": True, "adds_walkable_space": False, "runtime_verified": False,
            "limitation": "This can only subtract from a host map navmesh; it cannot add walking area inside an unsupported room."}


def build_modular_room_plan(world: dict, map_id: str, host_origin: Iterable[float] | None = None, yaw_degrees=0.0,
                            doorways: Iterable[dict] = (), dynamic_entity_budget: int = 240,
                            source_anchor: Iterable[float] | None = None, position_offset=(0.0, 0.0, 0.0),
                            unit_scale: float = 1.0, source_unit: str = "in",
                            target_unit: str = "game_unit", coordinate_transform: dict | None = None) -> dict:
    """Create the common plan consumed by Map Maker / Copy-Paste / future runtime adapters."""
    compatibility = analyze_room_compatibility(world, max_dynamic_entities=dynamic_entity_budget)
    host = select_flat_host(map_id)
    bounds = world.get("bounds")
    if not _bounds({"bounds": [*(bounds.get("min", [])), *(bounds.get("max", []))]} if isinstance(bounds, dict) else {}):
        # Some compiler reports store bounds as a dict; normalize it without guessing missing coordinates.
        if not isinstance(bounds, dict) or len(bounds.get("min", [])) < 3 or len(bounds.get("max", [])) < 3:
            raise ValueError("World package lacks a six-value source bounds record.")
        bounds6 = list(bounds["min"][:3]) + list(bounds["max"][:3])
    else:
        bounds6 = list(bounds["min"][:3]) + list(bounds["max"][:3])
    source_anchor_source = "explicit_parameter"
    if source_anchor is None:
        source_anchor = world.get("anchor_bo3") or world.get("source_anchor")
        source_anchor_source = "source_world_metadata" if source_anchor is not None else "bounds_center_reference"
    if coordinate_transform is not None:
        transform = MapCoordinateTransform.from_dict(coordinate_transform)
        source_anchor_source = "coordinate_transform_manifest"
        host_anchor_configured = bool(coordinate_transform.get("host_anchor_configured", True))
        host_anchor_source = coordinate_transform.get("runtime_anchor_source", "explicit_coordinate_transform_manifest")
    else:
        host_anchor_configured = host_origin is not None
        host_anchor_source = "explicit_caller_anchor" if host_anchor_configured else "unconfigured_virtual_origin"
        transform = MapCoordinateTransform(
            tuple(source_anchor) if source_anchor is not None else _center(bounds6),
            tuple(host_origin) if host_origin is not None else (0.0, 0.0, 0.0),
            tuple(position_offset), float(yaw_degrees), float(unit_scale), source_unit, target_unit)
    transformed_room_bounds = transform.transform_bounds(bounds6)
    collision = stock_collision_approximation(world, dynamic_entity_budget)
    nav = negative_space_nav_obstacles(world, doorways)
    collision = transform_spatial_record(collision, transform)
    nav = transform_spatial_record(nav, transform)
    placements = []
    for row in world.get("model_references", []) or []:
        if not isinstance(row, dict):
            continue
        placed = transform_spatial_record(row, transform)
        placements.append({
            "source_entity": row.get("entity"), "model": row.get("model"),
            "source_origin": row.get("origin"), "origin": placed.get("origin"),
            "source_angles": row.get("angles"), "angles": placed.get("angles"),
            "source_scale": row.get("scale", row.get("modelscale", row.get("modelscale_vec"))),
            "scale": placed.get("scale", placed.get("modelscale", placed.get("modelscale_vec"))),
            "coordinate_system": transform.target_frame,
            "placement_preserved_offline": True, "model_loaded": False,
        })
    source_components = transform_world_components(world, transform)
    spatial_counts = source_components["coordinate_transform"]["transformed_component_counts"]
    transformed_doors = transform_spatial_record(list(doorways), transform)
    alignment_audit = audit_map_alignment(source_components, collision_plan=collision,
                                         navigation_plan=nav, doorways=transformed_doors)
    alignment_checks = {
        "visual_geometry": {"source_brush_count": len(world.get("brushes") or world.get("geometry_brushes") or []),
                            "host_bounds": transformed_room_bounds, "status": "transformed_offline"},
        "collision": {"candidate_count": collision.get("count", 0),
                      "status": collision.get("runtime_status", "experimental_unverified_in_game")},
        "navigation": {"obstacle_count": nav.get("count", 0),
                       "status": "experimental_unverified_in_game"},
        "doorway_traversal": {"doorway_count": len(transformed_doors),
                              "status": "not_live_verified" if transformed_doors else "no_doorway_records_supplied"},
        "entity_components": {"counts": spatial_counts, "status": "transformed_offline"},
        "alignment_audit_status": alignment_audit["status"],
        "source_data_complete_for_all_alignment_checks": False,
    }
    return {"schema": "blackwing_modular_host_room_plan/1", "map_id": map_id,
            "host": host, "source_map_sha256": world.get("source_sha256"),
            "source_bounds": bounds6, "host_bounds": transformed_room_bounds,
            "compatibility": compatibility.to_dict(), "transform": transform.to_dict(),
            "coordinate_frame_configuration": {
                "source_origin_source": source_anchor_source,
                "host_anchor_source": str(host_anchor_source),
                "host_anchor_configured": host_anchor_configured,
                "source_unit": transform.source_unit, "target_unit": transform.target_unit,
                "yaw_degrees": transform.yaw_degrees, "position_offset": list(transform.position_offset),
                "unit_scale": transform.unit_scale,
                "runtime_verified": False,
            },
            "model_adapter": {"required": "REQ-EXT-02", "status": "blocked_missing_authorized_xmodel_registration",
                              "new_asset_namespaced": True},
            "material_adapter": {"required": "REQ-EXT-03", "status": "blocked_missing_authorized_material_clone_and_rebind",
                                 "original_material_refs": world.get("referenced_materials", [])},
            "original_model_placements": placements,
            "original_model_placement_count": len(placements),
            "original_models_rendered": False,
            "collision_plan": collision, "navigation_plan": nav,
            "connected_room_doorways": transformed_doors,
            "transformed_gameplay_components": {key: source_components.get(key, []) for key in (
                "entities", "entity_origins", "lights", "lighting", "lighting_environment", "triggers",
                "doors", "doorways", "room_connections", "player_spawns", "zombie_spawns",
                "perks", "buys", "wall_buys", "power_switches", "easter_egg_triggers",
                "wonder_weapon_components", "navigation", "navmesh", "navigation_waypoints", "effects")
                if key in source_components},
            "coordinate_component_manifest": {
                "schema": COORDINATE_TRANSFORM_SCHEMA,
                "transformed_source_component_counts": spatial_counts,
                "geometry_and_collision_audited_in_same_target_frame": True,
                "gameplay_and_lighting_audited_in_same_target_frame": True,
                "source_world_mutated": False,
                "runtime_verified": False,
            },
            "alignment_checks": alignment_checks, "alignment_audit": alignment_audit,
            "coordinate_transform_applied_to": ["geometry", "model_placements", "collision", "navigation",
                                                "doorways", "spawns", "entities", "lights", "triggers",
                                                "perks", "buys", "power", "quests", "effects"],
            "source_world_modified": False, "playable": False,
            "native_bo7_loading_verified": False, "stock_substitution": False,
            "external_requirements_for_original_room": list(UNAVAILABLE_NATIVE_REQUIREMENTS)}


def verify_acceptance_suite_v2(suite_root: str | Path) -> dict:
    """Check v2 room/door meshes and all texture hashes; no host/runtime is exercised."""
    root = Path(suite_root).resolve(strict=True)
    manifest_path = root / "acceptance_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema") != "blackwing_native_loader_acceptance/2":
        raise ValueError("Expected Blackwing native loader acceptance suite v2.")
    checked = []
    for name, row in manifest.get("meshes", {}).items():
        path = (root / row["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Missing or unsafe acceptance mesh: " + name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != row.get("sha256"):
            raise ValueError("Acceptance mesh hash mismatch: " + name)
        checked.append({"name": name, "sha256": digest, "verified": True})
    texture_rows = manifest.get("textures", {})
    for name, row in texture_rows.items():
        path = (root / row["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Missing or unsafe acceptance texture: " + name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != row.get("sha256"):
            raise ValueError("Acceptance texture hash mismatch: " + name)
        checked.append({"name": name, "sha256": digest, "verified": True})
    seam = manifest.get("connected_room_seam", {})
    axis = str(seam.get("axis", "X")).upper()
    axis_i = {"X": 0, "Y": 1, "Z": 2}.get(axis)
    if axis_i is None:
        raise ValueError("Acceptance suite v2 has an invalid seam axis.")
    room_a = manifest["meshes"]["bw_accept_room_a"]
    room_b = manifest["meshes"]["bw_accept_room_b"]
    room_a_seam = float(room_a["bounds_max"][axis_i])
    room_b_seam = float(room_b["bounds_min"][axis_i])
    seam_gap = abs(room_b_seam - room_a_seam)
    allowance = float(seam.get("max_seam_gap_inches", 0.01))
    opening_axes = [(i, "doorway_" + "xyz"[i]) for i in range(3) if i != axis_i]
    room_opening_pass = True
    for axis_index, range_key in opening_axes:
        opening = seam.get(range_key)
        if not isinstance(opening, list) or len(opening) != 2:
            room_opening_pass = False
            break
        lo = max(float(room_a["bounds_min"][axis_index]), float(room_b["bounds_min"][axis_index]))
        hi = min(float(room_a["bounds_max"][axis_index]), float(room_b["bounds_max"][axis_index]))
        room_opening_pass = room_opening_pass and hi >= max(lo, float(opening[0])) and lo <= min(hi, float(opening[1]))
    door = manifest["meshes"].get("bw_accept_door_ab")
    door_alignment_pass = bool(door) and room_opening_pass
    if door:
        door_seam_lo = float(door["bounds_min"][axis_i])
        door_seam_hi = float(door["bounds_max"][axis_i])
        coordinate = float(seam.get("coordinate", room_a_seam))
        door_alignment_pass = door_alignment_pass and door_seam_lo <= coordinate <= door_seam_hi
        for axis_index, range_key in opening_axes:
            opening = seam.get(range_key, [])
            door_alignment_pass = door_alignment_pass and len(opening) == 2 and \
                float(door["bounds_min"][axis_index]) <= float(opening[0]) and \
                float(door["bounds_max"][axis_index]) >= float(opening[1])
    seam_pass = seam_gap <= allowance and room_opening_pass and door_alignment_pass
    return {"schema": "blackwing_acceptance_v2_offline_check/1", "mesh_count": len(manifest.get("meshes", {})),
            "texture_count": len(texture_rows), "assets": checked, "seam_gap_inches": seam_gap,
            "seam_pass": seam_pass, "room_opening_pass": room_opening_pass,
            "doorway_mesh_alignment_pass": door_alignment_pass,
            "positive_gates": len(manifest.get("positive_gates", [])),
            "negative_gates": len(manifest.get("negative_rejection_tests", [])),
            "offline_integrity_pass": seam_pass, "runtime_verified": False,
            "bo7_success": False}

