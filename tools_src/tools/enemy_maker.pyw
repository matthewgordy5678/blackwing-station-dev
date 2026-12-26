"""Blackwing Enemy Maker - make and edit our zombie types, special enemies, round plans and special rounds for BO7
(Kronos) without commands or code. Double-click (or: pyw -3.12 enemy_maker.pyw). main pc helper ENEMY MAKER, 11-29.

What it edits: data\\enemies\\enemies.json (the source of truth). Every enemy is a BO7 AI type (BO7's own AI and
body: Kronos loads no new models) with OUR name, health formula, speed mix by round, damage, ability, spawn rules,
points / drop and a glow FX.
Put it in the game (tools\\enemy_build.py): generates mods\\blackwing_menu\\scripts\\zm_blackwing_enemies.gsc into a stage
folder, runs every check (data, builtin audit, acts gscc -g bo7_19, gscd 0 GetZero), copies only when all pass, after
a backup to <backups>\\<MMDD_HHMM>_enemymaker\\.
Test in BO7: the switch file kronos\\blackwing_enemies\\settings.json turns the enemies ON for the next match (the GSC
is OFF without it). It never starts or touches the game. Tkinter only (Python standard library).
Target BO3 (12-01, top bar): Put it in the game makes a Black Ops III pack instead: tools\\enemy_bo3_export.py ->
D:\\zm_bo7_staging\\bo3_export\\enemies\\ (T7 GSC in the owner's BO3 style, zone lines, README). BO7 unchanged.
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
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import enemy_build as B  # noqa: E402
import bo3_ebm_common as K3  # noqa: E402  (Target: BO3)
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)

APP = "Blackwing Enemy Maker"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"


def py_cmd():
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[:-len("pythonw.exe")] + "python.exe"
    return [exe]


def as_int(s, d=0):
    try:
        return int(round(float(str(s).strip().replace("%", ""))))
    except (TypeError, ValueError):
        return d


# ===================================================================================================== picker
class AssetPicker(tk.Toplevel):
    """search box + list over asset_index (kind ai / body / fx); calls on_pick(name)"""

    def __init__(self, app, kind, title, on_pick, start=""):
        super().__init__(app.root)
        self.title(title)
        self.configure(bg=BG)
        self.geometry("760x520")
        self.kind, self.on_pick = kind, on_pick
        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=8)
        ttk.Label(top, text="Search:").pack(side="left")
        self.q = tk.StringVar(value=start)
        e = ttk.Entry(top, textvariable=self.q)
        e.pack(side="left", fill="x", expand=True, padx=6)
        e.focus_set()
        ttk.Label(self, text="Green = already used by our working files or a known zombie type. BO7 assets only.",
                  style="Dim.TLabel").pack(fill="x", padx=8)
        f = ttk.Frame(self)
        f.pack(fill="both", expand=True, padx=8, pady=6)
        self.tv = ttk.Treeview(f, columns=("label",), show="tree headings")
        self.tv.heading("#0", text="Name")
        self.tv.heading("label", text="About")
        self.tv.column("#0", width=430)
        self.tv.column("label", width=280)
        sb = ttk.Scrollbar(f, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.tag_configure("ok", foreground=GOOD)
        self.tv.bind("<Double-1>", lambda _e: self.pick())
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text="Use this one", style="Accent.TButton", command=self.pick).pack(side="right")
        ttk.Button(bar, text="None (empty)", command=lambda: self.pick(empty=True)).pack(side="right", padx=6)
        self.count = ttk.Label(bar, text="", style="Dim.TLabel")
        self.count.pack(side="left")
        self.q.trace_add("write", lambda *a: self.fill())
        self.fill()

    def fill(self):
        self.tv.delete(*self.tv.get_children())
        rows = B.search_assets(self.kind, self.q.get())
        for n, l, pr in rows:
            self.tv.insert("", "end", iid=n, text=n, values=(l or "",), tags=("ok",) if pr else ())
        self.count.configure(text="%d shown" % len(rows))

    def pick(self, empty=False):
        if empty:
            self.on_pick("")
            self.destroy()
            return
        sel = self.tv.selection()
        if sel:
            self.on_pick(sel[0])
            self.destroy()


# ===================================================================================================== app
WEAR = ["By itself (tries both ways)", "Over the zombie (keeps its hits)", "Instead of the zombie body"]


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1360x880")
        root.configure(bg=BG)
        self.style()
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self.cur = None       # selected enemy dict
        self.cur_sr = None    # selected special round dict
        self.loading = False
        self.file_sha = B.sha(B.DATA_JSON) if os.path.isfile(B.DATA_JSON) else None      # did another window save meanwhile?
        try:
            self.data = B.load()
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, "Could not read %s:\n%s\n\nStarting with an empty list." % (B.DATA_JSON, e))
            self.data = {"version": 1, "settings": {"zombie_cap": 56, "special_gap_s": 8, "allow_body_swap": 0},
                         "enemies": [], "round_plan": [], "special_rounds": []}
        self.build_ui()
        self.refresh_list()
        self.refresh_plan()
        self.refresh_sr()
        self.refresh_test()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self.pump)

    # ------------------------------------------------------------------ look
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
        s.map("Accent.TButton", background=[("active", "#0891b2")])
        s.configure("New.TButton", background="#15803d", font=("Segoe UI", 13, "bold"), padding=(16, 8))
        s.map("New.TButton", background=[("active", "#16a34a")])
        s.configure("Red.TButton", background="#991b1b")
        s.map("Red.TButton", background=[("active", "#b91c1c")])
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        s.configure("TCheckbutton", background=BG, foreground=FG)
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

    def text(self, parent, h=10):
        t = tk.Text(parent, height=h, bg=PANEL, fg=FG, insertbackground=FG, relief="flat", wrap="word", font=("Consolas", 10))
        return t

    # ------------------------------------------------------------------ layout
    def build_ui(self):
        r = self.root
        bar = ttk.Frame(r)
        bar.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Button(bar, text="+  NEW ENEMY", style="New.TButton", command=self.new_enemy, width=18).pack(side="left")
        ttk.Button(bar, text="Duplicate", command=self.duplicate).pack(side="left", padx=(10, 0))
        ttk.Button(bar, text="Delete", style="Red.TButton", command=self.delete).pack(side="left", padx=(6, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="1. Check", command=self.check).pack(side="left")
        self.write_b = ttk.Button(bar, text="2. Put it in the game", style="Accent.TButton", command=self.write_mod)
        self.write_b.pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Save data only", command=self.save_data).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Undo last write", command=self.undo_write).pack(side="left", padx=(6, 0))
        # 12-01 Target: BO7 (as always) / BO3 = Put it in the game makes the BO3 pack in staging (tools\enemy_bo3_export.py)
        self.target = K3.target_combo(bar, tool="enemy_maker", only=("bo7", "bo3", "waw", "bo1"))
        self.status = ttk.Label(r, text="", style="Dim.TLabel")
        self.status.pack(fill="x", padx=12)
        # the list of errors keeps its place at the bottom: it is packed before the tabs, which take what is left
        self.log = self.text(r, 6)
        self.log.pack(side="bottom", fill="x", padx=10, pady=(0, 10))
        self.log.insert("end", "Data: %s\nGSC:  %s" % (B.DATA_JSON, B.MOD_GSC))
        self.nb = ttk.Notebook(r)
        self.nb.pack(fill="both", expand=True, padx=10, pady=8)
        self.tab_enemies()
        self.tab_plan()
        self.tab_special()
        self.tab_swz()
        self.tab_cando()
        self.tab_test()
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self.fresh_swz(), add="+")
        r.bind("<FocusIn>", lambda e: self.fresh_swz() if e.widget is r else None, add="+")

    def say(self, s, style="Dim.TLabel"):
        self.status.configure(text=s, style=style)

    def logline(self, s):
        self.log.insert("end", "\n" + s)
        self.log.see("end")

    def mark_dirty(self):
        if not self.loading:
            self.dirty = True
            self.say("changed - not saved yet (Put it in the game saves the data and builds)", "Warn.TLabel")

    # ------------------------------------------------------------------ enemies tab
    def tab_enemies(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Enemies")
        left = ttk.Frame(f, width=380)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        sr = ttk.Frame(left)
        sr.pack(fill="x")
        ttk.Label(sr, text="Search:").pack(side="left")
        self.qv = tk.StringVar()
        ttk.Entry(sr, textvariable=self.qv).pack(side="left", fill="x", expand=True, padx=4)
        self.qv.trace_add("write", lambda *a: self.refresh_list())
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True, pady=4)
        self.tree = ttk.Treeview(tf, columns=("kind", "theme"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Enemy")
        self.tree.heading("kind", text="Kind")
        self.tree.heading("theme", text="Theme")
        self.tree.column("#0", width=200)
        self.tree.column("kind", width=70)
        self.tree.column("theme", width=80)
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.tag_configure("special", foreground="#a5b4fc")
        self.tree.tag_configure("bad", foreground=BAD)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        ttk.Label(left, text="variant = round zombies become it   special = spawned by us", style="Dim.TLabel").pack(fill="x")

        # scrollable form
        wrap = ttk.Frame(f)
        wrap.pack(side="left", fill="both", expand=True, padx=(10, 0))
        cv = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        self.form = ttk.Frame(cv)
        self.form.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=self.form, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units") if self.nb.index("current") == 0 else None)
        self.v = {}
        F = self.form
        self.head = ttk.Label(F, text="Pick an enemy on the left, or press NEW ENEMY", style="Head.TLabel")
        self.head.grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))
        row = [1]

        def lab(t, c=0):
            ttk.Label(F, text=t).grid(row=row[0], column=c, sticky="e", padx=(0, 6), pady=3)

        def ent(key, c=1, w=26, span=1):
            v = tk.StringVar()
            self.v[key] = v
            e = ttk.Entry(F, textvariable=v, width=w)
            e.grid(row=row[0], column=c, columnspan=span, sticky="w", pady=3)
            v.trace_add("write", lambda *a, k=key: self.field_changed(k))
            return e

        def combo(key, values, c=1, w=24, ro=True):
            v = tk.StringVar()
            self.v[key] = v
            cb = ttk.Combobox(F, textvariable=v, values=values, width=w, state="readonly" if ro else "normal")
            cb.grid(row=row[0], column=c, sticky="w", pady=3)
            v.trace_add("write", lambda *a, k=key: self.field_changed(k))
            return cb

        lab("Id (no spaces)")
        ent("id")
        lab("Name in game", 2)
        ent("name", 3, 30)
        row[0] += 1
        lab("Kind")
        combo("kind", B.KINDS)
        self.kind_help = ttk.Label(F, text="", style="Dim.TLabel")
        self.kind_help.grid(row=row[0], column=2, columnspan=4, sticky="w")
        row[0] += 1
        lab("BO7 subclass")
        self.sub_cb = combo("subclass", B.subclasses(), ro=False)
        lab("Theme", 2)
        combo("theme", B.THEMES, 3)
        row[0] += 1
        lab("BO7 AI type")
        ent("aitype", 1, 44, 2)
        ttk.Button(F, text="Pick AI type...", command=lambda: self.pick("ai", "aitype")).grid(row=row[0], column=3, sticky="w")
        row[0] += 1
        lab("Fallback enemy")
        self.fb_cb = combo("fallback", [""])
        ttk.Label(F, text="used when this map has no such AI type", style="Dim.TLabel").grid(row=row[0], column=2, columnspan=3, sticky="w")
        row[0] += 1
        lab("Body model")
        ent("body", 1, 44, 2)
        ttk.Button(F, text="Pick BO7 body...", command=lambda: self.pick("body", "body")).grid(row=row[0], column=3, sticky="w")
        row[0] += 1
        ttk.Label(F, text="empty = the AI type's own BO7 body (safest). A body swap only runs with Allow body swap on (Round plan tab).",
                  style="Dim.TLabel").grid(row=row[0], column=1, columnspan=5, sticky="w")
        row[0] += 1

        ttk.Label(F, text="Health", style="Big.TLabel").grid(row=row[0], column=0, sticky="w", pady=(10, 2))
        row[0] += 1
        lab("Formula")
        combo("h_mode", B.HEALTH_MODES)
        self.h_help = ttk.Label(F, text="", style="Dim.TLabel")
        self.h_help.grid(row=row[0], column=2, columnspan=4, sticky="w")
        row[0] += 1
        lab("x percent")
        ent("h_pct", 1, 8)
        lab("Base (linear)", 2)
        ent("h_base", 3, 8)
        row[0] += 1
        lab("Per round (linear)")
        ent("h_per", 1, 8)
        lab("+% per extra player", 2)
        ent("h_ppl", 3, 8)
        row[0] += 1
        lab("Most health (0 = no cap)")
        ent("h_max", 1, 8)
        row[0] += 1
        self.h_prev = ttk.Label(F, text="", style="Good.TLabel")
        self.h_prev.grid(row=row[0], column=1, columnspan=5, sticky="w")
        row[0] += 1

        ttk.Label(F, text="Speed by round (weights: walk / run / sprint / super sprint)", style="Big.TLabel").grid(
            row=row[0], column=0, columnspan=4, sticky="w", pady=(10, 2))
        row[0] += 1
        sp = ttk.Frame(F)
        sp.grid(row=row[0], column=0, columnspan=6, sticky="w")
        self.sp_tv = ttk.Treeview(sp, columns=("from", "walk", "run", "sprint", "super", "mix"), show="headings", height=5)
        for c, w in (("from", 70), ("walk", 60), ("run", 60), ("sprint", 60), ("super", 60), ("mix", 300)):
            self.sp_tv.heading(c, text="from round" if c == "from" else c)
            self.sp_tv.column(c, width=w)
        self.sp_tv.pack(side="left")
        self.sp_tv.bind("<<TreeviewSelect>>", self.on_sp_select)
        spf = ttk.Frame(sp)
        spf.pack(side="left", padx=8)
        self.sp_v = {}
        for i, c in enumerate(("from", "walk", "run", "sprint", "super")):
            ttk.Label(spf, text=c).grid(row=i, column=0, sticky="e")
            self.sp_v[c] = tk.StringVar()
            ttk.Entry(spf, textvariable=self.sp_v[c], width=6).grid(row=i, column=1, pady=1)
        bb = ttk.Frame(spf)
        bb.grid(row=5, column=0, columnspan=2, pady=4)
        ttk.Button(bb, text="Add / update row", command=self.sp_set).pack(side="left")
        ttk.Button(bb, text="Remove", command=self.sp_del).pack(side="left", padx=4)
        row[0] += 1

        ttk.Label(F, text="Fight", style="Big.TLabel").grid(row=row[0], column=0, sticky="w", pady=(10, 2))
        row[0] += 1
        lab("Damage to players %")
        ent("damage_pct", 1, 8)
        lab("Weak to (stored only)", 2)
        combo("weak_to", ["", "frost", "fire", "electric", "explosive"], 3, 12)
        row[0] += 1
        lab("Special ability")
        combo("ability", B.ABILITY_NAMES)
        row[0] += 1
        self.ab_lab = []
        self.ab_ent = []
        abf = ttk.Frame(F)
        abf.grid(row=row[0], column=1, columnspan=5, sticky="w")
        for i in range(4):
            l = ttk.Label(abf, text="", style="Dim.TLabel")
            l.grid(row=i // 2, column=(i % 2) * 2, sticky="e", padx=(8, 4))
            v = tk.StringVar()
            self.v["a%d" % i] = v
            e = ttk.Entry(abf, textvariable=v, width=8)
            e.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w", pady=2)
            v.trace_add("write", lambda *a, k="a%d" % i: self.field_changed(k))
            self.ab_lab.append(l)
            self.ab_ent.append(e)
        row[0] += 1
        self.ab_verdict = ttk.Label(F, text="", style="Warn.TLabel", wraplength=780, justify="left")
        self.ab_verdict.grid(row=row[0], column=1, columnspan=5, sticky="w")
        row[0] += 1

        ttk.Label(F, text="Spawning", style="Big.TLabel").grid(row=row[0], column=0, sticky="w", pady=(10, 2))
        row[0] += 1
        lab("First round")
        ent("first_round", 1, 8)
        lab("Last round (0 = never stops)", 2)
        ent("last_round", 3, 8)
        row[0] += 1
        lab("Spawn weight")
        ent("weight", 1, 8)
        lab("Most alive at once (0 = any)", 2)
        ent("max_alive", 3, 8)
        row[0] += 1
        ttk.Label(F, text="weight: how often it is picked against the others of the same subclass (variants) or the other specials. "
                         "99 as first round = only in special rounds / plan rows that name it.",
                  style="Dim.TLabel", wraplength=780).grid(row=row[0], column=1, columnspan=5, sticky="w")
        row[0] += 1

        ttk.Label(F, text="Reward + look", style="Big.TLabel").grid(row=row[0], column=0, sticky="w", pady=(10, 2))
        row[0] += 1
        lab("Bonus points on kill")
        ent("points", 1, 8)
        lab("Drop", 2)
        combo("drop", B.DROPS, 3, 18)
        row[0] += 1
        lab("Drop chance %")
        ent("drop_pct", 1, 8)
        row[0] += 1
        lab("Glow FX")
        ent("fx", 1, 44, 2)
        ttk.Button(F, text="Pick BO7 FX...", command=lambda: self.pick("fx", "fx")).grid(row=row[0], column=3, sticky="w")
        row[0] += 1
        lab("FX tag")
        combo("fx_tag", ["", "j_spine4", "j_head", "tag_origin"], 1, 12, ro=False)
        lab("Repeat FX every (s, 0 = once)", 2)
        ent("fx_every", 3, 8)
        row[0] += 1
        ttk.Label(F, text="A real colour tint is not possible in Kronos (no new materials): the glow is an FX on the body.",
                  style="Dim.TLabel").grid(row=row[0], column=1, columnspan=5, sticky="w")
        row[0] += 1
        lab("Notes")
        ent("notes", 1, 90, 5)
        row[0] += 1
        self.problems = ttk.Label(F, text="", style="Bad.TLabel", wraplength=900, justify="left")
        self.problems.grid(row=row[0], column=0, columnspan=6, sticky="w", pady=8)

    def refresh_list(self, keep=None):
        q = self.qv.get().lower().strip()
        probs = B.validate(self.data)
        bad = {w.split(" ", 1)[1] for lv, w, _m in probs if lv == "error" and w.startswith("enemy ")}
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.data.get("enemies", [])):
            if q and q not in (e.get("name", "") + " " + e.get("id", "") + " " + e.get("subclass", "")).lower():
                continue
            tags = ["special"] if e.get("kind") == "special" else []
            if e.get("id") in bad:
                tags.append("bad")
            self.tree.insert("", "end", iid=str(i), text=e.get("name", "?"), values=(e.get("kind", ""), e.get("theme", "")), tags=tags)
        ids = [""] + [e.get("id", "") for e in self.data.get("enemies", [])]
        self.fb_cb.configure(values=ids)
        if hasattr(self, "sr_boss_cb"):
            self.sr_boss_cb.configure(values=ids)
        if keep is not None and self.tree.exists(str(keep)):
            self.tree.selection_set(str(keep))

    def on_select(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.cur = self.data["enemies"][int(sel[0])]
        self.load_form()

    def load_form(self):
        e = self.cur
        if e is None:
            return
        self.loading = True
        h = e.get("health") or {}
        vals = {"id": e.get("id", ""), "name": e.get("name", ""), "kind": e.get("kind", "variant"), "subclass": e.get("subclass", ""),
                "theme": e.get("theme", "any"), "aitype": e.get("aitype", ""), "fallback": e.get("fallback", ""), "body": e.get("body", ""),
                "h_mode": h.get("mode", "stock"), "h_pct": h.get("pct", 100), "h_base": h.get("base", 150), "h_per": h.get("per_round", 0),
                "h_ppl": h.get("per_player_pct", 0), "h_max": h.get("max", 0), "damage_pct": e.get("damage_pct", 100),
                "weak_to": e.get("weak_to", ""), "ability": e.get("ability", "none"), "first_round": e.get("first_round", 1),
                "last_round": e.get("last_round", 0), "weight": e.get("weight", 0), "max_alive": e.get("max_alive", 0),
                "points": e.get("points", 0), "drop": e.get("drop", ""), "drop_pct": e.get("drop_pct", 0), "fx": e.get("fx", ""),
                "fx_tag": e.get("fx_tag", ""), "fx_every": e.get("fx_every", 0), "notes": e.get("notes", "")}
        args = list(e.get("ability_args") or []) + ["", "", "", ""]
        for i in range(4):
            vals["a%d" % i] = args[i]
        for k, v in vals.items():
            self.v[k].set(str(v))
        self.sp_tv.delete(*self.sp_tv.get_children())
        for i, r in enumerate(sorted(e.get("speed") or [], key=lambda r: as_int(r.get("from"), 1))):
            self.sp_tv.insert("", "end", iid=str(i), values=(r.get("from"), r.get("walk", 0), r.get("run", 0), r.get("sprint", 0),
                                                              r.get("super", 0), B.speed_at({"speed": [r]}, 999)))
        self.loading = False
        self.update_helpers()

    def field_changed(self, key):
        if self.loading or self.cur is None:
            return
        e = self.cur
        v = self.v[key].get()
        h = e.setdefault("health", {})
        nums = {"damage_pct", "first_round", "last_round", "weight", "max_alive", "points", "drop_pct", "fx_every"}
        hmap = {"h_mode": "mode", "h_pct": "pct", "h_base": "base", "h_per": "per_round", "h_ppl": "per_player_pct", "h_max": "max"}
        if key in hmap:
            h[hmap[key]] = v if key == "h_mode" else as_int(v)
        elif key in nums:
            e[key] = as_int(v)
        elif key.startswith("a") and len(key) == 2 and key[1].isdigit():
            args = list(e.get("ability_args") or [])
            need = len(B.ABILITIES.get(e.get("ability"), (0, []))[1])
            while len(args) < 4:
                args.append(0)
            args[int(key[1])] = as_int(v)
            e["ability_args"] = args[:max(need, 0)]
        elif key == "ability":
            e["ability"] = v
            need = len(B.ABILITIES.get(v, (0, []))[1])
            args = list(e.get("ability_args") or []) + [0, 0, 0, 0]
            e["ability_args"] = [as_int(a) for a in args[:need]]
        else:
            e[key] = v.strip() if key not in ("name", "notes") else v
        self.mark_dirty()
        self.update_helpers()
        if key in ("name", "kind", "theme", "id"):
            sel = self.tree.selection()
            self.refresh_list(keep=sel[0] if sel else None)

    def update_helpers(self):
        e = self.cur
        if e is None:
            return
        self.head.configure(text=e.get("name") or "(no name)")
        self.kind_help.configure(text=B.KIND_HELP.get(e.get("kind"), ""))
        h = e.get("health") or {}
        self.h_help.configure(text=B.HEALTH_HELP.get(h.get("mode"), ""))
        if h.get("mode") == "stock":
            self.h_prev.configure(text="stock BO7 health x %d%% (BO7 sets the zombie's own health per round)" % as_int(h.get("pct"), 100))
        else:
            self.h_prev.configure(text="  ".join("R%d: %s" % (r, "{:,}".format(B.health_at(e, r))) for r in (1, 5, 10, 20, 30, 50))
                                  + "   (4 players R20: {:,})".format(B.health_at(e, 20, 4)))
        ab = B.ABILITIES.get(e.get("ability"), B.ABILITIES["none"])
        for i in range(4):
            if i < len(ab[1]):
                self.ab_lab[i].configure(text=ab[1][i])
                self.ab_ent[i].configure(state="normal")
            else:
                self.ab_lab[i].configure(text="")
                self.ab_ent[i].configure(state="disabled")
        self.ab_verdict.configure(text=("What BO7 really does: " + ab[2]) if ab[0] else "")
        probs = [m for lv, w, m in B.validate(self.data) if w == "enemy " + str(e.get("id"))]
        self.problems.configure(text="\n".join("- " + p for p in probs))

    def on_sp_select(self, _e=None):
        sel = self.sp_tv.selection()
        if not sel:
            return
        vals = self.sp_tv.item(sel[0], "values")
        for i, c in enumerate(("from", "walk", "run", "sprint", "super")):
            self.sp_v[c].set(vals[i])

    def sp_set(self):
        if self.cur is None:
            return
        r = {c: as_int(self.sp_v[c].get()) for c in ("from", "walk", "run", "sprint", "super")}
        if r["from"] < 1:
            messagebox.showinfo(APP, "'from round' must be 1 or more.")
            return
        rows = [x for x in (self.cur.get("speed") or []) if as_int(x.get("from")) != r["from"]]
        rows.append(r)
        self.cur["speed"] = sorted(rows, key=lambda x: as_int(x.get("from"), 1))
        self.mark_dirty()
        self.load_form()

    def sp_del(self):
        sel = self.sp_tv.selection()
        if self.cur is None or not sel:
            return
        f = as_int(self.sp_tv.item(sel[0], "values")[0])
        self.cur["speed"] = [x for x in (self.cur.get("speed") or []) if as_int(x.get("from")) != f]
        self.mark_dirty()
        self.load_form()

    def pick(self, kind, key):
        if self.cur is None:
            return
        titles = {"ai": "Pick a BO7 AI type", "body": "Pick a BO7 body model", "fx": "Pick a BO7 effect"}
        start = {"ai": (self.cur.get("subclass") or "").replace("zombie_", ""), "body": "zmb", "fx": ""}[kind]
        AssetPicker(self, kind, titles[kind], lambda n: self.v[key].set(n), start)

    def new_enemy(self):
        ids = {e.get("id") for e in self.data.get("enemies", [])}
        n = 1
        while "new_enemy_%d" % n in ids:
            n += 1
        e = B.new_enemy("new_enemy_%d" % n)
        self.data.setdefault("enemies", []).append(e)
        self.mark_dirty()
        self.qv.set("")
        self.refresh_list(keep=len(self.data["enemies"]) - 1)
        self.nb.select(0)

    def duplicate(self):
        if self.cur is None:
            return
        e = copy.deepcopy(self.cur)
        ids = {x.get("id") for x in self.data["enemies"]}
        base = e["id"][:24]
        n = 2
        while "%s_%d" % (base, n) in ids:
            n += 1
        e["id"] = "%s_%d" % (base, n)
        e["name"] = e.get("name", "") + " (copy)"
        self.data["enemies"].append(e)
        self.mark_dirty()
        self.refresh_list(keep=len(self.data["enemies"]) - 1)

    def delete(self):
        if self.cur is None:
            return
        used = [r.get("id") for r in self.data.get("special_rounds", []) if self.cur["id"] in (r.get("mix") or {}) or r.get("boss") == self.cur["id"]]
        msg = "Delete %s?" % self.cur.get("name")
        if used:
            msg += "\n\nSpecial rounds that use it: %s (you will have to fix them)." % ", ".join(used)
        if not messagebox.askyesno(APP, msg):
            return
        self.data["enemies"].remove(self.cur)
        self.cur = None
        self.mark_dirty()
        self.refresh_list()

    # ------------------------------------------------------------------ round plan tab
    def tab_plan(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Round plan")
        top = ttk.Frame(f)
        top.pack(fill="x", pady=6)
        st = self.data.setdefault("settings", {})
        self.set_v = {"zombie_cap": tk.StringVar(value=str(st.get("zombie_cap", 56))),
                      "special_gap_s": tk.StringVar(value=str(st.get("special_gap_s", 8)))}
        self.body_v = tk.IntVar(value=1 if st.get("allow_body_swap") else 0)
        ttk.Label(top, text="Zombie cap (alive at once):").pack(side="left")
        ttk.Entry(top, textvariable=self.set_v["zombie_cap"], width=5).pack(side="left", padx=4)
        ttk.Label(top, text="Seconds between special spawns:").pack(side="left", padx=(12, 0))
        ttk.Entry(top, textvariable=self.set_v["special_gap_s"], width=5).pack(side="left", padx=4)
        ttk.Checkbutton(top, text="Allow body swap (setmodel - unproven on live zombies)", variable=self.body_v,
                        command=self.settings_changed).pack(side="left", padx=12)
        for v in self.set_v.values():
            v.trace_add("write", lambda *a: self.settings_changed())
        ttk.Label(f, text="Plan rows change the enemy defaults for a range of rounds: 'specials' = how many special enemies we spawn "
                          "each round, 'mix' = weights that replace an enemy's own weight (id:weight, comma separated; 0 = not in "
                          "those rounds). Enemies not named keep their own first round + weight.", style="Dim.TLabel",
                  wraplength=1250, justify="left").pack(fill="x")
        mid = ttk.Frame(f)
        mid.pack(fill="x", pady=6)
        self.pl_tv = ttk.Treeview(mid, columns=("from", "to", "specials", "mix", "note"), show="headings", height=6)
        for c, w in (("from", 60), ("to", 60), ("specials", 70), ("mix", 420), ("note", 420)):
            self.pl_tv.heading(c, text=c)
            self.pl_tv.column(c, width=w)
        self.pl_tv.pack(side="left")
        self.pl_tv.bind("<<TreeviewSelect>>", self.on_pl_select)
        ef = ttk.Frame(mid)
        ef.pack(side="left", padx=8, fill="y")
        self.pl_v = {}
        for i, c in enumerate(("from", "to", "specials", "mix", "note")):
            ttk.Label(ef, text=c).grid(row=i, column=0, sticky="e")
            self.pl_v[c] = tk.StringVar()
            ttk.Entry(ef, textvariable=self.pl_v[c], width=8 if i < 3 else 40).grid(row=i, column=1, sticky="w", pady=1)
        bb = ttk.Frame(ef)
        bb.grid(row=6, column=0, columnspan=2, pady=4)
        ttk.Button(bb, text="Add / update (by 'from')", command=self.pl_set).pack(side="left")
        ttk.Button(bb, text="Remove", command=self.pl_del).pack(side="left", padx=4)
        pv = ttk.Frame(f)
        pv.pack(fill="x")
        ttk.Label(pv, text="Preview rounds 1 to").pack(side="left")
        self.pv_n = tk.StringVar(value="30")
        ttk.Entry(pv, textvariable=self.pv_n, width=5).pack(side="left", padx=4)
        self.pv_h = tk.IntVar(value=0)
        ttk.Checkbutton(pv, text="as on the Harvest Feast map (no Star Wars)", variable=self.pv_h, command=self.refresh_plan).pack(side="left", padx=8)
        ttk.Button(pv, text="Refresh preview", command=self.refresh_plan).pack(side="left")
        self.pv_t = self.text(f, 20)
        self.pv_t.pack(fill="both", expand=True, pady=6)

    def settings_changed(self):
        st = self.data.setdefault("settings", {})
        st["zombie_cap"] = as_int(self.set_v["zombie_cap"].get(), 56)
        st["special_gap_s"] = as_int(self.set_v["special_gap_s"].get(), 8)
        st["allow_body_swap"] = int(self.body_v.get())
        self.mark_dirty()

    @staticmethod
    def parse_mix(s):
        m = {}
        for part in (s or "").replace(";", ",").split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                if k.strip():
                    m[k.strip()] = as_int(v)
        return m

    def refresh_plan(self):
        self.pl_tv.delete(*self.pl_tv.get_children())
        for i, r in enumerate(sorted(self.data.get("round_plan", []), key=lambda r: as_int(r.get("from"), 1))):
            self.pl_tv.insert("", "end", iid=str(i), values=(r.get("from"), r.get("to") or "end", r.get("specials", 0),
                                                              B.mix_text(r.get("mix")), r.get("note", "")))
        self.pv_t.delete("1.0", "end")
        try:
            self.pv_t.insert("end", B.preview_text(self.data, max(1, min(100, as_int(self.pv_n.get(), 30))), bool(self.pv_h.get())))
        except Exception as e:  # noqa: BLE001
            self.pv_t.insert("end", "preview failed: %s" % e)

    def on_pl_select(self, _e=None):
        sel = self.pl_tv.selection()
        if not sel:
            return
        vals = self.pl_tv.item(sel[0], "values")
        for i, c in enumerate(("from", "to", "specials", "mix", "note")):
            self.pl_v[c].set("0" if (c == "to" and vals[i] == "end") else ("" if (c == "mix" and vals[i] == "-") else vals[i]))

    def pl_set(self):
        r = {"from": as_int(self.pl_v["from"].get(), 1), "to": as_int(self.pl_v["to"].get(), 0),
             "specials": as_int(self.pl_v["specials"].get(), 0), "mix": self.parse_mix(self.pl_v["mix"].get()),
             "note": self.pl_v["note"].get()}
        rows = [x for x in self.data.get("round_plan", []) if as_int(x.get("from")) != r["from"]]
        rows.append(r)
        self.data["round_plan"] = sorted(rows, key=lambda x: as_int(x.get("from"), 1))
        self.mark_dirty()
        self.refresh_plan()

    def pl_del(self):
        sel = self.pl_tv.selection()
        if not sel:
            return
        f = as_int(self.pl_tv.item(sel[0], "values")[0])
        self.data["round_plan"] = [x for x in self.data.get("round_plan", []) if as_int(x.get("from")) != f]
        self.mark_dirty()
        self.refresh_plan()

    # ------------------------------------------------------------------ special rounds tab
    def tab_special(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Special rounds")
        left = ttk.Frame(f, width=300)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.sr_tv = ttk.Treeview(left, columns=("when",), show="tree headings", selectmode="browse")
        self.sr_tv.heading("#0", text="Special round")
        self.sr_tv.heading("when", text="When")
        self.sr_tv.column("#0", width=170)
        self.sr_tv.column("when", width=110)
        self.sr_tv.pack(fill="both", expand=True)
        self.sr_tv.bind("<<TreeviewSelect>>", self.on_sr_select)
        bb = ttk.Frame(left)
        bb.pack(fill="x", pady=4)
        ttk.Button(bb, text="+ New special round", command=self.sr_new).pack(side="left")
        ttk.Button(bb, text="Delete", style="Red.TButton", command=self.sr_del).pack(side="left", padx=4)
        F = ttk.Frame(f)
        F.pack(side="left", fill="both", expand=True, padx=12)
        self.sr_v = {}
        rows = [("id", "Id"), ("name", "Name"), ("every", "Every N rounds"), ("first", "First round"), ("last", "Last round (0 = none)"),
                ("theme", "Theme"), ("mix", "Mix (id:weight, ...)"), ("boss", "Boss enemy"), ("boss_count", "How many bosses"),
                ("specials", "Extra specials this round"), ("reinforce_s", "Reinforcement every (s) while the boss lives"),
                ("text", "Text on screen at the start"), ("note", "Note")]
        for i, (k, t) in enumerate(rows):
            ttk.Label(F, text=t).grid(row=i, column=0, sticky="e", padx=(0, 6), pady=3)
            v = tk.StringVar()
            self.sr_v[k] = v
            if k == "theme":
                w = ttk.Combobox(F, textvariable=v, values=B.THEMES, state="readonly", width=14)
            elif k == "boss":
                w = ttk.Combobox(F, textvariable=v, values=[""], state="readonly", width=28)
                self.sr_boss_cb = w
            else:
                w = ttk.Entry(F, textvariable=v, width=70 if k in ("mix", "text", "note", "name") else 10)
            w.grid(row=i, column=1, sticky="w", pady=3)
            v.trace_add("write", lambda *a, kk=k: self.sr_changed(kk))
        n = len(rows)
        self.sr_en = tk.IntVar(value=1)
        self.sr_hold = tk.IntVar(value=0)
        ttk.Checkbutton(F, text="On", variable=self.sr_en, command=lambda: self.sr_changed("enabled")).grid(row=n, column=1, sticky="w")
        ttk.Checkbutton(F, text="HOLD THE ROUND: it cannot end while the boss lives (more waves keep coming)", variable=self.sr_hold,
                        command=lambda: self.sr_changed("hold")).grid(row=n + 1, column=1, sticky="w")
        ttk.Label(F, text="In a special round ONLY its mix is used: round zombies become the mix's variants, specials come from the "
                          "mix's specials. Hold uses the stock round-end check (level.var_83fdd8a41f82d910 in zm_round_logic): "
                          "LIKELY, needs the in-game test. Star Wars rounds never run on the Harvest Feast map.",
                  style="Dim.TLabel", wraplength=850, justify="left").grid(row=n + 2, column=0, columnspan=2, sticky="w", pady=8)
        self.sr_prob = ttk.Label(F, text="", style="Bad.TLabel", wraplength=850, justify="left")
        self.sr_prob.grid(row=n + 3, column=0, columnspan=2, sticky="w")

    def refresh_sr(self, keep=None):
        self.sr_tv.delete(*self.sr_tv.get_children())
        for i, s in enumerate(self.data.get("special_rounds", [])):
            self.sr_tv.insert("", "end", iid=str(i), text=s.get("name", "?"),
                              values=("every %s from %s" % (s.get("every"), s.get("first")) + ("" if s.get("enabled", True) else " (off)"),))
        if keep is not None and self.sr_tv.exists(str(keep)):
            self.sr_tv.selection_set(str(keep))

    def on_sr_select(self, _e=None):
        sel = self.sr_tv.selection()
        if not sel:
            return
        self.cur_sr = self.data["special_rounds"][int(sel[0])]
        s = self.cur_sr
        self.loading = True
        for k in self.sr_v:
            val = s.get(k, "")
            self.sr_v[k].set(B.mix_text(val).replace("-", "") if k == "mix" else str(val))
        self.sr_en.set(1 if s.get("enabled", True) else 0)
        self.sr_hold.set(1 if s.get("hold") else 0)
        self.loading = False
        self.sr_problems()

    def sr_changed(self, k):
        if self.loading or self.cur_sr is None:
            return
        s = self.cur_sr
        if k == "enabled":
            s["enabled"] = bool(self.sr_en.get())
        elif k == "hold":
            s["hold"] = bool(self.sr_hold.get())
        elif k == "mix":
            s["mix"] = self.parse_mix(self.sr_v[k].get())
        elif k in ("every", "first", "last", "boss_count", "specials", "reinforce_s"):
            s[k] = as_int(self.sr_v[k].get())
        else:
            s[k] = self.sr_v[k].get()
        self.mark_dirty()
        self.sr_problems()
        if k in ("name", "every", "first", "enabled"):
            sel = self.sr_tv.selection()
            self.refresh_sr(keep=sel[0] if sel else None)

    def sr_problems(self):
        if self.cur_sr is None:
            return
        probs = [m for lv, w, m in B.validate(self.data) if w == "special round " + str(self.cur_sr.get("id"))]
        self.sr_prob.configure(text="\n".join("- " + p for p in probs))

    def sr_new(self):
        ids = {s.get("id") for s in self.data.get("special_rounds", [])}
        n = 1
        while "special_%d" % n in ids:
            n += 1
        self.data.setdefault("special_rounds", []).append(
            {"id": "special_%d" % n, "name": "NEW SPECIAL ROUND", "enabled": True, "every": 6, "first": 6, "last": 0, "theme": "any",
             "mix": {}, "boss": "", "boss_count": 0, "hold": False, "reinforce_s": 0, "specials": 4, "text": "", "note": ""})
        self.mark_dirty()
        self.refresh_sr(keep=len(self.data["special_rounds"]) - 1)

    def sr_del(self):
        if self.cur_sr is None or not messagebox.askyesno(APP, "Delete %s?" % self.cur_sr.get("name")):
            return
        self.data["special_rounds"].remove(self.cur_sr)
        self.cur_sr = None
        self.mark_dirty()
        self.refresh_sr()

    # ------------------------------------------------------------------ ZOMBIE LOOKS tab (Star Wars zombies)
    def tab_swz(self):
        import sw_zombie_map as S
        self.S = S
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="ZOMBIE LOOKS")
        self.sec = B.sw_section(self.data)
        self.data["star_wars_zombies"] = self.sec
        self.look = None
        head = ttk.Frame(f)
        head.pack(fill="x", pady=(6, 2))
        ttk.Label(head, text="Zombie looks", style="Head.TLabel").pack(side="left")
        ttk.Button(head, text="Test in BO7: switch ON", style="Accent.TButton", command=lambda: self.do_swz(True)).pack(side="left", padx=(20, 0))
        ttk.Button(head, text="Switch OFF", style="Red.TButton", command=lambda: self.do_swz(False)).pack(side="left", padx=6)
        ttk.Button(head, text="Last match result", command=self.show_swz_result).pack(side="left")
        self.swz_lbl = ttk.Label(head, text="", style="Big.TLabel")
        self.swz_lbl.pack(side="left", padx=14)
        # MY CHARACTERS (12-22): the owner's own models on the zombies
        own = ttk.Frame(f)
        own.pack(fill="x", pady=(2, 2))
        v = B.sw_values()
        self.own_on = tk.IntVar(value=0 if str(v.get("own", "1")) == "0" else 1)
        ttk.Checkbutton(own, text="Zombies wear MY Star Wars characters", variable=self.own_on, command=self.own_changed).pack(side="left")
        ttk.Label(own, text="Zombies dressed % (empty = as set per look)").pack(side="left", padx=(18, 4))
        self.own_pct = tk.StringVar(value=str(v.get("pct") or ""))
        e = ttk.Entry(own, textvariable=self.own_pct, width=5)
        e.pack(side="left")
        e.bind("<Return>", lambda _e: self.own_changed())
        e.bind("<FocusOut>", lambda _e: self.own_changed())
        ttk.Label(own, text="Worn").pack(side="left", padx=(18, 4))
        self.own_wear = tk.StringVar(value={"over": WEAR[1], "replace": WEAR[2]}.get(v.get("wear"), WEAR[0]))
        cb = ttk.Combobox(own, textvariable=self.own_wear, values=WEAR, state="readonly", width=34)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda _e: self.own_changed())
        self.own_lbl = ttk.Label(f, text="", style="Good.TLabel", wraplength=1280, justify="left")
        self.own_lbl.pack(fill="x")
        ttk.Label(f, text="Each look = a share of the round zombies. Map 'own' = my characters: used on every map that has them loaded. The other maps "
                          "list BO7 bodies, used where my characters are not loaded (only bodies THAT map loads: another one crashes the game). "
                          "Never on Harvest Feast. Put it in the game (top) saves + installs.",
                  style="Dim.TLabel", wraplength=1280, justify="left").pack(fill="x")
        self.lk_prob = ttk.Label(f, text="", style="Bad.TLabel", wraplength=1280, justify="left")
        self.lk_prob.pack(side="bottom", fill="x")
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True, pady=6)
        # looks list
        left = ttk.Frame(body, width=360)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        self.lk_total = ttk.Label(left, text="", style="Dim.TLabel", wraplength=350, justify="left")
        self.lk_total.pack(side="bottom", fill="x")
        bb = ttk.Frame(left)
        bb.pack(side="bottom", fill="x", pady=4)
        ttk.Button(bb, text="+ New look", command=self.look_new).pack(side="left")
        ttk.Button(bb, text="Delete", style="Red.TButton", command=self.look_del).pack(side="left", padx=4)
        self.lk_tv = ttk.Treeview(left, columns=("pct", "from"), show="tree headings", selectmode="browse", height=6)
        self.lk_tv.heading("#0", text="Look (BO3 name)")
        self.lk_tv.heading("pct", text="% zombies")
        self.lk_tv.heading("from", text="from round")
        self.lk_tv.column("#0", width=210)
        self.lk_tv.column("pct", width=70)
        self.lk_tv.column("from", width=70)
        self.lk_tv.pack(fill="both", expand=True)
        self.lk_tv.bind("<<TreeviewSelect>>", self.on_look)
        # editor
        ed = ttk.Frame(body)
        ed.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.lk_v = {}
        rows = [("name", "Name shown (BO3 name, e.g. Zombie Stormtrooper)", 46), ("pct", "% of the round zombies", 6),
                ("first_round", "Starts at round", 6), ("subclasses", "Zombie kinds it dresses (zombie_base* = every plain zombie)", 46)]
        for i, (k, t, w) in enumerate(rows):
            ttk.Label(ed, text=t).grid(row=i, column=0, sticky="e", padx=(0, 6), pady=2)
            v = tk.StringVar()
            self.lk_v[k] = v
            ttk.Entry(ed, textvariable=v, width=w).grid(row=i, column=1, sticky="w", pady=2)
            v.trace_add("write", lambda *a, kk=k: self.look_changed(kk))
        n = len(rows)
        ttk.Label(ed, text="Helmet / head for every map (optional)").grid(row=n, column=0, sticky="e", padx=(0, 6))
        self.lk_helm = tk.StringVar()
        hf = ttk.Frame(ed)
        hf.grid(row=n, column=1, sticky="w")
        ttk.Entry(hf, textvariable=self.lk_helm, width=46, state="readonly").pack(side="left")
        ttk.Button(hf, text="Pick...", command=lambda: self.pick_helmet(None)).pack(side="left", padx=4)
        ttk.Button(hf, text="None", command=lambda: self.set_class_helmet("")).pack(side="left")
        self.lk_bo3 = ttk.Label(ed, text="", style="Dim.TLabel", wraplength=860, justify="left")
        self.lk_bo3.grid(row=n + 1, column=0, columnspan=2, sticky="w", pady=(4, 6))
        mp = ttk.Frame(ed)
        mp.grid(row=n + 2, column=0, columnspan=2, sticky="w")
        ttk.Label(mp, text="Map:").pack(side="left")
        self.lk_map = tk.StringVar(value=S.OWN)
        ttk.Combobox(mp, textvariable=self.lk_map, values=[S.OWN] + S.MAPS + ["any"], state="readonly", width=18).pack(side="left", padx=4)
        ttk.Label(mp, text="('own' = my characters, 'any' = BO7 bodies every Zombies map loads, used on a map that has none of its own)", style="Dim.TLabel").pack(side="left")
        self.lk_map.trace_add("write", lambda *a: self.refresh_look_bodies())
        lists = ttk.Frame(ed)
        lists.grid(row=n + 3, column=0, columnspan=2, sticky="nsew", pady=4)
        ed.rowconfigure(n + 3, weight=1)
        ed.columnconfigure(1, weight=1)
        # bodies this look wears on the map
        lf = ttk.Frame(lists)
        lf.pack(side="left", fill="both", expand=True)
        ttk.Label(lf, text="Bodies on this map", style="Big.TLabel").pack(anchor="w")
        b2 = ttk.Frame(lf)
        b2.pack(side="bottom", fill="x", pady=3)
        ttk.Button(b2, text="Remove", command=self.look_body_del).pack(side="left")
        ttk.Button(b2, text="Helmet for this body...", command=lambda: self.pick_helmet("body")).pack(side="left", padx=4)
        ttk.Button(b2, text="Toggle full body", command=self.look_body_fb).pack(side="left")
        self.lk_bt = ttk.Treeview(lf, columns=("helmet", "fb"), show="tree headings", height=5)
        self.lk_bt.heading("#0", text="BO7 body")
        self.lk_bt.heading("helmet", text="helmet")
        self.lk_bt.heading("fb", text="full body")
        self.lk_bt.column("#0", width=300)
        self.lk_bt.column("helmet", width=230)
        self.lk_bt.column("fb", width=60)
        self.lk_bt.pack(fill="both", expand=True)
        # picker
        rf = ttk.Frame(lists)
        rf.pack(side="left", fill="both", expand=True, padx=(10, 0))
        ttk.Label(rf, text="Add a body this map loads", style="Big.TLabel").pack(anchor="w")
        sr = ttk.Frame(rf)
        sr.pack(fill="x")
        ttk.Label(sr, text="Search:").pack(side="left")
        self.lk_q = tk.StringVar()
        ttk.Entry(sr, textvariable=self.lk_q).pack(side="left", fill="x", expand=True, padx=4)
        self.lk_q.trace_add("write", lambda *a: self.refresh_look_pick())
        self.lk_add = ttk.Button(rf, text="<  Add to this look", style="Accent.TButton", command=self.look_body_add)
        self.lk_add.pack(side="bottom", anchor="w", pady=3)
        self.lk_pk = ttk.Treeview(rf, columns=("maps",), show="tree headings", height=5)
        self.lk_pk.heading("#0", text="BO7 body")
        self.lk_pk.heading("maps", text="loaded on")
        self.lk_pk.column("#0", width=300)
        self.lk_pk.column("maps", width=170)
        self.lk_pk.pack(fill="both", expand=True)
        self.lk_pk.bind("<Double-1>", lambda _e: self.look_body_add())
        self.refresh_looks()
        self.refresh_swz()

    def refresh_looks(self, keep=None):
        self.lk_tv.delete(*self.lk_tv.get_children())
        tot = 0
        for cid, c in self.sec.get("classes", {}).items():
            self.lk_tv.insert("", "end", iid=cid, text=c.get("name", cid), values=(c.get("pct", 0), c.get("first_round", 1)))
            tot += as_int(c.get("pct"), 0)
        self.looks_sum(tot)
        if keep and self.lk_tv.exists(keep):
            self.lk_tv.selection_set(keep)
        self.look_problems()

    def looks_sum(self, tot=None):
        if tot is None:
            tot = sum(as_int(c.get("pct"), 0) for c in self.sec.get("classes", {}).values())
        s = "all looks together: %d%% of the zombies (100 at most)" % tot
        if self.own_choice()[0] != "" and tot:
            s = "%s%% of the zombies are dressed; the numbers above are each look's share of them (%d together)" % (self.own_choice()[0], tot)
        self.lk_total.configure(text=s, style="Bad.TLabel" if tot > 100 else "Dim.TLabel")

    def on_look(self, _e=None):
        sel = self.lk_tv.selection()
        if not sel:
            return
        self.look = sel[0]
        c = self.sec["classes"][self.look]
        self.loading = True
        self.lk_v["name"].set(c.get("name", ""))
        self.lk_v["pct"].set(str(c.get("pct", 0)))
        self.lk_v["first_round"].set(str(c.get("first_round", 1)))
        self.lk_v["subclasses"].set(", ".join(c.get("subclasses") or []))
        self.lk_helm.set(c.get("attach", ""))
        self.loading = False
        ts = [t["name"] for t in self.sec.get("bo3_types") or [] if t.get("class") == self.look]
        self.lk_bo3.configure(text=("BO3 zombies this look stands for (%d): " % len(ts) + ", ".join(ts)) if ts else "No BO3 types (a new look).")
        self.refresh_look_bodies()

    def look_changed(self, k):
        if self.loading or self.look is None:
            return
        c = self.sec["classes"][self.look]
        v = self.lk_v[k].get()
        if k in ("pct", "first_round"):
            c[k] = max(0 if k == "pct" else 1, min(100 if k == "pct" else 999, as_int(v, 0 if k == "pct" else 1)))
        elif k == "subclasses":
            c[k] = [x.strip() for x in v.replace(";", ",").split(",") if x.strip()]
        else:
            c[k] = v
        self.mark_dirty()
        if k in ("name", "pct", "first_round"):
            self.refresh_looks(keep=self.look)
        else:
            self.look_problems()

    def look_rows(self):
        mp = self.lk_map.get()
        return [b for b in self.sec.get("bodies") or [] if b.get("class") == self.look and b.get("map") == mp]

    def refresh_look_bodies(self):
        self.lk_bt.delete(*self.lk_bt.get_children())
        if self.look is None:
            return
        for i, b in enumerate(self.look_rows()):
            self.lk_bt.insert("", "end", iid=str(i), text=b["body"], values=(b.get("attach") or "(look helmet)" if not b.get("full_body") else "-",
                                                                            "yes" if b.get("full_body") else ""))
        self.refresh_look_pick()

    def refresh_look_pick(self):
        self.lk_pk.delete(*self.lk_pk.get_children())
        have = {b["body"] for b in self.look_rows()}
        for n, maps in self.S.candidates(self.lk_map.get(), self.lk_q.get()):
            if n not in have:
                self.lk_pk.insert("", "end", iid=n, text=n, values=(maps,))

    def look_body_add(self):
        sel = self.lk_pk.selection()
        if self.look is None or not sel:
            return
        mp = self.lk_map.get()
        pr = self.S.body_problem(sel[0], mp)
        if pr:
            messagebox.showinfo(APP, "Refused: %s\n%s" % (sel[0], pr))
            return
        self.sec.setdefault("bodies", []).append({"class": self.look, "map": mp, "body": sel[0],
                                                  "full_body": 1 if mp == self.S.OWN or re.search(r"_fb$|fullbody|_fb_", sel[0]) else 0, "attach": ""})
        self.mark_dirty()
        self.refresh_look_bodies()
        self.look_problems()

    def _sel_body(self):
        sel = self.lk_bt.selection()
        if not sel:
            return None
        rows = self.look_rows()
        i = int(sel[0])
        return rows[i] if i < len(rows) else None

    def look_body_del(self):
        b = self._sel_body()
        if b:
            self.sec["bodies"].remove(b)
            self.mark_dirty()
            self.refresh_look_bodies()
            self.look_problems()

    def look_body_fb(self):
        b = self._sel_body()
        if b:
            b["full_body"] = 0 if b.get("full_body") else 1
            self.mark_dirty()
            self.refresh_look_bodies()

    def set_class_helmet(self, name):
        if self.look is None:
            return
        self.sec["classes"][self.look]["attach"] = name
        self.lk_helm.set(name)
        self.mark_dirty()
        self.refresh_look_bodies()
        self.look_problems()

    def pick_helmet(self, which):
        if self.look is None:
            return
        mp = "any" if which is None else self.lk_map.get()
        b = self._sel_body() if which == "body" else None
        if which == "body" and b is None:
            messagebox.showinfo(APP, "Pick a body in the list first.")
            return
        top = tk.Toplevel(self.root)
        top.title("Pick a helmet / head (%s)" % ("every map" if mp == "any" else mp))
        top.configure(bg=BG)
        top.geometry("620x460")
        q = tk.StringVar()
        ttk.Entry(top, textvariable=q).pack(fill="x", padx=8, pady=8)
        tv = ttk.Treeview(top, columns=("maps",), show="tree headings")
        tv.heading("#0", text="BO7 helmet / head")
        tv.heading("maps", text="loaded on")
        tv.column("#0", width=380)
        tv.pack(fill="both", expand=True, padx=8)

        def fill(*_a):
            tv.delete(*tv.get_children())
            for n, maps in self.S.candidates(mp, q.get(), helmet=True):
                tv.insert("", "end", iid=n, text=n, values=(maps,))

        def use(empty=False):
            sel = tv.selection()
            name = "" if empty else (sel[0] if sel else None)
            if name is None:
                return
            if which == "body":
                b["attach"] = name
                self.mark_dirty()
                self.refresh_look_bodies()
                self.look_problems()
            else:
                self.set_class_helmet(name)
            top.destroy()

        q.trace_add("write", fill)
        fill()
        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text="Use", style="Accent.TButton", command=use).pack(side="right")
        ttk.Button(bar, text="None (use the look helmet)" if which == "body" else "None", command=lambda: use(True)).pack(side="right", padx=6)

    def look_new(self):
        n = 1
        while "look_%d" % n in self.sec["classes"]:
            n += 1
        cid = "look_%d" % n
        self.sec["classes"][cid] = {"name": "Zombie New Look", "pct": 0, "first_round": 1, "attach": "", "subclasses": ["zombie_base*"],
                                    "weight": 0}
        self.mark_dirty()
        self.refresh_looks(keep=cid)

    def look_del(self):
        if self.look is None or not messagebox.askyesno(APP, "Delete the look %s and its bodies?" % self.sec["classes"][self.look].get("name")):
            return
        del self.sec["classes"][self.look]
        self.sec["bodies"] = [b for b in self.sec.get("bodies") or [] if b.get("class") != self.look]
        self.look = None
        self.mark_dirty()
        self.refresh_looks()
        self.refresh_look_bodies()

    def look_problems(self):
        probs = self.S.check_section(self.sec)
        errs = [p for p in probs if p[0] == "error"]
        self.lk_prob.configure(text="\n".join("REFUSED %s: %s" % (w, m) for _l, w, m in errs[:8]) if errs else "",
                               )

    def swz_changed(self):
        self.mark_dirty()

    def do_swz(self, on):
        if on and not os.path.isfile(B.MOD_GSC):
            messagebox.showinfo(APP, "Press Put it in the game first so the game has the script.")
        self.logline(B.sw_switch(on, *self.own_choice()))
        self.refresh_swz()

    def own_choice(self):
        """(% of the zombies or "" = as set per look, my characters yes/no, how they are worn) as set in the window"""
        i = WEAR.index(self.own_wear.get()) if self.own_wear.get() in WEAR else 0
        p = self.own_pct.get().strip().rstrip("%").strip()
        p = max(0, min(100, int(p))) if p.isdigit() else ""
        return p, bool(self.own_on.get()), ("auto", "over", "replace")[i]

    def own_changed(self):
        """kept at once, ON or off; ON counts from the next match on, no extra button"""
        c = self.own_choice()
        self.own_pct.set(str(c[0]))
        v = B.sw_values()
        if (str(v.get("pct", "")), str(v.get("own", "1")), v.get("wear", "auto")) != (str(c[0]), "1" if c[1] else "0", c[2]):
            self.logline(B.sw_switch(None, *c))
        self.refresh_swz()

    def fresh_swz(self):
        """the window came to the front or another tab opened: a pack may have been switched in the Kronos Library meanwhile"""
        self.S._PACKS.clear()
        self.refresh_swz()

    def refresh_swz(self):
        on, p = B.sw_state()
        self.swz_lbl.configure(text="Zombie looks: %s" % ("ON" if on else "off"), style="Good.TLabel" if on else "Big.TLabel")
        good, text = self.S.own_status(sec=self.sec)
        self.own_lbl.configure(text=text, style="Good.TLabel" if good else "Bad.TLabel")
        self.looks_sum()

    def show_swz_result(self):
        st, lines = B.sw_last()
        top = tk.Toplevel(self.root)
        top.title("Zombie looks - last match")
        t = self.text(top, 30)
        t.pack(fill="both", expand=True)
        if not st and not lines:
            t.insert("end", "No result yet (kronos\\blackwing_sw_zombies_out\\state.json is written once the switch is ON in a match).")
        for k in sorted(st):
            t.insert("end", "%-40s %s\n" % (k, st[k]))
        for ln in lines:
            t.insert("end", "log: %s\n" % ln)

    # ------------------------------------------------------------------ can-do tab
    def tab_cando(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="What BO7 can really do")
        tv = ttk.Treeview(f, columns=("verdict", "how"), show="tree headings")
        tv.heading("#0", text="Feature")
        tv.heading("verdict", text="Verdict")
        tv.heading("how", text="How / why")
        tv.column("#0", width=420)
        tv.column("verdict", width=110)
        tv.column("how", width=720)
        tv.tag_configure("REAL", foreground=GOOD)
        tv.tag_configure("LIKELY", foreground=ACCENT)
        tv.tag_configure("bad", foreground=BAD)
        tv.tag_configure("mid", foreground=WARN)
        for feat, verdict, how in B.CAN_DO:
            tag = verdict if verdict in ("REAL", "LIKELY") else ("bad" if verdict in ("NOT POSSIBLE", "NOT YET") else "mid")
            tv.insert("", "end", text=feat, values=(verdict, how), tags=(tag,))
        for name, (code, _labels, verdict) in B.ABILITIES.items():
            if code:
                v = verdict.split(":", 1)[0]
                tv.insert("", "end", text="ability: " + name, values=(v, verdict.split(":", 1)[1].strip()),
                          tags=(v if v in ("REAL", "LIKELY") else "mid",))
        tv.pack(fill="both", expand=True, pady=6)
        ttk.Label(f, text="REAL = the same calls work in our shipping files. LIKELY = the call compiles and other BO7 mods use it, "
                          "but this use is not tested in game yet. Nothing here adds models or materials.",
                  style="Dim.TLabel").pack(fill="x")

    # ------------------------------------------------------------------ test tab
    def tab_test(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Test in BO7")
        ttk.Label(f, text="Test in BO7", style="Head.TLabel").pack(anchor="w", pady=(6, 4))
        ttk.Label(f, text="1. Put it in the game (so the game has the newest enemies).   2. Turn the switch ON.   3. Start any Zombies match "
                          "(Kronos Play).   4. Come back here and press Refresh: the numbers show what the script did.   5. Turn it OFF "
                          "before a release (the switch file is outside the mod, it never ships).", style="Dim.TLabel",
                  wraplength=1250, justify="left").pack(anchor="w")
        bb = ttk.Frame(f)
        bb.pack(anchor="w", pady=10)
        ttk.Button(bb, text="Switch ON (next match)", style="Accent.TButton", command=lambda: self.do_switch(True)).pack(side="left")
        ttk.Button(bb, text="Switch OFF", style="Red.TButton", command=lambda: self.do_switch(False)).pack(side="left", padx=6)
        ttk.Button(bb, text="Refresh", command=self.refresh_test).pack(side="left", padx=6)
        self.test_lbl = ttk.Label(f, text="", style="Big.TLabel")
        self.test_lbl.pack(anchor="w")
        self.test_t = self.text(f, 18)
        self.test_t.pack(fill="both", expand=True, pady=6)

    def do_switch(self, on):
        if on and not os.path.isfile(B.MOD_GSC):
            if not messagebox.askyesno(APP, "The enemies script is not in the mod yet. Turn the switch on anyway?\n"
                                            "(press Put it in the game first so the game has it)"):
                return
        self.logline(B.switch(on))
        self.refresh_test()

    def refresh_test(self):
        on = B.switch_state()
        inst = os.path.isfile(B.MOD_GSC)
        self.test_lbl.configure(text="Switch: %s     Script in the mod: %s" % ("ON" if on else "off", "yes" if inst else "NO"),
                                style="Good.TLabel" if on and inst else "Big.TLabel")
        st, lines = B.last_state()
        self.test_t.delete("1.0", "end")
        if st:
            self.test_t.insert("end", "Last thing the script did (kronos\\blackwing_enemies_out\\state.json):\n")
            for k in ("last", "round", "converted", "spawned", "spawn_failed", "killed", "abilities"):
                if k in st:
                    self.test_t.insert("end", "  %-13s %s\n" % (k, st[k]))
        else:
            self.test_t.insert("end", "No result yet: the script writes kronos\\blackwing_enemies_out\\state.json once it is ON in a match.\n")
        self.test_t.insert("end", "\nGame log lines that name the enemies script (poi_reg.log):\n")
        self.test_t.insert("end", "\n".join("  " + ln for ln in lines) if lines else "  (none - a 'not linked' line here would mean "
                                                                                      "Kronos refused the script)\n")

    # ------------------------------------------------------------------ actions
    def check(self):
        self.fresh_swz()
        probs = B.validate(self.data)
        errs = [p for p in probs if p[0] == "error"]
        self.logline("CHECK: %d errors, %d warnings" % (len(errs), len(probs) - len(errs)))
        for lv, w, m in sorted(probs, key=lambda p: p[0] == "error"):      # the errors last: the log shows its end
            self.logline("  %-5s %s: %s" % (lv.upper(), w, m))
        self.say("Check: %d errors, %d warnings" % (len(errs), len(probs) - len(errs)), "Bad.TLabel" if errs else "Good.TLabel")
        self.refresh_list(keep=self.tree.selection()[0] if self.tree.selection() else None)
        self.refresh_plan()
        return not errs

    def save_data(self):
        try:
            now = B.sha(B.DATA_JSON) if os.path.isfile(B.DATA_JSON) else None
            if now != self.file_sha and not messagebox.askyesno(
                    APP, "The settings were changed in another window since you opened this one (for example in the Character Studio).\n\n"
                         "Save anyway? The changes from the other window are lost then.", icon="warning", default="no", parent=self.root):
                return False
            B.save(self.data)
            self.file_sha = B.sha(B.DATA_JSON)
        except OSError as e:
            messagebox.showerror(APP, "Could not save: %s" % e)
            return False
        self.dirty = False
        self.say("data saved: " + B.DATA_JSON, "Good.TLabel")
        self.refresh_plan()
        return True

    def write_bo3(self):
        """Target BO3: tools\\enemy_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\enemies (nothing in the BO7 mod or
        any BO3 map / mod is touched)"""
        if GT.is_other(self.target.get()):          # WaW / BO1: _zm_bw_enemies.gsc (saved enemies.json)
            return GT.gui_export(self.root, 'enemy_maker', self.target.get(), log=self.logline, app=APP)
        self.busy = True
        self.write_b.configure(state="disabled")
        self.say("BO3 target: writing the Black Ops III enemy pack ...", "Warn.TLabel")

        def done(rc, res):
            self.busy = False
            self.write_b.configure(state="normal")
            ok, msg = K3.done_text("enemies", rc, res)
            self.say(msg, "Dim.TLabel" if ok else "Warn.TLabel")
            messagebox.showinfo(APP, msg) if ok else messagebox.showwarning(APP, msg)
        K3.run_export_async(self.root, "enemy_bo3_export.py", [], self.logline, done)

    def write_mod(self):
        if self.busy:
            return
        if not self.check():
            messagebox.showinfo(APP, "Fix the errors first (see the list at the bottom).")
            return
        if not self.save_data():
            return
        if self.target.get() != "BO7":
            return self.write_bo3()
        self.run_build(["build", "--apply"], "building + checking ...")

    def run_build(self, args, words):
        """enemy_build.py beside the window, its lines go into the log"""
        if self.busy:
            return
        self.busy = True
        self.write_b.configure(state="disabled")
        self.say(words, "Warn.TLabel")
        cmd = py_cmd() + [os.path.join(HERE, "enemy_build.py")] + args

        def work():
            try:
                p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                     errors="replace", creationflags=NOWIN)
                res = None
                for ln in p.stdout:
                    ln = ln.rstrip("\n")
                    if ln.startswith("RESULT "):
                        try:
                            res = json.loads(ln[7:])
                        except ValueError:
                            pass
                    else:
                        self.q.put(("line", ln))
                p.wait()
                self.q.put(("done", res))
            except OSError as e:
                self.q.put(("line", "could not start the build: %s" % e))
                self.q.put(("done", None))

        threading.Thread(target=work, daemon=True).start()

    def build_done(self, res):
        if res and "undo" in res:
            self.busy = False
            self.write_b.configure(state="normal")
            self.say(res["undo"], "Good.TLabel" if res["ok"] else "Bad.TLabel")
            self.refresh_test()
            return
        self.busy = False
        self.write_b.configure(state="normal")
        if res and res.get("ok"):
            self.say("WRITTEN TO MOD - all checks passed%s" % ((" (backup " + res["backup"] + ")") if res.get("backup") else ""),
                     "Good.TLabel")
            for w in res.get("warnings", []):
                self.logline("  note: " + w)
        else:
            self.say("NOT written: a check failed (see the list below)", "Bad.TLabel")
        self.refresh_test()

    def undo_write(self):
        if not messagebox.askyesno(APP, "Put back the enemies script from the last Enemy Maker backup?"):
            return
        self.run_build(["restore"], "putting the last write back ...")

    def pump(self):
        try:
            while True:
                what, arg = self.q.get_nowait()
                if what == "line":
                    self.logline(arg)
                else:
                    self.build_done(arg)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def on_close(self):
        if self.dirty and not messagebox.askyesno(APP, "You have changes that are not saved. Close anyway?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    from shared_asset_review import attach
    attach(root, skeleton=True)
    root.mainloop()


if __name__ == "__main__":
    main()
