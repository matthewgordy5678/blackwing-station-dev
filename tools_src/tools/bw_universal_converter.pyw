"""Blackwing Universal Converter - one window over the UCE pipeline (maps, conversion, presets, verification).

What it shows
  Every map the pipeline knows, with the verdict the independent verifier gave it, how many required checks it
  passed, how many assets were substituted and how many dependencies are still unresolved.
  The authorization line at the top is the truth: if the owner's approval file is missing or expired, the gate
  says CLOSED and the tool will still convert offline -- the linker tier is what the gate governs, not this window.

What it does (all through tools\\bw_convert.py and tools\\bw_uce.py -- the same code the agent uses)
  Verify all          re-runs the independent verification for every map with a finished conversion
  Convert selected    runs the offline pipeline (preflight -> ... -> verify) for the selected map(s)
  Batch convert       converts several maps in sequence, each with its own resumable checkpoint
  Presets             shows Original / Quality / Balanced / Performance / Ultra and writes the candidate files
  Open readiness      the README.html/MD the pipeline generated
  Open preview        the floor plan the solid step drew for the selected map
  Work folder         opens staged\\uce_v1_1213\\<map>

It never installs, never arms a collision package, never launches BO7 and never edits the live _own tree.
Tkinter only (Python standard library).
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
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

APP = "Blackwing Universal Converter"
BG, PANEL, FG, MUTED = "#14161a", "#1d2127", "#e8e8ea", "#8b939f"
ACCENT, OK, WARN, BAD = "#4a90d9", "#7bd88f", "#e6c07b", "#e07b7b"

WORK = os.environ.get('BW_UCE_ROOT') or os.path.join(PROJECT, 'staged', 'uce_v1_1213')
PREVIEWS = os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', 'previews.json')
APPROVAL = os.path.join(PROJECT, 'data', 'authorization', 'owner_approval.json')


def _j(path, default=None):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def gate_state():
    try:
        import bw_owner_authorization as A
        ok, detail = A.decision()
        return ok, detail.get('expires_at') or detail.get('why') or ''
    except Exception as exc:
        return False, 'authorization module unavailable: %s' % exc


def disk_free(path):
    try:
        import shutil
        d = os.path.splitdrive(os.path.abspath(path))[0] + os.sep
        return round(shutil.disk_usage(d).free / 2 ** 30, 1)
    except OSError:
        return None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.geometry("1180x720")
        self.configure(bg=BG)
        self.log_queue = []
        self._job = None
        self._build()
        self.refresh()
        self.after(400, self._drain)

    # ---------------------------------------------------------------- ui
    def _build(self):
        top = tk.Frame(self, bg=PANEL)
        top.pack(fill="x")
        tk.Label(top, text=APP, bg=PANEL, fg=FG, font=("Segoe UI", 13, "bold")).pack(side="left", padx=12, pady=8)
        self.gate = tk.Label(top, text="", bg=PANEL, fg=MUTED, font=("Consolas", 9))
        self.gate.pack(side="right", padx=12)

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=10, pady=6)
        for text, cmd in (("Refresh", self.refresh), ("Verify all", self.verify_all),
                          ("Convert selected", self.convert_selected), ("Batch convert", self.batch),
                          ("Presets…", self.presets), ("Open readiness", self.open_readiness),
                          ("Open preview", self.open_preview), ("Work folder", self.open_work),
                          ("Collision report", self.collision_report), ("Health table", self.health_table)):
            tk.Button(bar, text=text, command=cmd, bg=ACCENT, fg="white", relief="flat",
                      padx=10, pady=4).pack(side="left", padx=3)

        cols = ("map", "state", "verdict", "checks", "subs", "unres", "preview")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=14)
        for c, w in zip(cols, (180, 250, 130, 70, 60, 70, 90)):
            self.tree.heading(c, text=c.capitalize())
            self.tree.column(c, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.bind("<Double-1>", lambda e: self.open_preview())

        tk.Label(self, text="log", bg=BG, fg=MUTED, anchor="w").pack(fill="x", padx=12)
        self.log = tk.Text(self, height=12, bg="#0f1115", fg="#cfd6e4", insertbackground=FG,
                           font=("Consolas", 9), relief="flat")
        self.log.pack(fill="both", expand=False, padx=10, pady=(0, 10))

    # ------------------------------------------------------------ helpers
    def say(self, *a):
        line = ' '.join(str(x) for x in a)
        self.log_queue.append(time.strftime('%H:%M:%S ') + line)

    def _drain(self):
        if self.log_queue:
            self.log.insert("end", '\n'.join(self.log_queue) + '\n')
            self.log.see("end")
            self.log_queue.clear()
        self.after(400, self._drain)

    def selected(self):
        return [self.tree.item(i, "values")[0] for i in self.tree.selection()] or \
               ([self.tree.item(self.tree.focus(), "values")[0]] if self.tree.focus() else [])

    def run_cli(self, argv, done=None):
        if self._job and self._job.poll() is None:
            messagebox.showinfo(APP, "A job is already running.")
            return
        self.say('$', ' '.join(argv))
        env = dict(os.environ, PYTHONPATH=HERE, PYTHONIOENCODING='utf-8')

        def work():
            p = subprocess.Popen(argv, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding='utf-8', errors='replace', env=env)
            self._job = p
            for line in p.stdout:
                self.say(line.rstrip())
            p.wait()
            self.say('[exit %s]' % p.returncode)
            if done:
                self.after(0, done)
            self.after(200, self.refresh)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------- state
    def refresh(self):
        ok, note = gate_state()
        self.gate.config(text='link gate: %s   %s   |  work: %s  (%.1f GB free)' %
                              ('OPEN' if ok else 'CLOSED', note, os.path.relpath(WORK, PROJECT),
                               disk_free(WORK) or 0),
                         fg=(OK if ok else WARN))
        data = _j(PREVIEWS, {}) or {}
        rows = {r['map']: r for r in data.get('maps') or []}
        self.tree.delete(*self.tree.get_children())
        for m in sorted(rows):
            r = rows[m]
            self.tree.insert("", "end", values=(
                m, r.get('state') or '', r.get('verdict') or '-', r.get('required_checks') or '-',
                r.get('substitutes') if r.get('substitutes') is not None else '-',
                r.get('unresolved') if r.get('unresolved') is not None else '-',
                'yes' if r.get('preview') else ''))

    # ------------------------------------------------------------ actions
    def verify_all(self):
        maps = [m for m in self.tree.get_children()]
        names = [self.tree.item(i, 'values')[0] for i in maps]
        todo = [n for n in names if _j(os.path.join(WORK, n, 'checkpoint.json'), {})]
        if not todo:
            return
        for n in todo:
            self.run_cli([sys.executable, os.path.join(HERE, 'bw_uce.py'), 'verify', n])

    def convert_selected(self):
        sel = self.selected()
        if not sel:
            return messagebox.showinfo(APP, "Select a map first.")
        for m in sel:
            self.run_cli([sys.executable, os.path.join(HERE, 'bw_convert.py'), 'run', '--type', 'map', '--map', m])

    def batch(self):
        sel = self.selected()
        maps = ','.join(sel) if sel else ''
        argv = [sys.executable, os.path.join(HERE, 'bw_convert.py'), 'batch']
        if maps:
            argv += ['--maps', maps]
        self.run_cli(argv)

    def presets(self):
        sel = self.selected()
        if not sel:
            return messagebox.showinfo(APP, "Select a map first.")
        m = sel[0]
        argv = [sys.executable, os.path.join(HERE, 'bw_uce_presets.py'), m, '--write']
        self.run_cli(argv, done=lambda: self._preset_report(m))

    def _preset_report(self, m):
        d = os.path.join(WORK, m, 'candidates')
        if os.path.isdir(d):
            messagebox.showinfo(APP, "Preset candidates written:\n" + '\n'.join(sorted(os.listdir(d))))

    def collision_report(self):
        """Treads, floor guard and the per-point walk test for the selected map, from its own plan."""
        sel = self.selected()
        if not sel:
            return messagebox.showinfo(APP, "Select a map first.")
        self.run_cli([sys.executable, os.path.join(HERE, 'bw_collision_auto.py'), sel[0], '--write'])

    def health_table(self):
        """Every map in one table: verdict, checks, waypoints standing, treads, FPS state, deps."""
        self.run_cli([sys.executable, os.path.join(HERE, 'bw_map_health.py'),
                      '--json', os.path.join(WORK, 'map_health.json'),
                      '--markdown', os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', 'MAP_HEALTH.md')])

    def open_readiness(self):
        p = os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', 'READINESS.html')
        self._open(p)

    def open_preview(self):
        sel = self.selected()
        if not sel:
            return
        p = os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', sel[0] + '.png')
        self._open(p)

    def open_work(self):
        sel = self.selected()
        if not sel:
            return
        self._open(os.path.join(WORK, sel[0]))

    @staticmethod
    def _open(path):
        if not os.path.exists(path):
            return messagebox.showinfo(APP, "Not there yet:\n%s" % path)
        if os.name == 'nt':
            os.startfile(path)      # noqa: S606 - the user asked to open their own file
        else:
            subprocess.Popen(['xdg-open', path])


if __name__ == '__main__':
    App().mainloop()
