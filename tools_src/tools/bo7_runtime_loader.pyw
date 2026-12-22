"""Blackwing Runtime Loader GUI (Component 3 of the BO7 Native Pipeline)."""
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
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.runtime_backend import validate_and_probe_runtime  # noqa: E402
from bo7_native.runtime_sdk import AuthorizedBO7HostAdapter  # noqa: E402
from studio_health import check_game_compatibility  # noqa: E402
from blocker_doctor import default_package_dir  # noqa: E402


class RuntimeLoaderApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Blackwing Runtime Loader (BO7 Native Backend Probe)")
        self.geometry("840x560")
        self.configure(bg="#111622")
        self._compat_queue = queue.Queue()
        self._compat_thread = None
        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#111622")
        style.configure("TLabel", background="#111622", foreground="#e6edf7", font=("Segoe UI", 10))
        style.configure("Header.TLabel", background="#111622", foreground="#6dd3ff", font=("Segoe UI", 13, "bold"))

        ttk.Label(self, text="BLACKWING RUNTIME LOADER (VALIDATION + INTERFACE PROBE)", style="Header.TLabel").pack(anchor="w", padx=12, pady=10)
        ttk.Label(
            self,
            text=(
                "Nebula model/weapon rendering is reported for offline BO7 only. "
                "That DLL route is disabled here because the report says it does not preserve "
                "publisher-signature checks. Online compatibility is not verified."
            ),
            wraplength=810,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 8))
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="x")

        # legacy world_pkg if it exists, else the newest compiled package (asset-package.json) in staging
        self.pkg_v = tk.StringVar(value=str(default_package_dir()))
        self.kronos_v = tk.StringVar(value=r"C:\BO7 Kronos\cod25\kronos")

        for r, (lbl, var) in enumerate((("Compiled Package Folder:", self.pkg_v), ("Kronos Folder (Read-Only Probe):", self.kronos_v))):
            ttk.Label(frm, text=lbl).grid(row=r, column=0, sticky="w", pady=4)
            ttk.Entry(frm, textvariable=var, width=54).grid(row=r, column=1, padx=6, pady=4, sticky="ew")
            ttk.Button(frm, text="Browse...", command=lambda v=var: self._pick(v)).grid(row=r, column=2, padx=4)
        frm.columnconfigure(1, weight=1)

        ttk.Button(self, text="Validate Package & Probe Supported BO7 Runtime Interfaces", command=self._run).pack(pady=8)
        model_frm = ttk.Frame(self, padding=(10, 2))
        model_frm.pack(fill="x")
        ttk.Label(model_frm, text="REQ-EXT-02-MIN source OBJ:").grid(row=0, column=0, sticky="w", pady=3)
        self.model_v = tk.StringVar()
        ttk.Entry(model_frm, textvariable=self.model_v, width=52).grid(row=0, column=1, padx=6, sticky="ew")
        ttk.Button(model_frm, text="Browse…", command=self._pick_model).grid(row=0, column=2, padx=3)
        self.model_name_v = tk.StringVar(value="bw_test_model")
        self.model_material_v = tk.StringVar(value="m/military_crate_slim_stackable")
        ttk.Label(model_frm, text="Namespaced model:").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(model_frm, textvariable=self.model_name_v, width=26).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(model_frm, text="Base material:").grid(row=1, column=2, sticky="e", padx=3)
        ttk.Entry(model_frm, textvariable=self.model_material_v, width=30).grid(row=1, column=3, sticky="ew", padx=3)
        ttk.Button(model_frm, text="Prepare XModel buffers (no BO7 registration)",
                   command=self._prepare_xmodel).grid(row=2, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(model_frm, text="Offline preparation only. Requires a future authorized static-XModel host function.",
                  wraplength=800).grid(row=2, column=2, columnspan=2, sticky="w", padx=4)
        model_frm.columnconfigure(1, weight=1)
        model_frm.columnconfigure(3, weight=1)
        self.compat_status = tk.StringVar(value="Version/API profile: not checked in this session")
        ttk.Button(self, text="Explicitly Check BO7/Kronos Version & API Changes", command=self._check_compatibility).pack(pady=4)
        ttk.Label(self, textvariable=self.compat_status).pack(anchor="w", padx=12, pady=2)
        self.log = tk.Text(self, height=14, bg="#0a0e16", fg="#cde7ff", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.after(100, self._poll_compatibility)

    def _pick(self, var: tk.StringVar) -> None:
        p = filedialog.askdirectory()
        if p:
            var.set(p)

    def _pick_model(self) -> None:
        p = filedialog.askopenfilename(parent=self, title="Choose source model OBJ",
                                       filetypes=(("Wavefront OBJ", "*.obj"), ("All files", "*.*")))
        if p:
            self.model_v.set(p)

    def _prepare_xmodel(self) -> None:
        try:
            path = self.model_v.get().strip()
            if not path:
                raise ValueError("Choose an OBJ file first.")
            payload, result = AuthorizedBO7HostAdapter().prepare_static_xmodel_min(
                self.model_name_v.get().strip(), path, self.model_material_v.get().strip())
            report = {"registration": result, "payload": payload.receipt(),
                      "native_bo7_registered": False, "runtime_verified": False}
            self.log.insert("end", "\nREQ-EXT-02-MIN MODEL PREPARATION\n" + json.dumps(report, indent=2) + "\n")
            self.log.see("end")
            messagebox.showinfo("Prepared only", "OBJ buffers were prepared, but no BO7 asset was registered. The authorized host function remains missing.", parent=self)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("XModel Preparation Error", str(exc), parent=self)

    def _run(self) -> None:
        try:
            r = validate_and_probe_runtime(self.pkg_v.get().strip(), kronos_root=self.kronos_v.get().strip() or None)
            self.log.delete("1.0", "end")
            self.log.insert("end", json.dumps(r, indent=2))
            messagebox.showinfo("Runtime Probe Complete", f"Offline validation: {r['offline_validation']['status']}\nLive BO7 registration: {r['native_registration_status']}")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Runtime Probe Error", str(e))

    def _check_compatibility(self) -> None:
        if self._compat_thread and self._compat_thread.is_alive():
            return
        self.compat_status.set("Checking installed versions and documented API catalogs; no game launch or install...")
        kronos_root = self.kronos_v.get().strip() or None

        def worker():
            try:
                report = check_game_compatibility(Path(__file__).resolve().parents[1], run_tests_on_change=True,
                                                   kronos_root=kronos_root)
                self._compat_queue.put({"report": report})
            except Exception as exc:  # noqa: BLE001
                self._compat_queue.put({"error": "%s: %s" % (type(exc).__name__, exc)})

        self._compat_thread = threading.Thread(target=worker, daemon=True)
        self._compat_thread.start()

    def _poll_compatibility(self) -> None:
        try:
            while True:
                result = self._compat_queue.get_nowait()
                if result.get("error"):
                    self.compat_status.set("Compatibility check failed; see details.")
                    self.log.insert("end", "\nVERSION COMPATIBILITY ERROR\n" + result["error"] + "\n")
                else:
                    report = result["report"]
                    self.compat_status.set("Compatibility check complete; native model/world registration remains unverified.")
                    self.log.insert("end", "\nVERSION/API COMPATIBILITY REPORT\n" + json.dumps(report, indent=2) + "\n")
                    self.log.see("end")
        except queue.Empty:
            pass
        self.after(150, self._poll_compatibility)


if __name__ == "__main__":
    RuntimeLoaderApp().mainloop()
