"""Kino frame-rate A/B report (PERF-DECIDE-169, Claude 10, 12-07). Read-only: it only reads files and prints.

Reads one kino_perf_ab run (KINO-PERF-AB-150b) and prints, per phase A1 / B / C / D / A2: avg FPS, 1% low, frame time
avg / p99, how many of our models were really hidden, the change against the A1/A2 baseline, and the decision rules of
data/research/kino_perf_ab_card.md ("Decision rules").

    py -3.12 bw_perfab_report.py --run <tester run folder> [--results <results.json>] [--log <poi_reg.log>]
                                 [--target 60] [--json <out.json>]
    py -3.12 bw_perfab_report.py --manual "A1=48,B=49,C=71,D=48,A2=47" [--results ...] [--log ...]
    py -3.12 bw_perfab_report.py --compare <run folder 1> <run folder 2> [...]   (installs side by side: zone swaps)

Inputs (what the tester writes, data/autotest/kino_perf_ab.json):
  <run>/perf_kino_ab_<phase>.json  bo7_perf_monitor summary per phase; when its out_dir still has presentmon.csv the
                                   frame numbers are recomputed from the CSV (same maths as bo7_perf_monitor)
  <run>/poi_reg.log                the statuslog lines "bw_kino_st = perfab phase X start, hide [..] lamps [..]
                                   hidden N of M, 60 s at T" (v2; v1 lines have no hidden count = "unknown")
  --results                        kronos/blackwing_own_maps_out/results.json: w_cfg, w_perfab_*, v_perf
--manual takes FPS counter readings by hand (card Way 2): avg FPS only, no 1% low, marked MANUAL.
Any input with "synthetic": true (or a label containing "synthetic") makes every line say SYNTHETIC: test data only.
Exit code: 0 = report printed (whatever the verdict), 2 = bad arguments / nothing readable.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bo7_perf_monitor as pm   # same frame maths as the measurement itself
except ImportError:  # pragma: no cover - the tools folder always has it
    pm = None

PHASES = ("A1", "B", "C", "D", "A2")
PHASE_LINE = re.compile(r"bw_kino_st = perfab phase (A1|B|C|D|A2) start, (?:hide \[([^\]]*)\] lamps \[([^\]]*)\])"
                        r"(?: hidden (\d+) of (\d+))?")
# decision thresholds (the card's "Decision rules" quote these; change both together)
DRIFT_OK, DRIFT_MAX = 5.0, 10.0       # |A2-A1| / baseline in %: <=5 good, <=10 weak, >10 invalid
NOISE_MIN = 5.0                       # an effect must be >= max(5 %, 2 x drift) to count
OURS_MAIN, OURS_PART = 25.0, 10.0     # phase C gain in %: >=25 our models are the main cost, 10..25 a part
C_MIN_SHARE = 0.5                     # phase C must hide at least half of our spawned models (hidden / of) to count


def load_json(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def is_synthetic(obj):
    if not isinstance(obj, dict):
        return False
    return bool(obj.get("synthetic")) or "synthetic" in str(obj.get("label", "")).lower()


def phase_frames(summary):
    """frames dict of one phase: recomputed from presentmon.csv when it is still there, else the summary's own"""
    frames = dict((summary or {}).get("frames") or {})
    src = "summary"
    csv_path = os.path.join(str((summary or {}).get("out_dir") or ""), "presentmon.csv")
    if pm is not None and (summary or {}).get("out_dir") and os.path.isfile(csv_path):
        ft = pm.read_presentmon_csv(__import__("pathlib").Path(csv_path))
        if ft:
            frames = pm.summarize_frametimes(ft)
            src = "presentmon.csv"
    frames["source"] = src
    return frames


def read_log(path):
    """phase -> {hide, lamps, hidden, of} from the LAST perfab run in the log (a log can hold several)"""
    out, done = {}, False
    if not path or not os.path.isfile(path):
        return out, done
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "bw_kino_st = perfab armed" in line:
                out, done = {}, False      # a new run starts: only the last one counts
            m = PHASE_LINE.search(line)
            if m:
                out[m.group(1)] = {"hide": m.group(2), "lamps": m.group(3),
                                   "hidden": int(m.group(4)) if m.group(4) is not None else None,
                                   "of": int(m.group(5)) if m.group(5) is not None else None}
            if "bw_kino_st = perfab done" in line:
                done = True
    return out, done


def read_results(path):
    d = load_json(path) if path else None
    if not isinstance(d, dict):
        return {}
    v = d.get("values", d)
    return {k: v[k] for k in v if k.startswith("w_perfab") or k in ("w_cfg", "v_perf")}


def collect_run(run_dir):
    phases, synthetic = {}, False
    for ph in PHASES:
        s = load_json(os.path.join(run_dir, "perf_kino_ab_%s.json" % ph.lower()))
        if s is None:
            continue
        synthetic = synthetic or is_synthetic(s)
        f = phase_frames(s)
        phases[ph] = {"fps_status": f.get("fps_status", "UNAVAILABLE"), "avg_fps": f.get("avg_fps"),
                      "low_1pct_fps": f.get("low_1pct_fps"), "frametime_avg_ms": f.get("frametime_avg_ms"),
                      "frametime_p99_ms": f.get("frametime_p99_ms"), "frames": f.get("frames", 0),
                      "source": f.get("source"), "graphics": s.get("graphics_settings"),
                      "exited": bool(s.get("exited_during_run"))}
    return phases, synthetic


def manual_phases(text):
    phases = {}
    for part in text.split(","):
        k, _, v = part.strip().partition("=")
        k = k.strip().upper()
        if k not in PHASES:
            raise ValueError("unknown phase %r (use A1,B,C,D,A2)" % k)
        fps = float(v)
        if not 1 <= fps <= 1000:
            raise ValueError("FPS %r out of range" % v)
        phases[k] = {"fps_status": "MANUAL", "avg_fps": fps, "low_1pct_fps": None, "frametime_avg_ms": None,
                     "frametime_p99_ms": None, "frames": 0, "source": "hand reading", "graphics": None, "exited": False}
    return phases


def pct(a, b):
    return None if a is None or b in (None, 0) else round(100.0 * (a - b) / b, 1)


def analyse(phases, log, done, target):
    """-> dict with baseline, drift, per-phase gains, validity notes and the decision (pure: unit tested)"""
    ok = lambda ph: ph in phases and phases[ph]["fps_status"] in ("MEASURED", "MANUAL") and phases[ph]["avg_fps"]
    res = {"notes": [], "valid": True, "gains": {}, "decision": [], "next": []}
    if not (ok("A1") and ok("A2")):
        res["valid"] = False
        res["notes"].append("A1 and A2 are both needed for the baseline; missing or FPS UNAVAILABLE (PresentMon needs "
                            "the elevated tester, 'Start Auto Tester (admin).cmd')")
        return res
    a1, a2 = phases["A1"]["avg_fps"], phases["A2"]["avg_fps"]
    base = (a1 + a2) / 2.0
    drift = abs(a2 - a1) / base * 100.0
    res.update({"baseline_fps": round(base, 2), "drift_pct": round(drift, 1)})
    if drift > DRIFT_MAX:
        res["valid"] = False
        res["notes"].append("A1/A2 drift %.1f %% > %.0f %%: the scene was still settling or something else ran; "
                            "repeat with perfab_switch.py on --start 90" % (drift, DRIFT_MAX))
    elif drift > DRIFT_OK:
        res["notes"].append("A1/A2 drift %.1f %% (weak): small effects are not trustworthy" % drift)
    noise = max(NOISE_MIN, 2.0 * drift)
    res["noise_pct"] = round(noise, 1)
    graphics = {p["graphics"] for p in phases.values() if p.get("graphics")}
    if len(graphics) > 1:
        res["valid"] = False
        res["notes"].append("graphics settings differ between phases: not comparable")
    if any(p.get("exited") for p in phases.values()):
        res["valid"] = False
        res["notes"].append("BO7 exited during a measurement")
    if not log:
        res["notes"].append("no perfab phase lines (no poi_reg.log, or --manual without --log): phases B and C can not "
                            "be proven to have hidden anything, so they do not count")
    elif not done:
        res["valid"] = False
        res["notes"].append("no 'perfab done' line: the sequence did not finish (match ended or crashed?)")
    for ph in ("B", "C", "D"):
        if not ok(ph):
            res["notes"].append("phase %s: no FPS" % ph)
            continue
        g = pct(phases[ph]["avg_fps"], base)
        hidden = (log.get(ph) or {}).get("hidden")
        valid = True
        if ph in ("B", "C"):
            of = (log.get(ph) or {}).get("of")
            if hidden is None:
                valid = False
                res["notes"].append("phase %s: hidden count unknown (no v2 phase line in the log), so it does not count"
                                    % ph)
            elif hidden == 0:
                valid = False
                res["notes"].append("phase %s hid 0 models: the hide word matched nothing, phase %s says nothing "
                                    "(check the model names, perfab_switch.py --b / --c)" % (ph, ph))
            elif ph == "C" and (not of or hidden < C_MIN_SHARE * of):
                valid = False
                res["notes"].append("phase C hid only %d of %s of our models (< %d %%): it is not 'all of ours', so it "
                                    "does not count (check --c)" % (hidden, of, int(100 * C_MIN_SHARE)))
        res["gains"][ph] = {"gain_pct": g, "valid": valid, "real": valid and g is not None and abs(g) >= noise}
    if not res["valid"]:
        res["decision"].append("NO DECISION: the run is not valid (see notes); repeat it")
        return res
    c, b, d = res["gains"].get("C"), res["gains"].get("B"), res["gains"].get("D")
    if c and c["valid"] and c["gain_pct"] is not None:
        gc = c["gain_pct"]
        if gc >= OURS_MAIN and c["real"]:
            res["decision"].append("OUR MODELS ARE THE MAIN COST (C +%.1f %%)" % gc)
            res["next"].append("chunk sets (149b, Claude 3 / Claude 6): build the C512 zone and rerun kino_perf_ab on "
                               "it (zone swap at install, see the card)")
        elif gc >= OURS_PART and c["real"]:
            res["decision"].append("OUR MODELS ARE A PART OF THE COST (C +%.1f %%)" % gc)
            res["next"].append("chunk sets (149b) are worth one zone-swap run")
        else:
            res["decision"].append("OUR MODELS ARE NOT THE MAIN COST (C %+.1f %%, noise %.1f %%)" % (gc, noise))
        c_fps = phases["C"]["avg_fps"]
        if c_fps < target and (gc < OURS_PART or not c["real"]):
            res["decision"].append("WITH OUR MODELS HIDDEN (%d of %d): %.1f FPS < target %d" % (
                log["C"]["hidden"], log["C"]["of"], c_fps, target))
            res["next"].append("Ashes host cost (boss arena under Kino, KINO-HOSTDRAW-166): the relocation study "
                               "KINO-RELOC-167 is justified (Claude 8); the move itself is the owner's decision")
        if b and b["valid"] and b["gain_pct"] is not None and gc and gc > 0 and c["real"]:
            share = max(0.0, min(100.0, 100.0 * b["gain_pct"] / gc))
            res["decision"].append("room parts = about %.0f %% of our cost, the rest = ring / machines / wall guns" % share)
            if share < 50.0:
                res["next"].append("look at the ring (theater_08..11, sky) and things before the rooms: see "
                                   "distances (Claude 6) may be enough")
    if d and d["gain_pct"] is not None:
        if d["real"] and d["gain_pct"] > 0:
            res["decision"].append("LAMP LIGHTS COST FRAMES (D +%.1f %%)" % d["gain_pct"])
            res["next"].append("lamp light fix (fewer / shorter lamp playfx), Claude 10")
        else:
            res["decision"].append("lamp lights: no measurable cost (D %+.1f %%)" % d["gain_pct"])
    if base >= target and not res["next"]:
        res["decision"].append("baseline %.1f FPS already meets the target %d" % (base, target))
    return res


def fmt(v, f="%.1f"):
    return "-" if v is None else f % v


def print_report(phases, log, done, results, res, synthetic, target, title):
    tag = "SYNTHETIC TEST DATA - NOT A LIVE RESULT. " if synthetic else ""
    print("%s%s" % (tag, title))
    print("%-3s %-11s %8s %8s %9s %9s %7s %12s %9s  %s" % ("ph", "status", "avg fps", "1% low", "ft avg", "ft p99",
                                                          "frames", "hidden", "vs base", "source"))
    for ph in PHASES:
        p = phases.get(ph)
        lg = log.get(ph) or {}
        hid = "-" if lg.get("hidden") is None else "%d of %d" % (lg["hidden"], lg["of"])
        if not p:
            print("%-3s %-11s %s" % (ph, "MISSING", "(no perf file)"))
            continue
        g = (res.get("gains") or {}).get(ph, {}).get("gain_pct")
        print("%-3s %-11s %8s %8s %9s %9s %7s %12s %9s  %s" % (
            ph, p["fps_status"], fmt(p["avg_fps"]), fmt(p["low_1pct_fps"]), fmt(p["frametime_avg_ms"], "%.2f"),
            fmt(p["frametime_p99_ms"], "%.2f"), p["frames"] or "-", hid,
            "-" if g is None else "%+.1f %%" % g, p["source"]))
    if "baseline_fps" in res:
        print("baseline (A1+A2)/2 = %.2f FPS, drift %.1f %%, effects count from %.1f %%, target %d FPS" % (
            res["baseline_fps"], res["drift_pct"], res["noise_pct"], target))
    for k in sorted(results):
        print("  results %-13s %s" % (k, str(results[k])[:160]))
    for n in res["notes"]:
        print("NOTE: " + n)
    for dcs in res["decision"]:
        print("%sDECISION: %s" % (tag, dcs))
    for n in res["next"]:
        print("%sNEXT: %s" % (tag, n))


def compare_runs(dirs, target):
    rows, synthetic = [], False
    for d in dirs:
        phases, syn = collect_run(d)
        synthetic = synthetic or syn
        log, done = read_log(os.path.join(d, "poi_reg.log"))
        res = analyse(phases, log, done, target)
        rows.append((d, phases, res))
    tag = "SYNTHETIC TEST DATA - NOT A LIVE RESULT. " if synthetic else ""
    print("%sinstall comparison (each run = one install / zone; baselines are the A1+A2 mean)" % tag)
    first = None
    graphics = set()
    for d, phases, res in rows:
        base = res.get("baseline_fps")
        graphics |= {p["graphics"] for p in phases.values() if p.get("graphics")}
        lows = [phases[p]["low_1pct_fps"] for p in ("A1", "A2") if p in phases and phases[p]["low_1pct_fps"]]
        low = sum(lows) / len(lows) if lows else None
        if first is None and base:
            first = base
        print("  %-60s baseline %8s  1%% low %7s  drift %5s  %s  vs first %s" % (
            os.path.basename(os.path.normpath(d))[:60], fmt(base, "%.2f"), fmt(low), fmt(res.get("drift_pct")),
            "valid" if res["valid"] else "NOT VALID", "-" if not (base and first) else "%+.1f %%" % pct(base, first)))
    if len(graphics) > 1:
        print("NOTE: graphics settings differ between the runs: not comparable")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run")
    ap.add_argument("--manual")
    ap.add_argument("--compare", nargs="+")
    ap.add_argument("--results")
    ap.add_argument("--log")
    ap.add_argument("--target", type=int, default=60)
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if sum(bool(x) for x in (a.run, a.manual, a.compare)) != 1:
        print("give exactly one of --run, --manual, --compare")
        return 2
    if a.compare:
        return compare_runs(a.compare, a.target)
    synthetic = False
    if a.run:
        if not os.path.isdir(a.run):
            print("no run folder %s" % a.run)
            return 2
        phases, synthetic = collect_run(a.run)
        log_path = a.log or os.path.join(a.run, "poi_reg.log")
        title = "Kino A/B report: %s" % a.run
    else:
        try:
            phases = manual_phases(a.manual)
        except ValueError as e:
            print("--manual: %s" % e)
            return 2
        log_path = a.log
        title = "Kino A/B report (hand readings, avg FPS only)"
    if not phases:
        print("nothing readable: no perf_kino_ab_*.json in %s" % a.run)
        return 2
    log, done = read_log(log_path)
    results = read_results(a.results)
    if a.results:
        synthetic = synthetic or is_synthetic(load_json(a.results))
    res = analyse(phases, log, done, a.target)
    print_report(phases, log, done, results, res, synthetic, a.target, title)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"synthetic": synthetic, "phases": phases, "log": log, "done": done, "results": results,
                       "analysis": res, "target": a.target}, fh, indent=1)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
