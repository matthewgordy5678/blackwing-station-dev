"""Blackwing SHARED FIDELITY REPORT (Operation Blackwing - automated fidelity validation, 12-06).

Started as Kilo's aggregator; Claude 1 (lead) turned it into the ONE shared report shown in Blackwing Studio
(Control Panel -> TEST -> Blackwing Fidelity Report). No new framework: every lane keeps its own tools and writes one
file data/fidelity/<lane>_fidelity_report.json; this script merges them per map x system x layer.

Rules (owner, 12-06):
  GREEN  = independently verified: a row claimed GREEN by its owner shows GREEN only when another agent confirms it in
           data/fidelity/verifications.json and the evidence path exists; otherwise it shows YELLOW (awaiting verification).
  YELLOW = partial or approximate.   RED = failed or blocked.   GRAY = not tested.
  A missing cell, or a non-RED claim whose evidence path does not exist, is GRAY: missing tests never count as passing.
  Layers are kept apart: synthetic (our own logic/tests), real_asset (real BO3/BO7 data offline), live (BO7 run).
  Kilo's older flat file (status from "a file exists") is shown as GRAY: existence is not a test.

Lane file formats:
  rows: {"owner": "...", "rows": [{"system", "map" (kino|giant|origins|*), "layer", "status", "evidence", "result"}]}
  maps: {"owner": "...", "maps": {"zm_theater": {"<system>": {"synthetic": S, "real_asset": S, "live_bo7": S,
         "evidence": "...", "note": "..."}}}}   (Antigravity's format)
verifications.json: [{"system", "map", "layer", "verified_by", "status": "confirmed"|"failed", "evidence", "note"}]

    py -3.12 tools/bw_fidelity_report.py            (Kilo legacy file + shared report)
    py -3.12 tools/bw_fidelity_report.py --open     (also open the HTML report; used by the Studio button)
Read only on the game: no install, no launch.
"""
from __future__ import annotations

import html
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "fidelity"
OUT.mkdir(parents=True, exist_ok=True)

MAPS = {"kino": ("Kino der Toten", ["zm_theater", "kino"]),
        "giant": ("The Giant", ["zm_factory", "giant"]),
        "origins": ("Origins", ["zm_tomb", "origins"])}
LAYERS = ["synthetic", "real_asset", "live"]
SYSTEMS = [  # (system id, owner lane)
    ("original_weapon_behavior", "claude1"), ("gameplay_interactions", "claude1"),
    ("easter_egg_progression", "claude1"), ("zombie_behavior", "claude1"), ("round_progression", "claude1"),
    ("original_animation_accuracy", "claude2"), ("bone_finger_preservation", "claude2"),
    ("audio_synchronization", "claude2"), ("asset_extraction_completeness", "claude2"),
    ("geometry_comparison", "kilo"), ("collision_accuracy", "kilo"), ("navigation_coverage", "kilo"),
    ("gauty_32x_scaling", "kilo"), ("asset_dependencies_integrity", "kilo"), ("regression_detection", "kilo"),
    ("screenshot_comparison", "antigravity"), ("lighting_and_materials", "antigravity"),
    ("visual_effects", "antigravity"), ("multiplayer_sync", "antigravity"), ("performance_fps_vram", "antigravity"),
]
NATIVE_BO7_LOADING = {  # changes ONLY with live BO7 evidence of BO7 itself loading our content natively
    "status": "RED", "evidence": "docs/BLOCKER_LEDGER.md",
    "reason": "custom zones need Stock Mod Zones (unsigned loader, OFF); native XAnim / sound bank / FX registration not "
              "proven (REQ-EXT-02); native writers fail-closed. Offline/Godot or hybrid results never raise this score."}
COLORS = {"GREEN":"#2ecc71", "YELLOW": "#f0b429", "RED": "#e74c3c", "GRAY": "#7f8796"}


def exists(p):
    return Path(p).exists()


# ---------------------------------------------------------------- Kilo's original lane check (kept as it was)
def kilo_legacy():
    report = {
        "geometry_comparison": "GRAY" if not exists(ROOT/"data/geometry") else "YELLOW",
        "collision_accuracy": "GREEN" if exists(ROOT/"tools/bw_dynamic_collision.py") else "RED",
        "navigation_coverage": "GRAY",
        "gauty_32x_scaling": "GREEN",
        "asset_dependencies_integrity": "GREEN" if exists(ROOT/"tools/bw_asset_validator.py") else "RED",
        "regression_detection": "GREEN" if exists(ROOT/"tools/blocker_doctor.py") else "RED",
        "audio_coverage": "GREEN" if exists(ROOT/"data/audio_coverage/audio_coverage_report.json") else "GRAY",
        "fx_coverage": "GREEN" if exists(ROOT/"data/fx_coverage/fx_coverage_report.json") else "GRAY",
        "notes": "Synthetic+static checks only; no live BO7 gameplay validation.",
    }
    (OUT / "kilo_fidelity_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


# ---------------------------------------------------------------- shared report
def map_key(name):
    n = str(name).lower()
    if n in ("*", "all"):
        return "*"
    for k, (_t, al) in MAPS.items():
        if n == k or n in al:
            return k
    return None


def _evidence_ok(ev):
    if not ev:
        return False
    for part in str(ev).replace(" + ", ";").split(";"):
        p = part.strip().split(" (")[0].strip()
        if p and (exists(p) or exists(ROOT / p)):
            return True
    return False


def lane_rows(doc, fname):
    """-> list of claims {system, map, layer, status, evidence, result, owner, source}"""
    owner = str(doc.get("owner") or fname.split("_fidelity")[0]).lower()
    out = []
    if isinstance(doc.get("rows"), list):
        for r in doc["rows"]:
            out.append(dict(r, owner=owner, source=fname))
    elif isinstance(doc.get("maps"), dict):
        for mname, systems in doc["maps"].items():
            for sysid, cell in (systems or {}).items():
                if not isinstance(cell, dict):
                    continue
                for layer, key in (("synthetic", "synthetic"), ("real_asset", "real_asset"), ("live", "live_bo7")):
                    if key in cell:
                        out.append({"system": sysid, "map": mname, "layer": layer, "status": cell[key],
                                    "evidence": cell.get("evidence", ""), "result": cell.get("note", ""),
                                    "owner": owner, "source": fname})
    else:  # Kilo's flat legacy file: "a file exists" is not a test
        for sysid, st in doc.items():
            if isinstance(st, str) and st in COLORS:
                out.append({"system": sysid, "map": "*", "layer": "synthetic", "status": "GRAY", "evidence": "",
                            "result": "legacy existence check (claimed %s): not a test, shown GRAY" % st,
                            "owner": "kilo", "source": fname})
    return out


def effective(claim, verifs):
    st = str(claim.get("status", "GRAY")).upper()
    if st not in COLORS:
        st = "GRAY"
    note = claim.get("result", "")
    ev_ok = _evidence_ok(claim.get("evidence"))
    mine = [v for v in verifs if v.get("system") == claim["system"] and map_key(v.get("map", "*")) in (claim["_map"], "*")
            and v.get("layer") == claim["layer"] and str(v.get("verified_by", "")).lower() not in ("", claim["owner"])]
    if any(v.get("status") == "failed" for v in mine):
        return "RED", note + " | independent check FAILED (%s)" % ", ".join(v["verified_by"] for v in mine
                                                                         if v.get("status") == "failed"), mine
    if st in ("GREEN", "YELLOW") and not ev_ok:
        return "GRAY", note + " | evidence path missing: not counted", mine
    if st == "GREEN":
        conf = [v for v in mine if v.get("status") == "confirmed" and _evidence_ok(v.get("evidence") or claim.get("evidence"))]
        if not conf:
            return "YELLOW", note + " | self-reported GREEN, awaiting independent verification", mine
        return "GREEN", note + " | verified by " + ", ".join(v["verified_by"] for v in conf), mine
    return st, note, mine


def build():
    claims = []
    for fn in sorted(os.listdir(OUT)):
        if not fn.endswith("_fidelity_report.json"):
            continue
        try:
            doc = json.loads((OUT / fn).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            claims.append({"system": "?", "map": "*", "layer": "synthetic", "status": "RED", "evidence": "",
                           "result": "unreadable lane file %s: %s" % (fn, e), "owner": "?", "source": fn})
            continue
        claims += lane_rows(doc, fn)
    vp = OUT / "verifications.json"
    verifs = json.loads(vp.read_text(encoding="utf-8")) if vp.exists() else []
    known = {s for s, _o in SYSTEMS}
    systems = list(SYSTEMS) + sorted({(c["system"], c["owner"]) for c in claims if c["system"] not in known})
    grid = {}
    rank = {"RED": 0, "GRAY": 1, "YELLOW": 2, "GREEN": 3}
    for c in claims:
        mk = map_key(c.get("map", "*"))
        if mk is None:
            continue
        for m in (list(MAPS) if mk == "*" else [mk]):
            c2 = dict(c, _map=m)
            st, note, v = effective(c2, verifs)
            key = (m, c["system"], c["layer"])
            cell = {"status": st, "claimed": c.get("status"), "owner": c["owner"], "evidence": c.get("evidence", ""),
                    "note": note, "source": c["source"], "specific": mk != "*", "verifications": v}
            old = grid.get(key)
            # a map-specific row beats a "*" row; among equals the worse status wins (never hide a failure)
            if old is None or (cell["specific"] and not old["specific"]) or \
                    (cell["specific"] == old["specific"] and rank[st] < rank[old["status"]]):
                grid[key] = cell
    report = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "maps": {}, "counts": {}, "rules": __doc__.split("Rules")[1].split("Lane file")[0].strip()}
    for m, (title, _al) in MAPS.items():
        rows = []
        for sysid, owner in systems:
            row = {"system": sysid, "owner": owner}
            for layer in LAYERS:
                row[layer] = grid.get((m, sysid, layer)) or {"status": "GRAY", "note": "not tested", "evidence": "",
                                                               "owner": owner, "claimed": None}
            rows.append(row)
        report["maps"][m] = {"title": title, "rows": rows}
        cnt = {k: 0 for k in COLORS}
        for r in rows:
            for layer in LAYERS:
                cnt[r[layer]["status"]] += 1
        report["counts"][m] = cnt
        off = {k: 0 for k in COLORS}
        for r in rows:
            for layer in ("synthetic", "real_asset"):
                off[r[layer]["status"]] += 1
        report.setdefault("offline_counts", {})[m] = off
    # OWNER RULE 12-06: two separate scores. Offline / hybrid results NEVER count toward native BO7 loading.
    report["scores"] = {"offline_godot_experience": "offline layers only (synthetic + real asset), counts per map below",
                        "native_bo7_loading": NATIVE_BO7_LOADING}
    return report


def write(report):
    (OUT / "FIDELITY_REPORT.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    L = ["# Blackwing fidelity report (%s)" % report["at"], "",
         "GREEN independently verified | YELLOW partial/approximate | RED failed/blocked | GRAY not tested. "
         "Missing tests never count as passing.", "",
         "## Two separate scores", "",
         "- **Native BO7 loading: %s** - %s" % (report["scores"]["native_bo7_loading"]["status"],
                                                 report["scores"]["native_bo7_loading"]["reason"]),
         "- **Offline / Godot experience** (synthetic + real asset only): " + "; ".join(
             "%s GREEN %d YELLOW %d RED %d GRAY %d" % (report["maps"][m]["title"], o["GREEN"], o["YELLOW"], o["RED"], o["GRAY"])
             for m, o in report["offline_counts"].items()), ""]
    for m, d in report["maps"].items():
        c = report["counts"][m]
        L += ["## %s  (GREEN %d, YELLOW %d, RED %d, GRAY %d)" % (d["title"], c["GREEN"], c["YELLOW"], c["RED"], c["GRAY"]), "",
              "| system | owner | offline: synthetic | offline: real asset | live BO7 |", "|---|---|---|---|---|"]
        for r in d["rows"]:
            L.append("| %s | %s | %s | %s | %s |" % (r["system"], r["owner"], *[
                r[l]["status"] + (": " + r[l]["note"][:140].replace("|", "/") if r[l]["note"] and r[l]["note"] != "not tested" else "")
                for l in LAYERS]))
        L.append("")
    (OUT / "FIDELITY_REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    H = ["<!doctype html><meta charset=utf-8><title>Blackwing Fidelity</title><style>body{background:#14161c;color:#f2f4f8;"
         "font:14px Segoe UI,sans-serif;margin:16px}td,th{border:1px solid #2a2f3b;padding:4px 6px;vertical-align:top}"
         "table{border-collapse:collapse;width:100%%;margin-bottom:22px}th{background:#1f232d}.s{font-weight:bold}"
         "small{color:#9aa3b5}</style><h1>Blackwing fidelity report</h1><p>%s &mdash; GREEN independently verified, "
         "YELLOW partial / approximate, RED failed / blocked, GRAY not tested. Missing tests never count as passing.</p>"
         % html.escape(report["at"])]
    nb = report["scores"]["native_bo7_loading"]
    H.append("<h2>Two separate scores</h2><table><tr><th>score</th><th>status</th></tr>"
             "<tr><td>Native BO7 loading</td><td style='border-left:6px solid %s'><b>%s</b><br><small>%s</small></td></tr>"
             % (COLORS[nb["status"]], nb["status"], html.escape(nb["reason"])))
    for m, o in report["offline_counts"].items():
        H.append("<tr><td>Offline / Godot experience &mdash; %s</td><td>GREEN %d &middot; YELLOW %d &middot; RED %d &middot; "
                 "GRAY %d <small>(synthetic + real asset only)</small></td></tr>"
                 % (html.escape(report["maps"][m]["title"]), o["GREEN"], o["YELLOW"], o["RED"], o["GRAY"]))
    H.append("</table>")
    for m, d in report["maps"].items():
        c = report["counts"][m]
        H.append("<h2>%s <small>GREEN %d &middot; YELLOW %d &middot; RED %d &middot; GRAY %d</small></h2><table>"
                 "<tr><th>system</th><th>owner</th><th>offline: synthetic</th><th>offline: real asset</th><th>live BO7</th></tr>"
                 % (html.escape(d["title"]), c["GREEN"], c["YELLOW"], c["RED"], c["GRAY"]))
        for r in d["rows"]:
            H.append("<tr><td>%s</td><td>%s</td>" % (html.escape(r["system"]), html.escape(r["owner"])))
            for l in LAYERS:
                x = r[l]
                H.append("<td style='border-left:6px solid %s'><span class=s>%s</span><br><small>%s%s</small></td>" % (
                    COLORS[x["status"]], x["status"], html.escape(x.get("note", "")),
                    ("<br>" + html.escape(str(x.get("evidence")))) if x.get("evidence") else ""))
            H.append("</tr>")
        H.append("</table>")
    (OUT / "FIDELITY_REPORT.html").write_text("".join(H), encoding="utf-8")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    kilo_legacy()
    rep = build()
    write(rep)
    for m, c in rep["counts"].items():
        print("%-8s GREEN %2d  YELLOW %2d  RED %2d  GRAY %2d" % (m, c["GREEN"], c["YELLOW"], c["RED"], c["GRAY"]))
    print("report:", OUT / "FIDELITY_REPORT.html")
    if "--open" in argv:
        try:
            os.startfile(str(OUT / "FIDELITY_REPORT.html"))
        except (AttributeError, OSError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
