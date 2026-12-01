"""Build and link the Harvest barrel as a new BO3 asset in a scratch usermap.

This verifies the BO3 source/compiler path only. It never launches BO3 or BO7,
and it does not create a BO7 package or prove that Kronos can load the model.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile


TOOLS_DIR = Path(__file__).resolve().parent
CONVERTER = TOOLS_DIR / "barrel_glb_to_xmodel.py"
TEMPLATE_GDT = "zm_battlefront_outbreak.gdt"
TEMPLATE_MODEL = "zm_outbreak_autumn_barrel"
MATERIALS = ("zm_outbreak_autumn_iron", "zm_outbreak_autumn_wood")
IMAGES = ("i_zm_outbreak_autumn_iron_c", "i_zm_outbreak_autumn_wood_c")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(command: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, str]:
    p = subprocess.run(command, cwd=cwd, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       errors="replace", check=False)
    return p.returncode, p.stdout


def export_geometry_stats(path: Path) -> dict[str, int]:
    """Count source faces and zero-area faces so converter drops are explainable."""
    positions: dict[int, tuple[float, float, float]] = {}
    faces: list[list[int]] = []
    section = ""
    current = -1
    for line in path.read_text(encoding="ascii").splitlines():
        if line.startswith("NUMVERTS "):
            section = "verts"
            continue
        if line.startswith("NUMFACES "):
            section = "faces"
            continue
        if section == "verts":
            m = re.match(r"VERT (\d+)$", line)
            if m:
                current = int(m.group(1))
                continue
            m = re.match(r"OFFSET ([^,]+), ([^,]+), ([^,]+)", line)
            if m:
                positions[current] = tuple(map(float, m.groups()))
                continue
        elif section == "faces":
            if line.startswith("TRI "):
                faces.append([])
                continue
            m = re.match(r"VERT (\d+)$", line)
            if m and faces:
                faces[-1].append(int(m.group(1)))

    zero_area = 0
    for face in faces:
        if len(face) != 3 or any(i not in positions for i in face):
            raise ValueError("Malformed xmodel_export triangle data")
        a, b, c = (positions[i] for i in face)
        u = tuple(b[i] - a[i] for i in range(3))
        v = tuple(c[i] - a[i] for i in range(3))
        cross = (u[1] * v[2] - u[2] * v[1],
                 u[2] * v[0] - u[0] * v[2],
                 u[0] * v[1] - u[1] * v[0])
        if sum(x * x for x in cross) <= 1e-20:
            zero_area += 1
    return {"vertices": len(positions), "source_triangles": len(faces),
            "zero_area_triangles": zero_area,
            "drawable_triangles": len(faces) - zero_area}


def extract_gdt_model(template: Path, template_name: str, asset_name: str,
                      filename: str) -> str:
    lines = template.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(rf'^\s*"{re.escape(template_name)}"\s*\(\s*"xmodel\.gdf"\s*\)', line):
            start = i
            break
    if start is None:
        raise ValueError(f"Template xmodel GDT entry not found: {template_name}")
    block: list[str] = []
    depth = 0
    saw_open = False
    for line in lines[start:]:
        if not block:
            line = re.sub(rf'"{re.escape(template_name)}"', f'"{asset_name}"', line, count=1)
        if '"filename"' in line:
            escaped = filename.replace("\\", "\\\\")
            line = f'\t\t"filename" "{escaped}"'
        block.append(line)
        depth += line.count("{") - line.count("}")
        saw_open |= "{" in line
        if saw_open and depth == 0:
            break
    if not saw_open or depth != 0:
        raise ValueError("Could not read a complete xmodel GDT entry")
    return "\n".join(block) + "\n"


def read_asset_rows(path: Path) -> list[list[str]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def unique_map_name(bo3: Path) -> str:
    stem = "bwbarrel" + time.strftime("%H%M%S")
    candidate = stem[:20]
    n = 1
    while (bo3 / "usermaps" / candidate).exists():
        suffix = f"{n:02d}"
        candidate = (stem[:18] + suffix)[:20]
        n += 1
    return candidate


def build_link_test(source_zip: Path, bo3_root: Path,
                    asset_name: str = "bw_barrel") -> dict:
    source_zip = source_zip.resolve()
    bo3_root = bo3_root.resolve()
    if not source_zip.is_file():
        raise FileNotFoundError(source_zip)
    required = [bo3_root / "bin" / "export2bin.exe",
                bo3_root / "bin" / "linker_modtools.exe",
                bo3_root / "gdtdb" / "gdtdb.exe",
                bo3_root / "source_data" / TEMPLATE_GDT]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError("BO3 Mod Tools files missing:\n" + "\n".join(missing))
    if not re.fullmatch(r"[a-z0-9_]{1,32}", asset_name):
        raise ValueError("Asset name must be 1–32 lowercase letters, digits, or underscores")

    model_folder = f"{asset_name}_codex"
    model_dir = bo3_root / "model_export" / model_folder
    model_path = model_dir / f"{asset_name}.xmodel_bin"
    gdt_path = bo3_root / "source_data" / f"{asset_name}_codex.gdt"
    expected_gdt_filename = f"{model_folder}\\{asset_name}.xmodel_bin"
    if model_dir.exists() and not model_path.is_file():
        raise FileExistsError(f"Refusing to reuse incomplete model folder: {model_dir}")
    if gdt_path.exists() and expected_gdt_filename not in gdt_path.read_text(
            encoding="utf-8-sig", errors="replace"):
        raise FileExistsError(f"Existing GDT entry differs; refusing to overwrite: {gdt_path}")

    with tempfile.TemporaryDirectory(prefix="bw-barrel-bo3-") as temp:
        temp_dir = Path(temp)
        convert_dir = temp_dir / "convert"
        convert_dir.mkdir()
        rc, conversion_log = run([sys.executable, str(CONVERTER), str(source_zip),
                                  str(convert_dir), f"--name={asset_name}"],
                                 TOOLS_DIR, os.environ.copy())
        if rc != 0:
            raise RuntimeError("GLB → BO3 xmodel_export failed:\n" + conversion_log[-6000:])
        export_path = convert_dir / f"{asset_name}.xmodel_export"
        if not export_path.is_file():
            raise RuntimeError("The BO3 xmodel_export was not written")
        geometry = export_geometry_stats(export_path)

        env = os.environ.copy()
        env["TA_GAME_PATH"] = str(bo3_root) + "\\"
        env["TA_TOOLS_PATH"] = str(bo3_root) + "\\"
        env["TA_LOCAL_ASSET_CACHE"] = str(bo3_root / "share" / "assetconvert") + "\\"

        if model_dir.exists():
            candidate_dir = temp_dir / "candidate"
            candidate_dir.mkdir()
            shutil.copy2(export_path, candidate_dir / export_path.name)
            for png in convert_dir.glob("*.png"):
                shutil.copy2(png, candidate_dir / png.name)
            rc, bin_log = run([str(bo3_root / "bin" / "export2bin.exe"),
                               "/s", "*.xmodel_export"], candidate_dir, env)
            candidate_bin = next((p for p in candidate_dir.iterdir()
                                  if p.suffix.lower() == ".xmodel_bin"), None)
            if rc != 0 or candidate_bin is None:
                raise RuntimeError("BO3 export2bin failed:\n" + bin_log[-6000:])
            if sha256(candidate_bin) != sha256(model_path):
                raise FileExistsError("Existing BO3 model differs from this source; refusing to overwrite it")
            model_bin_hash = sha256(model_path)
        else:
            model_dir.mkdir(parents=True)
            shutil.copy2(export_path, model_dir / export_path.name)
            for png in convert_dir.glob("*.png"):
                shutil.copy2(png, model_dir / png.name)
            rc, bin_log = run([str(bo3_root / "bin" / "export2bin.exe"),
                               "/s", "*.xmodel_export"], model_dir, env)
            generated_bin = next((p for p in model_dir.iterdir()
                                  if p.suffix.lower() == ".xmodel_bin"), None)
            if rc != 0 or generated_bin is None:
                raise RuntimeError("BO3 export2bin failed:\n" + bin_log[-6000:])
            if generated_bin.name.casefold() != model_path.name.casefold():
                generated_bin.replace(model_path)
            model_bin_hash = sha256(model_path)

        added_gdt = False
        if not gdt_path.exists():
            block = extract_gdt_model(bo3_root / "source_data" / TEMPLATE_GDT,
                                      TEMPLATE_MODEL, asset_name, expected_gdt_filename)
            gdt_path.write_text(block, encoding="utf-8")
            added_gdt = True

        map_name = unique_map_name(bo3_root)
        map_dir = bo3_root / "usermaps" / map_name
        zone_source = map_dir / "zone_source"
        (zone_source / "loc").mkdir(parents=True)
        (zone_source / f"{map_name}.zone").write_text(f"xmodel,{asset_name}\n", encoding="ascii")
        (zone_source / "loc" / f"{map_name}.zone").write_text("// no localized assets\n", encoding="ascii")

        gdt_log = ""
        if added_gdt:
            db = bo3_root / "gdtdb" / "gdt.db"
            backup = Path(tempfile.gettempdir()) / f"{asset_name}_gdt_db_backup_{time.strftime('%Y%m%d_%H%M%S')}.db"
            shutil.copy2(db, backup)
            rc, gdt_log = run([str(bo3_root / "gdtdb" / "gdtdb.exe"), "/update"],
                              bo3_root / "gdtdb", env)
        else:
            backup = None
            rc = 0

        linker_log_path = map_dir / "linker.log"
        link_rc, linker_log = run([str(bo3_root / "bin" / "linker_modtools.exe"),
                                   "-language", "english", "-modsource", map_name],
                                  bo3_root / "bin", env)
        linker_log_path.write_text(linker_log, encoding="utf-8", errors="replace")

        out_dir = map_dir / "zone"
        ff = out_dir / f"{map_name}.ff"
        xpak = out_dir / f"{map_name}.xpak"
        model_report = zone_source / "all" / "assetinfo" / f"{map_name}_xmodel.csv"
        asset_report = zone_source / "all" / "assetinfo" / f"{map_name}.csv"
        model_rows = read_asset_rows(model_report)
        asset_rows = read_asset_rows(asset_report)
        model_row = next((r for r in model_rows[1:] if r and r[0] == asset_name), None)
        listed = {r[1] for r in asset_rows[1:] if len(r) > 1}
        required_assets = {f"mc/{MATERIALS[0]}", f"mc/{MATERIALS[1]}", *IMAGES}
        missing_assets = sorted(required_assets - listed)
        hard_errors = bool(re.search(r"\^1|UNRECOVERABLE|ERROR:", linker_log, re.I))
        files_ok = ff.is_file() and ff.stat().st_size > 0 and xpak.is_file() and xpak.stat().st_size > 0
        geometry_ok = bool(model_row and len(model_row) > 6 and int(model_row[6]) == geometry["drawable_triangles"])
        verified = files_ok and model_row is not None and not missing_assets and geometry_ok and not hard_errors

        report = {
            "scope": "BO3 source/compiler link test only. No BO3/BO7 game launch; no BO7 package or loader test.",
            "result": "PASS_WITH_WARNINGS" if verified and (geometry["zero_area_triangles"] or link_rc != 0 or rc != 0) else ("PASS" if verified else "FAIL"),
            "asset_name": asset_name,
            "map_name": map_name,
            "source_zip": str(source_zip),
            "bo3_root": str(bo3_root),
            "source_geometry": geometry,
            "linked_triangles": int(model_row[6]) if model_row and len(model_row) > 6 else None,
            "material_names": list(MATERIALS),
            "image_names": list(IMAGES),
            "missing_reported_assets": missing_assets,
            "gdtdb_exit_code": rc,
            "gdtdb_backup": str(backup) if backup else None,
            "linker_exit_code": link_rc,
            "hard_link_errors": hard_errors,
            "outputs": {"ff": str(ff), "xpak": str(xpak)},
            "sha256": {"xmodel_bin": model_bin_hash,
                       "ff": sha256(ff) if ff.is_file() else None,
                       "xpak": sha256(xpak) if xpak.is_file() else None},
            "warnings": [f"BO3 export2bin removed {geometry['zero_area_triangles']} zero-area source triangles"
                         ] if geometry["zero_area_triangles"] else [],
        }
        report_path = map_dir / "bo3_link_report.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        report["report_path"] = str(report_path)
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Harvest barrel handoff ZIP")
    parser.add_argument("--bo3-root", required=True, type=Path, help="BO3 Mod Tools/game root")
    parser.add_argument("--asset-name", default="bw_barrel")
    args = parser.parse_args()
    try:
        report = build_link_test(args.source, args.bo3_root, args.asset_name)
    except Exception as exc:
        print(json.dumps({"result": "FAIL", "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["result"].startswith("PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
