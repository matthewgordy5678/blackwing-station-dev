# owner: Claude 4 (TOOL-UPGRADE-103, 2026-12-07); extend via a new module
"""Auto Tester "Probe session" panel: buttons for tools/bw_probe_session.py (status / arm / watch / restore) and the
pre-live gate tools/kino_prelive_check.py (PASS/FAIL per check). The gate's map choice (ashes / kino / nacht / harvest), the
planned set (--with) and the plain-word rows are in auto_tester_gate_plan.py (GATE-PANEL-114, Claude 10).

Safety, same as the CLIs: arm and restore refuse while BO7 (cod25-cod.exe) runs (checked here first, and the CLI checks
again). The panel never elevates and never launches BO7; launches stay the owner-typed START path of
'Start Auto Tester (admin).cmd'. Pure command builders + parsers are separate from the Tk window so they can be tested.
"""
import json
import os
import queue
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
GAME_EXE = "cod25-cod.exe"
KRONOS_MODS = r"C:/BO7 Kronos/cod25/kronos/mods"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_script(name, bases=None):
    """the .py next to the Auto Tester sources (works from source and from the packaged EXE)."""
    bases = list(bases or [HERE, os.getcwd(), os.path.dirname(sys.executable)])
    if getattr(sys, "_MEIPASS", None):
        bases.insert(0, sys._MEIPASS)
    for base in bases:
        for c in (os.path.join(base, name), os.path.join(base, "tools", name),
                  os.path.join(os.path.dirname(base), "tools", name)):
            if os.path.isfile(c):
                return os.path.abspath(c)
    raise FileNotFoundError("%s is missing beside the Auto Tester sources." % name)


def python_cmd():
    if getattr(sys, "frozen", False):
        return ["py", "-3.12"]      # the packaged exe's bw_paths shim reruns this as '<exe> --bw-run <script>'
    return [sys.executable]


def game_running(runner=subprocess.run):
    """True when cod25-cod.exe runs, or when the process list cannot be read (fail closed)."""
    try:
        out = runner(["tasklist", "/FI", "IMAGENAME eq " + GAME_EXE, "/NH"], capture_output=True, text=True,
                     timeout=30, creationflags=CREATE_NO_WINDOW).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return True
    return GAME_EXE.lower() in out.lower()


def session_cmd(action, name="", src="", helper="", isolate=False, keep_theater=False):
    """argv for bw_probe_session.py; only the four known actions, no free-form arguments."""
    if action not in ("status", "arm", "watch", "restore"):
        raise ValueError("unknown action %r" % action)
    cmd = python_cmd() + [find_script("bw_probe_session.py"), action]
    if action == "arm":
        name = (name or "").strip()
        if not name or any(c in name for c in '\\/:*?"<>|') or name.startswith("."):
            raise ValueError("Package name must be a plain mod folder name (e.g. bw_coll_probe3b).")
        cmd.append(name)
        if src.strip():
            cmd += ["--from", src.strip()]
        if helper.strip():
            cmd += ["--helper", helper.strip()]
        if isolate:
            cmd.append("--isolate")
        if keep_theater:
            cmd.append("--keep-theater")
    return cmd


def refuse_reason(action, running):
    """why an action must not run now (None = may run). arm/restore never while BO7 runs."""
    if action in ("arm", "restore") and running:
        return "BO7 (%s) is running: %s refused, nothing changed. Close BO7 first." % (GAME_EXE, action)
    return None


def gate_cmd(package, expect, helper=""):
    package = (package or "").strip()
    if not package:
        raise ValueError("Enter the package folder (name under kronos\\mods or a full path).")
    if expect not in ("ashes", "kino", "nacht"):
        raise ValueError("expect must be ashes, kino or nacht")
    path = package if os.path.isabs(package) else os.path.join(KRONOS_MODS, package)
    cmd = python_cmd() + [find_script("kino_prelive_check.py"), path, "--expect", expect, "--json"]
    if helper.strip():
        cmd += ["--helper", helper.strip()]
    return cmd


def parse_gate(stdout):
    """kino_prelive_check --json -> (overall, [(check, result, detail)]). Unreadable output is a FAIL."""
    try:
        d = json.loads(stdout)
        rows = [(r.get("check", "?"), r.get("result", "?"), r.get("detail", "")) for r in d.get("rows", [])]
        return d.get("result", "FAIL"), rows
    except (TypeError, ValueError, AttributeError):
        tail = (stdout or "").strip().splitlines()[-1:] or ["no output"]
        return "FAIL", [("gate output", "FAIL", "not readable: " + tail[0][:200])]


def run_capture(cmd, runner=subprocess.run, timeout=600):
    p = runner(cmd, capture_output=True, text=True, timeout=timeout, shell=False, check=False,
               creationflags=CREATE_NO_WINDOW, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    return p.returncode, p.stdout or "", p.stderr or ""


class ProbePanel:
    """Toplevel window; app = the Auto Tester App (for _btn and colours)."""

    def __init__(self, app, tk, ttk, colors):
        self.app, self.tk, self.ttk, self.c = app, tk, ttk, colors
        self.watch_proc = None
        self.q = queue.Queue()        # worker threads post (fn, args); only the Tk thread touches widgets
        self.busy = False
        win = self.win = tk.Toplevel(app.root)
        win.title("Probe session + pre-live gate")
        win.configure(bg=colors["PANEL"])
        win.geometry("980x680")
        row = 0
        self.vars = {}
        for key, label, default in (("name", "Package", "bw_coll_probe3b"), ("src", "From (staged folder, optional)", ""),
                                    ("helper", "Helper (optional)", "bw_coll_probe_tp")):
            tk.Label(win, text=label, bg=colors["PANEL"], fg=colors["FG"]).grid(row=row, column=0, sticky="w", padx=10, pady=3)
            v = self.vars[key] = tk.StringVar(value=default)
            tk.Entry(win, textvariable=v, bg="#11141a", fg=colors["FG"], insertbackground=colors["FG"]).grid(
                row=row, column=1, columnspan=4, sticky="ew", padx=10)
            row += 1
        self.isolate = tk.BooleanVar(value=True)
        tk.Checkbutton(win, text="--isolate (other test helpers off)", variable=self.isolate, bg=colors["PANEL"],
                       fg=colors["FG"], selectcolor="#11141a", activebackground=colors["PANEL"]).grid(row=row, column=1, sticky="w", padx=10)
        tk.Label(win, text="Gate map", bg=colors["PANEL"], fg=colors["FG"]).grid(row=row, column=2, sticky="e")
        self.expect = tk.StringVar(value="ashes")
        import auto_tester_gate_plan as GP  # GATE-PANEL-114 (Claude 10): map choice, planned set, plain words
        cb = ttk.Combobox(win, textvariable=self.expect, values=GP.EXPECTS, width=8, state="readonly")
        cb.grid(row=row, column=3, sticky="w", padx=6)
        cb.bind("<<ComboboxSelected>>", self.expect_changed)
        row += 1
        tk.Label(win, text="Planned set (--with, ; between)", bg=colors["PANEL"], fg=colors["FG"]).grid(
            row=row, column=0, sticky="w", padx=10, pady=3)
        self.plan = tk.StringVar(value=GP.default_plan_text())
        tk.Entry(win, textvariable=self.plan, bg="#11141a", fg=colors["FG"], insertbackground=colors["FG"]).grid(
            row=row, column=1, columnspan=4, sticky="ew", padx=10)
        self.gate_notes = []
        row += 1
        bar = tk.Frame(win, bg=colors["PANEL"])
        bar.grid(row=row, column=0, columnspan=5, sticky="w", padx=10, pady=8)
        self.buttons = {}
        for key, text, color in (("status", "Status", "#3a4056"), ("arm", "Arm", "#31566a"), ("watch", "Watch", "#31566a"),
                                 ("restore", "Restore", "#6a4a31"), ("gate", "Pre-live gate", "#2f6a3a")):
            b = app._btn(bar, text, (lambda k=key: self.do(k)), color, font=("Segoe UI", 10, "bold"))
            b.pack(side="left", padx=4)
            self.buttons[key] = b
        import auto_tester_result_buttons as RB  # RESULT-BUTTONS-122 (Claude 10): read-only Probe result / Run B result
        RB.add_buttons(self, app, bar)
        self.stop_watch_btn = app._btn(bar, "Stop watch", self.stop_watch, "#7a2b2b", font=("Segoe UI", 10, "bold"))
        self.stop_watch_btn.pack(side="left", padx=4)
        row += 1
        self.status = tk.Label(win, text="Arm / Restore refuse while BO7 runs. This panel never launches BO7 or elevates.",
                               bg=colors["PANEL"], fg=colors["DIM"], anchor="w")
        self.status.grid(row=row, column=0, columnspan=5, sticky="ew", padx=10)
        row += 1
        self.tree = ttk.Treeview(win, columns=("check", "result", "detail"), show="headings", height=7)
        for col, w in (("check", 180), ("result", 70), ("detail", 640)):
            self.tree.heading(col, text=col.title())
            self.tree.column(col, width=w, anchor="w", stretch=(col == "detail"))
        self.tree.tag_configure("PASS", foreground=colors["GOOD"])
        self.tree.tag_configure("FAIL", foreground=colors["BAD"])
        self.tree.grid(row=row, column=0, columnspan=5, sticky="nsew", padx=10, pady=4)
        row += 1
        self.out = tk.Text(win, bg="#11141a", fg=colors["FG"], height=14, wrap="none")
        self.out.grid(row=row, column=0, columnspan=5, sticky="nsew", padx=10, pady=(0, 10))
        win.grid_columnconfigure(1, weight=1)
        win.grid_rowconfigure(row, weight=1)
        self.win.after(50, self.pump)
        self.do("status")

    def pump(self):
        while True:
            try:
                fn, args = self.q.get_nowait()
            except queue.Empty:
                break
            fn(*args)
        if self.win.winfo_exists():
            self.win.after(50, self.pump)

    def say(self, text, color=None):
        self.status.config(text=text, fg=color or self.c["FG"])

    def expect_changed(self, _event=None):  # GATE-PANEL-114: an own map takes its package from the planned set
        import auto_tester_gate_plan as GP
        note = GP.fill_for_expect(self.expect.get(), self.vars, self.plan.get())
        if note:
            self.say(note, self.c["ACCENT"])

    def show(self, text):
        self.out.delete("1.0", "end")
        self.out.insert("end", text)

    def do(self, key):
        if self.busy and key != "status":
            self.say("Busy - wait for the running command.", self.c["WARN"])
            return
        v = {k: x.get() for k, x in self.vars.items()}
        try:
            if key == "gate":
                import auto_tester_gate_plan as GP  # GATE-PANEL-114: --expect, From folder, planned set (--with)
                cmd, self.gate_notes = GP.panel_gate_cmd(v["name"], self.expect.get(), v["helper"], v["src"], self.plan.get())
            elif key in ("probe_a", "runb"):
                import auto_tester_result_buttons as RB  # RESULT-BUTTONS-122: <reader> --json, read-only
                cmd = RB.result_cmd(key)
            else:
                cmd = session_cmd(key, v["name"], v["src"], v["helper"], self.isolate.get())
        except (ValueError, FileNotFoundError) as e:
            self.say(str(e), self.c["BAD"])
            return
        if key == "watch":
            return self.start_watch(cmd)
        self.busy = True
        self.say("Running %s ..." % key, self.c["ACCENT"])

        def worker():
            why = refuse_reason(key, game_running())
            if why:
                return self.q.put((self.done, (key, None, why, "")))
            try:
                rc, out, err = run_capture(cmd)
            except Exception as e:  # noqa: BLE001
                rc, out, err = None, "%s: %s" % (type(e).__name__, e), ""
            self.q.put((self.done, (key, rc, out, err)))

        threading.Thread(target=worker, daemon=True).start()

    def done(self, key, rc, text, err=""):
        self.busy = False
        if key == "gate" and rc is not None:
            import auto_tester_gate_plan as GP  # GATE-PANEL-114: rows c planned set / c mod.ff tiles in plain words
            overall, rows = parse_gate(text)
            self.tree.delete(*self.tree.get_children())
            for chk, res, det in rows:
                self.tree.insert("", "end", values=(chk, res, GP.plain(chk, res, det) or det), tags=(res,))
            self.say("Pre-live gate: %s" % overall, self.c["GOOD"] if overall == "PASS" else self.c["BAD"])
            text = GP.report_text(overall, rows, self.gate_notes) + text
        elif key in ("probe_a", "runb") and rc is not None:
            import auto_tester_result_buttons as RB  # RESULT-BUTTONS-122: PASS / FAIL / INCOMPLETE rows
            text = RB.fill(self, key, rc, text)
        elif rc is None:
            self.say(text, self.c["BAD"])
        else:
            self.say("%s finished, exit %s" % (key, rc), self.c["GOOD"] if rc == 0 else self.c["WARN"])
        self.show(text + (("\n" + err) if err else ""))

    def start_watch(self, cmd):
        if self.watch_proc and self.watch_proc.poll() is None:
            self.say("watch already running", self.c["WARN"])
            return
        self.show("")
        self.say("watch running: restores mods.json when BO7 exits. Keep this window open.", self.c["ACCENT"])
        self.watch_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                           creationflags=CREATE_NO_WINDOW, env=dict(os.environ, PYTHONIOENCODING="utf-8"))

        def pump(p=self.watch_proc):
            for ln in p.stdout:
                self.q.put((self.out.insert, ("end", ln)))
            rc = p.wait()
            self.q.put((self.say, ("watch ended, exit %s" % rc, self.c["GOOD"] if rc == 0 else self.c["WARN"])))

        threading.Thread(target=pump, daemon=True).start()

    def stop_watch(self):
        if self.watch_proc and self.watch_proc.poll() is None:
            self.watch_proc.terminate()
            self.say("watch stopped by you - mods.json is NOT restored automatically now; press Restore once BO7 is closed.",
                     self.c["WARN"])
