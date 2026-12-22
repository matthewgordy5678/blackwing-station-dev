"""Blackwing World Compiler GUI (Component 2 of the BO7 Native Pipeline)."""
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

from bo7_native.world_compiler import compile_world_room  # noqa: E402


class WorldCompilerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Blackwing World Compiler (BO7 Native Pipeline)")
        self.geometry("820x520")
        self.configure(bg="#111622")
        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#111622")
        style.configure("TLabel", background="#111622", foreground="#e6edf7", font=("Segoe UI", 10))
        style.configure("Header.TLabel", background="#111622", foreground="#6dd3ff", font=("Segoe UI", 13, "bold"))

        ttk.Label(self, text="BLACKWING WORLD COMPILER (ORIGINAL RADIANT ROOM / MAP)", style="Header.TLabel").pack(anchor="w", padx=12, pady=10)
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="x")

        self.name_v = tk.StringVar(value="mustafar_room_1")
        self.map_v = tk.StringVar(value=r"C:\BO7 Kronos\blackwing_bo7_prototype\data\spawn_bay_radiant.map")
        self.out_v = tk.StringVar(value=r"D:\zm_bo7_staging\bo7_native\world_pkg")

        for r, (lbl, var, browse) in enumerate((
            ("Room / Map Name:", self.name_v, None),
            ("Editable Radiant .map:", self.map_v, "file"),
            ("Output Folder:", self.out_v, "dir"),
        )):
            ttk.Label(frm, text=lbl).grid(row=r, column=0, sticky="w", pady=4)
            ttk.Entry(frm, textvariable=var, width=56).grid(row=r, column=1, padx=6, pady=4, sticky="ew")
            if browse:
                ttk.Button(frm, text="Browse...", command=lambda v=var, b=browse: self._pick(v, b)).grid(row=r, column=2, padx=4)
        frm.columnconfigure(1, weight=1)

        ttk.Button(self, text="Compile Original World Geometry & Lighting (Offline)", command=self._run).pack(pady=8)
        self.log = tk.Text(self, height=16, bg="#0a0e16", fg="#cde7ff", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _pick(self, var: tk.StringVar, kind: str) -> None:
        p = filedialog.askdirectory() if kind == "dir" else filedialog.askopenfilename(filetypes=[("Radiant Map", "*.map"), ("All", "*.*")])
        if p:
            var.set(p)

    def _run(self) -> None:
        try:
            r = compile_world_room(self.name_v.get().strip(), self.map_v.get().strip(), self.out_v.get().strip())
            self.log.delete("1.0", "end")
            self.log.insert("end", json.dumps(r, indent=2))
            messagebox.showinfo("World Compiled Offline", f"Compiled {r['summary']['brushes']} brushes & {r['summary']['entities']} entities.\n\nNo stock substitution; no host-map routing.")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("World Compile Error", str(e))


if __name__ == "__main__":
    WorldCompilerApp().mainloop()
