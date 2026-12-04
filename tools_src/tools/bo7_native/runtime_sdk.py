"""Blackwing Runtime SDK core (BWR): packages, registry and host-adapter contract.

The included MockHost is a deterministic test double, not a game runtime.  The
BO7 adapter deliberately fails closed until an authorized host provides the
REQ-EXT-01..06 interface.  A real Godot scene/runtime remains the separate
reference host built by ``independent_engine_export.py``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
import copy
import math
import re
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import time
from typing import Any, Protocol
import zipfile

import sys
TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import loader_contract as LC  # noqa: E402

ABI_VERSION = 1
SUPPORTED_KINDS = frozenset(LC.ASSET_KINDS)
HOST_REQUIREMENTS = {
    "model": "REQ-EXT-02",
    "material": "REQ-EXT-03",
    "texture": "REQ-EXT-01",
    "world": "REQ-EXT-02, REQ-EXT-03",
    "collision": "REQ-EXT-04",
    "navigation": "REQ-EXT-05",
    "animation": "REQ-EXT-02",
    "zone": "REQ-EXT-01, REQ-EXT-02, REQ-EXT-03",
    "map": "REQ-EXT-02, REQ-EXT-03, REQ-EXT-04, REQ-EXT-05, REQ-EXT-06",
}
BO7_MISSING = {
    "REQ-EXT-01": "authorized GfxImage mount/reload with sRGB and linear-UNORM modes",
    "REQ-EXT-02": "authorized static XModel registration under a new namespaced name",
    "REQ-EXT-03": "authorized material clone-and-rebind for custom image slots",
    "REQ-EXT-04": "authorized arbitrary collision-hull/ClipMap registration",
    "REQ-EXT-05": "authorized additive NavMesh registration and streaming",
    "REQ-EXT-06": "documented validation/error-report contract for host registrations",
}

# Runtime package limits are deliberately tighter than ZIP's theoretical limits.
MAX_ASSETS = 50_000
MAX_FILES_PER_ASSET = 1_024
MAX_ASSET_BYTES = 2 * 1024**3
MAX_COORDINATE = 10_000_000.0
MAX_LODS = 16
MAX_MESH_VERTICES = 5_000_000
MAX_MESH_INDICES = 15_000_000
_ASSET_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*[.:][A-Za-z0-9][A-Za-z0-9_.:-]{0,126}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Known semantic edges. Broad kinds retain extensibility, while preventing the
# dangerous cross-kind mistakes called out by the independent review.
_DEPENDENCY_KINDS = {
    "texture": frozenset(),
    "material": frozenset({"texture"}),
    "model": frozenset({"material", "texture", "skeleton", "animation"}),
    "collision": frozenset({"model"}),
    "navigation": frozenset({"collision", "map"}),
    "skeleton": frozenset({"model"}),
    "animation": frozenset({"model", "skeleton"}),
    "character": frozenset({"model", "material", "texture", "skeleton", "animation"}),
    "weapon": frozenset({"model", "material", "texture", "animation", "effect", "audio"}),
    "map": frozenset(SUPPORTED_KINDS - {"map"}),
}


def _validate_asset_id(asset_id: object) -> str:
    if isinstance(asset_id, str) and "." not in asset_id and ":" not in asset_id:
        raise RuntimeSDKError("unnamespaced_asset_name", "Asset IDs must use a namespace (example: bw.room_a)",
                              {"asset_id": asset_id})
    if not isinstance(asset_id, str) or not _ASSET_ID_RE.fullmatch(asset_id):
        raise RuntimeSDKError("invalid_asset_namespace", "Asset ID must use a safe namespace:name form",
                              {"asset_id": str(asset_id)[:160]})
    # Reject empty/dot-only path-like segments and case-insensitive aliases.
    if any(part in ("", ".", "..") for part in re.split(r"[.:]", asset_id)):
        raise RuntimeSDKError("invalid_asset_namespace", "Asset ID contains an empty or traversal-like segment",
                              {"asset_id": asset_id})
    return asset_id


def _finite_vec3(value: object) -> bool:
    return (isinstance(value, (list, tuple)) and len(value) == 3
            and all(isinstance(part, (int, float)) and not isinstance(part, bool)
                    and math.isfinite(part) and abs(part) <= MAX_COORDINATE for part in value))


def _bounds_pair(value: object) -> tuple[list[float], list[float]] | None:
    if isinstance(value, dict):
        lo, hi = value.get("min", value.get("mins")), value.get("max", value.get("maxs"))
        if _finite_vec3(lo) and _finite_vec3(hi) and all(lo[i] <= hi[i] for i in range(3)):
            return list(lo), list(hi)
        return None
    if isinstance(value, (list, tuple)) and len(value) == 6:
        if all(isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)
               and abs(n) <= MAX_COORDINATE for n in value) and all(value[i] <= value[i + 3] for i in range(3)):
            return list(value[:3]), list(value[3:])
    return None


def _validate_metadata(value: object, asset_id: str) -> None:
    """Validate geometry metadata when a package includes structured bounds/indices."""
    if isinstance(value, dict):
        vertices = value.get("vertices")
        indices = value.get("indices")
        bounds = value.get("bounds", value.get("aabb"))
        for key, child in value.items():
            folded = str(key).casefold()
            if folded in {"bounds", "aabb"}:
                if child is None:
                    valid = True
                else:
                    valid = _bounds_pair(child) is not None
                if not valid:
                    raise RuntimeSDKError("invalid_asset_bounds", "Bounds must be finite, ordered and three-dimensional",
                                          {"asset_id": asset_id, "field": str(key)})
            elif folded in {"lod_count", "lods_count"}:
                if not isinstance(child, int) or isinstance(child, bool) or not 1 <= child <= MAX_LODS:
                    raise RuntimeSDKError("invalid_lod_count", f"LOD count must be between 1 and {MAX_LODS}",
                                          {"asset_id": asset_id, "value": child})
            elif folded == "vertices":
                if (not isinstance(child, list) or not child or len(child) > MAX_MESH_VERTICES
                        or any(not _finite_vec3(vertex) for vertex in child)):
                    raise RuntimeSDKError("invalid_mesh_vertices", "Mesh vertices must be bounded finite 3D coordinates",
                                          {"asset_id": asset_id})
            elif folded == "indices":
                if (not isinstance(child, list) or not child or len(child) > MAX_MESH_INDICES
                        or len(child) % 3 or not isinstance(vertices, list) or not vertices
                        or any(not isinstance(i, int) or isinstance(i, bool) or i < 0 or i >= len(vertices) for i in child)):
                    raise RuntimeSDKError("invalid_mesh_indices", "Triangle indices must be bounded, in range and form complete triangles",
                                          {"asset_id": asset_id})
            _validate_metadata(child, asset_id)
        if isinstance(vertices, list) and vertices and bounds is not None:
            stated = _bounds_pair(bounds)
            actual = ([min(point[i] for point in vertices) for i in range(3)],
                      [max(point[i] for point in vertices) for i in range(3)])
            if stated is None or any(abs(stated[side][axis] - actual[side][axis]) > 1e-4
                                     for side in range(2) for axis in range(3)):
                raise RuntimeSDKError("asset_bounds_mismatch", "Declared bounds do not match vertex extents",
                                      {"asset_id": asset_id})
    elif isinstance(value, list):
        for child in value:
            _validate_metadata(child, asset_id)


def _validate_runtime_manifest(manifest: object) -> tuple[dict[str, dict], list[str]]:
    if not isinstance(manifest, dict) or manifest.get("schema") != "blackwing_asset_package/1":
        raise RuntimeSDKError("invalid_package_manifest", "Unsupported or malformed asset package manifest")
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets or len(assets) > MAX_ASSETS:
        raise RuntimeSDKError("package_asset_limit", "Package must contain 1 to 50,000 assets")
    inventory: dict[str, dict] = {}
    folded_ids: set[str] = set()
    total_bytes = 0
    for row in assets:
        if not isinstance(row, dict):
            raise RuntimeSDKError("invalid_asset_record", "Asset records must be objects")
        asset_id = _validate_asset_id(row.get("id"))
        folded = asset_id.casefold()
        if folded in folded_ids:
            raise RuntimeSDKError("duplicate_asset_id", "Asset IDs must be unique without regard to case", {"asset_id": asset_id})
        folded_ids.add(folded)
        kind = row.get("kind")
        if not isinstance(kind, str) or kind not in SUPPORTED_KINDS:
            raise RuntimeSDKError("invalid_asset_kind", "Asset kind is not supported", {"asset_id": asset_id, "kind": kind})
        files = row.get("files")
        if not isinstance(files, list) or not files or len(files) > MAX_FILES_PER_ASSET:
            raise RuntimeSDKError("asset_file_limit", "Each asset must contain 1 to 1,024 files", {"asset_id": asset_id})
        for file_row in files:
            if not isinstance(file_row, dict):
                raise RuntimeSDKError("invalid_asset_file", "Asset file records must be objects", {"asset_id": asset_id})
            size, digest = file_row.get("bytes"), file_row.get("sha256")
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                raise RuntimeSDKError("invalid_asset_size", "Asset files must be non-empty", {"asset_id": asset_id})
            if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
                raise RuntimeSDKError("invalid_asset_digest", "Asset file SHA-256 must contain 64 lowercase hex characters",
                                      {"asset_id": asset_id})
            total_bytes += size
        if total_bytes > MAX_ASSET_BYTES:
            raise RuntimeSDKError("asset_size_limit", "Package assets exceed the 2 GiB runtime limit")
        dependencies = row.get("dependencies", [])
        if (not isinstance(dependencies, list) or len(dependencies) > MAX_ASSETS
                or any(not isinstance(dep, str) for dep in dependencies)
                or len(set(dependencies)) != len(dependencies) or asset_id in dependencies):
            raise RuntimeSDKError("invalid_asset_dependencies", "Dependencies must be unique, non-self namespaced IDs",
                                  {"asset_id": asset_id})
        for dep in dependencies:
            _validate_asset_id(dep)
        _validate_metadata(row, asset_id)
        inventory[asset_id] = row
    folded_inventory = {key.casefold(): key for key in inventory}
    for asset_id, row in inventory.items():
        for dep_id in row.get("dependencies", []):
            canonical = folded_inventory.get(dep_id.casefold())
            if canonical is None:
                raise RuntimeSDKError("missing_asset_dependency", "Asset dependency is not present in the package",
                                      {"asset_id": asset_id, "dependency": dep_id})
            dep_kind = inventory[canonical]["kind"]
            allowed = _DEPENDENCY_KINDS.get(row["kind"])
            if allowed is not None and dep_kind not in allowed:
                raise RuntimeSDKError("dependency_kind_mismatch", "Asset dependency kind is incompatible",
                                      {"asset_id": asset_id, "kind": row["kind"],
                                       "dependency": canonical, "dependency_kind": dep_kind})
    try:
        from graphlib import TopologicalSorter
        order = list(TopologicalSorter({key: row.get("dependencies", []) for key, row in inventory.items()}).static_order())
    except (KeyError, ValueError) as exc:
        raise RuntimeSDKError("invalid_dependency_graph", "Asset dependencies contain a cycle or invalid reference") from exc
    return inventory, order


class RuntimeSDKError(RuntimeError):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _asset_fingerprint(root: Path, asset: dict) -> str:
    digest = hashlib.sha256()
    for record in sorted(asset["files"], key=lambda row: row["path"]):
        digest.update(record["path"].encode("utf-8"))
        digest.update(bytes.fromhex(record["sha256"]))
    return digest.hexdigest()


def write_bwzone(package_dir: str | Path, output_path: str | Path) -> dict:
    """Wrap a validated Blackwing asset package as a portable ``.bwzone`` ZIP.

    This is Blackwing's own archive, not a BO7 ``.ff`` zone and not accepted by
    Kronos.  It reuses the existing ``blackwing_asset_package/1`` contract.
    """
    root = Path(package_dir).resolve(strict=True)
    report = LC.validate_asset_package(root)
    output = Path(output_path).resolve()
    if output.suffix.casefold() != ".bwzone":
        raise RuntimeSDKError("bad_extension", "BWR package output must use .bwzone")
    if output.exists():
        raise RuntimeSDKError("output_exists", "Refusing to overwrite an existing BWR package", {"path": str(output)})
    manifest = json.loads((root / "asset-package.json").read_text(encoding="utf-8-sig"))
    _validate_runtime_manifest(manifest)
    members = {"asset-package.json"}
    for asset in manifest["assets"]:
        members.update(record["path"] for record in asset["files"])
    output.parent.mkdir(parents=True, exist_ok=True)
    staged = output.with_name(output.name + ".building")
    if staged.exists():
        raise RuntimeSDKError("staging_exists", "Refusing to overwrite an existing staged package", {"path": str(staged)})
    created_staging = False
    try:
        with zipfile.ZipFile(staged, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            created_staging = True
            for member in sorted(members):
                archive.write(root / PurePosixPath(member), member)
        with zipfile.ZipFile(staged) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeSDKError("zip_crc_error", "BWR package failed ZIP integrity check", {"member": bad})
        os.replace(staged, output)
    except Exception:
        if created_staging:
            staged.unlink(missing_ok=True)
        raise
    return {"schema": "blackwing_bwzone_receipt/1", "package": str(output),
            "sha256": _sha256(output), "asset_count": report["asset_count"],
            "registration_order": report["registration_order"], "runtime_verified": False,
            "target": "portable_blackwing_archive_not_bo7_zone"}


@dataclass
class PackageHandle:
    archive: Path
    root: Path
    manifest: dict
    validation: dict
    fingerprint: str
    _temp: tempfile.TemporaryDirectory | None = field(default=None, repr=False)

    def close(self) -> None:
        if self._temp:
            self._temp.cleanup()
            self._temp = None

    def __enter__(self) -> "PackageHandle":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def read_bwzone(path: str | Path, cache_dir: str | Path | None = None) -> PackageHandle:
    """Safely extract and validate a BWR archive in a private temporary root."""
    archive_path = Path(path).resolve(strict=True)
    if archive_path.suffix.casefold() != ".bwzone":
        raise RuntimeSDKError("bad_extension", "Input is not a .bwzone archive")
    if cache_dir:
        base = Path(cache_dir).resolve()
        base.mkdir(parents=True, exist_ok=True)
        temp = None
        destination = base / ("pkg_" + _sha256(archive_path)[:20])
        destination.mkdir(parents=True, exist_ok=False)
    else:
        temp = tempfile.TemporaryDirectory(prefix="bwr_package_")
        destination = Path(temp.name)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if len(names) > 100_000 or sum(i.file_size for i in archive.infolist()) > 4 * 1024**3:
                raise RuntimeSDKError("package_limit_exceeded", "BWR archive exceeds extraction limits")
            seen_members: set[str] = set()
            for name in names:
                # Validate the raw member spelling before PurePosixPath normalizes it.
                raw_parts = name.replace("\\", "/").split("/")
                if name in seen_members:
                    raise RuntimeSDKError("duplicate_package_member", "BWR archive contains a duplicate member", {"member": name})
                seen_members.add(name)
                if any(part in ("", ".", "..") for part in raw_parts if part != "" or not name.endswith("/")):
                    raise RuntimeSDKError("unsafe_package_path", "BWR archive contains an unsafe member", {"member": name})
                member = PurePosixPath(name)
                if member.is_absolute() or ".." in member.parts or "" in member.parts or "\\" in name or ":" in name:
                    raise RuntimeSDKError("unsafe_package_path", "BWR archive contains an unsafe member", {"member": name})
                target = (destination / Path(*member.parts)).resolve()
                if not target.is_relative_to(destination.resolve()):
                    raise RuntimeSDKError("unsafe_package_path", "BWR member escapes extraction root", {"member": name})
                if name.endswith("/"):
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
        manifest = json.loads((destination / "asset-package.json").read_text(encoding="utf-8-sig"))
        validation = LC.validate_asset_package(destination, manifest)
        _inventory, order = _validate_runtime_manifest(manifest)
        if order != validation.get("registration_order"):
            raise RuntimeSDKError("registration_order_mismatch", "Package graph validation returned inconsistent registration order")
        return PackageHandle(archive_path, destination, manifest, validation, _sha256(archive_path), temp)
    except Exception:
        if temp:
            temp.cleanup()
        elif destination.exists():
            shutil.rmtree(destination, ignore_errors=True)
        raise


@dataclass(frozen=True)
class HostProfile:
    backend_id: str
    version: str
    capabilities: frozenset[str]
    backend_kind: str
    runtime_verified: bool = False


@dataclass
class Registration:
    asset_id: str
    kind: str
    fingerprint: str
    byte_size: int
    dependencies: tuple[str, ...]
    refs: int = 0
    last_used: float = field(default_factory=time.monotonic)
    host_handle: str | None = None


class IBackendAssetRegistrar(Protocol):
    profile: HostProfile

    def register(self, kind: str, asset_id: str, payload: dict, dependency_handles: dict[str, str]) -> str: ...
    def unregister(self, kind: str, asset_id: str, handle: str) -> None: ...

    # Optional transactional operation. A backend that cannot guarantee this
    # must not be used for multi-asset package unloads.
    def unregister_many(self, registrations: list[tuple[str, str, str]]) -> None: ...


class MockHost:
    """Deterministic test backend; every report says mock-only and runtime_verified=false."""
    def __init__(self, fail_on: str | None = None, fail_unload_on: str | None = None):
        self.profile = HostProfile("bwr_mock", "1", frozenset(SUPPORTED_KINDS), "mock", False)
        self.fail_on = fail_on
        self.fail_unload_on = fail_unload_on
        self.assets: dict[str, tuple[str, dict]] = {}
        self.events: list[dict] = []

    def register(self, kind: str, asset_id: str, payload: dict, dependency_handles: dict[str, str]) -> str:
        if self.fail_on == asset_id:
            raise RuntimeSDKError("mock_registration_failed", "Mock host injected registration failure", {"asset_id": asset_id})
        if asset_id in self.assets:
            raise RuntimeSDKError("host_duplicate_asset", "Host already has this asset id", {"asset_id": asset_id})
        handle = "mock:" + asset_id
        self.assets[asset_id] = (kind, dict(payload))
        self.events.append({"op": "register", "id": asset_id, "kind": kind, "handle": handle,
                            "dependencies": sorted(dependency_handles), "runtime_verified": False})
        return handle

    def unregister(self, kind: str, asset_id: str, handle: str) -> None:
        if self.fail_unload_on == asset_id:
            raise RuntimeSDKError("mock_unregistration_failed", "Mock host injected unload failure", {"asset_id": asset_id})
        self.assets.pop(asset_id, None)
        self.events.append({"op": "unregister", "id": asset_id, "kind": kind, "handle": handle,
                            "runtime_verified": False})

    def unregister_many(self, registrations: list[tuple[str, str, str]]) -> None:
        # Validate the entire request before the first mutation, mirroring an
        # atomic host operation used for deterministic rollback tests.
        for kind, asset_id, handle in registrations:
            current = self.assets.get(asset_id)
            if self.fail_unload_on == asset_id:
                raise RuntimeSDKError("mock_unregistration_failed", "Mock host injected unload failure", {"asset_id": asset_id})
            if current is None or current[0] != kind or handle != "mock:" + asset_id:
                raise RuntimeSDKError("mock_unregistration_invalid", "Mock host unload preflight failed", {"asset_id": asset_id})
        for kind, asset_id, handle in registrations:
            self.assets.pop(asset_id)
            self.events.append({"op": "unregister", "id": asset_id, "kind": kind, "handle": handle,
                                "runtime_verified": False})


class AuthorizedBO7HostAdapter:
    """Fail-closed adapter shell. Does not inspect process memory or patch binaries."""
    profile = HostProfile("bo7_authorized", "unknown", frozenset(), "authorized_bo7", False)

    def negotiate(self, requested: set[str]) -> dict:
        requirements = sorted({req for kind in requested for req in HOST_REQUIREMENTS.get(kind, "REQ-EXT-06").split(", ")})
        return {"backend_id": self.profile.backend_id, "status": "blocked_missing_authorized_host_interface",
                "accepted": [], "rejected": sorted(requested), "missing_interfaces": requirements,
                "details": {k: BO7_MISSING[k] for k in requirements if k in BO7_MISSING},
                "runtime_verified": False, "bo7_launched": False}

    def prepare_static_xmodel_min(self, asset_id: str, obj_path: str | Path, material_name: str | None = None,
                                  *, node_name: str | None = None, primitive_index: int = 0,
                                  source_manifest_path: str | Path | None = None):
        """Prepare an OBJ or named GLB primitive for the experimental contract; never registers it."""
        from bo7_native.xmodel_payload_adapter import (
            pack_obj_for_xmodel, pack_gltf_primitive_for_xmodel, blocked_registration_result,
        )
        source = Path(obj_path)
        if source.suffix.casefold() == ".glb":
            if not node_name:
                raise ValueError("A named GLB node is required for source-preserving primitive preparation")
            payload = pack_gltf_primitive_for_xmodel(
                asset_id, source, node_name, primitive_index=primitive_index, material_name=material_name,
                source_manifest_path=source_manifest_path,
            )
        else:
            if node_name is not None or source_manifest_path is not None:
                raise ValueError("GLB node and source-manifest options are valid only for GLB input")
            if not material_name:
                raise ValueError("A material name is required for OBJ input")
            payload = pack_obj_for_xmodel(asset_id, source, material_name)
        return payload, blocked_registration_result(payload)

    def register(self, kind: str, asset_id: str, payload: dict, dependency_handles: dict[str, str]) -> str:
        negotiation = self.negotiate({kind})
        raise RuntimeSDKError("authorized_host_interface_missing",
                              "BO7 registration is blocked; no authorized host call was made", negotiation)

    def unregister(self, kind: str, asset_id: str, handle: str) -> None:
        raise RuntimeSDKError("authorized_host_interface_missing", "BO7 unregister is unavailable")


class AssetRegistry:
    def __init__(self):
        self.entries: dict[str, Registration] = {}
        # Each registration call is a mount token. Repeated mounts of the same
        # package fingerprint must be released one at a time.
        self.package_refs: dict[str, list[list[str]]] = {}

    def register(self, row: Registration) -> tuple[Registration, bool]:
        _validate_asset_id(row.asset_id)
        if row.kind not in SUPPORTED_KINDS:
            raise RuntimeSDKError("invalid_asset_kind", "Registration kind is not supported", {"kind": row.kind})
        if (not isinstance(row.fingerprint, str) or not _SHA256_RE.fullmatch(row.fingerprint)
                or not isinstance(row.byte_size, int) or isinstance(row.byte_size, bool)
                or row.byte_size <= 0 or row.byte_size > MAX_ASSET_BYTES
                or not isinstance(row.dependencies, tuple)):
            raise RuntimeSDKError("invalid_registration", "Registration metadata is malformed", {"asset_id": row.asset_id})
        folded = row.asset_id.casefold()
        alias = next((name for name in self.entries if name.casefold() == folded and name != row.asset_id), None)
        if alias:
            raise RuntimeSDKError("asset_id_case_collision", "Asset IDs cannot differ only by letter case",
                                  {"asset_id": row.asset_id, "existing_asset_id": alias})
        previous = self.entries.get(row.asset_id)
        if previous:
            if previous.fingerprint != row.fingerprint or previous.kind != row.kind:
                raise RuntimeSDKError("asset_id_collision", "Different assets claim the same ID", {"asset_id": row.asset_id})
            previous.refs += 1
            previous.last_used = time.monotonic()
            return previous, False
        row.refs = 1
        self.entries[row.asset_id] = row
        return row, True

    def release(self, asset_id: str) -> bool:
        entry = self.entries[asset_id]
        entry.refs -= 1
        if entry.refs <= 0:
            del self.entries[asset_id]
            return True
        return False


class RuntimeSDK:
    """Backend-neutral package runtime with transactions and explicit capability negotiation."""
    def __init__(self, backend: IBackendAssetRegistrar, *, memory_budget: int = 512 * 1024 * 1024):
        if memory_budget <= 0:
            raise ValueError("memory_budget must be positive")
        self.backend = backend
        self.registry = AssetRegistry()
        self.memory_budget = memory_budget
        self.lifecycle = "created"
        self.diagnostics: list[dict] = []
        self._handle_by_id: dict[str, str] = {}
        self._bytes = 0
        self._streamed: set[str] = set()
        self._stream_keys: dict[str, str] = {}

    @property
    def backend_profile(self) -> HostProfile:
        return self.backend.profile

    def initialize(self) -> dict:
        if self.lifecycle not in ("created", "stopped"):
            raise RuntimeSDKError("invalid_lifecycle", "Runtime SDK can only initialize from created/stopped")
        self.lifecycle = "ready"
        self._event("initialize", backend=self.backend_profile.backend_id)
        return {"state": self.lifecycle, "backend": self.backend_profile.backend_id,
                "backend_kind": self.backend_profile.backend_kind,
                "runtime_verified": self.backend_profile.runtime_verified,
                "bo7_native": self.backend_profile.backend_kind == "authorized_bo7" and self.backend_profile.runtime_verified}

    def negotiate(self, kinds: set[str]) -> dict:
        if isinstance(self.backend, AuthorizedBO7HostAdapter):
            result = self.backend.negotiate(kinds)
        else:
            accepted = sorted(kinds & self.backend_profile.capabilities)
            rejected = sorted(kinds - self.backend_profile.capabilities)
            result = {"backend_id": self.backend_profile.backend_id,
                      "status": "mock_capability_match" if self.backend_profile.backend_kind == "mock" else "reference_host_capability_match",
                      "accepted": accepted, "rejected": rejected,
                      "runtime_verified": self.backend_profile.runtime_verified}
        self._event("negotiate", result=result)
        return result

    def check_compatibility(self, minimum: str, maximum_exclusive: str | None = None) -> dict:
        """Check a host version range without guessing when the host version is unknown."""
        host_version = self.backend_profile.version
        parse = lambda value: tuple(int(part) for part in re.match(r"^(\d+)\.(\d+)\.(\d+)$", value).groups()) if re.match(r"^(\d+)\.(\d+)\.(\d+)$", value) else None
        current, lower = parse(host_version), parse(minimum)
        upper = parse(maximum_exclusive) if maximum_exclusive else None
        if current is None or lower is None or (maximum_exclusive and upper is None):
            result = {"status": "unknown_version_format", "compatible": None,
                      "host_version": host_version, "minimum": minimum,
                      "maximum_exclusive": maximum_exclusive}
        else:
            compatible = current >= lower and (upper is None or current < upper)
            result = {"status": "compatible" if compatible else "incompatible",
                      "compatible": compatible, "host_version": host_version,
                      "minimum": minimum, "maximum_exclusive": maximum_exclusive}
        self._event("version_compatibility", result=result)
        return result

    def register_package(self, package: PackageHandle) -> dict:
        if self.lifecycle != "ready":
            raise RuntimeSDKError("runtime_not_ready", "Initialize the runtime before package registration")
        try:
            if not package.archive.is_file() or not package.root.is_dir():
                raise RuntimeSDKError("package_handle_closed", "Package archive or extracted root is no longer available")
            disk_manifest = json.loads((package.root / "asset-package.json").read_text(encoding="utf-8-sig"))
            if disk_manifest != package.manifest:
                raise RuntimeSDKError("package_handle_manifest_changed", "Package manifest changed after validation")
            fresh_validation = LC.validate_asset_package(package.root, disk_manifest)
            inventory, order = _validate_runtime_manifest(disk_manifest)
            if _sha256(package.archive) != package.fingerprint:
                raise RuntimeSDKError("package_handle_archive_changed", "Package archive changed after validation")
        except RuntimeSDKError:
            raise
        except Exception as exc:
            raise RuntimeSDKError("package_handle_invalid", "Package handle failed fresh validation", {"error": str(exc)}) from exc
        if order != fresh_validation.get("registration_order"):
            raise RuntimeSDKError("registration_order_mismatch", "Package graph validation returned inconsistent registration order")
        manifest = disk_manifest
        negotiation = self.negotiate({inventory[name]["kind"] for name in order})
        if negotiation.get("rejected"):
            raise RuntimeSDKError("host_capability_missing", "Backend does not support all package asset kinds", negotiation)
        old_entries = copy.deepcopy(self.registry.entries)
        old_handles = dict(self._handle_by_id)
        old_package_refs = copy.deepcopy(self.registry.package_refs)
        old_bytes = self._bytes
        backend_before = dict(getattr(self.backend, "assets", {}))
        newly_registered: list[str] = []
        reused: list[str] = []
        used: list[str] = []
        try:
            for asset_id in order:
                row = inventory[asset_id]
                payload = dict(row)
                fingerprint = _asset_fingerprint(package.root, row)
                size = sum(int(f["bytes"]) for f in row["files"])
                registration = Registration(asset_id, row["kind"], fingerprint, size,
                                            tuple(row.get("dependencies", [])))
                current, created = self.registry.register(registration)
                used.append(asset_id)
                if not created:
                    reused.append(asset_id)
                    continue
                deps = {name: self._handle_by_id[name] for name in row.get("dependencies", [])}
                handle = self.backend.register(row["kind"], asset_id, payload, deps)
                current.host_handle = handle
                self._handle_by_id[asset_id] = handle
                self._bytes += size
                newly_registered.append(asset_id)
                self._event("register", asset_id=asset_id, kind=row["kind"],
                            host_handle=handle, runtime_verified=self.backend_profile.runtime_verified)
            self._evict_to_budget(protect=set(used))
            self.registry.package_refs.setdefault(package.fingerprint, []).append(used)
            self._streamed.add(package.fingerprint)
            return {"status": "registered_mock_only" if self.backend_profile.backend_kind == "mock" else "registered_reference_host",
                    "backend": self.backend_profile.backend_id, "registration_order": order,
                    "new_assets": newly_registered, "reused_dependencies": reused,
                    "memory_bytes": self._bytes, "runtime_verified": self.backend_profile.runtime_verified,
                    "bo7_native": False}
        except Exception as exc:
            for asset_id in reversed(newly_registered):
                reg = self.registry.entries.get(asset_id)
                if reg and reg.host_handle:
                    try:
                        self.backend.unregister(reg.kind, asset_id, reg.host_handle)
                    except Exception:
                        pass
            if hasattr(self.backend, "assets"):
                self.backend.assets = backend_before
            self.registry.entries = old_entries
            self.registry.package_refs = old_package_refs
            self._handle_by_id = old_handles
            self._bytes = old_bytes
            self._event("rollback", package=package.fingerprint, error_code=getattr(exc, "code", "registration_failed"),
                        error=str(exc))
            raise

    def release_package(self, package_fingerprint: str) -> dict:
        mount_tokens = self.registry.package_refs.get(package_fingerprint)
        if not mount_tokens:
            return {"status": "not_loaded", "released": [], "runtime_verified": False}
        ids = list(mount_tokens[-1])
        if len(ids) != len(set(ids)):
            raise RuntimeSDKError("invalid_mount_token", "Mount token contains duplicate asset IDs")
        # Preflight the whole token before touching the backend or local state.
        zero_ref: list[tuple[str, str, str]] = []
        for asset_id in ids:
            entry = self.registry.entries.get(asset_id)
            if entry is None or entry.refs <= 0:
                raise RuntimeSDKError("registry_inconsistent", "Mount token refers to a missing asset", {"asset_id": asset_id})
            if entry.refs == 1:
                handle = self._handle_by_id.get(asset_id)
                if not handle:
                    raise RuntimeSDKError("registry_inconsistent", "Asset has no host handle", {"asset_id": asset_id})
                zero_ref.append((entry.kind, asset_id, handle))
        try:
            if len(zero_ref) > 1:
                unregister_many = getattr(self.backend, "unregister_many", None)
                if not callable(unregister_many):
                    raise RuntimeSDKError("atomic_unload_unsupported",
                                          "Backend does not provide an atomic multi-asset unload operation",
                                          {"asset_count": len(zero_ref)})
                unregister_many(list(reversed(zero_ref)))
            elif zero_ref:
                kind, asset_id, handle = zero_ref[0]
                self.backend.unregister(kind, asset_id, handle)
        except Exception as exc:
            self._event("unload_rollback", package=package_fingerprint,
                        error_code=getattr(exc, "code", "unregister_failed"), error=str(exc))
            raise

        # Commit local release only after the backend accepted the full unload.
        released = []
        for asset_id in reversed(ids):
            entry = self.registry.entries[asset_id]
            entry.refs -= 1
            if entry.refs == 0:
                self.registry.entries.pop(asset_id)
                self._handle_by_id.pop(asset_id, None)
                self._bytes -= entry.byte_size
                released.append(asset_id)
                self._event("unregister", asset_id=asset_id, runtime_verified=self.backend_profile.runtime_verified)
        mount_tokens.pop()
        if not mount_tokens:
            self.registry.package_refs.pop(package_fingerprint, None)
        if package_fingerprint not in self.registry.package_refs:
            self._streamed.discard(package_fingerprint)
        return {"status": "released", "released": released, "memory_bytes": self._bytes,
                "runtime_verified": self.backend_profile.runtime_verified, "bo7_native": False}

    def stream_update(self, nearby: dict[str, PackageHandle], radius_filter) -> dict:
        """Mount nearby room packages and release distant ones; caller supplies the spatial predicate."""
        desired = {key for key in nearby if radius_filter(key)}
        added, removed = [], []
        active_keys = set(self._stream_keys)
        for key in sorted(desired - active_keys):
            package = nearby[key]
            self.register_package(package)
            self._stream_keys[key] = package.fingerprint
            added.append(key)
        for key in sorted(active_keys - desired):
            fingerprint = self._stream_keys[key]
            self.release_package(fingerprint)
            self._stream_keys.pop(key, None)
            removed.append(key)
        return {"mounted": added, "unmounted": removed, "memory_bytes": self._bytes,
                "runtime_verified": self.backend_profile.runtime_verified, "bo7_native": False}

    def _evict_to_budget(self, protect: set[str]) -> None:
        # Referenced assets cannot be evicted. The budget is checked and reported, never silently exceeded.
        if self._bytes > self.memory_budget:
            raise RuntimeSDKError("memory_budget_exceeded", "Loaded package exceeds BWR memory budget",
                                  {"current_bytes": self._bytes, "budget_bytes": self.memory_budget,
                                   "protected_assets": sorted(protect)})

    def _event(self, event: str, **payload) -> None:
        self.diagnostics.append({"time": time.time(), "event": event, **payload,
                                 "backend": self.backend_profile.backend_id,
                                 "runtime_verified": self.backend_profile.runtime_verified})

    def shutdown(self) -> dict:
        if self.lifecycle == "stopped":
            return {"state": "stopped", "released": [], "runtime_verified": False}
        released = []
        for fingerprint in list(self.registry.package_refs):
            while fingerprint in self.registry.package_refs:
                try:
                    released.extend(self.release_package(fingerprint)["released"])
                except RuntimeSDKError as exc:
                    self.lifecycle = "faulted"
                    self._event("shutdown_incomplete", error_code=exc.code, error=str(exc))
                    return {"state": self.lifecycle, "released": released,
                            "runtime_verified": self.backend_profile.runtime_verified, "bo7_native": False,
                            "error": exc.code}
        self._stream_keys.clear()
        self.lifecycle = "stopped"
        self._event("shutdown", released=released)
        return {"state": "stopped", "released": released, "runtime_verified": self.backend_profile.runtime_verified,
                "bo7_native": False}


def report_bo7_capability() -> dict:
    return {"status": "blocked_missing_authorized_runtime_functions", "native_loading_verified": False,
            "required_external_interfaces": BO7_MISSING,
            "available_script_paths": {
                "stock_model_spawn": "stock assets only",
                "image_override": "Kronos local image reader; 3D use unverified",
                "camo_override": "Kronos local camo reader; live use unverified",
                "procedural_mesh_registration": "unavailable",
                "new_world_zone_registration": "unavailable",
                "arbitrary_collision_registration": "unavailable",
                "additive_navigation_registration": "unavailable",
            }, "no_binary_modification": True, "no_security_bypass": True}

