"""Blackwing BO3 Map Checker - window (12-01, claude-bo3-checker).

Pick our BO3 project (or a BO3 package our tools wrote under D:\\zm_bo7_staging) and press CHECK: it reads the zone,
GDTs, scripts, sound aliases, images, .map / .d3dbsp and workshop.json and lists what would break the BO3 build,
red / yellow / green, each with the file, line and how to fix it. READ ONLY: it never changes the checked folder and
never runs the linker or the game. The checks themselves live in bo3_map_checker.py (also a CLI).
Double-click the desktop shortcut "Blackwing BO3 Map Checker" (or: py -3.12 tools\\bo3_map_checker.pyw).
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
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_map_checker as C  # noqa: E402

APP = C.APP
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
INFO = "#93c5fd"
COLOURS = {"red": BAD, "yellow": WARN, "green": GOOD, "info": INFO, "skipped": DIM}
SETTINGS = os.path.join(C.CACHE_DIR, "window.json")


def load_settings():
    try:
        with open(SETTINGS, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(d):
    try:
        os.makedirs(C.CACHE_DIR, exist_ok=True)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
    except OSError:
        pass


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.report = None
        self.filter = None
        self.busy = False
        st = load_settings()
        root.title(APP)
        root.configure(bg=BG)
        root.geometry(st.get("geometry", "1280x800"))
        root.minsize(900, 560)
        ico = os.path.join(HERE, "bo3_map_checker.ico")
        if os.path.isfile(ico):
            try:
                root.iconbitmap(ico)
            except tk.TclError:
                pass
        self.style()
        self.build(st)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10))
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", background=BG, foreground=DIM)
        s.configure("Title.TLabel", background=BG, foreground=FG, font=("Segoe UI", 16, "bold"))
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.map("TCheckbutton", background=[("active", BG)])
        s.configure("TButton", background=PANEL, foreground=FG, padding=(10, 4))
        s.map("TButton", background=[("active", "#323a48")])
        s.configure("Go.TButton", background=ACCENT, foreground="#0b1220", font=("Segoe UI", 11, "bold"), padding=(18, 6))
        s.map("Go.TButton", background=[("active", "#7dd3fc"), ("disabled", "#475569")])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24, borderwidth=0)
        s.configure("Treeview.Heading", background="#2f3746", foreground=FG, font=("Segoe UI", 9, "bold"))
        s.map("Treeview", background=[("selected", "#334155")])
        s.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=FG)
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)

    def build(self, st):
        top = ttk.Frame(self.root, padding=(14, 10, 14, 4))
        top.pack(fill="x")
        ttk.Label(top, text=APP, style="Title.TLabel").pack(side="left")
        ttk.Label(top, text="  checks a BO3 map / mod / package before you build it  (read only)", style="Dim.TLabel").pack(side="left")

        row = ttk.Frame(self.root, padding=(14, 4))
        row.pack(fill="x")
        ttk.Label(row, text="Folder:").pack(side="left")
        self.target = tk.StringVar(value=st.get("target") or C.default_target())
        ttk.Entry(row, textvariable=self.target).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(row, text="Browse...", command=self.browse).pack(side="left")
        ttk.Button(row, text="Our BO3 project", command=lambda: self.target.set(C.default_target())).pack(side="left", padx=(6, 0))

        row2 = ttk.Frame(self.root, padding=(14, 2, 14, 6))
        row2.pack(fill="x")
        ttk.Label(row2, text="Or a package our tools wrote:").pack(side="left")
        self.pkgs = C.staging_packages()
        self.pkg = tk.StringVar(value="")
        cb = ttk.Combobox(row2, textvariable=self.pkg, values=[p[0] for p in self.pkgs], state="readonly", width=46)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", self.pick_pkg)
        self.compile = tk.BooleanVar(value=bool(st.get("compile", False)))
        ttk.Checkbutton(row2, text="Also compile our scripts with acts (slower)", variable=self.compile).pack(side="left", padx=10)
        self.go = ttk.Button(row2, text="CHECK", style="Go.TButton", command=self.start)
        self.go.pack(side="right")

        self.banner = tk.Label(self.root, text="Press CHECK. The first run reads every Mod Tools GDT (about a minute); "
                               "later runs use the cache.", bg=PANEL, fg=FG, font=("Segoe UI", 12, "bold"), anchor="w",
                               padx=14, pady=8)
        self.banner.pack(fill="x", padx=14)

        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=14, pady=8)

        left = ttk.Frame(body)
        body.add(left, weight=1)
        ttk.Label(left, text="Checks (click one to show only its findings)", style="Dim.TLabel").pack(anchor="w")
        self.checks = ttk.Treeview(left, columns=("st", "n"), show="tree headings", height=12, selectmode="browse")
        self.checks.heading("#0", text="Check")
        self.checks.heading("st", text="Result")
        self.checks.heading("n", text="Red / yellow")
        self.checks.column("#0", width=230)
        self.checks.column("st", width=70, anchor="center")
        self.checks.column("n", width=90, anchor="center")
        self.checks.pack(fill="both", expand=True)
        for lvl, col in COLOURS.items():
            self.checks.tag_configure(lvl, foreground=col)
        self.checks.bind("<<TreeviewSelect>>", self.pick_check)
        self.summary = tk.Text(left, height=9, bg=PANEL, fg=DIM, relief="flat", wrap="word", font=("Segoe UI", 9))
        self.summary.pack(fill="x", pady=(6, 0))

        right = ttk.Frame(body)
        body.add(right, weight=3)
        fr = ttk.Frame(right)
        fr.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(fr, columns=("lvl", "check", "where", "msg"), show="headings", selectmode="browse")
        for c, t, w in (("lvl", "Level", 70), ("check", "Check", 110), ("where", "File : line", 260), ("msg", "What is wrong", 600)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w", stretch=(c == "msg"))
        ys = ttk.Scrollbar(fr, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        for lvl, col in COLOURS.items():
            self.tree.tag_configure(lvl, foreground=col)
        self.tree.bind("<<TreeviewSelect>>", self.pick_finding)
        self.tree.bind("<Double-1>", lambda e: self.open_file())
        self.detail = tk.Text(right, height=7, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10))
        self.detail.pack(fill="x", pady=(6, 0))

        bot = ttk.Frame(self.root, padding=(14, 0, 14, 10))
        bot.pack(fill="x")
        self.status = ttk.Label(bot, text="Ready.", style="Dim.TLabel")
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(bot, text="Show the file", command=self.open_file).pack(side="right")
        ttk.Button(bot, text="Report folder", command=self.open_reports).pack(side="right", padx=6)
        ttk.Button(bot, text="Save JSON...", command=lambda: self.save("json")).pack(side="right")
        ttk.Button(bot, text="Save text report...", command=lambda: self.save("txt")).pack(side="right", padx=6)

    # ------------------------------------------------------------------ actions
    def browse(self):
        d = filedialog.askdirectory(initialdir=self.target.get() or os.path.expanduser("~"), title="BO3 project or package folder")
        if d:
            self.target.set(os.path.normpath(d))

    def pick_pkg(self, _e=None):
        for label, p in self.pkgs:
            if label == self.pkg.get():
                self.target.set(p)

    def start(self):
        if self.busy:
            return
        t = self.target.get().strip()
        if not os.path.isdir(t):
            messagebox.showerror(APP, "That folder does not exist:\n%s" % t)
            return
        self.busy = True
        self.go.state(["disabled"])
        self.banner.configure(text="Checking %s ..." % t, bg=PANEL, fg=FG)
        self.tree.delete(*self.tree.get_children())
        self.checks.delete(*self.checks.get_children())
        comp = self.compile.get()

        def work():
            try:
                rep = C.run_check(t, compile_gsc=comp, log=lambda s: self.q.put(("log", s)))
                C.save_reports(rep)
                self.q.put(("done", rep))
            except Exception as e:  # noqa: BLE001
                self.q.put(("fail", "%s: %s" % (type(e).__name__, e)))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.status.configure(text=val)
                elif kind == "done":
                    self.busy = False
                    self.go.state(["!disabled"])
                    self.show(val)
                elif kind == "fail":
                    self.busy = False
                    self.go.state(["!disabled"])
                    self.banner.configure(text="Could not check: " + val, bg=BAD, fg="#1b1f27")
                    self.status.configure(text="Failed.")
        except queue.Empty:
            pass
        self.root.after(120, self.poll)

    def show(self, rep):
        self.report = rep
        self.filter = None
        d = rep.to_dict()
        v = d["verdict"]
        n_red = sum(c["red"] for c in d["checks"])
        n_yel = sum(c["yellow"] for c in d["checks"])
        text = {"red": "RED - %d problem(s) will break or spoil the build. Fix the red ones first." % n_red,
                "yellow": "YELLOW - it should build; %d warning(s) to read." % n_yel,
                "green": "GREEN - nothing found. Build away."}[v]
        self.banner.configure(text=text, bg=COLOURS[v], fg="#0b1220")
        self.checks.delete(*self.checks.get_children())
        for c in d["checks"]:
            st = c["status"]
            self.checks.insert("", "end", iid=c["id"], text=c["title"], tags=(st,),
                               values=(st.upper(), "" if c["skipped"] else "%d / %d" % (c["red"], c["yellow"])))
        self.summary.delete("1.0", "end")
        env = d["env"]
        lines = ["Map / mod: %s (%s)" % (env.get("map_name", "?"), env.get("kind", "?")),
                 "Mod Tools: %s" % (env.get("tools_root") or "not found"),
                 "Took %s s" % d["stats"].get("seconds", "?")]
        for c in d["checks"]:
            lines.append("%s: %s" % (c["title"], c["skipped"] or c["summary"]))
        self.summary.insert("end", "\n".join(lines))
        self.fill()
        self.status.configure(text="Done. Reports saved in %s" % C.CACHE_DIR)

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        if not self.report:
            return
        d = self.report.to_dict()
        self.rows = {}
        for i, f in enumerate(d["findings"]):
            if self.filter and f["check"] != self.filter:
                continue
            where = f["file"] + (":%d" % f["line"] if f["line"] else "")
            iid = "f%d" % i
            self.rows[iid] = f
            self.tree.insert("", "end", iid=iid, tags=(f["level"],),
                             values=(f["level"].upper(), f["check"], where, f["message"]))
        if not self.rows:
            self.tree.insert("", "end", values=("", "", "", "Nothing to show here."), tags=("green",))

    def pick_check(self, _e=None):
        sel = self.checks.selection()
        self.filter = sel[0] if sel and sel[0] != self.filter else None
        self.fill()

    def pick_finding(self, _e=None):
        sel = self.tree.selection()
        f = getattr(self, "rows", {}).get(sel[0]) if sel else None
        self.detail.delete("1.0", "end")
        if not f:
            return
        where = f["file"] + (":%d" % f["line"] if f["line"] else "")
        self.detail.insert("end", "%s  (%s)\n" % (f["level"].upper(), C.CHECK_TITLES.get(f["check"], f["check"])))
        self.detail.insert("end", f["message"] + "\n")
        if where:
            self.detail.insert("end", "Where: " + where + "\n")
        if f["fix"]:
            self.detail.insert("end", "How to fix: " + f["fix"] + "\n")

    def full_path(self, f):
        p = f.get("file") or ""
        if p and not os.path.isabs(p) and self.report:
            p = os.path.join(self.report.target, p)
        return p

    def open_file(self):
        sel = self.tree.selection()
        f = getattr(self, "rows", {}).get(sel[0]) if sel else None
        if not f:
            return
        p = self.full_path(f)
        if p and os.path.exists(p):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
        elif p:
            messagebox.showinfo(APP, "Not on disk (that is the problem):\n%s" % p)

    def open_reports(self):
        os.makedirs(C.CACHE_DIR, exist_ok=True)
        os.startfile(C.CACHE_DIR)  # noqa: S606 - our own folder

    def save(self, kind):
        if not self.report:
            messagebox.showinfo(APP, "Run a check first.")
            return
        p = filedialog.asksaveasfilename(defaultextension="." + kind, initialfile="bo3_check_report." + kind,
                                         filetypes=[(kind.upper(), "*." + kind)])
        if not p:
            return
        with open(p, "w", encoding="utf-8") as f:
            if kind == "json":
                json.dump(self.report.to_dict(), f, indent=1)
            else:
                f.write(self.report.to_text())
        self.status.configure(text="Saved %s" % p)

    def close(self):
        save_settings({"geometry": self.root.geometry(), "target": self.target.get(), "compile": self.compile.get()})
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
