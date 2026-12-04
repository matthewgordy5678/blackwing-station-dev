"""Capability-checked asset loading backends for the Blackwing Universal SDK.

This module separates offline asset preparation from runtime registration. The
only currently callable BO7 route is the documented Kronos script/UI overlay
packager. It does not register custom world assets or prove in-game visibility.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Protocol, runtime_checkable

import bw_target


CAPABILITIES = (
    "scripts", "ui_artwork", "sounds", "custom_models", "materials",
    "world_textures", "geometry", "lighting", "characters", "weapons",
    "animations", "collision", "navigation", "effects", "map_registration", "launching",
)

_NATIVE_BLOCKER = (
    "No documented BO7/Kronos writer plus runtime registration interface is "
    "available for custom native assets. A compiler/package alone cannot make "
    "the client load those assets."
)
NATIVE_INTERFACE_REQUIREMENTS = (
    "A documented BO7 model input format and writer/zone-compiler path for one new static model.",
    "A documented material and texture input format, including model material-slot binding, shader/techset selection, and streamed image packaging.",
    "A supported runtime registration or zone-discovery API that loads the new model/material/image dependency graph from a private mod package.",
    "A runtime test contract that reports asset lookup, material resolution, and registration failures, plus unload/lifetime behavior.",
)
FULL_MAP_INTERFACE_REQUIREMENTS = (
    "Documented world-geometry and map-entity serialization/loading in addition to the single-model interface.",
    "Separate collision registration and validation for the custom room or world.",
    "Navigation-mesh or supported zombie pathing/spawn integration, with explicit map-boundary and traversal diagnostics.",
    "Documented light, sky, and effect registration or a defined fallback that preserves source values without substituting stock assets.",
)


@dataclass(frozen=True)
class Backend:
    backend_id: str
    target: str
    mode: str
    availability: str
    capabilities: Mapping[str, str]
    accepted_inputs: tuple[str, ...]
    evidence: str
    limitation: str = ""
    runtime_tested: bool = False
    selectable: bool = True
    security_status: str = "not_assessed"
    offline_compatibility: str = "not_assessed"
    online_compatibility: str = "not_tested"


@runtime_checkable
class RuntimeBackendAdapter(Protocol):
    """Interface a real runtime provider must implement before Blackwing can call it.

    Implementations are deliberately not loaded from arbitrary project files.
    The host application must explicitly import and review a provider adapter.
    """

    backend_id: str
    target: str

    def probe(self) -> Mapping[str, object]:
        """Return provider version, capabilities, and documented evidence."""

    def register_package(self, package_dir: Path, registration_order: list[str]) -> Mapping[str, object]:
        """Register a validated package through the provider's supported API."""


class BackendUnavailableError(RuntimeError):
    """Raised when a caller requests an unavailable or unsupported route."""


class BackendCapabilityError(BackendUnavailableError):
    """Raised when the selected backend cannot perform requested operations."""


def _backend_catalog() -> dict[str, Backend]:
    overlay = {name: "unsupported" for name in CAPABILITIES}
    overlay.update({
        "scripts": "supported_source_package_only",
        "ui_artwork": "supported_png_package_only",
    })
    blocked = {name: "blocked_no_documented_writer_or_runtime_interface" for name in CAPABILITIES}
    return {
        "kronos_overlay": Backend(
            backend_id="kronos_overlay",
            target="bo7",
            mode="scripted_overlay",
            availability="available_limited",
            capabilities=overlay,
            accepted_inputs=("mod.json", "scripts/*.gsc", "lua/*.lua", "images/*.png"),
            evidence=(
                "Kronos Workshop documentation lists mod.json, scripts/*.gsc, "
                "lua/*.lua, and images/*.png; tools/kronos_menu_package.py "
                "builds a non-installing source ZIP using that allowlist."
            ),
            limitation=(
                "This backend packages scripts and UI PNGs only. Map-row source "
                "does not prove the row is visible or launchable in BO7; it does "
                "not load custom BO3 assets."
            ),
            security_status="documented_package_format_only",
            offline_compatibility="source_packaging_only",
            online_compatibility="not_tested",
        ),
        "bo7_native_assets": Backend(
            backend_id="bo7_native_assets",
            target="bo7",
            mode="native_asset_registration",
            availability="blocked",
            capabilities=blocked,
            accepted_inputs=(),
            evidence=(
                "tools/native_asset_bridge.py scan contract and the documented "
                "Kronos Workshop file allowlist expose no native model/material/" 
                "world/physics/navigation writer or runtime registration API."
            ),
            limitation=_NATIVE_BLOCKER,
            runtime_tested=False,
            selectable=False,
            security_status="no_runtime_adapter_loaded",
            offline_compatibility="package_preparation_only",
            online_compatibility="not_tested_no_runtime_interface",
        ),
        "nebula_reported_offline": Backend(
            backend_id="nebula_reported_offline",
            target="bo7",
            mode="reported_external_runtime",
            availability="blocked_security_policy",
            capabilities={
                **{name: "not_reported" for name in CAPABILITIES},
                "custom_models": "reported_offline_render_not_independently_verified",
                "weapons": "reported_offline_render_not_independently_verified",
            },
            accepted_inputs=(),
            evidence=(
                "docs/MORNING_REPORT_2026-12-04.md reports an original BO3 Thunder Gun "
                "rendered and used in an offline BO7 test, with screenshots/logs referenced "
                "in the report. This is agent-reported evidence, not an independent Blackwing "
                "verification. The same report says the Nebula DLL loads files without checking "
                "who signed them."
            ),
            limitation=(
                "Disabled by Blackwing security policy because the reported loader does not "
                "preserve publisher-signature verification. Blackwing will not load, install, "
                "or invoke this DLL. It is not approved for online or protected sessions. "
                "No authorized multiplayer test or signature-preserving interface is verified."
            ),
            runtime_tested=False,
            selectable=False,
            security_status="blocked_signature_verification_not_preserved",
            offline_compatibility="reported_only_not_independently_verified",
            online_compatibility="blocked_not_authorized_or_tested",
        ),
        "bo3_offline_package": Backend(
            backend_id="bo3_offline_package",
            target="bo3",
            mode="offline_intermediate_package",
            availability="available_offline",
            capabilities={name: "offline_preparation_only" for name in CAPABILITIES},
            accepted_inputs=("Radiant .map", "project assets discovered by Universal SDK"),
            evidence=(
                "tools/bw_batch_convert.py delegates map emission to "
                "bo3_map_intermediate.build_package and marks native loading false."
            ),
            limitation="Creates reusable offline packages; no BO7 runtime loading is implied.",
            runtime_tested=False,
            security_status="not_applicable_offline_only",
            offline_compatibility="available_offline",
            online_compatibility="not_applicable",
        ),
    }


def list_backends(target: str | None = None) -> list[dict]:
    """Return backend metadata and per-capability status without probing a game."""
    canonical = bw_target.validate_target(target).name if target is not None else None
    rows = []
    for backend in _backend_catalog().values():
        if canonical is not None and backend.target != canonical:
            continue
        rows.append({
            "backend_id": backend.backend_id,
            "target": backend.target,
            "mode": backend.mode,
            "availability": backend.availability,
            "capabilities": dict(backend.capabilities),
            "accepted_inputs": list(backend.accepted_inputs),
            "evidence": backend.evidence,
            "limitation": backend.limitation,
            "runtime_tested": backend.runtime_tested,
            "selectable": backend.selectable,
            "security_status": backend.security_status,
            "offline_compatibility": backend.offline_compatibility,
            "online_compatibility": backend.online_compatibility,
        })
    return rows


def select_backend(backend_id: str, target: str = "bo7") -> Backend:
    """Select a backend only when its declared route is callable for the target."""
    target_spec = bw_target.validate_target(target)
    backend = _backend_catalog().get(backend_id)
    if backend is None:
        raise BackendUnavailableError(f"Unknown backend: {backend_id}")
    if backend.target != target_spec.name:
        raise BackendUnavailableError(
            f"Backend {backend_id} targets {backend.target}, not {target_spec.name}."
        )
    if not backend.selectable:
        raise BackendUnavailableError(
            f"Backend {backend.backend_id} is not selectable ({backend.availability}): {backend.limitation}"
        )
    if backend.availability == "blocked":
        raise BackendUnavailableError(f"{backend.backend_id} is blocked: {backend.limitation}")
    return backend


def require_capabilities(backend_id: str, required: list[str] | tuple[str, ...], target: str = "bo7") -> Backend:
    """Fail closed when a workflow needs capabilities the backend lacks."""
    backend = select_backend(backend_id, target)
    unknown = sorted(set(required) - set(CAPABILITIES))
    if unknown:
        raise ValueError(f"Unknown backend capabilities: {', '.join(unknown)}")
    missing = [name for name in required if backend.capabilities.get(name) not in {
        "supported_source_package_only", "supported_png_package_only"
    }]
    if missing:
        details = ", ".join(f"{name}={backend.capabilities.get(name, 'unsupported')}" for name in missing)
        raise BackendCapabilityError(
            f"Backend {backend_id} cannot satisfy required capabilities ({details}). "
            f"{backend.limitation or _NATIVE_BLOCKER}"
        )
    return backend


def build_kronos_overlay_package(mods_root: str | Path, output_zip: str | Path, mod_ids=None) -> dict:
    """Build the existing limited, non-installing Kronos menu overlay ZIP."""
    select_backend("kronos_overlay", "bo7")
    import kronos_menu_package

    return kronos_menu_package.build_package(mods_root, output_zip, mod_ids or kronos_menu_package.DEFAULT_MODS)


def prepare_bo3_project(source_root: str | Path, output_root: str | Path, **kwargs) -> dict:
    """Reuse the Universal SDK batch/build_package pipeline for offline BO3 prep."""
    select_backend("bo3_offline_package", "bo3")
    import bw_batch_convert

    report = bw_batch_convert.convert_project(source_root, output_root, **kwargs)
    report["runtime_loading"] = "not_attempted"
    report["native_loading_verified"] = False
    return report


_ASSET_KIND_CAPABILITIES = {
    "map": ("geometry", "lighting", "map_registration", "launching"),
    "model": ("custom_models",),
    "prop": ("custom_models", "materials"),
    "texture": ("world_textures",),
    "material": ("materials", "world_textures"),
    "character": ("characters", "custom_models", "materials"),
    "skeleton": ("custom_models", "animations"),
    "animation": ("animations",),
    "weapon": ("weapons", "custom_models", "materials", "animations"),
    "zombie": ("characters", "custom_models", "animations"),
    "collision": ("collision",),
    "navigation": ("navigation",),
    "audio": ("sounds",),
    "effect": ("effects",),
    "ui": ("ui_artwork",),
    "script": ("scripts",),
    "perk": ("scripts", "ui_artwork"),
    "vehicle": ("custom_models", "materials"),
}


def package_capabilities(manifest: Mapping[str, object]) -> list[str]:
    """Infer runtime capabilities from a validated Blackwing asset package."""
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise ValueError("Asset package manifest must contain an assets list")
    required: set[str] = set()
    for asset in assets:
        if not isinstance(asset, Mapping):
            raise ValueError("Asset package contains a malformed asset row")
        kind = asset.get("kind")
        if not isinstance(kind, str) or kind not in _ASSET_KIND_CAPABILITIES:
            raise ValueError(f"Cannot infer runtime capabilities for asset kind: {kind!r}")
        required.update(_ASSET_KIND_CAPABILITIES[kind])
    return sorted(required)


def _validate_package(folder: str | Path) -> tuple[Path, dict, dict]:
    package_dir = Path(folder).resolve(strict=True)
    if not package_dir.is_dir():
        raise ValueError(f"Asset package folder is not a directory: {package_dir}")
    try:
        from loader_contract import validate_asset_package
    except ImportError:
        from tools.loader_contract import validate_asset_package
    manifest_path = package_dir / "asset-package.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = validate_asset_package(package_dir, manifest)
    return package_dir, manifest, report


def build_runtime_registration_request(
    package_dir: str | Path,
    backend_id: str = "bo7_native_assets",
    target: str = "bo7",
    output_path: str | Path | None = None,
) -> dict:
    """Build a truthful, non-installing handoff for a future runtime adapter.

    This checks the package and records the required adapter contract; it never
    edits game files, launches the game, or claims an offline package is loadable.
    """
    target_spec = bw_target.validate_target(target)
    package_path, manifest, report = _validate_package(package_dir)
    backend = _backend_catalog().get(backend_id)
    if backend is None:
        raise BackendUnavailableError(f"Unknown backend: {backend_id}")
    if backend.target != target_spec.name:
        raise BackendUnavailableError(
            f"Backend {backend_id} targets {backend.target}, not {target_spec.name}."
        )
    required = package_capabilities(manifest)
    unsupported = [name for name in required if backend.capabilities.get(name) != "native_runtime_verified"]
    manifest_file = package_path / "asset-package.json"
    digest = hashlib.sha256(manifest_file.read_bytes()).hexdigest()
    ready = (
        backend.availability == "available_native_verified"
        and backend.runtime_tested
        and backend.selectable
        and not unsupported
    )
    security_blocked = backend.security_status.startswith("blocked_")
    request = {
        "schema": "blackwing_runtime_registration_request/1",
        "status": (
            "ready_for_verified_adapter" if ready else
            "blocked_security_policy" if security_blocked else
            "blocked_no_verified_native_backend"
        ),
        "target": target_spec.name,
        "backend_id": backend_id,
        "package": {
            "path": str(package_path),
            "manifest": "asset-package.json",
            "manifest_sha256": digest,
            "asset_count": report["asset_count"],
            "registration_order": report["registration_order"],
        },
        "offline_validation": report,
        "required_capabilities": required,
        "unsupported_capabilities": unsupported,
        "backend_availability": backend.availability,
        "backend_selectable": backend.selectable,
        "security_status": backend.security_status,
        "offline_compatibility": backend.offline_compatibility,
        "online_compatibility": backend.online_compatibility,
        "runtime_tested": backend.runtime_tested,
        "native_loading_verified": ready,
        "registered": False,
        "native_load_attempted": False,
        "game_files_modified": False,
        "blocker": None if ready else (backend.limitation or _NATIVE_BLOCKER),
        "missing_interfaces": [] if ready else list(NATIVE_INTERFACE_REQUIREMENTS),
        "additional_full_map_interfaces": list(FULL_MAP_INTERFACE_REQUIREMENTS),
    }
    if output_path is not None:
        destination = Path(output_path).resolve()
        if destination.exists():
            raise FileExistsError(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=destination.parent,
                prefix=f".{destination.name}.", suffix=".tmp", delete=False,
            ) as stream:
                temp_path = Path(stream.name)
                json.dump(request, stream, indent=2)
                stream.write("\n")
            os.replace(temp_path, destination)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        request["request_file"] = str(destination)
    return request


def register_native_package(
    package_dir: str | Path,
    backend_id: str = "bo7_native_assets",
    target: str = "bo7",
) -> dict:
    """Fail closed unless a reviewed, in-game-verified native adapter exists.

    The current catalog intentionally has no such provider. Keeping this public
    operation lets callers share one interface while receiving an exact blocker.
    """
    request = build_runtime_registration_request(package_dir, backend_id, target)
    if not request["native_loading_verified"]:
        raise BackendUnavailableError(
            f"Cannot register package through {backend_id}: {request['blocker']} "
            f"Required capabilities: {', '.join(request['unsupported_capabilities']) or 'none'}"
        )
    raise BackendUnavailableError(
        f"Backend {backend_id} advertises native capabilities but has no reviewed runtime adapter implementation."
    )

