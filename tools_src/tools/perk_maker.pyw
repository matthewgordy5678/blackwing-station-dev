"""Blackwing Perk / Augment Maker (was: Augments Maker, Perk Maker) - make and edit Blackwing Station PERKS, AMMO MODS and FIELD UPGRADES for
BO7 (Kronos) without commands or code. Double-click the desktop shortcut "Blackwing Perk - Augment Maker"
(or: py -3 perk_maker.pyw). main pc helper PERK MAKER, 11-29. Ammo mods / field upgrades: tools\\items_ui.py + items_gen.py.

What it edits (see tools\\perks_gen.py for the details):
  data\\perks\\perks.json            our perks (name, description, colour, price, era, effect, level values, icon symbol)
  data\\research\\perks_*.json       the 9 research slots of each perk
Save & Build (tools\\perk_build.py, run with py -3.12) writes the game files from those, makes the icons, rebuilds the
research Lua and the perk-test tables, runs every check (Lua, GSC compile, no literal zero) and copies only when all pass,
after a backup to <backups>\\<MMDD_HHMM>_perkmaker\\. It never starts or touches the game.
Tkinter only (Python standard library).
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
import csv
import datetime
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import colorchooser, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
import bw_put_in_game  # noqa: E402,F401  the menu "In the game" with undo
sys.path.insert(0, HERE)
import perks_gen as G  # noqa: E402
import items_gen as IG  # noqa: E402
import items_ui  # noqa: E402
import game_targets as GT  # noqa: E402

APP = "Blackwing Perk / Augment Maker"
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingPerkMaker")
STAGE = os.path.join(CACHE, "stage")
# 12-01 TARGET BO3 (claude-bo3-perks): "BO3" sends 1. Check / 2. Put it in the game to perk_bo3_gen.py (a Black Ops III perk
# pack in BO3_OUT, never into a BO3 mod); "BO7" is the build as it always was
BO3_OUT = os.environ.get("BW_BO3_PERKS_OUT") or r"D:\zm_bo7_staging\bo3_perks"
BO3_TOOLS = os.environ.get("BW_BO3_TOOLS") or r"D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130"
THUMBS = os.path.join(CACHE, "thumbs")
PREVIEW = os.path.join(CACHE, "preview")
EXPORT_DIR = os.path.join(G.PERKS_DIR, "export")
PY312_CANDIDATES = bw_paths.python312_candidates(include_configured=False)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"


def kind_label(k):
    return "%d. %s" % (k, G.KINDS[k]["short"])


def kind_from_label(s):
    m = re.match(r"^(\d+)\.", s or "")
    return int(m.group(1)) if m else None


EFFECT_KEYS = list(G.EFFECTS)


def effect_label(e):
    return G.EFFECTS[e]["plain"] if e in G.EFFECTS else e


def effect_from_label(s):
    for k, v in G.EFFECTS.items():
        if v["plain"] == s:
            return k
    return s


def fnum(s, default=None):
    try:
        return float(str(s).strip().replace("%", ""))
    except (TypeError, ValueError):
        return default


def nice(v):
    if v is None:
        return ""
    v = float(v)
    return ("%d" % v) if v == int(v) else ("%g" % v)


# ===================================================================================================== helpers
class Runner:
    """runs a command in a thread; lines go to a queue the window drains"""

    def __init__(self, app):
        self.app = app
        self.q = queue.Queue()
        self.busy = False
        self.pump_after = None
        app.root.bind("<Destroy>", self._cancel_pump, add="+")

    def start(self, cmd, on_line, on_done, cwd=HERE):
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return False
        self.busy = True

        def work():
            lines = []
            try:
                p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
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

    def post(self, fn, *args):
        """run fn on the window's thread (worker threads must not touch Tk)"""
        self.q.put(("call", fn, args))

    def pump(self):
        try:
            if not self.app.root.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            while True:
                what, fn, arg = self.q.get_nowait()
                if what == "done":
                    self.busy = False
                if fn:
                    try:
                        fn(*arg) if what in ("done", "call") else fn(arg)
                    except Exception as e:  # noqa: BLE001
                        print("callback error", e)
        except queue.Empty:
            pass
        try:
            if self.app.root.winfo_exists():
                self.pump_after = self.app.root.after(100, self.pump)
        except tk.TclError:
            self.pump_after = None

    def _cancel_pump(self, event=None):
        if event is not None and event.widget is not self.app.root:
            return
        if self.pump_after is not None:
            try:
                self.app.root.after_cancel(self.pump_after)
            except tk.TclError:
                pass
            self.pump_after = None


def find_py312():
    """a Python that has lupa + Pillow (the checks and the icons need them)"""
    cands = list(PY312_CANDIDATES)
    try:
        out = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=20, creationflags=NOWIN).stdout
        for ln in out.splitlines():
            m = re.search(r"([A-Za-z]:\\.*python\.exe)", ln)
            if m:
                cands.append([m.group(1)])
    except (OSError, subprocess.SubprocessError):
        pass
    for c in cands:
        if len(c) == 1 and not os.path.isfile(c[0]):
            continue
        try:
            r = subprocess.run(c + ["-c", "import lupa, PIL"], capture_output=True, timeout=30, creationflags=NOWIN)
            if r.returncode == 0:
                return c
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def load_png(path, size=None):
    """a Tk PhotoImage from a PNG, shrunk by whole steps to about <size> px"""
    if not path or not os.path.isfile(path):
        return None
    try:
        im = tk.PhotoImage(file=path)
    except tk.TclError:
        return None
    if size:
        w = im.width()
        if w > size:
            im = im.subsample(max(1, round(w / size)))
        elif w * 2 <= size:
            im = im.zoom(max(1, size // w))
    return im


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


# ===================================================================================================== symbol picker
class SymbolPicker(tk.Toplevel):
    """a grid of every symbol picture; calls on_pick(name)"""

    def __init__(self, app, title, on_pick, allow_auto=False):
        super().__init__(app.root)
        self.app, self.on_pick = app, on_pick
        self.title(title)
        self.configure(bg=BG)
        self.geometry("760x560")
        self.transient(app.root)
        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=8)
        ttk.Label(top, text="Find a picture:").pack(side="left")
        self.qv = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.qv, width=30)
        e.pack(side="left", padx=6)
        e.focus_set()
        if allow_auto:
            ttk.Button(top, text="Automatic (picture of the effect)", command=lambda: self.pick(None)).pack(side="right")
        self.sf = ScrollFrame(self)
        self.sf.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.imgs = {}
        self.qv.trace_add("write", lambda *a: self.fill())
        self.app.ensure_thumbs(self.fill)
        self.fill()

    def fill(self):
        for w in self.sf.inner.winfo_children():
            w.destroy()
        q = self.qv.get().strip().lower()
        names = [n for n in self.app.symbols if q in n]
        if not self.app.symbols:
            ttk.Label(self.sf.inner, text="Loading the pictures... (the first time takes about a minute)").grid()
            return
        cols = 9
        for i, n in enumerate(names):
            im = self.imgs.get(n) or load_png(os.path.join(THUMBS, n + ".png"))
            if im is not None:
                self.imgs[n] = im
            b = tk.Button(self.sf.inner, text=n, image=im, compound="top", width=72, bg=PANEL, fg=FG, activebackground=ACCENT,
                          relief="flat", font=("Segoe UI", 8), command=lambda n=n: self.pick(n))
            b.grid(row=i // cols, column=i % cols, padx=2, pady=2)

    def pick(self, n):
        self.on_pick(n)
        self.destroy()


# ===================================================================================================== wizard
class NewPerkWizard(tk.Toplevel):
    STEPS = ["Name", "What it does", "Strength", "Colour + icon", "Research slots", "Price + era", "Review"]

    def __init__(self, app, start=None):
        super().__init__(app.root)
        self.app = app
        self.title("NEW PERK - step by step")
        self.configure(bg=BG)
        self.geometry("900x660")
        self.transient(app.root)
        if start is None:
            p = G.new_perk_defaults(app.data, "New Perk", 2)
            p["desc"] = ""
            self.research = {"perk_id": p["id"], "idx": p["idx"], "name": p["name"], "copy_of": None, "base_kind": 2,
                             "source": "perk maker " + datetime.date.today().isoformat(), "slots": G.research_template(2)}
            self.slots_touched = False
        else:
            p, r = start
            self.research = r
            self.slots_touched = True
        p.setdefault("icon_symbol", G.KIND_SYMBOL.get(int(p["kind"]), "sparkles"))
        self.p = p
        self.step = 0
        self.preview_img = None
        self.preview_after = None
        head = ttk.Frame(self)
        head.pack(fill="x", padx=14, pady=(12, 4))
        self.step_lbl = ttk.Label(head, text="", style="Head.TLabel")
        self.step_lbl.pack(side="left")
        self.dots = ttk.Label(head, text="", style="Dim.TLabel")
        self.dots.pack(side="right")
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True, padx=14, pady=6)
        nav = ttk.Frame(self)
        nav.pack(fill="x", padx=14, pady=(4, 12))
        self.msg = ttk.Label(nav, text="", style="Warn.TLabel", wraplength=560)
        self.msg.pack(side="left")
        self.next_b = ttk.Button(nav, text="Next  >", command=self.next, style="Accent.TButton")
        self.next_b.pack(side="right")
        self.back_b = ttk.Button(nav, text="<  Back", command=self.back)
        self.back_b.pack(side="right", padx=6)
        ttk.Button(nav, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.show()

    # ---- steps
    def clear(self):
        for w in self.body.winfo_children():
            w.destroy()

    def show(self):
        self.clear()
        self.msg.configure(text="")
        self.step_lbl.configure(text="Step %d of %d: %s" % (self.step + 1, len(self.STEPS), self.STEPS[self.step]))
        self.dots.configure(text="  ".join(("[%s]" if i == self.step else "%s") % s for i, s in enumerate(self.STEPS)))
        self.back_b.configure(state="normal" if self.step else "disabled")
        self.next_b.configure(text="Next  >" if self.step < len(self.STEPS) - 1 else "Add the perk")
        getattr(self, "s%d" % self.step)()

    def back(self):
        if self.step:
            self.step -= 1
            self.show()

    def next(self):
        err = self.validate_step()
        if err:
            self.msg.configure(text=err)
            return
        if self.step < len(self.STEPS) - 1:
            self.step += 1
            self.show()
        else:
            self.finish(build=False)

    def validate_step(self):
        p = self.p
        if self.step == 0:
            if not p["name"].strip():
                return "Give the perk a name."
            if not p["desc"].strip():
                return "Write one line that says what it does (players see it)."
            for lvl, m in G.validate_perk(p, self.app.data["perks"], self.app.stock, self.app.research):
                if "name" in m and lvl == "WARN":
                    if not messagebox.askyesno(APP, m + "\n\nKeep this name anyway?", parent=self):
                        return "Pick another name."
        if self.step == 2:
            v, msg = G.level_check(p["kind"], p["value"], p.get("levels"))
            if v == "FAIL":
                return "Strength: " + msg
        if self.step == 4:
            errs = [m for lvl, n, m in G.slot_problems(p["kind"], self.research["slots"]) if lvl == "ERROR"]
            if errs:
                return errs[0]
        return None

    def s0(self):
        b = self.body
        ttk.Label(b, text="What is the perk called?", style="Big.TLabel").pack(anchor="w")
        nv = tk.StringVar(value=self.p["name"] if self.p["name"] != "New Perk" else "")
        e = ttk.Entry(b, textvariable=nv, width=40, font=("Segoe UI", 13))
        e.pack(anchor="w", pady=(4, 14))
        e.focus_set()
        ttk.Label(b, text="One line that says what it does (players see this):", style="Big.TLabel").pack(anchor="w")
        dv = tk.StringVar(value=self.p["desc"])
        ttk.Entry(b, textvariable=dv, width=90).pack(anchor="w", pady=(4, 6))
        ttk.Label(b, text="Example: \"each kill restores 15 health\". Keep it short and plain.", style="Dim.TLabel").pack(anchor="w")
        warn = ttk.Label(b, text="", style="Warn.TLabel", wraplength=800)
        warn.pack(anchor="w", pady=10)

        def upd(*a):
            self.p["name"] = nv.get()
            self.p["desc"] = dv.get()
            self.p["id"] = self.app.unique_id(nv.get())
            self.p["tag"] = (nv.get().split() or ["NEW"])[0].upper()[:6]
            self.research["name"] = nv.get()
            self.research["perk_id"] = self.p["id"]
            ws = [m for lvl, m in G.validate_perk(self.p, self.app.data["perks"], self.app.stock, self.app.research)
                  if "name" in m]
            warn.configure(text="\n".join(ws) or ("id in the game: " + self.p["id"] if nv.get().strip() else ""))
        nv.trace_add("write", upd)
        dv.trace_add("write", upd)
        upd()

    def s1(self):
        b = self.body
        ttk.Label(b, text="What does it do? Pick one:", style="Big.TLabel").pack(anchor="w", pady=(0, 6))
        kv = tk.IntVar(value=int(self.p["kind"]))
        sf = ScrollFrame(b)
        sf.pack(fill="both", expand=True)

        def pick():
            k = kv.get()
            if k != int(self.p["kind"]):
                self.p["kind"] = k
                self.p.pop("levels", None)
                kk = G.KINDS[k]
                self.p["value"] = float(kk.get("presets", (1, 1, 1))[1]) if kk["mode"] in ("pct", "int") else 1.0
                self.p["icon_symbol"] = G.KIND_SYMBOL.get(k, self.p.get("icon_symbol") or "sparkles")
                self.research["base_kind"] = k
                if not self.slots_touched:
                    self.research["slots"] = G.research_template(k)
        for k in sorted(G.KINDS):
            kk = G.KINDS[k]
            f = ttk.Frame(sf.inner, style="Card.TFrame")
            f.pack(fill="x", pady=2)
            ttk.Radiobutton(f, text=kind_label(k), variable=kv, value=k, command=pick, style="Card.TRadiobutton").pack(anchor="w")
            note = "   (requested effect)" if kk.get("requested") else ""
            if kk.get("custom"):
                note = "   (your own option \u2014 saved as a request; a coder must build it before it works in game)"
            ttk.Label(f, text="     e.g. " + kk["example"] + note, style="CardDim.TLabel").pack(anchor="w")
        # UCE-1213: the owner asked to add a custom option from here instead of leaving the wizard. The button
        # adds the option to THIS list at once, saves it as an effect request, and marks it honestly: a coder
        # still has to build the kind in zm_blackwing_perks.gsc before a perk using it does anything in game.
        row = ttk.Frame(b)
        row.pack(fill="x", pady=4)
        ttk.Button(row, text="\uff0b Add your own option\u2026", command=self.own_option_form).pack(side="left")
        ttk.Label(row, text="  it joins the list above and is saved as an effect request", style="Dim.TLabel").pack(side="left")

    def own_option_form(self):
        """Add your own effect type from inside the wizard: it joins 'What it does' and is saved as a request."""
        w = tk.Toplevel(self)
        w.title("Add your own option")
        w.configure(bg=BG)
        w.transient(self)
        w.geometry("680x470")
        f = ttk.Frame(w)
        f.pack(fill="both", expand=True, padx=14, pady=12)
        ttk.Label(f, text="What is it called? (plain words, e.g. 'Freeze on hit')").pack(anchor="w")
        nv = tk.StringVar()
        ttk.Entry(f, textvariable=nv, width=60).pack(anchor="w", pady=(2, 10))
        ttk.Label(f, text="When does it happen, and what does it do? (trigger + effect)").pack(anchor="w")
        tx = tk.Text(f, height=5, bg=PANEL, fg=FG, insertbackground=FG, wrap="word")
        tx.pack(fill="x", pady=(2, 10))
        ttk.Label(f, text="An example perk that would use it:").pack(anchor="w")
        ev = tk.StringVar()
        ttk.Entry(f, textvariable=ev, width=80).pack(anchor="w", pady=(2, 10))
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(0, 10))
        ttk.Label(row, text="Strength is counted in:").pack(side="left")
        unit = tk.StringVar(value="%")
        ttk.Combobox(row, textvariable=unit, values=("%", "points", "health", "seconds", "rounds", "on/off"),
                     width=12, state="readonly").pack(side="left", padx=6)
        ttk.Label(f, text="Saved to data\\perk_requests.json. It is listed as YOUR OPTION and marked 'needs a coder' "
                          "until the kind exists in zm_blackwing_perks.gsc - the wizard will not pretend otherwise.",
                  style="Dim.TLabel", wraplength=620).pack(anchor="w", pady=(0, 8))

        def save():
            name = nv.get().strip()
            what = tx.get("1.0", "end").strip()
            if not name or not what:
                messagebox.showinfo(APP, "Give it a name and say what it does.", parent=w)
                return
            d = G.load_requests()
            reqs = d.setdefault("requests", [])
            n = len(reqs) + 1
            kind = max([int(k) for k in G.KINDS if str(k).isdigit()] + [20]) + 1
            unit_v = unit.get().strip()
            mode = "pct" if unit_v == "%" else ("none" if unit_v == "on/off" else "int")
            presets = [0.1, 0.2, 0.3] if mode == "pct" else [1, 2, 3]     # percent is kept as a part of 1
            reqs.append({"id": "req_%03d" % n, "name": name, "what": what, "example": ev.get().strip(),
                         "asked_by": "owner", "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                         "status": "open", "kind": kind, "short": name, "mode": mode, "unit": unit_v,
                         "presets": presets, "origin": "added from the New Perk wizard"})
            G.save_requests(d)
            G.KINDS[kind] = dict(short=name, mode=mode, unit=unit_v, total=None, example=what,
                                 presets=tuple(presets), flat=None, requested=True, custom=True)
            self.p["kind"] = kind
            self.research["base_kind"] = kind
            self.research["gsc_effect"] = what
            if hasattr(self.app, "req_list") and self.app.req_list.winfo_exists():
                self.app.fill_req()
            w.destroy()
            self.app.say("Your option '%s' added as kind %d (saved to %s)" % (name, kind, G.REQUESTS_JSON))
            self.p.pop("levels", None)
            self.p["value"] = 1.0 if mode == "none" else float(presets[1])
            self.show()

        ttk.Button(f, text="Add it to the list", style="Accent.TButton", command=save).pack(anchor="e")

    def s2(self):
        b = self.body
        k = int(self.p["kind"])
        kk = G.KINDS[k]
        ttk.Label(b, text="How strong is it? (%s)" % kk["short"], style="Big.TLabel").pack(anchor="w")
        if kk["mode"] == "none":
            ttk.Label(b, text="This effect has no strength: each time it is bought it gives a free random perk.").pack(anchor="w", pady=10)
            return
        if kk["mode"] == "level":
            ttk.Label(b, text="The game makes this effect stronger with each level (Lv.1 = 1, Lv.6 = 6). You can make it weaker or stronger:",
                      style="Dim.TLabel", wraplength=820).pack(anchor="w")
        mode = tk.StringVar(value="custom" if self.p.get("levels") else "normal")
        if not self.p.get("levels") and kk["mode"] in ("pct", "int"):
            pres = kk.get("presets", ())
            for name, v in zip(("weak", "normal", "strong"), pres):
                if abs(float(self.p["value"]) - v) < 1e-9:
                    mode.set(name)
        row = ttk.Frame(b)
        row.pack(anchor="w", pady=10)
        grid = ttk.Frame(b)
        grid.pack(anchor="w", pady=6)
        ents = []
        for i in range(6):
            ttk.Label(grid, text="Lv.%d" % (i + 1)).grid(row=0, column=i, padx=8)
            v = tk.StringVar()
            e = ttk.Entry(grid, textvariable=v, width=9, justify="center")
            e.grid(row=1, column=i, padx=8)
            ents.append((v, e))
        unit = ttk.Label(b, text="", style="Dim.TLabel")
        unit.pack(anchor="w")
        check = ttk.Label(b, text="", style="Good.TLabel", font=("Segoe UI", 12, "bold"))
        check.pack(anchor="w", pady=10)
        lock = {"busy": False}

        def show_vals():
            vals = G.level_values(k, self.p["value"], self.p.get("levels"))
            lock["busy"] = True
            for i, (v, e) in enumerate(ents):
                txt = nice(vals[i] * 100) if kk["mode"] == "pct" else nice(vals[i])
                if self.p.get("levels") and kk["mode"] == "pct":
                    txt = nice(self.p["levels"][i] * 100)
                elif self.p.get("levels"):
                    txt = nice(self.p["levels"][i])
                v.set(txt)
                e.configure(state="normal" if mode.get() == "custom" else "readonly")
            lock["busy"] = False
            unit.configure(text=("numbers are percent (10 = 10%%) - %s" % kk["unit"]) if kk["mode"] == "pct" else kk["unit"])
            verdict, msg = G.level_check(k, self.p["value"], self.p.get("levels"))
            check.configure(text="%s  %s" % ({"PASS": "OK:", "STEP": "Careful:", "FLAT": "Careful:", "FAIL": "Problem:"}[verdict], msg),
                            style={"PASS": "Good.TLabel", "FAIL": "Bad.TLabel"}.get(verdict, "Warn.TLabel"))

        def set_mode():
            m = mode.get()
            if m == "custom":
                if not self.p.get("levels"):
                    self.p["levels"] = [float(x) for x in G.level_values(k, self.p["value"])]
            else:
                self.p.pop("levels", None)
                if kk["mode"] in ("pct", "int"):
                    pres = dict(zip(("weak", "normal", "strong"), kk.get("presets", (1, 1, 1))))
                    self.p["value"] = float(pres[m])
                else:
                    self.p["value"] = 1.0
                    if G.LEVEL_PRESETS.get(m):
                        self.p["levels"] = list(G.LEVEL_PRESETS[m])
            show_vals()

        def typed(*a):
            if lock["busy"] or mode.get() != "custom":
                return
            vals = []
            for v, e in ents:
                x = fnum(v.get())
                if x is None:
                    check.configure(text="Problem: type a number in every level", style="Bad.TLabel")
                    return
                vals.append(x / 100.0 if kk["mode"] == "pct" else x)
            self.p["levels"] = vals
            self.p["value"] = vals[0]
            verdict, msg = G.level_check(k, self.p["value"], vals)
            check.configure(text="%s  %s" % ({"PASS": "OK:", "STEP": "Careful:", "FLAT": "Careful:", "FAIL": "Problem:"}[verdict], msg),
                            style={"PASS": "Good.TLabel", "FAIL": "Bad.TLabel"}.get(verdict, "Warn.TLabel"))
        for v, e in ents:
            v.trace_add("write", typed)
        for name in ("weak", "normal", "strong", "custom"):
            ttk.Radiobutton(row, text={"custom": "my own Lv.1-6 numbers"}.get(name, name), value=name, variable=mode,
                            command=set_mode).pack(side="left", padx=10)
        show_vals()

    def s3(self):
        b = self.body
        ttk.Label(b, text="Colour and picture", style="Big.TLabel").pack(anchor="w")
        row = ttk.Frame(b)
        row.pack(fill="x", pady=8)
        left = ttk.Frame(row)
        left.pack(side="left", anchor="n")
        self.swatch = tk.Label(left, text="   colour   ", bg="#" + self.p["rgb"], width=16, height=2)
        self.swatch.pack(anchor="w", pady=4)
        ttk.Button(left, text="Pick colour...", command=self.pick_colour).pack(anchor="w")
        ttk.Label(left, text="").pack()
        self.sym_lbl = ttk.Label(left, text="Picture: " + self.p.get("icon_symbol", ""))
        self.sym_lbl.pack(anchor="w", pady=4)
        ttk.Button(left, text="Pick picture...", command=lambda: SymbolPicker(self.app, "Pick the perk's picture", self.set_symbol)).pack(anchor="w")
        right = ttk.Frame(row)
        right.pack(side="left", padx=40)
        self.prev = tk.Label(right, text="drawing the preview...", bg=BG, fg=DIM, width=34, height=16)
        self.prev.pack()
        ttk.Label(right, text="This is the Augments-page icon. A small copy becomes the menu / HUD badge.", style="Dim.TLabel").pack()
        self.make_preview()

    def pick_colour(self):
        c = colorchooser.askcolor(color="#" + self.p["rgb"], parent=self)
        if c and c[1]:
            self.p["rgb"] = c[1].lstrip("#").lower()
            self.swatch.configure(bg="#" + self.p["rgb"])
            self.make_preview()

    def set_symbol(self, n):
        if n:
            self.p["icon_symbol"] = n
            self.sym_lbl.configure(text="Picture: " + n)
            self.make_preview()

    def make_preview(self):
        out = os.path.join(PREVIEW, "wiz_%d.png" % int(time.time() * 1000))

        def done(path):
            if not self.winfo_exists() or self.step != 3:
                return
            im = load_png(path)
            if im is not None:
                self.preview_img = im
                self.prev.configure(image=im, text="", width=im.width(), height=im.height())
        self.app.icon_preview(self.p["icon_symbol"], self.p["rgb"], out, done)

    def s4(self):
        b = self.body
        top = ttk.Frame(b)
        top.pack(fill="x")
        ttk.Label(top, text="Research: the 9 slots players unlock on the Augments page", style="Big.TLabel").pack(side="left")

        def refill():
            self.research["slots"] = G.research_template(self.p["kind"])
            self.slots_touched = False
            self.show()
        ttk.Button(top, text="Fill from the template again", command=refill).pack(side="right")
        ttk.Label(b, text="Already filled with effects that work on this kind of perk. Change anything you like.",
                  style="Dim.TLabel").pack(anchor="w")
        grid = ttk.Frame(b)
        grid.pack(fill="both", expand=True, pady=6)
        probs = ttk.Label(b, text="", style="Warn.TLabel", wraplength=850, justify="left")
        probs.pack(anchor="w")

        def upd_probs():
            ps = G.slot_problems(self.p["kind"], self.research["slots"])
            probs.configure(text="\n".join(("PROBLEM: " if l == "ERROR" else "note: ") + m for l, n, m in ps) or "All 9 slots do something on this perk.",
                            style="Bad.TLabel" if any(l == "ERROR" for l, n, m in ps) else ("Warn.TLabel" if ps else "Good.TLabel"))
        for i, s in enumerate(sorted(self.research["slots"], key=lambda x: x["slot"])):
            f = ttk.LabelFrame(grid, text="Slot %d - %s" % (s["slot"], "EXTRA" if s["slot"] == 9 else s["kind"].upper()))
            f.grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky="nsew")
            grid.columnconfigure(i % 3, weight=1)
            nv = tk.StringVar(value=s["name"])
            ttk.Entry(f, textvariable=nv, width=24).pack(fill="x", padx=4, pady=2)
            if s["slot"] == 9:
                ttk.Label(f, text="Extra Slot: equip a 2nd Minor", style="Dim.TLabel").pack(anchor="w", padx=4)
            else:
                ev = tk.StringVar(value=effect_label(s["gsc_effect"]))
                cb = ttk.Combobox(f, textvariable=ev, values=[effect_label(e) for e in EFFECT_KEYS if e != "extra_minor_slot"],
                                  state="readonly", width=30)
                cb.pack(fill="x", padx=4, pady=2)
                vv = tk.StringVar(value=nice(s["value"]))
                r = ttk.Frame(f)
                r.pack(fill="x", padx=4)
                ttk.Label(r, text="value").pack(side="left")
                ttk.Entry(r, textvariable=vv, width=8).pack(side="left", padx=4)

                def ch(*a, s=s, ev=ev, vv=vv):
                    s["gsc_effect"] = effect_from_label(ev.get())
                    s["value"] = fnum(vv.get(), 0)
                    s["value"] = int(s["value"]) if s["value"] == int(s["value"]) else s["value"]
                    s["effect"] = G.slot_text(s["gsc_effect"], s["value"])
                    s["needs_gsc"] = s["gsc_effect"] in G.GSC_SPEC
                    if s["needs_gsc"]:
                        s["gsc_spec"] = G.GSC_SPEC[s["gsc_effect"]]
                    else:
                        s.pop("gsc_spec", None)
                    self.slots_touched = True
                    upd_probs()
                ev.trace_add("write", ch)
                vv.trace_add("write", ch)

            def chn(*a, s=s, nv=nv):
                s["name"] = nv.get()
                self.slots_touched = True
                upd_probs()
            nv.trace_add("write", chn)
        upd_probs()

    def s5(self):
        b = self.body
        ttk.Label(b, text="Price, era and maps", style="Big.TLabel").pack(anchor="w")
        f = ttk.Frame(b)
        f.pack(anchor="w", pady=10)
        ttk.Label(f, text="Price (Essence):").grid(row=0, column=0, sticky="w", pady=4)
        cv = tk.StringVar(value=str(self.p["cost"]))
        ttk.Spinbox(f, from_=0, to=20000, increment=50, textvariable=cv, width=10).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(f, text="most perks cost 1500 / 1900 / 2250 / 2650", style="Dim.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Label(f, text="Era / theme:").grid(row=1, column=0, sticky="w", pady=4)
        tv = tk.StringVar(value=self.p["cat"])
        ttk.Combobox(f, textvariable=tv, values=self.app.cats(), state="readonly", width=28).grid(row=1, column=1, columnspan=2, sticky="w", padx=6)
        ttk.Label(f, text="HUD tag:").grid(row=2, column=0, sticky="w", pady=4)
        gv = tk.StringVar(value=self.p["tag"])
        ttk.Entry(f, textvariable=gv, width=10).grid(row=2, column=1, sticky="w", padx=6)
        ttk.Label(f, text="Maps:").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Label(f, text="All maps (owner rule 11-18: every perk on every map, our 3 maps and the stock ones)").grid(row=3, column=1, columnspan=2, sticky="w", padx=6)

        def upd(*a):
            c = fnum(cv.get())
            if c is not None:
                self.p["cost"] = int(c)
            self.p["cat"] = tv.get()
            self.p["tag"] = gv.get().strip().upper()[:8] or self.p["tag"]
        for v in (cv, tv, gv):
            v.trace_add("write", upd)

    def s6(self):
        b = self.body
        p = self.p
        k = G.KINDS[int(p["kind"])]
        vals = G.level_values(p["kind"], p["value"], p.get("levels"))
        lines = ["Name:          %s   (id %s, perk #%d)" % (p["name"], p["id"], p["idx"]),
                 "Description:   %s" % p["desc"],
                 "Does:          %s" % kind_label(int(p["kind"])),
                 "Levels:        %s" % "   ".join("Lv.%d %s" % (i + 1, G.show_value(p["kind"], v)) for i, v in enumerate(vals)),
                 "Colour:        #%s     Picture: %s" % (p["rgb"], p.get("icon_symbol")),
                 "Price:         %d Essence     Era: %s     Maps: all" % (p["cost"], p["cat"]),
                 "", "Research slots:"]
        for s in sorted(self.research["slots"], key=lambda x: x["slot"]):
            lines.append("  %d %-6s %-20s %s" % (s["slot"], s["kind"], s["name"], s["effect"]))
        t = tk.Text(b, height=20, bg=PANEL, fg=FG, font=("Consolas", 10), relief="flat")
        t.insert("1.0", "\n".join(lines))
        t.configure(state="disabled")
        t.pack(fill="both", expand=True)
        probs = [(l, m) for l, m in G.validate_perk(p, self.app.data["perks"], self.app.stock, self.app.research)] + \
                [(l, m) for l, n, m in G.slot_problems(p["kind"], self.research["slots"])]
        ttk.Label(b, text="\n".join(("PROBLEM: " if l == "ERROR" else "note: ") + m for l, m in probs) or "No problems found.",
                  style="Bad.TLabel" if any(l == "ERROR" for l, m in probs) else "Good.TLabel", wraplength=850).pack(anchor="w", pady=6)
        r = ttk.Frame(b)
        r.pack(anchor="w")
        ttk.Button(r, text="Add the perk + Save & Build now", style="Accent.TButton",
                   command=lambda: self.finish(build=True)).pack(side="left")
        ttk.Label(r, text="   or 'Add the perk' (bottom right) to keep editing first", style="Dim.TLabel").pack(side="left")

    def finish(self, build):
        probs = [m for l, m in G.validate_perk(self.p, self.app.data["perks"], self.app.stock, self.app.research) if l == "ERROR"]
        probs += [m for l, n, m in G.slot_problems(self.p["kind"], self.research["slots"]) if l == "ERROR"]
        if probs:
            self.msg.configure(text="Fix first: " + probs[0])
            return
        self.app.add_perk(self.p, self.research)
        self.destroy()
        if build:
            self.app.save_build()


# ===================================================================================================== main window
items_ui.HOST = sys.modules[__name__]


class App(items_ui.ItemsMixin):
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1380x860")
        root.minsize(1100, 700)
        root.configure(bg=BG)
        self.style()
        self.runner = Runner(self)
        self.py312 = None
        self.symbols = []
        self.thumb_waiters = []
        self.thumbs_state = "none"
        self.undo = []
        self.dirty = set()
        self.rdirty = set()
        self.removed = []
        self.icon_jobs = {}
        self.slot_icons = {}
        self.check_ok = False
        self.check_sig = None
        self.cur = None
        self.list_imgs = {}
        self.form_lock = False
        self.form_after = None
        self.last_new = []
        self.mode = "perk"
        self.load_all()
        self.build_ui()
        self.refresh_list()
        self.runner.pump()
        threading.Thread(target=self._find_py, daemon=True).start()
        if self.data["perks"]:
            self.select(("ours", self.data["perks"][0]["idx"]))

    # ---------------------------------------------------------------- data
    def load_all(self):
        self.sync_notes = []
        self.data = G.load_perks(create=True)
        self.sync_notes = G.sync_from_files(self.data)
        if self.sync_notes:
            G.save_perks(self.data)
        by_id, self.rwhere, _files = G.load_research()
        self.research = by_id
        self.stock = G.parse_bo7_stock(G.read_text(G.LUA_PERKS)[0])
        try:
            with open(G.ICONS_JSON, encoding="utf-8") as fh:
                self.icons_man = json.load(fh)
        except (OSError, ValueError):
            self.icons_man = {}
        self.items_load()
        self.sync_notes += self.isync

    def perk(self, idx):
        for p in self.data["perks"]:
            if p["idx"] == idx:
                return p
        return None

    def cats(self):
        have = []
        for c in G.CATS_ORDER + [p["cat"] for p in self.data["perks"]]:
            if c not in have:
                have.append(c)
        return have

    def unique_id(self, name, keep=None):
        base = G.slug(name) or "new_perk"
        used = {p["id"] for p in self.data["perks"] if p is not keep}
        used |= {G.slug(s["id"]) for s in self.stock}
        pid, n = base, 2
        while pid in used:
            pid = "%s_%d" % (base, n)
            n += 1
        return pid

    def _find_py(self):
        self.py312 = find_py312()
        if self.py312:
            self.runner.post(self.ensure_thumbs, None)
            cached = os.path.join(CACHE, "symbols.json")
            try:
                if os.path.isfile(cached):
                    with open(cached, encoding="utf-8") as fh:
                        self.symbols = json.load(fh)
                else:
                    r = subprocess.run(self.py312 + [os.path.join(HERE, "perk_icons.py"), "symbols"], capture_output=True, text=True,
                                       timeout=120, creationflags=NOWIN)
                    self.symbols = json.loads(r.stdout.strip().splitlines()[-1])
                    os.makedirs(CACHE, exist_ok=True)
                    with open(cached, "w", encoding="utf-8") as fh:
                        json.dump(self.symbols, fh)
            except (OSError, ValueError, IndexError, subprocess.SubprocessError):
                self.symbols = []
        self.runner.post(self.update_status)

    def ensure_thumbs(self, cb):
        if cb:
            self.thumb_waiters.append(cb)
        if self.thumbs_state == "done" or not self.py312:
            if self.thumbs_state == "done":
                for w in self.thumb_waiters:
                    w()
                self.thumb_waiters = []
            return
        if self.thumbs_state == "running":
            return
        self.thumbs_state = "running"

        def work():
            subprocess.run(self.py312 + [os.path.join(HERE, "perk_icons.py"), "thumbs", THUMBS, "56"], capture_output=True,
                           timeout=900, creationflags=NOWIN)
            self.thumbs_state = "done"
            self.runner.post(self.ensure_thumbs, None)
        threading.Thread(target=work, daemon=True).start()

    def icon_preview(self, symbol, rgb, out, done, kind="perk"):
        if not self.py312:
            return

        def work():
            os.makedirs(PREVIEW, exist_ok=True)
            subprocess.run(self.py312 + [os.path.join(HERE, "perk_icons.py"), "preview", symbol, rgb, out, kind], capture_output=True,
                           timeout=120, creationflags=NOWIN)
            self.runner.post(done, out)
        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------------- ui
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        base = ("Segoe UI", 10)
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=base, bordercolor="#3a4252")
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("CardDim.TLabel", background=PANEL, foreground=DIM)
        s.configure("Head.TLabel", font=("Segoe UI", 15, "bold"), foreground=ACCENT)
        s.configure("Big.TLabel", font=("Segoe UI", 12, "bold"))
        s.configure("Good.TLabel", foreground=GOOD)
        s.configure("Warn.TLabel", foreground=WARN)
        s.configure("Bad.TLabel", foreground=BAD)
        s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a303b")], foreground=[("disabled", "#6b7487")])
        s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#0891b2"), ("disabled", "#2a303b")])
        s.configure("New.TButton", background="#15803d", font=("Segoe UI", 13, "bold"), padding=(16, 8))
        s.map("New.TButton", background=[("active", "#16a34a")])
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        s.configure("TSpinbox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.configure("TRadiobutton", background=BG, foreground=FG)
        s.configure("Card.TRadiobutton", background=PANEL, foreground=FG, font=("Segoe UI", 11, "bold"))
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background="#2a303b", foreground=DIM, padding=(14, 6))
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
        s.configure("TLabelframe", background=BG, foreground=FG)
        s.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=36)
        s.map("Treeview", background=[("selected", "#0e7490")])
        s.configure("Treeview.Heading", background="#2a303b", foreground=FG)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    def build_ui(self):
        r = self.root
        bar = ttk.Frame(r)
        bar.pack(fill="x", padx=10, pady=(10, 4))
        self.new_b = ttk.Button(bar, text="+  NEW PERK", style="New.TButton", command=self.new_perk, width=22)
        self.new_b.pack(side="left")
        ttk.Button(bar, text="Duplicate", command=self.duplicate).pack(side="left", padx=(10, 0))
        self.undo_b = ttk.Button(bar, text="Undo last change", command=self.do_undo, state="disabled")
        self.undo_b.pack(side="left", padx=(10, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Label(bar, text="Target:").pack(side="left")
        self.target = tk.StringVar(value=GT.initial_target("perk_maker"))
        ttk.Combobox(bar, textvariable=self.target, values=GT.labels_for("perk_maker"), state="readonly", width=7).pack(side="left", padx=(4, 8))
        self.check_b = ttk.Button(bar, text="1. Check", command=self.check)
        self.check_b.pack(side="left")
        self.build_b = ttk.Button(bar, text="2. Put it in the game", style="Accent.TButton", command=self.save_build, state="disabled")
        self.build_b.pack(side="left", padx=(6, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="Test in game", command=self.test_selected).pack(side="left")
        ttk.Button(bar, text="Export for the sheet", command=self.export).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Request a new effect type", command=self.request_form).pack(side="left", padx=(6, 0))
        mb = ttk.Frame(r)
        mb.pack(fill="x", padx=10, pady=(4, 0))
        self.mode_b = {}
        for m in ("perk", "ammo", "field"):
            b = ttk.Button(mb, text=items_ui.TITLE[m], command=lambda m=m: self.set_mode(m), width=20)
            b.pack(side="left", padx=(0, 6))
            self.mode_b[m] = b
        ttk.Label(mb, text="  pick what to edit", style="Dim.TLabel").pack(side="left")
        self.status = ttk.Label(r, text="", style="Dim.TLabel")
        self.status.pack(fill="x", padx=12)

        main = ttk.Frame(r)
        main.pack(fill="both", expand=True, padx=10, pady=8)
        left = ttk.Frame(main, width=360)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        sr = ttk.Frame(left)
        sr.pack(fill="x")
        ttk.Label(sr, text="Search:").pack(side="left")
        self.qv = tk.StringVar()
        ttk.Entry(sr, textvariable=self.qv).pack(side="left", fill="x", expand=True, padx=4)
        self.fv = tk.StringVar(value="All perks")
        self._fv_cb = ttk.Combobox(left, textvariable=self.fv, state="readonly",
                                   values=["All perks", "Our perks", "BO7 perks", "Made with Perk Maker", "Changed (not saved)", "Has problems"])
        self._fv_cb.pack(fill="x", pady=4)
        self.qv.trace_add("write", lambda *a: self.refresh_list())
        self.fv.trace_add("write", lambda *a: self.refresh_list())
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("does",), show="tree headings", selectmode="extended")
        self.tree.heading("#0", text="Perk")
        self.tree.heading("does", text="Does")
        self.tree.column("#0", width=200)
        self.tree.column("does", width=130)
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree)
        self.tree.tag_configure("bo7", foreground="#a5b4fc")
        self.tree.tag_configure("dirty", foreground=WARN)
        self.tree.tag_configure("bad", foreground=BAD)
        self.count_lbl = ttk.Label(left, text="", style="Dim.TLabel")
        self.count_lbl.pack(anchor="w", pady=2)

        self.nb = ttk.Notebook(main)
        self.nb.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.tab_perk = ttk.Frame(self.nb)
        self.tab_item = ttk.Frame(self.nb)
        self.tab_res = ttk.Frame(self.nb)
        self.tab_icon = ttk.Frame(self.nb)
        self.tab_test = ttk.Frame(self.nb)
        self.tab_log = ttk.Frame(self.nb)
        self.tab_req = ttk.Frame(self.nb)
        for t, n in ((self.tab_perk, "Perk"), (self.tab_item, "Item"), (self.tab_res, "Research (9 slots)"), (self.tab_icon, "Icon"),
                     (self.tab_test, "Test in game"), (self.tab_log, "Build log"), (self.tab_req, "Effect requests")):
            self.nb.add(t, text=n)
        self.build_perk_tab()
        self.build_item_tab()
        self.build_res_tab()
        self.build_icon_tab()
        self.build_test_tab()
        self.build_log_tab()
        self.build_req_tab()
        self.nb.hide(self.tab_item)
        self.paint_mode()
        self.update_status()
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        r.bind_all("<Control-z>", lambda e: self.do_undo())

    # ---------------------------------------------------------------- list
    def problems_of(self, p):
        out = [(l, m) for l, m in G.validate_perk(p, self.data["perks"], self.stock, self.research)]
        e = self.research.get(p["id"])
        if e and not e.get("copy_of"):
            out += [(l, "research: " + m) for l, n, m in G.slot_problems(p["kind"], e.get("slots") or [])]
        return out

    def badge(self, pid):
        if pid not in self.list_imgs:
            path = os.path.join(G.MOD_IMAGES, "bw_perk_%s.png" % pid)
            self.list_imgs[pid] = load_png(path, 32)
        return self.list_imgs[pid]

    def paint_mode(self):
        for m, b in self.mode_b.items():
            b.configure(style="Accent.TButton" if m == self.mode else "TButton")
        self.new_b.configure(text="+  NEW " + {"perk": "PERK", "ammo": "AMMO MOD", "field": "FIELD UPGRADE"}[self.mode])
        self.tree.heading("#0", text={"perk": "Perk", "ammo": "Ammo mod", "field": "Field upgrade"}[self.mode])
        self.tree.heading("does", text="Does" if self.mode == "perk" else ("Cooldown / works like" if self.mode == "field" else "Works like"))

    def set_mode(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        if mode == "perk":
            self.nb.add(self.tab_perk)
            self.nb.hide(self.tab_item)
            self.nb.insert(0, self.tab_perk)
        else:
            self.nb.add(self.tab_item)
            self.nb.insert(0, self.tab_item)
            self.nb.hide(self.tab_perk)
        self.nb.select(0)
        fil = ["All", "Made with the Maker", "Changed (not saved)", "Has problems"] if mode != "perk" else \
            ["All perks", "Our perks", "BO7 perks", "Made with Perk Maker", "Changed (not saved)", "Has problems"]
        self._fv_cb.configure(values=fil)
        self.fv.set(fil[0])
        self.paint_mode()
        self.cur = None
        self.refresh_list()
        kids = self.tree.get_children()
        if kids:
            k, n = kids[0].split(":")
            self.select((k, int(n)))

    def refresh_list(self):
        q = self.qv.get().strip().lower() if hasattr(self, "qv") else ""
        f = self.fv.get() if hasattr(self, "fv") else "All perks"
        sel = self.cur
        self.tree.delete(*self.tree.get_children())
        n = 0
        if getattr(self, "mode", "perk") != "perk":
            n = self.items_fill_list(self.mode, q, f)
            self.count_lbl.configure(text="%d shown  |  %d %ss (%d hidden: BO7 has them)" % (
                n, len(self.items[self.mode]["items"]), IG.KIND_WORD[self.mode],
                sum(1 for it in self.items[self.mode]["items"] if it.get("bo7_duplicate"))))
            if sel:
                iid = "%s:%d" % sel
                if self.tree.exists(iid):
                    self.tree.selection_set(iid)
                    self.tree.see(iid)
            return
        if f in ("All perks", "Our perks", "Made with Perk Maker", "Changed (not saved)", "Has problems"):
            for p in self.data["perks"]:
                if q and q not in p["name"].lower() and q not in p["id"] and q not in p["desc"].lower():
                    continue
                if f == "Made with Perk Maker" and p.get("made_by") != "perk_maker":
                    continue
                if f == "Changed (not saved)" and p["idx"] not in self.dirty and p["id"] not in self.rdirty:
                    continue
                probs = self.problems_of(p) if f == "Has problems" else None
                if f == "Has problems" and not probs:
                    continue
                e = self.research.get(p["id"]) or {}
                label = "#%d  %s%s" % (p["idx"], p["name"], "  (BO7 copy)" if e.get("copy_of") else "")
                tags = []
                if p["idx"] in self.dirty or p["id"] in self.rdirty:
                    tags.append("dirty")
                    label += "  *"
                if probs and any(l == "ERROR" for l, m in probs):
                    tags.append("bad")
                kw = {"image": self.badge(p["id"])} if self.badge(p["id"]) else {}
                self.tree.insert("", "end", iid="ours:%d" % p["idx"], text=label, values=(G.KINDS.get(int(p["kind"]), {}).get("short", "?"),),
                                 tags=tags, **kw)
                n += 1
        if f in ("All perks", "BO7 perks"):
            for i, s in enumerate(self.stock):
                if q and q not in s["name"].lower() and q not in s["id"].lower():
                    continue
                img = None
                if s.get("icon"):
                    if s["icon"] not in self.list_imgs:
                        self.list_imgs[s["icon"]] = load_png(os.path.join(G.MOD_IMAGES, s["icon"] + ".png"), 32)
                    img = self.list_imgs[s["icon"]]
                kw = {"image": img} if img else {}
                self.tree.insert("", "end", iid="bo7:%d" % i, text="[BO7]  " + s["name"], values=("BO7 stock perk",), tags=("bo7",), **kw)
                n += 1
        self.count_lbl.configure(text="%d shown  |  %d of ours, %d BO7 stock" % (n, len(self.data["perks"]), len(self.stock)))
        if sel:
            iid = "%s:%d" % sel
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
                self.tree.see(iid)

    def on_tree(self, e=None):
        s = self.tree.selection()
        if not s:
            return
        kind, n = s[0].split(":")
        if (kind, int(n)) != self.cur:
            self.select((kind, int(n)), from_tree=True)

    def select(self, cur, from_tree=False):
        self.cur = cur
        if cur and cur[0] in items_ui.KINDS and self.mode != cur[0]:
            self.set_mode(cur[0])
        elif cur and cur[0] in ("ours", "bo7") and self.mode != "perk":
            self.set_mode("perk")
        self.cur = cur
        if not from_tree:
            iid = "%s:%d" % cur
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
                self.tree.see(iid)
        if cur and cur[0] in items_ui.KINDS:
            self.fill_item_tab()
            self.fill_res_tab()
            self.fill_icon_tab()
            return
        self.fill_perk_tab()
        self.fill_res_tab()
        self.fill_icon_tab()
        self.fill_test_tab()

    def selected_perks(self):
        out = []
        for iid in self.tree.selection():
            kind, n = iid.split(":")
            if kind == "ours":
                p = self.perk(int(n))
                if p:
                    out.append(p)
        if not out and self.cur and self.cur[0] == "ours":
            p = self.perk(self.cur[1])
            if p:
                out.append(p)
        return out

    # ---------------------------------------------------------------- perk tab
    def build_perk_tab(self):
        t = self.tab_perk
        self.pv = {k: tk.StringVar() for k in ("name", "id", "tag", "desc", "rgb", "kind", "value", "cost", "cat")}
        self.own_lv = tk.BooleanVar()
        f = ttk.Frame(t)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        self.p_head = ttk.Label(f, text="", style="Head.TLabel")
        self.p_head.grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))
        row = 1

        def lab(text, r, c=0):
            ttk.Label(f, text=text).grid(row=r, column=c, sticky="w", pady=4, padx=(0, 6))
        lab("Name", row)
        self.e_name = ttk.Entry(f, textvariable=self.pv["name"], width=36, font=("Segoe UI", 11))
        self.e_name.grid(row=row, column=1, columnspan=2, sticky="w")
        lab("HUD tag", row, 3)
        ttk.Entry(f, textvariable=self.pv["tag"], width=10).grid(row=row, column=4, sticky="w")
        row += 1
        lab("id in the game", row)
        self.e_id = ttk.Entry(f, textvariable=self.pv["id"], width=36, state="readonly")
        self.e_id.grid(row=row, column=1, columnspan=2, sticky="w")
        self.id_note = ttk.Label(f, text="", style="Dim.TLabel")
        self.id_note.grid(row=row, column=3, columnspan=3, sticky="w")
        row += 1
        lab("Description", row)
        ttk.Entry(f, textvariable=self.pv["desc"], width=96).grid(row=row, column=1, columnspan=5, sticky="we")
        row += 1
        lab("Colour", row)
        cf = ttk.Frame(f)
        cf.grid(row=row, column=1, columnspan=3, sticky="w")
        self.swatch = tk.Label(cf, text="", width=6, bg="#000000")
        self.swatch.pack(side="left")
        ttk.Entry(cf, textvariable=self.pv["rgb"], width=9).pack(side="left", padx=6)
        ttk.Button(cf, text="Pick colour...", command=self.pick_colour).pack(side="left")
        row += 1
        lab("What it does", row)
        self.kind_cb = ttk.Combobox(f, textvariable=self.pv["kind"], state="readonly", width=40,
                                    values=[kind_label(k) for k in sorted(G.KINDS)])
        self.kind_cb.grid(row=row, column=1, columnspan=3, sticky="w")
        row += 1
        self.kind_ex = ttk.Label(f, text="", style="Dim.TLabel", wraplength=760)
        self.kind_ex.grid(row=row, column=1, columnspan=5, sticky="w")
        row += 1
        lab("Strength", row)
        sf = ttk.Frame(f)
        sf.grid(row=row, column=1, columnspan=5, sticky="w")
        ttk.Label(sf, text="Lv.1 value").pack(side="left")
        self.e_val = ttk.Entry(sf, textvariable=self.pv["value"], width=10)
        self.e_val.pack(side="left", padx=6)
        self.val_unit = ttk.Label(sf, text="", style="Dim.TLabel")
        self.val_unit.pack(side="left")
        for name in ("weak", "normal", "strong"):
            ttk.Button(sf, text=name, command=lambda n=name: self.preset(n)).pack(side="left", padx=(8, 0))
        row += 1
        ttk.Checkbutton(f, text="Use my own number for each level", variable=self.own_lv, command=self.toggle_own).grid(
            row=row, column=1, columnspan=3, sticky="w")
        row += 1
        lg = ttk.Frame(f)
        lg.grid(row=row, column=1, columnspan=5, sticky="w")
        self.lv_vars, self.lv_ents = [], []
        for i in range(6):
            ttk.Label(lg, text="Lv.%d" % (i + 1)).grid(row=0, column=i, padx=8)
            v = tk.StringVar()
            e = ttk.Entry(lg, textvariable=v, width=9, justify="center")
            e.grid(row=1, column=i, padx=8)
            v.trace_add("write", lambda *a: self.form_changed())
            self.lv_vars.append(v)
            self.lv_ents.append(e)
        row += 1
        self.lv_check = ttk.Label(f, text="", font=("Segoe UI", 11, "bold"))
        self.lv_check.grid(row=row, column=1, columnspan=5, sticky="w", pady=(4, 8))
        row += 1
        lab("Price (Essence)", row)
        ttk.Spinbox(f, from_=0, to=20000, increment=50, textvariable=self.pv["cost"], width=10).grid(row=row, column=1, sticky="w")
        lab("Era / theme", row, 2)
        self.cat_cb = ttk.Combobox(f, textvariable=self.pv["cat"], values=self.cats(), state="readonly", width=24)
        self.cat_cb.grid(row=row, column=3, columnspan=2, sticky="w")
        row += 1
        lab("Maps", row)
        ttk.Label(f, text="All maps (owner rule 11-18: every perk on every map)", style="Dim.TLabel").grid(row=row, column=1, columnspan=4, sticky="w")
        row += 1
        ttk.Label(f, text="Checks for this perk:", style="Big.TLabel").grid(row=row, column=0, columnspan=3, sticky="w", pady=(12, 2))
        row += 1
        self.p_probs = tk.Text(f, height=7, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10))
        self.p_probs.grid(row=row, column=0, columnspan=6, sticky="nsew")
        self.p_probs.tag_configure("ERROR", foreground=BAD)
        self.p_probs.tag_configure("WARN", foreground=WARN)
        self.p_probs.tag_configure("OK", foreground=GOOD)
        f.rowconfigure(row, weight=1)
        f.columnconfigure(5, weight=1)
        row += 1
        bf = ttk.Frame(f)
        bf.grid(row=row, column=0, columnspan=6, sticky="w", pady=8)
        self.remove_b = ttk.Button(bf, text="Remove this perk", command=self.remove_perk)
        self.remove_b.pack(side="left")
        ttk.Label(bf, text="  (only perks made with the Perk Maker, and only the last one - the game numbers perks in order)",
                  style="Dim.TLabel").pack(side="left")
        self.bo7_box = ttk.Label(t, text="", wraplength=800, justify="left")
        for k, v in self.pv.items():
            if k != "id":
                v.trace_add("write", lambda *a: self.form_changed())

    def pick_colour(self):
        p = self.cur_perk()
        if not p:
            return
        c = colorchooser.askcolor(color="#" + (self.pv["rgb"].get() or "ffffff"), parent=self.root)
        if c and c[1]:
            self.pv["rgb"].set(c[1].lstrip("#").lower())

    def cur_perk(self):
        if self.cur and self.cur[0] == "ours":
            return self.perk(self.cur[1])
        return None

    def fill_perk_tab(self):
        p = self.cur_perk()
        self.form_lock = True
        try:
            if p is None:
                s = self.stock[self.cur[1]] if self.cur else None
                self.p_head.configure(text=("[BO7] " + s["name"]) if s else "")
                for k in self.pv:
                    self.pv[k].set("")
                if s:
                    self.pv["name"].set(s["name"])
                    self.pv["desc"].set(s["desc"])
                    self.pv["id"].set(s["id"])
                self.p_probs.delete("1.0", "end")
                self.p_probs.insert("end", "This is one of BO7's own perks. It is listed so you can see it and so new perks "
                                           "do not copy it. BO7 owns its effect and research tree - it cannot be edited here. "
                                           "Its Lv.2-6 bonus comes from zm_blackwing_perks.gsc (bw_recalc_totals).", "OK")
                self.remove_b.configure(state="disabled")
                return
            e = self.research.get(p["id"]) or {}
            self.p_head.configure(text="#%d  %s%s" % (p["idx"], p["name"], "   (copy of BO7's %s: BO7's row is used)" % e.get("copy_of_name", e.get("copy_of")) if e.get("copy_of") else ""))
            for k in ("name", "id", "tag", "desc", "rgb", "cat"):
                self.pv[k].set(str(p.get(k, "")))
            self.pv["cost"].set(str(p.get("cost", "")))
            self.pv["kind"].set(kind_label(int(p["kind"])) if int(p["kind"]) in G.KINDS else str(p["kind"]))
            self.show_value_field(p)
            self.own_lv.set(bool(p.get("levels")))
            self.e_id.configure(state="normal" if (p.get("made_by") == "perk_maker" and p["idx"] in self.dirty and p["id"] not in self.saved_ids()) else "readonly")
            self.id_note.configure(text="new perk: the id may still change" if str(self.e_id.cget("state")) == "normal" else "never changes (saves use it)")
            last = max(q["idx"] for q in self.data["perks"])
            self.remove_b.configure(state="normal" if (p.get("made_by") == "perk_maker" and p["idx"] == last) else "disabled")
        finally:
            self.form_lock = False
        self.after_form(p)

    def saved_ids(self):
        if not hasattr(self, "_saved_ids"):
            try:
                with open(G.PERKS_JSON, encoding="utf-8") as fh:
                    self._saved_ids = {p["id"] for p in json.load(fh)["perks"]}
            except (OSError, ValueError, KeyError):
                self._saved_ids = set()
        return self._saved_ids

    def show_value_field(self, p):
        k = int(p["kind"])
        mode = G.KINDS.get(k, {}).get("mode", "int")
        if mode == "pct":
            self.pv["value"].set(nice(float(p["value"]) * 100))
        else:
            self.pv["value"].set(nice(p["value"]))

    def after_form(self, p):
        """the parts of the form that follow from the data: swatch, example, levels, checks"""
        if p is None:
            return
        try:
            self.swatch.configure(bg="#" + p["rgb"])
        except tk.TclError:
            pass
        k = int(p["kind"])
        kk = G.KINDS.get(k, {})
        self.kind_ex.configure(text="e.g. " + kk.get("example", ""))
        mode = kk.get("mode")
        self.val_unit.configure(text={"pct": "percent (10 = 10%%) - %s" % kk.get("unit", ""), "int": kk.get("unit", ""),
                                      "level": "not used: the game makes it stronger each level (or tick 'my own number')",
                                      "none": "not used: this effect has no strength"}.get(mode, ""))
        self.e_val.configure(state="disabled" if mode in ("level", "none") or p.get("levels") else "normal")
        vals = G.level_values(k, p["value"], p.get("levels"))
        self.form_lock = True
        for i, v in enumerate(self.lv_vars):
            if p.get("levels"):
                x = p["levels"][i] * 100 if mode == "pct" else p["levels"][i]
            else:
                x = vals[i] * 100 if mode == "pct" else vals[i]
            if not (p.get("levels") and self.root.focus_get() is self.lv_ents[i]):
                v.set(nice(x))
            self.lv_ents[i].configure(state="normal" if p.get("levels") else "readonly")
        self.form_lock = False
        verdict, msg = G.level_check(k, p["value"], p.get("levels"))
        self.lv_check.configure(text="%s %s" % ({"PASS": "OK -", "STEP": "Careful -", "FLAT": "Careful -", "FAIL": "Problem -"}[verdict], msg),
                                foreground={"PASS": GOOD, "FAIL": BAD}.get(verdict, WARN))
        self.p_probs.delete("1.0", "end")
        probs = self.problems_of(p)
        if not probs:
            self.p_probs.insert("end", "No problems found.\n", "OK")
        for l, m in probs:
            self.p_probs.insert("end", ("PROBLEM: " if l == "ERROR" else "Note: ") + m + "\n", l)

    def form_changed(self):
        if self.form_lock:
            return
        if self.form_after:
            self.root.after_cancel(self.form_after)
        self.form_after = self.root.after(350, self.apply_form)

    def apply_form(self):
        self.form_after = None
        p = self.cur_perk()
        if p is None:
            return
        new = copy.deepcopy(p)
        new["name"] = self.pv["name"].get()
        new["tag"] = self.pv["tag"].get().strip().upper()
        new["desc"] = self.pv["desc"].get()
        rgb = self.pv["rgb"].get().strip().lstrip("#").lower()
        if re.match(r"^[0-9a-f]{6}$", rgb):
            new["rgb"] = rgb
        c = fnum(self.pv["cost"].get())
        if c is not None:
            new["cost"] = int(c)
        new["cat"] = self.pv["cat"].get() or p["cat"]
        k = kind_from_label(self.pv["kind"].get())
        if k and k != int(p["kind"]):
            new["kind"] = k
            new.pop("levels", None)
            kk = G.KINDS[k]
            new["value"] = float(kk.get("presets", (1, 1, 1))[1]) if kk["mode"] in ("pct", "int") else 1.0
            self.form_lock = True
            self.own_lv.set(False)
            self.show_value_field(new)
            self.form_lock = False
        else:
            mode = G.KINDS.get(int(new["kind"]), {}).get("mode")
            if new.get("levels"):
                vals = []
                for v in self.lv_vars:
                    x = fnum(v.get())
                    if x is None:
                        vals = None
                        break
                    vals.append(x / 100.0 if mode == "pct" else x)
                if vals:
                    new["levels"] = vals
                    new["value"] = vals[0]
            elif mode in ("pct", "int"):
                v = fnum(self.pv["value"].get())
                if v is not None:
                    new["value"] = v / 100.0 if mode == "pct" else v
        if str(self.e_id.cget("state")) == "normal":      # a new perk that is not in the game yet: the id may change
            typed = G.slug(self.pv["id"].get())
            if new["name"] != p["name"] and typed == p["id"]:
                new["id"] = self.unique_id(new["name"], keep=p)
            elif typed and typed != p["id"]:
                new["id"] = self.unique_id(typed, keep=p)
        if json.dumps(new, sort_keys=True) == json.dumps(p, sort_keys=True):
            self.after_form(p)
            return
        self.change(p["idx"], new, label="edit " + p["name"])

    def preset(self, name):
        p = self.cur_perk()
        if not p:
            return
        k = int(p["kind"])
        kk = G.KINDS[k]
        new = copy.deepcopy(p)
        if kk["mode"] in ("pct", "int"):
            new.pop("levels", None)
            new["value"] = float(dict(zip(("weak", "normal", "strong"), kk.get("presets", (1, 1, 1))))[name])
        elif kk["mode"] == "level":
            new["value"] = 1.0
            if G.LEVEL_PRESETS.get(name):
                new["levels"] = list(G.LEVEL_PRESETS[name])
            else:
                new.pop("levels", None)
        self.change(p["idx"], new, label="%s strength" % name)
        self.fill_perk_tab()

    def toggle_own(self):
        p = self.cur_perk()
        if not p:
            return
        new = copy.deepcopy(p)
        if self.own_lv.get():
            new["levels"] = [float(x) for x in G.level_values(p["kind"], p["value"])]
        else:
            new.pop("levels", None)
            if G.KINDS[int(p["kind"])]["mode"] in ("level", "none"):
                new["value"] = 1.0
        self.change(p["idx"], new, label="own levels")
        self.fill_perk_tab()

    # ---------------------------------------------------------------- changes + undo
    def change(self, idx, new_perk=None, research=None, label="change", coalesce=True):
        p = self.perk(idx)
        old = {"kind": "edit", "idx": idx, "perk": copy.deepcopy(p), "label": label, "t": time.time(),
               "research": copy.deepcopy(self.research.get(p["id"])), "rid": p["id"], "dirty": idx in self.dirty,
               "rdirty": p["id"] in self.rdirty, "job": copy.deepcopy(self.icon_jobs.get(p["id"]))}
        last = self.undo[-1] if self.undo else None
        if not (coalesce and last and last["kind"] == "edit" and last["idx"] == idx and last["label"] == label and time.time() - last["t"] < 2.0):
            self.undo.append(old)
            del self.undo[:-60]
        elif last:
            last["t"] = time.time()
        if new_perk is not None:
            if new_perk["id"] != p["id"]:      # an unsaved new perk renamed: its research row follows
                r = self.research.pop(p["id"], None)
                if r is not None:
                    r["perk_id"] = new_perk["id"]
                    self.research[new_perk["id"]] = r
                if p["id"] in self.rdirty:
                    self.rdirty.discard(p["id"])
                    self.rdirty.add(new_perk["id"])
                j = self.icon_jobs.pop(p["id"], None)
                if j:
                    j["id"] = new_perk["id"]
                    self.icon_jobs[new_perk["id"]] = j
            p.clear()
            p.update(new_perk)
            self.dirty.add(idx)
            if p["id"] in self.icon_jobs:
                self.icon_jobs[p["id"]].update({"rgb": p["rgb"], "name": p["name"]})
            e = self.research.get(p["id"])
            if e is not None:
                e["name"] = p["name"]
                if not e.get("copy_of"):
                    e["base_kind"] = int(p["kind"])
        if research is not None:
            self.research[p["id"]] = research
            self.rdirty.add(p["id"])
        self.changed()
        self.after_form(p)
        iid = "ours:%d" % idx
        if self.tree.exists(iid):
            e = self.research.get(p["id"]) or {}
            self.tree.item(iid, text="#%d  %s%s  *" % (p["idx"], p["name"], "  (BO7 copy)" if e.get("copy_of") else ""),
                           values=(G.KINDS.get(int(p["kind"]), {}).get("short", "?"),), tags=("dirty",))

    def changed(self):
        self.check_ok = False
        self.update_status()

    def do_undo(self):
        if not self.undo:
            return
        u = self.undo.pop()
        if u["kind"] in ("iedit", "iadd", "iremove"):
            self.item_undo(u)
        elif u["kind"] == "add":
            p = self.perk(u["idx"])
            if p:
                self.data["perks"].remove(p)
                self.research.pop(p["id"], None)
                self.icon_jobs.pop(p["id"], None)
                self.rdirty.discard(p["id"])
            self.dirty.discard(u["idx"])
            self.cur = ("ours", self.data["perks"][-1]["idx"])
        elif u["kind"] == "remove":
            self.data["perks"].append(u["perk"])
            self.data["perks"].sort(key=lambda q: q["idx"])
            self.removed = [r for r in self.removed if r["idx"] != u["perk"]["idx"]]
            if u["research"] is not None:
                self.research[u["perk"]["id"]] = u["research"]
            self.cur = ("ours", u["perk"]["idx"])
        else:
            p = self.perk(u["idx"])
            if p is not None:
                if p["id"] != u["rid"]:
                    self.research.pop(p["id"], None)
                    self.icon_jobs.pop(p["id"], None)
                    self.rdirty.discard(p["id"])
                p.clear()
                p.update(u["perk"])
                if u["research"] is None:
                    self.research.pop(u["rid"], None)
                else:
                    self.research[u["rid"]] = u["research"]
                if not u["dirty"]:
                    self.dirty.discard(u["idx"])
                if not u["rdirty"]:
                    self.rdirty.discard(u["rid"])
                if u["job"] is None:
                    self.icon_jobs.pop(u["rid"], None)
                else:
                    self.icon_jobs[u["rid"]] = u["job"]
            self.cur = ("ours", u["idx"])
        self.changed()
        self.refresh_list()
        self.select(self.cur)
        self.say("Undone: " + u.get("label", "change"))

    def say(self, text):
        self.status.configure(text=text)
        self.root.after(6000, self.update_status)

    def update_status(self):
        n = len(self.dirty | {p["idx"] for p in self.data["perks"] if p["id"] in self.rdirty}) + len(self.removed)
        n += self.items_dirty_count() if hasattr(self, "items") else 0
        parts = ["%d perks, %d ammo mods, %d field upgrades" % (len(self.data["perks"]), len(self.items["ammo"]["items"]),
                                                               len(self.items["field"]["items"]))]
        parts.append("%d unsaved change%s" % (n, "" if n == 1 else "s") if n else "everything saved")
        if self.check_ok:
            parts.append("checks PASSED - you can put it in the game")
        else:
            parts.append("press 1. Check before you put it in the game" if n else "")
        if not self.py312:
            parts.append("(looking for Python 3.12 with lupa + Pillow for the checks and icons...)" if self.py312 is None else "")
        if self.sync_notes:
            parts.append("took %d change(s) other tools made in the game files" % len(self.sync_notes))
        self.status.configure(text="   |   ".join(x for x in parts if x))
        self.build_b.configure(state="normal" if (self.check_ok and n) else "disabled")
        self.undo_b.configure(state="normal" if self.undo else "disabled")

    # ---------------------------------------------------------------- new / duplicate / remove
    def new_perk(self):
        if self.mode in items_ui.KINDS:
            items_ui.NewItemWizard(self, self.mode)
            return
        NewPerkWizard(self)

    def duplicate(self):
        if self.cur and self.cur[0] in items_ui.KINDS:
            self.item_duplicate()
            return
        p = self.cur_perk()
        if p is None:
            messagebox.showinfo(APP, "Pick one of our perks in the list first (BO7's own perks cannot be copied).")
            return
        q = copy.deepcopy(p)
        for k in ("gsc_name", "gsc_cost", "gsc_comment_before", "icon_symbol_was"):
            q.pop(k, None)
        q["name"] = p["name"] + " Copy"
        q["idx"] = max(x["idx"] for x in self.data["perks"]) + 1
        q["id"] = self.unique_id(q["name"])
        q["made_by"] = "perk_maker"
        q["maps"] = "all"
        q["icon_symbol"] = p.get("icon_symbol") or (p.get("icon_symbol_was") if p.get("icon_symbol_was") in self.symbols else None) \
            or G.KIND_SYMBOL.get(int(p["kind"]), "sparkles")
        src = self.research.get(p["id"]) or {}
        slots = copy.deepcopy(src.get("slots")) if src.get("slots") else G.research_template(q["kind"])
        for s in slots:
            s.pop("bo3_minor_5", None)
        r = {"perk_id": q["id"], "idx": q["idx"], "name": q["name"], "copy_of": None, "base_kind": int(q["kind"]),
             "source": "perk maker %s (copy of %s)" % (datetime.date.today().isoformat(), p["id"]), "slots": slots}
        NewPerkWizard(self, start=(q, r))

    def add_perk(self, p, research):
        p = copy.deepcopy(p)
        p["idx"] = max(x["idx"] for x in self.data["perks"]) + 1
        p["made_by"] = "perk_maker"
        p.setdefault("maps", "all")
        research = copy.deepcopy(research)
        research.update({"perk_id": p["id"], "idx": p["idx"], "name": p["name"], "base_kind": int(p["kind"])})
        self.data["perks"].append(p)
        self.research[p["id"]] = research
        self.dirty.add(p["idx"])
        self.rdirty.add(p["id"])
        self.icon_jobs[p["id"]] = {"id": p["id"], "idx": p["idx"], "name": p["name"], "symbol": p.get("icon_symbol") or "sparkles",
                                   "rgb": p["rgb"], "badge": True}
        self.undo.append({"kind": "add", "idx": p["idx"], "label": "add " + p["name"], "t": time.time()})
        self.changed()
        self.refresh_list()
        self.select(("ours", p["idx"]))
        self.say("Added %s as perk #%d. Press 1. Check, then 2. Put it in the game." % (p["name"], p["idx"]))

    def remove_perk(self):
        p = self.cur_perk()
        if not p or p.get("made_by") != "perk_maker" or p["idx"] != max(q["idx"] for q in self.data["perks"]):
            return
        if not messagebox.askyesno(APP, "Remove %s (#%d)?\nIts research slots and icon go too. You can Undo this before Save & Build."
                                   % (p["name"], p["idx"])):
            return
        self.undo.append({"kind": "remove", "perk": copy.deepcopy(p), "research": copy.deepcopy(self.research.get(p["id"])),
                          "label": "remove " + p["name"], "t": time.time()})
        self.data["perks"].remove(p)
        was_saved = p["id"] in self.saved_ids()
        if was_saved:
            self.removed.append({"idx": p["idx"], "id": p["id"]})
        self.research.pop(p["id"], None)
        self.rdirty.discard(p["id"])
        self.icon_jobs.pop(p["id"], None)
        self.dirty.discard(p["idx"])
        self.changed()
        self.refresh_list()
        self.select(("ours", self.data["perks"][-1]["idx"]))

    # ---------------------------------------------------------------- research tab
    def build_res_tab(self):
        t = self.tab_res
        top = ttk.Frame(t)
        top.pack(fill="x", padx=12, pady=8)
        self.r_head = ttk.Label(top, text="", style="Big.TLabel")
        self.r_head.pack(side="left")
        ttk.Button(top, text="Fill all 9 from the template", command=self.res_template).pack(side="right")
        ttk.Label(t, text="Layout (BO7): Minor | MAJOR | Minor  /  MAJOR | Minor | MAJOR  /  Minor | MAJOR | Extra Slot.  "
                          "Players equip 1 Major + 1 Minor (+ a 2nd Minor once the Extra Slot is researched).",
                  style="Dim.TLabel", wraplength=900).pack(anchor="w", padx=12)
        self.r_grid = ttk.Frame(t)
        self.r_grid.pack(fill="both", expand=True, padx=12, pady=6)
        self.r_probs = tk.Text(t, height=6, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10))
        self.r_probs.pack(fill="x", padx=12, pady=(0, 10))
        self.r_probs.tag_configure("ERROR", foreground=BAD)
        self.r_probs.tag_configure("WARN", foreground=WARN)
        self.r_probs.tag_configure("OK", foreground=GOOD)
        self.r_widgets = []

    def fill_res_tab(self):
        for w in self.r_grid.winfo_children():
            w.destroy()
        self.r_probs.delete("1.0", "end")
        if self.cur and self.cur[0] in items_ui.KINDS:
            self.item_fill_res_tab()
            return
        p = self.cur_perk()
        if p is None:
            self.r_head.configure(text="BO7 stock perk: BO7's own research tree (not editable)")
            return
        e = self.research.get(p["id"])
        if e and e.get("copy_of"):
            self.r_head.configure(text="%s uses BO7's own tree (%s)" % (p["name"], e.get("copy_of_name") or e["copy_of"]))
            self.r_probs.insert("end", "Owner 11-29: our copies of BO7 perks leave the Augments list; BO7's real row and tree are used.", "OK")
            return
        if not e or not e.get("slots"):
            self.r_head.configure(text="%s has no research tree yet" % p["name"])
            ttk.Button(self.r_grid, text="Make one from the template", command=self.res_template).grid()
            return
        self.r_head.configure(text="%s - research slots" % p["name"])
        lock = {"on": True}
        for i, s in enumerate(sorted(e["slots"], key=lambda x: int(x["slot"]))):
            n = int(s["slot"])
            f = ttk.LabelFrame(self.r_grid, text="Slot %d - %s" % (n, "EXTRA SLOT" if n == 9 else str(s.get("kind", "")).upper()))
            f.grid(row=(n - 1) // 3, column=(n - 1) % 3, padx=4, pady=4, sticky="nsew")
            self.r_grid.columnconfigure((n - 1) % 3, weight=1)
            nv = tk.StringVar(value=s.get("name", ""))
            ttk.Label(f, text="Name").grid(row=0, column=0, sticky="w")
            ttk.Entry(f, textvariable=nv, width=26).grid(row=0, column=1, columnspan=2, sticky="we", padx=4, pady=1)
            ev = tk.StringVar(value=effect_label(s.get("gsc_effect")))
            ttk.Label(f, text="Does").grid(row=1, column=0, sticky="w")
            cb = ttk.Combobox(f, textvariable=ev, state="readonly", width=30,
                              values=[effect_label(x) for x in EFFECT_KEYS if (x == "extra_minor_slot") == (n == 9)])
            cb.grid(row=1, column=1, columnspan=2, sticky="we", padx=4, pady=1)
            vv = tk.StringVar(value=nice(s.get("value")))
            ttk.Label(f, text="Value").grid(row=2, column=0, sticky="w")
            ve = ttk.Entry(f, textvariable=vv, width=8)
            ve.grid(row=2, column=1, sticky="w", padx=4, pady=1)
            if n == 9:
                ve.configure(state="disabled")
            tv = tk.StringVar(value=s.get("effect", ""))
            ttk.Label(f, text="Text").grid(row=3, column=0, sticky="w")
            ttk.Entry(f, textvariable=tv, width=30).grid(row=3, column=1, columnspan=2, sticky="we", padx=4, pady=1)
            pic = s.get("icon_image") or ""
            pl = ttk.Label(f, text="Picture: " + (pic.replace("bw_aug_slotsym_", "").rsplit("_", 1)[0] if pic else "automatic"), style="Dim.TLabel")
            pl.grid(row=4, column=0, columnspan=2, sticky="w")
            ttk.Button(f, text="Pick...", command=lambda n=n: self.pick_slot_pic(n)).grid(row=4, column=2, sticky="e", padx=4)
            f.columnconfigure(1, weight=1)

            def ch(*a, n=n, nv=nv, ev=ev, vv=vv, tv=tv, s=s):
                if lock["on"]:
                    return
                r = copy.deepcopy(self.research[p["id"]])
                sl = [x for x in r["slots"] if int(x["slot"]) == n][0]
                old_auto = G.slot_text(sl.get("gsc_effect"), sl.get("value")) == sl.get("effect")
                sl["name"] = nv.get()
                sl["gsc_effect"] = effect_from_label(ev.get())
                v = fnum(vv.get(), 0)
                sl["value"] = int(v) if v == int(v) else v
                if n == 9:
                    sl["value"] = 1
                auto_txt = G.slot_text(sl["gsc_effect"], sl["value"])
                sl["effect"] = auto_txt if (old_auto and tv.get() == s.get("effect")) else tv.get()
                sl["needs_gsc"] = sl["gsc_effect"] in G.GSC_SPEC
                if sl["needs_gsc"]:
                    sl["gsc_spec"] = G.GSC_SPEC[sl["gsc_effect"]]
                else:
                    sl.pop("gsc_spec", None)
                for k in ("bo3_kind", "bo3_value"):
                    pass
                s.update(sl)
                self.change(p["idx"], research=r, label="slot %d" % n)
                if sl["effect"] != tv.get():
                    lock["on"] = True
                    tv.set(sl["effect"])
                    lock["on"] = False
                self.show_res_probs(p)
            for v in (nv, ev, vv, tv):
                v.trace_add("write", ch)
        lock["on"] = False
        self.show_res_probs(p)

    def show_res_probs(self, p):
        self.r_probs.delete("1.0", "end")
        e = self.research.get(p["id"]) or {}
        ps = G.slot_problems(p["kind"], e.get("slots") or [])
        if not ps:
            self.r_probs.insert("end", "All 9 slots do something on this perk (%s)." % G.KINDS[int(p["kind"])]["short"], "OK")
        for l, n, m in ps:
            self.r_probs.insert("end", ("PROBLEM: " if l == "ERROR" else "Note: ") + m + "\n", l)

    def res_template(self):
        if self.cur and self.cur[0] in items_ui.KINDS:
            self.item_res_template()
            return
        p = self.cur_perk()
        if not p:
            return
        e = copy.deepcopy(self.research.get(p["id"]) or {"perk_id": p["id"], "idx": p["idx"], "name": p["name"], "copy_of": None,
                                                        "base_kind": int(p["kind"]), "source": "perk maker " + datetime.date.today().isoformat()})
        if e.get("copy_of"):
            return
        if e.get("slots") and not messagebox.askyesno(APP, "Replace all 9 slots of %s with the template for '%s'?" % (p["name"], G.KINDS[int(p["kind"])]["short"])):
            return
        e["slots"] = G.research_template(p["kind"])
        self.change(p["idx"], research=e, label="template", coalesce=False)
        self.fill_res_tab()

    def pick_slot_pic(self, n):
        if self.cur and self.cur[0] in items_ui.KINDS:
            self.item_pick_slot_pic(n)
            return
        p = self.cur_perk()
        if not p:
            return

        def done(sym):
            r = copy.deepcopy(self.research[p["id"]])
            sl = [x for x in r["slots"] if int(x["slot"]) == n][0]
            if sym is None:
                sl.pop("icon_image", None)
            else:
                stem = "bw_aug_slotsym_%s_%s" % (sym.replace("+", "_"), p["rgb"])
                sl["icon_image"] = stem
                self.slot_icons[stem] = {"symbol": sym, "rgb": p["rgb"]}
            self.change(p["idx"], research=r, label="slot picture", coalesce=False)
            self.fill_res_tab()
        SymbolPicker(self, "Picture for slot %d" % n, done, allow_auto=True)

    # ---------------------------------------------------------------- icon tab
    def build_icon_tab(self):
        t = self.tab_icon
        f = ttk.Frame(t)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        self.i_head = ttk.Label(f, text="", style="Big.TLabel")
        self.i_head.grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Now in the game", style="Dim.TLabel").grid(row=1, column=0)
        ttk.Label(f, text="New icon (preview)", style="Dim.TLabel").grid(row=1, column=1)
        self.i_now = tk.Label(f, bg=BG, fg=DIM, text="(none)", width=34, height=16)
        self.i_now.grid(row=2, column=0, padx=10)
        self.i_new = tk.Label(f, bg=BG, fg=DIM, text="pick a picture, then 'Make preview'", width=34, height=16)
        self.i_new.grid(row=2, column=1, padx=10)
        self.i_badge = tk.Label(f, bg=BG, fg=DIM, text="")
        self.i_badge.grid(row=3, column=0, pady=4)
        c = ttk.Frame(f)
        c.grid(row=2, column=2, sticky="n", padx=10)
        self.i_sym = tk.StringVar()
        self.i_rgb = tk.StringVar()
        ttk.Label(c, text="Picture:").pack(anchor="w")
        ttk.Label(c, textvariable=self.i_sym, style="Big.TLabel").pack(anchor="w")
        ttk.Button(c, text="Pick picture...", command=lambda: SymbolPicker(self, "Pick the perk's picture", self.i_set_sym)).pack(anchor="w", pady=4)
        ttk.Label(c, text="Colour (the perk's colour):").pack(anchor="w", pady=(10, 0))
        self.i_sw = tk.Label(c, text="", width=10, bg="#000000")
        self.i_sw.pack(anchor="w")
        ttk.Button(c, text="Make preview", command=self.i_preview).pack(anchor="w", pady=(14, 4))
        ttk.Button(c, text="Use this icon for the perk", style="Accent.TButton", command=self.i_use).pack(anchor="w")
        self.i_note = ttk.Label(c, text="", style="Dim.TLabel", wraplength=300)
        self.i_note.pack(anchor="w", pady=10)
        self.i_imgs = {}

    def fill_icon_tab(self):
        if self.cur and self.cur[0] in items_ui.KINDS:
            self.item_fill_icon_tab()
            return
        p = self.cur_perk()
        if p is None:
            s = self.stock[self.cur[1]] if self.cur else None
            self.i_head.configure(text=("[BO7] " + s["name"] + " - BO7's own icon") if s else "")
            im = load_png(os.path.join(G.MOD_IMAGES, (s or {}).get("icon", "") + ".png"), 128) if s else None
            self.i_imgs["now"] = im
            self.i_now.configure(image=im or "", text="" if im else "(no picture)", width=0 if im else 34, height=0 if im else 16)
            return
        self.i_head.configure(text="%s - icon" % p["name"])
        im = load_png(os.path.join(G.AUG_IMAGES, "bw_aug_perk_%s.png" % p["id"]))
        self.i_imgs["now"] = im
        self.i_now.configure(image=im or "", text="" if im else "(no icon yet - made at Save & Build)", width=0 if im else 34, height=0 if im else 16)
        b = load_png(os.path.join(G.MOD_IMAGES, "bw_perk_%s.png" % p["id"]))
        self.i_imgs["badge"] = b
        self.i_badge.configure(image=b or "", text="" if b else "(no menu badge)", compound="left")
        sym = p.get("icon_symbol") or (self.icon_symbol_now(p)) or G.KIND_SYMBOL.get(int(p["kind"]), "sparkles")
        self.i_sym.set(sym)
        self.i_sw.configure(bg="#" + p["rgb"])
        job = self.icon_jobs.get(p["id"])
        self.i_note.configure(text=("New icon waiting for Save & Build (%s)." % job["symbol"]) if job else
                              "Our existing perk art stays as it is unless you pick a picture here. "
                              "The small menu badge of existing perks is never replaced.")
        self.i_imgs["new"] = None
        self.i_new.configure(image="", text="pick a picture, then 'Make preview'", width=34, height=16)

    def icon_symbol_now(self, p):
        d = (self.icons_man.get("detail") or {}).get("bw_aug_perk_" + p["id"]) or {}
        return d.get("symbol")

    def i_set_sym(self, n):
        if n:
            self.i_sym.set(n)
            self.i_preview()

    def i_preview(self):
        kind, it = self.cur_item()
        p = it if it is not None else self.cur_perk()
        if not p:
            return
        if not self.py312:
            messagebox.showinfo(APP, "The icon maker needs Python 3.12 with Pillow (py -3.12). It was not found.")
            return
        out = os.path.join(PREVIEW, "icon_%d.png" % int(time.time() * 1000))
        self.i_new.configure(text="drawing...")

        def done(path):
            im = load_png(path)
            if im is not None:
                self.i_imgs["new"] = im
                self.i_new.configure(image=im, text="", width=0, height=0)
        self.icon_preview(self.i_sym.get(), p["rgb"], out, done, kind=kind or "perk")

    def i_use(self):
        if self.cur and self.cur[0] in items_ui.KINDS:
            self.item_icon_use()
            return
        p = self.cur_perk()
        if not p:
            return
        new = copy.deepcopy(p)
        new["icon_symbol"] = self.i_sym.get()
        self.change(p["idx"], new, label="icon", coalesce=False)
        self.icon_jobs[p["id"]] = {"id": p["id"], "idx": p["idx"], "name": p["name"], "symbol": self.i_sym.get(), "rgb": p["rgb"],
                                   "badge": p.get("made_by") == "perk_maker" or not os.path.isfile(os.path.join(G.MOD_IMAGES, "bw_perk_%s.png" % p["id"]))}
        self.changed()
        self.fill_icon_tab()

    # ---------------------------------------------------------------- test tab
    def build_test_tab(self):
        t = self.tab_test
        f = ttk.Frame(t)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        ttk.Label(f, text="Test perks in the game (the perk sweep)", style="Big.TLabel").pack(anchor="w")
        ttk.Label(f, text="1. Select one or more of our perks in the list (Ctrl+click for several).\n"
                          "2. Press 'Test the selected perk(s)'. This only writes the perk-test switch file; it does not start the game.\n"
                          "3. Start a Zombies match in BO7 yourself. The test runs by itself (hands off, about a minute a perk; god mode on).\n"
                          "4. Come back and press 'Show the last results'.", wraplength=900, justify="left").pack(anchor="w", pady=6)
        r = ttk.Frame(f)
        r.pack(anchor="w", pady=4)
        ttk.Button(r, text="Test the selected perk(s)", style="Accent.TButton", command=self.test_selected).pack(side="left")
        ttk.Button(r, text="Show the last results", command=self.show_results).pack(side="left", padx=6)
        ttk.Button(r, text="Perk test status", command=lambda: self.run_switch(["status"])).pack(side="left", padx=6)
        ttk.Button(r, text="Turn the perk test off", command=self.test_off).pack(side="left", padx=6)
        self.t_out = tk.Text(f, bg=PANEL, fg=FG, relief="flat", wrap="none", font=("Consolas", 9))
        self.t_out.pack(fill="both", expand=True, pady=6)
        self.t_out.tag_configure("PASS", foreground=GOOD)
        self.t_out.tag_configure("FAIL", foreground=BAD)
        self.t_out.tag_configure("FLAT", foreground=WARN)
        self.t_out.tag_configure("STEP", foreground=WARN)
        self.t_out.tag_configure("SKIP", foreground=DIM)

    def fill_test_tab(self):
        pass

    def run_switch(self, args, then=None):
        cmd = [sys.executable.replace("pythonw.exe", "python.exe"), os.path.join(HERE, "perktest_switch.py")] + args

        def done(code, lines):
            self.t_out.insert("end", "\n".join(lines) + "\n\n")
            self.t_out.see("end")
            if then:
                then(code)
        self.t_out.insert("end", "> perktest_switch %s\n" % " ".join(args))
        self.runner.start(cmd, None, done)

    def selected_items(self):
        out = []
        for iid in self.tree.selection():
            k, n = iid.split(":")
            if k in items_ui.KINDS:
                it = self.item(k, int(n))
                if it:
                    out.append((k, it))
        if not out and self.cur and self.cur[0] in items_ui.KINDS:
            it = self.item(self.cur[0], self.cur[1])
            if it:
                out.append((self.cur[0], it))
        return out

    def test_items(self, items):
        bad = [it["name"] for k, it in items if it.get("bo7_duplicate")]
        if bad:
            messagebox.showinfo(APP, "%s is hidden (BO7 has it itself) - BO7's own one is used, nothing of ours to test." % ", ".join(bad))
            return
        new_unbuilt = [it["name"] for k, it in items if it["id"] not in self.item_saved_ids(k)]
        if new_unbuilt:
            messagebox.showinfo(APP, "%s is not in the game yet. Press 2. Put it in the game first." % ", ".join(new_unbuilt))
            return
        unsaved = [it["name"] for k, it in items if it["n"] in self.idirty[k] or it["id"] in self.irdirty[k]]
        if unsaved and not messagebox.askyesno(APP, "%s has changes that are not built yet - the game would test the OLD version.\n"
                                               "Queue the test anyway?" % ", ".join(unsaved)):
            return
        queued = self.queued_sweep()
        if queued and not messagebox.askyesno(APP, "A %s perk sweep is already queued for the next match.\n\nTesting replaces it. "
                                               "Replace it?" % queued):
            return
        self.nb.select(self.tab_test)
        ids = ",".join(IG.TEST_PREFIX[k] + str(it["n"]) for k, it in items)
        self.run_switch(["on", "--only", ids], then=lambda code: self.t_out.insert(
            "end", "Queued: %s. Now start a Zombies match in BO7; the test starts by itself.\n" % ", ".join(it["name"] for k, it in items)
            if code == 0 else "Could not queue the test (see above).\n"))

    def test_items_add(self, items, perks):
        """after a perks ONLY test was queued: queue perks + items together (one store file)"""
        if self.runner.busy:
            self.root.after(500, lambda: self.test_items_add(items, perks))
            return
        ids = ",".join([p["id"] for p in perks] + [IG.TEST_PREFIX[k] + str(it["n"]) for k, it in items])
        self.run_switch(["on", "--only", ids])

    def test_selected(self, perks=None):
        if perks is None and self.mode in items_ui.KINDS:
            items = self.selected_items()
            if not items:
                messagebox.showinfo(APP, "Select one or more in the list first.")
                return
            self.test_items(items)
            return
        if perks and isinstance(perks[0], tuple):
            self.test_items(perks)
            return
        perks = perks or self.selected_perks()
        if not perks:
            messagebox.showinfo(APP, "Select one or more of our perks in the list first.")
            return
        unsaved = [p for p in perks if p["idx"] in self.dirty or p["id"] in self.rdirty]
        if unsaved and not messagebox.askyesno(APP, "%s has changes that are not built yet - the game would test the OLD version.\n"
                                               "Queue the test anyway?" % ", ".join(p["name"] for p in unsaved)):
            return
        saved = self.saved_ids()
        new_unbuilt = [p for p in perks if p["id"] not in saved]
        if new_unbuilt:
            messagebox.showinfo(APP, "%s is not in the game yet. Press 2. Put it in the game first." % ", ".join(p["name"] for p in new_unbuilt))
            return
        queued = self.queued_sweep()
        if queued and not messagebox.askyesno(APP, "A %s perk sweep is already queued for the next match (someone set it up "
                                               "on purpose).\n\nTesting %s REPLACES it - the %s sweep will not run.\n\n"
                                               "Replace it?" % (queued, ", ".join(p["name"] for p in perks), queued)):
            return
        self.nb.select(self.tab_test)
        ids = ",".join(p["id"] for p in perks)
        self.run_switch(["on", "--only", ids], then=lambda code: self.t_out.insert(
            "end", "Queued: %s. Now start a Zombies match in BO7; the test starts by itself.\n" % ", ".join(p["name"] for p in perks)
            if code == 0 else "Could not queue the test (see above).\n"))

    def queued_sweep(self):
        """'FULL' / 'QUICK' when such a sweep is queued (perktest_switch on), else None (an ONLY test may be replaced)"""
        try:
            import perktest_switch as PS
            if os.path.isfile(PS.TRIGGER):
                with open(PS.TRIGGER, encoding="utf-8") as fh:
                    m = re.search(r'BLACKWING_PERKTEST_ON", "(\d)"', fh.read())
                if m and m.group(1) in ("1", "2"):
                    return PS.MODES[m.group(1)]
            if os.path.isfile(PS.STORE):
                with open(PS.STORE, encoding="utf-8") as fh:
                    run = str(json.load(fh).get("values", {}).get("run"))
                if run in ("1", "2"):
                    return PS.MODES[run]
        except (OSError, ValueError, ImportError, AttributeError):
            return None
        return None

    def test_off(self):
        if messagebox.askyesno(APP, "Turn the perk test off? (Any queued test - also a FULL or QUICK one someone else set up - is removed.)"):
            self.run_switch(["off"])

    def show_results(self):
        import perktest_report as PR
        perks = self.selected_perks() if self.mode == "perk" else []
        want = {p["id"] for p in perks}
        if self.mode in items_ui.KINDS:
            want = {("am" if k == "ammo" else "fu") + str(it["n"]) for k, it in self.selected_items()}
        lines, src = None, ""
        if os.path.isfile(PR.DEF_LOG):
            try:
                lines = PR.lines_from_log(PR.DEF_LOG)
                src = PR.DEF_LOG
            except OSError:
                lines = None
        if not lines and os.path.isfile(PR.DEF_JSON):
            lines, _m = PR.lines_from_json(PR.DEF_JSON)
            src = PR.DEF_JSON
        self.t_out.delete("1.0", "end")
        if not lines:
            self.t_out.insert("end", "No perk test results yet.\n")
            return
        levels, augs, other = PR.parse(lines)
        self.t_out.insert("end", "Last perk test (%s)\n" % src)
        for o in other:
            if o.startswith(("START", "DONE")):
                self.t_out.insert("end", "  " + o + "\n")
        if want:
            self.t_out.insert("end", "Showing: %s\n\n" % ", ".join(sorted(want)))
        found = 0
        for d in levels:
            if want and d["id"] not in want:
                continue
            found += 1
            self.t_out.insert("end", "%-5s " % d["verdict"], d["verdict"])
            self.t_out.insert("end", "%s %s - %s: base %s | L1 %s L2 %s L3 %s L4 %s L5 %s L6 %s %s\n" % (
                d["id"], d["name"], d["effect"], d["base"], d["v1"], d["v2"], d["v3"], d["v4"], d["v5"], d["v6"],
                ("| " + d["note"]) if d.get("note") else ""))
        for a in augs:
            if want and a["item"] not in want:
                continue
            found += 1
            self.t_out.insert("end", "%-5s " % a["v"], a["v"])
            self.t_out.insert("end", "slot %s %s %s: %s -> %s %s\n" % (a["slot"], a["label"], a["name"], a["base"], a["meas"],
                                                                       ("(" + a["det"] + ")") if a.get("det") else ""))
        if not found:
            self.t_out.insert("end", "No lines for the selected perk(s) in the last test. Was the test run after it was queued?\n")

    # ---------------------------------------------------------------- log tab / check / build
    def build_log_tab(self):
        self.log = tk.Text(self.tab_log, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=10, pady=10)
        self.log.tag_configure("PASS", foreground=GOOD)
        self.log.tag_configure("FAIL", foreground=BAD)
        self.log.tag_configure("HEAD", foreground=ACCENT, font=("Consolas", 10, "bold"))

    def log_line(self, ln):
        if ln.startswith("RESULT "):
            return
        tag = "PASS" if ln.startswith(("PASS", "4/4 ALL")) else ("FAIL" if ln.startswith(("FAIL", "STOPPED", "4/4 CHECKS FAILED")) else None)
        self.log.insert("end", ln + "\n", tag)
        self.log.see("end")

    def pending(self):
        dirty = set(self.dirty) | {p["idx"] for p in self.data["perks"] if p["id"] in self.rdirty}
        return {"perks": self.data["perks"], "dirty": sorted(dirty), "removed": self.removed,
                "research": {pid: self.research.get(pid) for pid in self.rdirty if any(p["id"] == pid for p in self.data["perks"])},
                "icon_jobs": list(self.icon_jobs.values()),
                "slot_icons": [v for k, v in self.slot_icons.items()
                               if any(s.get("icon_image") == k for e in list(self.research.values()) + list(self.ires["ammo"].values())
                                      + list(self.ires["field"].values()) for s in (e or {}).get("slots") or [])],
                "items": self.items_pending()}

    def sig(self):
        return json.dumps(self.pending(), sort_keys=True)

    def local_errors(self):
        errs = []
        for p in self.data["perks"]:
            if p["idx"] in self.dirty or p["id"] in self.rdirty:
                errs += ["%s: %s" % (p["name"], m) for l, m in self.problems_of(p) if l == "ERROR"]
        return errs + self.items_local_errors()

    def run_build(self, apply):
        if not self.py312:
            messagebox.showerror(APP, "The checks need Python 3.12 with lupa and Pillow (py -3.12). It was not found on this PC.")
            return
        errs = self.local_errors()
        if errs:
            messagebox.showwarning(APP, "Fix these first (red in the Perk / Research tabs):\n\n" + "\n".join(errs[:12]))
            return
        os.makedirs(CACHE, exist_ok=True)
        pend = os.path.join(CACHE, "pending.json")
        with open(pend, "w", encoding="utf-8") as fh:
            json.dump(self.pending(), fh, indent=1)
        sig = self.sig()
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", ("SAVE & BUILD" if apply else "CHECK (nothing in the game folders changes)") + "\n", "HEAD")
        cmd = self.py312 + [os.path.join(HERE, "perk_build.py"), "--pending", pend, "--stage", STAGE] + (["--apply"] if apply else [])
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")

        def done(code, lines):
            self.check_b.configure(state="normal")
            res = {}
            for ln in lines:
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
            if res.get("warnings"):
                self.log.insert("end", "\nNotes (do not stop the build):\n")
                for w in res["warnings"][:80]:
                    self.log.insert("end", "  " + w + "\n")
            if res.get("errors"):
                self.log.insert("end", "\nProblems:\n", "FAIL")
                for w in res["errors"][:80]:
                    self.log.insert("end", "  " + w + "\n", "FAIL")
            if not apply:
                self.check_ok = bool(res.get("ok")) and sig == self.sig()
                self.check_sig = sig
                self.update_status()
                if res.get("ok"):
                    self.say("Checks PASSED. Press 2. Put it in the game to put it in the game.")
                else:
                    messagebox.showwarning(APP, "The checks found problems - see the Build log tab.")
                return
            if res.get("ok") and res.get("applied"):
                new = res.get("new_perks") or []
                edited = [p["id"] for p in self.data["perks"] if p["idx"] in self.dirty and p["id"] not in new]
                for k in items_ui.KINDS:
                    edited += [IG.TEST_PREFIX[k] + str(it["n"]) for it in self.items[k]["items"]
                               if (it["n"] in self.idirty[k] or it["id"] in self.irdirty[k]) and IG.TEST_PREFIX[k] + str(it["n"]) not in new]
                want = (new + edited)[:6]
                self.after_build(res)
                messagebox.showinfo(APP, "Saved and built.\n\n%d file(s) changed. Backup: %s\n\nThe game picks it up the next time a match loads."
                                    % (len(res.get("changed") or []), res.get("backup")))
                if want and messagebox.askyesno(APP, "Test it in game now?\n\nThis queues the perk test for just: %s" % ", ".join(want)):
                    perks = [p for p in self.data["perks"] if p["id"] in want]
                    items = [(k, it) for k in items_ui.KINDS for it in self.items[k]["items"] if IG.TEST_PREFIX[k] + str(it["n"]) in want]
                    if perks:
                        self.test_selected(perks)
                    if items:
                        if perks:
                            self.root.after(1500, lambda: self.test_items_add(items, perks))
                        else:
                            self.test_items(items)
            else:
                self.check_ok = False
                self.update_status()
                messagebox.showwarning(APP, "Save & Build stopped - nothing was copied into the game. See the Build log tab.")
        self.runner.start(cmd, self.log_line, done)

    # 12-01 TARGET BO3: the perks as they are in the window (saved or not) -> perk_bo3_gen.py -> BO3_OUT. Check = the same
    # build + the checks; nothing goes into the BO7 game files or any BO3 mod either way.
    def run_bo3(self, apply):
        if not self.py312:
            messagebox.showerror(APP, "The BO3 output needs Python 3.12 (py -3.12). It was not found on this PC.")
            return
        errs = self.local_errors()
        if errs:
            messagebox.showwarning(APP, "Fix these first (red in the Perk / Research tabs):\n\n" + "\n".join(errs[:12]))
            return
        os.makedirs(CACHE, exist_ok=True)
        src = os.path.join(CACHE, "bo3_perks_src.json")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump({"perks": self.data["perks"]}, fh, indent=1)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", "BO3 OUTPUT -> %s%s\n" % (BO3_OUT, "" if apply else " (check)"), "HEAD")
        cmd = self.py312 + [os.path.join(HERE, "perk_bo3_gen.py"), "--perks", src, "--out", BO3_OUT, "--check"]
        if os.path.isfile(os.path.join(BO3_TOOLS, "bin", "linker_modtools.exe")):
            cmd += ["--link", BO3_TOOLS]
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")

        def done(code, lines):
            self.check_b.configure(state="normal")
            self.update_status()
            res = {}
            for ln in lines:
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
            for w in res.get("warnings") or []:
                self.log.insert("end", "  note: " + w + "\n")
            for u in res.get("untranslated") or []:
                self.log.insert("end", "  not in BO3: %s (%s)\n" % (u["id"], u["why"]), "FAIL")
            if res.get("ok"):
                messagebox.showinfo(APP, "BO3 perk pack written: %d of %d perks, %d icons.\n\n%s\n\nINSTALL.txt there has the steps."
                                    % (res.get("translated", 0), res.get("perks", 0), res.get("icons", 0), BO3_OUT))
            else:
                messagebox.showwarning(APP, "The BO3 output found problems - see the Build log tab.")
        self.runner.start(cmd, self.log_line, done)

    # 12-01 TARGET WaW / BO1 (claude-old-cod-waw-bo1): the perks in the window -> perk_oldcod_gen.py -> one old-style
    # zombiemode script (maps\_zm_bw_perks.gsc) under D:\zm_bo7_staging\<game>_export\perks. UNVERIFIED: no WaW / BO1
    # Mod Tools on this PC, so Check and Save & Build are the same (build + structure checks); nothing is installed.
    def run_oldcod(self, game):
        if not self.py312:
            messagebox.showerror(APP, "The %s output needs Python 3.12 (py -3.12). It was not found on this PC." % game)
            return
        errs = self.local_errors()
        if errs:
            messagebox.showwarning(APP, "Fix these first (red in the Perk / Research tabs):\n\n" + "\n".join(errs[:12]))
            return
        os.makedirs(CACHE, exist_ok=True)
        src = os.path.join(CACHE, "oldcod_perks_src.json")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump({"perks": self.data["perks"]}, fh, indent=1)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", "%s OUTPUT (UNVERIFIED: no %s Mod Tools on this PC)\n" % (game, game), "HEAD")
        cmd = self.py312 + [os.path.join(HERE, "perk_oldcod_gen.py"), "--game", game.lower(), "--perks", src, "--check"]
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")

        def done(code, lines):
            self.check_b.configure(state="normal")
            self.update_status()
            res = {}
            for ln in lines:
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
            for u in res.get("untranslated") or []:
                self.log.insert("end", "  not in %s: %s (%s)\n" % (game, u["id"], u["why"]), "FAIL")
            if res.get("ok"):
                messagebox.showinfo(APP, "%s perk script written: %d of %d perks.\n\n%s\n\nREADME.txt there has the install "
                                         "steps.\n%s" % (game, res.get("translated", 0), res.get("perks", 0), res.get("out"),
                                                         res.get("verified", "")))
            else:
                messagebox.showwarning(APP, "The %s output found problems - see the Build log tab." % game)
        self.runner.start(cmd, self.log_line, done)

    # 12-01 TARGET BO2 (claude-plutonium-iw4x): the perks in the window -> perk_t6_gen.py -> one plain-text GSC for BO2
    # zombies on Plutonium T6 (scripts/zm/bw_perks.gsc) under D:/zm_bo7_staging/bo2_plutonium_export/perks. Private
    # server / offline only. UNVERIFIED (Plutonium not on this PC): Check and Save & Build both build + lint; nothing installed.
    # Targets that use this path (Plutonium T6 engine): ("BO1", "BO2")
    def run_t6(self):
        if not self.py312:
            messagebox.showerror(APP, "The BO2 output needs Python 3.12 (py -3.12). It was not found on this PC.")
            return
        errs = self.local_errors()
        if errs:
            messagebox.showwarning(APP, "Fix these first (red in the Perk / Research tabs):\n\n" + "\n".join(errs[:12]))
            return
        os.makedirs(CACHE, exist_ok=True)
        src = os.path.join(CACHE, "t6_perks_src.json")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump({"perks": self.data["perks"]}, fh, indent=1)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", "BO2 (PLUTONIUM T6) OUTPUT (UNVERIFIED: Plutonium is not on this PC)\n", "HEAD")
        cmd = self.py312 + [os.path.join(HERE, "perk_t6_gen.py"), "--perks", src, "--check"]
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")

        def done(code, lines):
            self.check_b.configure(state="normal")
            self.update_status()
            res = {}
            for ln in lines:
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
            for u in res.get("untranslated") or []:
                self.log.insert("end", "  not in BO2: %s (%s)\n" % (u["id"], u["why"]), "FAIL")
            if res.get("ok"):
                messagebox.showinfo(APP, "BO2 (Plutonium) perk script written: %d of %d perks.\n\n%s\n\nREADME.txt there has "
                                         "the install steps.\n%s" % (res.get("translated", 0), res.get("perks", 0),
                                                                     res.get("out"), res.get("verified", "")))
            else:
                messagebox.showwarning(APP, "The BO2 output found problems - see the Build log tab.")
        self.runner.start(cmd, self.log_line, done)

    # MW2 / MW3 (private client targets): export this editor's current perk data
    # through the existing script-only buff adapter. This writes a staging pack;
    # it does not install or launch either game.
    def run_iw(self, game):
        if not self.py312:
            messagebox.showerror(APP, "The %s output needs Python 3.12 (py -3.12). It was not found on this PC." % GT.label_of(game))
            return
        errs = self.local_errors()
        if errs:
            messagebox.showwarning(APP, "Fix these first (red in the Perk / Research tabs):\n\n" + "\n".join(errs[:12]))
            return
        os.makedirs(CACHE, exist_ok=True)
        src = os.path.join(CACHE, game + "_perks_src.json")
        out = os.path.join(STAGE, game + "_perks")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump({"perks": self.data["perks"]}, fh, indent=1)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", "%s OUTPUT (private-client script pack; not installed)\n" % GT.label_of(game), "HEAD")
        cmd = self.py312 + [os.path.join(HERE, "iw_mods_gen.py"), "--game", game,
                            "--perks", src, "--out", out]
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")

        def done(code, lines):
            self.check_b.configure(state="normal")
            self.build_b.configure(state="normal")
            self.update_status()
            result = {}
            for line in lines:
                if line.startswith("RESULT "):
                    try:
                        rows = json.loads(line[7:])
                        result = next((row for row in rows if row.get("game") == game), {}) if isinstance(rows, list) else rows
                    except ValueError:
                        pass
            if result.get("ok") and os.path.isdir(result.get("out", "")):
                messagebox.showinfo(APP, "%s perk buff package written to:\n%s\n\nNo game files were changed." %
                                     (GT.label_of(game), result["out"]))
            else:
                self.log.insert("end", "\nExport did not complete successfully. Review the report and console output.\n", "FAIL")
        self.runner.start(cmd, self.log_line, done)

    def check(self):
        if self.target.get() == "BO3":
            self.run_bo3(apply=False)
            return
        if self.target.get() in ("WaW", "BO1"):
            self.run_oldcod(self.target.get())
            return
        if self.target.get() == "BO2":
            self.run_t6()
            return
        target_key = GT.key_of(self.target.get())
        if target_key in ("iw4x", "iw5"):
            self.run_iw(target_key)
            return
        self.run_build(apply=False)

    def save_build(self):
        if self.target.get() == "BO3":
            self.run_bo3(apply=True)
            return
        if self.target.get() in ("WaW", "BO1"):
            self.run_oldcod(self.target.get())
            return
        if self.target.get() == "BO2":
            self.run_t6()
            return
        target_key = GT.key_of(self.target.get())
        if target_key in ("iw4x", "iw5"):
            self.run_iw(target_key)
            return
        if not self.check_ok:
            # the wizard's "Save & Build now": check first, then build when it passes
            def then():
                if self.check_ok:
                    self.run_build(apply=True)
            self._after_check = then
            self.run_build(apply=False)
            self.root.after(500, self._wait_check)
            return
        if self.sig() != self.check_sig:
            self.check_ok = False
            self.update_status()
            messagebox.showinfo(APP, "Something changed after the check - press 1. Check again.")
            return
        self.run_build(apply=True)

    def _wait_check(self):
        if self.runner.busy:
            self.root.after(500, self._wait_check)
            return
        fn = getattr(self, "_after_check", None)
        self._after_check = None
        if fn:
            fn()

    def after_build(self, res):
        cur = self.cur
        new_ids = set(res.get("new_perks") or [])
        self.undo, self.dirty, self.rdirty, self.removed, self.icon_jobs, self.slot_icons = [], set(), set(), [], {}, {}
        self.check_ok = False
        if hasattr(self, "_saved_ids"):
            del self._saved_ids
        self.list_imgs = {}
        self.load_all()
        self.sync_notes = []
        self.cat_cb.configure(values=self.cats())
        self.refresh_list()
        ni = res.get("new_items") or []
        if ni:
            self.select((ni[-1]["kind"], ni[-1]["n"]))
            self.update_status()
            return
        if cur and cur[0] in items_ui.KINDS:
            if not self.item(cur[0], cur[1]):
                cur = (cur[0], self.items[cur[0]]["items"][-1]["n"])
            self.select(cur)
            self.update_status()
            return
        if new_ids:
            p = [q for q in self.data["perks"] if q["id"] in new_ids]
            if p:
                cur = ("ours", p[-1]["idx"])
        if cur and cur[0] == "ours" and not self.perk(cur[1]):
            cur = ("ours", self.data["perks"][-1]["idx"])
        self.select(cur)
        self.update_status()

    # ---------------------------------------------------------------- export
    def export(self):
        os.makedirs(EXPORT_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        cp = os.path.join(EXPORT_DIR, "perks_%s.csv" % stamp)
        mp = os.path.join(EXPORT_DIR, "perks_%s.md" % stamp)
        rows = []
        for p in self.data["perks"]:
            k = int(p["kind"])
            vals = G.level_values(k, p["value"], p.get("levels"))
            e = self.research.get(p["id"]) or {}
            slots = sorted(e.get("slots") or [], key=lambda s: int(s["slot"]))
            rows.append({"#": p["idx"], "id": p["id"], "name": p["name"], "type": "BO7 copy" if e.get("copy_of") else "ours",
                         "era": p["cat"], "price": p["cost"], "does": G.KINDS.get(k, {}).get("short", k),
                         **{"Lv.%d" % (i + 1): G.show_value(k, v) for i, v in enumerate(vals)},
                         "levels": "own" if p.get("levels") else "formula", "description": p["desc"],
                         "research": " / ".join("%d %s: %s" % (int(s["slot"]), s.get("name"), s.get("effect")) for s in slots),
                         "made with Perk Maker": "yes" if p.get("made_by") == "perk_maker" else ""})
        for s in self.stock:
            rows.append({"#": "", "id": s["id"], "name": s["name"], "type": "BO7 stock", "era": "BO7", "price": "", "does": "BO7's own",
                         **{"Lv.%d" % i: "" for i in range(1, 7)}, "levels": "", "description": s["desc"], "research": "BO7's own tree",
                         "made with Perk Maker": ""})
        for k in items_ui.KINDS:
            for it in self.items[k]["items"]:
                e = self.ires[k].get(it["id"]) or {}
                slots = sorted(e.get("slots") or [], key=lambda s: int(s["slot"]))
                beh = self.behs[k].get(int(it.get("behavior") or it["n"]), {})
                st = ", ".join("%s %d%%" % (a, b) for a, b in zip(IG.STRENGTH[k], IG.strength_of(k, it)) if b != 100)
                rows.append({"#": "%s%d" % (IG.TEST_PREFIX[k], it["n"]), "id": it["id"], "name": it["name"],
                             "type": IG.KIND_WORD[k] + (" (BO7 has it: hidden)" if it.get("bo7_duplicate") else ""),
                             "era": "", "price": ("cooldown %s s" % it.get("cd")) if k == "field" else "",
                             "does": "works like " + beh.get("name", "?") + ((" - " + st) if st else ""),
                             **{"Lv.%d" % i: "" for i in range(1, 7)}, "levels": "", "description": it["desc"],
                             "research": " / ".join("%d %s: %s" % (int(s["slot"]), s.get("name"), s.get("effect")) for s in slots),
                             "made with Perk Maker": "yes" if it.get("made_by") == "perk_maker" else ""})
        cols = list(rows[0].keys())
        with open(cp, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        md = ["# Blackwing perks (%s)" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "",
              "%d of ours, %d BO7 stock. Made by Blackwing Perk Maker." % (len(self.data["perks"]), len(self.stock)), "",
              "| " + " | ".join(c for c in cols if c != "research") + " |", "|" + "---|" * (len(cols) - 1)]
        for r in rows:
            md.append("| " + " | ".join(str(r[c]).replace("|", "/") for c in cols if c != "research") + " |")
        with open(mp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(md) + "\n")
        self.say("Exported %s and %s" % (cp, mp))
        try:
            os.startfile(EXPORT_DIR)
        except OSError:
            pass

    # ---------------------------------------------------------------- effect requests
    def build_req_tab(self):
        t = self.tab_req
        f = ttk.Frame(t)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        ttk.Label(f, text="Effects the 17 types cannot do yet", style="Big.TLabel").pack(anchor="w")
        ttk.Label(f, text="Ask for a new effect here. It is saved in data\\perk_requests.json for a coder / agent to build. "
                          "Once built (status 'built' + a kind number), it shows up in 'What it does'.", style="Dim.TLabel",
                  wraplength=900).pack(anchor="w")
        ttk.Button(f, text="Request a new effect type...", command=self.request_form).pack(anchor="w", pady=6)
        self.req_list = tk.Text(f, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10))
        self.req_list.pack(fill="both", expand=True)
        self.fill_req()

    def fill_req(self):
        d = G.load_requests()
        self.req_list.delete("1.0", "end")
        if not d.get("requests"):
            self.req_list.insert("end", "No requests yet.")
        for r in d.get("requests", []):
            self.req_list.insert("end", "[%s] %s  (%s, by %s)\n    %s\n    example: %s\n\n" % (
                r.get("status", "open").upper(), r.get("name"), r.get("date"), r.get("asked_by"), r.get("what"), r.get("example") or "-"))

    def request_form(self):
        w = tk.Toplevel(self.root)
        w.title("Request a new effect type")
        w.configure(bg=BG)
        w.transient(self.root)
        w.geometry("640x420")
        f = ttk.Frame(w)
        f.pack(fill="both", expand=True, padx=14, pady=12)
        ttk.Label(f, text="A short name for the effect (e.g. 'Freeze on hit'):").pack(anchor="w")
        nv = tk.StringVar()
        ttk.Entry(f, textvariable=nv, width=60).pack(anchor="w", pady=(2, 10))
        ttk.Label(f, text="What should it do in the game? Plain words are fine:").pack(anchor="w")
        tx = tk.Text(f, height=6, bg=PANEL, fg=FG, insertbackground=FG, wrap="word")
        tx.pack(fill="x", pady=(2, 10))
        ttk.Label(f, text="An example perk that would use it (name + one line):").pack(anchor="w")
        ev = tk.StringVar()
        ttk.Entry(f, textvariable=ev, width=80).pack(anchor="w", pady=(2, 10))
        ttk.Label(f, text="Asked by:").pack(anchor="w")
        av = tk.StringVar(value="owner")
        ttk.Entry(f, textvariable=av, width=20).pack(anchor="w", pady=(2, 10))

        def save():
            if not nv.get().strip() or not tx.get("1.0", "end").strip():
                messagebox.showinfo(APP, "Give it a name and say what it should do.", parent=w)
                return
            d = G.load_requests()
            n = len(d.get("requests", [])) + 1
            d.setdefault("requests", []).append({"id": "req_%03d" % n, "name": nv.get().strip(), "what": tx.get("1.0", "end").strip(),
                                                 "example": ev.get().strip(), "asked_by": av.get().strip() or "owner",
                                                 "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "status": "open",
                                                 "kind": None, "short": None, "mode": None})
            G.save_requests(d)
            self.fill_req()
            w.destroy()
            self.say("Request saved to " + G.REQUESTS_JSON)
        ttk.Button(f, text="Save the request", style="Accent.TButton", command=save).pack(anchor="e")

    def on_close(self):
        n = len(self.dirty) + len(self.rdirty) + len(self.removed) + self.items_dirty_count()
        if n and not messagebox.askyesno(APP, "You have changes that are not built yet. Close anyway and lose them?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    try:
        App(root)
    except FileNotFoundError as e:              # a PC without the Blackwing menu mod: say it, no error window
        root.withdraw()
        how = "start this tool with --settings" if bw_paths.frozen() else "run  py -3.12 bw_paths.py --setup  in the tools folder"
        messagebox.showerror(APP, "This tool reads and changes the perks of the Blackwing menu mod, and this file of the mod is not there:\n\n%s\n\n"
                             "Put the Blackwing menu mod into Kronos first. If your Kronos is in another folder, %s. "
                             "No file of the game was changed." % (e.filename, how), parent=root)
        root.destroy()
        raise SystemExit(2) from None
    root.mainloop()


if __name__ == "__main__":
    main()
