#!/usr/bin/env python3
"""test_harvest_reexport.py - test suite for the Harvest re-export helper.

Builds synthetic Harvest-like bundles (make_fake_harvest.py: known tri
counts, a flipped surface, degenerate tris -- NO real Harvest data, NO
game art), assembles the REAL repo converter + the REAL fix modules
from the sibling zips, runs the helper end to end, and checks the
summary report it produces. Runs the helper twice to prove idempotence
/ no source mutation (source SHA-256 unchanged).

Repo files are fetched READ-ONLY from the public dev repo via raw
GitHub URLs into tests/_scratch (deleted after a passing run; kept on
failure for debugging). The sibling zips are read from
~/workspace/blackwing/*.zip. No repo file is edited, nothing is pushed.

  python3 tests/test_harvest_reexport.py [--keep-scratch]

Exit 0 + "ALL TESTS PASSED" only when every check passes.
"""

import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HELPER = os.path.join(ROOT, "harvest_reexport.py")
SCRATCH = os.path.join(HERE, "_scratch")
BLACKWING = os.path.join(os.path.expanduser("~"), "workspace", "blackwing")
REPO_RAW = ("https://raw.githubusercontent.com/matthewgordy5678/"
            "blackwing-station-dev/main/tools_src/tools/%s")

CHECKS = {"pass": 0, "fail": 0, "skip": 0}
FAILURES = []


def check(name, cond, detail=""):
    if cond:
        CHECKS["pass"] += 1
        print("PASS  %s" % name)
    else:
        CHECKS["fail"] += 1
        FAILURES.append(name)
        print("FAIL  %s  %s" % (name, detail))


def skip(name, reason):
    CHECKS["skip"] += 1
    print("SKIP  %s  (%s)" % (name, reason))


def run(argv, cwd=None):
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                          timeout=1200)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def fetch_repo_file(name, dest):
    url = REPO_RAW % name
    req = urllib.request.Request(url, headers={"User-Agent": "blackwing-test"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    with open(dest, "wb") as f:
        f.write(data)
    return dest


def unzip_member(zip_path, member, dest):
    with zipfile.ZipFile(zip_path) as z:
        data = z.read(member)
    with open(dest, "wb") as f:
        f.write(data)
    return dest


def build_tools_dirs():
    """Assemble tools_patched/ and tools_plain/ under _scratch.

    Patched: real converter + lod0/winding/pow2 patches applied in a
    staging tree (patch -p1), deep checker + winding patch, bundle
    checker + deep patch, lod-uv checker + lods patch, plus the three
    companion modules copied in flat. Plain: the same files unpatched,
    no companion modules (graceful-degradation path).
    Returns (patched_dir, plain_dir) or (None, None) if the fetch failed.
    """
    stage = os.path.join(SCRATCH, "stage")
    patched = os.path.join(SCRATCH, "tools_patched")
    plain = os.path.join(SCRATCH, "tools_plain")
    for d in (stage, patched, plain):
        os.makedirs(d, exist_ok=True)
    try:
        # --- fetch pristine repo files (read-only) ---
        conv = fetch_repo_file("model_convert.py",
                               os.path.join(stage, "model_convert.py"))
        chk = fetch_repo_file("model_bundle_check.py",
                              os.path.join(stage, "model_bundle_check.py"))
        luv = fetch_repo_file("check_model_lod_uv.py",
                              os.path.join(stage, "check_model_lod_uv.py"))
        # model_convert_fix.py is an already-merged repo module (upgrade
        # #5), not one of the patches under test: it belongs in BOTH
        # tools dirs, like on the real PC. Without it the converter
        # declares the NOG DDS "uncompressed A8R8G8B8" while the deep
        # checker reads the header as "uncompressed" -- a label mismatch
        # the deep checker rightly flags as bad. With it, encode_dds()
        # re-verifies the written file and declares the true format.
        mcf = fetch_repo_file("model_convert_fix.py",
                              os.path.join(stage, "model_convert_fix.py"))
        # --- companion modules + deep checker from the sibling zips ---
        deep = unzip_member(os.path.join(BLACKWING, "model_bundle_deep_check.zip"),
                            "model_bundle_deep_check.py",
                            os.path.join(stage, "model_bundle_deep_check.py"))
        lod0 = unzip_member(os.path.join(BLACKWING, "lod0_dedup.zip"),
                            "lod0_dedup/lod0_dedup.py",
                            os.path.join(stage, "lod0_dedup.py"))
        wind = unzip_member(os.path.join(BLACKWING, "winding_check.zip"),
                            "winding_check/winding_check.py",
                            os.path.join(stage, "winding_check.py"))
        pow2 = unzip_member(os.path.join(BLACKWING, "texture_pow2_mips.zip"),
                            "texture_pow2_mips/texture_pow2_mips.py",
                            os.path.join(stage, "texture_pow2_mips.py"))
    except Exception as e:  # noqa: BLE001 - network/zip problems skip converter tests
        print("could not assemble tools dirs: %s" % e)
        return None, None

    # --- plain dir: pristine files, no patches, no companions ---
    # (model_convert_fix.py IS included: it is an already-merged repo
    # module, not a patch under test -- see the fetch comment above.)
    for src in (conv, chk, luv, deep, mcf):
        shutil.copy2(src, plain)

    # --- staging tree with the paths the patches expect ---
    tree = os.path.join(stage, "tree")
    os.makedirs(os.path.join(tree, "tools_src", "tools"), exist_ok=True)
    os.makedirs(os.path.join(tree, "tools"), exist_ok=True)
    shutil.copy2(conv, os.path.join(tree, "tools_src", "tools", "model_convert.py"))
    shutil.copy2(deep, os.path.join(tree, "tools_src", "tools", "model_bundle_deep_check.py"))
    shutil.copy2(chk, os.path.join(tree, "tools", "model_bundle_check.py"))
    shutil.copy2(luv, os.path.join(tree, "tools", "check_model_lod_uv.py"))
    # --- converter patches. KNOWN CONFLICT (found by this suite):
    # lod0_dedup + winding_check both touch the SAME two spots in
    # model_convert.py -- the convert_room() return dict and the
    # convert() per-room log line -- so neither application order works
    # cleanly: lod0-first breaks winding hunks #6/#7, winding-first
    # breaks lod0 hunks #4/#5. Apply winding first (clean), then lod0
    # (2 hunks fail), then hand-merge exactly those two hunks below
    # (combined: both keys in the return dict, both suffixes on the
    # log line). This is TEST-ONLY scaffolding; main-pc Claude must do
    # the same hand-merge when merging the real patches (see
    # INTEGRATION.md). The hand-merge is asserted, not assumed.
    converter_patches = [
        (os.path.join(BLACKWING, "winding_check.zip"),
         "winding_check/patches/model_convert.source_audit.patch", True),
        (os.path.join(BLACKWING, "lod0_dedup.zip"),
         "lod0_dedup/patches/model_convert.lod0_dedup.patch", False),
        (os.path.join(BLACKWING, "texture_pow2_mips.zip"),
         "texture_pow2_mips/patches/model_convert.pow2_mips.patch", True),
    ]
    for zip_path, member, must_apply_clean in converter_patches:
        with zipfile.ZipFile(zip_path) as z:
            ppath = os.path.join(stage, os.path.basename(member))
            with open(ppath, "wb") as f:
                f.write(z.read(member))
        rc, out, err = run(["patch", "-p1", "--binary", "-i", ppath],
                           cwd=tree)
        if must_apply_clean and rc != 0:
            print("patch FAILED (must apply clean): %s\n%s\n%s"
                  % (member, out, err))
            return None, None
        print("patch %s: rc=%s" % (member, rc))
    conv_path = os.path.join(tree, "tools_src", "tools", "model_convert.py")
    _hand_merge_lod0_winding(conv_path)
    other_patches = [
        (os.path.join(BLACKWING, "winding_check.zip"),
         "winding_check/patches/model_bundle_deep_check.winding.patch"),
        (os.path.join(BLACKWING, "model_bundle_deep_check.zip"),
         "patches/model_bundle_check.deep.patch"),
        (os.path.join(BLACKWING, "model_bundle_deep_check.zip"),
         "patches/check_model_lod_uv.lods.patch"),
    ]
    for zip_path, member in other_patches:
        with zipfile.ZipFile(zip_path) as z:
            ppath = os.path.join(stage, os.path.basename(member))
            with open(ppath, "wb") as f:
                f.write(z.read(member))
        rc, out, err = _apply_patch(ppath, tree)
        if rc != 0:
            print("patch FAILED: %s\n%s\n%s" % (member, out, err))
            return None, None
    print("patches applied (with the documented lod0/winding hand-merge)")
    for src, name in (
            (os.path.join(tree, "tools_src", "tools", "model_convert.py"), "model_convert.py"),
            (os.path.join(tree, "tools_src", "tools", "model_bundle_deep_check.py"),
             "model_bundle_deep_check.py"),
            (os.path.join(tree, "tools", "model_bundle_check.py"), "model_bundle_check.py"),
            (os.path.join(tree, "tools", "check_model_lod_uv.py"), "check_model_lod_uv.py")):
        shutil.copy2(src, os.path.join(patched, name))
    for src in (lod0, wind, pow2, mcf):
        shutil.copy2(src, patched)
    return patched, plain


def _apply_patch(ppath, cwd):
    """Apply one patch; if it fails on line endings, retry once with the
    patch file's line endings flipped (some patches were generated
    against a CRLF copy of a file GitHub serves as LF)."""
    rc, out, err = run(["patch", "-p1", "--binary", "-i", ppath], cwd=cwd)
    if rc == 0:
        return rc, out, err
    with open(ppath, "rb") as f:
        data = f.read()
    flipped = data.replace(b"\r\n", b"\n") if b"\r\n" in data \
        else data.replace(b"\n", b"\r\n")
    with open(ppath, "wb") as f:
        f.write(flipped)
    return run(["patch", "-p1", "--binary", "-i", ppath], cwd=cwd)


def _hand_merge_lod0_winding(conv_path):
    """Apply lod0_dedup hunks #4/#5 that conflict with the winding patch.

    After winding-first + lod0 (partial), the file has the winding
    version of the convert_room() return dict and the convert() log
    line, but is missing the lod0 additions to both. Add them, with
    exact-string assertions so a drift fails loudly instead of
    silently producing a half-merged converter.
    """
    with open(conv_path, encoding="utf-8") as f:
        src = f.read()
    old_ret = ('            "uv_problems": sum(1 for s in lod_rows[0]["surfaces"] '
               'if not s["uv_check"]["ok"]),\n'
               '            "winding_disagree": sum(w["disagree"] for w in '
               'winding_by_mname.values())}')
    new_ret = ('            "lod0_dedup": _lod0_dedup,\n'
               '            "uv_problems": sum(1 for s in lod_rows[0]["surfaces"] '
               'if not s["uv_check"]["ok"]),\n'
               '            "winding_disagree": sum(w["disagree"] for w in '
               'winding_by_mname.values())}')
    assert src.count(old_ret) == 1, "hand-merge anchor (return dict) not found once"
    src = src.replace(old_ret, new_ret)
    old_log = ('            log("  %-22s LOD tris %s  surfaces %d  materials %d  '
               'collision boxes %d%s%s" % (\n'
               '                r["room"], "/".join(str(t) for t, _v in r["lods"]), '
               'r["surfaces"], r["materials"], r["collision_boxes"],\n'
               '                "  UV problems %d" % r["uv_problems"] if '
               'r["uv_problems"] else "",\n'
               '                "  WINDING disagrees %d" % r["winding_disagree"] '
               'if r["winding_disagree"] else ""))')
    new_log = ('            _dd = r.get("lod0_dedup") or {}\n'
               '            log("  %-22s LOD tris %s  surfaces %d  materials %d  '
               'collision boxes %d%s%s%s" % (\n'
               '                r["room"], "/".join(str(t) for t, _v in r["lods"]), '
               'r["surfaces"], r["materials"], r["collision_boxes"],\n'
               '                "  UV problems %d" % r["uv_problems"] if '
               'r["uv_problems"] else "",\n'
               '                "  LOD0 dropped %d (%d degenerate, %d duplicate)" % (\n'
               '                    _dd.get("dropped", 0), _dd.get("degenerate", 0), '
               '_dd.get("duplicate", 0))\n'
               '                if _dd.get("dropped") else "",\n'
               '                "  WINDING disagrees %d" % r["winding_disagree"] '
               'if r["winding_disagree"] else ""))')
    assert src.count(old_log) == 1, "hand-merge anchor (log line) not found once"
    src = src.replace(old_log, new_log)
    with open(conv_path, "w", encoding="utf-8") as f:
        f.write(src)
    import py_compile
    py_compile.compile(conv_path, doraise=True)
    print("hand-merged lod0 hunks #4/#5 onto the winding-patched converter "
          "(both keys in return dict, both suffixes on the log line)")


def load_report(out_dir):
    with open(os.path.join(out_dir, "harvest_reexport_report.json"),
              encoding="utf-8") as f:
        return json.load(f)


def model_row(report, room):
    for r in report["models"]:
        if r["room"] == room:
            return r
    return None


def main():
    keep = "--keep-scratch" in sys.argv
    sys.path.insert(0, HERE)
    sys.path.insert(0, ROOT)
    import make_fake_harvest as MFH
    import harvest_reexport as HR

    if os.path.isdir(SCRATCH):
        shutil.rmtree(SCRATCH)
    os.makedirs(SCRATCH, exist_ok=True)

    # ---- 1. synthetic bundles -------------------------------------------
    bundle = MFH.make_fake_harvest(os.path.join(SCRATCH, "fake_harvest"))
    inv_bundle = MFH.make_inverted_bundle(os.path.join(SCRATCH, "fake_harvest_inverted"))
    check("fake bundle manifest exists",
          os.path.isfile(os.path.join(bundle, "manifest.json")))
    check("fake inverted bundle manifest exists",
          os.path.isfile(os.path.join(inv_bundle, "manifest.json")))

    # ---- 2. pure-function checks (no tools needed) ----------------------
    hall_obj = os.path.join(bundle, "rooms", "harvest_hall", "harvest_hall.obj")
    barn_obj = os.path.join(bundle, "rooms", "harvest_barn", "harvest_barn.obj")
    silo_obj = os.path.join(bundle, "rooms", "harvest_silo", "harvest_silo.obj")
    inv_obj = os.path.join(inv_bundle, "rooms", "harvest_inverted",
                           "harvest_inverted.obj")
    hall = HR.obj_tri_stats(hall_obj)
    check("hall OBJ tris_in == 206 (200 iron + 2 wood + 4 defects)",
          hall["totals"]["tris_in"] == 206, str(hall["totals"]))
    check("hall predicted dropped == 4 (2 degenerate, 2 duplicate incl. "
          "1 reversed -- same counting as lod0_dedup.clean_surface)",
          hall["totals"]["dropped"] == 4
          and hall["totals"]["degenerate"] == 2
          and hall["totals"]["duplicate"] == 2
          and hall["totals"]["duplicate_reversed"] == 1, str(hall["totals"]))
    check("hall predicted LOD0 out == 202",
          hall["totals"]["tris_out"] == 202, str(hall["totals"]))
    barn = HR.obj_tri_stats(barn_obj)
    check("barn OBJ tris_in == 26, dropped 0",
          barn["totals"]["tris_in"] == 26 and barn["totals"]["dropped"] == 0,
          str(barn["totals"]))
    silo = HR.obj_tri_stats(silo_obj)
    check("silo OBJ tris_in == 4, dropped 0",
          silo["totals"]["tris_in"] == 4 and silo["totals"]["dropped"] == 0,
          str(silo["totals"]))
    bw = HR.obj_winding(barn_obj)
    check("barn iron winding MIXED, 1 disagree of 24 (4.17%)",
          bw["iron"]["verdict"] == "mixed" and bw["iron"]["disagree"] == 1
          and bw["iron"]["decidable"] == 24
          and abs(bw["iron"]["disagree_pct"] - 4.17) < 0.01, str(bw))
    check("barn wood winding consistent",
          bw["wood"]["verdict"] == "consistent", str(bw))
    hw = HR.obj_winding(hall_obj)
    check("hall winding MIXED on iron: the reversed-duplicate defect tri "
          "disagrees (1 of 202, 0.5% -- a warning, not bad); 2 undecided "
          "are the degenerate tris",
          hw["iron"]["verdict"] == "mixed" and hw["iron"]["disagree"] == 1
          and hw["iron"]["undecided"] == 2 and hw["iron"]["bad"] is False,
          str(hw))
    iw = HR.obj_winding(inv_obj)
    check("inverted bundle winding INVERTED, 8/8 disagree",
          iw["iron"]["verdict"] == "inverted" and iw["iron"]["disagree"] == 8,
          str(iw))
    h1 = HR.sha256_tree(bundle)
    h2 = HR.sha256_tree(bundle)
    check("sha256_tree is stable across two reads", h1 == h2)

    # ---- 3. assemble real tools -----------------------------------------
    patched, plain = build_tools_dirs()
    if patched is None:
        skip("converter end-to-end tests (tools assembly failed)", "no network or zip")
        print("\n%d PASS, %d FAIL, %d SKIP" %
              (CHECKS["pass"], CHECKS["fail"], CHECKS["skip"]))
        return 1 if CHECKS["fail"] else 0

    # ---- 4. check mode ---------------------------------------------------
    rc, out, _err = run([sys.executable, HELPER, "check",
                         "--bundle", bundle, "--tools", patched])
    check("check mode exit 0 with patched tools", rc == 0, out[-500:])
    probe = HR.probe_tools(patched, sys.executable)
    check("probe finds lod0_dedup present", probe["fixes"]["lod0_dedup"]["present"])
    check("probe finds winding_check present", probe["fixes"]["winding_check"]["present"])
    check("probe finds --pow2 flag", probe["fixes"]["pow2_flag"]["present"])
    check("probe finds --mips flag", probe["fixes"]["mips_flag"]["present"])
    check("probe finds deep checker present", probe["fixes"]["deep_check"]["present"])
    check("probe reports LOD1-3 dedup sibling MISSING (not landed yet)",
          not probe["siblings"]["lod123_dedup"]["present"])
    check("probe reports winding-fix sibling MISSING (not landed yet)",
          not probe["siblings"]["winding_fix"]["present"])
    empty_tools = os.path.join(SCRATCH, "tools_empty")
    os.makedirs(empty_tools, exist_ok=True)
    rc, _o, _e = run([sys.executable, HELPER, "check",
                      "--bundle", bundle, "--tools", empty_tools])
    check("check mode fails (exit 1) with an empty tools dir", rc != 0)

    # ---- 5. BEFORE baseline: convert once with PLAIN tools --------------
    # (simulates the old bundles already sitting in bundle/bw_models)
    rc, out, err = run([sys.executable, os.path.join(plain, "model_convert.py"),
                        "convert", bundle, "--lods", "1,0.5"])
    check("plain converter builds the BEFORE baseline", rc == 0,
          (out + err)[-500:])
    check("BEFORE bw_models/index.json exists",
          os.path.isfile(os.path.join(bundle, "bw_models", "index.json")))
    hashes_before_run_a = HR.sha256_tree(bundle)

    # ---- 6. run A: patched tools, full pipeline --------------------------
    # NOTE: --no-dds here. With default DDS on, this Linux VM's Pillow
    # 10.2 writes every DDS uncompressed while the converter declares
    # MCF's verbose format ("uncompressed A8R8G8B8"), which the deep
    # checker reads as "uncompressed" -- a real cross-tool label
    # mismatch, exercised separately in run A2 below. --no-dds keeps
    # run A a clean test of the geometry fixes (dedup / winding /
    # pow2 / mips / deep geometry checks).
    out_a = os.path.join(SCRATCH, "out_a")
    rc, out, _err = run([sys.executable, HELPER, "run",
                         "--bundle", bundle, "--tools", patched,
                         "--out", out_a, "--lods", "1,0.5",
                         "--pow2", "nearest", "--mips", "--no-dds"])
    print("--- run A output tail ---")
    print("\n".join((out or "").splitlines()[-15:]))
    check("run A exit 0 (PASS WITH DECISIONS: barn mixed is a decision, not a failure)",
          rc == 0, "exit %s" % rc)
    rep_a = load_report(out_a)
    check("run A verdict is PASS WITH DECISIONS",
          rep_a["verdict"] == "PASS WITH DECISIONS", rep_a["verdict"])
    check("run A source SHA-256 UNCHANGED",
          rep_a["source_unchanged"] is True)
    check("run A deep exit 0 on the new output",
          rep_a["after"]["deep_exit"] == 0, str(rep_a["after"].get("deep_bad")))
    check("run A LOD0 zero-area true",
          rep_a["after"]["lod0_zero_area"] is True)
    check("run A pow2_mode nearest recorded in new index.json",
          rep_a["after"]["pow2_mode"] == "nearest",
          str(rep_a["after"].get("pow2_mode")))
    check("run A mips true recorded in new index.json",
          rep_a["after"]["mips"] is True, str(rep_a["after"].get("mips")))
    check("run A no converter flags missing",
          rep_a["convert"]["flags_missing"] == [],
          str(rep_a["convert"]["flags_missing"]))
    hall_row = model_row(rep_a, "harvest_hall")
    check("hall LOD0 206 -> 202 in the report (room total incl. wood)",
          hall_row and hall_row["lod0_in"] == 206 and hall_row["lod0_out"] == 202,
          str(hall_row))
    check("hall dropped 4 = 2 degenerate + 2 duplicate (1 reversed)",
          hall_row and hall_row["dropped"] == 4
          and hall_row["degenerate"] == 2 and hall_row["duplicate"] == 2
          and hall_row["duplicate_reversed"] == 1, str(hall_row))
    check("hall before LOD0 tris 206 (unpatched baseline incl. defects)",
          hall_row and hall_row["before_lods"]
          and hall_row["before_lods"][0][0] == 206, str(hall_row))
    check("hall after LOD chain strictly decreases (LOD0 > LOD1)",
          hall_row and hall_row["after_lods"]
          and hall_row["after_lods"][0][0] > hall_row["after_lods"][1][0],
          str(hall_row))
    check("hall LOD1 at or under target (102 = int(200*0.5) iron + 2 wood, "
          "too small to simplify)",
          hall_row and hall_row["after_lods"]
          and hall_row["after_lods"][1][0] <= 102, str(hall_row))
    silo_row = model_row(rep_a, "harvest_silo")
    check("silo dropped 0 (clean control untouched)",
          silo_row and silo_row["dropped"] == 0, str(silo_row))
    check("barn mixed surface listed as a human decision",
          any("harvest_barn" in d and "MIXED" in d
              for d in rep_a["human_decisions"]),
          str(rep_a["human_decisions"]))
    check("run A failures list is empty",
          rep_a["failures"] == [], str(rep_a["failures"]))
    check("run A before_index.json copy exists in the new output",
          os.path.isfile(os.path.join(out_a, "before_index.json")))
    md = open(os.path.join(out_a, "harvest_reexport_report.md"),
              encoding="utf-8").read()
    check("report markdown names the hall 206 -> 202 drop",
          "206 -> 202" in md)
    check("report markdown has a per-model table with all 3 rooms",
          all(r in md for r in ("harvest_hall", "harvest_barn", "harvest_silo")))
    check("report markdown says source UNCHANGED", "UNCHANGED" in md)
    mesh_hall = json.load(open(os.path.join(
        out_a, "harvest_hall", "mesh.json"), encoding="utf-8"))
    check("hall mesh.json carries lod0_dedup from the patched converter",
          isinstance(mesh_hall.get("lod0_dedup"), dict)
          and mesh_hall["lod0_dedup"].get("dropped") == 4,
          str(mesh_hall.get("lod0_dedup")))
    check("hall mesh.json carries source_obj_audit from the winding patch",
          isinstance(mesh_hall.get("source_obj_audit"), dict))
    check("hall winding AFTER is consistent: the reversed duplicate was "
          "dropped by dedup, so the written bin agrees (mesh.json "
          "convert-time winding still says mixed -- pre-clean, expected)",
          hall_row and hall_row["winding_after"].get("iron") == "consistent"
          and hall_row["winding_convert_time"].get("iron") == "mixed",
          str(hall_row))
    barn_row = model_row(rep_a, "harvest_barn")
    check("barn winding AFTER is still mixed (real flipped tri, not a defect)",
          barn_row and barn_row["winding_after"].get("iron") == "mixed",
          str(barn_row))

    # ---- 6b. run A2: same, but WITH default DDS -- the label mismatch --
    out_a2 = os.path.join(SCRATCH, "out_a2")
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", bundle, "--tools", patched,
                      "--out", out_a2, "--lods", "1,0.5",
                      "--pow2", "nearest", "--mips"])
    check("run A2 (default DDS) exit 1 -- deep fails on DDS labels",
          rc == 1, "exit %s" % rc)
    rep_a2 = load_report(out_a2)
    check("run A2 verdict FAIL", rep_a2["verdict"] == "FAIL", rep_a2["verdict"])
    check("run A2 deep bads are ALL DDS label mismatches (no geometry bads)",
          rep_a2["after"]["deep_bad_label_only"] is True
          and len(rep_a2["after"]["deep_bad"]) == 12
          and all("(label lies)" in b for b in rep_a2["after"]["deep_bad"]),
          str(rep_a2["after"]["deep_bad"])[:300])
    check("run A2 failures name the label mismatch, not geometry",
          any("label mismatch" in f for f in rep_a2["failures"]),
          str(rep_a2["failures"]))
    check("run A2 geometry is otherwise clean (LOD0 zero-area true)",
          rep_a2["after"]["lod0_zero_area"] is True)
    check("run A2 source unchanged", rep_a2["source_unchanged"] is True)

    # ---- 7. run B: idempotence (second run, fresh out dir) ---------------
    out_b = os.path.join(SCRATCH, "out_b")
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", bundle, "--tools", patched,
                      "--out", out_b, "--lods", "1,0.5",
                      "--pow2", "nearest", "--mips", "--no-dds"])
    check("run B exit 0", rc == 0, "exit %s" % rc)
    rep_b = load_report(out_b)
    same_numbers = all(
        model_row(rep_a, r["room"]) == model_row(rep_b, r["room"])
        for r in rep_a["models"])
    check("run B per-model numbers identical to run A (idempotent)",
          same_numbers)
    hashes_after_b = HR.sha256_tree(bundle)
    check("source SHA-256 unchanged after BOTH runs",
          hashes_after_b == hashes_before_run_a)

    # ---- 8. run C: inverted bundle must FAIL ----------------------------
    out_c = os.path.join(SCRATCH, "out_c")
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", inv_bundle, "--tools", patched,
                      "--out", out_c, "--lods", "1,0.5",
                      "--pow2", "nearest", "--mips"])
    check("run C (inverted) exit 1", rc == 1, "exit %s" % rc)
    rep_c = load_report(out_c)
    check("run C verdict FAIL", rep_c["verdict"] == "FAIL", rep_c["verdict"])
    check("run C names the inverted surface",
          any("INVERTED" in f for f in rep_c["failures"]),
          str(rep_c["failures"]))
    check("run C source unchanged even on failure",
          rep_c["source_unchanged"] is True)

    # ---- 9. run D: plain (unpatched) tools degrade loudly ---------------
    bundle_d = MFH.make_fake_harvest(os.path.join(SCRATCH, "fake_harvest_d"))
    out_d = os.path.join(SCRATCH, "out_d")
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", bundle_d, "--tools", plain,
                      "--out", out_d, "--lods", "1,0.5",
                      "--pow2", "nearest", "--mips"])
    check("run D (plain tools) exit 1", rc == 1, "exit %s" % rc)
    rep_d = load_report(out_d)
    check("run D reports --pow2/--mips as missing flags",
          "--pow2 nearest" in rep_d["convert"]["flags_missing"]
          and "--mips" in rep_d["convert"]["flags_missing"],
          str(rep_d["convert"]["flags_missing"]))
    check("run D deep check found bad problems on the unpatched output",
          rep_d["after"]["deep_exit"] == 1
          and len(rep_d["after"]["deep_bad"]) > 0,
          str(rep_d["after"].get("deep_bad")))
    check("run D source unchanged", rep_d["source_unchanged"] is True)

    # ---- 10. safety refusals --------------------------------------------
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", bundle, "--tools", patched,
                      "--out", os.path.join(bundle, "bw_models")])
    check("run refuses --out == original bw_models (exit 2)", rc == 2,
          "exit %s" % rc)
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", bundle, "--tools", patched,
                      "--out", out_a])
    check("run refuses an already non-empty --out (exit 2)", rc == 2,
          "exit %s" % rc)

    # ---- 11. verify mode + --skip-convert --------------------------------
    verify_md = os.path.join(SCRATCH, "verify_report.md")
    rc, _o, _e = run([sys.executable, HELPER, "verify",
                      "--bw-models", out_a, "--tools", patched,
                      "--bundle", bundle, "--report", verify_md])
    check("verify mode exit 0 on run A output", rc == 0, "exit %s" % rc)
    check("verify mode wrote its report", os.path.isfile(verify_md))
    rc, _o, _e = run([sys.executable, HELPER, "run",
                      "--bundle", bundle, "--tools", patched,
                      "--out", out_a, "--skip-convert",
                      "--allow-existing-out"])
    check("run --skip-convert re-verifies an existing output (exit 0)",
          rc == 0, "exit %s" % rc)

    print("\n%d PASS, %d FAIL, %d SKIP" %
          (CHECKS["pass"], CHECKS["fail"], CHECKS["skip"]))
    if CHECKS["fail"]:
        print("FAILURES: %s" % "; ".join(FAILURES))
    else:
        print("ALL TESTS PASSED")
        if not keep:
            shutil.rmtree(SCRATCH, ignore_errors=True)
            print("(scratch deleted: %s)" % SCRATCH)
    return 1 if CHECKS["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
