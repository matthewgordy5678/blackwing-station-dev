"""Blackwing Native Asset Bridge: inspect supported Kronos interfaces, read-only."""
from __future__ import annotations
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - tried again at the end of this file
        pass

import json
import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bw_paths
import bw_port_ui as P
from bw_port_ui import Head, plain
import bw_ui as U
from native_asset_bridge import (scan_kronos, prepare_single_asset, inspect_fastfile_structure,
                                 validate_native_asset_sample, audit_linker_bundle)
from studio_health import check_game_compatibility


LIGHTS = (("lua_and_gsc_mod_scripts", "Scripts (GSC, Lua)"), ("png_image_assets", "Menu pictures"), ("stock_mod_zones", "Zone files"),
          ("custom_static_models", "New 3D models"), ("world_materials", "World materials"), ("world_geometry", "Whole maps"),
          ("collision", "Collision"), ("navigation", "Zombie paths"), ("animations", "Animations"))
TEXTURES = [("Textures", "*.png *.tga *.dds *.iwi")]


class App:
    def __init__(self, root):
        self.root = root
        root.app = self
        root.title("Blackwing Native Asset Bridge")
        root.geometry("1100x%d" % min(780, root.winfo_screenheight() - 90))
        root.minsize(860, 660)
        root._bw_framed = True                      # it draws its own page head
        self.kronos = tk.StringVar(value=str(Path(bw_paths.kronos()) if hasattr(bw_paths, "kronos") else ""))
        self.report = None
        self.model, self.mesh, self.source, self.folder = (tk.StringVar() for _ in range(4))      # the sample form keeps what was typed
        self.textures = []
        head = root._bw_bar = Head(root, "Asset Bridge", "Shows what Kronos can load from a mod and checks files for it. It only looks: "
                                   "no install, no game start, no DLL changes.")
        head.pack(fill="x")
        U.watch_bo7(root, head)
        self.page = b = tk.Frame(root, bg=U.BG)
        b.pack(fill="both", expand=True, padx=26, pady=(10, 16))
        side = tk.Frame(b, bg=U.BG, width=282)
        side.pack(side="right", fill="y", padx=(16, 0))
        side.pack_propagate(False)
        left = tk.Frame(b, bg=U.BG)
        left.pack(side="left", fill="both", expand=True)

        slot = P.Slot(left, "Kronos folder", self.kronos, "The folder cod25\\kronos of your game", ("folder",), need=True)
        slot.browse = lambda _what: self.pick_kronos()
        slot.pack(fill="x", pady=(0, 8))
        self.hero = U.Hero(left, "Scan Kronos", "what can a mod bring into the game?", self.scan)
        self.hero.pack(fill="x", pady=(0, 8))
        self.verdict = P.Verdict(left)
        self.verdict.pack(fill="x", pady=(0, 6))
        can = U.Panel(left, "What a mod can bring in", pad=16)
        can.pack(fill="x", pady=(0, 8))
        self.lights, L = {}, U.look_of(root)
        for i, (key, words) in enumerate(LIGHTS):
            self.lights[key] = lb = tk.Label(can.inside, text="  " + words, image=L.ball(11, U.FAINT), compound="left", bg=U.CARD, fg=U.DIM,
                                             font=L.font(10), anchor="w")
            lb.grid(row=i // 3, column=i % 3, sticky="ew", pady=2)
        for c in range(3):
            can.inside.columnconfigure(c, weight=1, uniform="l")
        self.out = self.log = b.out = P.Out(left, "Report", "Press Scan Kronos, or check one file with the buttons on the right.\n\n"
                                            "Green = there is a documented way in. Red = nobody has documented one, so new world models, maps and "
                                            "animations stay blocked here until that is proven in the game.", height=5)
        self.out.pack(fill="both", expand=True)

        def group(title, *rows):
            p = U.Panel(side, title, pad=14)
            p.pack(fill="x", pady=(0, 10))
            for text, cmd in rows:
                last = U.Button(p.inside, text=text, kind="neutral", command=cmd)
                last.pack(fill="x", pady=2)
            return last
        self.save_b = group("Kronos", ("Check game version", self.check_compatibility), ("Save the scan ...", self.save_report))
        self.compat_button = next(w for w in self.save_b.master.winfo_children() if w is not self.save_b)
        self.save_b.configure(state="disabled")
        group("Check a file", ("Fastfile (.ff) ...", self.inspect_fastfile), ("Linker package ...", self.audit_linker_package),
              ("Finished sample ...", self.validate_sample))
        group("Make a sample", ("Model + textures ...", self.sample))
        group("Go on with", ("Offline Converter", lambda: self.open_tool("bo3_to_bo7_offline_converter.pyw")),
              ("Model Loader Check", lambda: self.open_tool("bo7_model_loader_bridge.pyw")))
        self.kronos.trace_add("write", lambda *_a: self._forget())

    # ------------------------------------------------------------ helpers
    def job(self, what, work, done):
        """work() beside the window, then done(result) in it; a refusal of the backend is shown as it is"""
        def end(res, exc):
            self.hero.set(on=True)
            if exc is not None:
                self.verdict.show("bad", what + ": refused", plain(exc))
                self.out.say(f"ERROR {what}: {exc}")
            else:
                done(res)
        if not P.run(self.page, lambda _say: work(), end):
            self.verdict.show("run", "Something is still running", "Wait until it is done.")
            return
        self.hero.set(on=False)
        self.verdict.show("run", what + " ...", "Reads only.")

    def show(self, title, lines, report):
        """the report: a heading, the lines that matter, then every detail; the view stands at the heading"""
        at = "1.0" if self.out.clean else self.out.text.index("end-1c")
        self.out.say(title, "head")
        for text, kind in lines:
            self.out.say("  " + text, kind)
        self.out.say(json.dumps(report, indent=2) + "\n", "dim")
        self.root.update_idletasks()
        self.out.text.yview(at)

    # ------------------------------------------------------------- Kronos
    def check_compatibility(self):
        kronos_root = self.kronos.get().strip() or None

        def end(report, exc):
            self.compat_button.configure(state="normal", text="Check game version")
            if exc is not None:
                self.verdict.show("bad", "The version check failed", f"{type(exc).__name__}: {exc}")
                self.out.say(f"ERROR version check: {type(exc).__name__}: {exc}")
                return
            status = str(report.get("status"))
            words = {"baseline_initialized": "First check of this version: noted", "unchanged": "Same versions as last time",
                     "changed_review_required": "Something changed: your mods need a look"}.get(status, status)
            self.verdict.show("warn" if "review" in status else "good", words, "Loading new models stays blocked until it is proven in the game.")
            self.show("GAME AND KRONOS VERSION", [("Profile %s" % report.get("version_profile_id"), "info"), ("Status: " + status, "info")], report)
        if P.run(self.compat_button, lambda _say: check_game_compatibility(HERE.parent, run_tests_on_change=True, kronos_root=kronos_root), end):
            self.compat_button.configure(state="disabled", text="Checking ...")
            self.verdict.show("run", "Checking versions, interfaces and your mods", "After a game update this also runs our own tests and takes longer.")

    def pick_kronos(self):
        p = filedialog.askdirectory(parent=self.root, title="Select cod25\\kronos")
        if p:
            self.kronos.set(p)

    def scan(self):
        folder = self.kronos.get().strip()
        if not folder:
            self.verdict.show("bad", "No Kronos folder", "Choose the folder cod25\\kronos of your game first.")
            return
        if getattr(self.page, "_bw_job", False):
            return self.verdict.show("run", "Something is still running", "Wait until it is done.")
        self._forget()
        self.job("Scan Kronos", lambda: scan_kronos(folder), self._scanned)

    def _forget(self):
        """another folder or a new scan: the lights and "Save the scan" must not show the old result"""
        self.report = None
        self.save_b.configure(state="disabled")
        for lb in self.lights.values():
            lb.configure(image=U.look_of(self.root).ball(11, U.FAINT), fg=U.DIM)

    def _scanned(self, report):
        self.report = report
        self.save_b.configure(state="normal")
        rows, L = {**report["supported_interfaces"], **report["features"]}, U.look_of(self.root)
        for key, lb in self.lights.items():
            yes = bool(rows.get(key, {}).get("supported"))
            lb.configure(image=L.ball(11, U.GOOD if yes else U.BAD), fg=U.FG if yes else U.DIM)
        self.verdict.show("good", "Kronos %s: only scripts and menu pictures" % report["installation_version"].replace("unknown", "(version unknown)"),
                          "The red ones have no documented way in, so a mod cannot bring them.")
        words = dict(LIGHTS)
        self.show("KRONOS SCAN", [(f"Installed mods: {report['installed_mod_count']}", "info")] +
                  [(f"{words.get(k, k)}: {v.get('reason') or v.get('scope')}", "good" if v["supported"] else "warn") for k, v in rows.items()], report)

    def save_report(self):
        out = filedialog.asksaveasfilename(parent=self.root, title="Save capability report", defaultextension=".json",
                                           initialfile="blackwing_native_asset_capabilities.json", filetypes=[("JSON", "*.json")])
        if not out:
            return
        try:
            Path(out).write_text(json.dumps(self.report, indent=2) + "\n", encoding="utf-8")
            self.verdict.show("good", "Saved: " + Path(out).name, out)
        except OSError as exc:
            self.verdict.show("bad", "Not saved", str(exc))

    # ------------------------------------------------------------- a sample
    def sample(self):
        note = ""
        while U.dialog(self.root, "Make a sample", "Writes down one model and its textures with every checksum. A .glb also gets a copy of its mesh and "
                       "textures. It is not a BO7 file: nothing is installed or loaded.",
                       (("ok", "Make it", "primary"), ("cancel", "Cancel", "neutral")), cancel="cancel", width=620,
                       build=lambda f: self._sample_form(f, note)) == "ok":
            note = self._sample_missing()
            if not note:
                self._make_sample()
                return

    def _sample_form(self, f, note):
        top, L = f.winfo_toplevel(), U.look_of(f)
        f.after(1, lambda: (top.unbind("<Return>"), top.unbind("<Escape>")))      # these keys end a line here, not the dialog

        def slot(label, var, hint, **kw):
            s = P.Slot(f, label, var, hint, bg=U.CARD, **kw)
            s.configure(width=640)
            s.pack(fill="x", pady=(8, 0))
        slot("Model", self.model, "xmodel_export, obj, glb, gltf or semodel", need=True,
             types=[("Model source", "*.xmodel_export *.obj *.glb *.gltf *.semodel")])
        row = tk.Frame(f, bg=U.CARD)
        row.pack(fill="x", pady=(10, 0))
        words = tk.StringVar()

        def told():
            n = len(self.textures)
            words.set("Textures: none yet" if not n else "Textures: " + Path(self.textures[0]).name + (f" and {n - 1} more" if n > 1 else ""))

        def pick():
            got = filedialog.askopenfilenames(parent=f, title="Original textures", filetypes=TEXTURES)
            if got:
                self.textures = [*self.textures, *(p for p in got if p not in self.textures)]
                told()
        told()
        tk.Label(row, textvariable=words, bg=U.CARD, fg=U.FG, font=L.font(10), anchor="w").pack(side="left", fill="x", expand=True)
        U.Button(row, text="Clear", kind="ghost", command=lambda: (self.textures.clear(), told())).pack(side="right")
        U.Button(row, text="Add textures ...", kind="neutral", command=pick).pack(side="right", padx=6)
        row = tk.Frame(f, bg=U.CARD)
        row.pack(fill="x", pady=(10, 2))
        tk.Label(row, text="Only for .glb: exact mesh name", bg=U.CARD, fg=U.FG, font=L.font(10)).pack(side="left")
        ttk.Entry(row, textvariable=self.mesh).pack(side="left", fill="x", expand=True, padx=(12, 0))
        tk.Label(f, text="For example world/t7_wood_burned. A .glb finds its own textures; every other model needs at least one from you.",
                 bg=U.CARD, fg=U.DIM, font=L.font(9), anchor="w").pack(fill="x")
        slot("Source list of the .glb", self.source, "Optional: the .json that came with the export", types=[("JSON manifest", "*.json")])
        slot("Output folder", self.folder, "A new or empty folder", pick=("folder",), need=True, save="")      # save: it may be new
        if note:                                    # what is missing now, not what was missing at the last press
            miss = tk.Label(f, text=note, bg=U.CARD, fg=U.BAD, font=L.font(10, semi=True), anchor="w")
            miss.pack(fill="x", pady=(8, 0))

            def look():
                miss.configure(text=self._sample_missing())
                miss.after(200, look)
            look()

    def _sample_missing(self):
        model = self.model.get().strip()
        if not model:
            return "Choose a model first."
        if Path(model).suffix.lower() == ".glb":
            if not self.mesh.get().strip():
                return "A .glb needs the exact name of the mesh."
        elif not self.textures:
            return "Add at least one original texture."
        return "" if self.folder.get().strip() else "Choose the output folder."

    def _make_sample(self):
        model, folder, textures, options = self.model.get().strip(), self.folder.get().strip(), list(self.textures), {}
        if Path(model).suffix.lower() == ".glb":
            node_name = self.mesh.get().strip()
            options = {"mesh_name": node_name, "asset_id": "bw_" + node_name.replace("/", "_").replace(" ", "_")}
            if self.source.get().strip():
                options["source_manifest_path"] = self.source.get().strip()

        def done(report):
            if options:
                n = report.get("mesh_segmentation", {}).get("chunk_count", 1)
                head = f"Sample made: {report['mesh_payload']['triangle_count']} triangles in {n} piece{'s'[:n != 1]}"
                lines = [("With its UVs, position, material and textures, plus an OBJ to look at", "good"), (str(report["output_dir"]), "info")]
            else:
                head = f"Sample made: 1 model, {len(textures)} texture{'s'[:len(textures) != 1]}"
                lines = [("Checksums written down, the originals were not copied", "good"), (report["status"], "info")]
            self.verdict.show("good", head, "Not a BO7 zone. Nothing was installed, registered or loaded.")
            self.show("SAMPLE", lines, report)
        self.job("Make a sample", lambda: prepare_single_asset(model, textures, folder, **options), done)

    # ------------------------------------------------------------- files
    def inspect_fastfile(self):
        filename = filedialog.askopenfilename(parent=self.root, title="Select a fastfile for read-only inspection",
                                              filetypes=[("Fastfiles", "*.ff"), ("All files", "*.*")])
        if not filename:
            return

        def done(report):
            if report.get("valid"):
                self.verdict.show("good", "The fastfile is built correctly", "Signature, contents and loading in the game were not checked.")
            else:
                self.verdict.show("bad", "The fastfile has errors", "They are in the report. No game or loader was used.")
            self.show("FASTFILE " + Path(filename).name, [(str(e), "bad") for e in report.get("errors", [])] or [("Structure passed", "good")], report)
        self.job("Fastfile check", lambda: inspect_fastfile_structure(filename), done)

    def audit_linker_package(self):
        filename = filedialog.askopenfilename(parent=self.root, title="Select the supplied bo7-linker.exe",
                                              filetypes=[("BO7 Linker", "bo7-linker.exe"), ("Executables", "*.exe")])
        if not filename:
            return

        def done(report):
            refs = report.get("profile_references", [])
            good = sum(1 for row in refs if row.get("valid"))
            if report["package_integrity_valid"]:
                self.verdict.show("good", "The linker package is complete", f"{good} of {len(refs)} profile checksums match. "
                                  "It was not started; its signature and loading in the game were not checked.")
            else:
                self.verdict.show("bad", "The linker package is damaged or incomplete", "The report says what is wrong. The linker was not started.")
            self.show("LINKER PACKAGE", [(str(e), "bad") for e in report.get("errors", [])] or [(f"{good}/{len(refs)} profile checksums match", "good")], report)
        self.job("Linker package check", lambda: audit_linker_bundle(filename), done)

    def validate_sample(self):
        folder = filedialog.askdirectory(parent=self.root, title="Select an existing Blackwing offline asset sample")
        if not folder:
            return

        def done(report):
            if report["valid"]:
                self.verdict.show("good", "The sample is complete", "All files match. Loading in BO7 is still not proven.")
            else:
                self.verdict.show("bad", "The sample is damaged", "Files are missing or changed; the report names them.")
            self.show("SAMPLE " + Path(folder).name, [(str(e), "bad") for e in report.get("errors", [])] or [("All files match", "good")], report)
        self.job("Sample check", lambda: validate_native_asset_sample(folder), done)

    def open_tool(self, filename):
        path = HERE / filename
        if not path.is_file():
            self.verdict.show("bad", "That tool is not here", str(path))
            return
        py = next((c[0] for c in bw_paths.python312_candidates(isolated=True)), sys.executable)
        try:
            subprocess.Popen([py, str(path)], cwd=str(HERE.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.verdict.show("run", "Opening " + path.stem.replace("_", " "), "It comes up in its own window.")
        except OSError as exc:
            self.verdict.show("bad", "Could not open it", str(exc))


if __name__ == "__main__":
    os.environ.pop("BW_UI", None)           # --classic: this window is only there in the new look
    U.install()
    root = tk.Tk()
    App(root)
    root.mainloop()
