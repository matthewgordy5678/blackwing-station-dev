"""Blackwing Studio 4.1 — Sections E & F: Independent QA & Native Readiness Preparation.

Section E (Independent QA):
    Read-only / temp-isolated verification of:
      (a) Corrupted-asset SHA-256 rejection
      (b) Missing-dependency graceful error handling
      (c) Backup / rollback round-trip on a temporary directory
      (d) BO7-running install guard refusing installation when ``bo7_running=True``
          (strictly simulated; never launches BO7 or modifies game directories)

Section F (Native Readiness Preparation):
    Documented fail-closed ``NativeAssetLoaderContract`` and
    ``probe_native_capabilities()`` for future authorized native BO7 loaders
    (``XModel``, ``XAnim``, ``GfxImage``, ``Material``, ``WorldZone``, ``Multiplayer``).
    Always reports honest ``status: "RED"`` and ``authorized_interface_available: False``
    with exact M1-M6 milestone dependency references until an authorized native
    interface exists. Never invents binary formats or bypasses security.
"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from abc import ABC
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple


# ---------------------------------------------------------------------------
# Section E: Independent QA Primitives & Runner
# ---------------------------------------------------------------------------

def compute_sha256(file_path: Path | str) -> str:
    """Compute the lowercase hex SHA-256 digest of a file."""
    path = Path(file_path)
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_asset_sha256(file_path: Path | str, expected_sha256: str) -> Dict[str, Any]:
    """Verify an asset file against an expected SHA-256 digest.

    Fails closed when the file is missing or the digest does not match.
    """
    path = Path(file_path)
    expected_norm = expected_sha256.strip().lower()
    if not path.is_file():
        return {
            "ok": False,
            "path": str(path),
            "expected_sha256": expected_norm,
            "actual_sha256": None,
            "error_code": "ASSET_NOT_FOUND",
            "reason": f"Asset file does not exist: {path}",
        }

    actual = compute_sha256(path)
    if actual != expected_norm:
        return {
            "ok": False,
            "path": str(path),
            "expected_sha256": expected_norm,
            "actual_sha256": actual,
            "error_code": "SHA256_MISMATCH",
            "reason": (
                f"Corrupted asset rejected: SHA-256 mismatch for {path.name} "
                f"(expected {expected_norm[:12]}..., got {actual[:12]}...)"
            ),
        }

    return {
        "ok": True,
        "path": str(path),
        "expected_sha256": expected_norm,
        "actual_sha256": actual,
        "error_code": None,
        "reason": "SHA-256 verified.",
    }


def resolve_asset_dependencies(
    asset_manifest: Mapping[str, Sequence[str]],
    available_assets: Iterable[str],
) -> Dict[str, Any]:
    """Resolve declared asset dependencies gracefully without raising on missing items."""
    available_set = set(available_assets)
    resolved: Dict[str, List[str]] = {}
    missing_by_asset: Dict[str, List[str]] = {}
    all_missing: List[str] = []

    for asset_name, deps in asset_manifest.items():
        present: List[str] = []
        missing: List[str] = []
        for dep in deps:
            if dep in available_set:
                present.append(dep)
            else:
                missing.append(dep)
                if dep not in all_missing:
                    all_missing.append(dep)
        resolved[asset_name] = present
        if missing:
            missing_by_asset[asset_name] = missing

    if all_missing:
        return {
            "ok": False,
            "error_code": "MISSING_DEPENDENCIES",
            "missing": sorted(all_missing),
            "missing_by_asset": missing_by_asset,
            "resolved": resolved,
            "reason": f"Missing {len(all_missing)} required dependency(ies): {', '.join(sorted(all_missing))}",
        }

    return {
        "ok": True,
        "error_code": None,
        "missing": [],
        "missing_by_asset": {},
        "resolved": resolved,
        "reason": "All asset dependencies resolved.",
    }


def create_directory_backup(source_dir: Path | str, backup_dir: Path | str) -> Dict[str, Any]:
    """Create a clean backup copy of ``source_dir`` at ``backup_dir`` with SHA-256 manifest."""
    src = Path(source_dir)
    dst = Path(backup_dir)
    if not src.is_dir():
        return {
            "ok": False,
            "error_code": "SOURCE_NOT_FOUND",
            "reason": f"Source directory does not exist: {src}",
            "manifest": {},
        }

    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    manifest: Dict[str, str] = {}
    for file_path in sorted(dst.rglob("*")):
        if file_path.is_file():
            rel = file_path.relative_to(dst).as_posix()
            manifest[rel] = compute_sha256(file_path)

    return {
        "ok": True,
        "error_code": None,
        "backup_dir": str(dst),
        "file_count": len(manifest),
        "manifest": manifest,
        "reason": f"Backed up {len(manifest)} file(s).",
    }


def rollback_directory_from_backup(
    target_dir: Path | str,
    backup_dir: Path | str,
    expected_manifest: Mapping[str, str] | None = None,
) -> Dict[str, Any]:
    """Restore ``target_dir`` to the exact state stored in ``backup_dir``."""
    target = Path(target_dir)
    backup = Path(backup_dir)
    if not backup.is_dir():
        return {
            "ok": False,
            "error_code": "BACKUP_NOT_FOUND",
            "reason": f"Backup directory does not exist: {backup}",
        }

    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(backup, target)

    restored_manifest: Dict[str, str] = {}
    for file_path in sorted(target.rglob("*")):
        if file_path.is_file():
            rel = file_path.relative_to(target).as_posix()
            restored_manifest[rel] = compute_sha256(file_path)

    if expected_manifest is not None and dict(expected_manifest) != restored_manifest:
        return {
            "ok": False,
            "error_code": "ROLLBACK_VERIFICATION_FAILED",
            "reason": "Restored directory manifest does not match backup manifest.",
            "restored_manifest": restored_manifest,
        }

    return {
        "ok": True,
        "error_code": None,
        "restored_file_count": len(restored_manifest),
        "restored_manifest": restored_manifest,
        "reason": f"Rolled back {len(restored_manifest)} file(s) with exact hash parity.",
    }


def check_install_guard(
    *,
    bo7_running: bool,
    owner_approved: bool = False,
    target_is_protected_binary: bool = False,
) -> Dict[str, Any]:
    """Evaluate install-safety policy without launching or probing BO7.

    Refuses installation when:
      - ``bo7_running`` is True
      - ``target_is_protected_binary`` is True
      - ``owner_approved`` is False
    """
    if bo7_running:
        return {
            "allowed": False,
            "code": "BO7_RUNNING",
            "reason": "Installation refused: BO7 is running. Close BO7 before installing.",
        }
    if target_is_protected_binary:
        return {
            "allowed": False,
            "code": "PROTECTED_BINARY",
            "reason": "Installation refused: modifying protected game binaries is prohibited.",
        }
    if not owner_approved:
        return {
            "allowed": False,
            "code": "OWNER_APPROVAL_REQUIRED",
            "reason": "Installation refused: explicit owner approval is required.",
        }
    return {
        "allowed": True,
        "code": "ALLOWED",
        "reason": "Install guard checks passed (BO7 not running, owner approved, non-protected target).",
    }


def _qa_check_corrupted_asset_sha256() -> Dict[str, Any]:
    """(a) Verify valid SHA-256 passes and corrupted asset is rejected."""
    with tempfile.TemporaryDirectory(prefix="bw_qa_sha256_") as tmp:
        asset_path = Path(tmp) / "sample_asset.bin"
        asset_path.write_bytes(b"BLACKWING_STUDIO_41_VALID_ASSET_PAYLOAD")
        good_digest = compute_sha256(asset_path)

        valid_result = verify_asset_sha256(asset_path, good_digest)

        # Corrupt a byte and verify rejection
        asset_path.write_bytes(b"BLACKWING_STUDIO_41_CORRUPTED_PAYLOAD!!")
        corrupted_result = verify_asset_sha256(asset_path, good_digest)

        passed = (
            valid_result["ok"] is True
            and corrupted_result["ok"] is False
            and corrupted_result["error_code"] == "SHA256_MISMATCH"
        )
        return {
            "passed": passed,
            "valid_check": valid_result,
            "corrupted_check": corrupted_result,
        }


def _qa_check_missing_dependency_handling() -> Dict[str, Any]:
    """(b) Verify missing dependencies return a graceful structured error."""
    manifest = {
        "map_kronos_arena": ["mat_floor_concrete", "tex_wall_albedo", "xmodel_crate_01"],
        "weapon_proto_smg": ["xmodel_crate_01", "xanim_reload_missing"],
    }
    available = ["mat_floor_concrete", "xmodel_crate_01"]

    result = resolve_asset_dependencies(manifest, available)
    expected_missing = ["tex_wall_albedo", "xanim_reload_missing"]
    passed = (
        result["ok"] is False
        and result["error_code"] == "MISSING_DEPENDENCIES"
        and result["missing"] == expected_missing
    )
    return {
        "passed": passed,
        "result": result,
    }


def _qa_check_backup_rollback_round_trip() -> Dict[str, Any]:
    """(c) Verify backup and rollback round-trip on an isolated temp directory."""
    with tempfile.TemporaryDirectory(prefix="bw_qa_rollback_") as tmp:
        root = Path(tmp)
        workspace = root / "workspace"
        backup = root / "backup"
        (workspace / "sub").mkdir(parents=True)
        (workspace / "config.json").write_text('{"version": "4.1"}', encoding="utf-8")
        (workspace / "sub" / "nav.dat").write_bytes(b"\x01\x02\x03\x04")

        backup_res = create_directory_backup(workspace, backup)

        # Mutate workspace: corrupt existing file, delete one, add stray file
        (workspace / "config.json").write_text('{"version": "CORRUPTED"}', encoding="utf-8")
        (workspace / "sub" / "nav.dat").unlink()
        (workspace / "stray_temp.tmp").write_text("should be removed on rollback", encoding="utf-8")

        rollback_res = rollback_directory_from_backup(
            workspace,
            backup,
            expected_manifest=backup_res["manifest"],
        )

        stray_removed = not (workspace / "stray_temp.tmp").exists()
        nav_restored = (workspace / "sub" / "nav.dat").read_bytes() == b"\x01\x02\x03\x04"
        config_restored = (workspace / "config.json").read_text(encoding="utf-8") == '{"version": "4.1"}'

        passed = (
            backup_res["ok"] is True
            and rollback_res["ok"] is True
            and stray_removed
            and nav_restored
            and config_restored
        )
        return {
            "passed": passed,
            "backup": backup_res,
            "rollback": rollback_res,
            "stray_removed": stray_removed,
        }


def _qa_check_bo7_running_install_guard() -> Dict[str, Any]:
    """(d) Verify BO7-running install guard refuses installation when bo7_running=True."""
    refused_running = check_install_guard(bo7_running=True, owner_approved=True)
    refused_unapproved = check_install_guard(bo7_running=False, owner_approved=False)
    refused_protected = check_install_guard(
        bo7_running=False,
        owner_approved=True,
        target_is_protected_binary=True,
    )
    allowed_safe = check_install_guard(
        bo7_running=False,
        owner_approved=True,
        target_is_protected_binary=False,
    )

    passed = (
        refused_running["allowed"] is False
        and refused_running["code"] == "BO7_RUNNING"
        and refused_unapproved["allowed"] is False
        and refused_unapproved["code"] == "OWNER_APPROVAL_REQUIRED"
        and refused_protected["allowed"] is False
        and refused_protected["code"] == "PROTECTED_BINARY"
        and allowed_safe["allowed"] is True
        and allowed_safe["code"] == "ALLOWED"
    )
    return {
        "passed": passed,
        "refused_when_bo7_running": refused_running,
        "refused_when_unapproved": refused_unapproved,
        "refused_when_protected_binary": refused_protected,
        "allowed_when_safe": allowed_safe,
    }


def run_independent_qa_checks() -> Dict[str, Any]:
    """Run all Studio 4.1 Section E independent QA checks (read-only / temp-isolated)."""
    checks = {
        "corrupted_asset_sha256_rejection": _qa_check_corrupted_asset_sha256(),
        "missing_dependency_graceful_handling": _qa_check_missing_dependency_handling(),
        "backup_rollback_round_trip": _qa_check_backup_rollback_round_trip(),
        "bo7_running_install_guard": _qa_check_bo7_running_install_guard(),
    }
    passed_count = sum(1 for item in checks.values() if item.get("passed") is True)
    total_count = len(checks)
    return {
        "suite": "studio41_independent_qa",
        "overall_passed": passed_count == total_count,
        "passed_count": passed_count,
        "total_count": total_count,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# Section F: Native Readiness Preparation (Fail-Closed Contracts)
# ---------------------------------------------------------------------------

class NativeInterfaceUnavailableError(RuntimeError):
    """Raised when a fail-closed native BO7 loader contract is invoked without an authorized interface."""


@dataclass(frozen=True)
class NativeLoaderSpec:
    asset_type: str
    milestone_id: str
    milestone_description: str


NATIVE_LOADER_SPECS: Tuple[NativeLoaderSpec, ...] = (
    NativeLoaderSpec(
        asset_type="XModel",
        milestone_id="M1",
        milestone_description="M1: Authorized native BO7 XModel geometry & LOD loader interface",
    ),
    NativeLoaderSpec(
        asset_type="XAnim",
        milestone_id="M2",
        milestone_description="M2: Authorized native BO7 XAnim skeletal & animation runtime interface",
    ),
    NativeLoaderSpec(
        asset_type="GfxImage",
        milestone_id="M3",
        milestone_description="M3: Authorized native BO7 GfxImage texture & streaming interface",
    ),
    NativeLoaderSpec(
        asset_type="Material",
        milestone_id="M4",
        milestone_description="M4: Authorized native BO7 Material & shader binding interface",
    ),
    NativeLoaderSpec(
        asset_type="WorldZone",
        milestone_id="M5",
        milestone_description="M5: Authorized native BO7 WorldZone BSP, lighting & collision streaming interface",
    ),
    NativeLoaderSpec(
        asset_type="Multiplayer",
        milestone_id="M6",
        milestone_description="M6: Authorized native BO7 Multiplayer dedicated server & network state interface",
    ),
)


class NativeAssetLoaderContract(ABC):
    """Documented fail-closed contract for future authorized native BO7 loaders.

    Implementations MUST NOT invent undocumented binary formats, patch protected
    binaries, or bypass authentication/anti-cheat. Until an authorized native
    BO7 interface exists for the corresponding milestone (M1-M6), every contract
    fails closed with ``status == "RED"`` and ``authorized_interface_available == False``.
    """

    asset_type: str = ""
    milestone_id: str = ""
    milestone_description: str = ""
    status: str = "RED"
    authorized_interface_available: bool = False

    def is_available(self) -> bool:
        """Return whether an authorized native BO7 interface is available (always False until M1-M6)."""
        return False

    def probe(self) -> Dict[str, Any]:
        """Return an honest, fail-closed capability report for this native loader."""
        return {
            "asset_type": self.asset_type,
            "status": "RED",
            "authorized_interface_available": False,
            "milestone_dependency": self.milestone_id,
            "milestone_description": self.milestone_description,
            "fail_closed": True,
            "reason": (
                f"Fail-closed: no authorized native BO7 {self.asset_type} interface is "
                f"available. Blocked on {self.milestone_id}."
            ),
        }

    def load(self, asset_path: Path | str) -> Any:
        """Fail closed when asked to load a native BO7 asset without an authorized interface."""
        raise NativeInterfaceUnavailableError(
            f"Cannot load native BO7 {self.asset_type} asset '{asset_path}': "
            f"authorized_interface_available=False (status=RED, requires {self.milestone_id})."
        )


class XModelNativeLoaderContract(NativeAssetLoaderContract):
    asset_type = "XModel"
    milestone_id = "M1"
    milestone_description = NATIVE_LOADER_SPECS[0].milestone_description


class XAnimNativeLoaderContract(NativeAssetLoaderContract):
    asset_type = "XAnim"
    milestone_id = "M2"
    milestone_description = NATIVE_LOADER_SPECS[1].milestone_description


class GfxImageNativeLoaderContract(NativeAssetLoaderContract):
    asset_type = "GfxImage"
    milestone_id = "M3"
    milestone_description = NATIVE_LOADER_SPECS[2].milestone_description


class MaterialNativeLoaderContract(NativeAssetLoaderContract):
    asset_type = "Material"
    milestone_id = "M4"
    milestone_description = NATIVE_LOADER_SPECS[3].milestone_description


class WorldZoneNativeLoaderContract(NativeAssetLoaderContract):
    asset_type = "WorldZone"
    milestone_id = "M5"
    milestone_description = NATIVE_LOADER_SPECS[4].milestone_description


class MultiplayerNativeLoaderContract(NativeAssetLoaderContract):
    asset_type = "Multiplayer"
    milestone_id = "M6"
    milestone_description = NATIVE_LOADER_SPECS[5].milestone_description


NATIVE_LOADER_CONTRACTS: Dict[str, NativeAssetLoaderContract] = {
    "XModel": XModelNativeLoaderContract(),
    "XAnim": XAnimNativeLoaderContract(),
    "GfxImage": GfxImageNativeLoaderContract(),
    "Material": MaterialNativeLoaderContract(),
    "WorldZone": WorldZoneNativeLoaderContract(),
    "Multiplayer": MultiplayerNativeLoaderContract(),
}


def probe_native_capabilities() -> Dict[str, Any]:
    """Probe all 6 native BO7 loader contracts (M1-M6) and return a fail-closed report."""
    capabilities = {
        name: contract.probe()
        for name, contract in NATIVE_LOADER_CONTRACTS.items()
    }
    return {
        "suite": "studio41_native_readiness",
        "overall_status": "RED",
        "authorized_interface_available": False,
        "native_certification_claimed": False,
        "milestones_required": ["M1", "M2", "M3", "M4", "M5", "M6"],
        "capabilities": capabilities,
    }
