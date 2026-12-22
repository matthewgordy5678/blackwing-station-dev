"""Blackwing Universal Converter - one window over the UCE pipeline (maps, conversion, presets, verification).

What it shows
  Every map the pipeline knows, with the verdict the independent verifier gave it, how many required checks it
  passed, how many assets were substituted and how many dependencies are still unresolved.
  The linker line above the list is the truth: if the owner's approval file is missing or expired, the gate
  says CLOSED and the tool will still convert offline -- the linker tier is what the gate governs, not this window.

What it does (all through tools\\bw_convert.py and tools\\bw_uce.py -- the same code the agent uses)
  Convert             runs the offline pipeline (preflight -> ... -> verify) for the selected map(s), one after the other
  Batch convert       converts several maps in sequence, each with its own resumable checkpoint
  Verify all          re-runs the independent verification for every map with a finished conversion
  Presets             shows Original / Quality / Balanced / Performance / Ultra and writes the candidate files
  Collision report, Health table, Readiness (the page the pipeline generated), Preview (the floor plan the solid
  step drew), Work folder (staged\\uce_v1_1213\\<map>)

It never installs, never arms a collision package, never launches BO7 and never edits the live _own tree.
Tkinter only (Python standard library).
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - tried again at the end of this file
        pass
import json
import os
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import bw_port_ui as P  # noqa: E402
from bw_port_ui import Head  # noqa: E402
import bw_ui as U  # noqa: E402

APP = "Blackwing Universal Converter"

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


def python():
    """the Python that runs the pipeline; an EXE is not one"""
    if getattr(sys, 'frozen', False):
        import bw_paths
        return bw_paths.python312_candidates()[0]
    return [sys.executable]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP)
        self.geometry("1180x%d" % min(780, self.winfo_screenheight() - 90))
        self.minsize(940, 620)
        self.configure(bg=U.BG)
        self._bw_framed = True                      # it draws its own page head
        self._job = None
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    def close(self):
        if getattr(self, "_bw_job", False) and U.dialog(
                self, "Still working", "A conversion or check is still running. Close anyway? The step that runs now goes on for a moment without this window, "
                "the rest is not done. Finished steps are kept.", (("no", "Keep working", "primary"), ("yes", "Close", "danger")), icon="warning", cancel="no") != "yes":
            return
        self.destroy()

    # ---------------------------------------------------------------- ui
    def _build(self):
        self.head = self._bw_bar = Head(self, "Universal Converter", "Converts whole maps on this PC and lets a second program check the result. "
                                        "Nothing goes into the game.")
        self.head.pack(fill="x")
        body = tk.Frame(self, bg=U.BG)
        body.pack(fill="both", expand=True, padx=26, pady=(10, 16))
        side = tk.Frame(body, bg=U.BG, width=292)
        side.pack(side="right", fill="y", padx=(16, 0))
        side.pack_propagate(False)
        left = tk.Frame(body, bg=U.BG)
        left.pack(side="left", fill="both", expand=True)

        L = U.look_of(self)
        info = tk.Frame(left, bg=U.BG)
        info.pack(fill="x", pady=(0, 6))
        self.disk = tk.Label(info, bg=U.BG, fg=U.DIM, font=L.font(9))
        self.disk.pack(side="right")
        self.gate = tk.Label(info, bg=U.BG, fg=U.DIM, font=L.font(9), anchor="w")
        self.gate.pack(side="left", fill="x", expand=True)

        split = tk.Frame(left, bg=U.BG)
        split.pack(fill="both", expand=True)
        split.columnconfigure(0, weight=1)
        split.rowconfigure(0, weight=3, uniform="a")
        split.rowconfigure(2, weight=2, uniform="a")
        box = tk.Frame(split, bg=U.FIELD, highlightthickness=1, highlightbackground=U.FIELD_LINE)
        box.grid(row=0, column=0, sticky="nsew")
        cols = (("map", "Map", 130), ("state", "State", 156), ("verdict", "Verdict", 126), ("checks", "Checks", 62),
                ("subs", "Swapped", 70), ("unres", "Missing", 66), ("preview", "Plan", 46))
        self.tree = ttk.Treeview(box, columns=[c[0] for c in cols], show="headings", height=4)
        for c, words, w in cols:
            self.tree.heading(c, text=words, anchor="w")
            self.tree.column(c, width=w, minwidth=40, anchor="w", stretch=c in ("map", "state", "verdict"))
        bar = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.tree.identify_row(e.y) and self.open_preview())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._picked())
        for k in ("good", "warn", "bad"):
            self.tree.tag_configure(k, foreground=P.COL[k])
        self.none = tk.Label(box, bg=U.FIELD, fg=U.DIM, font=L.font(11), justify="center", wraplength=460,
                             text="No converted maps yet.\n\nA map shows up here once the pipeline has made its floor plan. "
                                  "\"Convert every map\" starts with all maps you exported from BO3.")
        self.verdict = P.Verdict(split)
        self.verdict.grid(row=1, column=0, sticky="ew", pady=(8, 4))
        self.out = self.log = P.Out(split, "Log", "What the converter does, line by line.", height=4)
        self.out.grid(row=2, column=0, sticky="nsew")

        self.hero = U.Hero(side, "Convert", "", self.convert_selected)
        self.hero.pack(fill="x", pady=(0, 12))
        one = U.Panel(side, "This map", pad=16)
        one.pack(fill="x", pady=(0, 12))
        self.need_map = self._buttons(one.inside, (("Floor plan", self.open_preview), ("Work folder", self.open_work),
                                                   ("Presets", self.presets), ("Collision report", self.collision_report)))
        self.batch_b = U.Button(one.inside, text="Convert as a batch", kind="neutral", command=self.batch)       # one run with one report over all of them
        self.batch_b.grid(row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=3)
        every = U.Panel(side, "All maps", pad=16)
        every.pack(fill="x")
        U.Button(every.inside, text="Convert every map", kind="soft", command=self.batch_all).pack(fill="x", padx=2, pady=(0, 6))
        rest = tk.Frame(every.inside, bg=U.CARD)
        rest.pack(fill="x")
        self._buttons(rest, (("Verify all", self.verify_all), ("Health table", self.health_table),
                             ("Readiness page", self.open_readiness), ("Refresh", self.refresh)))
        self.pic = tk.Canvas(side, bg=U.BG, highlightthickness=0, bd=0, height=1, cursor="hand2")
        self.pic.pack(fill="both", expand=True, pady=(12, 0))
        self.pic.bind("<Configure>", lambda e: self._plan())
        self.pic.bind("<Button-1>", lambda e: self.pic.find_all() and self.open_preview())

    @staticmethod
    def _buttons(parent, rows):
        out = []
        for i, (text, cmd) in enumerate(rows):
            b = U.Button(parent, text=text, kind="neutral", command=cmd, padx=4)
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=3)
            out.append(b)
        for c in (0, 1):
            parent.columnconfigure(c, weight=1, uniform="b")
        return out

    # ------------------------------------------------------------ helpers
    def say(self, *a):
        line = ' '.join(str(x) for x in a)
        self.out.say(time.strftime('%H:%M:%S ') + line, P.Out.kind(line))

    def selected(self):
        return [self.tree.item(i, "values")[0] for i in self.tree.selection()] or \
               ([self.tree.item(self.tree.focus(), "values")[0]] if self.tree.focus() else [])

    def _picked(self):
        sel, busy = self.selected(), getattr(self, "_bw_job", False)
        self.hero.set("Working ..." if busy else "Convert" if len(sel) < 2 else "Convert %d maps" % len(sel),
                      "the log shows every step" if busy else "click a map in the list first" if not sel else
                      sel[0] if len(sel) == 1 else "one after the other", bool(sel) and not busy)
        for b in (*self.need_map, self.batch_b):
            b.configure(state="normal" if sel else "disabled")
        self.batch_b.configure(text="Convert as a batch" if len(sel) < 2 else "Convert %d as a batch" % len(sel))
        self._plan()

    def _plan(self):
        """the floor plan of the selected map in the free corner, when there is one and room for it"""
        c, sel = self.pic, self.selected()
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        p = os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', sel[0] + '.png') if sel else ''
        if h < 90 or not os.path.isfile(p):
            return
        try:
            im = tk.PhotoImage(master=self, file=p)
        except tk.TclError:
            return
        n = max(1, -(-im.width() // w), -(-im.height() // h))
        c.im = im.subsample(n, n)
        c.create_image(w // 2, 0, image=c.im, anchor="n")

    def _need(self):
        sel = self.selected()
        if not sel:
            self.verdict.show("warn", "Select a map first", "Click one in the list.")
        return sel

    def run_cli(self, argv, done=None, what="Working", more=()):
        """argv (and then more, one after the other) beside the window; their lines go into the log"""
        todo = [argv, *more]

        def work(say):
            bad = 0
            for a in todo:
                say(time.strftime('%H:%M:%S ') + '$ ' + ' '.join(a), "dim")
                p = subprocess.Popen(a, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                                     env=dict(os.environ, PYTHONPATH=HERE, PYTHONIOENCODING='utf-8'), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                self._job = p
                for line in p.stdout:
                    line = line.rstrip()
                    say(time.strftime('%H:%M:%S ') + line, P.Out.kind(line))
                p.wait()
                say(time.strftime('%H:%M:%S ') + '[exit %s]' % p.returncode, "bad" if p.returncode else "dim")
                bad += bool(p.returncode)
            return bad

        def end(bad, err):
            if err is not None:
                self.verdict.show("bad", what + ": could not start", str(err))
                self.out.say("ERROR " + str(err))
            elif bad:
                self.verdict.show("bad", what + ": not finished", "The log says why." if len(todo) == 1 else
                                  "%d of %d ended with an error. The log says why." % (bad, len(todo)))
            else:
                self.verdict.show("good", what + ": done", "Checked offline only, not in the game.")
                if done:
                    done()
            self.refresh()
            self.update_idletasks()
            self.out.see("end")
        if not P.run(self, work, end):
            self.verdict.show("run", "A job is already running", "Wait until it is done, then start the next one.")
            return False
        self.verdict.show("run", what, "The log shows every step. You can keep using the window.")
        self._picked()
        return True

    # ------------------------------------------------------------- state
    def refresh(self):
        ok, note = gate_state()
        note = str(note)
        if ok:
            note = 'until ' + note[:16].replace('T', ' ')
        self.gate.config(text='Linker gate: %s   %s' % ('OPEN' if ok else 'CLOSED', note), fg=(U.GOOD if ok else U.WARN))
        try:
            where = os.path.relpath(WORK, PROJECT)
        except ValueError:                          # another drive
            where = WORK
        free = disk_free(WORK)
        self.disk.config(text='%s   %s' % (where, '%.1f GB free' % free if free is not None else ''))
        data = _j(PREVIEWS, {}) or {}
        rows = {r['map']: r for r in data.get('maps') or []}
        keep = set(self.selected())
        self.tree.delete(*self.tree.get_children())
        for m in sorted(rows):
            r = rows[m]
            v = str(r.get('verdict') or '-')
            i = self.tree.insert("", "end", iid=m, values=(
                m, r.get('state') or '', v, r.get('required_checks') or '-',
                r.get('substitutes') if r.get('substitutes') is not None else '-',
                r.get('unresolved') if r.get('unresolved') is not None else '-',
                'yes' if r.get('preview') else ''),
                tags=("bad" if v.startswith("FAIL") else "warn" if "WARN" in v else "good" if v.startswith("PASS") else "",))
            if m in keep:
                self.tree.selection_add(i)
        if rows:
            self.none.place_forget()
        else:
            self.none.place(relx=.5, rely=.55, anchor="center")
        self._picked()

    # ------------------------------------------------------------ actions
    def verify_all(self):
        names = [self.tree.item(i, 'values')[0] for i in self.tree.get_children()]
        todo = [n for n in names if _j(os.path.join(WORK, n, 'checkpoint.json'), {})]
        if not todo:
            self.verdict.show("warn", "Nothing to verify", "No map in the list has a finished conversion yet.")
            return
        jobs = [python() + [os.path.join(HERE, 'bw_uce.py'), 'verify', n] for n in todo]
        self.run_cli(jobs[0], what="Verify %d map%s" % (len(todo), "s"[:len(todo) != 1]), more=jobs[1:])

    def convert_selected(self):
        sel = self._need()
        if not sel:
            return
        jobs = [python() + [os.path.join(HERE, 'bw_convert.py'), 'run', '--type', 'map', '--map', m] for m in sel]
        self.run_cli(jobs[0], what="Convert " + ", ".join(sel), more=jobs[1:])

    def batch(self):
        sel = self.selected()
        if not sel:
            return self.batch_all()
        self.run_cli(python() + [os.path.join(HERE, 'bw_convert.py'), 'batch', '--maps', ','.join(sel)], what="Batch: " + ", ".join(sel))

    def batch_all(self):
        if U.dialog(self, "Convert every map", "Convert every map you exported from BO3? This can take hours. "
                      "Finished steps are kept: the next run goes on from there.",
                      (("yes", "Start", "primary"), ("no", "Not now", "neutral")), icon="question", cancel="no") != "yes":
            return
        self.run_cli(python() + [os.path.join(HERE, 'bw_convert.py'), 'batch'], what="Batch: every exported map")

    def presets(self):
        sel = self._need()
        if not sel:
            return
        m = sel[0]
        self.run_cli(python() + [os.path.join(HERE, 'bw_uce_presets.py'), m, '--write'], done=lambda: self._preset_report(m), what="Presets for " + m)

    def _preset_report(self, m):
        d = os.path.join(WORK, m, 'candidates')
        if os.path.isdir(d):
            files = sorted(os.listdir(d))
            self.verdict.show("good", "%d preset files written for %s" % (len(files), m), "Quality, Balanced, Performance and Ultra. "
                              "They are candidates: the map itself did not change.")
            self.out.say("Preset candidates in " + d + "\n" + '\n'.join("  " + f for f in files), "info")

    def collision_report(self):
        """Treads, floor guard and the per-point walk test for the selected map, from its own plan."""
        sel = self._need()
        if sel:
            self.run_cli(python() + [os.path.join(HERE, 'bw_collision_auto.py'), sel[0], '--write'], what="Collision report for " + sel[0])

    def health_table(self):
        """Every map in one table: verdict, checks, waypoints standing, treads, FPS state, deps."""
        self.run_cli(python() + [os.path.join(HERE, 'bw_map_health.py'),
                                 '--json', os.path.join(WORK, 'map_health.json'),
                                 '--markdown', os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', 'MAP_HEALTH.md')], what="Health table")

    def open_readiness(self):
        self._open(os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', 'READINESS.html'))

    def open_preview(self):
        sel = self._need()
        if sel:
            self._open(os.path.join(PROJECT, 'staged', 'uce_v1_1213', 'previews', sel[0] + '.png'))

    def open_work(self):
        sel = self._need()
        if sel:
            self._open(os.path.join(WORK, sel[0]))

    def _open(self, path):
        if not os.path.exists(path):
            return self.verdict.show("warn", "Not there yet: " + os.path.basename(path), path)
        if os.name == 'nt':
            os.startfile(path)      # noqa: S606 - the user asked to open their own file
        else:
            subprocess.Popen(['xdg-open', path])


if __name__ == '__main__':
    os.environ.pop("BW_UI", None)       # --classic: this window is only there in the new look
    U.install()
    app = App()
    U.watch_bo7(app, app.head)
    app.mainloop()
