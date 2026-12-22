r"""texture_tool.pyw - Blackwing Texture Tool (window). Engine: tools\texture_core.py (12-01, claude-texture-tool).

Left   the batch: add files / a folder (PNG TGA TIF DDS JPG BMP); each row = one picture with its role (colour /
       normal / gloss / roughness / specular / metal / AO / height / emissive / opacity / UI). Right-click = change role.
Right  preview with channel buttons (RGB / R / G / B / A) + facts (size, alpha use, normal-likeness).
Bottom target (BO3 / WaW / BO1 / BO7 2D UI), sizes, normal / gloss / AO / alpha / colour-space options, naming,
       GDT (material type, surface, usage), output: folder / asset library / replace (backup first).
Buttons Check (no files written), Rename copies, Process + write GDT, HUD budget (512 limit, via the Map Checker),
generic Camo pack, and a verified BO7 world-weapon-camo fixture builder. The fixture uses stock AK-27 weapon meshes;
ordinary world-material rebinding and original BO3 model loading are not supported by this method.
The BO7 name browser uses a local read-only GrayWolf index. Optional camo install targets only an existing Kronos
Assets\Camos folder, checks BO7 is closed, and creates a backup/restore receipt. Base-color slots 0-6 and glow slot
21 have been seen live on stock world-spawned weapon meshes; they do not rebind ordinary map materials. No game files
are changed by the world-camo package builder.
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
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import texture_core as TC  # noqa: E402
import game_targets as GT  # noqa: E402
import asset_hub_core as HUB  # noqa: E402
import bo7_hybrid_surface as HS  # noqa: E402

TITLE = TC.APP
ROLE_CHOICES = ("colour", "normal", "gloss", "roughness", "specular", "metal", "ao", "height", "emissive", "opacity",
                "ui")


class App:
    def __init__(self, root):
        self.root = root
        root.title(TITLE)
        root.geometry("1280x820")
        try:
            root.iconbitmap(os.path.join(HERE, "texture_tool.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.files, self.roles, self.photo, self.cur_img = [], {}, None, None
        self.busy = tk.StringVar(value="")
        self._build()
        root.after(150, self._pump)

    # ------------------------------------------------------------------ layout
    def _build(self):
        top = ttk.Frame(self.root, padding=4)
        top.pack(fill="both", expand=True)
        pw = ttk.PanedWindow(top, orient="horizontal")
        pw.pack(fill="both", expand=True)

        left = ttk.Frame(pw)
        pw.add(left, weight=3)
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        for txt, fn in (("Add files", self.add_files), ("Add folder", self.add_folder),
                        ("BO7 asset names", self.search_bo7_names), ("Remove", self.remove),
                        ("Clear", self.clear)):
            ttk.Button(bar, text=txt, command=fn).pack(side="left", padx=2)
        cols = ("role", "set", "size", "format", "issues")
        self.tree = ttk.Treeview(left, columns=cols, show="tree headings", selectmode="extended")
        self.tree.heading("#0", text="file")
        self.tree.column("#0", width=230)
        for c, w in zip(cols, (80, 150, 80, 50, 260)):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, stretch=(c == "issues"))
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.preview())
        self.tree.bind("<Button-3>", self.role_menu)
        self.tree.tag_configure("red", foreground="#c62828")
        self.tree.tag_configure("yellow", foreground="#a36b00")

        right = ttk.Frame(pw)
        pw.add(right, weight=2)
        ch = ttk.Frame(right)
        ch.pack(fill="x")
        self.channel = tk.StringVar(value="RGB")
        for c in ("RGB", "R", "G", "B", "A"):
            ttk.Radiobutton(ch, text=c, value=c, variable=self.channel, command=self.preview).pack(side="left")
        self.canvas = ttk.Label(right, anchor="center")
        self.canvas.pack(fill="both", expand=True)
        self.facts = tk.Text(right, height=7, wrap="word")
        self.facts.pack(fill="x")

        opts = ttk.LabelFrame(self.root, text="Options", padding=4)
        opts.pack(fill="x", padx=4)
        self.v = {}

        def combo(r, c, label, key, values, default, width=14):
            ttk.Label(opts, text=label).grid(row=r, column=c, sticky="e", padx=2)
            var = tk.StringVar(value=default)
            ttk.Combobox(opts, textvariable=var, values=values, width=width, state="readonly").grid(
                row=r, column=c + 1, sticky="w", padx=2)
            self.v[key] = var
            return var

        def entry(r, c, label, key, default="", width=16):
            ttk.Label(opts, text=label).grid(row=r, column=c, sticky="e", padx=2)
            var = tk.StringVar(value=default)
            ttk.Entry(opts, textvariable=var, width=width).grid(row=r, column=c + 1, sticky="w", padx=2)
            self.v[key] = var
            return var

        def check(r, c, label, key, default):
            var = tk.BooleanVar(value=default)
            ttk.Checkbutton(opts, text=label, variable=var).grid(row=r, column=c, columnspan=2, sticky="w", padx=2)
            self.v[key] = var
            return var

        tgt = combo(0, 0, "Target", "target", list(GT.keys_for("texture_tool")), GT.key_of(GT.initial_target("texture_tool", default="bo3")), 8)
        tgt.trace_add("write", lambda *a: self.target_changed())
        combo(0, 2, "Max size", "max_side", ["recommended", "512", "1024", "2048", "4096", "8192"], "recommended", 11)
        combo(0, 4, "Power of 2", "pow2_mode", ["nearest", "floor", "ceil"], "nearest", 8)
        entry(0, 6, "Name prefix", "prefix", "", 12)
        entry(0, 8, "Map folder", "asset_folder", "", 16)
        entry(0, 10, "GDT name", "gdt_name", "", 18)

        combo(1, 0, "Normal in", "normal_in", ["auto", "gl", "dx"], "auto", 8)
        combo(1, 2, "Normal out", "normal_out", ["target", "gl", "dx"], "target", 8)
        entry(1, 4, "Bump strength", "normal_strength", "4.0", 6)
        entry(1, 6, "Flat gloss", "default_gloss", "0.35", 6)
        combo(1, 8, "Alpha", "alpha", ["auto", "keep", "cutout", "drop"], "auto", 8)
        check(1, 10, "colour is linear (convert to sRGB)", "input_linear", False)

        check(2, 0, "generate missing normal", "generate_normal", True)
        check(2, 2, "renormalise normals", "renormalise", True)
        check(2, 4, "flat gloss if missing", "generate_gloss", True)
        check(2, 6, "generate AO", "generate_ao", False)
        check(2, 8, "metal map -> spec colour", "metal_workflow", True)
        check(2, 10, "2D UI picture (HUD / menu)", "ui", False)

        combo(3, 0, "Material type", "material_type", list(TC.BO3_MATERIAL_TYPES), "auto", 22)
        combo(3, 2, "Surface", "surface_type", ["auto"] + list(TC.BO3_SURFACES), "auto", 14)
        combo(3, 4, "Usage", "usage", list(TC.BO3_USAGE), "<not in editor>", 14)
        check(3, 6, "write GDT entries", "write_gdt", True)

        combo(4, 0, "Output", "mode", ["folder", "library", "replace"], "folder", 8)
        ttk.Label(opts, text="Folder").grid(row=4, column=2, sticky="e")
        self.v["out_dir"] = tk.StringVar(value="")
        ttk.Entry(opts, textvariable=self.v["out_dir"], width=40).grid(row=4, column=3, columnspan=3, sticky="we")
        ttk.Button(opts, text="...", width=3, command=self.pick_out).grid(row=4, column=6, sticky="w")
        combo(4, 7, "Library source", "source", list(HUB.SOURCES), "own", 12)
        combo(4, 9, "Licence", "licence", list(HUB.LICENCES), "own", 18)
        entry(5, 0, "Author (CC-BY)", "author", "", 16)
        entry(5, 2, "Web page (CC-BY)", "url", "", 30)

        acts = ttk.Frame(self.root, padding=4)
        acts.pack(fill="x")
        for txt, fn in (("Check", self.do_check), ("Rename copies", self.do_rename), ("Process + GDT", self.do_process),
                        ("HUD budget (512)", self.do_budget), ("Camo pack…", self.do_camo_pack),
                        ("BO7 world camo…", self.do_world_camo_pack),
                        ("Install camo pack…", self.do_camo_install), ("Restore camo pack…", self.do_camo_restore),
                        ("Open output", self.open_out)):
            ttk.Button(acts, text=txt, command=fn).pack(side="left", padx=3)
        self.note = ttk.Label(acts, text="", foreground="#555")
        self.note.pack(side="left", padx=10)
        ttk.Label(acts, textvariable=self.busy, foreground="#1565c0").pack(side="right")
        self.logbox = tk.Text(self.root, height=9, wrap="word")
        self.logbox.pack(fill="both", padx=4, pady=(0, 4))
        self.target_changed()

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

    def target_changed(self):
        t = TC.TARGETS[self.v["target"].get()]
        self.note.config(text="%s - max %d (hard %d), recommended %d. %s" % (
            t["label"], t["max"], t["hard"], t["recommended"], t["note"]))

    def options(self):
        g = {k: v.get() for k, v in self.v.items()}
        o = {"target": g["target"], "prefix": g["prefix"].strip(), "asset_folder": g["asset_folder"].strip(),
             "gdt_name": g["gdt_name"].strip(), "normal_in": g["normal_in"], "pow2_mode": g["pow2_mode"],
             "normal_out": None if g["normal_out"] == "target" else g["normal_out"], "alpha": g["alpha"],
             "input_linear": g["input_linear"], "generate_normal": g["generate_normal"],
             "renormalise": g["renormalise"], "generate_gloss": g["generate_gloss"], "generate_ao": g["generate_ao"],
             "metal_workflow": g["metal_workflow"], "ui": g["ui"], "material_type": g["material_type"],
             "surface_type": g["surface_type"], "usage": g["usage"], "write_gdt": g["write_gdt"],
             "roles": dict(self.roles)}
        t = TC.TARGETS[o["target"]]
        o["max_side"] = t["recommended"] if g["max_side"] == "recommended" else int(g["max_side"])
        for k in ("normal_strength", "default_gloss"):
            try:
                o[k] = float(g[k])
            except ValueError:
                pass
        if o["target"] != "bo3" and o["material_type"] not in TC.WAW_MATERIAL_TYPES:
            o["material_type"] = "auto"
        return o

    # ------------------------------------------------------------------ batch list
    def add_files(self):
        fs = filedialog.askopenfilenames(title="Pictures", filetypes=[("Pictures", " ".join(
            "*" + e for e in TC.IMAGE_EXT)), ("All", "*.*")])
        self._add(list(fs))

    def add_folder(self):
        d = filedialog.askdirectory(title="Folder with pictures")
        if d:
            self._add(TC.scan([d]))

    def _add(self, fs):
        for f in TC.scan(fs):
            if f not in self.files:
                self.files.append(f)
        self.refresh()

    def remove(self):
        for iid in self.tree.selection():
            if iid in self.files:
                self.files.remove(iid)
                self.roles.pop(iid, None)
        self.refresh()

    def clear(self):
        self.files, self.roles = [], {}
        self.refresh()

    def refresh(self, findings=None):
        self.tree.delete(*self.tree.get_children())
        by_file = {}
        for f in findings or []:
            by_file.setdefault(f["file"], []).append(f)
        sets = TC.group_sets(self.files, self.roles)
        role_of, set_of = {}, {}
        for s in sets.values():
            for r, p in s["maps"].items():
                role_of[p], set_of[p] = r, s["name"]
            for p in s["unknown"] + s["extra"]:
                role_of[p], set_of[p] = "?", s["name"]
        for f in self.files:
            try:
                from PIL import Image
                with Image.open(f) as im:
                    size = "%dx%d" % im.size
            except Exception:  # noqa: BLE001
                size = "?"
            fl = by_file.get(f, [])
            tag = "red" if any(x["level"] == "red" for x in fl) else ("yellow" if any(
                x["level"] == "yellow" for x in fl) else "")
            self.tree.insert("", "end", iid=f, text=os.path.basename(f), tags=(tag,) if tag else (),
                             values=(role_of.get(f, "?"), set_of.get(f, ""), size, os.path.splitext(f)[1][1:].lower(),
                                     "; ".join(x["msg"] for x in fl)))

    def role_menu(self, ev):
        iid = self.tree.identify_row(ev.y)
        if not iid:
            return
        if iid not in self.tree.selection():
            self.tree.selection_set(iid)
        m = tk.Menu(self.root, tearoff=0)
        for r in ROLE_CHOICES:
            m.add_command(label="role: " + r, command=lambda r=r: self.set_role(r))
        m.add_separator()
        m.add_command(label="role: from name", command=lambda: self.set_role(None))
        m.tk_popup(ev.x_root, ev.y_root)

    def set_role(self, role):
        for iid in self.tree.selection():
            if role is None:
                self.roles.pop(iid, None)
            else:
                self.roles[iid] = role
        self.refresh()

    # ------------------------------------------------------------------ preview
    def preview(self):
        sel = self.tree.selection()
        if not sel:
            return
        f = sel[0]
        try:
            im = TC.load(f)
        except TC.TextureError as e:
            self.facts.delete("1.0", "end")
            self.facts.insert("end", str(e))
            return
        from PIL import Image, ImageTk
        c = self.channel.get()
        show = im.convert("RGBA")
        if c in "RGBA" and len(c) == 1:
            show = show.getchannel(c).convert("RGB")
        else:
            bg = Image.new("RGBA", show.size, (90, 90, 90, 255))   # alpha shown over grey
            show = Image.alpha_composite(bg, show).convert("RGB")
        w = max(200, self.canvas.winfo_width() - 8)
        h = max(200, self.canvas.winfo_height() - 8)
        show.thumbnail((w, h))
        self.photo = ImageTk.PhotoImage(show)
        self.canvas.config(image=self.photo)
        a = TC.analyse(f, im)
        base, role = TC.split_role(os.path.splitext(os.path.basename(f))[0])
        t = self.v["target"].get()
        to = TC.target_size(a["size"][0], a["size"][1], t, self.options()["max_side"], self.v["pow2_mode"].get())
        lines = ["%s  (%s)" % (a["name"], a["format"]), "size %dx%d  mode %s  -> %s %dx%d" % (
            a["size"][0], a["size"][1], a["mode"], t.upper(), to[0], to[1]),
            "role %s  (set '%s', owner name %s)" % (self.roles.get(f, role), base, TC.owner_name(
                base, self.v["prefix"].get())),
            "alpha: %s   greyscale: %s   power of 2: %s" % (a["alpha"], a["grey"], a["pow2"]),
            "looks like a normal map: %s (avg length %.2f)   convention guess: %s" % (
                a["normal_like"], a["normal_length"], TC.guess_normal_convention(f)),
            "mean RGB %s" % a["mean"]]
        r = self.roles.get(f, role) or "colour"
        if r in TC.ROLES and TC.ROLES[r][1]:
            comp = TC.COMPRESSION.get("colour_alpha" if r == "colour" and a["alpha"] != "none" else r, "compressed")
            lines.append("BO3: semantic %s, %s, %s -> %s" % (TC.ROLES[r][1], TC.ROLES[r][3].upper(), comp,
                                                            TC.COMPRESSION_HINT.get(comp, "")))
        self.facts.delete("1.0", "end")
        self.facts.insert("end", "\n".join(lines))

    # ------------------------------------------------------------------ actions
    def pick_out(self):
        d = filedialog.askdirectory(title="Output folder (new files go here; originals are never touched)")
        if d:
            self.v["out_dir"].set(d)

    def open_out(self):
        d = self.v["out_dir"].get()
        if d and os.path.isdir(d):
            os.startfile(d)  # noqa: S606 - opens Explorer

    def do_check(self):
        if not self.files:
            return
        o = self.options()

        def go():
            proj = None
            if o["target"] == "bo3":
                try:
                    import bw_paths
                    proj = bw_paths.bo3_project()
                except Exception:  # noqa: BLE001
                    proj = None
            f = TC.check(self.files, o["target"], o, proj)
            for x in f:
                self.log("%-6s %s: %s%s" % (x["level"].upper(), x["set"], x["msg"],
                                            ("  -> " + x["fix"]) if x["fix"] else ""))
            self.log("check: %d red, %d yellow, %d info" % tuple(sum(1 for x in f if x["level"] == lv)
                                                               for lv in ("red", "yellow", "info")))
            self.q.put(("call", lambda: self.refresh(f)))
        self.run_bg(go, "Checking")

    def do_rename(self):
        if not self.files:
            return
        d = filedialog.askdirectory(title="Folder for the renamed COPIES (originals stay as they are)")
        if not d:
            return
        prefix = self.v["prefix"].get()
        plan = TC.rename_plan(self.files, prefix)
        if not messagebox.askyesno(TITLE, "Copy %d file(s) under the owner's naming into\n%s?\n\n%s" % (
                len(plan), d, "\n".join("%s -> %s" % (os.path.basename(a), b) for a, b in plan[:15]))):
            return

        def go():
            done = TC.rename_copy(self.files, d, prefix)
            self.log("renamed copies: %d into %s" % (len(done), d))
        self.run_bg(go, "Renaming")

    def do_process(self):
        if not self.files:
            return
        o = self.options()
        mode = self.v["mode"].get()
        out = self.v["out_dir"].get().strip()
        if mode == "folder" and not out:
            self.pick_out()
            out = self.v["out_dir"].get().strip()
            if not out:
                return
        if mode == "replace" and not messagebox.askyesno(
                TITLE, "Replace: every original is first COPIED to _texture_tool_backup\\<time>\\ next to it, then the "
                "processed files are written beside the originals. Go on?"):
            return
        meta = {"source": self.v["source"].get(), "licence": self.v["licence"].get(), "author": self.v["author"].get(),
                "url": self.v["url"].get(), "name": o["gdt_name"] or None}

        def go():
            r = TC.process(self.files, out or None, o, mode=mode, meta=meta, log=self.log)
            for res in r["results"]:
                for n in res["notes"]:
                    self.log("  %s: %s" % (res["name"], n))
            self.log("done: %d set(s), %d error(s). Output %s%s" % (
                len(r["results"]), len(r["errors"]), r["out_dir"], ("; GDT " + r["gdt"]) if r["gdt"] else ""))
            if r["out_dir"]:
                self.q.put(("call", lambda: self.v["out_dir"].set(r["out_dir"])))
            if o["target"] == "bo3" and r["gdt"]:
                self.log("BO3: copy the pictures to <project>\\%s and the .gdt to <project>\\source_data, then "
                         "open APE once (it registers them)." % TC.TARGETS["bo3"]["texture_dir"].format(
                             folder=o["asset_folder"] or "blackwing"))
        self.run_bg(go, "Processing")

    def do_budget(self):
        o = self.options()
        new_ui = 0
        if o["ui"] or o["target"] == "bo3":
            new_ui = len(TC.group_sets(self.files, self.roles)) if o["ui"] else 0

        def go():
            b = TC.material_budget(None, new_ui)
            self.log("HUD materials (%s): %d now + %d new UI = %d of the ~%d safe line (hard %d): %s, %d left. %s" % (
                b["map"], b["hud_materials"], b["new_ui"], b["after"], b["safe"], b["hard"], b["level"].upper(),
                b["left"], b["note"]))
        self.run_bg(go, "Counting HUD materials")

    def search_bo7_names(self):
        """Read-only browser for the local BO7 zone-name index."""
        win = tk.Toplevel(self.root)
        win.title("BO7 Indexed Asset Names")
        win.geometry("900x560")
        win.transient(self.root)
        query = tk.StringVar()
        kind = tk.StringVar(value="image")
        map_filter = tk.StringVar(value="Any map")
        index_path = tk.StringVar()
        status = tk.StringVar(value=(
            "Read-only index search. A name hit is not proof of live loading or world-texture replacement."
        ))

        controls = ttk.Frame(win, padding=8)
        controls.pack(fill="x")
        ttk.Label(controls, text="Name contains").grid(row=0, column=0, sticky="e", padx=3)
        query_entry = ttk.Entry(controls, textvariable=query, width=28)
        query_entry.grid(row=0, column=1, sticky="we", padx=3)
        ttk.Label(controls, text="Type").grid(row=0, column=2, sticky="e", padx=3)
        ttk.Combobox(controls, textvariable=kind, values=("image", "material", "model", "anim"),
                     state="readonly", width=12).grid(row=0, column=3, padx=3)
        ttk.Label(controls, text="Map").grid(row=0, column=4, sticky="e", padx=3)
        try:
            import bo7_zone_db
            map_values = ("Any map", *bo7_zone_db.MAPS)
        except Exception:  # noqa: BLE001
            map_values = ("Any map",)
        ttk.Combobox(controls, textvariable=map_filter, values=map_values,
                     state="readonly", width=20).grid(row=0, column=5, padx=3)

        ttk.Label(controls, text="Index").grid(row=1, column=0, sticky="e", padx=3, pady=6)
        ttk.Entry(controls, textvariable=index_path, width=60).grid(row=1, column=1, columnspan=4,
                                                                   sticky="we", padx=3, pady=6)

        def pick_index():
            path = filedialog.askopenfilename(
                parent=win, title="Choose GrayWolf BO7 index", filetypes=(("GrayWolf index", "*.gwi"), ("All files", "*.*")))
            if path:
                index_path.set(path)

        ttk.Button(controls, text="Browse…", command=pick_index).grid(row=1, column=5, padx=3, pady=6)
        controls.columnconfigure(1, weight=1)

        columns = ("type", "name", "zone files", "evidence")
        tree = ttk.Treeview(win, columns=columns, show="headings", height=18)
        for col, width in zip(columns, (100, 260, 340, 190)):
            tree.heading(col, text=col)
            tree.column(col, width=width, stretch=(col == "zone files"))
        tree.pack(fill="both", expand=True, padx=8)

        def copy_selected(_event=None):
            selected = tree.selection()
            if not selected:
                return
            values = tree.item(selected[0], "values")
            win.clipboard_clear()
            win.clipboard_append(values[1])
            status.set("Copied indexed asset name. Index membership does not prove in-match loading.")

        tree.bind("<Double-1>", copy_selected)
        ttk.Label(win, textvariable=status, wraplength=860, padding=8).pack(fill="x")

        def search():
            for item in tree.get_children():
                tree.delete(item)
            q = query.get().strip()
            if not q:
                status.set("Enter one or more name fragments to search.")
                return
            selected_map = map_filter.get()
            selected_kind = kind.get()
            selected_index = index_path.get().strip() or None
            status.set("Searching the local index…")

            def work():
                try:
                    result = TC.find_bo7_assets(
                        q, selected_kind, None if selected_map == "Any map" else selected_map,
                        selected_index, limit=500)
                    def show():
                        if not win.winfo_exists():
                            return
                        for row in result["matches"]:
                            tree.insert("", "end", values=(row["asset_type"], row["name"],
                                       ", ".join(row["zone_files"]), "indexed; live unverified"))
                        status.set(f"{len(result['matches'])} match(es). {result['note']}")
                    self.q.put(("call", show))
                except Exception as exc:  # noqa: BLE001
                    message = str(exc)
                    self.q.put(("call", lambda: status.set("Index search failed: " + message)))

            threading.Thread(target=work, daemon=True).start()

        ttk.Button(controls, text="Search", command=search).grid(row=0, column=6, padx=6)
        query_entry.bind("<Return>", lambda _e: search())
        query_entry.focus_set()

    def do_camo_pack(self):
        if not self.files:
            messagebox.showinfo(TITLE, "Add PNG, DDS, or TGA camo images first. The main preview shows the selected 2D image; weapon-slot use is unverified.")
            return
        parent = filedialog.askdirectory(title="Choose a parent folder for the prepared camo pack")
        if not parent:
            return
        package_dir = os.path.join(parent, "Blackwing_Camo_Pack")
        sources = list(self.files)

        def go():
            report = TC.prepare_camo_package(sources, package_dir)
            self.log("Camo package prepared: %d image(s) at %s" % (report["asset_count"], report["package_dir"]))
            self.log("Package SHA-256 and extension checks passed; no Kronos files were changed. In-game camo use is unverified.")
            for row in report["assets"]:
                self.log("  %s  %s  %s" % (row["file"], row["sha256"], row["bytes"]))
            self.q.put(("call", lambda: self.v["out_dir"].set(package_dir)))
        self.run_bg(go, "Preparing camo pack")

    def do_world_camo_pack(self):
        source = filedialog.askopenfilename(parent=self.root, title="Choose one original BO3 color texture",
                                            filetypes=(("Image files", "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp"),
                                                       ("All files", "*.*")))
        if not source:
            return
        match = HS.suggest_camo(source)
        default_camo = match.get("camo") or "sat_camo_base_05_zm"
        camo = simpledialog.askstring("BO7 world camo", "BO7 camo name (known Mustafar names are pre-matched):",
                                      initialvalue=default_camo, parent=self.root)
        if camo is None:
            return
        options = "\n".join("%s — %s" % (r["id"], r["label"]) for r in HS.carrier_options() if r["buildable"])
        carrier_id = simpledialog.askstring("BO7 world carrier",
                                            "Enter an exact carrier profile ID. Unknown IDs stop; they never fall back to AK-27.\n\n" + options,
                                            initialvalue=HS.DEFAULT_VERIFIED_CARRIER, parent=self.root)
        if carrier_id is None:
            return
        experimental = carrier_id.strip().lower() not in ("ak27", "ak27_baseline", "sat_ar_kite_mp")
        parent = filedialog.askdirectory(parent=self.root, title="Choose a parent for a new hybrid package")
        if not parent:
            return
        slug = os.path.splitext(os.path.basename(source))[0].lower().replace(" ", "_")[:48]
        package_dir = os.path.join(parent, "Blackwing_WorldCamo_" + slug)

        def go():
            report = HS.prepare_package(source, package_dir, camo_name=camo, carrier_count=24, glow_pct=5,
                                        carrier_id=carrier_id, allow_experimental=experimental)
            self.log("Verified method package prepared: %s" % package_dir)
            self.log("Source match: %s; exact texture mapping: %s" % (
                report["source"].get("live_fixture_label") or "not in live-tested Mustafar list",
                report["source"]["live_fixture_match"]))
            self.log("Carrier: %s (%s); 24 carriers max. Dimensions/coverage estimates are labeled in the package report." %
                     (report["carrier"]["display_name"],
                      "live verified" if report["carrier"]["live_world_camo_verified"] else "experimental"))
            self.log("No ordinary map material was rebound. No original BO3 geometry was included or loaded.")
            self.log("BO7 was not launched and no installed files were changed. Package: %s" % package_dir)
        self.run_bg(go, "Preparing verified world-camo package")

    def _camo_kronos_root(self):
        return os.environ.get("BLACKWING_KRONOS_ROOT", r"C:\BO7 Kronos\cod25\kronos")

    def do_camo_install(self):
        package_dir = filedialog.askdirectory(title="Choose a prepared Blackwing Camo Pack")
        if not package_dir:
            return
        root = self._camo_kronos_root()
        try:
            plan = TC.plan_camo_install(package_dir, root)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(TITLE, str(exc))
            return
        if not plan["install_possible"]:
            messagebox.showerror(TITLE, "The existing Kronos Assets\\Camos folder was not found. No folder will be created and no files were changed.\n\n" + plan["destination"])
            return
        details = "Target: %s\nNew files: %d\nSame-name conflicts to back up: %d\nAlready identical: %d\n\nBO7 must be closed. A timestamped backup and restore receipt will be written before replacement. This only stages Camos files; it does not verify a weapon slot or change world materials. Continue?" % (
            plan["destination"], sum(1 for r in plan["files"] if r["status"] == "new_file"),
            len(plan["conflicts"]), sum(1 for r in plan["files"] if r["status"] == "already_identical"))
        if not messagebox.askyesno(TITLE, details):
            return

        def go():
            receipt = TC.install_camo_package(package_dir, root)
            self.log("Camo files installed with backup: %s" % receipt["receipt_path"])
            self.log("Installation is not in-game verification. Confirm weapon/camo behavior in an approved BO7 test.")
        self.run_bg(go, "Installing camo pack")

    def do_camo_restore(self):
        receipt_path = filedialog.askopenfilename(title="Choose a camo install restore receipt",
                                                  filetypes=(("Blackwing camo receipt", TC.CAMO_INSTALL_RECEIPT),
                                                             ("JSON", "*.json"), ("All files", "*.*")))
        if not receipt_path:
            return
        if not messagebox.askyesno(TITLE, "Restore original files from the saved receipt? Files changed since installation will be left untouched. BO7 must be closed."):
            return

        def go():
            report = TC.restore_camo_install(receipt_path)
            self.log("Camo restore complete=%s; restored=%d; left untouched due to conflicts=%d" % (
                report["complete"], len(report["restored"]), len(report["conflicts_left_untouched"])))
            self.log("Restore report: %s" % report["report_path"])
        self.run_bg(go, "Restoring camo files")


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
