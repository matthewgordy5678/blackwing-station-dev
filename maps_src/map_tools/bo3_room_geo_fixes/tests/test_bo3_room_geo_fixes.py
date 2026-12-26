"""Tests for bo3_room_geo_fixes.py + the .patch for bo3_room_to_bo7_geo.py.

Synthetic data only; offline; no BO7, no game assets. Run:
    python3 tests/test_bo3_room_geo_fixes.py
Prints one PASS line per check and a final "N PASS, M FAIL" summary.
Exit code 0 only when every check passes.
"""
import importlib.util
import json
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import bo3_room_geo_fixes as F  # noqa: E402

PASS = 0
FAIL = 0
FAILURES = []


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL += 1
        FAILURES.append(name)
        print("FAIL %s %s" % (name, extra))


def load_patched(stub_dir, scratch=None):
    """Import the patched bo3_room_to_bo7_geo.py with a stub bw_paths."""
    stub = os.path.join(stub_dir, "bw_paths.py")
    with open(stub, "w", encoding="utf-8") as f:
        f.write(
            "import os\n"
            "def map_export(): return r'%s'\n"
            "def bo3_project(): return r'%s'\n"
            "def bo3_tools_root(): return ''\n"
            "def kronos(): return r'%s'\n"
            "def acts(): return ''\n"
            "def workbench(): return r'%s'\n"
            % (stub_dir, stub_dir, stub_dir, stub_dir))
    spec = importlib.util.spec_from_file_location(
        "bo3_patched", os.path.join(ROOT, "scratch_patched_copy.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, stub_dir)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(stub_dir)
    return mod


def synth_grid(seed, W=15, H=12):
    rnd = random.Random(seed)
    grid = []
    for _j in range(H):
        row = []
        for _i in range(W):
            r = rnd.random()
            row.append(None if r < 0.15 else rnd.choice([0.0, 0.0, 0.0, 16.0, 64.0, -32.0, 128.0]))
        grid.append(row)
    return {"grid": grid, "step": 128.0, "corner": (0.0, 0.0), "zref": 50.0}


def _run_patched_checks(tmp, cfg_path, missing, scratch):
    """Import the patched real file with a stub bw_paths and check the fixes
    in the patched code itself (not just in the standalone module)."""
    patched_src = os.path.join(ROOT, "scratch_patched_copy.py")
    with open(patched_src, "w", encoding="utf-8") as f:
        f.write(open(os.path.join(scratch, "bo3_room_to_bo7_geo_patched.py"),
                     encoding="utf-8").read())
    mod = load_patched(tmp, scratch)
    check("patched-imports", hasattr(mod, "fit_footprint_stdlib") and hasattr(mod, "ForgePoolMissingError")
          and hasattr(mod, "load_maps_config") and hasattr(mod, "prepare_hina_input_spec"))
    sg2 = synth_grid(3, 10, 10)
    fp2 = [(-300, -200, 300, 200)]
    r_np = mod._fit_footprint_numpy(sg2, fp2, 24.0)
    r_sl = mod.fit_footprint_stdlib(sg2, fp2, 24.0)
    check("patched-fit-eq", r_np == r_sl)
    sys.modules["numpy"] = None
    try:
        r_fb = mod.fit_footprint(sg2, fp2, 24.0)
    finally:
        del sys.modules["numpy"]
    check("patched-fit-fallback-no-numpy", r_fb == r_sl)
    mod.POOL_LUA = missing
    try:
        mod.forge_loadable("zm_sat_ruby")
        check("patched-forge-named-error", False)
    except mod.ForgePoolMissingError as ex:
        check("patched-forge-named-error", missing in str(ex) and "--no-forge" in str(ex))
    text, n = mod.gen_probe_gsc("zm_sat_ruby", 60, no_forge=True)
    check("patched-probe-no-forge", n == 0 and "--no-forge" in text and "gpb_" in text)
    mod.PROVEN_DIRS = [os.path.join(tmp, "no_forge_dir"), os.path.join(tmp, "no_phantom_dir")]
    mod._PROVEN = None
    gsc_path = os.path.join(tmp, "t.gsc")
    with open(gsc_path, "w", encoding="utf-8") as f:
        f.write("foo()\n{\n    p = getplayers();\n}\n")
    unk, banned, audit = mod.builtin_audit(gsc_path)
    check("patched-audit-skipped", audit["status"] == "skipped" and unk == [] and banned == [])
    check("patched-maps-config", mod.MAPS["blackwing"][2] == "zm_sat_ruby"
          and mod.MAP_HOST_STATUS["blackwing"] == "provisional"
          and "PROVISIONAL" in mod.host_label("zm_sat_ruby", "provisional"))
    mod.load_maps_config(cfg_path)
    check("patched-maps-config-loads", "kino" in mod.MAPS and mod.MAPS["kino"][2] == "zm_sat_ruby"
          and mod.resolve_map("zm_kino_der_toten") == "kino")
    check("patched-hina-spec", mod.prepare_hina_input_spec()["status"] == "missing_from_repo")
    os.remove(patched_src)



def main():
    tmp = tempfile.mkdtemp(prefix="bw_geo_fixes_test_")

    # ---- fix 1: maps/hosts ----
    maps, aliases = F.load_maps_config()
    check("maps-defaults-3", set(maps) == {"blackwing", "mustafar", "harvest"})
    check("maps-defaults-provisional", all(v["host_status"] == "provisional" for v in maps.values()))
    check("maps-default-hosts", (maps["blackwing"]["host"], maps["mustafar"]["host"], maps["harvest"]["host"])
          == ("zm_sat_ruby", "zm_sat_hornet", "zm_sat_firefly"))
    lbl = F.host_label("zm_sat_ruby", "provisional")
    check("host-label-provisional", "PROVISIONAL" in lbl and "not probe-verified" in lbl
          and "zm_sat_ruby" in lbl)
    check("host-label-verified-differs", F.host_label("zm_sat_ruby", "verified") != lbl
          and "verified" in F.host_label("zm_sat_ruby", "verified"))
    e = F.map_host_entry("blackwing")
    check("host-entry", e["host"] == "zm_sat_ruby" and e["host_status"] == "provisional"
          and e["host_display"] == "Astra Malorum" and "PROVISIONAL" in e["host_label"])
    check("resolve-alias", F.resolve_map("zm_harvest_feast") == "harvest")
    try:
        F.resolve_map("nope")
        check("resolve-unknown-raises", False)
    except ValueError as ex:
        check("resolve-unknown-raises", "unknown map" in str(ex))

    cfg = {"maps": {
        "kino": {"map_file": "zm_kino.map", "export_dir": "kino", "host": "zm_sat_ruby",
                 "aliases": ["zm_kino_der_toten"]},
        "origins": ["zm_origins.map", "origins", "zm_sat_firefly"],
        "harvest": {"map_file": "zm_harvest_feast.map", "export_dir": "harvest",
                    "host": "zm_sat_firefly", "host_status": "verified"}},
        "aliases": {"outbreak2": "blackwing"}}
    cfg_path = os.path.join(tmp, "maps.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    maps2, aliases2 = F.load_maps_config(cfg_path)
    check("config-adds-kino-origins", "kino" in maps2 and "origins" in maps2
          and maps2["kino"]["host"] == "zm_sat_ruby" and maps2["origins"]["host_status"] == "provisional")
    check("config-override-verified", maps2["harvest"]["host_status"] == "verified")
    check("config-aliases", F.resolve_map("zm_kino_der_toten", maps2, aliases2) == "kino"
          and F.resolve_map("outbreak2", maps2, aliases2) == "blackwing")
    check("config-defaults-kept", maps2["blackwing"]["host"] == "zm_sat_ruby"
          and maps2["mustafar"]["host"] == "zm_sat_hornet")
    for bad, name in [
            ({"maps": {"x": {"map_file": "a.map", "export_dir": "x", "host": "h",
                             "host_status": "maybe"}}}, "config-bad-status"),
            ({"maps": {}, "aliases": {"a": "nope"}}, "config-bad-alias-target"),
            ({"maps": {"x": {"map_file": "a.map"}}}, "config-missing-field"),
            ({"maps": {"x": ["only-one"]}}, "config-bad-list-form")]:
        try:
            F.load_maps_config(raw=bad)
            check(name, False)
        except ValueError:
            check(name, True)
    plan = F.annotate_geo_plan({"map": "mustafar"}, "mustafar")
    check("annotate-plan", plan["host_map"] == "zm_sat_hornet" and plan["host_status"] == "provisional"
          and "PROVISIONAL" in plan["host_label"] and "host_note" in plan)

    # ---- fix 2: fit_footprint stdlib == numpy ----
    grids = [synth_grid(1), synth_grid(7, 9, 9), synth_grid(42, 20, 8)]
    footprints = [[(-200, -200, 200, 200)], [(-500, -100, 300, 400), (0, 0, 128, 128)],
                  [(-2000, -2000, 2000, 2000)]]
    n_eq = 0
    for gi, sg in enumerate(grids):
        for fi, fp in enumerate(footprints):
            for tol in (8.0, 24.0):
                rn, _bn = F.fit_footprint(sg, fp, tol, backend="numpy")
                rs, _bs = F.fit_footprint(sg, fp, tol, backend="stdlib")
                n_eq += (rn == rs)
                if rn != rs:
                    print("  mismatch grid %d fp %d tol %s:\n   numpy=%s\n   stdlib=%s" % (gi, fi, tol, rn, rs))
    check("fit-numpy-eq-stdlib-18-cases", n_eq == 18, "equal %d/18" % n_eq)
    sg_flat = {"grid": [[0.0] * 5 for _ in range(5)], "step": 128.0, "corner": (0.0, 0.0), "zref": 0.0}
    rn, _ = F.fit_footprint(sg_flat, [(-100, -100, 100, 100)], 8.0, backend="numpy")
    rs, _ = F.fit_footprint(sg_flat, [(-100, -100, 100, 100)], 8.0, backend="stdlib")
    check("fit-flat-grid", rn == rs and rn["fraction"] == 1.0 and rn["on_flat_navmesh"] == rn["samples"])
    check("fit-empty-rooms-none",
          F.fit_footprint(sg_flat, [], 8.0, backend="numpy")[0] is None
          and F.fit_footprint(sg_flat, [], 8.0, backend="stdlib")[0] is None)
    # numpy hidden: subprocess blocks the numpy import; auto must fall back and match stdlib
    sub = subprocess.run([sys.executable, "-c",
                          "import sys; sys.path.insert(0, %r); import bo3_room_geo_fixes as F; "
                          "sg={'grid': [[0.0, None, 64.0],[0.0,0.0,0.0],[None,0.0,0.0]], 'step':128.0,"
                          "'corner':(0.0,0.0),'zref':0.0}; "
                          "exp,_=F.fit_footprint(sg,[(-100,-100,100,100)],8.0,backend='stdlib'); "
                          "sys.modules['numpy']=None; "
                          "got,be=F.fit_footprint(sg,[(-100,-100,100,100)],8.0); "
                          "print('BACKEND',be); assert be=='stdlib' and got==exp, (be,got,exp); print('NUMPY-HIDDEN-OK')"
                          % ROOT], capture_output=True, text=True)
    check("fit-numpy-hidden-fallback", sub.returncode == 0 and "NUMPY-HIDDEN-OK" in sub.stdout,
          (sub.stdout + sub.stderr)[-500:])

    # ---- fix 3: builtin audit SKIPPED, never a failure ----
    gsc = "foo()\n{\n    level.x = getplayers();\n    wait(1);\n}\n"
    aud = F.audit_builtins(gsc, [os.path.join(tmp, "no_such_forge"), os.path.join(tmp, "no_such_phantom")])
    check("audit-skipped-no-mods", aud["status"] == "skipped" and aud["unknown"] == []
          and aud["proven_files"] == 0 and "not installed" in aud["reason"])
    check("audit-skipped-compile-passes", F.compile_decision(0, aud) is True)
    aud_b = F.audit_builtins("x = physicstrace(a, b);\n", [os.path.join(tmp, "no_such")])
    check("audit-skipped-banned-still-reported", aud_b["status"] == "skipped"
          and aud_b["banned"] == ["physicstrace"] and F.compile_decision(0, aud_b) is False)
    check("audit-skipped-getzero-fails", F.compile_decision(3, aud) is False)
    proven = os.path.join(tmp, "forge_tool", "scripts")
    os.makedirs(proven)
    with open(os.path.join(proven, "a.gsc"), "w", encoding="utf-8") as f:
        f.write("bar()\n{\n    p = getplayers();\n    p[0] setorigin((0, 0, 0));\n}\n")
    aud_ok = F.audit_builtins("foo()\n{\n    p = getplayers();\n}\n", [proven])
    check("audit-ok-with-proven", aud_ok["status"] == "ok" and aud_ok["unknown"] == []
          and aud_ok["proven_files"] == 1)
    aud_bad = F.audit_builtins("foo()\n{\n    p = madeup_builtin_xyz();\n}\n", [proven])
    check("audit-fail-unknown-kept", aud_bad["status"] == "fail"
          and aud_bad["unknown"] == ["madeup_builtin_xyz"]
          and F.compile_decision(0, aud_bad) is False)

    # ---- fix 4: Forge pool Lua ----
    missing = os.path.join(tmp, "kronos", "mods", "forge_tool", "lua", "zm_builder_models_post.lua")
    try:
        F.forge_loadable("zm_sat_ruby", missing)
        check("forge-missing-named-error", False)
    except F.ForgePoolMissingError as ex:
        check("forge-missing-named-error", isinstance(ex, FileNotFoundError) and missing in str(ex)
              and "--no-forge" in str(ex))
    pool = os.path.join(tmp, "pool.lua")
    # pool lines: index 0 = a wall prop, 1 = a floor prop, 2 = a non-wall prop.
    # Real Forge format has the 3rd field UNQUOTED: {"name","key",0,"code"}.
    # Code chars are base-62 digits over "0-9a-zA-Z" (so '0' = 0, '1' = 1, 'A' = 36):
    # idx = b[c0]*3844 + b[c1]*62 + b[c2], so "000" -> 0 (wall_prop_a),
    # "001" -> 1 (floor_panel_b), "002" -> 2 (zombie_model_c).
    with open(pool, "w", encoding="utf-8") as f:
        f.write('pool=[==[\nwall_prop_a\nfloor_panel_b\nzombie_model_c\n]==]\n'
                '{"Every mode","",0,"000"}\n'
                '{"Zombies: zm_sat_ruby","",0,"001"}\n'
                '{"Zombies: zm_sat_firefly","",0,"002"}\n')
    got = F.forge_loadable("zm_sat_ruby", pool)
    check("forge-loads-pool", got == {"wall_prop_a", "floor_panel_b"})
    try:
        F.forge_loadable("zm_sat_nope", pool)
        check("forge-unknown-map", False)
    except ValueError as ex:
        check("forge-unknown-map", "Forge knows" in str(ex) and "zm_sat_ruby" in str(ex))
    plan_nf = F.gen_probe_plan("zm_sat_ruby", 60, pool_lua_path=missing, no_forge=True)
    check("probe-no-forge", plan_nf["status"] == "partial_no_forge" and plan_nf["model_count"] == 0
          and any("Forge" in s and "--no-forge" in s for s in plan_nf["skipped"]))
    plan_ok = F.gen_probe_plan("zm_sat_ruby", 60, pool_lua_path=pool)
    check("probe-plan-ok", plan_ok["status"] == "ok" and plan_ok["model_names"] == ["floor_panel_b", "wall_prop_a"]
          and plan_ok["model_count"] == 2)
    try:
        F.gen_probe_plan("zm_sat_ruby", 60)
        check("probe-plan-needs-pool-or-noforge", False)
    except ValueError:
        check("probe-plan-needs-pool-or-noforge", True)

    # ---- fix 5: prepare_hina spec (derived only) ----
    spec = F.prepare_hina_input_spec()
    check("hina-spec-missing", spec["status"] == "missing_from_repo")
    check("hina-spec-derived-label", "DERIVED FROM CALL SITES ONLY" in spec["status_label"])
    check("hina-spec-location", spec["expected_location"].startswith("tools_src/tools/prepare_hina_input.py"))
    check("hina-spec-interface", "project_key" in spec["expected_interface"]["inputs"]
          and "host" in spec["expected_interface"]["inputs"]
          and "same_stem_pair_candidates" in spec["expected_interface"]["outputs"]["return_keys_known_from_call_site"])
    check("hina-spec-no-invention", len(spec["not_known_do_not_invent"]) >= 3
          and "implementation" in " ".join(spec["not_known_do_not_invent"]).lower())

    # ---- patched file: imports with stub bw_paths, behaves fixed ----
    _scratch = os.environ.get("BO3_GEO_SCRATCH", os.path.join(ROOT, "scratch_repo"))
    _have = (os.path.isfile(os.path.join(_scratch, "bo3_room_to_bo7_geo.py"))
             and os.path.isfile(os.path.join(_scratch, "bo3_room_to_bo7_geo_patched.py")))
    if _have:
        _run_patched_checks(tmp, cfg_path, missing, _scratch)
    else:
        print("SKIP patched-file checks (no scratch copies; set BO3_GEO_SCRATCH)")


    # ---- patch file applies cleanly + CLI smoke ----
    patch_path = os.path.join(ROOT, "patches", "bo3_room_to_bo7_geo_fixes.patch")
    _orig = os.path.join(_scratch, "bo3_room_to_bo7_geo.py") if "_scratch" in dir() else None
    if os.path.isfile(patch_path) and _orig and os.path.isfile(_orig):
        work = os.path.join(tmp, "patchtest")
        os.makedirs(work)
        import shutil
        target_dir = os.path.join(work, "tools_src", "tools")
        os.makedirs(target_dir)
        shutil.copy(_orig, os.path.join(target_dir, "bo3_room_to_bo7_geo.py"))
        r = subprocess.run(["patch", "-p1", "--dry-run", "-i", patch_path],
                           cwd=work, capture_output=True, text=True)
        check("patch-dry-run", r.returncode == 0, r.stdout + r.stderr)
        r2 = subprocess.run(["patch", "-p1", "-i", patch_path], cwd=work, capture_output=True, text=True)
        applied = os.path.join(target_dir, "bo3_room_to_bo7_geo.py")
        same = (r2.returncode == 0 and open(applied, encoding="utf-8").read()
                == open(os.path.join(_scratch, "bo3_room_to_bo7_geo_patched.py"),
                        encoding="utf-8").read())
        check("patch-applies-to-patched-copy", same, r2.stdout + r2.stderr)
        r3 = subprocess.run([sys.executable, "-m", "py_compile", applied], capture_output=True, text=True)
        check("patch-applied-compiles", r3.returncode == 0, r3.stderr)
    else:
        print("SKIP patch-apply checks (patch file or scratch original missing)")
    for argv, name in [(["maps"], "cli-maps"), (["hina-spec"], "cli-hina-spec"),
                       (["probe-plan", "--bo7map", "zm_sat_ruby", "--no-forge"], "cli-probe-no-forge")]:
        r = subprocess.run([sys.executable, os.path.join(ROOT, "bo3_room_geo_fixes.py")] + argv,
                           capture_output=True, text=True)
        check(name, r.returncode == 0 and r.stdout.strip() != "", r.stderr[-300:])

    print("\n%d PASS, %d FAIL" % (PASS, FAIL))
    if FAILURES:
        print("failures: %s" % ", ".join(FAILURES))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
