"""Blackwing Asset Compiler GUI (Component 1 of the BO7 Native Pipeline)."""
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
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.asset_compiler import compile_model_package  # noqa: E402


class AssetCompilerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Blackwing Asset Compiler (BO7 Native Pipeline)")
        self.geometry("860x610")
        self.configure(bg="#111622")
        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#111622")
        style.configure("TLabel", background="#111622", foreground="#e6edf7", font=("Segoe UI", 10))
        style.configure("Header.TLabel", background="#111622", foreground="#6dd3ff", font=("Segoe UI", 13, "bold"))

        ttk.Label(self, text="BLACKWING ASSET COMPILER (1 ORIGINAL TEXTURED MODEL)", style="Header.TLabel").pack(anchor="w", padx=12, pady=10)
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="x")

        self.name_v = tk.StringVar(value="bw_original_model")
        self.model_v = tk.StringVar()
        self.tex_v = tk.StringVar()
        self.gdt_v = tk.StringVar()
        self.out_v = tk.StringVar(value=r"D:\zm_bo7_staging\bo7_native\model_pkg")
        self.lod_profile_v = tk.StringVar(value="balanced")
        self.lod_budget_v = tk.StringVar()

        for r, (lbl, var, browse) in enumerate((
            ("Asset Name:", self.name_v, None),
            ("Model (.glb/.obj/.xmodel_export):", self.model_v, "model"),
            ("Texture (.png/.tga/.dds):", self.tex_v, "tex"),
            ("GDT Material (optional):", self.gdt_v, "gdt"),
            ("Output Folder:", self.out_v, "dir"),
        )):
            ttk.Label(frm, text=lbl).grid(row=r, column=0, sticky="w", pady=4)
            ttk.Entry(frm, textvariable=var, width=56).grid(row=r, column=1, padx=6, pady=4, sticky="ew")
            if browse:
                ttk.Button(frm, text="Browse...", command=lambda v=var, b=browse: self._pick(v, b)).grid(row=r, column=2, padx=4)
        lod_row = 5
        ttk.Label(frm, text="LOD estimate profile:").grid(row=lod_row, column=0, sticky="w", pady=4)
        ttk.Combobox(frm, textvariable=self.lod_profile_v, values=("original_fidelity", "balanced", "performance"),
                     state="readonly", width=23).grid(row=lod_row, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(frm, text="LOD0 triangle budget (optional):").grid(row=lod_row + 1, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=self.lod_budget_v, width=24).grid(row=lod_row + 1, column=1, sticky="w", padx=6, pady=4)
        ttk.Label(frm, text="Estimate only: this package step does not generate simplified LOD meshes or prove BO7 limits.",
                  wraplength=760).grid(row=lod_row + 2, column=0, columnspan=3, sticky="w", padx=2, pady=(2, 6))
        frm.columnconfigure(1, weight=1)

        ttk.Button(self, text="Compile Original Model Package (No Stock Substitution)", command=self._run).pack(pady=8)
        self.log = tk.Text(self, height=14, bg="#0a0e16", fg="#cde7ff", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _pick(self, var: tk.StringVar, kind: str) -> None:
        p = filedialog.askdirectory() if kind == "dir" else filedialog.askopenfilename()
        if p:
            var.set(p)

    def _run(self) -> None:
        try:
            texs = [self.tex_v.get()] if self.tex_v.get().strip() else []
            gdt = self.gdt_v.get().strip() or None
            budget_text = self.lod_budget_v.get().strip()
            if budget_text and (not budget_text.isdecimal() or int(budget_text) <= 0):
                raise ValueError("LOD0 triangle budget must be a positive whole number, or leave it blank.")
            budget = int(budget_text) if budget_text else None
            r = compile_model_package(
                self.name_v.get().strip(), self.model_v.get().strip(), self.out_v.get().strip(),
                textures=texs, gdt_path=gdt, lod_profile=self.lod_profile_v.get(),
                lod0_triangle_budget=budget,
            )
            self.log.delete("1.0", "end")
            self.log.insert("end", json.dumps(r, indent=2))
            budget_report = r.get("geometry_budget", {})
            status = budget_report.get("lod0_budget_status", "not_configured")
            estimate_note = f"\nLOD estimate: {budget_report.get('lod_profile', self.lod_profile_v.get())}; source triangles: {budget_report.get('source_geometry', {}).get('triangle_count', 'unknown')}; budget: {status}. No LOD geometry was generated."
            messagebox.showinfo("Compiled Offline", f"Asset package written to:\n{r['out_dir']}{estimate_note}\n\nRuntime ready: False (requires a verified BO7 Runtime Loader interface).")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Compile Error", str(e))


if __name__ == "__main__":
    AssetCompilerApp().mainloop()
