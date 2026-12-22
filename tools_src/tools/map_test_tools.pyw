r"""map_test_tools.pyw - one Studio window for the 12-01 map tools (main pc Claude).

Buttons call the tools' own functions (no copies of their logic):
  Test in BO7 ........ bo7_test_runner.make_plan / run   (dry run by default; a real run asks first)
  Wall pieces ........ wall_piece_check.check / build / read_results / apply (apply = dry run unless ticked)
  Navmesh ............ nav_survey.build_for_project / collect / fit
  Sound budget ....... sound_budget.scan / plan / check
  Map pick ........... map_pick.open_window
Long jobs run in a worker thread; output goes to the log box. Nothing here installs anything by itself except the
real test run (which backs up and restores) - every other button is offline / staging only.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
MAPS = os.path.join(ROOT, "data", "maps")

HOSTS = ["zm_sat_hornet", "zm_sat_firefly", "zm_sat_mantis", "zm_sat_astra", "zm_sat_totenreich"]
ROWS = {"zm_sat_astra": 1, "zm_sat_firefly": 2, "zm_sat_mantis": 3, "zm_sat_totenreich": 4, "zm_sat_hornet": 5}


class App:
    def __init__(self, root):
        self.root = root
        root.title("Blackwing - Map Test Tools")
        root.geometry("980x720")
        self.q = queue.Queue()
        self.busy = False

        top = ttk.Frame(root, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Project:").pack(side="left")
        self.project = tk.StringVar()
        ttk.Entry(top, textvariable=self.project, width=80).pack(side="left", padx=4)
        ttk.Button(top, text="Browse...", command=self.browse).pack(side="left")

        nb = ttk.Notebook(root)
        nb.pack(fill="x", padx=6)

        t = ttk.Frame(nb, padding=6); nb.add(t, text="Test in BO7")
        ttk.Label(t, text="Bundle key (leave empty to test the project's own pack):").grid(row=0, column=0, sticky="w")
        self.bkey = tk.StringVar(); ttk.Entry(t, textvariable=self.bkey, width=30).grid(row=0, column=1, sticky="w")
        ttk.Label(t, text="Bundle name:").grid(row=0, column=2, sticky="e")
        self.bname = tk.StringVar(value="maps_v10"); ttk.Entry(t, textvariable=self.bname, width=14).grid(row=0, column=3)
        ttk.Label(t, text="Map row (1 Astra 2 Ashes 3 Paradox 4 Totenreich 5 Kowakujo, blank = auto):").grid(row=1, column=0, sticky="w")
        self.row = tk.StringVar(); ttk.Entry(t, textvariable=self.row, width=6).grid(row=1, column=1, sticky="w")
        self.mode = tk.StringVar(value="solo")
        ttk.Radiobutton(t, text="solo", variable=self.mode, value="solo").grid(row=1, column=2)
        ttk.Radiobutton(t, text="survival", variable=self.mode, value="survival").grid(row=1, column=3)
        ttk.Label(t, text="AbacusAI handoff folder (optional, results.json goes there):").grid(row=2, column=0, sticky="w")
        self.handoff = tk.StringVar(); ttk.Entry(t, textvariable=self.handoff, width=60).grid(row=2, column=1, columnspan=3, sticky="w")
        ttk.Button(t, text="Dry run (shows every step)", command=lambda: self.test(True)).grid(row=3, column=0, sticky="w", pady=4)
        ttk.Button(t, text="Run in BO7 now...", command=lambda: self.test(False)).grid(row=3, column=1, sticky="w")

        w = ttk.Frame(nb, padding=6); nb.add(w, text="Wall pieces")
        ttk.Button(w, text="Check project's wall pieces", command=self.wall_check).grid(row=0, column=0, sticky="w")
        ttk.Button(w, text="Build wall-piece test mod (staging)", command=self.wall_build).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Button(w, text="Read results after a match", command=self.wall_read).grid(row=0, column=2, sticky="w")
        ttk.Label(w, text="Host for apply:").grid(row=1, column=0, sticky="w", pady=4)
        self.whost = tk.StringVar(value=HOSTS[0]); ttk.Combobox(w, textvariable=self.whost, values=HOSTS, width=20).grid(row=1, column=1, sticky="w")
        self.wwrite = tk.BooleanVar(value=False); ttk.Checkbutton(w, text="really write (else dry run)", variable=self.wwrite).grid(row=1, column=2, sticky="w")
        ttk.Button(w, text="Apply good pieces to the host's maps", command=self.wall_apply).grid(row=1, column=3, sticky="w")

        n = ttk.Frame(nb, padding=6); nb.add(n, text="Navmesh")
        ttk.Button(n, text="Build survey mod for project (staging)", command=self.nav_build).grid(row=0, column=0, sticky="w")
        ttk.Label(n, text="Host:").grid(row=0, column=1, sticky="e")
        self.nhost = tk.StringVar(value="zm_sat_mantis"); ttk.Combobox(n, textvariable=self.nhost, values=HOSTS, width=20).grid(row=0, column=2, sticky="w")
        ttk.Button(n, text="Collect survey", command=self.nav_collect).grid(row=0, column=3, sticky="w", padx=4)
        ttk.Button(n, text="Nav fit (dry run)", command=self.nav_fit).grid(row=1, column=0, sticky="w", pady=4)

        s = ttk.Frame(nb, padding=6); nb.add(s, text="Sound budget")
        ttk.Button(s, text="Scan installed sounds", command=self.snd_scan).grid(row=0, column=0, sticky="w")
        ttk.Button(s, text="Free-up options", command=self.snd_plan).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Button(s, text="Check files before adding...", command=self.snd_check).grid(row=0, column=2, sticky="w")

        p = ttk.Frame(nb, padding=6); nb.add(p, text="Map pick")
        ttk.Button(p, text="Open the map picker", command=self.pick).grid(row=0, column=0, sticky="w")

        self.out = tk.Text(root, wrap="word", font=("Consolas", 9))
        self.out.pack(fill="both", expand=True, padx=6, pady=6)
        root.after(100, self.drain)

    # ---------------------------------------------------------------- plumbing
    def log(self, *a):
        self.q.put(" ".join(str(x) for x in a) + "\n")

    def drain(self):
        try:
            while True:
                self.out.insert("end", self.q.get_nowait())
                self.out.see("end")
        except queue.Empty:
            pass
        self.root.after(100, self.drain)

    def job(self, name, fn):
        if self.busy:
            messagebox.showinfo("Busy", "Another job is still running.")
            return
        self.busy = True
        self.log("=== " + name)

        def work():
            try:
                r = fn()
                if isinstance(r, dict):
                    for k in ("verdict", "meter", "ok", "warnings", "report"):
                        if k in r:
                            self.log("%s: %s" % (k, r[k]))
            except SystemExit as e:
                self.log("stopped:", e)
            except Exception as e:  # show, don't crash the window
                self.log("ERROR:", type(e).__name__, e)
            finally:
                self.busy = False
                self.log("=== done: " + name)
        threading.Thread(target=work, daemon=True).start()

    def browse(self):
        f = filedialog.askopenfilename(initialdir=MAPS, filetypes=[("Map Maker project", "*.json")])
        if f:
            self.project.set(f)

    def need_project(self):
        p = self.project.get().strip()
        if not p or not os.path.isfile(p):
            messagebox.showwarning("Project", "Pick a Map Maker project .json first.")
            return None
        return p

    # ---------------------------------------------------------------- buttons
    def test(self, dry):
        import bo7_test_runner as R
        key = self.bkey.get().strip()
        row = int(self.row.get()) if self.row.get().strip().isdigit() else None
        if key:
            plan_args = dict(bundle=self.bname.get().strip(), key=key)
        else:
            p = self.need_project()
            if not p:
                return
            plan_args = dict(project=p)
        if not dry and not messagebox.askyesno("Run in BO7", "This closes BO7 if open, installs the test, launches BO7 and clicks "
                                               "through the menus (about 10 min).\nDon't use the PC (or phone remote view) "
                                               "meanwhile. Continue?"):
            return
        extra = {}
        if self.handoff.get().strip():
            extra["handoff"] = self.handoff.get().strip()

        def go():
            try:
                plan = R.make_plan(row=row, mode=self.mode.get(), **plan_args, **extra)
            except TypeError:
                plan = R.make_plan(row=row, mode=self.mode.get(), **plan_args)
            return R.run(plan, dry_run=dry, log=self.log, launch_authorized=not dry)
        self.job("Test in BO7" + (" (dry run)" if dry else ""), go)

    def wall_check(self):
        import wall_piece_check as W
        p = self.need_project()
        if p:
            self.job("wall piece check", lambda: W.check(p, log=self.log))

    def wall_build(self):
        import wall_piece_check as W
        self.job("build wall-piece test mod", lambda: W.build(log=self.log))

    def wall_read(self):
        import wall_piece_check as W
        self.job("read wall-piece results", lambda: W.read_results(log=self.log))

    def wall_apply(self):
        import wall_piece_check as W
        self.job("apply wall pieces", lambda: W.apply(bo7map=self.whost.get(), write=self.wwrite.get(), log=self.log))

    def nav_build(self):
        import nav_survey as N
        p = self.need_project()
        if p:
            self.job("build nav survey mod", lambda: N.build_for_project(p, log=self.log))

    def nav_collect(self):
        import nav_survey as N
        self.job("collect nav survey", lambda: N.collect(self.nhost.get(), log=self.log))

    def nav_fit(self):
        import nav_survey as N
        p = self.need_project()
        if p:
            self.job("nav fit (dry run)", lambda: N.fit(p, log=self.log))

    def snd_scan(self):
        import sound_budget as S
        self.job("sound scan", lambda: S.scan(log=self.log))

    def snd_plan(self):
        import sound_budget as S
        self.job("sound free-up options", lambda: S.plan(log=self.log))

    def snd_check(self):
        import sound_budget as S
        fs = filedialog.askopenfilenames(filetypes=[("Ogg", "*.ogg")])
        if fs:
            self.job("sound check", lambda: S.check(list(fs), log=self.log))

    def pick(self):
        import map_pick as M
        M.open_window(self.root)


if __name__ == "__main__":
    r = tk.Tk()
    App(r)
    r.mainloop()
