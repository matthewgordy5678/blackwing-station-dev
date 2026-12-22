"""Blackwing Playtest Data Center GUI - Tk window for the 20-feature Data Center.

Offline-first: collects reports, stores them locally and/or on Google Drive,
synchronizes approved reports, and exports AI-agent-safe bundles for ChatGPT.
Never launches BO7, never bypasses signatures, never modifies game files.
Long operations run in a worker thread so the window stays responsive.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import playtest_datacenter as DC  # noqa: E402

APP = "Blackwing Playtest Data Center"
BG, PANEL, FG, DIM = "#1b1f27", "#242a35", "#e8edf5", "#9aa5b8"


class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.busy = False
        self.buttons = []
        root.title(APP)
        root.geometry("1020x740")
        root.configure(bg=BG)
        self._build()
        root.after(100, self._drain)
        root.after(250, lambda: self._run_bg("Listing stored diagnostics", DC.list_diagnostics))

    def _build(self):
        tk.Label(self.root, text=APP, bg=BG, fg=FG, font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=14, pady=(12, 2))
        tk.Label(self.root, text="Report collection, package diagnostics, standalone playtesting, diagnostic storage and Drive sync. Offline-first, never launches BO7.",
                 bg=BG, fg=DIM).pack(anchor="w", padx=14)

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=14, pady=8)
        for text, cmd, bg in (
            ("Collect Report", self.collect_report, "#166534"),
            ("List Diagnostics", lambda: self._run_bg("Listing stored diagnostics", DC.list_diagnostics), "#334155"),
            ("Install History", self.install_history, "#334155"),
            ("Storage Status", lambda: self._run_bg("Checking storage", self._storage_report), "#334155"),
            ("Sync Approved to Drive", lambda: self._run_bg("Syncing approved reports", DC.sync_approved_to_drive), "#1d4ed8"),
            ("Verify Drive Hashes", lambda: self._run_bg("Verifying Drive hashes", DC.verify_drive_hashes), "#1d4ed8"),
            ("Export for ChatGPT", self.export_chatgpt, "#7c3aed"),
            ("Safety Check", lambda: self._run_bg("Checking safety status", DC.safety_compliance_check), "#7f1d1d"),
        ):
            b = tk.Button(bar, text=text, command=cmd, bg=bg, fg="white" if bg != "#334155" else FG,
                          relief="flat", padx=10, pady=5)
            b.pack(side="left", padx=3)
            self.buttons.append(b)

        opt = tk.Frame(self.root, bg=BG)
        opt.pack(fill="x", padx=14, pady=(0, 4))
        self.var_offline = tk.BooleanVar(value=True)
        self.var_online = tk.BooleanVar(value=False)
        self.var_approve = tk.BooleanVar(value=False)
        tk.Checkbutton(opt, text="Store offline", variable=self.var_offline, bg=BG, fg=FG,
                       selectcolor=PANEL, activebackground=BG, activeforeground=FG).pack(side="left")
        tk.Checkbutton(opt, text="Store online (Drive)", variable=self.var_online, bg=BG, fg=FG,
                       selectcolor=PANEL, activebackground=BG, activeforeground=FG).pack(side="left", padx=10)
        tk.Checkbutton(opt, text="Approve for AI agents", variable=self.var_approve, bg=BG, fg=FG,
                       selectcolor=PANEL, activebackground=BG, activeforeground=FG).pack(side="left", padx=10)

        opt2 = tk.Frame(self.root, bg=BG)
        opt2.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(opt2, text="Game folder:", bg=BG, fg=FG).pack(side="left")
        self.ent_game = tk.Entry(opt2, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", width=46)
        self.ent_game.pack(side="left", padx=4)
        tk.Button(opt2, text="Browse...", command=self.browse_game, bg="#334155", fg=FG,
                  relief="flat", padx=8).pack(side="left", padx=4)
        tk.Label(opt2, text="Package .zip:", bg=BG, fg=FG).pack(side="left", padx=(16, 0))
        self.ent_pkg = tk.Entry(opt2, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", width=46)
        self.ent_pkg.pack(side="left", padx=4)
        tk.Button(opt2, text="Browse...", command=self.browse_pkg, bg="#334155", fg=FG,
                  relief="flat", padx=8).pack(side="left", padx=4)

        self.results = tk.Text(self.root, bg=PANEL, fg=FG, height=26, relief="flat", wrap="word")
        self.results.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.results.configure(state="disabled")

        self.status = tk.Label(self.root, text="Ready", bg=PANEL, fg=DIM, anchor="w", padx=10, pady=3)
        self.status.pack(fill="x", padx=14, pady=(0, 8))

    def browse_game(self):
        p = filedialog.askdirectory(parent=self.root, title="Pick the folder that holds KronosLauncher.exe")
        if p:
            self.ent_game.delete(0, "end")
            self.ent_game.insert(0, p)

    def browse_pkg(self):
        p = filedialog.askopenfilename(parent=self.root, title="Pick a PLAYTEST package",
                                       filetypes=[("Playtest package", "*.zip"), ("All files", "*.*")])
        if p:
            self.ent_pkg.delete(0, "end")
            self.ent_pkg.insert(0, p)

    def _storage_report(self):
        import storage_manager as sm
        return sm.report()

    def say(self, text):
        self.results.configure(state="normal")
        self.results.insert("end", text.rstrip() + "\n")
        self.results.see("end")
        self.results.configure(state="disabled")
        self.status.configure(text=str(text).split("\n")[0][:110])

    def clear(self):
        self.results.configure(state="normal")
        self.results.delete("1.0", "end")
        self.results.configure(state="disabled")

    # ── Background execution ────────────────────────────────────────────────
    def _run_bg(self, label, fn):
        if self.busy:
            return
        self.busy = True
        self.status.configure(text=label + " ...")
        for b in self.buttons:
            b.configure(state="disabled")

        def work():
            try:
                self.events.put(("done", fn()))
            except Exception as exc:  # noqa: BLE001 - surfaced in the window, never crashes it
                self.events.put(("error", "%s: %s" % (label, exc)))

        threading.Thread(target=work, daemon=True).start()

    def _drain(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "done":
                    self.clear()
                    self.say(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
                else:
                    messagebox.showerror(APP, str(payload), parent=self.root)
                    self.status.configure(text=str(payload)[:110])
                self.busy = False
                for b in self.buttons:
                    b.configure(state="normal")
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    # ── Commands ────────────────────────────────────────────────────────────
    def collect_report(self):
        game = self.ent_game.get().strip() or None
        pkg = self.ent_pkg.get().strip() or None

        def go():
            return DC.run_full_datacenter(
                game_root=game,
                package_zip=pkg,
                store_offline=self.var_offline.get(),
                store_online=self.var_online.get(),
                approve=self.var_approve.get(),
            )
        self._run_bg("Collecting report (hash + policy + storage)", go)

    def install_history(self):
        game = self.ent_game.get().strip()

        def go():
            if not game:
                return {"error": "Set the BO7 game folder first."}
            return DC.install_history_status(game)
        self._run_bg("Reading install history", go)

    def export_chatgpt(self):
        dlg = tk.Toplevel(self.root)
        dlg.title("Export for ChatGPT")
        dlg.configure(bg=BG)
        dlg.geometry("420x210")
        tk.Label(dlg, text="Report ID:", bg=BG, fg=FG).pack(padx=14, pady=(14, 4))
        ent = tk.Entry(dlg, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", width=42)
        ent.pack(padx=14, pady=4)
        ent.focus_set()

        def do_export():
            rid = ent.get().strip()
            if not rid:
                messagebox.showwarning(APP, "Please enter a report ID.", parent=dlg)
                return
            dlg.destroy()
            self._run_bg("Exporting report " + rid, lambda: DC.export_for_chatgpt(rid))

        tk.Button(dlg, text="Export", command=do_export, bg="#7c3aed", fg="white",
                  relief="flat", padx=12, pady=6).pack(pady=14)
        ent.bind("<Return>", lambda _e: do_export())


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
