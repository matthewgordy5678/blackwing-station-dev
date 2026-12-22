"""Compare two rendered asset/map images and write repeatable fidelity metrics.

This is a pixel-space QA aid, not a substitute for controlled in-engine review.
Images must share dimensions and framing; the tool never silently resizes either.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image


def _box_mean(values: np.ndarray, window: int = 11) -> np.ndarray:
    """Fast valid-window mean using an integral image."""
    h, w = values.shape
    window = min(window, h, w)
    if window < 1:
        return values
    integral = np.pad(values, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    sums = (integral[window:, window:] - integral[:-window, window:]
            - integral[window:, :-window] + integral[:-window, :-window])
    return sums / float(window * window)


def _mean_ssim(a: np.ndarray, b: np.ndarray) -> float:
    """Mean local luminance SSIM on 11x11 valid windows (global on tiny images)."""
    if np.array_equal(a, b):
        return 1.0
    if min(a.shape) < 3:
        return _global_ssim(a, b)
    window = min(11, *a.shape)
    ux, uy = _box_mean(a, window), _box_mean(b, window)
    vx = np.maximum(0.0, _box_mean(a * a, window) - ux * ux)
    vy = np.maximum(0.0, _box_mean(b * b, window) - uy * uy)
    cov = _box_mean(a * b, window) - ux * uy
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    score = ((2 * ux * uy + c1) * (2 * cov + c2)) / ((ux * ux + uy * uy + c1) * (vx + vy + c2))
    return float(score.mean())


def _global_ssim(a: np.ndarray, b: np.ndarray) -> float:
    x, y = a.ravel(), b.ravel()
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    mx, my = float(x.mean()), float(y.mean())
    vx, vy = float(x.var()), float(y.var())
    cov = float(((x - mx) * (y - my)).mean())
    return float(((2 * mx * my + c1) * (2 * cov + c2)) / ((mx * mx + my * my + c1) * (vx + vy + c2)))


def compare(reference: Path, candidate: Path, output: Path) -> dict:
    with Image.open(reference) as im:
        ref = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
    with Image.open(candidate) as im:
        got = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
    if ref.shape != got.shape:
        raise ValueError(f"image dimensions differ: reference={ref.shape[1]}x{ref.shape[0]}, candidate={got.shape[1]}x{got.shape[0]}; align camera and resolution first")

    # Compare composited RGB and alpha independently so transparent cutout loss
    # cannot hide behind visually similar RGB values in transparent pixels.
    rgb_ref, rgb_got = ref[..., :3], got[..., :3]
    rgb_delta = np.abs(rgb_ref - rgb_got)
    alpha_delta = np.abs(ref[..., 3] - got[..., 3])
    rgb_mse = float(np.mean((rgb_ref - rgb_got) ** 2))
    alpha_mse = float(np.mean((ref[..., 3] - got[..., 3]) ** 2))
    mse = float(np.mean((ref - got) ** 2))
    psnr = None if mse == 0 else 10.0 * math.log10(1.0 / mse)

    # Luminance SSIM captures perceptual structure at global and local scales.
    lum_ref = rgb_ref @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    lum_got = rgb_got @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    global_ssim = _global_ssim(lum_ref, lum_got)
    local_ssim = _mean_ssim(lum_ref, lum_got)
    changed = np.max(rgb_delta, axis=-1) > (8 / 255)
    ys, xs = np.where(changed)
    bbox = ([int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
            if len(xs) else None)
    alpha_changed = alpha_delta > (1 / 255)
    alpha_ys, alpha_xs = np.where(alpha_changed)
    alpha_bbox = ([int(alpha_xs.min()), int(alpha_ys.min()),
                   int(alpha_xs.max()) + 1, int(alpha_ys.max()) + 1]
                  if len(alpha_xs) else None)
    visual_changed = changed | alpha_changed
    visual_ys, visual_xs = np.where(visual_changed)
    visual_bbox = ([int(visual_xs.min()), int(visual_ys.min()),
                    int(visual_xs.max()) + 1, int(visual_ys.max()) + 1]
                   if len(visual_xs) else None)

    # Heatmap combines luminance and alpha differences so cutout loss is visible
    # even when RGB values under the transparent pixels are unchanged.
    delta_luma = np.abs(lum_ref - lum_got)
    intensity = np.clip(np.maximum(delta_luma, alpha_delta) * 4.0, 0, 1)
    heat = np.stack((intensity, intensity * 0.18, np.zeros_like(intensity), np.ones_like(intensity)), axis=-1)
    output.mkdir(parents=True, exist_ok=True)
    heat_path = output / "difference_heatmap.png"
    Image.fromarray(np.uint8(heat * 255), "RGBA").save(heat_path)

    result = {
        "format": "bw_visual_fidelity", "version": 1,
        "reference": reference.name, "candidate": candidate.name,
        "width": int(ref.shape[1]), "height": int(ref.shape[0]),
        "metrics": {
            "rgb_mae_0_1": float(rgb_delta.mean()),
            "rgb_rmse_0_1": math.sqrt(rgb_mse),
            "rgba_psnr_db": psnr,
            "global_luminance_ssim": global_ssim,
            "local_luminance_ssim_11x11": local_ssim,
            "alpha_mae_0_1": float(alpha_delta.mean()),
            "alpha_changed_pixel_fraction_gt_1_255": float(np.mean(alpha_delta > (1 / 255))),
            "rgb_changed_pixel_fraction_gt_8_255": float(np.mean(changed)),
        },
        "exact_match": mse == 0,
        "changed_region_bbox_xyxy": bbox,
        "alpha_changed_region_bbox_xyxy": alpha_bbox,
        "visual_changed_region_bbox_xyxy": visual_bbox,
        "limitations": [
            "Requires matched camera, framing, exposure, resolution, and post-processing.",
            "Pixel metrics flag changes; they do not identify their cause or certify perceptual equivalence.",
            "SSIM is a luminance-only metric; compare alongside alpha and color-error metrics.",
            "Offline image comparison is not live BO7 evidence.",
        ],
        "heatmap": heat_path.name,
    }
    (output / "comparison.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("reference", type=Path)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    try:
        result = compare(args.reference, args.candidate, args.out)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    print(json.dumps(result["metrics"], indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
