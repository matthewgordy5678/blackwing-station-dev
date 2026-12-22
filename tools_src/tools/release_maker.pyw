"""Blackwing One-Click Release - one guided window for a BO7 (Kronos) release (main pc helper ONE-CLICK RELEASE, 11-29).
Double-click (or: py -3 release_maker.pyw).

DRY RUN is the default: every check runs, the zip is built in TEMP, nothing in the mod, <publish> or Drive changes.
"Do it" (the real release) needs two extra clicks: tick "Arm the real release", then confirm.
The 8 steps live in tools\\release_maker_core.py, which calls the tools that already exist (the *_switch.py scripts,
harvest_pack.py, release_check.py, acts, lupa, <publish>\\make_drive_zip.py).
It never uploads to Steam or the Workshop, never changes visibility, never starts or closes BO7.
Tkinter only (Python standard library); the core runs with a Python that has lupa (py -3.12 / the tools venv).
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import datetime
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import release_maker_core as C  # noqa: E402

APP = "Blackwing One-Click Release"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PY_CANDIDATES = bw_paths.python312_candidates()

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
COL = {"green": GOOD, "yellow": WARN, "red": BAD}
MARK = {"ok": ("\u2714", GOOD), "fail": ("\u2718", BAD), "warn": ("!", WARN), "info": ("i", ACCENT),
        "run": ("\u2026", ACCENT), "wait": ("\u00b7", DIM)}
STEPS = ["BO7 is closed", "Test switches OFF", "Release check", "Compile checks (GSC 0 GetZero, Lua syntax)", "Backup",
         "Drive zip (size + file count)", "Copy to Drive", "Change notes"]


def core_python():
    if getattr(sys, "frozen", False):
        return [sys.executable]
    try:
        import lupa  # noqa: F401
        return [sys.executable.replace("pythonw.exe", "python.exe")]
    except ImportError:
        pass
    for c in PY_CANDIDATES:
        if len(c) == 1 and os.path.isfile(c[0]):
            return c
    return PY_CANDIDATES[-1]


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.proc = None
        self.results = {}
        self.dry_done = False
        self.dry_grew = False
        self.last_real = False
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1080x760")
        root.minsize(900, 620)
        ico = os.path.join(HERE, "release_maker.ico")
        if os.path.isfile(ico):
            try:
                root.iconbitmap(ico)
            except tk.TclError:
                pass
        self.style()
        self.build()
        self.root.after(100, self.pump)

    def style(self):
        s = ttk.Style()
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        base = ("Segoe UI", 10)
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=base, bordercolor="#3a4252")
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Head.TLabel", font=("Segoe UI", 16, "bold"), foreground=ACCENT)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("TButton", background="#334155", foreground=FG, padding=(12, 6))
        s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a3140")], foreground=[("disabled", "#6b7280")])
        s.configure("Dry.TButton", background="#0e7490", font=("Segoe UI", 12, "bold"), padding=(18, 8))
        s.configure("Do.TButton", background="#b91c1c", font=("Segoe UI", 12, "bold"), padding=(18, 8))
        s.map("Do.TButton", background=[("active", "#dc2626"), ("disabled", "#3b2a2a")])
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.map("TCheckbutton", background=[("active", BG)])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=PANEL, foreground=FG, padding=(12, 5))
        s.map("TNotebook.Tab", background=[("selected", "#0e7490")])

    def build(self):
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=16, pady=(12, 4))
        ttk.Label(top, text="One-Click Release", style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="   BO7 Blackwing Station  |  dry run by default  |  never uploads to Steam / Workshop",
                  style="Dim.TLabel").pack(side="left", pady=(6, 0))

        bar = ttk.Frame(self.root)
        bar.pack(fill="x", padx=16, pady=6)
        self.b_dry = ttk.Button(bar, text="Dry run (safe)", style="Dry.TButton", command=self.start_dry)
        self.b_dry.pack(side="left")
        self.v_arm = tk.BooleanVar(value=False)
        self.c_arm = ttk.Checkbutton(bar, text="Arm the real release", variable=self.v_arm, command=self.refresh_buttons)
        self.c_arm.pack(side="left", padx=(24, 6))
        self.b_do = ttk.Button(bar, text="Do it", style="Do.TButton", command=self.start_do, state="disabled")
        self.b_do.pack(side="left")
        self.b_stop = ttk.Button(bar, text="Cancel", command=self.cancel, state="disabled")
        self.b_stop.pack(side="left", padx=12)
        # 12-01: BO7 Kronos mods release (zip + publish safety scan + upload PLAN only; never uploads)
        ttk.Button(bar, text="BO7 mods release plan...", command=self.open_bo7_release).pack(side="right")
        self.status = ttk.Label(bar, text="Press Dry run first. It changes nothing.", style="Dim.TLabel")
        self.status.pack(side="left", padx=12)

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        left = ttk.Frame(body, style="Card.TFrame")
        left.pack(side="left", fill="y")
        self.rows = []
        for i, t in enumerate(STEPS, 1):
            f = tk.Frame(left, bg=PANEL, cursor="hand2")
            f.pack(fill="x", padx=8, pady=3)
            mk = tk.Label(f, text=MARK["wait"][0], fg=MARK["wait"][1], bg=PANEL, width=2, font=("Segoe UI", 16, "bold"))
            mk.pack(side="left")
            box = tk.Frame(f, bg=PANEL)
            box.pack(side="left", fill="x")
            tl = tk.Label(box, text="%d. %s" % (i, t), fg=FG, bg=PANEL, font=("Segoe UI", 11, "bold"), anchor="w")
            tl.pack(anchor="w")
            dl = tk.Label(box, text="", fg=DIM, bg=PANEL, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=330)
            dl.pack(anchor="w")
            for w in (f, mk, box, tl, dl):
                w.bind("<Button-1>", lambda _e, n=i: self.show_step(n))
            self.rows.append((mk, dl))

        nb = ttk.Notebook(body)
        nb.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.nb = nb
        self.t_detail = self.text_tab(nb, "Step details")
        notes = ttk.Frame(nb)
        nb.add(notes, text="Change notes")
        nbar = ttk.Frame(notes)
        nbar.pack(fill="x", pady=4)
        ttk.Label(nbar, text="Draft from the file diff + group_chat.md. Edit freely, then Save.", style="Dim.TLabel").pack(side="left")
        ttk.Button(nbar, text="Save notes", command=self.save_notes).pack(side="right")
        ttk.Button(nbar, text="Copy", command=self.copy_notes).pack(side="right", padx=6)
        self.t_notes = tk.Text(notes, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", wrap="word", font=("Segoe UI", 10),
                               undo=True)
        self.t_notes.pack(fill="both", expand=True)
        self.t_log = self.text_tab(nb, "Log")
        hist = os.path.relpath(C.HISTORY, C.WORKBENCH)
        self.detail_text([["info", "How it works"],
                          ["", "Dry run: runs all 8 checks, builds the zip in TEMP, writes nothing to the mod, <publish> or Drive."],
                          ["", "Do it: tick 'Arm the real release', press Do it, confirm. It switches the tests off, backs up, "
                               "builds the real zip, copies it to Drive and records the release in %s." % hist],
                          ["", "It stops at the first cross. Click a step on the left to see its rows."],
                          ["", "Never: Steam / Workshop uploads, visibility, starting or closing BO7."]])

    def text_tab(self, nb, title):
        f = ttk.Frame(nb)
        nb.add(f, text=title)
        t = tk.Text(f, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Consolas", 9))
        sb = ttk.Scrollbar(f, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(fill="both", expand=True)
        for k, c in COL.items():
            t.tag_configure(k, foreground=c)
        t.tag_configure("info", foreground=ACCENT, font=("Consolas", 10, "bold"))
        return t

    def detail_text(self, rows):
        t = self.t_detail
        t.configure(state="normal")
        t.delete("1.0", "end")
        for c, s in rows:
            t.insert("end", s + "\n", c)
        t.configure(state="disabled")

    # ------------------------------------------------------------ run control
    def reset(self):
        self.results = {}
        for mk, dl in self.rows:
            mk.configure(text=MARK["wait"][0], fg=MARK["wait"][1])
            dl.configure(text="")
        self.t_log.delete("1.0", "end")

    def refresh_buttons(self):
        busy = self.proc is not None
        self.b_dry.configure(state="disabled" if busy else "normal")
        self.b_stop.configure(state="normal" if busy else "disabled")
        armed = self.v_arm.get() and self.dry_done and not busy
        self.b_do.configure(state="normal" if armed else "disabled")
        if self.v_arm.get() and not self.dry_done and not busy:
            self.status.configure(text="Run a dry run first (this window), then Do it unlocks.")

    def open_bo7_release(self):
        import bo7_release
        bo7_release.open_window(self.root)

    def start_dry(self):
        self.launch(False, False)

    def start_do(self):
        fails = [n for n, d in self.results.items() if d.get("status") == "fail" and n]
        msg = ("REAL RELEASE. It will:\n"
               "  1. stop if BO7 runs\n  2. switch every test switch OFF\n  3-4. stop on any red check\n"
               "  5. back up the mod folders to %s\\<time>_release\n  6. build %s\n  7. copy it to %s\n"
               "  8. record it in history.json + draft the notes\n\nNo Steam / Workshop upload. Go?") % (
            C.BACKUPS, C.PUBLISH_ZIP, C.DRIVE_DIR)
        if fails:
            msg += "\n\nThe last dry run had crosses in step(s) %s - Do it will probably stop there." % ", ".join(map(str, fails))
        if not messagebox.askyesno(APP, msg, icon="warning"):
            return
        allow = False
        if self.dry_grew:
            allow = messagebox.askyesno(APP, "The dry run's zip grew MORE THAN 10% since the last release.\n"
                                             "Release it anyway?", icon="warning")
            if not allow:
                return
        self.v_arm.set(False)
        self.launch(True, allow)

    def launch(self, do_it, allow_growth):
        self.reset()
        self.last_real = do_it
        cmd = core_python() + [os.path.join(HERE, "release_maker_core.py"), "run"]
        if do_it:
            cmd.append("--do-it")
        if allow_growth:
            cmd.append("--allow-growth")
        self.status.configure(text=("REAL RELEASE running..." if do_it else "Dry run running... (GSC compile ~1 min)"))
        self.rows[0][0].configure(text=MARK["run"][0], fg=MARK["run"][1])
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        try:
            self.proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         encoding="utf-8", errors="replace", creationflags=NOWIN, env=env)
        except OSError as e:
            self.proc = None
            messagebox.showerror(APP, "Could not start %s:\n%s" % (" ".join(cmd), e))
            return
        self.refresh_buttons()
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, p):
        for line in p.stdout:
            self.q.put(("line", line.rstrip("\n")))
        p.wait()
        self.q.put(("end", p.returncode))

    def cancel(self):
        if self.proc and messagebox.askyesno(APP, "Cancel the run? (A half-done backup or zip stays where it is.)"):
            try:
                self.proc.terminate()
            except OSError:
                pass

    def pump(self):
        try:
            while True:
                kind, v = self.q.get_nowait()
                if kind == "line":
                    self.on_line(v)
                else:
                    self.on_end(v)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def on_line(self, line):
        if not line.startswith("@@"):
            self.t_log.insert("end", line + "\n")
            self.t_log.see("end")
            return
        try:
            d = json.loads(line[2:])
        except ValueError:
            return
        n = d.get("n", 0)
        self.results[n] = d
        self.t_log.insert("end", "[%s] %s: %s\n" % (d["status"].upper(), d["title"], d["detail"]),
                          {"ok": "green", "fail": "red", "warn": "yellow"}.get(d["status"], "info"))
        if 1 <= n <= len(self.rows):
            sym, col = MARK.get(d["status"], MARK["info"])
            mk, dl = self.rows[n - 1]
            mk.configure(text=sym, fg=col)
            dl.configure(text=d["detail"][:220])
            if n < len(self.rows):
                self.rows[n][0].configure(text=MARK["run"][0], fg=MARK["run"][1])
            if d["status"] == "fail":
                self.show_step(n)
            if n == 6:
                self.dry_grew = bool(d.get("data", {}).get("grew")) and not self.last_real
            if n == 8:
                self.t_notes.delete("1.0", "end")
                self.t_notes.insert("1.0", d.get("data", {}).get("notes", ""))
                self.notes_path = d.get("data", {}).get("notes_path")
        if n == 0 and d["title"] == "STOPPED":
            for mk, _dl in self.rows:
                if mk.cget("text") == MARK["run"][0]:
                    mk.configure(text=MARK["wait"][0], fg=MARK["wait"][1])

    def on_end(self, code):
        self.proc = None
        if not self.last_real:
            self.dry_done = True
        stopped = self.results.get(0, {}).get("title") == "STOPPED"
        if self.last_real:
            txt = "RELEASED. Check the notes tab, edit, Save." if code == 0 and not stopped else \
                "Real release STOPPED: %s" % self.results.get(0, {}).get("detail", "exit %s" % code)
        else:
            crosses = [str(n) for n, d in sorted(self.results.items()) if n and d.get("status") == "fail"]
            txt = "Dry run done. " + ("Crosses in step %s - fix before Do it." % ", ".join(crosses) if crosses else
                                      "All clear - tick 'Arm the real release' to unlock Do it.")
            if code != 0 and not self.results:
                txt = "Dry run failed to start (exit %s) - see Log." % code
        self.status.configure(text=txt)
        self.refresh_buttons()

    def show_step(self, n):
        d = self.results.get(n)
        if not d:
            self.detail_text([["info", "%d. %s" % (n, STEPS[n - 1])], ["", "(not run yet)"]])
        else:
            rows = [["info", "%d. %s  -  %s" % (n, d["title"], d["status"].upper())], ["", d["detail"]], ["", ""]]
            rows += [[c, ("\u2714 " if c == "green" else "\u2718 " if c == "red" else "! ") + t] for c, t in d["rows"]]
            self.detail_text(rows)
        self.nb.select(0)

    # ------------------------------------------------------------ notes
    def copy_notes(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.t_notes.get("1.0", "end").rstrip())
        self.status.configure(text="Notes copied to the clipboard.")

    def save_notes(self):
        txt = self.t_notes.get("1.0", "end").rstrip() + "\n"
        if not txt.strip():
            return
        os.makedirs(C.NOTES_DIR, exist_ok=True)
        p = os.path.join(C.NOTES_DIR, "%s_notes_edited.txt" % datetime.datetime.now().strftime("%m%d_%H%M"))
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
        where = [p]
        if self.last_real and self.results.get(0, {}).get("title") == "DONE" and os.path.isdir(C.DRIVE_DIR):
            d = os.path.join(C.DRIVE_DIR, "RELEASE_NOTES.txt")
            shutil.copyfile(p, d)
            where.append(d)
        self.status.configure(text="Notes saved: " + " + ".join(where))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
