"""Tests for character_body_preview_check.py.

Real-data tests need the repo files; point at them with:
  BW_TEST_ROSTER_DIR=<dir with characters.json + hero_bodies.json>
  BW_TEST_LOOK_CONFIDENCE=<path to character_look_confidence.py>
Without them, the real-data tests SKIP and the synthetic tests still run.
Run:  python3 test_character_body_preview_check.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)
sys.path.insert(0, HERE)

import make_test_bundles as MTB  # noqa: E402
import character_body_preview_check as C  # noqa: E402

PASS = FAIL = SKIP = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS %s" % name)
    else:
        FAIL += 1
        print("FAIL %s %s" % (name, extra))


def skip(name, why):
    global SKIP
    SKIP += 1
    print("SKIP %s -- %s" % (name, why))


ROSTER_DIR = os.environ.get("BW_TEST_ROSTER_DIR")
LOOK_CONF = os.environ.get("BW_TEST_LOOK_CONFIDENCE")


def real_roster():
    """-> (characters.json path, hero_bodies.json path) or (None, None)."""
    if not ROSTER_DIR:
        return None, None
    c = os.path.join(ROSTER_DIR, "characters.json")
    h = os.path.join(ROSTER_DIR, "hero_bodies.json")
    if os.path.isfile(c) and os.path.isfile(h):
        return c, h
    return None, None


# ------------------------------------------------------------------ synthetic bundles
def test_bundles_build():
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        check("bundles: bw_models dir built", os.path.isdir(root))
        for f in ("model_anakin", "dempsey", "model_nikolai", "model_richtofen",
                  "no_collision", "orphan_body", "model_ambiguous", "model_nomesh"):
            check("bundles: folder %s exists" % f, os.path.isdir(os.path.join(root, f)))
        check("bundles: index.json exists", os.path.isfile(os.path.join(root, "index.json")))
        check("bundles: nikolai texture deleted",
              not os.path.exists(os.path.join(root, "textures", "skin_n_col.png")))
        check("bundles: anakin texture present",
              os.path.isfile(os.path.join(root, "textures", "skin_a_col.png")))
        root2 = MTB.make_no_index_bundle(os.path.join(td, "noindex"))
        check("bundles: no-index dir has no index.json",
              not os.path.exists(os.path.join(root2, "index.json")))
        obj = MTB.make_obj(os.path.join(td, "body.obj"))
        check("bundles: obj written", os.path.isfile(obj))


def test_validate_bundles():
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        v = C.validate_bundle(os.path.join(root, "model_anakin"), root, "bw_model")
        check("validate: anakin READY", v["status"] == "ready", str(v["problems"]))
        check("validate: anakin name", v["details"].get("name") == "bw_body_model_anakin")
        check("validate: anakin LODs present", v["details"].get("lods_present") == [0, 1])
        check("validate: anakin tris per LOD", v["details"].get("tris_per_lod") == [4, 2],
              str(v["details"].get("tris_per_lod")))
        check("validate: anakin 2 materials", v["details"].get("materials") == 2)
        check("validate: anakin 4 texture refs checked",
              v["details"].get("textures_checked") == 4, str(v["details"]))
        check("validate: anakin bundle_check used index row",
              v["details"].get("bundle_check") == "used (index row model_anakin)",
              str(v["details"].get("bundle_check")))
        check("validate: anakin no problems", v["problems"] == [], str(v["problems"]))
        v = C.validate_bundle(os.path.join(root, "dempsey"), root, "bw_model")
        check("validate: dempsey READY (LOD0 only)", v["status"] == "ready",
              str(v["problems"]))
        check("validate: dempsey missing LODs named",
              any("missing LOD1" in n for n in v["notes"])
              and any("missing LOD2" in n for n in v["notes"])
              and any("missing LOD3" in n for n in v["notes"]), str(v["notes"]))
        v = C.validate_bundle(os.path.join(root, "no_collision"), root, "bw_model")
        check("validate: no-collision READY (collision optional)",
              v["status"] == "ready", str(v["problems"]))
        check("validate: no-collision note names collision.json",
              any("collision.json absent" in n for n in v["notes"]), str(v["notes"]))
        v = C.validate_bundle(os.path.join(root, "model_nikolai"), root, "bw_model")
        check("validate: nikolai BROKEN (missing texture)",
              v["status"] == "broken", str(v))
        check("validate: nikolai problem names the exact file",
              any("textures/skin_n_col.png" in p for p in v["problems"]),
              str(v["problems"]))
        v = C.validate_bundle(os.path.join(root, "model_richtofen"), root, "bw_model")
        check("validate: richtofen BROKEN (lying tri count)",
              v["status"] == "broken", str(v))
        check("validate: richtofen problem names 999",
              any("999" in p for p in v["problems"]), str(v["problems"]))
        check("validate: richtofen problem names decoded count",
              any("decoded 4 triangles" in p or "decoded 2 triangles" in p
                  for p in v["problems"]), str(v["problems"]))
        obj = MTB.make_obj(os.path.join(td, "body.obj"))
        v = C.validate_bundle(obj, root, "obj")
        check("validate: obj READY", v["status"] == "ready", str(v["problems"]))
        check("validate: obj details 2 faces", v["details"].get("faces") == 2)
        check("validate: obj note says single LOD",
              any("single LOD" in n for n in v["notes"]), str(v["notes"]))
        root2 = MTB.make_no_index_bundle(os.path.join(td, "noindex"))
        v = C.validate_bundle(os.path.join(root2, "model_anakin"), root2, "bw_model")
        check("validate: no-index bundle READY via inline checks",
              v["status"] == "ready", str(v["problems"]))
        check("validate: no-index bundle_check says no index row",
              v["details"].get("bundle_check", "").startswith(
                  "used (UV audit only; no index row"), str(v["details"]))
        # model_bundle_check unavailable: inline checks still decide.
        saved, C._MBC = C._MBC, None
        try:
            v = C.validate_bundle(os.path.join(root, "model_anakin"), root, "bw_model")
            check("validate: without model_bundle_check still READY",
                  v["status"] == "ready", str(v["problems"]))
            check("validate: without model_bundle_check says so",
                  v["details"].get("bundle_check", "").startswith("unavailable"),
                  str(v["details"]))
            v = C.validate_bundle(os.path.join(root, "model_nikolai"), root, "bw_model")
            check("validate: without model_bundle_check still BROKEN",
                  v["status"] == "broken", str(v))
        finally:
            C._MBC = saved


def test_check_synth_roster():
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        rp = os.path.join(td, "characters.json")
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(MTB.make_synth_roster(), f)
        heroes = C.load_characters_json(rp)
        check("synth roster: 6 heroes (idx 0 RANDOM skipped)", len(heroes) == 6,
              "got %d" % len(heroes))
        check("synth roster: rows counted incl. RANDOM", C.count_roster_rows(rp) == 7)
        results, summary = C.check_roster(heroes, root, {}, None, None)
        by = {r["idx"]: r for r in results}
        check("synth check: resolver is local, or the repo look-confidence when it sits next to the checker (merged f1)",
              summary["resolver"] in ("local", "character_look_confidence"), summary["resolver"])
        check("synth check: twins READY (folder matches both - check is per hero)",
              by[1]["status"] == "READY" and by[2]["status"] == "READY",
              "%s / %s" % (by[1]["status"], by[2]["status"]))
        check("synth check: bo3_body hero NO BODY SOURCE",
              by[3]["status"] == "NO BODY SOURCE", by[3]["status"])
        check("synth check: nomesh hero BROKEN (not_a_model_folder)",
              by[4]["status"] == "BROKEN"
              and by[4]["resolution"]["status"] == "not_a_model_folder",
              str(by[4]))
        check("synth check: orphan hero READY (room == bo3_id)",
              by[5]["status"] == "READY", str(by[5]))
        check("synth check: no-collision hero READY (mesh name == bo3_body)",
              by[6]["status"] == "READY", str(by[6]))
        check("synth check: summary 4/1/1",
              (summary["ready"], summary["no_body_source"], summary["broken"]) == (4, 1, 1),
              str(summary))


def test_registry_shadowing():
    """A registry entry that exists but is not a model folder shadows a
    good scan match (the resolver's quirk); a stale entry pointing at
    nothing is skipped and the scan match wins."""
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        hero = {"idx": 10, "row": {"idx": 10, "name": "ANAKIN SKYWALKER"},
                "bo3_id": "model_anakin"}
        r = C.check_hero(hero, root, {"by_idx": {"10": "model_nomesh"}}, None, None)
        check("registry: bad entry shadows good scan match (BROKEN)",
              r["status"] == "BROKEN"
              and r["resolution"]["status"] == "not_a_model_folder", str(r))
        r = C.check_hero(hero, root, {"by_idx": {"10": "no_such_folder"}}, None, None)
        check("registry: stale entry skipped, scan match wins (READY)",
              r["status"] == "READY", str(r))
        check("registry: stale entry resolution searched lists it",
              any("by_idx[10] -> no_such_folder" in s
                  for s in r["resolution"]["searched"]),
              str(r["resolution"]["searched"]))


def test_gen_synth():
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        heroes = C.load_characters_json(_write_synth(td))
        gen = C.generate_registry(heroes, root)
        check("gen synth: matched exactly idx 5 and 6",
              {m["idx"] for m in gen["matched"]} == {5, 6}, str(gen["matched"]))
        check("gen synth: by_idx entries",
              gen["by_idx"] == {"5": "orphan_body", "6": "no_collision"},
              str(gen["by_idx"]))
        check("gen synth: by_bo3_id entries",
              gen["by_bo3_id"] == {"orphan_body": "orphan_body",
                                   "model_nocoll": "no_collision"},
              str(gen["by_bo3_id"]))
        check("gen synth: by_bo3_body entry",
              gen["by_bo3_body"] == {"bw_body_no_collision": "no_collision"},
              str(gen["by_bo3_body"]))
        check("gen synth: ambiguous folder reported, not written",
              len(gen["ambiguous"]) == 1
              and gen["ambiguous"][0].get("folder") == "model_ambiguous"
              and gen["ambiguous"][0].get("heroes") == [1, 2],
              str(gen["ambiguous"]))
        check("gen synth: broken list empty (nikolai/richtofen match nobody here)",
              gen["broken"] == [], str(gen["broken"]))
        check("gen synth: unmatched heroes 2 (idx 3, 4)",
              gen["unmatched_heroes"] == 2, str(gen["unmatched_heroes"]))
        check("gen synth: unmatched folders 4",
              len(gen["unmatched_folders"]) == 4, str(gen["unmatched_folders"]))
        out = os.path.join(td, "hero_body_models.json")
        w = C.write_registry(gen, out)
        check("gen synth: registry written", os.path.isfile(out) and w["added"] == 5,
              str(w))
        data = json.load(open(out, encoding="utf-8"))
        check("gen synth: written file has all three sections",
              set(data) >= {"by_idx", "by_bo3_id", "by_bo3_body"})
        # merge: conflicting entry is kept unless --force
        existing = {"by_idx": {"5": "some_other_folder"}, "by_bo3_id": {}, "by_bo3_body": {}}
        w2 = C.write_registry(gen, os.path.join(td, "merged.json"), existing=existing)
        check("gen merge: conflict reported and existing kept",
              len(w2["conflicts"]) == 1 and w2["kept"] == 1, str(w2))
        data2 = json.load(open(os.path.join(td, "merged.json"), encoding="utf-8"))
        check("gen merge: kept value wins without force",
              data2["by_idx"]["5"] == "some_other_folder")
        w3 = C.write_registry(gen, os.path.join(td, "forced.json"),
                              existing=existing, force=True)
        check("gen merge: force overwrites",
              w3["conflicts"] and
              json.load(open(os.path.join(td, "forced.json"), encoding="utf-8"))
              ["by_idx"]["5"] == "orphan_body", str(w3))


def _write_synth(td):
    rp = os.path.join(td, "characters.json")
    with open(rp, "w", encoding="utf-8") as f:
        json.dump(MTB.make_synth_roster(), f)
    return rp


def test_bo3_chars():
    with tempfile.TemporaryDirectory() as td:
        sheet = [{"id": "model_anakin", "kind": "model", "shown_name": "ANAKIN",
                  "body": "anakin_body_model"},
                 {"id": "dempsey", "kind": "model", "shown_name": "DEMPSEY",
                  "body": ""},  # no body: skipped
                 {"id": "x", "kind": "other", "shown_name": "X",
                  "body": "x_body"}]  # wrong kind: skipped
        sp = os.path.join(td, "player_characters.json")
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(sheet, f)
        m, seen = C.load_bo3_chars(sp)
        check("bo3_chars: 3 rows read", seen == 3, "got %d" % seen)
        check("bo3_chars: only the model row with a body maps",
              m == {"model_anakin": "anakin_body_model"}, str(m))
        heroes = [{"idx": 10, "row": {"name": "ANAKIN SKYWALKER"},
                   "bo3_id": "model_anakin"}]
        check("bo3_chars: enrich fills bo3_body",
              C.enrich_heroes(heroes, m) == 1
              and heroes[0]["bo3_body"] == "anakin_body_model", str(heroes))
        m2, _s2 = C.load_bo3_chars(os.path.join(td, "missing.json"))
        check("bo3_chars: missing file is empty, not an error", m2 == {})


def test_cli_synth():
    mod = os.path.join(PARENT, "character_body_preview_check.py")
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        rp = _write_synth(td)
        r = subprocess.run([sys.executable, mod, "check", rp, "--bw-models", root],
                           capture_output=True, text=True)
        check("CLI: check on synth roster exits 1 (one BROKEN)",
              r.returncode == 1, "exit %d: %s" % (r.returncode, r.stdout[:300]))
        check("CLI: check summary line is 6 heroes, 4 READY, 1 NO BODY SOURCE, 1 BROKEN",
              "6 heroes, 4 READY, 1 NO BODY SOURCE, 1 BROKEN" in r.stdout, r.stdout[-300:])
        r = subprocess.run([sys.executable, mod, "check", rp, "--bw-models", root,
                            "--idx", "4"], capture_output=True, text=True)
        check("CLI: --idx 4 checks one hero, still exit 1",
              r.returncode == 1 and "1 heroes, 0 READY, 0 NO BODY SOURCE, 1 BROKEN" in r.stdout,
              "exit %d: %s" % (r.returncode, r.stdout[-300:]))
        r = subprocess.run([sys.executable, mod, "check", rp, "--bw-models",
                            os.path.join(td, "nope")], capture_output=True, text=True)
        check("CLI: missing bw-models dir exits 2", r.returncode == 2,
              "exit %d" % r.returncode)
        out = os.path.join(td, "hero_body_models.json")
        r = subprocess.run([sys.executable, mod, "gen-registry", "--bw-models", root,
                            "--characters", rp, "--out", out],
                           capture_output=True, text=True)
        check("CLI: gen-registry exits 0", r.returncode == 0,
              "exit %d: %s" % (r.returncode, r.stderr[:200]))
        data = json.load(open(out, encoding="utf-8"))
        check("CLI: gen-registry wrote the synth entries",
              data["by_idx"] == {"5": "orphan_body", "6": "no_collision"}, str(data))


# ------------------------------------------------------------------ real roster
def test_real_roster():
    cpath, hpath = real_roster()
    if not cpath:
        skip("real roster: 739 rows", "BW_TEST_ROSTER_DIR not set or files missing")
        skip("real roster: hero_bodies 738 entries", "BW_TEST_ROSTER_DIR not set")
        return
    rows = C.count_roster_rows(cpath)
    heroes = C.load_characters_json(cpath)
    check("real roster: 739 rows incl. idx 0 RANDOM", rows == 739, "got %d" % rows)
    check("real roster: 738 heroes (RANDOM skipped)", len(heroes) == 738)
    check("real roster: idx 0 is RANDOM",
          json.load(open(cpath, encoding="utf-8"))["heroes"][0]["row"]["name"] == "RANDOM")
    ids = [h.get("bo3_id") for h in heroes]
    check("real roster: 738 unique bo3_id", len(set(ids)) == 738 and all(ids))
    check("real roster: no hero has bo3_body in characters.json",
          not any(h.get("bo3_body") for h in heroes))
    bodies = C.load_hero_bodies_json(hpath)
    check("real roster: hero_bodies 738 entries", len(bodies) == 738, "got %d" % len(bodies))
    check("real roster: hb[10] is Anakin on the robed zombie body, score 86",
          bodies.get("10", {}).get("body") == "c_sat_zmb_hornet_zombie_male_robe_brown"
          and bodies.get("10", {}).get("score") == 86, str(bodies.get("10")))
    with tempfile.TemporaryDirectory() as td:
        empty = os.path.join(td, "empty_models")
        os.makedirs(empty)
        results, summary = C.check_roster(heroes, empty, {}, bodies, None)
        check("real roster: empty bw_models -> 0 READY, 738 NO BODY SOURCE, 0 BROKEN",
              (summary["ready"], summary["no_body_source"], summary["broken"]) == (0, 738, 0),
              str(summary))
        root = MTB.make_body_bundles(td)
        results, summary = C.check_roster(heroes, root, {}, bodies, None)
        by = {r["idx"]: r for r in results}
        check("real roster: anakin + dempsey READY, nikolai + richtofen BROKEN",
              (summary["ready"], summary["no_body_source"], summary["broken"]) == (2, 734, 2),
              str(summary))
        check("real roster: READY idx are exactly {1, 10}",
              {r["idx"] for r in results if r["status"] == "READY"} == {1, 10})
        check("real roster: BROKEN idx are exactly {2, 3}",
              {r["idx"] for r in results if r["status"] == "BROKEN"} == {2, 3})
        check("real roster: hero 10 row carries BO7 body + score from hero_bodies.json",
              by[10]["bo7_body"] == "c_sat_zmb_hornet_zombie_male_robe_brown"
              and by[10]["body_score"] == 86, str(by[10]))
        check("real roster: hero 2 problem names its missing texture",
              any("textures/skin_n_col.png" in p for p in by[2]["problems"]),
              str(by[2]["problems"]))
        gen = C.generate_registry(heroes, root)
        check("real roster gen: matched exactly idx 1 and 10",
              {m["idx"] for m in gen["matched"]} == {1, 10}, str(gen["matched"]))
        check("real roster gen: by_idx entries",
              gen["by_idx"] == {"1": "dempsey", "10": "model_anakin"}, str(gen["by_idx"]))
        check("real roster gen: by_bo3_id entries",
              gen["by_bo3_id"] == {"dempsey": "dempsey", "model_anakin": "model_anakin"},
              str(gen["by_bo3_id"]))
        check("real roster gen: by_bo3_body empty (no bo3_body in the roster)",
              gen["by_bo3_body"] == {}, str(gen["by_bo3_body"]))
        check("real roster gen: broken matches are nikolai + richtofen, not written",
              {b["idx"] for b in gen["broken"]} == {2, 3}
              and "2" not in gen["by_idx"] and "3" not in gen["by_idx"],
              str(gen["broken"]))
        check("real roster gen: no ambiguous matches",
              gen["ambiguous"] == [], str(gen["ambiguous"]))
        check("real roster gen: unmatched folders are no_collision/orphan/ambiguous",
              gen["unmatched_folders"] == ["model_ambiguous", "no_collision", "orphan_body"],
              str(gen["unmatched_folders"]))
        check("real roster gen: unmatched heroes 734",
              gen["unmatched_heroes"] == 734, str(gen["unmatched_heroes"]))
        gen2 = C.generate_registry(heroes, root, include_broken=True)
        check("real roster gen --include-broken: all 4 matched",
              {m["idx"] for m in gen2["matched"]} == {1, 2, 3, 10}
              and gen2["broken"] == [], str(gen2["matched"]))


def test_resolver_parity():
    """The local re-implementation must return the same (status, path,
    model, kind) as the real character_look_confidence resolver for
    every hero of the real roster, on three layouts."""
    cpath, _hpath = real_roster()
    if not cpath:
        skip("resolver parity: full roster", "BW_TEST_ROSTER_DIR not set")
        return
    if not LOOK_CONF or not os.path.isfile(LOOK_CONF):
        skip("resolver parity: full roster", "BW_TEST_LOOK_CONFIDENCE not set")
        return
    lc, _how = C._load_look_confidence(LOOK_CONF)
    heroes = C.load_characters_json(cpath)
    with tempfile.TemporaryDirectory() as td:
        root = MTB.make_body_bundles(td)
        empty = os.path.join(td, "empty")
        os.makedirs(empty)
        reg = {"by_idx": {"10": "model_nomesh"}, "by_bo3_id": {"dempsey": "no_such_folder"}}
        layouts = [("synthetic bundles", root, {}),
                   ("empty dir", empty, {}),
                   ("synthetic + registry", root, reg)]
        for label, bwm, registry in layouts:
            bad = 0
            for h in heroes:
                a = C.resolve_body_source(h, bwm, registry, lc)
                b = C._resolve_body_source_local(h, bwm, registry)
                key_a = (a["status"], a["path"], a["model"], a.get("kind"))
                key_b = (b["status"], b["path"], b["model"], b.get("kind"))
                if key_a != key_b:
                    bad += 1
                    if bad <= 3:
                        print("  parity mismatch idx %s: real=%s local=%s"
                              % (h.get("idx"), key_a, key_b))
            check("resolver parity: %s (%d heroes identical)" % (label, len(heroes)),
                  bad == 0, "%d mismatches" % bad)
        # the real resolver is also used end-to-end (resolver label)
        r = C.check_hero(heroes[9], root, {}, None, lc)
        check("resolver parity: real module used when available",
              r["resolution"].get("resolver") == "character_look_confidence"
              and r["status"] == "READY", str(r["resolution"]))


def main():
    test_bundles_build()
    test_validate_bundles()
    test_check_synth_roster()
    test_registry_shadowing()
    test_gen_synth()
    test_bo3_chars()
    test_cli_synth()
    test_real_roster()
    test_resolver_parity()
    print("\n%d PASS, %d FAIL, %d SKIP" % (PASS, FAIL, SKIP))
    if FAIL:
        print("FAILURES PRESENT")
    else:
        print("ALL TESTS PASSED" if not SKIP else "ALL TESTS PASSED (with skips)")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
