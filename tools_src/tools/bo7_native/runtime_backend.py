"""Component 3: BO7 Runtime Loader (Runtime Backend).

Reuses tools/native_asset_bridge.py, tools/asset_loading_backends.py, and tools/loader_contract.py.
Separates:
  1. Offline Package Registration & Validation (SHA-256, topological dependency order, completeness).
  2. Live BO7 Runtime Registration Probe (read-only against Kronos; fails closed with exact
     `missing_runtime_requirements` — never fabricates native loading or bypasses security).
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import asset_loading_backends as ALB  # noqa: E402
import loader_contract as LC  # noqa: E402
import native_asset_bridge as NAB  # noqa: E402

MISSING_RUNTIME_REQUIREMENTS = [
    {
        "id": "REQ-01",
        "component": "XModel Registration API",
        "interface": "register_xmodel(name, mesh_stream, lods, material_slots)",
        "status": "missing",
        "why": "Kronos Workshop allowlist only accepts mod.json, scripts/*.gsc, lua/*.lua, images/*.png; no XModel registration interface exists.",
    },
    {
        "id": "REQ-02",
        "component": "Material & World Texture Registration API",
        "interface": "register_material(name, shader_tech, albedo_img, normal_img, gloss_img)",
        "status": "missing",
        "why": "Kronos PNG replacement targets 2D UI images only; no world PBR material/shader registration API exists.",
    },
    {
        "id": "REQ-03",
        "component": "World BSP / ClipMap Zone Loader",
        "interface": "register_world_zone(zone_name, bsp_geo, clipmap_brushes, lighting_grid)",
        "status": "missing",
        "why": "No documented offline zone compiler or runtime BSP/ClipMap loader exists for BO7.",
    },
    {
        "id": "REQ-04",
        "component": "Navigation Mesh Registration API",
        "interface": "register_navmesh(zone_name, nav_polys, offmesh_links)",
        "status": "missing",
        "why": "Zombie pathfinding requires engine navmesh registration; host-map routing only reuses a stock BO7 map's navmesh.",
    },
    {
        "id": "REQ-05",
        "component": "Standalone Custom Map Entry & Launch Contract",
        "interface": "register_map_entry(map_id, zone_name, entry_script)",
        "status": "missing",
        "why": "Host-map routing launches an existing BO7 map rather than loading a standalone compiled BO3 world.",
    },
]


def validate_and_probe_runtime(package_dir: str | Path, kronos_root: str | Path | None = None, target: str = "bo7") -> dict:
    """Validate an offline compiled package and probe documented loading interfaces for any of the 9 supported CoDs."""
    import cod_targets as CT
    tid = CT.normalize_cod(target)
    info = CT.detect_cod(tid)
    pkg = Path(package_dir).resolve()
    registration_request = None
    if tid == "bo7":
        registration_request = NAB.build_runtime_registration_request(
            pkg, backend_id="bo7_native_assets", target="bo7"
        )
        lc_val = registration_request["offline_validation"]
    else:
        lc_val = LC.validate_asset_package(pkg)
    backends = ALB.list_backends("bo7") if tid == "bo7" else []

    kronos_scan = None
    if tid == "bo7" and kronos_root and Path(kronos_root).is_dir():
        try:
            kronos_scan = NAB.scan_kronos(kronos_root)
        except Exception as e:  # noqa: BLE001
            kronos_scan = {"error": str(e)}

    if tid in ("bo3", "waw", "bo1", "cod4", "cod2"):
        reg_status = "mod_tools_offline_ready_unverified"
        missing_reqs = []
    elif tid in ("bo2", "iw4x", "iw5"):
        reg_status = "script_only_client_no_native_models"
        missing_reqs = MISSING_RUNTIME_REQUIREMENTS[:3]
    else:
        reg_status = "blocked_missing_runtime_interface"
        missing_reqs = MISSING_RUNTIME_REQUIREMENTS

    report = {
        "schema": "bo7_runtime_loader_report/1",
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "target": tid,
        "target_detected": info.detected,
        "package_dir": str(pkg),
        "offline_validation": lc_val,
        "bo7_backends": backends,
        "runtime_registration_request": registration_request,
        "kronos_scan_summary": (
            {
                "kronos_root": kronos_scan.get("kronos_root"),
                "documented_mod_file_paths": kronos_scan.get("documented_mod_file_paths"),
                "features": kronos_scan.get("features"),
            }
            if isinstance(kronos_scan, dict) and "kronos_root" in kronos_scan
            else kronos_scan
        ),
        "native_registration_status": reg_status,
        "runtime_ready": False,
        "verified_in_game": False,
        "host_map_routing_used": False,
        "stock_substitution": False,
        "missing_runtime_requirements": missing_reqs,
        "missing_native_interface_contract": (
            registration_request.get("missing_interfaces", [])
            if registration_request else []
        ),
    }
    (pkg / "runtime_loader_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Component 3: BO7 Runtime Loader (Offline Validation + Read-Only Interface Probe)")
    ap.add_argument("--package", required=True, help="Compiled asset or world package directory containing asset-package.json")
    ap.add_argument("--kronos", default=r"C:\BO7 Kronos\cod25\kronos")
    args = ap.parse_args(argv)
    r = validate_and_probe_runtime(args.package, kronos_root=args.kronos)
    print(json.dumps(r, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
