"""Blackwing Native Asset Bridge: inspect supported Kronos interfaces, read-only."""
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
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bw_paths
from native_asset_bridge import (scan_kronos, prepare_single_asset, inspect_fastfile_structure,
                                 validate_native_asset_sample, audit_linker_bundle)
from studio_health import check_game_compatibility


class App:
    def __init__(self, root):
        self.root = root
        root.title("Blackwing Native Asset Bridge")
        root.geometry("920x700")
        root.minsize(760, 560)
        self.kronos = tk.StringVar(value=str(Path(bw_paths.kronos()) if hasattr(bw_paths, "kronos") else ""))
        self.report = None
        self.compat_queue = queue.Queue()
        self.compat_thread = None
        ttk.Label(root, text="Blackwing Native Asset Bridge", font=("Segoe UI", 17, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        ttk.Label(root, text="Read-only Kronos capability discovery and future adapter staging. No DLL changes, game launch, or mod installation.", wraplength=870).pack(anchor="w", padx=16, pady=(0, 10))
        row = ttk.Frame(root); row.pack(fill="x", padx=16, pady=5)
        ttk.Label(row, text="Kronos folder", width=20).pack(side="left")
        ttk.Entry(row, textvariable=self.kronos).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self.pick_kronos).pack(side="left", padx=5)
        actions = ttk.Frame(root); actions.pack(fill="x", padx=16, pady=8)
        ttk.Button(actions, text="Scan supported interfaces", command=self.scan).pack(side="left")
        self.compat_button = ttk.Button(actions, text="Check BO7/Kronos version + APIs", command=self.check_compatibility)
        self.compat_button.pack(side="left", padx=6)
        ttk.Button(actions, text="Prepare model + texture sample", command=self.sample).pack(side="left", padx=6)
        ttk.Button(actions, text="Open BO3→BO7 Converter", command=lambda: self.open_tool("bo3_to_bo7_offline_converter.pyw")).pack(side="left")
        ttk.Button(actions, text="Open Model Loader Preflight", command=lambda: self.open_tool("bo7_model_loader_bridge.pyw")).pack(side="left", padx=6)
        inspect_row = ttk.Frame(root); inspect_row.pack(fill="x", padx=16, pady=(0, 6))
        ttk.Button(inspect_row, text="Inspect BO7 fastfile structure…", command=self.inspect_fastfile).pack(side="left")
        ttk.Button(inspect_row, text="Validate prepared sample…", command=self.validate_sample).pack(side="left", padx=6)
        ttk.Label(inspect_row, text="Read-only framing check; no signature validation, asset registration or game launch.",
                  wraplength=650).pack(side="left", padx=8)
        linker_row = ttk.Frame(root); linker_row.pack(fill="x", padx=16, pady=(0, 6))
        ttk.Button(linker_row, text="Audit BO7 Linker package…", command=self.audit_linker_package).pack(side="left")
        ttk.Label(linker_row, text="Checks compiler-profile dependencies and hashes only; it never executes the linker.",
                  wraplength=700).pack(side="left", padx=8)
        self.status = tk.StringVar(value="No capability scan run yet")
        ttk.Label(root, textvariable=self.status, foreground="#1c5b39", wraplength=870).pack(anchor="w", padx=16, pady=5)
        self.compat_status = tk.StringVar(value="Compatibility profile not checked")
        ttk.Label(root, textvariable=self.compat_status, wraplength=870).pack(anchor="w", padx=16, pady=(0, 5))
        self.log = tk.Text(root, wrap="word", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        root.after(150, self._poll_compatibility)

    def check_compatibility(self):
        if self.compat_thread and self.compat_thread.is_alive():
            return
        self.compat_button.configure(state="disabled")
        self.compat_status.set("Checking versions, local API evidence and registered mods; no install or game launch...")
        kronos_root = self.kronos.get().strip() or None

        def worker():
            try:
                result = check_game_compatibility(HERE.parent, run_tests_on_change=True,
                                                  kronos_root=kronos_root)
                self.compat_queue.put({"report": result})
            except Exception as exc:  # noqa: BLE001
                self.compat_queue.put({"error": f"{type(exc).__name__}: {exc}"})

        self.compat_thread = threading.Thread(target=worker, name="BlackwingCompatibilityCheck", daemon=True)
        self.compat_thread.start()

    def _poll_compatibility(self):
        try:
            while True:
                result = self.compat_queue.get_nowait()
                self.compat_button.configure(state="normal")
                if result.get("error"):
                    self.compat_status.set("Compatibility check failed; details are shown below.")
                    self.log.insert("end", "\nCOMPATIBILITY CHECK ERROR\n" + result["error"] + "\n")
                else:
                    report = result["report"]
                    self.compat_status.set(
                        f"Profile {report.get('version_profile_id')} — {report.get('status')}; "
                        "native loading remains blocked until runtime evidence is verified.")
                    self.log.insert("end", "\nVERSION/API COMPATIBILITY REPORT\n" + json.dumps(report, indent=2) + "\n")
                    self.log.see("end")
        except queue.Empty:
            pass
        self.root.after(150, self._poll_compatibility)

    def pick_kronos(self):
        p = filedialog.askdirectory(parent=self.root, title="Select cod25\\kronos")
        if p:
            self.kronos.set(p)

    def scan(self):
        try:
            self.report = scan_kronos(self.kronos.get())
            self.log.delete("1.0", "end")
            self.log.insert("1.0", json.dumps(self.report, indent=2))
            unsupported = [k for k, v in self.report["features"].items() if not v["supported"]]
            self.status.set(f"Kronos {self.report['installation_version']}: scripts and UI image paths observed; {len(unsupported)} native world-asset capabilities have no documented interface.")
            out = filedialog.asksaveasfilename(parent=self.root, title="Save capability report", defaultextension=".json", initialfile="blackwing_native_asset_capabilities.json", filetypes=[("JSON", "*.json")])
            if out:
                Path(out).write_text(json.dumps(self.report, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("Capability scan", str(exc), parent=self.root)

    def sample(self):
        model = filedialog.askopenfilename(parent=self.root, title="Select an original editable model source", filetypes=[("Model source", "*.xmodel_export *.obj *.glb *.gltf *.semodel")])
        if not model:
            return
        options = {}
        if Path(model).suffix.lower() == ".glb":
            node_name = simpledialog.askstring("Original source mesh", "Enter the exact node name from the GLB export (for example: world/t7_wood_burned).", parent=self.root)
            if not node_name:
                return
            options["mesh_name"] = node_name
            options["asset_id"] = "bw_" + node_name.replace("/", "_").replace(" ", "_")
            source_manifest = filedialog.askopenfilename(parent=self.root, title="Optional source export manifest (for provenance)", filetypes=[("JSON manifest", "*.json")])
            if source_manifest:
                options["source_manifest_path"] = source_manifest
            textures = filedialog.askopenfilenames(parent=self.root, title="Optional additional original textures (GLB/sidecar references are resolved automatically)", filetypes=[("Textures", "*.png *.tga *.dds *.iwi")])
        else:
            textures = filedialog.askopenfilenames(parent=self.root, title="Select original texture files", filetypes=[("Textures", "*.png *.tga *.dds *.iwi")])
            if not textures:
                return
        folder = filedialog.askdirectory(parent=self.root, title="Choose a new offline sample output folder")
        if not folder:
            return
        try:
            report = prepare_single_asset(model, textures, folder, **options)
            if options.get("mesh_name"):
                segments = report.get("mesh_segmentation", {}).get("chunk_count", 1)
                messagebox.showinfo("Offline source mesh prepared", f"Prepared {report['mesh_payload']['triangle_count']} triangles with source UVs, node transform, original material and resolved texture references. Offline segment count: {segments}. A preview OBJ/MTL sample was written to:\n\n{report['output_dir']}\n\nThis is not a BO7 zone and was not registered or loaded.", parent=self.root)
            else:
                messagebox.showinfo("Offline sample prepared", f"Recorded original model and {len(textures)} texture hashes. No files were installed or loaded.\n\n{report['status']}", parent=self.root)
        except Exception as exc:
            messagebox.showerror("Sample preparation", str(exc), parent=self.root)

    def inspect_fastfile(self):
        filename = filedialog.askopenfilename(parent=self.root, title="Select a fastfile for read-only inspection",
                                              filetypes=[("Fastfiles", "*.ff"), ("All files", "*.*")])
        if not filename:
            return
        try:
            report = inspect_fastfile_structure(filename)
            self.log.insert("end", "\nREAD-ONLY FASTFILE STRUCTURE REPORT\n" + json.dumps(report, indent=2) + "\n")
            self.log.see("end")
            if report.get("valid"):
                self.status.set("Container structure passed. Signature, internal asset dependencies and runtime loading were not verified.")
            else:
                self.status.set("Fastfile structure has errors; see the report below. No game or loader was used.")
        except Exception as exc:
            messagebox.showerror("Fastfile inspection", str(exc), parent=self.root)

    def audit_linker_package(self):
        filename = filedialog.askopenfilename(parent=self.root, title="Select the supplied bo7-linker.exe",
                                              filetypes=[("BO7 Linker", "bo7-linker.exe"), ("Executables", "*.exe")])
        if not filename:
            return
        try:
            report = audit_linker_bundle(filename)
            self.log.insert("end", "\nREAD-ONLY LINKER/PROFILE PACKAGE AUDIT\n" + json.dumps(report, indent=2) + "\n")
            self.log.see("end")
            valid_refs = sum(1 for row in report.get("profile_references", []) if row.get("valid"))
            total_refs = len(report.get("profile_references", []))
            self.status.set((f"Linker package files/profile: {'integrity pass' if report['package_integrity_valid'] else 'failed'}; "
                             f"{valid_refs}/{total_refs} profile hashes match. Authenticode and live registration were not checked.")
                            if report["package_integrity_valid"] else "Linker package integrity failed; see the report. No binary was run.")
        except Exception as exc:
            messagebox.showerror("Linker package audit", str(exc), parent=self.root)

    def validate_sample(self):
        folder = filedialog.askdirectory(parent=self.root, title="Select an existing Blackwing offline asset sample")
        if not folder:
            return
        try:
            report = validate_native_asset_sample(folder)
            self.log.insert("end", "\nOFFLINE ASSET SAMPLE DEPENDENCY REPORT\n" + json.dumps(report, indent=2) + "\n")
            self.log.see("end")
            self.status.set("Offline package integrity passed; native registration and runtime loading remain unverified."
                            if report["valid"] else "Offline package has missing or changed dependencies; see the report below.")
        except Exception as exc:
            messagebox.showerror("Asset sample validation", str(exc), parent=self.root)

    def open_tool(self, filename):
        path = HERE / filename
        if not path.is_file():
            messagebox.showerror("Tool unavailable", str(path), parent=self.root)
            return
        py = next((c[0] for c in bw_paths.python312_candidates(isolated=True)), sys.executable)
        subprocess.Popen([py, str(path)], cwd=str(HERE.parent))


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
