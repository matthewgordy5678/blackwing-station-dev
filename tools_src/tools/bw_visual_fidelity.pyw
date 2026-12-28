"""Blackwing Studio desktop review for matched images, folders and recorded runs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from datetime import datetime

from PIL import Image, ImageTk

from bw_visual_batch import compare_set, validate_limit
from bw_visual_fidelity import ComparisonCancelled, _read_image, compare
from bw_visual_review import explain, heat_path, label, load_review, percent, single_report


def _run_directory(parent):
    # Preserve the old single-image output location on the first run.
    if not parent.exists() or (parent.is_dir() and not any(parent.iterdir())):
        return parent
    return parent / datetime.now().strftime("review_%Y%m%d_%H%M%S_%f")


def _record_template():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return json.loads((base / "data/visual_qa/capture_metadata_v2.json").read_text("utf-8-sig"))


class VisualFidelityApp:
    def __init__(self, root):
        self.root = root
        root.title("Blackwing Visual Fidelity")
        root.geometry("1050x730")
        root.minsize(900, 580)
        self.mode = tk.StringVar(value="images")
        self.reference = tk.StringVar()
        self.candidate = tk.StringVar()
        self.output = tk.StringVar(value=str(Path.cwd() / "visual_regression_report"))
        self.limit = tk.StringVar()
        self.filter = tk.StringVar()
        self.status = tk.StringVar(value="Choose two screenshots to compare.")
        self.note = tk.StringVar()
        self.focus = tk.StringVar(value="Select a view to inspect the differences.")
        self.evidence = tk.StringVar(value="Offline image review only. No game is launched.")
        self.busy = self.closing = False
        self.selected = None
        self.last_path = self.result = None
        self.sources = {}
        self.previews = {}
        self.messages = queue.SimpleQueue()
        self.stop = threading.Event()
        self._form()
        self._workspace()
        self._mode_changed()
        root.protocol("WM_DELETE_WINDOW", self._close)

    def _form(self):
        form = ttk.Frame(self.root, padding=(14, 12, 14, 0))
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        self.form = form
        modes = ttk.Frame(form)
        modes.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        self.inputs = []
        for text, value in (("Images", "images"), ("Folders", "folders"), ("Capture records", "captures")):
            button = ttk.Radiobutton(modes, value=value, text=text, variable=self.mode, command=self._mode_changed)
            button.pack(side="left", padx=(0, 10))
            self.inputs.append(button)
        open_button = ttk.Button(modes, text="Open report…", command=self._open_report)
        open_button.pack(side="right")
        self.inputs.append(open_button)
        self.template_button = ttk.Button(modes, text="Save capture template…", command=self._save_template)
        self.template_button.pack(side="right", padx=(0, 8))
        self.inputs.append(self.template_button)
        self.fields = []
        for row, var in enumerate((self.reference, self.candidate, self.output), 1):
            title = ttk.Label(form)
            entry = ttk.Entry(form, textvariable=var, width=40)
            picker = ttk.Button(form, text="Browse…", command=lambda n=row: self._pick(n))
            title.grid(row=row, column=0, sticky="w", padx=(0, 10))
            entry.grid(row=row, column=1, sticky="ew", pady=2)
            picker.grid(row=row, column=2, padx=(8, 0), pady=2)
            self.fields.append((title, entry, picker))
            self.inputs.extend((entry, picker))
        ttk.Label(form, textvariable=self.note, wraplength=790).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(5, 6))
        actions = ttk.Frame(form)
        actions.grid(row=5, column=0, columnspan=3, sticky="ew")
        self.run = ttk.Button(actions, command=self._compare)
        self.run.pack(side="left")
        self.stop_button = ttk.Button(actions, text="Cancel", command=self._cancel, state="disabled")
        self.stop_button.pack(side="left", padx=6)
        self.limit_group = ttk.Frame(actions)
        ttk.Label(self.limit_group, text="Max changed pixels (%)").pack(side="left")
        self.limit_entry = ttk.Entry(self.limit_group, width=7, textvariable=self.limit)
        self.limit_entry.pack(side="left", padx=5)
        self.inputs.append(self.limit_entry)
        ttk.Label(self.limit_group, text="Optional").pack(side="left")
        self.show_button = ttk.Button(actions, text="Show report folder", state="disabled", command=self._show_folder)
        self.show_button.pack(side="right")
        self.progress = ttk.Progressbar(form, mode="determinate", maximum=1)
        self.progress.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(9, 4))
        ttk.Label(form, textvariable=self.status, anchor="w", width=1).grid(
            row=7, column=0, columnspan=3, sticky="ew", pady=(0, 6))

    def _workspace(self):
        body = ttk.Frame(self.root, padding=(14, 0, 14, 10))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=4, uniform="panes")
        body.columnconfigure(1, weight=6, uniform="panes")
        body.rowconfigure(1, weight=1)
        search = ttk.Frame(body)
        search.grid(row=0, column=0, sticky="ew", pady=(0, 5), padx=(0, 10))
        ttk.Label(search, text="Find").pack(side="left", padx=(0, 6))
        ttk.Entry(search, width=12, textvariable=self.filter).pack(side="left", expand=True, fill="x")
        self.filter.trace_add("write", lambda *_: self._list())
        left = ttk.Frame(body)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        self.table = ttk.Treeview(left, columns=("name", "status", "change"), show="headings",
                                  selectmode="browse", height=6)
        for col, heading, width, anchor in (("name", "View", 148, "w"), ("status", "Result", 98, "w"),
                                             ("change", "Pixels", 76, "e")):
            self.table.heading(col, text=heading, anchor=anchor)
            self.table.column(col, width=width, minwidth=50, stretch=col == "name", anchor=anchor)
        bar = ttk.Scrollbar(left, command=self.table.yview)
        self.table.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.table.pack(side="left", expand=True, fill="both")
        self.table.bind("<<TreeviewSelect>>", self._select)
        ttk.Label(body, textvariable=self.focus, width=1, anchor="w").grid(
            row=0, column=1, sticky="ew", pady=(0, 5))
        self.tabs = ttk.Notebook(body)
        self.tabs.grid(row=1, column=1, sticky="nsew")
        self.heat = ttk.Frame(self.tabs)
        self.swipe = ttk.Frame(self.tabs)
        self.details = ttk.Frame(self.tabs)
        for panel, name in ((self.heat, "Heatmap"), (self.swipe, "Before / after"), (self.details, "Details")):
            self.tabs.add(panel, text=name)
        self.tabs.bind("<<NotebookTabChanged>>", self._preview)
        self.canvas = tk.Canvas(self.heat, height=100, width=100, background="#0d131b", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        ttk.Label(self.heat, text="Amber = color change     Violet = transparency change", anchor="center").pack(
            fill="x", pady=4)
        self.split = tk.Canvas(self.swipe, height=100, width=100, background="#0d131b", highlightthickness=0)
        self.split.pack(fill="both", expand=True)
        control = ttk.Frame(self.swipe)
        control.pack(fill="x", pady=3)
        ttk.Label(control, text="Reference").pack(side="left")
        ttk.Label(control, text="Converted").pack(side="right")
        self.slider = ttk.Scale(control, from_=0, to=100, value=50, command=self._draw_split)
        self.slider.pack(fill="x", expand=True, padx=8)
        for event in ("<Button-1>", "<B1-Motion>"):
            self.split.bind(event, self._drag)
        self.report = ScrolledText(self.details, width=20, height=5, wrap="word", font=("Consolas", 10))
        self.report.pack(fill="both", expand=True)
        self.report.configure(state="disabled")
        self.caption = ttk.Label(body, anchor="w", justify="left", wraplength=750)
        self.caption.grid(row=2, column=0, columnspan=2, pady=(7, 3), sticky="ew")
        ttk.Label(body, textvariable=self.evidence, wraplength=765).grid(
            row=3, column=0, columnspan=2, sticky="ew")
        for widget in (self.canvas, self.split):
            widget.bind("<Configure>", self._preview)

    def _mode_changed(self):
        mode = self.mode.get()
        info = {
            "images": ("Reference image", "Converted image", "Compare images",
                       "Use the same camera, exposure and resolution. Images are never aligned or resized for scoring."),
            "folders": ("Reference folder", "Converted folder", "Compare folders",
                        "Match relative folder and file names. Missing views and size mismatches stay in the list."),
            "captures": ("Capture folder", "", "Check records",
                         "Find capture.json files. Check PNG hashes, dimensions and recorded settings before comparing."),
        }[mode]
        for widgets, title in zip(self.fields, (info[0], info[1], "Report folder")):
            widgets[0].configure(text=title)
            for widget in widgets:
                widget.grid() if title else widget.grid_remove()
        self.run.configure(text=info[2])
        self.note.set(info[3])
        if mode == "images":
            self.limit_group.pack_forget()
        else:
            self.limit_group.pack(side="left", padx=6)
        if not self.result:
            self.status.set({"images": "Choose two screenshots.", "folders": "Choose two folders.",
                             "captures": "Choose a folder containing recorded views."}[mode])

    def _pick(self, n):
        title = self.fields[n-1][0].cget("text")
        if n == 3 or self.mode.get() != "images":
            path = filedialog.askdirectory(title=title, parent=self.root)
        else:
            path = filedialog.askopenfilename(parent=self.root, title=title,
                filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp"), ("All files", "*.*")])
        if path:
            (self.reference, self.candidate, self.output)[n - 1].set(path)

    def _save_template(self):
        file = filedialog.asksaveasfilename(parent=self.root, title="Save a new capture record beside the PNG pair",
                                           initialfile="capture.json", defaultextension=".json")
        if not file:
            return
        try:
            record = _record_template()
            note = "Fill in both sides of the template using the original capture settings."
            if self.selected is not None:
                row = self.result["items"][self.selected]
                pair = self.sources.get(Path(row.get("report", "")).parent.as_posix())
                if pair and all(p.suffix.lower() == ".png" and p.resolve().parent == Path(file).resolve().parent
                                for p in pair):
                    for side, key, path in zip(("source", "candidate"), ("reference", "candidate"), pair):
                        record[side]["screenshot"] = path.name
                        record[side]["screenshot_sha256"] = row[key + "_sha256"]
                        record[side]["capture"]["resolution"] = [row["width"], row["height"]]
                    note = "Image names, hashes and sizes filled in. Record both cameras, capture times and build details."
            with open(file, "x", encoding="utf-8") as stream:
                json.dump(record, stream, indent=2)
            self.status.set(note)
        except FileExistsError:
            messagebox.showwarning("Record kept", "Choose a new file. Existing capture records are never replaced.")
        except (OSError, ValueError) as exc:
            messagebox.showerror("Template unavailable", str(exc))

    def _set_busy(self, running):
        self.busy = running
        for w in self.inputs + [self.run]:
            w.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")
        self.show_button.configure(state="normal" if self.last_path and not running else "disabled")

    def _compare(self):
        if self.busy:
            return
        mode = self.mode.get()
        fields = [s.get().strip().strip('"') for s in (self.reference, self.candidate, self.output)]
        if not fields[0] or not fields[2] or (mode != "captures" and not fields[1]):
            messagebox.showwarning("Missing input", "Choose the inputs and a report folder.")
            return
        try:
            text = self.limit.get().strip() if mode != "images" else ""
            limit = validate_limit(float(text) if text else None)
        except (ValueError, OverflowError):
            messagebox.showwarning("Invalid limit", "Use 0 to 100 percent, or leave it blank.")
            return
        self.stop.clear()
        self._set_busy(True)
        self.progress.configure(maximum=1, value=0)
        self.status.set("Reading captures…")
        self._clear()
        threading.Thread(target=self._work, args=(mode, *map(Path, fields), limit), daemon=True).start()
        self.root.after(35, self._poll)

    def _work(self, mode, ref, got, parent, limit):
        sources = {}
        try:
            output = _run_directory(parent)
            if mode == "images":
                result = single_report(compare(ref, got, output, cancelled=self.stop.is_set))
                sources["."] = ref, got
                target = output / "comparison.json"
            else:
                def progress(n, total, view):
                    self.messages.put(("progress", n, total, view))

                def remember(directory, a, b):
                    sources[directory] = (a, b)

                result = compare_set(ref, got if mode == "folders" else None, output,
                                     max_change_pct=limit, progress=progress, cancelled=self.stop.is_set, on_pair=remember)
                target = output / "batch.json"
            self.messages.put(("done", result, target, sources))
        except ComparisonCancelled:
            self.messages.put(("cancelled",))
        except Exception as exc:
            self.messages.put(("error", str(exc)))

    def _poll(self):
        while True:
            try:
                msg = self.messages.get_nowait()
            except queue.Empty:
                self.root.after(45, self._poll)
                return
            if msg[0] == "progress":
                _, n, total, name = msg
                self.progress.configure(maximum=total, value=n-1)
                self.status.set(f"{n} / {total}    {name}")
                continue
            self._set_busy(False)
            if self.closing:
                self.root.destroy()
                return
            if msg[0] == "error":
                self.status.set("Comparison stopped.")
                messagebox.showerror("Comparison failed", msg[1])
            elif msg[0] == "cancelled":
                self.status.set("Cancelled. No complete report was written.")
            else:
                self._display(*msg[1:])
            return

    def _cancel(self):
        self.stop.set()
        self.stop_button.configure(state="disabled")
        self.status.set("Stopping safely…")

    def _close(self):
        if self.busy:
            self.closing = True
            self._cancel()
        else:
            self.root.destroy()

    def _open_report(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open comparison.json or batch.json",
                                          filetypes=[("Visual Fidelity reports", "*.json")])
        if not path:
            return
        try:
            self._display(load_review(path), Path(path), {})
        except (OSError, ValueError, OverflowError) as exc:
            messagebox.showerror("Report could not be opened", str(exc))

    def _show_folder(self):
        if self.last_path:
            try:
                os.startfile(str(self.last_path.parent.resolve()))
            except (AttributeError, OSError):
                messagebox.showinfo("Report folder", str(self.last_path.parent))

    def _clear(self):
        self.result = self.last_path = self.selected = None
        self.sources = {}
        self.table.delete(*self.table.get_children())
        self._reset_preview()
        self.evidence.set("Offline image review only. No game is launched.")

    def _display(self, result, target, sources):
        self._clear()
        self.result, self.last_path, self.sources = result, target, sources
        counts = result["counts"]
        done, total = counts["compared"], counts["total"]
        self.progress.configure(maximum=total, value=total - counts["unreviewed"])
        summary = [f"{done}/{total} compared", f'{counts["changed"]} changed', f'{counts["exact"]} identical']
        if result["cancelled"]:
            summary.insert(0, "Cancelled")
        for key in ("missing", "extra", "invalid", "over_limit"):
            if counts[key]:
                summary.append(f"{counts[key]} {key.replace('_', ' ')}")
        self.status.set("   ·   ".join(summary))
        self.evidence.set(("Saved report · " if not sources else "") +
                          ("Recorded PNG and camera checks" if result["mode"] == "captures"
                           else "Camera and exposure unchecked") +
                          "   ·   Offline only   ·   " + target.name +
                          (" + review.html" if result["mode"] != "images" else ""))
        self.show_button.configure(state="normal")
        self.tabs.select(self.heat)
        self.filter.set("")

    def _list(self):
        self.table.delete(*self.table.get_children())
        if not self.result:
            return
        query = self.filter.get().strip().casefold()
        for n, row in enumerate(self.result["items"]):
            name, state = row["view"], label(row)
            if query and query not in (name + " " + state + " " + row.get("issue", "")).casefold():
                continue
            change = row.get("metrics", {}).get("visual_changed_pixel_fraction")
            self.table.insert("", "end", iid=str(n), values=(name, state, percent(change)))
        entries = self.table.get_children()
        if entries:
            self.table.selection_set(entries[0])
            self.table.focus(entries[0])
            self.table.see(entries[0])
        else:
            self.selected = None
            self._reset_preview()
            self.focus.set("No matching views.")

    def _reset_preview(self):
        self.previews = {}
        self.canvas.delete("all")
        self.split.delete("all")
        self.focus.set("Select a view to inspect the differences.")
        self.caption.configure(text="")
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.configure(state="disabled")

    def _select(self, event=None):
        selection = self.table.selection()
        if not selection or not self.result:
            return
        self._reset_preview()
        self.selected = int(selection[0])
        row = self.result["items"][self.selected]
        self.focus.set(f'{label(row)}   ·   {row["view"]}')
        self.caption.configure(text=explain(row))
        detail = {"view": row, "limit_percent": self.result["max_change_pct"],
                  "report": str(self.last_path), "evidence": self.result.get("evidence")}
        self.report.configure(state="normal")
        self.report.insert("1.0", json.dumps(detail, ensure_ascii=False, indent=2))
        self.report.configure(state="disabled")
        self._preview()

    def _preview(self, event=None):
        if self.selected is None or not self.result:
            return
        row = self.result["items"][self.selected]
        tab = self.tabs.select()
        if tab not in (str(self.swipe), str(self.heat)):
            return
        slider = tab == str(self.swipe)
        widget = self.split if slider else self.canvas
        w, h = widget.winfo_width(), widget.winfo_height()
        if min(w, h) < 4:
            return
        widget.delete("all")
        try:
            if "issue" in row:
                raise ValueError(row["issue"])
            if slider:
                key = Path(row["report"]).parent.as_posix()
                if key not in self.sources:
                    raise ValueError("Re-run the comparison to use the slider. Saved reports keep the original images private.")
                if "pair" not in self.previews:
                    self.previews["pair"] = [
                        self._image(path, row.get(side + "_sha256"))
                        for path, side in zip(self.sources[key], ("reference", "candidate"))]
                a, b = self.previews["pair"]
                self.previews["scaled"] = self._fit(a, w, h), self._fit(b, w, h)
                self._draw_split()
            else:
                if "heat" not in self.previews:
                    self.previews["heat"] = self._image(heat_path(self.last_path.parent, row),
                                                        row.get("heatmap_sha256"))
                photo = ImageTk.PhotoImage(self._fit(self.previews["heat"], w, h))
                self.previews["heat_photo"] = photo
                widget.create_image(w // 2, h // 2, image=photo)
        except (OSError, ValueError, OverflowError) as exc:
            widget.create_text(w // 2, h // 2, text=str(exc), width=w-20, justify="center", fill="#cbd9ea")

    @staticmethod
    def _image(path, digest=None):
        data, _ = _read_image(path, expected_hash=digest)
        image = Image.fromarray(data)
        image.thumbnail((1600, 1000))
        return image

    @staticmethod
    def _fit(image, w, h):
        size = min(w / image.width, h / image.height)
        return image.resize((max(1, round(image.width * size)), max(1, round(image.height * size))),
                            Image.Resampling.NEAREST if size > 1 else Image.Resampling.LANCZOS)

    def _drag(self, event):
        if "scaled" in self.previews:
            width = self.previews["scaled"][0].width
            left = (self.split.winfo_width() - width) / 2
            self.slider.set(max(0, min(100, (event.x - left) * 100 / width)))

    def _draw_split(self, _value=None):
        if "scaled" not in self.previews:
            return
        a, b = self.previews["scaled"]
        cut = round(a.width * self.slider.get() / 100)
        composite = b.copy()
        if cut:
            composite.paste(a.crop((0, 0, cut, a.height)), (0, 0))
        image = ImageTk.PhotoImage(composite)
        self.previews["split_photo"] = image
        x, y = (self.split.winfo_width() - a.width) // 2, (self.split.winfo_height() - a.height) // 2
        self.split.delete("all")
        self.split.create_image(x, y, image=image, anchor="nw")
        if 0 < cut < a.width:
            self.split.create_line(x + cut, y, x + cut, y + a.height, fill="white", width=2)


if __name__ == "__main__":
    try:
        import bw_ui
        bw_ui.install("Blackwing Visual Fidelity")
    except ImportError:
        pass
    window = tk.Tk()
    VisualFidelityApp(window)
    window.mainloop()
