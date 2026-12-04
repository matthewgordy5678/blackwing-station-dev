"""Tests for bo3_project_fixes.py (stdlib unittest, synthetic fixtures only).

The real BO3 project and checker output live on the owner's PC and were
NOT available here. Every fixture below reproduces the exact findings the
checker reported, synthetically:

  * two 8192px textures (one hero, one standard) + one 8192x4096 NOG map
  * 18 missing files in a checker report (relinkable / ambiguous /
    genuinely missing / stale-present, by construction)
  * a nearly-full sound list (47 entries; split at --max-per-list 25)

Plus real repo grounding files vendored under tests/fixtures_bo3_fixes/:
model_bundle_check.py (proves the 2048 cap), bo3_gdt_textures.py
(proves only colorMap/baseImage), normal_fidelity.py (proves the
renormalise rule). No game assets, no real textures: every PNG is
generated here at runtime with Pillow/numpy and deleted with the
temp dir.

Run:  python3 -m unittest discover -s tests -v
"""

import csv
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bo3_project_fixes as BPF
import bw_target


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


_PNG_CACHE = {}  # (w, h, kind) -> encoded PNG bytes; generated once, reused


def _make_png(path, w, h, kind="colour"):
    """Deterministic synthetic image: colour = gradient, normal = unit
    normals encoded as RGB (so renormalisation is checkable).

    The encoded bytes are cached per (w, h, kind): generating + encoding
    an 8192px PNG is the slow part, and every test needs fresh files
    (tests mutate the project) but not fresh pixels."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    key = (w, h, kind)
    data = _PNG_CACHE.get(key)
    if data is None:
        if kind == "normal":
            yy = np.arange(h, dtype=np.float64)[:, None]
            xx = np.arange(w, dtype=np.float64)[None, :]
            nx = np.sin(xx / 997.0) * 0.5          # (1, w) - broadcast
            ny = np.cos(yy / 991.0) * 0.5          # (h, 1)
            nz = np.sqrt(np.maximum(0.0, 1.0 - nx * nx - ny * ny))  # (h, w)
            r = np.broadcast_to((nx * 0.5 + 0.5) * 255.0, (h, w))
            g = np.broadcast_to((ny * 0.5 + 0.5) * 255.0, (h, w))
            b = (nz * 0.5 + 0.5) * 255.0
            arr = np.dstack([r, g, b]).astype(np.uint8)
        else:
            xs = (np.arange(w, dtype=np.int32) % 256).astype(np.uint8)[None, :]
            ys = (np.arange(h, dtype=np.int32) % 256).astype(np.uint8)[:, None]
            arr = np.dstack([np.broadcast_to(xs, (h, w)),
                             np.broadcast_to(ys, (h, w)),
                             np.bitwise_xor(xs, ys)]).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(arr, "RGB").save(buf, format="PNG")
        data = buf.getvalue()
        _PNG_CACHE[key] = data
    with open(path, "wb") as f:
        f.write(data)
    return path


def _checker_report_18_missing():
    """18 missing entries: 6 relinkable, 4 ambiguous, 6 genuinely
    missing, 2 stale-present. References point at real files the
    fixture creates."""
    entries = []
    # 6 relinkable: basename exists elsewhere in the project.
    for i in range(6):
        entries.append({"path": "source_data/textures/missing_rel_%d.png" % i,
                        "referenced_by": [{"file": "source_data/materials.gdt",
                                           "line": 10 + i}]})
    # 4 ambiguous: two same-basename candidates each.
    for i in range(4):
        entries.append({"path": "source_data/models/missing_amb_%d.xmodel" % i,
                        "referenced_by": [{"file": "scripts/zm/test.gsc",
                                           "line": 20 + i}]})
    # 6 genuinely missing: no such basename anywhere.
    for i in range(6):
        entries.append({"path": "source_data/sounds/gone_%d.wav" % i,
                        "referenced_by": [{"file": "soundaliases/zm_test.csv",
                                           "line": 30 + i}]})
    # 2 stale-present: the file is actually at the expected path.
    for i in range(2):
        entries.append({"path": "source_data/textures/present_%d.png" % i,
                        "referenced_by": [{"file": "source_data/materials.gdt",
                                           "line": 50 + i}]})
    assert len(entries) == 18
    return {"missing_files": entries,
            "oversized_textures": [
                {"path": "texture_assets/hero_face_col.png", "width": 8192, "height": 8192},
                {"path": "texture_assets/ground_diffuse_col.png", "width": 8192, "height": 8192}],
            "sound_list": {"path": "soundaliases/zm_blackwing.csv",
                           "entries": 47, "limit": None}}


def _sound_rows(n=47):
    """47 aliases across 5 categories (vo 12, mus 4, amb 10, sfx 15, wpn 6)."""
    cats = [("vo", 12), ("mus", 4), ("amb", 10), ("sfx", 15), ("wpn", 6)]
    rows = []
    for prefix, count in cats:
        for i in range(count):
            rows.append(["%s_line_%02d" % (prefix, i), "sound/%s_%02d.wav" % (prefix, i),
                         prefix])
    assert len(rows) == n
    return rows


class FixtureProject(unittest.TestCase):
    """Build the synthetic BO3 project once per test."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bo3fixes_")
        self.project = os.path.join(self.tmp, "bo3proj")
        os.makedirs(self.project)
        # --- textures: two 8K + one 8Kx4K NOG + one already-ok + one DDS stub
        _make_png(os.path.join(self.project, "texture_assets/hero_face_col.png"),
                  8192, 8192, "colour")
        _make_png(os.path.join(self.project, "texture_assets/ground_diffuse_col.png"),
                  8192, 8192, "colour")
        _make_png(os.path.join(self.project, "texture_assets/wall_nog.png"),
                  8192, 4096, "normal")
        _make_png(os.path.join(self.project, "texture_assets/small_col.png"),
                  1024, 1024, "colour")
        with open(os.path.join(self.project, "texture_assets/big_col.dds"), "wb") as f:
            f.write(b"DDS " + b"\x00" * 124)
        # --- relinkable candidates (same basename, different path)
        for i in range(6):
            p = os.path.join(self.project, "texture_assets/elsewhere/missing_rel_%d.png" % i)
            _make_png(p, 64, 64, "colour")
        # --- ambiguous candidates (two each)
        for i in range(4):
            for j in (1, 2):
                d = os.path.join(self.project, "models/alt%d" % j)
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, "missing_amb_%d.xmodel" % i), "w") as f:
                    f.write("xmodel candidate %d/%d\n" % (i, j))
        # --- stale-present files
        for i in range(2):
            _make_png(os.path.join(self.project,
                                   "source_data/textures/present_%d.png" % i), 64, 64)
        # --- referencing files (the checker report's file+line must resolve)
        os.makedirs(os.path.join(self.project, "source_data"), exist_ok=True)
        with open(os.path.join(self.project, "source_data/materials.gdt"), "w") as f:
            for i in range(6):
                f.write('"mat_rel_%d" ("material.gdf")\n' % i)
                f.write('"colorMap" "source_data/textures/missing_rel_%d.png"\n' % i)
            for i in range(2):
                f.write('"colorMap" "source_data/textures/present_%d.png"\n' % i)
        os.makedirs(os.path.join(self.project, "scripts/zm"), exist_ok=True)
        with open(os.path.join(self.project, "scripts/zm/test.gsc"), "w") as f:
            for i in range(4):
                f.write('// uses source_data/models/missing_amb_%d.xmodel\n' % i)
        os.makedirs(os.path.join(self.project, "soundaliases"), exist_ok=True)
        with open(os.path.join(self.project, "soundaliases/zm_test.csv"), "w") as f:
            for i in range(6):
                f.write("gone_%d,source_data/sounds/gone_%d.wav\n" % (i, i))
        # --- sound list: 47 entries, header + category column
        self.sound_list = os.path.join(self.project, "soundaliases/zm_blackwing.csv")
        with open(self.sound_list, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["alias", "file", "category"])
            w.writerows(_sound_rows())
        # --- checker report naming all 18 + the two 8K textures
        self.report = os.path.join(self.tmp, "checker_report.json")
        with open(self.report, "w") as f:
            json.dump(_checker_report_18_missing(), f, indent=1)
        self.outdir = os.path.join(self.tmp, "out")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# Grounding (real repo files vendored in tests/fixtures_bo3_fixes/)
# ---------------------------------------------------------------------------

class TestGrounding(unittest.TestCase):
    def test_bo7_2048_cap_proven_in_checker(self):
        path = os.path.join(HERE, "fixtures_bo3_fixes/model_bundle_check.py")
        text = open(path, encoding="utf-8").read()
        self.assertIn("size exceeds 2048", text)
        self.assertIn("power of two", text)
        self.assertEqual(BPF.BO7_MAX_TEX, 2048)

    def test_bo3_gdt_confirms_only_colormap_baseimage(self):
        path = os.path.join(HERE, "fixtures_bo3_fixes/bo3_gdt_textures.py")
        text = open(path, encoding="utf-8").read()
        self.assertIn("colorMap", text)
        self.assertIn("baseImage", text)
        # No BO3 texture-size limit is stated in that file.
        self.assertNotIn("4096", text)
        self.assertNotIn("8192", text)
        self.assertNotIn("2048", text)

    def test_no_bo3_soundalias_limit_in_vendored_files(self):
        # The audit's verdict (no BO3 soundalias writer / limit) is the
        # grounding: none of the vendored repo files states a numeric
        # BO3 alias-count limit, so the splitter must not invent one.
        for name in ("bo3_gdt_textures.py", "model_bundle_check.py"):
            text = open(os.path.join(HERE, "fixtures_bo3_fixes", name),
                        encoding="utf-8").read()
            self.assertNotIn("soundalias", text.lower().replace("sound_alias", "x"))

    def test_target_validation(self):
        self.assertEqual(bw_target.validate_target("bo3").name, "bo3")
        self.assertEqual(bw_target.validate_target("BO7").name, "bo7")
        with self.assertRaises(bw_target.UnknownTargetError):
            bw_target.validate_target("bo8")


# ---------------------------------------------------------------------------
# Backup first
# ---------------------------------------------------------------------------

class TestBackup(FixtureProject):
    def test_backup_verified_before_write_and_restore_byte_identical(self):
        src = os.path.join(self.project, "texture_assets/ground_diffuse_col.png")
        before = _sha(src)
        bdir, manifest = BPF.backup_files([src], self.project)
        # Manifest hash matches the original, byte for byte.
        self.assertEqual(manifest["files"][0]["sha256"], before)
        self.assertEqual(_sha(manifest["files"][0]["backup"]), before)
        # Mutate the original, then restore: bytes must come back identical.
        with open(src, "ab") as f:
            f.write(b"tamper")
        self.assertNotEqual(_sha(src), before)
        report = BPF.restore_backup(os.path.join(bdir, "backup_manifest.json"))
        self.assertEqual(len(report["restored"]), 1)
        self.assertEqual(_sha(src), before)

    def test_backup_refuses_missing_source(self):
        with self.assertRaises(BPF.BackupError):
            BPF.backup_files([os.path.join(self.project, "nope.png")], self.project)


# ---------------------------------------------------------------------------
# 1. Texture resize
# ---------------------------------------------------------------------------

class TestResize(FixtureProject):
    def test_resize_math_pow2(self):
        self.assertEqual(BPF.resize_target_size(8192, 8192, 4096), (4096, 4096))
        self.assertEqual(BPF.resize_target_size(8192, 8192, 2048), (2048, 2048))
        self.assertEqual(BPF.resize_target_size(8192, 4096, 4096), (4096, 2048))
        with self.assertRaises(BPF.FixRefusal):
            BPF.resize_target_size(8192, 8192, 3000)  # non-pow2 target refused

    def test_plan_hero_4k_standard_2k_bo3(self):
        spec = bw_target.validate_target("bo3")
        plan, summary = BPF.plan_resize(
            self.project,
            ["texture_assets/hero_face_col.png",
             "texture_assets/ground_diffuse_col.png",
             "texture_assets/wall_nog.png",
             "texture_assets/small_col.png",
             "texture_assets/big_col.dds"],
            spec)
        by_path = {os.path.basename(e["path"]): e for e in plan}
        self.assertEqual(by_path["hero_face_col.png"]["size_after"], [4096, 4096])
        self.assertEqual(by_path["hero_face_col.png"]["kind"], "hero")
        self.assertEqual(by_path["ground_diffuse_col.png"]["size_after"], [2048, 2048])
        self.assertEqual(by_path["wall_nog.png"]["size_after"], [2048, 1024])
        self.assertTrue(by_path["wall_nog.png"]["normal_map"])
        self.assertEqual(by_path["small_col.png"]["status"], "already_ok")
        self.assertEqual(by_path["big_col.dds"]["status"], "unsupported_dds")
        self.assertEqual(summary["resize"], 3)

    def test_plan_bo7_caps_everything_at_2048(self):
        spec = bw_target.validate_target("bo7")
        plan, _ = BPF.plan_resize(
            self.project, ["texture_assets/hero_face_col.png"], spec)
        self.assertEqual(plan[0]["size_after"], [2048, 2048])
        self.assertEqual(plan[0]["target_max"], 2048)

    def test_plan_size_map_overrides(self):
        spec = bw_target.validate_target("bo3")
        plan, _ = BPF.plan_resize(
            self.project, ["texture_assets/ground_diffuse_col.png"], spec,
            size_map={"texture_assets/ground_diffuse_col.png": 4096})
        self.assertEqual(plan[0]["size_after"], [4096, 4096])

    def test_apply_resize_writes_and_reports_bytes_saved(self):
        spec = bw_target.validate_target("bo3")
        plan, _ = BPF.plan_resize(
            self.project,
            ["texture_assets/hero_face_col.png",
             "texture_assets/ground_diffuse_col.png",
             "texture_assets/wall_nog.png"], spec)
        hero_before = os.path.getsize(
            os.path.join(self.project, "texture_assets/hero_face_col.png"))
        bdir, _m = BPF.backup_files(
            [os.path.join(self.project, "texture_assets/hero_face_col.png"),
             os.path.join(self.project, "texture_assets/ground_diffuse_col.png"),
             os.path.join(self.project, "texture_assets/wall_nog.png")],
            self.project)
        results = BPF.apply_resize(self.project, plan, spec)
        self.assertEqual(len(results), 3)
        for r in results:
            self.assertTrue(BPF.is_pow2(r["size_after"][0]))
            self.assertTrue(BPF.is_pow2(r["size_after"][1]))
            self.assertLess(r["pixels_after"], r["pixels_before"])
        with Image.open(os.path.join(self.project,
                                     "texture_assets/hero_face_col.png")) as im:
            self.assertEqual(im.size, (4096, 4096))
        # Pixels: 8192^2 -> 4096^2 is exactly 1/4; -> 2048^2 is 1/16.
        hero = [r for r in results if "hero" in r["path"]][0]
        self.assertEqual(hero["pixels_after"] * 4, hero["pixels_before"])
        std = [r for r in results if "ground" in r["path"]][0]
        self.assertEqual(std["pixels_after"] * 16, std["pixels_before"])

    def test_normal_map_is_renormalised_not_lanczos(self):
        spec = bw_target.validate_target("bo3")
        plan, _ = BPF.plan_resize(
            self.project, ["texture_assets/wall_nog.png"], spec)
        BPF.backup_files([os.path.join(self.project, "texture_assets/wall_nog.png")],
                         self.project)
        BPF.apply_resize(self.project, plan, spec)
        with Image.open(os.path.join(self.project, "texture_assets/wall_nog.png")) as im:
            arr = np.asarray(im).astype(np.float64) / 255.0 * 2.0 - 1.0
        xyz = arr[:, :, :3]
        # The source fixture encodes full XYZ normals; after a
        # renormalised resample the decoded vectors must be ~unit length
        # (a raw LANCZOS resample of the channels would shorten them
        # wherever neighbouring normals disagree).
        ln = np.linalg.norm(xyz, axis=2)
        self.assertTrue(np.all(ln > 0.99),
                        "renormalised normals must stay unit length (min %.3f)"
                        % float(ln.min()))

    def test_dry_run_writes_nothing(self):
        spec = bw_target.validate_target("bo3")
        args = _args("resize-textures", self.project, write=False,
                     checker_report=self.report)
        before = {p: _sha(os.path.join(self.project, p)) for p in
                  ["texture_assets/hero_face_col.png",
                   "texture_assets/ground_diffuse_col.png"]}
        BPF.cmd_resize(args)
        for p, h in before.items():
            self.assertEqual(_sha(os.path.join(self.project, p)), h)


def _args(cmd, project, write=False, **kw):
    """Build an argparse.Namespace like the CLI would, for direct calls."""
    parser = BPF.build_parser()
    argv = [cmd, project]
    if write:
        argv.append("--write")
    for k, v in kw.items():
        flag = "--" + k.replace("_", "-")
        if isinstance(v, bool):
            if v:
                argv.append(flag)
        elif isinstance(v, list):
            argv.extend([flag] + [str(x) for x in v])
        elif v is not None:
            argv.extend([flag, str(v)])
    argv.extend(["--out", os.path.join(tempfile.gettempdir(), "bo3fixes_out")])
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# 2. Missing files (18)
# ---------------------------------------------------------------------------

class TestMissing(FixtureProject):
    def test_parse_checker_report_lists_all_18(self):
        parsed = BPF.parse_checker_report(self.report)
        self.assertEqual(len(parsed["missing_files"]), 18)
        self.assertEqual(len(parsed["oversized_textures"]), 2)

    def test_missing_file_list_accuracy(self):
        parsed = BPF.parse_checker_report(self.report)
        found, counts = BPF.plan_missing_fixes(self.project, parsed["missing_files"])
        self.assertEqual(counts, {"total": 18, "present": 2, "relinkable": 6,
                                  "ambiguous": 4, "missing": 6})
        rel = [f for f in found if f["status"] == "relinkable"]
        self.assertEqual(len(rel), 6)
        for f in rel:
            self.assertTrue(f["candidate"].endswith(os.path.basename(f["path"])))
            self.assertTrue(f["referenced_by"])
        gone = [f for f in found if f["status"] == "missing"]
        self.assertEqual(len(gone), 6)
        for f in gone:
            self.assertTrue(f["referenced_by"])

    def test_relink_rewrites_reference_and_nothing_is_faked(self):
        parsed = BPF.parse_checker_report(self.report)
        found, _ = BPF.plan_missing_fixes(self.project, parsed["missing_files"])
        gdt = os.path.join(self.project, "source_data/materials.gdt")
        bdir, _m = BPF.backup_files([gdt], self.project)
        edits = BPF.apply_relinks(self.project, found)
        self.assertEqual(len(edits), 6)
        text = open(gdt, encoding="utf-8").read()
        self.assertNotIn("source_data/textures/missing_rel_0.png", text)
        self.assertIn("texture_assets/elsewhere/missing_rel_0.png", text)
        # No placeholder file was ever created for a genuinely missing file.
        for i in range(6):
            self.assertFalse(os.path.exists(os.path.join(
                self.project, "source_data/sounds/gone_%d.wav" % i)))
        # Restore is byte-identical.
        BPF.restore_backup(os.path.join(bdir, "backup_manifest.json"))
        self.assertIn("source_data/textures/missing_rel_0.png",
                      open(gdt, encoding="utf-8").read())

    def test_text_report_parsing(self):
        p = os.path.join(self.tmp, "checker.txt")
        with open(p, "w") as f:
            f.write("ERROR missing file: source_data/sounds/gone_0.wav "
                    "referenced by soundaliases/zm_test.csv:31\n")
            f.write("model barrel: material x texture not found: "
                    "texture_assets/hero_face_col.png 8192x8192\n")
            f.write("some unrelated line about the weather\n")
        parsed = BPF.parse_checker_report(p)
        self.assertEqual(len(parsed["missing_files"]), 1)
        self.assertEqual(len(parsed["oversized_textures"]), 1)
        self.assertEqual(len(parsed["unparsed_lines"]), 1)


# ---------------------------------------------------------------------------
# 3. Sound list split
# ---------------------------------------------------------------------------

class TestSplit(FixtureProject):
    def test_split_completeness_no_loss_no_dupe(self):
        loaded = BPF.load_sound_list(self.sound_list)
        self.assertEqual(len(loaded["names"]), 47)
        split = BPF.split_sound_list(loaded, max_per_list=25)
        self.assertTrue(BPF.verify_split(loaded, split["part_a"], split["part_b"]))
        self.assertEqual(split["manifest"]["part_a_count"]
                         + split["manifest"]["part_b_count"], 47)
        self.assertLessEqual(split["manifest"]["part_a_count"], 25)
        self.assertLessEqual(split["manifest"]["part_b_count"], 25)
        # Categories stay whole: every alias of a category lands in one part.
        cat_of = {nm: BPF._category_of(nm, loaded["rows"][i], loaded.get("header"))
                  for i, nm in enumerate(loaded["names"])}
        for cat in set(cat_of.values()):
            in_a = [nm for nm in split["manifest"]["part_a_aliases"]
                    if cat_of[nm] == cat]
            in_b = [nm for nm in split["manifest"]["part_b_aliases"]
                    if cat_of[nm] == cat]
            self.assertTrue(bool(in_a) != bool(in_b),
                            "category %r split across both parts" % cat)

    def test_split_balanced_without_limit(self):
        loaded = BPF.load_sound_list(self.sound_list)
        split = BPF.split_sound_list(loaded, max_per_list=None)
        self.assertEqual(split["manifest"]["part_a_count"]
                         + split["manifest"]["part_b_count"], 47)
        self.assertIn("NONE", split["manifest"]["limit_provenance"])

    def test_split_refuses_duplicate_alias(self):
        p = os.path.join(self.tmp, "dup.csv")
        with open(p, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["alias", "file"])
            w.writerow(["vo_a", "a.wav"])
            w.writerow(["vo_a", "b.wav"])
        loaded = BPF.load_sound_list(p)
        with self.assertRaises(BPF.FixRefusal) as ctx:
            BPF.split_sound_list(loaded)
        self.assertEqual(ctx.exception.code, "SPLIT_REFUSED_DUPLICATE")

    def test_split_refuses_impossible_limit(self):
        loaded = BPF.load_sound_list(self.sound_list)
        # sfx alone has 15 entries; a limit of 10 cannot hold a whole category.
        with self.assertRaises(BPF.FixRefusal) as ctx:
            BPF.split_sound_list(loaded, max_per_list=10)
        self.assertEqual(ctx.exception.code, "SPLIT_REFUSED_CATEGORY_TOO_LARGE")

    def test_split_refuses_when_a_file_loads_the_list_by_name(self):
        # A zone file that includes zm_blackwing.csv by name: splitting
        # would leave it pointing at a list that no longer holds all aliases.
        with open(os.path.join(self.project, "zone_test.zone"), "w") as f:
            f.write("soundalias, soundaliases/zm_blackwing.csv\n")
        loaded = BPF.load_sound_list(self.sound_list)
        refs = BPF.check_split_references(self.project, self.sound_list, loaded)
        self.assertEqual(len(refs["breaking"]), 1)
        self.assertEqual(refs["breaking"][0]["file"], "zone_test.zone")
        args = _args("split-sounds", self.project, write=True,
                     sound_list=self.sound_list, max_per_list=25)
        with self.assertRaises(BPF.FixRefusal) as ctx:
            BPF.cmd_split(args)
        self.assertEqual(ctx.exception.code, "SPLIT_WOULD_BREAK_REFERENCE")
        # And nothing was written: no part files exist.
        self.assertFalse(os.path.exists(
            os.path.join(self.project, "soundaliases/zm_blackwing_part_a.csv")))

    def test_split_writes_round_trips_and_preserves_header(self):
        loaded = BPF.load_sound_list(self.sound_list)
        split = BPF.split_sound_list(loaded, max_per_list=25)
        BPF.verify_split(loaded, split["part_a"], split["part_b"])
        bdir, _m = BPF.backup_files([self.sound_list], self.project)
        out_a = os.path.join(self.project, "soundaliases/zm_blackwing_part_a.csv")
        out_b = os.path.join(self.project, "soundaliases/zm_blackwing_part_b.csv")
        files = BPF.write_split_files(loaded, split, out_a, out_b)
        self.assertEqual(files["part_a"]["count"] + files["part_b"]["count"], 47)
        for path in (out_a, out_b):
            with open(path, newline="") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0], ["alias", "file", "category"])
        names = []
        for path in (out_a, out_b):
            names += BPF.load_sound_list(path)["names"]
        self.assertEqual(sorted(names), sorted(loaded["names"]))


# ---------------------------------------------------------------------------
# End-to-end CLI (dry run + write)
# ---------------------------------------------------------------------------

class TestCLI(FixtureProject):
    def test_fix_all_dry_run_writes_only_reports(self):
        args = _args("fix-all", self.project, write=False,
                     checker_report=self.report, sound_list=self.sound_list,
                     max_per_list=25, apply_relink=True)
        # fix-all needs the sound list via --sound-list; the checker
        # report also names the textures and the 18 missing files.
        rc = BPF.cmd_fix_all(args)
        self.assertEqual(rc, 1)  # 6 genuinely missing files remain: expected
        out = os.path.join(tempfile.gettempdir(), "bo3fixes_out")
        for name in ("resize_report.json", "missing_files_report.json",
                     "sound_split_manifest.json"):
            self.assertTrue(os.path.isfile(os.path.join(out, name)), name)

    def test_resize_cli_write_end_to_end(self):
        args = _args("resize-textures", self.project, write=True,
                     checker_report=self.report, target="bo3")
        rc = BPF.cmd_resize(args)
        self.assertEqual(rc, 0)
        with Image.open(os.path.join(self.project,
                                     "texture_assets/hero_face_col.png")) as im:
            self.assertEqual(im.size, (4096, 4096))
        with Image.open(os.path.join(self.project,
                                     "texture_assets/ground_diffuse_col.png")) as im:
            self.assertEqual(im.size, (2048, 2048))
        # Backup exists and verifies.
        bdirs = [d for d in os.listdir(os.path.join(self.project, "backups"))]
        self.assertEqual(len(bdirs), 1)
        manifest = os.path.join(self.project, "backups", bdirs[0],
                                "backup_manifest.json")
        report = BPF.restore_backup(manifest)
        self.assertEqual(len(report["restored"]), 2)
        with Image.open(os.path.join(self.project,
                                     "texture_assets/hero_face_col.png")) as im:
            self.assertEqual(im.size, (8192, 8192))


if __name__ == "__main__":
    unittest.main(verbosity=2)
