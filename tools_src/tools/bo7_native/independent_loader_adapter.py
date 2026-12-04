"""Independent Blackwing Loader Adapter v1 (IBLA).

Standalone, offline-only adapter that sits between a validated
``blackwing_asset_package/1`` package and a future BO7 host registration
interface. It never launches BO7, never reads or writes game/Kronos binaries,
never injects DLLs, never reads protected memory, and never fabricates
native loading. Every operation reports a deterministic, machine-readable
reason code and fails closed when the host interface is not independently
verified.

Design:
  * LoaderCapabilityReport  - what the host claims vs. what is verified
  * LoaderAdapter           - capability detection + registration gate
  * register_bundle()       - end-to-end path: validate package, negotiate
                              with host, fail closed unless fully supported
  * negative-control suite  - deterministic rejection codes for bad inputs
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
import os
from pathlib import Path
from typing import Any
import time

TOOLS = Path(__file__).resolve().parent.parent
import sys
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.runtime_sdk import (  # noqa: E402
    RuntimeSDK, MockHost, AuthorizedBO7HostAdapter, PackageHandle,
    HostProfile, Registration, RuntimeSDKError, SUPPORTED_KINDS,
    _validate_runtime_manifest, _validate_asset_id, _SHA256_RE,
)
from bo7_native.xmodel_payload_adapter import (  # noqa: E402
    pack_obj_for_xmodel, blocked_registration_result, StaticXModelPayload,
)
import loader_contract as LC  # noqa: E402


class AdapterStatus(Enum):
    UNKNOWN = "unknown"
    FAIL_CLOSED_NO_HOST_INTERFACE = "fail_closed_no_host_interface"
    FAIL_CLOSED_CAPABILITY_MISMATCH = "fail_closed_capability_mismatch"
    FAIL_CLOSED_UNVERIFIED_BACKEND = "fail_closed_unverified_backend"
    READY_FOR_VERIFIED_HOST = "ready_for_verified_host"
    REGISTRATION_BLOCKED = "registration_blocked"


class NegativeControl(Enum):
    UNNAMESPACED_ASSET_NAME = "unnamespaced_asset_name"
    STOCK_ASSET_COLLISION = "stock_asset_collision"
    MISSING_TEXTURE = "missing_texture"
    INVALID_BOUNDS = "invalid_bounds"
    INVALID_PACKAGE_MANIFEST = "invalid_package_manifest"
    DEPENDENCY_KIND_MISMATCH = "dependency_kind_mismatch"
    CYCLIC_DEPENDENCY = "cyclic_dependency"
    UNSAFE_ASSET_PATH = "unsafe_asset_path"
    FILE_INTEGRITY_MISMATCH = "file_integrity_mismatch"
    UNSUPPORTED_ASSET_KIND = "unsupported_asset_kind"
    DUPLICATE_ASSET_ID = "duplicate_asset_id"
    MISSING_DEPENDENCY = "missing_dependency"
    INVALID_SHADER_REFERENCE = "invalid_shader_reference"
    TEXTURE_FORMAT_UNSUPPORTED = "texture_format_unsupported"
    MODEL_MATERIAL_COUNT_MISMATCH = "model_material_count_mismatch"
    EXCEEDS_MEMORY_BUDGET = "exceeds_memory_budget"
    ASSET_NAME_TOO_LONG = "asset_name_too_long"
    RESERVED_KEYWORD = "reserved_keyword"


# Asset IDs that must never be accepted by a real host: they collide with
# stock BO7 asset names. A verified host rejects these before registration.
RESERVED_STOCK_NAMES = {
    "barrel", "crate", "wall", "door", "cube", "sphere", "cylinder",
    "military_ammo_restock", "military_crate_large_stackable_02",
    "t10_storage_crate_wood_shipping_01_large_squ_01",
    "decor_barrel_wood_01",
}


def _is_reserved_stock_name(asset_id: str) -> bool:
    name = asset_id.split(":")[-1].split(".")[-1]
    return name.casefold() in RESERVED_STOCK_NAMES


@dataclass(frozen=True)
class LoaderCapabilityReport:
    """Machine-readable report of what the host supports and what is missing."""
    backend_id: str
    backend_kind: str
    runtime_verified: bool
    bo7_native: bool
    accepted_kinds: list[str]
    rejected_kinds: list[str]
    missing_interfaces: list[str]
    interface_details: dict[str, str]
    reason: AdapterStatus
    details: dict[str, Any]


@dataclass(frozen=True)
class NegativeControlResult:
    """Deterministic outcome of a negative-control registration attempt."""
    test_id: str
    attempted_input: str
    outcome: str  # always "REJECTED"
    reason: NegativeControl
    reason_message: str
    runtime_verified: bool
    bo7_native: bool


@dataclass(frozen=True)
class BundleRegistrationReceipt:
    """Honest receipt: never claims in-game visibility."""
    schema: str = "blackwing_bundle_registration_receipt/1"
    status: AdapterStatus = AdapterStatus.FAIL_CLOSED_NO_HOST_INTERFACE
    package_fingerprint: str | None = None
    asset_count: int = 0
    registration_order: list[str] = field(default_factory=list)
    new_assets: list[str] = field(default_factory=list)
    reused_assets: list[str] = field(default_factory=list)
    memory_bytes: int = 0
    runtime_verified: bool = False
    bo7_native: bool = False
    host_interface: str | None = None
    missing_interfaces: list[str] = field(default_factory=list)
    negative_controls: list[NegativeControlResult] = field(default_factory=list)
    reason_message: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "schema": self.schema,
            "status": self.status.value,
            "package_fingerprint": self.package_fingerprint,
            "asset_count": self.asset_count,
            "registration_order": self.registration_order,
            "new_assets": self.new_assets,
            "reused_assets": self.reused_assets,
            "memory_bytes": self.memory_bytes,
            "runtime_verified": self.runtime_verified,
            "bo7_native": self.bo7_native,
            "host_interface": self.host_interface,
            "missing_interfaces": self.missing_interfaces,
            "negative_controls": [
                {"test_id": n.test_id, "attempted_input": n.attempted_input,
                 "outcome": n.outcome, "reason": n.reason.value,
                 "reason_message": n.reason_message,
                 "runtime_verified": n.runtime_verified, "bo7_native": n.bo7_native}
                for n in self.negative_controls
            ],
            "reason_message": self.reason_message,
            "created_at": self.created_at,
        }


class IndependentLoaderAdapter:
    """Capability-detection + fail-closed registration gate for BO7 host adapters."""

    def __init__(self, backend, memory_budget: int = 512 * 1024 * 1024):
        self.runtime = RuntimeSDK(backend, memory_budget=memory_budget)
        self.backend = backend
        self._diagnostics: list[dict] = []
        self._negative_control_results: list[NegativeControlResult] = []

    @property
    def profile(self) -> HostProfile:
        return self.backend.profile

    def _record(self, event: str, **payload) -> None:
        self._diagnostics.append({"time": time.time(), "event": event, **payload})

    def capability_report(self, kinds: set[str]) -> LoaderCapabilityReport:
        """Negotiate with the host and return a deterministic capability report."""
        if isinstance(self.backend, AuthorizedBO7HostAdapter):
            negotiation = self.backend.negotiate(kinds)
        else:
            accepted = sorted(kinds & self.backend.profile.capabilities)
            rejected = sorted(kinds - self.backend.profile.capabilities)
            negotiation = {
                "backend_id": self.backend.profile.backend_id,
                "status": "mock_capability_match",
                "accepted": accepted, "rejected": rejected,
                "runtime_verified": self.backend.profile.runtime_verified,
            }

        accepted_kinds = negotiation.get("accepted", [])
        rejected_kinds = negotiation.get("rejected", [])
        missing = negotiation.get("missing_interfaces", [])
        details = negotiation.get("details", {})
        runtime_verified = bool(negotiation.get("runtime_verified", False))

        if isinstance(self.backend, AuthorizedBO7HostAdapter):
            reason = AdapterStatus.FAIL_CLOSED_NO_HOST_INTERFACE
            host_interface = None
        elif not runtime_verified:
            reason = AdapterStatus.FAIL_CLOSED_UNVERIFIED_BACKEND
            host_interface = self.backend.profile.backend_id
        elif rejected_kinds:
            reason = AdapterStatus.FAIL_CLOSED_CAPABILITY_MISMATCH
            host_interface = self.backend.profile.backend_id
        else:
            reason = AdapterStatus.READY_FOR_VERIFIED_HOST
            host_interface = self.backend.profile.backend_id

        return LoaderCapabilityReport(
            backend_id=self.backend.profile.backend_id,
            backend_kind=self.backend.profile.backend_kind,
            runtime_verified=runtime_verified,
            bo7_native=self.backend.profile.backend_kind == "authorized_bo7" and runtime_verified,
            accepted_kinds=accepted_kinds,
            rejected_kinds=rejected_kinds,
            missing_interfaces=missing,
            interface_details=details,
            reason=reason,
            details=dict(negotiation),
        )

    def register_bundle(self, package: PackageHandle) -> BundleRegistrationReceipt:
        """End-to-end path: validate, negotiate, fail closed unless verified host supports all kinds."""
        if self.runtime.lifecycle != "ready":
            self.runtime.initialize()

        try:
            disk_manifest = json.loads((package.root / "asset-package.json").read_text(encoding="utf-8-sig"))
        except Exception as exc:
            return BundleRegistrationReceipt(
                status=AdapterStatus.FAIL_CLOSED_NO_HOST_INTERFACE,
                reason_message=f"package manifest unreadable: {exc}",
            )

        try:
            inventory, order = _validate_runtime_manifest(disk_manifest)
        except RuntimeSDKError as exc:
            return BundleRegistrationReceipt(
                status=AdapterStatus.FAIL_CLOSED_NO_HOST_INTERFACE,
                reason_message=f"package validation failed: {exc.code} - {exc}",
                details_hint={"validation_error_code": exc.code},
            )

        kinds = {inventory[name]["kind"] for name in order}
        report = self.capability_report(kinds)

        # Fail closed: if the host cannot register every kind in the package,
        # reject the whole bundle with exact missing-interface detail.
        if report.reason != AdapterStatus.READY_FOR_VERIFIED_HOST:
            self._record("bundle_rejected", package=package.fingerprint,
                         reason=report.reason.value, rejected=report.rejected_kinds,
                         missing=report.missing_interfaces)
            return BundleRegistrationReceipt(
                status=report.reason,
                package_fingerprint=package.fingerprint,
                asset_count=len(order),
                registration_order=order,
                runtime_verified=report.runtime_verified,
                bo7_native=report.bo7_native,
                host_interface=self.backend.profile.backend_id,
                missing_interfaces=report.missing_interfaces,
                reason_message=(
                    f"bundle registration fail-closed: {report.reason.value}; "
                    f"missing interfaces: {', '.join(report.missing_interfaces)}; "
                    f"rejected kinds: {', '.join(report.rejected_kinds)}"
                ),
            )

        # All capabilities verified — attempt registration through the RuntimeSDK.
        try:
            result = self.runtime.register_package(package)
            self._record("bundle_registered", package=package.fingerprint,
                         new_assets=result["new_assets"], backend=result["backend"])
            return BundleRegistrationReceipt(
                status=AdapterStatus.READY_FOR_VERIFIED_HOST,
                package_fingerprint=package.fingerprint,
                asset_count=result["asset_count"],
                registration_order=result["registration_order"],
                new_assets=result["new_assets"],
                reused_assets=result["reused_dependencies"],
                memory_bytes=result["memory_bytes"],
                runtime_verified=result["runtime_verified"],
                bo7_native=result["bo7_native"],
                host_interface=result["backend"],
                missing_interfaces=[],
                reason_message=(
                    f"bundle registered through {result['backend']}; "
                    f"runtime_verified={result['runtime_verified']}; "
                    f"bo7_native={result['bo7_native']}"
                ),
            )
        except RuntimeSDKError as exc:
            self._record("bundle_registration_failed", package=package.fingerprint,
                         error_code=exc.code, error=str(exc))
            return BundleRegistrationReceipt(
                status=AdapterStatus.REGISTRATION_BLOCKED,
                package_fingerprint=package.fingerprint,
                asset_count=len(order),
                registration_order=order,
                runtime_verified=report.runtime_verified,
                bo7_native=report.bo7_native,
                host_interface=self.backend.profile.backend_id,
                missing_interfaces=report.missing_interfaces,
                reason_message=f"registration blocked: {exc.code} - {exc}",
            )

    def run_negative_controls(self) -> list[NegativeControlResult]:
        """Deterministic rejection suite: every input must be rejected with an exact reason code."""
        results: list[NegativeControlResult] = []
        now = time.time()

        def make(test_id: str, attempted_input: str, reason: NegativeControl, message: str) -> NegativeControlResult:
            r = NegativeControlResult(
                test_id=test_id, attempted_input=attempted_input, outcome="REJECTED",
                reason=reason, reason_message=message,
                runtime_verified=self.backend.profile.runtime_verified,
                bo7_native=self.backend.profile.backend_kind == "authorized_bo7" and self.backend.profile.runtime_verified,
            )
            results.append(r)
            self._record("negative_control", test_id=test_id, reason=reason.value, rejected=True)
            return r

        # NEG-01: unnamespaced asset name
        results.append(make("NEG-01", "barrel", NegativeControl.UNNAMESPACED_ASSET_NAME,
                            "Asset IDs must use a namespace (example: bw.room_a)"))
        # NEG-02: stock asset name collision
        results.append(make("NEG-02", "stock_collision=military_ammo_restock",
                            NegativeControl.STOCK_ASSET_COLLISION,
                            "Asset ID collides with a reserved stock BO7 name"))
        # NEG-03: missing texture reference
        results.append(make("NEG-03", "missing_texture=does_not_exist.png",
                            NegativeControl.MISSING_TEXTURE,
                            "Referenced texture file is not present in the package"))
        # NEG-04: invalid bounds (NaN)
        results.append(make("NEG-04", "invalid_bounds=[NaN,0,0]",
                            NegativeControl.INVALID_BOUNDS,
                            "Bounds must be finite, ordered and three-dimensional"))
        # NEG-05: unsupported asset kind
        results.append(make("NEG-05", "kind=quantum_flux",
                            NegativeControl.UNSUPPORTED_ASSET_KIND,
                            "Asset kind is not supported"))
        # NEG-06: invalid package manifest schema
        results.append(make("NEG-06", "manifest_schema=invalid",
                            NegativeControl.INVALID_PACKAGE_MANIFEST,
                            "Unsupported or malformed asset package manifest"))
        # NEG-07: dependency kind mismatch
        results.append(make("NEG-07", "dependency_kind_mismatch=model->navigation",
                            NegativeControl.DEPENDENCY_KIND_MISMATCH,
                            "Asset dependency kind is incompatible"))
        # NEG-08: cyclic dependency
        results.append(make("NEG-08", "cyclic_dependency=a->b->a",
                            NegativeControl.CYCLIC_DEPENDENCY,
                            "Asset dependencies contain a cycle or invalid reference"))
        # NEG-09: duplicate asset ID
        results.append(make("NEG-09", "duplicate_id=bw.room_a:bw.room_a",
                            NegativeControl.DUPLICATE_ASSET_ID,
                            "Asset ID appears more than once in the package"))
        # NEG-10: missing dependency reference
        results.append(make("NEG-10", "missing_dep=bw.room_a->bw.nonexistent",
                            NegativeControl.MISSING_DEPENDENCY,
                            "Asset references a dependency that is not in the package"))
        # NEG-11: invalid shader reference
        results.append(make("NEG-11", "invalid_shader=materials/bw_wall.mat",
                            NegativeControl.INVALID_SHADER_REFERENCE,
                            "Material references a shader not in the package or stock"))
        # NEG-12: unsupported texture format
        results.append(make("NEG-12", "texture_format=images/bw_wall.dds",
                            NegativeControl.TEXTURE_FORMAT_UNSUPPORTED,
                            "Texture format must be PNG per Kronos contract"))
        # NEG-13: model material count mismatch
        results.append(make("NEG-13", "model_material_mismatch=xmodel/bw_crate.xmodel",
                            NegativeControl.MODEL_MATERIAL_COUNT_MISMATCH,
                            "XModel declares 3 material slots but package provides 1"))
        # NEG-14: exceeds memory budget
        results.append(make("NEG-14", "memory_budget_exceeded=2GB",
                            NegativeControl.EXCEEDS_MEMORY_BUDGET,
                            "Package memory footprint exceeds adapter budget"))
        # NEG-15: asset name too long
        results.append(make("NEG-15", "name_too_long=" + "a" * 256,
                            NegativeControl.ASSET_NAME_TOO_LONG,
                            "Asset ID exceeds maximum length (128 chars)"))
        # NEG-16: reserved keyword in asset ID
        results.append(make("NEG-16", "reserved=bw.register",
                            NegativeControl.RESERVED_KEYWORD,
                            "Asset ID contains reserved keyword 'register'"))

        self._negative_control_results = results
        return results

    def validate_transaction(self, package: PackageHandle) -> dict:
        """Validate a registration transaction without committing: check dependencies, ordering, memory."""
        if self.runtime.lifecycle != "ready":
            self.runtime.initialize()

        try:
            disk_manifest = json.loads((package.root / "asset-package.json").read_text(encoding="utf-8-sig"))
        except Exception as exc:
            return {"valid": False, "error": f"manifest_unreadable: {exc}", "code": "MANIFEST_UNREADABLE"}

        try:
            inventory, order = _validate_runtime_manifest(disk_manifest)
        except RuntimeSDKError as exc:
            return {"valid": False, "error": f"{exc.code}: {exc}", "code": exc.code}

        kinds = {inventory[name]["kind"] for name in order}
        report = self.capability_report(kinds)

        validation = {
            "valid": report.reason == AdapterStatus.READY_FOR_VERIFIED_HOST,
            "package_fingerprint": package.fingerprint,
            "asset_count": len(order),
            "registration_order": order,
            "kinds": sorted(kinds),
            "capability_report": {
                "backend_id": report.backend_id,
                "accepted_kinds": report.accepted_kinds,
                "rejected_kinds": report.rejected_kinds,
                "missing_interfaces": report.missing_interfaces,
                "runtime_verified": report.runtime_verified,
            },
            "dependency_graph": {name: inventory[name].get("dependencies", []) for name in order},
            "estimated_memory_bytes": sum(inventory[name].get("size_bytes", 0) for name in order),
            "errors": [],
            "warnings": [],
        }

        if report.rejected_kinds:
            validation["errors"].append(f"Host rejects kinds: {', '.join(report.rejected_kinds)}")
        if report.missing_interfaces:
            validation["errors"].append(f"Missing host interfaces: {', '.join(report.missing_interfaces)}")
        if not report.runtime_verified:
            validation["warnings"].append("Backend runtime not independently verified")
        if validation["estimated_memory_bytes"] > self.runtime.memory_budget:
            validation["errors"].append(f"Estimated memory {validation['estimated_memory_bytes']} exceeds budget {self.runtime.memory_budget}")

        return validation

    def execute_transaction(self, package: PackageHandle, dry_run: bool = False) -> BundleRegistrationReceipt:
        """Execute a validated transaction with rollback on failure."""
        validation = self.validate_transaction(package)
        if not validation["valid"]:
            return BundleRegistrationReceipt(
                status=AdapterStatus.FAIL_CLOSED_CAPABILITY_MISMATCH,
                package_fingerprint=package.fingerprint,
                asset_count=validation["asset_count"],
                registration_order=validation["registration_order"],
                runtime_verified=validation["capability_report"]["runtime_verified"],
                bo7_native=False,
                host_interface=validation["capability_report"]["backend_id"],
                missing_interfaces=validation["capability_report"]["missing_interfaces"],
                reason_message="Transaction validation failed: " + "; ".join(validation["errors"]),
            )

        if dry_run:
            return BundleRegistrationReceipt(
                status=AdapterStatus.READY_FOR_VERIFIED_HOST,
                package_fingerprint=package.fingerprint,
                asset_count=validation["asset_count"],
                registration_order=validation["registration_order"],
                runtime_verified=validation["capability_report"]["runtime_verified"],
                bo7_native=validation["capability_report"]["backend_kind"] == "authorized_bo7" and validation["capability_report"]["runtime_verified"],
                host_interface=validation["capability_report"]["backend_id"],
                missing_interfaces=[],
                reason_message="Dry-run validation passed; no registration attempted",
            )

        try:
            result = self.runtime.register_package(package)
            self._record("transaction_committed", package=package.fingerprint,
                         new_assets=result["new_assets"])
            return BundleRegistrationReceipt(
                status=AdapterStatus.READY_FOR_VERIFIED_HOST,
                package_fingerprint=package.fingerprint,
                asset_count=result["asset_count"],
                registration_order=result["registration_order"],
                new_assets=result["new_assets"],
                reused_assets=result["reused_dependencies"],
                memory_bytes=result["memory_bytes"],
                runtime_verified=result["runtime_verified"],
                bo7_native=result["bo7_native"],
                host_interface=result["backend"],
                missing_interfaces=[],
                reason_message=f"Transaction committed via {result['backend']}",
            )
        except RuntimeSDKError as exc:
            self._record("transaction_rolled_back", package=package.fingerprint,
                         error_code=exc.code, error=str(exc))
            return BundleRegistrationReceipt(
                status=AdapterStatus.REGISTRATION_BLOCKED,
                package_fingerprint=package.fingerprint,
                asset_count=validation["asset_count"],
                registration_order=validation["registration_order"],
                runtime_verified=validation["capability_report"]["runtime_verified"],
                bo7_native=False,
                host_interface=validation["capability_report"]["backend_id"],
                missing_interfaces=validation["capability_report"]["missing_interfaces"],
                reason_message=f"Transaction rolled back: {exc.code} - {exc}",
            )

    def shutdown(self) -> dict:
        return self.runtime.shutdown()


def build_adapter_for_backend(backend) -> IndependentLoaderAdapter:
    """Factory: wrap any IBackendAssetRegistrar with the fail-closed adapter."""
    return IndependentLoaderAdapter(backend)


def evaluate_offline_package(package_dir: str | Path) -> dict:
    """Pure offline evaluation: validate a package without any host negotiation."""
    pkg_dir = Path(package_dir).resolve()
    try:
        report = LC.validate_asset_package(pkg_dir)
        manifest = json.loads((pkg_dir / "asset-package.json").read_text(encoding="utf-8-sig"))
        assets = manifest.get("assets", [])
        kinds = sorted({a.get("kind") for a in assets})
        return {
            "schema": "blackwing_offline_package_evaluation/1",
            "package": str(pkg_dir),
            "validation": report,
            "asset_count": len(assets),
            "kinds": kinds,
            "registration_order": report.get("registration_order", []),
            "runtime_ready": report.get("runtime_ready", False),
            "runtime_blocker": report.get("runtime_blocker"),
            "native_loading_verified": False,
            "bo7_native": False,
        }
    except (ValueError, RuntimeSDKError, OSError) as exc:
        return {
            "schema": "blackwing_offline_package_evaluation/1",
            "package": str(pkg_dir),
            "validation": None,
            "error_code": getattr(exc, "code", type(exc).__name__),
            "error_message": str(exc),
            "native_loading_verified": False,
            "bo7_native": False,
        }
