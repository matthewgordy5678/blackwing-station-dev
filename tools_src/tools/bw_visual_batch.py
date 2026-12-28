"""Bounded offline visual review for folders of images or recorded capture pairs."""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
from typing import Callable

from bw_visual_fidelity import ComparisonCancelled, compare, write_json


IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
MAX_VIEWS = 500
MAX_ENTRIES = 20000
MAX_RECORD_BYTES = 64 * 1024
SCHEMA = "blackwing.visual_capture/2"
TEXT_FIELDS = (
    "renderer", "window_mode", "graphics_preset", "upscaler", "anti_aliasing",
    "post_processing", "color_profile", "stance", "route_marker", "lod_distance_or_state",
    "lighting_state", "exposure", "fog_state", "effect_seed_or_state",
)
HASH_FIELDS = ("screenshot_sha256", "build_sha256", "asset_sha256", "profile_sha256")


def _linked(path):
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _inventory(root, recorded, cancelled):
    """Fail on unreadable trees, escaped links and ambiguous case-only duplicates."""
    items = {}
    todo = [root]
    scanned = 0
    while todo:
        folder = todo.pop()
        if cancelled and cancelled():
            raise ComparisonCancelled()
        with os.scandir(folder) as entries:
            for entry in entries:
                scanned += 1
                if scanned > MAX_ENTRIES:
                    raise ValueError(f"Select a smaller folder (limit {MAX_ENTRIES:,} entries)")
                p = Path(entry.path)
                rel = p.relative_to(root)
                if _linked(p):
                    raise ValueError(f"Select a folder without shortcuts or linked paths ({rel.name})")
                if entry.is_dir(follow_symlinks=False):
                    if len(rel.parts) > 32:
                        raise ValueError("Select a folder with at most 32 levels")
                    todo.append(p)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                if recorded:
                    if p.name.casefold() != "capture.json":
                        continue
                    rel = rel.parent
                elif p.suffix.lower() not in IMAGE_TYPES:
                    continue
                key = rel.as_posix().casefold()
                if key in items:
                    raise ValueError(f"Ambiguous names differing only by case ({rel.name})")
                items[key] = p
                if len(items) > MAX_VIEWS:
                    raise ValueError(f"Choose at most {MAX_VIEWS} views per set")
    return items


def _object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError("Duplicate field in capture.json")
        obj[name] = value
    return obj


def _text(obj, field, label):
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError(f"Record {label}.{field}")
    return value


def _finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def _settings(side, label):
    values = side.get("capture")
    if not isinstance(values, dict):
        raise ValueError(f"Record the capture settings for {label} separately")
    for key in TEXT_FIELDS:
        _text(values, key, label)
    size = values.get("resolution")
    if not (isinstance(size, list) and len(size) == 2 and all(type(v) is int and v > 0 for v in size)):
        raise ValueError(f"Record {label}.resolution as [width, height]")
    for key in ("camera_position", "camera_rotation_degrees"):
        vec = values.get(key)
        if not (isinstance(vec, list) and len(vec) == 3 and all(_finite(v) for v in vec)):
            raise ValueError(f"Record three numbers for {label}.{key}")
    fov = values.get("vertical_fov_degrees")
    if not _finite(fov) or not 0 < fov < 180:
        raise ValueError(f"Check {label}.vertical_fov_degrees")
    return values


def _capture_side(record, label, root):
    side = record.get(label)
    if not isinstance(side, dict):
        raise ValueError(f"Record the {label} capture")
    stamp = _text(side, "capture_timestamp_utc", label)
    try:
        taken = datetime.fromisoformat(stamp)
    except ValueError:
        taken = None
    if not taken or "T" not in stamp or taken.utcoffset() != timedelta(0):
        raise ValueError(f"Record {label}.capture_timestamp_utc in UTC")
    identifiers = {}
    for key in HASH_FIELDS:
        digest = _text(side, key, label).lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"Invalid {label}.{key}")
        identifiers[key] = digest
    name = _text(side, "screenshot", label)
    if (any(c in name for c in "/\\:\0") or PureWindowsPath(name).is_reserved()
            or Path(name).suffix.lower() != ".png"):
        raise ValueError(f"Choose a local PNG filename for {label}.screenshot")
    path = root / name
    if _linked(path) or path.resolve().parent != root or not path.is_file():
        raise ValueError(f"Missing or linked {label} PNG beside capture.json")
    return path, _settings(side, label), identifiers


def _capture(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_RECORD_BYTES + 1)
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError("capture.json exceeds 64 KiB")
    try:
        record = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid capture.json") from exc
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        raise ValueError("Use the v2 template with separate capture settings, or use Images for pixels only")
    for key in ("run_id", "asset_or_map"):
        _text(record, key, "capture.json")
    ref, a, source = _capture_side(record, "source", path.parent)
    got, b, candidate = _capture_side(record, "candidate", path.parent)
    if ref.samefile(got):
        raise ValueError("The two screenshots must be separate files")
    mismatch = sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])
    if mismatch:
        raise ValueError("Recorded settings differ: " + ", ".join(mismatch)[:240])
    evidence = {
        "record_sha256": hashlib.sha256(raw).hexdigest(),
        "declared_source": source, "declared_candidate": candidate,
        "different_identifiers": [k for k in HASH_FIELDS[1:] if source[k] != candidate[k]],
    }
    options = dict(require_png=True, expected_size=a["resolution"],
                   expected_hashes=(source["screenshot_sha256"], candidate["screenshot_sha256"]))
    return ref, got, options, evidence


def _inputs(reference, candidate, output, cancelled):
    root = Path(reference).resolve(strict=True)
    other = Path(candidate).resolve(strict=True) if candidate is not None else None
    if not root.is_dir() or (other and not other.is_dir()):
        raise ValueError("Choose folders for the capture set")
    if other and (root.is_relative_to(other) or other.is_relative_to(root)):
        raise ValueError("Choose separate folders that do not contain each other")
    output = Path(output).resolve()
    if output.is_relative_to(root) or (other and output.is_relative_to(other)):
        raise ValueError("Choose a report folder outside both input folders")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("Choose a new or empty report folder. Existing reports are kept.")
    left = _inventory(root, other is None, cancelled)
    right = _inventory(other, False, cancelled) if other else {}
    keys = sorted(left.keys() | right.keys())
    if not keys:
        raise ValueError("No images found" if other else "No capture.json records found")
    if len(keys) > MAX_VIEWS:
        raise ValueError(f"Choose at most {MAX_VIEWS} views per set")
    for key in keys:
        if not other:
            view = left[key].parent.relative_to(root).as_posix()
            yield (view if view != "." else "capture.json", left[key], None)
        else:
            view = left[key].relative_to(root) if key in left else right[key].relative_to(other)
            yield (view.as_posix(), left.get(key), right.get(key))


def validate_limit(value):
    if value is not None and (not _finite(value) or not 0 <= value <= 100):
        raise ValueError("Enter a maximum change from 0 to 100 percent, or leave it blank")
    return value


def pair_row(view, result, directory="", limit=None):
    prefix = directory + "/" if directory else ""
    changed = result["metrics"].get("visual_changed_pixel_fraction")
    return {
        "view": view, "status": "exact" if result["exact_match"] else "changed",
        "metrics": result["metrics"], "width": result["width"], "height": result["height"],
        "bounds": result.get("visual_changed_region_bbox_xyxy"),
        "reference_sha256": result.get("reference_sha256"),
        "candidate_sha256": result.get("candidate_sha256"),
        "heatmap_sha256": result.get("heatmap_sha256"),
        "over_limit": None if limit is None else changed > limit / 100,
        "heatmap": prefix + "difference_heatmap.png", "report": prefix + "comparison.json",
    }


def review_order(item):
    metrics = item.get("metrics", {})
    return (item["status"] in ("exact", "changed"), not item.get("over_limit"),
            -metrics.get("visual_changed_pixel_fraction", 0),
            metrics.get("local_luminance_ssim_11x11", 0), item["view"].casefold())


def summarize(rows):
    counts = {key: sum(r["status"] == key for r in rows)
              for key in ("exact", "changed", "missing", "extra", "invalid", "unreviewed")}
    counts.update(total=len(rows), compared=counts["exact"] + counts["changed"],
                  over_limit=sum(r.get("over_limit") is True for r in rows))
    return counts


def compare_set(reference: Path, candidate: Path | None, output: Path, *,
                max_change_pct=None, progress: Callable | None = None,
                cancelled: Callable | None = None, on_pair: Callable | None = None) -> dict:
    """Compare a folder pair, or validate recorded runs if candidate is None.

    No source paths leave this process. on_pair lets the live UI preview the
    two original files locally without trusting paths from reopened reports.
    """
    from bw_visual_review import write_review
    limit = validate_limit(max_change_pct)
    output = Path(output).resolve()
    jobs = list(_inputs(reference, candidate, output, cancelled))
    output.mkdir(parents=True, exist_ok=True)
    (output / "views").mkdir()  # also reserves this run against a concurrent writer
    rows = []
    stopped = False
    for i, (view, ref, got) in enumerate(jobs, 1):
        if cancelled and cancelled():
            stopped = True
        if stopped:
            rows.append(dict(view=view, status="unreviewed", issue="Comparison cancelled"))
            continue
        if progress:
            progress(i, len(jobs), view)
        if candidate is not None and (ref is None or got is None):
            rows.append(dict(view=view, status="missing" if ref else "extra",
                             issue="Missing converted image" if ref else "No matching reference"))
            continue
        directory = f"views/{i:04d}"
        try:
            options, evidence = {}, None
            if candidate is None:
                try:
                    ref, got, options, evidence = _capture(ref)
                except OSError as exc:
                    raise ValueError("Cannot read the capture record or one of its PNGs") from exc
            result = compare(ref, got, output / directory, cancelled=cancelled, **options)
        except ComparisonCancelled:
            rows.append(dict(view=view, status="unreviewed", issue="Comparison cancelled"))
            stopped = True
            continue
        except (ValueError, OverflowError, RecursionError) as exc:
            rows.append(dict(view=view, status="invalid", issue=str(exc)[:300]))
            continue
        row = pair_row(view, result, directory, limit)
        if evidence:
            row["capture"] = evidence
        rows.append(row)
        if on_pair:
            on_pair(directory, ref, got)
    rows.sort(key=review_order)
    counts = summarize(rows)
    report = {
        "format": "bw_visual_batch", "version": 1,
        "mode": "captures" if candidate is None else "folders",
        "complete": counts["compared"] == len(rows), "cancelled": stopped,
        "max_change_pct": limit, "counts": counts, "items": rows,
        "evidence": ("PNG hashes, image sizes and declared capture settings checked. "
                     "Build, asset and profile IDs are declarations." if candidate is None
                     else "Pixel comparison only. Camera and capture settings were not checked."),
        "native_bo7_verified": False,
    }
    write_review(output, report)
    write_json(output / "batch.json", report)
    return report
