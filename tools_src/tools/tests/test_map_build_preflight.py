"""Tests for map_build_preflight.py (ported to tools/tests by merge d2). Synthetic data only (no repo, no BO7).

Run:  python3 tests/test_preflight.py
Prints one PASS line per test, then ALL TESTS PASSED (or raises on failure).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import map_build_preflight as PF

N = 0


def ok(name, cond, extra=""):
    global N
    N += 1
    assert cond, "FAIL %s %s" % (name, extra)
    print("PASS %s %s" % (name, extra))


def make_env(tmp, nrooms=2, room_size=256, perks=1, props=2, bo7map="zm_sat_firefly",
             with_probe=True, with_mesh=True, with_markers=True, cap=820, base=503):
    """A fake workbench: kronos probe dir, maps dir, map-export dir, project + mesh + markers."""
    kronos = os.path.join(tmp, "kronos")
    probe_dir = os.path.join(kronos, "geo_port_probe")
    maps_dir = os.path.join(tmp, "data", "maps")
    export_dir = os.path.join(tmp, "map_export")
    os.makedirs(probe_dir, exist_ok=True)
    os.makedirs(maps_dir, exist_ok=True)
    os.makedirs(export_dir, exist_ok=True)
    mesh = os.path.join(tmp, "mesh.obj")
    if with_mesh:
        with open(mesh, "w") as f:
            f.write("o mesh\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    markers = os.path.join(tmp, "markers.json")
    if with_markers:
        with open(markers, "w") as f:
            json.dump({"player_start": [0, 0, 0], "props": []}, f)
    if with_probe:
        with open(os.path.join(probe_dir, bo7map + ".json"), "w") as f:
            json.dump({"values": {"mapname": bo7map, "result": "PASS probe",
                                  "time": 10, "marker_done": 5,
                                  "nav_0": "1 2 3", "entities": 503}}, f)
    with open(os.path.join(maps_dir, "host_measured.json"), "w") as f:
        json.dump({"hosts": {bo7map: {"base": base}}}, f)
    rooms, walls = [], []
    for i in range(nrooms):
        x0 = i * (room_size + 64)
        rooms.append({"id": "r%d" % i, "level": 0,
                      "bounds": {"x0": x0, "y0": 0, "x1": x0 + room_size, "y1": room_size,
                                 "floor_z": 0.0, "ceiling_z": 256.0}})
        walls.append({"id": "w%d" % i, "room": "r%d" % i, "purpose": "wall",
                      "center": [x0 + room_size / 2, 0, 128], "half": [room_size / 2, 8, 128]})
    proj = {"format": "blackwing_map_maker", "map": "imp_test", "title": "Test",
            "bo7map": bo7map, "bo7_title": "Ashes", "builder": "import_pack",
            "anchor_bo3": [0, 0, 0], "anchor_bo7": [1000, 1000, 0],
            "budget": {"cap": cap, "base": base, "visible": 0, "radius": 600},
            "import": {"source": mesh, "markers": markers if with_markers else None},
            "rooms": rooms, "walls": walls, "doors": [], "pads": [],
            "perks": [{"id": "p1", "name": "Quick Revive", "pos": [10, 10, 0]}] * perks,
            "buys": [], "props": [{"id": "pr%d" % i, "bo7_model": "sat_prop_x",
                                    "pos": [10, 10, 0]} for i in range(props)],
            "player_spawns": [{"pos": [10, 10, 0]}], "zombie_spawns": [{"pos": [20, 20, 0]}]}
    if not with_markers:
        proj["import"].pop("markers", None)
    ppath = os.path.join(maps_dir, "imp_test.json")
    with open(ppath, "w") as f:
        json.dump(proj, f)
    return {"kronos": kronos, "probe_dir": probe_dir, "maps_dir": maps_dir,
            "export_dir": export_dir, "mesh": mesh, "markers": markers,
            "project": ppath, "proj": proj}


def by_id(checks):
    return {c["id"]: c for c in checks}


def run_cli(args, cwd=None):
    return subprocess.run([sys.executable, os.path.join(ROOT, "map_build_preflight.py")] + args,
                          capture_output=True, text=True, cwd=cwd)


def main():
    tmp = tempfile.mkdtemp(prefix="preflight_test_")
    try:
        env = make_env(tmp)
        kw = dict(kronos=env["kronos"], maps_dir=env["maps_dir"],
                  probe_dir=env["probe_dir"], map_export_dir=env["export_dir"])
        # 1. valid project: no FAIL, no WARN
        checks = PF.preflight(env["project"], **kw)
        d = by_id(checks)
        ok("valid-project-no-fail", not PF.any_fail(checks), str([c for c in checks if c["status"] != "PASS"]))
        ok("valid-project-budget-pass", d["budget_room_free"]["status"] == "PASS", d["budget_room_free"]["message"])
        ok("valid-project-navmesh-pass", d["host_navmesh"]["status"] == "PASS", d["host_navmesh"]["message"])
        ok("valid-project-mesh-pass", d["source_mesh"]["status"] == "PASS", d["source_mesh"]["message"])
        ok("valid-project-markers-pass", d["markers"]["status"] == "PASS", d["markers"]["message"])
        ok("valid-project-gsc-pass", d["gsc_size_estimate"]["status"] == "PASS", d["gsc_size_estimate"]["message"])
        # 2. CLI exit 0 on the valid project, and fast
        t0 = time.time()
        r = run_cli([env["project"], "--kronos", env["kronos"], "--maps-dir", env["maps_dir"],
                     "--probe-dir", env["probe_dir"], "--map-export", env["export_dir"]])
        dt = time.time() - t0
        ok("cli-exit-0", r.returncode == 0, "rc=%d %s" % (r.returncode, r.stdout[-200:]))
        ok("cli-fast-under-1s", dt < 1.0, "%.3fs incl. interpreter start" % dt)
        t0 = time.time()
        PF.preflight(env["project"], **kw)
        ok("preflight-in-process-under-1s", time.time() - t0 < 1.0, "%.3fs" % (time.time() - t0))
        # 3. missing source mesh -> FAIL, exit 1
        env2 = make_env(os.path.join(tmp, "e2"), with_mesh=False)
        kw2 = dict(kronos=env2["kronos"], maps_dir=env2["maps_dir"],
                   probe_dir=env2["probe_dir"], map_export_dir=env2["export_dir"])
        c2 = PF.preflight(env2["project"], **kw2)
        ok("missing-mesh-fail", by_id(c2)["source_mesh"]["status"] == "FAIL", by_id(c2)["source_mesh"]["message"])
        r = run_cli([env2["project"], "--kronos", env2["kronos"], "--maps-dir", env2["maps_dir"],
                     "--probe-dir", env2["probe_dir"], "--map-export", env2["export_dir"]])
        ok("cli-exit-1-missing-mesh", r.returncode == 1, "rc=%d" % r.returncode)
        # 4. room over budget -> FAIL (biggest room > room_free)
        env3 = make_env(os.path.join(tmp, "e3"), nrooms=1, room_size=2048)
        kw3 = dict(kronos=env3["kronos"], maps_dir=env3["maps_dir"],
                   probe_dir=env3["probe_dir"], map_export_dir=env3["export_dir"])
        c3 = PF.preflight(env3["project"], **kw3)
        ok("room-over-budget-fail", by_id(c3)["budget_room_free"]["status"] == "FAIL",
           by_id(c3)["budget_room_free"]["message"])
        # 5. pack over part_max -> FAIL on gsc_size_estimate
        c5 = PF.preflight(env["project"], part_max=150000, **kw)
        ok("pack-over-part-max-fail", by_id(c5)["gsc_size_estimate"]["status"] == "FAIL",
           by_id(c5)["gsc_size_estimate"]["message"])
        # 6. missing host navmesh -> FAIL
        env6 = make_env(os.path.join(tmp, "e6"), with_probe=False)
        kw6 = dict(kronos=env6["kronos"], maps_dir=env6["maps_dir"],
                   probe_dir=env6["probe_dir"], map_export_dir=env6["export_dir"])
        c6 = PF.preflight(env6["project"], **kw6)
        ok("missing-navmesh-fail", by_id(c6)["host_navmesh"]["status"] == "FAIL",
           by_id(c6)["host_navmesh"]["message"])
        # 7. missing markers file (claimed in import.markers) -> FAIL
        env7 = make_env(os.path.join(tmp, "e7"))
        os.remove(env7["markers"])
        kw7 = dict(kronos=env7["kronos"], maps_dir=env7["maps_dir"],
                   probe_dir=env7["probe_dir"], map_export_dir=env7["export_dir"])
        c7 = PF.preflight(env7["project"], **kw7)
        ok("missing-markers-fail", by_id(c7)["markers"]["status"] == "FAIL",
           by_id(c7)["markers"]["message"])
        # 8. bad room bounds -> FAIL
        env8 = make_env(os.path.join(tmp, "e8"))
        p8 = dict(env8["proj"])
        p8["rooms"] = [dict(p8["rooms"][0], bounds={"x0": 100, "x1": 50, "y0": 0, "y1": 256,
                                                    "floor_z": 300.0, "ceiling_z": 0.0})]
        c8 = PF.preflight_project(p8, env8["project"], **dict(
            kronos=env8["kronos"], maps_dir=env8["maps_dir"], probe_dir=env8["probe_dir"],
            map_export_dir=env8["export_dir"]))
        ok("bad-bounds-fail", by_id(c8)["room_bounds"]["status"] == "FAIL",
           by_id(c8)["room_bounds"]["message"])
        # 9. missing project fields -> FAIL
        p9 = {"map": "imp_x"}
        c9 = PF.preflight_project(p9, env["project"], **kw)
        ok("missing-fields-fail", by_id(c9)["project_fields"]["status"] == "FAIL")
        # 10. bad machine pos -> FAIL
        p10 = json.loads(json.dumps(env["proj"]))
        p10["perks"] = [{"id": "p1", "name": "Quick Revive", "pos": [10, 10]}]
        c10 = PF.preflight_project(p10, env["project"], **kw)
        ok("bad-machine-pos-fail", by_id(c10)["machine_positions"]["status"] == "FAIL")
        # 11. door opening an unknown room -> FAIL
        p11 = json.loads(json.dumps(env["proj"]))
        p11["doors"] = [{"id": "d1", "price": 1000, "opens": ["no_such_room"],
                         "trigger": {"center": [1, 2, 3]}}]
        c11 = PF.preflight_project(p11, env["project"], **kw)
        ok("door-unknown-room-fail", by_id(c11)["doors_valid"]["status"] == "FAIL")
        # 12. props exist but none has a model -> WARN, not FAIL
        env12 = make_env(os.path.join(tmp, "e12"), props=2)
        p12 = json.loads(json.dumps(env12["proj"]))
        for pr in p12["props"]:
            pr["bo7_model"] = ""
        with open(env12["project"], "w") as f:
            json.dump(p12, f)
        kw12 = dict(kronos=env12["kronos"], maps_dir=env12["maps_dir"],
                    probe_dir=env12["probe_dir"], map_export_dir=env12["export_dir"])
        c12 = PF.preflight(env12["project"], **kw12)
        ok("no-props-warn-only", by_id(c12)["props_have_models"]["status"] == "WARN"
           and not PF.any_fail(c12), by_id(c12)["props_have_models"]["message"])
        # 13. bad input: missing file / bad JSON -> CLI exit 2
        r = run_cli([os.path.join(tmp, "nope.json")])
        ok("cli-exit-2-missing-file", r.returncode == 2, "rc=%d" % r.returncode)
        bad = os.path.join(tmp, "bad.json")
        with open(bad, "w") as f:
            f.write("{not json")
        r = run_cli([bad])
        ok("cli-exit-2-bad-json", r.returncode == 2, "rc=%d" % r.returncode)
        # 14. --json output parses and carries the summary
        r = run_cli([env["project"], "--kronos", env["kronos"], "--maps-dir", env["maps_dir"],
                     "--probe-dir", env["probe_dir"], "--map-export", env["export_dir"], "--json"])
        rep = json.loads(r.stdout)
        ok("json-report-parses", rep["summary"]["fail"] == 0 and rep["summary"]["pass"] > 0,
           str(rep["summary"]))
        # 15. bundle mode: script cap. Fake Kronos with 64 other scripts -> FAIL.
        kronos_b = os.path.join(tmp, "kronos_b")
        mods = {}
        for i in range(64):
            d = os.path.join(kronos_b, "mods", "mod%02d" % i, "scripts")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "zm_mod%02d.gsc" % i), "w") as f:
                f.write("// x\n")
            mods["mod%02d" % i] = {"enabled": True}
        with open(os.path.join(kronos_b, "mods.json"), "w") as f:
            json.dump(mods, f)
        os.makedirs(os.path.join(kronos_b, "custom_scripts"), exist_ok=True)
        shutil.copytree(env["probe_dir"], os.path.join(kronos_b, "geo_port_probe"))
        env_b = make_env(os.path.join(tmp, "eb"))
        # point the bundle run at the busy kronos (probe dir inside it)
        rep_b = PF.preflight_bundle([env["project"], env_b["project"]],
                                    kronos=kronos_b, maps_dir=env["maps_dir"],
                                    probe_dir=os.path.join(kronos_b, "geo_port_probe"),
                                    map_export_dir=env["export_dir"])
        bd = by_id(rep_b["bundle_checks"])
        # merge d2: one pack at a time (GSC pool) -> the script cap is a PER-PACK check (1 pack + other scripts)
        pc = by_id(rep_b["projects"][0]["checks"])
        ok("bundle-script-cap-fail", pc["script_cap"]["status"] == "FAIL", pc["script_cap"]["message"])
        ok("bundle-gsc-pool-bundle-pass", bd["gsc_pool_bundle"]["status"] == "PASS", bd["gsc_pool_bundle"]["message"])
        ok("bundle-part-budget-pass", bd["bundle_part_budget"]["status"] == "PASS",
           bd["bundle_part_budget"]["message"])
        # 16. bundle mode with a tiny part_max: the pack alone exceeds it -> FAIL before any generation
        rep_c = PF.preflight_bundle([env["project"]], part_max=150000, kronos=env["kronos"],
                                    maps_dir=env["maps_dir"], probe_dir=env["probe_dir"],
                                    map_export_dir=env["export_dir"])
        ok("bundle-part-budget-fail", by_id(rep_c["bundle_checks"])["bundle_part_budget"]["status"] == "FAIL")
        # 17. estimator self-consistency: fixed + per-tile slope matches the module constants
        est, bd2 = PF.estimate_gsc_bytes(env["proj"], 1000)
        expect = (PF.CAL_FIXED_BYTES + PF.CAL_BYTES_PER_TILE * 1000
                  + PF.CAL_BYTES_PER_ROOM * 2 + PF.CAL_BYTES_PER_PROP_ROW * 2
                  + PF.CAL_BYTES_PER_MACHINE_ROW * 2 + PF.CAL_BYTES_PER_ZSPAWN_ROW * 8)
        expect = int(expect * PF.CAL_SOURCE_SCALE)   # merge d2 re-calibration (generator grew 1.21-1.33x)
        ok("estimator-formula", est == expect, "est=%d expect=%d" % (est, expect))
        # 18. measured host base wins over budget.base (host_measured.json)
        env18 = make_env(os.path.join(tmp, "e18"), base=400)
        with open(os.path.join(env18["maps_dir"], "host_measured.json"), "w") as f:
            json.dump({"hosts": {"zm_sat_firefly": {"base": 600}}}, f)
        hb, src = PF._host_base(env18["proj"], {"maps_dir": env18["maps_dir"]})
        ok("host-measured-wins", hb == 600 and src == "host_measured.json", "hb=%s src=%s" % (hb, src))
        # 19. stale probe (marker_done later than time) -> FAIL
        env19 = make_env(os.path.join(tmp, "e19"))
        with open(os.path.join(env19["probe_dir"], "zm_sat_firefly.json"), "w") as f:
            json.dump({"values": {"mapname": "zm_sat_firefly", "result": "PASS probe",
                                  "time": 5, "marker_done": 99, "nav_0": "1"}}, f)
        kw19 = dict(kronos=env19["kronos"], maps_dir=env19["maps_dir"],
                    probe_dir=env19["probe_dir"], map_export_dir=env19["export_dir"])
        c19 = PF.preflight(env19["project"], **kw19)
        ok("stale-probe-fail", by_id(c19)["host_navmesh"]["status"] == "FAIL",
           by_id(c19)["host_navmesh"]["message"])
        # 20. default whole-map OBJ path resolves when import.source is not a mesh file
        env20 = make_env(os.path.join(tmp, "e20"))
        keydir = os.path.join(env20["export_dir"], "harvest", "whole_map")
        os.makedirs(keydir, exist_ok=True)
        with open(os.path.join(keydir, "harvest.obj"), "w") as f:
            f.write("o harvest\n")
        p20 = json.loads(json.dumps(env20["proj"]))
        p20["import"] = {"source": "D:\\exports\\harvest.fbx", "from_project": "harvest"}
        c20 = PF.preflight_project(p20, env20["project"], **dict(
            kronos=env20["kronos"], maps_dir=env20["maps_dir"], probe_dir=env20["probe_dir"],
            map_export_dir=env20["export_dir"]))
        ok("whole-map-obj-resolves", by_id(c20)["source_mesh"]["status"] == "PASS",
           by_id(c20)["source_mesh"]["message"])
        print("ALL TESTS PASSED (%d tests)" % N)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pool_rules():
    """merge d2: the script-size LOAD rule is gsc_pool_check's (4,194,304-byte pool, compiled bytes, first fit,
    8-byte aligned, one pack at a time with the other installed mods)."""
    tmp = tempfile.mkdtemp(prefix="preflight_pool_")
    try:
        ok("pool-constant", PF.POOL_BYTES == 4194304, str(PF.POOL_BYTES))
        ok("pool-align", PF.POOL_ALIGN == 8)
        r = PF.pool_fit_one_pack(PF.POOL_BYTES + 1, None)
        ok("pool-pack-alone-too-big-fails", r["status"] == "FAIL", r["message"])
        r = PF.pool_fit_one_pack(1000000, None)
        ok("pool-pack-alone-fits-no-kronos", r["status"] == "PASS", r["message"])
        if PF._GPC is None:
            print("SKIP pool simulation (gsc_pool_check not importable)")
            return
        k = os.path.join(tmp, "kronos")
        # one 3.5 MB other mod (a .gscc: exact size) + an installed import bundle that must be parked
        os.makedirs(os.path.join(k, "mods", "aaa_big", "scripts"))
        with open(os.path.join(k, "mods", "aaa_big", "scripts", "zm_big.gscc"), "wb") as f:
            f.write(b"x" * 3500000)
        os.makedirs(os.path.join(k, "mods", "blackwing_import_maps", "scripts"))
        with open(os.path.join(k, "mods", "blackwing_import_maps", "scripts", "zm_blackwing_import_maps.gscc"), "wb") as f:
            f.write(b"x" * 3000000)
        r = PF.pool_fit_one_pack(400000, k)
        ok("pool-one-pack-fits-import-bundle-parked", r["status"] == "PASS" and r["other_scripts"] == 1,
           r["message"] + " | " + r["detail"])
        r = PF.pool_fit_one_pack(800000, k)
        ok("pool-one-pack-refused-warns", r["status"] == "WARN" and "REFUSED" in r["message"], r["message"])
        # 8-byte alignment: 3,500,001 rounds up to 3,500,008, so a pack of exactly POOL - 3,500,008 fits, +1 does not
        with open(os.path.join(k, "mods", "aaa_big", "scripts", "zm_big.gscc"), "wb") as f:
            f.write(b"x" * 3500001)
        r = PF.pool_fit_one_pack(PF.POOL_BYTES - 3500008, k)
        ok("pool-aligned-exact-fit", "REFUSED" not in r["message"], r["message"])
        r = PF.pool_fit_one_pack(PF.POOL_BYTES - 3500008 + 1, k)
        ok("pool-aligned-one-byte-over", "REFUSED" in r["message"], r["message"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_pool_rules()
    main()
