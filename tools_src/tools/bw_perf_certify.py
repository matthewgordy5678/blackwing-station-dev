#!/usr/bin/env python3
"""bw_perf_certify.py — Blackwing's 60 FPS certification gate for every map.

Studio policy (owner, 2026-12-13): **no map is gameplay-ready until it holds a sustained
60 FPS on Matthew's RTX 3060, measured in game.** Offline geometry counts and estimated FPS
can never certify a map. This tool is the single place that decision is made, so the answer is
the same in the conversion pipeline, in Blackwing Studio and in a report.

What it does
  record   ingest one real measurement run (bo7_perf_monitor / bw_run_perf output) for a map
  status   every map's measured numbers and certification state, newest first
  gate     one map's verdict as an exit code, for a pipeline stage
  policy   print the thresholds in force

Certification rule (sustained, not best-effort)
  CERTIFIED  avg_fps, low_1pct_fps and low_0_1pct_fps are each >= min_fps
  FAILED     a real measurement exists and misses either test
  UNCERTIFIED  no real measurement exists, or the only runs read UNAVAILABLE
The 1% low is part of the gate on purpose: an average above 60 that hides 20 ms hitches is not
sustained 60, and that is exactly the case an average-only gate would wave through.

Provenance
  A run is only ingestible from a `results.json` whose `run.fps_status` is MEASURED. Flat-capped
  windows are already excluded upstream by bw_run_perf. Each record keeps the source path and its
  SHA-256, so a certification can always be traced back to the file that produced it.

Registry: data/perf/certification.json (project data, never the game folder).

Usage
-----
  py -3.12 tools\\bw_perf_certify.py status
  py -3.12 tools\\bw_perf_certify.py record --map zm_factory --run D:\\zm_bo7_logs\\perf_runs\\20261213_giant_baseline
  py -3.12 tools\\bw_perf_certify.py gate --map zm_factory
  py -3.12 tools\\bw_perf_certify.py status --json

Exit codes (gate): 0 CERTIFIED, 1 FAILED, 2 UNCERTIFIED / no measurement / bad input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
REGISTRY = PROJECT / "data" / "perf" / "certification.json"

POLICY = {
    "min_fps": 60.0,
    "preferred_fps": 90.0,
    "stretch_fps": 120.0,
    "low1pct_ratio": 0.90,        # owner-approved: avg 60 AND 1% low 54 (54/60). Applied to the tail floors below.
    "hardware": "NVIDIA RTX 3060 12 GB",
    "resolution": "2560x1440",
    "note": "sustained minimum; a map below it is not gameplay-ready",
}

CERTIFIED, FAILED, UNCERTIFIED = "CERTIFIED", "FAILED", "UNCERTIFIED"

# One map, one key. The conversion pipeline, Studio and reports all pass a map name; if two callers
# disagreed about "Giant" vs "zm_factory" a map could hold two certificates and be certified twice.
MAP_ALIASES = {
    "giant": "zm_factory", "the_giant": "zm_factory", "thegiant": "zm_factory",
    "bw_own_factory": "zm_factory", "factory": "zm_factory",
    "kino": "zm_theater", "kino_der_toten": "zm_theater", "bw_own_theater": "zm_theater", "theater": "zm_theater",
    "nacht": "zm_prototype", "nacht_der_untoten": "zm_prototype", "bw_own_prototype": "zm_prototype",
    "origins": "zm_tomb", "bw_own_tomb": "zm_tomb", "tomb": "zm_tomb",
}


def canonical(map_name: str) -> str:
    """Normalise a map name to the key used in the registry. Pure."""
    k = (map_name or "").strip().lower().replace("-", "_").replace(" ", "_")
    return MAP_ALIASES.get(k, k)


def evaluate(run: dict, policy: dict | None = None) -> dict:
    """One ingested run -> {state, reason, tier}. Pure.

    `run` is the normalised record (status/avg_fps/low_1pct_fps). Anything without a MEASURED
    fps_status can only ever be UNCERTIFIED — there is no path from an estimate to a pass.
    """
    p = policy or POLICY
    avg = run.get("avg_fps")
    low = run.get("low_1pct_fps")
    low01 = run.get("low_0_1pct_fps")
    if run.get("status") != "MEASURED" or not isinstance(avg, (int, float)):
        return {"state": UNCERTIFIED, "reason": "no measured frame data (fps_status is not MEASURED)",
                "tier": None}
    # The tail floors were hard-wired to min_fps, so `low1pct_ratio` was dead: the policy claimed to be configurable
    # and was not. The owner approved "minimum average 60 FPS and 1% low of 54 FPS", so the floor is now derived.
    floor_low = round(p["min_fps"] * p.get("low1pct_ratio", 1.0), 3)
    if avg < p["min_fps"]:
        return {"state": FAILED, "tier": None,
                "reason": f"avg {avg:.1f} FPS is below the {p['min_fps']:.0f} FPS minimum"}
    if not isinstance(low, (int, float)) or low < floor_low:
        return {"state": FAILED, "tier": None,
                "reason": f"1% low {low if low is None else round(low, 1)} FPS is below the sustained "
                          f"floor {floor_low:.1f} FPS (avg {avg:.1f} alone does not certify)"}
    if not isinstance(low01, (int, float)) or low01 < floor_low:
        return {"state": FAILED, "tier": None,
                "reason": f"0.1% low {low01 if low01 is None else round(low01, 1)} FPS is below the sustained "
                          f"floor {floor_low:.1f} FPS (avg and 1% low alone do not certify)"}
    tier = "stretch" if avg >= p["stretch_fps"] else "preferred" if avg >= p["preferred_fps"] else "minimum"
    return {"state": CERTIFIED, "tier": tier,
            "reason": f"avg {avg:.1f} FPS, 1% low {low:.1f} FPS ({tier} tier)"}


def normalise(results: dict) -> dict:
    """A bw_run_perf / bo7_perf_monitor results object -> the fields this gate judges. Pure."""
    run = results.get("run") if isinstance(results.get("run"), dict) else results
    frames = (run or {}).get("frames") if isinstance((run or {}).get("frames"), dict) else run
    frames = frames or {}
    return {
        "status": run.get("fps_status") or frames.get("fps_status") or "UNAVAILABLE",
        "avg_fps": run.get("avg_fps", frames.get("avg_fps")),
        "low_1pct_fps": run.get("low_1pct_fps", frames.get("low_1pct_fps")),
        "low_0_1pct_fps": run.get("low_0_1pct_fps", frames.get("low_0_1pct_fps")),
        "p95_ms": run.get("p95_ms", frames.get("frametime_p95_ms")),
        "p99_ms": run.get("p99_ms", frames.get("frametime_p99_ms")),
        "frames_total": run.get("frames", frames.get("frames")),
        "windows_used": run.get("windows_used"),
        "windows_capped": run.get("windows_capped"),
    }


def find_results(path: Path) -> Path | None:
    """Accept a run folder, a perf folder or the results.json itself."""
    if path.is_file() and path.suffix == ".json":
        return path
    if path.is_dir():
        for name in ("results.json", "summary.json", "repeat_summary.json"):
            f = path / name
            if f.is_file():
                return f
        hits = sorted(path.rglob("results.json"))
        if hits:
            return hits[-1]
    return None


def ingest(map_name: str, source: Path, build_id: str = "", hardware_id: str = "",
           preset: str = "", route: str = "", note: str = "") -> dict:
    f = find_results(source)
    if f is None:
        raise SystemExit(f"no results.json under {source}")
    data = json.loads(f.read_text(encoding="utf-8"))
    rec = normalise(data)
    h = hashlib.sha256(f.read_bytes()).hexdigest()
    rec.update({
        "map": map_name,
        "build_id": build_id or data.get("map_build_id") or "",
        "hardware_id": hardware_id or data.get("hardware_id") or "",
        "preset": preset or data.get("performance_preset") or data.get("preset") or "",
        "route": route or data.get("route") or "",
        "note": note,
        "source": str(f),
        "source_sha256": h,
        "recorded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    # FPS numbers alone are not a map certification. Identity fields bind a result to the
    # exact build and test setup; incomplete/legacy records remain visible but cannot pass.
    if not rec["build_id"] or not rec["hardware_id"] or not rec["preset"]:
        rec.update({"state": UNCERTIFIED, "tier": None,
                    "reason": "missing build SHA-256, hardware fingerprint, or performance preset"})
    else:
        rec.update(evaluate(rec))
    return rec


def load(path: Path | None = None) -> dict:
    p = path or REGISTRY
    if p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            d.setdefault("schema", "bw_perf_cert_v1")
            d.setdefault("policy", POLICY)
            d.setdefault("maps", {})
            return d
        except (OSError, ValueError):
            pass
    return {"schema": "bw_perf_cert_v1", "policy": POLICY, "maps": {}}


def save(reg: dict, path: Path | None = None) -> Path:
    p = path or REGISTRY
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    return p


def map_state(entry: dict, build_id: str | None = None, hardware_id: str | None = None,
              preset: str | None = None) -> dict:
    """A map's headline for an optional exact candidate identity.

    Supplying any identity selector requires every selector to match. This prevents a
    previous build, GPU/driver, or graphics preset from certifying a changed candidate.
    """
    runs = entry.get("runs") or []
    identity_requested = any(v is not None for v in (build_id, hardware_id, preset))
    if not identity_requested:
        return {"state": UNCERTIFIED, "best": None,
                "reason": "current candidate identity not supplied; historical runs cannot certify an unknown build"}
    if not all((build_id, hardware_id, preset)):
        return {"state": UNCERTIFIED, "best": None,
                "reason": "candidate gate requires build_id, hardware_id, and preset"}
    runs = [r for r in runs if r.get("build_id") == build_id and
            r.get("hardware_id") == hardware_id and r.get("preset") == preset]
    good = [r for r in runs if r.get("state") == CERTIFIED and
            isinstance(r.get("avg_fps"), (int, float)) and r["avg_fps"] >= POLICY["min_fps"] and
            isinstance(r.get("low_1pct_fps"), (int, float)) and r["low_1pct_fps"] >= POLICY["min_fps"] and
            isinstance(r.get("low_0_1pct_fps"), (int, float)) and r["low_0_1pct_fps"] >= POLICY["min_fps"]]
    if good:
        best = max(good, key=lambda r: (r.get("avg_fps") or 0, r.get("low_1pct_fps") or 0,
                                        r.get("low_0_1pct_fps") or 0))
        return {"state": CERTIFIED, "best": best, "reason": best.get("reason")}
    measured = [r for r in runs if r.get("state") == FAILED]
    if measured:
        latest = measured[-1]
        return {"state": FAILED, "best": latest, "reason": latest.get("reason")}
    return {"state": UNCERTIFIED, "best": None,
            "reason": "no measured run recorded (offline geometry can never certify a map)"}


def status_table(reg: dict) -> str:
    maps = reg.get("maps") or {}
    if not maps:
        return "No map has a recorded measurement. Every map is UNCERTIFIED (offline counts cannot certify)."
    rows = []
    for name in sorted(maps):
        st = map_state(maps[name])
        b = st["best"] or {}
        rows.append((name, st["state"], f"{b.get('avg_fps'):.1f}" if b.get("avg_fps") else "-",
                     f"{b.get('low_1pct_fps'):.1f}" if b.get("low_1pct_fps") else "-",
                     f"{b.get('low_0_1pct_fps'):.1f}" if b.get("low_0_1pct_fps") else "-",
                     b.get("preset") or "-", st["reason"][:52]))
    head = ("map", "state", "avg FPS", "1% low", "0.1% low", "preset", "why")
    widths = [len(h) for h in head]
    for r in rows:
        for i, c in enumerate(r):
            widths[i] = max(widths[i], len(c))
    out = ["  ".join(h.ljust(w) for h, w in zip(head, widths)),
           "-" * (sum(widths) + 2 * (len(widths) - 1))]
    out += ["  ".join(c.ljust(w) for c, w in zip(r, widths)) for r in rows]
    p = reg.get("policy") or POLICY
    out += ["", "Historical runs do not certify an unknown current build. Use gate with the exact build, hardware, and preset.",
                f"Policy: sustained {p['min_fps']:.0f} FPS minimum (average, 1% low and 0.1% low), "
                f"preferred {p['preferred_fps']:.0f}, "
                f"stretch {p['stretch_fps']:.0f} on {p['hardware']} at {p['resolution']}."]
    return "\n".join(out)


def cmd_record(a) -> int:
    reg = load()
    if len(a.build_id) != 64 or any(c not in "0123456789abcdefABCDEF" for c in a.build_id):
        print("record requires --build-id as a 64-character SHA-256", file=sys.stderr)
        return 2
    if not a.hardware_id.strip() or not a.preset.strip():
        print("record requires non-empty --hardware-id and --preset", file=sys.stderr)
        return 2
    rec = ingest(a.map, Path(a.run), a.build_id.lower(), a.hardware_id.strip(), a.preset.strip(), a.route, a.note)
    reg["maps"].setdefault(a.map, {"runs": []})["runs"].append(rec)
    path = save(reg)
    st = map_state(reg["maps"][a.map], rec["build_id"], rec["hardware_id"], rec["preset"])
    print(f"recorded {a.map}: {rec['state']} — {rec['reason']}")
    print(f"registry -> {path}")
    return 0 if st["state"] != FAILED else 1


def cmd_status(a) -> int:
    reg = load()
    if a.map:
        identity = (a.build_id, a.hardware_id, a.preset)
        if any(identity) and not all(identity):
            print("status candidate requires --build-id, --hardware-id, and --preset together", file=sys.stderr)
            return 2
        status_identity = (a.build_id.lower(), a.hardware_id, a.preset) if all(identity) else (None, None, None)
        st = map_state(reg["maps"].get(a.map, {}), *status_identity)
        print(json.dumps({"map": a.map, **st}, indent=1) if a.json else f"{a.map}: {st['state']} — {st['reason']}")
        return 0
    print(json.dumps(reg, indent=1) if a.json else status_table(reg))
    return 0


def cmd_gate(a) -> int:
    if len(a.build_id) != 64 or any(c not in "0123456789abcdefABCDEF" for c in a.build_id):
        print("gate requires --build-id as a 64-character SHA-256", file=sys.stderr)
        return 2
    if not a.hardware_id.strip() or not a.preset.strip():
        print("gate requires non-empty --hardware-id and --preset", file=sys.stderr)
        return 2
    reg = load()
    if a.map not in (reg.get("maps") or {}):
        print(f"{a.map}: {UNCERTIFIED} — no measurement recorded", file=sys.stderr)
        return 2
    st = map_state(reg["maps"][a.map], a.build_id.lower(), a.hardware_id, a.preset)
    print(f"{a.map}: {st['state']} — {st['reason']}", file=sys.stderr if st["state"] != CERTIFIED else sys.stdout)
    return {CERTIFIED: 0, FAILED: 1}.get(st["state"], 2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="60 FPS certification gate for Blackwing maps.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--map", required=True)
    r.add_argument("--run", required=True)
    r.add_argument("--build-id", required=True, help="SHA-256 of the exact map build manifest/package")
    r.add_argument("--hardware-id", required=True, help="GPU/driver/resolution fingerprint used for the run")
    r.add_argument("--preset", required=True, help="exact performance preset name or stable preset ID")
    r.add_argument("--route", default="")
    r.add_argument("--note", default="")
    r.set_defaults(fn=cmd_record)
    s = sub.add_parser("status")
    s.add_argument("--map")
    s.add_argument("--build-id")
    s.add_argument("--hardware-id")
    s.add_argument("--preset")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_status)
    g = sub.add_parser("gate")
    g.add_argument("--map", required=True)
    g.add_argument("--build-id", required=True, help="current candidate build SHA-256")
    g.add_argument("--hardware-id", required=True, help="current GPU/driver/resolution fingerprint")
    g.add_argument("--preset", required=True, help="current performance preset name or stable ID")
    g.set_defaults(fn=cmd_gate)
    p = sub.add_parser("policy")
    p.set_defaults(fn=lambda a: (print(json.dumps(POLICY, indent=1)), 0)[1])
    a = ap.parse_args(argv)
    # one map, one key: "Giant", "the giant" and "zm_factory" must never certify separately
    if getattr(a, "map", None):
        a.map = canonical(a.map)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
