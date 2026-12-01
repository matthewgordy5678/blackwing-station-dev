"""test_map_build_cache.py -- tests for map_build_cache.py (synthetic data).

Ported from Muse's 12-01 zip into tools/tests by merge d2 (make_synth.py -> tests/fixtures/muse_cache).

Run:  python3 tests/test_map_build_cache.py
Exit 0 + "ALL TESTS PASSED" on success; any failure prints FAIL lines
and exits 1. Each check prints one PASS line so the count is auditable.

Covers: fingerprints (stability / change detection / sampled-vs-full
trade-off), manifest hit/miss/verification/corruption, texture skip,
room fingerprints, the 3-run cached-build scenario (cold / unchanged /
one room changed), and the CLI (cache / --status / --force /
fingerprint). The patched *real* model_convert.py is tested separately
in tests/test_patched_model_convert.py.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "muse_cache"))

import map_build_cache as MBC  # noqa: E402
from make_synth import make_synth_project  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL += 1
        print("FAIL %s %s" % (name, extra))


def run_cli(args, cwd):
    return subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "map_build_cache.py")] + args,
        cwd=cwd, capture_output=True, text=True, timeout=120)


def main():
    tmp = tempfile.mkdtemp(prefix="bwcache_test_")
    try:
        proj_dir = os.path.join(tmp, "synth")
        proj_path, total_tris = make_synth_project(proj_dir, n_rooms=12)
        check("synth project has 12 rooms / 4800 tris", total_tris == 4800,
              "got %s" % total_tris)
        mesh0 = os.path.join(proj_dir, "rooms", "r01", "r01.obj")

        # ---- fingerprints ------------------------------------------------
        fp1 = MBC.fingerprint(proj_path)
        fp2 = MBC.fingerprint(proj_path)
        check("fingerprint stable across calls", fp1 == fp2)
        check("fingerprint is 64 hex chars", len(fp1) == 64 and all(c in "0123456789abcdef" for c in fp1))
        fp_mesh = MBC.fingerprint(proj_path, mesh0)
        check("fingerprint differs with vs without mesh", fp_mesh != fp1)
        fp_tv = MBC.fingerprint(proj_path, None, {"map_import.py": "abc"})
        check("fingerprint differs when tool versions differ", fp_tv != fp1)
        # project edit changes fingerprint
        with open(proj_path, encoding="utf-8") as f:
            proj = json.load(f)
        proj["title"] = "Edited title"
        with open(proj_path, "w", encoding="utf-8") as f:
            json.dump(proj, f, indent=1)
        check("fingerprint changes when project edited",
              MBC.fingerprint(proj_path) != fp1)
        with open(proj_path, "w", encoding="utf-8") as f:
            json.dump({**proj, "title": "Synthetic Test Map"}, f, indent=1)
        check("fingerprint returns after project restored",
              MBC.fingerprint(proj_path) == fp1)
        # mesh edit changes fingerprint (full hash)  (merge d2: restore the original bytes - Windows text mode wrote CRLF)
        with open(mesh0, "rb") as f:
            _orig_mesh = f.read()
        with open(mesh0, "a", encoding="utf-8", newline="") as f:
            f.write("v 1.0 2.0 3.0\n")
        check("fingerprint changes when mesh edited",
              MBC.fingerprint(proj_path, mesh0) != fp_mesh)
        with open(mesh0, "wb") as f:
            f.write(_orig_mesh)
        check("fingerprint returns after mesh restored",
              MBC.fingerprint(proj_path, mesh0) == fp_mesh)
        try:
            MBC.fingerprint(os.path.join(tmp, "nope.json"))
            check("fingerprint raises on missing project", False)
        except FileNotFoundError:
            check("fingerprint raises on missing project", True)
        try:
            MBC.fingerprint(proj_path, os.path.join(tmp, "nope.obj"))
            check("fingerprint raises on missing mesh", False)
        except FileNotFoundError:
            check("fingerprint raises on missing mesh", True)

        # sampled vs full hash: force sampling with a tiny threshold and
        # a tiny edge window (production values are 64 MiB / 1 MiB).
        big = os.path.join(tmp, "big.bin")
        with open(big, "wb") as f:
            f.write(b"A" * 5000)
        old = MBC.FULL_HASH_MAX_BYTES
        old_edge = MBC.EDGE_CHUNK_BYTES
        MBC.FULL_HASH_MAX_BYTES = 1024
        MBC.EDGE_CHUNK_BYTES = 512
        try:
            ident_s = MBC.file_identity(big)
            check("large file uses sampled mode below threshold",
                  ident_s["mode"] == "sampled", str(ident_s))
            ident_f = MBC.file_identity(big, full_hash=True)
            check("full_hash=True forces full mode", ident_f["mode"] == "full")
            check("sampled sha differs from full sha (expected: different input)",
                  ident_s["sha256"] != ident_f["sha256"])
            # middle-only edit, same size, mtime restored: sampled MISSES it
            # (documented trade-off), full hash CATCHES it.
            st = os.stat(big)
            with open(big, "r+b") as f:
                f.seek(2500)
                f.write(b"B")
            os.utime(big, ns=(st.st_atime_ns, st.st_mtime_ns))
            ident_s2 = MBC.file_identity(big)
            check("sampled mode misses middle-only same-size same-mtime edit "
                  "(known trade-off)", ident_s2["sha256"] == ident_s["sha256"])
            ident_f2 = MBC.file_identity(big, full_hash=True)
            check("full hash catches middle-only edit",
                  ident_f2["sha256"] != ident_f["sha256"])
        finally:
            MBC.FULL_HASH_MAX_BYTES = old
            MBC.EDGE_CHUNK_BYTES = old_edge

        # ---- room fingerprints -------------------------------------------
        room = proj["rooms"][0]
        rfp1 = MBC.fingerprint_room(room, mesh0)
        rfp2 = MBC.fingerprint_room(room, mesh0)
        check("room fingerprint stable", rfp1 == rfp2)
        room2 = dict(room, transform={"from": "source frame", "level_offset": [1, 0, 0]})
        check("room fingerprint changes on transform edit",
              MBC.fingerprint_room(room2, mesh0) != rfp1)
        room3 = dict(room)
        room3["materials"] = [{"name": "mat_other"}]
        check("room fingerprint changes on materials edit",
              MBC.fingerprint_room(room3, mesh0) != rfp1)
        # moving the bundle does not change the room fingerprint (basename norm)
        room_moved = json.loads(json.dumps(room))
        room_moved["mesh"] = "elsewhere/deep/r01.obj"
        check("room fingerprint ignores mesh path directory (string form)",
              MBC.fingerprint_room(room_moved, mesh0) == rfp1)
        room_dict_form = dict(room)
        room_dict_form["mesh"] = {"file": "rooms/r01/r01.obj", "mtl": "rooms/r01/r01.mtl"}
        room_dict_moved = dict(room)
        room_dict_moved["mesh"] = {"file": "elsewhere/r01.obj", "mtl": "elsewhere/r01.mtl"}
        check("room fingerprint ignores mesh path directory (dict form)",
              MBC.fingerprint_room(room_dict_form, mesh0)
              == MBC.fingerprint_room(room_dict_moved, mesh0))

        # ---- manifest: packs ----------------------------------------------
        out_dir = os.path.join(tmp, "out")
        os.makedirs(out_dir)
        man = MBC.CacheManifest(MBC.manifest_path_for(out_dir))
        pack_key = MBC.pack_key_for(proj_path, proj)
        check("pack key is project map name", pack_key == "synth_test")
        hit, reason, _ = man.check_pack(pack_key, fp1)
        check("empty manifest: pack miss", not hit and reason == "no cache entry")
        gsc = os.path.join(out_dir, "synth_test.gsc")
        with open(gsc, "w", encoding="utf-8") as f:
            f.write("// fake gsc\n")
        man.record_pack(pack_key, fp1, gsc)
        man.save()
        man2 = MBC.CacheManifest(MBC.manifest_path_for(out_dir))
        hit, reason, _ = man2.check_pack(pack_key, fp1)
        check("recorded pack hits after reload", hit, reason)
        hit, reason, _ = man2.check_pack(pack_key, "0" * 64)
        check("pack misses on changed fingerprint", not hit)
        with open(gsc, "a", encoding="utf-8") as f:
            f.write("// tampered\n")
        hit, reason, _ = man2.check_pack(pack_key, fp1)
        check("pack misses when cached GSC edited on disk (hash verified)",
              not hit and "hash mismatch" in reason, reason)
        os.remove(gsc)
        hit, reason, _ = man2.check_pack(pack_key, fp1)
        check("pack misses when cached GSC deleted", not hit and "missing" in reason, reason)
        # corrupt manifest recovers instead of crashing
        with open(MBC.manifest_path_for(out_dir), "w", encoding="utf-8") as f:
            f.write("{not json")
        man3 = MBC.CacheManifest(MBC.manifest_path_for(out_dir))
        check("corrupt manifest loads empty + flags corrupt",
              man3.corrupt and man3.data["packs"] == {})
        check("corrupt manifest was backed up",
              any(".corrupt-" in n for n in os.listdir(out_dir)))

        # ---- manifest: rooms ----------------------------------------------
        man = MBC.CacheManifest(MBC.manifest_path_for(out_dir))
        rkey = MBC.room_key_for(pack_key, room)
        hit, reason, _ = man.check_room(rkey, rfp1)
        check("empty manifest: room miss", not hit)
        outs = [os.path.join(out_dir, "r01_mesh.json")]
        with open(outs[0], "w", encoding="utf-8") as f:
            json.dump({"room": "r01"}, f)
        man.record_room(rkey, rfp1, outs)
        man.save()
        man = MBC.CacheManifest(MBC.manifest_path_for(out_dir))
        hit, reason, _ = man.check_room(rkey, rfp1)
        check("recorded room hits after reload", hit, reason)
        with open(outs[0], "w", encoding="utf-8") as f:
            f.write("tampered")
        hit, reason, _ = man.check_room(rkey, rfp1)
        check("room misses when cached output edited", not hit, reason)
        os.remove(outs[0])
        check("prune drops entries with missing outputs",
              MBC.CacheManifest(MBC.manifest_path_for(out_dir)).prune_missing() >= 1)

        # ---- textures ------------------------------------------------------
        tex_src = os.path.join(proj_dir, "textures", "tex_0.bin")
        tex_dst = os.path.join(tmp, "texout", "tex_0.bin")
        check("texture copy first time", MBC.copy_texture_if_changed(tex_src, tex_dst) == "copied")
        check("texture skip when identical", MBC.copy_texture_if_changed(tex_src, tex_dst) == "skipped")
        check("texture_is_identical sha mode", MBC.texture_is_identical(tex_src, tex_dst))
        check("texture_is_identical fast mode (copy2 preserved mtime)",
              MBC.texture_is_identical(tex_src, tex_dst, check="fast"))
        with open(tex_src, "ab") as f:
            f.write(b"more-bytes")
        check("texture re-copies after source edit",
              MBC.copy_texture_if_changed(tex_src, tex_dst) == "copied")
        check("texture identical again after re-copy",
              MBC.texture_is_identical(tex_src, tex_dst))
        os.remove(tex_dst)
        check("texture not identical when dest missing",
              not MBC.texture_is_identical(tex_src, tex_dst))
        try:
            MBC.texture_is_identical(os.path.join(tmp, "nope.bin"), tex_dst)
            check("texture check raises on missing src", False)
        except FileNotFoundError:
            check("texture check raises on missing src", True)

        # ---- 3-run cached build --------------------------------------------
        cache_out = os.path.join(tmp, "cache_out")
        rep1 = MBC.run_cached_build([proj_path], cache_out, work_ms=0, log=lambda *x: None)
        check("run 1: pack rebuilt", rep1["summary"]["packs_rebuilt"] == 1)
        check("run 1: all 12 rooms rebuilt", rep1["summary"]["rooms_rebuilt"] == 12)
        check("run 1: manifest written",
              os.path.isfile(MBC.manifest_path_for(cache_out)))
        rep2 = MBC.run_cached_build([proj_path], cache_out, work_ms=0, log=lambda *x: None)
        check("run 2 unchanged: pack skipped", rep2["summary"]["packs_skipped"] == 1)
        check("run 2 unchanged: all 12 rooms skipped", rep2["summary"]["rooms_skipped"] == 12)
        check("run 2: nothing rebuilt", rep2["summary"]["packs_rebuilt"] == 0
              and rep2["summary"]["rooms_rebuilt"] == 0)
        # edit ONE room mesh
        room5 = os.path.join(proj_dir, "rooms", "r05", "r05.obj")
        with open(room5, "a", encoding="utf-8") as f:
            f.write("v 9.0 9.0 9.0\n")
        rep3 = MBC.run_cached_build([proj_path], cache_out, work_ms=0, log=lambda *x: None)
        check("run 3 one room mesh changed: pack SKIPPED "
              "(pack fingerprint covers the project JSON, not room meshes)",
              rep3["summary"]["packs_skipped"] == 1 and rep3["summary"]["packs_rebuilt"] == 0)
        check("run 3: exactly 1 room rebuilt",
              rep3["summary"]["rooms_rebuilt"] == 1)
        check("run 3: 11 rooms skipped", rep3["summary"]["rooms_skipped"] == 11)
        rebuilt = [r["room"] for r in rep3["rooms"] if r["action"] == "REBUILT"]
        check("run 3: the rebuilt room is r05", rebuilt == ["r05"], str(rebuilt))
        # force rebuilds everything
        rep4 = MBC.run_cached_build([proj_path], cache_out, work_ms=0, force=True,
                                    log=lambda *x: None)
        check("force: pack + all rooms rebuilt",
              rep4["summary"]["packs_rebuilt"] == 1 and rep4["summary"]["rooms_rebuilt"] == 12)
        # status-only builds nothing and records nothing new
        mtime_before = os.path.getmtime(MBC.manifest_path_for(cache_out))
        rep5 = MBC.run_cached_build([proj_path], cache_out, work_ms=0, status_only=True,
                                    log=lambda *x: None)
        check("status-only: pack would skip",
              rep5["packs"][0]["action"] == "WOULD SKIP")
        check("status-only: rooms would skip",
              all(r["action"] == "WOULD SKIP" for r in rep5["rooms"]))
        check("status-only: manifest untouched",
              os.path.getmtime(MBC.manifest_path_for(cache_out)) == mtime_before)
        # tamper with a cached room output -> that room rebuilds next run
        tampered = os.path.join(cache_out, "rooms", "r03", "mesh.json")
        with open(tampered, "w", encoding="utf-8") as f:
            f.write("tampered")
        rep6 = MBC.run_cached_build([proj_path], cache_out, work_ms=0, log=lambda *x: None)
        check("tampered cached room output forces that room to rebuild",
              [r["room"] for r in rep6["rooms"] if r["action"] == "REBUILT"] == ["r03"])

        # ---- CLI ------------------------------------------------------------
        cli_out = os.path.join(tmp, "cli_out")
        r = run_cli(["cache", proj_path, "--out", cli_out], tmp)
        check("CLI cache exits 0", r.returncode == 0, r.stderr[-500:])
        check("CLI cache prints SKIPPED/REBUILT lines",
              "REBUILT" in r.stdout, r.stdout[-500:])
        r = run_cli(["cache", proj_path, "--out", cli_out], tmp)
        check("CLI second run prints SKIPPED", "SKIPPED" in r.stdout, r.stdout[-500:])
        check("CLI second run prints timings", "timings:" in r.stdout, r.stdout[-500:])
        r = run_cli(["cache", proj_path, "--out", cli_out, "--status"], tmp)
        check("CLI --status exits 0 and reports WOULD SKIP",
              r.returncode == 0 and "WOULD SKIP" in r.stdout, r.stdout[-500:] + r.stderr[-200:])
        r = run_cli(["cache", proj_path, "--out", cli_out, "--force"], tmp)
        check("CLI --force rebuilds", r.returncode == 0 and "REBUILT" in r.stdout,
              r.stdout[-500:])
        r = run_cli(["fingerprint", proj_path], tmp)
        check("CLI fingerprint prints a sha256",
              r.returncode == 0 and "sha256:" in r.stdout, r.stdout[-300:] + r.stderr[-200:])
        r = run_cli(["fingerprint", os.path.join(tmp, "nope.json")], tmp)
        check("CLI fingerprint errors on missing project", r.returncode != 0)
        r = run_cli(["cache", proj_path, "--out", cli_out, "--full-hash"], tmp)
        check("CLI --full-hash runs", r.returncode == 0, r.stderr[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n%d PASS, %d FAIL" % (PASS, FAIL))
    if FAIL:
        print("TESTS FAILED")
        return 1
    print("ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
