"""Blackwing Relic Maker - make and edit Blackwing Station RELICS (BO3 relics / holocrons / curses: BO6/BO7-style
difficulty modifiers) for BO7 (Kronos) without commands or code. Double-click (or: py -3 relic_maker.pyw).
main pc helper RELIC MAKER, 11-29.

Edits data\\relics\\relics.json. "Put it in the game" (tools\\relic_maker_core.py, run with a Python that has lupa) checks
everything (Lua in lupa, GSC compile with acts, no literal zero), backs up to <backups>\\<MMDD_HHMM>_relicmaker\\
and writes scripts\\zm_blackwing_relics.gsc (OFF until switched) + the picker Lua (data\\relics\\build).
"Test in BO7: ON" puts the picker rows into the mod and the switch file; "OFF" takes both out. It never starts the game.
Tkinter only (Python standard library).
12-01 CUSTOM CURSE TIERS (claude-relic-tiers): the "Tiers..." button opens the TIERS editor - the owner's own tiers after
BO7's 0 Blessing / 1 Grim / 2 Sinister / 3 Wicked (name, colour, icon from the images already in the mod, points, what
it makes harder, what it pays). A Relic Maker relic can be put in one (Tier box); the GSC runs the tier's effects while
a relic of that tier is equipped, BO7's Relic screen shows the tiers as extra rows, the BO3 export carries them.
Target BO3 (12-01, top bar): Put it in the game makes a Black Ops III pack instead: tools\\relic_bo3_export.py ->
D:\\zm_bo7_staging\\bo3_export\\relics\\ (the Relic Maker's relics as T7 GSC; the 39 Cursed Holocrons are the owner's own
BO3 relics - listed with their outbreak_relic_<id> dvar, not generated again). BO7 unchanged.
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
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import relic_maker_core as C  # noqa: E402
import relic_maker_extra as X  # noqa: E402  (12-02: portal trials, tier rewards, relic page, works?)
import bo3_ebm_common as K3  # noqa: E402  (Target: BO3)

APP = "Blackwing Relic Maker"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PY_CANDIDATES = bw_paths.python312_candidates(isolated=True)

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
TIER_RGB = C.STOCK_TIER_RGB
OWNER_LABEL = {"relic_maker": "Relic Maker (this tool's GSC)", "holocrons": "Cursed Holocrons GSC (read only)",
               "modes": "F7 relics in modes GSC (read only)"}
UNLOCK_LABEL = {"challenge": "Challenge", "ee_step": "Easter egg step", "trial": "Cursed trial", "free": "Always free"}
STOCK_TIER_LABELS = ["0  Blessing (easier)", "1  Grim", "2  Sinister", "3  Wicked"]
SPEED_CHOICES = [("", "Stock speed"), ("sprint", "Every zombie sprints"), ("super_sprint", "Every zombie super-sprints")]


def tier_labels(D):
    """the Tier box: BO7's 4 stock tiers, then the custom ones ("4  Abyssal  (custom, 4 pts)")"""
    return STOCK_TIER_LABELS + ["%d  %s  (custom, %d pts)" % (t["num"], t["name"], t["points"]) for t in C.custom_tiers(D)]


def tier_label_of(D, r):
    t = C.relic_tier(D, r)
    if t is not None:
        return "%d  %s  (custom, %d pts)" % (t["num"], t["name"], t["points"])
    p = r.get("points", 1)
    return STOCK_TIER_LABELS[p] if p in (0, 1, 2, 3) else STOCK_TIER_LABELS[1]


def tier_from_label(D, label):
    """-> (points, custom tier id or None)"""
    label = (label or "").strip()
    for t in C.custom_tiers(D):
        if label == "%d  %s  (custom, %d pts)" % (t["num"], t["name"], t["points"]):
            return t["points"], t["id"]
    try:
        return int(label[:1]), None
    except ValueError:
        return 1, None


def lupa_here():
    try:
        import lupa  # noqa: F401
        return True
    except ImportError:
        return False


def find_py():
    """["inproc"] when this Python (or the packaged exe) has lupa, else another Python that has it"""
    if lupa_here():
        return ["inproc"]
    for c in PY_CANDIDATES:
        if c[0].lower().endswith(".exe") and not os.path.isfile(c[0]):
            continue
        try:
            r = subprocess.run(c + ["-c", "import lupa"], capture_output=True, timeout=30, creationflags=NOWIN)
            if r.returncode == 0:
                return c
        except (OSError, subprocess.SubprocessError):
            continue
    return None


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1280x800")
        root.minsize(1050, 650)
        ico = os.path.join(HERE, "relic_maker.ico")
        if os.path.isfile(ico):
            try:
                root.iconbitmap(ico)
            except tk.TclError:
                pass
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Dim.TLabel", background=BG, foreground=DIM)
        st.configure("TButton", background=PANEL, foreground=FG)
        st.configure("Accent.TButton", background="#0e7490", foreground="white")
        st.configure("Treeview", background=PANEL, foreground=FG, fieldbackground=PANEL, rowheight=22)
        st.configure("Treeview.Heading", background="#2f3746", foreground=FG)
        st.configure("TCombobox", fieldbackground=PANEL, foreground=FG)
        st.configure("TCheckbutton", background=BG, foreground=FG)
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self.cur = None
        self.py = None
        self.ee = C.ee_steps()
        self.load_data()
        self.build_ui()
        self.refresh_list()
        self.update_switch_label()
        threading.Thread(target=self._find_py, daemon=True).start()
        root.after(100, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ data
    def load_data(self):
        if not os.path.isfile(C.RELICS_JSON):
            D = C.seed()
            C.save(D)
        self.D = C.load()

    def _find_py(self):
        self.py = find_py()
        self.q.put(("log", "checks will use: " + (" ".join(self.py) if self.py else "NO Python with lupa found")))

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=10, pady=(10, 4))
        tk.Label(top, text="RELIC MAKER", bg=BG, fg=ACCENT, font=("Segoe UI", 16, "bold")).pack(side="left")
        tk.Label(top, text="  relics = difficulty modifiers you equip (harder = more points, easier = Blessing)",
                 bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(side="left")
        self.sw_lbl = tk.Label(top, text="", bg=BG, fg=WARN, font=("Segoe UI", 10, "bold"))
        self.sw_lbl.pack(side="right")

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=10, pady=4)
        for txt, cmd, sty in (("New relic", self.new_relic, "TButton"), ("Duplicate", self.dup_relic, "TButton"),
                              ("Delete", self.del_relic, "TButton"), ("Tiers...", self.open_tiers, "TButton"),
                              ("Save", self.save, "TButton"),
                              ("Check (change nothing)", lambda: self.run_core("--check"), "TButton"),
                              ("Put it in the game", lambda: self.run_core("--write"), "Accent.TButton"),
                              ("Test in BO7: ON", lambda: self.run_core("on"), "TButton"),
                              ("Test in BO7: OFF", lambda: self.run_core("off"), "TButton")):
            ttk.Button(bar, text=txt, command=cmd, style=sty).pack(side="left", padx=3)
        bar2 = tk.Frame(self.root, bg=BG)
        bar2.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(bar2, text="BO7 relic page:", bg=BG, fg=DIM).pack(side="left")
        for txt, cmd in (("Portal trials...", self.open_trials), ("Tier rewards...", self.open_rewards), ("See the relic page", self.open_page)):
            ttk.Button(bar2, text=txt, command=cmd, style="Accent.TButton").pack(side="left", padx=3)
        self.count_lbl = tk.Label(bar2, bg=BG, fg=DIM)
        self.count_lbl.pack(side="left", padx=10)
        # 12-01 Target: BO7 (as always) / BO3 = Put it in the game makes the BO3 pack in staging (tools\relic_bo3_export.py)
        self.target = K3.target_combo(bar)

        body = tk.PanedWindow(self.root, orient="horizontal", bg=BG, sashwidth=6)
        body.pack(fill="both", expand=True, padx=10, pady=4)

        left = tk.Frame(body, bg=BG)
        flt = tk.Frame(left, bg=BG)
        flt.pack(fill="x")
        tk.Label(flt, text="Search", bg=BG, fg=DIM).pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.refresh_list())
        tk.Entry(flt, textvariable=self.search, bg=PANEL, fg=FG, insertbackground=FG, width=18).pack(side="left", padx=4)
        tk.Label(flt, text="Map", bg=BG, fg=DIM).pack(side="left")
        self.map_f = ttk.Combobox(flt, state="readonly", width=24)
        self.map_f.pack(side="left", padx=4)
        self.map_f.bind("<<ComboboxSelected>>", lambda e: self.refresh_list())
        tk.Label(flt, text="Works?", bg=BG, fg=DIM).pack(side="left")
        self.works_f = ttk.Combobox(flt, state="readonly", width=10, values=["(all)", "Yes", "Not yet", "Needs map", "Off"])
        self.works_f.set("(all)")
        self.works_f.pack(side="left", padx=4)
        self.works_f.bind("<<ComboboxSelected>>", lambda e: self.refresh_list())
        legend = tk.Frame(left, bg=BG)
        legend.pack(fill="x", pady=(2, 0))
        tk.Label(legend, text="Difficulty:", bg=BG, fg=DIM).pack(side="left", padx=(0, 5))
        for label, band in (("Easy", "easy"), ("Medium", "medium"), ("Hard", "hard")):
            tk.Label(legend, text=label, bg=BG, fg=C.DIFFICULTY_RGB[band],
                     font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 10))
        self.tree = ttk.Treeview(left, columns=("name", "map", "tier", "effect", "works", "who"), show="headings", selectmode="browse")
        for c, w, t in (("name", 165, "Relic"), ("map", 125, "Map"), ("tier", 65, "Tier"), ("effect", 165, "Effect"),
                        ("works", 70, "Works?"), ("who", 75, "Applied by")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, pady=4)
        sb.pack(side="left", fill="y", pady=4)
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)
        self.tag_tiers()
        self.tree.tag_configure("ro", foreground=DIM)
        body.add(left, minsize=560)

        right = tk.Frame(body, bg=BG)
        body.add(right, minsize=430)
        self.form = tk.Frame(right, bg=BG)
        self.form.pack(fill="x")
        self.v = {}
        self.ro_combos = []

        def row(r, label, widget):
            tk.Label(self.form, text=label, bg=BG, fg=DIM, anchor="e", width=16).grid(row=r, column=0, sticky="e", pady=2)
            widget.grid(row=r, column=1, sticky="we", pady=2, padx=4)

        self.form.columnconfigure(1, weight=1)

        def entry(key):
            self.v[key] = tk.StringVar()
            e = tk.Entry(self.form, textvariable=self.v[key], bg=PANEL, fg=FG, insertbackground=FG)
            self.v[key].trace_add("write", lambda *_: self.edited())
            return e

        def combo(key, values, width=None):
            self.v[key] = tk.StringVar()
            cb = ttk.Combobox(self.form, textvariable=self.v[key], values=values, state="readonly")
            self.ro_combos.append(cb)
            cb.bind("<<ComboboxSelected>>", lambda e: self.edited())
            return cb

        row(0, "Id", entry("id"))
        row(1, "Name", entry("name"))
        self.map_cb = ttk.Combobox(self.form, values=[])
        self.v["map"] = tk.StringVar()
        self.map_cb.configure(textvariable=self.v["map"])
        self.v["map"].trace_add("write", lambda *_: self.edited())
        row(2, "Map", self.map_cb)
        self.tier_cb = combo("tier", tier_labels(self.D))
        row(3, "Tier", self.tier_cb)
        row(4, "Description", entry("description"))
        row(5, "Unlock type", combo("utype", [UNLOCK_LABEL[k] for k in C.UNLOCK_TYPES]))
        row(6, "Unlock text", entry("utext"))
        self.ee_cb = ttk.Combobox(self.form, values=[""] + ["%s  |  %s" % s for s in self.ee])
        self.v["ee"] = tk.StringVar()
        self.ee_cb.configure(textvariable=self.v["ee"])
        self.v["ee"].trace_add("write", lambda *_: self.edited())
        row(7, "EE Maker step", self.ee_cb)
        self.ee_note = tk.Label(self.form, bg=BG, fg=DIM, anchor="w",
                                text=("%d steps from data\\ee" % len(self.ee)) if self.ee else
                                "data\\ee not made yet (EE Maker): type a step id, it is checked once it exists")
        self.ee_note.grid(row=8, column=1, sticky="w")
        self.eff_keys = list(C.EFFECTS)
        row(9, "Effect", combo("etype", ["%s  -  %s" % (k, C.EFFECTS[k]["label"]) for k in self.eff_keys]))
        row(10, "Effect value", entry("evalue"))
        self.eff_help = tk.Label(self.form, bg=BG, fg=DIM, anchor="w", justify="left", wraplength=420)
        self.eff_help.grid(row=11, column=1, sticky="w")
        icons = sorted(n for n in C.image_names() if n.startswith(("bw_holo_", "bw_tier_", "bw_rel_")))
        self.v["icon"] = tk.StringVar()
        ic = ttk.Combobox(self.form, textvariable=self.v["icon"], values=icons)
        self.v["icon"].trace_add("write", lambda *_: self.edited())
        row(12, "Icon (image)", ic)
        row(13, "Applied by", combo("owner", [OWNER_LABEL[k] for k in C.OWNERS]))
        self.v["enabled"] = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.form, text="In the game (unticked = kept in the list only)", variable=self.v["enabled"],
                        command=self.edited).grid(row=14, column=1, sticky="w")
        row(15, "Video status", combo("vstatus", ["later", "script written", "recorded", "uploaded"]))
        row(16, "Video note", entry("vnote"))
        tk.Label(self.form, text="Video = how-to-unlock video in the owner's voice (later).", bg=BG, fg=DIM
                 ).grid(row=17, column=1, sticky="w")
        self.prev = tk.Label(right, bg=PANEL, fg=FG, anchor="nw", justify="left", wraplength=470,
                             font=("Segoe UI", 10), padx=8, pady=6)
        self.prev.pack(fill="x", pady=6)
        self.log = tk.Text(right, height=10, bg="#11151c", fg=FG, insertbackground=FG, font=("Consolas", 9), wrap="word")
        self.log.pack(fill="both", expand=True)
        for t, c in (("PASS", GOOD), ("FAIL", BAD), ("note", WARN)):
            self.log.tag_configure(t, foreground=c)
        self.say("Data: " + C.RELICS_JSON)
        self.say("%d relics. Pick one on the left to edit it; Save, then Put it in the game." % len(self.D["relics"]))
        self.set_form_state(False)

    # ------------------------------------------------------------------ list
    def tag_tiers(self):
        for t, col in TIER_RGB.items():
            self.tree.tag_configure("t%d" % t, foreground=col)
        for band, col in C.DIFFICULTY_RGB.items():
            self.tree.tag_configure("difficulty_" + band, foreground=col)
        for t in C.custom_tiers(self.D):
            try:
                self.tree.tag_configure("ct_" + t["id"], foreground=t.get("color") or FG)
            except tk.TclError:
                pass

    def maps(self):
        out = []
        for r in self.D["relics"]:
            if r.get("map") and r["map"] not in out:
                out.append(r["map"])
        return out

    def refresh_list(self):
        ms = self.maps()
        self.map_f.configure(values=["(every map)"] + ms)
        if not self.map_f.get():
            self.map_f.set("(every map)")
        self.map_cb.configure(values=ms)
        want_map = self.map_f.get()
        s = self.search.get().strip().lower()
        sel = self.cur
        self.tree.delete(*self.tree.get_children())
        tally = {}
        for i, r in enumerate(self.D["relics"]):
            works = X.status(r)[0]
            tally[works] = tally.get(works, 0) + 1
            if self.works_f.get() not in ("", "(all)", works):
                continue
            if want_map not in ("", "(every map)") and r.get("map") != want_map:
                continue
            if s and s not in json.dumps(r).lower():
                continue
            e = r.get("effect") or {}
            v = e.get("value")
            eff = e.get("type", "") + ("" if v in (None, 1) else " %s" % v)
            if not C.EFFECTS.get(e.get("type"), {}).get("gsc"):
                eff += " (preview)"
            who = {"relic_maker": "this tool", "holocrons": "holocrons", "modes": "F7 relics"}.get(r.get("owner"), "?")
            ct = C.relic_tier(self.D, r)
            band = str(r.get("difficulty_band", "")).strip().lower()
            if r.get("owner") != "relic_maker":
                tags = ("ro",)
            elif band in C.DIFFICULTY_RGB:
                tags = ("difficulty_" + band,)
            elif ct is not None:
                tags = ("ct_" + ct["id"],)
            else:
                tags = ("t%d" % r.get("points", 1),)
            name = r.get("name", "") + ("" if r.get("enabled", True) else "  [not in game]")
            self.tree.insert("", "end", iid=str(i), values=(name, r.get("map", ""), C.tier_name(self.D, r),
                                                            eff, works, who), tags=tags)
        self.count_lbl.configure(text="%d relics:  %s" % (len(self.D["relics"]), ",  ".join(
            "%d %s" % (tally[k], t) for k, t in (("Yes", "work"), ("Not yet", "do nothing yet"), ("Needs map", "need their map"), ("Off", "off")) if k in tally)))
        if sel is not None and self.tree.exists(str(sel)):
            self.tree.selection_set(str(sel))
            self.tree.see(str(sel))

    def on_pick(self, _e=None):
        s = self.tree.selection()
        if not s:
            return
        i = int(s[0])
        if i == self.cur:
            return
        if self.cur is not None and not self.apply_form():
            self.tree.selection_set(str(self.cur))
            return
        self.cur = i
        self.fill_form(self.D["relics"][i])

    # ------------------------------------------------------------------ 12-02: the BO7 relic page windows
    def open_trials(self):
        if self.keep_open("trials_win"):
            return
        r = self.D["relics"][self.cur] if self.cur is not None else {}
        if not self.save_first():
            return
        self.trials_win = X.TrialEditor(self.root, r.get("id") if r.get("source") == "hunt" else None, self.reload)

    def open_rewards(self):
        if not self.keep_open("rewards_win"):
            self.rewards_win = X.RewardEditor(self.root, self.reload)

    def open_page(self):
        if self.keep_open("page_win"):
            self.page_win.restart()
            return
        if X.can_draw():
            self.page_win = X.PageView(self.root)
            return
        # this Python cannot draw it: open the window with the Python the checks use
        if not self.py or self.py == ["inproc"]:
            messagebox.showinfo(APP, "The page needs Python 3.12 with lupa and Pillow. None was found.")
            return
        subprocess.Popen(self.py + [os.path.join(HERE, "relic_maker_extra.py"), "page"], cwd=HERE, creationflags=NOWIN)
        self.say("opening the relic page in its own window...")

    def keep_open(self, name):
        w = getattr(self, name, None)
        if w is not None and w.win.winfo_exists():
            w.win.lift()
            return True
        return False

    def save_first(self):
        """the trials window writes relics.json too: never over changes that are only in this window"""
        if self.cur is not None and not self.apply_form():
            return False
        if self.dirty:
            return self.save()
        return True

    def reload(self):
        """another window wrote relics.json"""
        if self.dirty:
            self.say("note  relics.json was changed by another window. Save or close this one before you go on.")
            return
        self.D = C.load()
        self.cur = None
        self.set_form_state(False)
        self.tier_cb.configure(values=tier_labels(self.D))
        self.refresh_list()
        self.say("PASS  the list was read again")

    # ------------------------------------------------------------------ form
    def set_form_state(self, on):
        for w in self.form.winfo_children():
            try:
                w.configure(state=("normal" if on else "disabled"))
            except tk.TclError:
                pass
        if on:
            for w in self.ro_combos:
                w.configure(state="readonly")

    def fill_form(self, r):
        self.filling = True
        self.set_form_state(True)
        u = r.get("unlock") or {}
        e = r.get("effect") or {}
        vd = r.get("video") or {}
        self.v["id"].set(r.get("id", ""))
        self.v["name"].set(r.get("name", ""))
        self.v["map"].set(r.get("map", ""))
        self.v["tier"].set(tier_label_of(self.D, r))
        self.v["description"].set(r.get("description", ""))
        self.v["utype"].set(UNLOCK_LABEL.get(u.get("type"), "Challenge"))
        self.v["utext"].set(u.get("text", ""))
        sid = u.get("ee_step", "")
        lab = next(("%s  |  %s" % s for s in self.ee if s[0] == sid), sid)
        self.v["ee"].set(lab)
        k = e.get("type", "custom")
        self.v["etype"].set("%s  -  %s" % (k, C.EFFECTS.get(k, {}).get("label", "")))
        self.v["evalue"].set("" if e.get("value") is None else str(e.get("value")))
        self.v["icon"].set(r.get("icon", ""))
        self.v["owner"].set(OWNER_LABEL.get(r.get("owner"), OWNER_LABEL["relic_maker"]))
        self.v["enabled"].set(bool(r.get("enabled", True)))
        self.v["vstatus"].set(vd.get("status", "later"))
        self.v["vnote"].set(vd.get("note", ""))
        if r.get("source") == "hunt":
            self.set_form_state(False)           # owned by Portal trials
        self.filling = False
        self.show_preview(r)

    def form_relic(self):
        """the form as a relic dict, or raise ValueError"""
        old = self.D["relics"][self.cur]
        k = self.v["etype"].get().split("  -  ")[0].strip()
        spec = C.EFFECTS.get(k, {})
        raw = self.v["evalue"].get().strip()
        if spec.get("value") == "flag":
            val = 1
        elif spec.get("value") == "none":
            val = None
        else:
            try:
                val = float(raw)
            except ValueError:
                raise ValueError("Effect value must be a number for %s" % k)
            if spec.get("value") in ("int", "pct"):
                val = int(round(val))
        utype = next((a for a, b in UNLOCK_LABEL.items() if b == self.v["utype"].get()), "challenge")
        owner = next((a for a, b in OWNER_LABEL.items() if b == self.v["owner"].get()), "relic_maker")
        pts, tid = tier_from_label(self.D, self.v["tier"].get())
        if tid and owner != "relic_maker":
            raise ValueError("Only Relic Maker relics can be in a custom tier (the holocrons and F7 relics keep their own "
                             "points in their own script).")
        r = dict(old)
        r.pop("tier", None)
        if tid:
            r["tier"] = tid
        r.update(id=self.v["id"].get().strip(), name=self.v["name"].get().strip(), map=self.v["map"].get().strip(),
                 points=pts, description=self.v["description"].get().strip(),
                 unlock=dict(type=utype, text=self.v["utext"].get().strip(),
                             ee_step=self.v["ee"].get().split("  |  ")[0].strip()),
                 effect=dict(type=k, value=val), icon=self.v["icon"].get().strip(), owner=owner,
                 enabled=bool(self.v["enabled"].get()),
                 video=dict(old.get("video") or {}, status=self.v["vstatus"].get() or "later", voice="owner",
                            note=self.v["vnote"].get().strip()))
        return r

    def edited(self):
        if getattr(self, "filling", False) or self.cur is None:
            return
        k = self.v["etype"].get().split("  -  ")[0].strip()
        spec = C.EFFECTS.get(k, {})
        kind = spec.get("value")
        rng = {"flag": "value 1 (on)", "mult": "a multiplier 0.05..5", "pct": "a percent 1..90", "none": "no value",
               "int": "a whole number %s..%s" % (spec.get("lo"), spec.get("hi"))}.get(kind, "")
        self.eff_help.configure(text=("%s. Value: %s. %s" % (spec.get("help", ""), rng,
                                      "" if spec.get("gsc") else "PREVIEW ONLY: no GSC effect yet.")).strip(". "))
        self.dirty = True
        try:
            self.show_preview(self.form_relic())
        except ValueError:
            pass

    def show_preview(self, r):
        e = r.get("effect") or {}
        spec = C.EFFECTS.get(e.get("type"), {})
        tier = C.tier_name(self.D, r)
        ct = C.relic_tier(self.D, r)
        u = r.get("unlock") or {}
        lines = ["%s   [%s%s%s]   %s" % (r.get("name", "").upper(), tier,
                                          (" +%d" % C.relic_points(self.D, r)) if C.relic_points(self.D, r) else "",
                                          ", custom tier %d" % ct["num"] if ct is not None else "", r.get("map", "")),
                 r.get("description", ""),
                 "Unlock (%s): %s%s" % (UNLOCK_LABEL.get(u.get("type"), "?"), u.get("text", ""),
                                        ("   EE step " + u["ee_step"]) if u.get("ee_step") else ""),
                 "Equipped: %s = %s%s" % (e.get("type"), e.get("value"),
                                          "" if spec.get("gsc") else "  (preview only)"),
                 "In game: Settings > BLACKWING STATION: RELICS - %s > dvar bw_rm_%s" % (r.get("map", "").upper(), r.get("id"))
                 if r.get("owner") == "relic_maker" else "Applied by another GSC: " + OWNER_LABEL.get(r.get("owner"), "?")]
        lines.append("Works in BO7?  " + X.status(r)[1])
        if r.get("source") == "hunt":
            lines.append("Change this one in Portal trials (the button at the top): its data lives there.")
        if ct is not None:
            lines.append("Tier %s: %s" % (ct["name"], C.tier_effect_text(ct)))
        self.prev.configure(text="\n".join(lines), fg=C.tier_color(self.D, r))

    def apply_form(self, quiet=False):
        if self.cur is None:
            return True
        try:
            r = self.form_relic()
        except ValueError as ex:
            if not quiet:
                messagebox.showerror(APP, str(ex))
            return False
        self.D["relics"][self.cur] = r
        return True

    # ------------------------------------------------------------------ custom curse tiers
    def open_tiers(self):
        if not self.apply_form():
            return
        if getattr(self, "tier_win", None) is not None and self.tier_win.winfo_exists():
            self.tier_win.lift()
            return
        TierEditor(self)

    def tiers_changed(self):
        """after the Tiers editor changed something: points synced, list + Tier box + colours redone"""
        C.sync_points(self.D)
        self.dirty = True
        self.tier_cb.configure(values=tier_labels(self.D))
        self.tag_tiers()
        self.refresh_list()
        if self.cur is not None:
            self.fill_form(self.D["relics"][self.cur])

    # ------------------------------------------------------------------ actions
    def new_relic(self):
        if not self.apply_form():
            return
        n = 1
        while any(r["id"] == "new_relic_%d" % n for r in self.D["relics"]):
            n += 1
        self.D["relics"].append(dict(
            id="new_relic_%d" % n, name="New Relic %d" % n, map=self.map_cb.get() or "Blackwing Station", points=1,
            description="Zombies take 10% less damage",
            unlock=dict(type="challenge", text="Reach round 10", ee_step=""),
            effect=dict(type="zombie_damage_mult", value=0.9), icon="bw_holo_charm", owner="relic_maker", enabled=True,
            video=dict(status="later", voice="owner", note="")))
        self.cur = None
        self.dirty = True
        self.refresh_list()
        i = len(self.D["relics"]) - 1
        if self.tree.exists(str(i)):
            self.tree.selection_set(str(i))
            self.tree.see(str(i))
        else:
            self.cur = i
            self.fill_form(self.D["relics"][i])

    def dup_relic(self):
        if self.cur is None or not self.apply_form():
            return
        r = json.loads(json.dumps(self.D["relics"][self.cur]))
        base = r["id"][:26]
        n = 2
        while any(x["id"] == "%s_%d" % (base, n) for x in self.D["relics"]):
            n += 1
        r["id"] = "%s_%d" % (base, n)
        r["name"] += " %d" % n
        r["owner"] = "relic_maker"
        self.D["relics"].insert(self.cur + 1, r)
        self.cur = None
        self.dirty = True
        self.refresh_list()

    def del_relic(self):
        if self.cur is None:
            return
        r = self.D["relics"][self.cur]
        if r.get("owner") != "relic_maker":
            messagebox.showinfo(APP, "This one belongs to another script (%s). Untick 'In the game' instead."
                                % OWNER_LABEL.get(r.get("owner")))
            return
        if not messagebox.askyesno(APP, "Delete relic %s?" % r.get("name")):
            return
        del self.D["relics"][self.cur]
        self.cur = None
        self.dirty = True
        self.set_form_state(False)
        self.refresh_list()

    def save(self, quiet=False):
        if not self.apply_form():
            return False
        errs, warns = C.validate(self.D)
        if errs:
            self.say("FAIL  not saved: " + "; ".join(errs[:5]))
            if not quiet:
                messagebox.showerror(APP, "Not saved:\n\n" + "\n".join(errs[:10]))
            return False
        C.save(self.D)
        self.dirty = False
        self.refresh_list()
        self.say("saved %s (%d relics, %d notes)" % (C.RELICS_JSON, len(self.D["relics"]), len(warns)))
        return True

    def run_core(self, cmd):
        if self.busy:
            return
        if cmd in ("--check", "--write") and not self.save(quiet=False):
            return
        if cmd == "--write" and self.target.get() == "BO3":
            # Target BO3: tools\relic_bo3_export.py -> D:\zm_bo7_staging\bo3_export\relics (the saved relics.json)
            self.busy = True
            self.say("---- Put it in the game (Target: BO3)")

            def done(rc, res):
                self.busy = False
                ok, msg = K3.done_text("relics", rc, res)
                self.say(("PASS  " if ok else "FAIL  ") + msg)
                messagebox.showinfo(APP, msg) if ok else messagebox.showwarning(APP, msg)
            K3.run_export_async(self.root, "relic_bo3_export.py", [], self.say, done)
            return
        if cmd in ("--check", "--write") and not self.py:
            messagebox.showerror(APP, "The checks need a Python 3.12 with lupa. None was found: set it in Settings > Paths.")
            return
        if cmd == "on" and not messagebox.askyesno(APP, "Switch the Relic Maker ON for the next BO7 match load?\n\n"
                                                         "The picker rows go into BO7 Settings and equipped relics work."):
            return
        self.busy = True
        py = self.py or ["inproc"]
        self.say("---- " + {"--check": "Check", "--write": "Put it in the game", "on": "Test in BO7: ON",
                            "off": "Test in BO7: OFF"}[cmd])

        def work_inproc():
            try:
                if cmd in ("on", "off"):
                    ok, msg = C.switch(cmd == "on")
                    self.q.put(("log", ("PASS  " if ok else "FAIL  ") + msg))
                    for ln in C.status_text().splitlines():
                        self.q.put(("log", ln))
                    self.q.put(("done", 0 if ok else 1))
                    return
                R = C.build(C.load(), apply=(cmd == "--write"), say=lambda t: self.q.put(("log", t)))
                if R.get("backup"):
                    self.q.put(("log", "backup: " + R["backup"]))
                self.q.put(("done", 0 if R["ok"] else 1))
            except Exception as ex:  # noqa: BLE001
                self.q.put(("log", "FAIL  %s" % ex))
                self.q.put(("done", 1))

        def work():
            if cmd in ("on", "off") or py == ["inproc"]:
                work_inproc()
                return
            try:
                p = subprocess.Popen(py + [os.path.join(HERE, "relic_maker_core.py"), cmd], stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="replace", creationflags=NOWIN,
                                     cwd=HERE)
                for ln in p.stdout:
                    self.q.put(("log", ln.rstrip()))
                p.wait()
                self.q.put(("done", p.returncode))
            except OSError as ex:
                self.q.put(("log", "FAIL  could not run: %s" % ex))
                self.q.put(("done", 1))
        threading.Thread(target=work, daemon=True).start()

    def update_switch_label(self):
        s = C.switch_state()
        self.sw_lbl.configure(text="Test in BO7: " + ("ON" if s["store"] else "OFF") +
                              ("" if s["gsc"] else "   (GSC not written yet)"), fg=GOOD if s["store"] else WARN)

    # ------------------------------------------------------------------ log
    def say(self, text):
        tag = "PASS" if text.startswith("PASS") else "FAIL" if text.startswith("FAIL") else \
            "note" if text.startswith("note") or text.startswith("SKIP") else None
        self.log.insert("end", text + "\n", (tag,) if tag else ())
        self.log.see("end")

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.say(val)
                elif kind == "done":
                    self.busy = False
                    self.say("---- " + ("done" if val == 0 else "FAILED (nothing in the mod was changed by a failed check)"))
                    self.update_switch_label()
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def on_close(self):
        if self.dirty and self.cur is not None:
            self.apply_form(quiet=True)
        if self.dirty and messagebox.askyesno(APP, "Save your changes to relics.json first?"):
            if not self.save():
                return
        self.root.destroy()


class TierEditor:
    """TIERS: add / rename / recolour / reorder the custom curse tiers (4 and up). Changes go into the open relics.json
    data at once (Apply); the main window's Save writes the file."""
    def __init__(self, app):
        self.app = app
        self.D = app.D
        w = self.win = tk.Toplevel(app.root)
        app.tier_win = w
        w.title(APP + " - Tiers")
        w.configure(bg=BG)
        w.geometry("980x560")
        tk.Label(w, text="CUSTOM CURSE TIERS", bg=BG, fg=ACCENT, font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
        tk.Label(w, bg=BG, fg=DIM, justify="left", anchor="w", wraplength=940, text=(
            "BO7's own tiers stay as they are: 0 Blessing, 1 Grim, 2 Sinister, 3 Wicked. Yours come after them (4, 5, ...). "
            "A relic in your tier counts the tier's points. While at least one equipped relic is in a tier, the game runs "
            "that tier's effects once: zombie health / hits / speed (harder) and points / XP / salvage (rewards). "
            "Icons: only pictures already in the mod (the 512 image budget).")).pack(fill="x", padx=10)
        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True, padx=10, pady=6)
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(left, columns=("num", "name", "pts", "relics", "fx"), show="headings", selectmode="browse", height=12)
        for c, wd, t in (("num", 40, "Tier"), ("name", 120, "Name"), ("pts", 50, "Points"), ("relics", 55, "Relics"),
                         ("fx", 330, "What it does")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=wd, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)
        bar = tk.Frame(left, bg=BG)
        bar.pack(fill="x", pady=4)
        for txt, cmd in (("New tier", self.new), ("Delete", self.delete), ("Move up", lambda: self.move(-1)),
                         ("Move down", lambda: self.move(1))):
            ttk.Button(bar, text=txt, command=cmd).pack(side="left", padx=2)
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="y", padx=(10, 0))
        self.v = {}
        r = [0]

        def row(label, widget):
            tk.Label(right, text=label, bg=BG, fg=DIM, anchor="e", width=18).grid(row=r[0], column=0, sticky="e", pady=2)
            widget.grid(row=r[0], column=1, sticky="we", pady=2, padx=4)
            r[0] += 1

        def entry(key, width=22):
            self.v[key] = tk.StringVar()
            return tk.Entry(right, textvariable=self.v[key], bg=PANEL, fg=FG, insertbackground=FG, width=width)

        self.id_lbl = tk.Label(right, bg=BG, fg=DIM, anchor="w")
        row("Id (fixed)", self.id_lbl)
        row("Name", entry("name"))
        cf = tk.Frame(right, bg=BG)
        self.v["color"] = tk.StringVar()
        tk.Entry(cf, textvariable=self.v["color"], bg=PANEL, fg=FG, insertbackground=FG, width=10).pack(side="left")
        self.swatch = tk.Label(cf, text="      ", bg="#ffffff")
        self.swatch.pack(side="left", padx=4)
        ttk.Button(cf, text="Pick...", command=self.pick_color).pack(side="left")
        self.v["color"].trace_add("write", lambda *_: self.show_swatch())
        row("Colour", cf)
        icons = sorted(n for n in C.image_names() if n.startswith(C.TIER_ICON_PREFIXES))
        self.v["icon"] = tk.StringVar()
        row("Icon (existing image)", ttk.Combobox(right, textvariable=self.v["icon"], values=icons, state="readonly", width=24))
        self.v["points"] = tk.StringVar()
        row("Points (1-20)", tk.Spinbox(right, from_=1, to=20, textvariable=self.v["points"], width=6, bg=PANEL, fg=FG))
        tk.Label(right, text="HARDER", bg=BG, fg=BAD, font=("Segoe UI", 9, "bold")).grid(row=r[0], column=1, sticky="w")
        r[0] += 1
        for k, (lab, lo, hi) in C.TIER_DIFF.items():
            row("%s (%s-%s)" % (lab, lo, hi), entry("d_" + k, 8))
        self.v["speed"] = tk.StringVar()
        row("Zombie speed", ttk.Combobox(right, textvariable=self.v["speed"], values=[b for _a, b in SPEED_CHOICES],
                                         state="readonly", width=24))
        tk.Label(right, text="REWARDS", bg=BG, fg=GOOD, font=("Segoe UI", 9, "bold")).grid(row=r[0], column=1, sticky="w")
        r[0] += 1
        for k, (lab, lo, hi) in C.TIER_REWARD.items():
            row("%s (%s-%s)" % (lab, lo, hi), entry("w_" + k, 8))
        row("Note", entry("note", 30))
        ttk.Button(right, text="Apply", style="Accent.TButton", command=self.apply).grid(row=r[0], column=1, sticky="w", pady=6)
        r[0] += 1
        self.msg = tk.Label(right, bg=BG, fg=DIM, anchor="w", justify="left", wraplength=330)
        self.msg.grid(row=r[0], column=0, columnspan=2, sticky="w")
        self.cur = None
        self.refresh(changed=False)
        w.protocol("WM_DELETE_WINDOW", self.close)

    def tiers(self):
        return C.custom_tiers(self.D)

    def renumber(self, order):
        for i, t in enumerate(order):
            t["num"] = 4 + i
        self.D["tiers"] = order

    def count(self, t):
        return sum(1 for r in self.D["relics"] if r.get("tier") == t["id"])

    def refresh(self, select=None, changed=True):
        self.tree.delete(*self.tree.get_children())
        for t in self.tiers():
            self.tree.insert("", "end", iid=t["id"], values=(t["num"], t["name"], t["points"], self.count(t),
                                                            C.tier_effect_text(t)), tags=("c_" + t["id"],))
            try:
                self.tree.tag_configure("c_" + t["id"], foreground=t.get("color") or FG)
            except tk.TclError:
                pass
        sel = select or self.cur
        if sel and self.tree.exists(sel):
            self.tree.selection_set(sel)
        if changed:
            self.app.tiers_changed()

    def say(self, text, ok=True):
        self.msg.configure(text=text, fg=GOOD if ok else BAD)

    def on_pick(self, _e=None):
        s = self.tree.selection()
        if not s:
            return
        t = C.tier_map(self.D).get(s[0])
        if t is None:
            return
        self.cur = t["id"]
        d, w = t.get("difficulty") or {}, t.get("reward") or {}
        self.id_lbl.configure(text=t["id"])
        self.v["name"].set(t.get("name", ""))
        self.v["color"].set(t.get("color", "#ffffff"))
        self.v["icon"].set(t.get("icon", ""))
        self.v["points"].set(str(t.get("points", 4)))
        for k in C.TIER_DIFF:
            self.v["d_" + k].set(str(d.get(k, 1)))
        self.v["speed"].set(dict(SPEED_CHOICES).get(d.get("zombie_speed") or "", "Stock speed"))
        for k in C.TIER_REWARD:
            self.v["w_" + k].set(str(w.get(k, 1)))
        self.v["note"].set(t.get("note", ""))
        self.say("")

    def show_swatch(self):
        c = self.v["color"].get().strip()
        try:
            self.swatch.configure(bg=c)
        except tk.TclError:
            pass

    def pick_color(self):
        got = colorchooser.askcolor(color=self.v["color"].get() or "#ff3b3b", parent=self.win, title="Tier colour")
        if got and got[1]:
            self.v["color"].set(got[1])

    def apply(self):
        t = C.tier_map(self.D).get(self.cur)
        if t is None:
            self.say("Pick a tier on the left first.", False)
            return
        new = json.loads(json.dumps(t))
        try:
            new["name"] = self.v["name"].get().strip()
            new["color"] = self.v["color"].get().strip()
            new["icon"] = self.v["icon"].get().strip()
            new["points"] = int(self.v["points"].get())
            new["difficulty"] = {k: float(self.v["d_" + k].get()) for k in C.TIER_DIFF}
            new["difficulty"]["zombie_speed"] = next((a for a, b in SPEED_CHOICES if b == self.v["speed"].get()), "")
            new["reward"] = {k: float(self.v["w_" + k].get()) for k in C.TIER_REWARD}
            new["note"] = self.v["note"].get().strip()
        except ValueError:
            self.say("Points must be a whole number and every x a number (1 = no change).", False)
            return
        trial = json.loads(json.dumps(self.D))
        trial["tiers"] = [new if x.get("id") == t["id"] else x for x in trial.get("tiers", [])]
        errs, warns = C.validate_tiers(trial)
        if errs:
            self.say("Not applied: " + "; ".join(errs[:3]), False)
            return
        t.clear()
        t.update(new)
        self.refresh(t["id"])
        self.say("Applied (Save in the main window writes relics.json)." + ("  Note: " + warns[0] if warns else ""))

    def new(self):
        if len(self.tiers()) >= C.MAX_CUSTOM_TIERS:
            self.say("%d custom tiers at most." % C.MAX_CUSTOM_TIERS, False)
            return
        name = simpledialog.askstring(APP, "Name of the new tier (after Wicked):", parent=self.win)
        if not name or not name.strip():
            return
        t = C.new_tier(self.D, name.strip()[:24])
        base = C.slug(name)[:20] or "tier"
        if not base[0].isalpha():
            base = "t_" + base
        tid, k = base, 2
        while tid in C.tier_map(self.D) and C.tier_map(self.D)[tid] is not t:
            tid = "%s_%d" % (base[:20], k)
            k += 1
        t["id"] = tid if len(tid) >= 2 else t["id"]
        errs, _w = C.validate_tiers(self.D)
        if errs:
            self.D["tiers"].remove(t)
            self.say("Not added: " + "; ".join(errs[:3]), False)
            return
        self.cur = t["id"]
        self.refresh(t["id"])
        self.on_pick()
        self.say("Added tier %d %s. Set its colour, icon and effects, then Apply." % (t["num"], t["name"]))

    def delete(self):
        t = C.tier_map(self.D).get(self.cur)
        if t is None:
            return
        n = self.count(t)
        if not messagebox.askyesno(APP, "Delete tier %s?%s" % (t["name"], "\n\n%d relic(s) in it go back to Wicked (3)." % n
                                                                if n else ""), parent=self.win):
            return
        for r in self.D["relics"]:
            if r.get("tier") == t["id"]:
                r.pop("tier", None)
                r["points"] = 3
        self.renumber([x for x in self.tiers() if x["id"] != t["id"]])
        self.cur = None
        self.refresh()
        self.say("Deleted %s." % t["name"])

    def move(self, step):
        order = self.tiers()
        i = next((k for k, t in enumerate(order) if t["id"] == self.cur), None)
        if i is None or not 0 <= i + step < len(order):
            return
        order[i], order[i + step] = order[i + step], order[i]
        self.renumber(order)
        self.refresh(self.cur)

    def close(self):
        self.app.tier_win = None
        self.win.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
