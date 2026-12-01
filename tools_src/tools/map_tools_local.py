"""Local Map Maker menu adapters. This module never installs or launches BO7."""
import json
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import webbrowser

from map_script_budget import audit, format_report


def add_menu(app, parent, ttk, kronos, workspace):
    home = Path(workspace)
    runner = home / 'bo7-runner-integration'
    barn = home / 'bo7-loader-handoff/barn-kowakujo-draft/bw_barn_kowakujo_100clear_draft.json'
    pack = runner / 'barn-scratch-build/pack'

    def show(title, text):
        popup = tk.Toplevel(app.root)
        popup.title(title)
        popup.geometry('770x540')
        body = ScrolledText(popup, wrap='word')
        body.pack(fill='both', expand=True, padx=10, pady=10)
        body.insert('1.0', text)
        body.configure(state='disabled')

    def budget(candidate=None):
        try:
            show('BO7 script budget estimate', format_report(audit(kronos(), candidate)))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            messagebox.showwarning('BO7 script budget', str(exc), parent=app.root)

    def budget_pack():
        chosen = filedialog.askdirectory(title='Select a proposed pack (the folder containing scripts)', parent=app.root)
        if chosen:
            budget(Path(chosen))

    def survey():
        page = home / 'bo7-nav-survey/private-local-survey.html'
        if not page.is_file() or not webbrowser.open(page.resolve().as_uri()):
            messagebox.showwarning('BO7 Nav Survey', 'Could not open the private local survey.', parent=app.root)

    def preflight():
        if not app.path or app.dirty or Path(app.path).resolve() != barn.resolve():
            messagebox.showinfo('Barn preflight', 'Open the saved Barn wall-test draft unchanged. This preflight is pinned to its existing scratch build.', parent=app.root)
            return
        try:
            proc = subprocess.run([sys.executable, '-B', str(runner / 'run_barn_test.py'), '--kronos', str(kronos())],
                                  capture_output=True, encoding='utf-8', errors='replace', timeout=20,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            show('Barn test preflight', proc.stdout + proc.stderr)
        except (OSError, subprocess.TimeoutExpired) as exc:
            messagebox.showwarning('Barn preflight', str(exc), parent=app.root)

    button = ttk.Menubutton(parent, text='Map Tools')
    menu = tk.Menu(button, tearoff=False)
    menu.add_command(label='BO7 Nav Survey (offline)', command=survey)
    menu.add_separator()
    menu.add_command(label='Estimate installed script budget', command=budget)
    menu.add_command(label='Estimate script budget with Barn', command=lambda: budget(pack))
    menu.add_command(label='Estimate script budget with another pack…', command=budget_pack)
    menu.add_separator()
    menu.add_command(label='Barn test preflight (no launch)', command=preflight)
    button.configure(menu=menu)
    button.pack(side='left', padx=4)
    return button
