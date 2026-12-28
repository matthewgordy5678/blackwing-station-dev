"""A saved report never authorizes opening paths to the original screenshots."""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from bw_visual_batch import compare_set
from bw_visual_review import heat_path, load_review, percent, write_review


class InspectPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls = [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for name, value in attrs:
            if name in ("href", "src"):
                self.urls.append(value)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "review"
        for folder, color in (("ref", "red"), ("got", "green")):
            path = self.root / folder
            path.mkdir()
            Image.new("RGBA", (6, 6), color).save(path / "start.png")
        self.report = compare_set(self.root / "ref", self.root / "got", self.out, max_change_pct=1)
        self.heat = self.report["items"][0]["heatmap"]

    def _load(self, obj):
        f = self.root / "supplied.json"
        f.write_text(json.dumps(obj), encoding="utf-8")
        return load_review(f)

    def test_report_reopens_with_only_local_heatmaps(self):
        self.assertEqual(load_review(self.out / "batch.json"), self.report)
        row = self.report["items"][0]
        self.assertEqual(heat_path(self.out, row), self.out.resolve() / self.heat)
        p = self.out / row["report"]
        self.assertEqual(load_review(p)["items"][0]["metrics"], row["metrics"])
        self.assertFalse(list(self.out.rglob("start.png")))

    def test_v1_pair_without_combined_fraction_is_readable_and_not_estimated(self):
        pair = json.loads((self.out / self.report["items"][0]["report"]).read_text("utf-8"))
        del pair["metrics"]["visual_changed_pixel_fraction"]
        del pair["metrics"]["visual_changed_pixels"]
        del pair["reference_sha256"], pair["candidate_sha256"]
        loaded = self._load(pair)["items"][0]
        self.assertNotIn("visual_changed_pixel_fraction", loaded["metrics"])
        self.assertEqual(percent(loaded["metrics"].get("visual_changed_pixel_fraction")), "—")

    def test_report_paths_must_use_known_locations(self):
        for path in ("../private.png", "/foo/secret.png", "views/../difference_heatmap.png",
                     r"\\remote\share\report.png", "https://example.invalid/view", "D:/a.png", None):
            with self.subTest(path=path):
                data = copy.deepcopy(self.report)
                data["items"][0]["heatmap"] = path
                with self.assertRaises(ValueError):
                    self._load(data)
                with self.assertRaises(ValueError):
                    heat_path(self.out, data["items"][0])
        with patch("bw_visual_review._linked", return_value=True):
            with self.assertRaisesRegex(ValueError, "Linked"):
                heat_path(self.out, self.report["items"][0])

    def test_inconsistent_or_malformed_report_does_not_reopen(self):
        for key, value in (("counts", {}), ("complete", False), ("version", 999),
                           ("items", []), ("max_change_pct", float("nan")), ("items", [42])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self._load(dict(self.report, **{key: value}))
        for key, value in (("metrics", {}), ("bounds", [-1, 0, 3, 2]), ("over_limit", False),
                           ("status", "exactly"), ("issue", False), ("width", True)):
            data = copy.deepcopy(self.report)
            data["items"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self._load(data)

    def test_html_escapes_text_and_uses_only_relative_links(self):
        self.report["items"][0]["view"] = '<script>alert(1)</script> & "A"'
        write_review(self.out, self.report)
        page = (self.out / "review.html").read_text("utf-8")
        parsed = InspectPage()
        parsed.feed(page)
        self.assertNotIn("script", parsed.tags)
        self.assertIn("&lt;script&gt;", page)
        self.assertEqual(parsed.tags.count("details"), 1)
        self.assertEqual(set(parsed.urls), {self.heat, self.report["items"][0]["report"], "batch.json"})
        for url in parsed.urls:
            self.assertTrue((self.out / url).is_file())
        self.assertNotIn(str(self.root), page)
        self.assertIn("Over limit", page)

    def test_small_changes_are_not_rounded_to_zero(self):
        self.assertEqual(percent(0), "0.00%")
        self.assertEqual(percent(1e-8), "<0.01%")
        self.assertEqual(percent(1 - 1e-8), ">99.99%")


if __name__ == "__main__":
    unittest.main()
