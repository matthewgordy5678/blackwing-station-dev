"""Blackwing Weapon Tool (was: Gun Tool, Weapon Maker; 12-01 owner: "put it under gun tool") - make and edit Blackwing Station guns
for BO7 (Kronos) without commands or code. Tabs: Weapon, Gun Gauntlet, Checks, Test, Build log + the Gun Tool tabs
Mystery Box, Wall Guns, Pack-a-Punch, Rarity, Armory (tools\\gun_tool_tabs.py; their own Save & Build bar).
Double-click the desktop shortcut "Blackwing Weapon Tool" (or: pyw -3.12 weapon_maker.pyw).
12-22 pages (bw_armory_ui.py): ARMORY (which BO3 guns are really in the game: View / Install / Update / Remove, undo), CONVERT (any gun of
your BO3 and its mods), HISTORY, SETTINGS. This file is the WORKBENCH page, with everything it had. --classic = only this old window.
 main pc helper WEAPON MAKER, 11-29.

What it edits: data\\weapons_map.json (the source of truth): our name, PaP name, rarity, the BO7 gun(s) it becomes,
box weights (Star Wars / Harvest theme), wall cost, wonder effect + numbers, saber element + Awakened kills, the Gun
Gauntlet ladder. Save & Build (tools\\weapon_build.py, run with py -3.12) writes zm_blackwing_weapons.gsc +
blackwing_weapons_post.lua with the generator's own writers into a stage folder, runs every check (lupa on the Lua,
acts gscc + 0 GetZero on the GSC), copies only when all pass and BO7 is closed, after a backup to
<backups>\\<MMDD_HHMM>_weaponmaker\\, and packs the scripts for BO7 (gsc_bundle.py). When a step fails every file is put back.
It never starts the game and makes no Drive zip.
Every gun on this page is an existing BO7 gun with OUR name and our effects. The real BO3 guns (new 3D models) are on the
ARMORY and CONVERT pages.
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
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import weapon_build as WB  # noqa: E402
import gun_tool_tabs as GTT  # noqa: E402
import gun_hands_tab as GHT  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)

W = WB.W
APP = "Blackwing Weapon Tool"
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingWeaponMaker")
STAGE = os.path.join(CACHE, "stage")
PY312_CANDIDATES = [[sys.executable.replace("pythonw.exe", "python.exe")],
                    ] + bw_paths.python312_candidates(include_configured=False)
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"

KIND_FILTERS = ["All weapons", "Star Wars", "Wonder weapons", "Holiday", "Classic", "Lightsabers", "BO7 native + equipment",
                "Made with Weapon Maker", "Changed (not saved)", "Has problems"]
WHERE_FILTERS = ["Anywhere", "In the Mystery Box", "Wall buy", "Gun Gauntlet", "Give row (Settings > ARMORY)", "Wonder / build / EE"]
CLASS_WORDS = {"ar": "Assault rifle", "dm": "Marksman", "sm": "SMG", "sh": "Shotgun", "lm": "LMG", "sn": "Sniper", "pi": "Pistol",
               "la": "Launcher", "sl": "Special", "me": "Melee", "ww": "Wonder weapon"}
NEW_GROUPS = [("sw", "Star Wars gun"), ("ww", "Wonder weapon"), ("hol", "Holiday gun"), ("cl1", "Classic: rifle / LMG / sniper / launcher"),
              ("cl2", "Classic: SMG / shotgun / pistol"), ("saber", "Lightsaber")]


def gname(g):
    return WB.GROUPS.get(g, (g,))[0]


def rarity_label(r):
    return "%d  %s" % (r, WB.RARITY[r]) if isinstance(r, int) and 0 <= r <= 5 else str(r)


def rarity_from_label(s):
    m = re.match(r"^(\d)", s or "")
    return int(m.group(1)) if m else 0


def as_int(s, default=None):
    try:
        return int(round(float(str(s).strip().replace("%", ""))))
    except (TypeError, ValueError):
        return default


def fmt_arg(unit, v):
    if unit == "s10":
        return ("%.1f" % (v / 10.0)) if isinstance(v, int) else str(v)
    return str(v)


def parse_arg(unit, s):
    try:
        f = float(str(s).strip().replace("%", "").replace("s", ""))
    except ValueError:
        return None
    return int(round(f * 10)) if unit == "s10" else int(round(f))


def box_tab_rules():
    """box lists saved on the Mystery Box tab decide the whole box: the weights of the Weapon page do nothing then"""
    return os.path.isfile(GTT.C.LISTS_JSON)


def box_note():
    return "Set in the Mystery Box tab: your box lists decide what the box gives." if box_tab_rules() else (
        "These two count only while 'Star Wars Guns' is ON in the game's settings (Settings > ARMORY). It starts OFF.")


KEPT = ("\n\nWhat you changed here in the meantime is still in the window. It is NOT in the game yet: press 1. Check, then 2. Save & Build.")
UNIT_WORD = {"s10": "seconds", "pct": "%", "r": "units (40 = about 1 m)", "n": ""}


# ===================================================================================================== helpers
class Runner:
    """runs a command in a thread; lines go to a queue the window drains"""

    def __init__(self, app):
        self.app = app
        self.q = queue.Queue()
        self.busy = False
        self.job = None                                     # "Save & Build" / "Undo" while that writes into the game

    def start(self, cmd, on_line, on_done, cwd=HERE, job=None):
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return False
        self.busy, self.job = True, job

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

    def pump(self):
        try:
            while True:
                what, fn, arg = self.q.get_nowait()
                if what == "done":
                    self.busy, self.job = False, None
                if fn:
                    try:
                        fn(*arg) if what == "done" else fn(arg)
                    except Exception as e:  # noqa: BLE001
                        print("callback error", e)
        except queue.Empty:
            pass
        self.app.root.after(100, self.pump)


def find_py312():
    """a Python with lupa (the Lua check needs it)"""
    for c in PY312_CANDIDATES:
        if len(c) == 1 and not os.path.isfile(c[0]):
            continue
        try:
            r = subprocess.run(c + ["-c", "import lupa"], capture_output=True, timeout=30, creationflags=NOWIN)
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


# ===================================================================================================== effect editor
class EffectEditor(ttk.Frame):
    """up to 3 effects (kind + numbers), only the effects the GSC supports. on_change(fx_string)."""

    def __init__(self, parent, on_change, saber=False):
        super().__init__(parent)
        self.on_change = on_change
        self.saber = saber
        self.parts = []          # [kind, [args], original arg count]
        self.lock = False

    def set(self, fx, saber=None):
        if saber is not None:
            self.saber = saber
        self.parts = [[k, list(a), len(a)] for k, a in WB.fx_parts(fx)]
        if self.saber and not any(p[0] == "saber" for p in self.parts):
            self.parts.insert(0, ["saber", [1, 50], 2])
        self.draw()

    def fx(self):
        out = []
        for kind, args, n0 in self.parts:
            spec = WB.FX_KINDS.get(kind)
            if not spec:
                out.append((kind, args))
                continue
            defaults = [a[2] for a in spec[2]]
            keep = n0
            for i, v in enumerate(args):
                if i >= keep and (i >= len(defaults) or v != defaults[i]):
                    keep = i + 1
            out.append((kind, args[:max(keep, 0)]))
        return WB.fx_join(out)

    def draw(self):
        self.lock = True
        for w in self.winfo_children():
            w.destroy()
        kinds = [k for k in WB.FX_ORDER if k != "saber"]
        for n, part in enumerate(self.parts):
            kind, args, _n0 = part
            box = ttk.LabelFrame(self, text=("Lightsaber" if kind == "saber" else "Effect %d" % (n + 1 - (1 if self.saber else 0))))
            box.pack(fill="x", pady=4)
            top = ttk.Frame(box)
            top.pack(fill="x", padx=6, pady=(4, 2))
            spec = WB.FX_KINDS.get(kind)
            if kind == "saber":
                ttk.Label(top, text=spec[1], style="Dim.TLabel", wraplength=560).pack(side="left")
            else:
                kv = tk.StringVar(value=spec[0] if spec else kind)
                cb = ttk.Combobox(top, textvariable=kv, state="readonly", width=26, values=[WB.FX_KINDS[k][0] for k in kinds])
                cb.pack(side="left")
                cb.bind("<<ComboboxSelected>>", lambda e, n=n, kv=kv: self.change_kind(n, kv.get()))
                ttk.Label(top, text=spec[1] if spec else "not an effect the game knows", style="Dim.TLabel",
                          wraplength=420).pack(side="left", padx=8)
                ttk.Button(top, text="Remove", command=lambda n=n: self.remove(n)).pack(side="right")
            if not spec:
                continue
            grid = ttk.Frame(box)
            grid.pack(fill="x", padx=6, pady=(0, 6))
            for i, (nm, unit, d, lo, hi) in enumerate(spec[2]):
                v = args[i] if i < len(args) else d
                ttk.Label(grid, text=nm).grid(row=i, column=0, sticky="w", padx=(0, 8), pady=1)
                if kind == "saber" and i == 0:
                    ev = tk.StringVar(value=WB.SABER_ELEMENTS.get(v, str(v)))
                    cb = ttk.Combobox(grid, textvariable=ev, state="readonly", width=30, values=list(WB.SABER_ELEMENTS.values()))
                    cb.grid(row=i, column=1, sticky="w")
                    cb.bind("<<ComboboxSelected>>", lambda e, n=n, ev=ev: self.set_arg(n, 0, [k for k, s in WB.SABER_ELEMENTS.items() if s == ev.get()][0]))
                    continue
                ev = tk.StringVar(value=fmt_arg(unit, v))
                ent = ttk.Entry(grid, textvariable=ev, width=8)
                ent.grid(row=i, column=1, sticky="w")
                ttk.Label(grid, text="%s   (sane: %s to %s%s)" % (UNIT_WORD[unit], fmt_arg(unit, lo), fmt_arg(unit, hi),
                                                                  "" if unit != "s10" else " s"), style="Dim.TLabel").grid(
                    row=i, column=2, sticky="w", padx=6)
                ev.trace_add("write", lambda *a, n=n, i=i, ev=ev, unit=unit: self.typed(n, i, ev, unit))
        row = ttk.Frame(self)
        row.pack(fill="x", pady=2)
        n_fx = len([p for p in self.parts if p[0] != "saber"])
        if n_fx < 3:
            ttk.Button(row, text="+ Add an effect", command=self.add).pack(side="left")
        ttk.Label(row, text=WB.NOT_POSSIBLE, style="Dim.TLabel", wraplength=520).pack(side="left", padx=10)
        self.lock = False

    def typed(self, n, i, ev, unit):
        if self.lock:
            return
        v = parse_arg(unit, ev.get())
        if v is None:
            return
        self.set_arg(n, i, v, redraw=False)

    def set_arg(self, n, i, v, redraw=False):
        kind, args, n0 = self.parts[n]
        spec = WB.FX_KINDS[kind]
        while len(args) <= i:
            args.append(spec[2][len(args)][2])
        args[i] = v
        self.on_change(self.fx())
        if redraw:
            self.draw()

    def change_kind(self, n, label):
        k = [k for k, s in WB.FX_KINDS.items() if s[0] == label][0]
        if self.parts[n][0] == k:
            return
        self.parts[n] = [k, [a[2] for a in WB.FX_KINDS[k][2]], len(WB.FX_KINDS[k][2])]
        self.on_change(self.fx())
        self.draw()

    def add(self):
        self.parts.append(["stun", [15], 1])
        self.on_change(self.fx())
        self.draw()

    def remove(self, n):
        del self.parts[n]
        self.on_change(self.fx())
        self.draw()


# ===================================================================================================== stem picker
class StemList(ttk.Frame):
    """the BO7 guns a weapon becomes, in order (first one the map can build wins)"""

    def __init__(self, parent, on_change):
        super().__init__(parent)
        self.on_change = on_change
        self.stems = []
        bf = ttk.Frame(self)                        # first: the buttons keep their room in a small window
        bf.pack(side="right", fill="y", padx=(6, 0))
        lf = ttk.Frame(self)
        lf.pack(side="left", fill="both", expand=True)
        self.lb = tk.Listbox(lf, height=4, bg=PANEL, fg=FG, selectbackground="#0e7490", relief="flat", font=("Segoe UI", 10),
                             activestyle="none", exportselection=False)
        self.lb.pack(fill="both", expand=True)
        add = ttk.Frame(lf)
        add.pack(fill="x", pady=(4, 0))
        self.cls = tk.StringVar(value="All classes")
        cc = ttk.Combobox(add, textvariable=self.cls, state="readonly", width=14,
                          values=["All classes"] + list(CLASS_WORDS.values()))
        cc.pack(side="left")
        self.pick = tk.StringVar()
        self.pick_cb = ttk.Combobox(add, textvariable=self.pick, state="readonly", width=58)
        ttk.Button(add, text="Add", command=self.add).pack(side="right")
        self.pick_cb.pack(side="left", padx=4, fill="x", expand=True)
        cc.bind("<<ComboboxSelected>>", lambda e: self.fill_pick())
        self.fill_pick()
        ttk.Button(bf, text="Up", width=8, command=lambda: self.move(-1)).pack(pady=1)
        ttk.Button(bf, text="Down", width=8, command=lambda: self.move(1)).pack(pady=1)
        ttk.Button(bf, text="Remove", width=8, command=self.remove).pack(pady=1)

    def fill_pick(self):
        c = self.cls.get()
        want = [k for k, v in CLASS_WORDS.items() if v == c]
        stems = [s for s in W.BO7 if not want or W.BO7[s][1] == want[0]]
        self.pick_cb.configure(values=[WB.stem_label(s) for s in stems])

    def set(self, stems):
        self.stems = list(stems)
        self.draw()

    def draw(self):
        self.lb.delete(0, "end")
        for i, s in enumerate(self.stems):
            self.lb.insert("end", "%d. %s" % (i + 1, WB.stem_label(s)))
            if s not in W.BO7:
                self.lb.itemconfigure(i, fg=BAD)
            elif WB.stem_map(s) != "all":
                self.lb.itemconfigure(i, fg=WARN)

    def add(self):
        s = self.pick.get().split(" - ")[0].strip()
        if not s or s in self.stems:
            return
        self.stems.append(s)
        self.draw()
        self.on_change(list(self.stems))

    def move(self, d):
        sel = self.lb.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + d
        if not 0 <= j < len(self.stems):
            return
        self.stems[i], self.stems[j] = self.stems[j], self.stems[i]
        self.draw()
        self.lb.selection_set(j)
        self.on_change(list(self.stems))

    def remove(self):
        sel = self.lb.curselection()
        if not sel or len(self.stems) <= 1:
            if sel:
                messagebox.showinfo(APP, "A gun needs at least one BO7 gun. Add the new one first, then remove this one.")
            return
        del self.stems[sel[0]]
        self.draw()
        self.on_change(list(self.stems))


# ===================================================================================================== wizard
class NewWeaponWizard(tk.Toplevel):
    STEPS = ["Base BO7 gun", "Name", "Kind + rarity", "Effect", "Where it appears", "Review"]

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("NEW WEAPON - step by step")
        self.configure(bg=BG)
        self.geometry("940x640")
        self.transient(app.root)
        self.g = {"stems": [], "name": "", "pap": "", "group": "sw", "rarity": 2, "fx": "-", "box_sw": 3, "box_hv": 0,
                  "wall": 0, "rung": 0, "map": "all", "star_wars": True}
        self.pap_touched = False
        self.step = 0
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
        self.build_b = ttk.Button(nav, text="Add + Save & Build now", command=lambda: self.finish(True), style="Accent.TButton")
        self.back_b = ttk.Button(nav, text="<  Back", command=self.back)
        self.back_b.pack(side="right", padx=6)
        ttk.Button(nav, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.show()

    def show(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.msg.configure(text="")
        self.step_lbl.configure(text="Step %d of %d: %s" % (self.step + 1, len(self.STEPS), self.STEPS[self.step]))
        self.dots.configure(text="  ".join(("[%s]" if i == self.step else "%s") % s for i, s in enumerate(self.STEPS)))
        self.back_b.configure(state="normal" if self.step else "disabled")
        last = self.step == len(self.STEPS) - 1
        self.next_b.configure(text="Add (build later)" if last else "Next  >")
        if last:
            self.build_b.pack(side="right", padx=6)
        else:
            self.build_b.pack_forget()
        getattr(self, "s%d" % self.step)()

    def back(self):
        if self.step:
            self.step -= 1
            self.show()

    def next(self):
        err = self.check_step()
        if err:
            self.msg.configure(text=err)
            return
        if self.step < len(self.STEPS) - 1:
            self.step += 1
            self.show()
        else:
            self.finish(False)

    def check_step(self):
        g = self.g
        if self.step == 0 and not g["stems"]:
            return "Pick the BO7 gun it becomes."
        if self.step == 1:
            if not g["name"].strip():
                return "Give it a name (players see it by the ammo counter)."
            names = {x["our_name"].strip().lower() for x in self.app.data["guns"] if WB.give_able(x)}
            if g["name"].strip().lower() in names:
                return "Another gun already has that name."
        return None

    # step 0
    def s0(self):
        ttk.Label(self.body, text="Which BO7 gun does it become? It looks and shoots like this BO7 gun and carries OUR name and effects. "
                                  "Real BO3 guns with their own model are on the Armory and Convert pages.", wraplength=880).pack(anchor="w")
        ttk.Label(self.body, text="Orange = only on one map. Then add an every-map gun under it, so other maps can still give it. "
                                  "The first gun in the list that the map can build is used.", style="Dim.TLabel", wraplength=880).pack(anchor="w", pady=(2, 8))
        sl = StemList(self.body, lambda st: self.g.__setitem__("stems", st))
        sl.pack(fill="x")
        sl.set(self.g["stems"])

    # step 1
    def s1(self):
        f = ttk.Frame(self.body)
        f.pack(fill="x")
        ttk.Label(f, text="Its name (by the ammo counter):").grid(row=0, column=0, sticky="w", pady=4)
        nv = tk.StringVar(value=self.g["name"])
        ttk.Entry(f, textvariable=nv, width=40).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(f, text="Pack-a-Punch name:").grid(row=1, column=0, sticky="w", pady=4)
        pv = tk.StringVar(value=self.g["pap"] or (self.g["name"] + " (Upgraded)" if self.g["name"] else ""))
        ttk.Entry(f, textvariable=pv, width=40).grid(row=1, column=1, sticky="w", padx=6)

        def upd(*a):
            self.g["name"] = nv.get()
            if not self.pap_touched:
                pv.set(nv.get().strip() + " (Upgraded)" if nv.get().strip() else "")

        def pupd(*a):
            if pv.get() != (nv.get().strip() + " (Upgraded)" if nv.get().strip() else ""):
                self.pap_touched = True
            self.g["pap"] = pv.get()
        nv.trace_add("write", upd)
        pv.trace_add("write", pupd)

    # step 2
    def s2(self):
        g = self.g
        f = ttk.Frame(self.body)
        f.pack(fill="x")
        ttk.Label(f, text="What kind of gun is it? (it decides its Settings > ARMORY row)", style="Big.TLabel").pack(anchor="w")
        gv = tk.StringVar(value=g["group"])
        extra = ttk.Frame(self.body)

        def kind_changed():
            g["group"] = gv.get()
            if g["group"] in ("sw", "saber"):
                g["star_wars"] = True
            elif g["group"] in ("cl1", "cl2"):
                g["star_wars"] = False
            draw_extra()
        for k, t in NEW_GROUPS:
            ttk.Radiobutton(f, text=t, value=k, variable=gv, command=kind_changed).pack(anchor="w", padx=10)
        extra.pack(fill="x", pady=8)

        def draw_extra():
            for w in extra.winfo_children():
                w.destroy()
            if g["group"] in ("ww", "hol"):
                sv = tk.BooleanVar(value=g["star_wars"])
                ttk.Checkbutton(extra, text="Star Wars themed (never shown on Harvest)", variable=sv,
                                command=lambda: g.__setitem__("star_wars", sv.get())).pack(anchor="w")
            if g["group"] == "hol":
                ttk.Label(extra, text="Which holiday map:").pack(anchor="w", pady=(6, 0))
                mv = tk.StringVar(value=g["map"] if g["map"] in WB.HOLIDAY_MAPS else "harvest")
                g["map"] = mv.get()
                for k, t in WB.HOLIDAY_MAPS.items():
                    ttk.Radiobutton(extra, text=t, value=k, variable=mv, command=lambda: g.__setitem__("map", mv.get())).pack(anchor="w", padx=10)
            elif g["map"] != "all":
                g["map"] = "all"
        draw_extra()
        r = ttk.Frame(self.body)
        r.pack(fill="x", pady=8)
        ttk.Label(r, text="Rarity (the colour of the name):", style="Big.TLabel").pack(anchor="w")
        rv = tk.IntVar(value=g["rarity"])
        for i, w in enumerate(WB.RARITY):
            tk.Radiobutton(r, text=w, value=i, variable=rv, fg=WB.RARITY_RGB[i], bg=BG, selectcolor=PANEL, activebackground=BG,
                           activeforeground=WB.RARITY_RGB[i], font=("Segoe UI", 10, "bold"),
                           command=lambda: g.__setitem__("rarity", rv.get())).pack(side="left", padx=6)

    # step 3
    def s3(self):
        ttk.Label(self.body, text="What happens when it hits a zombie? (only effects the game really does)", style="Big.TLabel").pack(anchor="w")
        sf = ScrollFrame(self.body)
        sf.pack(fill="both", expand=True)
        ed = EffectEditor(sf.inner, lambda fx: self.g.__setitem__("fx", fx), saber=self.g["group"] == "saber")
        ed.pack(fill="x")
        ed.set(self.g["fx"])

    # step 4
    def s4(self):
        g = self.g
        f = ttk.Frame(self.body)
        f.pack(fill="x")
        row = WB.W.ROWS[[k for k, _n, _d in WB.W.ROWS].index(g["group"])]
        ttk.Label(f, text="It always gets a give row in Settings > ARMORY > '%s'." % row[1], style="Good.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(f, text="Mystery Box weight, Star Wars theme (0 = not in the box):").grid(row=1, column=0, sticky="w")
        sv = tk.StringVar(value=str(g["box_sw"]))
        ss = ttk.Spinbox(f, from_=0, to=50, textvariable=sv, width=6)
        ss.grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(f, text="Mystery Box weight, Harvest theme:").grid(row=2, column=0, sticky="w", pady=4)
        hv = tk.StringVar(value="0" if g["star_wars"] else str(g["box_hv"]))
        hs = ttk.Spinbox(f, from_=0, to=50, textvariable=hv, width=6)
        hs.grid(row=2, column=1, sticky="w", padx=6)
        if g["star_wars"]:
            hs.configure(state="disabled")
            g["box_hv"] = 0
            ttk.Label(f, text="Star Wars gun: never in the Harvest box (Harvest = no Star Wars).", style="Warn.TLabel").grid(
                row=2, column=2, sticky="w")
        if box_tab_rules():
            ss.configure(state="disabled")
            hs.configure(state="disabled")
        ttk.Label(f, text=box_note(), style="Warn.TLabel", wraplength=880, justify="left").grid(row=3, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Wall cost (for the sheet; BO7 wall buys keep their BO7 price):").grid(row=4, column=0, sticky="w", pady=4)
        wv = tk.StringVar(value=str(g["wall"]))
        ttk.Entry(f, textvariable=wv, width=8).grid(row=4, column=1, sticky="w", padx=6)
        ttk.Label(f, text="Gun Gauntlet rung:").grid(row=5, column=0, sticky="w", pady=4)
        gg = WB.gauntlet_of(self.app.data)
        by = {x["key"]: x for x in self.app.data["guns"]}
        opts = ["Not on the ladder"] + ["Rung %d (replaces %s)" % (i + 1, by[k]["our_name"] if k in by else k) for i, k in enumerate(gg)]
        rv = tk.StringVar(value=opts[g["rung"]] if g["rung"] < len(opts) else opts[0])
        ttk.Combobox(f, textvariable=rv, state="readonly", width=44, values=opts).grid(row=5, column=1, columnspan=2, sticky="w", padx=6)

        def upd(*a):
            g["box_sw"] = as_int(sv.get(), 0)
            if not g["star_wars"]:
                g["box_hv"] = as_int(hv.get(), 0)
            g["wall"] = as_int(wv.get(), 0)
            g["rung"] = opts.index(rv.get()) if rv.get() in opts else 0
        for v in (sv, hv, wv, rv):
            v.trace_add("write", upd)

    def make(self):
        g = self.g
        x = WB.new_gun(self.app.data, g["name"].strip(), g["stems"], g["group"], g["rarity"], g["fx"], g["box_sw"],
                       g["box_hv"] if not g["star_wars"] else 0, g["wall"], g["pap"].strip() or None, g["map"],
                       star_wars=g["star_wars"] if g["group"] in ("ww", "hol") else None)
        return x

    # step 5
    def s5(self):
        x = self.make()
        g = self.g
        trial = copy.deepcopy(self.app.data)
        trial["guns"].append(x)
        if g["rung"]:
            gg = WB.gauntlet_of(trial)
            gg[g["rung"] - 1] = x["key"]
            WB.set_gauntlet_where(trial, gg)
        WB.recompute(trial)
        probs = [p for p in WB.validate(trial, {x["key"]}) if p[1] in (x["key"], "gauntlet")]
        txt = tk.Text(self.body, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10), height=20)
        txt.pack(fill="both", expand=True)
        txt.tag_configure("BAD", foreground=BAD)
        txt.tag_configure("WARN", foreground=WARN)
        txt.tag_configure("R", foreground=WB.RARITY_RGB[x["rarity"]], font=("Segoe UI", 12, "bold"))
        txt.insert("end", x["our_name"] + "\n", "R")
        txt.insert("end", "Pack-a-Punch: %s\nKind: %s   Rarity: %s\nBO7 gun(s), first that loads wins: %s\nEffect: %s\n"
                   "Box weight: Star Wars %d / Harvest %d   Wall cost: %s\nGun Gauntlet: %s\nKey: %s\n\n" % (
                       x["pap_name"], gname(x["group"]), WB.RARITY[x["rarity"]], " > ".join(WB.stem_label(s) for s in x["bo7_stems"]),
                       WB.fx_words(x["fx"]), x["box_sw"], x["box_hv"], x["wall_cost"] or "-",
                       ("rung %d" % g["rung"]) if g["rung"] else "not on the ladder", x["key"]))
        if not probs:
            txt.insert("end", "No problems found.\n")
        for lvl, _k, m in probs:
            txt.insert("end", "%s  %s\n" % ("PROBLEM" if lvl == "ERROR" else "note", m), "BAD" if lvl == "ERROR" else "WARN")
        txt.configure(state="disabled")
        self.errors = [m for lvl, _k, m in probs if lvl == "ERROR"]

    def finish(self, build):
        if getattr(self, "errors", None):
            self.msg.configure(text="Fix the problems first (Back).")
            return
        x = self.make()
        self.app.add_gun(x, self.g["rung"])
        self.destroy()
        if build:
            self.app.save_build()


# ===================================================================================================== app
class App:
    def __init__(self, root, parent=None, open_armory=None):
        self.root, self.open_armory = root, open_armory         # open_armory: shows the Armory page (only the new window has one)
        self.parent = parent if parent is not None else root    # 12-22: a page of the new window, or the whole old window
        if parent is None:
            root.title(APP)
            root.geometry("1420x880")
            root.minsize(1120, 700)
            root.configure(bg=BG)
        self.style()
        self.runner = Runner(self)
        self.py312 = None
        self.undo = []
        self.check_ok = False
        self.check_sig = None
        self.cur = None
        self.form_lock = False
        self.drag_from = None
        self.load_all()
        self.build_ui()
        self.refresh_list()
        self.runner.pump()
        threading.Thread(target=self._find_py, daemon=True).start()
        if self.data["guns"]:
            first = [g for g in self.data["guns"] if WB.give_able(g)]
            self.select((first or self.data["guns"])[0]["key"])

    # ---------------------------------------------------------------- data
    def load_all(self):
        self.data = WB.load_data()
        self.orig = copy.deepcopy(self.data)
        self.orig_by = {g["key"]: json.dumps(g, sort_keys=True) for g in self.orig["guns"]}
        self.waiting = WB.not_in_game()         # saved before, but BO7 does not have it (an old save, or a save that broke off)

    def gun(self, key):
        for g in self.data["guns"]:
            if g["key"] == key:
                return g
        return None

    def changed_keys(self):
        now = {g["key"]: json.dumps(g, sort_keys=True) for g in self.data["guns"]}
        out = {k for k, v in now.items() if self.orig_by.get(k) != v}
        out |= {k for k in self.orig_by if k not in now}
        return out

    def gauntlet_changed(self):
        return WB.gauntlet_of(self.data) != WB.gauntlet_of(self.orig)

    def pending(self):
        ch = self.changed_keys()
        by = {g["key"]: g for g in self.data["guns"]}
        return {"guns": {k: by.get(k) for k in sorted(ch)},
                "order": [g["key"] for g in self.data["guns"] if g["key"] not in self.orig_by],
                "gauntlet": WB.gauntlet_of(self.data) if self.gauntlet_changed() else None}

    def n_changes(self):
        return len(self.changed_keys()) + (1 if self.gauntlet_changed() else 0)

    def _find_py(self):
        self.py312 = find_py312() or False
        self.runner.q.put(("line", lambda _x: self.update_status(), None))   # Tk only on the window's thread

    # ---------------------------------------------------------------- undo
    def snapshot(self, label, key=None, coalesce=False):
        last = self.undo[-1] if self.undo else None
        if coalesce and last and last["label"] == label and last["key"] == key and time.time() - last["t"] < 2.0:
            last["t"] = time.time()
            return
        self.undo.append({"label": label, "key": key, "t": time.time(), "guns": copy.deepcopy(self.data["guns"]),
                          "gauntlet": list(WB.gauntlet_of(self.data))})
        del self.undo[:-80]

    def do_undo(self):
        if not self.undo:
            return
        u = self.undo.pop()
        self.data["guns"] = u["guns"]
        self.data["gauntlet"] = u["gauntlet"]
        WB.recompute(self.data)
        if u["key"] and self.gun(u["key"]):
            self.cur = u["key"]
        elif self.cur and not self.gun(self.cur):
            self.cur = self.data["guns"][0]["key"]
        self.changed()
        self.refresh_list()
        self.select(self.cur)
        self.fill_gg()
        self.say("Undone: " + u["label"])

    # ---------------------------------------------------------------- ui
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10), bordercolor="#3a4252")
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", foreground=DIM)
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
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background="#2a303b", foreground=DIM, padding=(14, 6))
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
        s.configure("TLabelframe", background=BG, foreground=FG)
        s.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=26)
        s.map("Treeview", background=[("selected", "#0e7490")])
        s.configure("Treeview.Heading", background="#2a303b", foreground=FG)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    def gun_file(self, p=None):
        """a finished BO7 gun somebody sent (.ff) -> a pack our loader takes, as files; bw_finish_pack.py checks every part"""
        p = p or filedialog.askopenfilename(parent=self.root, title="A real gun as a BO7 file", filetypes=[("BO7 file", "*.ff")])
        if not p:
            return
        if self.runner.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        name = ("bw_gun_" + re.sub(r"[^a-z0-9]+", "_", os.path.splitext(os.path.basename(p))[0].lower()).strip("_"))[:40]
        home = os.path.join(os.path.dirname(HERE), "exports", "real_guns")
        out, n = os.path.join(home, name), 2
        while os.path.exists(out):
            out, n = os.path.join(home, "%s_%d" % (name[:37], n)), n + 1
        os.makedirs(home, exist_ok=True)
        py = find_py312()
        if not py:
            self.say("Python 3.12 is needed for this.")
            return
        self.say("Reading " + os.path.basename(p))

        def done(code, lines):
            stop = next((x[6:] for x in lines if x.startswith("STOP: ")), "")
            told = [x for x in lines if "parts, guns:" in x]
            self.say("The gun is ready as a pack: %s. It is in %s. Not in the game, never played." % (told[-1], out) if code == 0 and told else "This file was not taken: " + (stop or (lines[-1] if lines else "no answer")))
        self.runner.start((py if isinstance(py, list) else [py]) + ["-B", os.path.join(HERE, "bw_real_gun.py"), "finish", p, out], None, done)

    def build_ui(self):
        r = self.parent
        bar = ttk.Frame(r)
        bar.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Button(bar, text="+  NEW WEAPON", style="New.TButton", command=lambda: NewWeaponWizard(self)).pack(side="left")
        ttk.Button(bar, text="Duplicate", command=self.duplicate).pack(side="left", padx=(10, 0))
        ttk.Button(bar, text="Remove", command=self.remove_gun).pack(side="left", padx=(6, 0))
        self.undo_b = ttk.Button(bar, text="Undo last change", command=self.do_undo, state="disabled")
        self.undo_b.pack(side="left", padx=(10, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        self.check_b = ttk.Button(bar, text="1. Check", command=self.check)
        self.check_b.pack(side="left")
        self.build_b = ttk.Button(bar, text="2. Save & Build", style="Accent.TButton", command=self.save_build, state="disabled")
        self.build_b.pack(side="left", padx=(6, 0))
        # 12-01 claude-bo3-hud-snd-wpn: output game. BO7 = Save & Build (unchanged); BO3 = the build button writes the
        # BO3 level weapon table + wall-buy prefab (tools\weapon_bo3_export.py) to D:\zm_bo7_staging\bo3_export\weapons
        ttk.Label(bar, text="Target:", style="Dim.TLabel").pack(side="left", padx=(10, 2))
        self.v_target = tk.StringVar(value=GT.initial_target("weapon_maker"))
        tcb = ttk.Combobox(bar, textvariable=self.v_target, values=GT.labels_for("weapon_maker"),
                           state="readonly", width=5)
        self.root.after(120, self.target_changed)
        tcb.pack(side="left")
        self.tcb = tcb
        self.v_bo3map = tk.StringVar(value="zm_battlefront_outbreak")
        self.bo3map_cb = ttk.Combobox(bar, textvariable=self.v_bo3map, width=24,
                                      values=("zm_battlefront_outbreak", "zm_battlefront_mustafar", "zm_harvest_feast",
                                              "zm_yule_market"))
        tcb.bind("<<ComboboxSelected>>", lambda e: self.target_changed())
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="Test this gun in game", command=self.test_selected).pack(side="left")
        note = ttk.Frame(r)
        note.pack(fill="x", padx=12, pady=(0, 2))
        ttk.Label(note, text="These are BO7 guns with our names. " + (
            "Your BO3 guns are in the Armory." if self.open_armory else "The real BO3 guns are not in this list.")).pack(side="left")
        if self.open_armory:
            ttk.Button(note, text="Open the Armory", command=self.open_armory).pack(side="left", padx=(10, 0))
        ttk.Button(note, text="Export for the sheet", command=self.export).pack(side="right")
        ttk.Button(note, text="Add a real gun file (.ff)", command=self.gun_file).pack(side="right", padx=(0, 10))
        self.status = ttk.Label(r, text="", style="Dim.TLabel")
        self.status.pack(fill="x", padx=12)

        main = ttk.Frame(r)
        main.pack(fill="both", expand=True, padx=10, pady=8)
        page = self.parent is not self.root
        left = self.left = ttk.Frame(main, width=430 if page else 520)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        sr = ttk.Frame(left)
        sr.pack(fill="x")
        ttk.Label(sr, text="Search:").pack(side="left")
        self.qv = tk.StringVar()
        ttk.Entry(sr, textvariable=self.qv).pack(side="left", fill="x", expand=True, padx=4)
        fr = ttk.Frame(left)
        fr.pack(fill="x", pady=4)
        self.fv = tk.StringVar(value=KIND_FILTERS[0])
        ttk.Combobox(fr, textvariable=self.fv, state="readonly", values=KIND_FILTERS, width=26).pack(side="left")
        self.wv = tk.StringVar(value=WHERE_FILTERS[0])
        ttk.Combobox(fr, textvariable=self.wv, state="readonly", values=WHERE_FILTERS, width=28).pack(side="left", padx=4)
        for v in (self.qv, self.fv, self.wv):
            v.trace_add("write", lambda *a: self.refresh_list())
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("kind", "bo7", "where"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Weapon (colour = rarity)")
        self.tree.heading("kind", text="Kind")
        self.tree.heading("bo7", text="BO7 gun")
        self.tree.heading("where", text="Where")
        self.tree.column("#0", width=190)
        self.tree.column("kind", width=80)
        self.tree.column("bo7", width=100)
        self.tree.column("where", width=130)
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree)
        for i, c in enumerate(WB.RARITY_RGB):
            self.tree.tag_configure("r%d" % i, foreground=c)
        self.tree.tag_configure("off", foreground="#6b7487")
        self.count_lbl = ttk.Label(left, text="", style="Dim.TLabel")
        self.count_lbl.pack(anchor="w", pady=2)
        ttk.Label(left, text="*  = changed, not built yet     !  = has a problem", style="Dim.TLabel").pack(anchor="w")

        right = ttk.Frame(main) if page else main
        self.nb = ttk.Notebook(right)
        if page:
            import bw_ui
            right.pack(side="left", fill="both", expand=True, padx=(10, 0))
            bw_ui.TabRow(right, self.nb).pack(side="top", fill="x", pady=(0, 6))
            self.nb.pack(side="top", fill="both", expand=True)
        else:
            self.nb.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.book = right if page else self.nb
        if page:
            main.bind("<Configure>", lambda e: self.left.configure(width=max(330, min(430, int(e.width * .35)))))
        self.tab_gun = ttk.Frame(self.nb)
        self.tab_gg = ttk.Frame(self.nb)
        self.tab_chk = ttk.Frame(self.nb)
        self.tab_test = ttk.Frame(self.nb)
        self.tab_log = ttk.Frame(self.nb)
        for t, n in ((self.tab_gun, "Weapon"), (self.tab_gg, "Gun Gauntlet ladder"), (self.tab_chk, "Checks"),
                     (self.tab_test, "Test in game"), (self.tab_log, "Build log + restore")):
            self.nb.add(t, text=n)
        self.build_gun_tab()
        self.build_gg_tab()
        self.build_chk_tab()
        self.build_test_tab()
        self.build_log_tab()
        # 12-01 Gun Tool tabs: Mystery Box, Wall Guns, Pack-a-Punch, Rarity, Armory (own Check / Save & Build bar)
        self.gtt = GTT.GunToolTabs(self.nb, self.root)
        self.gtt.other_job = lambda: self.runner.job
        # 12-25 every custom weapon in a BO7 operator's hands (tools/gun_hands_tab.py)
        self.tab_hands = GHT.HandsTab(self.nb)
        self.nb.add(self.tab_hands, text="In the hands")
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.on_tab(), add="+")     # add: the row of tabs listens too
        self.update_status()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind_all("<Control-z>", lambda e: self.do_undo() if self.parent.winfo_ismapped() else None)

    def on_tab(self):
        now = self.nb.select()
        if now in [str(t) for t in self.gtt.tabs.values()] + [str(self.tab_hands)]:         # these five have their own lists and need the room
            self.left.pack_forget()
        elif not self.left.winfo_manager():
            self.left.pack(side="left", fill="y", before=self.book)
        if now == str(self.tab_chk):
            self.fill_chk()
        elif now == str(self.tab_log) and not self.runner.busy:
            self.refresh_undo()
        elif now == str(self.tab_gun) and self.cur and self.gun(self.cur) and self.gun(self.cur).get("status") == "mapped":
            self.after_form(self.gun(self.cur))                     # the box weights follow what was saved on the Mystery Box tab

    # ---------------------------------------------------------------- list
    def renamed_keys(self):
        orig = {g["key"]: g.get("our_name") for g in self.orig["guns"]}
        return {g["key"] for g in self.data["guns"] if orig.get(g["key"], None) != g.get("our_name")}

    def problems(self, changed=None):
        return WB.validate(self.data, self.renamed_keys())

    def kind_ok(self, g, f, bad_keys, changed):
        grp = g["group"]
        if f == "Star Wars":
            return WB.is_star_wars(g)
        if f == "Wonder weapons":
            return grp == "ww" or (grp == "hol" and g.get("bo3_class") == "special")
        if f == "Holiday":
            return grp == "hol"
        if f == "Classic":
            return grp in ("cl1", "cl2")
        if f == "Lightsabers":
            return grp == "saber"
        if f == "BO7 native + equipment":
            return grp in ("bo7", "equip")
        if f == "Made with Weapon Maker":
            return g.get("made_by") == "weapon_maker"
        if f == "Changed (not saved)":
            return g["key"] in changed
        if f == "Has problems":
            return g["key"] in bad_keys
        return True

    def where_ok(self, g, f, tags):
        if f == "In the Mystery Box":
            return "box" in tags
        if f == "Wall buy":
            return "wall" in tags
        if f == "Gun Gauntlet":
            return any(t.startswith("gauntlet") for t in tags)
        if f == "Give row (Settings > ARMORY)":
            return "give" in tags
        if f == "Wonder / build / EE":
            return any(t.startswith(("wonder", "EE", "buildable", "shrine")) for t in tags)
        return True

    def refresh_list(self):
        if not hasattr(self, "tree"):
            return
        q = self.qv.get().strip().lower()
        f, wf = self.fv.get(), self.wv.get()
        changed = self.changed_keys()
        probs = self.problems(changed)
        bad = {k for lvl, k, m in probs if lvl == "ERROR"}
        self.tree.delete(*self.tree.get_children())
        n = 0
        for g in self.data["guns"]:
            tags = WB.where_list(g, self.data)
            if q and not any(q in str(g.get(x, "")).lower() for x in ("our_name", "pap_name", "key", "bo7_name", "fx", "bo3_id")) \
                    and not any(q in s for s in g.get("bo7_stems") or []):
                continue
            if not self.kind_ok(g, f, bad, changed) or not self.where_ok(g, wf, tags):
                continue
            label = ("! " if g["key"] in bad else "") + ("* " if g["key"] in changed else "") + g["our_name"]
            short_where = ", ".join(t.replace("gauntlet ", "gg") for t in tags if t in ("box", "wall", "give") or t.startswith("gauntlet"))
            tag = "off" if g.get("status") != "mapped" else "r%d" % (g.get("rarity") if isinstance(g.get("rarity"), int) else 0)
            self.tree.insert("", "end", iid=g["key"], text=label,
                             values=(gname(g["group"]).split(":")[0], g.get("bo7_name") or "-", short_where), tags=(tag,))
            n += 1
        self.count_lbl.configure(text="%d shown  |  %d weapons, %d with a give row" % (
            n, len(self.data["guns"]), len([g for g in self.data["guns"] if WB.give_able(g)])))
        if self.cur and self.tree.exists(self.cur):
            self.tree.selection_set(self.cur)
            self.tree.see(self.cur)

    def update_row(self, g):
        if not self.tree.exists(g["key"]):
            return
        changed = g["key"] in self.changed_keys()
        bad = any(lvl == "ERROR" and k == g["key"] for lvl, k, m in self.problems())
        tags = WB.where_list(g, self.data)
        short_where = ", ".join(t.replace("gauntlet ", "gg") for t in tags if t in ("box", "wall", "give") or t.startswith("gauntlet"))
        self.tree.item(g["key"], text=("! " if bad else "") + ("* " if changed else "") + g["our_name"],
                       values=(gname(g["group"]).split(":")[0], g.get("bo7_name") or "-", short_where),
                       tags=("off" if g.get("status") != "mapped" else "r%d" % g.get("rarity", 0),))

    def on_tree(self, e=None):
        s = self.tree.selection()
        if s and s[0] != self.cur:
            self.select(s[0], from_tree=True)

    def select(self, key, from_tree=False):
        self.cur = key
        if not from_tree and self.tree.exists(key):
            self.tree.selection_set(key)
            self.tree.see(key)
        self.fill_gun_tab()

    # ---------------------------------------------------------------- weapon tab
    def build_gun_tab(self):
        self.gsf = ScrollFrame(self.tab_gun)
        self.gsf.pack(fill="both", expand=True, padx=6, pady=6)

    def fill_gun_tab(self):
        f = self.gsf.inner
        for w in f.winfo_children():
            w.destroy()
        g = self.gun(self.cur) if self.cur else None
        if not g:
            return
        self.form_lock = True
        editable = g.get("status") == "mapped"
        head = ttk.Frame(f)
        head.pack(fill="x", padx=8, pady=(6, 2))
        self.head_lbl = tk.Label(head, text=g["our_name"], bg=BG, fg=WB.RARITY_RGB[g.get("rarity", 0) if isinstance(g.get("rarity"), int) else 0],
                                 font=("Segoe UI", 16, "bold"))
        self.head_lbl.pack(side="left")
        sw = WB.is_star_wars(g)
        ttk.Label(head, text="   %s%s   key %s" % (gname(g["group"]), "   STAR WARS" if sw else "", g["key"]), style="Dim.TLabel").pack(side="left")
        ttk.Label(f, text="Available: %s" % (", ".join(WB.where_list(g, self.data)) or "nowhere yet"), style="Dim.TLabel").pack(anchor="w", padx=8)
        if not editable:
            ttk.Label(f, text="\n%s\n\n%s\n\nNothing to edit here: %s" % (
                g.get("feel", ""), g.get("fx_note", ""),
                "BO7 gives this itself (its own gun / equipment)." if g.get("status") == "native" else "not possible in BO7."),
                wraplength=760, justify="left").pack(anchor="w", padx=8)
            self.form_lock = False
            return
        frm = ttk.Frame(f)
        frm.pack(fill="x", padx=8, pady=6)
        frm.columnconfigure(1, weight=1)
        self.fv_name = tk.StringVar(value=g["our_name"])
        self.fv_pap = tk.StringVar(value=g.get("pap_name") or "")
        ttk.Label(frm, text="Our name (by the ammo):").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=self.fv_name, width=44).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(frm, text="Pack-a-Punch name:").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=self.fv_pap, width=44).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(frm, text="Rarity (name colour):").grid(row=2, column=0, sticky="w", pady=3)
        rr = ttk.Frame(frm)
        rr.grid(row=2, column=1, sticky="w", padx=6)
        self.fv_rar = tk.IntVar(value=g.get("rarity", 0))
        for i, wd in enumerate(WB.RARITY):
            tk.Radiobutton(rr, text=wd, value=i, variable=self.fv_rar, fg=WB.RARITY_RGB[i], bg=BG, selectcolor=PANEL,
                           activebackground=BG, activeforeground=WB.RARITY_RGB[i], font=("Segoe UI", 10, "bold"),
                           command=self.form_changed).grid(row=i // 3, column=i % 3, sticky="w", padx=3)     # two lines: all six stay on the page
        ttk.Label(frm, text="Kind (Settings > ARMORY row):").grid(row=3, column=0, sticky="w", pady=3)
        self.fv_grp = tk.StringVar(value=gname(g["group"]))
        ttk.Combobox(frm, textvariable=self.fv_grp, state="readonly", width=44,
                     values=[gname(k) for k in WB.GIVE_GROUPS]).grid(row=3, column=1, sticky="w", padx=6)
        if g["group"] in ("ww", "hol"):
            self.fv_sw = tk.BooleanVar(value=sw)
            ttk.Checkbutton(frm, text="Star Wars themed (never on Harvest)", variable=self.fv_sw, command=self.form_changed).grid(
                row=4, column=1, sticky="w", padx=6)
        else:
            self.fv_sw = None
        # BO7 gun
        bf = ttk.LabelFrame(f, text="Which BO7 gun it becomes (first one the map can build wins; orange = one map only)")
        bf.pack(fill="x", padx=8, pady=6)
        self.stem_list = StemList(bf, self.stems_changed)
        self.stem_list.pack(fill="x", padx=6, pady=6)
        self.stem_list.set(g.get("bo7_stems") or [])
        ttk.Label(bf, text=g.get("feel", ""), style="Dim.TLabel", wraplength=760).pack(anchor="w", padx=6, pady=(0, 6))
        # box / wall / gauntlet
        wf = ttk.LabelFrame(f, text="Where it appears")
        wf.pack(fill="x", padx=8, pady=6)
        self.fv_bsw = tk.StringVar(value=str(g.get("box_sw", 0)))
        self.fv_bhv = tk.StringVar(value=str(g.get("box_hv", 0)))
        self.fv_wall = tk.StringVar(value=str(g.get("wall_cost") or 0))
        ttk.Label(wf, text="Mystery Box weight, Star Wars theme:").grid(row=0, column=0, sticky="w", padx=6, pady=3)
        self.sw_spin = ttk.Spinbox(wf, from_=0, to=50, textvariable=self.fv_bsw, width=6)
        self.sw_spin.grid(row=0, column=1, sticky="w")
        self.odds_sw = ttk.Label(wf, text="", style="Dim.TLabel")
        self.odds_sw.grid(row=0, column=2, sticky="w", padx=8)
        ttk.Label(wf, text="Mystery Box weight, Harvest theme:").grid(row=1, column=0, sticky="w", padx=6, pady=3)
        self.hv_spin = ttk.Spinbox(wf, from_=0, to=50, textvariable=self.fv_bhv, width=6)
        self.hv_spin.grid(row=1, column=1, sticky="w")
        self.odds_hv = ttk.Label(wf, text="", style="Dim.TLabel")
        self.odds_hv.grid(row=1, column=2, sticky="w", padx=8)
        self.box_l = ttk.Label(wf, text="", style="Warn.TLabel", wraplength=520, justify="left")
        self.box_l.grid(row=2, column=0, columnspan=3, sticky="w", padx=6)
        ttk.Label(wf, text="Wall cost:").grid(row=3, column=0, sticky="w", padx=6, pady=3)
        ttk.Entry(wf, textvariable=self.fv_wall, width=8).grid(row=3, column=1, sticky="w")
        ttk.Label(wf, text="for the sheet / BO3 walls; BO7 wall buys keep their BO7 price (the game only renames them)",
                  style="Dim.TLabel").grid(row=3, column=2, sticky="w", padx=8)
        gg = WB.gauntlet_of(self.data)
        by = {x["key"]: x for x in self.data["guns"]}
        self.rung_opts = ["Not on the ladder"] + ["Rung %d%s" % (i + 1, "" if k == g["key"] else " (now %s)" % (by[k]["our_name"] if k in by else k or "empty"))
                                                  for i, k in enumerate(gg)]
        cur = gg.index(g["key"]) + 1 if g["key"] in gg else 0
        self.fv_rung = tk.StringVar(value=self.rung_opts[cur])
        ttk.Label(wf, text="Gun Gauntlet rung:").grid(row=4, column=0, sticky="w", padx=6, pady=3)
        ttk.Combobox(wf, textvariable=self.fv_rung, state="readonly", width=40, values=self.rung_opts).grid(row=4, column=1, columnspan=2, sticky="w")
        if g.get("where"):
            ttk.Label(wf, text="From the BO3 work: " + "; ".join(str(x) for x in g["where"]), style="Dim.TLabel", wraplength=760).grid(
                row=5, column=0, columnspan=3, sticky="w", padx=6, pady=(4, 4))
        # effect
        ef = ttk.LabelFrame(f, text="Wonder effect (what a hit does)" if g["group"] != "saber" else "Lightsaber element + Awakened")
        ef.pack(fill="x", padx=8, pady=6)
        self.fx_words = ttk.Label(ef, text="", wraplength=760)
        self.fx_words.pack(anchor="w", padx=6, pady=(4, 0))
        if g.get("fx_note"):
            ttk.Label(ef, text="Status: " + g["fx_note"], style="Dim.TLabel", wraplength=760).pack(anchor="w", padx=6)
        self.fx_ed = EffectEditor(ef, self.fx_changed, saber=g["group"] == "saber")
        self.fx_ed.pack(fill="x", padx=6, pady=4)
        self.fx_ed.set(g.get("fx") or "-")
        self.prob_lbl = ttk.Label(f, text="", style="Bad.TLabel", wraplength=780, justify="left")
        self.prob_lbl.pack(anchor="w", padx=8, pady=8)
        for v in (self.fv_name, self.fv_pap, self.fv_grp, self.fv_bsw, self.fv_bhv, self.fv_wall, self.fv_rung):
            v.trace_add("write", lambda *a: self.form_changed())
        self.after_form(g)
        self.form_lock = False

    def after_form(self, g):
        """labels that follow the data: odds, Harvest lock, effect words, problems"""
        sw = WB.is_star_wars(g)
        lists = box_tab_rules()
        self.sw_spin.configure(state="disabled" if lists else "normal")
        self.hv_spin.configure(state="disabled" if sw or lists else "normal")
        self.box_l.configure(text=box_note())
        give = [x for x in self.data["guns"] if WB.give_able(x)]
        tsw = sum(x.get("box_sw", 0) for x in give)
        thv = sum(x.get("box_hv", 0) for x in give)
        self.odds_sw.configure(text=("about 1 in %d of our box swaps" % round(tsw / g["box_sw"])) if g.get("box_sw") and tsw else "not in the Star Wars box")
        self.odds_hv.configure(text="Star Wars gun: never on Harvest (Harvest = no Star Wars)" if sw else
                               (("about 1 in %d of our Harvest box swaps" % round(thv / g["box_hv"])) if g.get("box_hv") and thv else "not in the Harvest box"),
                               style="Warn.TLabel" if sw else "Dim.TLabel")
        if lists:
            self.odds_sw.configure(text="set in the Mystery Box tab")
            self.odds_hv.configure(text="set in the Mystery Box tab", style="Dim.TLabel")
        self.fx_words.configure(text="Now: " + WB.fx_words(g.get("fx")))
        self.head_lbl.configure(text=g["our_name"], fg=WB.RARITY_RGB[g["rarity"] if isinstance(g.get("rarity"), int) and 0 <= g["rarity"] <= 5 else 0])
        probs = [(lvl, m) for lvl, k, m in self.problems() if k == g["key"] or (k == "gauntlet" and g["key"] in WB.gauntlet_of(self.data))]
        self.prob_lbl.configure(text="\n".join(("PROBLEM: " if lvl == "ERROR" else "note: ") + m for lvl, m in probs) or "No problems.",
                                style="Bad.TLabel" if any(l == "ERROR" for l, m in probs) else ("Warn.TLabel" if probs else "Good.TLabel"))

    def edit(self, label, fn, coalesce=True):
        """change the current gun through fn(g); one undo step per field (typing coalesces)"""
        g = self.gun(self.cur)
        if not g:
            return
        before = json.dumps(g, sort_keys=True)
        trial = copy.deepcopy(g)
        fn(trial)
        if json.dumps(trial, sort_keys=True) == before and label != "gauntlet rung":
            return
        self.snapshot(label, g["key"], coalesce)
        g.clear()
        g.update(trial)
        WB.recompute(self.data)
        self.changed()
        self.update_row(g)
        self.after_form(g)

    def form_changed(self):
        if self.form_lock:
            return
        g = self.gun(self.cur)
        if not g:
            return
        name, pap = self.fv_name.get(), self.fv_pap.get()
        grp = [k for k in WB.GIVE_GROUPS if gname(k) == self.fv_grp.get()]
        rar = self.fv_rar.get()
        bsw, bhv, wall = as_int(self.fv_bsw.get()), as_int(self.fv_bhv.get()), as_int(self.fv_wall.get())
        swv = self.fv_sw.get() if self.fv_sw is not None else None

        def fn(t):
            t["our_name"], t["pap_name"], t["rarity"] = name, pap, rar
            if grp and grp[0] != t["group"]:
                t["group"] = grp[0]
            if bsw is not None:
                t["box_sw"] = bsw
            if bhv is not None:
                t["box_hv"] = bhv
            if wall is not None:
                t["wall_cost"] = wall
            if swv is not None and swv != WB.is_star_wars(t):
                t["star_wars"] = swv
            if WB.is_star_wars(t) and t.get("box_hv"):
                t["box_hv"] = 0           # the Harvest rule: no Star Wars on Harvest
            had_box = "box" in (t.get("where") or [])
            if (t.get("box_sw") or t.get("box_hv")) and not had_box and t.get("made_by") == "weapon_maker":
                t["where"] = ["box"] + list(t.get("where") or [])
            elif not (t.get("box_sw") or t.get("box_hv")) and had_box and t.get("made_by") == "weapon_maker":
                t["where"] = [w for w in t["where"] if w != "box"]
        old_group = g["group"]
        self.edit("edit " + (name or "?"), fn)
        if g["group"] != old_group:
            self.fill_gun_tab()
            return
        if WB.is_star_wars(g) and self.fv_bhv.get() != "0":
            self.form_lock = True
            self.fv_bhv.set("0")
            self.form_lock = False
        # the rung
        want = self.rung_opts.index(self.fv_rung.get()) if self.fv_rung.get() in self.rung_opts else 0
        gg = WB.gauntlet_of(self.data)
        now = gg.index(g["key"]) + 1 if g["key"] in gg else 0
        if want != now:
            if want == 0:
                if not messagebox.askyesno(APP, "Take %s off the Gun Gauntlet? Its rung becomes EMPTY (Check will stop the build "
                                                "until another gun is put there in the Gun Gauntlet tab)." % g["our_name"]):
                    self.form_lock = True
                    self.fv_rung.set(self.rung_opts[now])
                    self.form_lock = False
                    return
                gg[now - 1] = ""
            else:
                if now:
                    gg[now - 1], gg[want - 1] = gg[want - 1], g["key"]     # swap the two rungs
                else:
                    gg[want - 1] = g["key"]
            self.set_gauntlet(gg, "gauntlet rung")
            self.fill_gun_tab()

    def stems_changed(self, stems):
        if self.form_lock:
            return
        self.edit("BO7 gun", lambda t: WB.set_stems(t, stems), coalesce=False)

    def fx_changed(self, fx):
        if self.form_lock:
            return
        self.edit("effect", lambda t: t.__setitem__("fx", fx))

    def set_gauntlet(self, gg, label):
        self.snapshot(label)
        WB.set_gauntlet_where(self.data, gg)
        WB.recompute(self.data)
        self.changed()
        self.refresh_list()
        self.fill_gg()

    # ---------------------------------------------------------------- new / duplicate / remove
    def add_gun(self, g, rung=0, label="new weapon"):
        self.snapshot(label + " " + g["our_name"])
        self.data["guns"].append(g)
        if rung:
            gg = WB.gauntlet_of(self.data)
            gg[rung - 1] = g["key"]
            WB.set_gauntlet_where(self.data, gg)
        WB.recompute(self.data)
        self.cur = g["key"]
        self.fv.set(KIND_FILTERS[0])
        self.wv.set(WHERE_FILTERS[0])
        self.qv.set("")
        self.changed()
        self.refresh_list()
        self.select(g["key"])
        self.fill_gg()
        self.say("Added %s. Press 1. Check, then 2. Save & Build to put it in the game." % g["our_name"])

    def duplicate(self):
        g = self.gun(self.cur)
        if not g or not WB.give_able(g):
            messagebox.showinfo(APP, "Pick a gun with a give row first.")
            return
        names = {x["our_name"].lower() for x in self.data["guns"]}
        nm, n = g["our_name"] + " Copy", 2
        while nm.lower() in names:
            nm = "%s Copy %d" % (g["our_name"], n)
            n += 1
        x = WB.new_gun(self.data, nm, g["bo7_stems"], g["group"], g["rarity"], g.get("fx"), g.get("box_sw", 0),
                       0 if WB.is_star_wars(g) else g.get("box_hv", 0), g.get("wall_cost") or 0, nm + " (Upgraded)", g.get("map", "all"),
                       star_wars=WB.is_star_wars(g) if g["group"] in ("ww", "hol") else None)
        x["feel"] = "copy of %s made with the Weapon Maker; %s" % (g["our_name"], g.get("feel", ""))
        self.add_gun(x, label="duplicate")

    def remove_gun(self):
        g = self.gun(self.cur)
        if not g:
            return
        if g.get("made_by") != "weapon_maker":
            messagebox.showinfo(APP, "Only guns made with the Weapon Maker can be removed.\n\nTo take this gun out of the box, " + (
                "use the Mystery Box tab." if box_tab_rules() else "set both box weights to 0."))
            return
        if not messagebox.askyesno(APP, "Remove %s?" % g["our_name"]):
            return
        self.snapshot("remove " + g["our_name"])
        self.data["guns"].remove(g)
        gg = WB.gauntlet_of(self.data)
        if g["key"] in gg:
            gg[gg.index(g["key"])] = ""
            WB.set_gauntlet_where(self.data, gg)
        WB.recompute(self.data)
        self.cur = self.data["guns"][0]["key"]
        self.changed()
        self.refresh_list()
        self.select(self.cur)
        self.fill_gg()

    # ---------------------------------------------------------------- gauntlet tab
    def build_gg_tab(self):
        f = ttk.Frame(self.tab_gg)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        ttk.Label(f, text="Star Wars Gun Gauntlet: 19 rungs", style="Big.TLabel").pack(anchor="w")
        GTT.wrapping(ttk.Label(f, text="Drag a rung with the mouse to move it (or use Up / Down). Players climb one rung every 10 kills "
                          "(Settings: bw_sw_gg_kills). Going down drops one rung when Gauntlet Step-Down is on.",
                               style="Dim.TLabel", justify="left")).pack(fill="x", pady=(0, 6))
        row = ttk.Frame(f)
        row.pack(fill="both", expand=True)
        self.gg_lb = tk.Listbox(row, bg=PANEL, fg=FG, selectbackground="#0e7490", relief="flat", font=("Segoe UI", 11),
                                activestyle="none", exportselection=False)
        self.gg_lb.pack(side="left", fill="both", expand=True)
        self.gg_lb.bind("<Button-1>", self.gg_press)
        self.gg_lb.bind("<B1-Motion>", self.gg_drag)
        self.gg_lb.bind("<ButtonRelease-1>", self.gg_drop)
        self.gg_lb.bind("<Double-Button-1>", lambda e: self.gg_open())
        bf = ttk.Frame(row)
        bf.pack(side="left", fill="y", padx=8)
        ttk.Button(bf, text="Up", width=22, command=lambda: self.gg_move(-1)).pack(pady=2)
        ttk.Button(bf, text="Down", width=22, command=lambda: self.gg_move(1)).pack(pady=2)
        ttk.Label(bf, text="Put another gun on the selected rung:").pack(anchor="w", pady=(14, 2))
        self.gg_pick = tk.StringVar()
        self.gg_cb = ttk.Combobox(bf, textvariable=self.gg_pick, state="readonly", width=34)
        self.gg_cb.pack()
        ttk.Button(bf, text="Put it on the rung", command=self.gg_set).pack(pady=4)
        ttk.Button(bf, text="Open the rung's gun", command=self.gg_open).pack(pady=(14, 2))
        ttk.Button(bf, text="Back to the saved ladder", command=self.gg_reset).pack(pady=2)
        self.gg_note = ttk.Label(f, text="", style="Dim.TLabel", wraplength=860)
        self.gg_note.pack(anchor="w", pady=4)
        self.fill_gg()

    def fill_gg(self):
        if not hasattr(self, "gg_lb"):
            return
        sel = self.gg_lb.curselection()
        self.gg_lb.delete(0, "end")
        by = {g["key"]: g for g in self.data["guns"]}
        gg = WB.gauntlet_of(self.data)
        for i, k in enumerate(gg):
            g = by.get(k)
            if g:
                self.gg_lb.insert("end", "%2d.  %s     [%s]  %s" % (i + 1, g["our_name"], g.get("bo7_name"), WB.RARITY[g["rarity"]]))
                self.gg_lb.itemconfigure(i, fg=WB.RARITY_RGB[g["rarity"]] if WB.give_able(g) else BAD)
            else:
                self.gg_lb.insert("end", "%2d.  (EMPTY - put a gun here)" % (i + 1))
                self.gg_lb.itemconfigure(i, fg=BAD)
        if sel and sel[0] < len(gg):
            self.gg_lb.selection_set(sel[0])
        self.gg_cb.configure(values=["%s  [%s]  (%s)" % (g["our_name"], g.get("bo7_name"), g["key"]) for g in self.data["guns"] if WB.give_able(g)])
        self.gg_note.configure(text="Changed - not built yet." if self.gauntlet_changed() else "Same as the game has now.")

    def gg_press(self, e):
        self.drag_from = self.gg_lb.nearest(e.y)
        self.drag_to = self.drag_from

    def gg_drag(self, e):
        if self.drag_from is None:
            return
        i = self.gg_lb.nearest(e.y)
        if i != self.drag_to:
            self.drag_to = i
            self.gg_lb.selection_clear(0, "end")
            self.gg_lb.selection_set(i)

    def gg_drop(self, e):
        a, b = self.drag_from, getattr(self, "drag_to", None)
        self.drag_from = None
        if a is None or b is None or a == b:
            return
        gg = WB.gauntlet_of(self.data)
        k = gg.pop(a)
        gg.insert(b, k)
        self.set_gauntlet(gg, "gauntlet: move rung %d to %d" % (a + 1, b + 1))
        self.gg_lb.selection_clear(0, "end")
        self.gg_lb.selection_set(b)
        if self.cur:
            self.fill_gun_tab()

    def gg_move(self, d):
        sel = self.gg_lb.curselection()
        if not sel:
            return
        i, j = sel[0], sel[0] + d
        gg = WB.gauntlet_of(self.data)
        if not 0 <= j < len(gg):
            return
        gg[i], gg[j] = gg[j], gg[i]
        self.set_gauntlet(gg, "gauntlet: move rung %d" % (i + 1))
        self.gg_lb.selection_set(j)

    def gg_set(self):
        sel = self.gg_lb.curselection()
        m = re.search(r"\(([^()]+)\)$", self.gg_pick.get())
        if not sel or not m:
            messagebox.showinfo(APP, "Select a rung on the left and a gun in the list first.")
            return
        gg = WB.gauntlet_of(self.data)
        gg[sel[0]] = m.group(1)
        self.set_gauntlet(gg, "gauntlet: rung %d" % (sel[0] + 1))
        self.gg_lb.selection_set(sel[0])

    def gg_open(self):
        sel = self.gg_lb.curselection()
        gg = WB.gauntlet_of(self.data)
        if sel and gg[sel[0]] and self.gun(gg[sel[0]]):
            self.nb.select(self.tab_gun)
            self.select(gg[sel[0]])

    def gg_reset(self):
        if self.gauntlet_changed():
            self.set_gauntlet(WB.gauntlet_of(self.orig), "gauntlet: back to saved")

    # ---------------------------------------------------------------- checks tab
    def build_chk_tab(self):
        f = ttk.Frame(self.tab_chk)
        f.pack(fill="both", expand=True, padx=10, pady=10)
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="Problems stop Save & Build; notes do not.", style="Dim.TLabel").pack(side="left")
        ttk.Button(top, text="Refresh", command=self.fill_chk).pack(side="right")
        self.chk = tk.Text(f, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 10))
        self.chk.pack(fill="both", expand=True, pady=6)
        self.chk.tag_configure("BAD", foreground=BAD)
        self.chk.tag_configure("WARN", foreground=WARN)
        self.chk.tag_configure("GOOD", foreground=GOOD)

    def fill_chk(self):
        probs = self.problems()
        self.chk.delete("1.0", "end")
        by = {g["key"]: g for g in self.data["guns"]}
        errs = [p for p in probs if p[0] == "ERROR"]
        self.chk.insert("end", ("%d problem(s), %d note(s)\n\n" % (len(errs), len(probs) - len(errs))), "BAD" if errs else "GOOD")
        self.chk.insert("end", "Checked: duplicate names, BO7 guns that do not exist on any host map, Star Wars guns in the Harvest "
                               "pool, effect numbers in a sane range, empty Gun Gauntlet rungs.\n\n")
        for lvl, k, m in sorted(probs, key=lambda p: (p[0] != "ERROR", p[1])):
            nm = by[k]["our_name"] if k in by else k
            self.chk.insert("end", "%s  %s: %s\n" % ("PROBLEM" if lvl == "ERROR" else "note   ", nm, m), "BAD" if lvl == "ERROR" else "WARN")

    # ---------------------------------------------------------------- test tab
    def build_test_tab(self):
        f = ttk.Frame(self.tab_test)
        f.pack(fill="both", expand=True, padx=14, pady=10)
        ttk.Label(f, text="Give one gun in the game (the weapon test)", style="Big.TLabel").pack(anchor="w")
        GTT.wrapping(ttk.Label(f, text="1. Select a gun in the list and press 'Give it in the next match'. This only writes the weapon-test "
                          "file; it does not start or touch the game.\n"
                          "2. Start (or restart) a Zombies match in BO7 yourself. When the match is up - and after the self-test "
                          "or the perk sweep, if one is running - every player gets that gun, with our name by the ammo.\n"
                          "3. Come back and press 'Show the last result'. The test repeats at every match until you turn it off.\n"
                          "The gun must be built first (Save & Build).", justify="left")).pack(fill="x", pady=6)
        r = ttk.Frame(f)
        r.pack(anchor="w", pady=4)
        ttk.Button(r, text="Give it in the next match", style="Accent.TButton", command=self.test_selected).pack(side="left")
        ttk.Button(r, text="Show the last result", command=lambda: self.run_switch(["report"])).pack(side="left", padx=6)
        r = ttk.Frame(f)
        r.pack(anchor="w")
        ttk.Button(r, text="Weapon test status", command=lambda: self.run_switch(["status"])).pack(side="left")
        ttk.Button(r, text="Turn the weapon test off", command=lambda: self.run_switch(["off"])).pack(side="left", padx=6)
        self.t_out = tk.Text(f, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Consolas", 9))
        self.t_out.pack(fill="both", expand=True, pady=6)

    def run_switch(self, args, then=None):
        cmd = [sys.executable.replace("pythonw.exe", "python.exe"), os.path.join(HERE, "weapontest_switch.py")] + args

        def done(code, lines):
            self.t_out.insert("end", "\n".join(lines) + "\n\n")
            self.t_out.see("end")
            if then:
                then(code)
        self.t_out.insert("end", "> weapon test %s\n" % " ".join(args))
        self.runner.start(cmd, None, done)

    def test_selected(self, key=None):
        g = self.gun(key or self.cur)
        if not g or not WB.give_able(g):
            messagebox.showinfo(APP, "Select one of our guns with a give row first.")
            return
        if g["key"] not in self.orig_by or g["key"] not in WB.guns_in_game():
            messagebox.showinfo(APP, "%s is not in the game yet. Press Save & Build first." % g["our_name"])
            return
        if g["key"] in self.changed_keys() and not messagebox.askyesno(
                APP, "%s has changes that are not built yet - the game would give the OLD version.\nQueue the test anyway?" % g["our_name"]):
            return
        self.nb.select(self.tab_test)
        self.run_switch(["on", "--only-weapon", g["key"]])

    # ---------------------------------------------------------------- log / check / build
    def build_log_tab(self):
        f = ttk.Frame(self.tab_log)
        f.pack(fill="both", expand=True, padx=10, pady=10)
        top = ttk.Frame(f)
        top.pack(fill="x")
        self.restore_b = ttk.Button(top, text="Undo the last Save & Build", command=self.restore_backup, state="disabled")
        self.restore_b.pack(anchor="w")
        self.restore_l = GTT.wrapping(ttk.Label(top, text="", style="Dim.TLabel", justify="left"))
        self.restore_l.pack(fill="x", pady=(4, 0))
        self.log = tk.Text(f, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, pady=6)
        self.log.tag_configure("PASS", foreground=GOOD)
        self.log.tag_configure("FAIL", foreground=BAD)
        self.log.tag_configure("HEAD", foreground=ACCENT, font=("Consolas", 10, "bold"))

    def log_line(self, ln):
        if ln.startswith("RESULT "):
            return
        tag = "PASS" if ln.startswith(("PASS", "ALL CHECKS")) else ("FAIL" if ln.startswith(("FAIL", "STOPPED", "CHECKS FAILED", "NOT ")) else None)
        self.log.insert("end", ln + "\n", tag)
        self.log.see("end")

    def changed(self):
        self.check_ok = False
        self.update_status()

    def say(self, text):
        self.status.configure(text=text)
        self.root.after(7000, self.update_status)

    def update_status(self):
        n = self.n_changes()
        parts = ["%d weapons" % len(self.data["guns"]),
                 ("%d unsaved change%s" % (n, "" if n == 1 else "s")) if n else "everything saved"]
        if self.check_ok:
            parts.append("checks PASSED - Save & Build is ready")
        elif n:
            parts.append("press 1. Check before Save & Build")
        elif self.waiting:
            parts.append("BO7 does not have your last save yet - press 2. Save & Build")
        if self.py312 is None:
            parts.append("(looking for Python 3.12 with lupa for the checks...)")
        elif self.py312 is False:
            parts.append("Python 3.12 with lupa NOT found: the checks cannot run")
        self.status.configure(text="   |   ".join(parts))
        self.build_b.configure(state="normal" if ((self.check_ok and n) or (self.waiting and not n) or self.is_bo3()) else "disabled")
        self.undo_b.configure(state="normal" if self.undo else "disabled")

    # ---------------------------------------------------------------- Target BO3 (12-01)
    def is_bo3(self):
        return getattr(self, "v_target", None) is not None and self.v_target.get() != "BO7"   # BO3 + the other games

    def target_changed(self):
        if self.is_bo3():
            self.build_b.configure(text="2. Build %s files" % self.v_target.get())
            self.bo3map_cb.pack(side="left", padx=(4, 0), after=self.tcb)
        else:
            self.build_b.configure(text="2. Save & Build")
            self.bo3map_cb.pack_forget()
        self.update_status()

    def export_bo3(self):
        """the guns on screen (saved or not) -> BO3 weapon table + wall-buy prefab in staging (never BO3 / Kronos)"""
        if GT.is_other(self.v_target.get()):        # WaW / BO1 guns + PaP, CoD4 / CoD2 MP gun list (saved data)
            return GT.gui_export(self.root, 'weapon_maker', self.v_target.get(), log=self.say, app=APP)
        if self.runner.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        data = json.loads(json.dumps(self.data))
        mapname = self.v_bo3map.get().strip() or "zm_battlefront_outbreak"
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", "BUILD BO3 FILES (Target: BO3, map %s; nothing in BO7 or BO3 changes)\n" % mapname, "HEAD")
        self.runner.busy = True

        def work():
            try:
                import weapon_bo3_export
                r = weapon_bo3_export.export(mapname, data=data, say=lambda s: self.runner.q.put(("line", self.log_line, s)))
            except Exception as e:  # noqa: BLE001
                r = {"error": str(e)}
            self.runner.q.put(("done", self.bo3_done, (r,)))
        threading.Thread(target=work, daemon=True).start()

    def bo3_done(self, r):
        if r.get("error"):
            self.log_line("FAIL " + r["error"])
            messagebox.showwarning(APP, "BO3 export failed:\n" + r["error"])
            return
        self.log_line("PASS BO3 table %s: %d rows, box %d, wall-buys %d" % (r["table"], r["rows"], len(r["box"]), len(r["walls"])))
        if r["unmapped"]:
            self.log_line("Unmapped (no BO3 weapon, see unmapped.txt): " + ", ".join(r["unmapped"]))
        for d in r.get("duplicates") or []:
            self.log_line("  note: " + d)
        self.log_line("Files: %s (README.txt)" % r["out"])
        self.say("BO3 files written to %s" % r["out"])

    def sig(self):
        return json.dumps(self.pending(), sort_keys=True)

    def bo7_closed(self, what):
        run = WB.bo7_open()
        if run:
            messagebox.showwarning(APP, "BO7 is running. Close BO7 first, then press %s again.\n\nNothing was changed. (1. Check also works "
                                        "while BO7 is open.)" % what)
        return not run

    def result_of(self, lines):
        for ln in reversed(lines):
            if ln.startswith("RESULT "):
                try:
                    return json.loads(ln[7:])
                except ValueError:
                    break
        return {}

    def why_not(self, what, res):
        """plain words for a build or an undo that did not work"""
        why = "\n\nWhy: " + "\n".join(str(x)[:300] for x in res["errors"][:3]) if res.get("errors") else ""
        if not res:
            return "%s broke off without an answer. It is not sure what is in the game now. See the Build log tab." % what
        if res.get("back") is True and res.get("theirs"):
            return ("%s did not work. Its own changes are taken back. Another tool changed these files meanwhile, so they were left alone:\n%s\n\n"
                    "Press 1. Check and 2. Save & Build again when that tool is done.%s\n\nSee the Build log tab." % (what, "\n".join(res["theirs"][:8]), why))
        if res.get("back") is True:
            return "%s did not work. Nothing changed in the game: every file is as it was before.%s\n\nSee the Build log tab." % (what, why)
        if res.get("back"):
            return "%s did not work, and these files could NOT be put back:\n%s\n\nDo not start BO7 yet. The old files are in %s%s" % (
                what, "\n".join(res["back"][:8]), res.get("backup"), why)
        return "%s stopped - nothing was copied into the game.%s\n\nSee the Build log tab." % (what, why)

    def must_wait(self, writes=True):
        """something runs that must end first: told here, before a button is greyed out"""
        if self.runner.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
        elif writes and self.gtt.installing:
            messagebox.showinfo(APP, "The save of the Box / Wall / PaP / Rarity / Armory tabs is still running. Please wait until it is done.")
        else:
            return False
        return True

    # ---- packing takes minutes and the window stays usable: what is changed meanwhile must not get lost when the data is read again
    @staticmethod
    def plain(g):
        """a gun without the parts the tool works out itself"""
        return json.dumps(dict(g, gsc_index=None, where=[w for w in g.get("where") or [] if not str(w).startswith("gauntlet #")]), sort_keys=True)

    def on_screen(self):
        return {g["key"]: self.plain(g) for g in self.data["guns"]}, WB.gauntlet_of(self.data)

    def newer_than(self, was):
        """what the owner changed since was = on_screen(): ({key: gun, None = removed}, ladder or None), or None = nothing"""
        now = {g["key"]: g for g in self.data["guns"]}
        guns = {k: copy.deepcopy(g) for k, g in now.items() if was[0].get(k) != self.plain(g)}
        guns.update({k: None for k in was[0] if k not in now})
        gg = WB.gauntlet_of(self.data)
        return (guns, gg if gg != was[1] else None) if guns or gg != was[1] else None

    def lay_over(self, newer):
        guns, gg = newer
        self.snapshot("your changes during the last save")
        have = {g["key"] for g in self.data["guns"]}
        rows = [guns.get(g["key"], g) for g in self.data["guns"]] + [g for k, g in guns.items() if k not in have]
        self.data["guns"] = [g for g in rows if g]
        WB.set_gauntlet_where(self.data, gg if gg is not None else WB.gauntlet_of(self.data))
        WB.recompute(self.data)

    def run_build(self, apply, then=None):
        if self.must_wait(writes=apply):
            return
        if not self.py312:
            messagebox.showerror(APP, "The checks need Python 3.12 with lupa (py -3.12). It was not found on this PC.")
            return
        errs = [m for lvl, k, m in self.problems() if lvl == "ERROR"]
        if errs:
            self.nb.select(self.tab_chk)
            self.fill_chk()
            messagebox.showwarning(APP, "Fix these first (see the Checks tab):\n\n" + "\n".join(errs[:12]))
            return
        os.makedirs(CACHE, exist_ok=True)
        pend = os.path.join(CACHE, "pending.json")
        pending, was = self.pending(), self.on_screen()
        with open(pend, "w", encoding="utf-8") as fh:
            json.dump(pending, fh, indent=1)
        sig = self.sig()
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.log.insert("end", ("SAVE & BUILD" if apply else "CHECK (nothing in the game folders changes)") + "\n", "HEAD")
        cmd = self.py312 + [os.path.join(HERE, "weapon_build.py"), "build", "--pending", pend, "--stage", STAGE] + (["--apply", "--pack"] if apply else [])
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")

        def done(code, lines):
            self.check_b.configure(state="normal")
            res = self.result_of(lines)
            if res.get("warnings"):
                self.log.insert("end", "\nNotes (do not stop the build):\n")
                for w in res["warnings"][:60]:
                    self.log.insert("end", "  " + w + "\n")
            if res.get("errors"):
                self.log.insert("end", "\nProblems:\n", "FAIL")
                for w in res["errors"][:60]:
                    self.log.insert("end", "  " + w + "\n", "FAIL")
            self.log.see("end")
            if not apply:
                self.check_ok = bool(res.get("ok")) and sig == self.sig()
                self.check_sig = sig
                self.update_status()
                if res.get("ok"):
                    self.say("Checks PASSED. Press 2. Save & Build to put it in the game.")
                else:
                    messagebox.showwarning(APP, "The checks found problems - see the Build log tab.")
                if then:
                    then()
                return
            if res.get("ok") and res.get("applied"):
                kept = self.after_build(was)
                edited = [k for k in pending["guns"] if self.gun(k)]
                notes = len(res.get("warnings") or [])
                messagebox.showinfo(APP, ("Saved and installed.\n\n%d file(s) changed.%s\n\nBO7 uses it the next time a match loads." % (
                    len(res["changed"]), ("\nBackup: %s" % res["backup"]) if res.get("backup") else "")
                    if res.get("changed") or res.get("packed") else "Nothing to change: the game has all of this already.")
                    + ("\n\n%d note(s): see the Build log tab." % notes if notes else "") + (KEPT if kept else ""))
                if len(edited) == 1 and messagebox.askyesno(APP, "Give %s in the next match to test it?" % self.gun(edited[0])["our_name"]):
                    self.test_selected(edited[0])
            else:
                self.check_ok = False
                self.update_status()
                messagebox.showwarning(APP, self.why_not("Save & Build", res) + "\n\nYour changes are still here in the window.")
        if apply:
            self.saving = sig
        self.runner.start(cmd, self.log_line, done, job="Save & Build" if apply else None)

    def check(self):
        self.run_build(apply=False)

    def save_build(self):
        if self.is_bo3():
            return self.export_bo3()
        if not self.n_changes() and not self.waiting:
            messagebox.showinfo(APP, "Nothing changed - nothing to build.")
            return
        if not self.bo7_closed("Save & Build"):
            return
        if not self.check_ok or self.sig() != self.check_sig:
            self.run_build(apply=False, then=lambda: self.run_build(apply=True) if self.check_ok else None)
            return
        self.run_build(apply=True)

    def after_build(self, was=None):
        """the saved data on the screen again. was = on_screen() at the start of the job. True = the owner changed something meanwhile: it is
        kept, not saved"""
        newer = self.newer_than(was) if was else None
        cur = self.cur
        self.undo = []
        self.check_ok = False
        self.load_all()
        if newer:
            self.lay_over(newer)
        if not self.gun(cur):
            cur = self.data["guns"][0]["key"]
        self.cur = cur
        self.refresh_list()
        self.select(cur)
        self.fill_gg()
        self.gtt.reload_catalog()               # new and renamed guns also on the Mystery Box, Wall ... tabs
        self.update_status()
        self.refresh_undo()
        return bool(newer)

    def refresh_undo(self):
        """the Undo button only works when the last save can really be taken back"""
        s = WB.last_save()
        self.restore_b.configure(state="normal" if "dir" in s else "disabled")
        self.restore_l.configure(text=("Takes back the save of %s." % s["when"]) if "dir" in s else "Nothing to undo: %s." % s["why"])
        return s

    def restore_backup(self):
        if self.must_wait():
            return
        if not self.bo7_closed("Undo"):
            return
        s = self.refresh_undo()
        if "dir" not in s:
            messagebox.showinfo(APP, "Nothing to undo: %s." % s["why"])
            return
        if self.n_changes() and not messagebox.askyesno(APP, "You have unsaved changes here; they are thrown away. Go on?"):
            return
        if not messagebox.askyesno(APP, "Undo the save of %s?\n\nThese %d file(s) go back to how they were before it, and the scripts are "
                                        "packed for BO7 again (this can take a few minutes):\n\n%s" % (
                                            s["when"], len(s["files"]), "\n".join(m["file"] for m in s["files"]))):
            return
        was = self.on_screen()
        self.log.delete("1.0", "end")
        self.log.insert("end", "UNDO the save of %s\n" % s["when"], "HEAD")
        self.check_b.configure(state="disabled")
        self.build_b.configure(state="disabled")
        self.restore_b.configure(state="disabled")

        def done(code, lines):
            res = self.result_of(lines)
            self.check_b.configure(state="normal")
            if res.get("ok"):
                kept = self.after_build(was)
                messagebox.showinfo(APP, "The save of %s is undone.\n\n%d file(s) are as they were before it. BO7 uses them the next time "
                                         "a match loads.\nThe backup folder is now %s%s" % (s["when"], len(res.get("changed") or []), res.get("backup"),
                                                                                             KEPT if kept else ""))
            else:
                self.update_status()
                self.refresh_undo()
                messagebox.showwarning(APP, self.why_not("Undo", res))
        self.runner.start((self.py312 or [sys.executable.replace("pythonw.exe", "python.exe")]) + [
            os.path.join(HERE, "weapon_build.py"), "undo", "--backup", s["dir"]], self.log_line, done, job="Undo")

    # ---------------------------------------------------------------- export
    def export(self):
        cp, mp = WB.export(self.data)
        self.say("Exported %s and %s%s" % (cp, mp, "  (includes the unsaved changes)" if self.n_changes() else ""))
        try:
            os.startfile(os.path.dirname(cp))
        except OSError:
            pass

    def on_close(self):
        gtt, job = getattr(self, "gtt", None), self.runner.job
        if gtt is not None and gtt.installing:                  # that save runs inside this window: closing would cut it off
            messagebox.showinfo(APP, "The save of the Box / Wall / PaP / Rarity / Armory tabs is still running. Closing now would leave the game "
                                     "files half done.\n\nPlease wait: the log on that tab says when it is finished.")
            return
        if job and not messagebox.askyesno(APP, "%s is still running. Please wait until this window says how it ended.\n\nIf you close now, it goes on "
                                                "by itself: it still puts the old files back when something fails, but you do not see whether it "
                                                "worked. Do not start BO7 in the next few minutes then.\n\nClose anyway?" % job):
            return
        if gtt is not None and gtt.dirty and not messagebox.askyesno(
                APP, "The Box / Wall / PaP / Rarity / Armory tabs have changes that are not saved. Close anyway?"):
            return
        if self.n_changes() and not (job == "Save & Build" and self.sig() == self.saving) and not messagebox.askyesno(
                APP, "You have changes that are not built yet. Close anyway and lose them?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    tab = sys.argv[sys.argv.index("--tab") + 1] if "--tab" in sys.argv and sys.argv.index("--tab") + 1 < len(sys.argv) else None
    new = False
    try:                                                    # 12-22: the new window, when the shared look is there
        import bw_ui
        if getattr(root, "_bw_look", None) is not None:
            import bw_armory_ui
            new = True
    except ImportError:
        pass
    if new:
        root.title(APP)
        root.geometry("%dx%d" % (min(1640, root.winfo_screenwidth() - 60), min(940, root.winfo_screenheight() - 100)))
        root.minsize(1180, 720)
        apps = []
        tool = bw_armory_ui.WeaponTool(root, lambda parent: apps.append(App(root, parent, lambda: tool.shell.show("armory"))), start="workbench" if tab else "armory")
        root.protocol("WM_DELETE_WINDOW", lambda: tool.close(apps[0].on_close if apps else root.destroy))
        tool.on_workbench = lambda: root.protocol("WM_DELETE_WINDOW", lambda: tool.close(apps[0].on_close))
        if apps:
            tool.on_workbench()
    else:
        apps = [App(root)]
    if tab:   # box_maker.pyw opens the Box tab
        apps[0].gtt.select(tab)
    from shared_asset_review import attach
    attach(root, skeleton=True)
    root.mainloop()


if __name__ == "__main__":
    main()
