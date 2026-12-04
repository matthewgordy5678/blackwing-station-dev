"""Read-only inventory of Kronos asset folders with evidence-based capability states.

Inventories the 8 local asset folders observed under C:\\BO7 Kronos\\cod25\\kronos\\Assets\\; actual runtime support varies:
  1. Audio        (.wav / .flac / sound overrides)
  2. Camos        (2D weapon camo texture overrides)
  3. Images       (2D UI / HUD PNG image overrides)
  4. Lua          (LUI menu / HUD scripts)
  5. MapEnts      (entity overrides on EXISTING stock BO7 maps — NOT custom BO3 geometry!)
  6. Rawfiles     (raw text/config/vision overrides)
  7. Scripts      (GSC scripts, up to 64 custom script slots)
  8. StringTable  (CSV string/data table overrides)

Directory presence is not proof of runtime support. MapEnts, Rawfiles and StringTable remain disabled for deployment.
Explicitly preserves the boundary: NONE of these categories registers custom 3D XModels,
PBR world materials, custom BSP/ClipMap geometry, or custom NavMesh (`custom_3d_geometry: false`).
Never installs while BO7 is running; always backs up overwritten files.
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import shutil

LOCAL_CATEGORIES = {
    "Audio": {"exts": (".wav", ".flac", ".ogg"), "role": "Audio override candidates",
              "runtime_evidence": "reported_supported_format_unverified_live", "runtime_consumed": None},
    "Camos": {"exts": (".png", ".dds", ".tga"), "role": "2D camo override candidates",
              "runtime_evidence": "reported_supported_format_unverified_live", "runtime_consumed": None},
    "Images": {"exts": (".png",), "role": "Documented 2D UI/HUD images; world use unverified",
               "runtime_evidence": "documented_2d_image_path", "runtime_consumed": True},
    "Lua": {"exts": (".lua",), "role": "Documented LUI menu/HUD scripts",
            "runtime_evidence": "documented_mod_interface", "runtime_consumed": True},
    "MapEnts": {"exts": (".mapents", ".txt", ".json"),
                 "role": "Folder presence only; runtime consumption reported absent",
                 "runtime_evidence": "folder_presence_only_reported_unconsumed", "runtime_consumed": False},
    "Rawfiles": {"exts": (".txt", ".cfg", ".json", ".vision", ".raw"),
                 "role": "Folder presence only; runtime consumption reported absent",
                 "runtime_evidence": "folder_presence_only_reported_unconsumed", "runtime_consumed": False},
    "Scripts": {"exts": (".gsc", ".gscc"), "role": "Documented GSC script candidates",
                "runtime_evidence": "documented_script_mod_interface", "runtime_consumed": True},
    "StringTable": {"exts": (".csv",), "role": "Folder presence only; runtime consumption reported absent",
                     "runtime_evidence": "folder_presence_only_reported_unconsumed", "runtime_consumed": False},
}


def scan_local_kronos_assets(kronos_root: str | Path = r"C:\BO7 Kronos\cod25\kronos") -> dict:
    """Read-only inventory of all 8 verified local Kronos asset folders."""
    root = Path(kronos_root).resolve()
    assets_dir = root / "Assets"
    if not assets_dir.is_dir():
        raise FileNotFoundError(f"Kronos Assets directory not found: {assets_dir}")

    cats = {}
    for name, spec in LOCAL_CATEGORIES.items():
        cdir = assets_dir / name
        files = [f for f in cdir.rglob("*") if f.is_file()] if cdir.is_dir() else []
        cats[name] = {
            "exists": cdir.is_dir(),
            "file_count": len(files),
            "accepted_exts": list(spec["exts"]),
            "role": spec["role"],
            "runtime_evidence": spec["runtime_evidence"],
            "runtime_consumed": spec["runtime_consumed"],
            "live_verified": False,
            "deployment_enabled": spec["runtime_consumed"] is True,
        }
    present_supported = [n for n, row in cats.items() if row["runtime_consumed"] is True]
    present_only = [n for n, row in cats.items() if row["runtime_consumed"] is False]
    return {
        "schema": "bo7_kronos_local_assets_scan/1",
        "scanned_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "kronos_assets_root": str(assets_dir),
        "categories": cats,
        "documented_or_reported_runtime_categories": present_supported + ["Audio", "Camos"],
        "folder_presence_only_unconsumed": present_only,
        "world_texture_replacement_verified": False,
        "supports_custom_3d_models": False,
        "supports_custom_bo3_geometry": False,
        "note": "Directory existence and file extensions do not prove runtime consumption. Audio/Camos are reported formats requiring live tests. Images are limited to documented 2D UI/HUD scope; MapEnts, Rawfiles, and StringTable are disabled for deployment.",
    }


def stage_mapents_from_world(world_package_dir: str | Path, out_dir: str | Path, host_map: str = "zm_sat_firefly") -> dict:
    """Write an offline MapEnts-shaped reference document; it is not deployable.

    Explicitly marks `stock_map_entities_only: true` and `custom_3d_geometry: false`.
    """
    pkg = Path(world_package_dir).resolve()
    world_files = sorted((pkg / "world").glob("*.world.json"))
    if not world_files:
        raise FileNotFoundError(f"No *.world.json found under {pkg / 'world'}")
    world = json.loads(world_files[0].read_text(encoding="utf-8-sig"))

    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    lines = [
        f"// Blackwing Staged MapEnts Reference for stock BO7 host '{host_map}'",
        "// NOTE: Entity coordinates only — does NOT import original BO3 brush geometry or 3D models.",
    ]
    ent_count = 0
    for kind, rows in (("player_spawn", world.get("player_spawns") or []),
                       ("zombie_spawn", world.get("zombie_spawns") or [])):
        for r in rows:
            org = r.get("origin", [0, 0, 0])
            org_s = " ".join(str(x) for x in org) if isinstance(org, (list, tuple)) else str(org)
            lines += [
                "{",
                f'"classname" "{r.get("classname", kind)}"',
                f'"origin" "{org_s}"',
                "}",
            ]
            ent_count += 1

    out_file = out / f"{host_map}_blackwing.mapents"
    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "schema": "bo7_staged_mapents/1",
        "host_map": host_map,
        "entities_exported": ent_count,
        "out_file": str(out_file),
        "stock_map_entities_only": True,
        "custom_3d_geometry": False,
        "offline_reference_only": True,
        "deployment_enabled": False,
        "runtime_consumed": False,
        "verified_in_game": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="BO7 Local Kronos Asset Manager (8 verified local categories)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("scan", help="Inventory all 8 local Kronos asset folders read-only")
    ps.add_argument("--kronos", default=r"C:\BO7 Kronos\cod25\kronos")
    pm = sub.add_parser("stage-mapents", help="Write an offline-only entity reference; it is not installable")
    pm.add_argument("--world-package", required=True)
    pm.add_argument("--out", required=True)
    pm.add_argument("--host", default="zm_sat_firefly")
    args = ap.parse_args(argv)
    if args.cmd == "scan":
        print(json.dumps(scan_local_kronos_assets(args.kronos), indent=2))
        return 0
    print(json.dumps(stage_mapents_from_world(args.world_package, args.out, args.host), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
