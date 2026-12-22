r"""asset_hub.pyw - Blackwing Asset Import Hub (window). Core: tools\asset_hub_core.py.

Tabs
  Import       pick a folder / files you ALREADY have (Frosty / FModel / AssetRipper / Greyhound exports, Sketchfab /
               Poly Haven / Quixel downloads, our own work), set source + licence, preview, convert for BO3 / WaW /
               BO1 (+ BO7 placeholder) into D:\zm_bo7_staging\asset_library
  Library      what is in the library, licence, targets; credits; publish-safety check of an entry
  Older CoD    official Mod Tools raw folders (WaW / BO1 / BO3) by game; Greyhound export folders; Map Maker browser
  BO7 models   every BO7 model name we can see: search by text / colour / size / host, thumbnail, 'Use in look-alike'
Nothing here extracts from a game, downloads, or bypasses anything: inputs are files already on disk.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import asset_hub_core as HUB  # noqa: E402

TITLE = "Blackwing Asset Import Hub"


class App:
    def __init__(self, root):
        self.root = root
        root.title(TITLE)
        root.geometry("1180x760")
        try:
            root.iconbitmap(os.path.join(HERE, "asset_hub.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.cands, self.src_cache, self.photo = [], {}, None
        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True)
        self.nb = nb
        self._import_tab(nb)
        self._library_tab(nb)
        self._oldcod_tab(nb)
        self._ghosts_tab(nb)
        self._bo7_tab(nb)
        self._source_qa_tab(nb)
        root.after(150, self._pump)

    def _source_qa_tab(self, nb):
        """Expose the existing evidence-based source analyzers in Asset Hub."""
        f = ttk.Frame(nb, padding=12)
        nb.add(f, text="Source QA")
        ttk.Label(f, text="Offline source checks", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(
            f,
            text=("These checks read files you select and write a local report. They do not install assets, "
                  "connect to a cloud service, or prove BO7 runtime support."),
            wraplength=850, justify="left",
        ).pack(anchor="w", pady=(4, 12))
        rows = (
            ("materials", "Analyze material channels...", "Material definitions (*.materials.json *.json)", "*.json"),
            ("animation", "Check model skeleton / animation...", "Binary glTF model (*.glb)", "*.glb"),
            ("lighting", "Extract light / environment records...", "Decoded map entity text (*.map_ents *.ent *.txt)", "*.map_ents *.ent *.txt"),
        )
        for kind, label, file_label, pattern in rows:
            ttk.Button(f, text=label, command=lambda k=kind, fl=file_label, p=pattern:
                       self._run_source_qa(k, fl, p)).pack(anchor="w", pady=4)
        ttk.Button(f, text="Audit all GLB animation assets in a folder...",
                   command=self._run_animation_batch_qa).pack(anchor="w", pady=4)
        ttk.Button(f, text="Compare source and candidate skeletons / animation structure...",
                   command=self._run_animation_pair_qa).pack(anchor="w", pady=4)
        ttk.Button(f, text="Compare first-person and third-person source/candidate pairs...",
                   command=self._run_animation_role_pair_qa).pack(anchor="w", pady=4)
        ttk.Button(f, text="Hash-check an animation source manifest...",
                   command=self._run_animation_provenance_qa).pack(anchor="w", pady=4)
        ttk.Label(f, text=("Paired reports compare same-name attachment markers in glTF rest-pose world space and include LOD metadata. "
                           "Role-pair reports compare first-person and third-person source/candidate models separately. "
                           "They do not prove animated socket alignment, cross-role gameplay compatibility, LOD deformation quality, "
                           "animation playback, or FPS."),
                  wraplength=850, justify="left").pack(anchor="w", pady=(8, 0))
        ttk.Label(
            f,
            text=("Online/cloud status: not connected on this page. Offline reports can be synchronized using "
                  "the existing project Drive workflow. Animation playback, material registration, and BO7 "
                  "lighting remain unverified."),
            wraplength=850, justify="left", foreground="#8a4b08",
        ).pack(anchor="w", pady=(12, 0))

    def _run_source_qa(self, kind, file_label, pattern):
        source = filedialog.askopenfilename(
            parent=self.root, title="Choose source file", filetypes=[(file_label, pattern), ("All files", "*.*")]
        )
        if not source:
            return
        stem = os.path.splitext(os.path.basename(source))[0]
        output = filedialog.asksaveasfilename(
            parent=self.root, title="Save offline source report", defaultextension=".json",
            initialfile=stem + "_blackwing_qa.json", filetypes=[("JSON report", "*.json")],
        )
        if not output:
            return
        if os.path.normcase(os.path.abspath(source)) == os.path.normcase(os.path.abspath(output)):
            messagebox.showerror(TITLE, "Choose a separate report path; the selected source file will not be overwritten.",
                                 parent=self.root)
            return

        def work():
            from asset_source_qa import run_source_qa
            result = run_source_qa(kind, source, output)
            fields = ("total_materials", "skipped_rows", "structurally_valid", "validation_errors",
                      "light_count", "warnings", "native_bo7_verified")
            detail = ", ".join("%s=%s" % (key, result[key]) for key in fields if key in result)
            self.log("Offline report written: %s (%s). No game or online service was contacted." % (output, detail))

        self.run_bg(work, "Running offline source check")

    def _run_animation_batch_qa(self):
        source = filedialog.askdirectory(parent=self.root, title="Choose a folder of GLB assets to audit")
        if not source:
            return
        output = filedialog.asksaveasfilename(
            parent=self.root, title="Save animation batch report", defaultextension=".json",
            initialfile="blackwing_animation_batch_qa.json", filetypes=[("JSON report", "*.json")],
        )
        if not output:
            return
        try:
            if os.path.commonpath([os.path.abspath(source), os.path.abspath(output)]) == os.path.abspath(source):
                messagebox.showerror(TITLE, "Choose a report destination outside the audited source folder.", parent=self.root)
                return
        except ValueError:
            pass

        def work():
            from asset_source_qa import run_source_qa
            result = run_source_qa("animation_batch", source, output)
            fields = ("glb_files", "structurally_valid", "structural_failures", "skinned_files",
                      "files_with_animation_clips", "skin_weight_pass", "skin_weight_fail",
                      "unique_skinned_file_hashes")
            detail = ", ".join("%s=%s" % (key, result[key]) for key in fields if key in result)
            self.log("Read-only animation batch report written: %s (%s). No source assets were changed." %
                     (output, detail))

        self.run_bg(work, "Auditing GLB animation assets")

    def _run_animation_provenance_qa(self):
        source = filedialog.askopenfilename(
            parent=self.root, title="Choose animation source manifest",
            filetypes=[("JSON manifest", "*.json"), ("All files", "*.*")],
        )
        if not source:
            return
        output = filedialog.asksaveasfilename(
            parent=self.root, title="Save animation provenance report", defaultextension=".json",
            initialfile="animation_source_provenance.json", filetypes=[("JSON report", "*.json")],
        )
        if not output:
            return

        def work():
            from asset_source_qa import run_source_qa
            result = run_source_qa("animation_provenance", source, output)
            detail = "files=%s, missing=%s, rejected=%s" % (
                result.get("source_files_hashed"), result.get("source_files_missing"),
                result.get("invalid_or_rejected_entries"),
            )
            self.log("Read-only source provenance report written: %s (%s). No clips were changed or converted." %
                     (output, detail))

        self.run_bg(work, "Hash-checking animation provenance")

    def _run_animation_pair_qa(self):
        filetypes = [("Binary glTF model", "*.glb"), ("All files", "*.*")]
        source = filedialog.askopenfilename(parent=self.root, title="Choose source/reference GLB", filetypes=filetypes)
        if not source:
            return
        candidate = filedialog.askopenfilename(parent=self.root, title="Choose converted/candidate GLB", filetypes=filetypes)
        if not candidate:
            return
        output = filedialog.asksaveasfilename(
            parent=self.root, title="Save paired skeleton report", defaultextension=".json",
            initialfile="animation_pair_qa.json", filetypes=[("JSON report", "*.json")],
        )
        if not output:
            return
        try:
            resolved_output = os.path.normcase(os.path.realpath(output))
            for tree in (os.path.dirname(os.path.realpath(source)), os.path.dirname(os.path.realpath(candidate))):
                tree = os.path.normcase(tree)
                if os.path.commonpath([tree, resolved_output]) == tree:
                    messagebox.showerror(TITLE, "Choose a report destination outside both selected model folders.", parent=self.root)
                    return
        except ValueError:
            pass

        def work():
            from asset_source_qa import run_source_qa
            result = run_source_qa("animation_pair", source, output, candidate_path=candidate)
            self.log("Offline paired report written: %s (skeleton=%s, channels=%s, attachment-rest-transforms=%s). "
                     "No runtime compatibility is claimed." %
                     (output, result["skeleton_status"], result["animation_status"], result["attachment_marker_status"]))

        self.run_bg(work, "Comparing source and candidate rigs")

    def _run_animation_role_pair_qa(self):
        filetypes = [("Binary glTF model", "*.glb"), ("All files", "*.*")]
        selections = (
            ("Choose first-person source GLB", "first-person source"),
            ("Choose first-person candidate GLB", "first-person candidate"),
            ("Choose third-person source GLB", "third-person source"),
            ("Choose third-person candidate GLB", "third-person candidate"),
        )
        inputs = []
        for title, _label in selections:
            selected = filedialog.askopenfilename(parent=self.root, title=title, filetypes=filetypes)
            if not selected:
                return
            inputs.append(selected)
        output = filedialog.asksaveasfilename(
            parent=self.root, title="Save role-specific animation QA report", defaultextension=".json",
            initialfile="animation_role_pair_qa.json", filetypes=[("JSON report", "*.json")],
        )
        if not output:
            return
        try:
            resolved_output = os.path.normcase(os.path.realpath(output))
            for source in inputs:
                tree = os.path.normcase(os.path.dirname(os.path.realpath(source)))
                if os.path.commonpath([tree, resolved_output]) == tree:
                    messagebox.showerror(TITLE, "Choose a report destination outside all four selected model folders.",
                                         parent=self.root)
                    return
        except ValueError:
            pass

        def work():
            from asset_source_qa import run_animation_role_pair_qa
            result = run_animation_role_pair_qa(*inputs, report_path=output)
            self.log("Offline role-pair report written: %s (first-person skeleton=%s, third-person skeleton=%s). "
                     "Cross-role gameplay compatibility and playback are not claimed." %
                     (output, result["first_person_skeleton_status"], result["third_person_skeleton_status"]))

        self.run_bg(work, "Comparing role-specific source and candidate rigs")

    # ------------------------------------------------------------------ helpers
    def log(self, msg):
        self.q.put(("log", str(msg)))

    def _pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.logbox.insert("end", val + "\n")
                    self.logbox.see("end")
                elif kind == "done":
                    self.busy.set("")
                    self.refresh_library()
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self.root.after(150, self._pump)

    def run_bg(self, fn, label):
        self.busy.set(label + " ...")

        def go():
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                self.log("ERROR: %s" % e)
            self.q.put(("done", None))
        threading.Thread(target=go, daemon=True).start()

    def show_image(self, label, img):
        from PIL import ImageTk
        if img is None:
            label.configure(image="", text="(no preview)")
            return
        ph = ImageTk.PhotoImage(img)
        label._ph = ph
        label.configure(image=ph, text="")

    # ------------------------------------------------------------------ Import tab
    def _import_tab(self, nb):
        f = ttk.Frame(nb, padding=6)
        nb.add(f, text="Import")
        left = ttk.Frame(f)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(f)
        right.pack(side="left", fill="y", padx=6)

        meta = ttk.LabelFrame(left, text="Where the files came from (files already on disk - no ripping, no downloads)",
                              padding=6)
        meta.pack(fill="x")
        self.source = tk.StringVar(value="sketchfab")
        self.licence = tk.StringVar(value="CC-BY")
        self.author, self.url, self.title_v, self.where = (tk.StringVar() for _ in range(4))
        r = 0
        ttk.Label(meta, text="Source").grid(row=r, column=0, sticky="w")
        cb = ttk.Combobox(meta, textvariable=self.source, values=list(HUB.SOURCES), state="readonly", width=14)
        cb.grid(row=r, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", self._source_changed)
        self.source_label = ttk.Label(meta, text="", wraplength=620, foreground="#555")
        self.source_label.grid(row=r, column=2, columnspan=3, sticky="w")
        r += 1
        ttk.Label(meta, text="Licence").grid(row=r, column=0, sticky="w")
        ttk.Combobox(meta, textvariable=self.licence, values=list(HUB.LICENCES), state="readonly",
                     width=22).grid(row=r, column=1, sticky="w")
        ttk.Label(meta, text="Author").grid(row=r, column=2, sticky="e")
        ttk.Entry(meta, textvariable=self.author, width=24).grid(row=r, column=3, sticky="w")
        r += 1
        ttk.Label(meta, text="Title").grid(row=r, column=0, sticky="w")
        ttk.Entry(meta, textvariable=self.title_v, width=28).grid(row=r, column=1, sticky="w")
        ttk.Label(meta, text="URL").grid(row=r, column=2, sticky="e")
        ttk.Entry(meta, textvariable=self.url, width=50).grid(row=r, column=3, columnspan=2, sticky="w")
        r += 1
        ttk.Label(meta, text="Game / site").grid(row=r, column=0, sticky="w")
        ttk.Entry(meta, textvariable=self.where, width=28).grid(row=r, column=1, sticky="w")

        opt = ttk.LabelFrame(left, text="Cleanup + targets", padding=6)
        opt.pack(fill="x", pady=4)
        self.tvars = {t: tk.BooleanVar(value=True) for t in HUB.TARGETS}
        for i, (t, spec) in enumerate(HUB.TARGETS.items()):
            ttk.Checkbutton(opt, text=spec["label"], variable=self.tvars[t]).grid(row=0, column=i, sticky="w")
        self.units, self.up = tk.StringVar(value="auto"), tk.StringVar(value="auto")
        self.scale, self.maxtex = tk.StringVar(value="1.0"), tk.StringVar(value="2048")
        self.fit, self.flipy, self.keep = tk.BooleanVar(value=True), tk.BooleanVar(), tk.BooleanVar()
        row = ttk.Frame(opt)
        row.grid(row=1, column=0, columnspan=4, sticky="w", pady=4)
        for lab, var, vals in (("Units", self.units, ["auto", "m", "cm", "in"]), ("Up", self.up, ["auto", "y", "z"]),
                               ("Max texture", self.maxtex, ["512", "1024", "2048", "4096"])):
            ttk.Label(row, text=lab).pack(side="left")
            ttk.Combobox(row, textvariable=var, values=vals, width=6).pack(side="left", padx=(0, 8))
        ttk.Label(row, text="Scale").pack(side="left")
        ttk.Entry(row, textvariable=self.scale, width=6).pack(side="left", padx=(0, 8))
        ttk.Checkbutton(row, text="Fit LOD0 to triangle budget", variable=self.fit).pack(side="left")
        ttk.Checkbutton(row, text="Flip normal Y (DirectX maps)", variable=self.flipy).pack(side="left")
        ttk.Checkbutton(row, text="Keep a copy of the source files", variable=self.keep).pack(side="left")

        bar = ttk.Frame(left)
        bar.pack(fill="x")
        ttk.Button(bar, text="Add folder...", command=self.add_folder).pack(side="left")
        ttk.Button(bar, text="Add files...", command=self.add_files).pack(side="left", padx=4)
        ttk.Button(bar, text="Clear", command=self.clear).pack(side="left")
        ttk.Button(bar, text="Preview", command=self.preview).pack(side="left", padx=12)
        ttk.Button(bar, text="Import + convert selected", command=self.do_import).pack(side="left")
        ttk.Button(bar, text="Import all", command=lambda: self.do_import(all_rows=True)).pack(side="left", padx=4)
        self.busy = tk.StringVar()
        ttk.Label(bar, textvariable=self.busy, foreground="#a60").pack(side="left", padx=8)

        cols = ("kind", "name", "format", "textures", "file")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", height=9, selectmode="extended")
        for c, w in zip(cols, (60, 200, 60, 70, 520)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, pady=4)
        self.logbox = tk.Text(left, height=10)
        self.logbox.pack(fill="both", expand=True)

        self.prev = tk.Label(right, width=380, height=380, bg="#202228", fg="white", text="(preview)")
        self.prev.pack()
        self.prev_info = ttk.Label(right, text="", wraplength=380, justify="left")
        self.prev_info.pack(fill="x", pady=4)
        nav = ttk.Frame(right)
        nav.pack()
        self.cam = None
        for txt, dy, dp in (("<", -30, 0), (">", 30, 0), ("up", 0, 15), ("down", 0, -15)):
            ttk.Button(nav, text=txt, width=5, command=lambda a=dy, b=dp: self.orbit(a, b)).pack(side="left")
        self._source_changed()

    def _source_changed(self, *_a):
        s = HUB.SOURCES[self.source.get()]
        self.licence.set(s["licence"])
        self.source_label.configure(text=s["label"] + (" - " + s["note"] if s["note"] else ""))
        if s["where"] and not self.where.get():
            self.where.set(s["where"])

    def _add(self, paths):
        for c in HUB.scan(paths):
            if any(c["file"] == x["file"] for x in self.cands):
                continue
            self.cands.append(c)
            self.tree.insert("", "end", iid=str(len(self.cands) - 1),
                             values=(c["kind"], c["name"], c["format"], len(c["textures"]), c["file"]))
        self.log("%d importable items" % len(self.cands))

    def add_folder(self):
        d = filedialog.askdirectory(title="Folder with your exported / downloaded assets")
        if d:
            self._add([d])

    def add_files(self):
        fs = filedialog.askopenfilenames(title="Asset files", filetypes=[
            ("Assets", "*.glb *.gltf *.fbx *.obj *.cast *.semodel *.xmodel_export *.png *.tga *.dds *.jpg *.wav *.ogg"),
            ("All", "*.*")])
        if fs:
            self._add(list(fs))

    def clear(self):
        self.cands = []
        self.tree.delete(*self.tree.get_children())

    def _selected(self):
        return [self.cands[int(i)] for i in self.tree.selection()]

    def _opts(self):
        return {"targets": [t for t, v in self.tvars.items() if v.get()], "units": self.units.get(),
                "up": self.up.get(), "scale": float(self.scale.get() or 1), "max_tex": int(self.maxtex.get() or 2048),
                "fit_budget": self.fit.get(), "flip_normal_y": self.flipy.get(), "keep_source": self.keep.get()}

    def _meta(self, c):
        return {"source": self.source.get(), "licence": self.licence.get(), "author": self.author.get(),
                "url": self.url.get(), "title": self.title_v.get() or c["name"], "where": self.where.get()}

    def preview(self):
        sel = self._selected()
        if not sel:
            return
        c = sel[0]
        if c["kind"] == "texture":
            from PIL import Image
            try:
                im = Image.open(c["file"])
                im.thumbnail((380, 380))
                self.show_image(self.prev, im.convert("RGB"))
                self.prev_info.configure(text="%s  %dx%d  role: %s" % (c["name"], *Image.open(c["file"]).size, c["role"]))
            except Exception as e:  # noqa: BLE001
                self.log("preview: %s" % e)
            return
        if c["kind"] != "model":
            self.prev_info.configure(text="audio: %s" % c["file"])
            return
        o = self._opts()

        def go():
            import tempfile
            src = HUB.load_source(c["file"], tempfile.mkdtemp(prefix="bw_hub_prev_"), c["textures"], self.log)
            n = HUB.normalise(src, o["units"], o["up"], o["scale"])
            self.src_cache["prev"] = n
            b = n.bounds()
            txt = "%s (%s)\ntris %d, verts %d, materials %d, joints %d\nsize %s in\n%s" % (
                c["name"], n.format, n.tris(), n.verts(), len(n.materials), n.joints,
                " x ".join("%.1f" % x for x in (b[1] - b[0])), "\n".join(n.notes[-4:]))
            self.q.put(("call", lambda: (self.prev_info.configure(text=txt), self._render())))
        self.run_bg(go, "loading preview")

    def _render(self):
        import model_viewer_core as MVC
        n = self.src_cache.get("prev")
        if n is None:
            return
        m = HUB.preview_model(n)
        if self.cam is None or getattr(self, "_cam_for", None) is not n:
            self.cam = MVC.Camera()
            self.cam.frame(m.bounds())
            self._cam_for = n
        img, _ = MVC.render(MVC.Scene(m), self.cam, 380, 380)
        self.show_image(self.prev, img)

    def orbit(self, dyaw, dpitch):
        if self.cam is not None:
            self.cam.yaw += dyaw
            self.cam.pitch = max(-85, min(85, self.cam.pitch + dpitch))
            self._render()

    def do_import(self, all_rows=False):
        rows = self.cands if all_rows else self._selected()
        if not rows:
            messagebox.showinfo(TITLE, "Pick items in the list first.")
            return
        try:
            for c in rows:
                HUB.check_meta(self._meta(c))
        except HUB.HubError as e:
            messagebox.showerror(TITLE, str(e))
            return
        o = self._opts()

        def go():
            for c in rows:
                self.log("== %s" % c["file"])
                try:
                    r = HUB.import_asset(c, self._meta(c), o, log=self.log)
                    m = r["manifest"]
                    self.log("   -> %s  checks %s  targets %s" % (r["dir"], (m.get("checks") or {}).get("verdict", "-"),
                                                                    ", ".join("%s:%s" % (k, v.get("status")) for k, v in
                                                                              m["targets"].items())))
                except Exception as e:  # noqa: BLE001
                    self.log("   FAILED: %s" % e)
        self.run_bg(go, "importing %d" % len(rows))

    # ------------------------------------------------------------------ Library tab
    def _library_tab(self, nb):
        f = ttk.Frame(nb, padding=6)
        nb.add(f, text="Library")
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Label(bar, text=HUB.DEFAULT_LIB).pack(side="left")
        ttk.Button(bar, text="Refresh", command=self.refresh_library).pack(side="left", padx=6)
        ttk.Button(bar, text="Open folder", command=self.open_entry).pack(side="left")
        ttk.Button(bar, text="Rebuild credits + hash list", command=self.rebuild).pack(side="left", padx=6)
        ttk.Button(bar, text="Publish safety check", command=self.safety).pack(side="left")
        cols = ("source", "name", "kind", "licence", "date", "targets", "checks")
        self.lib = ttk.Treeview(f, columns=cols, show="headings")
        for c, w in zip(cols, (90, 220, 60, 160, 120, 260, 80)):
            self.lib.heading(c, text=c)
            self.lib.column(c, width=w, anchor="w")
        self.lib.pack(fill="both", expand=True, pady=4)
        self.lib_out = tk.Text(f, height=12)
        self.lib_out.pack(fill="x")
        self.lib_rows = []
        self.refresh_library()

    def refresh_library(self):
        self.lib.delete(*self.lib.get_children())
        self.lib_rows = HUB.library()
        for i, m in enumerate(self.lib_rows):
            tg = ", ".join("%s:%s" % (k, str(v.get("status", ""))[:11]) for k, v in (m.get("targets") or {}).items())
            self.lib.insert("", "end", iid=str(i), values=(m["source"]["key"], m["name"], m["kind"],
                                                           m["licence"]["id"], m["date"], tg,
                                                           (m.get("checks") or {}).get("verdict", "-")))

    def _lib_sel(self):
        s = self.lib.selection()
        return self.lib_rows[int(s[0])] if s else None

    def open_entry(self):
        m = self._lib_sel()
        os.startfile(m["_dir"] if m else (HUB.DEFAULT_LIB if os.path.isdir(HUB.DEFAULT_LIB) else HERE))

    def rebuild(self):
        p = HUB.build_credits()
        n = HUB.rebuild_hash_list()
        self.lib_out.insert("end", "credits: %s\nhash list: %s\n" % (p, n))

    def safety(self):
        import publish_safety as PS
        m = self._lib_sel()
        target = m["_dir"] if m else HUB.DEFAULT_LIB
        PS._HUB = None
        rep = PS.scan([target])
        self.lib_out.delete("1.0", "end")
        self.lib_out.insert("end", PS.format_report(rep, 20))

    # ------------------------------------------------------------------ Older CoD tab
    def _oldcod_tab(self, nb):
        import asset_hub_oldcod as OC
        self.OC = OC
        f = ttk.Frame(nb, padding=6)
        nb.add(f, text="Older CoD")
        ttk.Label(f, text="Official Mod Tools raw folders (read only). Licence: " + OC.LICENCE_TEXT,
                  wraplength=1100).pack(anchor="w")
        self.inst = tk.Text(f, height=5)
        self.inst.pack(fill="x")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=4)
        ttk.Button(bar, text="Find installs", command=self.show_installs).pack(side="left")
        ttk.Button(bar, text="Index raw folders", command=self.index_raw).pack(side="left", padx=4)
        self.oc_q, self.oc_game, self.oc_kind = tk.StringVar(), tk.StringVar(value="bo3"), tk.StringVar(value="model")
        ttk.Label(bar, text="  Game").pack(side="left")
        ttk.Combobox(bar, textvariable=self.oc_game, values=list(OC.GAMES), width=5, state="readonly").pack(side="left")
        ttk.Combobox(bar, textvariable=self.oc_kind, values=["model", "texture", "sound", "material"], width=8,
                     state="readonly").pack(side="left")
        e = ttk.Entry(bar, textvariable=self.oc_q, width=30)
        e.pack(side="left", padx=4)
        e.bind("<Return>", lambda *_a: self.search_raw())
        ttk.Button(bar, text="Search", command=self.search_raw).pack(side="left")
        ttk.Button(bar, text="Map Maker asset browser...", command=self.open_mm_browser).pack(side="right")
        ttk.Button(bar, text="Import my Greyhound / Wraith export folder...",
                   command=self.import_greyhound).pack(side="right", padx=4)
        self.oc_list = tk.Listbox(f)
        self.oc_list.pack(fill="both", expand=True)
        self.show_installs()

    def _ghosts_tab(self, nb):
        """Ghosts (IW6): an import source, never a write target. What can read it, and how."""
        f = ttk.Frame(nb, padding=6)
        nb.add(f, text="Ghosts (IW6)")
        ttk.Label(f, text="Call of Duty: Ghosts is an IMPORT SOURCE. We read its files and convert them towards BO7; "
                          "we never write a Ghosts zone. Ghosts has no Mod Tools raw folders -- extraction goes "
                          "through a zone reader, and this tab reports which one is actually present and verified.",
                  wraplength=1100).pack(anchor="w")
        self.gh_status = tk.Text(f, height=10)
        self.gh_status.pack(fill="x", pady=4)
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=4)
        ttk.Button(bar, text="Refresh backends", command=self.gh_refresh).pack(side="left")
        ttk.Button(bar, text="Pick extractor for Ghosts", command=self.gh_pick).pack(side="left", padx=4)
        ttk.Button(bar, text="Where is a Ghosts install?", command=self.gh_find_install).pack(side="left")
        ttk.Label(f, text="A GUI-only extractor cannot be driven from here (no input injection). When only the GUI "
                          "is available this tab shows the exact command to run or the steps to click.",
                  wraplength=1100).pack(anchor="w", pady=(6, 0))
        self.gh_refresh()

    def gh_refresh(self):
        import bw_extract_backend as EB
        self.gh_status.delete("1.0", "end")
        for b in EB.backends():
            self.gh_status.insert("end", "%-12s %-18s %-9s %-14s %s\n" % (
                b['name'], b['state'], b['interface'], b['licence'][:14],
                ('iw6 profile present' if 'iw6' in (b.get('games') or []) else 'no Ghosts support')))
        self.gh_status.insert("end", "\nGhosts-capable backends present: %d\n"
                              % len([b for b in EB.backends() if b['present'] and 'iw6' in (b.get('games') or [])]))

    def gh_pick(self):
        import bw_extract_backend as EB
        rows = EB.pick('ghosts', 'model')
        self.gh_status.insert("end", "\n")
        if not rows:
            self.gh_status.insert("end", "no present backend claims Ghosts. Acquire GrayWolf or ZoneKit first.\n")
            return
        for b in rows:
            self.gh_status.insert("end", "pick: %s (%s, %s)\n" % (b['name'], b['state'], b['interface']))
            if b.get('cli'):
                self.gh_status.insert("end", "  " + b['cli'][0].format(
                    exe=b['path'], game='iw6', install='<Ghosts install>', out='<out>') + "\n")
            if b['state'] != 'verified':
                self.gh_status.insert("end", "  needs a human: %s\n" % b.get('why', ''))

    def gh_find_install(self):
        import glob
        roots = [r'C:\Program Files (x86)\Steam\steamapps\common\Call of Duty Ghosts',
                 r'D:\SteamLibrary\steamapps\common\Call of Duty Ghosts',
                 r'E:\SteamLibrary\steamapps\common\Call of Duty Ghosts',
                 r'D:\Games\Call of Duty Ghosts', r'E:\Games\Call of Duty Ghosts']
        found = [r for r in roots if os.path.isdir(r)]
        more = []
        for base in ('D:/', 'E:/', 'C:/Program Files (x86)/Steam/steamapps/common'):
            try:
                more += glob.glob(os.path.join(base, '*Ghosts*'))
            except OSError:
                pass
        out = found + [m for m in more if m not in found]
        self.gh_status.insert("end", "\nGhosts installs found: %s\n" % (', '.join(out) if out else
                                                                         'none on this PC (extraction needs the game files)'))

    def show_installs(self):
        self.inst.delete("1.0", "end")
        for g, r in self.OC.installs().items():
            self.inst.insert("end", "%-4s %-28s %s%s\n" % (g, r["title"], r["status"],
                                                           ("  (" + r["root"] + ")") if r["root"] else ""))
        gh = self.OC.greyhound_folders()
        self.inst.insert("end", "Greyhound export folders: %s\n" % (", ".join(x.get("folder", "?") for x in gh[:4])
                                                                     if gh else "none found"))

    def index_raw(self):
        def go():
            d = self.OC.build_index()
            for g, r in d["games"].items():
                self.log("Older CoD %s: %s (%d)" % (g, r["status"], r["count"]))
            self.q.put(("call", self.search_raw))
        self.run_bg(go, "indexing raw folders")

    def search_raw(self):
        self.oc_list.delete(0, "end")
        for r in self.OC.search(self.oc_q.get(), self.oc_game.get(), self.oc_kind.get(), 3000):
            self.oc_list.insert("end", "%-60s %s" % (r["name"], r["rel"]))

    def import_greyhound(self):
        d = filedialog.askdirectory(title="Your Greyhound / Wraith / Cordycep export folder (already exported)")
        if not d:
            return
        self.source.set("greyhound")
        self._source_changed()
        self.clear()
        self._add([d])
        self.nb.select(0)

    def open_mm_browser(self):
        import asset_hub_browser as AHB
        p = filedialog.askopenfilename(title="Map Maker project to insert props into (data\\maps\\<key>.json)",
                                       initialdir=os.path.join(os.path.dirname(HERE), "data", "maps"),
                                       filetypes=[("Map project", "*.json")])
        AHB.open_browser(self.root, target=self.oc_game.get(), project_path=p or None)

    # ------------------------------------------------------------------ BO7 models tab
    def _bo7_tab(self, nb):
        import asset_hub_bo7 as B7
        self.B7 = B7
        f = ttk.Frame(nb, padding=6)
        nb.add(f, text="BO7 models")
        ttk.Label(f, text="BO7's OWN models by name (BO7 cannot load new models; look-alikes place these). "
                          "Exported meshes / renders are local only.", wraplength=1100).pack(anchor="w")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=4)
        self.b_q, self.b_col, self.b_tag = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.b_min, self.b_max, self.b_host = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.b_spawn = tk.BooleanVar(value=True)
        for lab, var, w, vals in (("Text", self.b_q, 22, None),
                                  ("Colour", self.b_col, 12, ["", "warm brown", "brown", "orange", "tan", "yellow",
                                                              "red", "green", "teal", "blue", "grey", "light grey",
                                                              "dark grey", "black", "white", "warm", "cool", "dark"]),
                                  ("Tag", self.b_tag, 12, [""] + list(B7.TAG_WORDS)),
                                  ("Min size", self.b_min, 6, None), ("Max size", self.b_max, 6, None),
                                  ("Host map", self.b_host, 16, None)):
            ttk.Label(bar, text=lab).pack(side="left")
            (ttk.Combobox(bar, textvariable=var, values=vals, width=w) if vals else
             ttk.Entry(bar, textvariable=var, width=w)).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(bar, text="spawnable only", variable=self.b_spawn).pack(side="left")
        ttk.Button(bar, text="Search", command=self.b_search).pack(side="left", padx=4)
        ttk.Button(bar, text="Rebuild index", command=self.b_rebuild).pack(side="left")
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        cols = ("name", "size", "colour", "tags", "hosts")
        self.b_tree = ttk.Treeview(body, columns=cols, show="headings")
        for c, w in zip(cols, (330, 110, 120, 200, 220)):
            self.b_tree.heading(c, text=c)
            self.b_tree.column(c, width=w, anchor="w")
        self.b_tree.pack(side="left", fill="both", expand=True)
        self.b_tree.bind("<<TreeviewSelect>>", self.b_select)
        side = ttk.Frame(body)
        side.pack(side="left", fill="y", padx=6)
        self.b_img = tk.Label(side, width=200, height=200, bg="#202228", fg="white", text="(thumbnail)")
        self.b_img.pack()
        self.b_info = tk.Text(side, width=44, height=12, wrap="word")
        self.b_info.pack(pady=4)
        self.b_prof, self.b_role = tk.StringVar(), tk.StringVar(value="palette")
        profs = B7.profiles()
        if profs:
            self.b_prof.set(profs[0])
        ttk.Label(side, text="Look-alike profile").pack(anchor="w")
        ttk.Combobox(side, textvariable=self.b_prof, values=profs, width=44).pack()
        ttk.Combobox(side, textvariable=self.b_role, values=list(B7.ROLES), width=10, state="readonly").pack(anchor="w")
        ttk.Button(side, text="Use in look-alike", command=self.b_use).pack(fill="x", pady=4)
        self.b_rows = []

    def b_search(self):
        def num(v):
            try:
                return float(v)
            except ValueError:
                return None
        rows = self.B7.search(self.b_q.get(), self.b_col.get(), num(self.b_min.get()), num(self.b_max.get()),
                              self.b_host.get().strip(), self.b_spawn.get(), self.b_tag.get(), 2000)
        self.b_rows = rows
        self.b_tree.delete(*self.b_tree.get_children())
        for i, r in enumerate(rows):
            self.b_tree.insert("", "end", iid=str(i), values=(
                r["name"], "x".join("%.0f" % x for x in r["size"]) if r.get("size") else "?",
                ", ".join(r.get("colour", [])[:2]), ", ".join(r.get("tags", [])[:4]),
                ("PROVEN " if r.get("known_spawnable") else "") + ", ".join(r.get("spawnable_on", [])[:3])))

    def b_rebuild(self):
        self.run_bg(lambda: self.B7.build_index(log=self.log), "indexing BO7 names")

    def b_select(self, *_a):
        s = self.b_tree.selection()
        if not s:
            return
        r = self.b_rows[int(s[0])]
        self.b_info.delete("1.0", "end")
        self.b_info.insert("end", self.B7.describe(r))

        def go():
            p = self.B7.thumbnail(r["name"])

            def show():
                if p:
                    from PIL import Image
                    self.show_image(self.b_img, Image.open(p).convert("RGB"))
                else:
                    self.b_img.configure(image="", text="(no exported mesh)")
            self.q.put(("call", show))
        threading.Thread(target=go, daemon=True).start()

    def b_use(self):
        s = self.b_tree.selection()
        if not s or not self.b_prof.get():
            messagebox.showinfo(TITLE, "Pick a model and a look-alike profile.")
            return
        r = self.b_rows[int(s[0])]
        try:
            self.B7.use_in_lookalike(self.b_prof.get(), r["name"], self.b_role.get())
            self.log("look-alike: %s added as %s to %s" % (r["name"], self.b_role.get(), self.b_prof.get()))
            messagebox.showinfo(TITLE, "%s added as %s." % (r["name"], self.b_role.get()))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(TITLE, str(e))


def main():
    root = tk.Tk()
    App(root)
    from shared_asset_review import attach
    attach(root, skeleton=False)
    root.mainloop()


if __name__ == "__main__":
    main()
