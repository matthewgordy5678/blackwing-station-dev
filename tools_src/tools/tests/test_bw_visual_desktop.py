"""Exercise the actual Tk controls, worker thread and user-visible results."""
from __future__ import annotations

from contextlib import ExitStack
import json
from pathlib import Path
import runpy
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
UI = runpy.run_path(str(TOOLS / "bw_visual_fidelity.pyw"), run_name="bw_visual_desktop_test")


class DesktopTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk display unavailable: {exc}")
        self.root.withdraw()
        self.root.attributes("-alpha", 0)
        self.addCleanup(self.root.destroy)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.errors = []
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc[1])
        self.app = UI["VisualFidelityApp"](self.root)
        self.root.deiconify()
        self.root.update()
        self.app.output.set(str(self.base / "reports"))
        self.ref = self.base / "ref" / "room.png"
        self.got = self.base / "got" / "room.png"
        for p, color in ((self.ref, "blue"), (self.got, "red")):
            p.parent.mkdir()
            Image.new("RGBA", (32, 16), color).save(p)
        self.app.reference.set(str(self.ref))
        self.app.candidate.set(str(self.got))
        self.stack = self.enterContext(ExitStack())
        self.failure = self.stack.enter_context(patch("tkinter.messagebox.showerror"))
        self.warning = self.stack.enter_context(patch("tkinter.messagebox.showwarning"))

    def finish(self):
        deadline = time.monotonic() + 12
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.root.update()
        self.assertFalse(self.app.busy)
        self.assertEqual(self.errors, [])
        self.assertFalse(self.failure.called, self.failure.call_args)
        self.assertFalse(self.warning.called, self.warning.call_args)

    def folders(self):
        self.app.mode.set("folders")
        self.app._mode_changed()
        self.app.reference.set(str(self.ref.parent))
        self.app.candidate.set(str(self.got.parent))
        self.root.update()

    def test_pair_heatmap_wipe_slider_and_reopen(self):
        app = self.app
        app.run.invoke()
        self.finish()
        self.assertIn("1/1 compared", app.status.get())
        self.assertIn("RGB 100.00%", app.caption.cget("text"))
        self.assertIn("heat_photo", app.previews)
        app.tabs.select(app.swipe)
        self.root.update()
        self.assertIn("split_photo", app.previews)
        for value, color in ((0, (255, 0, 0)), (100, (0, 0, 255))):
            app.slider.set(value)
            self.root.update()
            photo = app.previews["split_photo"]
            self.assertEqual(self.root.tk.call(str(photo), "get", 5, 5), color)
        with patch("tkinter.filedialog.askopenfilename", return_value=str(app.last_path)):
            app._open_report()
        self.root.update()
        self.assertEqual(app.sources, {})
        self.assertIn("heat_photo", app.previews)
        app.tabs.select(app.swipe)
        self.root.update()
        self.assertNotIn("split_photo", app.previews)
        self.assertEqual(self.errors, [])

    def test_folder_filter_and_second_run_keep_original_results(self):
        self.folders()
        app = self.app
        self.assertTrue(app.limit_entry.winfo_ismapped())
        Image.new("RGB", (4, 4)).save(self.ref.parent / "missing.png")
        app.limit.set("50")
        app.run.invoke()
        self.finish()
        self.assertEqual(len(app.table.get_children()), 2)
        self.assertIn("1 missing", app.status.get())
        self.assertEqual(app.selected, 0)
        app.filter.set("Over limit")
        self.root.update()
        self.assertEqual(app.selected, 1)
        self.assertEqual(len(app.table.get_children()), 1)
        self.assertIn("heat_photo", app.previews)
        app.filter.set("nowhere")
        self.root.update()
        self.assertIsNone(app.selected)
        self.assertEqual(app.previews, {})
        path = app.last_path
        before = path.read_bytes()
        app.run.invoke()
        self.finish()
        self.assertNotEqual(path, app.last_path)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(app.filter.get(), "")

    def test_reopened_heatmap_is_checked_against_its_file_hash(self):
        app = self.app
        app.run.invoke()
        self.finish()
        Image.new("RGB", (32, 16), "white").save(app.last_path.parent / "difference_heatmap.png")
        with patch("tkinter.filedialog.askopenfilename", return_value=str(app.last_path)):
            app._open_report()
        self.root.update()
        self.assertNotIn("heat_photo", app.previews)
        text = app.canvas.itemcget(app.canvas.find_all()[0], "text")
        self.assertIn("SHA-256 mismatch", text)
        self.assertEqual(self.errors, [])

    def test_template_only_prefills_evidence_from_the_selected_pair(self):
        app = self.app
        other = self.ref.parent / "after.png"
        Image.new("RGB", (32, 16)).save(other)
        app.candidate.set(str(other))
        app.run.invoke()
        self.finish()
        record = self.ref.parent / "capture.json"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(record)):
            app.template_button.invoke()
            data = json.loads(record.read_text("utf-8"))
            self.assertEqual(data["candidate"]["screenshot"], "after.png")
            self.assertEqual(data["source"]["screenshot_sha256"], app.result["items"][0]["reference_sha256"])
            self.assertEqual(data["source"]["capture"]["resolution"], [32, 16])
            self.assertEqual(data["source"]["capture"]["camera_position"], [None, None, None])
            self.assertEqual(data["candidate"]["capture_timestamp_utc"], "")
            before = record.read_bytes()
            app.template_button.invoke()
            self.warning.assert_called_once()
            self.warning.reset_mock()
            self.assertEqual(before, record.read_bytes())
        app.mode.set("captures")
        app._mode_changed()
        self.root.update()
        self.assertFalse(app.fields[1][1].winfo_ismapped())
        app.reference.set(str(self.ref.parent))
        app.run.invoke()
        self.finish()
        self.assertIn("1 invalid", app.status.get())
        self.assertIn("run_id", app.caption.cget("text"))

    def test_invalid_limit_and_input_errors_do_not_start_or_leave_stale_results(self):
        self.folders()
        self.app.limit.set("NaN")
        self.app.run.invoke()
        self.warning.assert_called_once()
        self.assertFalse(self.app.busy)
        self.assertFalse(Path(self.app.output.get()).exists())
        self.app.limit.set("")
        self.app.run.invoke()
        self.warning.reset_mock()
        self.finish()
        self.app.output.set(str(self.ref.parent))
        self.app.run.invoke()
        deadline = time.monotonic() + 10
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.failure.assert_called_once()
        self.assertIsNone(self.app.last_path)
        self.assertEqual(self.app.table.get_children(), ())
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
