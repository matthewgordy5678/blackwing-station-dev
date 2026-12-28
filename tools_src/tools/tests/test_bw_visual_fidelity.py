"""Focused regression tests for matched-image fidelity and cutout detection."""
import tempfile
import unittest
from pathlib import Path
import sys
import json
import runpy

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from bw_visual_fidelity import compare, _mean_ssim  # noqa: E402


class VisualFidelityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.reference = self.root / "reference.png"
        self.candidate = self.root / "candidate.png"

    def tearDown(self):
        self.tmp.cleanup()

    def _save(self, path, array):
        Image.fromarray(array, "RGBA").save(path)

    def _compare(self):
        return compare(self.reference, self.candidate, self.root / "report")["metrics"]

    def test_identical_images_have_zero_error_and_perfect_similarity(self):
        image = np.full((32, 32, 4), [72, 110, 145, 255], dtype=np.uint8)
        self._save(self.reference, image)
        self._save(self.candidate, image.copy())
        report = compare(self.reference, self.candidate, self.root / "identical")
        metrics = report["metrics"]
        self.assertTrue(report["exact_match"])
        self.assertEqual(metrics["rgb_mae_0_1"], 0.0)
        self.assertEqual(metrics["alpha_mae_0_1"], 0.0)
        self.assertIsNone(metrics["rgba_psnr_db"])
        self.assertAlmostEqual(metrics["global_luminance_ssim"], 1.0)
        self.assertAlmostEqual(metrics["local_luminance_ssim_11x11"], 1.0)

    def test_detects_color_and_transparency_differences_separately(self):
        base = np.zeros((32, 32, 4), dtype=np.uint8)
        base[:, :] = [100, 100, 100, 255]
        changed = base.copy()
        changed[8:16, 8:16, :3] = [210, 30, 20]
        changed[20:26, 20:26, 3] = 0
        self._save(self.reference, base)
        self._save(self.candidate, changed)
        metrics = self._compare()
        self.assertGreater(metrics["rgb_mae_0_1"], 0)
        self.assertGreater(metrics["rgb_changed_pixel_fraction_gt_8_255"], 0)
        self.assertGreater(metrics["alpha_mae_0_1"], 0)
        self.assertGreater(metrics["alpha_changed_pixel_fraction_gt_1_255"], 0)
        self.assertIsNotNone(metrics["local_luminance_ssim_11x11"])

    def test_alpha_only_cutout_change_is_located_and_shown_in_heatmap(self):
        base = np.zeros((32, 40, 4), dtype=np.uint8)
        base[:, :] = [120, 120, 120, 255]
        changed = base.copy()
        changed[9:17, 22:31, 3] = 0
        self._save(self.reference, base)
        self._save(self.candidate, changed)
        report = compare(self.reference, self.candidate, self.root / "alpha_only")
        self.assertEqual(report["changed_region_bbox_xyxy"], None)
        self.assertEqual(report["alpha_changed_region_bbox_xyxy"], [22, 9, 31, 17])
        self.assertEqual(report["visual_changed_region_bbox_xyxy"], [22, 9, 31, 17])
        heat = np.asarray(Image.open(self.root / "alpha_only" / "difference_heatmap.png"))
        self.assertGreater(int(heat[12, 26, 0]), 0)
        self.assertEqual(int(heat[2, 2, 0]), 0)

    def test_detects_missing_visual_element_with_location(self):
        base = np.zeros((48, 64, 4), dtype=np.uint8)
        base[:, :] = [24, 24, 24, 255]
        with_element = base.copy()
        with_element[12:28, 40:54, :3] = [255, 220, 80]
        self._save(self.reference, with_element)
        self._save(self.candidate, base)
        report = compare(self.reference, self.candidate, self.root / "missing")
        self.assertFalse(report["exact_match"])
        self.assertGreater(report["metrics"]["rgb_changed_pixel_fraction_gt_8_255"], 0.05)
        self.assertEqual(report["changed_region_bbox_xyxy"], [40, 12, 54, 28])
        self.assertLess(report["metrics"]["local_luminance_ssim_11x11"], 1.0)
        self.assertTrue((self.root / "missing" / "difference_heatmap.png").is_file())

    def test_rejects_unmatched_capture_dimensions(self):
        self._save(self.reference, np.zeros((8, 8, 4), dtype=np.uint8))
        self._save(self.candidate, np.zeros((9, 8, 4), dtype=np.uint8))
        with self.assertRaisesRegex(ValueError, "dimensions differ"):
            self._compare()

    def test_equal_brightness_color_swap_is_visible(self):
        self._save(self.reference, np.full((64, 64, 4), [255, 0, 0, 255], np.uint8))
        self._save(self.candidate, np.full((64, 64, 4), [0, 75, 9, 255], np.uint8))
        metrics = self._compare()
        self.assertGreater(metrics["local_luminance_ssim_11x11"], .999)
        self.assertEqual(metrics["visual_changed_pixels"], 4096)
        with Image.open(self.root / "report/difference_heatmap.png") as im:
            self.assertEqual(im.getpixel((1, 1))[0], 255)

    def test_flat_one_level_change_has_correct_local_ssim_at_full_size(self):
        # Float32 integrals previously yielded a score near 0.53 here.
        for path, value in ((self.reference, 170), (self.candidate, 169)):
            Image.new("RGB", (1024, 768), (value,) * 3).save(path)
        metrics = self._compare()
        a, b = 170 / 255, 169 / 255
        expected = (2*a*b + 0.0001) / (a*a + b*b + 0.0001)
        for key in ("global_luminance_ssim", "local_luminance_ssim_11x11"):
            self.assertAlmostEqual(metrics[key], expected, places=7)

    def test_local_windows_cross_strip_boundary_exactly_once(self):
        rng = np.random.default_rng(123)
        a = rng.integers(0, 256, size=(519, 512, 4), dtype=np.uint8)
        b = a.copy()
        b[509:518, :, :3] = 255
        self._save(self.reference, a)
        self._save(self.candidate, b)
        report = compare(self.reference, self.candidate, self.root / "strips")
        luma = np.array([.2126, .7152, .0722]) / 255
        full = _mean_ssim(a[..., :3] @ luma, b[..., :3] @ luma)
        self.assertAlmostEqual(report["metrics"]["local_luminance_ssim_11x11"], full, places=9)
        self.assertEqual(report["visual_changed_region_bbox_xyxy"], [0, 509, 512, 518])

    def test_byte_cutoffs_for_all_shades_and_overlap_not_double_counted(self):
        a = np.zeros((3, 248, 4), np.uint8)
        a[..., :] = np.arange(248, dtype=np.uint8)[None, :, None]
        b = a + np.array([8, 8, 8, 1], np.uint8)
        b[0, 0, 0] += 1
        b[0, 1, 3] += 1
        b[1, 2, [0, 3]] += 1
        self._save(self.reference, a)
        self._save(self.candidate, b)
        metrics = self._compare()
        self.assertEqual(metrics["visual_changed_pixels"], 3)
        self.assertEqual(metrics["rgb_changed_pixel_fraction_gt_8_255"], 2 / (248 * 3))
        self.assertEqual(metrics["alpha_changed_pixel_fraction_gt_1_255"], 2 / (248 * 3))

    def test_single_pixel_and_tiny_images_use_finite_scores(self):
        for size in ((1, 1), (2, 40), (7, 4)):
            with self.subTest(size=size):
                Image.new("RGB", size, "black").save(self.reference)
                Image.new("RGB", size, "white").save(self.candidate)
                m = self._compare()
                self.assertAlmostEqual(m["local_luminance_ssim_11x11"], .0001 / 1.0001)
                self.assertEqual(m["rgb_mae_0_1"], 1.0)
                json.dumps(m, allow_nan=False)

    def test_single_pair_never_overwrites_a_source_heatmap(self):
        ref = self.root / "difference_heatmap.png"
        Image.new("RGB", (12, 9), "blue").save(ref)
        Image.new("RGB", (12, 9), "red").save(self.candidate)
        before = ref.read_bytes()
        with self.assertRaisesRegex(ValueError, "protect"):
            compare(ref, self.candidate, self.root)
        self.assertEqual(ref.read_bytes(), before)

    def test_asset_qa_compatibility_path_uses_the_same_engine(self):
        alias = runpy.run_path(str(TOOLS / "asset_qa/bw_visual_fidelity.py"))
        self.assertEqual(Path(alias["compare"].__code__.co_filename).resolve(),
                         (TOOLS / "bw_visual_fidelity.py").resolve())

    def test_studio_registry_points_to_gui_and_test_suite(self):
        registry = json.loads((TOOLS / "registry" / "visual_fidelity.json").read_text(encoding="utf-8"))
        self.assertEqual(registry["id"], "visual_fidelity")
        self.assertEqual(registry["category"], "test")
        self.assertTrue((TOOLS.parent / registry["script"].replace("\\", "/")).is_file())
        self.assertTrue((TOOLS.parent / registry["tests"].replace("\\", "/")).is_file())
        studio = runpy.run_path(str(TOOLS / "blackwing_studio.pyw"), run_name="studio_visual_fidelity_test")
        quality = next(group for group in studio["WORKSPACE_GROUPS"] if group["id"] == "quality")
        self.assertIn("visual_fidelity", quality["ids"])
        self.assertIn("visual_fidelity", quality["flow"])


if __name__ == "__main__":
    unittest.main()
