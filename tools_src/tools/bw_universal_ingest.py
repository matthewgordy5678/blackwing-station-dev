"""bw_universal_ingest.py - Universal ('Any Game') staging-folder ingestion helper.

Reads standardized map exports (.gltf, .glb, .obj, .fbx + .png/.tga/.dds/.jpg) read-only,
generates an isolated host slot namespace (zm_bw_<game>_<map>), emits a clean offline handoff
package (geometry/, entities.json, models.json, tour_summary.json, slot_meta.json), and flags
textures needing DDS conversion (BC1/BC3/BC7/BC5) via bw_launcher_textures.py.
Never modifies original game/staging folders or host_map_registry.json.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
GEOM_EXTS = {".gltf", ".glb", ".obj", ".fbx", ".mtl"}
TEX_EXTS = {".png", ".tga", ".dds", ".jpg", ".jpeg"}


def _slug(text: str, fallback: str = "custom") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")
    s = re.sub(r"_+", "_", s)[:24].strip("_")
    return s or fallback


def make_slot_ids(source_game: str, map_name: str) -> dict[str, str]:
    """Build isolated BO7 host-slot IDs matching bw_host_registry.SHAPE."""
    g = _slug(source_game, "custom")
    m = _slug(map_name, "map")
    stem = f"{g}_{m}"
    return {
        "source_game": g,
        "source_map": m,
        "host_map_id": f"zm_bw_{stem}",
        "zone_prefix": f"zone_bw_{stem}_",
        "worldspawn_id": f"ws_bw_{stem}",
    }


def _check_slot_conflicts(ids: dict[str, str], base: Path) -> list[str]:
    conflicts: list[str] = []
    for rel in (base / "data" / "host_map_registry.json", base / "data" / "staged_registry.json", base / "staged_registry.json"):
        if not rel.is_file():
            continue
        try:
            doc = json.loads(rel.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        entries = doc.get("entries") if isinstance(doc, dict) else (doc if isinstance(doc, list) else [])
        for e in entries or ():
            if not isinstance(e, dict):
                continue
            same_map = (
                str(e.get("source_game", "")).lower() == ids["source_game"]
                and str(e.get("source_map", "")).lower() == ids["source_map"]
            )
            if same_map:
                continue
            for field in ("host_map_id", "zone_prefix", "worldspawn_id"):
                if str(e.get(field, "")).lower() == ids[field].lower():
                    conflicts.append(f"{rel.name}: {field}={ids[field]} already used by {e.get('display_name') or e.get('host_map_id')}")
    return conflicts


def load_universal_preset(base: Path = BASE) -> dict:
    """Read adapters.json['presets']['universal'] with safe defaults."""
    defaults = {
        "model_ext": [".gltf", ".glb", ".obj", ".fbx"],
        "texture_ext": [".png", ".tga", ".dds", ".jpg"],
        "dds_quality": "standard",
        "dds_out": "textures/dds",
        "normal_suffixes": ["_n", "_nrm", "_normal", "_normalmap", "_bump"],
        "mask_suffixes": ["_r", "_rough", "_roughness", "_spec", "_specular", "_orm", "_mask", "_m", "_metal", "_ao"],
    }
    p = base / "adapters.json"
    if not p.is_file():
        return defaults
    try:
        doc = json.loads(p.read_text(encoding="utf-8-sig"))
        preset = ((doc.get("presets") or {}).get("universal") or {}) if isinstance(doc, dict) else {}
        if isinstance(preset, dict):
            out = dict(defaults)
            for k in defaults:
                if preset.get(k) not in (None, ""):
                    out[k] = preset[k]
            return out
    except (OSError, ValueError):
        pass
    return defaults


def ingest_staging_folder(
    source_game: str,
    map_name: str,
    staging_dir: str | Path,
    out_root: str | Path,
    *,
    base: Path = BASE,
    converter_path: str | Path | None = None,
    dds_quality: str | None = None,
) -> dict:
    """Ingest a staging folder read-only into <out_root>/<host_map_id>/ and return summary dict."""
    src = Path(staging_dir).resolve()
    if not src.is_dir():
        raise FileNotFoundError(f"Staging folder not found: {src}")
    ids = make_slot_ids(source_game, map_name)
    conflicts = _check_slot_conflicts(ids, base)
    if conflicts:
        raise ValueError("Host slot conflict: " + "; ".join(conflicts))

    preset = load_universal_preset(base)
    model_exts = {e.lower() for e in preset["model_ext"]} | {".mtl"}
    tex_exts = {e.lower() for e in preset["texture_ext"]} | {".jpeg"}
    eff_quality = str(dds_quality or preset["dds_quality"] or "standard").lower()
    dds_out_rel = Path(str(preset["dds_out"] or "textures/dds"))

    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    import bw_launcher_textures as LT
    import bw_maker_cli as MC

    geom_files: list[Path] = []
    tex_files: list[Path] = []
    png_files: list[Path] = []
    other_convert: list[dict] = []

    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        ext = p.suffix.lower()
        if ext in model_exts:
            geom_files.append(p)
        elif ext in tex_exts:
            tex_files.append(p)
            if ext == ".png":
                png_files.append(p)
            elif ext in (".tga", ".jpg", ".jpeg"):
                other_convert.append({"file": p.relative_to(src).as_posix(), "needs_dds": True, "note": f"{ext} -> DDS conversion needed"})

    if not geom_files:
        raise ValueError(f"No supported geometry files (.gltf/.glb/.obj/.fbx/.mtl) found in {src}")

    out_parent = Path(out_root).resolve()
    out_parent.mkdir(parents=True, exist_ok=True)
    target = out_parent / ids["host_map_id"]
    staging_out = out_parent / f".{ids['host_map_id']}.bw_tmp_{uuid.uuid4().hex[:8]}"
    staging_out.mkdir(parents=True, exist_ok=False)

    try:
        geo_out = staging_out / "geometry"
        for p in (*geom_files, *tex_files):
            rel = p.relative_to(src)
            dst = geo_out / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)

        tex_plan = LT.plan_textures(
            png_files,
            staging_out / dds_out_rel,
            source_root=src,
            converter_path=converter_path,
            dds_quality=eff_quality,
            normal_suffixes=preset["normal_suffixes"],
            mask_suffixes=preset["mask_suffixes"],
            skip_up_to_date=True,
        )
        missing_mtl = LT.check_mtl_references(geo_out)

        entities = {"schema": "blackwing.entities/1", "host_map_id": ids["host_map_id"], "entities": []}
        models = {
            "schema": "blackwing.models/1",
            "host_map_id": ids["host_map_id"],
            "models": [p.relative_to(src).as_posix() for p in geom_files if p.suffix.lower() != ".mtl"],
        }
        (staging_out / "entities.json").write_text(json.dumps(entities, indent=2) + "\n", encoding="utf-8")
        (staging_out / "models.json").write_text(json.dumps(models, indent=2) + "\n", encoding="utf-8")
        meta = {
            "schema": "blackwing.universal_ingest/1",
            **ids,
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "geometry_count": len(geom_files),
            "texture_count": len(tex_files),
            "png_dds_plan": tex_plan.to_dict(),
            "other_textures_needing_dds": other_convert,
            "missing_mtl_refs": missing_mtl,
        }
        (staging_out / "slot_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        MC.write_tour(staging_out, host_map_id=ids["host_map_id"], game=ids["source_game"], mode="zombies", base=base)

        if target.exists():
            backup = out_parent / f"{ids['host_map_id']}.bak"
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            os.replace(target, backup)
        os.replace(staging_out, target)
    except Exception:
        shutil.rmtree(staging_out, ignore_errors=True)
        raise

    return {
        "ok": True,
        "output_dir": str(target),
        "dds_quality": eff_quality,
        "dds_out": dds_out_rel.as_posix(),
        **ids,
        "geometry_files": len(geom_files),
        "texture_files": len(tex_files),
        "dds_counts": tex_plan.counts_by_format,
        "other_textures_needing_dds": len(other_convert),
        "missing_mtl_refs": missing_mtl,
    }
