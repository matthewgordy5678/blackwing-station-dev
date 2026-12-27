"""Blackwing Mode Maker - add and edit the Blackwing Station game modes for BO7 (Kronos) without commands or code.
Double-click (or: pyw -3.12 mode_maker.pyw). main pc helper MODE MAKER, 11-29.

What it edits: data\\modes\\modes.json (the source of truth): each mode on BO7's Zombies "Select Match" page = id,
name, description, picture, the BO7 mode it is cloned from, and its RULES (round, weapons, points, win / lose, enemies,
timers ... = the dvars the mode sets when it starts). Put it in the game (tools\\mode_build.py, run with a Python that has
lupa) writes the MODE MAKER block of lua\\blackwing_native_modes_post.lua + scripts\\zm_blackwing_modemaker.gsc into a
stage folder, runs every check (lupa on the Lua, no new globals, acts gscc + 0 GetZero on the GSC), copies only when
all pass, after a backup to <backups>\\<MMDD_HHMM>_modemaker\\, then rebuilds the Drive zip.
Test in BO7 (tools\\modetest_switch.py): the next match (any Zombies match) plays with the selected mode's rules.
It never starts or touches the game. Tkinter only (Python standard library).
Target BO3 (12-01, bottom bar): Put it in the game makes a Black Ops III pack instead: tools\\mode_bo3_export.py ->
D:\\zm_bo7_staging\\bo3_export\\modes\\ (modes + rule sets as T7 GSC, zone lines, README). BO7 unchanged.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import copy
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import mode_build as MB  # noqa: E402
import mode_maker_rulesets as MRS  # noqa: E402  12-01 RULE SETS tab (mode_blocks.py)
import bo3_ebm_common as K3  # noqa: E402  (Target: BO3)
import game_targets as GT  # noqa: E402  shared per-tool target registry

APP = "Blackwing Mode Maker"
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingModeMaker")
STAGE = os.path.join(CACHE, "stage")
WORK_JSON = os.path.join(CACHE, "modes_edit.json")
PY_CANDIDATES = [[sys.executable.replace("pythonw.exe", "python.exe")]] + bw_paths.python312_candidates()
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"


class Runner:
    """runs a command in a thread; lines go to a queue the window drains"""

    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.busy = False

    def start(self, cmd, on_line, on_done):
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return False
        self.busy = True

        def work():
            lines = []
            try:
                p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", creationflags=NOWIN)
                for ln in p.stdout:
                    lines.append(ln.rstrip("\n"))
                    self.q.put(("line", on_line, ln.rstrip("\n")))
                code = p.wait()
            except OSError as e:
                code = -1
                lines.append("could not start: %s" % e)
                self.q.put(("line", on_line, lines[-1]))
            self.q.put(("done", on_done, (code, lines)))

        threading.Thread(target=work, daemon=True).start()
        return True

    def pump(self):
        try:
            while True:
                what, fn, arg = self.q.get_nowait()
                if what == "done":
                    self.busy = False
                if fn:
                    try:
                        fn(*arg) if what == "done" else fn(arg)
                    except Exception as e:  # noqa: BLE001
                        print("callback error", e)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)


def find_py(need_lupa=True):
    for c in PY_CANDIDATES:
        if len(c) == 1 and not os.path.isfile(c[0]):
            continue
        try:
            r = subprocess.run(c + ["-c", "import lupa" if need_lupa else "pass"], capture_output=True, timeout=30,
                               creationflags=NOWIN)
            if r.returncode == 0:
                return c
        except (OSError, subprocess.SubprocessError):
            continue
    return None


class ScrollFrame(ttk.Frame):
    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), "units")


def rule_words(rule):
    k = rule.get("kind")
    if k == "bool":
        return ["0  off", "1  on"]
    if k == "choice":
        return ["%s  %s" % (c[0], c[1]) for c in rule["choices"]]
    return None


def word_value(s):
    return (s or "").strip().split("  ")[0].strip()


# ===================================================================================================== wizard
class NewModeWizard(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("New mode")
        self.configure(bg=BG)
        self.transient(app.root)
        self.grab_set()
        self.resizable(False, False)
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="1. Start from", style="H.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        self.tpl = tk.StringVar(value=MB.WIZARD_TEMPLATES[0][0])
        r = 1
        for key, name, desc, spec in MB.WIZARD_TEMPLATES:
            ttk.Radiobutton(f, text=name, value=key, variable=self.tpl, command=self.tpl_changed).grid(
                row=r, column=0, sticky="w")
            extra = "  (becomes a rule set)" if spec.get("ruleset") else ""
            ttk.Label(f, text=desc + extra, style="Dim.TLabel", wraplength=460).grid(row=r, column=1, sticky="w")
            r += 1
        ttk.Radiobutton(f, text="Copy of a mode", value="copy", variable=self.tpl, command=self.tpl_changed).grid(
            row=r, column=0, sticky="w")
        self.copy_of = ttk.Combobox(f, state="readonly", width=40,
                                    values=["%s (%s)" % (m["name"], m["id"]) for m in app.data["modes"]])
        self.copy_of.current(0)
        self.copy_of.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(f, text="2. Name it", style="H.TLabel").grid(row=r, column=0, columnspan=2, sticky="w", pady=(12, 0))
        r += 1
        self.name = tk.StringVar()
        self.mid = tk.StringVar()
        self.desc = tk.StringVar()
        self.id_touched = False
        ttk.Label(f, text="Name (on the Select Match card)").grid(row=r, column=0, sticky="w")
        e = ttk.Entry(f, textvariable=self.name, width=48)
        e.grid(row=r, column=1, sticky="w")
        e.focus_set()
        r += 1
        ttk.Label(f, text="Id (small letters, _)").grid(row=r, column=0, sticky="w")
        ide = ttk.Entry(f, textvariable=self.mid, width=30)
        ide.grid(row=r, column=1, sticky="w")
        ide.bind("<Key>", lambda ev: setattr(self, "id_touched", True))
        r += 1
        ttk.Label(f, text="Description").grid(row=r, column=0, sticky="w")
        ttk.Entry(f, textvariable=self.desc, width=70).grid(row=r, column=1, sticky="w")
        r += 1
        self.name.trace_add("write", self.name_changed)
        self.msg = ttk.Label(f, text="", style="Warn.TLabel", wraplength=560)
        self.msg.grid(row=r, column=0, columnspan=2, sticky="w", pady=6)
        r += 1
        bar = ttk.Frame(f)
        bar.grid(row=r, column=0, columnspan=2, sticky="e")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(bar, text="Create mode", style="Accent.TButton", command=self.create).pack(side="right")
        self.tpl_changed()

    def tpl_changed(self):
        k = self.tpl.get()
        if k == "copy":
            return
        t = {x[0]: x for x in MB.WIZARD_TEMPLATES}[k]
        if not self.desc.get() or self.desc.get() in [x[2] for x in MB.WIZARD_TEMPLATES]:
            self.desc.set(t[2])

    def name_changed(self, *a):
        if not self.id_touched:
            self.mid.set(MB.slug(self.name.get()))

    def create(self):
        name = self.name.get().strip()
        mid = self.mid.get().strip()
        if len(name) < 2:
            self.msg.config(text="Give the mode a name.")
            return
        bad = MB.MC.check_id("new mode", mid) + MB.MC.check_texts("new mode", name, self.desc.get().strip())
        bad = [p for p in bad if p[0] == "ERROR"]
        if bad:
            self.msg.config(text="\n".join("%s: %s -> %s" % (p.field, p.why, p.fix) for p in bad))
            return
        if any(m["id"] == mid for m in self.app.data["modes"]) or mid in self.app.rs_tab.ids():
            self.msg.config(text="Id '%s' is taken - try '%s'." % (mid, self.app.rs_tab.free_id(mid)))
            return
        if MB.free_index(self.app.data) is None or MB.free_block(self.app.data) is None:
            self.msg.config(text="No free mode slot left (%d row blocks)." % len(MB.ROW_BLOCKS))
            return
        k = self.tpl.get()
        rs = MB.new_ruleset_for({"id": mid, "name": name, "description": self.desc.get().strip()}, k) if k != "copy" else None
        if rs:                                          # its card makes the mode: only the rule set is added
            self.app.rs_tab.add_ruleset(rs)
            self.app.say("new rule set '%s' made - check it on the Rule sets page, then Save rule sets" % name)
            self.destroy()
            return
        if k == "copy":
            desc = self.desc.get().strip()
            m = MB.copy_mode(self.app.data, self.app.data["modes"][self.copy_of.current()]["id"], name, mid,
                             desc if desc not in [x[2] for x in MB.WIZARD_TEMPLATES] else None)
        else:
            m = MB.new_mode(self.app.data, k, name, mid, self.desc.get().strip() or None)
        m.pop("sets_dvars", None)
        self.app.snapshot()
        self.app.data["modes"].append(m)
        self.app.refresh_list()
        self.app.select(m["id"])
        self.app.say("new mode '%s' made from %s - check the Rules tab, then Put it in the game" % (name, m["from_template"]))
        self.destroy()


# ===================================================================================================== what changes
class DiffDialog(tk.Toplevel):
    """shows what a write changes, file by file; .ok is True only after 'Write these changes'"""

    def __init__(self, root, entries, warnings, backup):
        super().__init__(root)
        self.ok = False
        self.title("What changes in the game")
        self.configure(bg=BG)
        self.geometry("980x640")
        self.transient(root)
        ttk.Label(self, text="These files change. Nothing is written yet.", style="H.TLabel", padding=10).pack(anchor="w")
        bar = ttk.Frame(self, padding=10)
        bar.pack(side="bottom", fill="x")
        ttk.Label(bar, text="The old files are kept in %s" % backup, style="Dim.TLabel").pack(side="left")
        ttk.Button(bar, text="Write these changes", style="Accent.TButton", command=self.yes).pack(side="right")
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, padx=10)
        t = tk.Text(box, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="none", bd=0)
        sy, sx = ttk.Scrollbar(box, command=t.yview), ttk.Scrollbar(box, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sy.pack(side="right", fill="y")
        sx.pack(side="bottom", fill="x")
        t.pack(side="left", fill="both", expand=True)
        for tag, c in (("+", GOOD), ("-", BAD), ("h", ACCENT), ("w", WARN)):
            t.tag_configure(tag, foreground=c)
        for w in warnings:
            t.insert("end", "NOTE  %s\n" % w, "w")
        for e in entries:
            if e["state"] == "same":
                t.insert("end", "\n%s: no change\n" % e["name"])
                continue
            t.insert("end", "\n%s  (%s%s)\n" % (e["name"], "new file" if e["state"] == "new" else "changed", "" if e["words"] else ", +%d -%d lines" % (e["plus"], e["minus"])), "h")
            for ln in e["words"] or e["lines"]:
                t.insert("end", "  %s\n" % ln, ln[:1] if ln[:1] in "+-" and not e["words"] else None)
        t.config(state="disabled")
        self.grab_set()
        root.wait_window(self)

    def yes(self):
        self.ok = True
        self.destroy()


# ===================================================================================================== app
class App:
    def __init__(self, root, cli_args=None):
        self.root = root
        root.title(APP)
        root.geometry("1280x820")
        root.configure(bg=BG)
        self.runner = Runner(root)
        self.py = None
        self.undo = []
        self.cur = None
        self.filling = False
        self.support = MB.gsc_support()
        self.imgs = MB.images()
        self.style()
        self.load()
        self.build_ui()
        self.refresh_list()
        if self.data["modes"]:
            self.select(self.data["modes"][0]["id"])
        if cli_args is not None:
            want_mode = getattr(cli_args, "mode", None)
            cli_map = getattr(cli_args, "map_id", None)
            cli_game = getattr(cli_args, "game", None)
            if want_mode:
                wl = want_mode.strip().lower()
                hit = next((m["id"] for m in self.data["modes"] if str(m.get("id", "")).lower() == wl or str(m.get("name", "")).lower() == wl), None)
                if hit:
                    self.select(hit)
                    self.say("Selected mode '%s'%s." % (hit, " (map=%s)" % cli_map if cli_map else ""))
                else:
                    self.say("Unknown --mode '%s' (not found in Mode Maker)." % want_mode)
            elif cli_map or cli_game:
                self.say("Launcher context: map=%s game=%s" % (cli_map or "-", cli_game or "-"))
        self.runner.pump()
        threading.Thread(target=self._find_py, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ data
    def load(self):
        if not os.path.isfile(MB.DATA_JSON):
            try:
                MB.extract()
            except Exception as e:  # noqa: BLE001
                messagebox.showerror(APP, "No %s and it could not be made from the mod:\n%s" % (MB.DATA_JSON, e))
                raise SystemExit(1)
        self.data = MB.load_data()
        self.saved = self.sig()

    def sig(self):
        d = copy.deepcopy(self.data)
        d.pop("store", None)
        for m in d.get("modes") or []:
            m.pop("sets_dvars", None)
        return json.dumps(d, sort_keys=True)

    def changed(self):
        return self.sig() != self.saved

    def mode(self, mid=None):
        mid = mid or self.cur
        return next((m for m in self.data["modes"] if m["id"] == mid), None)

    def snapshot(self):
        self.undo.append(copy.deepcopy(self.data))
        self.undo = self.undo[-50:]

    def do_undo(self):
        if not self.undo:
            return
        self.data = self.undo.pop()
        self.refresh_list()
        if not self.mode():
            self.cur = self.data["modes"][0]["id"] if self.data["modes"] else None
        self.fill()

    def _find_py(self):
        # The window can close before the packaged Python probe finishes.
        # Only the existing main-thread queue pump may touch Tk.
        self.runner.q.put(("python", self._python_ready, find_py(True) or []))

    def _python_ready(self, command):
        self.py = command
        self.update_status()

    # ------------------------------------------------------------------ ui
    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10))
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("H.TLabel", font=("Segoe UI", 12, "bold"))
        s.configure("Big.TLabel", font=("Segoe UI", 18, "bold"))
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("Warn.TLabel", foreground=WARN)
        s.configure("Bad.TLabel", foreground=BAD)
        s.configure("Good.TLabel", foreground=GOOD)
        s.configure("TButton", background="#3a4056", foreground="white", padding=6)
        s.map("TButton", background=[("active", "#4b5370")])
        s.configure("Accent.TButton", background="#1f7a4b", foreground="white", font=("Segoe UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#279960")])
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.configure("TRadiobutton", background=BG, foreground=FG)
        s.configure("TNotebook", background=BG)
        s.configure("TNotebook.Tab", background=PANEL, foreground=FG, padding=(12, 5))
        s.map("TNotebook.Tab", background=[("selected", "#3a4056")])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
        s.configure("Treeview.Heading", background="#3a4056", foreground=FG)
        s.map("Treeview", background=[("selected", "#2f5f8a")])
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, background="#3a4056")
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG)

    def build_ui(self):
        top = ttk.Frame(self.root, padding=(12, 8))
        top.pack(fill="x")
        ttk.Label(top, text="BLACKWING MODE MAKER", style="Big.TLabel").pack(side="left")
        ttk.Label(top, text="   Modes on BO7's Zombies Select Match page. Nothing here touches a running game.",
                  style="Dim.TLabel").pack(side="left")
        # 12-25: the test switch can not be missed: red over the whole window while it is on
        self.sw_bar = tk.Frame(self.root, bg=PANEL)
        self.sw_bar.pack(fill="x")
        self.sw_txt = tk.Label(self.sw_bar, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 10, "bold"), anchor="w", padx=12, pady=5)
        self.sw_txt.pack(side="left", fill="x", expand=True)
        self.sw_btn = ttk.Button(self.sw_bar, text="Switch the test OFF", command=lambda: self.run_switch(["off"]))
        self.sw_state = None
        self.watch_switch()
        body = ttk.Frame(self.root, padding=(12, 0))
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="y")
        self.tree = ttk.Treeview(left, columns=("id", "st"), show="tree headings", height=24, selectmode="browse")
        self.tree.heading("#0", text="Mode")
        self.tree.heading("id", text="id")
        self.tree.heading("st", text="checks")
        self.tree.column("#0", width=200)
        self.tree.column("id", width=110)
        self.tree.column("st", width=90)
        self.tree.pack(fill="y", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree)
        self.tree.tag_configure("err", foreground=BAD)
        self.tree.tag_configure("warn", foreground=WARN)
        lb = ttk.Frame(left)
        lb.pack(fill="x", pady=6)
        ttk.Button(lb, text="New mode...", style="Accent.TButton", command=lambda: NewModeWizard(self)).pack(
            side="left")
        ttk.Button(lb, text="Remove", command=self.remove).pack(side="left", padx=4)
        ttk.Button(lb, text="Up", command=lambda: self.move(-1)).pack(side="left")
        ttk.Button(lb, text="Down", command=lambda: self.move(1)).pack(side="left", padx=4)

        self.nb = ttk.Notebook(body)
        self.nb.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.build_mode_tab()
        self.build_rules_tab()
        self.build_checks_tab()
        self.build_preview_tab()
        self.build_test_tab()
        self.build_log_tab()
        self.rs_tab = MRS.RuleSetsTab(self, self.nb)  # 12-01: last tab, the indices above stay the same

        bar = ttk.Frame(self.root, padding=(12, 8))
        bar.pack(fill="x")
        self.status = ttk.Label(bar, text="", style="Dim.TLabel")
        self.status.pack(side="left")
        ttk.Button(bar, text="Write / Export Target", style="Accent.TButton", command=lambda: self.run_build(True)).pack(
            side="right")
        ttk.Button(bar, text="Check (no write)", command=lambda: self.run_build(False)).pack(side="right", padx=6)
        ttk.Button(bar, text="Undo edit", command=self.do_undo).pack(side="right")
        # 12-01 Target: BO7 (as always) / BO3 = Put it in the game makes the BO3 pack in staging (tools\mode_bo3_export.py)
        self.target = K3.target_combo(bar, side="right", padx=(8, 2), tool="mode_maker")
        self.root.bind("<Control-z>", lambda e: self.do_undo())
        self.root.bind("<Control-s>", lambda e: self.run_build(True))

    def watch_switch(self):
        sw = MB.MC.test_switch(MB.KRONOS)
        now = (sw["on"], MB.MC.switch_words(sw))
        if now != self.sw_state:
            self.sw_state = now
            bg = "#a11d1d" if sw["on"] else PANEL
            self.sw_bar.config(bg=bg)
            self.sw_txt.config(text=now[1], bg=bg, fg="white" if sw["on"] else DIM)
            self.sw_btn.pack(side="right", padx=8, pady=3) if sw["on"] else self.sw_btn.pack_forget()
        self.root.after(1500, self.watch_switch)

    def release_ok(self):
        """may this leave the PC? A pack for another game or person never while the test switch is on"""
        held = MB.MC.release_problems("release", MB.KRONOS)
        if held:
            messagebox.showerror(APP, held[0].why + ".\n\n" + held[0].fix)
        return not held

    def problems(self):
        """every problem of the modes; a rule set on the Rule sets page counts, saved or not"""
        tab = getattr(self, "rs_tab", None)
        known = {r.get("id"): bool(r.get("ship")) for r in tab.data["rulesets"]} if tab else None
        out = list(MB.validate(self.data, self.support, known))
        try:
            import bw_maker_cli as _MC
            import mode_checks as _MCH
            for msg in _MC.registry_errors():
                out.append(_MCH.Problem("ERROR", None, msg, field="host_map_registry.json", why=msg, fix="Fix host_map_registry.json."))
        except Exception:  # noqa: BLE001
            pass
        return out

    def fix_one(self):
        """do the first fix that needs no thinking"""
        p = next((x for x in self.problems() if x[1] == self.cur and x.repair), None)
        if not p:
            return
        self.snapshot()
        if MB.repair(self.data, p):
            if not self.mode():
                self.cur = next((x["id"] for x in self.data["modes"] if x["id"] == p.repair.get("id")), self.data["modes"][0]["id"])
            self.refresh_list()
            self.fill()
            self.say("fixed: %s  (%s)" % (p.field, p.fix))

    def build_mode_tab(self):
        f = ttk.Frame(self.nb, padding=14)
        self.nb.add(f, text="Mode")
        self.v = {k: tk.StringVar() for k in ("name", "id", "image", "template")}
        self.v_plain = tk.BooleanVar()
        r = 0
        ttk.Label(f, text="Name (title on the card, 2-32 letters)").grid(row=r, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=self.v["name"], width=50).grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(f, text="Id (mode ref bw_zm_category_<id>)").grid(row=r, column=0, sticky="w", pady=4)
        self.id_entry = ttk.Entry(f, textvariable=self.v["id"], width=30)
        self.id_entry.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(f, text="Description (10-220 letters)").grid(row=r, column=0, sticky="nw", pady=4)
        self.desc = tk.Text(f, width=70, height=4, wrap="word", bg=PANEL, fg=FG, insertbackground=FG, bd=0,
                            font=("Segoe UI", 10))
        self.desc.grid(row=r, column=1, sticky="w")
        self.desc.bind("<<Modified>>", self.desc_changed)
        r += 1
        self.desc_n = ttk.Label(f, text="", style="Dim.TLabel")
        self.desc_n.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(f, text="Picture (mods\\blackwing_menu\\images)").grid(row=r, column=0, sticky="w", pady=4)
        ttk.Combobox(f, textvariable=self.v["image"], width=40,
                     values=["(default: blackwing_menu_banner)"] + self.imgs).grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(f, text="Cloned from BO7 mode").grid(row=r, column=0, sticky="w", pady=4)
        ttk.Combobox(f, textvariable=self.v["template"], width=40, state="readonly",
                     values=["%s  (%s)" % (k, v[0]) for k, v in MB.TEMPLATES.items()]).grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Checkbutton(f, text="Start from the PLAIN rules (normal speed, 2x XP, every mode switch off), then this "
                                "mode's own rules", variable=self.v_plain, command=self.form_changed).grid(
            row=r, column=1, sticky="w", pady=4)
        r += 1
        self.slots = ttk.Label(f, text="", style="Dim.TLabel")
        self.slots.grid(row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
        r += 1
        self.mode_probs = ttk.Label(f, text="", style="Warn.TLabel", wraplength=820, justify="left")
        self.mode_probs.grid(row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
        r += 1
        self.fix_btn = ttk.Button(f, text="Fix it", command=self.fix_one)
        self.fix_btn.grid(row=r, column=0, sticky="w", pady=6)
        for k in self.v:
            self.v[k].trace_add("write", lambda *a: self.form_changed())

    def build_rules_tab(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Rules")
        ttk.Label(f, text="Tick a rule to make this mode set it. Red = no GSC reads that dvar yet (it would do "
                          "nothing in the game).", style="Dim.TLabel", padding=(10, 6)).pack(anchor="w")
        self.rules_sf = ScrollFrame(f)
        self.rules_sf.pack(fill="both", expand=True)
        self.rule_w = {}
        cat = MB.catalogue(self.data)
        inner = self.rules_sf.inner
        r = 0
        for g in MB.RULE_GROUPS:
            rows = [x for x in cat.values() if x.get("group") == g]
            if not rows:
                continue
            ttk.Label(inner, text=g.upper(), style="H.TLabel").grid(row=r, column=0, columnspan=4, sticky="w",
                                                                   pady=(10, 2), padx=8)
            r += 1
            for rule in rows:
                use = tk.BooleanVar()
                val = tk.StringVar()
                cb = ttk.Checkbutton(inner, text=rule["label"], variable=use,
                                     command=lambda d=rule["dvar"]: self.rule_changed(d, toggled=True))
                cb.grid(row=r, column=0, sticky="w", padx=(16, 4))
                words = rule_words(rule)
                if words:
                    w = ttk.Combobox(inner, textvariable=val, values=words, width=26, state="readonly")
                    w.bind("<<ComboboxSelected>>", lambda e, d=rule["dvar"]: self.rule_changed(d))
                else:
                    w = ttk.Entry(inner, textvariable=val, width=14)
                    w.bind("<KeyRelease>", lambda e, d=rule["dvar"]: self.rule_changed(d))
                w.grid(row=r, column=1, sticky="w")
                rng = ""
                if rule.get("kind") in ("int", "float"):
                    rng = "%s..%s" % (rule["min"], rule["max"])
                ttk.Label(inner, text="%s  %s" % (rule["dvar"], rng), style="Dim.TLabel").grid(row=r, column=2,
                                                                                               sticky="w", padx=8)
                st = ttk.Label(inner, text="")
                st.grid(row=r, column=3, sticky="w")
                self.rule_w[rule["dvar"]] = (use, val, w, st, rule)
                r += 1

    def build_checks_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Checks")
        ttk.Button(f, text="Run the checks again (reads the GSC scripts again)", command=self.recheck).pack(anchor="w")
        self.chk = tk.Text(f, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="word", bd=0)
        self.chk.pack(fill="both", expand=True, pady=6)
        self.chk.tag_configure("ERROR", foreground=BAD)
        self.chk.tag_configure("WARN", foreground=WARN)
        self.chk.tag_configure("OK", foreground=GOOD)

    def build_preview_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Lua / GSC preview")
        ttk.Label(f, text="What Put it in the game puts in lua\\blackwing_native_modes_post.lua (between the MODE MAKER "
                          "markers) and the dvars scripts\\zm_blackwing_modemaker.gsc creates.",
                  style="Dim.TLabel").pack(anchor="w")
        self.prev = tk.Text(f, bg="#0d0f14", fg=FG, font=("Consolas", 9), wrap="none", bd=0)
        self.prev.pack(fill="both", expand=True, pady=6)
        self.nb.bind("<<NotebookTabChanged>>", self.tab_changed)

    def build_test_tab(self):
        f = ttk.Frame(self.nb, padding=14)
        self.nb.add(f, text="Test in BO7")
        ttk.Label(f, text="TEST IN BO7", style="H.TLabel").pack(anchor="w")
        ttk.Label(f, text="Makes the selected mode the default for the next match: start ANY Zombies match (Standard "
                          "is fine) and its rules are on. It stays on for every match until you turn it off. Your "
                          "edits are used even before Put it in the game, but the mod needs one Put it in the game first "
                          "(it installs zm_blackwing_modemaker.gsc). The game is never started or closed here.",
                  style="Dim.TLabel", wraplength=820, justify="left").pack(anchor="w", pady=6)
        bar = ttk.Frame(f)
        bar.pack(anchor="w", pady=6)
        self.test_btn = ttk.Button(bar, text="Test this mode in BO7", style="Accent.TButton", command=self.test_on)
        self.test_btn.pack(side="left")
        ttk.Button(bar, text="Turn the test OFF", command=lambda: self.run_switch(["off"])).pack(side="left", padx=6)
        ttk.Button(bar, text="Status", command=lambda: self.run_switch(["status"])).pack(side="left")
        self.test_out = tk.Text(f, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="word", bd=0, height=12)
        self.test_out.pack(fill="both", expand=True, pady=6)

    def build_log_tab(self):
        f = ttk.Frame(self.nb, padding=10)
        self.nb.add(f, text="Log")
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Button(top, text="Undo the last Put it in the game (restore its backup)", command=self.restore_backup).pack(
            side="left")
        self.log = tk.Text(f, bg="#0d0f14", fg=FG, font=("Consolas", 9), wrap="word", bd=0)
        self.log.pack(fill="both", expand=True, pady=6)
        self.log.tag_configure("PASS", foreground=GOOD)
        self.log.tag_configure("FAIL", foreground=BAD)

    # ------------------------------------------------------------------ list
    def probs_by_mode(self):
        out = {}
        for p in self.problems():
            out.setdefault(p[1], []).append((p[0], "%s: %s%s" % (p.field or "-", p.why, "\n        fix: " + p.fix if p.fix else ""), p))
        return out

    def refresh_list(self):
        probs = self.probs_by_mode()
        self.tree.delete(*self.tree.get_children())
        for m in self.data["modes"]:
            p = probs.get(m["id"], [])
            e = len([x for x in p if x[0] == "ERROR"])
            w = len(p) - e
            st = ("%d problem%s" % (e, "s" if e > 1 else "")) if e else (("%d note%s" % (w, "s" if w > 1 else ""))
                                                                          if w else "ok")
            self.tree.insert("", "end", iid=m["id"], text=m["name"], values=(m["id"], st),
                             tags=("err",) if e else (("warn",) if w else ()))
        if self.cur and self.tree.exists(self.cur):
            self.tree.selection_set(self.cur)
        self.update_status()

    def on_tree(self, e=None):
        sel = self.tree.selection()
        if sel and sel[0] != self.cur:
            self.select(sel[0])

    def select(self, mid):
        self.cur = mid
        if self.tree.exists(mid):
            self.tree.selection_set(mid)
            self.tree.see(mid)
        self.fill()

    def move(self, d):
        m = self.mode()
        if not m:
            return
        ms = self.data["modes"]
        i = ms.index(m)
        j = i + d
        if 0 <= j < len(ms):
            self.snapshot()
            ms[i], ms[j] = ms[j], ms[i]
            self.refresh_list()

    def remove(self):
        m = self.mode()
        if not m:
            return
        if m.get("made_by") != "mode_maker":
            messagebox.showinfo(APP, "'%s' came with the mod. Only modes made with the Mode Maker can be removed "
                                     "(edit this one instead)." % m["name"])
            return
        if not messagebox.askyesno(APP, "Remove the mode '%s'? (It leaves the game at the next Put it in the game.)"
                                        % m["name"]):
            return
        self.snapshot()
        self.data["modes"].remove(m)
        self.cur = self.data["modes"][0]["id"] if self.data["modes"] else None
        self.refresh_list()
        self.fill()

    # ------------------------------------------------------------------ form
    def fill(self):
        m = self.mode()
        if not m:
            return
        self.filling = True
        try:
            self.v["name"].set(m.get("name", ""))
            self.v["id"].set(m.get("id", ""))
            self.id_entry.configure(state="normal" if m.get("made_by") == "mode_maker" else "disabled")
            self.desc.delete("1.0", "end")
            self.desc.insert("1.0", m.get("description", ""))
            self.desc.edit_modified(False)
            self.v["image"].set(m.get("image") or "(default: blackwing_menu_banner)")
            t = m.get("template") or "sat_zm_category_classic"
            self.v["template"].set("%s  (%s)" % (t, MB.TEMPLATES.get(t, ("?",))[0]))
            self.v_plain.set(bool(m.get("plain")))
            self.slots.config(text="Select Match mode index %s, map rows %s..%s   made by: %s" % (
                m.get("index"), m.get("row_base"), (m.get("row_base") or 0) + MB.ROWS_PER_MODE - 1, m.get("made_by", "?")))
            self.fill_rules()
        finally:
            self.filling = False
        self.show_mode_probs()
        if self.nb.index("current") == 3:
            self.fill_preview()

    def fill_rules(self):
        m = self.mode()
        rules = m.get("rules") or {}
        plain = self.data.get("plain_rules") or {}
        for d, (use, val, w, st, rule) in self.rule_w.items():
            on = d in rules
            use.set(on)
            v = rules.get(d, plain.get(d, rule.get("default", "0")) if m.get("plain") else rule.get("default", "0"))
            words = rule_words(rule)
            if words:
                match = [x for x in words if word_value(x) == str(v)]
                val.set(match[0] if match else str(v))
            else:
                val.set(str(v))
            w.configure(state=("readonly" if words else "normal") if on else "disabled")
            self.rule_status(d)

    def rule_status(self, d):
        use, val, w, st, rule = self.rule_w[d]
        m = self.mode()
        if rule.get("label_only"):
            txt, sty = "label only", "Dim.TLabel"
        elif d not in self.support:
            txt, sty = "GSC CAN'T DO IT YET", "Bad.TLabel"
        else:
            txt, sty = "GSC: " + ", ".join(f.replace("zm_blackwing_", "").replace(".gsc", "")
                                           for f in self.support[d][:2]), "Dim.TLabel"
        if use.get():
            e = MB.check_value(rule, word_value(val.get()))
            if e:
                txt, sty = "BAD VALUE: " + e, "Bad.TLabel"
            elif m:                                      # a good value that can not work in this mode
                p = next((x for x in self.mode_problem_cache(m) if x.field == d), None)
                if p:
                    txt, sty = p.why + ("  ->  " + p.fix if p.fix else ""), "Bad.TLabel" if p[0] == "ERROR" else "Warn.TLabel"
        elif m and m.get("plain") and d in (self.data.get("plain_rules") or {}):
            txt += "   (plain base: %s)" % self.data["plain_rules"][d]
        st.config(text=txt, style=sty)

    def mode_problem_cache(self, m):
        """the rule problems of one mode, worked out once per change"""
        key = json.dumps([m.get("id"), m.get("rules"), m.get("template"), m.get("plain")], sort_keys=True)
        if getattr(self, "_mpc", (None, None))[0] != key:
            self._mpc = (key, [p for p in self.problems() if p[1] == m.get("id")])
        return self._mpc[1]

    def rule_changed(self, d, toggled=False):
        if self.filling:
            return
        m = self.mode()
        use, val, w, st, rule = self.rule_w[d]
        self.snapshot()
        rules = dict(m.get("rules") or {})
        if use.get():
            rules[d] = word_value(val.get())
        else:
            rules.pop(d, None)
        m["rules"] = rules
        words = rule_words(rule)
        w.configure(state=("readonly" if words else "normal") if use.get() else "disabled")
        for k in self.rule_w:                            # one rule can make another one wrong
            self.rule_status(k)
        self.after_edit()

    def desc_changed(self, e=None):
        if not self.desc.edit_modified():
            return
        self.desc.edit_modified(False)
        self.form_changed()

    def form_changed(self):
        if self.filling:
            return
        m = self.mode()
        if not m:
            return
        self.snapshot()
        m["name"] = self.v["name"].get()
        if m.get("made_by") == "mode_maker":
            new_id = self.v["id"].get().strip()
            if new_id != m["id"] and new_id and not any(x["id"] == new_id for x in self.data["modes"]):
                if self.tree.exists(m["id"]):
                    self.tree.delete(m["id"])
                if (m.get("rules") or {}).get("bw_game_mode") == m["id"]:
                    m["rules"]["bw_game_mode"] = new_id
                m["id"] = new_id
                self.cur = new_id
        m["description"] = self.desc.get("1.0", "end").strip()
        img = self.v["image"].get().strip()
        m["image"] = "" if img.startswith("(default") else img
        m["template"] = self.v["template"].get().split("  ")[0].strip()
        if bool(m.get("plain")) != self.v_plain.get():
            m["plain"] = self.v_plain.get()
            self.filling = True
            try:
                self.fill_rules()
            finally:
                self.filling = False
        self.after_edit()

    def after_edit(self):
        m = self.mode()
        self.desc_n.config(text="%d / 220 letters" % len((m or {}).get("description", "").strip()))
        self.refresh_list()
        self.show_mode_probs()

    def show_mode_probs(self):
        m = self.mode()
        if not m:
            return
        p = self.probs_by_mode().get(m["id"], [])
        self.desc_n.config(text="%d / 220 letters" % len(m.get("description", "").strip()))
        fix = next((x[2] for x in p if x[2].repair), None)
        self.fix_btn.config(text="Fix it: %s" % (fix.fix or fix.field)[:70] if fix else "Nothing to fix by itself", state="normal" if fix else "disabled")
        self.mode_probs.config(text="\n".join("%s  %s" % x[:2] for x in p) or "No problems.",
                               style="Bad.TLabel" if any(x[0] == "ERROR" for x in p) else
                               ("Warn.TLabel" if p else "Good.TLabel"))

    def tab_changed(self, e=None):
        i = self.nb.index("current")
        if i == 2:
            self.fill_checks()
        elif i == 3:
            self.fill_preview()

    def recheck(self):
        self.support = MB.gsc_support()
        self.imgs = MB.images()
        self.refresh_list()
        self.fill_checks()
        self.fill()

    def fill_checks(self):
        self.chk.delete("1.0", "end")
        probs = self.problems()
        if not probs:
            self.chk.insert("end", "All %d modes pass every check.\n" % len(self.data["modes"]), "OK")
        for p in probs:
            self.chk.insert("end", "%-5s %s\n      field  %s\n      why    %s\n%s\n" % (p[0], p[1], p.field or "-", p.why, "      fix    %s\n" % p.fix if p.fix else ""), p[0])
        self.chk.insert("end", "\nGSC support: %d bw_ dvars are read by the scripts in %s.\n"
                        % (len(self.support), MB.SCRIPTS))

    def fill_preview(self):
        self.prev.delete("1.0", "end")
        try:
            self.prev.insert("end", MB.gen_block(self.data))
            self.prev.insert("end", "\n\n-- zm_blackwing_modemaker.gsc creates these dvars (name | off value):\n")
            for k, v in MB.gsc_dvars(self.data):
                self.prev.insert("end", "--   %s | %s\n" % (k, v))
        except Exception as e:  # noqa: BLE001
            self.prev.insert("end", "cannot generate yet: %s" % e)

    # ------------------------------------------------------------------ run
    def say(self, text):
        self.status.config(text=text)

    def update_status(self):
        parts = ["%d modes" % len(self.data["modes"])]
        parts.append("UNSAVED CHANGES (Put it in the game)" if self.changed() else "saved")
        if self.py is None:
            parts.append("(looking for Python with lupa for the checks...)")
        elif not self.py:
            parts.append("Python with lupa NOT found: the checks cannot run")
        self.status.config(text="   ".join(parts), style="Warn.TLabel" if self.changed() else "Dim.TLabel")

    def write_bo3(self):
        """Target BO3: tools\\mode_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\modes (the modes on screen +
        the saved rule sets). Nothing in the BO7 mod or any BO3 map / mod is touched."""
        self.nb.select(5)
        self.log.delete("1.0", "end")
        self.say("BO3 target: writing the Black Ops III mode pack ...")

        def line(t):
            self.log.insert("end", t + "\n")
            self.log.see("end")

        def done(rc, res):
            ok, msg = K3.done_text("modes", rc, res)
            self.say(msg)
            messagebox.showinfo(APP, msg) if ok else messagebox.showwarning(APP, msg)
        K3.run_export_async(self.root, "mode_bo3_export.py", ["--data", self.write_work()], line, done)

    def write_work(self):
        os.makedirs(CACHE, exist_ok=True)
        d = copy.deepcopy(self.data)
        with open(WORK_JSON, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=2, ensure_ascii=False)
        return WORK_JSON

    def log_line(self, ln):
        tag = "PASS" if ln.startswith("PASS") else ("FAIL" if ln.startswith(("FAIL", "STOPPED")) else None)
        if not ln.startswith("RESULT "):
            self.log.insert("end", ln + "\n", tag)
            self.log.see("end")

    def run_build(self, apply):
        try:
            target = GT.key_of(self.target.get())
        except ValueError as exc:
            messagebox.showerror(APP, str(exc))
            return
        if apply and target != "bo7" and not self.release_ok():
            return
        if self.target.get() != "BO7" and GT.is_other(self.target.get()):
            # Cross-game exporters are staging-only and consume this in-memory draft.
            return GT.gui_export(self.root, "mode_maker", target, log=lambda line: self.say(line), app=APP,
                                 data=copy.deepcopy(self.data))
        if apply and target == "bo3":
            return self.write_bo3()
        if not self.py:
            messagebox.showerror(APP, "The checks need a Python with lupa (py -3.12). It was not found on this PC."
                                 if self.py is not None else "Still looking for Python - try again in a moment.")
            return
        errs = [p for p in self.problems() if p[0] == "ERROR"]
        if errs:
            self.nb.select(2)
            self.fill_checks()
            messagebox.showerror(APP, "Fix these first:\n\n" + "\n".join("%s, %s: %s\n    fix: %s" % (p[1], p.field, p.why, p.fix or "see Checks") for p in errs[:8]))
            return
        if self.rs_tab.changed() and not messagebox.askyesno(APP, "The Rule sets page has changes you did not save. They would not go along.\n\nGo on without them?"):
            return
        self.nb.select(5)
        self.log.delete("1.0", "end")
        cmd = self.py + [os.path.join(HERE, "mode_build.py"), "build", "--stage", STAGE, "--data", self.write_work()]
        if apply == "write":                             # step 2: the changes were shown and agreed to
            cmd.append("--apply")
        self.say("checking..." if apply != "write" else "checking + writing...")

        def done(code, lines):
            res = {}
            for ln in lines:
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
            self.show_diff(res)
            if res.get("ok") and apply is True:          # step 1 of a write: show exactly what changes, then ask
                n = len(res.get("would_change") or [])
                if not n:
                    messagebox.showinfo(APP, "Nothing to write: the game has exactly these modes already.")
                elif DiffDialog(self.root, res.get("diff") or [], res.get("warnings") or [], MB.BACKUP_ROOT).ok:
                    self.root.after(50, lambda: self.run_build("write"))
            elif res.get("ok") and apply:
                self.data = MB.load_data()
                self.saved = self.sig()
                self.support = MB.gsc_support()
                self.refresh_list()
                self.fill()
                messagebox.showinfo(APP, "Written to the mod: %d file(s) changed.%s\n\nThe game picks it up at its "
                                         "next start." % (len(res.get("changed") or []),
                                                          ("\nBackup: %s" % res["backup"]) if res.get("backup") else ""))
            elif res.get("ok"):
                messagebox.showinfo(APP, "All checks passed. %d file(s) would change." % len(res.get("would_change")
                                                                                           or []))
            else:
                messagebox.showerror(APP, "Checks failed - nothing was written.\n\n" +
                                     "\n".join((res.get("errors") or ["see the Log tab"])[:8]))
            self.update_status()

        self.runner.start(cmd, self.log_line, done)

    def show_diff(self, res):
        for ln in MB.MD.report(res.get("diff") or []):
            self.log.insert("end", ln + "\n")
        self.log.see("end")

    def run_switch(self, args):
        py = self.py or find_py(False) or [sys.executable]
        cmd = py + [os.path.join(HERE, "modetest_switch.py")] + args
        self.test_out.delete("1.0", "end")

        def done(code, lines):
            self.test_out.insert("end", "\n".join(lines) + "\n")
            self.sw_state = None                         # the red bar follows at once

        self.runner.start(cmd, None, done)

    def test_on(self):
        m = self.mode()
        if not m:
            return
        errs = [p for p in self.problems() if p[0] == "ERROR" and p[1] == m["id"]]
        if errs:
            messagebox.showerror(APP, "Fix this mode first:\n\n" + "\n".join(p[2] for p in errs))
            return
        self.run_switch(["on", "--mode", m["id"], "--data", self.write_work()])

    def restore_backup(self):
        if not messagebox.askyesno(APP, "Put back the files from the newest Mode Maker backup in %s?"
                                   % MB.BACKUP_ROOT):
            return
        try:
            bdir, n = MB.restore_last()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not restore: %s" % e)
            return
        if not bdir:
            messagebox.showinfo(APP, "No Mode Maker backup found in %s." % MB.BACKUP_ROOT)
            return
        self.data = MB.load_data()
        self.saved = self.sig()
        self.refresh_list()
        self.fill()
        messagebox.showinfo(APP, "Restored %d file(s) from %s." % (n, bdir))

    def on_close(self):
        if self.rs_tab.changed() and not messagebox.askyesno(APP, "Rule sets have changes that are not saved "
                                                                 "(Rule sets > Save rule sets). Close anyway?"):
            return
        if self.changed() and not messagebox.askyesno(APP, "You have changes that are not written to the mod. "
                                                           "Close anyway (they are lost)?"):
            return
        self.root.destroy()


def main(argv=None):
    import bw_maker_cli as _MC
    args, _rest = _MC.parse_maker_args(argv)
    if args.headless_export:
        sys.exit(_MC.headless_mode_export(host_map_id=args.map_id, game=args.game, mode=args.mode))
    root = tk.Tk()
    app = App(root, cli_args=args)
    if os.environ.pop("BW_IMPORT_MODE_DIALOG", "") == "1":
        app.nb.select(app.rs_tab.tab)
        root.after_idle(app.rs_tab.import_game_mode)
    if os.environ.get("BW_MODEMAKER_AUTOCLOSE"):  # tests: open, build the window, close
        root.after(int(float(os.environ["BW_MODEMAKER_AUTOCLOSE"]) * 1000), root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
