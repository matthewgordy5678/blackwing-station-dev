"""Portable batch summary and read-only loading for the Visual Fidelity desktop tool."""
from __future__ import annotations

from html import escape
import json
import math
from pathlib import Path
import re

from bw_visual_batch import MAX_VIEWS, _linked, pair_row, summarize, validate_limit
from bw_visual_fidelity import MAX_PIXELS, MAX_SIDE, _write


STATUSES = ("exact", "changed", "missing", "extra", "invalid", "unreviewed")
_BATCH_HEAT = re.compile(r"views/[0-9]{4}/difference_heatmap\.png")


def _number(value, low, high):
    return type(value) in (float, int) and low <= value <= high and math.isfinite(value)


def _check_measured(row, legacy=False):
    w, h = row.get("width"), row.get("height")
    if not all(type(v) is int and 0 < v <= MAX_SIDE for v in (w, h)) or w * h > MAX_PIXELS:
        raise ValueError("Invalid image dimensions in the report")
    m = row.get("metrics")
    if not isinstance(m, dict):
        raise ValueError("Missing image metrics")
    for key in ("rgb_changed_pixel_fraction_gt_8_255", "alpha_changed_pixel_fraction_gt_1_255",
                "visual_changed_pixel_fraction", "rgb_mae_0_1", "alpha_mae_0_1"):
        if legacy and key == "visual_changed_pixel_fraction" and key not in m:
            continue
        if not _number(m.get(key), 0, 1):
            raise ValueError("Invalid pixel metric in the report")
    if not _number(m.get("local_luminance_ssim_11x11"), -1, 1):
        raise ValueError("Invalid local similarity metric")
    for key in ("reference_sha256", "candidate_sha256", "heatmap_sha256"):
        value = row.get(key)
        if value is not None and (not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value)):
            raise ValueError("Invalid file hash in the report")
    box = row.get("bounds")
    if box is not None and not (isinstance(box, list) and len(box) == 4
                                and all(type(x) is int for x in box)
                                and 0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h):
        raise ValueError("Invalid changed region in the report")


def single_report(result):
    """Wrap an existing comparison.json without inventing a combined v1 fraction."""
    if not isinstance(result.get("reference"), str) or not isinstance(result.get("candidate"), str):
        raise ValueError("Missing image names")
    if type(result.get("exact_match")) is not bool or result.get("heatmap") != "difference_heatmap.png":
        raise ValueError("Invalid single-image report")
    _check_measured(dict(result, bounds=result.get("visual_changed_region_bbox_xyxy")), legacy=True)
    row = pair_row(result["reference"], result)
    row["candidate"] = result["candidate"]
    row["limitations"] = result.get("limitations", [])
    return {"items": [row], "counts": summarize([row]), "mode": "images",
            "max_change_pct": None, "complete": True, "cancelled": False,
            "evidence": "Pixel comparison only. Check the camera and exposure manually."}


def load_review(path):
    """Treat old and shared JSON as data. Never open input paths supplied by a report."""
    with Path(path).open("rb") as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("Report exceeds 8 MiB")
    try:
        result = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid report JSON") from exc
    if not isinstance(result, dict) or result.get("version") != 1:
        raise ValueError("Choose a Visual Fidelity comparison.json or batch.json")
    if result.get("format") == "bw_visual_fidelity":
        return single_report(result)
    if result.get("format") != "bw_visual_batch" or result.get("mode") not in ("folders", "captures"):
        raise ValueError("Unrecognized Visual Fidelity report")
    rows = result.get("items")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_VIEWS:
        raise ValueError("Invalid number of views in the report")
    limit = validate_limit(result.get("max_change_pct"))
    for row in rows:
        if not isinstance(row, dict) or row.get("status") not in STATUSES:
            raise ValueError("Invalid report row")
        if not isinstance(row.get("view"), str) or not isinstance(row.get("issue", ""), str):
            raise ValueError("Invalid view description")
        if row["status"] in ("changed", "exact"):
            _check_measured(row)
            heat = row.get("heatmap")
            if not isinstance(heat, str) or not _BATCH_HEAT.fullmatch(heat):
                raise ValueError("Invalid heatmap location")
            if row.get("report") != heat.replace("difference_heatmap.png", "comparison.json"):
                raise ValueError("Invalid comparison location")
            expected = None if limit is None else row["metrics"]["visual_changed_pixel_fraction"] > limit / 100
            if row.get("over_limit") is not expected:
                raise ValueError("The change limit and the recorded result disagree")
        elif any(k in row for k in ("heatmap", "report", "metrics", "over_limit")):
            raise ValueError("Unexpected comparison for an unmeasured view")
    counts = summarize(rows)
    if (result.get("counts") != counts or result.get("complete") is not (counts["compared"] == len(rows))
            or result.get("cancelled") is not (counts["unreviewed"] > 0)):
        raise ValueError("The report totals do not match its views")
    return result


def heat_path(root, row):
    rel = row.get("heatmap")
    if not isinstance(rel, str) or (rel != "difference_heatmap.png" and not _BATCH_HEAT.fullmatch(rel)):
        raise ValueError("Invalid heatmap location")
    root = Path(root).resolve()
    p = root
    for part in rel.split("/"):
        p = p / part
        if _linked(p):
            raise ValueError("Linked heatmap paths cannot be opened")
    if not p.resolve().is_relative_to(root):
        raise ValueError("The heatmap must be inside the report folder")
    return p


def percent(fraction):
    if fraction is None:
        return "—"
    if 0 < fraction < 0.0001:
        return "<0.01%"
    if 0.9999 < fraction < 1:
        return ">99.99%"
    return f"{fraction:.2%}"


def label(row):
    if row.get("over_limit"):
        return "Over limit"
    return {"invalid": "Check input", "extra": "Extra", "missing": "Missing",
            "unreviewed": "Unreviewed", "exact": "Identical", "changed": "Changed"}[row["status"]]


def explain(row):
    if "issue" in row:
        return row["issue"]
    m = row["metrics"]
    rgb = percent(m["rgb_changed_pixel_fraction_gt_8_255"])
    alpha = percent(m["alpha_changed_pixel_fraction_gt_1_255"])
    text = (f'{row["width"]} × {row["height"]}    RGB {rgb}    Alpha {alpha}    '
            f'Local SSIM {m["local_luminance_ssim_11x11"]:.5f}')
    if row.get("bounds"):
        x, y, x2, y2 = row["bounds"]
        text += f"    Region {x}, {y} to {x2}, {y2} (end excluded)"
    elif row["status"] == "changed":
        text += "    Differences below the pixel cutoffs"
    return text


# No network, scripts, fonts, original screenshots, absolute paths or external dependencies.
_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#0c121a;color:#e6edf5;font:15px/1.45 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:32px 4% 64px}h1{margin:10px 0 0;font-size:clamp(26px,5vw,38px)}
p{color:#b1c1d2;margin:9px 0 18px}.eyebrow,small{color:#89c9ed;font-weight:650;letter-spacing:.07em}
.totals{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:10px;margin:24px 0}
.totals div,details{background:#141f2d;border:1px solid #293a4d;border-radius:10px}
.totals div{padding:14px;color:#b9c9db}.totals b{display:block;font-size:26px;color:#f3f7fc}
summary{padding:14px;cursor:pointer;overflow-wrap:anywhere}details{margin:8px 0}
summary::marker{color:#78c5f5}summary b{margin-inline:9px;color:#8ee0c3}strong{color:#ffbb80}
summary span{float:right;font-variant-numeric:tabular-nums}.body{padding:0 16px 16px;overflow-wrap:anywhere}
img{display:block;max-width:100%;max-height:65vh;margin:auto;border:1px solid #304761;border-radius:5px}
a{color:#93d8ff}footer{margin-top:24px;color:#a7b8cc}label{cursor:pointer;margin:4px 15px 10px 3px}
input{accent-color:#7bcffa}#hide:checked~details.exact{display:none}
@media(max-width:550px){summary span{display:block;float:none;margin-left:19px}.totals{grid-template-columns:1fr 1fr}}
"""


def write_review(output, report):
    counts = report["counts"]
    state = "Cancelled" if report["cancelled"] else ("All views compared" if report["complete"] else "Incomplete")
    total = counts["total"]
    limit = report["max_change_pct"]
    rule = ("No change limit set." if limit is None else
            f"Review limit: {limit:g}% changed pixels per view. {counts['over_limit']} over this limit.")
    parts = [
        '<!doctype html><html lang="en"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src \'self\' file:; '
        'style-src \'unsafe-inline\'; base-uri \'none\'">',
        f'<title>Blackwing · Visual Fidelity</title><style>{_STYLE}</style><main>',
        '<div class="eyebrow">BLACKWING &nbsp; / &nbsp; VISUAL FIDELITY &nbsp; / &nbsp; OFFLINE</div>',
        f'<h1>{state} · {counts["compared"]} of {total}</h1>',
        f'<p>{escape(report["evidence"])} {rule}</p><div class="totals">',
    ]
    for key in ("changed", "exact", "missing", "extra", "invalid", "unreviewed"):
        parts.append(f'<div><b>{counts[key]}</b>{key.title()}</div>')
    parts.append('</div><p>Expand a view to inspect it. Amber shows RGB differences. Violet shows alpha. '
                 'The count includes each pixel once if any RGB channel differs by more than 8 or alpha '
                 'by more than 1, on a scale of 0 to 255.</p>'
                 '<input id="hide" type="checkbox"><label for="hide">Hide identical views</label>')
    for row in report["items"]:
        status = escape(label(row))
        if row.get("over_limit") or "issue" in row:
            status = f"<strong>{status}</strong>"
        change = percent(row.get("metrics", {}).get("visual_changed_pixel_fraction"))
        parts.append(f'<details class="{row["status"]}"><summary><span>{escape(change)}</span>'
                     f'<b>{status}</b>{escape(row["view"])}</summary><div class="body">'
                     f'<p>{escape(explain(row))}</p>')
        if "heatmap" in row:
            parts.append(f'<img loading="lazy" src="{escape(row["heatmap"])}" alt="Difference heatmap">'
                         f'<a href="{escape(row["report"])}">View metrics and image hashes</a>')
        parts.append('</div></details>')
    parts.append('<footer>Offline image review only. No live BO7 behavior is verified. '
                 'Keep this page beside the views folder and <a href="batch.json">batch.json</a>.'
                 '</footer></main></html>')
    data = "\n".join(parts).encode("utf-8")
    _write(output / "review.html", lambda stream: stream.write(data))
