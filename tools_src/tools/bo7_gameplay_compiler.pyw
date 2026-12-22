"""Blackwing Gameplay Compiler GUI (Component 4 of the BO7 Native Pipeline)."""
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

from bo7_native.gameplay_integration import compile_gameplay_contract  # noqa: E402
import game_targets as GT  # noqa: E402


class GameplayCompilerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Blackwing Gameplay Compiler (BO7 Native Pipeline)")
        self.geometry("820x520")
        self.configure(bg="#111622")
        self.script_paths: list[str] = []
        self.navigation_paths: list[str] = []
        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#111622")
        style.configure("TLabel", background="#111622", foreground="#e6edf7", font=("Segoe UI", 10))
        style.configure("Header.TLabel", background="#111622", foreground="#6dd3ff", font=("Segoe UI", 13, "bold"))

        ttk.Label(self, text="BLACKWING GAMEPLAY COMPILER (COLLISION / NAV / SPAWNS)", style="Header.TLabel").pack(anchor="w", padx=12, pady=10)
        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="x")

        self.pkg_v = tk.StringVar(value=r"D:\zm_bo7_staging\bo7_native\world_pkg")
        self.target_v = tk.StringVar(value=GT.initial_target("bo7_gameplay_compiler"))
        self.script_v = tk.StringVar(value="Auto-detect from map dependencies")
        self.navigation_v = tk.StringVar(value="Auto-detect from map dependencies")
        ttk.Label(frm, text="World Compiler Package:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=self.pkg_v, width=54).grid(row=0, column=1, padx=6, pady=4, sticky="ew")
        ttk.Button(frm, text="Browse...", command=self._pick).grid(row=0, column=2, padx=4)
        ttk.Label(frm, text="Extra GSC / CSC sources:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=self.script_v, state="readonly").grid(row=1, column=1, padx=6, pady=4, sticky="ew")
        ttk.Button(frm, text="Select scripts...", command=self._pick_scripts).grid(row=1, column=2, padx=4)
        ttk.Label(frm, text="Extra navigation sources:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(frm, textvariable=self.navigation_v, state="readonly").grid(row=2, column=1, padx=6, pady=4, sticky="ew")
        ttk.Button(frm, text="Select nav files...", command=self._pick_navigation).grid(row=2, column=2, padx=4)
        ttk.Label(frm, text="Target:").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(frm, textvariable=self.target_v, state="readonly", width=16,
                     values=GT.labels_for("bo7_gameplay_compiler")).grid(
                         row=3, column=1, padx=6, pady=4, sticky="w")
        frm.columnconfigure(1, weight=1)

        ttk.Button(self, text="Build Offline Gameplay Package", command=self._run).pack(pady=8)
        ttk.Label(self, text="Source data is preserved and reported separately from native compilation. BO7 collision, navigation, gameplay hooks and map launching remain blocked until supported engine interfaces are verified.",
                  wraplength=790).pack(anchor="w", padx=14, pady=(0, 6))
        self.log = tk.Text(self, height=18, bg="#0a0e16", fg="#cde7ff", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _pick(self) -> None:
        p = filedialog.askdirectory()
        if p:
            self.pkg_v.set(p)

    def _pick_scripts(self) -> None:
        paths = filedialog.askopenfilenames(title="Choose related gameplay scripts",
                                            filetypes=(("GSC / CSC scripts", "*.gsc *.csc"), ("All files", "*.*")))
        if paths:
            self.script_paths = list(paths)
            self.script_v.set("; ".join(Path(p).name for p in paths))

    def _pick_navigation(self) -> None:
        paths = filedialog.askopenfilenames(title="Choose related navigation / collision sources",
                                            filetypes=(("Navigation sources", "*.nav *.navmesh *.aabb *.colmap"),
                                                       ("All files", "*.*")))
        if paths:
            self.navigation_paths = list(paths)
            self.navigation_v.set("; ".join(Path(p).name for p in paths))

    def _run(self) -> None:
        try:
            r = compile_gameplay_contract(self.pkg_v.get().strip(), target=GT.key_of(self.target_v.get()),
                                          script_paths=self.script_paths or None,
                                          navigation_files=self.navigation_paths or None)
            self.log.delete("1.0", "end")
            self.log.insert("end", json.dumps(r, indent=2))
            messagebox.showinfo("Gameplay Package Built",
                                f"Offline source contract valid: {r['offline_gameplay_contract_valid']}\n"
                                f"Native collision compiled: {r['native_collision_compiled']}\n"
                                f"Native navigation compiled: {r['native_navmesh_compiled']}\n"
                                f"BO7 runtime launchable: {r['bo7_runtime_launchable']}\n\n"
                                "The package/report is offline preparation only.")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Gameplay Compile Error", str(e))


if __name__ == "__main__":
    GameplayCompilerApp().mainloop()
