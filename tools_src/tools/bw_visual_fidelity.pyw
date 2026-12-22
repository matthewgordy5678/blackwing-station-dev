"""Blackwing Studio UI for matched screenshot visual regression reports."""
from __future__ import annotations
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass

import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from PIL import Image, ImageTk

from bw_visual_fidelity import compare


class VisualFidelityApp:
    def __init__(self, root):
        self.root = root
        root.title("Blackwing Visual Fidelity")
        root.geometry("820x610")
        self.reference = tk.StringVar()
        self.candidate = tk.StringVar()
        self.output = tk.StringVar(value=str(Path.cwd() / "visual_regression_report"))
        form = tk.Frame(root, padx=12, pady=12)
        form.pack(fill="x")
        self._row(form, 0, "Reference image", self.reference, self._pick_reference)
        self._row(form, 1, "Converted image", self.candidate, self._pick_candidate)
        self._row(form, 2, "Report folder", self.output, self._pick_output)
        tk.Label(form, text="Use the same camera, resolution, exposure, graphics settings, and route for both captures.",
                 anchor="w", justify="left").grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        actions = tk.Frame(form)
        actions.grid(row=4, column=0, columnspan=3, sticky="w", pady=6)
        tk.Button(actions, text="Compare images", command=self._compare).pack(side="left", padx=(0, 8))
        tk.Button(actions, text="Open comparison.json", command=self._open_report).pack(side="left")
        self.report = ScrolledText(root, wrap="word", height=24, font=("Consolas", 10))
        self.report.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.preview = tk.Label(root, text="Difference heatmap appears here after comparison.", anchor="w")
        self.preview.pack(fill="x", padx=12, pady=(0, 10))
        self.preview_image = None
        self.report.insert("end", "Select a reference and converted screenshot. The comparison is offline image evidence, not runtime certification.\n")

    def _row(self, parent, row, label, var, picker):
        tk.Label(parent, text=label, anchor="w").grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
        tk.Entry(parent, textvariable=var, width=76).grid(row=row, column=1, sticky="ew", pady=3)
        tk.Button(parent, text="Browse…", command=picker).grid(row=row, column=2, padx=(8, 0), pady=3)
        parent.grid_columnconfigure(1, weight=1)

    def _pick(self, var, title, directory=False):
        chosen = filedialog.askdirectory(title=title) if directory else filedialog.askopenfilename(
            title=title, filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"), ("All files", "*.*")])
        if chosen:
            var.set(chosen)

    def _pick_reference(self): self._pick(self.reference, "Choose reference screenshot")
    def _pick_candidate(self): self._pick(self.candidate, "Choose converted screenshot")
    def _pick_output(self): self._pick(self.output, "Choose report folder", directory=True)

    def _compare(self):
        if not self.reference.get() or not self.candidate.get():
            messagebox.showwarning("Images required", "Choose both reference and converted screenshots.")
            return
        try:
            result = compare(Path(self.reference.get()), Path(self.candidate.get()), Path(self.output.get()))
        except Exception as exc:  # report invalid files and dimension mismatch to the user
            messagebox.showerror("Comparison failed", str(exc))
            return
        self.report.delete("1.0", "end")
        self.report.insert("end", json.dumps(result, indent=2, allow_nan=False))
        heatmap = Path(self.output.get()) / result["heatmap"]
        self.report.insert("end", "\n\nHeatmap: " + str(heatmap))
        self._show_heatmap(heatmap)

    def _open_report(self):
        path = filedialog.askopenfilename(title="Open a visual regression report", filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            content = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Report could not be opened", str(exc))
            return
        self.report.delete("1.0", "end")
        self.report.insert("end", json.dumps(content, indent=2, allow_nan=False))
        heatmap = Path(path).parent / content.get("heatmap", "")
        if heatmap.is_file():
            self._show_heatmap(heatmap)

    def _show_heatmap(self, path):
        try:
            with Image.open(path) as image:
                image.thumbnail((640, 360))
                self.preview_image = ImageTk.PhotoImage(image.copy())
            self.preview.configure(image=self.preview_image, text="")
        except OSError as exc:
            self.preview.configure(image="", text="Heatmap preview unavailable: %s" % exc)


if __name__ == "__main__":
    root = tk.Tk()
    VisualFidelityApp(root)
    root.mainloop()
