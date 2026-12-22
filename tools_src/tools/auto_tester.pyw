"""Blackwing Auto Tester - runs test scripts against BO7 (Kronos): launch, clicks, keys, log waits, screenshots.
Double-click (or: py -3 auto_tester.pyw). main pc helper AUTO TESTER, 11-29. The engine is tools\\auto_tester_core.py,
the scripts are data\\autotest\\*.json, the click points data\\autotest\\points.json.

Pick a script, (optionally) change its vars, press RUN. Hands off mouse and keyboard while it runs.
MAP PACK TEST (12-01, the old one-button bo7_test_runner merged in): script map_pack_test - fill project OR
bundle + key in its vars; dry_run 1 only prints the plan + preflight, 0 runs the whole install / launch / watch /
restore test. Its screenshots show in the gallery; report.md + results.json land in its own folder (see the log).
STOP: the big red button, or hold Esc for 2 seconds (works while BO7 is in front).
It stops by itself when any window other than BO7 is in front, or a Windows Security / firewall prompt shows (it never
touches those). Results: <logs>\\autotest\\<time>_<script>\\. Dry run only lists the steps and draws the click
points on the newest screenshot; nothing is clicked. Tkinter only (Python standard library).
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
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import auto_tester_core as C  # noqa: E402
import maintenance_recovery as MR  # noqa: E402

APP = "Blackwing Auto Tester"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
MARK = {"pending": "  ", "run": "\u25b6", "ok": "\u2713", "fail": "\u2717", "skip": "\u2013", "incomplete": "!"}


def parse_solid_walk_stops(text):
    """Parse at least two BO3-unit x,y,z stops for the read-only solid walk check."""
    stops = []
    for token in str(text or "").split():
        parts = token.split(",")
        if len(parts) != 3:
            raise ValueError("Each stop must be x,y,z; separate stops with spaces.")
        try:
            point = tuple(float(value) for value in parts)
        except ValueError as exc:
            raise ValueError("Stop coordinates must be numbers in BO3 units.") from exc
        if not all(math.isfinite(value) for value in point):
            raise ValueError("Stop coordinates must be finite numbers.")
        stops.append(point)
    if len(stops) < 2:
        raise ValueError("Enter at least two x,y,z stops.")
    return stops


def build_solid_walk_command(plan_path, stops_text):
    """Build only the existing bo3_solid_map.py --walk read-only command."""
    plan = os.path.abspath(os.path.expanduser(str(plan_path or "")))
    if not os.path.isfile(plan):
        raise ValueError("Choose an existing solid plan JSON file.")
    bases = [HERE, os.getcwd(), os.path.dirname(sys.executable)]
    if getattr(sys, "_MEIPASS", None):
        bases.insert(0, sys._MEIPASS)
    candidates = []
    for base in bases:
        candidates.extend((os.path.join(base, "bo3_solid_map.py"),
                           os.path.join(base, "tools", "bo3_solid_map.py")))
        parent = os.path.dirname(base)
        candidates.extend((os.path.join(parent, "tools", "bo3_solid_map.py"),
                           os.path.join(parent, "bo3_solid_map.py")))
    script = next((os.path.abspath(path) for path in candidates if os.path.isfile(path)), None)
    if script is None:
        raise FileNotFoundError("bo3_solid_map.py is missing beside the Auto Tester sources.")
    stops = parse_solid_walk_stops(stops_text)
    encoded = " ".join(",".join(format(value, ".17g") for value in point) for point in stops)
    if getattr(sys, "frozen", False):
        launcher = shutil.which("py")
        if not launcher:
            raise FileNotFoundError("The packaged Auto Tester needs the Windows py launcher for this offline check.")
        python = [launcher, "-3.12"]
    else:
        python = [sys.executable]
    # Fixed read-only arguments: do not add --out, --rebuild-solid, install, or launch flags.
    return python + [script, "--walk", plan, "--stops", encoded]


def run_solid_walk_check(plan_path, stops_text, runner=subprocess.run):
    """Run the existing offline CLI and return its per-leg results without writing output."""
    command = build_solid_walk_command(plan_path, stops_text)
    proc = runner(command, cwd=HERE, capture_output=True, text=True, timeout=120, shell=False,
                  check=False)
    try:
        report = json.loads(proc.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        detail = (proc.stderr or proc.stdout or "no CLI output").strip()
        raise RuntimeError("Walk check did not return JSON: " + detail[:500]) from exc
    legs = report.get("legs")
    if not isinstance(legs, list) or not all(isinstance(row, dict) for row in legs):
        raise RuntimeError("Walk check output has no leg result list.")
    report["exit_code"] = proc.returncode
    report["command_scope"] = "offline_read_only_no_game_launch_or_install"
    return report


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1500x900")
        self.q = queue.Queue()
        self.runner = None
        self.thread = None
        self.maintenance_thread = None
        self.walk_thread = None
        self.walk_window = None
        self.thumbs = []
        self.script = None
        self.folder = None
        self._build()
        self.load_scripts()
        root.after(100, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ layout
    def _btn(self, parent, text, cmd, bg, **kw):
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg="white", activebackground=bg, bd=0,
                         font=kw.pop("font", ("Segoe UI", 11, "bold")), **kw)

    def _build(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24,
                     font=("Segoe UI", 10))
        st.configure("Treeview.Heading", background="#2f3644", foreground=FG, font=("Segoe UI", 10, "bold"))
        st.map("Treeview", background=[("selected", "#334155")])

        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=12, pady=(10, 4))
        tk.Label(top, text=APP, bg=BG, fg=FG, font=("Segoe UI", 18, "bold")).pack(side="left")
        tk.Label(top, text="   STOP = red button or hold Esc 2 s.  It stops itself if anything but BO7 is in front.  "
                           "Map pack test = script map_pack_test.",
                 bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(side="left")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=4)

        # left: scripts + vars + buttons
        left = tk.Frame(body, bg=PANEL, width=360)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text="Script", bg=PANEL, fg=FG, font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=10,
                                                                                        pady=(10, 2))
        self.lb = tk.Listbox(left, height=7, bg="#11141a", fg=FG, selectbackground="#334155", bd=0,
                             font=("Segoe UI", 11), exportselection=False)
        self.lb.pack(fill="x", padx=10)
        self.lb.bind("<<ListboxSelect>>", lambda e: self.select_script())
        self.desc = tk.Label(left, text="", bg=PANEL, fg=DIM, wraplength=330, justify="left", font=("Segoe UI", 9))
        self.desc.pack(anchor="w", padx=10, pady=4)
        tk.Label(left, text="Vars (JSON)", bg=PANEL, fg=FG, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10)
        self.vars_txt = tk.Text(left, height=5, bg="#11141a", fg=FG, insertbackground=FG, bd=0,
                                font=("Consolas", 9))
        self.vars_txt.pack(fill="x", padx=10)
        self.vars_note = tk.Label(left, text="", bg=PANEL, fg=DIM, wraplength=330, justify="left",
                                  font=("Segoe UI", 8))
        self.vars_note.pack(anchor="w", padx=10, pady=(2, 4))
        sw = tk.Frame(left, bg=PANEL)
        sw.pack(fill="x", padx=10)
        tk.Label(sw, text="Switch:", bg=PANEL, fg=FG, font=("Segoe UI", 10)).pack(side="left")
        self.switch_var = tk.StringVar(value="")
        self.switch_cb = ttk.Combobox(sw, textvariable=self.switch_var, values=sorted(C.SWITCHES), width=12,
                                      state="readonly")
        self.switch_cb.pack(side="left", padx=6)
        self.switch_cb.bind("<<ComboboxSelected>>", lambda e: self.set_var("switch", self.switch_var.get()))
        self.close_end = tk.BooleanVar(value=False)
        tk.Checkbutton(left, text="Close BO7 at the end", variable=self.close_end, bg=PANEL, fg=FG,
                       selectcolor="#11141a", activebackground=PANEL, activeforeground=FG,
                       font=("Segoe UI", 10)).pack(anchor="w", padx=10, pady=4)

        self.run_btn = self._btn(left, "RUN", self.run, "#2a7a4b", font=("Segoe UI", 14, "bold"))
        self.run_btn.pack(fill="x", padx=10, pady=(6, 4), ipady=6)
        self.stop_btn = self._btn(left, "STOP", self.stop, "#b91c1c", font=("Segoe UI", 22, "bold"))
        self.stop_btn.pack(fill="x", padx=10, pady=4, ipady=14)
        row = tk.Frame(left, bg=PANEL)
        row.pack(fill="x", padx=10, pady=4)
        self._btn(row, "Dry run", self.dry_run, "#3a4056").pack(side="left", fill="x", expand=True, ipady=3)
        self._btn(row, "Results folder", self.open_results, "#3a4056").pack(side="left", fill="x", expand=True,
                                                                            padx=(6, 0), ipady=3)
        self.maintenance_btn = self._btn(row, "Maintenance", self.maintenance_check, "#3a4056")
        self.maintenance_btn.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=3)

        self.walk_btn = self._btn(left, "Offline solid-map walk check", self.open_solid_walk_check, "#31566a",
                                  font=("Segoe UI", 10, "bold"))
        self.walk_btn.pack(fill="x", padx=10, pady=(4, 2), ipady=3)
        # TOOL-UPGRADE-103 (Claude 4): probe session + pre-live gate panel (never launches BO7, never elevates)
        self.probe_btn = self._btn(left, "Probe session + pre-live gate", self.open_probe_panel, "#2f6a3a",
                                   font=("Segoe UI", 10, "bold"))
        self.probe_btn.pack(fill="x", padx=10, pady=(4, 2), ipady=3)
        self.probe_panel = None
        tk.Label(left, text="Read-only route estimate from a saved solid plan; never launches or installs BO7.",
                 bg=PANEL, fg=DIM, wraplength=330, justify="left", font=("Segoe UI", 8)).pack(
                     anchor="w", padx=10, pady=(0, 4))

        cal = tk.LabelFrame(left, text=" Calibrate point ", bg=PANEL, fg=FG, font=("Segoe UI", 10, "bold"))
        cal.pack(fill="x", padx=10, pady=(10, 4))
        self.point_var = tk.StringVar()
        self.point_cb = ttk.Combobox(cal, textvariable=self.point_var, state="readonly", width=24)
        self.point_cb.pack(anchor="w", padx=6, pady=4)
        self._btn(cal, "Record mouse spot in 5 s", self.calibrate, "#3a4056",
                  font=("Segoe UI", 10, "bold")).pack(fill="x", padx=6, pady=(0, 4))
        tk.Label(cal, text="Hover the real button in BO7; nothing is clicked.", bg=PANEL, fg=DIM,
                 font=("Segoe UI", 8)).pack(anchor="w", padx=6, pady=(0, 4))

        # middle: steps
        mid = tk.Frame(body, bg=BG)
        mid.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.tree = ttk.Treeview(mid, columns=("n", "s", "step", "detail"), show="headings")
        for c, w, t in (("n", 40, "#"), ("s", 34, ""), ("step", 300, "Step"), ("detail", 420, "Result")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=(c == "detail"), anchor="w")
        self.tree.tag_configure("ok", foreground=GOOD)
        self.tree.tag_configure("fail", foreground=BAD)
        self.tree.tag_configure("run", foreground=ACCENT)
        self.tree.tag_configure("skip", foreground=DIM)
        self.tree.tag_configure("incomplete", foreground=WARN)  # TESTER-FALSEPASS-125
        self.tree.tag_configure("guess", foreground=WARN)
        self.tree.pack(fill="both", expand=True)
        self.status = tk.Label(mid, text="Ready.", bg=BG, fg=FG, font=("Segoe UI", 12, "bold"), anchor="w")
        self.status.pack(fill="x", pady=(6, 2))
        self.logtxt = tk.Text(mid, height=9, bg="#11141a", fg=DIM, bd=0, font=("Consolas", 9))
        self.logtxt.pack(fill="x")

        # bottom: gallery
        gal = tk.Frame(self.root, bg=BG)
        gal.pack(fill="x", padx=12, pady=(4, 10))
        tk.Label(gal, text="Screenshots (click = open)", bg=BG, fg=FG, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.gcanvas = tk.Canvas(gal, height=200, bg="#11141a", highlightthickness=0)
        self.gcanvas.pack(fill="x")
        hs = ttk.Scrollbar(gal, orient="horizontal", command=self.gcanvas.xview)
        hs.pack(fill="x")
        self.gcanvas.configure(xscrollcommand=hs.set)
        self.gframe = tk.Frame(self.gcanvas, bg="#11141a")
        self.gcanvas.create_window((0, 0), window=self.gframe, anchor="nw")
        self.gframe.bind("<Configure>", lambda e: self.gcanvas.configure(scrollregion=self.gcanvas.bbox("all")))

    # ------------------------------------------------------------------ scripts
    def load_scripts(self):
        self.lb.delete(0, "end")
        for s in C.list_scripts():
            self.lb.insert("end", s)
        try:
            self.point_cb["values"] = sorted(C.load_points()["points"])
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, "points.json unreadable:\n%s" % e)
        if self.lb.size():
            self.lb.selection_set(0)
            self.select_script()

    def select_script(self):
        sel = self.lb.curselection()
        if not sel or (self.thread and self.thread.is_alive()):
            return
        name = self.lb.get(sel[0])
        self.script = C.load_script(name)
        self.desc.config(text=self.script.get("description", ""))
        self.vars_note.config(text=self.script.get("vars_note", ""))
        self.vars_txt.delete("1.0", "end")
        self.vars_txt.insert("1.0", json.dumps(self.script.get("vars") or {}, indent=1))
        has_sw = "switch" in (self.script.get("vars") or {})
        self.switch_cb.config(state="readonly" if has_sw else "disabled")
        self.switch_var.set((self.script.get("vars") or {}).get("switch", ""))
        probs = C.validate_script(self.script)
        self.fill_steps(self.preview_rows())
        self.set_status(("Problems: " + "; ".join(probs)) if probs else "Ready: %s (%d steps)" % (
            name, len(self.script.get("steps") or [])), BAD if probs else FG)

    def read_vars(self):
        try:
            v = json.loads(self.vars_txt.get("1.0", "end").strip() or "{}")
            if not isinstance(v, dict):
                raise ValueError("vars must be a JSON object")
            return v
        except ValueError as e:
            messagebox.showerror(APP, "Vars are not valid JSON:\n%s" % e)
            return None

    def set_var(self, k, val):
        v = self.read_vars()
        if v is None:
            return
        v[k] = val
        for drop in ("switch_result", "switch_timeout", "switch_on_args"):
            v.pop(drop, None)
        self.vars_txt.delete("1.0", "end")
        self.vars_txt.insert("1.0", json.dumps(v, indent=1))
        self.fill_steps(self.preview_rows())

    def preview_rows(self, vars_=None):
        r = C.Runner(self.script, vars_ if vars_ is not None else (self.read_vars() or {}), dry=True,
                     close_at_end=self.close_end.get())
        return r.dry_run()

    def fill_steps(self, rows):
        self.tree.delete(*self.tree.get_children())
        for part, i, txt, pt, cal in rows:
            n = ("F%d" % (i + 1)) if part == "finally" else str(i + 1)
            self.tree.insert("", "end", values=(n, MARK["pending"], txt, ""), tags=("guess",) if cal else ())

    # ------------------------------------------------------------------ run / stop
    def run(self):
        if self.thread and self.thread.is_alive():
            return
        if not self.script:
            return
        v = self.read_vars()
        if v is None:
            return
        probs = C.validate_script(self.script)
        if probs:
            messagebox.showerror(APP, "This script has problems:\n\n" + "\n".join(probs))
            return
        if not messagebox.askokcancel(APP, "RUN %s?\n\nThe Auto Tester will click and press keys in BO7.\n"
                                      "Hands off mouse and keyboard. To stop: red STOP or hold Esc 2 s.\n"
                                      "It stops by itself if any other window comes to the front.%s"
                                      % (self.script.get("name"),
                                         "\n\nMAP PACK TEST (unless dry_run is 1): needs BO7 closed; backs up and "
                                         "installs the pack, minimizes other windows, launches BO7, watches the match, "
                                         "stops BO7 and restores (about 10 min)."
                                         if any(s.get("type") == "pack_test" for s in self.script.get("steps") or [])
                                         else "")):
            return
        self.clear_gallery()
        self.logtxt.delete("1.0", "end")
        self.runner = C.Runner(self.script, v, emit=lambda kind, **kw: self.q.put((kind, kw)),
                               close_at_end=self.close_end.get(), launch_authorized=True)
        self.thread = threading.Thread(target=self._run_thread, daemon=True)
        self.thread.start()
        self.run_btn.config(state="disabled")
        self.set_status("Running %s ..." % self.script.get("name"), ACCENT)

    def _run_thread(self):
        try:
            self.runner.run()
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", {"text": "CRASH: %s: %s" % (type(e).__name__, e)}))
            self.q.put(("done", {"result": "ERROR", "folder": self.runner.folder}))

    def stop(self):
        if self.runner and self.thread and self.thread.is_alive():
            self.runner.stop("STOP button")
            self.set_status("Stopping ...", WARN)

    def poll(self):
        try:
            while True:
                kind, kw = self.q.get_nowait()
                self.handle(kind, kw)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def handle(self, kind, kw):
        if kind == "begin":
            self.folder = kw.get("folder")
            self.tree.delete(*self.tree.get_children())
            for i, label in kw["steps"]:
                n = str(i + 1) if i < len(self.runner.steps) else "F%d" % (i - len(self.runner.steps) + 1)
                self.tree.insert("", "end", iid=str(i), values=(n, MARK["pending"], label, ""))
        elif kind == "step":
            iid = str(kw["i"])
            if self.tree.exists(iid):
                vals = list(self.tree.item(iid, "values"))
                vals[1] = MARK.get(kw["status"], "?")
                if kw.get("detail") or kw["status"] != "run":
                    vals[3] = kw.get("detail", "")
                self.tree.item(iid, values=vals, tags=(kw["status"],))
                self.tree.see(iid)
        elif kind == "shot":
            self.add_thumb(kw["path"], kw.get("small"))
        elif kind == "log":
            self.logtxt.insert("end", kw["text"] + "\n")
            self.logtxt.see("end")
        elif kind == "maintenance":
            self.maintenance_btn.config(state="normal")
            if kw.get("error"):
                self.logtxt.insert("end", "MAINTENANCE ERROR: %s\n" % kw["error"])
                self.set_status("Maintenance check failed; see log.", BAD)
            else:
                rep = kw["report"]
                sync = rep.get("exe_drive_sha256") or {}
                line = "MAINTENANCE: %d issue(s), %s/%s EXEs SHA-256 synced; BO7 launched=False." % (
                    len(rep.get("issues", [])), sync.get("synced_exact_sha256_on_drive", "n/a"),
                    sync.get("registered_exes", "n/a"))
                self.logtxt.insert("end", line + " Report: data\\health\\maintenance_latest.json\n")
                self.logtxt.see("end")
                self.set_status("Maintenance complete: %d issue(s)." % len(rep.get("issues", [])),
                                GOOD if not rep.get("issues") else WARN)
        elif kind == "solid_walk_done":
            if self.walk_window is not None and self.walk_window.winfo_exists():
                self.walk_run_btn.config(state="normal")
                self.walk_tree.delete(*self.walk_tree.get_children())
                report = kw.get("report")
                if report is None:
                    self.walk_status.config(text=kw.get("error", "Walk check failed."), fg=BAD)
                else:
                    legs = report.get("legs", [])
                    for index, leg in enumerate(legs, 1):
                        passed = bool(leg.get("ok"))
                        end = leg.get("ends")
                        detail = "ends %s; %s route cells" % (end, leg.get("steps", 0))
                        tag = "ok" if passed else "fail"
                        self.walk_tree.insert("", "end", values=(index, "PASS" if passed else "STOP",
                                                                    leg.get("from"), leg.get("to"), detail),
                                              tags=(tag,))
                    passed = sum(bool(row.get("ok")) for row in legs)
                    self.walk_status.config(
                        text="Offline plan: %d/%d legs pass. This does not verify live collision or zombie traversal."
                        % (passed, len(legs)), fg=GOOD if passed == len(legs) else WARN)
            if kw.get("report"):
                self.logtxt.insert("end", "OFFLINE solid-plan walk: %d leg(s), live_verified=False; no game launched.\n"
                                   % len(kw["report"].get("legs", [])))
                self.logtxt.see("end")
        elif kind == "done":
            res = kw.get("result", "?")
            self.folder = kw.get("folder") or self.folder
            col = GOOD if res.startswith("PASS") else (WARN if res == "STOPPED" or res.startswith(("INCOMPLETE", "INVALID")) else BAD)
            why = (" - " + self.runner.stop_reason) if self.runner and self.runner.stop_reason else ""
            self.set_status("%s%s   (%s)" % (res, why, self.folder), col)
            self.run_btn.config(state="normal")
            try:
                MR.write_checkpoint(os.path.dirname(HERE), "Auto Tester run", res,
                                    evidence={"report_folder": self.folder,
                                              "live_game_interaction": bool(self.runner and not self.runner.dry)})
            except Exception as exc:  # noqa: BLE001
                self.logtxt.insert("end", "Checkpoint write failed: %s\n" % exc)
            try:
                self.root.deiconify()
                self.root.lift()
            except tk.TclError:
                pass

    def set_status(self, text, color=FG):
        self.status.config(text=text, fg=color)

    # ------------------------------------------------------------------ gallery
    def clear_gallery(self):
        for w in self.gframe.winfo_children():
            w.destroy()
        self.thumbs = []

    def add_thumb(self, full, small=None):
        src = small if small and os.path.isfile(small) else full
        try:
            img = tk.PhotoImage(file=src)
            f = max(1, -(-img.width() // 320))
            img = img.subsample(f, f)
        except tk.TclError:
            img = None
        cell = tk.Frame(self.gframe, bg="#11141a")
        cell.pack(side="left", padx=4, pady=4)
        if img:
            self.thumbs.append(img)
            b = tk.Label(cell, image=img, bg="#11141a", cursor="hand2")
        else:
            b = tk.Label(cell, text="(no preview)", bg="#11141a", fg=DIM, width=40, height=8)
        b.pack()
        b.bind("<Button-1>", lambda e, p=full: self.open_file(p))
        tk.Label(cell, text=os.path.basename(full), bg="#11141a", fg=DIM, font=("Segoe UI", 8)).pack()

    @staticmethod
    def open_file(p):
        try:
            os.startfile(p)  # noqa: S606
        except OSError as e:
            messagebox.showerror(APP, str(e))

    def open_results(self):
        p = self.folder if self.folder and os.path.isdir(self.folder) else C.RESULTS_ROOT
        os.makedirs(p, exist_ok=True)
        self.open_file(p)

    def maintenance_check(self):
        """Run read-only project/version/EXE checks in the background; never launches BO7."""
        if self.maintenance_thread and self.maintenance_thread.is_alive():
            return
        self.maintenance_btn.config(state="disabled")
        self.set_status("Running Studio maintenance checks (read-only)...", ACCENT)

        def worker():
            try:
                report = MR.run_maintenance_check(os.path.dirname(HERE), run_version_check=True)
                self.q.put(("maintenance", {"report": report}))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("maintenance", {"error": "%s: %s" % (type(exc).__name__, exc)}))

        self.maintenance_thread = threading.Thread(target=worker, daemon=True)
        self.maintenance_thread.start()

    def open_solid_walk_check(self):
        """Open the isolated read-only solid plan route checker."""
        if self.walk_window is not None and self.walk_window.winfo_exists():
            self.walk_window.lift()
            return
        win = tk.Toplevel(self.root)
        win.title("Offline solid-map walk check")
        win.configure(bg=PANEL)
        win.geometry("900x480")
        self.walk_window = win
        tk.Label(win, text="Saved solid plan JSON", bg=PANEL, fg=FG, font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", padx=10, pady=(10, 4))
        self.walk_plan_var = tk.StringVar()
        tk.Entry(win, textvariable=self.walk_plan_var, bg="#11141a", fg=FG, insertbackground=FG).grid(
            row=1, column=0, sticky="ew", padx=10)
        self._btn(win, "Browse…", self.browse_solid_plan, "#3a4056", font=("Segoe UI", 9, "bold")).grid(
            row=1, column=1, padx=(0, 10), sticky="ew")
        tk.Label(win, text="Stops in BO3 units (x,y,z, separated by spaces)", bg=PANEL, fg=FG,
                 font=("Segoe UI", 10, "bold")).grid(row=2, column=0, sticky="w", padx=10, pady=(10, 4))
        self.walk_stops_var = tk.StringVar()
        tk.Entry(win, textvariable=self.walk_stops_var, bg="#11141a", fg=FG, insertbackground=FG).grid(
            row=3, column=0, columnspan=2, sticky="ew", padx=10)
        tk.Label(win, text="Example: -120,0,0 0,0,0 120,0,0. This is a geometry estimate only.",
                 bg=PANEL, fg=DIM, font=("Segoe UI", 8)).grid(row=4, column=0, columnspan=2,
                                                               sticky="w", padx=10, pady=4)
        self.walk_run_btn = self._btn(win, "Run offline check", self.start_solid_walk_check, "#31566a",
                                      font=("Segoe UI", 10, "bold"))
        self.walk_run_btn.grid(row=5, column=0, sticky="w", padx=10, pady=8)
        self.walk_status = tk.Label(win, text="No game, mod folder, or output file will be touched.",
                                    bg=PANEL, fg=DIM, anchor="w", justify="left")
        self.walk_status.grid(row=5, column=1, sticky="ew", padx=10)
        self.walk_tree = ttk.Treeview(win, columns=("leg", "status", "from", "to", "detail"), show="headings")
        for col, width, title in (("leg", 45, "Leg"), ("status", 75, "Result"), ("from", 160, "From"),
                                  ("to", 160, "To"), ("detail", 380, "Details")):
            self.walk_tree.heading(col, text=title)
            self.walk_tree.column(col, width=width, anchor="w", stretch=(col == "detail"))
        self.walk_tree.tag_configure("ok", foreground=GOOD)
        self.walk_tree.tag_configure("fail", foreground=BAD)
        self.walk_tree.grid(row=6, column=0, columnspan=2, sticky="nsew", padx=10, pady=(0, 10))
        win.grid_columnconfigure(0, weight=1)
        win.grid_columnconfigure(1, weight=0)
        win.grid_rowconfigure(6, weight=1)

    def open_probe_panel(self):
        """Probe session (status/arm/watch/restore) + pre-live gate window; see tools/auto_tester_probe_panel.py."""
        import auto_tester_probe_panel as PP
        if self.probe_panel is not None and self.probe_panel.win.winfo_exists():
            self.probe_panel.win.lift()
            return
        self.probe_panel = PP.ProbePanel(self, tk, ttk, {"PANEL": PANEL, "FG": FG, "DIM": DIM, "ACCENT": ACCENT,
                                                         "GOOD": GOOD, "WARN": WARN, "BAD": BAD})

    def browse_solid_plan(self):
        path = filedialog.askopenfilename(title="Choose a saved solid plan", filetypes=(
            ("Solid plan JSON", "*.json"), ("All files", "*.*")))
        if path:
            self.walk_plan_var.set(path)

    def start_solid_walk_check(self):
        if self.walk_thread and self.walk_thread.is_alive():
            return
        plan_path = self.walk_plan_var.get()
        stops_text = self.walk_stops_var.get()
        try:
            # Validate before starting a worker; the command can only request --walk.
            build_solid_walk_command(plan_path, stops_text)
        except (ValueError, FileNotFoundError) as exc:
            messagebox.showerror(APP, str(exc), parent=self.walk_window)
            return
        self.walk_run_btn.config(state="disabled")
        self.walk_status.config(text="Checking saved geometry offline…", fg=ACCENT)

        def worker():
            try:
                report = run_solid_walk_check(plan_path, stops_text)
                self.q.put(("solid_walk_done", {"report": report}))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("solid_walk_done", {"error": "%s: %s" % (type(exc).__name__, exc)}))

        self.walk_thread = threading.Thread(target=worker, daemon=True)
        self.walk_thread.start()

    # ------------------------------------------------------------------ dry run
    def dry_run(self):
        if not self.script:
            return
        v = self.read_vars()
        if v is None:
            return
        rows = self.preview_rows(v)
        self.fill_steps(rows)
        img_path = C.latest_screenshot()
        self.logtxt.insert("end", "DRY RUN %s (nothing clicked):\n" % self.script.get("name"))
        for part, i, txt, pt, cal in rows:
            self.logtxt.insert("end", "  %s%2d. %s\n" % ("F" if part == "finally" else " ", i + 1, txt))
        self.logtxt.see("end")
        if not img_path:
            self.set_status("Dry run listed. No screenshot found to draw the points on.", WARN)
            return
        win = tk.Toplevel(self.root)
        win.title("Dry run click points - %s" % os.path.basename(img_path))
        win.configure(bg=BG)
        try:
            img = tk.PhotoImage(file=img_path)
        except tk.TclError as e:
            tk.Label(win, text=str(e), bg=BG, fg=BAD).pack()
            return
        sub = max(1, -(-img.width() // 1400))
        img = img.subsample(sub, sub)
        cv = tk.Canvas(win, width=img.width(), height=img.height(), bg="black", highlightthickness=0)
        cv.pack()
        cv.create_image(0, 0, image=img, anchor="nw")
        cv._img = img
        f = img.width() / float(C.screen_size()[0])
        for part, i, txt, pt, cal in rows:
            if not pt:
                continue
            x, y = pt[0] * f, pt[1] * f
            if not (0 <= x < img.width() and 0 <= y < img.height()):
                continue
            col = WARN if cal else GOOD
            cv.create_oval(x - 8, y - 8, x + 8, y + 8, outline=col, width=3)
            cv.create_text(x + 12, y, text="%d %s%s" % (i + 1, pt[2], " (GUESS)" if cal else ""), fill=col,
                           anchor="w", font=("Segoe UI", 9, "bold"))
        tk.Label(win, text="Green = click point, orange = guess (refused until calibrated). Picture: " + img_path,
                 bg=BG, fg=DIM).pack(anchor="w", padx=6, pady=4)
        self.set_status("Dry run: %d steps listed, points drawn. Nothing was clicked." % len(rows), GOOD)

    # ------------------------------------------------------------------ calibrate
    def calibrate(self):
        name = self.point_var.get()
        if not name:
            messagebox.showinfo(APP, "Pick a point first.")
            return
        self._cal_count(name, 5)

    def _cal_count(self, name, n):
        if n > 0:
            self.set_status("Calibrate %s: hover the real spot in BO7 ... %d" % (name, n), WARN)
            self.root.after(1000, lambda: self._cal_count(name, n - 1))
            return
        x, y = C.cursor_pos()
        if messagebox.askyesno(APP, "Set point %s to screen (%d, %d)?\n(the old value is backed up)" % (name, x, y)):
            bdir = C.save_point(name, (x, y))
            self.set_status("Point %s = (%d, %d). Backup: %s" % (name, x, y, bdir), GOOD)
            if self.script:
                self.fill_steps(self.preview_rows())
        else:
            self.set_status("Calibrate cancelled.", FG)

    def on_close(self):
        if self.thread and self.thread.is_alive():
            if not messagebox.askyesno(APP, "A test is running. Stop it and close?"):
                return
            self.runner.stop("window closed")
        self.root.destroy()


def main():
    try:   # TESTER-HEARTBEAT-398: an open GUI says so (idle) before its first run; never blocks the GUI
        C.heartbeat().set("idle")
    except Exception:   # noqa: BLE001
        pass
    root = tk.Tk()
    App(root)
    from shared_asset_review import attach
    attach(root, skeleton=False)
    root.mainloop()


if __name__ == "__main__":
    main()
