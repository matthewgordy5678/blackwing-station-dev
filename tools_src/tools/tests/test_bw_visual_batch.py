"""Set comparison, strict capture provenance, safe cancellation and CLI regression tests."""
from __future__ import annotations

from contextlib import redirect_stdout
import copy
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import bw_visual_batch as batch
from bw_visual_fidelity import main


def make_png(path, color="red", size=(10, 10)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", size, color).save(path)
    return path


def recorded(root):
    record = json.loads((TOOLS.parent / "data/visual_qa/capture_metadata_v2.json").read_text("utf-8"))
    record.update(run_id="run-1", asset_or_map="Test room")
    for side, color in (("source", "red"), ("candidate", "blue")):
        row = record[side]
        path = make_png(root / row["screenshot"], color)
        row.update(build_sha256=sha256(side.encode()).hexdigest(), asset_sha256="f"*64, profile_sha256="b"*64,
                   screenshot_sha256=sha256(path.read_bytes()).hexdigest(),
                   capture_timestamp_utc="2026-12-28T15:36:27Z")
        row["capture"].update({field: "fixed" for field in batch.TEXT_FIELDS})
        row["capture"].update(resolution=[10, 10], camera_position=[10.5, 7, 11],
                              camera_rotation_degrees=[0, 90, 0], vertical_fov_degrees=68)
    return record


class SetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.a, self.b, self.out = [self.base / name for name in ("reference", "candidate", "report")]
        self.a.mkdir()
        self.b.mkdir()

    def run_set(self, **kwargs):
        report = batch.compare_set(self.a, self.b, self.out, **kwargs)
        self.assertEqual(report, json.loads((self.out / "batch.json").read_text("utf-8")))
        self.assertFalse(report["native_bo7_verified"])
        self.assertNotIn(str(self.base), json.dumps(report))
        return report

    def test_paired_by_relative_path_and_case_not_flattened(self):
        for name in ("Kino/start.png", "Giant/start.png", "Giant/walk.png", "Upper/é.png"):
            make_png(self.a / name)
            make_png(self.b / name.upper(), "blue" if name.startswith("Kino") else "red")
        progress = []
        report = self.run_set(progress=lambda *args: progress.append(args))
        self.assertTrue(report["complete"])
        self.assertEqual(report["counts"]["compared"], 4)
        self.assertEqual(report["counts"]["exact"], 3)
        self.assertEqual([n for n, _, _ in progress], [1, 2, 3, 4])
        self.assertEqual(report["items"][0]["view"], "Kino/start.png")
        for row in report["items"]:
            self.assertIsNone(row["over_limit"])
            self.assertTrue((self.out / row["heatmap"]).is_file())
            self.assertTrue((self.out / row["report"]).is_file())

    def test_partial_coverage_and_unreadable_pairs_do_not_hide_valid_views(self):
        make_png(self.a / "absent.png")
        make_png(self.b / "extra.png")
        for path in (self.a, self.b):
            make_png(path / "good.png")
            make_png(path / "bad.png")
            make_png(path / "wrong.png", size=(10, 12 if path == self.b else 10))
        (self.b / "bad.png").write_bytes(b"corrupt")
        report = self.run_set()
        self.assertFalse(report["complete"])
        self.assertEqual(report["counts"], dict(total=5, compared=1, invalid=2, missing=1,
                                                extra=1, exact=1, changed=0, unreviewed=0, over_limit=0))
        self.assertEqual(report["items"][-1]["status"], "exact")
        self.assertFalse(any("metrics" in row for row in report["items"][:-1]))

    def test_review_limit_is_optional_and_strictly_greater(self):
        for name, count in [("a", 7), ("b", 8), ("c", 1)]:
            make_png(self.a / f"{name}.png")
            image = Image.new("RGBA", (10, 10), "red")
            image.paste("blue", (0, 0, count, 1))
            image.save(self.b / f"{name}.png")
        result = self.run_set(max_change_pct=7)
        self.assertTrue(result["complete"])
        self.assertEqual(result["counts"]["over_limit"], 1)
        self.assertEqual([r["view"] for r in result["items"]], ["b.png", "a.png", "c.png"])
        self.assertEqual([r["over_limit"] for r in result["items"]], [True, False, False])

    def test_reject_invalid_limits_before_writing(self):
        for limit in (float("nan"), float("inf"), -1., 100.1, True, "10"):
            with self.subTest(limit=limit), self.assertRaisesRegex(ValueError, "maximum"):
                self.run_set(max_change_pct=limit)
        self.assertFalse(self.out.exists())

    def test_empty_nested_or_duplicate_folders_never_pass(self):
        with self.assertRaisesRegex(ValueError, "No images"):
            self.run_set()
        make_png(self.a / "capture.png")
        for left, right, out in ((self.a, self.a, self.out), (self.a, self.b, self.a / "out"),
                                 (self.base, self.a, self.out), (self.a, self.b, self.b)):
            with self.subTest(right=right, out=out), self.assertRaises(ValueError):
                batch.compare_set(left, right, out)
        self.assertFalse(self.out.exists())

    def test_existing_report_never_overwritten(self):
        make_png(self.a / "one.png")
        make_png(self.b / "one.png")
        self.run_set()
        original = (self.out / "batch.json").read_bytes()
        make_png(self.b / "one.png", "blue")
        with self.assertRaisesRegex(ValueError, "empty"):
            self.run_set()
        self.assertEqual((self.out / "batch.json").read_bytes(), original)

    def test_failed_report_write_is_not_a_bad_screenshot(self):
        make_png(self.a / "one.png")
        make_png(self.b / "one.png")
        with patch("bw_visual_fidelity._write", side_effect=OSError("Disk full")):
            with self.assertRaisesRegex(OSError, "Disk full"):
                self.run_set()
        self.assertFalse((self.out / "batch.json").exists())

    def test_cancel_mid_pair_preserves_completed_views(self):
        for name in ("a.png", "b.png", "c.png"):
            make_png(self.a / name)
            make_png(self.b / name)
        current = []
        report = self.run_set(progress=lambda i, *_: current.append(i), cancelled=lambda: 2 in current)
        self.assertFalse(report["complete"])
        self.assertTrue(report["cancelled"])
        self.assertEqual(report["counts"]["unreviewed"], 2)
        self.assertEqual(report["counts"]["exact"], 1)
        self.assertEqual(current, [1, 2])
        self.assertFalse((self.out / "views/0002/comparison.json").exists())

    def test_linked_paths_and_large_trees_are_not_followed(self):
        make_png(self.a / "x.png")
        make_png(self.a / "y.png")
        with patch.object(batch, "_linked", return_value=True), self.assertRaisesRegex(ValueError, "linked"):
            self.run_set()
        with patch.object(batch, "MAX_ENTRIES", 1), self.assertRaisesRegex(ValueError, "smaller"):
            self.run_set()
        with patch.object(batch, "MAX_VIEWS", 1), self.assertRaisesRegex(ValueError, "at most"):
            self.run_set()
        self.assertFalse(self.out.exists())

    def test_record_validates_png_hashes_and_reports_declared_differences(self):
        record = recorded(self.a)
        path = self.a / "capture.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        report = batch.compare_set(self.a, None, self.out)
        self.assertTrue(report["complete"])
        self.assertEqual(report["mode"], "captures")
        row = report["items"][0]
        self.assertEqual(row["reference_sha256"], record["source"]["screenshot_sha256"])
        self.assertEqual(row["capture"]["record_sha256"], sha256(path.read_bytes()).hexdigest())
        self.assertEqual(row["capture"]["different_identifiers"], ["build_sha256"])
        self.assertNotIn("camera_position", json.dumps(report))

    def test_record_missing_tampered_invalid_or_misaligned_is_not_scored(self):
        base = recorded(self.a)
        for n, (field, value, reason) in enumerate([
            ("capture.camera_position", [0, 0, 0], "camera_position"),
            ("capture.camera_rotation_degrees", [0, None, 0], "camera_rotation_degrees"),
            ("capture.vertical_fov_degrees", 75, "vertical_fov"),
            ("capture.vertical_fov_degrees", float("nan"), "vertical_fov"),
            ("capture.resolution", [10, 11], "resolution"),
            ("capture.resolution", [10, False], "resolution"),
            ("capture.exposure", "different", "exposure"),
            ("capture.lighting_state", "", "lighting"),
            ("capture_timestamp_utc", "2026-12-28", "UTC"),
            ("capture_timestamp_utc", "2026-12-28T00:00:00-05:00", "UTC"),
            ("profile_sha256", "f"*63, "profile_sha256"),
            ("screenshot_sha256", "a"*64, "mismatch"),
            ("screenshot", "../outside.png", "local PNG"),
            ("screenshot", "D:\\photo.png", "local PNG"),
            ("screenshot", "no.png", "Missing"),
            ("screenshot", "reference.png", "separate files"),
        ]):
            with self.subTest(field=field, value=value):
                record = copy.deepcopy(base)
                target = record["candidate"]
                if field.startswith("capture."):
                    target = target["capture"]
                target[field.split(".")[-1]] = value
                (self.a / "capture.json").write_text(json.dumps(record), encoding="utf-8")
                report = batch.compare_set(self.a, None, self.out / str(n))
                row = report["items"][0]
                self.assertEqual(row["status"], "invalid")
                self.assertIn(reason, row["issue"])
                self.assertNotIn("metrics", row)
                self.assertFalse(report["complete"])

    def test_renamed_jpeg_and_false_recorded_resolution(self):
        record = recorded(self.a)
        p = self.a / "capture.json"
        for side in ("source", "candidate"):
            record[side]["capture"]["resolution"] = [20, 20]
        p.write_text(json.dumps(record), encoding="utf-8")
        row = batch.compare_set(self.a, None, self.out / "resolution")["items"][0]
        self.assertIn("actual", row["issue"])
        bad = self.a / "candidate.png"
        Image.new("RGB", (20, 20)).save(bad, format="JPEG")
        record["candidate"]["screenshot_sha256"] = sha256(bad.read_bytes()).hexdigest()
        p.write_text(json.dumps(record), encoding="utf-8")
        row = batch.compare_set(self.a, None, self.out / "format")["items"][0]
        self.assertIn("not a PNG", row["issue"])

    def test_bad_records_cannot_validate_shared_or_ambiguous_provenance(self):
        for directory, data in (("legacy", '{"schema":"blackwing.visual_capture/1"}'),
                                ("dup", '{"source":1,"source":2}'), ("large", " " * 65537),
                                ("bad", "not JSON"), ("empty", "[]")):
            d = self.a / directory
            d.mkdir()
            (d / "capture.json").write_text(data, encoding="utf-8")
        report = batch.compare_set(self.a, None, self.out)
        self.assertEqual(report["counts"]["invalid"], 5)
        self.assertFalse(list(self.out.rglob("comparison.json")))

    def test_cli_compatibility_and_review_exit_codes(self):
        a = make_png(self.a / "one.png")
        b = make_png(self.b / "one.png", "blue")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([str(a), str(b), "--out", str(self.out / "single")]), 0)
            args = ["--folders", str(self.a), str(self.b), "--out"]
            self.assertEqual(main(args + [str(self.out / "batch")]), 0)
            self.assertEqual(main(args + [str(self.out / "limit"), "--max-change-pct", "10"]), 1)
            make_png(self.b / "extra.png")
            self.assertEqual(main(args + [str(self.out / "partial")]), 1)
            record = recorded(self.a)
            (self.a / "capture.json").write_text(json.dumps(record), encoding="utf-8")
            self.assertEqual(main(["--captures", str(self.a), "--out", str(self.out / "capture")]), 0)


if __name__ == "__main__":
    unittest.main()
