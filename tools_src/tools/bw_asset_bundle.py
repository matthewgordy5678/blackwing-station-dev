"""Private, file-only export batches. Never use a manifest as a list of paths to copy."""
import json
import uuid
from pathlib import Path

import bw_game_mounts as mounts

MODELS = {".glb", ".obj", ".cast"}
PICTURES = {".png", ".dds", ".tga", ".jpg", ".jpeg"}
AUDIO = {".wav", ".ogg", ".mp3", ".flac", ".opus"}
PRIMARY = {"maps": MODELS, "characters": MODELS, "weapons": MODELS,
           "models": MODELS, "animations": {".cast"}, "pictures": PICTURES,
           "hud": PICTURES, "sounds": AUDIO}
SIDE = {"materials.json", "lighting.json", "entities.json", "models.json", "environment_fx.json"}
MANIFEST = "asset_bundle.json"


def reserve(base, config):
    root = Path(base).resolve()
    batch = root / "exports/asset_bundles" / ("bw_" + uuid.uuid4().hex[:16])
    mounts.check_output(root, batch, config)
    batch.mkdir(parents=True, exist_ok=False)
    return batch


def safe(path):
    if path.is_symlink() or path.resolve() != path or (path.is_file() and path.stat().st_nlink > 1):
        raise ValueError("Linked file or directory in export: " + path.name)


def inventory(batch, reports=None):
    safe(batch)
    items, files = [], []
    if reports is None:
        reports = sorted(batch.glob("*/export_report.json")) + sorted(batch.glob("*/*/export_report.json"))
    for report in reports:
        folder = report.parent
        if any(p.endswith((".bak", ".new")) or p == "_texture_cache" for p in folder.relative_to(batch).parts):
            continue
        safe(report)
        data = json.loads(report.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("Invalid export report")
        kind = "maps" if data.get("map") else data.get("what")
        name = data.get("map") or data.get("thing")
        unchanged = data.get("game_packs_unchanged", data.get("game_folder_unchanged"))
        if unchanged is not True or kind not in PRIMARY or not name or not data.get("game"):
            raise ValueError("Incomplete export or source files changed. Re-export before sending.")
        paths = []
        primary = False
        for p in sorted(folder.rglob("*")):
            safe(p)
            if not p.is_file():
                continue
            ext = p.suffix.lower()
            if ext not in MODELS | PICTURES | AUDIO | {".mtl"} and p.name not in SIDE:
                continue
            size = p.stat().st_size
            if not size:
                raise ValueError("Empty export: " + p.name)
            if ext == ".dds":
                with p.open("rb") as stream:
                    if stream.read(4) != b"DDS ":
                        raise ValueError("Invalid DDS: " + p.name)
            rel = p.relative_to(batch)
            files.append((p, rel))
            paths.append({"path": rel.as_posix(), "bytes": size})
            if ext in PRIMARY[kind]:
                part = p.relative_to(folder).parts[0].lower()
                primary |= part == {"hud": "pictures", "pictures": "pictures",
                                    "sounds": "sounds", "animations": "animations"}.get(kind, "geometry")
        if not primary:
            raise ValueError("No supported " + kind + " payload for " + str(name))
        items.append(dict(game=data["game"], kind=kind, name=name, files=paths))
    if not items:
        raise ValueError("No completed exports found.")
    return dict(schema="blackwing.asset_bundle/1", slot=batch.name, items=items, in_bo7=False), files


def finish(batch, game, kind, count):
    doc, _ = inventory(batch)
    items = doc["items"]
    if len(items) != count or any(i["game"] != game or i["kind"] != kind for i in items):
        raise ValueError("The export did not produce every selected item. Check for duplicate names.")
    mounts._write_json(batch / MANIFEST, doc)
    return len(items)


def converted(batch):
    root = batch / "_converted"
    safe(root)
    rows, files = [], []
    for path in sorted(root.rglob("*")):
        if "_work" in path.relative_to(root).parts:
            continue
        safe(path)
        if not path.is_file() or path.suffix.lower() not in (
                MODELS | PICTURES | AUDIO | {".json", ".gltf", ".bin", ".map_ents", ".mtl", ".seanim"}):
            continue
        rel = path.relative_to(batch)
        rows.append(dict(path=rel.as_posix(), bytes=path.stat().st_size))
        files.append((path, rel))
    if not rows:
        raise ValueError("No converted output.")
    return rows, files


def collect(batch):
    manifest = batch / MANIFEST
    try:
        safe(manifest)
        doc, files = inventory(batch)
        wanted = json.loads(manifest.read_text(encoding="utf-8"))
        if (batch / "_converted").exists() or "converted" in wanted:
            doc["converted"], extra = converted(batch)
            files.extend(extra)
        if doc != wanted:
            raise ValueError("Bundle inventory changed. Export again.")
        return files + [(manifest, Path(MANIFEST))], []
    except (OSError, ValueError, TypeError) as exc:
        return [], [str(exc)]
