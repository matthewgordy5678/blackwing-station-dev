"""Blackwing Gun Tool tabs (12-01, claude-box-maker): MYSTERY BOX, WALL GUNS, PACK-A-PUNCH, RARITY, ARMORY inside the
Gun Tool window (tools\\weapon_maker.pyw), plus the shared Tk pieces (style, SpotList, BuildBar) the Workbench Maker and
the Economy Maker use. Engines: box_maker_core.py, gun_tool_core.py, economy_core.py, workbench_core.py.

One bar on each of these tabs: Target BO7 / BO3, 1. Check, 2. Save & Build (the box lists + the Gun Tool data + the
Mustafar start-room wall buys together), Install (BO7 must be closed). The Weapon tab keeps its own Save & Build.
"""
import copy
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import box_maker_core as C  # noqa: E402
import gun_tool_core as G  # noqa: E402

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
VER_WORDS = {"verified": "OK", "known": "known", "fallback": "fallback", "unverified": "UNVERIFIED"}
SHOW = ("All guns", "Our guns", "BO7 guns (own name)", "Wonder weapons", "Verified names only")
MAP_CHOICES = ["%s  [%s]" % (t, m) for m, t, _s, _x in C.MAPS]


def map_from_choice(s):
    return s.rsplit("[", 1)[-1].rstrip("]") if "[" in (s or "") else "all"


def apply_style(root):
    s = ttk.Style(root)
    try:
        s.theme_use("clam")
    except tk.TclError:
        pass
    s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10), bordercolor="#3a4252")
    s.configure("TFrame", background=BG)
    s.configure("TLabel", background=BG, foreground=FG)
    s.configure("Dim.TLabel", foreground=DIM)
    s.configure("Head.TLabel", font=("Segoe UI", 14, "bold"), foreground=ACCENT)
    s.configure("Big.TLabel", font=("Segoe UI", 11, "bold"))
    s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
    s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a303b")], foreground=[("disabled", "#6b7487")])
    s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
    s.map("Accent.TButton", background=[("active", "#0891b2"), ("disabled", "#2a303b")])
    s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
    s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
    s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
    s.configure("TSpinbox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
    s.configure("TCheckbutton", background=BG, foreground=FG)
    s.map("TCheckbutton", background=[("active", BG)])
    s.configure("TNotebook", background=BG, borderwidth=0)
    s.configure("TNotebook.Tab", background="#2a303b", foreground=DIM, padding=(14, 6))
    s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
    s.configure("TLabelframe", background=BG, foreground=FG)
    s.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
    s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
    s.map("Treeview", background=[("selected", "#0e7490")])
    s.configure("Treeview.Heading", background="#2a303b", foreground=FG)
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", FG)


def make_tree(parent, cols, widths, height=14):
    f = ttk.Frame(parent)
    t = ttk.Treeview(f, columns=cols, show="headings", height=height, selectmode="browse")
    for c, w in zip(cols, widths):
        t.heading(c, text=c)
        t.column(c, width=w, anchor="w", stretch=c == cols[0])
    sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sb.set)
    t.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    for tag, col in (("dim", DIM), ("warn", WARN), ("bad", BAD), ("ww", "#ff9a5c"), ("good", GOOD)):
        t.tag_configure(tag, foreground=col)
    return f, t


def num(s, d=0.0):
    try:
        return float(str(s).strip())
    except ValueError:
        return d


class LogBox(ttk.Frame):
    """a log text + a queue so worker threads can write to it"""

    def __init__(self, parent, height=8):
        super().__init__(parent)
        self.q = queue.Queue()
        self.t = tk.Text(self, height=height, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="word")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.t.yview)
        self.t.configure(yscrollcommand=sb.set)
        self.t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, col in (("ERROR", BAD), ("WARN", WARN), ("OK", GOOD), ("NOTE", DIM)):
            self.t.tag_configure(tag, foreground=col)
        self.after(150, self.pump)

    def log(self, msg, tag=None):
        if tag is None:
            m = str(msg)
            tag = "ERROR" if m.startswith(("FAIL", "ERROR", "CHECKS FAILED")) else "WARN" if m.startswith(("WARN", "SKIP")) \
                else "OK" if m.startswith(("OK", "ALL CHECKS")) else None
        self.t.insert("end", str(msg) + "\n", tag or ())
        self.t.see("end")

    def post(self, msg):
        self.q.put(("log", msg))

    def call(self, fn):
        self.q.put(("call", fn))

    def pump(self):
        try:
            while True:
                kind, v = self.q.get_nowait()
                if kind == "log":
                    self.log(v)
                else:
                    v()
        except queue.Empty:
            pass
        try:
            self.after(150, self.pump)
        except tk.TclError:
            pass


class BuildBar(ttk.Frame):
    """Target BO7/BO3 + 1. Check + 2. Save & Build + Install; owner.do_check(target) / owner.do_build(target, install)"""

    def __init__(self, parent, owner, label="2. Save & Build", tool=None, only=("bo7", "bo3")):
        super().__init__(parent)
        self.owner = owner
        ttk.Label(self, text="Target:").pack(side="left")
        values, first = ("BO7", "BO3"), "BO7"
        try:   # 12-01 claude-cod-coverage: tool id -> its games in data\\game_targets.json + the Studio's preselect
            import game_targets as _GT
            if tool:
                values = _GT.labels_for(tool, only=only) or values
            first = _GT.initial_target(tool)
        except Exception:  # noqa: BLE001
            pass
        self.target = tk.StringVar(value=first if first in values else "BO7")
        ttk.Combobox(self, textvariable=self.target, values=values, state="readonly", width=5).pack(side="left", padx=(4, 8))
        self.cb = ttk.Button(self, text="1. Check", command=lambda: owner.do_check(self.target.get()))
        self.cb.pack(side="left")
        self.bb = ttk.Button(self, text=label, style="Accent.TButton", command=lambda: owner.do_build(self.target.get(), self.install.get()))
        self.bb.pack(side="left", padx=(6, 0))
        self.install = tk.BooleanVar(value=True)
        ttk.Checkbutton(self, text="Install into the game (BO7 must be closed)", variable=self.install).pack(side="left", padx=(8, 0))
        self.status = ttk.Label(self, text="", style="Dim.TLabel")
        self.status.pack(side="right")

    def busy(self, b):
        for w in (self.cb, self.bb):
            w.state(["disabled"] if b else ["!disabled"])
        self.status.configure(text="working..." if b else "")


class SpotList(ttk.Frame):
    """per-map spots (world positions): a map picker, a table and a form. fields = [(key, label, kind, default)] with
    kind 'gun' | 'int' | 'float' | 'glow' | 'choice:<a>,<b>'; pos [x, y, z] + yaw are always there.
    get(map id) -> list, set(map id, list) are the owner's; on_change() after every edit."""

    def __init__(self, parent, title, fields, get, set_, on_change, cat=None, maps=None):
        super().__init__(parent)
        self.fields, self.get, self.set_, self.on_change, self.cat = fields, get, set_, on_change, cat or {}
        self.maps = maps or [m for m in C.MAP_IDS]
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text=title, style="Big.TLabel").pack(side="left")
        ttk.Label(top, text="   Map:").pack(side="left")
        self.map = tk.StringVar(value=[c for c in MAP_CHOICES if map_from_choice(c) in self.maps][0])
        cb = ttk.Combobox(top, textvariable=self.map, values=[c for c in MAP_CHOICES if map_from_choice(c) in self.maps],
                          state="readonly", width=40)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        cols = [f[1] for f in fields] + ["x", "y", "z", "yaw"]
        f, self.t = make_tree(self, cols, [150] * len(fields) + [70, 70, 60, 50], height=8)
        f.pack(fill="both", expand=True, pady=4)
        self.t.bind("<<TreeviewSelect>>", self.on_sel)
        form = ttk.Frame(self)
        form.pack(fill="x")
        self.vars = {}
        for key, label, kind, default in fields:
            ttk.Label(form, text=label).pack(side="left")
            v = tk.StringVar(value=str(default))
            self.vars[key] = v
            if kind == "gun":
                names = sorted(("%s  {%s}" % (g["name"], gid) for gid, g in self.cat.items()), key=str.lower)
                w = ttk.Combobox(form, textvariable=v, values=names, width=30)
            elif kind == "glow":
                w = ttk.Combobox(form, textvariable=v, values=G.GLOWS, state="readonly", width=7)
            elif kind.startswith("choice:"):
                w = ttk.Combobox(form, textvariable=v, values=kind[7:].split(","), state="readonly", width=8)
            else:
                w = ttk.Entry(form, textvariable=v, width=8)
            w.pack(side="left", padx=(2, 8))
        pf = ttk.Frame(self)
        pf.pack(fill="x", pady=(4, 0))
        self.pv = {}
        for k in ("x", "y", "z", "yaw"):
            ttk.Label(pf, text=k).pack(side="left")
            self.pv[k] = tk.StringVar(value="0")
            ttk.Entry(pf, textvariable=self.pv[k], width=9).pack(side="left", padx=(2, 8))
        ttk.Button(pf, text="Add", command=self.add).pack(side="left")
        ttk.Button(pf, text="Update selected", command=self.update).pack(side="left", padx=4)
        ttk.Button(pf, text="Remove", command=self.remove).pack(side="left")
        ttk.Label(self, text="Positions are BO7 world coordinates (stand there in game; dvar cg_drawViewpos 1 shows them).",
                  style="Dim.TLabel").pack(anchor="w")
        self.fill()

    def mid(self):
        return map_from_choice(self.map.get())

    def fill(self):
        self.t.delete(*self.t.get_children())
        for i, s in enumerate(self.get(self.mid())):
            vals = []
            for key, _l, kind, _d in self.fields:
                v = s.get(key, "")
                vals.append(("%s {%s}" % (self.cat[v]["name"], v)) if kind == "gun" and v in self.cat else v)
            self.t.insert("", "end", iid=str(i), values=vals + ["%g" % s["pos"][0], "%g" % s["pos"][1], "%g" % s["pos"][2], "%g" % s.get("yaw", 0)])

    def on_sel(self, _e=None):
        sel = self.t.selection()
        if not sel:
            return
        s = self.get(self.mid())[int(sel[0])]
        for key, _l, kind, _d in self.fields:
            v = s.get(key, "")
            self.vars[key].set(("%s  {%s}" % (self.cat[v]["name"], v)) if kind == "gun" and v in self.cat else str(v))
        for i, k in enumerate(("x", "y", "z")):
            self.pv[k].set("%g" % s["pos"][i])
        self.pv["yaw"].set("%g" % s.get("yaw", 0))

    def item(self):
        o = {"pos": [num(self.pv["x"].get()), num(self.pv["y"].get()), num(self.pv["z"].get())], "yaw": num(self.pv["yaw"].get())}
        for key, _l, kind, d in self.fields:
            v = self.vars[key].get()
            if kind == "gun":
                v = v.rsplit("{", 1)[-1].rstrip("}").strip() if "{" in v else v.strip()
                if v not in self.cat:
                    messagebox.showwarning("Spots", "Pick a gun from the list (unknown: %s)" % v)
                    return None
            elif kind in ("int",):
                v = int(num(v, d))
            elif kind == "float":
                v = num(v, d)
            o[key] = v
        return o

    def add(self):
        o = self.item()
        if o is None:
            return
        lst = list(self.get(self.mid()))
        lst.append(o)
        self.set_(self.mid(), lst)
        self.fill()
        self.on_change()

    def update(self):
        sel = self.t.selection()
        o = self.item()
        if not sel or o is None:
            return
        lst = list(self.get(self.mid()))
        lst[int(sel[0])] = o
        self.set_(self.mid(), lst)
        self.fill()
        self.on_change()

    def remove(self):
        sel = self.t.selection()
        if not sel:
            return
        lst = list(self.get(self.mid()))
        del lst[int(sel[0])]
        self.set_(self.mid(), lst)
        self.fill()
        self.on_change()


# ===================================================================================================== Gun Tool tabs
class GunToolTabs:
    """adds MYSTERY BOX, WALL GUNS, PACK-A-PUNCH, RARITY and ARMORY tabs to notebook nb"""

    def __init__(self, nb, root):
        self.nb, self.root = nb, root
        self.dirty = False
        self.busy = False
        self.cat = C.catalog()
        saved = C.load_lists(default_if_missing=False)
        self.suggested = saved is None
        self.lists = saved if saved is not None else C.default_lists(self.cat)
        self.gt = G.load()
        self.startroom = G.startroom_walls()
        self.tabs = {}
        for key, title, fn in (("box", "Mystery Box", self.build_box), ("wall", "Wall Guns", self.build_wall),
                               ("pap", "Pack-a-Punch", self.build_pap), ("rarity", "Rarity", self.build_rarity),
                               ("armory", "Armory", self.build_armory)):
            fr = ttk.Frame(nb)
            nb.add(fr, text=title)
            self.tabs[key] = fr
            bar = BuildBar(fr, self, "2. Save & Build (Box / Wall / PaP / Rarity / Armory)")
            bar.pack(fill="x", padx=6, pady=(6, 2))
            fr.bar = bar
            body = ttk.Frame(fr)
            body.pack(fill="both", expand=True, padx=6)
            fr.logbox = LogBox(fr, height=7)
            fn(body)
            fr.logbox.pack(fill="x", padx=6, pady=(4, 6))
        self.logbox = self.tabs["box"].logbox
        self.log("Gun Tool tabs: %d guns. %s" % (len(self.cat), "No data\\box_lists.json yet: SUGGESTED box lists shown (the game "
                                                                  "is unchanged until you Save & Build)." if self.suggested else ""))

    def select(self, key):
        if key in self.tabs:
            self.nb.select(self.tabs[key])

    def cur_log(self):
        try:
            w = self.nb.nametowidget(self.nb.select())
            return getattr(w, "logbox", self.logbox)
        except (KeyError, tk.TclError):
            return self.logbox

    def log(self, msg, tag=None):
        self.cur_log().log(msg, tag)

    def mark(self):
        self.dirty = True

    # ---------------------------------------------------------------- check / build (all five tabs)
    def problems(self):
        return C.check(self.lists, self.cat) + G.check(self.gt, self.cat)

    def do_check(self, target):
        lb = self.cur_log()
        probs = self.problems()
        lb.log("---- Check (%s) ----" % target, "NOTE")
        for lvl, _m, txt in probs:
            lb.log("%-5s %s" % (lvl, txt), lvl)
        for x in G.LIMITS:
            lb.log("NOTE  limit: " + x, "NOTE")
        ne = len([p for p in probs if p[0] == "ERROR"])
        lb.log("%s: %d errors, %d warnings" % ("CHECKS FAILED" if ne else "OK check", ne, len([p for p in probs if p[0] == "WARN"])))

    def do_build(self, target, install):
        if self.busy:
            return
        lb = self.cur_log()
        errs = [p for p in self.problems() if p[0] == "ERROR"]
        if errs:
            for _l, _m, t in errs:
                lb.log("ERROR " + t)
            messagebox.showerror("Weapon Tool", "%d problems - fix them first (see the log)." % len(errs))
            return
        if target == "BO7" and install and C.bo7_running():
            if not messagebox.askyesno("Weapon Tool", "BO7 is running: nothing can be installed now.\n\nBuild and check only?"):
                return
            install = False
        lists, gt, sr = C.normalize(copy.deepcopy(self.lists)), G.normalize(copy.deepcopy(self.gt)), copy.deepcopy(self.startroom)
        self.busy = True
        bars = [t.bar for t in self.tabs.values()]
        for b in bars:
            b.busy(True)
        lb.log("---- Save & Build (%s%s) ----" % (target, ", install" if target == "BO7" and install else ", check only"), "NOTE")

        def work():
            try:
                if target == "BO3":
                    import bo3_target
                    out = os.path.join(bo3_target.out_root(), "guns")
                    r = C.bo3_export(lists, out=os.path.join(out, "box"), log=lb.post)
                    files = G.bo3_export(gt, os.path.join(out, "gun_tool"))
                    r["changed"] += files
                    r["stage"] = out
                else:
                    r = G.build(lists=lists, gun_tool=gt, install=install, startroom=sr if install else None, log=lb.post)
                for w in r.get("warnings", [])[:40]:
                    lb.post("WARN " + w)
                ok, applied, where = r.get("ok"), bool(r.get("applied")), r.get("stage")
            except Exception as e:  # noqa: BLE001
                ok, applied, where = False, False, None
                lb.post("ERROR %s: %s" % (type(e).__name__, e))

            def done():
                self.busy = False
                for b in bars:
                    b.busy(False)
                if target == "BO7" and applied:
                    self.dirty = False
                    self.suggested = False
                    lb.log("OK  saved + installed. In game: bw_box_list_now / bw_box_list_last, bw_gt_now / bw_gt_last.")
                elif ok:
                    lb.log("OK  built into %s%s" % (where, "" if target == "BO3" else " (not installed)"))
                else:
                    lb.log("FAIL see the lines above")
            lb.call(done)
        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------------- MYSTERY BOX
    def build_box(self, body):
        pw = tk.PanedWindow(body, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw)
        ttk.Label(left, text="Maps", style="Big.TLabel").pack(anchor="w")
        f, self.maps_t = make_tree(left, ("Map", "Box"), (170, 140))
        f.pack(fill="both", expand=True)
        self.maps_t.bind("<<TreeviewSelect>>", self.on_map_pick)
        sk = ttk.Frame(left)
        sk.pack(fill="x", pady=(4, 0))
        ttk.Label(sk, text="Kronos stock guns:").pack(side="left")
        self.stock = tk.StringVar(value=C.STOCK_MODES[self.lists.get("kronos_stock_mode")])
        cb = ttk.Combobox(sk, textvariable=self.stock, values=list(C.STOCK_MODES.values()), state="readonly", width=22)
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", self.on_stock)
        pw.add(left, minsize=240, width=330)

        mid = ttk.Frame(pw)
        self.map_title = ttk.Label(mid, text="", style="Big.TLabel")
        self.map_title.pack(anchor="w")
        row = ttk.Frame(mid)
        row.pack(fill="x")
        self.own = tk.BooleanVar()
        self.own_cb = ttk.Checkbutton(row, text="This map has its own box list", variable=self.own, command=self.on_own)
        self.own_cb.pack(side="left")
        self.use_all = tk.BooleanVar()
        self.use_all_cb = ttk.Checkbutton(row, text="+ the All maps guns", variable=self.use_all, command=self.on_use_all)
        self.use_all_cb.pack(side="left", padx=(10, 0))
        row2 = ttk.Frame(mid)
        row2.pack(fill="x", pady=(2, 0))
        ttk.Label(row2, text="BO7's own box gun stays on").pack(side="left")
        self.keep_s = ttk.Scale(row2, from_=0, to=100, orient="horizontal", length=160, command=self.on_keep)
        self.keep_s.pack(side="left", padx=6)
        self.keep_l = ttk.Label(row2, text="40 % of spins", width=13)
        self.keep_l.pack(side="left")
        self.remove = tk.BooleanVar()
        ttk.Checkbutton(row2, text="Remove BO7 defaults (only our list)", variable=self.remove, command=self.on_remove).pack(side="left")
        f, self.box_t = make_tree(mid, ("Gun", "Class", "Weight", "Chance", "Wonder", "From", "Name check"), (190, 90, 55, 65, 55, 75, 85))
        f.pack(fill="both", expand=True, pady=(4, 0))
        self.box_t.bind("<<TreeviewSelect>>", self.on_box_sel)
        self.box_t.bind("<Delete>", lambda e: self.remove_gun())
        e1 = ttk.Frame(mid)
        e1.pack(fill="x", pady=(4, 0))
        self.sel_l = ttk.Label(e1, text="(pick a gun)", width=26)
        self.sel_l.pack(side="left")
        ttk.Label(e1, text="Weight").pack(side="left")
        self.w_s = ttk.Scale(e1, from_=0, to=100, orient="horizontal", length=150, command=self.on_weight_scale)
        self.w_s.pack(side="left", padx=4)
        self.w_v = tk.StringVar(value="0")
        sp = ttk.Spinbox(e1, from_=0, to=1000, textvariable=self.w_v, width=6, command=self.on_weight_spin)
        sp.pack(side="left")
        sp.bind("<Return>", lambda e: self.on_weight_spin())
        self.ww = tk.BooleanVar()
        ttk.Checkbutton(e1, text="Wonder weapon (one at a time)", variable=self.ww, command=self.on_ww).pack(side="left", padx=(8, 0))
        e2 = ttk.Frame(mid)
        e2.pack(fill="x", pady=(4, 0))
        ttk.Button(e2, text="Remove from box", command=self.remove_gun).pack(side="left")
        ttk.Button(e2, text="Copy list to...", command=self.copy_to).pack(side="left", padx=6)
        ttk.Button(e2, text="Suggested list", command=self.suggest).pack(side="left")
        ttk.Button(e2, text="Clear list", command=self.clear_list).pack(side="left", padx=6)
        self.sum_l = ttk.Label(mid, text="", style="Dim.TLabel", wraplength=620, justify="left")
        self.sum_l.pack(anchor="w")
        pw.add(mid, minsize=480, width=640)

        right = ttk.Frame(pw)
        ttk.Label(right, text="Guns we can give", style="Big.TLabel").pack(anchor="w")
        fr = ttk.Frame(right)
        fr.pack(fill="x")
        self.search = tk.StringVar()
        ttk.Entry(fr, textvariable=self.search, width=16).pack(side="left")
        self.search.trace_add("write", lambda *a: self.fill_guns())
        self.cls = tk.StringVar(value="Any class")
        c1 = ttk.Combobox(fr, textvariable=self.cls, values=["Any class"] + sorted({g["cls_word"] for g in self.cat.values()}),
                          state="readonly", width=13)
        c1.pack(side="left", padx=4)
        c1.bind("<<ComboboxSelected>>", lambda e: self.fill_guns())
        self.show = tk.StringVar(value=SHOW[0])
        c2 = ttk.Combobox(fr, textvariable=self.show, values=SHOW, state="readonly", width=17)
        c2.pack(side="left")
        c2.bind("<<ComboboxSelected>>", lambda e: self.fill_guns())
        f, self.gun_t = make_tree(right, ("Name", "Class", "Group", "BO7 gun", "Name check"), (150, 80, 100, 100, 75))
        f.pack(fill="both", expand=True, pady=(4, 0))
        self.gun_t.bind("<Double-1>", lambda e: self.add_gun())
        self.gun_t.bind("<<TreeviewSelect>>", self.on_gun_sel)
        ttk.Button(right, text="<-  Add to this map's box", style="Accent.TButton", command=self.add_gun).pack(anchor="w", pady=4)
        self.gun_note = ttk.Label(right, text="", style="Dim.TLabel", wraplength=440, justify="left")
        self.gun_note.pack(anchor="w")
        pw.add(right, minsize=360, width=470)
        self.cur = "all"
        self.sel_gid = None
        self._mute = False
        self.fill_guns()
        self.show_map("all")

    def ml(self, mid=None):
        return self.lists["maps"].get(mid or self.cur)

    def name(self, gid):
        g = self.cat.get(gid)
        return g["name"] if g else gid

    def ensure_own(self, ask=True):
        ml = self.ml()
        if ml and ml.get("own"):
            return True
        if self.cur != "all" and ask and not messagebox.askyesno("Weapon Tool", "%s uses the All maps list now.\n\nGive it its own box "
                                                                            "list (it keeps the All maps guns and adds yours)?" % C.MAP_TITLE[self.cur]):
            return False
        if ml is None:
            ml = C.empty_map(True, self.cur != "all" and self.cur not in C.NO_STAR_WARS)
            self.lists["maps"][self.cur] = ml
        ml["own"] = True
        return True

    def fill_maps(self):
        keep = self.maps_t.selection()
        self.maps_t.delete(*self.maps_t.get_children())
        for mid, title, _scope, _m in C.MAPS:
            lid = C.active_list_id(self.lists, mid)
            if lid == mid:
                txt, tag = "own list, %d guns" % len(C.effective(self.lists, mid)), "good"
            elif lid == "all":
                txt, tag = "uses All maps", "dim"
            else:
                txt, tag = "BO7 box (no list)", "dim"
            self.maps_t.insert("", "end", iid=mid, values=(title, txt), tags=(tag,))
        if keep and self.maps_t.exists(keep[0]):
            self.maps_t.selection_set(keep[0])

    def on_map_pick(self, _e=None):
        # fill_maps() selects the same row again after every redraw: only a different map may redraw, else it never ends
        s = self.maps_t.selection()
        if s and s[0] != self.cur:
            self.show_map(s[0])

    def show_map(self, mid):
        self.cur = mid
        self.sel_gid = None
        ml = self.ml()
        self._mute = True
        self.map_title.configure(text=C.MAP_TITLE[mid] + ("" if mid == "all" else "   (%s)" % {"our": "our map", "stock": "BO7 map, when no map of ours runs on it"}[C.MAP_SCOPE[mid]]))
        self.own.set(bool(ml and ml.get("own")))
        self.use_all.set(bool(ml and ml.get("use_all")))
        if mid == "all":
            self.own_cb.configure(text="Use the All maps list (default for every map without its own)")
            self.use_all_cb.state(["disabled"])
        else:
            self.own_cb.configure(text="This map has its own box list")
            self.use_all_cb.state(["!disabled"] if self.own.get() else ["disabled"])
        src = ml if (ml and ml.get("own")) else self.ml("all")
        kp = int(src.get("keep_bo7_pct", 40)) if src else 40
        self.keep_s.set(kp)
        self.keep_l.configure(text="%d %% of spins" % kp)
        self.remove.set(bool(src and src.get("remove_bo7")))
        self._mute = False
        if not self.maps_t.exists(mid):
            self.fill_maps()
        if not self.maps_t.selection() or self.maps_t.selection()[0] != mid:
            self.maps_t.selection_set(mid)
        self.fill_box()

    def fill_box(self):
        t = self.box_t
        y = t.yview()
        t.delete(*t.get_children())
        lid = C.active_list_id(self.lists, self.cur)
        ch = C.chances(self.lists, self.cur)
        rows = []
        if lid:
            own = self.lists["maps"][lid]
            seen = set()
            for e in own["guns"]:
                gid = C.entry_id(e)
                seen.add(gid)
                rows.append((gid, e["weight"], e["ww"], ("this map" if lid == self.cur else "All maps") if e["weight"] > 0 else "taken out"))
            if lid != "all" and own.get("use_all") and "all" in self.lists["maps"]:
                for e in self.lists["maps"]["all"]["guns"]:
                    gid = C.entry_id(e)
                    if gid not in seen:
                        rows.append((gid, e["weight"], e["ww"], "All maps"))
        rows.sort(key=lambda r: (r[3] == "taken out", -ch.get(r[0], 0), self.name(r[0]).lower()))
        for gid, w, ww, frm in rows:
            g = self.cat.get(gid)
            ver = VER_WORDS.get(g["verified"], "?") if g else "UNKNOWN"
            tag = "dim" if frm == "taken out" else "bad" if not g or ver == "UNVERIFIED" else "warn" if ver == "fallback" else "ww" if ww else ""
            pct = ch.get(gid)
            t.insert("", "end", iid=gid, values=(self.name(gid), g["cls_word"] if g else "?", w,
                                                 ("%.2f %%" % pct) if pct is not None and w > 0 else "-", "yes" if ww else "", frm, ver),
                     tags=(tag,) if tag else ())
        t.yview_moveto(y[0])
        if self.sel_gid and t.exists(self.sel_gid):
            t.selection_set(self.sel_gid)
        if lid is None:
            s = "No list: this map's box gives BO7's own guns (as before). Add a gun to start a list."
        else:
            s = "%s  %d guns.  BO7's own gun: %.1f %% of spins.  Our wonder weapons: %.2f %% of spins." % (
                "This map's own list." if lid == self.cur else "Uses the All maps list.", len(C.effective(self.lists, self.cur)),
                ch.get("_bo7", 0), ch.get("_ww", 0))
        self.sum_l.configure(text=s)
        self.fill_maps()

    def on_own(self):
        if self._mute:
            return
        if self.cur == "all":
            self.lists["maps"].setdefault("all", C.empty_map(True, False))["own"] = self.own.get()
        elif self.own.get():
            self.ensure_own(ask=False)
        elif self.ml():
            self.ml()["own"] = False
        self.mark()
        self.show_map(self.cur)

    def on_use_all(self):
        if self._mute or self.cur == "all" or not self.ml():
            return
        self.ml()["use_all"] = self.use_all.get()
        self.mark()
        self.fill_box()

    def on_keep(self, v):
        kp = int(float(v))
        self.keep_l.configure(text="%d %% of spins" % kp)
        if self._mute:
            return
        if not (self.ml() and self.ml().get("own")) and not self.ensure_own():
            self.show_map(self.cur)
            return
        ml = self.ml()
        if ml.get("keep_bo7_pct") != kp:
            ml["keep_bo7_pct"] = kp
            if kp > 0 and ml.get("remove_bo7"):
                ml["remove_bo7"] = False
                self.remove.set(False)
            self.mark()
            self.fill_box()

    def on_remove(self):
        if self._mute:
            return
        if not (self.ml() and self.ml().get("own")) and not self.ensure_own():
            self.show_map(self.cur)
            return
        self.ml()["remove_bo7"] = self.remove.get()
        self.mark()
        self.fill_box()

    def entry(self, gid, create=True):
        if not self.ensure_own():
            return None
        ml = self.ml()
        for e in ml["guns"]:
            if C.entry_id(e) == gid:
                return e
        if not create:
            return None
        base = None
        if self.cur != "all" and ml.get("use_all") and "all" in self.lists["maps"]:
            base = next((e for e in self.lists["maps"]["all"]["guns"] if C.entry_id(e) == gid), None)
        e = copy.deepcopy(base) if base else C.make_entry(gid, 5, self.cat.get(gid, {}).get("is_ww", False))
        ml["guns"].append(e)
        return e

    def on_box_sel(self, _e=None):
        s = self.box_t.selection()
        if not s:
            return
        self.sel_gid = s[0]
        vals = self.box_t.item(self.sel_gid, "values")
        self._mute = True
        w = int(vals[2])
        self.w_s.configure(to=max(100, w))
        self.w_s.set(w)
        self.w_v.set(str(w))
        self.ww.set(vals[4] == "yes")
        self._mute = False
        self.sel_l.configure(text=self.name(self.sel_gid)[:32])
        g = self.cat.get(self.sel_gid)
        self.gun_note.configure(text=(g["note"] if g else "unknown gun"))

    def set_weight(self, w):
        if self._mute or not self.sel_gid:
            return
        e = self.entry(self.sel_gid)
        if e is None:
            self.show_map(self.cur)
            return
        w = max(0, min(1000, int(w)))
        if e["weight"] != w:
            e["weight"] = w
            self.mark()
            self.fill_box()

    def on_weight_scale(self, v):
        if self._mute:
            return
        self.w_v.set(str(int(float(v))))
        self.set_weight(float(v))

    def on_weight_spin(self):
        w = int(num(self.w_v.get(), -1))
        if w < 0:
            return
        self._mute = True
        self.w_s.configure(to=max(100, w))
        self.w_s.set(w)
        self._mute = False
        self.set_weight(w)

    def on_ww(self):
        if self._mute or not self.sel_gid:
            return
        e = self.entry(self.sel_gid)
        if e is not None:
            e["ww"] = self.ww.get()
            self.mark()
        self.fill_box()

    def remove_gun(self):
        if not self.sel_gid or not self.ensure_own():
            return
        gid, ml = self.sel_gid, self.ml()
        in_all = self.cur != "all" and ml.get("use_all") and any(C.entry_id(e) == gid for e in self.lists["maps"].get("all", {}).get("guns", []))
        if in_all:
            self.entry(gid)["weight"] = 0          # an All maps gun is taken out on this map only
        else:
            ml["guns"] = [e for e in ml["guns"] if C.entry_id(e) != gid]
        self.sel_gid = None
        self.mark()
        self.fill_box()

    def add_gun(self):
        s = self.gun_t.selection()
        if not s:
            return
        gid = s[0]
        g = self.cat[gid]
        if self.cur in C.NO_STAR_WARS and g["star_wars"]:
            messagebox.showwarning("Weapon Tool", "%s is a Star Wars gun. The Harvest map has no Star Wars (owner's rule)." % g["name"])
            return
        e = self.entry(gid)
        if e is None:
            return
        if e["weight"] <= 0:
            e["weight"] = 2 if g["is_ww"] else 5
        if g["is_ww"]:
            e["ww"] = True
        self.sel_gid = gid
        self.mark()
        self.fill_box()
        self.log("added %s to %s (weight %d%s)" % (g["name"], C.MAP_TITLE[self.cur], e["weight"], ", wonder weapon" if e["ww"] else ""))

    def copy_to(self):
        ml = self.ml()
        if not ml or not ml.get("own"):
            messagebox.showinfo("Weapon Tool", "This map has no own list to copy.")
            return
        w = tk.Toplevel(self.root)
        w.title("Copy list")
        w.configure(bg=BG)
        ttk.Label(w, text="Copy the %s list onto (replaces their lists):" % C.MAP_TITLE[self.cur]).pack(anchor="w", padx=10, pady=8)
        vs = {}
        for mid, title, _s, _m in C.MAPS:
            if mid not in (self.cur, "all"):
                vs[mid] = tk.BooleanVar()
                ttk.Checkbutton(w, text=title, variable=vs[mid]).pack(anchor="w", padx=16)

        def go():
            n = 0
            for mid, v in vs.items():
                if v.get():
                    nl = copy.deepcopy(ml)
                    if mid in C.NO_STAR_WARS:
                        nl["guns"] = [e for e in nl["guns"] if not self.cat.get(C.entry_id(e), {}).get("star_wars")]
                        nl["use_all"] = False
                    self.lists["maps"][mid] = nl
                    n += 1
            if n:
                self.mark()
                self.fill_box()
            w.destroy()
        ttk.Button(w, text="Copy", style="Accent.TButton", command=go).pack(anchor="e", padx=10, pady=10)

    def suggest(self):
        sug = C.default_lists(self.cat)["maps"].get(self.cur)
        if sug is None:
            if not messagebox.askyesno("Weapon Tool", "No suggested list for %s (it uses All maps).\nRemove its own list?" % C.MAP_TITLE[self.cur]):
                return
            self.lists["maps"].pop(self.cur, None)
        else:
            if not messagebox.askyesno("Weapon Tool", "Replace the %s list with the suggested one?" % C.MAP_TITLE[self.cur]):
                return
            self.lists["maps"][self.cur] = sug
        self.mark()
        self.show_map(self.cur)

    def clear_list(self):
        ml = self.ml()
        if ml and ml.get("guns") and messagebox.askyesno("Weapon Tool", "Take every gun off the %s list?" % C.MAP_TITLE[self.cur]):
            ml["guns"] = []
            self.mark()
            self.fill_box()

    def on_stock(self, _e=None):
        v = self.stock.get()
        self.lists["kronos_stock_mode"] = next(k for k, t in C.STOCK_MODES.items() if t == v)
        self.mark()

    def fill_guns(self):
        t = self.gun_t
        t.delete(*t.get_children())
        q, cls, show = self.search.get().strip().lower(), self.cls.get(), self.show.get()
        for gid, g in sorted(self.cat.items(), key=lambda kv: (kv[1]["kind"] != "ours", kv[1]["name"].lower())):
            if q and q not in g["name"].lower() and q not in gid.lower() and q not in g["bo7_name"].lower():
                continue
            if cls != "Any class" and g["cls_word"] != cls:
                continue
            if show == SHOW[1] and g["kind"] != "ours" or show == SHOW[2] and g["kind"] != "bo7" \
                    or show == SHOW[3] and not g["is_ww"] or show == SHOW[4] and g["verified"] != "verified":
                continue
            ver = VER_WORDS.get(g["verified"], "?")
            tag = "bad" if ver == "UNVERIFIED" else "warn" if ver == "fallback" else "ww" if g["is_ww"] else ""
            t.insert("", "end", iid=gid, values=(g["name"], g["cls_word"], g["group_word"], g["bo7_name"], ver), tags=(tag,) if tag else ())

    def on_gun_sel(self, _e=None):
        s = self.gun_t.selection()
        if s:
            g = self.cat[s[0]]
            self.gun_note.configure(text="%s: %s%s%s" % (g["name"], g["note"], "  Star Wars." if g["star_wars"] else "",
                                                         ("  (BO7 gun of %s only)" % g["map_only"]) if g.get("map_only") else ""))

    # ---------------------------------------------------------------- WALL GUNS
    def build_wall(self, body):
        ttk.Label(body, text="Wall guns: walk up, hold [Use] = buy (price), again with the gun in hand = ammo for half. "
                             "Glow: the looped yellow wall-buy light (proven in our packs) or the green power-up glow.",
                  style="Dim.TLabel", wraplength=1100).pack(anchor="w")
        self.wall_spots = SpotList(body, "Wall guns", [("gun", "Gun", "gun", ""), ("price", "Price", "int", 1200), ("glow", "Glow", "glow", "yellow")],
                                   lambda m: self.gt["wall"].get(m, []), self._set_sec("wall"), self.mark, cat=self.cat)
        self.wall_spots.pack(fill="both", expand=True, pady=(4, 6))
        lf = ttk.LabelFrame(body, text="Mustafar start room wall buys (layout frame; data\\maps\\startroom_bo3_mustafar.json - rebuild that pack after a save)")
        lf.pack(fill="x")
        f, self.sr_t = make_tree(lf, ("BO3 gun", "Name", "BO7 gun", "Price", "pos", "facing"), (130, 120, 130, 60, 200, 60), height=4)
        f.pack(fill="x", padx=4, pady=4)
        fr = ttk.Frame(lf)
        fr.pack(fill="x", padx=4, pady=(0, 4))
        self.sr_v = {k: tk.StringVar() for k in ("bo3", "name", "bo7", "price", "x", "y", "z", "facing")}
        for k in ("bo3", "name", "bo7", "price", "x", "y", "z", "facing"):
            ttk.Label(fr, text=k).pack(side="left")
            ttk.Entry(fr, textvariable=self.sr_v[k], width=12 if k in ("bo3", "name", "bo7") else 7).pack(side="left", padx=(2, 6))
        ttk.Button(fr, text="Add", command=lambda: self.sr_edit("add")).pack(side="left")
        ttk.Button(fr, text="Update", command=lambda: self.sr_edit("upd")).pack(side="left", padx=4)
        ttk.Button(fr, text="Remove", command=lambda: self.sr_edit("del")).pack(side="left")
        self.sr_t.bind("<<TreeviewSelect>>", self.sr_sel)
        self.sr_fill()

    def _set_sec(self, sec):
        def set_(mid, lst):
            if lst:
                self.gt[sec][mid] = lst
            else:
                self.gt[sec].pop(mid, None)
        return set_

    def sr_fill(self):
        self.sr_t.delete(*self.sr_t.get_children())
        for i, w in enumerate(self.startroom):
            self.sr_t.insert("", "end", iid=str(i), values=(w.get("bo3", ""), w.get("name", ""), w.get("bo7", ""), w.get("price", ""),
                                                            " ".join("%g" % v for v in w.get("pos", [])), w.get("facing", "")))

    def sr_sel(self, _e=None):
        s = self.sr_t.selection()
        if s:
            w = self.startroom[int(s[0])]
            for k in ("bo3", "name", "bo7", "price", "facing"):
                self.sr_v[k].set(str(w.get(k, "")))
            for i, k in enumerate("xyz"):
                self.sr_v[k].set("%g" % (w.get("pos") or [0, 0, 0])[i])

    def sr_edit(self, what):
        s = self.sr_t.selection()
        o = {"bo3": self.sr_v["bo3"].get().strip(), "name": self.sr_v["name"].get().strip(), "bo7": self.sr_v["bo7"].get().strip(),
             "price": int(num(self.sr_v["price"].get(), 1000)), "pos": [num(self.sr_v[k].get()) for k in "xyz"],
             "facing": num(self.sr_v["facing"].get(), 270)}
        if what == "add":
            self.startroom.append(o)
        elif s and what == "upd":
            self.startroom[int(s[0])].update(o)
        elif s:
            del self.startroom[int(s[0])]
        self.mark()
        self.sr_fill()

    # ---------------------------------------------------------------- PACK-A-PUNCH
    def build_pap(self, body):
        ammo = [""] + [x["id"] for x in G.WK._items("ammo")]
        d = self.gt["pap"]["default"]
        lf = ttk.LabelFrame(body, text="Every gun (default)")
        lf.pack(fill="x", pady=4)
        self.pap_v = {"levels": tk.StringVar(value=str(d["levels"]))}
        r0 = ttk.Frame(lf)
        r0.pack(fill="x", padx=6, pady=4)
        ttk.Label(r0, text="Levels (BO3 = 1, BO6/BO7 style = 3)").pack(side="left")
        ttk.Combobox(r0, textvariable=self.pap_v["levels"], values=("1", "2", "3"), state="readonly", width=3).pack(side="left", padx=6)
        for i in range(3):
            r = ttk.Frame(lf)
            r.pack(fill="x", padx=6, pady=2)
            ttk.Label(r, text="Level %d:  cost" % (i + 1), width=14).pack(side="left")
            self.pap_v["c%d" % i] = tk.StringVar(value=str(d["cost"][i]))
            ttk.Entry(r, textvariable=self.pap_v["c%d" % i], width=8).pack(side="left")
            ttk.Label(r, text="  extra damage %").pack(side="left")
            self.pap_v["d%d" % i] = tk.StringVar(value=str(d["dmg_pct"][i]))
            ttk.Entry(r, textvariable=self.pap_v["d%d" % i], width=6).pack(side="left")
            ttk.Label(r, text="  ammo mod (data only)").pack(side="left")
            self.pap_v["a%d" % i] = tk.StringVar(value=d["ammo_mod"][i])
            ttk.Combobox(r, textvariable=self.pap_v["a%d" % i], values=ammo, state="readonly", width=18).pack(side="left")
        ttk.Button(lf, text="Apply", command=self.pap_apply).pack(anchor="w", padx=6, pady=4)
        ttk.Label(body, text="In BO7: extra damage per PaP level (pack_a_punch::get_pap_level, proven) is dealt on top. Costs reach our "
                             "map packs' PaP as dvar bw_pap_costs; BO7's own machine keeps its prices. Mag / reserve boost: BO7's own.",
                  style="Dim.TLabel", wraplength=1100).pack(anchor="w")
        lf2 = ttk.LabelFrame(body, text="Per gun (overrides the default)")
        lf2.pack(fill="both", expand=True, pady=4)
        f, self.pg_t = make_tree(lf2, ("Gun", "Levels", "Costs", "Extra dmg %", "PaP name"), (220, 60, 170, 120, 220), height=7)
        f.pack(fill="both", expand=True, padx=4, pady=4)
        self.pg_t.bind("<<TreeviewSelect>>", self.pg_sel)
        fr = ttk.Frame(lf2)
        fr.pack(fill="x", padx=4, pady=4)
        self.pg_gun = tk.StringVar()
        names = sorted(("%s  {%s}" % (g["name"], gid) for gid, g in self.cat.items() if g["kind"] == "ours"), key=str.lower)
        ttk.Combobox(fr, textvariable=self.pg_gun, values=names, width=30).pack(side="left")
        self.pg_v = {k: tk.StringVar() for k in ("levels", "costs", "dmgs", "name")}
        for k, lab, w in (("levels", "levels", 3), ("costs", "costs a,b,c", 18), ("dmgs", "dmg % a,b,c", 10), ("name", "PaP name", 20)):
            ttk.Label(fr, text=" " + lab).pack(side="left")
            ttk.Entry(fr, textvariable=self.pg_v[k], width=w).pack(side="left")
        ttk.Button(fr, text="Set", command=self.pg_set).pack(side="left", padx=6)
        ttk.Button(fr, text="Remove", command=self.pg_del).pack(side="left")
        self.pg_fill()

    def pap_apply(self):
        d = self.gt["pap"]["default"]
        d["levels"] = int(num(self.pap_v["levels"].get(), 3))
        d["cost"] = [int(num(self.pap_v["c%d" % i].get())) for i in range(3)]
        d["dmg_pct"] = [int(num(self.pap_v["d%d" % i].get())) for i in range(3)]
        d["ammo_mod"] = [self.pap_v["a%d" % i].get() for i in range(3)]
        self.gt = G.normalize(self.gt)
        self.mark()
        self.log("Pack-a-Punch default: %d levels, costs %s" % (self.gt["pap"]["default"]["levels"], self.gt["pap"]["default"]["cost"]))

    def pg_fill(self):
        self.pg_t.delete(*self.pg_t.get_children())
        for k, g in sorted(self.gt["pap"]["guns"].items()):
            self.pg_t.insert("", "end", iid=k, values=(self.name(k), g["levels"], ",".join(map(str, g["cost"])),
                                                       ",".join(map(str, g["dmg_pct"])), g["name"]))

    def pg_sel(self, _e=None):
        s = self.pg_t.selection()
        if s:
            g = self.gt["pap"]["guns"][s[0]]
            self.pg_gun.set("%s  {%s}" % (self.name(s[0]), s[0]))
            self.pg_v["levels"].set(str(g["levels"]))
            self.pg_v["costs"].set(",".join(map(str, g["cost"])))
            self.pg_v["dmgs"].set(",".join(map(str, g["dmg_pct"])))
            self.pg_v["name"].set(g["name"])

    def pg_set(self):
        v = self.pg_gun.get()
        k = v.rsplit("{", 1)[-1].rstrip("}").strip() if "{" in v else v.strip()
        if k not in self.cat:
            messagebox.showwarning("Weapon Tool", "Pick a gun from the list.")
            return
        self.gt["pap"]["guns"][k] = {"levels": int(num(self.pg_v["levels"].get(), 3)),
                                     "cost": [int(num(x)) for x in self.pg_v["costs"].get().split(",") if x.strip()],
                                     "dmg_pct": [int(num(x)) for x in self.pg_v["dmgs"].get().split(",") if x.strip()],
                                     "name": self.pg_v["name"].get().strip()}
        self.gt = G.normalize(self.gt)
        self.mark()
        self.pg_fill()

    def pg_del(self):
        s = self.pg_t.selection()
        if s:
            self.gt["pap"]["guns"].pop(s[0], None)
            self.mark()
            self.pg_fill()

    # ---------------------------------------------------------------- RARITY
    def build_rarity(self, body):
        lf = ttk.LabelFrame(body, text="Tiers (BO6 / BO7 style). Cost = salvage at the Armory (the Economy Maker sets how salvage drops)")
        lf.pack(fill="x", pady=4)
        self.rt_v = []
        hdr = ttk.Frame(lf)
        hdr.pack(fill="x", padx=6)
        for txt, w in (("Tier", 6), ("Name", 16), ("Colour", 10), ("Extra damage %", 14), ("Salvage", 10), ("Rare salvage", 12)):
            ttk.Label(hdr, text=txt, width=w).pack(side="left")
        for i, t in enumerate(self.gt["rarity"]["tiers"]):
            r = ttk.Frame(lf)
            r.pack(fill="x", padx=6, pady=1)
            ttk.Label(r, text=str(i), width=6).pack(side="left")
            vs = {k: tk.StringVar(value=str(t[k])) for k in ("name", "color", "dmg_pct", "salvage", "rare")}
            for k, w in (("name", 16), ("color", 10), ("dmg_pct", 14), ("salvage", 10), ("rare", 12)):
                ttk.Entry(r, textvariable=vs[k], width=w - 2).pack(side="left", padx=(0, 12))
            tk.Label(r, text="  ", bg=t["color"], width=3).pack(side="left")
            self.rt_v.append(vs)
        ttk.Button(lf, text="Apply tiers", command=self.rt_apply).pack(anchor="w", padx=6, pady=4)
        lf2 = ttk.LabelFrame(body, text="Mystery Box rarity odds per 1000 spins (Common, Uncommon, Rare, Epic, Legendary); wall guns are Common")
        lf2.pack(fill="x", pady=4)
        r = ttk.Frame(lf2)
        r.pack(fill="x", padx=6, pady=4)
        self.ro_map = tk.StringVar(value=MAP_CHOICES[0])
        cb = ttk.Combobox(r, textvariable=self.ro_map, values=MAP_CHOICES, state="readonly", width=40)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.ro_show())
        self.ro_v = [tk.StringVar() for _ in range(5)]
        for v in self.ro_v:
            ttk.Entry(r, textvariable=v, width=6).pack(side="left", padx=3)
        ttk.Button(r, text="Set", command=self.ro_set).pack(side="left", padx=4)
        ttk.Button(r, text="Clear (no rarity roll)", command=self.ro_clear).pack(side="left")
        self.ro_l = ttk.Label(lf2, text="", style="Dim.TLabel")
        self.ro_l.pack(anchor="w", padx=6)
        lf3 = ttk.LabelFrame(body, text="Per gun: highest tier the Armory may raise it to")
        lf3.pack(fill="both", expand=True, pady=4)
        f, self.rg_t = make_tree(lf3, ("Gun", "Max tier"), (300, 80), height=5)
        f.pack(fill="both", expand=True, padx=4, pady=4)
        fr = ttk.Frame(lf3)
        fr.pack(fill="x", padx=4, pady=4)
        self.rg_gun = tk.StringVar()
        names = sorted(("%s  {%s}" % (g["name"], gid) for gid, g in self.cat.items() if g["kind"] == "ours"), key=str.lower)
        ttk.Combobox(fr, textvariable=self.rg_gun, values=names, width=32).pack(side="left")
        self.rg_max = tk.StringVar(value="4")
        ttk.Combobox(fr, textvariable=self.rg_max, values=("0", "1", "2", "3", "4"), state="readonly", width=3).pack(side="left", padx=4)
        ttk.Button(fr, text="Set", command=self.rg_set).pack(side="left")
        ttk.Button(fr, text="Remove", command=self.rg_del).pack(side="left", padx=4)
        ttk.Label(body, text="BO7: tiers are BO7's own rarity (item_weapon get / set, proven by the bot brain); 'extra damage %' is "
                             "dealt on top. No proven call changes the mag size.", style="Dim.TLabel").pack(anchor="w")
        self.ro_show()
        self.rg_fill()

    def rt_apply(self):
        for i, vs in enumerate(self.rt_v):
            self.gt["rarity"]["tiers"][i].update({k: (v.get() if k in ("name", "color") else int(num(v.get()))) for k, v in vs.items()})
        self.gt = G.normalize(self.gt)
        self.mark()
        self.log("rarity tiers set")

    def ro_show(self):
        mid = map_from_choice(self.ro_map.get())
        odds = self.gt["rarity"]["box_odds"].get(mid)
        for i, v in enumerate(self.ro_v):
            v.set(str(odds[i]) if odds else "")
        self.ro_l.configure(text=("sum %d (must be 1000)" % sum(odds)) if odds else "no rarity roll on this map (box guns keep BO7's own rarity)")

    def ro_set(self):
        mid = map_from_choice(self.ro_map.get())
        self.gt["rarity"]["box_odds"][mid] = [int(num(v.get())) for v in self.ro_v]
        self.mark()
        self.ro_show()

    def ro_clear(self):
        self.gt["rarity"]["box_odds"].pop(map_from_choice(self.ro_map.get()), None)
        self.mark()
        self.ro_show()

    def rg_fill(self):
        self.rg_t.delete(*self.rg_t.get_children())
        for k, g in sorted(self.gt["rarity"]["guns"].items()):
            self.rg_t.insert("", "end", iid=k, values=(self.name(k), g["max_tier"]))

    def rg_set(self):
        v = self.rg_gun.get()
        k = v.rsplit("{", 1)[-1].rstrip("}").strip() if "{" in v else v.strip()
        if k in self.cat:
            self.gt["rarity"]["guns"][k] = {"max_tier": int(self.rg_max.get())}
            self.mark()
            self.rg_fill()

    def rg_del(self):
        s = self.rg_t.selection()
        if s:
            self.gt["rarity"]["guns"].pop(s[0], None)
            self.mark()
            self.rg_fill()

    # ---------------------------------------------------------------- ARMORY
    def build_armory(self, body):
        ttk.Label(body, text="Armory: hold the gun, press [Use] = one rarity tier up for that tier's salvage (Rarity tab). "
                             "Armor wall (owner 11-17: on every map): [Use] = armor + plates for points.", style="Dim.TLabel").pack(anchor="w")
        self.arm_spots = SpotList(body, "Armory spots", [("max_tier", "Max tier", "choice:1,2,3,4", 4), ("glow", "Glow", "glow", "yellow")],
                                  lambda m: self.gt["armory"].get(m, []), self._set_sec("armory"), self.mark, cat=self.cat)
        self.arm_spots.pack(fill="both", expand=True, pady=4)
        self.aw_spots = SpotList(body, "Armor wall buys", [("price", "Price", "int", 2500), ("plates", "Plates", "choice:1,2,3", 3),
                                                            ("glow", "Glow", "glow", "green")],
                                 lambda m: self.gt["armor_wall"].get(m, []), self._set_sec("armor_wall"), self.mark, cat=self.cat)
        self.aw_spots.pack(fill="both", expand=True, pady=4)
