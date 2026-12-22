"""Blackwing Test Everything (12-01) - one window that tests everything we made: offline checks + in-game runs, one
report (D:\\zm_bo7_logs\\testall_<date>\\report.html). Engine: tools\\test_everything_core.py (built on the Auto
Tester: tools\\auto_tester_core.py, bo7_test_runner.py, overnight_tester.py, the checkers).

Buttons: Run selected / Run all / Offline only / Overnight (run all, flaky retried once) / In-game dry run / STOP.
WATCH (off by default, remembered): after a build or install (maker Save & Build, gsc_bundle install, make_startroom
build, map_pick install, files changing under kronos\\mods) a TARGETED test is queued and run as soon as the safety
gate allows (owner idle >= 120 s, BO7 closed, no prompt, landscape, no remote session) - never interrupts the owner.

    py -3.12 tools\\test_everything.pyw              the window
    py -3.12 tools\\test_everything.pyw --selftest   build the window, close it, exit 0 (tool start check)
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
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_everything_core as T  # noqa: E402

APP = "Blackwing Test Everything"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
COL = {T.GREEN: "#4ade80", T.YELLOW: "#fbbf24", T.RED: "#f87171", T.SKIP: "#9aa5b8", "run": "#38bdf8"}
DOT = "\u25cf"


class App:
    def __init__(self, root, start_watch=True):
        self.root = root
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1400x860")
        try:
            root.iconbitmap(os.path.join(HERE, "test_everything.ico"))
        except tk.TclError:
            pass
        self.q = queue.Queue()
        self.thread = None
        self.stop = threading.Event()
        self.report = None
        self.watcher = None
        self.vars = {}
        self._build()
        root.after(150, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        if start_watch and T.load_state().get("watch"):
            self.watch_var.set(True)
            self.toggle_watch()

    # ------------------------------------------------------------------ layout
    def _btn(self, parent, text, cmd, bg):
        return tk.Button(parent, text=text, command=cmd, bg=bg, fg="white", activebackground=bg, bd=0, padx=10,
                         pady=5, font=("Segoe UI", 10, "bold"))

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
        tk.Label(top, text="   offline checks + in-game runs, one report.  In-game: only when you have been idle "
                           "2 min, BO7 in front, never over other apps.  STOP = red button or hold Esc 2 s.",
                 bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(side="left")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        left = tk.Frame(body, bg=PANEL, width=360)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        for group, title in (("offline", "OFFLINE (no game)"), ("ingame", "IN-GAME (BO7)")):
            tk.Label(left, text=title, bg=PANEL, fg=ACCENT, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=10,
                                                                                               pady=(10, 2))
            for sid, g, stitle, _fn in T.SUITES:
                if g != group:
                    continue
                v = tk.BooleanVar(value=(group == "offline"))
                self.vars[sid] = v
                tk.Checkbutton(left, text=stitle, variable=v, bg=PANEL, fg=FG, selectcolor="#111827",
                               activebackground=PANEL, activeforeground=FG, anchor="w",
                               font=("Segoe UI", 10)).pack(fill="x", padx=14)
        bt = tk.Frame(left, bg=PANEL)
        bt.pack(fill="x", padx=10, pady=10)
        rows = [("Run selected", self.run_selected, "#2563eb"), ("Run all", self.run_all, "#7c3aed"),
                ("Offline only", self.run_offline, "#0f766e"), ("Overnight + group chat", self.run_overnight,
                                                                  "#9333ea"),
                ("In-game dry run", self.run_dry, "#475569"), ("STOP", self.do_stop, "#dc2626"),
                ("Open report", self.open_report, "#334155")]
        for i, (t, c, col) in enumerate(rows):
            self._btn(bt, t, c, col).grid(row=i // 2, column=i % 2, sticky="ew", padx=3, pady=3)
        bt.columnconfigure(0, weight=1)
        bt.columnconfigure(1, weight=1)
        wf = tk.Frame(left, bg=PANEL)
        wf.pack(fill="x", padx=10, pady=(4, 2))
        self.watch_var = tk.BooleanVar(value=False)
        tk.Checkbutton(wf, text="WATCH: test automatically after builds / installs", variable=self.watch_var,
                       command=self.toggle_watch, bg=PANEL, fg="#fde68a", selectcolor="#111827",
                       activebackground=PANEL, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.gate_lbl = tk.Label(wf, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 9), wraplength=330, justify="left")
        self.gate_lbl.pack(anchor="w")
        tk.Label(left, text="Queue (data\\test_everything\\queue.json)", bg=PANEL, fg=DIM,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=10)
        self.qlist = tk.Listbox(left, bg="#111827", fg=FG, height=8, bd=0, font=("Consolas", 9))
        self.qlist.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.summary = tk.Label(right, text="Nothing run yet.", bg=BG, fg=FG, font=("Segoe UI", 12, "bold"),
                                anchor="w")
        self.summary.pack(fill="x")
        self.tree = ttk.Treeview(right, columns=("status", "detail"), height=16)
        self.tree.heading("#0", text="suite / item")
        self.tree.heading("status", text="status")
        self.tree.heading("detail", text="detail")
        self.tree.column("#0", width=330)
        self.tree.column("status", width=80, anchor="center")
        self.tree.column("detail", width=600)
        for k, c in COL.items():
            self.tree.tag_configure(k, foreground=c)
        self.tree.pack(fill="both", expand=True, pady=(4, 6))
        self.log = tk.Text(right, height=12, bg="#111827", fg=FG, bd=0, font=("Consolas", 9), wrap="none")
        self.log.pack(fill="both", expand=False)
        self.refresh_queue()

    # ------------------------------------------------------------------ actions
    def say(self, text):
        self.q.put(("log", text))

    def busy(self):
        if self.thread and self.thread.is_alive():
            messagebox.showinfo(APP, "A run is going on. Press STOP first.")
            return True
        if self.watcher and self.watcher.busy.is_set():
            messagebox.showinfo(APP, "WATCH is running a queued test right now. Wait or turn WATCH off.")
            return True
        return False

    def _start(self, ids, overnight=False, dry=False):
        if self.busy() or not ids:
            return
        ing = [i for i in ids if i in T.INGAME_IDS]
        if ing and not dry and not messagebox.askyesno(
                APP, "In-game items drive BO7 (%s).\n\nThey wait until you have been idle 2 min, BO7 must be closed, "
                     "test mode is ON only during each run and OFF after (checked).%s\n\nGo?" % (", ".join(ing), (
                         "\n\nAt the end a plain report (works / needs fixing) goes into the group chat file."
                         if overnight else ""))):
            return
        self.stop.clear()
        self.tree.delete(*self.tree.get_children())
        self.summary.config(text="Running %d suite(s)%s..." % (len(ids), " (overnight)" if overnight else ""),
                            fg=COL["run"])
        self.thread = threading.Thread(target=self._worker, args=(ids, overnight, dry, bool(ing and not dry)), daemon=True)
        self.thread.start()

    def _worker(self, ids, overnight, dry, allow_live=False):
        try:
            rep = T.run_suites(ids, log=self.say, overnight=overnight, dry_ingame=dry, stop=self.stop,
                               on_item=lambda s: self.q.put(("suite", s)), allow_live=allow_live)
            self.q.put(("done", rep))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", "RUN FAILED: %s" % e))
            self.q.put(("done", None))

    def selected(self):
        return [sid for sid, *_ in T.SUITES if self.vars[sid].get()]

    def run_selected(self):
        self._start(self.selected())

    def run_all(self):
        self._start(T.OFFLINE_IDS + T.INGAME_IDS)

    def run_offline(self):
        self._start(list(T.OFFLINE_IDS))

    def run_overnight(self):
        self._start(T.OFFLINE_IDS + T.INGAME_IDS, overnight=True)

    def run_dry(self):
        self._start(list(T.INGAME_IDS), dry=True)

    def do_stop(self):
        self.stop.set()  # the core links this flag to the Auto Tester Safety of the running item
        if self.watcher:
            self.watcher.stop.set()
            self.watch_var.set(False)
            T.save_state(watch=False)
        self.say("STOP pressed: the run stops at the next check (Auto Tester: also hold Esc 2 s)")

    def open_report(self):
        p = (self.report or {}).get("folder")
        path = os.path.join(p, "report.html") if p else None
        if not path or not os.path.isfile(path):
            import datetime
            path = os.path.join(T.load_config().get("logs_root"), "testall_%s" % datetime.date.today().strftime(
                "%Y%m%d"), "report.html")
        if not os.path.isfile(path):
            messagebox.showinfo(APP, "No report yet today. Reports: %s\\testall_<date>\\report.html" %
                                T.load_config().get("logs_root"))
            return
        os.startfile(path)

    def toggle_watch(self):
        on = bool(self.watch_var.get())
        T.save_state(watch=on)
        if on:
            if not self.watcher or not (self.watcher.thread and self.watcher.thread.is_alive()):
                self.watcher = T.Watcher(log=self.say, on_report=lambda r: self.q.put(("done", r)),
                                         blocked=lambda: bool(self.thread and self.thread.is_alive()))
                self.watcher.start()
        elif self.watcher:
            self.watcher.halt()
            self.watcher = None
            self.say("WATCH off")

    def refresh_queue(self):
        self.qlist.delete(0, "end")
        for it in T.read_queue()["items"][-40:][::-1]:
            res = it.get("result") or {}
            self.qlist.insert("end", "%-8s %-9s %-14s %s %s" % (it.get("state"), it["kind"], it.get("target", "")[:14],
                                                               ",".join(it.get("ids") or [])[:20],
                                                               (res.get("status") or "").upper()))

    # ------------------------------------------------------------------ events
    def poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.log.insert("end", str(data) + "\n")
                    self.log.see("end")
                elif kind == "suite":
                    self.add_suite(data)
                elif kind == "done":
                    self.finish(data)
        except queue.Empty:
            pass
        self._tick = getattr(self, "_tick", 0) + 1
        if self._tick % 20 == 0:
            self.refresh_queue()
            if self.watch_var.get():
                try:
                    ok, why = T.gate_status()
                    self.gate_lbl.config(text=("gate OPEN: " if ok else "gate closed: ") + why[:160],
                                         fg=COL[T.GREEN] if ok else DIM)
                except Exception as e:  # noqa: BLE001
                    self.gate_lbl.config(text="gate: %s" % e)
            else:
                self.gate_lbl.config(text="WATCH is off (remembered).")
        self.root.after(150, self.poll)

    def add_suite(self, s):
        node = self.tree.insert("", "end", text="%s %s" % (DOT, s["title"]), values=(
            s["status"].upper(), T.counts_text(s["items"])), tags=(s["status"],), open=s["status"] == T.RED)
        for i in sorted(s["items"], key=lambda x: T.RANK[x["status"]]):
            self.tree.insert(node, "end", text="%s %s" % (DOT, i["name"]), values=(i["status"].upper(), i["detail"]),
                             tags=(i["status"],))

    def finish(self, rep):
        if not rep:
            self.summary.config(text="Run failed (see the log).", fg=COL[T.RED])
            return
        self.report = rep
        if not self.tree.get_children():
            for s in rep.get("suites", []):
                self.add_suite(s)
        n = {}
        for s in rep.get("suites", []):
            for i in s["items"]:
                n[i["status"]] = n.get(i["status"], 0) + 1
        st = rep.get("status", T.SKIP)
        self.summary.config(text="%s  -  %s  -  %s%s" % (
            st.upper(), ", ".join("%d %s" % (n[k], k) for k in (T.GREEN, T.YELLOW, T.RED, T.SKIP) if n.get(k)),
            os.path.join(rep["folder"], "report.html"), "  (stopped)" if rep.get("stopped") else ""),
            fg=COL.get(st, FG))
        self.refresh_queue()

    def on_close(self):
        if self.thread and self.thread.is_alive():
            if not messagebox.askyesno(APP, "A run is going on. Stop it and close?"):
                return
            self.stop.set()
        if self.watcher:
            self.watcher.halt()  # the remembered state stays as it is
        self.root.destroy()


def main(argv):
    root = tk.Tk()
    if "--selftest" in argv:
        App(root, start_watch=False)
        root.update()
        root.destroy()
        print("selftest OK")
        return 0
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
