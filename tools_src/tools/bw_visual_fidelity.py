"""Compare matched captures without resizing, aligning or correcting either image.

A pair writes comparison.json and difference_heatmap.png. Use --folders for
matching relative paths, or --captures to validate recorded capture.json runs.
All results describe offline pixels only.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile

import numpy as np
from PIL import Image


MAX_BYTES = 96 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
MAX_SIDE = 16384
_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float64) / 255.0


class ComparisonCancelled(Exception):
    """Cancellation is distinct from a failed capture."""


def _box_mean(values: np.ndarray, window: int = 11) -> np.ndarray:
    """Valid windows. Float32 integrals lose low contrast even on a 1 MP image."""
    window = min(window, *values.shape)
    if window < 1:
        return values
    integral = np.zeros((values.shape[0] + 1, values.shape[1] + 1), dtype=np.float64)
    values.cumsum(0, dtype=np.float64, out=integral[1:, 1:])
    integral.cumsum(1, out=integral)
    sums = (integral[window:, window:] - integral[:-window, window:]
            - integral[window:, :-window] + integral[:-window, :-window])
    return sums / (window * window)


def _ssim(mx, my, vx, vy, cov):
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    return ((2 * mx * my + c1) * (2 * cov + c2)
            / ((mx * mx + my * my + c1) * (vx + vy + c2)))


def _mean_ssim(a: np.ndarray, b: np.ndarray) -> float:
    """Mean local luminance SSIM on valid windows (global on tiny images)."""
    if np.array_equal(a, b):
        return 1.0
    if min(a.shape) < 3:
        return _global_ssim(a, b)
    a, b = a.astype(np.float64, copy=False), b.astype(np.float64, copy=False)
    window = min(11, *a.shape)
    ux, uy = _box_mean(a, window), _box_mean(b, window)
    vx = np.maximum(0.0, _box_mean(a * a, window) - ux * ux)
    vy = np.maximum(0.0, _box_mean(b * b, window) - uy * uy)
    cov = _box_mean(a * b, window) - ux * uy
    return float(np.clip(_ssim(ux, uy, vx, vy, cov), -1, 1).mean())


def _global_ssim(a: np.ndarray, b: np.ndarray) -> float:
    x, y = a.astype(np.float64, copy=False), b.astype(np.float64, copy=False)
    mx, my = float(x.mean()), float(y.mean())
    cov = float(((x - mx) * (y - my)).mean())
    return float(_ssim(mx, my, x.var(), y.var(), cov))


def _read_image(path, expected_hash=None, require_png=False):
    """Hash and decode the same bytes, including when a capture is being replaced."""
    try:
        with path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_size > MAX_BYTES:
                raise ValueError(f"{path.name} exceeds the {MAX_BYTES >> 20} MiB file limit")
            data = stream.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ValueError(f"Cannot read {path.name}") from exc
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path.name} exceeds the file limit")
    digest = hashlib.sha256(data).hexdigest()
    if expected_hash and digest != expected_hash.lower():
        raise ValueError(f"Screenshot SHA-256 mismatch for {path.name}")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if max(im.size) > MAX_SIDE or im.width * im.height > MAX_PIXELS:
                raise ValueError(f"{path.name} exceeds the pixel or side limit")
            if require_png and im.format != "PNG":
                raise ValueError(f"{path.name} is not a PNG capture")
            if getattr(im, "is_animated", False) or getattr(im, "n_frames", 1) != 1:
                raise ValueError(f"{path.name} has multiple frames. Choose a single frame.")
            return np.asarray(im.convert("RGBA")), digest
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Cannot read {path.name} as an image") from exc


def _extend_box(old, mask, top):
    # Avoid the two full-size int64 arrays created by np.where on large changes.
    x = np.flatnonzero(mask.any(axis=0))
    if not len(x):
        return old
    y = np.flatnonzero(mask.any(axis=1))
    box = [int(x[0]), top + int(y[0]), int(x[-1]) + 1, top + int(y[-1]) + 1]
    if old:
        return [min(old[0], box[0]), min(old[1], box[1]),
                max(old[2], box[2]), max(old[3], box[3])]
    return box


def _measure(ref, got, cancelled):
    """Work in bands. An overlapping halo counts each 11x11 window exactly once."""
    h, w = ref.shape[:2]
    n = w * h
    window = min(11, w, h)
    heat = np.empty((h, w, 3), dtype=np.uint8)
    sums = np.zeros(4, dtype=np.int64)
    squares = np.zeros(4, dtype=np.int64)
    counts = [0, 0, 0]
    boxes = [None, None, None]
    moments = np.zeros(5, dtype=np.float64)
    local_sum = 0.0
    band = max(1, 262144 // w)
    for y in range(0, h, band):
        if cancelled and cancelled():
            raise ComparisonCancelled()
        end = min(h, y + band)
        # Use byte differences for strict >8 and >1 boundaries, even near white.
        delta = np.subtract(ref[y:end], got[y:end], dtype=np.int16)
        np.abs(delta, out=delta)
        sums += delta.sum(axis=(0, 1), dtype=np.int64)
        squares += np.square(delta, dtype=np.int32).sum(axis=(0, 1), dtype=np.int64)
        color = delta[..., :3].max(axis=2)
        alpha = delta[..., 3]
        rgb_changed, alpha_changed = color > 8, alpha > 1
        for i, mask in enumerate((rgb_changed, alpha_changed, rgb_changed | alpha_changed)):
            counts[i] += int(np.count_nonzero(mask))
            boxes[i] = _extend_box(boxes[i], mask, y)
        # A red/green swap can have unchanged luminance. Keep chroma and
        # cutouts visible: amber for RGB, violet for alpha, pink for both.
        c, a = np.minimum(color * 4, 255), np.minimum(alpha * 4, 255)
        heat[y:end, :, 0] = np.maximum(c, (a * 3 + 3) // 4)
        heat[y:end, :, 1] = c // 2
        heat[y:end, :, 2] = a

        stop = min(h, end + window - 1)
        x = ref[y:stop, :, :3] @ _LUMA
        z = got[y:stop, :, :3] @ _LUMA
        xs, zs = x[:end-y], z[:end-y]
        moments += (xs.sum(), zs.sum(), (xs * xs).sum(), (zs * zs).sum(), (xs * zs).sum())
        if window >= 3 and stop - y >= window:
            local_sum += _mean_ssim(x, z) * (stop - y - window + 1)
    mx, my, xx, yy, xy = moments / n
    global_score = float(np.clip(_ssim(mx, my, max(0, xx - mx*mx),
                                       max(0, yy - my*my), xy - mx*my), -1, 1))
    local_score = local_sum / (h - window + 1) if window >= 3 else global_score
    mse = float(squares.sum()) / (n * 4 * 255**2)
    metrics = {
        "rgb_mae_0_1": float(sums[:3].sum()) / (n * 3 * 255),
        "rgb_rmse_0_1": math.sqrt(float(squares[:3].sum()) / (n * 3 * 255**2)),
        "rgba_psnr_db": None if not mse else 10.0 * math.log10(1.0 / mse),
        "global_luminance_ssim": global_score if mse else 1.0,
        "local_luminance_ssim_11x11": local_score if mse else 1.0,
        "alpha_mae_0_1": float(sums[3]) / (n * 255),
        "alpha_changed_pixel_fraction_gt_1_255": counts[1] / n,
        "rgb_changed_pixel_fraction_gt_8_255": counts[0] / n,
        "visual_changed_pixel_fraction": counts[2] / n,
        "visual_changed_pixels": counts[2],
    }
    return metrics, boxes, heat


def _write(path, writer):
    """Never expose a half-written JSON file or bitmap."""
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            writer(stream)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path, result):
    data = json.dumps(result, indent=2, allow_nan=False).encode("utf-8")
    _write(path, lambda stream: stream.write(data))


def compare(reference: Path, candidate: Path, output: Path, *, expected_hashes=None,
            expected_size=None, require_png=False, cancelled=None) -> dict:
    """Compare an image pair. Existing callers can still use three positional paths."""
    reference, candidate, output = Path(reference), Path(candidate), Path(output)
    heat_path, report_path = output / "difference_heatmap.png", output / "comparison.json"
    for target in (heat_path, report_path):
        if target.is_symlink() or (target.exists() and any(
                target.samefile(src) for src in (reference, candidate))):
            raise ValueError("Choose another report folder to protect the input images")
    rh, ch = expected_hashes or (None, None)
    ref, ref_hash = _read_image(reference, rh, require_png)
    got, got_hash = _read_image(candidate, ch, require_png)
    h, w = ref.shape[:2]
    if ref.shape != got.shape:
        raise ValueError(f"image dimensions differ: reference={w}x{h}, "
                         f"candidate={got.shape[1]}x{got.shape[0]}. Align the camera and resolution first.")
    if expected_size is not None and tuple(expected_size) != (w, h):
        raise ValueError(f"Recorded resolution differs from the actual {w}x{h} PNGs")
    metrics, boxes, heat = _measure(ref, got, cancelled)
    result = {
        "format": "bw_visual_fidelity", "version": 1,
        "reference": reference.name, "candidate": candidate.name,
        "reference_sha256": ref_hash, "candidate_sha256": got_hash,
        "width": w, "height": h, "metrics": metrics,
        "exact_match": metrics["rgba_psnr_db"] is None,
        "changed_region_bbox_xyxy": boxes[0],
        "alpha_changed_region_bbox_xyxy": boxes[1],
        "visual_changed_region_bbox_xyxy": boxes[2],
        "limitations": [
            "Requires matched camera, framing, exposure, resolution, and post-processing.",
            "Pixel metrics flag changes without identifying their cause or proving equivalence.",
            "SSIM uses luminance only. Review alpha and color error alongside it.",
            "Offline image comparison is not live BO7 evidence.",
        ],
        "heatmap": heat_path.name,
    }
    output.mkdir(parents=True, exist_ok=True)
    _write(heat_path, lambda stream: Image.fromarray(heat).convert("RGBA").save(stream, format="PNG"))
    with heat_path.open("rb") as stream:
        result["heatmap_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    write_json(report_path, result)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("reference", type=Path)
    ap.add_argument("candidate", nargs="?", type=Path)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--folders", action="store_true", help="Compare two folder trees by relative filename")
    mode.add_argument("--captures", action="store_true", help="Validate capture.json records under one root")
    ap.add_argument("--max-change-pct", type=float, help="Batch review limit, 0 to 100 percent")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    if args.captures == bool(args.candidate):
        ap.error("Choose one capture root for --captures, otherwise provide both input paths")
    try:
        if args.folders or args.captures:
            from bw_visual_batch import compare_set
            report = compare_set(args.reference, args.candidate, args.out,
                                 max_change_pct=args.max_change_pct)
            print(json.dumps(report["counts"], indent=2))
            return 0 if report["complete"] and not report["counts"]["over_limit"] else 1
        if args.max_change_pct is not None:
            ap.error("--max-change-pct is for --folders or --captures")
        result = compare(args.reference, args.candidate, args.out)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    print(json.dumps(result["metrics"], indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
