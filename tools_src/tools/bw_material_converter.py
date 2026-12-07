"""Source-evidence material mapping for Blackwing's offline converters.

This module turns the existing GrayWolf ``<map>.materials.json`` records into
an explicit Godot 4 StandardMaterial3D property plan.  It preserves source
texture references and alpha/emissive semantics when the source record proves
them.  It does not compile a BO7 material or claim native BO7 registration.

Usage:
    py -3.12 tools/bw_material_converter.py input.materials.json output.json
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import sys
import tempfile
from typing import Any


_CHANNEL_ALIASES = {
    "albedo": ("albedo", "basecolor", "base_color", "color", "colour", "diffuse", "colormap"),
    "alpha": ("alpha_map", "alphamap", "opacity_map", "opacitymap", "alpha_texture", "alphatexture", "opacity", "mask"),
    "normal": ("normal", "normal_map", "normalmap", "normaltexture"),
    "roughness": ("roughness", "roughness_map", "roughnessmap"),
    "occlusion": ("occlusion", "ao", "ambient_occlusion", "ambientocclusion"),
    "emissive": ("emissive", "emission", "emissive_map", "emissivemap", "emission_map"),
}
_ALPHA_MODES = {
    "opaque": "OPAQUE", "none": "OPAQUE", "off": "OPAQUE",
    "mask": "MASK", "cutout": "MASK", "alpha_test": "MASK", "alphatest": "MASK", "scissor": "MASK",
    "blend": "BLEND", "transparent": "BLEND", "translucent": "BLEND",
    "auto": "UNSPECIFIED", "": "UNSPECIFIED",
}
_FAMILY_HINTS = {
    "TRANSPARENT_GLASS": ("glass", "window", "translucent", "water", "ice", "crystal"),
    "ALPHA_TEST_FOLIAGE": ("foliage", "leaf", "leaves", "tree", "bush", "vine", "fence", "grate",
                            "chainlink", "wire", "ivy", "grass"),
    "SMOKE_PARTICLE": ("smoke", "fog", "cloud", "steam", "dust", "mist", "particle", "fx_"),
    "ANIMATED_SCROLL": ("scroll", "anim", "flicker", "pan"),
    "FILM_SCREEN": ("film", "projector", "reel", "movie_screen"),
    "EMISSIVE_GLOW": ("emissive", "neon", "lamp", "light", "bulb", "glow", "lava", "fire", "sign", "screen"),
}


def _texture_path(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        for key in ("path", "file", "uri", "source"):
            path = value.get(key)
            if isinstance(path, str) and path.strip():
                return path.strip()
    return None


def _channel_refs(material: dict) -> dict[str, str]:
    """Read known channel names from the source schema without guessing paths."""
    result: dict[str, str] = {}
    aliases = {alias: role for role, values in _CHANNEL_ALIASES.items() for alias in values}
    container_aliases = {**aliases, "alpha": "alpha"}

    for container_name in ("images", "textures"):
        container = material.get(container_name)
        if not isinstance(container, dict):
            continue
        for key, value in container.items():
            normalized = str(key).lower().replace("-", "_").replace(" ", "_")
            role = container_aliases.get(normalized)
            if role is None:
                # Name suffixes are useful only to identify a channel; a path
                # still has to be explicitly present in the source record.
                if normalized.endswith(("_e", "_emi", "_emissive")):
                    role = "emissive"
                elif normalized.endswith(("_a", "_alpha", "_opacity")):
                    role = "alpha"
                elif normalized.endswith(("_n", "_normal")):
                    role = "normal"
                elif normalized.endswith(("_c", "_col", "_albedo")):
                    role = "albedo"
            path = _texture_path(value)
            if role and path and role not in result:
                result[role] = path

    for role, names in _CHANNEL_ALIASES.items():
        for key in names:
            path = _texture_path(material.get(key))
            if path:
                result[role] = path
                break
    return result


def _resolve_path(path: str, source_root: str | os.PathLike[str] | None) -> tuple[str | None, bool]:
    candidate = Path(path).expanduser()
    if not candidate.is_absolute() and source_root is not None:
        candidate = Path(source_root).expanduser() / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return None, False
    if not resolved.is_file():
        return None, False
    return str(resolved), True


def _display_path(path: str, resolved: str | None, source_root: str | os.PathLike[str] | None) -> str:
    """Keep resource references portable and avoid embedding workstation paths."""
    if resolved and source_root is not None:
        try:
            return Path(resolved).relative_to(Path(source_root).expanduser().resolve()).as_posix()
        except (OSError, ValueError):
            return Path(resolved).name
    candidate = Path(path)
    return candidate.as_posix() if not candidate.is_absolute() else candidate.name


def _image_alpha_evidence(path: str | None) -> dict:
    """Inspect a resolved color image for non-opaque alpha; never infer mode."""
    if not path:
        return {"checked": False, "has_alpha_channel": False, "varies": False, "status": "no_resolved_albedo"}
    try:
        from PIL import Image
        with Image.open(path) as image:
            if "A" not in image.getbands():
                return {"checked": True, "has_alpha_channel": False, "varies": False, "status": "no_alpha_channel"}
            extrema = image.getchannel("A").getextrema()
        low, high = int(extrema[0]), int(extrema[1])
        return {
            "checked": True,
            "has_alpha_channel": True,
            "varies": low != high,
            "min": low,
            "max": high,
            "non_opaque_pixels_possible": low < 255,
            "status": "varying_alpha_channel" if low < high and low < 255 else
                      "constant_non_opaque_alpha" if low < 255 else "all_opaque_alpha_channel",
        }
    except Exception as exc:  # Pillow is optional for source audit; keep the reason explicit.
        return {"checked": False, "has_alpha_channel": False, "varies": False,
                "status": "alpha_inspection_unavailable", "note": str(exc)[:180]}


def _explicit_alpha_mode(material: dict) -> tuple[str, list[str]]:
    evidence = []
    for key in ("alpha_mode", "alphaMode", "alpha", "blend_mode", "blendMode"):
        value = material.get(key)
        if isinstance(value, str):
            normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
            if normalized in _ALPHA_MODES:
                mode = _ALPHA_MODES[normalized]
                if mode != "UNSPECIFIED":
                    evidence.append(key)
                    return mode, evidence
    for key in ("opacity", "alpha_factor", "opacity_factor"):
        value = material.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            if 0.0 <= float(value) < 0.999:
                evidence.append(key)
                return "BLEND", evidence
    for key in ("base_color_factor", "baseColorFactor", "albedo_factor", "albedoFactor"):
        value = material.get(key)
        if isinstance(value, (list, tuple)) and len(value) >= 4:
            alpha = value[3]
            if isinstance(alpha, (int, float)) and not isinstance(alpha, bool) and math.isfinite(float(alpha)):
                if 0.0 <= float(alpha) < 0.999:
                    evidence.append(key)
                    return "BLEND", evidence
    return "UNSPECIFIED", evidence


def _family_hint(name: str) -> str | None:
    lowered = name.lower()
    for category, words in _FAMILY_HINTS.items():
        if any(word in lowered for word in words):
            return category
    return None


def _effect_requirements(name_hint: str | None) -> dict:
    """Report effect work that cannot be inferred from a material row alone.

    This deliberately does not try to parse guessed animation/particle field
    names. The existing material sidecar schema has no verified representation
    for particle emitters, film playback, or time-varying UVs.
    """
    if name_hint == "SMOKE_PARTICLE":
        return {
            "family_hint": name_hint,
            "evidence": "material_name_only",
            "material_alpha_can_be_mapped_offline": True,
            "particle_behavior": "not_converted_requires_source_effect_system_data",
            "animated_motion": "not_in_material_sidecar_contract",
            "bo7_runtime_status": "blocked_no_verified_effect_registration",
        }
    if name_hint == "ANIMATED_SCROLL":
        return {
            "family_hint": name_hint,
            "evidence": "material_name_only",
            "static_texture_can_be_mapped_offline": True,
            "time_varying_uv_or_frame_animation": "not_converted_no_verified_sidecar_fields",
            "bo7_runtime_status": "blocked_no_verified_custom_material_registration",
        }
    if name_hint == "FILM_SCREEN":
        return {
            "family_hint": name_hint,
            "evidence": "material_name_only",
            "static_screen_texture_can_be_mapped_offline": True,
            "film_reel_playback": "not_converted_requires_source_sequence_or_playback_data",
            "bo7_runtime_status": "blocked_no_verified_effect_registration",
        }
    if name_hint in {"TRANSPARENT_GLASS", "ALPHA_TEST_FOLIAGE"}:
        return {
            "family_hint": name_hint,
            "evidence": "material_name_only",
            "alpha_behavior": "requires_explicit_source_alpha_mode_and_resolved_alpha_data",
            "bo7_runtime_status": "blocked_no_verified_custom_material_registration",
        }
    return {"family_hint": name_hint, "evidence": "material_name_only" if name_hint else "none"}


def classify_material(mat: dict, source_root: str | os.PathLike[str] | None = None) -> dict:
    """Return a source-evidenced offline target plan; no native BO7 success is implied.

    Name matches are suggestions only. Alpha behavior is selected only when
    the source record explicitly declares it (or gives an opacity factor).
    Alpha textures are resolved relative to ``source_root`` when provided.
    """
    if not isinstance(mat, dict):
        raise TypeError("material row must be a JSON object")

    name = str(mat.get("name") or "")
    refs = _channel_refs(mat)
    resolved: dict[str, dict] = {}
    for role, ref in refs.items():
        absolute, found = _resolve_path(ref, source_root)
        resolved[role] = {"source_ref": _display_path(ref, absolute, source_root), "resolved": found,
                          "source_path": _display_path(ref, absolute, source_root) if found else None,
                          "_local_path": absolute if found else None}

    alpha_mode, alpha_evidence = _explicit_alpha_mode(mat)
    albedo_path = resolved.get("albedo", {}).get("_local_path") if resolved.get("albedo", {}).get("resolved") else None
    alpha_image = _image_alpha_evidence(albedo_path)
    alpha_map_resolved = bool(resolved.get("alpha", {}).get("resolved"))
    image_has_nonopaque_alpha = bool(alpha_image.get("non_opaque_pixels_possible"))
    alpha_source_available = alpha_map_resolved or image_has_nonopaque_alpha
    if image_has_nonopaque_alpha:
        alpha_evidence.append("resolved_albedo_alpha_channel")
    if alpha_map_resolved:
        alpha_evidence.append("resolved_alpha_map")

    name_hint = _family_hint(name)
    emissive_declared = bool(refs.get("emissive")) or any(
        isinstance(mat.get(k), (int, float)) and not isinstance(mat.get(k), bool) and float(mat.get(k)) > 0
        for k in ("emission_strength", "emissive_strength", "emission_energy")
    )
    emissive_resolved = bool(resolved.get("emissive", {}).get("resolved"))
    opacity_value = next((float(mat[k]) for k in ("opacity", "alpha_factor", "opacity_factor")
                          if isinstance(mat.get(k), (int, float)) and not isinstance(mat.get(k), bool)
                          and math.isfinite(float(mat.get(k)))), None)

    if alpha_mode == "MASK":
        category = "ALPHA_TEST_FOLIAGE" if name_hint == "ALPHA_TEST_FOLIAGE" else "ALPHA_TEST"
    elif alpha_mode == "BLEND" and name_hint == "TRANSPARENT_GLASS":
        category = "TRANSPARENT_GLASS"
    elif alpha_mode == "BLEND":
        category = "TRANSPARENT"
    elif alpha_mode == "UNSPECIFIED" and (alpha_map_resolved or image_has_nonopaque_alpha):
        category = "ALPHA_SEMANTICS_UNRESOLVED"
    elif emissive_declared:
        category = "EMISSIVE_GLOW"
    elif alpha_mode == "OPAQUE":
        category = "EMISSIVE_GLOW" if emissive_declared else "SOLID"
    elif name_hint in ("TRANSPARENT_GLASS", "ALPHA_TEST_FOLIAGE", "SMOKE_PARTICLE",
                       "ANIMATED_SCROLL", "FILM_SCREEN"):
        category = "NON_SOLID_CANDIDATE_UNVERIFIED"
    else:
        category = "SOLID_CANDIDATE"

    alpha_cutoff = mat.get("alpha_cutoff", mat.get("alphaCutoff"))
    if not (isinstance(alpha_cutoff, (int, float)) and not isinstance(alpha_cutoff, bool)
            and math.isfinite(float(alpha_cutoff)) and 0.0 <= float(alpha_cutoff) <= 1.0):
        alpha_cutoff = None

    props: dict[str, Any] = {}
    for role, target_key in (("albedo", "albedo_texture"), ("normal", "normal_texture"),
                             ("roughness", "roughness_texture"), ("occlusion", "ao_texture")):
        if resolved.get(role, {}).get("resolved"):
            props[target_key] = resolved[role]["source_path"]
    if resolved.get("roughness", {}).get("resolved"):
        rough = mat.get("roughness")
        if isinstance(rough, dict) and rough.get("channel"):
            props["roughness_channel"] = str(rough["channel"])
        if isinstance(rough, dict) and isinstance(rough.get("invert"), bool):
            props["roughness_invert"] = rough["invert"]

    source_semantics_ready = False
    alpha_status = "not_applicable"
    if alpha_mode in ("MASK", "BLEND"):
        if alpha_source_available:
            source_semantics_ready = True
            if alpha_mode == "MASK":
                props["transparency"] = "alpha_scissor"
                props["alpha_scissor_threshold"] = alpha_cutoff if alpha_cutoff is not None else 0.5
                props["alpha_scissor_threshold_source"] = "source" if alpha_cutoff is not None else "Godot target default"
            else:
                props["transparency"] = "alpha"
                if opacity_value is not None:
                    props["albedo_alpha_factor"] = opacity_value
            alpha_status = "source_semantics_and_alpha_texture_resolved"
        elif opacity_value is not None and alpha_mode == "BLEND":
            source_semantics_ready = True
            props["transparency"] = "alpha"
            props["albedo_alpha_factor"] = opacity_value
            alpha_status = "source_opacity_factor_only"
        else:
            alpha_status = "blocked_missing_resolved_alpha_source"
    elif alpha_mode == "UNSPECIFIED" and (alpha_map_resolved or image_has_nonopaque_alpha):
        alpha_status = "blocked_source_alpha_mode_unspecified"
    elif alpha_mode == "OPAQUE":
        source_semantics_ready = True
        alpha_status = "source_declares_opaque"

    if emissive_resolved:
        props["emission_enabled"] = True
        props["emission_texture"] = resolved["emissive"]["source_path"]
    emission_strength = next((float(mat[k]) for k in ("emission_strength", "emissive_strength", "emission_energy")
                              if isinstance(mat.get(k), (int, float)) and not isinstance(mat.get(k), bool)
                              and math.isfinite(float(mat.get(k))) and float(mat.get(k)) >= 0), None)
    if emission_strength is not None:
        props["emission_energy_multiplier"] = emission_strength
    emissive_status = ("source_emissive_map_resolved" if emissive_resolved else
                       "source_strength_only" if emission_strength is not None else
                       "blocked_missing_emissive_texture" if emissive_declared else "not_applicable")

    unresolved_channels = sorted(role for role, row in resolved.items() if not row["resolved"])
    if alpha_mode in ("MASK", "BLEND") and not source_semantics_ready:
        godot_status = "blocked_missing_alpha_source_or_semantics"
    elif alpha_status == "blocked_source_alpha_mode_unspecified":
        godot_status = "blocked_source_alpha_mode_unspecified"
    elif name_hint in ("TRANSPARENT_GLASS", "ALPHA_TEST_FOLIAGE", "SMOKE_PARTICLE") and alpha_mode == "UNSPECIFIED":
        godot_status = "blocked_source_material_semantics_unverified"
    elif emissive_declared and not (emissive_resolved or emission_strength is not None):
        godot_status = "blocked_missing_emissive_source"
    elif unresolved_channels:
        godot_status = "partial_unresolved_source_textures"
    else:
        godot_status = "offline_mapping_ready_not_runtime_verified"

    bo7_status = "blocked_no_verified_custom_bo7_material_registration"
    features = []
    if alpha_mode == "MASK" and source_semantics_ready:
        features.append("alpha_test")
    elif alpha_mode == "BLEND" and source_semantics_ready:
        features.append("transparent_blend")
    if emissive_resolved or emission_strength is not None:
        features.append("emissive")

    return {
        "name": name,
        "category": category,
        "category_hint_from_name_only": name_hint,
        "effect_conversion_requirements": _effect_requirements(name_hint),
        # Compatibility alias retained for existing consumers of schema v1.
        # Unlike the old classifier, it reports source evidence rather than
        # inferring BLEND/MASK from a material name.
        "alpha_mode": alpha_mode,
        "source_alpha_mode": alpha_mode,
        "source_alpha_evidence": sorted(set(alpha_evidence)),
        "alpha_source_status": alpha_status,
        "alpha_cutoff": alpha_cutoff,
        "alpha_image_evidence": alpha_image,
        "source_textures": {role: {key: value for key, value in row.items() if not key.startswith("_")}
                            for role, row in resolved.items()},
        "unresolved_texture_channels": unresolved_channels,
        "features_prepared": features,
        "godot_material_plan": {
            "material_type": "StandardMaterial3D",
            "status": godot_status,
            "properties": props,
            "runtime_verified": False,
        },
        "emissive_status": emissive_status,
        "bo7_support": bo7_status,
        "bo7_missing_requirement": "authorized BO7 material/shader registration interface with verified channel bindings",
        "godot_support": "OFFLINE_MAPPING_ONLY_NOT_RUNTIME_VERIFIED" if godot_status == "offline_mapping_ready_not_runtime_verified" else godot_status.upper(),
    }


def convert_materials_file(materials_json_path: str, out_path: str) -> dict:
    source_path = Path(materials_json_path).expanduser().resolve(strict=True)
    with source_path.open("r", encoding="utf-8", errors="replace") as stream:
        raw = json.load(stream)
    if isinstance(raw, dict):
        mats = raw.get("materials")
    elif isinstance(raw, list):
        mats = raw
    else:
        raise ValueError("materials input must be a JSON array or an object with a materials array")
    if not isinstance(mats, list):
        raise ValueError("materials input is missing a materials array")

    converted = []
    skipped = []
    for index, material in enumerate(mats):
        if not isinstance(material, dict):
            skipped.append({"index": index, "reason": "row_is_not_an_object"})
            continue
        converted.append(classify_material(material, source_path.parent))

    counts: dict[str, int] = {}
    for row in converted:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    report = {
        "schema": "blackwing.universal-material-conversion/2",
        "mode": "offline_source_evidenced_material_mapping",
        "source": source_path.name,
        "total_materials": len(converted),
        "skipped_rows": skipped,
        "category_counts": counts,
        "bo7_runtime_status": "blocked_no_verified_custom_bo7_material_registration",
        "native_bo7_verified": False,
        "materials": converted,
    }
    output = Path(out_path).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=str(output.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        os.replace(temp_name, output)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise
    return {"total_materials": len(converted), "category_counts": counts, "out": str(output),
            "native_bo7_verified": False, "skipped_rows": len(skipped)}


# ---------------------------------------------------------------------------------------------------
# Techset evidence layer. The exported techset name is real source data (not a guess from the material
# NAME), measured over 49,444 GrayWolf materials on 2026-12-05. It identifies a shader FAMILY. It does
# not prove an alpha mode: 738 of 1,046 alpha-test techsets still say alpha "auto". So this layer only
# REPORTS the family and any gap between family and declared alpha; it never changes alpha_mode, the
# Godot plan, or any BO7 status.
# ---------------------------------------------------------------------------------------------------
TECHSET_SCHEMA = "blackwing.material-techset-evidence/1"
_TECHSET_FAMILIES = (
    ("glass", "GLASS"), ("emissive_scroll", "EMISSIVE_SCROLL"), ("scroll", "SCROLL"), ("emissive", "EMISSIVE"),
    ("water", "WATER"), ("lava", "LAVA"), ("vegetation", "VEGETATION"), ("alphatest", "ALPHA_TEST"),
    ("transparent", "TRANSPARENT"), ("decal", "DECAL"), ("flag", "CLOTH"), ("cloth", "CLOTH"),
    ("fxanim", "VERTEX_ANIM"), ("backlit", "BACKLIT"), ("sky", "SKY"),
)
# Families whose shader needs per-frame data that nothing in the sidecar describes.
_TECHSET_BEHAVIOUR = {
    "SCROLL": "uv_scroll_rate_not_in_sidecar", "EMISSIVE_SCROLL": "uv_scroll_rate_not_in_sidecar",
    "WATER": "flow_and_wave_parameters_not_in_sidecar", "LAVA": "flow_and_glow_parameters_not_in_sidecar",
    "CLOTH": "cloth_motion_not_in_sidecar", "VERTEX_ANIM": "vertex_animation_curve_not_in_sidecar",
    "VEGETATION": "wind_motion_not_in_sidecar",
}
# Alpha mode a family normally uses, from the same measurement. Only families where the data is lopsided.
_TECHSET_EXPECTED_ALPHA = {"ALPHA_TEST": "MASK", "VEGETATION": "MASK", "DECAL": "MASK", "TRANSPARENT": "BLEND"}


def techset_family(material: dict):
    raw = material.get("techset") if isinstance(material, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return None, ""
    name = raw.split("#")[0].split("/")[-1].lower()
    for word, family in _TECHSET_FAMILIES:
        if word in name:
            return family, name
    return None, name


def techset_evidence(material: dict, row: dict) -> dict:
    family, name = techset_family(material)
    expected = _TECHSET_EXPECTED_ALPHA.get(family)
    declared = row.get("source_alpha_mode", "UNSPECIFIED")
    gap = None
    if expected and declared == "UNSPECIFIED":
        gap = "techset_suggests_%s_but_source_alpha_mode_unspecified" % expected
    elif expected and declared not in (expected, "UNSPECIFIED"):
        # Informational only. Reveal/dissolve techsets ("lit_transparent_reveal*") are named
        # "transparent" yet are cutout-driven, so a mismatch here is a prompt to look, not an error.
        gap = "techset_suggests_%s_but_source_declares_%s" % (expected, declared)
    return {"schema": TECHSET_SCHEMA, "techset": name or None, "family": family,
            "expected_alpha_mode": expected, "alpha_semantics_gap": gap,
            "unconverted_behaviour": _TECHSET_BEHAVIOUR.get(family),
            "changes_conversion": False}


_classify_material_core = classify_material


def classify_material(mat: dict, source_root=None) -> dict:  # noqa: F811 - wraps the evidence-gated classifier
    row = _classify_material_core(mat, source_root)
    row["techset_evidence"] = techset_evidence(mat, row)
    return row


_convert_materials_file_core = convert_materials_file


def convert_materials_file(materials_json_path: str, out_path: str) -> dict:  # noqa: F811
    summary = _convert_materials_file_core(materials_json_path, out_path)
    output = Path(summary["out"])
    report = json.loads(output.read_text(encoding="utf-8"))
    families: dict[str, int] = {}
    gaps: dict[str, int] = {}
    behaviours: dict[str, int] = {}
    for row in report.get("materials", []):
        ev = row.get("techset_evidence") or {}
        families[ev.get("family") or "UNKNOWN"] = families.get(ev.get("family") or "UNKNOWN", 0) + 1
        if ev.get("alpha_semantics_gap"):
            gaps[ev["alpha_semantics_gap"]] = gaps.get(ev["alpha_semantics_gap"], 0) + 1
        if ev.get("unconverted_behaviour"):
            behaviours[ev["unconverted_behaviour"]] = behaviours.get(ev["unconverted_behaviour"], 0) + 1
    report["techset_family_counts"] = families
    report["alpha_semantics_gap_counts"] = gaps
    report["unconverted_behaviour_counts"] = behaviours
    tmp = output.with_name(output.name + ".%d.tmp" % os.getpid())
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, output)
    summary.update(techset_family_counts=families, alpha_semantics_gap_counts=gaps)
    return summary


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: py -3.12 tools/bw_material_converter.py <materials.json> <report.json>")
    print(json.dumps(convert_materials_file(sys.argv[1], sys.argv[2]), indent=2))
