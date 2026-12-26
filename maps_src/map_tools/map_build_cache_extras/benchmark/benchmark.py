"""benchmark.py -- BEFORE/AFTER timing for the incremental build cache.

Runs the synthetic 12-room project through run_cached_build three times
with the synthetic builders (real file work: OBJ parsing, GSC/mesh.json
writing) plus a simulated per-pack / per-room CPU cost (--work-ms,
default 150 ms per pack and per room) standing in for fit_rooms /
gen_import_gsc / LOD simplify, which the stand-in builders do not do.

  1. first build   -- nothing cached: every pack + room rebuilds.
  2. second build  -- nothing changed: everything SKIPPED (fingerprint
                      + hash verification only).
  3. third build   -- one room's mesh edited: only that room re-converts;
                      the pack is SKIPPED (its fingerprint covers the
                      project JSON, not room meshes -- a mesh-only edit
                      does not change the generated GSC) and the other
                      11 rooms are SKIPPED. (If the project JSON itself
                      changed -- e.g. a room transform -- the pack would
                      rebuild too, since one GSC is generated per pack.)

Prints a wall-time table and writes benchmark_results.json next to this
file. Times are real perf_counter measurements from this run, on this
machine -- they will differ on Matthew's PC, but the ratios (full rebuild
vs fingerprint-only vs single-room rebuild) are the point. The real
proof on a real map (Harvest/Mustafar) still has to be measured on his
PC after the patches are merged (see INTEGRATION.md).
"""

import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import map_build_cache as MBC  # noqa: E402
from make_synth import make_synth_project  # noqa: E402


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=None, help="scratch dir (default: fresh temp dir)")
    ap.add_argument("--work-ms", type=int, default=150,
                    help="simulated ms per room (pack = 2x this)")
    ap.add_argument("--keep", action="store_true", help="keep the scratch dir")
    a = ap.parse_args()

    base = a.root or os.path.join(os.path.dirname(os.path.abspath(__file__)), "scratch")
    if os.path.isdir(base):
        shutil.rmtree(base)
    os.makedirs(base)
    proj_path, total_tris = make_synth_project(os.path.join(base, "synth"),
                                               n_rooms=12, cols=20, rows=10)
    out_dir = os.path.join(base, "bw_cache_out")
    results = {"rooms": 12, "tris_total": total_tris,
               "work_ms_per_room": a.work_ms, "work_ms_per_pack": a.work_ms,
               "runs": []}

    # Run 1: cold build.
    t0 = time.perf_counter()
    rep1 = MBC.run_cached_build([proj_path], out_dir, work_ms=a.work_ms, log=lambda *x: None)
    dt1 = time.perf_counter() - t0
    results["runs"].append({"run": 1, "change": "cold build (nothing cached)",
                            "wall_s": round(dt1, 3), "summary": rep1["summary"],
                            "timings": rep1["timings"]})
    print("run 1 cold build    : %7.3fs  packs %d/%d rebuilt, rooms %d/%d rebuilt" % (
        dt1, rep1["summary"]["packs_rebuilt"], len(rep1["packs"]),
        rep1["summary"]["rooms_rebuilt"], len(rep1["rooms"])))

    # Run 2: unchanged.
    t0 = time.perf_counter()
    rep2 = MBC.run_cached_build([proj_path], out_dir, work_ms=a.work_ms, log=lambda *x: None)
    dt2 = time.perf_counter() - t0
    results["runs"].append({"run": 2, "change": "unchanged rebuild",
                            "wall_s": round(dt2, 3), "summary": rep2["summary"],
                            "timings": rep2["timings"]})
    print("run 2 unchanged     : %7.3fs  packs %d skipped, rooms %d skipped" % (
        dt2, rep2["summary"]["packs_skipped"], rep2["summary"]["rooms_skipped"]))

    # Run 3: edit one room mesh (append a triangle row's worth of verts by
    # changing one vertex z -- a real content change, same file size class).
    room_obj = os.path.join(base, "synth", "rooms", "r05", "r05.obj")
    with open(room_obj, "a", encoding="utf-8") as f:
        f.write("# edited room r05\n")
        f.write("v 9999.000 9999.000 9999.000\n")
    t0 = time.perf_counter()
    rep3 = MBC.run_cached_build([proj_path], out_dir, work_ms=a.work_ms, log=lambda *x: None)
    dt3 = time.perf_counter() - t0
    results["runs"].append({"run": 3, "change": "one room changed (r05)",
                            "wall_s": round(dt3, 3), "summary": rep3["summary"],
                            "timings": rep3["timings"]})
    print("run 3 one room edit : %7.3fs  packs %d skipped, rooms %d rebuilt / %d skipped" % (
        dt3, rep3["summary"]["packs_skipped"], rep3["summary"]["rooms_rebuilt"],
        rep3["summary"]["rooms_skipped"]))
    rebuilt_rooms = [r["room"] for r in rep3["rooms"] if r["action"] == "REBUILT"]
    print("  rebuilt rooms in run 3: %s" % rebuilt_rooms)

    if dt2 > 0:
        print("speedup unchanged vs cold: %.1fx (%.3fs -> %.3fs)" % (dt1 / dt2, dt1, dt2))
    if dt3 > 0:
        print("speedup one-room vs cold : %.1fx (%.3fs -> %.3fs)" % (dt1 / dt3, dt1, dt3))
    results["speedup_unchanged_x"] = round(dt1 / dt2, 2) if dt2 > 0 else None
    results["speedup_one_room_x"] = round(dt1 / dt3, 2) if dt3 > 0 else None

    out_json = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "benchmark_results.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)
    print("wrote %s" % out_json)
    if not a.keep:
        shutil.rmtree(base, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
