"""Blackwing Unit Readiness - can a weapon or a character actually work in the game, and if not, what is missing.

One table over tools\\bw_unit_readiness.py. For every gun and every hero it shows the five things a playable unit
needs -- source model, animations, a BO7 body, a converted zone, and recorded in-game evidence -- and names the gap
instead of guessing. "GAME READY" is only ever set when a human recorded that they saw it work.

Tkinter only (standard library). It never installs, launches or edits anything.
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
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

APP = 'Blackwing Unit Readiness'
BG, PANEL, FG, MUTED, ACCENT = '#14161a', '#1d2127', '#e8e8ea', '#8b939f', '#4a90d9'


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.geometry('1180x720')
        self.configure(bg=BG)
        self.out = []
        self._build()

    def _build(self):
        top = tk.Frame(self, bg=PANEL)
        top.pack(fill='x')
        tk.Label(top, text=APP, bg=PANEL, fg=FG, font=('Segoe UI', 13, 'bold')).pack(side='left', padx=12, pady=8)
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill='x', padx=10, pady=6)
        for text, cmd in (('Scan weapons', lambda: self.scan('--weapons')),
                          ('Scan characters', lambda: self.scan('--characters')),
                          ('Scan both', lambda: self.scan('--weapons --characters')),
                          ('Save report…', self.save),
                          ('Open reports folder', self.open_folder)):
            tk.Button(bar, text=text, command=cmd, bg=ACCENT, fg='white', relief='flat',
                      padx=10, pady=4).pack(side='left', padx=3)
        tk.Label(self, text='GAME READY is only set when a human recorded that they saw the unit working in game.',
                 bg=BG, fg=MUTED, anchor='w').pack(fill='x', padx=12)
        self.text = tk.Text(self, bg='#0f1115', fg='#cfd6e4', insertbackground=FG, font=('Consolas', 9), relief='flat')
        self.text.pack(fill='both', expand=True, padx=10, pady=(4, 10))

    def scan(self, args):
        self.text.delete('1.0', 'end')
        self.text.insert('end', 'scanning…\n')
        argv = [sys.executable, os.path.join(HERE, 'bw_unit_readiness.py')] + args.split()

        def work():
            p = subprocess.run(argv, capture_output=True, text=True, cwd=PROJECT,
                               env=dict(os.environ, PYTHONPATH=HERE))
            out = (p.stdout or '') + (p.stderr or '')
            self.after(0, lambda: (self.text.delete('1.0', 'end'), self.text.insert('end', out)))
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        body = self.text.get('1.0', 'end').strip()
        if not body:
            return messagebox.showinfo(APP, 'Run a scan first.')
        p = filedialog.asksaveasfilename(defaultextension='.txt', initialfile='unit_readiness.txt')
        if p:
            open(p, 'w', encoding='utf-8').write(body + '\n')
            self.text.insert('end', '\nsaved %s\n' % p)

    def open_folder(self):
        d = os.path.dirname(os.path.abspath(__file__))
        if os.name == 'nt':
            os.startfile(d)      # noqa: S606 - the user asked to open their own folder


if __name__ == '__main__':
    App().mainloop()
