"""Multi-Backend Runtime SDK & Runtime Plugin Manager for Blackwing Universal SDK.

Provides a modular, plugin-extensible registry of interchangeable runtime backends so Blackwing
tools can switch cleanly between supported engines and fallback paths without rebuilding every tool:
  - bo7_kronos_overlay       : Available (scripts/Lua/2D UI/look-alike props; NO custom 3D models)
  - bo7_native_runtime       : Blocked (requires REQ-01..REQ-05 verified BO7 runtime interface)
  - bo3_t7_modtools          : Available offline (native Radiant .map, XModels, APE/GDT, linker)
  - waw_t4_modtools          : Available offline (native Radiant .map, XModels, Asset Manager)
  - bo1_t5_modtools          : Available offline (native Radiant .map, XModels, Asset Manager)
  - cod4_iw3_modtools        : Available offline (MP Radiant .map, XModels, Asset Manager)
  - cod2_iw2_modtools        : Available offline (MP Radiant .map, XModels, .iwd)
  - plutonium_t6_bo2         : Available offline (script-only Zombies/MP GSC)
  - iw4x_mw2 / plutonium_iw5 : Available offline (script-only MP/wave-survival GSC)
  - standalone_viewer_engine : Fallback offline 3D inspection/preview (NEVER misrepresented as BO7 native loading)
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Mapping

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


@dataclass(frozen=True)
class RuntimeBackendSpec:
    id: str
    target: str
    kind: str
    status: str
    supports_custom_models: bool
    supports_custom_worlds: bool
    supports_collision_nav: bool
    supports_scripts: bool
    is_bo7_native: bool
    note: str
    declared_capabilities: tuple[str, ...] = ()
    adapter_file: str = ""
    source_url: str = ""


PLUGIN_MANIFEST_SCHEMA = "blackwing.runtime_backend_plugin/1"
PLUGIN_API_VERSION = 1
PLUGIN_CAPABILITIES = frozenset({
    "custom_models", "materials", "textures", "world_geometry", "lighting",
    "collision", "navigation", "animations", "scripts", "sounds", "effects",
    "map_registration", "launching", "ui_artwork",
})
PLUGIN_TARGETS = frozenset({"bo7", "bo3", "waw", "bo1", "bo2", "iw4x", "iw5", "cod4", "cod2", "standalone"})
PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")


class BackendSelectionError(RuntimeError):
    """No declared backend can safely satisfy the requested target/capabilities."""


BUILTIN_BACKENDS: dict[str, RuntimeBackendSpec] = {
    "bo7_kronos_overlay": RuntimeBackendSpec(
        "bo7_kronos_overlay", "bo7", "script_ui_overlay", "available_limited",
        False, False, False, True, False,
        "Documented Kronos offline overlay (64 GSC slots, Lua UI, 2D PNGs). Does not load custom 3D models or worlds.",
    ),
    "bo7_native_runtime": RuntimeBackendSpec(
        "bo7_native_runtime", "bo7", "native_engine", "blocked_missing_runtime_interface",
        False, False, False, False, True,
        "Blocked until verified BO7 runtime registration interfaces (REQ-01..REQ-05) exist.",
    ),
    "bo3_t7_modtools": RuntimeBackendSpec(
        "bo3_t7_modtools", "bo3", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official BO3 T7 Mod Tools (Radiant, APE, linker, Steam Workshop).",
    ),
    "waw_t4_modtools": RuntimeBackendSpec(
        "waw_t4_modtools", "waw", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official WaW T4 Mod Tools (Radiant, Asset Manager, linker).",
    ),
    "bo1_t5_modtools": RuntimeBackendSpec(
        "bo1_t5_modtools", "bo1", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official BO1 T5 Mod Tools (Radiant, Asset Manager, linker).",
    ),
    "cod4_iw3_modtools": RuntimeBackendSpec(
        "cod4_iw3_modtools", "cod4", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official CoD4 IW3 Mod Tools (MP Radiant, Asset Manager, linker).",
    ),
    "cod2_iw2_modtools": RuntimeBackendSpec(
        "cod2_iw2_modtools", "cod2", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official CoD2 IW2 Mod Tools (MP Radiant, .iwd).",
    ),
    "plutonium_t6_bo2": RuntimeBackendSpec(
        "plutonium_t6_bo2", "bo2", "script_only_client", "available_offline",
        False, False, False, True, False,
        "Plutonium T6 private-server/offline GSC scripts.",
    ),
    "iw4x_mw2": RuntimeBackendSpec(
        "iw4x_mw2", "iw4x", "script_only_client", "available_offline",
        False, False, False, True, False,
        "IW4x private-server/offline MP & wave-survival GSC scripts.",
    ),
    "plutonium_iw5_mw3": RuntimeBackendSpec(
        "plutonium_iw5_mw3", "iw5", "script_only_client", "available_offline",
        False, False, False, True, False,
        "Plutonium IW5 private-server/offline MP & wave-survival GSC scripts.",
    ),
    "standalone_viewer_engine": RuntimeBackendSpec(
        "standalone_viewer_engine", "standalone", "standalone_fallback", "available_offline_preview",
        True, True, False, False, False,
        "Offline 3D inspection/fallback rendering outside BO7. Never misrepresented as native BO7 loading.",
    ),
}


def _plugin_candidate(path: Path) -> RuntimeBackendSpec:
    """Read a JSON-only candidate manifest. It never imports or executes plugin code."""
    try:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read backend manifest {path.name}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != PLUGIN_MANIFEST_SCHEMA:
        raise ValueError(f"Unsupported backend manifest schema in {path.name}.")
    if manifest.get("plugin_api_version") != PLUGIN_API_VERSION:
        raise ValueError(f"Unsupported plugin API version in {path.name}.")
    backend_id = manifest.get("backend_id")
    if not isinstance(backend_id, str) or not PLUGIN_ID_RE.fullmatch(backend_id):
        raise ValueError(f"Invalid backend_id in {path.name}.")
    target = manifest.get("target")
    if not isinstance(target, str) or target.casefold() not in PLUGIN_TARGETS:
        raise ValueError(f"Invalid target in {path.name}.")
    declared = manifest.get("capabilities", [])
    if (not isinstance(declared, list) or
            any(not isinstance(cap, str) or cap not in PLUGIN_CAPABILITIES for cap in declared)):
        raise ValueError(f"Invalid capability list in {path.name}.")
    adapter_file = manifest.get("adapter_file", "")
    if not isinstance(adapter_file, str):
        raise ValueError(f"Invalid adapter_file in {path.name}.")
    adapter_sha256 = manifest.get("adapter_sha256", "")
    if not isinstance(adapter_sha256, str):
        raise ValueError(f"Invalid adapter_sha256 in {path.name}.")
    if adapter_file:
        relative = Path(adapter_file)
        if relative.is_absolute() or ".." in relative.parts or relative.suffix.casefold() != ".py":
            raise ValueError(f"Unsafe adapter_file path in {path.name}.")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", adapter_sha256):
            raise ValueError(f"An adapter file requires a SHA-256 digest in {path.name}.")
    display_name = manifest.get("name")
    if not isinstance(display_name, str) or not display_name.strip():
        display_name = backend_id
    source_url = manifest.get("source_url", "")
    if not isinstance(source_url, str):
        raise ValueError(f"Invalid source_url in {path.name}.")
    # A manifest is an untrusted claim. All operational capability flags stay false
    # until source, authorization, adapter behavior, and runtime evidence are reviewed.
    return RuntimeBackendSpec(
        backend_id, target.casefold(), "external_plugin_candidate", "candidate_unverified",
        False, False, False, False, False,
        (f"{display_name}: manifest declares {', '.join(declared) or 'no capabilities'}, "
         "but is unverified. Adapter code is not imported or executable."),
        tuple(declared), adapter_file, source_url,
    )


def discover_plugin_backends(plugins_dir: Path | None = None) -> dict[str, RuntimeBackendSpec]:
    """Discover JSON declarations only; arbitrary plugin Python is never imported."""
    pdir = plugins_dir or (Path(__file__).resolve().parent / "plugins")
    found: dict[str, RuntimeBackendSpec] = {}
    if not pdir.is_dir():
        return found
    for path in sorted(pdir.rglob("*.backend.json")):
        if path.name.startswith("_"):
            continue
        spec = _plugin_candidate(path)
        if spec.id in found:
            raise ValueError(f"Duplicate backend plugin ID discovered: {spec.id}")
        found[spec.id] = spec
    return found


def install_backend_plugin(source_dir: str | Path, plugins_dir: str | Path | None = None) -> dict:
    """Copy a compatible plugin into the local registry without importing its code.

    Installation is discovery-only: the plugin remains disabled/unverified, it is not
    loaded into BO7, and its adapter code is never executed by this operation.
    """
    source = Path(source_dir).resolve(strict=True)
    if not source.is_dir():
        raise ValueError("Backend plugin source must be a directory.")
    manifests = sorted(source.rglob("*.backend.json"))
    if len(manifests) != 1:
        raise ValueError("Plugin folder must contain exactly one *.backend.json manifest.")
    manifest_path = manifests[0]
    spec = _plugin_candidate(manifest_path)
    if not spec.adapter_file:
        raise ValueError("Plugin manifest has no adapter_file.")
    adapter_path = (manifest_path.parent / spec.adapter_file).resolve(strict=True)
    if source != adapter_path and source not in adapter_path.parents:
        raise ValueError("Plugin adapter resolves outside the plugin folder.")
    if adapter_path.is_symlink() or not adapter_path.is_file():
        raise ValueError("Plugin adapter must be a regular file inside its package.")
    for candidate in source.rglob("*"):
        if candidate.is_symlink():
            raise ValueError("Backend plugin packages may not contain symlinks.")
    actual_hash = hashlib.sha256(adapter_path.read_bytes()).hexdigest()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    expected_hash = str(manifest.get("adapter_sha256", "")).casefold()
    if actual_hash.casefold() != expected_hash:
        raise ValueError("Plugin adapter SHA-256 does not match its manifest.")
    root = Path(plugins_dir).resolve() if plugins_dir else (Path(__file__).resolve().parent / "plugins")
    destination = root / spec.id
    if destination.exists():
        raise FileExistsError(f"Backend plugin is already installed: {destination}")
    if destination == source or destination in source.parents or source in destination.parents:
        raise ValueError("Plugin source and installation paths must be separate.")
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)
    return {
        "backend_id": spec.id,
        "installed": True,
        "enabled": False,
        "status": "candidate_unverified",
        "adapter_executed": False,
        "destination": str(destination),
        "adapter_sha256": actual_hash,
        "note": "Installed for discovery only. Review authorization and runtime evidence before enabling any adapter.",
    }


def validate_adapter_instance(adapter, *, expected_backend_id: str, expected_target: str) -> dict:
    """Validate the shared adapter shape without granting capabilities or loading code."""
    if getattr(adapter, "api_version", None) != PLUGIN_API_VERSION:
        raise ValueError("Backend adapter API version does not match the Blackwing SDK.")
    if getattr(adapter, "backend_id", None) != expected_backend_id:
        raise ValueError("Backend adapter ID does not match its manifest.")
    if str(getattr(adapter, "target", "")).casefold() != expected_target.casefold():
        raise ValueError("Backend adapter target does not match its manifest.")
    for method in ("probe", "register_package"):
        if not callable(getattr(adapter, method, None)):
            raise ValueError(f"Backend adapter is missing required method: {method}")
    return {
        "backend_id": expected_backend_id,
        "target": expected_target.casefold(),
        "api_version": PLUGIN_API_VERSION,
        "adapter_shape_valid": True,
        "capabilities_granted": False,
        "runtime_verified": False,
    }


def list_all_backends() -> list[dict]:
    merged = dict(BUILTIN_BACKENDS)
    for backend_id, spec in discover_plugin_backends().items():
        # A plugin manifest may never shadow a built-in security decision.
        if backend_id not in merged:
            merged[backend_id] = spec
    return [asdict(v) for v in merged.values()]


def _capability_support(spec: RuntimeBackendSpec) -> dict[str, bool]:
    return {
        "custom_models": spec.supports_custom_models,
        "world_geometry": spec.supports_custom_worlds,
        "collision": spec.supports_collision_nav,
        "navigation": spec.supports_collision_nav,
        "scripts": spec.supports_scripts,
        "ui_artwork": spec.kind == "script_ui_overlay",
        # The current spec does not certify these fields for any runtime.
        "materials": False, "textures": False, "lighting": False,
        "animations": False, "sounds": False, "effects": False,
        "map_registration": False, "launching": False,
    }


def select_backend_for_capabilities(target: str, required: list[str] | tuple[str, ...],
                                    purpose: str = "package",
                                    preferred: list[str] | tuple[str, ...] = ()) -> RuntimeBackendSpec:
    """Choose only a backend whose declared target and verified capabilities match.

    `package` and `offline_build` select preparation routes; `preview` is restricted to
    the standalone preview target; `native_runtime` requires an explicitly live-verified
    BO7-native spec. There is no cross-target fallback.
    """
    target = str(target).strip().casefold()
    if target not in PLUGIN_TARGETS:
        raise ValueError(f"Unsupported backend target: {target!r}")
    if purpose not in {"package", "offline_build", "preview", "native_runtime"}:
        raise ValueError(f"Unsupported backend purpose: {purpose!r}")
    required_set = set(required)
    unknown = sorted(required_set - PLUGIN_CAPABILITIES)
    if unknown:
        raise ValueError("Unknown backend capabilities: " + ", ".join(unknown))
    if not required_set:
        raise ValueError("Select at least one required capability.")

    all_specs = [*BUILTIN_BACKENDS.values(), *discover_plugin_backends().values()]
    reasons: list[str] = []
    candidates: list[RuntimeBackendSpec] = []
    for spec in all_specs:
        if spec.target != target:
            continue
        if spec.status == "candidate_unverified":
            reasons.append(f"{spec.id}: candidate only; authorization and capability verification are pending")
            continue
        if purpose == "native_runtime":
            eligible = (target == "bo7" and spec.is_bo7_native and
                        spec.status == "available_native_verified")
        elif purpose == "preview":
            eligible = (target == "standalone" and spec.status == "available_offline_preview")
        elif purpose == "offline_build":
            eligible = spec.status == "available_offline"
        else:
            eligible = spec.status in {"available_limited", "available_offline"}
        if not eligible:
            reasons.append(f"{spec.id}: unavailable for {purpose} ({spec.status})")
            continue
        missing = sorted(cap for cap in required_set if not _capability_support(spec).get(cap, False))
        if missing:
            reasons.append(f"{spec.id}: missing {', '.join(missing)}")
            continue
        candidates.append(spec)

    if not candidates:
        detail = "; ".join(reasons) or "no registered backend targets this destination"
        raise BackendSelectionError(
            f"No {purpose} backend for {target} supports: {', '.join(sorted(required_set))}. {detail}. "
            "Blackwing does not fall back to a different game or simulated loader."
        )
    preferred_ids = [str(x) for x in preferred]
    candidates.sort(key=lambda spec: (preferred_ids.index(spec.id) if spec.id in preferred_ids else len(preferred_ids),
                                      spec.id))
    return candidates[0]


ROUTE_PROFILES = {
    "bo7_scripts_ui_package": {
        "label": "BO7 scripts and UI package",
        "target": "bo7",
        "required": ("scripts", "ui_artwork"),
        "purpose": "package",
        "preferred": ("bo7_kronos_overlay",),
        "boundary": "Package preparation only; does not load original 3D assets or launch a map.",
    },
    "bo7_native_custom_map": {
        "label": "BO7 native custom map",
        "target": "bo7",
        "required": ("custom_models", "materials", "textures", "world_geometry", "collision",
                     "navigation", "map_registration", "launching"),
        "purpose": "native_runtime",
        "preferred": ("bo7_native_runtime",),
        "boundary": "Native BO7 model/world registration and map launch require verified host interfaces.",
    },
    "bo3_offline_map_preparation": {
        "label": "BO3 offline map preparation",
        "target": "bo3",
        "required": ("custom_models", "world_geometry"),
        "purpose": "offline_build",
        "preferred": ("bo3_t7_modtools",),
        "boundary": "Offline BO3 preparation only; this route does not register or launch a BO7 map.",
    },
    "standalone_world_preview": {
        "label": "Standalone world preview",
        "target": "standalone",
        "required": ("custom_models", "world_geometry"),
        "purpose": "preview",
        "preferred": ("standalone_viewer_engine",),
        "boundary": "Preview runs outside BO7 and is not evidence of native BO7 loading.",
    },
}


def recommend_route_profile(profile_id: str) -> tuple[RuntimeBackendSpec, str]:
    """Select a route by required capability and return its explicit scope boundary."""
    profile = ROUTE_PROFILES.get(str(profile_id))
    if profile is None:
        raise ValueError(f"Unknown route profile: {profile_id!r}")
    backend = select_backend_for_capabilities(
        profile["target"], list(profile["required"]), profile["purpose"], profile["preferred"]
    )
    return backend, profile["boundary"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Multi-Backend Runtime SDK & Plugin Manager")
    ap.add_argument("--target", default=None)
    ap.add_argument("--require", action="append", default=[], help="required capability; repeat as needed")
    ap.add_argument("--purpose", choices=("package", "offline_build", "preview", "native_runtime"),
                    default="package")
    args = ap.parse_args(argv)
    rows = list_all_backends()
    if args.target:
        rows = [r for r in rows if r["target"] == args.target.lower()]
    if args.require:
        try:
            selected = select_backend_for_capabilities(args.target or "bo7", args.require, args.purpose)
            print(json.dumps({"selection": asdict(selected), "backends": rows}, indent=2))
        except (BackendSelectionError, ValueError) as exc:
            print(json.dumps({"selection": None, "error": str(exc), "backends": rows}, indent=2))
            return 2
    else:
        print(json.dumps(rows, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
