r"""model_viewer.pyw - Blackwing Model Viewer: OFFLINE viewer / validator for our converted models.

Opens a bw_model folder (mesh.json + lod<N>.bin + material.json + collision.json + textures, from model_convert.py /
visual_bundle.py / the offline converter), a whole bundle (bw_models\index.json -> list of models) or a
"blackwing.model-folder/1" folder (model.json + .glb, e.g. AbacusAI's staged bw_barrel).

  * 3D view: left drag = orbit, right / middle drag or shift + left drag = pan, wheel = zoom, F = frame, R = reset
  * LOD 0-3 with triangle counts and how much each LOD drops vs LOD0, per-material toggles, textured (PNG base colour per triangle) or flat shading
  * collision boxes as green wireframe, triangle edges (wire) toggle
  * Run checks: model_bundle_check.check_model + decoded geometry + LOD totals vs surface sums + view byte sizes +
    UV collapse (rule of check_model_lod_uv.py) -> green PASS or red FAIL with the problem list
  * Side-by-side, same camera: the visual bundle source OBJ (rooms\<room>\<room>.obj) next to the selected LOD.
    When the model has no source OBJ the left pane shows LOD0 of the same model instead and says so in its label.
  * Screenshot: PNG of the view into data\model_viewer_shots (local only)

Local and offline: it never touches BO7 / Kronos, never installs or publishes anything; models stay on this PC.

CLI: py -3.12 model_viewer.pyw [path] [--model NAME] [--lod N] [--side] [--boxes] [--shot out.png --secs 5]
     py -3.12 model_viewer.pyw check <path> [...] [--quiet]   headless checks: exit 0 PASS, 1 FAIL, 2 no model
     (same as model_viewer_core.py check; merged 12-01 with the second Model Viewer from the owner's upload)
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import argparse
import os
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from PIL import Image, ImageTk  # noqa: E402

import model_viewer_core as core  # noqa: E402

if getattr(sys, "frozen", False):      # packaged exe: screenshots next to the exe, not in the unpack folder
    SHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "data", "model_viewer_shots")
else:
    SHOT_DIR = os.path.join(ROOT, "data", "model_viewer_shots")
DEFAULT_DIRS = [r"D:\zm_bo7_map_export\harvest\visual_bundle\imp_harvest_lf\bw_models"]
CAP_STILL = 30000
CAP_DRAG = 2500


def lod_label(model, i):
    """LOD radio text: counts + how much this LOD drops vs LOD0"""
    info = model.lod_info[i]
    txt = "LOD%d  %s tris  %s verts" % (i, format(info["tris"], ","), format(info["verts"], ","))
    d = core.lod_drop(model, i)
    if d:
        txt += "  (%.1f%% of LOD0, drop %s)" % (d[0], format(d[1], ","))
    return txt


class Viewer:
    def __init__(self, root, path=None):
        self.root = root
        root.title("Blackwing Model Viewer (offline)")
        root.geometry("1280x800")
        root.minsize(900, 560)
        self.models = []           # folders
        self.model = None
        self.source = None         # source OBJ Model (side-by-side)
        self.scene = None
        self.src_scene = None      # left pane: source OBJ, or LOD0 of the same model when there is no OBJ
        self.src_is_obj = False
        self.cam = core.Camera()
        self.drag = None
        self.dragging = False
        self._after = None
        self._photo = None
        self.last_img = None
        self.lod = tk.IntVar(value=0)
        self.textured = tk.BooleanVar(value=True)
        self.show_boxes = tk.BooleanVar(value=False)
        self.wire = tk.BooleanVar(value=False)
        self.side = tk.BooleanVar(value=False)
        self.mat_vars = {}
        self.status = tk.StringVar(value="Open a model folder or a bundle.")

        # ---- left panel
        left = ttk.Frame(root, padding=6)
        left.pack(side="left", fill="y")
        row = ttk.Frame(left)
        row.pack(fill="x")
        ttk.Button(row, text="Open model...", command=self.ask_model).pack(side="left", expand=True, fill="x")
        ttk.Button(row, text="Open bundle...", command=self.ask_bundle).pack(side="left", expand=True, fill="x")
        ttk.Label(left, text="Models").pack(anchor="w", pady=(6, 0))
        lf = ttk.Frame(left)
        lf.pack(fill="x")
        self.lb = tk.Listbox(lf, height=12, width=34, exportselection=False)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="x", expand=True)
        sb.pack(side="left", fill="y")
        self.lb.bind("<<ListboxSelect>>", lambda e: self.on_pick())

        self.lod_frame = ttk.LabelFrame(left, text="LOD", padding=4)
        self.lod_frame.pack(fill="x", pady=4)

        opt = ttk.LabelFrame(left, text="View", padding=4)
        opt.pack(fill="x")
        ttk.Checkbutton(opt, text="Textured (base colour PNGs)", variable=self.textured,
                        command=self.rebuild).pack(anchor="w")
        ttk.Checkbutton(opt, text="Collision boxes (wireframe)", variable=self.show_boxes,
                        command=self.redraw).pack(anchor="w")
        ttk.Checkbutton(opt, text="Triangle edges", variable=self.wire, command=self.redraw).pack(anchor="w")
        ttk.Checkbutton(opt, text="Side-by-side: source OBJ | selected LOD", variable=self.side,
                        command=self.on_side).pack(anchor="w")

        mf = ttk.LabelFrame(left, text="Materials", padding=2)
        mf.pack(fill="both", expand=True, pady=4)
        mrow = ttk.Frame(mf)
        mrow.pack(fill="x")
        ttk.Button(mrow, text="All", width=5, command=lambda: self.set_all_mats(True)).pack(side="left")
        ttk.Button(mrow, text="None", width=5, command=lambda: self.set_all_mats(False)).pack(side="left")
        self.mat_canvas = tk.Canvas(mf, width=250, height=120, highlightthickness=0)
        msb = ttk.Scrollbar(mf, orient="vertical", command=self.mat_canvas.yview)
        self.mat_canvas.configure(yscrollcommand=msb.set)
        self.mat_inner = ttk.Frame(self.mat_canvas)
        self.mat_canvas.create_window((0, 0), window=self.mat_inner, anchor="nw")
        self.mat_inner.bind("<Configure>", lambda e: self.mat_canvas.configure(scrollregion=self.mat_canvas.bbox("all")))
        self.mat_canvas.pack(side="left", fill="both", expand=True)
        msb.pack(side="left", fill="y")

        brow = ttk.Frame(left)
        brow.pack(fill="x", pady=(4, 0))
        ttk.Button(brow, text="Run checks", command=self.run_checks).pack(side="left", expand=True, fill="x")
        ttk.Button(brow, text="Screenshot", command=self.screenshot).pack(side="left", expand=True, fill="x")
        ttk.Button(brow, text="Frame (F)", command=self.frame).pack(side="left", expand=True, fill="x")
        self.check_lbl = tk.Label(left, text="", font=("Segoe UI", 11, "bold"), anchor="w")
        self.check_lbl.pack(fill="x")
        self.check_txt = tk.Text(left, height=9, width=40, wrap="word", font=("Consolas", 8))
        self.check_txt.pack(fill="both")

        # ---- view
        right = ttk.Frame(root)
        right.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(right, bg="#202228", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        ttk.Label(right, textvariable=self.status, anchor="w").pack(fill="x")
        c = self.canvas
        c.bind("<Configure>", lambda e: self.redraw())
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        for b in ("2", "3"):
            c.bind("<ButtonPress-%s>" % b, self.on_press)
            c.bind("<B%s-Motion>" % b, lambda e: self.on_drag(e, pan=True))
            c.bind("<ButtonRelease-%s>" % b, self.on_release)
        c.bind("<MouseWheel>", lambda e: self.zoom(0.88 if e.delta > 0 else 1 / 0.88))
        root.bind("<KeyPress-f>", lambda e: self.frame())
        root.bind("<KeyPress-r>", lambda e: self.reset())
        for k in range(4):
            root.bind("<KeyPress-%d>" % k, lambda e, k=k: self.set_lod(k))

        if path:
            self.open_path(path)
        else:
            for d in DEFAULT_DIRS:
                if os.path.isdir(d):
                    self.status.set("Tip: Open bundle... e.g. %s" % d)
                    break

    # ---------------------------------------------------------------- opening
    def ask_model(self):
        d = filedialog.askdirectory(title="Model folder (mesh.json or model.json)")
        if d:
            self.open_path(d)

    def ask_bundle(self):
        d = filedialog.askdirectory(title="Bundle / bw_models folder / any parent folder")
        if d:
            self.open_path(d)

    def open_path(self, path, pick=None):
        ms = core.find_models(path)
        if not ms:
            messagebox.showwarning("Model Viewer", "No model folders (mesh.json / model.json) under:\n%s" % path)
            return
        self.models = ms
        self.lb.delete(0, "end")
        for d in ms:
            self.lb.insert("end", os.path.basename(d))
        i = 0
        if pick:
            for j, d in enumerate(ms):
                if os.path.basename(d).lower() == pick.lower() or pick.lower() in d.lower():
                    i = j
                    break
        self.lb.selection_set(i)
        self.lb.see(i)
        self.on_pick()

    def on_pick(self):
        sel = self.lb.curselection()
        if not sel:
            return
        d = self.models[sel[0]]
        try:
            self.model = core.load_model(d)
        except Exception as e:      # show it, keep the window alive
            messagebox.showerror("Model Viewer", "Could not load %s:\n%s" % (d, e))
            return
        self.source = None
        self.src_scene = None
        self.src_is_obj = False
        self.lod.set(0)
        self.fill_lods()
        self.fill_mats()
        self.check_lbl.config(text="", fg="black")
        self.check_txt.delete("1.0", "end")
        if self.model.errors:
            self.check_txt.insert("end", "\n".join("X  load: " + e for e in self.model.errors))
        self.rebuild(frame=True)
        if self.side.get():
            self.load_source()

    def fill_lods(self):
        for w in self.lod_frame.winfo_children():
            w.destroy()
        for i, info in enumerate(self.model.lod_info):
            ttk.Radiobutton(self.lod_frame, text=lod_label(self.model, i),
                            variable=self.lod, value=i, command=self.rebuild).pack(anchor="w")
        if not self.model.lod_info:
            ttk.Label(self.lod_frame, text="(no LODs)").pack(anchor="w")

    def fill_mats(self):
        for w in self.mat_inner.winfo_children():
            w.destroy()
        self.mat_vars = {}
        for name in sorted(self.model.materials, key=str):
            v = tk.BooleanVar(value=True)
            self.mat_vars[name] = v
            has = bool((self.model.materials[name] or {}).get("png") or (self.model.materials[name] or {}).get("image"))
            col = core.material_colour(name).astype(int)
            f = ttk.Frame(self.mat_inner)
            f.pack(anchor="w", fill="x")
            tk.Label(f, width=2, bg="#%02x%02x%02x" % tuple(col)).pack(side="left", padx=(0, 3))
            ttk.Checkbutton(f, text=("%s" % name) + ("" if has else "  (no tex)"), variable=v,
                            command=self.rebuild).pack(side="left")

    def set_all_mats(self, on):
        for v in self.mat_vars.values():
            v.set(on)
        self.rebuild()

    def set_lod(self, k):
        if self.model and k < len(self.model.lods):
            self.lod.set(k)
            self.rebuild()

    # ---------------------------------------------------------------- scenes
    def hidden(self):
        return {n for n, v in self.mat_vars.items() if not v.get()}

    def rebuild(self, frame=False):
        if not self.model:
            return
        self.scene = core.Scene(self.model, self.lod.get(), self.hidden(), self.textured.get())
        if self.source is not None:
            self.src_scene = core.Scene(self.source, 0, self.hidden(), self.textured.get())
        elif self.side.get():          # no source OBJ: compare against LOD0 of the same model (labelled as such)
            self.src_scene = core.Scene(self.model, 0, self.hidden(), self.textured.get())
        if frame:
            self.frame()
        else:
            self.redraw()

    def on_side(self):
        if self.side.get() and self.model is not None and self.source is None:
            self.load_source()
        self.rebuild()

    def load_source(self):
        p = core.source_obj_for(self.model) if self.model else None
        if not p:
            self.src_is_obj = False
            self.src_scene = core.Scene(self.model, 0, self.hidden(), self.textured.get()) if self.model else None
            self.status.set("Side-by-side: no source OBJ for %s (only visual bundle rooms have one) - "
                            "left pane shows LOD0 of the same model" % (self.model.name if self.model else "?"))
            return
        self.status.set("Loading source OBJ %s ..." % p)
        self.root.update_idletasks()
        try:
            self.source = core.load_obj(p, pivot=self.model.pivot, name="source " + os.path.basename(p))
            for k in self.source.materials:          # same material names -> same textures
                if k in self.model.materials:
                    self.source.materials[k] = self.model.materials[k]
        except Exception as e:
            self.status.set("Source OBJ failed: %s" % e)
            return
        self.src_is_obj = True
        self.src_scene = core.Scene(self.source, 0, self.hidden(), self.textured.get())
        self.redraw()

    # ---------------------------------------------------------------- drawing
    def frame(self):
        if self.model:
            self.cam.frame(self.model.bounds(self.lod.get()) or self.model.bounds(0))
        self.redraw()

    def reset(self):
        self.cam = core.Camera()
        self.frame()

    def compose(self, W, H, cap):
        img = Image.new("RGB", (W, H), core.BG)
        boxes, wire = self.show_boxes.get(), self.wire.get()
        if self.side.get() and self.src_scene is not None:
            hw = W // 2
            sub = Image.new("RGB", (hw, H), core.BG)
            if self.src_is_obj:
                left = "SOURCE OBJ (geometry; textures by material name)  %s tris" % format(len(self.src_scene.T), ",")
            else:
                left = "NO SOURCE OBJ - LOD0 of same model  %s tris" % format(len(self.src_scene.T), ",")
            core.render(self.src_scene, self.cam, hw, H, cap // 2, boxes=False, wire=wire, label=left, img=sub)
            img.paste(sub, (0, 0))
            sub = Image.new("RGB", (W - hw, H), core.BG)
            _i, n = core.render(self.scene, self.cam, W - hw, H, cap // 2, boxes=boxes, wire=wire,
                                label="CONVERTED LOD%d  %s tris" % (self.lod.get(), format(len(self.scene.T), ",")),
                                img=sub)
            img.paste(sub, (hw, 0))
            from PIL import ImageDraw
            ImageDraw.Draw(img).line([(hw, 0), (hw, H)], fill=(120, 120, 120), width=2)
            return img, n
        lab = "%s  LOD%d  %s tris" % (self.model.name, self.lod.get(), format(len(self.scene.T), ","))
        return core.render(self.scene, self.cam, W, H, cap, boxes=boxes, wire=wire, label=lab, img=img)

    def redraw(self, fast=False):
        if self._after:
            self.root.after_cancel(self._after)
            self._after = None
        W, H = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
        if not self.model or self.scene is None:
            return
        t0 = time.perf_counter()
        img, n = self.compose(W, H, CAP_DRAG if fast else CAP_STILL)
        ms = (time.perf_counter() - t0) * 1000
        self.last_img = img
        self._photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        d = core.lod_drop(self.model, self.lod.get())
        self.status.set("%s  [%s]  LOD%d%s  drew %s / %s tris%s  %d ms  |  boxes %d  |  %s" % (
            self.model.name, self.model.kind, self.lod.get(),
            " (%.1f%% of LOD0, drop %s)" % (d[0], format(d[1], ",")) if d else "", format(n, ","),
            format(len(self.scene.T), ","), " (drag cap)" if fast and n >= CAP_DRAG else "", ms,
            len(self.model.boxes), self.model.folder))
        if fast:
            self._after = self.root.after(220, self.redraw)

    def on_press(self, e):
        self.drag = (e.x, e.y)

    def on_release(self, e):
        self.drag = None
        self.redraw()

    def on_drag(self, e, pan=False):
        if not self.drag:
            self.drag = (e.x, e.y)
            return
        dx, dy = e.x - self.drag[0], e.y - self.drag[1]
        self.drag = (e.x, e.y)
        if pan or (e.state & 0x1):
            self.cam.pan(dx, dy, self.canvas.winfo_height())
        else:
            self.cam.yaw -= dx * 0.4
            self.cam.pitch = max(-89.0, min(89.0, self.cam.pitch + dy * 0.4))
        self.redraw(fast=True)

    def zoom(self, k):
        self.cam.dist = max(1.0, self.cam.dist * k)
        self.redraw(fast=True)

    # ---------------------------------------------------------------- tools
    def run_checks(self):
        if not self.model:
            return
        try:
            rep = core.run_checks(self.model)
        except Exception as e:
            rep = {"result": False, "bad": ["checks crashed: %s" % e], "warn": [], "info": [], "ok": []}
        self.check_txt.delete("1.0", "end")
        ok, summary = core.verdict(rep)
        self.check_lbl.config(text=("\u2714 " if ok else "\u2718 ") + summary, fg="#1a9a3a" if ok else "#c02020")
        self.check_txt.insert("end", "\n".join(core.format_report(rep)))
        return rep

    def screenshot(self, path=None):
        if self.last_img is None:
            return None
        if not path:
            os.makedirs(SHOT_DIR, exist_ok=True)
            path = os.path.join(SHOT_DIR, "%s_%s.png" % (self.model.name if self.model else "view",
                                                         time.strftime("%Y%m%d_%H%M%S")))
        self.last_img.save(path)
        self.status.set("Screenshot saved: %s" % path)
        return path


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("check", "list"):        # headless: exit 0 PASS / 1 FAIL / 2 nothing found
        return core.main(argv)
    ap = argparse.ArgumentParser(description="Blackwing Model Viewer (offline)")
    ap.add_argument("path", nargs="?", help="model folder, bw_models dir, bundle or parent folder")
    ap.add_argument("--model", help="pick this model (folder name) from the list")
    ap.add_argument("--lod", type=int, default=0)
    ap.add_argument("--side", action="store_true", help="side-by-side source OBJ | LOD0")
    ap.add_argument("--boxes", action="store_true", help="show collision boxes")
    ap.add_argument("--checks", action="store_true", help="run checks after opening")
    ap.add_argument("--shot", help="save a render PNG after --secs and quit")
    ap.add_argument("--secs", type=float, default=5.0)
    a = ap.parse_args(argv)
    root = tk.Tk()
    v = Viewer(root)
    v.show_boxes.set(a.boxes)
    v.side.set(a.side)
    if a.path:
        root.after(50, lambda: (v.open_path(a.path, a.model), v.set_lod(a.lod) if a.lod else None,
                                v.run_checks() if a.checks else None))
    if a.shot:
        def done():
            v.redraw()
            v.screenshot(a.shot)
            root.destroy()
        root.after(int(a.secs * 1000), done)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
