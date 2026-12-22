"""Hash and validate read-only animation-source manifests against their original source tree."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_source_manifest(manifest_path: str | Path, output_path: str | Path,
                          source_root: str | Path | None = None) -> dict:
    manifest_file = Path(manifest_path).expanduser().resolve(strict=True)
    manifest_bytes = manifest_file.read_bytes()
    source_manifest = json.loads(manifest_bytes.decode("utf-8"))
    if not isinstance(source_manifest, dict) or not isinstance(source_manifest.get("entries"), list):
        raise ValueError("Source manifest must be an object with an entries array")
    declared_root = source_root or source_manifest.get("bo3_root") or source_manifest.get("source_root")
    if not declared_root:
        raise ValueError("Source root must be supplied or declared in the manifest")
    root = Path(declared_root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Source root must be a directory")
    output = Path(output_path).expanduser().resolve()
    if output == manifest_file or output == root or root in output.parents:
        raise ValueError("Provenance report must be outside the source tree and separate from its manifest")

    rows = []
    top_folders: dict[str, int] = {}
    missing = invalid = 0
    total_bytes = 0
    for index, entry in enumerate(source_manifest["entries"]):
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str) or not entry["file"]:
            invalid += 1
            rows.append({"index": index, "status": "invalid_manifest_entry"})
            continue
        relative = Path(entry["file"].replace("/", os.sep).replace("\\", os.sep))
        path = (root / relative).resolve()
        row = {"index": index, "source_file": relative.as_posix(),
               "frames": entry.get("frames"), "fps": entry.get("fps"),
               "duration_s": entry.get("seconds"), "bone_count": entry.get("bones"),
               "notetrack_count": len(entry.get("notes", [])) if isinstance(entry.get("notes"), list) else None}
        if not path.is_relative_to(root):
            invalid += 1
            row.update({"status": "rejected_path_escape", "sha256": None, "size_bytes": None})
        elif not path.is_file():
            missing += 1
            row.update({"status": "source_missing", "sha256": None, "size_bytes": None})
        else:
            size = path.stat().st_size
            digest = _sha256(path)
            total_bytes += size
            row.update({"status": "hashed", "sha256": digest, "size_bytes": size})
            top = relative.parts[0] if len(relative.parts) > 1 else "(root)"
            top_folders[top] = top_folders.get(top, 0) + 1
        rows.append(row)

    output_report = {
        "schema": "blackwing.animation_source_provenance/1",
        "mode": "offline_source_path_and_sha256_audit",
        "source_manifest": str(manifest_file),
        "source_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "source_root": str(root),
        "summary": {
            "manifest_entries": len(source_manifest["entries"]),
            "source_files_hashed": sum(1 for row in rows if row.get("status") == "hashed"),
            "source_files_missing": missing,
            "invalid_or_rejected_entries": invalid,
            "hashed_source_bytes": total_bytes,
            "top_level_source_counts": dict(sorted(top_folders.items())),
            "entries_with_notetracks": sum(1 for row in rows if (row.get("notetrack_count") or 0) > 0),
            "declared_conversion_failures": source_manifest.get("counts", {}).get("failed"),
        },
        "conversion_or_retarget_verified": False,
        "runtime_playback_verified": False,
        "rows": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", delete=False,
                                         dir=str(output.parent), prefix=".%s." % output.name,
                                         suffix=".tmp") as stream:
            temp_path = Path(stream.name)
            json.dump(output_report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_path, output)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return {"kind": "animation_provenance", "source": str(root), "manifest": str(manifest_file),
            "report": str(output), **output_report["summary"], "mode": output_report["mode"],
            "native_bo7_verified": False}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Hash-check animation files against a source manifest")
    parser.add_argument("manifest", help="JSON manifest with entries[].file and source root")
    parser.add_argument("report", help="separate output JSON path outside the source root")
    parser.add_argument("--source-root", help="override source root declared in the manifest")
    args = parser.parse_args(argv)
    try:
        result = audit_source_manifest(args.manifest, args.report, args.source_root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if not result.get("source_files_missing") and not result.get("invalid_or_rejected_entries") else 1


if __name__ == "__main__":
    raise SystemExit(main())
