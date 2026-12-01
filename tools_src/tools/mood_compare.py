"""Blackwing BO7 - MOOD A/B screenshot check (12-01).

Two screenshots of the same spot, one with the map's MOOD on and one with it off (dvar bw_mood_off 1 or
bw_mood_<key> 0, see tools\\map_mood.py), e.g. from the Auto Tester's shot folder. Computes simple image stats
(mean colour, brightness, warm/cool shift = mean R - mean B, contrast = luma std-dev, saturation), writes a
side-by-side PNG (on | off | difference x4, stats under each) and a verdict 'changed' / 'no visible change'.

The HUD edges are cropped away before the stats (--crop, default 8 % per side). The verdict uses the whole-image
stats, so a small camera move between the two shots does not count as a change by itself; the per-pixel difference
is reported as information only.

CLI:   py -3.12 -I tools\\mood_compare.py <mood_on.png> <mood_off.png> [-o out.png] [--crop 0.08] [--json]
Code:  import mood_compare; r = mood_compare.compare(a, b, out)   -> dict (verdict, stats_a, stats_b, delta, reasons)
Exit code: 0 changed, 1 no visible change, 2 error.
"""
import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# thresholds on a 0-255 scale (whole-image means: a mood that does anything visible moves at least one of these)
TH_BRIGHT = 3.0     # mean luma
TH_WARM = 3.0       # (R - B) shift
TH_CONTRAST = 2.5   # luma std-dev
TH_SAT = 3.0        # mean saturation
TH_CHAN = 4.0       # any single channel mean


def _load(path, crop):
    im = Image.open(path).convert("RGB")
    if crop > 0:
        w, h = im.size
        dx, dy = int(w * crop), int(h * crop)
        im = im.crop((dx, dy, w - dx, h - dy))
    return im


def stats(im):
    a = np.asarray(im, dtype=np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    mx, mn = a.max(axis=2), a.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1) * 255.0, 0)
    return {
        "mean_rgb": [round(float(r.mean()), 2), round(float(g.mean()), 2), round(float(b.mean()), 2)],
        "brightness": round(float(luma.mean()), 2),
        "warm": round(float(r.mean() - b.mean()), 2),
        "contrast": round(float(luma.std()), 2),
        "saturation": round(float(sat.mean()), 2),
        "size": list(im.size),
    }


def _delta(sa, sb):
    d = {k: round(sa[k] - sb[k], 2) for k in ("brightness", "warm", "contrast", "saturation")}
    d["mean_rgb"] = [round(x - y, 2) for x, y in zip(sa["mean_rgb"], sb["mean_rgb"])]
    return d


def _text_panel(lines, w):
    font = ImageFont.load_default()
    h = 16 * len(lines) + 10
    p = Image.new("RGB", (w, h), (20, 20, 24))
    dr = ImageDraw.Draw(p)
    for i, t in enumerate(lines):
        dr.text((8, 5 + 16 * i), t, fill=(235, 235, 235), font=font)
    return p


def _lines(title, s):
    return [title,
            "mean RGB %.1f %.1f %.1f" % tuple(s["mean_rgb"]),
            "brightness %.1f  contrast %.1f" % (s["brightness"], s["contrast"]),
            "warm (R-B) %+.1f  saturation %.1f" % (s["warm"], s["saturation"])]


def compare(a, b, out=None, crop=0.08):
    """a = mood ON shot, b = mood OFF shot, out = side-by-side PNG path (None = next to a, *_mood_ab.png)."""
    ia, ib = _load(a, crop), _load(b, crop)
    sa, sb = stats(ia), stats(ib)
    d = _delta(sa, sb)
    reasons = []
    if abs(d["brightness"]) >= TH_BRIGHT:
        reasons.append("brightness %+.1f" % d["brightness"])
    if abs(d["warm"]) >= TH_WARM:
        reasons.append("%s shift %+.1f" % ("warmer" if d["warm"] > 0 else "cooler", d["warm"]))
    if abs(d["contrast"]) >= TH_CONTRAST:
        reasons.append("contrast %+.1f" % d["contrast"])
    if abs(d["saturation"]) >= TH_SAT:
        reasons.append("saturation %+.1f" % d["saturation"])
    for n, x in zip("RGB", d["mean_rgb"]):
        if abs(x) >= TH_CHAN and not reasons:
            reasons.append("%s channel %+.1f" % (n, x))
    # per-pixel difference (info only: camera moves also change it)
    w = min(ia.size[0], ib.size[0], 960)
    hh = int(round(w * ia.size[1] / ia.size[0]))
    pa, pb = ia.resize((w, hh), Image.BILINEAR), ib.resize((w, hh), Image.BILINEAR)
    diff = np.abs(np.asarray(pa, np.int16) - np.asarray(pb, np.int16))
    d["pixel_mean_abs"] = round(float(diff.mean()), 2)
    verdict = "changed" if reasons else "no visible change"
    dimg = Image.fromarray(np.clip(diff * 4, 0, 255).astype(np.uint8))
    # side-by-side
    out = out or os.path.splitext(a)[0] + "_mood_ab.png"
    cols = [(pa, _lines("MOOD ON  " + os.path.basename(a), sa)),
            (pb, _lines("MOOD OFF  " + os.path.basename(b), sb)),
            (dimg, ["difference x4 (info)", "pixel mean abs %.1f" % d["pixel_mean_abs"],
                    "VERDICT: " + verdict.upper(), "; ".join(reasons)[:60] or "all deltas under thresholds"])]
    panels = []
    for im, ls in cols:
        tp = _text_panel(ls, w)
        c = Image.new("RGB", (w, hh + tp.size[1]), (20, 20, 24))
        c.paste(im, (0, 0))
        c.paste(tp, (0, hh))
        panels.append(c)
    sheet = Image.new("RGB", (w * 3 + 8, panels[0].size[1]), (60, 60, 66))
    for i, pnl in enumerate(panels):
        sheet.paste(pnl, (i * (w + 4), 0))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    sheet.save(out)
    return {"verdict": verdict, "reasons": reasons, "stats_a": sa, "stats_b": sb, "delta": d, "out": os.path.abspath(out),
            "a": os.path.abspath(a), "b": os.path.abspath(b), "crop": crop}


def main(argv=None):
    ap = argparse.ArgumentParser(description="MOOD A/B screenshot check (mood on vs mood off)")
    ap.add_argument("on", help="screenshot with the mood ON")
    ap.add_argument("off", help="screenshot with the mood OFF (bw_mood_off 1)")
    ap.add_argument("-o", "--out", help="side-by-side PNG (default <on>_mood_ab.png)")
    ap.add_argument("--crop", type=float, default=0.08, help="crop this fraction per side first (HUD), default 0.08")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    a = ap.parse_args(argv)
    try:
        r = compare(a.on, a.off, a.out, a.crop)
    except (OSError, ValueError) as e:
        print("ERROR: %s" % e)
        return 2
    if a.json:
        print(json.dumps(r, indent=2))
    else:
        d = r["delta"]
        print("ON  %s" % r["stats_a"])
        print("OFF %s" % r["stats_b"])
        print("delta: brightness %+.1f, warm %+.1f, contrast %+.1f, saturation %+.1f, RGB %s, pixel diff %.1f" % (
            d["brightness"], d["warm"], d["contrast"], d["saturation"], d["mean_rgb"], d["pixel_mean_abs"]))
        print("VERDICT: %s%s" % (r["verdict"], (" (" + "; ".join(r["reasons"]) + ")") if r["reasons"] else ""))
        print("side-by-side: %s" % r["out"])
    return 0 if r["verdict"] == "changed" else 1


if __name__ == "__main__":
    sys.exit(main())
