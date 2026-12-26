"""Blackwing Round Maker - rounds and difficulty per map for BO7 (Kronos) and BO3, without code.
Double-click (or: py -3.12 tools\\round_maker.pyw). claude-round-maker, 12-01.

Per map (or All maps): starting points, zombies per round (BO3 formula or your own table - drag the points on the
graph), zombie health (BO3: +100 a round to 9 then x1.1, or a table), speed (BO3 or walk / run / sprint from round N),
max alive at once, spawn delay, special rounds (dog / special enemy / boss rounds from the Enemy Maker's enemies).
Difficulty presets Easy / BO3 Classic / Hard / Insane. Live graph. Check = warnings (extreme values, entity budget).
Save & Build = data\\rounds\\rounds.json + the Enemy Maker's GSC with our section, compiled and staged in
D:\\zm_bo7_staging\\round_maker (installed by main Claude). Export BO3 = a T7 GSC + README (offline).
Core: tools\\round_build.py. Tkinter only (Python standard library).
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
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import round_build as R  # noqa: E402
import game_targets as GT  # noqa: E402
import bw_put_in_game  # noqa: E402

APP = "Blackwing Round Maker"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
GRID = "#323a48"
SPEED_COL = ("#4ade80", "#38bdf8", "#fbbf24", "#f87171")
PLAYER_COL = {1: "#38bdf8", 2: "#a78bfa", 3: "#f472b6", 4: "#fbbf24", 8: "#f87171"}


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1360x860")
        root.minsize(1100, 700)
        ico = os.path.join(HERE, "round_maker.ico")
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
        st.configure("TButton", background=PANEL, foreground=FG)
        st.configure("Accent.TButton", background="#0e7490", foreground="white")
        st.configure("Treeview", background=PANEL, foreground=FG, fieldbackground=PANEL, rowheight=22)
        st.configure("Treeview.Heading", background="#2f3746", foreground=FG)
        st.configure("TCombobox", fieldbackground=PANEL, foreground=FG)
        st.configure("TCheckbutton", background=BG, foreground=FG)
        st.configure("TRadiobutton", background=BG, foreground=FG)
        st.configure("TLabelframe", background=BG, foreground=ACCENT)
        st.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self.loading = False
        self.drag = None
        self.D = R.load()
        self.enemies = R.load_enemies()
        self.key = "*"
        self.v = {}
        self.build_ui()
        self.show_map("*")
        root.after(100, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ helpers
    def cur(self):
        """the settings dict being edited (All maps, or the map's own)"""
        return R.settings_for(self.D, self.key)

    def own(self):
        return self.key == "*" or (self.key in self.D.get("maps", {}) and not self.D["maps"][self.key].get("use_all"))

    def log(self, msg, tag=None):
        self.out.configure(state="normal")
        self.out.insert("end", msg + "\n", tag)
        self.out.see("end")
        self.out.configure(state="disabled")

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=10, pady=(10, 2))
        tk.Label(top, text="ROUND MAKER", bg=BG, fg=ACCENT, font=("Segoe UI", 16, "bold")).pack(side="left")
        tk.Label(top, text="  rounds + difficulty per map (BO7 + BO3)", bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(side="left")
        self.on_var = tk.IntVar(value=1 if self.D.get("enabled") else 0)
        ttk.Checkbutton(top, text="ON in BO7 (else dvar bw_rounds 1 turns it on)", variable=self.on_var,
                        command=self.toggle_on).pack(side="right")

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=10, pady=4)
        tk.Label(bar, text="Map", bg=BG, fg=DIM).pack(side="left")
        self.map_cb = ttk.Combobox(bar, state="readonly", width=44)
        self.map_cb.pack(side="left", padx=4)
        self.map_cb.bind("<<ComboboxSelected>>", self.on_map)
        ttk.Label(bar, text="Other CoD target:").pack(side="left", padx=(8, 2))
        self.export_target_var = tk.StringVar(value=GT.initial_target("round_maker"))
        ttk.Combobox(bar, textvariable=self.export_target_var, values=GT.labels_for("round_maker"),
                     state="readonly", width=8).pack(side="left", padx=2)
        ttk.Button(bar, text="Export selected", command=self.export_selected_target).pack(side="left", padx=3)
        self.use_all = tk.IntVar(value=1)
        self.use_all_cb = ttk.Checkbutton(bar, text="use All maps settings", variable=self.use_all, command=self.toggle_use_all)
        self.use_all_cb.pack(side="left", padx=6)
        tk.Label(bar, text="  Difficulty:", bg=BG, fg=DIM).pack(side="left")
        for name in R.PRESET_ORDER:
            ttk.Button(bar, text=R.PRESETS[name]["label"], command=lambda n=name: self.preset(n)).pack(side="left", padx=2)
        for txt, cmd, sty in (("Put it in the game", self.put_in_game, "Accent.TButton"), ("Export BO2", self.export_bo2, "TButton"),
                              ("Export BO3", self.export_bo3, "TButton"), ("Save & Build", self.save_build, "Accent.TButton"),
                              ("Save", self.save, "TButton"), ("Check", self.check, "TButton")):
            ttk.Button(bar, text=txt, command=cmd, style=sty).pack(side="right", padx=3)

        body = tk.PanedWindow(self.root, orient="horizontal", bg=BG, sashwidth=6)
        body.pack(fill="both", expand=True, padx=10, pady=4)

        # ---- left: the form (scrollable)
        lf = tk.Frame(body, bg=BG)
        body.add(lf, minsize=470)
        cv = tk.Canvas(lf, bg=BG, highlightthickness=0, width=480)
        sb = ttk.Scrollbar(lf, orient="vertical", command=cv.yview)
        self.form = tk.Frame(cv, bg=BG)
        def fit(_e=None):  # as wide as the fields need, the graph keeps at least 700
            cv.configure(scrollregion=cv.bbox("all"))
            w = min(self.form.winfo_reqwidth(), max(480, body.winfo_width() - 730))
            if int(cv.cget("width")) != w:
                cv.configure(width=w)
                body.paneconfigure(lf, width=w + sb.winfo_reqwidth())
        self.form.bind("<Configure>", fit)
        body.bind("<Configure>", fit)
        cv.create_window((0, 0), window=self.form, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units") if self._over(cv, e) else None)
        self.widgets = []
        self.build_form()

        # ---- right: graph + log
        rf = tk.Frame(body, bg=BG)
        body.add(rf, minsize=560)
        gb = tk.Frame(rf, bg=BG)
        gb.pack(fill="x")
        self.graph = tk.StringVar(value="count")
        for val, txt in (("count", "Zombies / round"), ("health", "Health"), ("speed", "Speed mix"), ("delay", "Spawn delay")):
            ttk.Radiobutton(gb, text=txt, value=val, variable=self.graph, command=self.redraw).pack(side="left", padx=4)
        tk.Label(gb, text="  rounds", bg=BG, fg=DIM).pack(side="left")
        self.rounds = ttk.Combobox(gb, values=["20", "30", "50", "75", "100"], width=5, state="readonly")
        self.rounds.set("30")
        self.rounds.pack(side="left", padx=3)
        self.rounds.bind("<<ComboboxSelected>>", lambda e: self.redraw())
        self.logscale = tk.IntVar(value=0)
        ttk.Checkbutton(gb, text="log scale", variable=self.logscale, command=self.redraw).pack(side="left", padx=4)
        self.canvas = tk.Canvas(rf, bg="#12151b", highlightthickness=0, height=430)
        self.canvas.pack(fill="both", expand=True, pady=4)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Motion>", self.on_hover)
        self.hint = tk.Label(rf, text="", bg=BG, fg=DIM, anchor="w", font=("Consolas", 9))
        self.hint.pack(fill="x")
        self.out = tk.Text(rf, height=11, bg=PANEL, fg=FG, insertbackground=FG, font=("Consolas", 9), wrap="word")
        self.out.pack(fill="both", pady=(4, 0))
        for t, c in (("err", BAD), ("warn", WARN), ("ok", GOOD), ("dim", DIM)):
            self.out.tag_configure(t, foreground=c)
        self.out.configure(state="disabled")
        self.status = tk.Label(self.root, text="", bg=BG, fg=DIM, anchor="w")
        self.status.pack(fill="x", padx=10, pady=(0, 6))
        self.fill_maps()

    @staticmethod
    def _over(widget, e):
        try:
            w = widget.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return False
        while w is not None:
            if w == widget:
                return True
            w = w.master
        return False

    def section(self, title):
        f = ttk.LabelFrame(self.form, text=title)
        f.pack(fill="x", padx=4, pady=5)
        f.columnconfigure(1, weight=1)
        f.columnconfigure(3, weight=1)
        f._row = 0
        return f

    def field(self, f, path, label, kind="int", values=None, col=0, width=9, tip=""):
        var = tk.StringVar()
        self.v[path] = (var, kind)
        tk.Label(f, text=label, bg=BG, fg=DIM, anchor="e").grid(row=f._row, column=col, sticky="e", padx=(6, 2), pady=2)
        if kind == "choice":
            w = ttk.Combobox(f, textvariable=var, values=values, state="readonly", width=width + 3)
            w.bind("<<ComboboxSelected>>", lambda e: self.changed())
        elif kind == "bool":
            var = tk.IntVar()
            self.v[path] = (var, kind)
            w = ttk.Checkbutton(f, variable=var, command=self.changed)
        else:
            w = tk.Entry(f, textvariable=var, bg=PANEL, fg=FG, insertbackground=FG, width=width)
            var.trace_add("write", lambda *_: self.changed())
        w.grid(row=f._row, column=col + 1, sticky="w", padx=2, pady=2)
        if tip:
            tk.Label(f, text=tip, bg=BG, fg=DIM, font=("Segoe UI", 8)).grid(row=f._row, column=col + 2, columnspan=2, sticky="w")
        if col >= 2 or tip:
            f._row += 1
        self.widgets.append(w)
        return w

    def nextrow(self, f):
        f._row += 1

    def build_form(self):
        f = self.section("Match")
        self.field(f, "start_points", "Start points", tip="0 = stock / menu (Mustafar: 500)")
        self.field(f, "max_alive", "Max alive", col=0)
        self.field(f, "spawn_delay_pct", "Spawn delay %", col=2)
        self.field(f, "rows", "Table rounds", tip="rounds sent as a table; later ones go on by the last step")

        f = self.section("Zombies per round")
        self.field(f, "count.mode", "Mode", "choice", ["bo3", "custom", "stock"])
        self.field(f, "count.scale_pct", "Scale %", col=2)
        self.field(f, "count.base", "BO3 base", col=0)
        self.field(f, "count.per_player", "per player", col=2)
        self.field(f, "count.max", "Max a round", col=0)
        self.field(f, "count.custom_per_player_pct", "Table +%/player", col=2)
        self.field(f, "count.custom", "Table (solo)", "list", width=44, tip="")
        self.nextrow(f)
        b = tk.Frame(f, bg=BG)
        b.grid(row=f._row, column=0, columnspan=4, sticky="w", padx=6)
        ttk.Button(b, text="Table from BO3 numbers", command=lambda: self.fill_table("count")).pack(side="left", padx=2)
        tk.Label(b, text="custom mode: drag points on the graph", bg=BG, fg=DIM, font=("Segoe UI", 8)).pack(side="left", padx=4)
        f._row += 1

        f = self.section("Zombie health")
        self.field(f, "health.mode", "Mode", "choice", ["bo3", "custom", "stock"])
        self.field(f, "health.scale_pct", "Scale %", col=2)
        self.field(f, "health.start", "Round 1", col=0)
        self.field(f, "health.add", "+ a round", col=2)
        self.field(f, "health.add_until", "+ until round", col=0)
        self.field(f, "health.mult_pct", "then x %", col=2)
        self.field(f, "health.cap", "Cap (0 none)", col=0)
        self.field(f, "health.per_player_pct", "+%/extra player", col=2)
        self.field(f, "health.custom", "Table", "list", width=44)
        self.nextrow(f)
        b = tk.Frame(f, bg=BG)
        b.grid(row=f._row, column=0, columnspan=4, sticky="w", padx=6)
        ttk.Button(b, text="Table from BO3 numbers", command=lambda: self.fill_table("health")).pack(side="left", padx=2)
        f._row += 1

        f = self.section("Speed")
        self.field(f, "speed.mode", "Mode", "choice", ["bo3", "thresholds", "stock"])
        self.field(f, "speed.bo3_mult", "BO3 mult", col=2)
        self.field(f, "speed.run_from", "Run from rd", col=0)
        self.field(f, "speed.sprint_from", "Sprint from", col=2)
        self.field(f, "speed.super_from", "Super from", col=0)
        self.field(f, "speed.blend", "Blend rounds", col=2)

        f = self.section("Special rounds (Enemy Maker enemies)")
        self.field(f, "replace_enemy_rounds", "Replace Enemy Maker's", "bool", tip="its own Purge / Ravager rounds off here")
        self.sr_tree = ttk.Treeview(f, columns=("name", "every", "first", "boss", "specials", "zp"), show="headings", height=5)
        for c, w, t in (("name", 140, "Name"), ("every", 50, "Every"), ("first", 45, "First"), ("boss", 100, "Boss"),
                        ("specials", 60, "Specials"), ("zp", 70, "Zombies %")):
            self.sr_tree.heading(c, text=t)
            self.sr_tree.column(c, width=w, anchor="w")
        self.sr_tree.grid(row=f._row, column=0, columnspan=4, sticky="we", padx=6, pady=3)
        self.sr_tree.bind("<Double-1>", lambda e: self.sr_edit())
        f._row += 1
        b = tk.Frame(f, bg=BG)
        b.grid(row=f._row, column=0, columnspan=4, sticky="w", padx=6, pady=(0, 4))
        for txt, cmd in (("Add", self.sr_add), ("Dog round", self.sr_dog), ("Boss round", self.sr_boss), ("Edit", self.sr_edit),
                         ("Delete", self.sr_del)):
            w = ttk.Button(b, text=txt, command=cmd)
            w.pack(side="left", padx=2)
            self.widgets.append(w)
        f._row += 1

        f = self.section("Entity budget (Check)")
        self.budget_lbl = tk.Label(f, text="", bg=BG, fg=DIM, justify="left", anchor="w")
        self.budget_lbl.grid(row=0, column=0, columnspan=4, sticky="w", padx=6, pady=3)

    # ------------------------------------------------------------------ map list / form <-> data
    def fill_maps(self):
        self.choices = R.map_choices(self.D)
        lab = []
        for k, t in self.choices:
            if k == "*":
                lab.append("*  All maps")
                continue
            m = self.D.get("maps", {}).get(k)
            mark = "own" if (m and not m.get("use_all")) else "all"
            lab.append("%s  -  %s  [%s]" % (k, t, mark))
        self.map_cb.configure(values=lab)
        for i, (k, _t) in enumerate(self.choices):
            if k == self.key:
                self.map_cb.current(i)

    def on_map(self, _e=None):
        i = self.map_cb.current()
        if i >= 0:
            self.show_map(self.choices[i][0])

    def show_map(self, key):
        self.key = key
        self.fill_maps()
        if key == "*":
            self.use_all.set(0)
            self.use_all_cb.state(["disabled"])
        else:
            self.use_all_cb.state(["!disabled"])
            self.use_all.set(0 if self.own() else 1)
        self.load_form()

    def toggle_use_all(self):
        if self.key == "*":
            return
        maps = self.D.setdefault("maps", {})
        title = dict(self.choices).get(self.key, self.key)
        if self.use_all.get():
            maps[self.key] = {"title": title, "use_all": True}
        else:
            s = copy.deepcopy(self.D["all"])
            s["title"] = title
            maps[self.key] = s
        self.dirty = True
        self.show_map(self.key)

    def toggle_on(self):
        self.D["enabled"] = bool(self.on_var.get())
        self.dirty = True
        self.set_status()

    def _get(self, s, path):
        cur = s
        for p in path.split("."):
            if not isinstance(cur, dict):
                return ""
            cur = cur.get(p, "")
        return cur

    def _set(self, s, path, val):
        parts = path.split(".")
        cur = s
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = val

    def load_form(self):
        self.loading = True
        s = self.cur()
        for path, (var, kind) in self.v.items():
            val = self._get(s, path)
            if kind == "bool":
                var.set(1 if val else 0)
            elif kind == "list":
                var.set(", ".join(str(x) for x in (val or [])))
            else:
                var.set("" if val is None else str(val))
        state = "!disabled" if self.own() else "disabled"
        for w in self.widgets:
            try:
                w.state([state]) if isinstance(w, ttk.Widget) else w.configure(state="normal" if self.own() else "disabled")
            except tk.TclError:
                pass
        self.loading = False
        self.fill_sr()
        self.redraw()
        self.set_status()

    def changed(self):
        if self.loading or not self.own():
            return
        s = self.cur()
        for path, (var, kind) in self.v.items():
            raw = var.get()
            if kind == "int":
                try:
                    val = int(float(str(raw).strip() or "0"))
                except ValueError:
                    continue
            elif kind == "bool":
                val = bool(raw)
            elif kind == "list":
                val = []
                for t in str(raw).replace(";", ",").split(","):
                    t = t.strip()
                    if t:
                        try:
                            val.append(int(float(t)))
                        except ValueError:
                            pass
            else:
                val = raw
            self._set(s, path, val)
        s["preset"] = s.get("preset") if s.get("_preset_lock") else "custom"
        self.dirty = True
        self.schedule_redraw()

    def schedule_redraw(self):
        if getattr(self, "_rd", None):
            self.root.after_cancel(self._rd)
        self._rd = self.root.after(150, self.redraw)

    def set_status(self):
        s = self.cur()
        est, lim = R.entity_estimate(self.D, s)
        self.budget_lbl.configure(text="~%d of %d entities at max alive %s (map %d + %d per zombie + %d per player x %d)" % (
            est, lim, s.get("max_alive") or "24", R._int(self.D["budget"].get("map_base"), 300),
            R._int(self.D["budget"].get("per_zombie"), 5), R._int(self.D["budget"].get("per_player"), 8),
            R._int(self.D["budget"].get("players"), 4)), fg=BAD if est > lim else (WARN if est > lim * 0.9 else GOOD))
        self.status.configure(text="%s  |  editing %s%s  |  preset %s  |  BO7 switch %s%s" % (
            R.DATA_JSON, "All maps" if self.key == "*" else self.key, "" if self.own() else " (uses All maps)",
            s.get("preset", "custom"), "ON" if self.D.get("enabled") else "OFF", "  |  UNSAVED" if self.dirty else ""))

    def preset(self, name):
        if not self.own():
            if not messagebox.askyesno(APP, "%s uses All maps. Give it its own settings with %s?" % (self.key, R.PRESETS[name]["label"])):
                return
            self.use_all.set(0)
            self.toggle_use_all()
        s = R.apply_preset(self.cur(), name)
        if self.key == "*":
            self.D["all"] = s
        else:
            s["title"] = self.cur().get("title", self.key)
            self.D["maps"][self.key] = s
        self.dirty = True
        self.load_form()
        self.log("preset %s on %s" % (R.PRESETS[name]["label"], "All maps" if self.key == "*" else self.key), "ok")

    def fill_table(self, what):
        if not self.own():
            return
        s = self.cur()
        n = max(10, R._int(s.get("rows"), 60))
        if what == "count":
            s["count"]["custom"] = [R.bo3_count(rn, 1) for rn in range(1, n + 1)]
            s["count"]["mode"] = "custom"
        else:
            tmp = R._merge(s, {"health": {"mode": "bo3", "scale_pct": 100, "per_player_pct": 0, "cap": 0}})
            s["health"]["custom"] = [R.health_at(tmp, rn, 1) for rn in range(1, n + 1)]
            s["health"]["mode"] = "custom"
        self.dirty = True
        self.load_form()

    # ------------------------------------------------------------------ special rounds
    def fill_sr(self):
        self.sr_tree.delete(*self.sr_tree.get_children())
        for i, r in enumerate(self.cur().get("special_rounds") or []):
            self.sr_tree.insert("", "end", iid=str(i), values=(
                ("" if r.get("enabled", True) else "(off) ") + (r.get("name") or r.get("id")), r.get("every"), r.get("first"),
                r.get("boss") or "-", r.get("specials"), r.get("zombies_pct", 100)))

    def sr_new(self, **kw):
        r = {"id": "special_%d" % (len(self.cur().get("special_rounds") or []) + 1), "name": "SPECIAL ROUND", "enabled": True,
             "every": 6, "first": 6, "last": 0, "theme": "any", "mix": {}, "boss": "", "boss_count": 0, "hold": False,
             "reinforce_s": 0, "specials": 6, "zombies_pct": 100, "text": ""}
        r.update(kw)
        return r

    def sr_add(self):
        if self.own():
            self.sr_dialog(self.sr_new(), None)

    def sr_dog(self):
        if self.own():
            self.sr_dialog(self.sr_new(id="dog_round", name="DOG ROUND", every=5, first=5, mix={"ravager_hound": 100},
                                       specials=8, zombies_pct=0, text="^3DOG ROUND^7 - the hounds are loose"), None)

    def sr_boss(self):
        if self.own():
            self.sr_dialog(self.sr_new(id="boss_round", name="BOSS ROUND", every=10, first=10, boss="abomination", boss_count=1,
                                       hold=True, specials=2, mix={"mangler_elite": 100}, zombies_pct=50,
                                       text="^1BOSS ROUND^7 - kill it to end the round"), None)

    def sr_edit(self):
        sel = self.sr_tree.selection()
        if sel and self.own():
            i = int(sel[0])
            self.sr_dialog(copy.deepcopy(self.cur()["special_rounds"][i]), i)

    def sr_del(self):
        sel = self.sr_tree.selection()
        if sel and self.own():
            del self.cur()["special_rounds"][int(sel[0])]
            self.dirty = True
            self.fill_sr()
            self.redraw()

    def sr_dialog(self, r, idx):
        d = tk.Toplevel(self.root, bg=BG)
        d.title("Special round")
        d.transient(self.root)
        d.grab_set()
        ens = self.enemies.get("enemies", [])
        specials = [""] + [e["id"] for e in ens if e.get("kind") == "special"]
        vars_ = {}
        rows = [("id", "Id"), ("name", "Name"), ("every", "Every N rounds"), ("first", "First round"), ("last", "Last (0 = never)"),
                ("specials", "Specials spawned"), ("zombies_pct", "Normal zombies %"), ("boss", "Boss"), ("boss_count", "Boss count"),
                ("reinforce_s", "Reinforce every s"), ("theme", "Theme"), ("text", "Text on screen"), ("mix", "Enemy mix id:weight")]
        for i, (k, lab) in enumerate(rows):
            tk.Label(d, text=lab, bg=BG, fg=DIM).grid(row=i, column=0, sticky="e", padx=6, pady=2)
            if k == "boss":
                v = tk.StringVar(value=r.get(k, ""))
                ttk.Combobox(d, textvariable=v, values=specials, state="readonly", width=30).grid(row=i, column=1, sticky="w", padx=4)
            elif k == "theme":
                v = tk.StringVar(value=r.get(k, "any"))
                ttk.Combobox(d, textvariable=v, values=["any", "star_wars", "harvest"], state="readonly", width=30).grid(row=i, column=1, sticky="w", padx=4)
            else:
                val = R._mix_text(r.get("mix")) if k == "mix" else r.get(k, "")
                v = tk.StringVar(value="" if val in (None, "-") else str(val))
                tk.Entry(d, textvariable=v, bg=PANEL, fg=FG, insertbackground=FG, width=48).grid(row=i, column=1, sticky="w", padx=4)
            vars_[k] = v
        n = len(rows)
        hold = tk.IntVar(value=1 if r.get("hold") else 0)
        en = tk.IntVar(value=1 if r.get("enabled", True) else 0)
        ttk.Checkbutton(d, text="Hold: the round cannot end while the boss lives", variable=hold).grid(row=n, column=1, sticky="w")
        ttk.Checkbutton(d, text="Enabled", variable=en).grid(row=n + 1, column=1, sticky="w")
        tk.Label(d, text="Enemy ids: " + ", ".join("%s (%s)" % (e["id"], e.get("kind", "")[0:1]) for e in ens), bg=BG, fg=DIM,
                 wraplength=520, justify="left", font=("Segoe UI", 8)).grid(row=n + 2, column=0, columnspan=2, sticky="w", padx=6, pady=4)

        def ok():
            out = dict(r)
            for k, v in vars_.items():
                val = v.get().strip()
                if k == "mix":
                    mix = {}
                    for part in val.split(","):
                        if ":" in part:
                            a, b = part.split(":", 1)
                            if a.strip():
                                mix[a.strip()] = R._int(b, 0)
                    out["mix"] = mix
                elif k in ("every", "first", "last", "specials", "zombies_pct", "boss_count", "reinforce_s"):
                    out[k] = R._int(val, 0)
                else:
                    out[k] = val
            out["hold"] = bool(hold.get())
            out["enabled"] = bool(en.get())
            if out.get("boss") and not out.get("boss_count"):
                out["boss_count"] = 1
            lst = self.cur().setdefault("special_rounds", [])
            if idx is None:
                lst.append(out)
            else:
                lst[idx] = out
            self.dirty = True
            d.destroy()
            self.fill_sr()
            self.redraw()
        bb = tk.Frame(d, bg=BG)
        bb.grid(row=n + 3, column=0, columnspan=2, pady=6)
        ttk.Button(bb, text="OK", command=ok, style="Accent.TButton").pack(side="left", padx=4)
        ttk.Button(bb, text="Cancel", command=d.destroy).pack(side="left", padx=4)

    # ------------------------------------------------------------------ graph
    def _rounds(self):
        try:
            return int(self.rounds.get())
        except ValueError:
            return 30

    def _geom(self):
        W, H = max(200, self.canvas.winfo_width()), max(150, self.canvas.winfo_height())
        return W, H, 56, 18, 14, 32   # w, h, left, right, top, bottom

    def redraw(self):
        self._rd = None
        c = self.canvas
        c.delete("all")
        s = self.cur()
        n = self._rounds()
        W, H, L, Rm, T, B = self._geom()
        pw, ph = W - L - Rm, H - T - B
        g = self.graph.get()
        theme = R.theme_of(self.key) if self.key != "*" else "any"
        tab = R.table(s, n, 1, self.enemies, theme)
        self.pts = []
        # special rounds: shaded columns
        for r in tab:
            if r["special"]:
                x0 = L + (r["round"] - 1.5) * pw / max(1, n - 1)
                x1 = L + (r["round"] - 0.5) * pw / max(1, n - 1)
                c.create_rectangle(max(L, x0), T, min(L + pw, x1), T + ph, fill="#2a2140" if r["boss"] else "#1f2a33", outline="")
        if g == "speed":
            self.draw_speed(s, n, L, T, pw, ph)
        else:
            series = []
            if g == "count":
                for p in (1, 2, 3, 4, 8):
                    vals = [R.count_at(s, rn, p) for rn in range(1, n + 1)]
                    if vals[0] is None:
                        break
                    series.append(("%dp" % p, PLAYER_COL[p], vals, p == 1))
                if series:
                    tg = [r["target"] for r in tab]
                    series.append(("target 1p (special rounds)", "#64748b", tg, False))
            elif g == "health":
                for p in (1, 4):
                    vals = [R.health_at(s, rn, p) for rn in range(1, n + 1)]
                    if vals[0] is None:
                        break
                    series.append(("%dp" % p, PLAYER_COL[p], vals, p == 1))
            else:
                for p in (1, 4):
                    series.append(("%dp" % p, PLAYER_COL[p], [R.stock_delay(rn, p) * R._int(s.get("spawn_delay_pct"), 100) / 100.0
                                                               for rn in range(1, n + 1)], False))
                    series.append(("%dp stock" % p, "#475569", [R.stock_delay(rn, p) for rn in range(1, n + 1)], False))
            if not series:
                c.create_text(W / 2, H / 2, text="stock BO7 (not changed by the Round Maker)", fill=DIM, font=("Segoe UI", 12))
                self.draw_axes(n, 1, L, T, pw, ph, False)
                return
            vmax = max(max(v for v in vals if v is not None) for _n, _c, vals, _e in series) or 1
            lg = bool(self.logscale.get()) and g == "health"
            self.vmax, self.lg = vmax * 1.08, lg
            self.draw_axes(n, self.vmax, L, T, pw, ph, lg)
            for i, (name, col, vals, editable) in enumerate(series):
                xy = []
                for k, v in enumerate(vals):
                    if v is None:
                        continue
                    x, y = self.to_xy(k + 1, v, n, L, T, pw, ph)
                    xy += [x, y]
                    if editable and self.can_edit(g):
                        c.create_oval(x - 3, y - 3, x + 3, y + 3, fill=col, outline="")
                        self.pts.append((k + 1, x, y))
                if len(xy) >= 4:
                    c.create_line(*xy, fill=col, width=2 if i == 0 else 1, dash=(4, 3) if "stock" in name or "target" in name else None)
                c.create_text(L + pw - 6, T + 10 + i * 14, text=name, fill=col, anchor="e", font=("Segoe UI", 8))
        c.create_text(L, H - 4, anchor="sw", fill=DIM, font=("Segoe UI", 8),
                      text="shaded = special round (purple: boss)" + ("   drag the dots to edit the table" if self.can_edit(g) else ""))
        self.set_status()

    def can_edit(self, g):
        s = self.cur()
        return self.own() and ((g == "count" and (s.get("count") or {}).get("mode") == "custom") or
                               (g == "health" and (s.get("health") or {}).get("mode") == "custom"))

    def to_xy(self, rn, v, n, L, T, pw, ph):
        import math
        x = L + (rn - 1) * pw / max(1, n - 1)
        if self.lg:
            fr = math.log10(max(1, v)) / max(1e-9, math.log10(max(10, self.vmax)))
        else:
            fr = v / float(self.vmax)
        return x, T + ph - fr * ph

    def from_y(self, y, T, ph):
        fr = max(0.0, min(1.0, (T + ph - y) / float(ph)))
        if self.lg:
            return int(round(10 ** (fr * __import__("math").log10(max(10, self.vmax)))))
        return int(round(fr * self.vmax))

    def draw_axes(self, n, vmax, L, T, pw, ph, lg):
        c = self.canvas
        c.create_rectangle(L, T, L + pw, T + ph, outline=GRID)
        for k in range(0, 6):
            y = T + ph - k * ph / 5.0
            c.create_line(L, y, L + pw, y, fill=GRID)
            if lg:
                val = int(10 ** (k / 5.0 * __import__("math").log10(max(10, vmax))))
            else:
                val = vmax * k / 5.0
            c.create_text(L - 4, y, text=("%.2f" % val) if vmax < 10 else "{:,}".format(int(val)), fill=DIM, anchor="e", font=("Segoe UI", 8))
        step = 1 if n <= 20 else (5 if n <= 50 else 10)
        for rn in range(1, n + 1):
            if rn == 1 or rn % step == 0:
                x = L + (rn - 1) * pw / max(1, n - 1)
                c.create_line(x, T + ph, x, T + ph + 3, fill=DIM)
                c.create_text(x, T + ph + 12, text=str(rn), fill=DIM, font=("Segoe UI", 8))

    def draw_speed(self, s, n, L, T, pw, ph):
        c = self.canvas
        self.vmax, self.lg = 100, False
        self.draw_axes(n, 100, L, T, pw, ph, False)
        if R.speed_mix(s, 1) is None:
            c.create_text(L + pw / 2, T + ph / 2, text="stock BO7 speed", fill=DIM, font=("Segoe UI", 12))
            return
        bw = pw / float(max(1, n - 1))
        for rn in range(1, n + 1):
            m = R.speed_mix(s, rn)
            x = L + (rn - 1) * bw
            y = T + ph
            for k, pct in enumerate(m):
                h = ph * pct / 100.0
                if h > 0:
                    c.create_rectangle(x - bw / 2 + 1, y - h, x + bw / 2 - 1, y, fill=SPEED_COL[k], outline="")
                y -= h
        for k, nm in enumerate(R.SPEEDS):
            c.create_text(L + pw - 6, T + 10 + k * 14, text=nm, fill=SPEED_COL[k], anchor="e", font=("Segoe UI", 8))

    def on_hover(self, e):
        n = self._rounds()
        W, H, L, Rm, T, B = self._geom()
        pw = W - L - Rm
        rn = int(round((e.x - L) / max(1.0, pw / max(1, n - 1)))) + 1
        if not 1 <= rn <= n:
            self.hint.configure(text="")
            return
        s = self.cur()
        theme = R.theme_of(self.key) if self.key != "*" else "any"
        r = R.table(s, rn, 1, self.enemies, theme)[-1]
        c4 = R.count_at(s, rn, 4)
        self.hint.configure(text="round %d: zombies %s solo / %s for 4 (target %s)  health %s  speed w/r/s/x %s  delay %.2fs  %s" % (
            rn, r["count"] if r["count"] is not None else "stock", c4 if c4 is not None else "-", r["target"],
            r["health"] if r["health"] is not None else "stock", "/".join(map(str, r["speed"])) if r["speed"] else "stock",
            r["delay"], ("special: %s%s" % (r["special"], (" boss " + r["boss"]) if r["boss"] else "")) if r["special"] else ""))

    def on_press(self, e):
        self.drag = None
        best = None
        for rn, x, y in getattr(self, "pts", []):
            dd = (x - e.x) ** 2 + (y - e.y) ** 2
            if dd < 100 and (best is None or dd < best[0]):
                best = (dd, rn)
        if best:
            self.drag = best[1]

    def on_drag(self, e):
        if not self.drag:
            return
        W, H, L, Rm, T, B = self._geom()
        val = max(1, self.from_y(e.y, T, H - T - B))
        s = self.cur()
        g = self.graph.get()
        sec = s["count"] if g == "count" else s["health"]
        tab = list(sec.get("custom") or [])
        while len(tab) < self.drag:
            tab.append(tab[-1] if tab else val)
        if g == "count":
            # the table is SOLO before the scale %, the graph shows the scaled value
            val = int(round(val * 100.0 / max(1, R._int(sec.get("scale_pct"), 100))))
        else:
            val = int(round(val * 100.0 / max(1, R._int(sec.get("scale_pct"), 100))))
        tab[self.drag - 1] = val
        sec["custom"] = tab
        self.dirty = True
        self.loading = True
        key = "count.custom" if g == "count" else "health.custom"
        self.v[key][0].set(", ".join(str(x) for x in tab))
        self.loading = False
        self.redraw()

    def on_release(self, _e):
        self.drag = None

    # ------------------------------------------------------------------ actions
    def check(self):
        self.log("---- Check %s" % R.DATA_JSON, "dim")
        probs = R.validate(self.D, self.enemies)
        for lv, w, t in probs:
            self.log("%-5s %s: %s" % (lv.upper(), w, t), {"error": "err", "warn": "warn"}.get(lv, "dim"))
        ne = sum(1 for p in probs if p[0] == "error")
        nw = sum(1 for p in probs if p[0] == "warn")
        self.log("%d errors, %d warnings" % (ne, nw), "err" if ne else ("warn" if nw else "ok"))
        return ne == 0

    def save(self):
        try:
            R.save(self.D)
        except OSError as e:
            messagebox.showerror(APP, "Could not save: %s" % e)
            return False
        self.dirty = False
        self.log("saved " + R.DATA_JSON, "ok")
        self.set_status()
        return True

    def save_build(self):
        if self.busy:
            return
        if not self.check():
            messagebox.showwarning(APP, "Fix the errors first (see the log).")
            return
        if not self.save():
            return
        self.busy = True
        self.log("---- Save & Build (staging only: %s). Compiles take a few minutes." % R.STAGE_ROOT, "dim")

        def work():
            try:
                res = R.build(full=True, log=lambda m: self.q.put(("log", m)))
                self.q.put(("done", res))
            except Exception as e:  # noqa: BLE001
                self.q.put(("log", "FAIL build crashed: %r" % e))
                self.q.put(("done", {"ok": False, "stage": R.STAGE_ROOT}))
        threading.Thread(target=work, daemon=True).start()

    def put_in_game(self):
        if self.busy:
            return
        if not self.check():
            messagebox.showwarning(APP, "Fix the errors first (see the log).")
            return
        if self.save():
            bw_put_in_game.press(self.root, "these rounds", lambda log: R.install_bo7(log=log), self.log)

    def export_selected_target(self):
        """Stage a package for the selected supported game; never installs or launches it."""
        try:
            target = GT.key_of(self.export_target_var.get())
        except ValueError as exc:
            messagebox.showerror(APP, str(exc))
            return
        if target == "bo7":
            return self.save_build()
        if target == "bo3":
            return self.export_bo3()
        if target == "bo2":
            return self.export_bo2()
        self.log("Exporting legacy/offline compatibility package for %s; per-round parity is partial." % GT.label_of(target), "warn")
        return GT.gui_export(self.root, "round_maker", target, log=lambda line: self.log(line), app=APP,
                             rounds_dict=copy.deepcopy(self.D), rounds_key=self.key)

    def export_bo3(self):
        if not self.check():
            if not messagebox.askyesno(APP, "There are errors. Export BO3 anyway?"):
                return
        try:
            out = R.bo3_export(self.D, log=lambda m: self.log(m, "ok"))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "BO3 export failed: %r" % e)
            return
        if messagebox.askyesno(APP, "BO3 files written to\n%s\n\nOpen the folder?" % out):
            try:
                os.startfile(out)  # noqa: S606
            except OSError:
                pass

    # 12-01 TARGET BO2 (claude-plutonium-iw4x): the profile on screen -> tools\zm_t6_gen.py -> BO2 zombies scripts for
    # Plutonium T6 (rounds + the Box Maker 'all' list + stock-map add-ons) in D:\zm_bo7_staging\bo2_plutonium_export\
    # box_rounds. Private server / offline only. UNVERIFIED (Plutonium not on this PC); nothing is installed.
    def export_bo2(self):
        if not self.check():
            if not messagebox.askyesno(APP, "There are errors. Export BO2 anyway?"):
                return
        try:
            import zm_t6_gen
            res = zm_t6_gen.run(rounds_key=self.key, rounds_dict=self.D)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "BO2 export failed: %r" % e)
            return
        for e in res["errors"]:
            self.log("FAIL " + e, "err")
        self.log("BO2 (Plutonium T6) export %s -> %s" % ("OK" if res["ok"] else "with problems", res["out"]),
                 "ok" if res["ok"] else "err")
        if messagebox.askyesno(APP, "BO2 (Plutonium) files written to\n%s\n\n%s\n\nOpen the folder?" % (res["out"], res["verified"])):
            try:
                os.startfile(res["out"])  # noqa: S606
            except OSError:
                pass

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    tag = "ok" if val.startswith("OK") else ("err" if val.startswith("FAIL") else "dim")
                    self.log(val, tag)
                elif kind == "done":
                    self.busy = False
                    self.log("BUILD %s - %s" % ("OK (staged; main Claude installs)" if val.get("ok") else "FAILED", val.get("stage")),
                             "ok" if val.get("ok") else "err")
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def on_close(self):
        if self.dirty and not self.busy:
            a = messagebox.askyesnocancel(APP, "Save the changes first?")
            if a is None:
                return
            if a and not self.save():
                return
        if self.busy and not messagebox.askyesno(APP, "A build is running. Close anyway?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        App(root)
    except Exception as e:  # noqa: BLE001
        messagebox.showerror(APP, "Could not start: %r" % e)
        raise
    root.mainloop()


if __name__ == "__main__":
    if "--smoke" in sys.argv:          # tests: build the window, draw every graph, close
        r = tk.Tk()
        a = App(r)
        for g in ("count", "health", "speed", "delay"):
            a.graph.set(g)
            r.update()
            a.redraw()
        for k, _t in a.choices[:3]:
            a.show_map(k)
            r.update()
        r.destroy()
        print("SMOKE OK")
        sys.exit(0)
    main()
