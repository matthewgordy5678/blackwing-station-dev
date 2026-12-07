"""Source-evidenced offline lighting extraction for Blackwing map imports.

Reads text ``.map_ents`` records and preserves source light/environment values in
a portable JSON report. The intensity curve is a preview heuristic only; this
module does not write BO7 lightmaps, register native lights, or prove in-game
brightness, shadows, fog, or emissive behavior.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path


_BLOCK_RE = re.compile(r"\{([^{}]*)\}", re.S)
_KV_RE = re.compile(r'"((?:\\.|[^"\\])*)"\s+"((?:\\.|[^"\\])*)"')
_ENV_WORDS = ("fog", "sky", "smoke", "particle", "dust", "atmosphere", "weather", "fx")
_WORLD_LIGHT_WORDS = ("sun", "ambient", "fog", "sky", "lightmap", "exposure", "bloom", "environment")


def _unescape(value: str) -> str:
    """Decode only the quote/backslash escapes commonly used in map entity text."""
    return re.sub(r"\\([\\\"])", r"\1", value)


def _parse_entities(text: str) -> list[dict[str, str]]:
    entities = []
    for match in _BLOCK_RE.finditer(text):
        pairs = ((_unescape(k), _unescape(v)) for k, v in _KV_RE.findall(match.group(1)))
        row = {}
        for key, value in pairs:
            row[key] = value
        if row:
            entities.append(row)
    return entities


def _number(raw: str | None, *, field: str, entity_index: int, warnings: list[dict]) -> float | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        warnings.append({"entity_index": entity_index, "field": field, "status": "invalid_numeric_source",
                         "raw_value": str(raw)})
        return None
    if not math.isfinite(value):
        warnings.append({"entity_index": entity_index, "field": field, "status": "non_finite_source",
                         "raw_value": str(raw)})
        return None
    return value


def _vector(raw: str | None, *, field: str, entity_index: int, warnings: list[dict]) -> list[float] | None:
    if raw is None or not str(raw).strip():
        return None
    pieces = [piece for piece in re.split(r"[\s,]+", str(raw).strip()) if piece]
    if len(pieces) != 3:
        warnings.append({"entity_index": entity_index, "field": field, "status": "invalid_vector_source",
                         "raw_value": str(raw)})
        return None
    values = [_number(value, field=field, entity_index=entity_index, warnings=warnings) for value in pieces]
    return values if all(value is not None for value in values) else None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


_VOLUME_CLASSES = ("volume_exposure", "volume_litfog", "volume_worldfog")
_SPOT_KEYS = ("def", "PRIMARY_TYPE", "fov_outer", "stops", "cut_on", "bake_intensity_scale",
              "falloffdistance", "shadowUpdate", "superellipse", "lightingstate1")
_WORLD_SETTING_KEYS = ("fsi", "lutmaterial", "skyboxmodel", "newsun", "lightingquality", "samplescale",
                       "sky_intensity_factor0", "sky_intensity_factor1", "numSpotShadowSlices", "numOmniShadowSlices")
_LAMP_WORDS = ("lamp", "light", "glow", "flicker", "chand", "candle", "torch", "lantern", "spark", "fire", "flame", "bulb")


def _volume_bounds(entity: dict) -> dict | None:
    """Axis-aligned box from the 6 brush planes (+-x/y/z, distance = half extent) around origin."""
    try:
        ox, oy, oz = (float(v) for v in entity["origin"].split())
        d = []
        for i in range(6):
            d.append(float(entity[f"plane{i}"].split()[3]))
    except (KeyError, ValueError, IndexError):
        return None
    # plane0 -x, plane1 +x, plane2 -y, plane3 +y, plane4 -z, plane5 +z (as exported by Radiant)
    return {"min": [ox - d[0] + 0.0, oy - d[2], oz - d[4]], "max": [ox + d[1], oy + d[3], oz + d[5]],
            "note": "approximate: planes read as offsets from origin, source-derived not runtime-verified"}


def _extract_visual_extras(entities: list[dict]) -> dict:
    """Source-only additions (12-06 Claude 3): exposure/fog volumes, world settings, lamp-like fx, spot params."""
    volumes = []
    fxdefs: dict[str, int] = {}
    for e in entities:
        cn = (e.get("classname") or "").casefold()
        if cn in _VOLUME_CLASSES:
            row = {"classname": cn, "name": e.get("name"), "origin": e.get("origin"),
                   "bounds": _volume_bounds(e)}
            for k in ("evmin", "evmax", "evcmp", "priority", "fogtime", "fsi", "fsi_1", "fsi_2",
                      "ambientIntensity", "ambientColor", "ENABLE_SUN", "ENABLE_SUN_FOG", "DISABLE_FOG"):
                if k in e:
                    row[k] = e[k]
            volumes.append(row)
        elif cn == "fx" and e.get("fxdef"):
            fxdefs[e["fxdef"]] = fxdefs.get(e["fxdef"], 0) + 1
    lamp_like = {k: v for k, v in sorted(fxdefs.items(), key=lambda kv: -kv[1])
                 if any(w in k.casefold() for w in _LAMP_WORDS)}
    return {"volumes": volumes, "fx_definitions": dict(sorted(fxdefs.items(), key=lambda kv: -kv[1])),
            "lamp_like_fx_definitions": lamp_like}


def _convert_lighting_uncached(map_ents_path: str, out_path: str) -> dict:
    """Extract source lighting and environment records without inventing values.

    Kept the existing function name and top-level report fields for callers. New
    fields distinguish source values from the legacy, unverified preview curve.
    """
    source_path = Path(map_ents_path).expanduser().resolve(strict=True)
    output_path = Path(out_path).expanduser().resolve()
    if output_path == source_path:
        raise ValueError("Lighting report output must not overwrite its source map_ents file.")
    raw_bytes = source_path.read_bytes()
    text = raw_bytes.decode("utf-8", errors="replace")
    entities = _parse_entities(text)
    warnings: list[dict] = []
    lights = []
    worldspawn: dict[str, str] = {}
    environment_entities = []
    class_counts: dict[str, int] = {}

    for entity_index, entity in enumerate(entities):
        classname = (entity.get("classname") or "").strip()
        folded_class = classname.casefold()
        class_counts[classname or "<missing>"] = class_counts.get(classname or "<missing>", 0) + 1
        if folded_class == "worldspawn":
            worldspawn = entity
            continue

        if folded_class == "light" or folded_class.startswith("light_"):
            origin = _vector(entity.get("origin"), field="origin", entity_index=entity_index, warnings=warnings)
            color_raw = entity.get("_color")
            color_source = _vector(color_raw, field="_color", entity_index=entity_index, warnings=warnings)
            intensity_key = "intensity" if "intensity" in entity else "light" if "light" in entity else None
            raw_intensity = entity.get(intensity_key) if intensity_key else None
            intensity = (_number(raw_intensity, field=intensity_key or "intensity", entity_index=entity_index,
                                 warnings=warnings) if raw_intensity is not None else None)
            radius_key = "radius" if "radius" in entity else None
            radius = (_number(entity.get(radius_key), field=radius_key, entity_index=entity_index,
                              warnings=warnings) if radius_key else None)
            if origin is None:
                warnings.append({"entity_index": entity_index, "classname": classname,
                                 "status": "light_missing_valid_origin"})

            # Preserve prior field for compatibility, but explicitly label it as
            # an unverified preview curve, never as a measured BO7 value.
            suggested = None
            if intensity is not None:
                suggested = round(min(2.0, max(0.05, math.log1p(max(0.0, intensity)) * 0.35)), 3)
            color_clamped = ([round(min(1.0, max(0.0, value)), 3) for value in color_source]
                             if color_source is not None else None)
            lights.append({
                "entity_index": entity_index,
                "classname": classname,
                "targetname": entity.get("targetname"),
                "origin_xyz": origin,
                "origin_source": entity.get("origin"),
                "color_rgb": color_clamped,
                "color_source_rgb": color_source,
                "color_source_text": color_raw,
                "bo3_intensity": intensity,
                "intensity_source_key": intensity_key,
                "intensity_source_text": raw_intensity,
                "bo7_normalized_intensity": suggested,
                "suggested_preview_intensity": suggested,
                "intensity_mapping_status": "heuristic_unverified_not_live_calibrated",
                "radius_in": radius,
                "radius_source_text": entity.get("radius"),
                "spot_parameters": {k: entity[k] for k in _SPOT_KEYS if k in entity},
                "source_properties": entity,
                "runtime_verified": False,
            })
            continue

        if any(word in folded_class for word in _ENV_WORDS) or any(
                any(word in key.casefold() for word in _ENV_WORDS) for key in entity):
            environment_entities.append({
                "entity_index": entity_index,
                "classname": classname,
                "targetname": entity.get("targetname"),
                "origin_source": entity.get("origin"),
                "source_properties": entity,
                "converted": False,
                "status": "source_record_preserved_conversion_not_implemented",
            })

    sun_fields = {"suncolor": "1.0 0.95 0.9", "sundirection": "-45 45 0", "sunlight": "1.0", "ambient": "0.2"}
    defaults_applied = [key for key, default in sun_fields.items() if key not in worldspawn]
    legacy_sun = {key: worldspawn.get(key, default) for key, default in sun_fields.items()}
    source_environment = {key: value for key, value in worldspawn.items()
                          if any(word in key.casefold() for word in _WORLD_LIGHT_WORDS)}
    fog_keys = {key: value for key, value in source_environment.items() if "fog" in key.casefold()}
    emissive_material_status = {
        "source": "not_read_by_map_ents_lighting_converter",
        "status": "requires_material_or_texture_source_input",
        "runtime_verified": False,
    }
    report = {
        "schema": "blackwing.universal-lighting-converter/1",
        "mode": "works_offline_source_extraction",
        "source": str(source_path),
        "source_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "source_entity_count": len(entities),
        "source_entity_class_counts": class_counts,
        "worldspawn_sun": legacy_sun,
        "worldspawn_defaults_applied": defaults_applied,
        "worldspawn_environment_source_values": source_environment,
        "fog_source_values": fog_keys,
        "world_settings": {k: worldspawn[k] for k in _WORLD_SETTING_KEYS if k in worldspawn},
        "visual_extras": _extract_visual_extras(entities),
        "sun_values_in_map_ents": any(k in worldspawn for k in ("suncolor", "sunlight", "sundirection")),
        "fog_conversion_status": "source_preserved_not_mapped_to_runtime",
        "emissive_materials": emissive_material_status,
        "light_count": len(lights),
        "lights_truncated_count": max(0, len(lights) - 512),
        "lights": lights[:512],
        "environment_entities": environment_entities,
        "baked_lighting": {
            "present_in_map_ents": False,
            "status": "not_represented_in_this_source_format",
            "requires_lightmap_or_world_asset_input": True,
        },
        "warnings": warnings,
        "runtime_status": "offline_extraction_only_unverified_in_game",
        "runtime_verified": False,
        "limits": [
            "This reads text entity records only; it does not parse BO3 baked lightmaps or world assets.",
            "Intensity suggestions are a heuristic, not a BO7 calibration or lighting conversion result.",
            "Fog, emissive materials, particles, shadows, and environment entities are preserved/reported but not registered in BO7.",
        ],
    }
    _atomic_json_write(output_path, report)
    return {"light_count": len(lights), "out": str(output_path), "warnings": len(warnings),
            "runtime_verified": False, "source_sha256": report["source_sha256"]}


def convert_lighting_from_map_ents(map_ents_path: str, out_path: str, *,
                                   cache_root: str | os.PathLike | None = None,
                                   use_cache: bool = True) -> dict:
    """Extract source lighting, optionally reusing a verified local cache.

    Cache identity covers the input's shared SHA-256 identity, this converter's
    source hash, and the report schema/options. A hit is accepted only after
    cached output SHA-256 verification. The report remains source extraction
    only and never claims BO7 light registration or runtime fidelity. Set
    ``use_cache=False`` to preserve the direct uncached path.
    """
    if not use_cache:
        return _convert_lighting_uncached(map_ents_path, out_path)

    source_resolved = Path(map_ents_path).expanduser().resolve(strict=True)
    output_resolved = Path(out_path).expanduser().resolve()
    selected_cache = (cache_root or os.environ.get("BW_LIGHTING_CACHE_DIR") or
                      (Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".blackwing")) /
                       "Blackwing" / "cache" / "lighting"))

    try:
        import bw_build_cache
    except ImportError:  # package-style import when tools is imported as a package
        from . import bw_build_cache

    converter_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    cached = bw_build_cache.run_cached(
        "lighting-report", map_ents_path, out_path,
        lambda source, output: _convert_lighting_uncached(source, output),
        tool_version=converter_hash,
        options={"report_schema": "blackwing.universal-lighting-converter/1",
                 "source_preservation": True,
                 # The report contains these paths; include them so a shared
                 # content-addressed cache cannot replay a stale path string.
                 "source_path": str(source_resolved),
                 "output_path": str(output_resolved)},
        cache_root=selected_cache,
    )
    report = json.loads(output_resolved.read_text(encoding="utf-8-sig"))
    return {
        "light_count": report.get("light_count", 0),
        "out": str(output_resolved),
        "warnings": len(report.get("warnings", [])),
        "runtime_verified": False,
        "source_sha256": report.get("source_sha256"),
        "cache_hit": bool(cached.get("cache_hit")),
        "cache_ms": cached.get("ms"),
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map_ents_path")
    parser.add_argument("out_path")
    parser.add_argument("--cache-dir", help="Optional content-verified cache folder.")
    args = parser.parse_args()
    print(json.dumps(convert_lighting_from_map_ents(args.map_ents_path, args.out_path,
                                                    cache_root=args.cache_dir), indent=2))
